import { useEffect, useRef, useState } from 'react'
import { Controller, useForm } from 'react-hook-form'
import { Link, useNavigate } from 'react-router-dom'

import { useAuth } from '@/shared/auth/useAuth'
import { fmtDate } from '@/shared/dates'
import { prettyPhone } from '@/shared/format'
import { Button } from '@/shared/ui/Button'
import { DateField } from '@/shared/ui/DateField'
import { PHONE_INPUT, SelectField, TextAreaField, TextField } from '@/shared/ui/Field'
import { Modal } from '@/shared/ui/Modal'
import { MultiSelectField } from '@/shared/ui/MultiSelectField'

import { FormError } from '../kit'
import { crm, useCrmMutation, useTeam, type Lead, type LeadStatus, type PhoneMatches } from './api'
import { EVENT_TYPES, LEAD_SOURCES, LEAD_STATUSES } from './labels'
import { MobileNumbers } from './MobileNumbers'
import { fromEntries, type MobileEntry } from './phoneTags'
import { VenueSelect } from './VenueSelect'
import { VENUE_LIST_ID, VenueSuggestions } from './VenueSuggestions'

// --- Status change -------------------------------------------------------------

export function StatusDialog({ lead, target, onClose }: { lead: Lead; target: LeadStatus | null; onClose: () => void }) {
  const [reason, setReason] = useState('')
  const [note, setNote] = useState('')
  const mutation = useCrmMutation(crm.changeStatus)
  const label = LEAD_STATUSES.find((s) => s.value === target)?.label

  return (
    <Modal open={target !== null} title={`Move ${lead.name} to “${label}”`} onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault()
          if (target) mutation.mutate({ id: lead.id, status: target, lost_reason: reason, note }, { onSuccess: onClose })
        }}
      >
        {target === 'LOST' && (
          <TextField
            label="Why was it lost? *"
            required
            autoFocus
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="e.g. Budget too low, chose another decorator, event cancelled"
          />
        )}
        <TextAreaField label="Note (optional)" value={note} onChange={(e) => setNote(e.target.value)} rows={2} />
        {(target === 'LOST' || target === 'CANCELLED') && <p className="text-xs text-stone-500">Pending follow-ups for this lead will be removed.</p>}
        <FormError error={mutation.error} />
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" loading={mutation.isPending} variant={target === 'LOST' ? 'danger' : 'primary'}>
            Move to {label}
          </Button>
        </div>
      </form>
    </Modal>
  )
}

// --- New lead -------------------------------------------------------------------

interface NewLeadValues {
  name: string
  email: string
  source: string
  event_types: Lead['event_types']
  event_date: string
  status: LeadStatus
  lost_reason: string
  setup_date: string
  setup_time: string
  venue: string
  guest_count: string
  budget: string
  message: string
  assigned_to: string
}

export function NewLeadDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  return (
    <Modal wide open={open} title="New lead" onClose={onClose}>
      <NewLeadForm onClose={onClose} />
    </Modal>
  )
}

