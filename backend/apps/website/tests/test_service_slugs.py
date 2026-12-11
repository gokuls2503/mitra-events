import importlib

import pytest
from django.apps import apps as django_apps

from apps.website.models import Service

migration = importlib.import_module("apps.website.migrations.0020_clean_service_slugs")


def make(slug, name):
    return Service.objects.create(slug=slug, name=name, category="WEDDING", short_description="x")


@pytest.mark.django_db
class TestCleanServiceSlugs:
    def test_renames_old_addresses_and_fixes_name(self):
        wedding = make("wedding", "Wedding")
        house = make("housewarminggriha-pravesham", "Housewarming(Griha Pravesham)")
        other = make("corporate-events", "Corporate Events")
        migration.clean(django_apps, None)
        wedding.refresh_from_db(), house.refresh_from_db(), other.refresh_from_db()
        assert wedding.slug == "wedding-decoration"
        assert house.slug == "housewarming-griha-pravesham"
        assert house.name == "Housewarming (Griha Pravesham)"
        assert other.slug == "corporate-events"

    def test_leaves_clean_database_alone(self):
        make("wedding-decoration", "Wedding Decoration")
        old = make("wedding", "Wedding (old copy)")
        migration.clean(django_apps, None)
        old.refresh_from_db()
        assert old.slug == "wedding"  # new address already taken, so nothing is overwritten
        assert Service.objects.filter(slug="wedding-decoration").count() == 1

    def test_new_address_is_served(self, client):
        make("wedding", "Wedding")
        migration.clean(django_apps, None)
        assert client.get("/api/v1/website/services/wedding-decoration/").status_code == 200
        assert client.get("/api/v1/website/services/wedding/").status_code == 404
