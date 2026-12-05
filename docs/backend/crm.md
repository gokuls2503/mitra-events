# `apps/crm` — leads, clients and bookings

The sales side: an enquiry comes in as a **Lead**, is worked through a pipeline, and becomes a
**Client** + **Booking** when won.

## Models

| Model | Purpose |
|---|---|
| `Client` | A customer. **Unique by phone** — repeat customers link to the same row. Has `gstin` for business clients |
| `Lead` | An enquiry moving through the pipeline. Contact details, event types/dates/times, venue, guests, budget, message, source, status, `assigned_to`, optional `service`/`package`, `estimate` JSON snapshot |
| `LeadActivity` | Timeline entry on a lead. System kinds (CREATED, STATUS, ASSIGNED, FOLLOW_UP, CONVERTED, QUOTATION) are written by services; NOTE/CALL/WHATSAPP/MEETING are typed by staff |
| `FollowUp` | Scheduled action (call, WhatsApp, meeting, site visit, email) with `due_at`, `assigned_to`, `completed_at`, `outcome` |
| `Booking` | A confirmed event. Number `BK/<FY>/0001`, client, optional lead (1:1), title, event types, dates/times, venue, guests, `agreed_amount` (before GST), status, coordinator. **Never deleted — cancel it** |
| `LeadImage` | Reference photos/videos on a lead: section `design` or `stage` (venue); source `ours` or `client` |
| `MaterialCatalog` | Predefined decoration materials with default unit & rate. Made inactive, never deleted |
| `LeadItem` | Materials planned for a lead (name/unit/rate **copied** from the catalog so later catalog edits don't rewrite plans) |

### Things worth knowing

- **`event_type` vs `event_types`** (`EventTypesMixin`): a lead/booking/quotation can have
  several event types. `event_types` is the full ordered list; `event_type` is kept in sync as
  the first one (used by filters, analytics, documents). Set either; `save()` syncs the other.
- **Two "coordinator" fields**: `coordinator` is an app user (gets access + tasks);
  `coordinator_text` / `coordinator_phone` is a name typed by hand for display.
- References (images/items) belong to the **lead**; after conversion the booking reaches them
  through `booking.lead`.

## Pipeline

```
NEW → CONTACTED → MEETING → QUOTATION_SENT → NEGOTIATION → WON / LOST
```

Rules, all in `services.py`:

- `create_lead()` — links to an existing client with the same phone; logs "Enquiry received via …".
- `change_status()` — you **can't set WON directly** (must convert). LOST needs a reason and
  deletes pending follow-ups. A lead that already has a booking can't change status.
- `assign()` — moves the previous owner's pending follow-ups to the new assignee.
- `complete_follow_up()` — records outcome on the timeline.
- `convert_to_booking()` — locks the lead, finds/creates the client (`client_for_lead`),
  creates the booking, moves any quotations from the lead onto the booking, sets WON, clears
  follow-ups. Lost leads must be re-opened first.
- `quotation_created()` / `quotation_sent()` — **called by accounting**. Marking a quotation
  as *sent* moves an early-stage lead to QUOTATION_SENT.

Creating a lead in the admin with status WON does create + convert in one transaction (owner/manager only).

## Who sees what (enforced in `views.py`)

Role tuples at the top of `views.py`: `ALL_ROLES`, `SALES_ROLES` (Owner/Manager/Staff), `MANAGERS` (Owner/Manager).

| | Owner / Manager | Staff | Accountant |
|---|---|---|---|
| Leads | all; assign, delete, convert | only leads assigned to them; new leads they enter are self-assigned | read-only |
| Clients | all; add/edit | only clients from their leads/events | read + edit (billing details) |
| Bookings | all; create/edit/cancel | only ones they coordinate or are assigned to (read) | read-only |
| Materials catalog | edit | read | read |

`staff_bookings(user)` is the shared helper for "events this staff member works on" — it's
reused by operations and lead references.

## Endpoints (`/api/v1/crm/...`)

```
leads/                         CRUD + filters: status, source, assigned_to, client, event_type,
                               open, board, mine, unassigned, created_from/to; ?ordering=date
leads/<id>/status/             POST {status, lost_reason, note}
leads/<id>/assign/             POST {assigned_to}
leads/<id>/activities/         GET timeline / POST a manual note
leads/<id>/convert/            POST booking (+ client) details
leads/phone-matches/?phone=    existing clients/leads with this number
leads/pipeline/                board counts per status
leads/<id>/images/             GET / POST upload (photo or video)
leads/<id>/items/              GET / POST material lines
lead-images/<id>/  lead-items/<id>/   PATCH / DELETE; lead-items/<id>/save-to-materials/
materials/  (+ materials/choices/)    catalog
clients/  follow-ups/ (+ /<id>/complete/)  bookings/
```

`?ordering=date` on leads (current uncommitted work) sorts by earliest event date, leads with
no date last, then A–Z.

## Uploads (`references.py`)

Images are re-checked and re-encoded on the server even though the browser already shrinks
them: ≤5 MB, must really be JPEG/PNG/WebP, rotated per EXIF, saved as a 1600px JPEG plus a
480px thumbnail, random filename. Videos: ≤100 MB, file signature must be MP4/MOV/WebM.
Limits: 60 images and 15 videos per section. Units for materials are a fixed list in
`units.py` (edit there; no migration needed).

## Commands & tests

- `seed_crm` — demo leads ("Demo Lead N"), follow-ups, bookings. `seed_materials` — starter catalog.
- Tests: `test_crm.py`, `test_references.py`.
