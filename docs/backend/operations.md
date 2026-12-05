# `apps/operations` — running the event

Once a booking exists, this app handles **who works it** (team + vendors), **what needs
doing** (tasks), and the **dashboard** home screen.

## Models

| Model | Purpose |
|---|---|
| `Vendor` | Outside suppliers: florist, lighting, sound, catering, photography, tent, balloons, transport, labour, other. Contact info, GSTIN, `is_active`. **Can't be deleted once used on an event** — mark inactive |
| `EventAssignment` | One staff member **or** one vendor on a booking (DB constraint enforces exactly one). `role` ("Stage decor lead"), `report_time`, `agreed_cost` (what we pay the vendor), status PENDING/CONFIRMED/DONE/CANCELLED. A staff member can be on a booking only once |
| `Task` | To-do item, optionally tied to a booking: assignee, due date, priority (Low→Urgent), status TODO/IN_PROGRESS/DONE, completed_at/by |

## Business rules (`services.py`)

- **`STANDARD_CHECKLIST`** — the list "Add standard checklist" creates: (title, days before
  event, priority), e.g. "Order fresh flowers" 3 days before. **Edit this list to change the
  checklist.** Negative days = after the event. `add_standard_checklist()` skips titles that
  already exist, assigns tasks to the booking's coordinator, and never creates a task that's
  already overdue (pulls it to today).
- `set_task_status()` — fills/clears `completed_at` / `completed_by`.
- `conflicts_for(assignment)` — other live bookings with overlapping dates where the same
  person/vendor is assigned. Used to show a "double-booked" warning (it warns, doesn't block).

## Permissions

| | Owner / Manager | Staff | Accountant |
|---|---|---|---|
| Vendors | edit | read | read |
| Assignments | edit | read (own events) | read |
| Tasks | all | own events; can add tasks for themselves and tick off their own | read |

Staff see events they **coordinate or are assigned to** (`crm.views.staff_bookings`).

## Endpoints

```
GET  /api/v1/dashboard/                     role-aware "today" screen in one request
     /api/v1/ops/vendors/                   CRUD
     /api/v1/ops/assignments/               CRUD; list MUST filter by ?booking=, ?staff= or ?vendor=
                                            (+ ?status=, ?upcoming=). Each row includes `conflicts`
     /api/v1/ops/tasks/                     CRUD (?booking=, ?assigned_to=, ?status=, ?priority=, ?mine=,
                                            ?when=overdue|today|upcoming|undated|open|done)
POST /api/v1/ops/tasks/standard-checklist/  {booking}
```

### Dashboard (`DashboardView`)

Managers get team-wide numbers: new enquiries waiting for a first call, events in the next 7
days with prep progress (tasks done/total, staff & vendor counts, unconfirmed vendors), events
with no coordinator. Staff get only their own events, tasks and follow-ups. The frontend
refreshes it every minute.

The printable **event sheet** is built in the frontend from booking + assignment + task data;
it deliberately leaves prices and vendor costs off.

## Commands & tests

- `seed_ops` — demo vendors, teams, checklists (run after `seed_crm`).
- Tests: `test_operations.py`.
