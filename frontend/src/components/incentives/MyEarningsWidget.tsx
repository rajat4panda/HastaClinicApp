/**
 * components/incentives/MyEarningsWidget.tsx — therapist self-view.
 *
 * Calls /me/incentives/live (or /staff/{sid}/incentives/live when
 * staffId prop is set, for a manager drill-down). Shows:
 *
 *   • Current period header — "1 Aug – 31 Aug 2026"
 *   • Three KPI tiles — accrued / reversals / payable
 *   • Recent 5 events from the live payload
 *   • Collapsible "My past statements" — last 6 FINALIZED periods
 *
 * Empty state for 0% commission roles: when total_accrued is 0 AND
 * accrual_count is 0, the widget shows a "You don't earn commission
 * under the current rule" message instead of a row of zeros. Avoids
 * confusing Front Desk staff who'd see "₹0.00 earned" and wonder
 * what's broken.
 *
 * No backend changes — this just consumes the S14 endpoints.
 */
import { useState } from 'react'
import { format, formatDistanceToNow, parseISO } from 'date-fns'
import {
  Activity, Award, Calendar, ChevronDown, ChevronRight,
  Coins, TrendingDown, TrendingUp,
} from 'lucide-react'

import {
  formatINR,
  useMyLiveEarnings,
  usePayoutPeriods,
  useStaffLiveEarnings,
  type CommissionEvent,
  type PayoutPeriod,
} from '@/api/incentives'
import { useAuthStore, selectActiveBranch } from '@/stores/authStore'
import { cn } from '@/lib/utils'

interface Props {
  /** When set, fetch a specific staff's live earnings (manager view).
   *  Otherwise fetch the current user's. */
  staffId?: string
}

export function MyEarningsWidget({ staffId }: Props) {
  const branchId = useAuthStore(selectActiveBranch)
  const isManagerView = !!staffId

  const myQuery     = useMyLiveEarnings({ enabled: !isManagerView })
  const staffQuery  = useStaffLiveEarnings(staffId ?? '', { enabled: isManagerView })
  const liveQuery   = isManagerView ? staffQuery : myQuery
  const live        = liveQuery.data

  // Past statements — last 6 FINALIZED periods for the branch
  const { data: periods } = usePayoutPeriods(branchId ?? '', { enabled: !!branchId })
  const finalised = (periods ?? [])
    .filter(p => p.status === 'FINALIZED')
    .slice(0, 6)

  const [historyOpen, setHistoryOpen] = useState(false)

  if (liveQuery.isLoading) {
    return (
      <div className="rounded-2xl border border-[var(--linen-300)] bg-white p-5 animate-pulse">
        <div className="h-4 w-40 bg-stone-200 rounded mb-3" />
        <div className="grid grid-cols-3 gap-3 mb-4">
          {Array.from({ length: 3 }).map((_, i) => (
            <div key={i} className="h-16 bg-stone-100 rounded" />
          ))}
        </div>
        <div className="h-24 bg-stone-50 rounded" />
      </div>
    )
  }

  if (liveQuery.isError || !live) {
    return (
      <div className="rounded-2xl border border-[var(--linen-300)] bg-white p-5 text-xs text-[var(--ink-500)]">
        Could not load earnings.
      </div>
    )
  }

  const totalAccrued     = Number(live.total_accrued ?? 0)
  const totalReversals   = Number(live.total_reversals ?? 0)
  const isZeroEarner     = live.accrual_count === 0 && totalAccrued === 0

  return (
    <div
      className="rounded-2xl border border-[var(--linen-300)] bg-white p-5"
      style={{ boxShadow: 'var(--shadow-xs)' }}
    >
      {/* Header — period range + title */}
      <div className="flex items-start justify-between mb-4">
        <div>
          <div className="flex items-center gap-1.5 text-[11px] uppercase tracking-wider text-[var(--ink-500)] mb-0.5">
            <Award className="w-3 h-3 text-[var(--gold-700)]" />
            {isManagerView ? 'Staff earnings' : 'My earnings'}
          </div>
          <div className="text-sm text-[var(--ink-700)]">
            {live.period_id && live.period_start && live.period_end ? (
              <>
                Period:{' '}
                <span className="font-medium">
                  {format(parseISO(live.period_start), 'd MMM')} –{' '}
                  {format(parseISO(inclusiveEndDate(live.period_end)), 'd MMM yyyy')}
                </span>
              </>
            ) : (
              <span className="text-[var(--ink-500)]">No open period</span>
            )}
          </div>
        </div>
      </div>

      {/* Body */}
      {isZeroEarner ? (
        <ZeroEarnerEmpty />
      ) : (
        <>
          <div className="grid grid-cols-3 gap-3 mb-4">
            <KpiTile
              label="Accrued"
              value={formatINR(live.total_accrued)}
              icon={<TrendingUp className="w-3 h-3 text-emerald-600" />}
              tone="emerald"
            />
            <KpiTile
              label="Reversals"
              value={formatINR(live.total_reversals)}
              icon={<TrendingDown className="w-3 h-3 text-red-600" />}
              tone={totalReversals < 0 ? 'red' : undefined}
            />
            <KpiTile
              label="Payable"
              value={formatINR(live.total_payable)}
              icon={<Coins className="w-3 h-3" />}
              tone="ink"
              emphasised
            />
          </div>

          <ActivityStrip events={live.recent_events ?? []} totalCount={live.accrual_count} />
        </>
      )}

      {/* History toggle — past statements */}
      {finalised.length > 0 && (
        <button
          onClick={() => setHistoryOpen(v => !v)}
          className="mt-4 w-full flex items-center justify-between text-xs text-[var(--ink-600)] hover:text-[var(--ink-900)] transition-colors pt-3 border-t border-[var(--linen-200)]"
        >
          <span className="flex items-center gap-1.5">
            <Calendar className="w-3 h-3" />
            My past statements
            <span className="text-[10px] text-[var(--ink-400)] uppercase tracking-wider">
              {finalised.length} period{finalised.length === 1 ? '' : 's'}
            </span>
          </span>
          {historyOpen ? <ChevronDown className="w-3 h-3" /> : <ChevronRight className="w-3 h-3" />}
        </button>
      )}
      {historyOpen && finalised.length > 0 && (
        <PastStatementsTable periods={finalised} />
      )}
    </div>
  )
}

