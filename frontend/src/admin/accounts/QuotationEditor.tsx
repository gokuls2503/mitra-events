import { ArrowDown, ArrowUp, ImagePlus, Pencil, Plus, Trash2, X } from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useNavigate } from 'react-router-dom'

import { useAuth } from '@/shared/auth/useAuth'
import { addDaysISO, todayISO } from '@/shared/dates'
import { prettyPhone } from '@/shared/format'
import { Button } from '@/shared/ui/Button'
import { DateField } from '@/shared/ui/DateField'
import { CONTACT_PHONE_INPUT, PHONE_INPUT, TextAreaField, TextField } from '@/shared/ui/Field'
import { Modal } from '@/shared/ui/Modal'
import { MultiSelectField } from '@/shared/ui/MultiSelectField'

import type { Client } from '../crm/api'
import { compressImage } from '../crm/references/compress'
import { EVENT_TYPES } from '../crm/labels'
import { VenueSelect } from '../crm/VenueSelect'
import { FormError } from '../kit'
import { accounts, useAccountsMutation, useSettings, type CompanyProfile, type Quotation } from './api'
import { ClientPicker } from './ui'

/** One of a row's three photo slots: the saved photo, a newly picked file, or empty. */
interface Slot {
  url: string | null
  file?: File
  /** A saved photo was removed here; emptied on save. */
  cleared?: boolean
}

/** A row being edited: saved (id) or new, with three photo slots. */
interface Row {
  key: string
  id?: number
  description: string
  rate: string
  photos: Slot[]
  /** Printed photo size in cm; both blank = standard size. */
  photoWidth: string
  photoHeight: string
}

export const MAX_ROW_PHOTOS = 3
/** A row's photos sit on one line across the page's 17 cm, so the width set decides how many fit. */
const LINE_WIDTH_CM = 17
const photosThatFit = (width: string) => {
  const w = Number(width)
  return width.trim() && w > 0 ? Math.max(1, Math.min(MAX_ROW_PHOTOS, Math.floor(LINE_WIDTH_CM / w + 1e-9))) : MAX_ROW_PHOTOS
}
const plural = (n: number) => `${n} photo${n > 1 ? 's' : ''}`

export interface QuotationPrefill {
  client?: Pick<Client, 'id' | 'name' | 'phone'> | null
  booking?: number | null
  venue?: string
  /** Started from a lead: linked to it; without a client, the lead's client is found or created on save. */
  lead?: { id: number; name: string; phone: string; eventTypes?: string[] }
  rows?: { description: string; rate: string }[]
}

let seq = 0
const newKey = () => `row-${Date.now()}-${seq++}`
const emptySlots = (): Slot[] => Array.from({ length: MAX_ROW_PHOTOS }, () => ({ url: null }))
const blankRow = (): Row => ({ key: newKey(), description: '', rate: '', photos: emptySlots(), photoWidth: '', photoHeight: '' })
const cm = (v: string | null) => (v === null ? '' : String(Number(v)))
const freePreviews = (row: Row) => row.photos.forEach((s) => s.file && s.url && URL.revokeObjectURL(s.url))

/**
 * The quotation as printed: From (company, preset) and To (client) at the top, venue and event in
 * the middle, then any number of rows, each an optional photo with its description and rate.
 * There is no total.
 */
