from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .validators import format_indian_phone, normalize_contact_phone, normalize_gstin, normalize_indian_phone


class RelativeImageField(serializers.ImageField):
    """Returns '/media/…' rather than an absolute URL.

    Absolute URLs would bake whichever host made the request into the page —
    wrong for build-time pre-rendering and behind proxies.
    """

    def to_representation(self, value):
        return value.url if value else None


class CleanImageField(RelativeImageField):
    """A website photo: JPEG/PNG/WebP/HEIC only, and stored without GPS or camera details
    (see apps.core.images). With reencode=False it's only checked — for gallery photos, which the
    watermark step re-saves anyway, so they aren't compressed twice."""

    def __init__(self, *args, reencode: bool = True, **kwargs):
        self.reencode = reencode
        super().__init__(*args, **kwargs)

    def to_internal_value(self, data):
        from .images import clean_photo, open_photo

        file = super().to_internal_value(data)
        try:
            if not self.reencode:
                open_photo(file)
                file.seek(0)
                return file
            return clean_photo(file, file.name)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages)


class IndianPhoneField(serializers.CharField):
    """A 10-digit Indian mobile number. Normalises to +91XXXXXXXXXX while parsing, so uniqueness checks
    see the normalised value; `pretty=True` stores '+91 98946 06292' instead, for numbers shown as typed
    (website contact details, the company phone on documents)."""

    def __init__(self, *, pretty: bool = False, landline: bool = False, **kwargs):
        self.pretty = pretty
        self.landline = landline  # also accept a landline (only for pretty, display-only numbers)
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        value = super().to_internal_value(data)
        if not value and self.allow_blank:
            return ""
        try:
            if self.landline:
                return normalize_contact_phone(value)
            normalized = normalize_indian_phone(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages[0])
        return format_indian_phone(normalized) if self.pretty else normalized


def clean_gstin(value: str) -> str:
    """For a serializer's validate_gstin: normalised GSTIN, or a field error with a clear reason."""
    try:
        return normalize_gstin(value)
    except DjangoValidationError as exc:
        raise serializers.ValidationError(exc.messages[0])


class GstinField(serializers.CharField):
    """Optional GSTIN, checked and upper-cased while parsing."""

    def __init__(self, **kwargs):
        kwargs.setdefault("required", False)
        kwargs.setdefault("allow_blank", True)
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        return clean_gstin(super().to_internal_value(data))


class KeepCurrentField(serializers.PrimaryKeyRelatedField):
    """A choice limited to what may be picked now (active team members, active ledgers, …), plus
    whatever this record already holds: something deactivated later must not stop the record it is
    on from being saved again. It just can't be picked anew."""

    def __init__(self, queryset, attr: str, **kwargs):
        self.attr = attr
        self.allowed = queryset
        super().__init__(queryset=queryset, **kwargs)

    def get_queryset(self):
        from django.db.models import Q

        current = getattr(self.root.instance, f"{self.attr}_id", None)
        if not current:
            return self.allowed
        return self.allowed.model.objects.filter(Q(pk__in=self.allowed.values("pk")) | Q(pk=current))
