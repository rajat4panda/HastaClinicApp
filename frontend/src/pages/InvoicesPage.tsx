/**
 * HASTA — Invoices · Editorial Wellness
 *
 * Two modes on one page, driven by the ?invoiceId query param:
 *
 *   No invoiceId →  Create-on-left + recent-list-on-right (browse / compose)
 *   invoiceId    →  Detail split: editor left, summary + payments right
 *
 * Every hook and payload shape identical to the previous file:
 *   useInvoices, useInvoice, useCreateInvoice, useUpdateInvoice,
 *   useFinalizeInvoice, useCancelInvoice, useInvoicePdfInfo,
 *   usePatients (for the create-form dropdown).
 */
import { useMemo, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import {
  Plus, Trash2, Search, ArrowLeft, FileText, Ban, CheckCircle2,
  Download, Loader2, Calendar, ChevronDown, AlertCircle,
} from 'lucide-react'
import {
  useCancelInvoice,
  useCreateInvoice,
  useFinalizeInvoice,
  useInvoice,
  useInvoicePdfInfo,
  useInvoices,
  useUpdateInvoice,
  type CreateInvoicePayload,
  type InvoiceLineItemRequest,
  type InvoiceStatus,
} from '@/api/invoices'
import { usePatients } from '@/api/patients'
import { toast } from '@/hooks/use-toast'
import { cn } from '@/lib/utils'

// ── Defaults & helpers ───────────────────────────────────────────────────────

const blankLine = (): InvoiceLineItemRequest => ({
  itemType: 'SERVICE',
  description: '',
  quantity: 1,
  unitPrice: 0,
  discountPct: 0,
  gstPct: 0,
})

const ITEM_TYPE_LABEL: Record<string, string> = {
  SERVICE: 'Service',
  PRODUCT: 'Product',
  PACKAGE_PURCHASE: 'Package purchase',
  PACKAGE_REDEMPTION: 'Package redemption',
  DISCOUNT: 'Discount',
}

type StatusFilter = 'ALL' | InvoiceStatus

const STATUS_CHIPS: { key: StatusFilter; label: string }[] = [
  { key: 'ALL',             label: 'All' },
  { key: 'DRAFT',           label: 'Draft' },
  { key: 'CONFIRMED',       label: 'Confirmed' },
  { key: 'PARTIALLY_PAID',  label: 'Partially paid' },
  { key: 'PAID',            label: 'Paid' },
  { key: 'CANCELLED',       label: 'Cancelled' },
]

function fmt(n: number) {
  return `₹${n.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}

function formatDate(iso?: string | null): string {
  if (!iso) return '—'
  try { return new Intl.DateTimeFormat('en-GB', { day: '2-digit', month: 'short', year: 'numeric' }).format(new Date(iso)) }
  catch { return iso }
}

function initials(name: string): string {
  return name.split(' ').filter(Boolean).slice(0, 2).map(w => w[0]!.toUpperCase()).join('')
}

function avatarGradient(id: string): string {
  const g = [
    'linear-gradient(135deg, var(--mon-500), var(--mon-700))',
    'linear-gradient(135deg, var(--gold-400), var(--gold-600))',
    'linear-gradient(135deg, var(--kumkum-400), var(--kumkum-600))',
    'linear-gradient(135deg, var(--mon-400), var(--mon-600))',
  ]
  let h = 0
  for (let i = 0; i < id.length; i++) h = (h * 31 + id.charCodeAt(i)) | 0
  return g[Math.abs(h) % g.length]
}

// ── Status → tint ────────────────────────────────────────────────────────────

function statusTint(status: string): { bg: string; text: string; border: string } {
  switch (status) {
    case 'DRAFT':
      return { bg: 'var(--linen-200)',  text: 'var(--ink-700)',     border: 'var(--linen-400)' }
    case 'CONFIRMED':
      return { bg: 'var(--mon-100)',    text: 'var(--mon-800)',     border: 'var(--mon-200)' }
    case 'PARTIALLY_PAID':
      return { bg: 'var(--gold-100)',   text: 'var(--gold-800)',    border: 'var(--gold-300)' }
    case 'PAID':
      return { bg: 'var(--mon-100)',    text: 'var(--mon-800)',     border: 'var(--mon-300)' }
    case 'CANCELLED':
      return { bg: 'var(--kumkum-50)',  text: 'var(--kumkum-700)',  border: 'var(--kumkum-100)' }
    default:
      return { bg: 'var(--linen-200)',  text: 'var(--ink-700)',     border: 'var(--linen-400)' }
  }
}

function StatusPill({ status }: { status: string }) {
  const t = statusTint(status)
  return (
    <span
      className="inline-flex items-center px-2 py-0.5 rounded-full"
      style={{
        background: t.bg,
        color: t.text,
        border: `1px solid ${t.border}`,
        fontSize: '10.5px',
        fontWeight: 500,
        letterSpacing: '0.06em',
        textTransform: 'uppercase',
      }}
    >
      {status.replace(/_/g, ' ').toLowerCase()}
    </span>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Page
// ═══════════════════════════════════════════════════════════════════════════

export default function InvoicesPage() {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const invoiceId = searchParams.get('invoiceId') || undefined

  // Filters (only used in list mode)
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('ALL')
  const [search, setSearch] = useState('')

  const listParams = useMemo(() => ({
    page: 1,
    page_size: 20,
    search,
    ...(statusFilter !== 'ALL' ? { status: statusFilter } : {}),
  }), [search, statusFilter])

  const { data: list, isLoading } = useInvoices(listParams)
  const { data: invoice } = useInvoice(invoiceId)
  const { data: patients } = usePatients({ page: 1, page_size: 100, search: '' })

  const createInvoice   = useCreateInvoice()
  const updateInvoice   = useUpdateInvoice(invoiceId)
  const finalizeInvoice = useFinalizeInvoice(invoiceId)
  const cancelInvoice   = useCancelInvoice(invoiceId)
  const invoicePdfInfo  = useInvoicePdfInfo(invoiceId)

  const [lineItems, setLineItems] = useState<InvoiceLineItemRequest[]>([])
  const [createForm, setCreateForm] = useState<CreateInvoicePayload>({
    patientId: '',
    invoiceDate: new Date().toISOString().slice(0, 10),
    dueDate:     new Date().toISOString().slice(0, 10),
    notes: '',
    termsConditions: 'Payment due on receipt',
    lineItems: [blankLine()],
  })

  // Resolve the line items currently being edited
  const workingItems = useMemo(() => (
    lineItems.length
      ? lineItems
      : (invoice?.lineItems || []).map(li => ({
          lineItemId: li.lineItemId,
          itemType: li.itemType,
          description: li.description,
          serviceCode: li.serviceCode || '',
          hsn: li.hsn || '',
          quantity: li.quantity,
          unitPrice: li.unitPrice,
          discountPct: li.discountPct,
          gstPct: li.gstPct,
          packageId: li.packageId || undefined,
          treatmentPlanItemId: li.treatmentPlanItemId || undefined,
        }))
  ), [invoice, lineItems])

  const draftTotals = useMemo(() => {
    const items = invoice ? workingItems : createForm.lineItems
    return items.reduce((acc, item) => {
      const gross = (item.quantity || 0) * (item.unitPrice || 0)
      const discountAmt = gross * ((item.discountPct || 0) / 100)
      const taxable = gross - discountAmt
      const taxAmt = taxable * ((item.gstPct || 0) / 100)
      acc.subtotal += gross
      acc.discount += discountAmt
      acc.tax += taxAmt
      acc.total += taxable + taxAmt
      return acc
    }, { subtotal: 0, discount: 0, tax: 0, total: 0 })
  }, [invoice, workingItems, createForm.lineItems])

  // ── Handlers ─────────────────────────────────────────────────────────────

  const saveInvoice = async () => {
    if (!invoice) return
    await updateInvoice.mutateAsync({
      patientId: invoice.patientId,
      doctorId: invoice.doctorId || undefined,
      appointmentId: invoice.appointmentId || undefined,
      encounterId: invoice.encounterId || undefined,
      treatmentPlanId: invoice.treatmentPlanId || undefined,
      invoiceDate: invoice.invoiceDate,
      dueDate: invoice.dueDate || invoice.invoiceDate,
      notes: invoice.notes || '',
      termsConditions: invoice.termsConditions || '',
      lineItems: workingItems,
    })
    toast({ title: 'Invoice saved' })
  }

  const createNewInvoice = async () => {
    if (!createForm.patientId) {
      toast({ title: 'Select a patient', variant: 'destructive' })
      return
    }
    if (!createForm.lineItems.some(li => li.description.trim())) {
      toast({ title: 'Add at least one line item', variant: 'destructive' })
      return
    }
    const payload = {
      ...createForm,
      lineItems: createForm.lineItems.filter(li => li.description.trim()),
    }
    const created = await createInvoice.mutateAsync(payload)
    toast({ title: 'Invoice created' })
    navigate(`/invoices?invoiceId=${created.invoiceId}`)
  }

  const handlePdfInfo = async () => {
    const info = await invoicePdfInfo.mutateAsync()
    toast({
      title: info.status === 'READY' ? 'PDF ready' : 'PDF pending',
      description: info.pdfUrl || 'Finalize invoice to generate/attach PDF metadata.',
    })
  }

  return (
    <div
      className="page-fade flex flex-col h-full overflow-hidden"
      style={{ background: 'var(--linen-50)' }}
    >
      {/* ── Header ───────────────────────────────────────────────────── */}
      <div className="px-8 pt-8 pb-5 max-w-[1600px] mx-auto w-full">
        {invoiceId ? (
          <button
            onClick={() => navigate('/invoices')}
            className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[12px] mb-3 transition-colors duration-decisive"
            style={{ color: 'var(--ink-500)' }}
            onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-200)' }}
            onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent' }}
          >
            <ArrowLeft size={13} />
            Invoices
          </button>
        ) : null}

        <div className="flex items-end justify-between flex-wrap gap-4">
          <div>
            <h1
              style={{
                fontFamily: 'var(--font-display)',
                fontSize: '32px',
                fontWeight: 400,
                color: 'var(--ink-900)',
                letterSpacing: '-0.02em',
                lineHeight: 1.1,
              }}
            >
              {invoiceId && invoice ? invoice.invoiceNumber : 'Invoices'}
            </h1>
            <p className="mt-1.5" style={{ fontSize: '13px', color: 'var(--ink-500)' }}>
              {invoiceId && invoice ? (
                <>
                  {invoice.patientName}
                  <span style={{ color: 'var(--ink-300)' }} className="mx-2">·</span>
                  Issued <span style={{ fontFamily: 'var(--font-mono)' }}>{formatDate(invoice.invoiceDate)}</span>
                </>
              ) : list ? (
                <>
                  {list.total.toLocaleString('en-IN')}{' '}
                  {list.total === 1 ? 'invoice' : 'invoices'}
                  {statusFilter !== 'ALL' && ` · ${statusFilter.replace(/_/g, ' ').toLowerCase()}`}
                </>
              ) : (
                '—'
              )}
            </p>
          </div>
          {invoiceId && invoice && <StatusPill status={invoice.status} />}
        </div>
      </div>

      {/* ── Body ─────────────────────────────────────────────────────── */}
      <div className="flex-1 overflow-y-auto">
        <div className="px-8 pb-10 max-w-[1600px] mx-auto">
          {!invoiceId ? (
            <ListMode
              list={list}
              isLoading={isLoading}
              statusFilter={statusFilter}
              onStatusChange={setStatusFilter}
              search={search}
              onSearchChange={setSearch}
              createForm={createForm}
              setCreateForm={setCreateForm}
              patients={patients}
              draftTotals={draftTotals}
              onCreate={createNewInvoice}
              createPending={createInvoice.isPending}
              onRowClick={(id: string) => navigate(`/invoices?invoiceId=${id}`)}
            />
          ) : invoice ? (
            <DetailMode
              invoice={invoice}
              workingItems={workingItems}
              setLineItems={setLineItems}
              draftTotals={draftTotals}
              onSave={saveInvoice}
              onFinalize={async () => {
                await saveInvoice()
                await finalizeInvoice.mutateAsync()
                toast({ title: 'Invoice finalized' })
              }}
              onCancel={async () => {
                await cancelInvoice.mutateAsync('Cancelled from billing screen')
                toast({ title: 'Invoice cancelled' })
              }}
              onPdfInfo={handlePdfInfo}
              saving={updateInvoice.isPending}
              finalizing={finalizeInvoice.isPending}
              cancelling={cancelInvoice.isPending}
              pdfPending={invoicePdfInfo.isPending}
              navigate={navigate}
            />
          ) : (
            <div
              className="flex items-center justify-center py-20"
              style={{ color: 'var(--ink-400)', fontSize: '13px' }}
            >
              Loading invoice…
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  LIST MODE — create on left, recent on right
// ═══════════════════════════════════════════════════════════════════════════

function ListMode({
  list, isLoading,
  statusFilter, onStatusChange, search, onSearchChange,
  createForm, setCreateForm, patients, draftTotals, onCreate, createPending,
  onRowClick,
}: any) {
  return (
    <div className="grid grid-cols-1 xl:grid-cols-[1.1fr_0.9fr] gap-5">
      {/* ── Create ────────────────────────────────────────────────── */}
      <Panel
        title="New invoice"
        subtitle="Build line items, preview totals, create as draft."
      >
        <div className="grid md:grid-cols-3 gap-4 mb-5">
          <PatientSelect
            value={createForm.patientId}
            onChange={(v: string) => setCreateForm((prev: CreateInvoicePayload) => ({ ...prev, patientId: v }))}
            patients={patients?.items || []}
          />
          <DateField
            label="Invoice date"
            value={createForm.invoiceDate}
            onChange={(v) => setCreateForm((prev: CreateInvoicePayload) => ({ ...prev, invoiceDate: v }))}
          />
          <DateField
            label="Due date"
            value={createForm.dueDate || ''}
            onChange={(v) => setCreateForm((prev: CreateInvoicePayload) => ({ ...prev, dueDate: v }))}
          />
        </div>

        <LineItemsEditor
          items={createForm.lineItems}
          onChange={(next) => setCreateForm((prev: CreateInvoicePayload) => ({
            ...prev,
            lineItems: next.length ? next : [blankLine()],
          }))}
        />

        <div className="mt-4 flex items-center justify-between gap-3 flex-wrap">
          <button
            onClick={() => setCreateForm((prev: CreateInvoicePayload) => ({
              ...prev,
              lineItems: [...prev.lineItems, blankLine()],
            }))}
            className="inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-[12px] transition-colors duration-considered"
            style={{
              background: 'white',
              border: '1px solid var(--linen-300)',
              color: 'var(--ink-800)',
              fontWeight: 500,
              letterSpacing: '-0.005em',
            }}
            onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-100)' }}
            onMouseLeave={(e) => { e.currentTarget.style.background = 'white' }}
          >
            <Plus size={12} />
            Add line
          </button>

          <button
            onClick={onCreate}
            disabled={createPending}
            className="inline-flex items-center gap-2 rounded-full px-5 py-2 text-[13px] font-medium transition-all duration-considered ease-considered active:scale-[.98] disabled:opacity-50"
            style={{
              background: 'var(--mon-800)',
              color: 'var(--linen-50)',
              boxShadow: '0 1px 2px rgba(11,24,17,0.3)',
              letterSpacing: '-0.005em',
            }}
          >
            {createPending ? (
              <><Loader2 size={13} className="animate-spin" /> Creating…</>
            ) : (
              <>
                <FileText size={13} />
                Create invoice
              </>
            )}
          </button>
        </div>

        <TotalsStrip totals={draftTotals} />
      </Panel>

      {/* ── Recent list ───────────────────────────────────────────── */}
      <Panel title="Recent invoices" padded={false}>
        {/* Filters row */}
        <div
          className="px-5 py-3 flex items-center gap-3 flex-wrap"
          style={{ borderBottom: '1px solid var(--linen-200)' }}
        >
          <div className="flex-1 min-w-[200px] relative">
            <Search
              size={13}
              className="absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
              style={{ color: 'var(--ink-400)' }}
            />
            <input
              type="text"
              value={search}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder="Search invoice number or patient…"
              className="w-full rounded-full pl-9 pr-3 py-1.5 text-[12.5px] transition-shadow duration-considered"
              style={{
                background: 'white',
                border: '1px solid var(--linen-300)',
                color: 'var(--ink-900)',
                letterSpacing: '-0.005em',
              }}
              onFocus={(e) => {
                e.currentTarget.style.borderColor = 'var(--mon-500)'
                e.currentTarget.style.boxShadow = '0 0 0 3px rgba(46,79,61,0.14)'
              }}
              onBlur={(e) => {
                e.currentTarget.style.borderColor = 'var(--linen-300)'
                e.currentTarget.style.boxShadow = 'none'
              }}
            />
          </div>
        </div>

        {/* Status chips — horizontally scrollable on narrow screens */}
        <div
          className="px-5 py-2.5 flex items-center gap-1.5 hasta-scroll-x"
          style={{ borderBottom: '1px solid var(--linen-200)' }}
        >
          {STATUS_CHIPS.map((c) => {
            const active = statusFilter === c.key
            return (
              <button
                key={c.key}
                onClick={() => onStatusChange(c.key)}
                className="shrink-0 px-3 py-1 rounded-full transition-all duration-considered ease-considered"
                style={{
                  fontSize: '11.5px',
                  fontWeight: active ? 500 : 450,
                  color: active ? 'var(--linen-50)' : 'var(--ink-500)',
                  background: active ? 'var(--ink-900)' : 'transparent',
                  letterSpacing: '-0.005em',
                }}
              >
                {c.label}
              </button>
            )
          })}
        </div>

        {/* List */}
        <div>
          {isLoading && (
            <div className="px-5 py-12 text-center" style={{ color: 'var(--ink-400)', fontSize: '13px' }}>
              Loading invoices…
            </div>
          )}

          {!isLoading && (list?.items || []).length === 0 && (
            <div className="px-5 py-16 text-center">
              <div
                className="w-12 h-12 rounded-full mx-auto flex items-center justify-center mb-3"
                style={{ background: 'var(--linen-200)', color: 'var(--ink-400)' }}
              >
                <FileText size={18} />
              </div>
              <p style={{ fontFamily: 'var(--font-display)', fontSize: '16px', color: 'var(--ink-800)', letterSpacing: '-0.01em' }}>
                No invoices yet
              </p>
              <p className="mt-1" style={{ fontSize: '12.5px', color: 'var(--ink-500)' }}>
                {search
                  ? <>No invoices match “{search}”.</>
                  : <>Create your first invoice on the left to get started.</>}
              </p>
            </div>
          )}

          {(list?.items || []).map((inv: any) => (
            <InvoiceListRow
              key={inv.invoiceId}
              inv={inv}
              onClick={() => onRowClick(inv.invoiceId)}
            />
          ))}
        </div>
      </Panel>
    </div>
  )
}

function InvoiceListRow({ inv, onClick }: { inv: any; onClick: () => void }) {
  return (
    <button
      onClick={onClick}
      className="w-full px-5 py-3.5 flex items-center gap-4 text-left transition-colors duration-decisive"
      style={{ borderBottom: '1px solid var(--linen-200)', background: 'transparent' }}
      onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-50)' }}
      onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent' }}
    >
      <div
        className="w-9 h-9 rounded-full flex items-center justify-center text-[11px] font-semibold shrink-0"
        style={{
          background: avatarGradient(inv.patientId || inv.invoiceId),
          color: 'var(--linen-50)',
          letterSpacing: '0.02em',
        }}
      >
        {initials(inv.patientName || 'HA')}
      </div>

      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <span
            style={{
              fontFamily: 'var(--font-mono)',
              fontSize: '12px',
              color: 'var(--mon-700)',
              letterSpacing: '0.04em',
            }}
          >
            {inv.invoiceNumber}
          </span>
          <StatusPill status={inv.status} />
        </div>
        <div
          className="mt-0.5 truncate"
          style={{ fontSize: '13px', color: 'var(--ink-800)', letterSpacing: '-0.005em' }}
        >
          {inv.patientName}
        </div>
        <div className="mt-0.5" style={{ fontSize: '11px', color: 'var(--ink-400)' }}>
          {formatDate(inv.invoiceDate)}
        </div>
      </div>

      <div className="text-right shrink-0">
        <div
          style={{
            fontFamily: 'var(--font-display)',
            fontSize: '17px',
            color: 'var(--ink-900)',
            letterSpacing: '-0.015em',
            fontWeight: 400,
          }}
        >
          {fmt(inv.grandTotal)}
        </div>
        {inv.amountDue > 0 && inv.status !== 'CANCELLED' && (
          <div
            className="mt-0.5"
            style={{
              fontSize: '10.5px',
              color: 'var(--gold-700)',
              fontFamily: 'var(--font-mono)',
              letterSpacing: '0.02em',
            }}
          >
            {fmt(inv.amountDue)} due
          </div>
        )}
      </div>
    </button>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  DETAIL MODE
// ═══════════════════════════════════════════════════════════════════════════

function DetailMode({
  invoice, workingItems, setLineItems, draftTotals,
  onSave, onFinalize, onCancel, onPdfInfo,
  saving, finalizing, cancelling, pdfPending,
  navigate,
}: any) {
  const isDraft = invoice.status === 'DRAFT'
  const isCancelled = invoice.status === 'CANCELLED'
  const hasOutstanding = invoice.status !== 'DRAFT' && !isCancelled && invoice.amountDue > 0
  const canCancel = !isCancelled && invoice.amountPaid === 0

  return (
    <div className="grid grid-cols-1 xl:grid-cols-[1.3fr_0.7fr] gap-5">
      {/* ── Editor / line items ─────────────────────────────────── */}
      <Panel
        title="Line items"
        subtitle={isDraft
          ? 'Edit freely while this invoice is a draft.'
          : 'Locked — finalized invoices cannot be re-edited.'}
      >
        <LineItemsEditor
          items={workingItems}
          onChange={setLineItems}
          disabled={!isDraft}
        />

        {/* Action bar */}
        <div
          className="mt-5 pt-4 flex items-center gap-2 flex-wrap"
          style={{ borderTop: '1px solid var(--linen-200)' }}
        >
          {isDraft && (
            <>
              <button
                onClick={() => setLineItems([...workingItems, blankLine()])}
                className="inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-[12px] transition-colors duration-considered"
                style={{
                  background: 'white',
                  border: '1px solid var(--linen-300)',
                  color: 'var(--ink-800)',
                  fontWeight: 500,
                }}
                onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-100)' }}
                onMouseLeave={(e) => { e.currentTarget.style.background = 'white' }}
              >
                <Plus size={12} />
                Add line
              </button>
              <button
                onClick={onSave}
                disabled={saving}
                className="inline-flex items-center gap-1.5 rounded-full px-4 py-1.5 text-[12.5px] font-medium transition-colors duration-considered disabled:opacity-50"
                style={{
                  background: 'white',
                  border: '1px solid var(--linen-300)',
                  color: 'var(--ink-800)',
                  letterSpacing: '-0.005em',
                }}
                onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-100)' }}
                onMouseLeave={(e) => { e.currentTarget.style.background = 'white' }}
              >
                {saving ? <><Loader2 size={12} className="animate-spin" /> Saving…</> : 'Save draft'}
              </button>
              <button
                onClick={onFinalize}
                disabled={finalizing}
                className="inline-flex items-center gap-1.5 rounded-full px-4 py-1.5 text-[12.5px] font-medium transition-all duration-considered ease-considered active:scale-[.98] disabled:opacity-50"
                style={{
                  background: 'var(--mon-800)',
                  color: 'var(--linen-50)',
                  boxShadow: '0 1px 2px rgba(11,24,17,0.3)',
                  letterSpacing: '-0.005em',
                }}
              >
                {finalizing
                  ? <><Loader2 size={12} className="animate-spin" /> Finalizing…</>
                  : <><CheckCircle2 size={12} /> Finalize</>}
              </button>
            </>
          )}

          <button
            onClick={onPdfInfo}
            disabled={pdfPending}
            className="ml-auto inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-[12px] transition-colors duration-considered disabled:opacity-50"
            style={{
              background: 'white',
              border: '1px solid var(--linen-300)',
              color: 'var(--ink-700)',
              fontWeight: 500,
            }}
            onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-100)' }}
            onMouseLeave={(e) => { e.currentTarget.style.background = 'white' }}
          >
            {pdfPending ? <Loader2 size={12} className="animate-spin" /> : <Download size={12} />}
            PDF info
          </button>

          {canCancel && (
            <button
              onClick={onCancel}
              disabled={cancelling}
              className="inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-[12px] transition-colors duration-considered disabled:opacity-50"
              style={{
                background: 'white',
                border: '1px solid var(--kumkum-200)',
                color: 'var(--kumkum-700)',
                fontWeight: 500,
                letterSpacing: '-0.005em',
              }}
              onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--kumkum-50)' }}
              onMouseLeave={(e) => { e.currentTarget.style.background = 'white' }}
            >
              <Ban size={12} />
              {cancelling ? 'Cancelling…' : 'Cancel invoice'}
            </button>
          )}
        </div>

        {/* Draft totals echo — only in DRAFT, to show impact of edits before save */}
        {isDraft && <TotalsStrip totals={draftTotals} />}
      </Panel>

      {/* ── Summary + payments ──────────────────────────────────── */}
      <div className="space-y-5">
        <Panel title="Summary">
          <SummaryRow label="Subtotal"    value={fmt(invoice.subtotal)} />
          <SummaryRow label="Discount"    value={`− ${fmt(invoice.totalDiscount)}`} tint="var(--gold-700)" />
          <SummaryRow label="Tax"         value={fmt(invoice.totalGst)} />
          <div
            className="my-3"
            style={{ borderTop: '1px solid var(--linen-300)' }}
          />
          <div className="flex items-baseline justify-between">
            <span
              style={{
                fontSize: '10.5px',
                fontWeight: 600,
                letterSpacing: '0.14em',
                textTransform: 'uppercase',
                color: 'var(--ink-500)',
              }}
            >
              Grand total
            </span>
            <span
              style={{
                fontFamily: 'var(--font-display)',
                fontSize: '26px',
                color: 'var(--ink-900)',
                letterSpacing: '-0.02em',
                lineHeight: 1,
                fontWeight: 400,
              }}
            >
              {fmt(invoice.grandTotal)}
            </span>
          </div>
          <div className="mt-3 space-y-1.5">
            <SummaryRow label="Amount paid" value={fmt(invoice.amountPaid)} tint="var(--mon-700)" />
            {invoice.amountDue > 0 && (
              <SummaryRow label="Balance due" value={fmt(invoice.amountDue)} tint="var(--gold-700)" />
            )}
          </div>

          {invoice.cancelledReason && (
            <div
              className="mt-4 rounded-lg px-3 py-2.5 flex items-start gap-2"
              style={{
                background: 'var(--kumkum-50)',
                border: '1px solid var(--kumkum-100)',
              }}
            >
              <AlertCircle size={13} className="mt-0.5 shrink-0" style={{ color: 'var(--kumkum-600)' }} />
              <div>
                <p
                  style={{
                    fontSize: '10px',
                    fontWeight: 600,
                    letterSpacing: '0.14em',
                    textTransform: 'uppercase',
                    color: 'var(--kumkum-700)',
                  }}
                >
                  Cancelled
                </p>
                <p
                  className="mt-1"
                  style={{ fontSize: '12px', color: 'var(--kumkum-800)', lineHeight: 1.5 }}
                >
                  {invoice.cancelledReason}
                </p>
              </div>
            </div>
          )}
        </Panel>

        {hasOutstanding && (
          <div
            className="rounded-2xl p-5"
            style={{
              background: 'var(--gold-100)',
              border: '1px solid var(--gold-300)',
            }}
          >
            <p
              style={{
                fontFamily: 'var(--font-display)',
                fontSize: '16px',
                color: 'var(--gold-800)',
                letterSpacing: '-0.01em',
              }}
            >
              Take payment from the cashier desk
            </p>
            <p
              className="mt-1"
              style={{ fontSize: '12px', color: 'var(--gold-800)', lineHeight: 1.55 }}
            >
              Split tender, receipts, partial collections, and payment
              history all live in the Payments Control Desk.
            </p>
            <button
              onClick={() => navigate(`/payments?invoiceId=${invoice.invoiceId}`)}
              className="mt-3 w-full inline-flex items-center justify-center gap-1.5 rounded-full py-2 text-[13px] font-medium transition-all duration-considered ease-considered active:scale-[.99]"
              style={{
                background: 'var(--mon-800)',
                color: 'var(--linen-50)',
                boxShadow: '0 1px 2px rgba(11,24,17,0.3)',
                letterSpacing: '-0.005em',
              }}
            >
              Go to Payments
            </button>
          </div>
        )}

        <Panel title="Payment history">
          {invoice.payments.length === 0 ? (
            <p style={{ fontSize: '12.5px', color: 'var(--ink-400)', fontStyle: 'italic' }}>
              No payments captured yet.
            </p>
          ) : (
            <div className="space-y-2">
              {invoice.payments.map((p: any) => (
                <div
                  key={p.paymentId}
                  className="rounded-lg px-3 py-2.5 flex items-center justify-between gap-3"
                  style={{
                    background: 'var(--linen-50)',
                    border: '1px solid var(--linen-200)',
                  }}
                >
                  <div className="min-w-0">
                    <div
                      className="truncate"
                      style={{
                        fontSize: '12.5px',
                        fontWeight: 500,
                        color: 'var(--ink-900)',
                        letterSpacing: '-0.005em',
                      }}
                    >
                      {p.receiptNumber || p.paymentMethod.replace(/_/g, ' ')}
                    </div>
                    <div
                      className="mt-0.5 truncate"
                      style={{ fontSize: '11px', color: 'var(--ink-400)' }}
                    >
                      <span style={{ fontFamily: 'var(--font-mono)' }}>
                        {formatDate(p.paymentDate)}
                      </span>
                      {p.referenceNumber && (
                        <>
                          <span className="mx-1.5" style={{ color: 'var(--ink-300)' }}>·</span>
                          Ref{' '}
                          <span style={{ fontFamily: 'var(--font-mono)' }}>
                            {p.referenceNumber}
                          </span>
                        </>
                      )}
                    </div>
                  </div>
                  <span
                    style={{
                      fontFamily: 'var(--font-mono)',
                      fontSize: '13px',
                      color: 'var(--ink-900)',
                      fontWeight: 500,
                      letterSpacing: '0.02em',
                    }}
                  >
                    {fmt(p.amount)}
                  </span>
                </div>
              ))}
            </div>
          )}
        </Panel>
      </div>
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Shared components
// ═══════════════════════════════════════════════════════════════════════════

function Panel({
  title, subtitle, children, padded = true,
}: {
  title?: string
  subtitle?: string
  children: React.ReactNode
  padded?: boolean
}) {
  return (
    <section
      className="rounded-2xl overflow-hidden"
      style={{
        background: 'white',
        border: '1px solid var(--linen-300)',
        boxShadow: 'var(--shadow-sm)',
      }}
    >
      {(title || subtitle) && (
        <div
          className="px-5 pt-5 pb-3"
          style={{ borderBottom: '1px solid var(--linen-200)' }}
        >
          {title && (
            <h3
              style={{
                fontFamily: 'var(--font-display)',
                fontSize: '17px',
                fontWeight: 400,
                color: 'var(--ink-900)',
                letterSpacing: '-0.01em',
              }}
            >
              {title}
            </h3>
          )}
          {subtitle && (
            <p className="mt-1" style={{ fontSize: '11.5px', color: 'var(--ink-400)' }}>
              {subtitle}
            </p>
          )}
        </div>
      )}
      <div className={padded ? 'p-5' : ''}>{children}</div>
    </section>
  )
}

function PatientSelect({
  value, onChange, patients,
}: {
  value: string
  onChange: (v: string) => void
  patients: any[]
}) {
  return (
    <div>
      <FieldLabel>Patient</FieldLabel>
      <div className="relative">
        <select
          value={value}
          onChange={(e) => onChange(e.target.value)}
          className="appearance-none w-full rounded-lg pl-3 pr-9 py-2 text-[13px] transition-shadow duration-considered cursor-pointer"
          style={{
            background: 'white',
            border: '1px solid var(--linen-300)',
            color: value ? 'var(--ink-900)' : 'var(--ink-400)',
            letterSpacing: '-0.005em',
          }}
          onFocus={(e) => {
            e.currentTarget.style.borderColor = 'var(--mon-500)'
            e.currentTarget.style.boxShadow = '0 0 0 3px rgba(46,79,61,0.14)'
          }}
          onBlur={(e) => {
            e.currentTarget.style.borderColor = 'var(--linen-300)'
            e.currentTarget.style.boxShadow = 'none'
          }}
        >
          <option value="">Select patient…</option>
          {patients.map((p) => (
            <option key={p.id} value={p.id}>
              {p.full_name} — {p.phone}
            </option>
          ))}
        </select>
        <ChevronDown
          size={13}
          className="absolute right-3 top-1/2 -translate-y-1/2 pointer-events-none"
          style={{ color: 'var(--ink-400)' }}
        />
      </div>
    </div>
  )
}

function DateField({
  label, value, onChange,
}: {
  label: string
  value: string
  onChange: (v: string) => void
}) {
  return (
    <div>
      <FieldLabel>{label}</FieldLabel>
      <div className="relative">
        <Calendar
          size={13}
          className="absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
          style={{ color: 'var(--ink-400)' }}
        />
        <input
          type="date"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          className="w-full rounded-lg pl-9 pr-3 py-2 text-[13px] transition-shadow duration-considered"
          style={{
            background: 'white',
            border: '1px solid var(--linen-300)',
            color: 'var(--ink-900)',
            fontFamily: 'var(--font-mono)',
            letterSpacing: '0.02em',
          }}
          onFocus={(e) => {
            e.currentTarget.style.borderColor = 'var(--mon-500)'
            e.currentTarget.style.boxShadow = '0 0 0 3px rgba(46,79,61,0.14)'
          }}
          onBlur={(e) => {
            e.currentTarget.style.borderColor = 'var(--linen-300)'
            e.currentTarget.style.boxShadow = 'none'
          }}
        />
      </div>
    </div>
  )
}

function FieldLabel({ children }: { children: React.ReactNode }) {
  return (
    <label
      className="block mb-1.5"
      style={{
        fontSize: '10.5px',
        fontWeight: 600,
        letterSpacing: '0.12em',
        color: 'var(--ink-500)',
        textTransform: 'uppercase',
      }}
    >
      {children}
    </label>
  )
}

// ── Line items editor ───────────────────────────────────────────────────────

// Both forms must be present as literal strings so Tailwind JIT generates the CSS.
// Do NOT build the md: variant with .replace() — JIT only sees literals in source.
const LINE_COLS    = 'grid-cols-[minmax(180px,1.2fr)_140px_66px_92px_64px_64px_88px_32px]'
const LINE_COLS_MD = 'md:grid-cols-[minmax(180px,1.2fr)_140px_66px_92px_64px_64px_88px_32px]'

function LineItemsEditor({
  items, onChange, disabled = false,
}: {
  items: InvoiceLineItemRequest[]
  onChange: (next: InvoiceLineItemRequest[]) => void
  disabled?: boolean
}) {
  return (
    <div
      className="rounded-lg overflow-hidden"
      style={{ border: '1px solid var(--linen-300)' }}
    >
      {/* Column header */}
      <div
        className={cn('hidden md:grid gap-2 px-3 py-2', LINE_COLS)}
        style={{
          background: 'var(--linen-50)',
          borderBottom: '1px solid var(--linen-200)',
        }}
      >
        {['Description', 'Type', 'Qty', 'Unit', 'Disc %', 'GST %', 'Total', ''].map((c, i) => (
          <div
            key={i}
            style={{
              fontSize: '9.5px',
              fontWeight: 600,
              letterSpacing: '0.14em',
              textTransform: 'uppercase',
              color: 'var(--ink-400)',
              fontFamily: 'var(--font-mono)',
            }}
          >
            {c}
          </div>
        ))}
      </div>

      {/* Rows */}
      <div>
        {items.map((item, idx) => {
          const lineTotal = ((item.quantity || 0) * (item.unitPrice || 0))
            * (1 - ((item.discountPct || 0) / 100))
            * (1 + ((item.gstPct || 0) / 100))

          const update = (patch: Partial<InvoiceLineItemRequest>) => {
            const next = [...items]
            next[idx] = { ...next[idx], ...patch }
            onChange(next)
          }

          return (
            <div
              key={idx}
              className={cn(
                'grid gap-2 px-3 py-2.5 items-center',
                'grid-cols-1', LINE_COLS_MD,
              )}
              style={{
                borderBottom: idx < items.length - 1 ? '1px solid var(--linen-200)' : 'none',
                background: disabled ? 'var(--linen-50)' : 'white',
              }}
            >
              <InlineInput
                value={item.description}
                disabled={disabled}
                placeholder="e.g. HydraFacial · Signature"
                onChange={(v) => update({ description: v })}
              />
              <InlineSelect
                value={item.itemType || 'SERVICE'}
                disabled={disabled}
                onChange={(v) => update({ itemType: v as any })}
              >
                {Object.entries(ITEM_TYPE_LABEL).map(([k, v]) => (
                  <option key={k} value={k}>{v}</option>
                ))}
              </InlineSelect>
              <InlineInput
                value={String(item.quantity)}
                type="number"
                align="center"
                disabled={disabled}
                onChange={(v) => update({ quantity: Number(v) })}
              />
              <InlineInput
                value={String(item.unitPrice || '')}
                type="number"
                disabled={disabled}
                placeholder="0.00"
                mono
                prefix="₹"
                onChange={(v) => update({ unitPrice: Number(v) })}
              />
              <InlineInput
                value={String(item.discountPct || 0)}
                type="number"
                align="center"
                disabled={disabled}
                onChange={(v) => update({ discountPct: Number(v) })}
              />
              <InlineInput
                value={String(item.gstPct || 0)}
                type="number"
                align="center"
                disabled={disabled}
                onChange={(v) => update({ gstPct: Number(v) })}
              />
              <div
                className="text-right"
                style={{
                  fontFamily: 'var(--font-mono)',
                  fontSize: '12.5px',
                  color: 'var(--ink-900)',
                  fontWeight: 500,
                  letterSpacing: '0.02em',
                }}
              >
                {fmt(lineTotal)}
              </div>
              {!disabled ? (
                <button
                  onClick={() => onChange(items.filter((_, i) => i !== idx))}
                  className="w-7 h-7 rounded-full flex items-center justify-center transition-colors duration-decisive"
                  style={{ color: 'var(--ink-400)' }}
                  onMouseEnter={(e) => {
                    e.currentTarget.style.background = 'var(--kumkum-50)'
                    e.currentTarget.style.color = 'var(--kumkum-600)'
                  }}
                  onMouseLeave={(e) => {
                    e.currentTarget.style.background = 'transparent'
                    e.currentTarget.style.color = 'var(--ink-400)'
                  }}
                  aria-label="Remove line"
                >
                  <Trash2 size={12} />
                </button>
              ) : (
                <span />
              )}
            </div>
          )
        })}

        {items.length === 0 && (
          <div
            className="px-3 py-6 text-center"
            style={{ color: 'var(--ink-400)', fontSize: '12.5px' }}
          >
            No line items.
          </div>
        )}
      </div>
    </div>
  )
}

function InlineInput({
  value, onChange, disabled, placeholder, type = 'text', align = 'left', mono, prefix,
}: {
  value: string
  onChange: (v: string) => void
  disabled?: boolean
  placeholder?: string
  type?: 'text' | 'number'
  align?: 'left' | 'center'
  mono?: boolean
  prefix?: string
}) {
  return (
    <div className="relative">
      {prefix && (
        <span
          className="absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none"
          style={{ fontSize: '12px', color: 'var(--ink-400)' }}
        >
          {prefix}
        </span>
      )}
      <input
        type={type}
        value={value}
        placeholder={placeholder}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
        className="w-full rounded-md px-2.5 py-1.5 text-[12.5px] transition-shadow duration-considered disabled:cursor-not-allowed"
        style={{
          background: disabled ? 'transparent' : 'white',
          border: '1px solid var(--linen-300)',
          color: 'var(--ink-900)',
          textAlign: align,
          fontFamily: mono ? 'var(--font-mono)' : 'var(--font-sans)',
          letterSpacing: mono ? '0.02em' : '-0.005em',
          paddingLeft: prefix ? 22 : undefined,
        }}
        onFocus={(e) => {
          e.currentTarget.style.borderColor = 'var(--mon-500)'
          e.currentTarget.style.boxShadow = '0 0 0 3px rgba(46,79,61,0.14)'
        }}
        onBlur={(e) => {
          e.currentTarget.style.borderColor = 'var(--linen-300)'
          e.currentTarget.style.boxShadow = 'none'
        }}
      />
    </div>
  )
}

function InlineSelect({
  value, onChange, disabled, children,
}: {
  value: string
  onChange: (v: string) => void
  disabled?: boolean
  children: React.ReactNode
}) {
  return (
    <div className="relative">
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        disabled={disabled}
        className="appearance-none w-full rounded-md pl-2.5 pr-7 py-1.5 text-[12px] transition-shadow duration-considered disabled:cursor-not-allowed"
        style={{
          background: disabled ? 'transparent' : 'white',
          border: '1px solid var(--linen-300)',
          color: 'var(--ink-800)',
          letterSpacing: '-0.005em',
        }}
        onFocus={(e) => {
          e.currentTarget.style.borderColor = 'var(--mon-500)'
          e.currentTarget.style.boxShadow = '0 0 0 3px rgba(46,79,61,0.14)'
        }}
        onBlur={(e) => {
          e.currentTarget.style.borderColor = 'var(--linen-300)'
          e.currentTarget.style.boxShadow = 'none'
        }}
      >
        {children}
      </select>
      <ChevronDown
        size={11}
        className="absolute right-2 top-1/2 -translate-y-1/2 pointer-events-none"
        style={{ color: 'var(--ink-400)' }}
      />
    </div>
  )
}

// ── Totals strip (4-up) ─────────────────────────────────────────────────────

function TotalsStrip({ totals }: { totals: { subtotal: number; discount: number; tax: number; total: number } }) {
  return (
    <div
      className="mt-5 rounded-xl grid grid-cols-2 md:grid-cols-4 overflow-hidden"
      style={{ background: 'var(--linen-50)', border: '1px solid var(--linen-300)' }}
    >
      {[
        { label: 'Subtotal', value: fmt(totals.subtotal) },
        { label: 'Discount', value: fmt(totals.discount), tint: 'var(--gold-700)' },
        { label: 'Tax',      value: fmt(totals.tax) },
        { label: 'Total',    value: fmt(totals.total), strong: true },
      ].map((s, i, arr) => (
        <div
          key={s.label}
          className="px-4 py-3"
          style={{
            borderRight: i < arr.length - 1 ? '1px solid var(--linen-300)' : 'none',
          }}
        >
          <div
            style={{
              fontSize: '10px',
              fontWeight: 600,
              letterSpacing: '0.14em',
              textTransform: 'uppercase',
              color: 'var(--ink-400)',
            }}
          >
            {s.label}
          </div>
          <div
            className="mt-1"
            style={{
              fontFamily: s.strong ? 'var(--font-display)' : 'var(--font-mono)',
              fontSize: s.strong ? '20px' : '14px',
              fontWeight: s.strong ? 400 : 500,
              color: s.tint ?? 'var(--ink-900)',
              letterSpacing: s.strong ? '-0.015em' : '0.02em',
              lineHeight: 1.1,
            }}
          >
            {s.value}
          </div>
        </div>
      ))}
    </div>
  )
}

function SummaryRow({
  label, value, tint,
}: {
  label: string
  value: string
  tint?: string
}) {
  return (
    <div className="flex items-center justify-between" style={{ fontSize: '13px' }}>
      <span style={{ color: tint ?? 'var(--ink-600)' }}>{label}</span>
      <span
        style={{
          fontFamily: 'var(--font-mono)',
          color: tint ?? 'var(--ink-900)',
          fontWeight: 500,
          letterSpacing: '0.02em',
        }}
      >
        {value}
      </span>
    </div>
  )
}