export function QuotationEditor({ doc, prefill }: { doc?: Quotation; prefill?: QuotationPrefill }) {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const isOwner = useAuth().hasRole('OWNER')
  const { data: settings } = useSettings()
  const lead = doc ? undefined : prefill?.lead
  const [client, setClient] = useState<Pick<Client, 'id' | 'name' | 'phone'> | null>(
    doc ? { id: doc.client, name: doc.client_name, phone: doc.client_phone } : (prefill?.client ?? null),
  )
  const [pickingClient, setPickingClient] = useState(false)
  // Number printed for the client: follows the client until typed over (this quotation only).
  const [phoneTyped, setPhoneTyped] = useState<string | null>(doc?.phone ? prettyPhone(doc.phone) : null)
  const phoneValue = phoneTyped ?? prettyPhone((client ?? lead)?.phone ?? '')
  const [venue, setVenue] = useState(doc?.venue ?? prefill?.venue ?? '')
  const [eventTypes, setEventTypes] = useState<string[]>(doc?.event_types ?? prefill?.lead?.eventTypes ?? [])
  const [date, setDate] = useState(doc?.date ?? todayISO())
  const [validUntil, setValidUntil] = useState(doc?.valid_until ?? '')
  const [notes, setNotes] = useState(doc?.notes ?? '')
  const [rows, setRows] = useState<Row[]>(() =>
    doc
      ? doc.entries.map((e) => ({
          key: `saved-${e.id}`,
          id: e.id,
          description: e.description,
          rate: e.rate === null ? '' : String(Number(e.rate)),
          photos: emptySlots().map((_, i) => ({ url: e.images[i] ?? null })),
          photoWidth: cm(e.photo_width),
          photoHeight: cm(e.photo_height),
        }))
      : prefill?.rows?.length
        ? prefill.rows.map((r) => ({ ...blankRow(), ...r }))
        : [blankRow()],
  )
  const [rowError, setRowError] = useState<string | null>(null)
  const [upload, setUpload] = useState<{ busy: boolean; error: unknown }>({ busy: false, error: null })
  const save = useAccountsMutation((body: Record<string, unknown>) => accounts.saveQuotation(body))

  // Free local previews of picked photos when the editor closes.
  const latest = useRef(rows)
  useEffect(() => {
    latest.current = rows
  }, [rows])
  useEffect(() => () => latest.current.forEach(freePreviews), [])

  const update = (key: string, patch: Partial<Row>) => setRows((all) => all.map((r) => (r.key === key ? { ...r, ...patch } : r)))
  const move = (index: number, by: -1 | 1) =>
    setRows((all) => {
      const next = [...all]
      const [row] = next.splice(index, 1)
      next.splice(index + by, 0, row)
      return next
    })
  const removeRow = (row: Row) => {
    freePreviews(row)
    setRows((all) => all.filter((r) => r.key !== row.key))
  }
  /** Puts a picked photo in `slot`, or in the first empty slot when none is given. */
  const pickPhoto = (row: Row, file: File | undefined, slot?: number) => {
    if (!file || !file.type.startsWith('image/')) return
    const at = slot ?? row.photos.findIndex((s) => !s.url)
    if (at < 0) return
    const old = row.photos[at]
    if (old.file && old.url) URL.revokeObjectURL(old.url)
    update(row.key, { photos: row.photos.map((s, i) => (i === at ? { url: URL.createObjectURL(file), file, cleared: s.cleared || Boolean(s.url && !s.file) } : s)) })
  }
  const dropPhoto = (row: Row, at: number) => {
    const old = row.photos[at]
    if (old.file && old.url) URL.revokeObjectURL(old.url)
    update(row.key, { photos: row.photos.map((s, i) => (i === at ? { url: null, cleared: s.cleared || Boolean(row.id && s.url && !s.file) } : s)) })
  }

  const submit = (e: React.FormEvent) => {
    e.preventDefault()
    if (!rows.length) return setRowError('Add at least one row.')
    const empty = rows.findIndex((r) => !r.description.trim() && !r.photos.some((s) => s.url))
    if (empty >= 0) return setRowError(`Row ${empty + 1} is empty: add a photo or a description, or remove it.`)
    const halfSize = rows.findIndex((r) => (r.photoWidth.trim() === '') !== (r.photoHeight.trim() === ''))
    if (halfSize >= 0) return setRowError(`Row ${halfSize + 1}: give the image size as both width and height, or leave both blank.`)
    const crowded = rows.findIndex((r) => r.photos.filter((s) => s.url).length > photosThatFit(r.photoWidth))
    if (crowded >= 0) {
      const r = rows[crowded]
      const fit = photosThatFit(r.photoWidth)
      return setRowError(
        `Row ${crowded + 1}: only ${plural(fit)} ${fit > 1 ? 'fit' : 'fits'} in one line at ${r.photoWidth} cm wide. Remove ${r.photos.filter((s) => s.url).length - fit} or choose a smaller width.`,
      )
    }
    setRowError(null)
    const body: Record<string, unknown> = {
      id: doc?.id,
      client: client?.id,
      ...(lead && { lead: lead.id }),
      ...(!doc && prefill?.booking && { booking: prefill.booking }),
      phone: phoneTyped?.trim() ?? '',
      venue: venue.trim(),
      event_types: eventTypes,
      date,
      notes,
      entries: rows.map((r) => ({
        ...(r.id && { id: r.id }),
        description: r.description.trim(),
        rate: r.rate === '' ? null : r.rate,
        photo_width: r.photoWidth.trim() || null,
        photo_height: r.photoHeight.trim() || null,
        // Slots emptied here, or about to get a new photo: the server drops the old one.
        clear_images: r.photos.flatMap((s, i) => (r.id && s.cleared ? [i + 1] : [])),
      })),
    }
    if (validUntil) body.valid_until = validUntil
    save.mutate(body, {
      onSuccess: async (saved) => {
        // The server returns the rows in the order sent; new photos go to their row now.
        setUpload({ busy: true, error: null })
        try {
          for (const [n, row] of rows.entries()) {
            for (const [i, slot] of row.photos.entries()) {
              if (slot.file) await accounts.uploadEntryImage(saved.id, saved.entries[n].id, i + 1, await compressImage(slot.file))
            }
          }
        } catch (error) {
          setUpload({ busy: false, error })
          // Saved rows now have ids: a retry updates them instead of adding them again.
          setRows((all) => all.map((r, n) => ({ ...r, id: saved.entries[n]?.id, photos: r.photos.map((s) => ({ ...s, cleared: false })) })))
          return
        }
        void queryClient.invalidateQueries({ queryKey: ['accounts'] })
        if (lead) void queryClient.invalidateQueries({ queryKey: ['crm'] }) // the lead got a client and a timeline entry
        navigate(`/admin/accounts/quotations/${saved.id}`)
      },
    })
  }

  return (
    <form onSubmit={submit} className="space-y-6">
      {/* From · To, as at the top of the printed quotation. */}
      <div className="grid gap-4 lg:grid-cols-2">
        <FromCard settings={settings} />
        <section className="space-y-4 rounded-xl border border-stone-200 bg-white p-5">
          <h2 className="font-sans text-sm font-semibold tracking-wide text-stone-800 uppercase">To</h2>
          <div>
            {lead && !client && !pickingClient ? (
              <ClientPicker value={{ id: 0, name: lead.name, phone: lead.phone }} onChange={() => setPickingClient(true)} hidePhone />
            ) : (
              <ClientPicker
                value={client}
                onChange={(next) => {
                  setClient(next)
                  setPhoneTyped(null)
                }}
                disabled={!!doc}
                hidePhone
              />
            )}
            {lead && !client && (
              <p className="mt-2 rounded-lg bg-gold-100 px-3 py-2 text-sm text-gold-700">
                From lead <span className="font-medium">{lead.name}</span>. They'll be added as a client when you save
                {pickingClient ? ', or pick an existing client above.' : '.'}
              </p>
            )}
          </div>
          <TextField
            label="Client number"
            {...PHONE_INPUT}
            value={phoneValue}
            onChange={(e) => setPhoneTyped(e.target.value)}
            hint={
              phoneTyped !== null ? 'For this quotation only; the client record keeps its own number.' : "The client's address and GSTIN print from their client record."
            }
          />
        </section>
      </div>

      {/* Venue and event, printed in the middle. */}
      <section className="grid gap-4 rounded-xl border border-stone-200 bg-white p-5 sm:grid-cols-2">
        <VenueSelect label="Venue name" value={venue} onChange={setVenue} />
        <MultiSelectField label="Type of event" placeholder="Not specified" options={EVENT_TYPES} value={eventTypes} onChange={setEventTypes} />
      </section>

      <section className="rounded-xl border border-stone-200 bg-white p-5">
        <h2 className="font-sans text-sm font-semibold tracking-wide text-stone-800 uppercase">Rows</h2>
        <p className="mt-0.5 mb-4 text-xs text-stone-500">
          Each row prints as a numbered line: up to {MAX_ROW_PHOTOS} photos above, the description, and the rate on the right. Photos print at the image size set on the
          row; left blank, the first row's print large and the rest small. No total is printed.
        </p>
        <ol className="space-y-4">
          {rows.map((row, n) => (
            <li key={row.key} className="rounded-lg border border-stone-200 p-3 sm:p-4">
              <div className="mb-3 flex items-center gap-1">
                <span className="mr-auto text-sm font-semibold text-stone-700">{n + 1}.</span>
                <IconButton label={`Move row ${n + 1} up`} disabled={n === 0} onClick={() => move(n, -1)}>
                  <ArrowUp className="size-4" />
                </IconButton>
                <IconButton label={`Move row ${n + 1} down`} disabled={n === rows.length - 1} onClick={() => move(n, 1)}>
                  <ArrowDown className="size-4" />
                </IconButton>
                <IconButton label={`Remove row ${n + 1}`} danger onClick={() => removeRow(row)}>
                  <Trash2 className="size-4" />
                </IconButton>
              </div>
              <RowPhotos row={row} n={n} large={n === 0} onPick={(f, slot) => pickPhoto(row, f, slot)} onRemove={(slot) => dropPhoto(row, slot)} />
              <div className="mt-4 grid gap-4 md:grid-cols-[minmax(0,1fr)_10rem_13rem]">
                <TextAreaField
                  label="Description"
                  rows={3}
                  maxLength={1000}
                  placeholder="e.g. Main backdrop with mixed flowers and lighting accessories"
                  value={row.description}
                  onChange={(e) => update(row.key, { description: e.target.value })}
                />
                <TextField
                  label="Rate (₹)"
                  type="number"
                  inputMode="decimal"
                  min="0"
                  step="0.01"
                  placeholder="Leave blank"
                  hint={row.rate === '' ? 'Blank prints a dashed line.' : undefined}
                  value={row.rate}
                  onChange={(e) => update(row.key, { rate: e.target.value })}
                />
                <PhotoSize row={row} n={n} editable={isOwner} onChange={(patch) => update(row.key, patch)} />
              </div>
            </li>
          ))}
        </ol>
        <Button type="button" variant="secondary" className="mt-4" onClick={() => setRows((all) => [...all, blankRow()])}>
          <Plus className="size-4" /> Add field
        </Button>
      </section>

      <section className="grid gap-4 rounded-xl border border-stone-200 bg-white p-5 sm:grid-cols-2 lg:grid-cols-4">
        <DateField label="Quotation date" required max={addDaysISO(todayISO(), 90)} value={date} onChange={setDate} />
        <DateField
          label="Valid until"
          min={date || undefined}
          hint={doc ? undefined : `Leave blank for ${settings?.quotation_valid_days ?? 7} days`}
          value={validUntil}
          onChange={setValidUntil}
        />
        <TextAreaField label="Notes (printed)" rows={2} className="sm:col-span-2" maxLength={2000} value={notes} onChange={(e) => setNotes(e.target.value)} />
      </section>

      <FormError error={save.error ?? upload.error} />
      {rowError && <p className="text-sm text-red-600">{rowError}</p>}
      {upload.error != null && <p className="text-sm text-amber-700">The quotation was saved, but a photo couldn't be uploaded. Save again to retry.</p>}
      {!client && !lead && <p className="text-sm text-amber-700">Choose a client to save.</p>}
      <div className="flex justify-end gap-2">
        <Button type="button" variant="secondary" onClick={() => navigate(-1)}>
          Cancel
        </Button>
        <Button type="submit" disabled={!client && !lead} loading={save.isPending || upload.busy}>
          {doc ? 'Save changes' : 'Save quotation'}
        </Button>
      </div>
    </form>
  )
}

function IconButton({
  label,
  onClick,
  disabled,
  danger,
  children,
}: {
  label: string
  onClick: () => void
  disabled?: boolean
  danger?: boolean
  children: React.ReactNode
}) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      onClick={onClick}
      disabled={disabled}
      className={`grid size-9 place-items-center rounded-lg text-stone-500 hover:bg-stone-100 disabled:opacity-30 ${danger ? 'hover:bg-red-50 hover:text-red-600' : 'hover:text-stone-800'}`}
    >
      {children}
    </button>
  )
}

