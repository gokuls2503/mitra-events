"""Validation fixes made before handover (codes refer to the validation report)."""

import io
from decimal import Decimal as D

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image
from pillow_heif import from_pillow
from rest_framework.test import APIClient
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounting import services
from apps.accounting.models import CompanyProfile, Expense, Ledger, Quotation
from apps.accounting.tests.test_accounting import TODAY, api, item, setup  # noqa: F401 — fixture
from apps.accounts.models import Role, User
from apps.crm import services as crm_services
from apps.crm.models import Booking, Client, Lead
from apps.operations.models import Vendor
from apps.website.models import SiteSettings

pytestmark = pytest.mark.django_db


def _photo(fmt="JPEG", size=(3200, 2400), gps=True):
    img = Image.new("RGB", size, (180, 120, 60))
    buf = io.BytesIO()
    if fmt == "HEIC":
        from_pillow(img).save(buf, quality=80)
        return SimpleUploadedFile("IMG_0001.HEIC", buf.getvalue(), content_type="image/heic")
    exif = Image.Exif()
    if gps:
        exif[0x8825] = {1: "N", 2: (11.0, 0.0, 0.0)}
        exif[0x0110] = "iPhone"
    img.save(buf, fmt, exif=exif.tobytes())
    return SimpleUploadedFile(f"photo.{fmt.lower()}", buf.getvalue())


# --- Accounts -----------------------------------------------------------------------------


class TestUsers:
    def test_a1_same_email_in_capitals_is_a_clear_error(self, setup):
        res = api(setup["owner"]).post(
            "/api/v1/users/", {"email": "MANAGER@T.LOCAL", "full_name": "Copy", "role": "STAFF", "password": "x-Pass-99887"}, format="json"
        )
        assert res.status_code == 400 and "already exists" in str(res.data["email"])

    def test_a2_password_cannot_be_the_email(self, setup):
        res = api(setup["owner"]).post(
            "/api/v1/users/", {"email": "ravi.kumar@mitra.in", "full_name": "Ravi Kumar", "role": "STAFF", "password": "ravi.kumar@mitra.in"}, format="json"
        )
        assert res.status_code == 400 and "password" in res.data

    def test_a2_password_cannot_resemble_the_name(self, setup):
        res = api(setup["owner"]).post(
            "/api/v1/users/", {"email": "rk@mitra.in", "full_name": "Ravi Kumar", "role": "STAFF", "password": "ravikumar1"}, format="json"
        )
        assert res.status_code == 400 and "password" in res.data
        assert not User.objects.filter(email="rk@mitra.in").exists()

    def test_a3_changing_password_logs_out_other_devices(self, setup):
        me = setup["manager"]
        other_device = RefreshToken.for_user(me)
        res = api(me).post("/api/v1/auth/change-password/", {"current_password": "x-Pass-12345", "new_password": "Brand-New-7781"}, format="json")
        assert res.status_code == 204
        assert BlacklistedToken.objects.filter(token__jti=other_device["jti"]).exists()
        # This browser got a fresh session that still works.
        fresh = res.cookies["mitra_refresh"].value
        c = APIClient()
        c.cookies["mitra_refresh"] = fresh
        assert c.post("/api/v1/auth/refresh/").status_code == 200

    def test_a3_owner_reset_logs_the_user_out(self, setup):
        token = RefreshToken.for_user(setup["staff"])
        res = api(setup["owner"]).patch(f"/api/v1/users/{setup['staff'].pk}/", {"password": "Reset-Pass-4412"}, format="json")
        assert res.status_code == 200
        assert BlacklistedToken.objects.filter(token__jti=token["jti"]).exists()


# --- Deleting clients and vendors (#9) --------------------------------------------------------


