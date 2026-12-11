"""Invoices made from a quotation's rows: pick rows, bill a rate for each, one discount, GST,
and a total; photos are copied so the invoice stays as billed."""

from decimal import Decimal as D

import pytest
from rest_framework.test import APIClient

from apps.accounting.models import CompanyProfile, Invoice, Quotation
from apps.accounting.tests.test_accounting import _jpeg
from apps.accounts.models import Role, User
from apps.crm.models import Client

Q = "/api/v1/accounts/quotations/"
I = "/api/v1/accounts/invoices/"


@pytest.fixture
def c(db, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    profile = CompanyProfile.load()
    profile.gstin = "33AULPG4138N1ZE"
    profile.save()
    u = User.objects.create_user(email="m@t.local", password="x-Pass-12345", full_name="Manager", role=Role.MANAGER)
    client = APIClient()
    client.force_authenticate(u)
    return client


@pytest.fixture
def quote(c, db):
    client = Client.objects.create(name="Mr. Anguraj", phone="+919876543210")
    res = c.post(Q, {"client": client.pk, "venue": "Lotus Hall", "entries": [
        {"description": "Main backdrop", "rate": "57000"}, {"description": "Car decoration", "rate": None}, {"description": "Flex 8x8", "rate": "2000"},
    ]}, format="json")
    q = res.data
    c.post(f"{Q}{q['id']}/entries/{q['entries'][0]['id']}/image/", {"image": _jpeg()}, format="multipart")
    return q


def test_invoice_from_picked_rows_with_discount_gst_and_photos(c, quote):
    e = quote["entries"]
    res = c.post(f"{Q}{quote['id']}/invoice/", {"rows": [{"entry": e[0]["id"], "rate": "57000"}, {"entry": e[1]["id"], "rate": "8000"}], "discount": "5000"}, format="json")
    assert res.status_code == 201, res.data
    inv = res.data
    assert inv["from_rows"] and inv["status"] == "DRAFT"
    assert [i["description"] for i in inv["items"]] == ["Main backdrop", "Car decoration"]  # Flex left out
    assert D(inv["subtotal"]) == D("65000") and D(inv["discount_total"]) == D("5000") and D(inv["taxable_total"]) == D("60000")
    assert D(inv["cgst_total"]) == D("5400") and D(inv["sgst_total"]) == D("5400") and D(inv["total"]) == D("70800")
    source_photo = c.get(f"{Q}{quote['id']}/").data["entries"][0]["images"][0]
    billed_photo = inv["items"][0]["images"][0]
    assert billed_photo and source_photo and billed_photo != source_photo  # a copy, not the quotation's file
    assert Quotation.objects.get(pk=quote["id"]).status == "INVOICED"
    # One live invoice per quotation.
    assert c.post(f"{Q}{quote['id']}/invoice/", {"rows": [{"entry": e[2]["id"], "rate": "1"}]}, format="json").status_code == 400

    pdf = c.get(f"{I}{inv['id']}/pdf/")
    assert pdf.status_code == 200 and pdf["Content-Type"] == "application/pdf"
    from django.template.loader import render_to_string

    from apps.accounting import exports

    html = render_to_string("pdf/invoice.html", {**exports.invoice_context(Invoice.objects.get(pk=inv["id"])), "company": CompanyProfile.load()})
    assert "TAX INVOICE" in html and "Total amount" in html and "70800.00" in html and "CGST @ 9%" in html and "Lotus Hall" in html


def test_editing_a_draft_keeps_photos_and_changes_rows(c, quote):
    e = quote["entries"]
    inv = c.post(f"{Q}{quote['id']}/invoice/", {"rows": [{"entry": e[0]["id"], "rate": "57000"}]}, format="json").data
    photo = inv["items"][0]["images"][0]
    assert photo
    res = c.post(f"{I}{inv['id']}/rows/", {"rows": [{"entry": e[2]["id"], "rate": "2000"}, {"entry": e[0]["id"], "rate": "50000", "description": "Backdrop"}]}, format="json")
    assert res.status_code == 200, res.data
    items = res.data["items"]
    assert [(i["description"], i["rate"]) for i in items] == [("Flex 8x8", "2000.00"), ("Backdrop", "50000.00")]
    assert items[1]["images"][0] == photo  # same line kept, photo not copied again
    # The discount can't exceed the rows; nothing picked isn't an invoice.
    assert c.post(f"{I}{inv['id']}/rows/", {"rows": [{"entry": e[2]["id"], "rate": "2000"}], "discount": "3000"}, format="json").status_code == 400
    assert c.post(f"{I}{inv['id']}/rows/", {"rows": []}, format="json").status_code == 400
    # The ordinary line editor can't touch it.
    assert c.patch(f"{I}{inv['id']}/", {"notes": "x"}, format="json").status_code == 400


def test_manager_issues_and_records_a_payment(c, quote):
    e = quote["entries"]
    inv = c.post(f"{Q}{quote['id']}/invoice/", {"rows": [{"entry": e[2]["id"], "rate": "2000"}]}, format="json").data
    res = c.post(f"{I}{inv['id']}/issue/")
    assert res.status_code == 200, res.data
    assert res.data["number"] and D(res.data["total"]) == D("2360")
    from apps.accounting.models import Ledger

    cash = Ledger.objects.get(system_code="CASH")
    pay = c.post("/api/v1/accounts/receipts/", {"client": inv["client"], "date": res.data["invoice_date"], "amount": "1000", "mode": "CASH", "deposit_to": cash.pk,
                                                 "apply_to": [{"invoice": inv["id"], "amount": "1000"}]}, format="json")
    assert pay.status_code == 201, pay.data
    got = c.get(f"{I}{inv['id']}/").data
    assert got["status"] == "PARTIALLY_PAID" and D(got["balance_due"]) == D("1360")


def test_deleting_a_draft_frees_the_quotation(c, quote):
    e = quote["entries"]
    inv = c.post(f"{Q}{quote['id']}/invoice/", {"rows": [{"entry": e[0]["id"], "rate": "1"}]}, format="json").data
    assert c.delete(f"{I}{inv['id']}/").status_code == 204
    assert Quotation.objects.get(pk=quote["id"]).status != "INVOICED"


def test_photos_are_picked_per_row(c, quote):
    e = quote["entries"]
    c.post(f"{Q}{quote['id']}/entries/{e[0]['id']}/image/", {"image": _jpeg(), "slot": "2"}, format="multipart")
    # Bill only the second photo of row 1.
    inv = c.post(f"{Q}{quote['id']}/invoice/", {"rows": [{"entry": e[0]["id"], "rate": "100", "photos": [2]}]}, format="json").data
    images = inv["items"][0]["images"]
    assert [bool(u) for u in images] == [False, True, False]
    # Switch to the first photo only: the second is dropped, the first copied in.
    res = c.post(f"{I}{inv['id']}/rows/", {"rows": [{"entry": e[0]["id"], "rate": "100", "photos": [1]}]}, format="json")
    assert [bool(u) for u in res.data["items"][0]["images"]] == [True, False, False]
    # No photos at all is allowed (the description prints alone); left out means all of them.
    res = c.post(f"{I}{inv['id']}/rows/", {"rows": [{"entry": e[0]["id"], "rate": "100", "photos": []}]}, format="json")
    assert not any(res.data["items"][0]["images"])
    res = c.post(f"{I}{inv['id']}/rows/", {"rows": [{"entry": e[0]["id"], "rate": "100"}]}, format="json")
    assert [bool(u) for u in res.data["items"][0]["images"]] == [True, True, False]
