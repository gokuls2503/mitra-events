"""One clean-up step for every photo the website shows.

Phones save GPS position and camera details inside each photo; these are dropped. Rotation is
applied, the colour profile is kept, and iPhone HEIC photos become JPEGs that every browser can show.
"""

import io
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from PIL import Image, ImageOps, UnidentifiedImageError
from pillow_heif import register_heif_opener

register_heif_opener()  # lets Pillow open .heic/.heif everywhere in the project

Image.MAX_IMAGE_PIXELS = 50_000_000  # refuse decompression bombs

WEB_FORMATS = {"JPEG", "PNG", "WEBP", "HEIF"}
MAX_RAW_MB = 25  # what the phone sends; the stored file is checked again after this step
MAX_SIDE = 2560  # sharp on large screens, without storing 48-megapixel originals
QUALITY = 90

# PNG and WebP stay as they are (transparency survives); HEIC and anything else becomes JPEG.
SAVE_AS = {"JPEG": ("JPEG", ".jpg"), "PNG": ("PNG", ".png"), "WEBP": ("WEBP", ".webp")}


def open_photo(file, *, formats=WEB_FORMATS) -> Image.Image:
    """Open an upload as an image, or raise a plain-language error."""
    if getattr(file, "size", 0) > MAX_RAW_MB * 1024 * 1024:
        raise ValidationError(f"Photos must be under {MAX_RAW_MB} MB.")
    try:
        file.seek(0)
        img = Image.open(file)
        img.verify()  # checks the structure without decoding it all
        file.seek(0)
        img = Image.open(file)
        img.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError, ValueError):
        raise ValidationError("That file isn't a valid image.")
    if img.format not in formats:
        raise ValidationError("Upload a JPEG, PNG, WebP or HEIC photo.")
    return img


def clean_photo(file, name: str, *, max_side: int = MAX_SIDE, quality: int = QUALITY) -> ContentFile:
    img = open_photo(file)
    fmt, ext = SAVE_AS.get(img.format, ("JPEG", ".jpg"))
    icc = img.info.get("icc_profile")
    img = ImageOps.exif_transpose(img)
    img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)

    if fmt == "JPEG" and img.mode != "RGB":
        if img.mode in ("RGBA", "LA", "P"):
            img = img.convert("RGBA")
            flat = Image.new("RGB", img.size, (255, 255, 255))
            flat.paste(img, mask=img.split()[-1])
            img = flat
        else:
            img = img.convert("RGB")

    options = {"JPEG": {"quality": quality, "optimize": True, "progressive": True}, "PNG": {"optimize": True}, "WEBP": {"quality": quality}}[fmt]
    if icc:
        options["icc_profile"] = icc
    out = io.BytesIO()
    img.save(out, fmt, **options)  # no exif= : location and camera details are left out
    return ContentFile(out.getvalue(), name=f"{Path(name).stem or 'photo'}{ext}")


BILL_FORMATS = {"JPEG", "PNG", "WEBP", "HEIF"}


def clean_bill(file):
    """An expense bill: a real PDF or photo, judged by its content rather than its name.
    A HEIC photo is turned into a full-size JPEG (high quality, so small print stays readable)."""
    file.seek(0)
    head = file.read(5)
    file.seek(0)
    if head == b"%PDF-":
        if Path(file.name).suffix.lower() != ".pdf":
            file.name = f"{Path(file.name).stem or 'bill'}.pdf"
        return file
    try:
        img = open_photo(file, formats=BILL_FORMATS)
    except ValidationError:
        raise ValidationError("Attach a PDF or a photo (JPG, PNG, WebP or HEIC).")
    if img.format != "HEIF":
        file.seek(0)
        return file
    icc = img.info.get("icc_profile")
    img = ImageOps.exif_transpose(img).convert("RGB")
    out = io.BytesIO()
    img.save(out, "JPEG", quality=95, **({"icc_profile": icc} if icc else {}))
    return ContentFile(out.getvalue(), name=f"{Path(file.name).stem or 'bill'}.jpg")
