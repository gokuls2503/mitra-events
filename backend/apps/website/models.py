from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.text import slugify

from apps.core.choices import EventType
from apps.core.models import TimeStampedModel
from apps.core.validators import validate_image_size

from .watermark import watermarked


class SeoFields(models.Model):
    seo_title = models.CharField(max_length=70, blank=True, help_text="Defaults to the name if blank.")
    seo_description = models.CharField(max_length=160, blank=True)

    class Meta:
        abstract = True


class SiteSettings(TimeStampedModel):
    """Single row (pk=1) holding contact details and homepage text."""

    business_name = models.CharField(max_length=120, default="Mitra Events Management")
    tagline = models.CharField(max_length=160, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    phone_2 = models.CharField(max_length=20, blank=True, help_text="Optional second number")
    whatsapp = models.CharField(max_length=20, blank=True, help_text="Digits with country code, e.g. 919876543210")
    email = models.EmailField(blank=True)
    address = models.TextField(max_length=500, blank=True)
    city = models.CharField(max_length=60, default="Coimbatore")
    map_embed_url = models.URLField(max_length=500, blank=True)
    business_hours = models.CharField(max_length=120, blank=True)
    instagram_url = models.URLField(blank=True)
    facebook_url = models.URLField(blank=True)
    youtube_url = models.URLField(blank=True)

    hero_title = models.CharField(max_length=120, blank=True)
    hero_subtitle = models.CharField(max_length=240, blank=True)
    hero_image = models.ImageField(upload_to="site/", blank=True, validators=[validate_image_size])
    seo_description = models.CharField(
        max_length=160, blank=True, help_text="Home page summary shown in Google results. Blank uses a built-in one."
    )
    about_title = models.CharField(max_length=120, blank=True)
    about_body = models.TextField(max_length=10000, blank=True)
    about_image = models.ImageField(upload_to="site/", blank=True, validators=[validate_image_size])

    # Banner photo at the top of each inner page; empty = the page's own built-in photo.
    about_hero_image = models.ImageField(upload_to="site/", blank=True, validators=[validate_image_size])
    services_hero_image = models.ImageField(upload_to="site/", blank=True, validators=[validate_image_size])
    gallery_hero_image = models.ImageField(upload_to="site/", blank=True, validators=[validate_image_size])
    contact_hero_image = models.ImageField(upload_to="site/", blank=True, validators=[validate_image_size])
    estimate_hero_image = models.ImageField(upload_to="site/", blank=True, validators=[validate_image_size])
    # Which part of each banner photo shows, as {"about_hero_image": [x, y]} in percent; missing = centred.
    banner_positions = models.JSONField(default=dict, blank=True)

    stat_events = models.PositiveIntegerField(default=0, help_text="Events completed")
    stat_years = models.PositiveIntegerField(default=0, help_text="Years of experience")
    stat_clients = models.PositiveIntegerField(default=0, help_text="Happy clients")

    class Meta:
        verbose_name_plural = "site settings"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def __str__(self):
        return "Site settings"


class SlugModel(models.Model):
    slug = models.SlugField(max_length=140, unique=True, blank=True)

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name)[:120] or "item"
            slug, n = base, 2
            while type(self).objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug, n = f"{base}-{n}", n + 1
            self.slug = slug
        super().save(*args, **kwargs)


class Service(SlugModel, SeoFields, TimeStampedModel):
    name = models.CharField(max_length=120)
    category = models.CharField(max_length=20, choices=EventType.choices)
    short_description = models.CharField(max_length=200)
    description = models.TextField(max_length=5000, blank=True)
    highlights = models.JSONField(default=list, blank=True, help_text="List of short bullet points")
    keywords = models.JSONField(default=list, blank=True, help_text="Short tags shown as chips beside the photos")
    details = models.JSONField(default=list, blank=True, help_text='"Label: value" lines, e.g. "Service area: Coimbatore"')
    policies = models.JSONField(default=list, blank=True, help_text="Booking policies, one per item")
    payment_terms = models.JSONField(default=list, blank=True, help_text="Payment policies, one per item")
    cover_image = models.ImageField(upload_to="services/", blank=True, validators=[validate_image_size])
    starting_price = models.DecimalField(max_digits=10, decimal_places=0, null=True, blank=True, validators=[MinValueValidator(0)])
    is_featured = models.BooleanField(default=False)
    is_published = models.BooleanField(default=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "name"]

    def __str__(self):
        return self.name