/** The printed size of the row's photos, in cm. Only the owner changes it; blank = standard size. */
function PhotoSize({ row, n, editable, onChange }: { row: Row; n: number; editable: boolean; onChange: (patch: Partial<Row>) => void }) {
  const standard = n === 0 ? 'Standard (large)' : 'Standard (small)'
  if (!editable)
    return (
      <div>
        <p className="mb-1 text-sm font-medium text-stone-700">Image size</p>
        <p className="py-2 text-sm text-stone-600">{row.photoWidth && row.photoHeight ? `${row.photoWidth} × ${row.photoHeight} cm` : standard}</p>
        <p className="text-xs text-stone-500">Set by the owner.</p>
      </div>
    )
  const input = 'w-full rounded-lg border border-stone-300 px-2 py-2 text-sm tabular-nums focus:border-brand-500 focus:ring-2 focus:ring-brand-500/20 focus:outline-none'
  return (
    <fieldset>
      <legend className="mb-1 text-sm font-medium text-stone-700">Image size (cm)</legend>
      <div className="flex items-center gap-1.5">
        <input
          type="number"
          inputMode="decimal"
          min="1"
          max="17"
          step="0.1"
          aria-label={`Row ${n + 1} image width in cm`}
          placeholder="Width"
          className={input}
          value={row.photoWidth}
          onChange={(e) => onChange({ photoWidth: e.target.value })}
        />
        <span className="text-stone-400">×</span>
        <input
          type="number"
          inputMode="decimal"
          min="1"
          max="20"
          step="0.1"
          aria-label={`Row ${n + 1} image height in cm`}
          placeholder="Height"
          className={input}
          value={row.photoHeight}
          onChange={(e) => onChange({ photoHeight: e.target.value })}
        />
      </div>
      <p className="mt-1 text-xs text-stone-500">
        {row.photoWidth.trim() && Number(row.photoWidth) > 0
          ? `${plural(photosThatFit(row.photoWidth))} ${photosThatFit(row.photoWidth) > 1 ? 'fit' : 'fits'} in one line at ${row.photoWidth} cm wide. Max 17 × 20.`
          : `Blank: ${standard.toLowerCase()}. Max 17 × 20.`}
      </p>
    </fieldset>
  )
}

