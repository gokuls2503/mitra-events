"""Gives two live services the clean web addresses Google should rank.

Only services still on the old address are changed, and only when the new address is free,
so running this on a database that already has the clean addresses does nothing.
The old addresses keep working through 301 redirects in the nginx config (deploy.sh).
"""

from django.db import migrations

RENAMES = {
    "wedding": "wedding-decoration",
    "housewarminggriha-pravesham": "housewarming-griha-pravesham",
}
NAME_FIXES = {"Housewarming(Griha Pravesham)": "Housewarming (Griha Pravesham)"}


def clean(apps, schema_editor):
    Service = apps.get_model("website", "Service")
    for old, new in RENAMES.items():
        if not Service.objects.filter(slug=new).exists():
            Service.objects.filter(slug=old).update(slug=new)
    for old, new in NAME_FIXES.items():
        Service.objects.filter(name=old).update(name=new)


def restore(apps, schema_editor):
    Service = apps.get_model("website", "Service")
    for old, new in RENAMES.items():
        if not Service.objects.filter(slug=old).exists():
            Service.objects.filter(slug=new).update(slug=old)


class Migration(migrations.Migration):
    dependencies = [("website", "0019_text_length_limits")]
    operations = [migrations.RunPython(clean, restore)]
