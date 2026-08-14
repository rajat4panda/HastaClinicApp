/**
 * HASTA — Reconciliation Control Desk · Editorial Wellness
 *
 * The finance closure surface. Cashier/BM runs this at end-of-day:
 *
 *   ┌──────────────────────────────────────────────────────────┐
 *   │ Header · date picker · Refresh · Closure status pill     │
 *   ├──────────────────────────────────────────────────────────┤
 *   │ Tender strip (Cash · Card · UPI · Bank transfer)         │
 *   ├──────────────────────────────┬───────────────────────────┤
 *   │ Day summary + closure panel  │ Recent closures           │
 *   ├──────────────────────────────┼───────────────────────────┤
 *   │ Payment transactions table   │ Finance exceptions        │
 *   └──────────────────────────────┴───────────────────────────┘
 *
 * Hooks preserved verbatim (5 from @/api/invoices):
 *   usePaymentReconciliationSummary(date)
 *   usePaymentTransactions({ date, page, page_size })
 *   usePaymentExceptions({ date })
 *   useReconciliationHistory(limit)
 *   useClosePaymentReconciliation(date)
 */
import { useMemo, useState } from 'react'
import { format, parseISO, isValid } from 'date-fns'
import {
  AlertTriangle, Banknote, CreditCard, Smartphone, Building2,
  RefreshCcw, CalendarCheck, CalendarClock, Lock, Unlock,
  Loader2, ArrowRight, Receipt, FileCheck, TrendingUp,
  TrendingDown, Coins, Hourglass, XCircle,
} from 'lucide-react'
import {
  useClosePaymentReconciliation,
  usePaymentExceptions,
  usePaymentReconciliationSummary,
  usePaymentTransactions,
  useReconciliationHistory,
} from '@/api/invoices'
import { toast } from '@/hooks/use-toast'
import { cn } from '@/lib/utils'

// ── Helpers ──────────────────────────────────────────────────────────────────

const today = new Date().toISOString().slice(0, 10)

