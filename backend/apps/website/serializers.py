import os
import re

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import models as dj_models
from django.utils import timezone
from rest_framework import serializers

from apps.core.choices import EventType
from apps.core.fields import CleanImageField, IndianPhoneField
from apps.core.validators import normalize_indian_phone, validate_image_size
from apps.crm.models import Lead

from .models import (
    EstimatorAddon,
    EstimatorEventType,
    Faq,
    GalleryCategory,
    GalleryImage,
    Package,
    Service,
    ServiceImage,
    SiteSettings,
    Testimonial,
)


MAX_LIST_ITEMS = 50
MAX_LIST_ITEM_LENGTH = 300


def _string_list(value):
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise serializers.ValidationError("Must be a list of text items.")
    items = [v.strip() for v in value if v.strip()]
    if len(items) > MAX_LIST_ITEMS:
        raise serializers.ValidationError(f"Keep this to {MAX_LIST_ITEMS} items or fewer.")
    if any(len(v) > MAX_LIST_ITEM_LENGTH for v in items):
        raise serializers.ValidationError(f"Each item must be {MAX_LIST_ITEM_LENGTH} characters or fewer.")
    return items


class ImageFieldsMixin:
    """Every ImageField on these models is exposed as a relative URL."""

    serializer_field_mapping = {
        **serializers.ModelSerializer.serializer_field_mapping,
        dj_models.ImageField: CleanImageField,
    }


# --- Public (read-only) ----------------------------------------------------


class PublicSettingsSerializer(ImageFieldsMixin, serializers.ModelSerializer):
    class Meta:
        model = SiteSettings
        exclude = ["id", "created_at", "updated_at"]


class ServiceImageSerializer(ImageFieldsMixin, serializers.ModelSerializer):
    class Meta:
        model = ServiceImage
        fields = ["id", "image", "caption"]


class PublicServiceSerializer(ImageFieldsMixin, serializers.ModelSerializer):
    category_label = serializers.CharField(source="get_category_display", read_only=True)
    images = ServiceImageSerializer(many=True, read_only=True)

    class Meta:
        model = Service
        fields = [
            "slug",
            "name",
            "category",
            "category_label",
            "short_description",
            "description",
            "highlights",
            "keywords",
            "details",
            "policies",
            "payment_terms",
            "cover_image",
            "images",
            "starting_price",
            "is_featured",
            "seo_title",
            "seo_description",
            "updated_at",
        ]


class PublicPackageSerializer(serializers.ModelSerializer):
    event_type_label = serializers.CharField(source="get_event_type_display", read_only=True)

    class Meta:
        model = Package
        fields = [
            "slug",
            "name",
            "tagline",
            "event_type",
            "event_type_label",
            "price",
            "price_note",
            "inclusions",
            "is_popular",
        ]


# Names phones, cameras and drones give photos, e.g. "IMG_2041", "DJI_20261024_114509_293", "WhatsApp Image 2026-11-05 at 12.55.54", "20230708_104512".
CAMERA_FILE_NAME = re.compile(r"^(img|dsc|dcim|pxl|vid|mvimg|dji|gopr|whatsapp image|screenshot|photo|image)(?=[\W_\d]|$)|^[\d\W_]+$", re.IGNORECASE)


def is_camera_file_name(text: str) -> bool:
    return bool(CAMERA_FILE_NAME.match(text.strip()))


def generated_alt_text(category: str, city: str) -> str:
    """Image description for a photo without one, e.g. "Wedding decoration in Coimbatore by Mitra Events".
    A trailing number in the folder name ("Wedding 1") is left out."""
    kind = re.sub(r"\s*\d+$", "", category or "").strip() or "Event"
    what = kind if re.search(r"decor|stage|event", kind, re.I) else f"{kind} decoration"
    return f"{what} in {city or 'Coimbatore'} by Mitra Events"


