"""Makes the smaller WebP copies for website photos that don't have them yet. Safe to run again."""

from django.apps import apps
from django.core.management.base import BaseCommand

from apps.core.images import ensure_variants
from apps.website.signals import image_fields


class Command(BaseCommand):
    help = "Create missing WebP copies (640/1280/1920 px wide) of every public website photo."

    def handle(self, *args, **options):
        made = failed = 0
        for model in apps.get_app_config("website").get_models():
            fields = image_fields(model)
            if not fields:
                continue
            for item in model.objects.all():
                for field in fields:
                    file = getattr(item, field)
                    try:
                        made += ensure_variants(file)
                    except Exception as exc:
                        failed += 1
                        self.stderr.write(f"Skipped {file.name}: {exc}")
        self.stdout.write(self.style.SUCCESS(f"Made copies for {made} photo(s); {failed} failed."))
