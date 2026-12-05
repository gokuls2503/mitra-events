from collections import Counter, defaultdict

from django.db import migrations


def fill_venues(apps, schema_editor):
    """One saved hall for every distinct venue already typed on a lead (spelling as most often typed)."""
    Lead = apps.get_model("crm", "Lead")
    Venue = apps.get_model("crm", "Venue")
    spellings = defaultdict(Counter)
    for raw in Lead.objects.exclude(venue="").values_list("venue", flat=True):
        name = " ".join(raw.split())
        if name:
            spellings[name.lower()][name] += 1
    existing = {n.lower() for n in Venue.objects.values_list("name", flat=True)}
    Venue.objects.bulk_create(
        [Venue(name=counts.most_common(1)[0][0][:200]) for key, counts in spellings.items() if key not in existing]
    )


class Migration(migrations.Migration):
    dependencies = [("crm", "0019_venues")]
    operations = [migrations.RunPython(fill_venues, migrations.RunPython.noop)]