/** A row's photos (up to three) plus an "Add photo" tile while a slot is free; the first row's are shown larger, as they print. */
function RowPhotos({
  row,
  n,
  large,
  onPick,
  onRemove,
}: {
  row: Row
  n: number
  large: boolean
  onPick: (f: File | undefined, slot?: number) => void
  onRemove: (slot: number) => void
}) {
  const input = useRef<HTMLInputElement>(null)
  const replacing = useRef<number | undefined>(undefined)
  const filled = row.photos.flatMap((s, i) => (s.url ? [{ ...s, slot: i }] : []))
  const open = (slot?: number) => {
    replacing.current = slot
    input.current?.click()
  }
  const tile = large ? 'aspect-[16/9]' : 'aspect-[4/3]'
  // With a size set, previews take its shape (width ÷ height).
  const shape = Number(row.photoWidth) > 0 && Number(row.photoHeight) > 0 ? `${Number(row.photoWidth)} / ${Number(row.photoHeight)}` : null
  return (
    <div>
      <p className="mb-1 text-sm font-medium text-stone-700">
        Photos{' '}
        <span className="font-normal text-stone-500">
          · up to {photosThatFit(row.photoWidth)}
          {large ? ', large unless a size is set' : ''}
        </span>
      </p>
      <input
        ref={input}
        type="file"
        accept="image/*"
        className="sr-only"
        tabIndex={-1}
        aria-hidden="true"
        onChange={(e) => (onPick(e.target.files?.[0], replacing.current), (e.target.value = ''))}
      />
      <div className={`grid gap-2 ${large ? 'grid-cols-1 sm:grid-cols-3' : 'grid-cols-2 sm:grid-cols-[repeat(3,10rem)]'}`}>
        {filled.map((s, k) => (
          <figure key={s.slot} className="relative self-start overflow-hidden rounded-lg bg-stone-100 ring-1 ring-stone-200">
            <img
              src={s.url!}
              alt={`Row ${n + 1} photo ${k + 1}`}
              className={`${shape ? '' : tile} w-full object-cover`}
              style={shape ? { aspectRatio: shape } : undefined}
            />
            {s.file && <figcaption className="absolute bottom-1.5 left-1.5 rounded-full bg-black/55 px-2 py-0.5 text-xs text-white">Not saved yet</figcaption>}
            <div className="absolute top-1.5 right-1.5 flex gap-1">
              <button
                type="button"
                onClick={() => open(s.slot)}
                aria-label={`Change row ${n + 1} photo ${k + 1}`}
                className="grid size-7 place-items-center rounded-full bg-black/55 text-white hover:bg-black/75"
              >
                <Pencil className="size-3.5" />
              </button>
              <button
                type="button"
                onClick={() => onRemove(s.slot)}
                aria-label={`Remove row ${n + 1} photo ${k + 1}`}
                className="grid size-7 place-items-center rounded-full bg-black/55 text-white hover:bg-black/75"
              >
                <X className="size-4" />
              </button>
            </div>
          </figure>
        ))}
        {filled.length < photosThatFit(row.photoWidth) && (
          <button
            type="button"
            onClick={() => open()}
            className={`flex ${tile} w-full flex-col items-center justify-center gap-1 rounded-lg border-2 border-dashed border-stone-300 text-sm text-stone-500 hover:border-brand-400 hover:text-brand-700`}
          >
            <ImagePlus className="size-5" /> Add photo
            <span className="text-xs text-stone-400">{filled.length ? `${photosThatFit(row.photoWidth) - filled.length} more allowed` : 'optional'}</span>
          </button>
        )}
      </div>
    </div>
  )
}

