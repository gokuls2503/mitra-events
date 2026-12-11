"""Every website photo gets smaller WebP copies as soon as it is saved (see apps.core.images)."""

import logging

from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver

from apps.core.images import ensure_variants

log = logging.getLogger(__name__)


def image_fields(model):
    return [f.name for f in model._meta.get_fields() if isinstance(f, models.ImageField)]


@receiver(post_save)
def make_photo_variants(sender, instance, **kwargs):
    if sender._meta.app_label != "website" or kwargs.get("raw"):
        return
    for name in image_fields(sender):
        try:
            ensure_variants(getattr(instance, name))
        except Exception:  # a copy failing must never block saving the photo itself; nginx serves the original
            log.exception("Could not make smaller copies of %s", getattr(instance, name).name)
