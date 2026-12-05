import { Plus } from 'lucide-react'
import { useId, useState } from 'react'
import { createPortal } from 'react-dom'

import { CONTROL } from '@/shared/ui/Field'
import { Modal } from '@/shared/ui/Modal'

import { useVenueNames } from './api'
import { VenueForm } from './VenuesPage'

/**
 * A lead's venue, picked from the halls saved under Venues. A venue typed before this
 * (older leads, website enquiries) stays selectable so editing never loses it.
 */
export function VenueSelect({
  label = 'Venue',
  value,
  onChange,
  required,
  className,
}: {
  label?: string
  value: string
  onChange: (value: string) => void
  required?: boolean
  className?: string
}) {
  const id = useId()
  const { data: names, isLoading } = useVenueNames()
  const [adding, setAdding] = useState(false)
  const saved = names ?? []
  const unlisted = value && !saved.some((n) => n.toLowerCase() === value.toLowerCase())

  return (
    <div className={className}>
      <div className="mb-1 flex items-center justify-between gap-2">
        <label htmlFor={id} className="text-sm font-medium text-stone-700">
          {label}
        </label>
        <button type="button" onClick={() => setAdding(true)} className="inline-flex items-center gap-1 text-xs font-medium text-brand-700 hover:underline">
          <Plus className="size-3.5" /> Add hall
        </button>
      </div>
      <select id={id} required={required} value={value} onChange={(e) => onChange(e.target.value)} className={CONTROL} disabled={isLoading}>
        <option value="">{isLoading ? 'Loading halls…' : 'No venue'}</option>
        {unlisted && <option value={value}>{value} (not in Venues)</option>}
        {saved.map((name) => (
          <option key={name} value={name}>
            {name}
          </option>
        ))}
      </select>
      {!isLoading && saved.length === 0 && <p className="mt-1 text-xs text-stone-500">No halls yet. Use “Add hall”, or add them under Leads & clients › Venues.</p>}
      {/* Outside the lead form in the page: a form inside a form would submit the wrong one. */}
      {createPortal(
        <Modal wide open={adding} title="Add venue" onClose={() => setAdding(false)}>
          {adding && (
            <VenueForm
              onDone={() => setAdding(false)}
              onCreated={(venue) => {
                onChange(venue.name)
                setAdding(false)
              }}
            />
          )}
        </Modal>,
        document.body,
      )}
    </div>
  )
}
