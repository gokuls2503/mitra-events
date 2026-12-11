import clsx from 'clsx'
import { Check } from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'

import { addDaysISO, todayISO } from '@/shared/dates'
import { Button } from '@/shared/ui/Button'
import { DateField } from '@/shared/ui/DateField'
import { TextAreaField } from '@/shared/ui/Field'

import { FormError } from '../kit'
import { accounts, useAccountsMutation, useSettings, useTaxRates, type Invoice, type InvoiceRowsBody, type Quotation } from './api'
import { Money } from './ui'

interface Pick {
  entry: number
  picked: boolean
  description: string
  rate: string
  /** The row's photo slots (1-3) billed on the invoice. */
  photos: number[]
}

const INPUT = 'w-full rounded-lg border border-stone-300 px-2.5 py-2 text-sm focus:border-brand-500 focus:ring-2 focus:ring-brand-500/20 focus:outline-none'

/** Rupees rounded half-up to the paisa, as the server does. */
const paise = (n: number) => Math.round(n * 100) / 100

/**
 * An invoice made from a quotation: tick the rows to bill (with their photos), set the rate billed
 * for each, one discount for the whole invoice, then GST and the total amount. Saving keeps it
 * a draft; issuing it (on the invoice page) gives it its number and posts it to the books.
 */