class PublicGalleryListSerializer(serializers.ListSerializer):
    """Photos sharing a generated description are numbered ("…, photo 2") so each one is unique for Google Images."""

    def to_representation(self, data):
        rows = super().to_representation(data)
        same: dict[str, list] = {}
        for row in rows:
            if row.pop("_generated_alt", False):
                same.setdefault(row["alt_text"], []).append(row)
        for group in same.values():
            if len(group) > 1:
                for n, row in enumerate(group, 1):
                    row["alt_text"] = f"{row['alt_text']}, photo {n}"
        return rows


class PublicGallerySerializer(ImageFieldsMixin, serializers.ModelSerializer):
    category_label = serializers.CharField(source="get_category_display", read_only=True)
    gallery_category_name = serializers.CharField(source="gallery_category.name", read_only=True, default=None)

    class Meta:
        model = GalleryImage
        fields = ["id", "image", "category", "category_label", "gallery_category", "gallery_category_name", "caption", "alt_text", "is_featured"]
        list_serializer_class = PublicGalleryListSerializer

    def to_representation(self, instance):
        # Photos are named after their file on upload; visitors and Google get a real description instead.
        data = super().to_representation(instance)
        if is_camera_file_name(data["caption"]):
            data["caption"] = ""
        if not data["alt_text"] or is_camera_file_name(data["alt_text"]):
            data["alt_text"] = generated_alt_text(data["gallery_category_name"] or data["category_label"], self.context.get("city", ""))
            if isinstance(self.parent, PublicGalleryListSerializer):
                data["_generated_alt"] = True  # numbered, then removed, by the list
        return data


class PublicGalleryCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = GalleryCategory
        fields = ["id", "name"]


class PublicTestimonialSerializer(ImageFieldsMixin, serializers.ModelSerializer):
    event_type_label = serializers.CharField(source="get_event_type_display", read_only=True)

    class Meta:
        model = Testimonial
        fields = ["id", "client_name", "event_type", "event_type_label", "event_location", "quote", "rating", "photo", "is_featured"]


class PublicFaqSerializer(serializers.ModelSerializer):
    class Meta:
        model = Faq
        fields = ["id", "question", "answer"]


class EstimatorEventTypeSerializer(serializers.ModelSerializer):
    label = serializers.CharField(source="get_event_type_display", read_only=True)

    class Meta:
        model = EstimatorEventType
        fields = ["id", "event_type", "label", "description", "base_price", "rate_per_sqft", "min_sqft", "max_sqft", "is_active", "order"]

    def validate(self, attrs):
        lo = attrs.get("min_sqft", getattr(self.instance, "min_sqft", 0))
        hi = attrs.get("max_sqft", getattr(self.instance, "max_sqft", 0))
        if lo > hi:
            raise serializers.ValidationError({"max_sqft": "Largest stage must be at least the smallest."})
        return attrs


class EstimatorAddonSerializer(serializers.ModelSerializer):
    class Meta:
        model = EstimatorAddon
        fields = ["id", "name", "description", "pricing", "price", "is_active", "order"]


class EstimateRequestSerializer(serializers.Serializer):
    event_type = serializers.ChoiceField(choices=EventType.choices)
    width_ft = serializers.IntegerField(min_value=1, max_value=500)
    depth_ft = serializers.IntegerField(min_value=1, max_value=500)
    guests = serializers.IntegerField(min_value=0, max_value=100000, required=False, default=0)
    addons = serializers.ListField(child=serializers.IntegerField(), required=False, default=list, max_length=50)


