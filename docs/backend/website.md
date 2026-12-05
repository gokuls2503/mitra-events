# `apps/website` — public site content, estimator and enquiries

Everything the public website shows is stored here and edited in **Admin → Website content**.
The app has two sides:

- **Public API** (`/api/v1/website/...`) — no login, read-only (except the enquiry/estimate posts).
- **CMS API** (`/api/v1/cms/...`) — Owner + Manager can read and edit.

## Models

| Model | Purpose |
|---|---|
| `SiteSettings` | **Single row (pk=1)**, load with `SiteSettings.load()`. Business name, phones, WhatsApp, address, map, socials, hero/about text & images, inner-page banner images, `banner_positions` (focal point per banner), home-page stats |
| `Service` | A service page: name, category (`EventType`), descriptions, JSON lists (`highlights`, `keywords`, `details`, `policies`, `payment_terms`), cover image, starting price, SEO fields, featured/published/order. Auto-slug |
| `ServiceImage` | Extra slideshow photos for a service (cover is always slide 1) |
| `Package` | Priced packages with `inclusions` list. Auto-slug |
| `GalleryCategory` | Admin-managed groups. Deleting one leaves its images *Uncategorised* (`SET_NULL`) |
| `GalleryImage` | Gallery photo. **Watermarked on save** (see below). `category` (EventType) links it to a service page's "recent work" |
| `Testimonial` | Client reviews (rating 1–5). Seed data is placeholder — only publish genuine reviews |
| `Faq` | About-page FAQ |
| `EstimatorEventType` | Per event type: base price, rate per sq ft, min/max stage area |
| `EstimatorAddon` | Add-ons priced `FLAT` or `PER_GUEST` |

Helpers: `SlugModel` (unique slug from `name`, `-2`, `-3`… on clash), `SeoFields`.

## Cost estimator (`estimator.py`)

The single source of truth for the formula:

```
stage   = width × depth (sq ft) × rate_per_sqft
add-ons = flat price, or price × guests
total   = base_price + stage + add-ons
range   = total −10% … +15%, rounded to the nearest ₹1,000
```

`calculate_estimate(...)` validates (event type active, area within min/max, add-ons exist,
guests given if any per-guest add-on) and returns an `Estimate` with line items.
Change pricing *rules* here; change *prices* in the CMS.

## Enquiry flow (`views.EnquiryView`)

`POST /api/v1/website/enquiry/` — throttled 20/hour per IP.

1. Hidden **honeypot** field `website` filled? → pretend success, store nothing (bot).
2. If the visitor came from the estimator, the estimate is **recomputed on the server**
   (never trust the browser's numbers) and saved as a snapshot on the lead. If it fails, the
   lead is still saved without it — never lose a lead.
3. Calls `crm.services.create_lead(...)` with source `WEBSITE` or `ESTIMATOR`.

No email/WhatsApp notification is sent (owner's decision for now).

## Gallery watermark (`watermark.py`)

`GalleryImage.save()` stamps every newly uploaded file before storing it: a semi-transparent
"MITRA EVENTS" across the centre plus the lotus logo (`templates/pdf/lotus.png`) top-left. EXIF
(including GPS) is dropped. `is_watermarked` / `has_logo` flags record what's been done.

`manage.py watermark_gallery` stamps older photos, backing originals up to
`backend/gallery_originals/` (outside `media/`, so not public). Safe to re-run.

## Endpoints

Public (AllowAny):

```
GET  website/settings/              GET website/services/ (+ /<slug>/)
GET  website/packages/              GET website/gallery/
GET  website/gallery-categories/    GET website/testimonials/
GET  website/faqs/                  GET website/estimator/   (options for the form)
POST website/estimate/              POST website/enquiry/
```

CMS (Owner/Manager, full CRUD, no pagination):

```
cms/settings/  cms/services/  cms/service-images/  cms/packages/
cms/gallery-categories/  cms/gallery/  cms/testimonials/  cms/faqs/
cms/estimator/event-types/  cms/estimator/addons/
```

## SEO note

The frontend build (`npm run build`) pre-renders public pages using live data from these
endpoints. Admin edits show to visitors immediately, but search engines see them only after
the next build.

## Commands & tests

- `seed_website` — placeholder content and generated images (dev only).
- Tests: `test_website.py`, `test_gallery.py`, `test_watermark.py`.