function NewLeadForm({ onClose }: { onClose: () => void }) {
  const { user, hasRole } = useAuth()
  const navigate = useNavigate()
  const { data: team } = useTeam()
  const mutation = useCrmMutation(crm.createLead)
  const [mobiles, setMobiles] = useState<MobileEntry[]>([{ digits: '', tag: 'P' }])
  const [existing, setExisting] = useState<{ phone: string; found: PhoneMatches } | null>(null)
  const checked = useRef(new Set<string>())
  const { register, handleSubmit, control, watch } = useForm<NewLeadValues>({
    defaultValues: { source: 'PHONE', status: 'NEW', event_types: [], assigned_to: hasRole('STAFF') ? String(user?.id) : '' },
  })
  const status = watch('status')
  const won = status === 'WON'
  // Won confirms the booking at once, which only the owner or a manager may do.
  const statuses = hasRole('OWNER', 'MANAGER') ? LEAD_STATUSES : LEAD_STATUSES.filter((s) => s.value !== 'WON')

  // Each complete number is looked up once; a known client or lead opens a warning popup.
  useEffect(() => {
    for (const { digits } of mobiles) {
      if (!/^[6-9]\d{9}$/.test(digits) || checked.current.has(digits)) continue
      checked.current.add(digits)
      crm
        .phoneMatches(`+91${digits}`)
        .then((found) => (found.clients.length || found.leads.length) && setExisting({ phone: `+91${digits}`, found }))
        .catch(() => undefined) // a failed lookup never blocks entering the lead
    }
  }, [mobiles])

  const submit = (v: NewLeadValues) =>
    mutation.mutate(
      {
        ...v,
        // Emptied extra boxes are dropped, with their tags.
        ...fromEntries(mobiles),
        source: v.source as Lead['source'],
        event_date: v.event_date || null,
        lost_reason: v.status === 'LOST' ? v.lost_reason : '',
        setup_date: v.setup_date || null,
        setup_time: v.setup_time || null,
        guest_count: v.guest_count ? Number(v.guest_count) : null,
        budget: v.budget || null,
        assigned_to: v.assigned_to ? Number(v.assigned_to) : null,
      },
      { onSuccess: (lead) => navigate(`/admin/crm/leads/${lead.id}`) },
    )

  return (
    <form onSubmit={handleSubmit(submit)} className="grid gap-4 sm:grid-cols-2">
      <ExistingNumberDialog existing={existing} onClose={() => setExisting(null)} />
      <TextField label="Name *" required autoFocus {...register('name')} />
      <MobileNumbers values={mobiles} onChange={setMobiles} />
      <TextField label="Email" type="email" {...register('email')} />
      <SelectField label="How did they reach us?" options={LEAD_SOURCES} {...register('source')} />
      <SelectField label="Lead status" options={statuses} {...register('status')} />
      {status === 'LOST' && <TextField label="Why was it lost? *" required {...register('lost_reason')} />}
      {won && <p className="self-end text-sm text-stone-500 sm:pb-2">Saving confirms the booking, so event type, event date and venue are needed.</p>}
      <Controller
        control={control}
        name="event_types"
        render={({ field }) => <MultiSelectField label={won ? 'Event type *' : 'Event type'} options={EVENT_TYPES} value={field.value} onChange={field.onChange} />}
      />
      <Controller
        control={control}
        name="event_date"
        render={({ field }) => (
          <DateField label={won ? 'Event date *' : 'Event date'} required={won} value={field.value} onChange={field.onChange} onBlur={field.onBlur} />
        )}
      />
      <Controller
        control={control}
        name="setup_date"
        render={({ field }) => (
          <DateField label="Decor team date" hint="Leave blank if it's the event date" value={field.value} onChange={field.onChange} onBlur={field.onBlur} />
        )}
      />
      <TextField label="Decor team time" hint="When the decor team must arrive" type="time" {...register('setup_time')} />
      <Controller
        control={control}
        name="venue"
        render={({ field }) => <VenueSelect label={won ? 'Venue *' : 'Venue'} required={won} value={field.value ?? ''} onChange={field.onChange} />}
      />
      <div className="grid grid-cols-2 gap-3">
        <TextField label="Guests" type="number" min={1} {...register('guest_count')} />
        <TextField label="Budget (₹)" type="number" min={0} {...register('budget')} />
      </div>
      <TextAreaField label="Notes from the conversation" rows={3} className="sm:col-span-2" {...register('message')} />
      {hasRole('OWNER', 'MANAGER') && (
        <SelectField
          label="Assign to"
          options={[{ value: '', label: 'Unassigned' }, ...(team ?? []).map((m) => ({ value: String(m.id), label: m.full_name }))]}
          {...register('assigned_to')}
        />
      )}
      <div className="space-y-3 sm:col-span-2">
        <FormError error={mutation.error} />
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" loading={mutation.isPending}>
            {won ? 'Create lead and confirm booking' : 'Create lead'}
          </Button>
        </div>
      </div>
    </form>
  )
}

