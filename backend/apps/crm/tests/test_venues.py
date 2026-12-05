"""Venues: halls that refer clients, with their hall-referral enquiries (total, won, lost)."""

import datetime

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import Role, User
from apps.crm import services
from apps.crm.models import Lead, Venue

pytestmark = pytest.mark.django_db
REF = Lead.Source.HALL_REFERRAL


def user(role, name):
    return User.objects.create_user(email=f"{name}@t.local", password="x-Pass-12345", full_name=name.title(), role=role)


def api(u):
    c = APIClient()
    c.force_authenticate(u)
    return c


@pytest.fixture
def people():
    return {"manager": user(Role.MANAGER, "manager"), "staff": user(Role.STAFF, "staff"), "accountant": user(Role.ACCOUNTANT, "acct")}


def lead(name, venue, status=Lead.Status.NEW, source=REF, owner=None, n=[0]):
    n[0] += 1
    return Lead.objects.create(
        name=name, phone=f"+9198000{n[0]:05d}", venue=venue, status=status, source=source, assigned_to=owner,
        lost_reason="Budget" if status == Lead.Status.LOST else "",
    )


def row(c, name):
    return next(r for r in c.get("/api/v1/crm/venues/").data["results"] if r["name"] == name)


def test_counts_only_hall_referrals_as_total_won_lost(people):
    c = api(people["manager"])
    res = c.post("/api/v1/crm/venues/", {"name": "  Sri  Krishna Hall ", "incharge_name": "Murali", "incharge_phone": "0422 2345678", "place": "RS Puram"}, format="json")
    assert res.status_code == 201, res.data
    assert res.data["name"] == "Sri Krishna Hall" and res.data["incharge_phone"] == "0422 2345678"
    lead("Open", "Sri Krishna Hall")
    lead("Won", " sri krishna hall ", Lead.Status.WON)
    lead("Lost", "SRI KRISHNA HALL", Lead.Status.LOST)
    lead("Walk-in", "Sri Krishna Hall", source=Lead.Source.WALK_IN)  # same hall, not a referral: left out
    r = row(c, "Sri Krishna Hall")
    assert (r["lead_count"], r["won_count"], r["lost_count"]) == (3, 1, 1)
    names = sorted(l["name"] for l in c.get(f"/api/v1/crm/venues/{r['id']}/leads/").data)
    assert names == ["Lost", "Open", "Won"]


def test_leads_do_not_create_halls(people):
    """Halls are entered under Venues first; a lead's venue never adds one by itself."""
    c = api(people["manager"])
    res = c.post(
        "/api/v1/crm/leads/",
        {"name": "Kavya", "phone": "+919800099901", "event_types": ["WEDDING"], "venue": "  Codissia   Hall ", "source": "HALL_REFERRAL"},
        format="json",
    )
    assert res.status_code == 201, res.data
    assert res.data["venue"] == "Codissia Hall"
    assert not Venue.objects.exists()
    # Once the hall is saved, the lead counts there.
    Venue.objects.create(name="Codissia Hall")
    assert row(c, "Codissia Hall")["lead_count"] == 1


def test_won_referral_shows_its_booking(people):
    c = api(people["manager"])
    Venue.objects.create(name="Lotus Hall")
    won = lead("Ref won", "Lotus Hall")
    services.convert_to_booking(won, user=people["manager"], client_data={}, title="Wedding", event_type="WEDDING", event_date=datetime.date.today(), venue="Lotus Hall")
    r = row(c, "Lotus Hall")
    assert (r["lead_count"], r["won_count"]) == (1, 1)
    leads = c.get(f"/api/v1/crm/venues/{r['id']}/leads/").data
    assert leads[0]["booking"]["number"]


def test_duplicate_names_and_bad_numbers(people):
    c = api(people["manager"])
    Venue.objects.create(name="Rose Hall")
    res = c.post("/api/v1/crm/venues/", {"name": "ROSE HALL"}, format="json")
    assert res.status_code == 400 and "already exists" in str(res.data["name"])
    res = c.post("/api/v1/crm/venues/", {"name": "Lotus Hall", "incharge_phone": "12345"}, format="json")
    assert res.status_code == 400 and "incharge_phone" in res.data


def test_staff_count_only_their_leads_and_roles(people):
    Venue.objects.create(name="Palace")
    lead("Mine", "Palace", owner=people["staff"])
    lead("Theirs", "Palace", owner=people["manager"])
    v = Venue.objects.get(name="Palace")
    staff = api(people["staff"])
    assert row(staff, "Palace")["lead_count"] == 1
    assert staff.post("/api/v1/crm/venues/", {"name": "Staff Hall"}, format="json").status_code == 201
    assert staff.delete(f"/api/v1/crm/venues/{v.pk}/").status_code == 403
    acct = api(people["accountant"])
    assert acct.get("/api/v1/crm/venues/").status_code == 200
    assert acct.post("/api/v1/crm/venues/", {"name": "X"}, format="json").status_code == 403
    assert api(people["manager"]).delete(f"/api/v1/crm/venues/{v.pk}/").status_code == 204


def test_blank_venue_adds_nothing(people):
    lead("No venue", "")
    assert not Venue.objects.exists()