// ─── Sub-components ────────────────────────────────────────────────────────

function KpiTile({
  label, value, icon, tone, emphasised,
}: {
  label: string; value: string; icon: React.ReactNode
  tone?: 'emerald' | 'red' | 'ink'
  emphasised?: boolean
}) {
  const valueClass = tone === 'emerald' ? 'text-emerald-700'
                   : tone === 'red'     ? 'text-red-700'
                   :                       'text-[var(--ink-900)]'
  return (
    <div className={cn(
      'rounded-lg border p-3',
      emphasised
        ? 'border-[var(--ink-900)] bg-[var(--ink-900)]'
        : 'border-[var(--linen-200)] bg-[var(--linen-50)]',
    )}>
      <div className={cn(
        'flex items-center gap-1 text-[10px] uppercase tracking-wider mb-1',
        emphasised ? 'text-[var(--linen-200)]' : 'text-[var(--ink-500)]',
      )}>
        {icon}
        {label}
      </div>
      <div className={cn(
        'text-base font-semibold tabular-nums',
        emphasised ? 'text-[var(--linen-50)]' : valueClass,
      )}>
        {value}
      </div>
    </div>
  )
}

function ActivityStrip({
  events, totalCount,
}: {
  events: CommissionEvent[]; totalCount: number
}) {
  if (events.length === 0) {
    return (
      <div className="rounded-lg border border-[var(--linen-200)] bg-[var(--linen-50)] p-3 text-xs text-[var(--ink-500)] italic">
        No accruals yet this period. Earnings appear here as invoices finalize.
      </div>
    )
  }
  return (
    <div className="rounded-lg border border-[var(--linen-200)] bg-[var(--linen-50)] p-3">
      <div className="flex items-center justify-between mb-2">
        <span className="flex items-center gap-1.5 text-[10px] uppercase tracking-wider text-[var(--ink-500)]">
          <Activity className="w-3 h-3" />
          Recent activity
        </span>
        <span className="text-[10px] text-[var(--ink-500)] tabular-nums">
          showing {events.length} of {totalCount}
        </span>
      </div>
      <div className="space-y-1">
        {events.map(ev => <EventRow key={ev.id} ev={ev} />)}
      </div>
    </div>
  )
}