class TestDeleteParties:
    def test_vendor_with_a_bill_is_refused_not_a_crash(self, setup):
        vendor = Vendor.objects.create(name="Rose Florist", category="FLORIST", phone="+919111111111")
        services.save_expense(date=TODAY, expense_ledger=Ledger.objects.get(name="Vendor Charges"), vendor=vendor, description="Flowers", amount=D("500"))
        res = api(setup["manager"]).delete(f"/api/v1/ops/vendors/{vendor.pk}/")
        assert res.status_code == 400 and Vendor.objects.filter(pk=vendor.pk).exists()

    def test_vendor_with_an_unused_ledger_is_deleted(self, setup):
        vendor = Vendor.objects.create(name="Sound Co", category="SOUND", phone="+919222222222")
        services.vendor_ledger(vendor)
        assert api(setup["manager"]).delete(f"/api/v1/ops/vendors/{vendor.pk}/").status_code == 204
        assert not Ledger.objects.filter(vendor_id=vendor.pk).exists()

    def test_client_with_a_quotation_is_refused_not_a_crash(self, setup):
        services.save_quotation(client=setup["client"], items=[item()], place_of_supply="33")
        res = api(setup["manager"]).delete(f"/api/v1/crm/clients/{setup['client'].pk}/")
        assert res.status_code == 400 and Client.objects.filter(pk=setup["client"].pk).exists()


# --- Accounting -------------------------------------------------------------------------------


class TestAccounting:
    def test_11_system_ledger_cannot_be_made_inactive(self, setup):
        res = api(setup["accountant"]).patch(f"/api/v1/accounts/ledgers/{setup['cash'].pk}/", {"is_active": False}, format="json")
        assert res.status_code == 400 and Ledger.objects.get(pk=setup["cash"].pk).is_active

    def test_8_deleting_the_draft_invoice_frees_the_quotation(self, setup):
        q = services.save_quotation(client=setup["client"], items=[item()], place_of_supply="33")
        inv = services.quotation_to_invoice(q)
        assert api(setup["accountant"]).delete(f"/api/v1/accounts/invoices/{inv.pk}/").status_code == 204
        q.refresh_from_db()
        assert q.status == Quotation.Status.ACCEPTED

    def test_12_quotation_for_another_client_stays_off_the_lead_booking(self, setup):
        lead = crm_services.create_lead(name="Asha", phone="+919000000003", event_type="WEDDING", source="PHONE")
        other = services.save_quotation(lead=lead, client=setup["client"], items=[item()], place_of_supply="33")
        own = services.save_quotation(lead=lead, items=[item()], place_of_supply="33")
        booking = crm_services.convert_to_booking(Lead.objects.get(pk=lead.pk), title="Asha wedding", event_type="WEDDING", event_date=TODAY, venue="Hall")
        other.refresh_from_db(); own.refresh_from_db()
        assert own.booking_id == booking.pk and other.booking_id is None

    @pytest.mark.parametrize("vtype, cash_side", [("PAYMENT", "debit"), ("RECEIPT", "credit")])
    def test_v_payment_and_receipt_vouchers_need_cash_or_bank_on_the_right_side(self, setup, vtype, cash_side):
        rent = Ledger.objects.get(name="Rent")
        lines = [
            {"ledger": setup["bank"].pk, "debit": "100" if cash_side == "debit" else "0", "credit": "100" if cash_side == "credit" else "0"},
            {"ledger": rent.pk, "debit": "0" if cash_side == "debit" else "100", "credit": "100" if cash_side == "debit" else "0"},
        ]
        res = api(setup["accountant"]).post("/api/v1/accounts/vouchers/", {"voucher_type": vtype, "date": TODAY.isoformat(), "lines": lines}, format="json")
        assert res.status_code == 400 and "lines" in res.data

    @pytest.mark.parametrize(
        "field, bad, good",
        [
            ("pan", "ABC12", "aaaaa0000a"),
            ("bank_ifsc", "SBIN1234567", "sbin0001234"),
            ("upi_id", "not-an-upi", "mitra@okaxis"),
            ("bank_account_number", "12AB", "1234 5678 9012"),
            ("default_sac", "99859", "998596"),
            ("invoice_prefix", "IN V#", "inv-a"),
        ],
    )
    def test_ac1_ac3_company_details_formats(self, setup, field, bad, good):
        c = api(setup["owner"])
        assert c.patch("/api/v1/accounts/settings/", {field: bad}, format="json").status_code == 400
        res = c.patch("/api/v1/accounts/settings/", {field: good}, format="json")
        assert res.status_code == 200, res.data
        assert getattr(CompanyProfile.load(), field) in (good.upper().replace(" ", ""), good.replace(" ", ""))

    def test_ac1_pan_must_match_the_gstin(self, setup):
        res = api(setup["owner"]).patch("/api/v1/accounts/settings/", {"pan": "BBBBB1111B"}, format="json")
        assert res.status_code == 400 and "pan" in res.data

    def test_ac6_tax_rate_over_28_is_refused(self, setup):
        assert api(setup["owner"]).post("/api/v1/accounts/tax-rates/", {"name": "Odd", "rate": "40"}, format="json").status_code == 400

    def test_ac5_receipt_event_must_be_the_clients(self, setup):
        other = Client.objects.create(name="Other", phone="+919333333333")
        booking = crm_services.create_booking(client=other, title="Other event", event_type="WEDDING", event_date=TODAY, venue="Hall")
        res = api(setup["accountant"]).post(
            "/api/v1/accounts/receipts/",
            {"client": setup["client"].pk, "booking": booking.pk, "amount": "100", "mode": "CASH", "deposit_to": setup["cash"].pk},
            format="json",
        )
        assert res.status_code == 400 and "booking" in res.data

    def _bill(self, setup, upload, **extra):
        return api(setup["accountant"]).post(
            "/api/v1/accounts/expenses/",
            {"date": TODAY.isoformat(), "expense_ledger": Ledger.objects.get(name="Transport").pk, "description": "Tempo",
             "amount": "1200", "paid_from": setup["cash"].pk, "attachment": upload, **extra},
            format="multipart",
        )

    def test_ac2_heic_bill_is_kept_as_a_full_size_jpeg(self, setup, settings, tmp_path):
        settings.MEDIA_ROOT = tmp_path
        res = self._bill(setup, _photo("HEIC", size=(3000, 4000)))
        assert res.status_code == 201, res.data
        stored = Image.open(Expense.objects.get().attachment.path)
        assert (stored.format, stored.size) == ("JPEG", (3000, 4000))

    def test_ac8_renamed_file_is_refused(self, setup, settings, tmp_path):
        settings.MEDIA_ROOT = tmp_path
        res = self._bill(setup, SimpleUploadedFile("bill.pdf", b"MZ not really a pdf"))
        assert res.status_code == 400 and "attachment" in res.data

    def test_ac4_expense_gst_over_28_is_refused(self, setup, settings, tmp_path):
        res = self._bill(setup, SimpleUploadedFile("bill.pdf", b"%PDF-1.4 x"), tax_rate="40")
        assert res.status_code == 400 and "tax_rate" in res.data