class EnquirySerializer(serializers.ModelSerializer):
    """Public enquiry form. `website` is a honeypot: humans never see it."""

    website = serializers.CharField(required=False, allow_blank=True, write_only=True)
    service = serializers.SlugRelatedField(
        slug_field="slug", queryset=Service.objects.filter(is_published=True), required=False, allow_null=True
    )
    package = serializers.SlugRelatedField(
        slug_field="slug", queryset=Package.objects.filter(is_published=True), required=False, allow_null=True
    )
    estimate_input = EstimateRequestSerializer(required=False, write_only=True)

    class Meta:
        model = Lead
        fields = [
            "name",
            "phone",
            "email",
            "event_type",
            "event_date",
            "venue",
            "guest_count",
            "budget",
            "message",
            "service",
            "package",
            "source_page",
            "estimate_input",
            "website",
        ]
        extra_kwargs = {"name": {"min_length": 2}, "message": {"max_length": 2000}}

    def validate_phone(self, value):
        try:
            return normalize_indian_phone(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages[0])

    def validate_event_date(self, value):
        if value and value < timezone.localdate():
            raise serializers.ValidationError("Event date can't be in the past.")
        return value


# --- Admin (CMS) ----------------------------------------------------------


BANNER_FIELDS = {
    "hero_image",
    "about_hero_image",
    "services_hero_image",
    "gallery_hero_image",
    "contact_hero_image",
    "estimate_hero_image",
}