/** The company's details printed under FROM; preset in settings and changed here by Owner / Accountant. */
function FromCard({ settings }: { settings?: CompanyProfile }) {
  const { hasRole } = useAuth()
  const [editing, setEditing] = useState(false)
  const phones = [settings?.phone, settings?.alt_phone].filter(Boolean).join(' · ')
  return (
    <section className="rounded-xl border border-stone-200 bg-white p-5">
      <div className="mb-3 flex items-center justify-between">
        <h2 className="font-sans text-sm font-semibold tracking-wide text-stone-800 uppercase">From</h2>
        {hasRole('OWNER', 'ACCOUNTANT') && (
          <button type="button" onClick={() => setEditing(true)} className="inline-flex items-center gap-1 text-sm text-brand-700 hover:underline">
            <Pencil className="size-3.5" /> Edit
          </button>
        )}
      </div>
      {settings ? (
        <div className="space-y-0.5 text-sm text-stone-700">
          <p className="font-medium text-stone-900">{settings.legal_name}</p>
          <p className="tabular-nums">{phones || <span className="text-amber-700">No phone number saved</span>}</p>
          <p>{settings.gstin ? `GSTIN ${settings.gstin}` : <span className="text-amber-700">No GSTIN saved</span>}</p>
          <p className="whitespace-pre-line text-stone-600">{settings.address || <span className="text-amber-700">No address saved</span>}</p>
          <p className="pt-2 text-xs text-stone-500">Same on every quotation.</p>
        </div>
      ) : (
        <p className="text-sm text-stone-500">Loading…</p>
      )}
      {/* Portalled: a form inside the quotation form would submit that one too. */}
      {createPortal(
        <Modal open={editing} title="From details" onClose={() => setEditing(false)}>
          {editing && settings && <FromForm settings={settings} onDone={() => setEditing(false)} />}
        </Modal>,
        document.body,
      )}
    </section>
  )
}

