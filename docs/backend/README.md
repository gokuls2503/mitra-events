# Backend guide — start here

This folder explains the Django backend of the Mitra Events project, one file per app.
Read this page first, then the app you're about to work on.

| File | App | What it covers |
|---|---|---|
| [core.md](core.md) | `apps/core` | Shared building blocks: base models, permissions, numbering, validators |
| [accounts.md](accounts.md) | `apps/accounts` | Users, roles, login / JWT auth |
| [website.md](website.md) | `apps/website` | Public site content (CMS), cost estimator, enquiry form, gallery watermark |
| [crm.md](crm.md) | `apps/crm` | Leads, pipeline, follow-ups, clients, bookings, lead references & materials |
| [operations.md](operations.md) | `apps/operations` | Vendors, event team assignments, tasks, dashboard |
| [accounting.md](accounting.md) | `apps/accounting` | Tally-style double-entry books, GST, quotations, invoices, receipts, expenses, reports, PDFs |
| [analytics.md](analytics.md) | `apps/analytics` | Business analytics overview page |

---

## 1. What the system is

One Django REST API serving two frontends (both in `frontend/`, React + Vite):

- **Public website** — reads content from `/api/v1/website/...`, posts enquiries.
- **Admin app** (`/admin` in the React app) — staff log in and use everything else.

Django's own admin is still mounted at `/django-admin/` but only for emergencies.

Stack: **Django 5.2, Django REST Framework, PostgreSQL, SimpleJWT, django-filter,
drf-spectacular (Swagger), WeasyPrint (PDFs), openpyxl (Excel), Pillow (images)**.
No Docker (project rule) — everything runs directly on the machine.

## 2. Folder layout

```
backend/
├── manage.py                  # defaults to config.settings.dev
├── config/
│   ├── settings/base.py       # everything shared; reads backend/.env
│   ├── settings/dev.py        # DEBUG=True
│   ├── settings/prod.py       # HTTPS, HSTS, DB cache for throttles, NUM_PROXIES=1
│   └── urls.py                # mounts every app under /api/v1/
├── apps/
│   ├── core/  accounts/  website/  crm/  operations/  accounting/  analytics/
├── templates/pdf/             # WeasyPrint templates + fonts + lotus logo
├── media/                     # uploaded files (gitignored in practice)
├── gallery_originals/         # unstamped gallery originals (kept out of media/ on purpose)
├── conftest.py / pytest.ini   # tests
└── requirements.txt / requirements-dev.txt
```

Each app follows the same shape — learn it once:

| File | Role |
|---|---|
| `models.py` | Database tables |
| `serializers.py` | JSON ⇄ model conversion and input validation |
| `services.py` | **Business rules.** Anything that changes state in a meaningful way lives here |
| `views.py` | HTTP layer: permissions, querysets, filters; calls services |
| `urls.py` | Routes (mostly DRF routers) |
| `management/commands/` | `seed_*` demo-data commands and maintenance scripts |
| `tests/` | pytest tests |

**Golden rule of this codebase:** views stay thin; rules go in `services.py`. Services raise
Django `ValidationError`, and views convert it to a 400 response (`as_drf_error` in CRM,
`run()` in accounting). If you add a feature, put the logic in the service so the public form,
the admin API and other apps all get the same behaviour.

## 3. How apps depend on each other

```
core  ←  everyone (base models, permissions, numbering, EventType)
accounts  ←  everyone (User, Role)
website  ──create_lead()──▶  crm
crm  ◀──quotation_created/sent()──  accounting
operations  ──▶  crm.Booking (assignments & tasks hang off a booking)
accounting  ──▶  crm.Client, crm.Booking, crm.Lead, operations.Vendor
analytics  ──▶  reads crm + accounting (read-only)
```

The life of a customer, end to end:

1. Visitor submits the website form / estimator → **website** calls `crm.services.create_lead` → `Lead` (status *New*).
2. Staff work the lead in **crm**: calls, notes, follow-ups, status changes (all logged to the lead timeline).
3. A **quotation** is made in **accounting** from the lead; marking it *Sent* moves the lead to *Quotation sent*.
4. Lead is **converted** → `Client` (matched by phone) + `Booking` (`BK/2026-27/0001`).
5. **operations**: assign team & vendors, add the standard checklist of tasks, print the event sheet.
6. **accounting**: quotation → draft invoice → *Issue* (posts to the journal) → receipts, expenses.
7. **analytics** and accounting **reports** read it all back.

## 4. Running it

See the root `README.md` for full setup. The short version:

```bash
cd backend
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed_users     # demo login per role (DEBUG only)
.venv/bin/python manage.py seed_website
.venv/bin/python manage.py seed_crm
.venv/bin/python manage.py seed_ops
.venv/bin/python manage.py runserver
.venv/bin/pytest                          # run the tests
```

Swagger at http://127.0.0.1:8000/api/docs/ (DEBUG only) is the fastest way to see every
endpoint and try them.

## 5. Cross-cutting conventions

- **Settings** come from `backend/.env` via `django-environ` (`DJANGO_SECRET_KEY`, `DATABASE_URL`,
  `DJANGO_ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`, `CSRF_TRUSTED_ORIGINS`, `DJANGO_DEBUG`).
- **Every request is a transaction** (`ATOMIC_REQUESTS = True`): if a view errors, nothing it did is saved.
- **Auth by default**: `IsAuthenticated` everywhere unless a view opts out (`AllowAny` on public endpoints).
- **Roles**: `OWNER`, `MANAGER`, `STAFF`, `ACCOUNTANT`. Enforced in the API; the frontend only hides things.
- **Pagination**: 25 per page, `?page_size=` up to 500. Many admin lists turn pagination off.
- **Filtering/search/ordering**: `?status=…`, `?search=…`, `?ordering=…` via the default filter backends.
- **Throttles**: login 10/min, public forms 20/hour, estimator 300/hour.
- **Time zone** `Asia/Kolkata`; **financial year** April–March (see `core/numbering.py`).
- **Phones** are always stored normalised as `+91XXXXXXXXXX`.
- **Nothing important is deleted**: users are deactivated, bookings cancelled, invoices cancelled,
  vendors/materials made inactive. Keep it that way when you add features.
- **Money** is `Decimal`, never float.

## 6. Production

`deploy.sh` (repo root) sets up an Ubuntu 24.04 VPS: Postgres, nginx, gunicorn, Let's Encrypt,
Node for the frontend build. Production uses `DJANGO_SETTINGS_MODULE=config.settings.prod`.
nginx is the only proxy in front of gunicorn (that's why `NUM_PROXIES = 1`).

## 7. Project ground rules (agreed with the owner)

- No Docker.
- Accounting is our own Tally-like system — **no Tally integration**.
- No email/WhatsApp notifications for new enquiries for now; the admin sidebar shows a live count instead.
- Work phase by phase.