# --- Website photos (W1-W3) and amounts (W4, C1, O1) ---------------------------------------------


class TestWebsite:
    @pytest.fixture(autouse=True)
    def media(self, settings, tmp_path):
        settings.MEDIA_ROOT = tmp_path

    def _upload(self, setup, f):
        return api(setup["owner"]).patch("/api/v1/cms/settings/", {"about_image": f}, format="multipart")

    def test_w2_location_and_camera_details_are_removed(self, setup):
        assert self._upload(setup, _photo()).status_code == 200
        stored = Image.open(SiteSettings.objects.get().about_image.path)
        assert len(stored.getexif()) == 0 and max(stored.size) == 2560

    def test_w1_heic_becomes_jpeg(self, setup):
        assert self._upload(setup, _photo("HEIC")).status_code == 200
        name = SiteSettings.objects.get().about_image.name
        assert name.endswith(".jpg") and Image.open(SiteSettings.objects.get().about_image.path).format == "JPEG"

    def test_w3_tiff_is_refused(self, setup):
        assert self._upload(setup, _photo("TIFF", size=(40, 40), gps=False)).status_code == 400

    def test_w4_negative_package_price_is_refused(self, setup):
        from apps.website.models import Service

        svc = Service.objects.create(name="Stage", short_description="Stage decor")
        res = api(setup["owner"]).post("/api/v1/cms/packages/", {"service": svc.pk, "name": "Basic", "price": "-100"}, format="json")
        assert res.status_code == 400 and "price" in res.data