function FromForm({ settings, onDone }: { settings: CompanyProfile; onDone: () => void }) {
  const save = useAccountsMutation(accounts.saveSettings)
  const [v, setV] = useState({ legal_name: settings.legal_name, phone: settings.phone, alt_phone: settings.alt_phone, gstin: settings.gstin, address: settings.address })
  const set = (k: keyof typeof v) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setV({ ...v, [k]: e.target.value })
  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault()
        e.stopPropagation() // sits inside the quotation form
        save.mutate(v, { onSuccess: onDone })
      }}
    >
      <TextField label="Company name *" required maxLength={160} value={v.legal_name} onChange={set('legal_name')} />
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField label="Number 1" {...CONTACT_PHONE_INPUT} value={v.phone} onChange={set('phone')} />
        <TextField label="Number 2" {...CONTACT_PHONE_INPUT} value={v.alt_phone} onChange={set('alt_phone')} />
      </div>
      <TextField label="GSTIN" maxLength={15} value={v.gstin} onChange={set('gstin')} />
      <TextAreaField label="Address" rows={3} maxLength={500} value={v.address} onChange={set('address')} />
      <FormError error={save.error} />
      <div className="flex justify-end gap-2">
        <Button type="button" variant="secondary" onClick={onDone}>
          Cancel
        </Button>
        <Button type="submit" loading={save.isPending}>
          Save
        </Button>
      </div>
    </form>
  )
}
