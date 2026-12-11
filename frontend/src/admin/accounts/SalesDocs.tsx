import clsx from 'clsx'
import { ArrowLeft, CheckCircle2, Plus, Search } from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
import { Link, Navigate, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom'

import { useAuth } from '@/shared/auth/useAuth'
import { daysUntil, fmtDate } from '@/shared/dates'
import { prettyPhone } from '@/shared/format'
import { Button } from '@/shared/ui/Button'
import { Modal } from '@/shared/ui/Modal'
import { FullPageSpinner } from '@/shared/ui/Spinner'

import { useBooking, useLead } from '../crm/api'
import { useLeadItems } from '../crm/references/api'
import { DeleteButton, EmptyState, FormError, Pagination, QueryState, TABLE, TABLE_WRAP, THEAD } from '../kit'
import {
  accounts,
  INVOICE_STATUSES,
  useAccountsMutation,
  useInvoice,
  useInvoices,
  useQuotation,
  useQuotations,
  useSettings,
  useTaxRates,
  type Invoice,
  type Quotation,
} from './api'
import { DocumentEditor, type Prefill } from './DocumentEditor'
import { GARLAND_LINE } from './garland'
import { InvoiceRowsEditor } from './InvoiceRowsEditor'
import { QuotationEditor, type QuotationPrefill } from './QuotationEditor'
import { ReceiptForm } from './Receipts'
import { DocStatus, FileButton, Money, PreviewButton } from './ui'

const PAGE_SIZE = 25

function useDebounced(value: string) {
  const [v, setV] = useState(value)
  useEffect(() => {
    const t = setTimeout(() => setV(value), 300)
    return () => clearTimeout(t)
  }, [value])
  return v
}

function ListHeader({
  search,
  onSearch,
  children,
  newTo,
  newLabel,
  canCreate,
}: {
  search: string
  onSearch: (s: string) => void
  children?: ReactNode
  newTo: string
  newLabel: string
  canCreate: boolean
}) {
  return (
    <div className="mb-4 flex flex-wrap items-center gap-2">
      <label className="relative min-w-48 flex-1 sm:max-w-xs">
        <span className="sr-only">Search</span>
        <Search className="absolute top-2.5 left-3 size-4 text-stone-400" />
        <input
          value={search}
          onChange={(e) => onSearch(e.target.value)}
          placeholder="Search number, client…"
          className="w-full rounded-lg border border-stone-300 bg-white py-2 pr-3 pl-9 text-sm"
        />
      </label>
      {children}
      {canCreate && (
        <Link to={newTo} className="ml-auto inline-flex items-center gap-2 rounded-lg bg-brand-700 px-4 py-2 text-sm font-medium text-white hover:bg-brand-800">
          <Plus className="size-4" /> {newLabel}
        </Link>
      )}
    </div>
  )
}

// --- Lists ----------------------------------------------------------------------------------

export function InvoicesPage() {
  const { hasRole } = useAuth()
  const [params] = useSearchParams()
  const [search, setSearch] = useState('')
  const debounced = useDebounced(search)
  const [filter, setFilter] = useState(params.get('filter') ?? '')
  const [page, setPage] = useState(1)
  const statusFilter = filter === 'open' ? { open: true } : filter === 'overdue' ? { overdue: true } : { status: filter }
  const { data, isLoading, error } = useInvoices({ ...statusFilter, search: debounced, page, page_size: PAGE_SIZE, ordering: '-invoice_date,-id' }) // newest first within a day

  return (
    <div>
      <ListHeader
        search={search}
        onSearch={(s) => {
          setSearch(s)
          setPage(1)
        }}
        newTo="/admin/accounts/invoices/new"
        newLabel="New invoice"
        canCreate={hasRole('OWNER', 'MANAGER', 'ACCOUNTANT')}
      >
        <select
          aria-label="Status"
          value={filter}
          onChange={(e) => {
            setFilter(e.target.value)
            setPage(1)
          }}
          className="rounded-lg border border-stone-300 bg-white px-2.5 py-2 text-sm"
        >
          <option value="">All invoices</option>
          <option value="open">Unpaid / partly paid</option>
          <option value="overdue">Overdue</option>
          {INVOICE_STATUSES.map((s) => (
            <option key={s.value} value={s.value}>
              {s.label}
            </option>
          ))}
        </select>
      </ListHeader>
      <QueryState isLoading={isLoading} error={error} />
      {data && data.results.length === 0 && <EmptyState>No invoices.</EmptyState>}
      {data && data.results.length > 0 && (
        <>
          <div className={TABLE_WRAP}>
            <table className={TABLE}>
              <thead className={THEAD}>
                <tr>
                  <th className="px-4 py-3">Invoice</th>
                  <th className="px-4 py-3">Client</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Total</th>
                  <th className="px-4 py-3 text-right">Balance due</th>
                  <th className="px-4 py-3">Due</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-stone-100">
                {data.results.map((i) => {
                  const overdue = (i.status === 'ISSUED' || i.status === 'PARTIALLY_PAID') && i.due_date && daysUntil(i.due_date) < 0
                  return (
                    <tr key={i.id} className="hover:bg-brand-50">
                      <td className="px-4 py-3">
                        <Link to={`/admin/accounts/invoices/${i.id}`} className="font-medium text-brand-800 hover:underline">
                          {i.number ?? 'Draft'}
                        </Link>
                        <span className="block text-xs text-stone-500">{fmtDate(i.invoice_date)}</span>
                      </td>
                      <td className="px-4 py-3">
                        {i.client_name}
                        {i.booking_title && <span className="block text-xs text-stone-500">{i.booking_title}</span>}
                      </td>
                      <td className="px-4 py-3">
                        <DocStatus kind="invoice" status={i.status} label={i.status === 'ISSUED' ? 'Unpaid' : i.status_label} />
                      </td>
                      <td className="px-4 py-3 text-right">
                        <Money value={i.total} />
                      </td>
                      <td className="px-4 py-3 text-right">{i.status === 'CANCELLED' || i.status === 'DRAFT' ? '—' : <Money value={i.balance_due} />}</td>
                      <td className={clsx('px-4 py-3', overdue && 'font-medium text-red-600')}>{i.due_date ? fmtDate(i.due_date) : '—'}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          <Pagination page={page} count={data.count} pageSize={PAGE_SIZE} onPage={setPage} />
        </>
      )}
    </div>
  )
}

export function QuotationsPage() {
  const [search, setSearch] = useState('')
  const debounced = useDebounced(search)
  const [status, setStatus] = useState('')
  const [page, setPage] = useState(1)
  const { data, isLoading, error } = useQuotations({ status, search: debounced, page, page_size: PAGE_SIZE, ordering: '-date,-id' }) // newest first within a day

  return (
    <div>
      <ListHeader
        search={search}
        onSearch={(s) => {
          setSearch(s)
          setPage(1)
        }}
        newTo="/admin/accounts/quotations/new"
        newLabel="New quotation"
        canCreate
      >
        <select
          aria-label="Status"
          value={status}
          onChange={(e) => {
            setStatus(e.target.value)
            setPage(1)
          }}
          className="rounded-lg border border-stone-300 bg-white px-2.5 py-2 text-sm"
        >
          <option value="">All quotations</option>
          {['DRAFT', 'SENT', 'ACCEPTED', 'REJECTED', 'INVOICED'].map((s) => (
            <option key={s} value={s}>
              {s.charAt(0) + s.slice(1).toLowerCase()}
            </option>
          ))}
        </select>
      </ListHeader>
      <QueryState isLoading={isLoading} error={error} />
      {data && data.results.length === 0 && <EmptyState>No quotations.</EmptyState>}
      {data && data.results.length > 0 && (
        <>
          <div className={TABLE_WRAP}>
            <table className={TABLE}>
              <thead className={THEAD}>
                <tr>
                  <th className="px-4 py-3">Quotation</th>
                  <th className="px-4 py-3">Client</th>
                  <th className="px-4 py-3">Venue</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Valid until</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-stone-100">
                {data.results.map((q) => (
                  <tr key={q.id} className="hover:bg-brand-50">
                    <td className="px-4 py-3">
                      <Link to={`/admin/accounts/quotations/${q.id}`} className="font-medium text-brand-800 hover:underline">
                        {q.number}
                      </Link>
                      <span className="block text-xs text-stone-500">{fmtDate(q.date)}</span>
                    </td>
                    <td className="px-4 py-3">
                      {q.client_name}
                      {/* Not booked yet: a quotation for an enquiry, before it became an event. */}
                      {!q.booking && <span className="ml-1.5 rounded-full bg-gold-100 px-2 py-0.5 text-xs font-medium text-gold-700">New</span>}
                      {q.booking_title && <span className="block text-xs text-stone-500">{q.booking_title}</span>}
                    </td>
                    <td className="px-4 py-3">{q.venue || <span className="text-stone-400">—</span>}</td>
                    <td className="px-4 py-3">
                      <DocStatus kind="quotation" status={q.status} label={q.status_label} />
                    </td>
                    <td className={clsx('px-4 py-3', q.valid_until && daysUntil(q.valid_until) < 0 && q.status === 'SENT' && 'text-red-600')}>
                      {fmtDate(q.valid_until)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination page={page} count={data.count} pageSize={PAGE_SIZE} onPage={setPage} />
        </>
      )}
    </div>
  )
}

// --- Editor pages ------------------------------------------------------------------------------

/**
 * /accounts/{invoices|quotations}/new?booking=ID prefills client, event and one line from the booking.
 * /accounts/quotations/new?lead=ID does the same from a lead, and links the quotation to it. Quotations start with no lines.
 */
export function NewDocumentPage({ kind }: { kind: 'invoice' | 'quotation' }) {
  return kind === 'quotation' ? <NewQuotationForm /> : <NewInvoiceForm />
}

/** /accounts/quotations/new?lead=ID starts from a lead (linked to it); ?booking=ID from an event. */
function NewQuotationForm() {
  const [params] = useSearchParams()
  const bookingId = Number(params.get('booking')) || 0
  const leadId = Number(params.get('lead')) || 0
  const { data: settings } = useSettings()
  const booking = useBooking(bookingId)
  const lead = useLead(leadId)
  const garland = useLeadItems(leadId, 'garland') // the lead's Garland list total becomes the first row
  if (!settings || (bookingId && !booking.data) || (leadId && !lead.data) || (leadId && garland.isLoading)) return <FullPageSpinner />
  const b = booking.data
  const l = lead.data
  const prefill: QuotationPrefill | undefined = l
    ? {
        lead: { id: l.id, name: l.name, phone: l.phone, eventTypes: l.event_types.length ? l.event_types : l.event_type ? [l.event_type] : [] },
        client: l.client ? { id: l.client, name: l.client_name ?? l.name, phone: l.phone } : null,
        booking: l.booking?.id ?? null,
        venue: l.venue,
        rows: garland.data && Number(garland.data.total) > 0 ? [{ description: GARLAND_LINE, rate: String(Number(garland.data.total)) }] : undefined,
      }
    : b
      ? { client: { id: b.client, name: b.client_name, phone: b.client_phone }, booking: b.id, venue: b.venue }
      : undefined
  return (
    <div>
      {l ? <BackLink to={`/admin/crm/leads/${l.id}`} label={`Back to lead · ${l.name}`} /> : <BackLink to="/admin/accounts/quotations" label="Quotations" />}
      <h2 className="mb-4 text-2xl font-semibold text-brand-800">{l ? `New quotation for ${l.name}` : 'New quotation'}</h2>
      <QuotationEditor prefill={prefill} />
    </div>
  )
}

/**
 * /accounts/invoices/new?quotation=ID bills rows picked from that quotation; with no quotation,
 * a quotation is picked first (?booking=ID: from that event's quotations, straight to the only
 * one there is). ?blank=1 (with or without ?booking=ID) opens the plain GST line editor instead.
 */
function NewInvoiceForm() {
  const [params] = useSearchParams()
  const quotationId = Number(params.get('quotation')) || 0
  const bookingId = Number(params.get('booking')) || 0
  if (quotationId) return <NewInvoiceFromQuotation id={quotationId} />
  if (!params.get('blank')) return <PickQuotationToBill booking={bookingId} />
  return <NewBlankInvoiceForm />
}

function NewInvoiceFromQuotation({ id }: { id: number }) {
  const { data: q, isLoading, error } = useQuotation(id)
  if (!q) return <QueryState isLoading={isLoading} error={error} />
  return (
    <div>
      <BackLink to={`/admin/accounts/quotations/${q.id}`} label={`Back to quotation ${q.number}`} />
      <h2 className="mb-1 text-2xl font-semibold text-brand-800">New invoice from {q.number}</h2>
      <p className="mb-4 text-sm text-stone-600">
        {q.client_name}
        {q.venue && ` · ${q.venue}`}
      </p>
      {q.invoice ? (
        <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">
          This quotation already has an invoice:{' '}
          <Link to={`/admin/accounts/invoices/${q.invoice.id}`} className="font-medium underline">
            {q.invoice.number ?? 'draft'}
          </Link>
          . Open it, or cancel it to bill again.
        </p>
      ) : q.entries.length === 0 ? (
        <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">This quotation has no rows to bill.</p>
      ) : (
        <InvoiceRowsEditor quotation={q} />
      )}
    </div>
  )
}

/** Step one of a new invoice: which quotation to bill. From an event (`booking`), only its quotations. */
function PickQuotationToBill({ booking }: { booking: number }) {
  const [search, setSearch] = useState('')
  const debounced = useDebounced(search)
  const { data, isLoading, error } = useQuotations({ search: debounced, page_size: 20, ordering: '-date,-id', ...(booking && { booking }) })
  const billable = data?.results.filter((q) => !q.invoice && q.entries.length > 0) ?? []
  // From an event with exactly one quotation to bill, there's nothing to pick.
  if (booking && !debounced && data && data.results.length === 1 && billable.length === 1) {
    return <Navigate replace to={`/admin/accounts/invoices/new?quotation=${billable[0].id}`} />
  }
  return (
    <div>
      {booking ? <BackLink to={`/admin/events/${booking}`} label="Back to event" /> : <BackLink to="/admin/accounts/invoices" label="Invoices" />}
      <h2 className="mb-1 text-2xl font-semibold text-brand-800">{booking ? 'New invoice for this event' : 'New invoice'}</h2>
      <p className="mb-4 text-sm text-stone-600">
        {booking && data && data.results.length === 0 && !debounced
          ? 'This event has no quotation yet. Make a quotation first, then bill its rows, or start a blank invoice below.'
          : 'Pick the quotation to bill. Its rows and photos come into the invoice, and you choose which ones to bill.'}
      </p>
      <label className="relative mb-4 block max-w-sm">
        <span className="sr-only">Search quotations</span>
        <Search className="absolute top-2.5 left-3 size-4 text-stone-400" />
        <input
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search quotation, client…"
          className="w-full rounded-lg border border-stone-300 bg-white py-2 pr-3 pl-9 text-sm"
        />
      </label>
      <QueryState isLoading={isLoading} error={error} />
      {data && data.results.length === 0 && <EmptyState>No quotations found.</EmptyState>}
      {data && data.results.length > 0 && (
        <ul className="divide-y divide-stone-100 rounded-xl border border-stone-200 bg-white">
          {data.results.map((q) => (
            <li key={q.id} className="flex flex-wrap items-center gap-3 px-4 py-3 text-sm">
              <div className="min-w-0 flex-1">
                <p className="font-medium text-stone-900">
                  {q.number} · {q.client_name}
                </p>
                <p className="text-xs text-stone-500">
                  {fmtDate(q.date)}
                  {q.venue && ` · ${q.venue}`} · {q.entries.length} row{q.entries.length === 1 ? '' : 's'}
                </p>
              </div>
              {q.invoice ? (
                <Link to={`/admin/accounts/invoices/${q.invoice.id}`} className="text-sm text-brand-700 hover:underline">
                  Invoiced · {q.invoice.number ?? 'draft'}
                </Link>
              ) : q.entries.length ? (
                <Link
                  to={`/admin/accounts/invoices/new?quotation=${q.id}`}
                  className="rounded-lg bg-brand-700 px-3 py-1.5 text-sm font-medium text-white hover:bg-brand-800"
                >
                  Bill this
                </Link>
              ) : (
                <span className="text-xs text-stone-400">No rows</span>
              )}
            </li>
          ))}
        </ul>
      )}
      <p className="mt-4 text-sm text-stone-500">
        {booking ? (
          <>
            <Link to={`/admin/accounts/quotations/new?booking=${booking}`} className="text-brand-700 hover:underline">
              New quotation for this event
            </Link>
            {' · '}
          </>
        ) : (
          'Not from a quotation? '
        )}
        <Link to={`/admin/accounts/invoices/new?blank=1${booking ? `&booking=${booking}` : ''}`} className="text-brand-700 hover:underline">
          Blank invoice
        </Link>
      </p>
    </div>
  )
}

/** /accounts/invoices/new?booking=ID prefills client, event and one line from the booking. */
function NewBlankInvoiceForm() {
  const [params] = useSearchParams()
  const bookingId = Number(params.get('booking')) || 0
  const { data: settings } = useSettings()
  const { data: taxRates } = useTaxRates()
  const booking = useBooking(bookingId)
  if (!settings || !taxRates || (bookingId && !booking.data)) return <FullPageSpinner />
  const b = booking.data
  const defaultTax = String(Number(taxRates.find((t) => t.id === settings.default_tax_rate)?.rate ?? 18))
  const prefill: Prefill | undefined = b
    ? {
        client: { id: b.client, name: b.client_name, phone: b.client_phone },
        booking: b.id,
        items: [
          {
            description: `${b.event_type_label} decoration — ${b.title} (${fmtDate(b.event_date)}, ${b.venue})`,
            sac: settings.default_sac,
            quantity: '1',
            unit: 'Nos',
            rate: b.agreed_amount ?? '',
            discount: '0',
            tax_rate: defaultTax,
          },
        ],
      }
    : undefined
  return (
    <div>
      <BackLink to="/admin/accounts/invoices" label="Invoices" />
      <h2 className="mb-4 text-2xl font-semibold text-brand-800">New invoice (draft)</h2>
      <DocumentEditor kind="invoice" prefill={prefill} />
    </div>
  )
}

export function EditDocumentPage({ kind }: { kind: 'invoice' | 'quotation' }) {
  const id = Number(useParams().id)
  const { data: settings } = useSettings()
  const { data: taxRates } = useTaxRates()
  const invoice = useInvoice(kind === 'invoice' ? id : 0)
  const quotation = useQuotation(kind === 'quotation' ? id : 0)
  const doc = kind === 'invoice' ? invoice.data : quotation.data
  // An invoice made from a quotation's rows is edited with those rows.
  const source = useQuotation(invoice.data?.from_rows && invoice.data.quotation ? invoice.data.quotation : 0)
  const fromLead = Boolean((useLocation().state as { fromLead?: boolean } | null)?.fromLead)
  if (!settings || !taxRates || !doc || (invoice.data?.from_rows && invoice.data.quotation && !source.data)) return <FullPageSpinner />
  return (
    <div>
      {/* Opened from the lead's page, so the way back is to the lead. */}
      {fromLead && 'lead' in doc && doc.lead ? (
        <BackLink to={`/admin/crm/leads/${doc.lead}`} label={`Back to lead · ${doc.lead_name}`} />
      ) : (
        <BackLink to={`/admin/accounts/${kind}s/${id}`} label="Back" />
      )}
      <h2 className="mb-4 text-2xl font-semibold text-brand-800">Edit {kind === 'invoice' ? 'draft invoice' : `quotation ${doc.number}`}</h2>
      {'entries' in doc ? (
        <QuotationEditor doc={doc} />
      ) : 'from_rows' in doc && doc.from_rows && source.data ? (
        <InvoiceRowsEditor quotation={source.data} doc={doc} />
      ) : (
        <DocumentEditor kind={kind} doc={doc} />
      )}
    </div>
  )
}

function BackLink({ to, label }: { to: string; label: string }) {
  return (
    <Link to={to} className="mb-3 inline-flex items-center gap-1 text-sm text-stone-600 hover:text-brand-700">
      <ArrowLeft className="size-4" /> {label}
    </Link>
  )
}

// --- View pages --------------------------------------------------------------------------------

export function InvoiceViewPage() {
  const id = Number(useParams().id)
  const { data, isLoading, error } = useInvoice(id)
  if (!data) return <QueryState isLoading={isLoading} error={error} />
  return <InvoiceView inv={data} />
}

function InvoiceView({ inv }: { inv: Invoice }) {
  const { hasRole } = useAuth()
  const navigate = useNavigate()
  const canWrite = hasRole('OWNER', 'MANAGER', 'ACCOUNTANT')
  const issue = useAccountsMutation(accounts.issueInvoice)
  const remove = useAccountsMutation(accounts.deleteInvoice)
  const cancel = useAccountsMutation(accounts.cancelInvoice)
  const [paying, setPaying] = useState(false)
  const [cancelling, setCancelling] = useState(false)
  const [reason, setReason] = useState('')
  const open = inv.status === 'ISSUED' || inv.status === 'PARTIALLY_PAID'
  const liveAllocations = inv.allocations.filter((a) => !a.receipt_cancelled)

  return (
    <div>
      <BackLink to="/admin/accounts/invoices" label="Invoices" />
      <DocHeader
        title={inv.number ?? 'Draft invoice'}
        status={<DocStatus kind="invoice" status={inv.status} label={inv.status === 'ISSUED' ? 'Unpaid' : inv.status_label} />}
        subtitle={`${inv.client_name} · ${fmtDate(inv.invoice_date)}${inv.due_date ? ` · due ${fmtDate(inv.due_date)}` : ''}`}
      >
        <PreviewButton url={`/accounts/invoices/${inv.id}/pdf/`} title={`Preview · ${inv.number ?? 'draft invoice'}`} />
        <FileButton url={`/accounts/invoices/${inv.id}/pdf/`} label="PDF" />
        {canWrite && inv.status === 'DRAFT' && (
          <>
            <Link to={`/admin/accounts/invoices/${inv.id}/edit`} className="rounded-lg border border-stone-300 bg-white px-4 py-2 text-sm hover:bg-stone-50">
              Edit
            </Link>
            <Button loading={issue.isPending} onClick={() => issue.mutate(inv.id)}>
              <CheckCircle2 className="size-4" /> Issue invoice
            </Button>
          </>
        )}
        {canWrite && open && <Button onClick={() => setPaying(true)}>Record payment</Button>}
      </DocHeader>
      {inv.status === 'DRAFT' && (
        <p className="mb-4 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">
          Draft — not yet a tax invoice. Issuing gives it the next invoice number, locks it, and posts it to the books.
        </p>
      )}
      {inv.status === 'CANCELLED' && (
        <p className="mb-4 rounded-lg bg-stone-100 px-3 py-2 text-sm">Cancelled: {inv.cancel_reason}. The number stays used, as GST requires.</p>
      )}
      <FormError error={issue.error ?? cancel.error ?? remove.error} />

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <DocBody doc={inv} />
        <aside className="space-y-4">
          <Panel title="Payment">
            <dl className="space-y-1 text-sm">
              <Line label="Total" value={<Money value={inv.total} />} />
              <Line label="Received" value={<Money value={inv.amount_paid} />} />
              <Line label={<strong>Balance due</strong>} value={<Money value={inv.status === 'CANCELLED' ? '0' : inv.balance_due} strong />} />
            </dl>
            {liveAllocations.length > 0 && (
              <ul className="mt-3 space-y-1 border-t border-stone-100 pt-3 text-xs text-stone-600">
                {liveAllocations.map((a) => (
                  <li key={a.id} className="flex justify-between">
                    <span>
                      {a.receipt_number} · {fmtDate(a.receipt_date)}
                    </span>
                    <Money value={a.amount} />
                  </li>
                ))}
              </ul>
            )}
          </Panel>
          {inv.booking && (
            <Panel title="Event">
              <Link to={`/admin/events/${inv.booking}`} className="text-sm text-brand-700 hover:underline">
                {inv.booking_number} · {inv.booking_title}
              </Link>
            </Panel>
          )}
          {inv.quotation_number && (
            <Panel title="From quotation">
              <Link to={`/admin/accounts/quotations/${inv.quotation}`} className="text-sm text-brand-700 hover:underline">
                {inv.quotation_number}
              </Link>
            </Panel>
          )}
          {canWrite && inv.status === 'DRAFT' && (
            <DeleteButton
              label="Delete draft"
              pending={remove.isPending}
              onDelete={() => remove.mutate(inv.id, { onSuccess: () => navigate('/admin/accounts/invoices') })}
            />
          )}
          {canWrite && open && (
            <div className="rounded-xl border border-red-100 p-4 text-sm">
              {cancelling ? (
                <form
                  className="space-y-2"
                  onSubmit={(e) => {
                    e.preventDefault()
                    cancel.mutate({ id: inv.id, reason }, { onSuccess: () => setCancelling(false) })
                  }}
                >
                  <label className="block">
                    Reason for cancelling *
                    <input required value={reason} onChange={(e) => setReason(e.target.value)} className="mt-1 w-full rounded-lg border border-stone-300 px-2 py-1.5" />
                  </label>
                  <div className="flex gap-2">
                    <Button type="submit" variant="danger" loading={cancel.isPending}>
                      Cancel invoice
                    </Button>
                    <Button type="button" variant="ghost" onClick={() => setCancelling(false)}>
                      Keep
                    </Button>
                  </div>
                </form>
              ) : (
                <button onClick={() => setCancelling(true)} className="text-red-700 hover:underline">
                  Cancel invoice…
                </button>
              )}
            </div>
          )}
        </aside>
      </div>
      <Modal wide open={paying} title={`Record payment — ${inv.number}`} onClose={() => setPaying(false)}>
        {paying && (
          <ReceiptForm
            presetClient={{ id: inv.client, name: inv.client_name, phone: '' }}
            presetInvoice={inv}
            presetBooking={inv.booking}
            onDone={() => setPaying(false)}
          />
        )}
      </Modal>
    </div>
  )
}

export function QuotationViewPage() {
  const id = Number(useParams().id)
  const { data, isLoading, error } = useQuotation(id)
  if (!data) return <QueryState isLoading={isLoading} error={error} />
  return <QuotationView q={data} />
}

function QuotationView({ q }: { q: Quotation }) {
  const navigate = useNavigate()
  const canBill = useAuth().hasRole('OWNER', 'MANAGER', 'ACCOUNTANT')
  const setStatus = useAccountsMutation(accounts.quotationStatus)
  const remove = useAccountsMutation(accounts.deleteQuotation)
  const editable = q.status !== 'INVOICED'

  return (
    <div>
      <BackLink to="/admin/accounts/quotations" label="Quotations" />
      <DocHeader
        title={q.number}
        status={<DocStatus kind="quotation" status={q.status} label={q.status_label} />}
        subtitle={`${q.client_name} · ${fmtDate(q.date)}${q.valid_until ? ` · valid until ${fmtDate(q.valid_until)}` : ''}`}
      >
        <PreviewButton url={`/accounts/quotations/${q.id}/pdf/`} title={`Preview · ${q.number}`} />
        <FileButton url={`/accounts/quotations/${q.id}/pdf/`} label="PDF" />
        {editable && (
          <Link to={`/admin/accounts/quotations/${q.id}/edit`} className="rounded-lg border border-stone-300 bg-white px-4 py-2 text-sm hover:bg-stone-50">
            Edit
          </Link>
        )}
        {q.invoice ? (
          <Link
            to={`/admin/accounts/invoices/${q.invoice.id}`}
            className="rounded-lg border border-brand-300 bg-brand-50 px-4 py-2 text-sm font-medium text-brand-800 hover:bg-brand-100"
          >
            Invoice {q.invoice.number ?? '(draft)'}
          </Link>
        ) : (
          q.entries.length > 0 &&
          canBill && (
            <Link to={`/admin/accounts/invoices/new?quotation=${q.id}`} className="rounded-lg bg-brand-700 px-4 py-2 text-sm font-medium text-white hover:bg-brand-800">
              Make invoice
            </Link>
          )
        )}
        {q.status === 'DRAFT' && (
          <Button variant="secondary" loading={setStatus.isPending} onClick={() => setStatus.mutate({ id: q.id, status: 'SENT' })}>
            Mark as sent
          </Button>
        )}
        {(q.status === 'SENT' || q.status === 'DRAFT') && (
          <Button variant="secondary" loading={setStatus.isPending} onClick={() => setStatus.mutate({ id: q.id, status: 'ACCEPTED' })}>
            Client accepted
          </Button>
        )}
      </DocHeader>
      <FormError error={setStatus.error ?? remove.error} />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <QuotationBody q={q} />
        <aside className="space-y-4">
          {q.booking && (
            <Panel title="Event">
              <Link to={`/admin/events/${q.booking}`} className="text-sm text-brand-700 hover:underline">
                {q.booking_number} · {q.booking_title}
              </Link>
            </Panel>
          )}
          {q.lead && (
            <Panel title="Lead">
              <Link to={`/admin/crm/leads/${q.lead}`} className="text-sm text-brand-700 hover:underline">
                {q.lead_name}
              </Link>
            </Panel>
          )}
          {(q.status === 'SENT' || q.status === 'ACCEPTED') && (
            <Button variant="ghost" className="text-stone-600" onClick={() => setStatus.mutate({ id: q.id, status: 'REJECTED' })}>
              Mark rejected
            </Button>
          )}
          {q.status === 'DRAFT' && (
            <DeleteButton
              label="Delete draft"
              pending={remove.isPending}
              onDelete={() => remove.mutate(q.id, { onSuccess: () => navigate('/admin/accounts/quotations') })}
            />
          )}
        </aside>
      </div>
    </div>
  )
}

/** The quotation as printed: From / To, venue and event, then the rows. No total. */
function QuotationBody({ q }: { q: Quotation }) {
  const { data: settings } = useSettings()
  return (
    <section className="rounded-xl border border-stone-200 bg-white p-5">
      <div className="grid gap-4 text-sm sm:grid-cols-2">
        <div>
          <p className="text-xs text-stone-500 uppercase">From</p>
          {settings && (
            <>
              <p className="font-medium">{settings.legal_name}</p>
              <p className="text-stone-600 tabular-nums">{[settings.phone, settings.alt_phone].filter(Boolean).join(' · ')}</p>
              {settings.gstin && <p className="text-stone-600">GSTIN {settings.gstin}</p>}
              {settings.address && <p className="whitespace-pre-line text-stone-600">{settings.address}</p>}
            </>
          )}
        </div>
        <div className="sm:text-right">
          <p className="text-xs text-stone-500 uppercase">To</p>
          <p className="font-medium">{q.client_name}</p>
          <p className="text-stone-600 tabular-nums">{prettyPhone(q.phone || q.client_phone)}</p>
          {q.client_gstin && <p className="text-stone-600">GSTIN {q.client_gstin}</p>}
        </div>
      </div>
      {(q.venue || q.event_type_label) && (
        <div className="mt-5 text-center text-sm">
          {q.venue && <p className="text-base font-medium">{q.venue}</p>}
          {q.event_type_label && <p className="text-stone-600">{q.event_type_label}</p>}
        </div>
      )}
      <ol className="mt-5 divide-y divide-stone-100 border-t border-stone-100">
        {q.entries.map((e, n) => (
          <li key={e.id} className="py-3 text-sm">
            {e.images.some(Boolean) && (
              // Up to three photos side by side; the first row's are larger, as on the PDF.
              <div
                className={`mb-2 ml-7 grid gap-2 ${n === 0 ? 'max-w-2xl' : 'max-w-md'} ${['', 'grid-cols-1', 'grid-cols-2', 'grid-cols-3'][e.images.filter(Boolean).length]}`}
              >
                {e.images.filter(Boolean).map((src, k) => (
                  <img key={k} src={src!} alt={`Row ${n + 1} photo ${k + 1}`} className="aspect-[16/9] w-full rounded-lg object-cover ring-1 ring-stone-200" />
                ))}
              </div>
            )}
            <div className="flex gap-3">
              <span className="w-4 shrink-0 text-stone-500">{n + 1}.</span>
              <p className="flex-1 whitespace-pre-line">{e.description || <span className="text-stone-400">(photo only)</span>}</p>
              <span className="shrink-0 tabular-nums">{e.rate !== null ? <Money value={e.rate} /> : <span className="text-stone-400">——</span>}</span>
            </div>
          </li>
        ))}
      </ol>
      {(q.notes || q.terms) && (
        <div className="mt-5 grid gap-4 border-t border-stone-100 pt-4 text-sm sm:grid-cols-2">
          {q.notes && (
            <div>
              <p className="text-xs text-stone-500 uppercase">Notes</p>
              <p className="whitespace-pre-line">{q.notes}</p>
            </div>
          )}
          {q.terms && (
            <div>
              <p className="text-xs text-stone-500 uppercase">Terms</p>
              <p className="whitespace-pre-line text-stone-600">{q.terms}</p>
            </div>
          )}
        </div>
      )}
    </section>
  )
}

// --- Shared pieces -------------------------------------------------------------------------------

function DocHeader({ title, status, subtitle, children }: { title: string; status: ReactNode; subtitle: string; children: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-start gap-3">
      <div>
        <div className="flex items-center gap-2">
          <h2 className="font-display text-3xl font-semibold text-brand-800">{title}</h2>
          {status}
        </div>
        <p className="text-sm text-stone-600">{subtitle}</p>
      </div>
      <div className="flex flex-wrap gap-2 sm:ml-auto">{children}</div>
    </div>
  )
}

function Panel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="rounded-xl border border-stone-200 bg-white p-4">
      <h3 className="mb-2 font-sans text-xs font-semibold tracking-wide text-stone-500 uppercase">{title}</h3>
      {children}
    </section>
  )
}

function Line({ label, value }: { label: ReactNode; value: ReactNode }) {
  return (
    <div className="flex justify-between gap-3">
      <dt className="text-stone-600">{label}</dt>
      <dd>{value}</dd>
    </div>
  )
}

function DocBody({ doc }: { doc: Invoice | Quotation }) {
  const intra = Number(doc.igst_total) === 0
  // Made from a quotation's rows: shown as on its PDF, one rate per row, then one discount for the whole invoice.
  const rowsLayout = 'from_rows' in doc && doc.from_rows
  return (
    <section className="rounded-xl border border-stone-200 bg-white p-5">
      <div className="mb-4 grid gap-4 text-sm sm:grid-cols-2">
        <div>
          <p className="text-xs text-stone-500 uppercase">Bill to</p>
          <p className="font-medium">{'billing_name' in doc && doc.billing_name ? doc.billing_name : doc.client_name}</p>
          {'billing_address' in doc && doc.billing_address && <p className="whitespace-pre-line text-stone-600">{doc.billing_address}</p>}
          {(('billing_gstin' in doc && doc.billing_gstin) || doc.client_gstin) && (
            <p className="text-stone-600">GSTIN {('billing_gstin' in doc && doc.billing_gstin) || doc.client_gstin}</p>
          )}
        </div>
        <div>
          <p className="text-xs text-stone-500 uppercase">Place of supply</p>
          <p>
            {doc.place_of_supply} - {doc.place_of_supply_name} ({intra ? 'CGST + SGST' : 'IGST'})
          </p>
        </div>
      </div>
      {'images' in doc &&
        (
          [
            ['main', 'Images on the quotation PDF', 'Quotation image'],
            ['garland', 'Garland images', 'Garland image'],
          ] as const
        ).map(([kind, label, alt]) => {
          const shown = doc.images.filter((img) => (img.kind ?? 'main') === kind)
          if (!shown.length) return null
          return (
            <div key={kind} className="mb-5 max-w-3xl">
              {kind === 'garland' && <p className="mb-2 text-xs text-stone-500 uppercase">Garland images</p>}
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3" aria-label={label}>
                {shown.map((img, n) => (
                  <img key={img.id} src={img.image} alt={`${alt} ${n + 1}`} className="aspect-[16/9] w-full rounded-lg object-cover ring-1 ring-stone-200" />
                ))}
              </div>
            </div>
          )
        })}
      <div className="overflow-x-auto">
        {/* Numbers never wrap and every column has the same gap, so figures line up cleanly. */}
        <table className="w-full min-w-[30rem] text-sm">
          <thead className="border-b border-stone-200 text-left text-xs text-stone-500">
            <tr className="[&>th]:px-3 [&>th]:py-2.5 [&>th]:font-medium [&>th:first-child]:pl-0 [&>th:last-child]:pr-0">
              <th>Description</th>
              {rowsLayout ? (
                <th className="text-right">Rate</th>
              ) : (
                <>
                  <th className="text-right">Qty</th>
                  <th className="text-right">Rate</th>
                  <th className="text-right">Disc.</th>
                  <th className="text-right">Amount</th>
                </>
              )}
            </tr>
          </thead>
          <tbody className="divide-y divide-stone-100">
            {doc.items.map((i, n) => (
              <tr key={n} className="align-top [&>td]:px-3 [&>td]:py-3 [&>td:first-child]:pl-0 [&>td:last-child]:pr-0">
                <td className="leading-snug">
                  {i.images?.some(Boolean) && (
                    <span className="mb-2 flex flex-wrap gap-1.5">
                      {i.images.filter(Boolean).map((src, k) => (
                        <img key={k} src={src!} alt={`Line ${n + 1} photo ${k + 1}`} className="h-16 w-28 rounded-md object-cover ring-1 ring-stone-200" />
                      ))}
                    </span>
                  )}
                  <span className="whitespace-pre-line">{i.description || (rowsLayout && <span className="text-stone-400">(photo only)</span>)}</span>
                  <span className="mt-1 block text-xs text-stone-500 tabular-nums">
                    {i.sac && `SAC ${i.sac} · `}GST {Number(i.tax_rate)}%
                  </span>
                </td>
                {rowsLayout ? (
                  <td className="text-right font-medium whitespace-nowrap tabular-nums">
                    <Money value={i.rate} />
                  </td>
                ) : (
                  <>
                    <td className="text-right whitespace-nowrap tabular-nums">
                      {Number(i.quantity)} {i.unit}
                    </td>
                    <td className="text-right whitespace-nowrap tabular-nums">
                      <Money value={i.rate} />
                    </td>
                    <td className="text-right whitespace-nowrap tabular-nums">
                      {Number(i.discount) ? <Money value={i.discount} /> : <span className="text-stone-400">—</span>}
                    </td>
                    <td className="text-right font-medium whitespace-nowrap tabular-nums">
                      <Money value={i.amount} />
                    </td>
                  </>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <dl className="mt-5 ml-auto max-w-xs space-y-1.5 border-t border-stone-100 pt-4 text-sm tabular-nums">
        {rowsLayout && (
          <>
            <Line label="Total of rows" value={<Money value={doc.subtotal} />} />
            {Number(doc.discount_total) > 0 && <Line label="Discount" value={<Money value={-Number(doc.discount_total)} />} />}
          </>
        )}
        {(!rowsLayout || Number(doc.discount_total) > 0) && <Line label="Taxable value" value={<Money value={doc.taxable_total} />} />}
        {intra ? (
          <>
            <Line label="CGST" value={<Money value={doc.cgst_total} />} />
            <Line label="SGST" value={<Money value={doc.sgst_total} />} />
          </>
        ) : (
          <Line label="IGST" value={<Money value={doc.igst_total} />} />
        )}
        {Number(doc.round_off) !== 0 && <Line label="Round off" value={<Money value={doc.round_off} />} />}
        <div className="flex justify-between border-t-2 border-brand-700 pt-1.5 text-base font-semibold">
          <dt>Total</dt>
          <dd>
            <Money value={doc.total} />
          </dd>
        </div>
      </dl>
      {(doc.notes || doc.terms) && (
        <div className="mt-5 grid gap-4 border-t border-stone-100 pt-4 text-sm sm:grid-cols-2">
          {doc.notes && (
            <div>
              <p className="text-xs text-stone-500 uppercase">Notes</p>
              <p className="whitespace-pre-line">{doc.notes}</p>
            </div>
          )}
          {doc.terms && (
            <div>
              <p className="text-xs text-stone-500 uppercase">Terms</p>
              <p className="whitespace-pre-line text-stone-600">{doc.terms}</p>
            </div>
          )}
        </div>
      )}
    </section>
  )
}

// Route-level wrappers.
export function NewInvoicePage() {
  return <NewDocumentPage kind="invoice" />
}
export function NewQuotationPage() {
  return <NewDocumentPage kind="quotation" />
}
export function EditInvoicePage() {
  return <EditDocumentPage kind="invoice" />
}
export function EditQuotationPage() {
  return <EditDocumentPage kind="quotation" />
}
