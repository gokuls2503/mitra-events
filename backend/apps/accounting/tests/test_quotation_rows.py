"""The quotation layout: From (company) / To (client), venue and event, then any number of rows
(photo + description + optional rate), with no total printed."""

from decimal import Decimal as D

import pytest
from rest_framework.test import APIClient

from apps.accounting.models import CompanyProfile, Quotation
from apps.accounting.tests.test_accounting import _jpeg
from apps.accounts.models import Role, User
from apps.crm.models import Client, Lead

URL = "/api/v1/accounts/quotations/"


@pytest.fixture
def c(db, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    u = User.objects.create_user(email="m@t.local", password="x-Pass-12345", full_name="Manager", role=Role.MANAGER)
    client = APIClient()
    client.force_authenticate(u)
    return client


@pytest.fixture
def kavya(db):
    return Client.objects.create(name="Mr. Anguraj", phone="+919876543210", address="RS Puram, Coimbatore")


def rows(*descs):
    return [{"description": d, "rate": r} for d, r in descs]


def test_rows_save_in_order_with_optional_rates(c, kavya):
    res = c.post(URL, {"client": kavya.pk, "venue": " Sri Karuparayan Mahal ", "entries": rows(("Main backdrop", "57000"), ("Car decoration", None))}, format="json")
    assert res.status_code == 201, res.data
    assert [(e["description"], e["rate"]) for e in res.data["entries"]] == [("Main backdrop", "57000.00"), ("Car decoration", None)]
    assert res.data["venue"] == "Sri Karuparayan Mahal"
    q = Quotation.objects.get()
    assert q.total == D("57000") and q.cgst_total == 0  # kept for lists only; never printed


def test_editing_keeps_rows_by_id_and_drops_missing_ones(c, kavya):
    res = c.post(URL, {"client": kavya.pk, "entries": rows(("A", "100"), ("B", "200"), ("C", None))}, format="json")
    a, b, _c = res.data["entries"]
    res = c.patch(f"{URL}{res.data['id']}/", {"entries": [{"id": b["id"], "description": "B2", "rate": "250"}, {"id": a["id"], "description": "A"}, {"description": "New"}]}, format="json")
    assert res.status_code == 200, res.data
    assert [(e["id"] == b["id"], e["description"]) for e in res.data["entries"][:1]] == [(True, "B2")]
    assert [e["description"] for e in res.data["entries"]] == ["B2", "A", "New"]
    assert Quotation.objects.get().entries.count() == 3


def test_needs_a_row_and_rejects_a_row_from_elsewhere(c, kavya):
    assert c.post(URL, {"client": kavya.pk, "entries": []}, format="json").status_code == 400
    assert c.post(URL, {"client": kavya.pk}, format="json").status_code == 400
    res = c.post(URL, {"client": kavya.pk, "entries": rows(("A", "1"))}, format="json")
    assert c.patch(f"{URL}{res.data['id']}/", {"entries": [{"id": 999999, "description": "x"}]}, format="json").status_code == 400
    assert c.post(URL, {"client": kavya.pk, "entries": rows(("A", "-5"))}, format="json").status_code == 400


def test_row_photo_upload_remove_and_pdf(c, kavya):
    res = c.post(URL, {"client": kavya.pk, "venue": "Lotus Hall", "event_types": ["WEDDING"], "entries": rows(("Main backdrop", "57000"), ("Flex 8x8", None))}, format="json")
    qid, entry = res.data["id"], res.data["entries"][0]
    up = c.post(f"{URL}{qid}/entries/{entry['id']}/image/", {"image": _jpeg()}, format="multipart")
    assert up.status_code == 200, up.data
    assert up.data["image"]
    got = c.get(f"{URL}{qid}/").data["entries"][0]
    assert got["image"]
    pdf = c.get(f"{URL}{qid}/pdf/")
    assert pdf.status_code == 200 and pdf["Content-Type"] == "application/pdf"
    # Saving without clear_image keeps the photo; clear_image drops it.
    c.patch(f"{URL}{qid}/", {"entries": [{"id": entry["id"], "description": "Main backdrop", "rate": "57000"}]}, format="json")
    assert c.get(f"{URL}{qid}/").data["entries"][0]["image"]
    c.patch(f"{URL}{qid}/", {"entries": [{"id": entry["id"], "description": "Main backdrop", "clear_image": True}]}, format="json")
    assert c.get(f"{URL}{qid}/").data["entries"][0]["image"] is None
    bad = c.post(f"{URL}{qid}/entries/{entry['id']}/image/", {"image": _jpeg("x.txt").__class__("x.txt", b"nope", "text/plain")}, format="multipart")
    assert bad.status_code == 400


def test_pdf_shows_from_to_venue_and_no_total(c, kavya):
    from apps.accounting import exports

    profile = CompanyProfile.load()
    profile.phone, profile.alt_phone, profile.gstin, profile.address = "+91 98946 06292", "+91 94457 42696", "33AULPG4138N1ZE", "Cochin Bypass"
    profile.save()
    res = c.post(URL, {"client": kavya.pk, "venue": "Lotus Hall", "entries": rows(("Main backdrop", "57000"))}, format="json")
    ctx = exports.quotation_context(Quotation.objects.get(pk=res.data["id"]))
    assert ctx["from_phones"] == "9894606292 | 9445742696"
    assert ctx["party_name"] == "Mr. Anguraj" and ctx["venue"] == "Lotus Hall"
    from django.template.loader import render_to_string

    html = render_to_string("pdf/quotation.html", {**ctx, "company": profile})
    assert "FROM" in html and "TO" in html and "Lotus Hall" in html and "57000.00" in html
    assert "Total" not in html and "GST @" not in html


def test_from_a_lead_takes_its_venue(c, db):
    lead = Lead.objects.create(name="Priya", phone="+919800011122", venue="Codissia Hall")
    res = c.post(URL, {"lead": lead.pk, "entries": rows(("Stage", "1000"))}, format="json")
    assert res.status_code == 201, res.data
    assert res.data["venue"] == "Codissia Hall"


def test_new_layout_quotation_is_not_turned_into_an_invoice(c, kavya):
    res = c.post(URL, {"client": kavya.pk, "entries": rows(("Stage", "1000"))}, format="json")
    res = c.post(f"{URL}{res.data['id']}/convert/")
    assert res.status_code == 400 and "can't be turned into an invoice" in str(res.data)


def test_company_second_phone(c, db):
    owner = User.objects.create_user(email="o2@t.local", password="x-Pass-12345", full_name="Owner", role=Role.OWNER)
    oc = APIClient()
    oc.force_authenticate(owner)
    res = oc.patch("/api/v1/accounts/settings/", {"alt_phone": "9445742696"}, format="json")
    assert res.status_code == 200 and res.data["alt_phone"] == "+91 94457 42696"
    assert oc.patch("/api/v1/accounts/settings/", {"alt_phone": "123"}, format="json").status_code == 400


def test_a_row_takes_up_to_three_photos_and_the_first_row_prints_larger(c, kavya):
    from django.template.loader import render_to_string

    from apps.accounting import exports

    res = c.post(URL, {"client": kavya.pk, "entries": rows(("Main backdrop", "57000"), ("Entrance", None))}, format="json")
    qid, first, second = res.data["id"], *res.data["entries"]
    assert first["images"] == [None, None, None]
    for slot in ("1", "2", "3"):
        assert c.post(f"{URL}{qid}/entries/{first['id']}/image/", {"image": _jpeg(), "slot": slot}, format="multipart").status_code == 200
    assert c.post(f"{URL}{qid}/entries/{first['id']}/image/", {"image": _jpeg(), "slot": "4"}, format="multipart").status_code == 400
    c.post(f"{URL}{qid}/entries/{second['id']}/image/", {"image": _jpeg(), "slot": "2"}, format="multipart")
    got = c.get(f"{URL}{qid}/").data["entries"]
    assert all(got[0]["images"]) and [bool(u) for u in got[1]["images"]] == [False, True, False]

    html = render_to_string("pdf/quotation.html", exports.quotation_context(Quotation.objects.get(pk=qid)) | {"company": CompanyProfile.load()})
    assert 'class="photos n3 lead"' in html and 'class="photos n1"' in html

    # Removing one slot on save keeps the others.
    c.patch(f"{URL}{qid}/", {"entries": [{"id": first["id"], "description": "Main backdrop", "clear_images": [2]}, {"id": second["id"], "description": "Entrance"}]}, format="json")
    assert [bool(u) for u in c.get(f"{URL}{qid}/").data["entries"][0]["images"]] == [True, False, True]
    assert c.delete(f"{URL}{qid}/entries/{first['id']}/image/?slot=3").status_code == 204
    assert [bool(u) for u in c.get(f"{URL}{qid}/").data["entries"][0]["images"]] == [True, False, False]


def test_owner_sets_the_printed_photo_size_and_it_shrinks_to_fit(c, kavya):
    from apps.accounting import exports

    owner = User.objects.create_user(email="o3@t.local", password="x-Pass-12345", full_name="Owner", role=Role.OWNER)
    oc = APIClient()
    oc.force_authenticate(owner)
    res = oc.post(URL, {"client": kavya.pk, "entries": [{"description": "Stage", "photo_width": "12", "photo_height": "8"}]}, format="json")
    assert res.status_code == 201, res.data
    qid, entry = res.data["id"], res.data["entries"][0]
    assert (entry["photo_width"], entry["photo_height"]) == ("12.0", "8.0")
    # Width and height go together, and must fit the page.
    assert oc.patch(f"{URL}{qid}/", {"entries": [{"id": entry["id"], "description": "Stage", "photo_width": "12"}]}, format="json").status_code == 400
    assert oc.patch(f"{URL}{qid}/", {"entries": [{"id": entry["id"], "description": "Stage", "photo_width": "30", "photo_height": "8"}]}, format="json").status_code == 400

    e = Quotation.objects.get(pk=qid).entries.get()
    assert exports.photo_style(e, 1) == "width: 12.00cm; height: 8.00cm;"
    assert exports.photo_style(e, 3) == "width: 5.53cm; height: 3.69cm;"  # three at 12 cm don't fit: shrunk, same shape
    e.photo_width = e.photo_height = None
    assert exports.photo_style(e, 2) == ""

    # A manager's save keeps the owner's size.
    c.patch(f"{URL}{qid}/", {"entries": [{"id": entry["id"], "description": "Stage 2", "photo_width": "3", "photo_height": "3"}]}, format="json")
    e = Quotation.objects.get(pk=qid).entries.get()
    assert (e.description, e.photo_width, e.photo_height) == ("Stage 2", D("12.0"), D("8.0"))


def test_the_image_width_decides_how_many_photos_fit_in_one_line(c, kavya):
    from apps.accounting.models import QuotationEntry

    assert [QuotationEntry.photos_that_fit(w) for w in (None, D("17"), D("9.9"), D("8.5"), D("5.6"), D("1"))] == [3, 1, 1, 2, 3, 3]
    owner = User.objects.create_user(email="o4@t.local", password="x-Pass-12345", full_name="Owner", role=Role.OWNER)
    oc = APIClient()
    oc.force_authenticate(owner)
    res = oc.post(URL, {"client": kavya.pk, "entries": [{"description": "Stage"}]}, format="json")
    qid, entry = res.data["id"], res.data["entries"][0]
    for slot in ("1", "2"):
        oc.post(f"{URL}{qid}/entries/{entry['id']}/image/", {"image": _jpeg(), "slot": slot}, format="multipart")
    # Two photos can't take a 9.9 cm width...
    bad = oc.patch(f"{URL}{qid}/", {"entries": [{"id": entry["id"], "description": "Stage", "photo_width": "9.9", "photo_height": "6"}]}, format="json")
    assert bad.status_code == 400 and "only 1 photo fits" in str(bad.data)
    # ...but 8.5 cm takes two, and a third photo is refused.
    assert oc.patch(f"{URL}{qid}/", {"entries": [{"id": entry["id"], "description": "Stage", "photo_width": "8.5", "photo_height": "6"}]}, format="json").status_code == 200
    third = oc.post(f"{URL}{qid}/entries/{entry['id']}/image/", {"image": _jpeg(), "slot": "3"}, format="multipart")
    assert third.status_code == 400
    # Replacing a photo already there is fine.
    assert oc.post(f"{URL}{qid}/entries/{entry['id']}/image/", {"image": _jpeg(), "slot": "2"}, format="multipart").status_code == 200
