from django.db import migrations


def drop_non_referral_halls(apps, schema_editor):
    """Venues now track hall referrals only. Remove the halls 0020 added from ordinary leads,
    but never one someone has filled in (in-charge, number, place or notes) or that has referrals."""
    Lead = apps.get_model("crm", "Lead")
    Venue = apps.get_model("crm", "Venue")
    referred = {
        " ".join(v.split()).lower()
        for v in Lead.objects.filter(source="HALL_REFERRAL").exclude(venue="").values_list("venue", flat=True)
    }
    for venue in Venue.objects.filter(incharge_name="", incharge_phone="", place="", notes="", created_by__isnull=True):
        if venue.name.lower() not in referred:
            venue.delete()
    # Halls named on hall-referral leads that aren't saved yet.
    existing = {n.lower() for n in Venue.objects.values_list("name", flat=True)}
    for key in sorted(referred - existing):
        raw = next(v for v in Lead.objects.filter(source="HALL_REFERRAL").values_list("venue", flat=True) if " ".join(v.split()).lower() == key)
        Venue.objects.create(name=" ".join(raw.split())[:200])


class Migration(migrations.Migration):
    dependencies = [("crm", "0020_venues_from_leads")]
    operations = [migrations.RunPython(drop_non_referral_halls, migrations.RunPython.noop)]
