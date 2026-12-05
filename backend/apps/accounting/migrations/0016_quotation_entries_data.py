"""Moves every quotation to the new layout and presets the company's "From" details.

* Each quotation's photos become rows of their own (regular photos first, then garland photos
  under a "Garland" description), followed by one row per old line: its description and its
  amount before GST (blank when it had none). The old lines and photos are left in place.
* The quotation's venue is copied from its event, else its lead.
* Company details left blank are filled from the printed letterpad.
"""

from django.db import migrations

LETTERPAD = {
    "gstin": "33AULPG4138N1ZE",
    "phone": "+91 98946 06292",
    "alt_phone": "+91 94457 42696",
    "address": "#1/585, Cochin Bypass, Near Karpagam University, Coimbatore - 641021",
}


def forwards(apps, schema_editor):
    Quotation = apps.get_model("accounting", "Quotation")
    QuotationEntry = apps.get_model("accounting", "QuotationEntry")
    CompanyProfile = apps.get_model("accounting", "CompanyProfile")

    profile, _ = CompanyProfile.objects.get_or_create(pk=1)
    changed = [field for field, value in LETTERPAD.items() if not getattr(profile, field)]
    for field in changed:
        setattr(profile, field, LETTERPAD[field])
    if changed:
        profile.save(update_fields=changed)

    for q in Quotation.objects.all():
        if not q.venue:
            source = q.booking if q.booking_id else q.lead if q.lead_id else None
            if source is not None and source.venue:
                q.venue = source.venue[:200]
                q.save(update_fields=["venue"])
        if QuotationEntry.objects.filter(quotation=q).exists():
            continue
        rows = []
        images = list(q.images.order_by("created_at", "id"))
        for img in [i for i in images if i.kind != "garland"] + [i for i in images if i.kind == "garland"]:
            rows.append({"image": img.image.name, "description": "Garland" if img.kind == "garland" else ""})
        for item in q.items.order_by("order", "id"):
            rows.append({"description": item.description, "rate": item.taxable_amount or None})
        QuotationEntry.objects.bulk_create(QuotationEntry(quotation=q, order=n, **row) for n, row in enumerate(rows))


class Migration(migrations.Migration):
    dependencies = [("accounting", "0015_quotation_entries")]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