/** Warns that a number typed in the new lead form already belongs to a client or an earlier lead. */
function ExistingNumberDialog({ existing, onClose }: { existing: { phone: string; found: PhoneMatches } | null; onClose: () => void }) {
  const { clients, leads } = existing?.found ?? { clients: [], leads: [] }
  return (
    <Modal open={existing !== null} title="This number already exists" onClose={onClose}>
      <div className="space-y-4 text-sm">
        <p className="text-stone-700">
          <span className="font-medium tabular-nums">{existing && prettyPhone(existing.phone)}</span> is already saved for:
        </p>
        {clients.length > 0 && (
          <div>
            <p className="mb-1 text-xs font-semibold tracking-wide text-stone-500 uppercase">Clients</p>
            <ul className="space-y-1">
              {clients.map((c) => (
                <li key={c.id}>
                  <Link to={`/admin/crm/clients/${c.id}`} target="_blank" className="font-medium text-brand-800 hover:underline">
                    {c.name}
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        )}
        {leads.length > 0 && (
          <div>
            <p className="mb-1 text-xs font-semibold tracking-wide text-stone-500 uppercase">Leads</p>
            <ul className="space-y-1">
              {leads.map((l) => (
                <li key={l.id}>
                  <Link to={`/admin/crm/leads/${l.id}`} target="_blank" className="font-medium text-brand-800 hover:underline">
                    {l.name}
                  </Link>
                  <span className="text-stone-500">
                    {' · '}
                    {[l.venue, l.status_label, l.event_date && fmtDate(l.event_date)].filter(Boolean).join(' · ')}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        )}
        <p className="text-stone-500">Check it isn't the same enquiry before creating a new lead. The links open in a new tab.</p>
        <div className="flex justify-end">
          <Button type="button" onClick={onClose}>
            OK, continue
          </Button>
        </div>
      </div>
    </Modal>
  )
}

// --- Convert to booking ----------------------------------------------------------

interface ConvertValues {
  title: string
  event_types: Lead['event_types']
  event_date: string
  end_date: string
  start_time: string
  setup_date: string
  setup_time: string
  venue: string
  venue_address: string
  agreed_amount: string
  coordinator: string
  coordinator_text: string
  coordinator_phone: string
  notes: string
  client_name: string
  client_email: string
  client_address: string
  client_gstin: string
}

export function ConvertDialog({ lead, open, onClose }: { lead: Lead; open: boolean; onClose: () => void }) {
  return (
    <Modal wide open={open} title={`Confirm booking for ${lead.name}`} onClose={onClose}>
      <ConvertForm lead={lead} onClose={onClose} />
    </Modal>
  )
}

function ConvertForm({ lead, onClose }: { lead: Lead; onClose: () => void }) {
  const navigate = useNavigate()
  const { data: team } = useTeam()
  const mutation = useCrmMutation(crm.convert)
  // Everything filled in on Edit enquiry carries over, so nothing is typed twice.
  const coordinator = lead.coordinator ?? lead.assigned_to
  const { register, handleSubmit, control } = useForm<ConvertValues>({
    defaultValues: {
      title: `${lead.name} — ${lead.event_type_label || 'Event'}`,
      event_types: lead.event_types.length ? lead.event_types : lead.event_type ? [lead.event_type] : [],
      event_date: lead.event_date ?? '',
      end_date: lead.end_date ?? '',
      start_time: lead.start_time?.slice(0, 5) ?? '',
      setup_date: lead.setup_date ?? '',
      setup_time: lead.setup_time?.slice(0, 5) ?? '',
      venue: lead.venue,
      venue_address: lead.venue_address,
      agreed_amount: lead.budget ?? '',
      coordinator: coordinator ? String(coordinator) : '',
      coordinator_text: lead.coordinator_text,
      coordinator_phone: lead.coordinator_phone,
      notes: lead.message,
      client_name: lead.name,
      client_email: lead.email,
    },
  })

  const submit = (v: ConvertValues) =>
    mutation.mutate(
      {
        id: lead.id,
        ...v,
        end_date: v.end_date || null,
        start_time: v.start_time || null,
        setup_date: v.setup_date || null,
        setup_time: v.setup_time || null,
        agreed_amount: v.agreed_amount || null,
        coordinator: v.coordinator ? Number(v.coordinator) : null,
        package: lead.package,
      },
      { onSuccess: (booking) => navigate(`/admin/events/${booking.id}`) },
    )

  return (
    <form onSubmit={handleSubmit(submit)} className="space-y-5">
      <fieldset className="grid gap-4 sm:grid-cols-2">
        <legend className="mb-2 text-sm font-semibold text-stone-800">Event</legend>
        <TextField label="Booking title *" required className="sm:col-span-2" {...register('title')} />
        <Controller
          control={control}
          name="event_types"
          render={({ field }) => <MultiSelectField label="Event type *" options={EVENT_TYPES} value={field.value} onChange={field.onChange} />}
        />
        <TextField label="Amount (₹, before GST)" type="number" min={0} {...register('agreed_amount')} />
        <Controller
          control={control}
          name="event_date"
          render={({ field }) => <DateField label="Event date *" required value={field.value} onChange={field.onChange} onBlur={field.onBlur} />}
        />
        <Controller
          control={control}
          name="end_date"
          render={({ field }) => <DateField label="End date (multi-day events)" value={field.value} onChange={field.onChange} onBlur={field.onBlur} />}
        />
        <TextField label="Handover time" hint="When the decor is handed over to the client" type="time" {...register('start_time')} />
        <TextField label="Coordinator" placeholder="Type the coordinator's name" {...register('coordinator_text')} />
        <TextField label="Coordinator number" {...PHONE_INPUT} placeholder="98765 43210" {...register('coordinator_phone')} />
        <Controller
          control={control}
          name="setup_date"
          render={({ field }) => (
            <DateField label="Decoration date" hint="Leave blank if it's the event date" value={field.value} onChange={field.onChange} onBlur={field.onBlur} />
          )}
        />
        <TextField label="Decoration start time" type="time" {...register('setup_time')} />
        <TextField label="Venue *" required list={VENUE_LIST_ID} autoComplete="off" {...register('venue')} />
        <VenueSuggestions />
        <Controller
          control={control}
          name="coordinator"
          // Controlled, so the saved staff member stays selected even if the team list loads after the form.
          render={({ field }) => (
            <SelectField
              label="Assigned staff"
              hint="The app user who can open this event and gets its tasks"
              options={[{ value: '', label: 'Not yet assigned' }, ...(team ?? []).map((m) => ({ value: String(m.id), label: m.full_name }))]}
              {...field}
            />
          )}
        />
        <TextAreaField label="Venue address" rows={2} className="sm:col-span-2" {...register('venue_address')} />
        <TextAreaField label="Notes" rows={2} className="sm:col-span-2" {...register('notes')} />
      </fieldset>
      <fieldset className="grid gap-4 border-t border-stone-100 pt-4 sm:grid-cols-2">
        <legend className="mb-2 text-sm font-semibold text-stone-800">
          Client{' '}
          {lead.client ? (
            <span className="font-normal text-stone-500">(existing — {lead.client_name})</span>
          ) : (
            <span className="font-normal text-stone-500">(new, from {lead.phone})</span>
          )}
        </legend>
        <TextField label="Client name" {...register('client_name')} />
        <TextField label="Client email" type="email" {...register('client_email')} />
        <TextAreaField label="Billing address" rows={2} {...register('client_address')} />
        <TextField
          label="GSTIN (business clients)"
          maxLength={15}
          placeholder="33AABCU9603R1ZU"
          hint="Leave blank for individuals."
          autoCapitalize="characters"
          spellCheck={false}
          className="[&_input]:uppercase"
          {...register('client_gstin')}
        />
      </fieldset>
      <FormError error={mutation.error} />
      <div className="flex justify-end gap-2">
        <Button type="button" variant="secondary" onClick={onClose}>
          Cancel
        </Button>
        <Button type="submit" loading={mutation.isPending}>
          Confirm booking
        </Button>
      </div>
    </form>
  )
}
