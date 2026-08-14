/**
 * HASTA — Payments Control Desk · Editorial Wellness
 *
 * The dedicated cashier surface. Different from POS (which rings up
 * fresh invoices) — this is for recording tendered payments against
 * existing unpaid invoices.
 *
 * Layout:
 *   ┌────────────────────────────────────────────────────┐
 *   │ Header · Pending | Paid toggle                     │
 *   ├────────────────────────────────────────────────────┤
 *   │ KPI strip (4 cards — today's snapshot)             │
 *   ├──────────────────────────┬─────────────────────────┤
 *   │ Invoice queue            │ Payment desk           │
 *   │ (left)                   │ (right)                │
 *   │ ─ warm table of invoices │ ─ selected invoice    │
 *   │ ─ balance due            │ ─ split-tender capture│
 *   │                          │ ─ payment history     │
 *   └──────────────────────────┴─────────────────────────┘
 *
 * Hooks preserved verbatim:
 *   useInvoices({ page, page_size, status })
 *   useInvoice(id)
 *   useInvoicePayments(id)
 *   useRecordPayment(id)
 *   usePaymentReconciliationSummary(today)
 */
import { useMemo, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import {
  Banknote, CreditCard, Smartphone, Building2, Plus, X,
  Loader2, Receipt, FileText, ArrowRight, CalendarCheck, Coins,
} from 'lucide-react'
import {
  useInvoice, useInvoicePayments, useInvoices,
  usePaymentReconciliationSummary, useRecordPayment,
  type PaymentMethod, type PaymentSplitRequest,
} from '@/api/invoices'
import { toast } from '@/hooks/use-toast'
import { cn } from '@/lib/utils'

// ── Config ───────────────────────────────────────────────────────────────────

const NON_CASH_METHODS: PaymentMethod[] = ['CARD', 'UPI', 'BANK_TRANSFER']

const TENDER_OPTIONS: { value: PaymentMethod; label: string; icon: React.ReactNode }[] = [
  { value: 'CASH',          label: 'Cash',          icon: <Banknote size={12} /> },
  { value: 'CARD',          label: 'Card',          icon: <CreditCard size={12} /> },
  { value: 'UPI',           label: 'UPI',           icon: <Smartphone size={12} /> },
  { value: 'BANK_TRANSFER', label: 'Bank transfer', icon: <Building2 size={12} /> },
]

function tenderMeta(method: string): { label: string; icon: React.ReactNode } {
  const hit = TENDER_OPTIONS.find(t => t.value === method)
  if (hit) return { label: hit.label, icon: hit.icon }
  return { label: method.replace(/_/g, ' '), icon: <Coins size={12} /> }
}

function invoiceStatusTint(status: string): { bg: string; text: string; border: string; dot: string } {
  switch (status) {
    case 'DRAFT':
      return { bg: 'var(--linen-200)', text: 'var(--ink-700)',    border: 'var(--linen-400)', dot: 'var(--ink-400)' }
    case 'POSTED':
    case 'FINALIZED':
      return { bg: 'var(--gold-100)',  text: 'var(--gold-800)',   border: 'var(--gold-300)',  dot: 'var(--gold-500)' }
    case 'PARTIALLY_PAID':
      return { bg: 'var(--gold-100)',  text: 'var(--gold-800)',   border: 'var(--gold-300)',  dot: 'var(--gold-500)' }
    case 'PAID':
      return { bg: 'var(--mon-100)',   text: 'var(--mon-800)',    border: 'var(--mon-200)',   dot: 'var(--mon-600)' }
    case 'CANCELLED':
      return { bg: 'var(--kumkum-50)', text: 'var(--kumkum-700)', border: 'var(--kumkum-100)', dot: 'var(--kumkum-500)' }
    default:
      return { bg: 'var(--linen-200)', text: 'var(--ink-700)',    border: 'var(--linen-400)', dot: 'var(--ink-400)' }
  }
}

function fmtRupees(n?: number): string {
  return `₹${Number(n || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}

// ═══════════════════════════════════════════════════════════════════════════
//  Page
// ═══════════════════════════════════════════════════════════════════════════

export default function PaymentsPage() {
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const selectedInvoiceId = searchParams.get('invoiceId') || undefined

  const [statusFilter, setStatusFilter] = useState<'OPEN' | 'PAID'>('OPEN')
  const [notes, setNotes] = useState('')
  const [splits, setSplits] = useState<PaymentSplitRequest[]>([
    { paymentMethod: 'CASH', amount: 0, referenceNumber: '' },
  ])

  const statusParam  = statusFilter === 'OPEN' ? undefined : 'PAID'
  const { data: invoices, isLoading } = useInvoices({ page: 1, page_size: 50, status: statusParam })
  const selectedInvoice = useInvoice(selectedInvoiceId).data
  const paymentsQuery = useInvoicePayments(selectedInvoiceId)
  const recordPayment = useRecordPayment(selectedInvoiceId)
  const today         = new Date().toISOString().slice(0, 10)
  const daySummary    = usePaymentReconciliationSummary(today)

  const visibleInvoices = useMemo(() => {
    const all = invoices?.items || []
    if (statusFilter === 'PAID') return all.filter(inv => inv.status === 'PAID')
    return all.filter(inv => inv.status !== 'DRAFT' && inv.status !== 'CANCELLED' && inv.amountDue > 0)
  }, [invoices, statusFilter])

  const splitTotal      = useMemo(() => splits.reduce((s, sp) => s + (Number(sp.amount) || 0), 0), [splits])
  const isSplitPayment  = splits.filter(sp => (Number(sp.amount) || 0) > 0).length > 1

  const selectInvoice = (invoiceId: string) => {
    const next = new URLSearchParams(searchParams)
    next.set('invoiceId', invoiceId)
    setSearchParams(next)
    setSplits([{ paymentMethod: 'CASH', amount: 0, referenceNumber: '' }])
    setNotes('')
  }

  const setSplit = (idx: number, patch: Partial<PaymentSplitRequest>) => {
    setSplits(prev => prev.map((s, i) => i === idx ? { ...s, ...patch } : s))
  }

  const addSplit    = () => setSplits(prev => [...prev, { paymentMethod: 'UPI', amount: 0, referenceNumber: '' }])
  const removeSplit = (idx: number) => setSplits(prev => prev.length === 1 ? prev : prev.filter((_, i) => i !== idx))

  const onCollect = async () => {
    if (!selectedInvoiceId || !selectedInvoice) return
    const normalized = splits
      .map(s => ({ ...s, amount: Number(s.amount) || 0, referenceNumber: s.referenceNumber?.trim() || undefined }))
      .filter(s => s.amount > 0)

    if (!normalized.length) {
      toast({ title: 'Add at least one valid tender line', variant: 'destructive' as any })
      return
    }
    const total = normalized.reduce((s, sp) => s + sp.amount, 0)
    if (total > selectedInvoice.amountDue) {
      toast({ title: 'Split total exceeds balance due', variant: 'destructive' as any })
      return
    }
    const missingRef = normalized.find(sp => NON_CASH_METHODS.includes(sp.paymentMethod) && !sp.referenceNumber)
    if (missingRef) {
      toast({ title: `${missingRef.paymentMethod} requires a reference number`, variant: 'destructive' as any })
      return
    }

    await recordPayment.mutateAsync({
      paymentDate: new Date().toISOString().slice(0, 10),
      notes: notes || undefined,
      splits: normalized,
    })
    setSplits([{ paymentMethod: 'CASH', amount: 0, referenceNumber: '' }])
    setNotes('')
    toast({ title: 'Payment recorded successfully' })
    paymentsQuery.refetch()
  }

  return (
    <div className="page-fade min-h-full" style={{ background: 'var(--linen-50)' }}>
      <div className="max-w-[1500px] mx-auto px-6 lg:px-8 py-6 lg:py-8 space-y-6">
        {/* ── Header ──────────────────────────────────────────────────────── */}
        <header className="flex items-start justify-between gap-4 flex-wrap">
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
              Payments control desk
            </h1>
            <p
              className="mt-1.5"
              style={{ fontSize: '13.5px', color: 'var(--ink-500)', letterSpacing: '-0.005em' }}
            >
              Dedicated cashier flow — pending dues, split-tender collection, receipt tracking, and payment history.
            </p>
          </div>

          {/* Status toggle */}
          <div
            className="inline-flex items-center rounded-full p-1"
            style={{
              background: 'white',
              border: '1px solid var(--linen-300)',
              boxShadow: 'var(--shadow-xs)',
            }}
          >
            {(['OPEN', 'PAID'] as const).map(key => {
              const active = statusFilter === key
              return (
                <button
                  key={key}
                  onClick={() => setStatusFilter(key)}
                  className="px-4 py-1.5 rounded-full transition-all duration-considered ease-considered"
                  style={{
                    fontSize: '12.5px',
                    fontWeight: active ? 500 : 450,
                    color:      active ? 'var(--linen-50)' : 'var(--ink-500)',
                    background: active ? 'var(--ink-900)' : 'transparent',
                    letterSpacing: '-0.005em',
                  }}
                >
                  {key === 'OPEN' ? 'Pending collections' : 'Paid invoices'}
                </button>
              )
            })}
          </div>
        </header>

        {/* ── KPI strip ───────────────────────────────────────────────────── */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <Kpi
            label="Today's collections"
            value={fmtRupees(daySummary.data?.grandTotal)}
            icon={<Coins size={14} />}
            tone="mon"
            mono
          />
          <Kpi
            label="Today's payments"
            value={String(daySummary.data?.paymentCount || 0)}
            icon={<Receipt size={14} />}
            tone="gold"
          />
          <Kpi
            label="Receipts issued"
            value={String(daySummary.data?.receiptCount || daySummary.data?.paymentCount || 0)}
            icon={<FileText size={14} />}
            tone="linen"
          />
          <DayEndCard
            closed={Boolean(daySummary.data?.reconciled)}
            onOpenReconciliation={() => navigate('/reconciliation')}
          />
        </div>

        {/* ── Main grid ───────────────────────────────────────────────────── */}
        <div className="grid grid-cols-1 xl:grid-cols-[1.05fr_0.95fr] gap-5">
          {/* Invoice queue */}
          <section
            className="rounded-2xl overflow-hidden"
            style={{
              background: 'white',
              border: '1px solid var(--linen-300)',
              boxShadow: 'var(--shadow-sm)',
            }}
          >
            <div
              className="px-5 py-3.5 flex items-center justify-between gap-3"
              style={{ borderBottom: '1px solid var(--linen-200)' }}
            >
              <div>
                <h2
                  style={{
                    fontFamily: 'var(--font-display)',
                    fontSize: '17px',
                    fontWeight: 400,
                    color: 'var(--ink-900)',
                    letterSpacing: '-0.015em',
                  }}
                >
                  {statusFilter === 'OPEN' ? 'Invoices awaiting collection' : 'Fully paid invoices'}
                </h2>
                <p className="mt-0.5" style={{ fontSize: '11.5px', color: 'var(--ink-400)' }}>
                  {statusFilter === 'OPEN'
                    ? 'Click an invoice to open the payment desk.'
                    : 'Historical paid invoices, read-only.'}
                </p>
              </div>
              {visibleInvoices.length > 0 && (
                <span
                  className="inline-flex items-center rounded-full px-2.5 py-1"
                  style={{
                    background: 'var(--linen-100)',
                    color: 'var(--ink-700)',
                    fontFamily: 'var(--font-mono)',
                    fontSize: '11px',
                    letterSpacing: '0.02em',
                  }}
                >
                  {visibleInvoices.length}
                </span>
              )}
            </div>

            {/* Table header */}
            <div
              className="hidden md:grid gap-3 px-4 py-2.5"
              style={{
                gridTemplateColumns: '150px minmax(140px, 1.4fr) 140px 130px 120px',
                background: 'var(--linen-50)',
                borderBottom: '1px solid var(--linen-200)',
              }}
            >
              {['Invoice', 'Patient', 'Status', 'Grand total', 'Due'].map((h, i) => (
                <div
                  key={i}
                  className={i >= 3 ? 'text-right' : ''}
                  style={{
                    fontSize: '9.5px',
                    fontWeight: 600,
                    letterSpacing: '0.14em',
                    textTransform: 'uppercase',
                    color: 'var(--ink-400)',
                    fontFamily: 'var(--font-mono)',
                  }}
                >
                  {h}
                </div>
              ))}
            </div>

            {/* Rows */}
            {isLoading ? (
              <div
                className="flex items-center justify-center gap-2 py-12"
                style={{ color: 'var(--ink-400)', fontSize: '13px' }}
              >
                <Loader2 size={14} className="animate-spin" />
                Loading…
              </div>
            ) : visibleInvoices.length === 0 ? (
              <div
                className="py-12 text-center"
                style={{ color: 'var(--ink-400)', fontSize: '13px', fontStyle: 'italic' }}
              >
                {statusFilter === 'OPEN'
                  ? 'All clear — no pending collections.'
                  : 'No fully paid invoices yet.'}
              </div>
            ) : (
              <div>
                {visibleInvoices.map(inv => {
                  const tint = invoiceStatusTint(inv.status)
                  const selected = inv.invoiceId === selectedInvoiceId
                  return (
                    <div
                      key={inv.invoiceId}
                      onClick={() => selectInvoice(inv.invoiceId)}
                      className="hidden md:grid gap-3 px-4 py-3 items-center cursor-pointer transition-colors duration-decisive"
                      style={{
                        gridTemplateColumns: '150px minmax(140px, 1.4fr) 140px 130px 120px',
                        borderBottom: '1px solid var(--linen-200)',
                        background: selected ? 'var(--mon-50)' : 'white',
                        borderLeft: selected ? '3px solid var(--mon-600)' : '3px solid transparent',
                      }}
                      onMouseEnter={(e) => {
                        if (!selected) e.currentTarget.style.background = 'var(--linen-50)'
                      }}
                      onMouseLeave={(e) => {
                        e.currentTarget.style.background = selected ? 'var(--mon-50)' : 'white'
                      }}
                    >
                      <span
                        style={{
                          fontFamily: 'var(--font-mono)',
                          fontSize: '11.5px',
                          fontWeight: 500,
                          color: 'var(--ink-700)',
                          letterSpacing: '0.02em',
                        }}
                      >
                        {inv.invoiceNumber}
                      </span>
                      <span
                        className="truncate"
                        style={{
                          fontSize: '13px',
                          fontWeight: 500,
                          color: 'var(--ink-900)',
                          letterSpacing: '-0.005em',
                        }}
                      >
                        {inv.patientName}
                      </span>
                      <Pill label={inv.status.replace(/_/g, ' ')} {...tint} />
                      <span
                        className="text-right"
                        style={{
                          fontFamily: 'var(--font-mono)',
                          fontSize: '12.5px',
                          color: 'var(--ink-700)',
                          letterSpacing: '0.02em',
                        }}
                      >
                        {fmtRupees(inv.grandTotal)}
                      </span>
                      <span
                        className="text-right"
                        style={{
                          fontFamily: 'var(--font-mono)',
                          fontSize: '13px',
                          fontWeight: 600,
                          color: inv.amountDue > 0 ? 'var(--kumkum-700)' : 'var(--mon-700)',
                          letterSpacing: '0.02em',
                        }}
                      >
                        {fmtRupees(inv.amountDue)}
                      </span>
                    </div>
                  )
                })}
              </div>
            )}
          </section>

          {/* Payment desk */}
          <section
            className="rounded-2xl overflow-hidden self-start"
            style={{
              background: 'white',
              border: '1px solid var(--linen-300)',
              boxShadow: 'var(--shadow-sm)',
            }}
          >
            <div
              className="px-5 py-3.5"
              style={{ borderBottom: '1px solid var(--linen-200)' }}
            >
              <h2
                style={{
                  fontFamily: 'var(--font-display)',
                  fontSize: '17px',
                  fontWeight: 400,
                  color: 'var(--ink-900)',
                  letterSpacing: '-0.015em',
                }}
              >
                {selectedInvoice
                  ? <>Payment desk <span style={{ color: 'var(--ink-400)', fontWeight: 400 }}>·</span> <span style={{ fontFamily: 'var(--font-mono)', fontSize: '14px', color: 'var(--mon-700)', fontWeight: 500, letterSpacing: '0.02em' }}>{selectedInvoice.invoiceNumber}</span></>
                  : 'Payment desk'}
              </h2>
              {!selectedInvoice && (
                <p className="mt-0.5" style={{ fontSize: '11.5px', color: 'var(--ink-400)' }}>
                  Select an invoice on the left to collect payment or review history.
                </p>
              )}
            </div>

            <div className="p-5 space-y-4">
              {!selectedInvoice ? (
                <EmptyPaymentDesk />
              ) : (
                <>
                  <InvoiceSummary invoice={selectedInvoice} />

                  {selectedInvoice.amountDue > 0 && selectedInvoice.status !== 'DRAFT' && selectedInvoice.status !== 'CANCELLED' && (
                    <CollectPaymentPanel
                      splits={splits}
                      splitTotal={splitTotal}
                      isSplitPayment={isSplitPayment}
                      notes={notes}
                      setNotes={setNotes}
                      setSplit={setSplit}
                      addSplit={addSplit}
                      removeSplit={removeSplit}
                      onCollect={onCollect}
                      pending={recordPayment.isPending}
                      amountDue={selectedInvoice.amountDue}
                    />
                  )}

                  <button
                    onClick={() => navigate(`/invoices?invoiceId=${selectedInvoice.invoiceId}`)}
                    className="w-full inline-flex items-center justify-center gap-2 rounded-full px-4 py-2 text-[12.5px] transition-colors duration-decisive"
                    style={{
                      background: 'white',
                      border: '1px solid var(--linen-300)',
                      color: 'var(--ink-700)',
                      fontWeight: 500,
                      letterSpacing: '-0.005em',
                    }}
                    onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-100)' }}
                    onMouseLeave={(e) => { e.currentTarget.style.background = 'white' }}
                  >
                    <FileText size={12} />
                    Open invoice detail
                    <ArrowRight size={11} />
                  </button>

                  <PaymentHistory payments={paymentsQuery.data || []} />
                </>
              )}
            </div>
          </section>
        </div>
      </div>
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  KPI
// ═══════════════════════════════════════════════════════════════════════════

function Kpi({
  label, value, icon, tone, mono,
}: {
  label: string
  value: string
  icon: React.ReactNode
  tone: 'mon' | 'gold' | 'kumkum' | 'linen'
  mono?: boolean
}) {
  const palette = {
    mon:    { iconBg: 'var(--mon-100)',    iconFg: 'var(--mon-700)' },
    gold:   { iconBg: 'var(--gold-100)',   iconFg: 'var(--gold-700)' },
    kumkum: { iconBg: 'var(--kumkum-50)',  iconFg: 'var(--kumkum-700)' },
    linen:  { iconBg: 'var(--linen-200)',  iconFg: 'var(--ink-600)' },
  }[tone]

  return (
    <section
      className="rounded-2xl p-4 flex items-center gap-3.5"
      style={{
        background: 'white',
        border: '1px solid var(--linen-300)',
        boxShadow: 'var(--shadow-sm)',
      }}
    >
      <span
        className="shrink-0 w-10 h-10 rounded-full flex items-center justify-center"
        style={{ background: palette.iconBg, color: palette.iconFg }}
      >
        {icon}
      </span>
      <div className="min-w-0">
        <p
          style={{
            fontSize: '10px',
            fontWeight: 600,
            letterSpacing: '0.14em',
            textTransform: 'uppercase',
            color: 'var(--ink-400)',
          }}
        >
          {label}
        </p>
        <p
          className="mt-0.5 truncate"
          style={{
            fontFamily: mono ? 'var(--font-mono)' : 'var(--font-display)',
            fontSize: mono ? '18px' : '24px',
            fontWeight: mono ? 600 : 400,
            color: 'var(--ink-900)',
            letterSpacing: mono ? '0.02em' : '-0.02em',
            lineHeight: 1,
          }}
        >
          {value}
        </p>
      </div>
    </section>
  )
}

function DayEndCard({
  closed, onOpenReconciliation,
}: {
  closed: boolean
  onOpenReconciliation: () => void
}) {
  return (
    <section
      className="rounded-2xl p-4 flex items-center gap-3.5"
      style={{
        background: closed ? 'var(--mon-50)' : 'white',
        border: `1px solid ${closed ? 'var(--mon-200)' : 'var(--linen-300)'}`,
        boxShadow: 'var(--shadow-sm)',
      }}
    >
      <span
        className="shrink-0 w-10 h-10 rounded-full flex items-center justify-center"
        style={{
          background: closed ? 'var(--mon-200)' : 'var(--gold-100)',
          color:      closed ? 'var(--mon-700)' : 'var(--gold-700)',
        }}
      >
        <CalendarCheck size={14} />
      </span>
      <div className="min-w-0 flex-1">
        <p
          style={{
            fontSize: '10px',
            fontWeight: 600,
            letterSpacing: '0.14em',
            textTransform: 'uppercase',
            color: 'var(--ink-400)',
          }}
        >
          Day-end
        </p>
        <p
          className="mt-0.5"
          style={{
            fontFamily: 'var(--font-display)',
            fontSize: '17px',
            fontWeight: 400,
            color: closed ? 'var(--mon-800)' : 'var(--ink-900)',
            letterSpacing: '-0.015em',
            lineHeight: 1.15,
          }}
        >
          {closed ? 'Closed' : 'Open'}
        </p>
      </div>
      <button
        onClick={onOpenReconciliation}
        className="shrink-0 inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] transition-colors duration-decisive"
        style={{
          background: 'white',
          border: '1px solid var(--linen-300)',
          color: 'var(--ink-700)',
          fontWeight: 500,
          letterSpacing: '-0.005em',
        }}
        onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-100)' }}
        onMouseLeave={(e) => { e.currentTarget.style.background = 'white' }}
      >
        Reconcile
        <ArrowRight size={10} />
      </button>
    </section>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Empty payment desk
// ═══════════════════════════════════════════════════════════════════════════

function EmptyPaymentDesk() {
  return (
    <div
      className="rounded-xl py-10 px-6 text-center"
      style={{
        background: 'var(--linen-50)',
        border: '1px dashed var(--linen-400)',
      }}
    >
      <div
        className="w-12 h-12 rounded-full mx-auto flex items-center justify-center mb-3"
        style={{ background: 'white', color: 'var(--mon-600)', border: '1px solid var(--linen-300)' }}
      >
        <Receipt size={18} />
      </div>
      <p
        style={{
          fontFamily: 'var(--font-display)',
          fontSize: '16px',
          color: 'var(--ink-800)',
          letterSpacing: '-0.01em',
        }}
      >
        Pick an invoice to begin
      </p>
      <p
        className="mt-1.5 max-w-sm mx-auto"
        style={{ fontSize: '12.5px', color: 'var(--ink-500)', lineHeight: 1.55 }}
      >
        Select any pending invoice from the queue on the left to capture payment, review receipts, or view collection history.
      </p>
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Invoice summary panel
// ═══════════════════════════════════════════════════════════════════════════

function InvoiceSummary({ invoice }: { invoice: any }) {
  const tint = invoiceStatusTint(invoice.status)
  return (
    <div
      className="rounded-xl p-4 space-y-2.5"
      style={{
        background: 'var(--linen-50)',
        border: '1px solid var(--linen-300)',
      }}
    >
      <SummaryRow label="Patient" value={invoice.patientName} bold />
      <SummaryRow
        label="Status"
        value={<Pill label={invoice.status.replace(/_/g, ' ')} {...tint} />}
      />
      <SummaryRow
        label="Grand total"
        value={
          <span style={{ fontFamily: 'var(--font-mono)', fontWeight: 500, letterSpacing: '0.02em' }}>
            {fmtRupees(invoice.grandTotal)}
          </span>
        }
      />
      <SummaryRow
        label="Amount paid"
        value={
          <span
            style={{
              fontFamily: 'var(--font-mono)',
              fontWeight: 500,
              color: 'var(--mon-700)',
              letterSpacing: '0.02em',
            }}
          >
            {fmtRupees(invoice.amountPaid)}
          </span>
        }
      />
      <div
        className="pt-2"
        style={{ borderTop: '1px solid var(--linen-300)' }}
      >
        <SummaryRow
          label="Balance due"
          value={
            <span
              style={{
                fontFamily: 'var(--font-mono)',
                fontSize: '17px',
                fontWeight: 600,
                color: invoice.amountDue > 0 ? 'var(--kumkum-700)' : 'var(--mon-700)',
                letterSpacing: '0.02em',
              }}
            >
              {fmtRupees(invoice.amountDue)}
            </span>
          }
          emphasis
        />
      </div>
    </div>
  )
}

function SummaryRow({
  label, value, bold, emphasis,
}: {
  label: string
  value: React.ReactNode
  bold?: boolean
  emphasis?: boolean
}) {
  return (
    <div className="flex items-center justify-between gap-3">
      <span
        style={{
          fontSize: emphasis ? '11px' : '12px',
          fontWeight: emphasis ? 600 : 450,
          letterSpacing: emphasis ? '0.12em' : '-0.005em',
          textTransform: emphasis ? 'uppercase' : 'none',
          color: emphasis ? 'var(--ink-500)' : 'var(--ink-600)',
        }}
      >
        {label}
      </span>
      <span
        style={{
          fontSize: '13px',
          fontWeight: bold ? 500 : 450,
          color: 'var(--ink-900)',
          letterSpacing: '-0.005em',
          textAlign: 'right',
        }}
      >
        {value}
      </span>
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Collect payment panel
// ═══════════════════════════════════════════════════════════════════════════

function CollectPaymentPanel({
  splits, splitTotal, isSplitPayment, notes, setNotes,
  setSplit, addSplit, removeSplit, onCollect, pending, amountDue,
}: {
  splits: PaymentSplitRequest[]
  splitTotal: number
  isSplitPayment: boolean
  notes: string
  setNotes: (v: string) => void
  setSplit: (idx: number, patch: Partial<PaymentSplitRequest>) => void
  addSplit: () => void
  removeSplit: (idx: number) => void
  onCollect: () => void
  pending: boolean
  amountDue: number
}) {
  const overLimit = splitTotal > amountDue

  return (
    <div
      className="rounded-xl overflow-hidden"
      style={{
        background: 'white',
        border: '2px solid var(--mon-300)',
        boxShadow: 'var(--shadow-sm)',
      }}
    >
      <div
        className="px-4 py-3"
        style={{
          background: 'linear-gradient(135deg, var(--mon-50), #F1EDE4)',
          borderBottom: '1px solid var(--mon-200)',
        }}
      >
        <h3
          style={{
            fontFamily: 'var(--font-display)',
            fontSize: '16px',
            fontWeight: 400,
            color: 'var(--ink-900)',
            letterSpacing: '-0.015em',
          }}
        >
          Collect payment
        </h3>
        <p className="mt-0.5" style={{ fontSize: '11.5px', color: 'var(--mon-800)' }}>
          Capture full or partial tender. Split-tender supported across cash, card, UPI, bank transfer.
        </p>
      </div>

      <div className="p-4 space-y-3">
        {/* Tender lines */}
        <div className="space-y-2">
          {splits.map((split, idx) => (
            <TenderLine
              key={idx}
              split={split}
              onChange={(patch) => setSplit(idx, patch)}
              onRemove={() => removeSplit(idx)}
              removable={splits.length > 1}
            />
          ))}
        </div>

        <button
          type="button"
          onClick={addSplit}
          className="inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-[11.5px] transition-colors duration-decisive"
          style={{
            background: 'transparent',
            color: 'var(--ink-600)',
            fontWeight: 500,
            letterSpacing: '-0.005em',
          }}
          onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-100)' }}
          onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent' }}
        >
          <Plus size={11} />
          Add tender line
        </button>

        {/* Totals bar */}
        <div
          className="rounded-lg px-3.5 py-3 grid grid-cols-3 gap-3"
          style={{
            background: overLimit ? 'var(--kumkum-50)' : 'var(--linen-50)',
            border: `1px solid ${overLimit ? 'var(--kumkum-200)' : 'var(--linen-300)'}`,
          }}
        >
          <TotalCell
            label="Lines"
            value={String(splits.length)}
            hint={isSplitPayment ? 'Split' : 'Single'}
          />
          <TotalCell
            label="Current"
            value={fmtRupees(splitTotal)}
            mono
            accent={splitTotal > 0}
          />
          <TotalCell
            label="Allowed max"
            value={fmtRupees(amountDue)}
            mono
            warning={overLimit}
          />
        </div>

        {/* Notes */}
        <div>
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
            Cashier notes
          </label>
          <input
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="Optional remark — e.g. receipt handed over"
            className="w-full rounded-lg px-3 py-2 text-[13px] transition-shadow duration-considered"
            style={{
              background: 'white',
              border: '1px solid var(--linen-300)',
              color: 'var(--ink-900)',
              letterSpacing: '-0.005em',
            }}
            onFocus={focusRing}
            onBlur={blurRing}
          />
        </div>

        {/* Capture button */}
        <button
          onClick={onCollect}
          disabled={pending || splitTotal === 0 || overLimit}
          className="w-full inline-flex items-center justify-center gap-2 rounded-full px-4 py-2.5 text-[13px] font-medium transition-all duration-considered ease-considered active:scale-[.98] disabled:opacity-50 disabled:cursor-not-allowed"
          style={{
            background: 'var(--mon-800)',
            color: 'var(--linen-50)',
            boxShadow: '0 1px 2px rgba(11,24,17,0.3)',
            letterSpacing: '-0.005em',
          }}
        >
          {pending ? (
            <><Loader2 size={13} className="animate-spin" /> Capturing…</>
          ) : (
            <><Receipt size={13} /> Capture payment</>
          )}
        </button>
      </div>
    </div>
  )
}

function TenderLine({
  split, onChange, onRemove, removable,
}: {
  split: PaymentSplitRequest
  onChange: (patch: Partial<PaymentSplitRequest>) => void
  onRemove: () => void
  removable: boolean
}) {
  const needsRef = NON_CASH_METHODS.includes(split.paymentMethod)

  return (
    <div
      className="rounded-lg p-3 grid grid-cols-[140px_110px_1fr_32px] gap-2 items-end"
      style={{
        background: 'var(--linen-50)',
        border: '1px solid var(--linen-300)',
      }}
    >
      {/* Tender */}
      <div>
        <FieldLabel>Tender</FieldLabel>
        <select
          value={split.paymentMethod}
          onChange={(e) => onChange({ paymentMethod: e.target.value as PaymentMethod })}
          className="w-full rounded-md px-2 py-1.5 text-[12px] cursor-pointer transition-shadow duration-considered"
          style={{
            background: 'white',
            border: '1px solid var(--linen-300)',
            color: 'var(--ink-900)',
            letterSpacing: '-0.005em',
          }}
          onFocus={focusRing}
          onBlur={blurRing}
        >
          {TENDER_OPTIONS.map(t => (
            <option key={t.value} value={t.value}>{t.label}</option>
          ))}
        </select>
      </div>

      {/* Amount */}
      <div>
        <FieldLabel>Amount</FieldLabel>
        <div className="relative">
          <span
            className="absolute left-2 top-1/2 -translate-y-1/2 pointer-events-none"
            style={{ fontSize: '11px', color: 'var(--ink-400)' }}
          >
            ₹
          </span>
          <input
            type="number"
            value={split.amount || ''}
            onChange={(e) => onChange({ amount: Number(e.target.value) || 0 })}
            placeholder="0.00"
            className="w-full rounded-md pl-5 pr-2 py-1.5 text-[12px] text-right transition-shadow duration-considered"
            style={{
              background: 'white',
              border: '1px solid var(--linen-300)',
              color: 'var(--ink-900)',
              fontFamily: 'var(--font-mono)',
              letterSpacing: '0.02em',
            }}
            onFocus={focusRing}
            onBlur={blurRing}
          />
        </div>
      </div>

      {/* Reference */}
      <div>
        <FieldLabel>
          Reference {needsRef && <span style={{ color: 'var(--kumkum-600)' }}>*</span>}
        </FieldLabel>
        <input
          value={split.referenceNumber || ''}
          onChange={(e) => onChange({ referenceNumber: e.target.value })}
          placeholder={needsRef ? 'Transaction / UTR / last 4 digits' : 'Optional'}
          className="w-full rounded-md px-2 py-1.5 text-[12px] transition-shadow duration-considered"
          style={{
            background: 'white',
            border: '1px solid var(--linen-300)',
            color: 'var(--ink-900)',
            fontFamily: 'var(--font-mono)',
            letterSpacing: '0.02em',
          }}
          onFocus={focusRing}
          onBlur={blurRing}
        />
      </div>

      {/* Remove */}
      <button
        type="button"
        onClick={onRemove}
        disabled={!removable}
        className="w-7 h-7 rounded-full flex items-center justify-center transition-colors duration-decisive disabled:opacity-30 disabled:cursor-not-allowed"
        style={{ color: 'var(--ink-400)' }}
        onMouseEnter={(e) => {
          if (removable) {
            e.currentTarget.style.background = 'var(--kumkum-50)'
            e.currentTarget.style.color = 'var(--kumkum-600)'
          }
        }}
        onMouseLeave={(e) => {
          e.currentTarget.style.background = 'transparent'
          e.currentTarget.style.color = 'var(--ink-400)'
        }}
      >
        <X size={12} />
      </button>
    </div>
  )
}

function TotalCell({
  label, value, hint, mono, accent, warning,
}: {
  label: string
  value: string
  hint?: string
  mono?: boolean
  accent?: boolean
  warning?: boolean
}) {
  return (
    <div>
      <p
        style={{
          fontSize: '9.5px',
          fontWeight: 600,
          letterSpacing: '0.14em',
          textTransform: 'uppercase',
          color: warning ? 'var(--kumkum-700)' : 'var(--ink-400)',
        }}
      >
        {label}
      </p>
      <p
        className="mt-0.5"
        style={{
          fontFamily: mono ? 'var(--font-mono)' : 'var(--font-sans)',
          fontSize: '13px',
          fontWeight: 600,
          color: warning ? 'var(--kumkum-700)' : accent ? 'var(--mon-700)' : 'var(--ink-900)',
          letterSpacing: mono ? '0.02em' : '-0.005em',
        }}
      >
        {value}
      </p>
      {hint && (
        <p
          style={{
            fontSize: '10px',
            color: 'var(--ink-500)',
            letterSpacing: '-0.005em',
          }}
        >
          {hint}
        </p>
      )}
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Payment history
// ═══════════════════════════════════════════════════════════════════════════

function PaymentHistory({ payments }: { payments: any[] }) {
  return (
    <div>
      <h3
        className="mb-2"
        style={{
          fontSize: '10.5px',
          fontWeight: 600,
          letterSpacing: '0.14em',
          color: 'var(--ink-500)',
          textTransform: 'uppercase',
        }}
      >
        Payment history
      </h3>
      {payments.length === 0 ? (
        <p style={{ fontSize: '12.5px', color: 'var(--ink-400)', fontStyle: 'italic' }}>
          No payments recorded against this invoice yet.
        </p>
      ) : (
        <div className="space-y-1.5">
          {payments.map(payment => (
            <div
              key={payment.paymentId}
              className="rounded-lg p-3"
              style={{
                background: 'white',
                border: '1px solid var(--linen-300)',
              }}
            >
              <div className="flex items-center justify-between gap-3 mb-1.5">
                <div className="min-w-0">
                  <p
                    style={{
                      fontFamily: 'var(--font-mono)',
                      fontSize: '12px',
                      fontWeight: 500,
                      color: 'var(--ink-800)',
                      letterSpacing: '0.02em',
                    }}
                  >
                    {payment.receiptNumber || payment.paymentMethod}
                  </p>
                  <p
                    className="mt-0.5"
                    style={{
                      fontSize: '10.5px',
                      color: 'var(--ink-500)',
                      letterSpacing: '-0.005em',
                    }}
                  >
                    <span style={{ fontFamily: 'var(--font-mono)' }}>{payment.paymentDate}</span>
                    <span style={{ color: 'var(--ink-300)' }}> · </span>
                    {payment.status}
                  </p>
                </div>
                <span
                  className="shrink-0"
                  style={{
                    fontFamily: 'var(--font-mono)',
                    fontSize: '14px',
                    fontWeight: 600,
                    color: 'var(--ink-900)',
                    letterSpacing: '0.02em',
                  }}
                >
                  {fmtRupees(payment.totalAmount ?? payment.amount)}
                </span>
              </div>

              {!!payment.splits?.length ? (
                <div
                  className="pt-1.5 space-y-0.5"
                  style={{ borderTop: '1px solid var(--linen-200)' }}
                >
                  {payment.splits.map((split: any, i: number) => {
                    const meta = tenderMeta(split.paymentMethod)
                    return (
                      <div
                        key={`${payment.paymentId}-${i}`}
                        className="flex items-center justify-between"
                        style={{ fontSize: '11px' }}
                      >
                        <span
                          className="flex items-center gap-1.5"
                          style={{ color: 'var(--ink-600)' }}
                        >
                          <span style={{ color: 'var(--ink-400)' }}>{meta.icon}</span>
                          <span style={{ letterSpacing: '-0.005em' }}>{meta.label}</span>
                          {split.referenceNumber && (
                            <span
                              style={{
                                fontFamily: 'var(--font-mono)',
                                fontSize: '10px',
                                color: 'var(--ink-400)',
                                letterSpacing: '0.02em',
                              }}
                            >
                              · {split.referenceNumber}
                            </span>
                          )}
                        </span>
                        <span
                          style={{
                            fontFamily: 'var(--font-mono)',
                            color: 'var(--ink-700)',
                            letterSpacing: '0.02em',
                          }}
                        >
                          {fmtRupees(split.amount)}
                        </span>
                      </div>
                    )
                  })}
                </div>
              ) : (
                <p
                  className="pt-1.5"
                  style={{
                    fontSize: '10.5px',
                    color: 'var(--ink-500)',
                    borderTop: '1px solid var(--linen-200)',
                  }}
                >
                  {payment.referenceNumber ? `Ref ${payment.referenceNumber}` : 'Single-tender payment'}
                </p>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Shared primitives
// ═══════════════════════════════════════════════════════════════════════════

function Pill({
  label, bg, text, border, dot,
}: {
  label: string
  bg: string
  text: string
  border: string
  dot: string
}) {
  return (
    <span
      className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full"
      style={{
        background: bg,
        color: text,
        border: `1px solid ${border}`,
        fontSize: '10px',
        fontWeight: 500,
        letterSpacing: '0.06em',
        textTransform: 'uppercase',
        width: 'fit-content',
      }}
    >
      <span className="w-1 h-1 rounded-full" style={{ background: dot }} />
      {label.toLowerCase()}
    </span>
  )
}

function FieldLabel({ children }: { children: React.ReactNode }) {
  return (
    <label
      className="block mb-1"
      style={{
        fontSize: '9.5px',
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

function focusRing(e: React.FocusEvent<HTMLInputElement | HTMLSelectElement>) {
  e.currentTarget.style.borderColor = 'var(--mon-500)'
  e.currentTarget.style.boxShadow = '0 0 0 3px rgba(46,79,61,0.14)'
}

function blurRing(e: React.FocusEvent<HTMLInputElement | HTMLSelectElement>) {
  e.currentTarget.style.borderColor = 'var(--linen-300)'
  e.currentTarget.style.boxShadow = 'none'
}
