# `apps/analytics` — business analytics

A read-only app: no models. It aggregates CRM, bookings and the accounting journal for
**Admin → Business analytics**.

## Files

| File | What's in it |
|---|---|
| `metrics.py` | All the calculations |
| `views.py` | One endpoint, role-based visibility, Excel export |
| `urls.py` | `GET /api/v1/analytics/overview/` |

## How the numbers are computed (`metrics.py`)

- **Revenue, expenses, profit** come from the **same journal lines as the P&L report**
  (income ledgers minus expense ledgers, GST excluded). That's deliberate: the analytics page
  and the accounts can never disagree. If you change how P&L works, check this too.
- `money()` — revenue, expenses, profit & margin, collected (receipts).
- `bookings()` — count, booked value, average; by month and by event type.
- `leads()` — where this period's leads are now, sources with conversion, lost reasons.
- `top_clients()` — by value, with amounts still due.
- `team()` — performance per team member.
- `monthly_series()` — month-by-month rows for the charts.
- `overview()` — puts it all together, with comparison to either the **same period last year**
  (default — events are seasonal) or the **previous period** of equal length.

Periods: this/last month, this quarter (Indian FY quarters), this/last financial year, or
custom `from`/`to` dates.

## Who sees what (`views.OverviewView`)

| Role | Sees |
|---|---|
| Owner | everything |
| Manager | everything except expenses, profit and margins |
| Accountant | money and bookings sections (no leads/team) |
| Staff | no access |

The view passes `show_profit`, `show_leads`, `show_team` flags into `overview()`, so hidden
sections are never computed or sent — not just hidden in the UI. Adding `?export=xlsx`
returns the whole overview as an Excel file.

## Tests

`apps/analytics/tests/test_analytics.py`.
