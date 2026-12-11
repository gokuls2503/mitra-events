import io

import pytest
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.management import call_command
from PIL import Image

from apps.core.images import VARIANT_WIDTHS, variant_name
from apps.website.models import GalleryImage, Service, SiteSettings


@pytest.fixture(autouse=True)
def media_root(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


def jpeg(size=(2400, 1600)):
    buf = io.BytesIO()
    Image.new("RGB", size, "purple").save(buf, "JPEG")
    return ContentFile(buf.getvalue(), name="stage.jpg")


def variants_of(name):
    return [variant_name(name, w) for w in VARIANT_WIDTHS]


@pytest.mark.django_db
class TestPhotoVariants:
    def test_service_photo_gets_webp_copies_by_width(self):
        service = Service(name="Wedding", category="WEDDING", short_description="x")
        service.cover_image.save("stage.jpg", jpeg(), save=False)
        service.save()
        for width, name in zip(VARIANT_WIDTHS, variants_of(service.cover_image.name)):
            assert default_storage.exists(name)
            with default_storage.open(name) as f:
                img = Image.open(f)
                assert img.format == "WEBP" and img.width == width

    def test_small_photo_is_never_enlarged(self):
        service = Service(name="Puja", category="WEDDING", short_description="x")
        service.cover_image.save("small.jpg", jpeg((500, 300)), save=False)
        service.save()
        for name in variants_of(service.cover_image.name):
            with default_storage.open(name) as f:
                assert Image.open(f).width == 500

    def test_gallery_copies_are_made_from_the_watermarked_photo(self):
        item = GalleryImage(category="WEDDING", image=jpeg())  # a new upload, as the admin sends it
        item.save()
        assert item.has_logo
        for name in variants_of(item.image.name):
            with default_storage.open(name) as f:
                lo, hi = Image.open(f).convert("L").getextrema()
            assert hi - lo > 20  # the plain purple photo now carries the stamp, so the copy isn't one flat colour

    def test_site_settings_banner(self):
        site = SiteSettings.load() if hasattr(SiteSettings, "load") else SiteSettings.objects.create()
        site.hero_image.save("hero.jpg", jpeg(), save=True)
        assert all(default_storage.exists(n) for n in variants_of(site.hero_image.name))

    def test_command_fills_in_missing_copies_and_is_repeatable(self):
        service = Service(name="Wedding", category="WEDDING", short_description="x")
        service.cover_image.save("stage.jpg", jpeg(), save=False)
        service.save()
        for name in variants_of(service.cover_image.name):
            default_storage.delete(name)
        call_command("make_photo_variants")
        assert all(default_storage.exists(n) for n in variants_of(service.cover_image.name))
        call_command("make_photo_variants")  # nothing left to do, no error

    def test_a_broken_file_does_not_block_saving(self):
        service = Service(name="Wedding", category="WEDDING", short_description="x")
        service.cover_image.save("broken.jpg", ContentFile(b"not an image", name="broken.jpg"), save=False)
        service.save()  # the copy fails quietly; nginx serves the original
        assert Service.objects.filter(pk=service.pk).exists()