function fmtRupees(n?: number): string {
  return `₹${Number(n || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}

function safeFormat(value: string | undefined | null, pattern: string): string {
  if (!value) return '—'
  const d = parseISO(value)
  return isValid(d) ? format(d, pattern) : value
}

function tenderMeta(method: string): { label: string; icon: React.ReactNode } {
  switch (method) {
    case 'CASH':          return { label: 'Cash',          icon: <Banknote size={12} /> }
    case 'CARD':          return { label: 'Card',          icon: <CreditCard size={12} /> }
    case 'UPI':           return { label: 'UPI',           icon: <Smartphone size={12} /> }
    case 'BANK_TRANSFER': return { label: 'Bank transfer', icon: <Building2 size={12} /> }
    default:              return { label: method?.replace(/_/g, ' ') ?? '—', icon: <Coins size={12} /> }
  }
}

function paymentStatusTint(status: string): { bg: string; text: string; border: string; dot: string } {
  switch (status?.toUpperCase()) {
    case 'CAPTURED':
    case 'COMPLETED':
    case 'SUCCESS':
      return { bg: 'var(--mon-100)',   text: 'var(--mon-800)',    border: 'var(--mon-200)',   dot: 'var(--mon-600)' }
    case 'PENDING':
    case 'PROCESSING':
      return { bg: 'var(--gold-100)',  text: 'var(--gold-800)',   border: 'var(--gold-300)',  dot: 'var(--gold-500)' }
    case 'FAILED':
    case 'DECLINED':
      return { bg: 'var(--kumkum-50)', text: 'var(--kumkum-700)', border: 'var(--kumkum-100)', dot: 'var(--kumkum-500)' }
    case 'REFUNDED':
    case 'REVERSED':
      return { bg: 'var(--linen-200)', text: 'var(--ink-700)',    border: 'var(--linen-400)', dot: 'var(--ink-500)' }
    default:
      return { bg: 'var(--linen-200)', text: 'var(--ink-700)',    border: 'var(--linen-400)', dot: 'var(--ink-400)' }
  }
}

function severityTint(severity: string): { bg: string; text: string; border: string; dot: string; iconBg: string; iconFg: string } {
  switch (severity?.toUpperCase()) {
    case 'CRITICAL':
      return {
        bg: 'var(--kumkum-50)', text: 'var(--kumkum-700)', border: 'var(--kumkum-200)', dot: 'var(--kumkum-600)',
        iconBg: 'var(--kumkum-100)', iconFg: 'var(--kumkum-700)',
      }
    case 'HIGH':
      return {
        bg: 'var(--kumkum-50)', text: 'var(--kumkum-700)', border: 'var(--kumkum-100)', dot: 'var(--kumkum-500)',
        iconBg: 'var(--kumkum-100)', iconFg: 'var(--kumkum-600)',
      }
    case 'MEDIUM':
      return {
        bg: 'var(--gold-100)',  text: 'var(--gold-800)',   border: 'var(--gold-300)',   dot: 'var(--gold-500)',
        iconBg: 'var(--gold-100)',   iconFg: 'var(--gold-700)',
      }
    default:
      return {
        bg: 'var(--linen-200)', text: 'var(--ink-700)',    border: 'var(--linen-400)',  dot: 'var(--ink-400)',
        iconBg: 'var(--linen-200)',  iconFg: 'var(--ink-600)',
      }
  }
}

// ═══════════════════════════════════════════════════════════════════════════
//  Page
// ═══════════════════════════════════════════════════════════════════════════

export default function ReconciliationPage() {
  const [selectedDate, setSelectedDate] = useState(today)
  const [notes, setNotes] = useState('')

  const summary      = usePaymentReconciliationSummary(selectedDate)
  const transactions = usePaymentTransactions({ date: selectedDate, page: 1, page_size: 100 })
  const exceptions   = usePaymentExceptions({ date: selectedDate })
  const history      = useReconciliationHistory(10)
  const closeDay     = useClosePaymentReconciliation(selectedDate)

  const totals = summary.data?.totalsByMode || {}
  const tenderCards = useMemo(
    () => [
      { key: 'CASH',          value: totals.CASH || 0 },
      { key: 'CARD',          value: totals.CARD || 0 },
      { key: 'UPI',           value: totals.UPI || 0 },
      { key: 'BANK_TRANSFER', value: totals.BANK_TRANSFER || 0 },
    ],
    [totals],
  )

  const handleClose = async () => {
    await closeDay.mutateAsync({ notes: notes || undefined })
    toast({ title: 'Day-end reconciliation saved' })
    setNotes('')
  }

  const refreshAll = () => {
    summary.refetch()
    transactions.refetch()
    exceptions.refetch()
    history.refetch()
  }

  const reconciled   = Boolean(summary.data?.reconciled)
  const varianceAmt  = Number(summary.data?.varianceAmount ?? 0)
  const hasVariance  = Math.abs(varianceAmt) > 0.01
  const isFutureDate = selectedDate > today
  const isHistorical = selectedDate < today

  return (
    <div className="page-fade min-h-full" style={{ background: 'var(--linen-50)' }}>
      <div className="max-w-[1500px] mx-auto px-6 lg:px-8 py-6 lg:py-8 space-y-6">
        {/* ── Header ──────────────────────────────────────────────────────── */}
        <header className="flex items-start justify-between gap-4 flex-wrap">
          <div className="min-w-0">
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
              Reconciliation control desk
            </h1>
            <p
              className="mt-1.5"
              style={{ fontSize: '13.5px', color: 'var(--ink-500)', letterSpacing: '-0.005em' }}
            >
              Daily cashier closure · tender-wise totals · receipt visibility · finance exceptions.
            </p>
          </div>

          <div className="flex items-center gap-2 flex-wrap">
            {/* Closure status pill */}
            <ClosureStatusPill
              reconciled={reconciled}
              closureStatus={summary.data?.closureStatus}
            />

            {/* Date picker */}
            <div
              className="inline-flex items-center gap-2 rounded-full px-3 py-1.5"
              style={{
                background: 'white',
                border: '1px solid var(--linen-300)',
                boxShadow: 'var(--shadow-xs)',
              }}
            >
              <CalendarClock size={13} style={{ color: 'var(--ink-500)' }} />
              <input
                type="date"
                value={selectedDate}
                onChange={(e) => setSelectedDate(e.target.value)}
                className="bg-transparent outline-none text-[12.5px]"
                style={{
                  color: 'var(--ink-900)',
                  fontFamily: 'var(--font-mono)',
                  letterSpacing: '0.02em',
                }}
              />
            </div>

            <button
              onClick={refreshAll}
              className="inline-flex items-center gap-1.5 rounded-full px-3.5 py-2 text-[12.5px] transition-colors duration-considered"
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
              <RefreshCcw size={12} />
              Refresh
            </button>
          </div>
        </header>

        {/* ── Date context note (when viewing non-today) ──────────────────── */}
        {(isFutureDate || isHistorical) && (
          <div
            className="rounded-lg px-4 py-2.5 flex items-center gap-2.5"
            style={{
              background: isFutureDate ? 'var(--kumkum-50)' : 'var(--linen-100)',
              border: `1px solid ${isFutureDate ? 'var(--kumkum-200)' : 'var(--linen-300)'}`,
            }}
          >
            <CalendarClock
              size={13}
              style={{ color: isFutureDate ? 'var(--kumkum-600)' : 'var(--ink-500)' }}
            />
            <p
              style={{
                fontSize: '12px',
                color: isFutureDate ? 'var(--kumkum-700)' : 'var(--ink-600)',
                letterSpacing: '-0.005em',
              }}
            >
              {isFutureDate
                ? 'Viewing a future business date — no payments will appear yet.'
                : `Viewing a historical date · ${safeFormat(selectedDate, 'EEEE, d MMM yyyy')}`}
            </p>
          </div>
        )}

        {/* ── Tender KPI strip ────────────────────────────────────────────── */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          {tenderCards.map(card => (
            <TenderKpi key={card.key} method={card.key} amount={card.value} />
          ))}
        </div>

        {/* ── Row 1: Day summary | Recent closures ────────────────────────── */}
        <div className="grid gap-5 xl:grid-cols-[1.1fr_0.9fr]">
          <DaySummaryCard
            summary={summary.data}
            reconciled={reconciled}
            hasVariance={hasVariance}
            varianceAmt={varianceAmt}
            notes={notes}
            setNotes={setNotes}
            onClose={handleClose}
            closing={closeDay.isPending}
          />

          <RecentClosuresCard
            items={history.data || []}
            selectedDate={selectedDate}
            onSelect={setSelectedDate}
          />
        </div>

        {/* ── Row 2: Transactions | Exceptions ────────────────────────────── */}
        <div className="grid gap-5 xl:grid-cols-[1.2fr_0.8fr]">
          <TransactionsCard
            loading={transactions.isLoading}
            items={transactions.data?.items || []}
          />

          <ExceptionsCard
            loading={exceptions.isLoading}
            items={exceptions.data || []}
            selectedDate={selectedDate}
          />
        </div>
      </div>
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Closure status pill (header)
// ═══════════════════════════════════════════════════════════════════════════

function ClosureStatusPill({
  reconciled, closureStatus,
}: {
  reconciled: boolean
  closureStatus?: string
}) {
  const label = closureStatus || (reconciled ? 'CLOSED' : 'OPEN')
  const tint = reconciled
    ? { bg: 'var(--mon-100)',  text: 'var(--mon-800)',  border: 'var(--mon-200)',  dot: 'var(--mon-600)', icon: <Lock size={11} /> }
    : { bg: 'var(--gold-100)', text: 'var(--gold-800)', border: 'var(--gold-300)', dot: 'var(--gold-500)', icon: <Unlock size={11} /> }

  return (
    <span
      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full"
      style={{
        background: tint.bg,
        color: tint.text,
        border: `1px solid ${tint.border}`,
        fontSize: '11px',
        fontWeight: 500,
        letterSpacing: '0.1em',
        textTransform: 'uppercase',
      }}
    >
      {tint.icon}
      <span>{label}</span>
      <span
        className="w-1 h-1 rounded-full"
        style={{ background: tint.dot }}
      />
    </span>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Tender KPI card
// ═══════════════════════════════════════════════════════════════════════════

function TenderKpi({
  method, amount,
}: {
  method: string
  amount: number
}) {
  const meta = tenderMeta(method)

  const palette = {
    CASH:          { bg: 'var(--mon-100)',    fg: 'var(--mon-700)' },
    CARD:          { bg: 'var(--gold-100)',   fg: 'var(--gold-700)' },
    UPI:           { bg: 'var(--kumkum-50)',  fg: 'var(--kumkum-700)' },
    BANK_TRANSFER: { bg: 'var(--linen-200)',  fg: 'var(--ink-700)' },
  }[method] ?? { bg: 'var(--linen-200)', fg: 'var(--ink-600)' }

  const hasAmount = amount > 0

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
        style={{ background: palette.bg, color: palette.fg }}
      >
        {meta.icon}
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
          {meta.label}
        </p>
        <p
          className="mt-0.5 truncate"
          style={{
            fontFamily: 'var(--font-mono)',
            fontSize: '18px',
            fontWeight: 600,
            color: hasAmount ? 'var(--ink-900)' : 'var(--ink-400)',
            letterSpacing: '0.02em',
            lineHeight: 1.1,
          }}
        >
          {fmtRupees(amount)}
        </p>
      </div>
    </section>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Day summary card
// ═══════════════════════════════════════════════════════════════════════════

function DaySummaryCard({
  summary, reconciled, hasVariance, varianceAmt,
  notes, setNotes, onClose, closing,
}: {
  summary: any
  reconciled: boolean
  hasVariance: boolean
  varianceAmt: number
  notes: string
  setNotes: (v: string) => void
  onClose: () => void
  closing: boolean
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
          Day summary
        </h2>
        <p className="mt-0.5" style={{ fontSize: '11.5px', color: 'var(--ink-400)' }}>
          Tender rollups and counts for the selected business date.
        </p>
      </div>

      <div className="p-5 space-y-5">
        {/* 6-stat grid */}
        <div className="grid grid-cols-2 md:grid-cols-3 gap-2.5">
          <SummaryStat
            label="Grand total"
            value={fmtRupees(summary?.grandTotal)}
            icon={<Coins size={13} />}
            tone="mon"
            mono
            emphasis
          />
          <SummaryStat
            label="Payments"
            value={String(summary?.paymentCount || 0)}
            icon={<Receipt size={13} />}
            tone="linen"
          />
          <SummaryStat
            label="Receipts"
            value={String(summary?.receiptCount || 0)}
            icon={<FileCheck size={13} />}
            tone="linen"
          />
          <SummaryStat
            label="Pending"
            value={String(summary?.pendingPaymentCount || 0)}
            icon={<Hourglass size={13} />}
            tone={(summary?.pendingPaymentCount || 0) > 0 ? 'gold' : 'linen'}
          />
          <SummaryStat
            label="Failed"
            value={String(summary?.failedPaymentCount || 0)}
            icon={<XCircle size={13} />}
            tone={(summary?.failedPaymentCount || 0) > 0 ? 'kumkum' : 'linen'}
          />
          <SummaryStat
            label="Variance"
            value={fmtRupees(varianceAmt)}
            icon={
              varianceAmt > 0 ? <TrendingUp size={13} />
              : varianceAmt < 0 ? <TrendingDown size={13} />
              : <Coins size={13} />
            }
            tone={hasVariance ? 'kumkum' : 'mon'}
            mono
          />
        </div>

        {/* Closure panel */}
        <ClosurePanel
          reconciled={reconciled}
          reconciledAt={summary?.reconciledAt}
          notes={notes}
          setNotes={setNotes}
          onClose={onClose}
          closing={closing}
        />
      </div>
    </section>
  )
}

function SummaryStat({
  label, value, icon, tone, mono, emphasis,
}: {
  label: string
  value: string
  icon: React.ReactNode
  tone: 'mon' | 'gold' | 'kumkum' | 'linen'
  mono?: boolean
  emphasis?: boolean
}) {
  const palette = {
    mon:    { bg: 'var(--mon-50)',    border: 'var(--mon-200)',    iconBg: 'var(--mon-100)',    iconFg: 'var(--mon-700)',    text: 'var(--ink-900)' },
    gold:   { bg: 'var(--gold-100)',  border: 'var(--gold-300)',   iconBg: 'var(--gold-200)',   iconFg: 'var(--gold-700)',   text: 'var(--gold-800)' },
    kumkum: { bg: 'var(--kumkum-50)', border: 'var(--kumkum-200)', iconBg: 'var(--kumkum-100)', iconFg: 'var(--kumkum-700)', text: 'var(--kumkum-700)' },
    linen:  { bg: 'var(--linen-50)',  border: 'var(--linen-300)',  iconBg: 'var(--linen-200)',  iconFg: 'var(--ink-600)',    text: 'var(--ink-900)' },
  }[tone]

  return (
    <div
      className="rounded-xl px-3 py-2.5 flex items-center gap-2.5"
      style={{
        background: palette.bg,
        border: `1px solid ${palette.border}`,
      }}
    >
      <span
        className="shrink-0 w-7 h-7 rounded-full flex items-center justify-center"
        style={{ background: palette.iconBg, color: palette.iconFg }}
      >
        {icon}
      </span>
      <div className="min-w-0 flex-1">
        <p
          style={{
            fontSize: '9.5px',
            fontWeight: 600,
            letterSpacing: '0.14em',
            textTransform: 'uppercase',
            color: 'var(--ink-400)',
          }}
        >
          {label}
        </p>
        <p
          className="truncate"
          style={{
            fontFamily: mono ? 'var(--font-mono)' : 'var(--font-display)',
            fontSize: emphasis ? '17px' : mono ? '14px' : '16px',
            fontWeight: mono ? 600 : 400,
            color: palette.text,
            letterSpacing: mono ? '0.02em' : '-0.015em',
            lineHeight: 1.15,
          }}
        >
          {value}
        </p>
      </div>
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Closure panel
// ═══════════════════════════════════════════════════════════════════════════

function ClosurePanel({
  reconciled, reconciledAt, notes, setNotes, onClose, closing,
}: {
  reconciled: boolean
  reconciledAt?: string
  notes: string
  setNotes: (v: string) => void
  onClose: () => void
  closing: boolean
}) {
  const header = reconciled
    ? {
        bg: 'linear-gradient(135deg, var(--mon-50), #F1EDE4)',
        border: 'var(--mon-200)',
        iconBg: 'var(--mon-700)',
        iconFg: 'var(--linen-50)',
        icon: <CalendarCheck size={14} />,
        title: 'Day closed',
        caption: `Locked at ${safeFormat(reconciledAt, 'd MMM yyyy · HH:mm')}`,
      }
    : {
        bg: 'linear-gradient(135deg, var(--gold-100), #F1EDE4)',
        border: 'var(--gold-300)',
        iconBg: 'var(--gold-600)',
        iconFg: 'var(--linen-50)',
        icon: <CalendarClock size={14} />,
        title: 'Awaiting closure',
        caption: 'Close the day to lock tender totals and issue the DSR.',
      }

  return (
    <div
      className="rounded-xl overflow-hidden"
      style={{
        background: 'white',
        border: `1px solid ${header.border}`,
        boxShadow: 'var(--shadow-xs)',
      }}
    >
      {/* Banner */}
      <div
        className="px-4 py-3 flex items-center gap-3"
        style={{ background: header.bg, borderBottom: `1px solid ${header.border}` }}
      >
        <span
          className="shrink-0 w-8 h-8 rounded-full flex items-center justify-center"
          style={{ background: header.iconBg, color: header.iconFg }}
        >
          {header.icon}
        </span>
        <div className="min-w-0 flex-1">
          <p
            style={{
              fontFamily: 'var(--font-display)',
              fontSize: '16px',
              fontWeight: 400,
              color: 'var(--ink-900)',
              letterSpacing: '-0.015em',
              lineHeight: 1.15,
            }}
          >
            {header.title}
          </p>
          <p
            className="mt-0.5"
            style={{
              fontSize: '11.5px',
              color: reconciled ? 'var(--mon-800)' : 'var(--gold-800)',
              letterSpacing: '-0.005em',
            }}
          >
            {header.caption}
          </p>
        </div>
      </div>

      {/* Body */}
      <div className="p-4 space-y-3">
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
            Closure notes
          </label>
          <input
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="Optional cashier or manager remarks — e.g. variance reason"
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

        <button
          onClick={onClose}
          disabled={closing}
          className="w-full inline-flex items-center justify-center gap-2 rounded-full px-4 py-2.5 text-[13px] font-medium transition-all duration-considered ease-considered active:scale-[.98] disabled:opacity-50"
          style={{
            background: reconciled ? 'var(--ink-900)' : 'var(--mon-800)',
            color: 'var(--linen-50)',
            boxShadow: '0 1px 2px rgba(11,24,17,0.3)',
            letterSpacing: '-0.005em',
          }}
        >
          {closing ? (
            <><Loader2 size={13} className="animate-spin" /> Saving…</>
          ) : reconciled ? (
            <><FileCheck size={13} /> Update closure</>
          ) : (
            <><Lock size={13} /> Close the day</>
          )}
        </button>
      </div>
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Recent closures card
// ═══════════════════════════════════════════════════════════════════════════

function RecentClosuresCard({
  items, selectedDate, onSelect,
}: {
  items: any[]
  selectedDate: string
  onSelect: (date: string) => void
}) {
  return (
    <section
      className="rounded-2xl overflow-hidden self-start"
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
            Recent closures
          </h2>
          <p className="mt-0.5" style={{ fontSize: '11.5px', color: 'var(--ink-400)' }}>
            Last 10 reconciled business dates.
          </p>
        </div>
        {items.length > 0 && (
          <span
            className="inline-flex items-center rounded-full px-2.5 py-0.5"
            style={{
              background: 'var(--linen-100)',
              color: 'var(--ink-700)',
              fontFamily: 'var(--font-mono)',
              fontSize: '11px',
              letterSpacing: '0.02em',
            }}
          >
            {items.length}
          </span>
        )}
      </div>

      <div className="p-5 space-y-2">
        {items.length === 0 ? (
          <p
            className="py-6 text-center"
            style={{ fontSize: '12.5px', color: 'var(--ink-400)', fontStyle: 'italic' }}
          >
            No recent day-end closures available.
          </p>
        ) : (
          items.map(item => {
            const isSelected = item.reconciliationDate === selectedDate
            return (
              <div
                key={item.reconciliationDate}
                className="rounded-xl p-3 flex items-center justify-between gap-3 transition-colors duration-decisive"
                style={{
                  background: isSelected ? 'var(--mon-50)' : 'white',
                  border: `1px solid ${isSelected ? 'var(--mon-300)' : 'var(--linen-300)'}`,
                }}
              >
                <div className="min-w-0 flex-1">
                  <p
                    style={{
                      fontFamily: 'var(--font-mono)',
                      fontSize: '12.5px',
                      fontWeight: 500,
                      color: 'var(--ink-900)',
                      letterSpacing: '0.02em',
                    }}
                  >
                    {safeFormat(item.reconciliationDate, 'd MMM yyyy')}
                  </p>
                  <p
                    className="mt-0.5 flex items-center gap-1.5 flex-wrap"
                    style={{ fontSize: '11px', color: 'var(--ink-500)' }}
                  >
                    <span
                      style={{
                        fontFamily: 'var(--font-mono)',
                        fontWeight: 500,
                        color: 'var(--mon-700)',
                        letterSpacing: '0.02em',
                      }}
                    >
                      {fmtRupees(item.grandTotal)}
                    </span>
                    <span style={{ color: 'var(--ink-300)' }}>·</span>
                    <span>
                      {item.receiptCount || item.paymentCount || 0} receipt{(item.receiptCount || item.paymentCount || 0) !== 1 ? 's' : ''}
                    </span>
                  </p>
                </div>
                <button
                  onClick={() => onSelect(item.reconciliationDate)}
                  disabled={isSelected}
                  className="shrink-0 inline-flex items-center gap-1 rounded-full px-3 py-1 text-[11px] transition-colors duration-decisive disabled:opacity-50 disabled:cursor-not-allowed"
                  style={{
                    background: isSelected ? 'transparent' : 'white',
                    border: `1px solid ${isSelected ? 'var(--mon-300)' : 'var(--linen-300)'}`,
                    color: isSelected ? 'var(--mon-700)' : 'var(--ink-700)',
                    fontWeight: 500,
                    letterSpacing: '-0.005em',
                  }}
                  onMouseEnter={(e) => {
                    if (!isSelected) e.currentTarget.style.background = 'var(--linen-100)'
                  }}
                  onMouseLeave={(e) => {
                    e.currentTarget.style.background = isSelected ? 'transparent' : 'white'
                  }}
                >
                  {isSelected ? 'Viewing' : 'Open'}
                  {!isSelected && <ArrowRight size={10} />}
                </button>
              </div>
            )
          })
        )}
      </div>
    </section>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Transactions card
// ═══════════════════════════════════════════════════════════════════════════

function TransactionsCard({
  loading, items,
}: {
  loading: boolean
  items: any[]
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
            Payment transactions
          </h2>
          <p className="mt-0.5" style={{ fontSize: '11.5px', color: 'var(--ink-400)' }}>
            Every captured payment for the selected date, newest first.
          </p>
        </div>
        {items.length > 0 && (
          <span
            className="inline-flex items-center rounded-full px-2.5 py-0.5"
            style={{
              background: 'var(--linen-100)',
              color: 'var(--ink-700)',
              fontFamily: 'var(--font-mono)',
              fontSize: '11px',
              letterSpacing: '0.02em',
            }}
          >
            {items.length}
          </span>
        )}
      </div>

      {/* Table header */}
      <div
        className="hidden md:grid gap-3 px-4 py-2.5"
        style={{
          gridTemplateColumns: '140px 140px minmax(140px, 1.3fr) 130px 120px 120px',
          background: 'var(--linen-50)',
          borderBottom: '1px solid var(--linen-200)',
        }}
      >
        {['Receipt', 'Invoice', 'Patient', 'Method', 'Status', 'Amount'].map((h, i) => (
          <div
            key={i}
            className={i === 5 ? 'text-right' : ''}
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

      {loading ? (
        <div
          className="flex items-center justify-center gap-2 py-12"
          style={{ color: 'var(--ink-400)', fontSize: '13px' }}
        >
          <Loader2 size={14} className="animate-spin" />
          Loading…
        </div>
      ) : items.length === 0 ? (
        <div
          className="py-12 text-center"
          style={{ color: 'var(--ink-400)', fontSize: '13px', fontStyle: 'italic' }}
        >
          No payments found for the selected date.
        </div>
      ) : (
        <div>
          {items.map(item => {
            const method = tenderMeta(item.paymentMethod)
            const statusTint = paymentStatusTint(item.status)
            return (
              <div
                key={item.paymentId}
                className="hidden md:grid gap-3 px-4 py-3 items-center transition-colors duration-decisive"
                style={{
                  gridTemplateColumns: '140px 140px minmax(140px, 1.3fr) 130px 120px 120px',
                  borderBottom: '1px solid var(--linen-200)',
                  background: 'white',
                }}
                onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-50)' }}
                onMouseLeave={(e) => { e.currentTarget.style.background = 'white' }}
              >
                <span
                  style={{
                    fontFamily: 'var(--font-mono)',
                    fontSize: '11.5px',
                    fontWeight: 500,
                    color: item.receiptNumber ? 'var(--ink-800)' : 'var(--ink-300)',
                    letterSpacing: '0.02em',
                  }}
                >
                  {item.receiptNumber || '—'}
                </span>
                <span
                  style={{
                    fontFamily: 'var(--font-mono)',
                    fontSize: '11.5px',
                    color: 'var(--ink-700)',
                    letterSpacing: '0.02em',
                  }}
                >
                  {item.invoiceNumber}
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
                  {item.patientName}
                </span>
                <span
                  className="inline-flex items-center gap-1.5"
                  style={{
                    fontSize: '12px',
                    color: 'var(--ink-700)',
                    letterSpacing: '-0.005em',
                  }}
                >
                  <span style={{ color: 'var(--ink-500)' }}>{method.icon}</span>
                  {method.label}
                </span>
                <Pill label={item.status} {...statusTint} />
                <span
                  className="text-right"
                  style={{
                    fontFamily: 'var(--font-mono)',
                    fontSize: '13px',
                    fontWeight: 600,
                    color: 'var(--ink-900)',
                    letterSpacing: '0.02em',
                  }}
                >
                  {fmtRupees(item.totalAmount ?? item.amount)}
                </span>
              </div>
            )
          })}
        </div>
      )}
    </section>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Exceptions card
// ═══════════════════════════════════════════════════════════════════════════

function ExceptionsCard({
  loading, items, selectedDate,
}: {
  loading: boolean
  items: any[]
  selectedDate: string
}) {
  return (
    <section
      className="rounded-2xl overflow-hidden self-start"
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
            Finance exceptions
          </h2>
          <p className="mt-0.5" style={{ fontSize: '11.5px', color: 'var(--ink-400)' }}>
            Issues flagged for the selected date — review before closing.
          </p>
        </div>
        {items.length > 0 && (
          <span
            className="inline-flex items-center gap-1 rounded-full px-2.5 py-0.5"
            style={{
              background: 'var(--kumkum-50)',
              color: 'var(--kumkum-700)',
              border: '1px solid var(--kumkum-100)',
              fontFamily: 'var(--font-mono)',
              fontSize: '11px',
              letterSpacing: '0.02em',
            }}
          >
            <AlertTriangle size={10} />
            {items.length}
          </span>
        )}
      </div>

      <div className="p-5 space-y-2.5">
        {loading ? (
          <div
            className="flex items-center justify-center gap-2 py-10"
            style={{ color: 'var(--ink-400)', fontSize: '13px' }}
          >
            <Loader2 size={14} className="animate-spin" />
            Loading…
          </div>
        ) : items.length === 0 ? (
          <EmptyExceptions />
        ) : (
          items.map((item, index) => {
            const sev = severityTint(item.severity)
            return (
              <div
                key={`${item.code}-${index}`}
                className="rounded-xl p-3.5"
                style={{
                  background: sev.bg,
                  border: `1px solid ${sev.border}`,
                }}
              >
                <div className="flex items-start gap-2.5">
                  <span
                    className="shrink-0 w-8 h-8 rounded-full flex items-center justify-center"
                    style={{
                      background: sev.iconBg,
                      color: sev.iconFg,
                    }}
                  >
                    <AlertTriangle size={13} />
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center justify-between gap-2 flex-wrap">
                      <span
                        style={{
                          fontFamily: 'var(--font-mono)',
                          fontSize: '12px',
                          fontWeight: 600,
                          color: sev.text,
                          letterSpacing: '0.02em',
                        }}
                      >
                        {item.code}
                      </span>
                      <Pill label={item.severity || 'LOW'} bg={sev.bg} text={sev.text} border={sev.border} dot={sev.dot} />
                    </div>
                    {item.message && (
                      <p
                        className="mt-1.5"
                        style={{
                          fontSize: '12.5px',
                          color: 'var(--ink-700)',
                          letterSpacing: '-0.005em',
                          lineHeight: 1.5,
                        }}
                      >
                        {item.message}
                      </p>
                    )}
                    <div
                      className="mt-2 flex items-center gap-3 flex-wrap"
                      style={{ fontSize: '10.5px', color: 'var(--ink-500)' }}
                    >
                      <span className="flex items-center gap-1">
                        <Receipt size={10} />
                        <span
                          style={{
                            fontFamily: 'var(--font-mono)',
                            letterSpacing: '0.02em',
                          }}
                        >
                          {item.receiptNumber || '—'}
                        </span>
                      </span>
                      <span className="flex items-center gap-1">
                        <CalendarClock size={10} />
                        <span
                          style={{
                            fontFamily: 'var(--font-mono)',
                            letterSpacing: '0.02em',
                          }}
                        >
                          {safeFormat(item.businessDate || selectedDate, 'd MMM yyyy')}
                        </span>
                      </span>
                    </div>
                  </div>
                </div>
              </div>
            )
          })
        )}
      </div>
    </section>
  )
}

function EmptyExceptions() {
  return (
    <div
      className="rounded-xl py-8 px-4 text-center"
      style={{
        background: 'var(--mon-50)',
        border: '1px solid var(--mon-200)',
      }}
    >
      <div
        className="w-10 h-10 rounded-full mx-auto flex items-center justify-center mb-2"
        style={{ background: 'var(--mon-100)', color: 'var(--mon-700)' }}
      >
        <FileCheck size={16} />
      </div>
      <p
        style={{
          fontFamily: 'var(--font-display)',
          fontSize: '14px',
          color: 'var(--ink-800)',
          letterSpacing: '-0.01em',
        }}
      >
        Clean books
      </p>
      <p
        className="mt-1"
        style={{ fontSize: '11.5px', color: 'var(--mon-800)', lineHeight: 1.5 }}
      >
        No finance exceptions flagged for this date.
      </p>
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Shared pill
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
      {label?.toLowerCase() || '—'}
    </span>
  )
}

function focusRing(e: React.FocusEvent<HTMLInputElement>) {
  e.currentTarget.style.borderColor = 'var(--mon-500)'
  e.currentTarget.style.boxShadow = '0 0 0 3px rgba(46,79,61,0.14)'
}

function blurRing(e: React.FocusEvent<HTMLInputElement>) {
  e.currentTarget.style.borderColor = 'var(--linen-300)'
  e.currentTarget.style.boxShadow = 'none'
}