class ServiceImage(TimeStampedModel):
    """Extra slideshow photos on a service page; the service's cover image is always the first slide."""

    service = models.ForeignKey(Service, on_delete=models.CASCADE, related_name="images")
    image = models.ImageField(upload_to="services/", validators=[validate_image_size])
    caption = models.CharField(max_length=160, blank=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.caption or f"{self.service} photo {self.pk}"


class Package(SlugModel, TimeStampedModel):
    name = models.CharField(max_length=120)
    tagline = models.CharField(max_length=160, blank=True)
    event_type = models.CharField(max_length=20, choices=EventType.choices, blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=0, validators=[MinValueValidator(0)])
    price_note = models.CharField(max_length=80, blank=True, help_text='e.g. "starting from", "per event"')
    inclusions = models.JSONField(default=list, blank=True)
    is_popular = models.BooleanField(default=False)
    is_published = models.BooleanField(default=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "price"]

    def __str__(self):
        return self.name


class GalleryCategory(TimeStampedModel):
    """Admin-managed gallery groups (Wedding, Haldi & Mehendi…). Deleting one leaves its
    images Uncategorised (gallery_category = NULL) rather than deleting them."""

    RESERVED_NAMES = ("uncategorised", "uncategorized", "all categories")

    name = models.CharField(max_length=60, unique=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]
        verbose_name_plural = "gallery categories"

    def __str__(self):
        return self.name


class GalleryImage(TimeStampedModel):
    image = models.ImageField(upload_to="gallery/", validators=[validate_image_size])
    gallery_category = models.ForeignKey(
        GalleryCategory, null=True, blank=True, on_delete=models.SET_NULL, related_name="images", help_text="Empty = Uncategorised"
    )
    # Links a photo to its service page ("Recent wedding work"). Photos uploaded from the
    # Gallery page don't set it.
    category = models.CharField(max_length=20, choices=EventType.choices, blank=True)
    caption = models.CharField(max_length=160, blank=True)
    alt_text = models.CharField(max_length=160, blank=True)
    is_featured = models.BooleanField(default=False, help_text="Show on the home page")
    is_published = models.BooleanField(default=True)
    order = models.PositiveIntegerField(default=0)
    is_watermarked = models.BooleanField(default=False, editable=False)
    has_logo = models.BooleanField(default=False, editable=False)

    class Meta:
        ordering = ["order", "-created_at"]

    def save(self, *args, **kwargs):
        # A newly chosen file is stamped before it's stored; the site never holds an unstamped upload.
        if self.image and not self.image._committed:
            stamped = watermarked(self.image.file, self.image.name)
            self.image.save(stamped.name, stamped, save=False)
            self.is_watermarked = self.has_logo = True
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = {*kwargs["update_fields"], "image", "is_watermarked", "has_logo"}
        super().save(*args, **kwargs)

    def __str__(self):
        return self.caption or f"Gallery image {self.pk}"


class Testimonial(TimeStampedModel):
    client_name = models.CharField(max_length=120)
    event_type = models.CharField(max_length=20, choices=EventType.choices, blank=True)
    event_location = models.CharField(max_length=120, blank=True)
    quote = models.TextField(max_length=1000)
    rating = models.PositiveSmallIntegerField(default=5, validators=[MinValueValidator(1), MaxValueValidator(5)])
    photo = models.ImageField(upload_to="testimonials/", blank=True, validators=[validate_image_size])
    is_featured = models.BooleanField(default=False)
    is_published = models.BooleanField(default=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "-created_at"]

    def __str__(self):
        return f"{self.client_name} ({self.get_event_type_display()})"


class Faq(TimeStampedModel):
    """A question and answer for the About page's FAQ accordion."""

    question = models.CharField(max_length=200)
    answer = models.TextField(max_length=2000)
    is_published = models.BooleanField(default=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]
        verbose_name = "FAQ"
        verbose_name_plural = "FAQs"

    def __str__(self):
        return self.question


# --- Cost estimator -------------------------------------------------------


class EstimatorEventType(models.Model):
    event_type = models.CharField(max_length=20, choices=EventType.choices, unique=True)
    description = models.CharField(max_length=160, blank=True)
    base_price = models.DecimalField(max_digits=10, decimal_places=0, default=0, validators=[MinValueValidator(0)])
    rate_per_sqft = models.DecimalField(max_digits=8, decimal_places=0, default=25, validators=[MinValueValidator(0)])
    min_sqft = models.PositiveIntegerField(default=50)
    max_sqft = models.PositiveIntegerField(default=2000)
    is_active = models.BooleanField(default=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "event_type"]

    def __str__(self):
        return self.get_event_type_display()


class EstimatorAddon(models.Model):
    class Pricing(models.TextChoices):
        FLAT = "FLAT", "Flat price"
        PER_GUEST = "PER_GUEST", "Per guest"

    name = models.CharField(max_length=80)
    description = models.CharField(max_length=160, blank=True)
    pricing = models.CharField(max_length=10, choices=Pricing.choices, default=Pricing.FLAT)
    price = models.DecimalField(max_digits=10, decimal_places=0, validators=[MinValueValidator(0)])
    is_active = models.BooleanField(default=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "name"]

    def __str__(self):
        return self.name
