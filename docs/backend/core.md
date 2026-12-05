# `apps/core` — shared building blocks

No endpoints of its own. Every other app imports from here, so changes ripple everywhere.

## Files

| File | What's in it |
|---|---|
| `models.py` | `TimeStampedModel`, `AuditedModel`, `NumberSequence` |
| `numbering.py` | `financial_year()`, `next_number()` — document numbers like `BK/2026-27/0001` |
| `permissions.py` | `HasRole`, `IsOwner`, `RoleAccess` — role-based API access |
| `choices.py` | `EventType` — the one list of event types used site-wide |
| `validators.py` | Indian phone normalisation, image/bill upload checks |
| `fields.py` | Serializer fields: `RelativeImageField`, `IndianPhoneField` |
| `pagination.py` | `StandardPagination` (25/page, `?page_size=` up to 500) |

## Base models

- **`TimeStampedModel`** — adds `created_at`, `updated_at`.
- **`AuditedModel`** — adds those plus `created_by`, `updated_by` (FKs to User). Views/services
  set these explicitly (`created_by=user`), they are not automatic.

Inherit from one of these for any new business table.

## Document numbering (`numbering.py`)

```python
next_number("BK")              # "BK/2026-27/0001"
next_number("INV", some_date)  # FY of that date
```

- One `NumberSequence` row per (prefix, financial year). It's locked with `select_for_update()`
  so two people saving at the same moment can't get the same number.
- Numbers restart every 1 April and are gap-free — important for GST invoices.
- Used by bookings (`BK`), quotations (`QT`), invoices (`INV`), receipts (`RCPT`), expenses
  (`EXP`) and vouchers (`JV`). Accounting prefixes are editable in Company settings.

## Permissions (`permissions.py`)

Two styles are used on views:

```python
# Fixed list of roles for every method
permission_classes = [HasRole.for_roles(Role.OWNER, Role.MANAGER)]

# Read vs write split (most common in this codebase)
permission_classes = [RoleAccess]
read_roles  = (Role.OWNER, Role.MANAGER, Role.ACCOUNTANT)   # GET/HEAD/OPTIONS
write_roles = (Role.OWNER, Role.MANAGER)                     # POST/PATCH/PUT/DELETE
```

`RoleAccess` always lets the **Owner** through. Row-level rules ("staff only see their own
leads") are *not* here — they live in each view's `get_queryset()`.

## `EventType` (`choices.py`)

Wedding, Engagement, Reception, Birthday, Baby shower / Puberty, Housewarming, Corporate,
Puja & traditional, Other. Used by services, packages, gallery, estimator, leads, bookings and
quotations. Adding a value needs a migration in each app that stores it (the choices are
copied into migrations).

## Validators & fields

- `normalize_indian_phone("098765 43210")` → `"+919876543210"`; rejects anything that isn't
  a 10-digit Indian mobile (starting 6–9). `IndianPhoneField` applies this during serializer
  parsing, so uniqueness checks see the normalised number.
- `validate_image_size` — 5 MB cap for CMS images.
- `validate_bill_file` — expense bill uploads: PDF/JPG/PNG/WebP/HEIC only, 10 MB cap
  (no HTML/SVG, because uploads are served from our own domain).
- `RelativeImageField` returns `/media/...` instead of a full URL, so pre-rendered pages and
  proxies don't bake in the wrong host.