class TestEventsAndTeam:
    def test_c1_negative_agreed_amount_is_refused(self, setup):
        b = crm_services.create_booking(client=setup["client"], title="Wedding", event_type="WEDDING", event_date=TODAY, venue="Hall")
        res = api(setup["manager"]).patch(f"/api/v1/crm/bookings/{b.pk}/", {"agreed_amount": "-5"}, format="json")
        assert res.status_code == 400 and "agreed_amount" in res.data

    def test_o1_o2_no_negative_cost_and_no_assigning_to_cancelled_events(self, setup):
        vendor = Vendor.objects.create(name="Lights", category="LIGHTING", phone="+919444444444")
        b = crm_services.create_booking(client=setup["client"], title="Wedding", event_type="WEDDING", event_date=TODAY, venue="Hall")
        c = api(setup["manager"])
        res = c.post("/api/v1/ops/assignments/", {"booking": b.pk, "staff": None, "vendor": vendor.pk, "role": "Lights", "agreed_cost": "-1"}, format="json")
        assert res.status_code == 400 and "agreed_cost" in res.data
        Booking.objects.filter(pk=b.pk).update(status=Booking.Status.CANCELLED)
        res = c.post("/api/v1/ops/assignments/", {"booking": b.pk, "staff": None, "vendor": vendor.pk, "role": "Lights"}, format="json")
        assert res.status_code == 400 and "booking" in res.data

    def test_10_deactivated_coordinator_does_not_block_editing(self, setup):
        b = crm_services.create_booking(client=setup["client"], title="Wedding", event_type="WEDDING", event_date=TODAY, venue="Hall", coordinator=setup["staff"])
        User.objects.filter(pk=setup["staff"].pk).update(is_active=False)
        res = api(setup["manager"]).patch(f"/api/v1/crm/bookings/{b.pk}/", {"coordinator": setup["staff"].pk, "venue": "New hall"}, format="json")
        assert res.status_code == 200, res.data
        # …but they can't be newly picked for another event.
        b2 = crm_services.create_booking(client=setup["client"], title="Other", event_type="WEDDING", event_date=TODAY, venue="Hall")
        assert api(setup["manager"]).patch(f"/api/v1/crm/bookings/{b2.pk}/", {"coordinator": setup["staff"].pk}, format="json").status_code == 400

    def test_c3_lead_email_is_stored_in_lower_case(self, setup):
        lead = crm_services.create_lead(name="Asha", phone="+919000000009", email="Asha.R@Gmail.COM", event_type="WEDDING", source="PHONE")
        assert Lead.objects.get(pk=lead.pk).email == "asha.r@gmail.com"


# --- Decisions: #13, C2, landlines -------------------------------------------------------------


class TestDecisions:
    def test_13_event_with_unpaid_invoice_cannot_be_cancelled(self, setup):
        from apps.accounting.tests.test_accounting import issued_invoice

        b = crm_services.create_booking(client=setup["client"], title="Wedding", event_type="WEDDING", event_date=TODAY, venue="Hall")
        inv = issued_invoice(setup["client"], booking=b)
        c = api(setup["manager"])
        res = c.patch(f"/api/v1/crm/bookings/{b.pk}/", {"status": "CANCELLED"}, format="json")
        assert res.status_code == 400 and inv.number in str(res.data["status"])
        services.cancel_invoice(inv, reason="Event called off")
        assert c.patch(f"/api/v1/crm/bookings/{b.pk}/", {"status": "CANCELLED"}, format="json").status_code == 200

    def test_c2_follow_up_cannot_be_in_the_past(self, setup):
        import datetime

        from django.utils import timezone

        lead = crm_services.create_lead(name="Asha", phone="+919000000011", event_type="WEDDING", source="PHONE")
        c = api(setup["manager"])
        past = (timezone.now() - datetime.timedelta(days=1)).isoformat()
        assert c.post("/api/v1/crm/follow-ups/", {"lead": lead.pk, "due_at": past}, format="json").status_code == 400
        assert c.post("/api/v1/crm/follow-ups/", {"lead": lead.pk, "due_at": timezone.now().isoformat()}, format="json").status_code == 201

    def test_c2_only_staff_are_kept_from_past_event_dates(self, setup):
        import datetime

        body = {"name": "Old", "phone": "+919000000012", "event_types": ["WEDDING"], "source": "PHONE", "event_date": (TODAY - datetime.timedelta(days=3)).isoformat()}
        res = api(setup["staff"]).post("/api/v1/crm/leads/", body, format="json")
        assert res.status_code == 400 and "event_date" in res.data
        assert api(setup["manager"]).post("/api/v1/crm/leads/", body, format="json").status_code == 201

    @pytest.mark.parametrize("typed, stored", [("0422 2345678", "0422 2345678"), ("+91 422 2345678", "0422 2345678"), ("98946 06292", "+91 98946 06292"), ("09876543210", "+91 98765 43210")])
    def test_landlines_allowed_for_website_and_company_phone(self, setup, typed, stored):
        c = api(setup["owner"])
        assert c.patch("/api/v1/cms/settings/", {"phone": typed}, format="json").data["phone"] == stored
        assert c.patch("/api/v1/accounts/settings/", {"phone": typed}, format="json").data["phone"] == stored

    def test_whatsapp_must_still_be_a_mobile(self, setup):
        assert api(setup["owner"]).patch("/api/v1/cms/settings/", {"whatsapp": "0422 2345678"}, format="json").status_code == 400


