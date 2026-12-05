import re

from django.core.exceptions import ValidationError

MAX_IMAGE_MB = 5
_PHONE_RE = re.compile(r"^(?:\+?91)?[6-9]\d{9}$")


def validate_image_size(file):
    if file.size > MAX_IMAGE_MB * 1024 * 1024:
        raise ValidationError(f"Image must be under {MAX_IMAGE_MB} MB.")


# Uploads are served from this site's own domain, so only types the browser can't run as a page or script.
BILL_EXTENSIONS = ("pdf", "jpg", "jpeg", "png", "webp", "heic")
MAX_BILL_MB = 10


def validate_bill_file(file):
    ext = file.name.rsplit(".", 1)[-1].lower() if "." in file.name else ""
    if ext not in BILL_EXTENSIONS:
        raise ValidationError("Upload a PDF or a photo (JPG, PNG, WebP or HEIC).")
    if file.size > MAX_BILL_MB * 1024 * 1024:
        raise ValidationError(f"File must be under {MAX_BILL_MB} MB.")


# GSTIN: 2-digit state code + PAN (5 letters, 4 digits, 1 letter) + registration no. + "Z" + check character.
_GSTIN_RE = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
_GSTIN_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def gstin_check_char(first14: str) -> str:
    """The 15th character of a GSTIN, computed from the first 14 (the GSTN's mod-36 checksum)."""
    total = 0
    for i, ch in enumerate(first14):
        product = _GSTIN_CHARS.index(ch) * (2 if i % 2 else 1)
        total += product // 36 + product % 36
    return _GSTIN_CHARS[(36 - total % 36) % 36]


def normalize_gstin(value: str) -> str:
    """'33aabcu 9603r1zu' → '33AABCU9603R1ZU'. Blank stays blank. Rejects anything that isn't a real
    GSTIN layout, an unknown state code, or a typo caught by the check character."""
    from apps.accounting.states import STATE_NAMES  # state list lives with GST code; imported lazily

    gstin = re.sub(r"\s", "", value or "").upper()
    if not gstin:
        return ""
    if len(gstin) != 15:
        raise ValidationError("A GSTIN has exactly 15 characters, e.g. 33AABCU9603R1ZU.")
    if not _GSTIN_RE.match(gstin):
        raise ValidationError(
            "That isn't a valid GSTIN. It should look like 33AABCU9603R1ZU: state code, PAN, then 3 characters."
        )
    if gstin[:2] not in STATE_NAMES:
        raise ValidationError(f"“{gstin[:2]}” isn't a GST state code. Tamil Nadu GSTINs start with 33.")
    if gstin_check_char(gstin[:14]) != gstin[14]:
        raise ValidationError("This GSTIN has a typo: its last character doesn't match. Please re-check it.")
    return gstin


def normalize_indian_phone(value: str) -> str:
    """Accepts '98765 43210', '+91-98765-43210', '09876543210' → '+919876543210'."""
    digits = re.sub(r"[\s\-()]", "", value or "")
    if digits.startswith("0") and len(digits) == 11:
        digits = digits[1:]
    if not _PHONE_RE.match(digits):
        raise ValidationError("Enter a valid 10-digit Indian mobile number.")
    return "+91" + digits[-10:]


def normalize_contact_phone(value: str) -> str:
    """A mobile or a landline, for numbers that are only shown (website contact details, the company
    phone on documents). Mobiles become '+91 98946 06292'; a landline is given with its STD code,
    e.g. '0422 2345678' or '+91 422 2345678', and is kept as '0422 2345678'."""
    value = (value or "").strip()
    # '09876543210' or '098765 43210' is a mobile typed with a 0; '080 2345 6789' is a Bengaluru
    # landline — told apart by where the first gap is (an STD code is 2-4 digits after the 0).
    first_group = re.split(r"[\s\-()]+", value.lstrip("("))[0]
    if not value.startswith("0") or len(first_group) >= 6:
        try:
            return format_indian_phone(normalize_indian_phone(value))
        except ValidationError:
            pass
    has_country_code = value.startswith("+91") or (value.startswith("91") and len(re.sub(r"\D", "", value)) == 12)
    if not (has_country_code or value.lstrip("(").startswith("0")):
        # A bare 10-digit number is read as a mobile, so it got the mobile error above.
        raise ValidationError("Enter a valid 10-digit mobile number, or a landline with its STD code, e.g. 0422 2345678.")
    text = re.sub(r"^\+?91[\s\-]*", "", value) if has_country_code else value
    if not re.fullmatch(r"[\d\s\-()]+", text):
        raise ValidationError("Enter a mobile number, or a landline with its STD code, e.g. 0422 2345678.")
    national = re.sub(r"\D", "", text).lstrip("0")
    if len(national) != 10 or national[0] == "0":
        raise ValidationError("Enter a mobile number, or a landline with its STD code, e.g. 0422 2345678.")
    grouped = " ".join(re.sub(r"[()]", " ", text).replace("-", " ").split())
    return grouped if grouped.startswith("0") else "0" + grouped


def format_indian_phone(normalized: str) -> str:
    """'+919894606292' → '+91 98946 06292', the readable form shown on the website and documents."""
    return f"{normalized[:3]} {normalized[3:8]} {normalized[8:]}" if normalized else ""
