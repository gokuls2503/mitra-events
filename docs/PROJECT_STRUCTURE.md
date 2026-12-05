# Mitra Events — full project structure guide

This document explains **the whole app**: what each folder and module does, how the pieces
talk to each other, and where to look when you need to change something.

For a deeper look at a single backend app, see `docs/backend/` (one file per app).

---

## Contents

1. [The big picture](#1-the-big-picture)
2. [Repository layout](#2-repository-layout)
3. [How a request flows](#3-how-a-request-flows)
4. [Backend (Django)](#4-backend-django)
5. [Backend apps one by one](#5-backend-apps-one-by-one)
6. [Management commands](#6-management-commands)
7. [Frontend (React)](#7-frontend-react)
8. [Public website (frontend side)](#8-public-website-frontend-side)
9. [Admin app (frontend side)](#9-admin-app-frontend-side)
10. [Shared frontend code](#10-shared-frontend-code)
11. [Build, pre-rendering and SEO](#11-build-pre-rendering-and-seo)
12. [Deployment (deploy.sh)](#12-deployment-deploysh)
13. [Roles and permissions, end to end](#13-roles-and-permissions-end-to-end)
14. [A customer's journey through the code](#14-a-customers-journey-through-the-code)
15. ["Where do I change…?" cheat sheet](#15-where-do-i-change-cheat-sheet)
16. [Ground rules](#16-ground-rules)

---

## 1. The big picture

Mitra Events Management (Coimbatore) does event decoration. This app has **three parts**:

| Part | Who uses it | What it does |
|---|---|---|
| **Public website** | Visitors | Home, About, Services (one page each), Gallery, Contact, Cost estimator. Sends enquiries |
| **Admin app** (`/admin`) | Owner, Manager, Staff, Accountant | CRM (leads → bookings), events & tasks, vendors, website content, gallery, materials, accounting & GST billing, analytics, users |
| **Backend API** (`/api/v1/`) | Both of the above | Django REST API + PostgreSQL. All data and all rules live here |

```
                  ┌──────────────────────── Browser ─────────────────────────┐
                  │  Public website (pre-rendered HTML + React)  │  Admin SPA │
                  └───────────────┬──────────────────────────────┴─────┬─────┘
                                  │  /api/v1/website/…  (no login)     │ /api/v1/… (JWT)
                                  ▼                                    ▼
                     nginx ──► gunicorn ──► Django + DRF ──► PostgreSQL
                       │                         │
                       └── serves dist/ (HTML/JS/CSS), /media/ (uploads), /static/
```

**Tech stack**

| Layer | Tools |
|---|---|
| Backend | Python, Django 5.2, Django REST Framework, SimpleJWT, django-filter, drf-spectacular, Pillow, WeasyPrint (PDF), openpyxl (Excel), Argon2 |
| Database | PostgreSQL |
| Frontend | React 19, TypeScript, Vite, Tailwind CSS 4, React Router 7, TanStack Query, axios, react-hook-form + zod, Recharts, motion, lucide icons |
| Server | Ubuntu, nginx, gunicorn (systemd), Let's Encrypt. **No Docker** |

---

## 2. Repository layout

```
MITHRA EVENTS/
├── README.md               # setup + feature overview (read it too)
├── deploy.sh               # one-shot VPS install / update script
├── design/                 # design references (logo, quotation template mock, font samples) – not used at runtime
├── docs/                   # ← you are here
│   ├── PROJECT_STRUCTURE.md
│   └── backend/            # one .md per Django app
├── backend/                # Django API
│   ├── manage.py
│   ├── config/             # settings + root URLs
│   ├── apps/               # core, accounts, website, crm, operations, accounting, analytics
│   ├── templates/pdf/      # invoice/quotation/receipt PDF templates, fonts, lotus logo
│   ├── media/              # uploaded files (gitignored)
│   ├── gallery_originals/  # unwatermarked gallery originals (gitignored, never public)
│   ├── conftest.py, pytest.ini
│   └── requirements.txt / requirements-dev.txt
└── frontend/               # React app (public site + admin in one codebase)
    ├── index.html
    ├── vite.config.ts      # dev proxy to Django, preview routing
    ├── scripts/prerender.mjs  # renders public pages to static HTML after build
    ├── public/             # favicon, brand logo, fallback hero images
    └── src/
        ├── main.tsx            # browser entry
        ├── entry-server.tsx    # build-time render entry (for pre-rendering)
        ├── routes.tsx          # top-level routes: public pages + /admin/*
        ├── index.css           # Tailwind + theme
        ├── public/             # public website
        ├── admin/              # admin app
        └── shared/             # API client, auth, UI components, formatting
```

Gitignored: `.venv`, `.env`, `media/`, `gallery_originals/`, `staticfiles/`, `node_modules/`,
`dist/`, `dist-ssr/`, `.gstack/` (browser-testing logs).

---

## 3. How a request flows

### Admin request (logged in)

1. A React page calls a hook, e.g. `useLeads()` in `admin/crm/api.ts`.
2. The hook uses TanStack Query + the shared axios client (`shared/api/client.ts`), which adds
   `Authorization: Bearer <access token>`.
3. In dev, Vite proxies `/api` to Django on `127.0.0.1:8000`; in production, nginx does.
4. Django: `config/urls.py` → app `urls.py` → **view** (checks role, filters rows) →
   **serializer** (validates input) → **service** (business rules, timeline, journal posting)
   → **model** → PostgreSQL. The whole request runs in one DB transaction.
5. JSON comes back; TanStack Query caches it and the page re-renders.
6. If the access token has expired (401), the client calls `/auth/refresh/` once (using the
   httpOnly cookie) and retries automatically. If that fails, you're logged out.

### Public request (visitor)

1. The page arrives as **pre-rendered HTML** with its data embedded (fast + SEO).
2. React "hydrates" it and refetches fresh data from `/api/v1/website/...` (no login).
3. Enquiry form → `POST /api/v1/website/enquiry/` → a CRM lead is created.

---

## 4. Backend (Django)

### `config/`

| File | What it does |
|---|---|
| `settings/base.py` | Everything shared. Reads `backend/.env` (secret key, DB URL, hosts, CORS). Installs apps, JWT settings (15-min access / 7-day refresh, rotation + blacklist), DRF defaults (auth required, pagination 25, filters), throttle rates, time zone `Asia/Kolkata`, Argon2 hashing, `ATOMIC_REQUESTS=True` |
| `settings/dev.py` | `DEBUG=True`, cookie not HTTPS-only. `manage.py` uses this by default |
| `settings/prod.py` | HTTPS redirect, HSTS, secure cookies, trusts one proxy (nginx) for client IPs, DB-backed cache so rate limits work across gunicorn workers |
| `urls.py` | `/django-admin/` (emergency only), `/api/v1/` → all apps. Swagger `/api/docs/` and media serving only in DEBUG |
| `wsgi.py` / `asgi.py` | Server entry points (gunicorn uses `wsgi`) |

### The pattern inside every app

| File | Job |
|---|---|
| `models.py` | Database tables |
| `serializers.py` | JSON ⇄ model, input validation |
| `services.py` | **Business rules** — the important logic lives here |
| `views.py` | HTTP layer: permissions, which rows a user may see, filters; calls services |
| `urls.py` | Routes (DRF routers) |
| `admin.py` | Django-admin registration (minor) |
| `management/commands/` | CLI commands (seeding, maintenance) |
| `migrations/` | Schema history — some also **seed data** (e.g. chart of accounts) |
| `tests/` | pytest |

**Rule:** views stay thin; services hold the rules and raise `ValidationError`, which the views
turn into HTTP 400. That way the public form, admin API and other apps share the same behaviour.

### How the apps depend on each other

```
core ◄── everyone          (base models, permissions, numbering, EventType, validators)
accounts ◄── everyone      (User + Role)
website ──► crm            (enquiry form calls crm.services.create_lead)
crm ◄──► accounting        (quotations made from leads; "sent" moves lead stage)
operations ──► crm         (assignments & tasks belong to a Booking)
accounting ──► crm, operations   (Client/Booking/Lead, Vendor ledgers)
analytics ──► crm, accounting    (read-only)
```

### Tests

`cd backend && .venv/bin/pytest`. `conftest.py` clears the cache between tests (so rate
limits don't leak). Test files: `accounts/tests/test_auth.py`, `website/tests/test_website.py`,
`test_gallery.py`, `test_watermark.py`, `crm/tests/test_crm.py`, `test_references.py`,
`operations/tests/test_operations.py`, `accounting/tests/test_accounting.py`,
`analytics/tests/test_analytics.py`.

---

## 5. Backend apps one by one

### 5.1 `core` — shared toolbox (no endpoints)

- `TimeStampedModel` (`created_at/updated_at`), `AuditedModel` (+ `created_by/updated_by`).
- `numbering.next_number("BK")` → `BK/2026-27/0001`: gap-free, per Indian financial year
  (April–March), safe under concurrency (row lock on `NumberSequence`).
- `permissions.RoleAccess` — views declare `read_roles` / `write_roles`; Owner always passes.
  `HasRole.for_roles(...)`, `IsOwner`.
- `choices.EventType` — Wedding, Engagement, Reception, Birthday, Baby shower/Puberty,
  Housewarming, Corporate, Puja & traditional, Other.
- `validators` — Indian phone → `+91XXXXXXXXXX`; image ≤5 MB; bill uploads PDF/images ≤10 MB.
- `fields` — `IndianPhoneField`, `RelativeImageField` (returns `/media/...`).

### 5.2 `accounts` — users & login

- Custom `User` (login by email), `Role`: OWNER / MANAGER / STAFF / ACCOUNTANT.
- `auth/login/` returns an access token and sets a refresh cookie; `auth/refresh/` rotates it;
  `auth/logout/` blacklists it; `auth/me/`, `auth/change-password/`.
- `users/` — Owner manages staff accounts (no delete — deactivate). Owner can't lock themselves out.
- `team/` — list of active people for "assign to" dropdowns.

### 5.3 `website` — public content + enquiries

- **Content models:** `SiteSettings` (single row: contacts, hero/about text, banner images +
  focal points, stats), `Service` (+ `ServiceImage` slideshow), `Package`, `GalleryCategory`,
  `GalleryImage`, `Testimonial`, `Faq`, `EstimatorEventType`, `EstimatorAddon`.
- **Public API** `website/...` (no login, read-only) and **CMS API** `cms/...` (Owner/Manager edit).
- **Estimator** (`estimator.py`): `base + width×depth×rate per sq ft + add-ons` → shown as a
  range −10%…+15% rounded to ₹1,000. Always recomputed on the server.
- **Enquiry** (`EnquiryView`): honeypot bot trap, 20/hour per IP, creates a CRM lead
  (source Website or Estimator). No email/WhatsApp alert by design.
- **Watermark** (`watermark.py`): every gallery upload gets "MITRA EVENTS" + lotus logo burned
  in, and GPS/EXIF removed, before it is stored.

### 5.4 `crm` — leads, clients, bookings

- `Lead` → pipeline **New → Contacted → Meeting → Quotation sent → Negotiation → Won/Lost**.
- `LeadActivity` = automatic timeline + staff notes/calls/WhatsApp/meetings.
- `FollowUp` = scheduled calls/visits (Overdue / Today / Upcoming / Done).
- `Client` = one per phone number (repeat customers aren't duplicated).
- `Booking` = confirmed event, numbered `BK/<FY>/####`, cancelled never deleted.
- **References** on a lead: `LeadImage` (design refs & venue photos/videos),
  `MaterialCatalog` + `LeadItem` (materials with qty × rate).
- Key services: `create_lead`, `change_status` (Won only via convert; Lost needs reason),
  `assign`, `complete_follow_up`, `convert_to_booking`, `quotation_created/sent` (called by accounting).
- Staff see only leads assigned to them and events they work on.

### 5.5 `operations` — running the event

- `Vendor` (florist, lighting, sound…), `EventAssignment` (staff **or** vendor on a booking,
  role, report time, agreed cost), `Task` (checklist items).
- `STANDARD_CHECKLIST` in `services.py` = the prep tasks auto-created and dated back from the event day.
- `conflicts_for()` warns when someone is double-booked on overlapping dates.
- `dashboard/` = the role-aware home screen data in one request.

### 5.6 `accounting` — the books

- **Double entry:** every invoice, receipt, expense and manual voucher posts one balanced
  `JournalEntry` via `services.post()`; unbalanced entries are refused.
- Chart of accounts (`AccountGroup`, `Ledger`) is seeded by migration `0002`; client/vendor
  ledgers auto-created.
- Documents: `Quotation` → draft `Invoice` → **Issue** (number `INV/<FY>/####`, posts to books,
  locks it) → `Receipt` (apply to invoices or keep as advance) / `Expense` (with GST input,
  vendor, event, bill file).
- GST (`calc.py`): CGST+SGST in-state, IGST otherwise; total rounds to the rupee; amount in words.
- Reports (`reports.py`): P&L, balance sheet, trial balance, GST summary, receivables/payables
  ageing, day book, ledger statements — Excel export with `?export=xlsx`.
- PDFs (WeasyPrint, `templates/pdf/`): quotation, invoice, receipt on the company letterpad.
- `CompanyProfile` (GSTIN required before issuing), `TaxRate`.

### 5.7 `analytics` — business overview

- One endpoint `analytics/overview/` (+ `?export=xlsx`).
- Revenue/expenses/profit computed from the same journal as the P&L, so numbers always match.
- Compares with the same period last year (default) or the previous period.
- Owner: all; Manager: no expenses/profit; Accountant: money & bookings; Staff: none.

---

## 6. Management commands

Run as `cd backend && .venv/bin/python manage.py <command>`.

| Command | App | What it does | When |
|---|---|---|---|
| `migrate` | Django | Create/update tables. Also seeds chart of accounts, tax rates, company profile | Always after pulling |
| `seed_users [--password X]` | accounts | One demo login per role (`owner@mitra.local`…). Refuses unless DEBUG | Dev only |
| `seed_website` | website | Placeholder site content + generated images | Dev only |
| `seed_crm` | crm | Demo leads ("Demo Lead N"), follow-ups, bookings | Dev only |
| `seed_ops` | operations | Demo vendors, teams, checklists (after `seed_crm`) | Dev only |
| `seed_materials` | crm | Adds any missing starter materials to the catalog | Dev + every deploy |
| `watermark_gallery [--backup-dir]` | website | Stamps old gallery photos; originals backed up to `gallery_originals/` | Every deploy (safe to repeat) |
| `createsuperuser` | Django | Create the real owner account in production | Once, on the server |
| `runserver` | Django | Dev server on :8000 | Dev |

---

## 7. Frontend (React)

One Vite project builds **both** the public site and the admin:

- `src/main.tsx` — browser entry. Sets up TanStack Query and the router. If the page arrived
  pre-rendered, it **hydrates** it (reusing the embedded data from `<script id="rq-state">`);
  otherwise it renders from scratch (admin, dev server).
- `src/routes.tsx` — top-level routes. Public pages are imported eagerly (so they pre-render);
  the admin is a **lazy chunk** (`/admin/*`) that visitors never download.
- `src/entry-server.tsx` — used only at build time to render pages to HTML.
- `vite.config.ts` — `@` alias → `src/`; dev proxy `/api` and `/media` → Django (keeps the
  refresh cookie same-origin); a preview plugin that routes exactly like production.

Folders:

```
src/
├── public/   → the visitor-facing website
├── admin/    → the staff admin app
└── shared/   → used by both (API client, auth, UI kit, formatting, dates)
```

---

## 8. Public website (frontend side)

`src/public/`

| File/folder | What it does |
|---|---|
| `PublicLayout.tsx` | Header, navigation, footer (contact, socials), wraps every public page |
| `api.ts` | Types + query definitions for all public endpoints (`settingsQuery`, `servicesQuery`, `galleryQuery`, …) using `publicApi` (no auth) |
| `routeData.ts` | Which data each page needs, so the pre-renderer can fetch it first. `STATIC_ROUTES` list |
| `Seo.tsx`, `head.ts` | Page titles, descriptions, Open Graph, canonical URLs, schema.org data |
| `pages/HomePage.tsx` | Hero, featured services, packages, gallery highlights, testimonials, stats |
| `pages/AboutPage.tsx` | About text, FAQ accordion |
| `pages/ServicesPage.tsx` | List of services |
| `pages/ServiceDetailPage.tsx` | One service: slideshow, highlights, details, policies, recent work, enquiry form (largest public page) |
| `pages/GalleryPage.tsx` | Gallery with category filter + lightbox |
| `pages/ContactPage.tsx` | Contact details, map, enquiry form |
| `pages/EstimatePage.tsx` | Cost estimator |
| `pages/NotFoundPage.tsx` | 404 |
| `components/` | `EnquiryForm` (+ lazy wrapper), `Estimator`, `Cards`, `PageHero` (banner with focal point), `Lightbox`, `HowWeWork`, `PlanCta`, `Reveal` (scroll animation), `Brand`, `SocialIcons`, `SectionHeading`, `HeroNav` |

Old URLs `/packages` and `/testimonials` redirect (those pages were removed).

---

## 9. Admin app (frontend side)

`src/admin/` — entry `AdminApp.tsx` (all admin routes, lazy-loaded pages, role guards).

### Layout & navigation

- `layout/AdminLayout.tsx` — sidebar + top bar. Shows only nav items for your role and a live
  **new-leads count** (refreshes every 60 s).
- `layout/nav.ts` — the sidebar menu with the roles allowed for each item. **Hiding here is
  cosmetic — the API enforces the real rules.**
- `kit.tsx` — small shared admin pieces: `TabHeader`, `QueryState`, `FormError`,
  `DeleteButton`, `FormActions`, `Pagination`, `EmptyState`, table class names.
- `pages/LoginPage.tsx`, `pages/DashboardHome.tsx` (home screen, refreshes every minute).

### Each admin module → which backend app

| Admin URL | Folder | Talks to backend | What's in it |
|---|---|---|---|
| `/admin` | `pages/DashboardHome.tsx` | `operations` (`dashboard/`) | Today's view: new enquiries, this week's events & prep progress, tasks, follow-ups |
| `/admin/website/*` | `website/` | `website` (`cms/…`) | Tabs: Settings (+ `BannerPositioner` to set banner focal points), Services (+ `ServicePhotos`), Packages, Testimonials, FAQs, Estimator prices. `cms.ts` = API hooks |
| `/admin/gallery` | `gallery/` | `website` (`cms/gallery…`) | Upload/order photos, `CategoryMenu` for categories, `GalleryPreview` |
| `/admin/crm/*` | `crm/` | `crm` | `LeadsPage` (list/board, filters, date ordering), `LeadDetailPage` (timeline, status bar, follow-ups, convert, quotations), `FollowUpsPage`, `ClientsPage`, `ClientDetailPage`, `dialogs.tsx` (convert/lost/etc.), `labels.ts` (status/source labels & colours) |
| (inside lead page) | `crm/references/` | `crm` (lead images/items) | Images tab (design refs & venue photos/videos, compressed in the browser by `compress.ts`, video cover by `videoCover.ts`), Items tab (materials × qty × rate) |
| `/admin/materials` | `materials/` | `crm` (`materials/`) | Material catalog with default units & rates |
| `/admin/events/*` | `events/` | `crm` bookings + `operations` + `accounting` | `EventsPage` list, `BookingDetailPage` (event details, **printable event sheet** via print CSS), `TeamSection` (staff/vendors, conflicts), `EventTasksSection`, `BillingSection` (quoted/invoiced/received/spent/margin), `BookingForm` |
| `/admin/operations/*` | `ops/` | `operations` | `TasksPage`, `TaskItem`, `VendorsPage`, `VendorUpcomingJobs` |
| `/admin/accounts/*` | `accounts/` | `accounting` | Invoices & quotations (`SalesDocs`, `DocumentEditor`, `QuotationImages`), `Receipts`, `Expenses`, `Ledgers` (+ statement), `Vouchers`, `Reports`, `Settings`. `calc.ts` mirrors GST maths for live previews (server is still the source of truth) |
| `/admin/analytics` | `analytics/` | `analytics` | `AnalyticsPage` with Recharts charts (`chartkit.tsx`, `chartTheme.ts`), "show as table", Excel export |
| `/admin/users` | `settings/UsersPage.tsx` | `accounts` (`users/`) | Owner manages staff |
| `/admin/profile` | `settings/ProfilePage.tsx` | `accounts` (`auth/me/`, change password) | Own profile |

> Naming trap: frontend `admin/accounts/` = **accounting** (billing). Users live in `admin/settings/`.
> On the backend, `apps/accounts` = users and `apps/accounting` = billing.

### How an admin module is built

Each module has an `api.ts` with TypeScript types and TanStack Query hooks
(`useLeads`, `useCreateLead`, …) wrapping the shared axios client. Pages use those hooks plus
`react-hook-form` + `zod` for forms. After a mutation, hooks invalidate the related queries so
lists refresh.

---

## 10. Shared frontend code

`src/shared/`

| File | What it does |
|---|---|
| `api/client.ts` | The axios instance (`/api/v1`). Keeps the access token **in memory only**, adds it to requests, auto-refreshes on 401 (one refresh shared by parallel requests), `apiErrorMessage()` turns DRF errors into readable text |
| `auth/AuthContext.tsx` | `AuthProvider`: restores the session from the refresh cookie on load, `login`, `logout`, `hasRole` |
| `auth/useAuth.ts`, `RequireAuth.tsx`, `roles.ts` | Hook, route guard, role types/labels |
| `format.ts` | `formatINR`, `formatAmount`, WhatsApp/tel/maps links, phone pretty-printing |
| `dates.ts` | Date formatting helpers |
| `ui/` | `Button`, `Field`, `DateField`, `MultiSelectField`, `Modal`, `Drawer`, `Spinner`, `ErrorBoundary` |

---

## 11. Build, pre-rendering and SEO

```bash
cd frontend
npm run dev       # http://localhost:5173 (needs Django on :8000)
npm run build     # production build — Django must be running
npm run preview   # serve dist/ like production on :4173
npm run lint      # oxlint
```

`npm run build` does four things:

1. `tsc -b` — type-check.
2. `vite build` — browser bundle into `dist/`.
3. `vite build --ssr src/entry-server.tsx` — a Node version of the app into `dist-ssr/`.
4. `node scripts/prerender.mjs` — for every public route (plus one per service slug fetched
   from the API) it renders real HTML with data and SEO tags, writes `dist/<route>/index.html`,
   `dist/404.html`, `dist/spa.html` (empty shell for `/admin`), `sitemap.xml`, `robots.txt`.

Env vars: `VITE_SITE_URL` (real domain for canonical URLs/sitemap), `PRERENDER_API_URL`.

Consequence: admin edits show to visitors immediately (pages refetch), but **Google sees them
only after the next build** (i.e. the next deploy).

Pages embed data as a JSON block, not an inline script, because the production
Content-Security-Policy forbids inline scripts.

---

## 12. Deployment (`deploy.sh`)

Run as root on an Ubuntu 24.04 VPS: `bash deploy.sh`. First run installs; later runs update.

1. Installs packages: nginx, PostgreSQL, Python, Pango (for PDFs), certbot, ufw, Node 22.
2. Creates the `mitra` user, clones/pulls the repo into `/var/www/mitra-events`.
3. Backend: venv, `pip install`, `migrate`, `collectstatic`.
4. systemd service `mitra-backend` running **gunicorn** (3 workers) on `127.0.0.1:8000` with prod settings.
5. Frontend: starts a temporary gunicorn on :8001 so the pre-renderer can read content, then `npm ci && npm run build`.
6. Runs `seed_materials` and `watermark_gallery`.
7. nginx: HTTPS (Let's Encrypt), security headers + strict CSP, rate limits on login, upload size
   limits (25 MB normally, 110 MB for lead video uploads), routes:
   - `/api/`, `/django-admin/` → Django
   - `/static/`, `/media/` → files on disk
   - `/admin/*` → `dist/spa.html`
   - public paths → pre-rendered `index.html`, otherwise `404.html`
8. Health check. First-time: create the owner with `createsuperuser` (prod settings).

---

## 13. Roles and permissions, end to end

Enforced in the backend views (`RoleAccess` + `get_queryset` filters). The frontend's `nav.ts`
and route guards only hide what you can't use.

| Area | Owner | Manager | Staff | Accountant |
|---|---|---|---|---|
| Dashboard | team-wide | team-wide | own events/tasks/follow-ups | yes |
| Website content, gallery | edit | edit | — | — |
| Leads | all, assign, delete, convert | same | only assigned to them | read |
| Clients | edit | edit | own leads'/events' | read + billing details |
| Events/bookings | edit | edit | ones they coordinate/are assigned (read) | read |
| Tasks | all | all | own events; own tasks | read |
| Vendors, team assignment | edit | edit | read | read |
| Materials | edit | edit | read (API) | read (API) |
| Quotations | full | full | — | full |
| Invoices, receipts, expenses, ledgers, vouchers | full | view | — | full |
| Accounting reports & margins | yes | — | — | yes |
| Accounting settings | edit | view | — | edit |
| Analytics | all | no expenses/profit | — | money & bookings |
| Users | manage | — | — | — |

---

## 14. A customer's journey through the code

| Step | What happens | Code |
|---|---|---|
| 1. Visitor enquires | Form/estimator posts to the API; lead created with status *New* | `public/components/EnquiryForm.tsx`, `Estimator.tsx` → `website/views.EnquiryView` → `crm/services.create_lead` |
| 2. Sidebar badge | New-lead count appears for staff | `admin/layout/AdminLayout.tsx` → `crm/leads/pipeline/` |
| 3. Work the lead | Assign, call, note, follow-ups, status changes — all on the timeline | `admin/crm/LeadDetailPage.tsx` → `crm/views.LeadViewSet` → `crm/services` |
| 4. Collect references | Design images, venue photos/videos, materials list | `admin/crm/references/*` → `crm/references_api.py`, `references.py` |
| 5. Quote | Quotation created from the lead; marking *Sent* moves the lead to *Quotation sent* | `admin/accounts/DocumentEditor.tsx` → `accounting/services.save_quotation`, `set_quotation_status` → `crm.services.quotation_sent` |
| 6. Win | Convert → client (matched by phone) + booking `BK/…`; quotation moves to the booking | `crm/services.convert_to_booking` |
| 7. Prepare | Assign team & vendors (conflict warning), add standard checklist, print event sheet | `admin/events/*` → `operations/services.py` |
| 8. Bill | Quotation → draft invoice → Issue (`INV/…`, posted to journal), PDF | `accounting/services.quotation_to_invoice`, `issue_invoice`, `exports.py` |
| 9. Get paid / spend | Receipts applied to invoices; expenses with bills; vendor payments | `accounting/services.create_receipt`, `save_expense`, `create_voucher` |
| 10. Review | Event margin, P&L/GST reports, analytics | `accounting/views.BookingFinanceView`, `reports.py`, `analytics/metrics.py` |

---

## 15. "Where do I change…?" cheat sheet

| I want to change… | Go to |
|---|---|
| Lead stages or their rules | `backend/apps/crm/models.py` (`Lead.Status`) + `crm/services.py`; labels/colours in `frontend/src/admin/crm/labels.ts` |
| Standard event checklist | `backend/apps/operations/services.py` → `STANDARD_CHECKLIST` |
| Estimator formula | `backend/apps/website/estimator.py` (prices are in Admin → Website → Estimator) |
| Event types | `backend/apps/core/choices.py` (+ migrations) and `frontend/src/public/api.ts` (`EventType`, labels) |
| Material units | `backend/apps/crm/units.py` |
| Who can do what | the view's `read_roles` / `write_roles` and `get_queryset()`; then `frontend/src/admin/layout/nav.ts` and route guards in `AdminApp.tsx` |
| Sidebar menu | `frontend/src/admin/layout/nav.ts` |
| Invoice/quotation PDF look | `backend/templates/pdf/document.html`, `base.html`; data in `accounting/exports.py` |
| GST maths | `backend/apps/accounting/calc.py` (and the preview mirror `frontend/src/admin/accounts/calc.ts`) |
| Watermark look | `backend/apps/website/watermark.py` |
| Upload limits | `backend/apps/core/validators.py`, `crm/references.py`, and nginx `client_max_body_size` in `deploy.sh` |
| Rate limits | `DEFAULT_THROTTLE_RATES` in `config/settings/base.py` (+ nginx login limit) |
| SEO titles / schema | `frontend/src/public/Seo.tsx`, `head.ts`; per-service SEO fields in the CMS |
| Public page layout / header / footer | `frontend/src/public/PublicLayout.tsx` |
| Server / domain / CSP | `deploy.sh` |

### Adding a new feature — checklist

1. Model in the right app → `makemigrations` → `migrate`.
2. Rules in `services.py` (raise `ValidationError` for user errors).
3. Serializer + view with `RoleAccess` roles and a row-filtered `get_queryset()`.
4. Route in the app's `urls.py`.
5. Tests in `apps/<app>/tests/`; run `pytest`.
6. Frontend: types + hooks in the module's `api.ts`, the page/component, route in `AdminApp.tsx`, nav item in `nav.ts` if needed.
7. `npm run build` to make sure it type-checks.

---

## 16. Ground rules

- **No Docker** — everything runs directly on the machine/server.
- **Own Tally-style accounting** — no Tally integration.
- **No email/WhatsApp notifications on new enquiries** for now (owner's decision).
- **Never delete history** — deactivate users/vendors/materials, cancel bookings/invoices/receipts.
- **Money is `Decimal`**, phones are `+91XXXXXXXXXX`, dates use the Indian financial year.
- **The API is the source of truth** for permissions and calculations; the frontend only mirrors them.
- Work phase by phase; the owner commits changes (don't auto-commit).