# --- X3, X4 ---------------------------------------------------------------------------------------


class TestExpenseVendorAndRepeatEnquiries:
    def test_x3_inactive_vendor_cannot_get_a_new_bill_but_old_bills_still_edit(self, setup):
        vendor = Vendor.objects.create(name="Old Florist", category="FLORIST", phone="+919666666666")
        body = {"date": TODAY.isoformat(), "expense_ledger": Ledger.objects.get(name="Vendor Charges").pk, "description": "Flowers", "amount": "500", "vendor": vendor.pk}
        c = api(setup["accountant"])
        old = c.post("/api/v1/accounts/expenses/", body, format="json")
        assert old.status_code == 201
        Vendor.objects.filter(pk=vendor.pk).update(is_active=False)
        res = c.post("/api/v1/accounts/expenses/", body, format="json")
        assert res.status_code == 400 and "vendor" in res.data
        assert c.patch(f"/api/v1/accounts/expenses/{old.data['id']}/", {"description": "Mandap flowers", "vendor": vendor.pk}, format="json").status_code == 200

    def _send(self, **extra):
        body = {"name": "Priya", "phone": "91234 56780", "event_type": "WEDDING", "message": "Need stage decor", **extra}
        return APIClient().post("/api/v1/website/enquiry/", body, format="json")

    def test_x4_double_tap_makes_one_lead(self, db):
        assert self._send().status_code == 201 and self._send().status_code == 201
        lead = Lead.objects.get(phone="+919123456780")
        assert not lead.activities.filter(kind="NOTE").exists()  # nothing new to say

    def test_x4_repeat_fills_blanks_and_notes_changes(self, db):
        import datetime

        self._send()
        later = TODAY + datetime.timedelta(days=30)
        self._send(email="priya@gmail.com", event_date=later.isoformat(), message="Also need entrance arch")
        lead = Lead.objects.get(phone="+919123456780")
        assert lead.email == "priya@gmail.com" and lead.event_date == later
        assert lead.message == "Need stage decor"
        note = lead.activities.get(kind="NOTE").text
        assert "Also need entrance arch" in note

    def test_x4_new_lead_after_a_day_or_once_closed(self, db):
        import datetime

        from django.utils import timezone

        self._send()
        Lead.objects.update(created_at=timezone.now() - datetime.timedelta(hours=25))
        self._send()
        assert Lead.objects.filter(phone="+919123456780").count() == 2
        Lead.objects.update(created_at=timezone.now(), status=Lead.Status.LOST, lost_reason="Budget")
        self._send()
        assert Lead.objects.filter(phone="+919123456780").count() == 3


def test_every_ledger_statement_downloads_as_excel(setup):
    """Regression: the sheet was titled 'Ledger: …' and Excel forbids ':' in sheet names."""
    c = api(setup["owner"])
    for ledger in Ledger.objects.all():
        res = c.get(f"/api/v1/accounts/ledgers/{ledger.pk}/statement/", {"export": "xlsx"})
        assert res.status_code == 200, ledger.name
        name = res["Content-Disposition"].split('filename="')[1].rstrip('"')
        assert name.endswith(".xlsx") and all(ch.isalnum() or ch in "._-" for ch in name), name