function EventRow({ ev }: { ev: CommissionEvent }) {
  const isReversal   = ev.event_type === 'REVERSAL'
  const isAdjustment = ev.event_type === 'ADJUSTMENT'
  const amount = Number(ev.commission_amount)
  return (
    <div className="flex items-baseline justify-between gap-2 text-[12px]">
      <div className="flex-1 min-w-0 truncate">
        <span className="text-[10px] uppercase tracking-wider text-[var(--ink-500)] mr-1.5">
          {isReversal ? 'Reversal' : isAdjustment ? 'Adjustment' : 'Accrual'}
        </span>
        <span className="text-[var(--ink-700)]">
          {ev.service_category ?? '—'}
        </span>
      </div>
      <span className={cn(
        'tabular-nums text-[12px] font-medium flex-shrink-0',
        amount < 0 ? 'text-red-700' : isAdjustment ? 'text-[var(--ink-700)]' : 'text-emerald-700',
      )}>
        {amount > 0 ? '+' : ''}{formatINR(ev.commission_amount)}
      </span>
      <span className="text-[10px] text-[var(--ink-400)] tabular-nums flex-shrink-0 w-20 text-right">
        {formatDistanceToNow(parseISO(ev.accrued_at), { addSuffix: true })}
      </span>
    </div>
  )
}

function PastStatementsTable({
  periods,
}: {
  periods: PayoutPeriod[]
}) {
  return (
    <div className="mt-3 rounded-md border border-[var(--linen-200)] overflow-hidden">
      <table className="w-full text-xs">
        <thead>
          <tr className="bg-[var(--linen-50)] text-[10px] uppercase tracking-wider text-[var(--ink-500)]">
            <th className="text-left  py-1.5 px-3 font-medium">Period</th>
            <th className="text-right py-1.5 px-3 font-medium">Accrued</th>
            <th className="text-right py-1.5 px-3 font-medium">Reversals</th>
            <th className="text-right py-1.5 px-3 font-medium">Payable</th>
          </tr>
        </thead>
        <tbody>
          {periods.map(p => (
            <tr key={p.id} className="border-t border-[var(--linen-200)]">
              <td className="py-1.5 px-3 text-[var(--ink-700)]">
                {format(parseISO(p.start_date), 'MMM yyyy')}
              </td>
              <td className="py-1.5 px-3 text-right tabular-nums text-emerald-700">
                {formatINR(p.total_accrued)}
              </td>
              <td className="py-1.5 px-3 text-right tabular-nums text-red-700">
                {formatINR(p.total_reversals)}
              </td>
              <td className="py-1.5 px-3 text-right tabular-nums text-[var(--ink-900)] font-medium">
                {formatINR(p.total_payable)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function ZeroEarnerEmpty() {
  return (
    <div className="rounded-lg border border-[var(--linen-200)] bg-[var(--linen-50)] p-4 text-center">
      <div className="text-sm text-[var(--ink-700)] font-medium mb-1">
        No commission earnings
      </div>
      <div className="text-xs text-[var(--ink-500)] leading-relaxed max-w-sm mx-auto">
        Your role doesn't accrue commission under the current branch rule.
        If this looks wrong, check with your Branch Manager — the rule
        weights are configurable.
      </div>
    </div>
  )
}

// ─── Helpers ───────────────────────────────────────────────────────────────

/** Period end_date is exclusive ("1 Aug – 31 Aug" stored as start=1 Aug,
 *  end_date_exclusive=1 Sep). For human-readable display we want the
 *  last inclusive day, so subtract one. */
function inclusiveEndDate(isoDate: string): string {
  const d = parseISO(isoDate)
  d.setDate(d.getDate() - 1)
  return d.toISOString().slice(0, 10)
}