export function InvoiceRowsEditor({ quotation, doc }: { quotation: Quotation; doc?: Invoice }) {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { data: settings } = useSettings()
  const { data: taxRates } = useTaxRates()
  const [rows, setRows] = useState<Pick[]>(() => {
    const billed = new Map((doc?.items ?? []).filter((i) => i.source_entry).map((i) => [i.source_entry!, i]))
    return quotation.entries.map((e) => {
      const item = billed.get(e.id)
      const slots = e.images.flatMap((src, i) => (src ? [i + 1] : []))
      return {
        entry: e.id,
        picked: doc ? Boolean(item) : true,
        description: item?.description ?? e.description,
        rate: item ? String(Number(item.rate)) : e.rate === null ? '' : String(Number(e.rate)),
        // New invoice: every photo; a saved draft: the photos it bills.
        photos: item ? slots.filter((s) => item.images?.[s - 1]) : slots,
      }
    })
  })
  const [discount, setDiscount] = useState(doc && Number(doc.discount_total) ? String(Number(doc.discount_total)) : '')
  const [date, setDate] = useState(doc?.invoice_date ?? todayISO())
  const [dueDate, setDueDate] = useState(doc?.due_date ?? '')
  const [notes, setNotes] = useState(doc?.notes ?? '')
  const [error, setError] = useState<string | null>(null)
  const save = useAccountsMutation((body: InvoiceRowsBody) =>
    doc ? accounts.saveInvoiceRows({ id: doc.id, ...body }) : accounts.invoiceFromQuotation({ quotation: quotation.id, ...body }),
  )

  const update = (entry: number, patch: Partial<Pick>) => setRows((all) => all.map((r) => (r.entry === entry ? { ...r, ...patch } : r)))
  const picked = rows.filter((r) => r.picked)
  const allPicked = picked.length === rows.length

  // Preview of the figures; the server works them out the same way on save.
  const taxRate = Number(taxRates?.find((t) => t.id === settings?.default_tax_rate)?.rate ?? 18)
  const intra = !settings || quotation.place_of_supply === settings.state_code
  const subtotal = picked.reduce((s, r) => s + (Number(r.rate) || 0), 0)
  const off = Number(discount) || 0
  const taxable = Math.max(0, subtotal - off)
  const tax = intra ? paise((taxable * taxRate) / 200) * 2 : paise((taxable * taxRate) / 100)
  const total = Math.round(taxable + tax)

  const submit = (e: React.FormEvent) => {
    e.preventDefault()
    if (!picked.length) return setError('Tick at least one row to bill.')
    const noRate = rows.findIndex((r) => r.picked && r.rate.trim() === '')
    if (noRate >= 0) return setError(`Row ${noRate + 1} has no rate: enter the amount to bill, or untick it.`)
    const empty = rows.findIndex((r) => r.picked && !r.description.trim() && !r.photos.length)
    if (empty >= 0) return setError(`Row ${empty + 1} has nothing to print: pick a photo or add a description.`)
    if (off > subtotal) return setError("The discount can't be more than the total of the rows.")
    setError(null)
    save.mutate(
      {
        rows: picked.map((r) => ({ entry: r.entry, description: r.description.trim(), rate: r.rate, photos: r.photos })),
        discount: discount || '0',
        invoice_date: date,
        ...(dueDate ? { due_date: dueDate } : doc ? { due_date: null } : {}),
        notes,
      },
      {
        onSuccess: (inv) => {
          void queryClient.invalidateQueries({ queryKey: ['accounts'] })
          navigate(`/admin/accounts/invoices/${inv.id}`)
        },
      },
    )
  }

  return (
    <form onSubmit={submit} className="space-y-6">
      <section className="rounded-xl border border-stone-200 bg-white p-5">
        <div className="mb-1 flex flex-wrap items-center gap-3">
          <h2 className="font-sans text-sm font-semibold tracking-wide text-stone-800 uppercase">Rows to bill</h2>
          <button
            type="button"
            className="ml-auto text-sm text-brand-700 hover:underline"
            onClick={() => setRows((all) => all.map((r) => ({ ...r, picked: !allPicked })))}
          >
            {allPicked ? 'Untick all' : 'Tick all'}
          </button>
        </div>
        <p className="mb-4 text-xs text-stone-500">
          From quotation {quotation.number}. Tick the rows to bill, and tap a photo to leave it off the invoice. The rate here is what's billed; the quotation stays as it
          is.
        </p>
        <ol className="space-y-3">
          {quotation.entries.map((e, n) => {
            const row = rows[n]
            const photos = e.images.filter(Boolean) as string[]
            return (
              <li key={e.id} className={clsx('rounded-lg border p-3 sm:p-4', row.picked ? 'border-brand-200 bg-brand-50/30' : 'border-stone-200 opacity-60')}>
                <label className="mb-2 flex w-fit cursor-pointer items-center gap-2 text-sm font-semibold text-stone-700">
                  <input type="checkbox" className="size-4 accent-brand-700" checked={row.picked} onChange={(ev) => update(e.id, { picked: ev.target.checked })} />
                  Row {n + 1}
                  {!row.picked && <span className="font-normal text-stone-500">· not billed</span>}
                </label>
                {photos.length > 0 && (
                  <div className="mb-3">
                    <p className="mb-1.5 text-xs text-stone-500">Photos on the invoice: {row.picked ? `${row.photos.length} of ${photos.length}` : 'none'}</p>
                    <div className="flex flex-wrap gap-2">
                      {e.images.map((src, i) => {
                        if (!src) return null
                        const slot = i + 1
                        const on = row.picked && row.photos.includes(slot)
                        return (
                          <button
                            key={slot}
                            type="button"
                            disabled={!row.picked}
                            aria-pressed={on}
                            aria-label={`${on ? 'Leave out' : 'Include'} row ${n + 1} photo ${slot}`}
                            onClick={() => update(e.id, { photos: on ? row.photos.filter((s) => s !== slot) : [...row.photos, slot].sort() })}
                            className={clsx(
                              'relative overflow-hidden rounded-md ring-2 transition',
                              on ? 'ring-brand-600' : 'opacity-40 ring-stone-200 grayscale hover:opacity-70',
                            )}
                          >
                            <img src={src} alt="" className="h-20 w-32 object-cover" />
                            <span
                              className={clsx(
                                'absolute top-1 right-1 grid size-5 place-items-center rounded-full border text-white',
                                on ? 'border-brand-700 bg-brand-700' : 'border-white bg-black/30',
                              )}
                            >
                              {on && <Check className="size-3.5" />}
                            </span>
                          </button>
                        )
                      })}
                    </div>
                  </div>
                )}
                <div className="grid gap-3 md:grid-cols-[minmax(0,1fr)_11rem]">
                  <label className="block text-sm">
                    <span className="mb-1 block font-medium text-stone-700">Description</span>
                    <textarea
                      rows={2}
                      maxLength={1000}
                      disabled={!row.picked}
                      className={INPUT}
                      value={row.description}
                      placeholder={photos.length ? 'Photo only' : ''}
                      onChange={(ev) => update(e.id, { description: ev.target.value })}
                    />
                  </label>
                  <label className="block text-sm">
                    <span className="mb-1 block font-medium text-stone-700">Rate (₹) {row.picked && '*'}</span>
                    <input
                      type="number"
                      inputMode="decimal"
                      min="0"
                      step="0.01"
                      disabled={!row.picked}
                      className={clsx(INPUT, 'tabular-nums')}
                      value={row.rate}
                      placeholder={e.rate === null ? 'Not on quotation' : ''}
                      onChange={(ev) => update(e.id, { rate: ev.target.value })}
                    />
                    <span className="mt-1 block text-xs text-stone-500">+ GST {taxRate}%</span>
                  </label>
                </div>
              </li>
            )
          })}
        </ol>
      </section>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <section className="grid content-start gap-4 rounded-xl border border-stone-200 bg-white p-5 sm:grid-cols-2">
          <DateField label="Invoice date" value={date} onChange={setDate} />
          <DateField
            label="Due date"
            min={date || undefined}
            hint={doc ? undefined : `Leave blank for ${settings?.invoice_due_days ?? 7} days`}
            value={dueDate}
            onChange={setDueDate}
          />
          {!doc && !dueDate && settings && <p className="-mt-2 text-xs text-stone-500 sm:col-span-2">Due {addDaysISO(date, settings.invoice_due_days)}</p>}
          <TextAreaField label="Notes (printed)" rows={2} className="sm:col-span-2" maxLength={2000} value={notes} onChange={(ev) => setNotes(ev.target.value)} />
        </section>

        <section className="rounded-xl border border-stone-200 bg-white p-5">
          <h2 className="mb-3 font-sans text-sm font-semibold tracking-wide text-stone-800 uppercase">Total</h2>
          <dl className="space-y-2 text-sm tabular-nums">
            <div className="flex justify-between">
              <dt className="text-stone-600">
                Total of rows <span className="text-stone-400">({picked.length})</span>
              </dt>
              <dd>
                <Money value={subtotal} />
              </dd>
            </div>
            <div className="flex items-center justify-between gap-3">
              <dt>
                <label htmlFor="inv-discount" className="text-stone-600">
                  Discount (₹)
                </label>
              </dt>
              <dd className="w-32">
                <input
                  id="inv-discount"
                  type="number"
                  inputMode="decimal"
                  min="0"
                  step="0.01"
                  placeholder="0"
                  className={clsx(INPUT, 'text-right tabular-nums')}
                  value={discount}
                  onChange={(ev) => setDiscount(ev.target.value)}
                />
              </dd>
            </div>
            {off > 0 && (
              <div className="flex justify-between">
                <dt className="text-stone-600">Taxable value</dt>
                <dd>
                  <Money value={taxable} />
                </dd>
              </div>
            )}
            {intra ? (
              <>
                <div className="flex justify-between">
                  <dt className="text-stone-600">CGST {taxRate / 2}%</dt>
                  <dd>
                    <Money value={tax / 2} />
                  </dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-stone-600">SGST {taxRate / 2}%</dt>
                  <dd>
                    <Money value={tax / 2} />
                  </dd>
                </div>
              </>
            ) : (
              <div className="flex justify-between">
                <dt className="text-stone-600">IGST {taxRate}%</dt>
                <dd>
                  <Money value={tax} />
                </dd>
              </div>
            )}
            <div className="flex justify-between border-t-2 border-brand-700 pt-2 text-base font-semibold">
              <dt>Total amount</dt>
              <dd>
                <Money value={total} />
              </dd>
            </div>
          </dl>
          <p className="mt-2 text-xs text-stone-500">Rounded to the rupee.</p>
        </section>
      </div>

      <FormError error={save.error} />
      {error && <p className="text-sm text-red-600">{error}</p>}
      <div className="flex justify-end gap-2">
        <Button type="button" variant="secondary" onClick={() => navigate(-1)}>
          Cancel
        </Button>
        <Button type="submit" loading={save.isPending}>
          {doc ? 'Save changes' : 'Save draft invoice'}
        </Button>
      </div>
    </form>
  )
}