# --- X1: spreadsheets never run typed text as a formula --------------------------------------


def test_x1_typed_formulas_stay_text_in_excel(setup):
    from openpyxl import load_workbook

    from apps.accounting.tests.test_accounting import issued_invoice

    evil = Client.objects.create(name='=HYPERLINK("http://evil.example","Click")', phone="+919811122233")
    issued_invoice(evil)
    res = api(setup["owner"]).get("/api/v1/accounts/reports/receivables/", {"export": "xlsx"})
    assert res.status_code == 200
    ws = load_workbook(io.BytesIO(res.content)).active
    cells = [c for row in ws.iter_rows() for c in row if c.value == evil.name]
    assert cells and all(c.data_type == "s" for c in cells)


# --- X2: accounting dates ----------------------------------------------------------------------


class TestX2DocumentDates:
    LINE = [{"description": "Mandap", "quantity": "1", "rate": "1000", "tax_rate": "18"}]

    def _last_year(self):
        from apps.accounting.serializers import current_fy_start

        return current_fy_start(TODAY) - __import__("datetime").timedelta(days=10)

    def test_no_future_invoice_receipt_expense(self, setup):
        import datetime

        tomorrow = str(TODAY + datetime.timedelta(days=1))
        c = api(setup["accountant"])
        res = c.post("/api/v1/accounts/invoices/", {"client": setup["client"].pk, "invoice_date": tomorrow, "items": self.LINE}, format="json")
        assert res.status_code == 400 and "invoice_date" in res.data
        res = c.post(
            "/api/v1/accounts/receipts/",
            {"client": setup["client"].pk, "date": tomorrow, "amount": "100", "mode": "CASH", "deposit_to": setup["cash"].pk},
            format="json",
        )
        assert res.status_code == 400 and "date" in res.data

    def test_quotation_may_look_ahead_90_days_only(self, setup):
        import datetime

        c = api(setup["accountant"])
        base = {"client": setup["client"].pk, "items": self.LINE}
        assert c.post("/api/v1/accounts/quotations/", {**base, "date": str(TODAY + datetime.timedelta(days=10))}, format="json").status_code == 201
        res = c.post("/api/v1/accounts/quotations/", {**base, "date": str(TODAY + datetime.timedelta(days=91))}, format="json")
        assert res.status_code == 400 and "date" in res.data

    def test_earlier_financial_year_is_owner_only(self, setup):
        old = str(self._last_year())
        body = {"client": setup["client"].pk, "invoice_date": old, "items": self.LINE}
        res = api(setup["accountant"]).post("/api/v1/accounts/invoices/", body, format="json")
        assert res.status_code == 400 and "owner" in str(res.data["invoice_date"]).lower()
        assert api(setup["owner"]).post("/api/v1/accounts/invoices/", body, format="json").status_code == 201

    def test_existing_old_document_can_still_be_edited(self, setup):
        inv = services.save_invoice(client=setup["client"], items=[item()], place_of_supply="33", invoice_date=self._last_year())
        res = api(setup["accountant"]).patch(
            f"/api/v1/accounts/invoices/{inv.pk}/", {"invoice_date": str(inv.invoice_date), "notes": "Fixed spelling", "items": self.LINE}, format="json"
        )
        assert res.status_code == 200, res.data


# --- X5: text length limits ----------------------------------------------------------------------


class TestX5TextLimits:
    def test_long_notes_rejected_with_a_clear_message(self, setup):
        c = api(setup["owner"])
        res = c.post("/api/v1/crm/clients/", {"name": "Long notes", "phone": "+919800011122", "notes": "x" * 2001}, format="json")
        assert res.status_code == 400 and "notes" in res.data
        res = c.post("/api/v1/crm/clients/", {"name": "Fine notes", "phone": "+919800011123", "notes": "x" * 2000}, format="json")
        assert res.status_code == 201, res.data

    def test_quotation_terms_and_invoice_notes(self, setup):
        line = [{"description": "Mandap", "quantity": "1", "rate": "1000", "tax_rate": "18"}]
        c = api(setup["accountant"])
        res = c.post("/api/v1/accounts/invoices/", {"client": setup["client"].pk, "items": line, "notes": "n" * 2001}, format="json")
        assert res.status_code == 400 and "notes" in res.data
        res = c.post("/api/v1/accounts/quotations/", {"client": setup["client"].pk, "items": line, "terms": "t" * 5001}, format="json")
        assert res.status_code == 400 and "terms" in res.data

    def test_service_bullet_lists_are_capped(self):
        from rest_framework import serializers as drf

        from apps.website.serializers import _string_list

        assert _string_list([" a ", "", "b"]) == ["a", "b"]
        with pytest.raises(drf.ValidationError):
            _string_list(["x"] * 51)
        with pytest.raises(drf.ValidationError):
            _string_list(["x" * 301])


