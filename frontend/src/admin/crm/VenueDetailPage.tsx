import clsx from 'clsx'
import { ArrowLeft, MapPin, Pencil, Phone, User } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'

import { useAuth } from '@/shared/auth/useAuth'
import { fmtDate, fromNow } from '@/shared/dates'
import { formatINR, telLink } from '@/shared/format'
import { Button } from '@/shared/ui/Button'
import { Modal } from '@/shared/ui/Modal'

import { DeleteButton, EmptyState, FormError, QueryState } from '../kit'
import { crm, useCrmMutation, useVenue, useVenueLeads } from './api'
import { LeadStatusPill } from './StatusPills'
import { VenueForm } from './VenuesPage'

type Filter = 'ALL' | 'WON' | 'LOST'

export default function VenueDetailPage() {
  const id = Number(useParams().id)
  const navigate = useNavigate()
  const { hasRole } = useAuth()
  const { data: venue, isLoading, error } = useVenue(id)
  const { data: leads } = useVenueLeads(id)
  const remove = useCrmMutation(crm.deleteVenue)
  const [editing, setEditing] = useState(false)
  const [filter, setFilter] = useState<Filter>('ALL')

  if (isLoading || error || !venue) return <QueryState isLoading={isLoading} error={error} />
  // Only hall-referral enquiries are listed (the server sends no others).
  const shown = (leads ?? []).filter((l) => filter === 'ALL' || l.status === filter)
  const tabs: [Filter, string, number][] = [
    ['ALL', 'Total', venue.lead_count],
    ['WON', 'Won', venue.won_count],
    ['LOST', 'Lost', venue.lost_count],
  ]

  return (
    <div>
      <Link to="/admin/crm/venues" className="mb-3 inline-flex items-center gap-1 text-sm text-stone-600 hover:text-brand-700">
        <ArrowLeft className="size-4" /> All venues
      </Link>
      <div className="mb-6 flex flex-wrap items-start gap-4">
        <div>
          <h2 className="font-display text-3xl font-semibold text-brand-800">{venue.name}</h2>
          <p className="text-sm text-stone-600">Added {fmtDate(venue.created_at)}</p>
        </div>
        <div className="flex flex-wrap gap-2 sm:ml-auto">
          {venue.incharge_phone && (
            <a
              href={telLink(venue.incharge_phone)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm hover:bg-stone-50"
            >
              <Phone className="size-4" /> {venue.incharge_phone}
            </a>
          )}
          {hasRole('OWNER', 'MANAGER', 'STAFF') && (
            <Button variant="secondary" onClick={() => setEditing(true)}>
              <Pencil className="size-4" /> Edit
            </Button>
          )}
          {hasRole('OWNER', 'MANAGER') && (
            <DeleteButton pending={remove.isPending} onDelete={() => remove.mutate(venue.id, { onSuccess: () => navigate('/admin/crm/venues') })} />
          )}
        </div>
      </div>
      <FormError error={remove.error} />

      <div className="grid gap-6 lg:grid-cols-[20rem_1fr]">
        <section className="space-y-3 rounded-xl border border-stone-200 bg-white p-5 text-sm">
          <p className="flex items-center gap-2">
            <User className="size-4 text-stone-400" />
            {venue.incharge_name || <span className="text-stone-400">No in-charge saved</span>}
          </p>
          <p className="flex items-center gap-2">
            <MapPin className="size-4 text-stone-400" />
            {venue.place || <span className="text-stone-400">No place saved</span>}
          </p>
          {venue.notes && <p className="rounded-lg bg-stone-50 p-2 whitespace-pre-line text-stone-700">{venue.notes}</p>}
          <dl className="grid grid-cols-3 gap-2 border-t border-stone-100 pt-3 text-center">
            {(
              [
                ['Total', venue.lead_count, 'text-stone-900'],
                ['Won', venue.won_count, 'text-green-700'],
                ['Lost', venue.lost_count, 'text-stone-500'],
              ] as const
            ).map(([label, n, tone]) => (
              <div key={label}>
                <dt className="text-xs text-stone-500">{label}</dt>
                <dd className={`text-xl font-semibold tabular-nums ${tone}`}>{n}</dd>
              </div>
            ))}
          </dl>
        </section>

        <section>
          <h3 className="mb-2 font-sans text-sm font-semibold tracking-wide text-stone-800 uppercase">Hall referral enquiries</h3>
          <div role="tablist" aria-label="Show" className="mb-3 flex gap-1">
            {tabs.map(([value, label, n]) => (
              <button
                key={value}
                role="tab"
                aria-selected={filter === value}
                onClick={() => setFilter(value)}
                className={clsx('h-9 rounded-full px-4 text-sm', filter === value ? 'bg-brand-700 text-white' : 'bg-white text-stone-600 ring-1 ring-stone-200')}
              >
                {label} ({n})
              </button>
            ))}
          </div>
          {leads && shown.length === 0 && (
            <EmptyState>
              {filter === 'ALL' ? 'No hall-referral enquiries from this hall yet.' : `No ${filter === 'WON' ? 'won' : 'lost'} enquiries from this hall.`}
            </EmptyState>
          )}
          <ul className="space-y-2">
            {shown.map((l) => (
              <li key={l.id}>
                <Link
                  to={l.booking ? `/admin/events/${l.booking.id}` : `/admin/crm/leads/${l.id}`}
                  className="flex flex-wrap items-center gap-3 rounded-lg border border-stone-200 bg-white p-3 text-sm hover:border-brand-300"
                >
                  <span className="font-medium text-brand-800">{l.name}</span>
                  <LeadStatusPill status={l.status} label={l.status_label} />
                  {l.booking && <span className="text-xs font-medium text-green-700">{l.booking.number}</span>}
                  <span className="text-stone-500">
                    {l.event_date ? `${fmtDate(l.event_date)} · ` : ''}received {fromNow(l.created_at)}
                    {l.assigned_to_name ? ` · ${l.assigned_to_name}` : ''}
                  </span>
                  {l.booking?.agreed_amount && <span className="ml-auto font-medium">{formatINR(l.booking.agreed_amount)}</span>}
                </Link>
              </li>
            ))}
          </ul>
        </section>
      </div>

      <Modal wide open={editing} title="Edit venue" onClose={() => setEditing(false)}>
        {editing && <VenueForm venue={venue} onDone={() => setEditing(false)} />}
      </Modal>
    </div>
  )
}
