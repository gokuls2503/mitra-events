# `apps/accounts` — users, roles and login

> Not to be confused with `apps/accounting` (the books). This app is about *user accounts*.

## Model

**`User`** (custom, `AUTH_USER_MODEL = "accounts.User"`)

- Logs in with **email** (no username). Emails are lower-cased.
- `full_name`, `phone`, `role`, `is_active`, `date_joined`.
- `is_staff` only controls access to Django's `/django-admin/`, not the React admin.
- **Never deleted** — deactivate (`is_active=False`) so leads, invoices etc. keep their history.

**`Role`**: `OWNER`, `MANAGER`, `STAFF`, `ACCOUNTANT`. This single field drives every
permission in the system (see `core/permissions.py`).

Passwords are hashed with **Argon2**; older hashes upgrade automatically on next login.

## Auth flow (JWT)

| Endpoint | What it does |
|---|---|
| `POST /api/v1/auth/login/` | Email + password → `{access, user}`. Also sets the refresh token as an **httpOnly cookie** (`mitra_refresh`, path `/api/v1/auth/`). Throttled 10/min |
| `POST /api/v1/auth/refresh/` | Reads the cookie, **blacklists the old refresh token**, returns a new access token + new cookie |
| `POST /api/v1/auth/logout/` | Blacklists the refresh token and clears the cookie |
| `GET/PATCH /api/v1/auth/me/` | Current user; can edit own name/phone (not email/role) |
| `POST /api/v1/auth/change-password/` | Needs current password; runs Django password validators |

- Access token: **15 minutes**, kept only in frontend memory, sent as `Authorization: Bearer …`.
- Refresh token: **7 days**, rotates on every use, JS can never read it.
- A deactivated user's refresh fails (`User.objects.get(..., is_active=True)`), so they're out
  within 15 minutes.

## User management

| Endpoint | Who | Notes |
|---|---|---|
| `/api/v1/users/` (GET, POST, PATCH) | Owner only | No DELETE. Filter `?role=`, `?is_active=`; search name/email/phone |
| `GET /api/v1/team/` | Any logged-in user | Active Owner/Manager/Staff — for "assign to" dropdowns |

Guard: the owner can't deactivate themselves or change their own role (prevents lock-out).

## Commands

`manage.py seed_users [--password X]` — creates `owner@`, `manager@`, `staff@`,
`accounts@mitra.local`. Refuses to run unless `DEBUG=True`. Prints a random password once.

## Tests

`apps/accounts/tests/test_auth.py` — login, refresh rotation, logout, throttling, owner-only
user management.
