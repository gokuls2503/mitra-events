import { Plus, Search } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useForm } from 'react-hook-form'
import { Link, useNavigate } from 'react-router-dom'

import { useAuth } from '@/shared/auth/useAuth'
import { Button } from '@/shared/ui/Button'
import { CONTACT_PHONE_INPUT, TextAreaField, TextField } from '@/shared/ui/Field'
import { Modal } from '@/shared/ui/Modal'

import { EmptyState, FormError, Pagination, QueryState, TABLE, TABLE_WRAP, THEAD } from '../kit'
import { crm, useCrmMutation, useVenues, type Venue } from './api'

const PAGE_SIZE = 25

export default function VenuesPage() {
  const { hasRole } = useAuth()
  const [search, setSearch] = useState('')
  const [debounced, setDebounced] = useState('')
  const [page, setPage] = useState(1)
  const [adding, setAdding] = useState(false)

  useEffect(() => {
    const t = setTimeout(() => {
      setDebounced(search)
      setPage(1)
    }, 300)
    return () => clearTimeout(t)
  }, [search])

  const { data, isLoading, error } = useVenues({ search: debounced, page, page_size: PAGE_SIZE })

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <label className="relative min-w-48 flex-1 sm:max-w-xs">
          <span className="sr-only">Search venues</span>
          <Search className="absolute top-2.5 left-3 size-4 text-stone-400" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search hall, in-charge, place…"
            className="w-full rounded-lg border border-stone-300 bg-white py-2 pr-3 pl-9 text-sm focus:border-brand-500 focus:ring-2 focus:ring-brand-200 focus:outline-none"
          />
        </label>
        {hasRole('OWNER', 'MANAGER', 'STAFF') && (
          <Button className="ml-auto" onClick={() => setAdding(true)}>
            <Plus className="size-4" /> Add venue
          </Button>
        )}
      </div>
      <p className="mb-3 text-xs text-stone-500">Enquiries whose “How did they reach us?” is Hall referral, counted under the hall typed as their venue.</p>
      <QueryState isLoading={isLoading} error={error} />
      {data && data.results.length === 0 && <EmptyState>{debounced ? 'No venues match.' : 'No venues yet.'}</EmptyState>}
      {data && data.results.length > 0 && (
        <>
          <div className={TABLE_WRAP}>
            <table className={TABLE}>
              <thead className={THEAD}>
                <tr>
                  <th className="px-4 py-3">Hall</th>
                  <th className="px-4 py-3">In-charge</th>
                  <th className="px-4 py-3">Number</th>
                  <th className="px-4 py-3">Place</th>
                  <th className="px-4 py-3" title="Hall-referral enquiries from this hall">
                    Total
                  </th>
                  <th className="px-4 py-3">Won</th>
                  <th className="px-4 py-3">Lost</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-stone-100">
                {data.results.map((v) => (
                  <tr key={v.id} className="hover:bg-brand-50">
                    <td className="px-4 py-3">
                      <Link to={`/admin/crm/venues/${v.id}`} className="font-medium text-brand-800 hover:underline">
                        {v.name}
                      </Link>
                    </td>
                    <td className="px-4 py-3">{v.incharge_name || '—'}</td>
                    <td className="px-4 py-3 whitespace-nowrap">{v.incharge_phone || '—'}</td>
                    <td className="px-4 py-3">{v.place || '—'}</td>
                    <td className="px-4 py-3 font-medium">{v.lead_count}</td>
                    <td className="px-4 py-3 text-green-700">{v.won_count}</td>
                    <td className="px-4 py-3 text-stone-500">{v.lost_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination page={page} count={data.count} pageSize={PAGE_SIZE} onPage={setPage} />
        </>
      )}
      <Modal wide open={adding} title="Add venue" onClose={() => setAdding(false)}>
        {adding && <VenueForm onDone={() => setAdding(false)} />}
      </Modal>
    </div>
  )
}

/** `onCreated`: used from a lead form, which picks the new hall instead of opening its page. */
export function VenueForm({ venue, onDone, onCreated }: { venue?: Venue; onDone: () => void; onCreated?: (venue: Venue) => void }) {
  const navigate = useNavigate()
  const save = useCrmMutation(crm.saveVenue)
  const { register, handleSubmit } = useForm<Partial<Venue>>({ defaultValues: venue ?? { name: '', incharge_name: '', incharge_phone: '', place: '', notes: '' } })
  return (
    <form
      className="grid gap-4 sm:grid-cols-2"
      onSubmit={(e) => {
        e.stopPropagation() // may sit inside a lead form: don't submit that one too
        void handleSubmit((v) =>
          save.mutate({ ...v, id: venue?.id }, { onSuccess: (saved) => (venue ? onDone() : onCreated ? onCreated(saved) : navigate(`/admin/crm/venues/${saved.id}`)) }),
        )(e)
      }}
    >
      <TextField label="Hall name *" required maxLength={200} className="sm:col-span-2" {...register('name')} />
      <TextField label="In-charge name" maxLength={120} {...register('incharge_name')} />
      <TextField label="In-charge number" {...CONTACT_PHONE_INPUT} {...register('incharge_phone')} />
      <TextField label="Place" maxLength={120} placeholder="e.g. RS Puram" className="sm:col-span-2" {...register('place')} />
      <TextAreaField label="Notes" rows={2} maxLength={2000} className="sm:col-span-2" {...register('notes')} />
      <div className="space-y-3 sm:col-span-2">
        <FormError error={save.error} />
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onDone}>
            Cancel
          </Button>
          <Button type="submit" loading={save.isPending}>
            Save
          </Button>
        </div>
      </div>
    </form>
  )
}