# --- Records keep a team member or ledger that was deactivated later -------------------------------


class TestKeepDeactivatedOnExistingRecords:
    def test_task_and_assignment_still_save(self, setup):
        from apps.operations.models import EventAssignment, Task

        staff = setup["staff"]
        booking = Booking.objects.create(client=setup["client"], title="Wedding", event_date=TODAY, venue="Hall")
        task = Task.objects.create(title="Buy flowers", assigned_to=staff)
        slot = EventAssignment.objects.create(booking=booking, staff=staff, role="Decor lead")
        User.objects.filter(pk=staff.pk).update(is_active=False)

        c = api(setup["owner"])
        res = c.patch(f"/api/v1/ops/tasks/{task.pk}/", {"title": "Buy roses", "assigned_to": staff.pk}, format="json")
        assert res.status_code == 200, res.data
        res = c.patch(f"/api/v1/ops/assignments/{slot.pk}/", {"role": "Lead", "staff": staff.pk}, format="json")
        assert res.status_code == 200, res.data
        # …but they can't be put on anything new.
        res = c.post("/api/v1/ops/tasks/", {"title": "New", "assigned_to": staff.pk}, format="json")
        assert res.status_code == 400 and "assigned_to" in res.data

    def test_expense_on_a_deactivated_ledger_says_why(self, setup):
        """Editing re-posts the expense, and an inactive ledger takes no new postings: the user is
        told which ledger to reactivate instead of a bare "invalid pk"."""
        ledger = Ledger.objects.get(name="Rent")
        c = api(setup["accountant"])
        res = c.post("/api/v1/accounts/expenses/", {"date": str(TODAY), "expense_ledger": ledger.pk, "amount": "500", "description": "Rope", "paid_from": setup["cash"].pk}, format="multipart")
        assert res.status_code == 201, res.data
        Ledger.objects.filter(pk=ledger.pk).update(is_active=False)
        res = c.patch(f"/api/v1/accounts/expenses/{res.data['id']}/", {"description": "Jute rope", "expense_ledger": ledger.pk}, format="multipart")
        assert res.status_code == 400 and "Rent" in str(res.data) and "inactive" in str(res.data)


# --- Website links --------------------------------------------------------------------------------


class TestWebsiteLinks:
    URL = "/api/v1/cms/settings/"

    def test_map_link_from_snippet_and_bad_links(self, setup):
        c = api(setup["owner"])
        snippet = '<iframe src="https://www.google.com/maps/embed?pb=abc" width="600" height="450"></iframe>'
        res = c.patch(self.URL, {"map_embed_url": snippet}, format="json")
        assert res.status_code == 200, res.data
        assert res.data["map_embed_url"] == "https://www.google.com/maps/embed?pb=abc"
        assert c.patch(self.URL, {"map_embed_url": "https://www.google.com/maps?q=Coimbatore&output=embed"}, format="json").status_code == 200
        assert c.patch(self.URL, {"map_embed_url": "https://evil.example/maps"}, format="json").status_code == 400

    def test_social_links_must_match_their_site(self, setup):
        c = api(setup["owner"])
        assert c.patch(self.URL, {"instagram_url": "https://www.instagram.com/mitra"}, format="json").status_code == 200
        assert c.patch(self.URL, {"instagram_url": "https://facebook.com/mitra"}, format="json").status_code == 400
        assert c.patch(self.URL, {"youtube_url": "https://youtu.be/abc"}, format="json").status_code == 200
        assert c.patch(self.URL, {"facebook_url": "https://notfacebook.com/x"}, format="json").status_code == 400