class CmsSettingsSerializer(ImageFieldsMixin, serializers.ModelSerializer):
    phone = IndianPhoneField(required=False, allow_blank=True, pretty=True, landline=True)
    phone_2 = IndianPhoneField(required=False, allow_blank=True, pretty=True, landline=True)
    # wa.me links need the number as digits with the country code: 919894606292.
    whatsapp = IndianPhoneField(required=False, allow_blank=True)

    class Meta:
        model = SiteSettings
        exclude = ["id", "created_at"]
        read_only_fields = ["updated_at"]
        extra_kwargs = {
            name: {"allow_null": True}
            for name in [
                "hero_image",
                "about_image",
                "about_hero_image",
                "services_hero_image",
                "gallery_hero_image",
                "contact_hero_image",
                "estimate_hero_image",
            ]
        }

    def validate_whatsapp(self, value):
        return value.lstrip("+")  # '+919894606292' → '919894606292'

    def to_internal_value(self, data):
        # The whole <iframe …> snippet from Google Maps is often pasted; keep just its link.
        raw = data.get("map_embed_url") if hasattr(data, "get") else None
        if isinstance(raw, str) and "<iframe" in raw.lower():
            found = re.search(r'src=["\']([^"\']+)["\']', raw)
            data = data.copy()
            data["map_embed_url"] = found.group(1) if found else raw
        return super().to_internal_value(data)

    def validate_map_embed_url(self, value):
        # The contact page may only frame Google Maps (site security policy), so anything else would show blank.
        if value and not re.match(r"https://(www\.google\.com/maps|maps\.google\.com/)", value):
            raise serializers.ValidationError("Paste the Google Maps embed link (Maps → Share → Embed a map).")
        return value

    def _social(self, value, domain, label):
        host = (re.match(r"https?://([^/]+)", value or "") or [None, ""])[1].lower()
        if value and not (host == domain or host.endswith("." + domain)):
            raise serializers.ValidationError(f"This should be a {label} link ({domain}).")
        return value

    def validate_instagram_url(self, value):
        return self._social(value, "instagram.com", "Instagram")

    def validate_facebook_url(self, value):
        return self._social(value, "facebook.com", "Facebook")

    def validate_youtube_url(self, value):
        if value and re.match(r"https?://(www\.)?youtu\.be/", value):
            return value
        return self._social(value, "youtube.com", "YouTube")

    def validate_banner_positions(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("Expected banner name → [x, y].")
        for field, point in value.items():
            if field not in BANNER_FIELDS:
                raise serializers.ValidationError(f"Unknown banner “{field}”.")
            if not (isinstance(point, list) and len(point) == 2 and all(isinstance(n, (int, float)) and 0 <= n <= 100 for n in point)):
                raise serializers.ValidationError("Each position is [x, y], two numbers from 0 to 100.")
        return {field: [round(point[0], 1), round(point[1], 1)] for field, point in value.items()}


class CmsServiceSerializer(ImageFieldsMixin, serializers.ModelSerializer):
    category_label = serializers.CharField(source="get_category_display", read_only=True)
    images = ServiceImageSerializer(many=True, read_only=True)

    class Meta:
        model = Service
        fields = "__all__"
        read_only_fields = ["created_at", "updated_at"]
        extra_kwargs = {"slug": {"required": False}, "cover_image": {"allow_null": True}}

    def validate_highlights(self, value):
        return _string_list(value)

    def validate_keywords(self, value):
        return _string_list(value)

    def validate_details(self, value):
        return _string_list(value)

    def validate_policies(self, value):
        return _string_list(value)

    def validate_payment_terms(self, value):
        return _string_list(value)


class CmsServiceImageSerializer(ImageFieldsMixin, serializers.ModelSerializer):
    class Meta:
        model = ServiceImage
        fields = ["id", "service", "image", "caption", "order"]


class CmsPackageSerializer(serializers.ModelSerializer):
    event_type_label = serializers.CharField(source="get_event_type_display", read_only=True)

    class Meta:
        model = Package
        fields = "__all__"
        read_only_fields = ["created_at", "updated_at"]
        extra_kwargs = {"slug": {"required": False}}

    def validate_inclusions(self, value):
        return _string_list(value)


class CmsGalleryCategorySerializer(serializers.ModelSerializer):
    image_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = GalleryCategory
        fields = ["id", "name", "order", "image_count"]
        read_only_fields = ["order"]
        extra_kwargs = {"name": {"error_messages": {"blank": "Enter a category name."}}}

    def validate_name(self, value):
        value = " ".join(value.split())
        if value.lower() in GalleryCategory.RESERVED_NAMES:
            raise serializers.ValidationError(f"“{value}” is a reserved name. Pick another one.")
        clash = GalleryCategory.objects.filter(name__iexact=value).exclude(pk=getattr(self.instance, "pk", None)).first()
        if clash:
            raise serializers.ValidationError(f"A category named “{clash.name}” already exists.")
        return value


class CmsGallerySerializer(ImageFieldsMixin, serializers.ModelSerializer):
    # Checked here, re-saved (and cleaned) once by the watermark step in GalleryImage.save.
    image = CleanImageField(reencode=False, validators=[validate_image_size])
    category_label = serializers.CharField(source="get_category_display", read_only=True)
    gallery_category_name = serializers.CharField(source="gallery_category.name", read_only=True, default=None)

    class Meta:
        model = GalleryImage
        fields = "__all__"
        read_only_fields = ["created_at", "updated_at", "is_watermarked"]

    def validate(self, attrs):
        if self.instance:
            return attrs
        if not attrs.get("gallery_category"):
            raise serializers.ValidationError({"gallery_category": "Choose a category to upload images."})
        # Uploads arrive as multipart form data, where DRF reads a missing boolean as False
        # (ignoring the model default). The Gallery page has no hide option, so new images
        # are always published unless the request explicitly says otherwise.
        if "is_published" not in self.initial_data:
            attrs["is_published"] = True
        # New photos are named after their file ("IMG_2041.jpg" → "IMG_2041").
        if not attrs.get("caption"):
            attrs["caption"] = os.path.splitext(os.path.basename(attrs["image"].name))[0].strip()[:160]
        attrs.setdefault("alt_text", attrs["caption"])
        return attrs


class CmsTestimonialSerializer(ImageFieldsMixin, serializers.ModelSerializer):
    event_type_label = serializers.CharField(source="get_event_type_display", read_only=True)

    class Meta:
        model = Testimonial
        fields = "__all__"
        read_only_fields = ["created_at", "updated_at"]
        extra_kwargs = {"photo": {"allow_null": True}}


class CmsFaqSerializer(serializers.ModelSerializer):
    class Meta:
        model = Faq
        fields = "__all__"
        read_only_fields = ["created_at", "updated_at"]
