/**
 * pages/IncentivesPage.tsx — branch incentive management dashboard.
 *
 * One page, four sections, in priority order:
 *
 *   1. KPI strip   — total accrued / reversals / payable, unattributed
 *   2. Period card — open period status, finalize button, past periods
 *   3. Leaderboard — per-staff totals in the current period
 *   4. Rules       — view active rule + create new (the configurability UI)
 *
 * Restricted to BRANCH_MGR + SUPER_ADMIN by the route guard. The
 * branch_id is taken from currentUser; SUPER_ADMIN sees their assigned
 * branch by default (multi-branch switcher is future scope).
 */
import { useMemo, useState } from 'react'
import { format, parseISO } from 'date-fns'
import {
  AlertCircle, Award, Calendar, Lock, Loader2, TrendingDown, TrendingUp,
  Wallet,
} from 'lucide-react'

import {
  formatINR,
  useBranchIncentiveSummary,
  useFinalizePeriod,
  usePayoutPeriods,
  usePayoutStatements,
  type LeaderboardRow,
  type PayoutPeriod,
  type StaffPayoutStatement,
} from '@/api/incentives'
import { RuleEditor } from '@/components/incentives/RuleEditor'
import { CommissionBreakdownChart } from '@/components/incentives/CommissionBreakdownChart'  // S15.8
import { defaultFyStart } from '@/api/hgpp'                                                  // S31
import { HgppRateCardPanel } from '@/components/incentives/hgpp/HgppRateCard'                // S31
import { HgppWorksheetPanel } from '@/components/incentives/hgpp/HgppWorksheet'              // S31
import {
  HgppStatementPanel,
  HgppYearSummaryPanel,
} from '@/components/incentives/hgpp/HgppStatements'                                        // S31
import { useCurrentUser } from '@/hooks/useCurrentUser'
import { cn } from '@/lib/utils'

type TopTab = 'hgpp' | 'commission'
type HgppSubTab = 'worksheet' | 'statement' | 'year' | 'ratecard'

export default function IncentivesPage() {
  const { user } = useCurrentUser()
  const branchId = user?.branch_id ?? ''
  const [tab, setTab] = useState<TopTab>('hgpp')

  if (!branchId) {
    return (
      <div className="px-6 py-6 text-sm text-[var(--ink-500)]">
        No branch selected.
      </div>
    )
  }

  return (
    <div className="px-6 py-6 space-y-5 max-w-[1200px]">
      {/* ── Header ────────────────────────────────────────────────────── */}
      <div>
        <h1 className="font-display font-semibold tracking-tight text-2xl text-stone-800">Staff incentives</h1>
        <p className="mt-1 text-sm text-[var(--ink-500)]">
          {tab === 'hgpp'
            ? 'HGPP doctor pay — cash-basis salary + incentives, months lock once paid.'
            : 'Per-line commission attribution, real-time accrual, monthly close.'}
        </p>
      </div>

      {/* ── Top tabs ──────────────────────────────────────────────────── */}
      <div className="flex gap-1 border-b border-stone-200">
        {([
          ['hgpp', 'Doctor pay (HGPP)'],
          ['commission', 'Commission engine'],
        ] as Array<[TopTab, string]>).map(([key, label]) => (
          <button key={key} onClick={() => setTab(key)}
            className={cn(
              'px-4 py-2 text-sm -mb-px border-b-2',
              tab === key
                ? 'border-emerald-600 font-medium text-emerald-700'
                : 'border-transparent text-[var(--ink-500)] hover:text-stone-700',
            )}>
            {label}
          </button>
        ))}
      </div>

      {tab === 'hgpp'
        ? <HgppTab branchId={branchId} />
        : <CommissionEngineTab branchId={branchId} />}
    </div>
  )
}

// ── HGPP doctor pay tab (S31) ───────────────────────────────────────────────

function HgppTab({ branchId }: { branchId: string }) {
  const [sub, setSub] = useState<HgppSubTab>('worksheet')
  const [fyStart, setFyStart] = useState(defaultFyStart())
  const fyYear = parseInt(defaultFyStart().slice(0, 4), 10)  // anchor options to today's FY

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex gap-2">
          {([
            ['worksheet', 'Monthly worksheet'],
            ['statement', 'Payout statement'],
            ['year', 'Year summary'],
            ['ratecard', 'Rate card & doctors'],
          ] as Array<[HgppSubTab, string]>).map(([key, label]) => (
            <button key={key} onClick={() => setSub(key)}
              className={cn(
                'rounded-lg px-3 py-1.5 text-sm',
                sub === key
                  ? 'bg-stone-800 text-white'
                  : 'border border-stone-200 bg-white text-stone-700 hover:bg-stone-50',
              )}>
              {label}
            </button>
          ))}
        </div>
        {(sub === 'worksheet' || sub === 'year') && (
          <div className="flex items-center gap-2 text-sm">
            <span className="text-[var(--ink-500)]">FY</span>
            <select
              value={fyStart}
              onChange={e => setFyStart(e.target.value)}
              className="rounded-md border border-stone-200 bg-white px-2 py-1.5 text-sm"
            >
              {[-1, 0, 1].map(off => {
                const y = fyYear + off
                return (
                  <option key={y} value={`${y}-04-01`}>
                    {y}–{String(y + 1).slice(2)}
                  </option>
                )
              })}
            </select>
          </div>
        )}
      </div>

      {sub === 'worksheet' && <HgppWorksheetPanel branchId={branchId} fyStart={fyStart} />}
      {sub === 'statement' && <HgppStatementPanel branchId={branchId} />}
      {sub === 'year'      && <HgppYearSummaryPanel branchId={branchId} fyStart={fyStart} />}
      {sub === 'ratecard'  && <HgppRateCardPanel branchId={branchId} />}
    </div>
  )
}

// ── Commission engine tab (S14, unchanged content) ─────────────────────────

function CommissionEngineTab({ branchId }: { branchId: string }) {
  const { data: summary, isLoading: summaryLoading } = useBranchIncentiveSummary(branchId)
  const { data: periods }  = usePayoutPeriods(branchId)

  const openPeriod = periods?.find(p => p.status === 'OPEN')
  const closedPeriods = periods?.filter(p => p.status === 'FINALIZED') ?? []

  return (
    <div className="space-y-5">
      {/* ── KPI strip ─────────────────────────────────────────────────── */}
      <KPIStrip summary={summary} loading={summaryLoading} />

      {/* ── Period card + leaderboard side-by-side ───────────────────── */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <div className="lg:col-span-1">
          <PeriodCard
            branchId={branchId}
            openPeriod={openPeriod}
            closedPeriods={closedPeriods}
          />
        </div>
        <div className="lg:col-span-2">
          <Leaderboard
            rows={summary?.leaderboard ?? []}
            loading={summaryLoading}
          />
        </div>
      </div>

      {/* ── Category breakdown chart (S15.8) ─────────────────────────── */}
      <CommissionBreakdownChart branchId={branchId} />

      {/* ── Rule editor (full width) ─────────────────────────────────── */}
      <RuleEditor branchId={branchId} />
    </div>
  )
}

// ── KPI strip ──────────────────────────────────────────────────────────────

function KPIStrip({
  summary, loading,
}: {
  summary: ReturnType<typeof useBranchIncentiveSummary>['data']
  loading: boolean
}) {
  if (loading) {
    return (
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        {Array.from({ length: 4 }).map((_, i) => (
          <div key={i} className="h-20 rounded-2xl border border-[var(--linen-300)] bg-white animate-pulse" />
        ))}
      </div>
    )
  }
  return (
    <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
      <Kpi
        label="Accrued this period"
        value={formatINR(summary?.total_accrued)}
        icon={<TrendingUp className="w-3.5 h-3.5 text-emerald-600" />}
      />
      <Kpi
        label="Reversals"
        value={formatINR(summary?.total_reversals)}
        icon={<TrendingDown className="w-3.5 h-3.5 text-red-600" />}
      />
      <Kpi
        label="Payable"
        value={formatINR(summary?.total_payable)}
        sub={summary?.staff_with_earnings != null
          ? `${summary.staff_with_earnings} staff`
          : undefined}
        icon={<Wallet className="w-3.5 h-3.5 text-[var(--ink-700)]" />}
        emphasised
      />
      <Kpi
        label="Unattributed revenue"
        value={formatINR(summary?.unattributed_revenue)}
        sub="lines without performed_by"
        icon={<AlertCircle className={cn(
          'w-3.5 h-3.5',
          Number(summary?.unattributed_revenue ?? 0) > 0 ? 'text-[var(--gold-700)]' : 'text-[var(--ink-400)]',
        )} />}
      />
    </div>
  )
}

function Kpi({
  label, value, sub, icon, emphasised,
}: {
  label: string
  value: string
  sub?: string
  icon: React.ReactNode
  emphasised?: boolean
}) {
  return (
    <div
      className={cn(
        'rounded-2xl border p-4',
        emphasised
          ? 'border-[var(--ink-900)] bg-[var(--ink-900)]'
          : 'border-[var(--linen-300)] bg-white',
      )}
      style={{ boxShadow: 'var(--shadow-xs)' }}
    >
      <div className={cn(
        'flex items-center gap-1.5 text-[10px] uppercase tracking-wider mb-1.5',
        emphasised ? 'text-[var(--linen-200)]' : 'text-[var(--ink-500)]',
      )}>
        {icon}
        {label}
      </div>
      <div className={cn(
        'text-xl font-semibold tabular-nums',
        emphasised ? 'text-[var(--linen-50)]' : 'text-[var(--ink-900)]',
      )}>
        {value}
      </div>
      {sub && (
        <div className={cn(
          'text-[11px] mt-0.5 tabular-nums',
          emphasised ? 'text-[var(--linen-300)]' : 'text-[var(--ink-500)]',
        )}>
          {sub}
        </div>
      )}
    </div>
  )
}

// ── Period card ────────────────────────────────────────────────────────────

function PeriodCard({
  branchId, openPeriod, closedPeriods,
}: {
  branchId:      string
  openPeriod?:   PayoutPeriod
  closedPeriods: PayoutPeriod[]
}) {
  const [confirmClose, setConfirmClose] = useState(false)
  const [selectedStatement, setSelectedStatement] = useState<string | null>(null)
  const finalize = useFinalizePeriod(branchId)

  const handleFinalize = async () => {
    if (!openPeriod) return
    await finalize.mutateAsync({ pid: openPeriod.id })
    setConfirmClose(false)
  }

  return (
    <>
      <div
        className="rounded-2xl border border-[var(--linen-300)] bg-white p-5"
        style={{ boxShadow: 'var(--shadow-xs)' }}
      >
        <div className="flex items-baseline gap-2 mb-3">
          <Calendar className="w-3.5 h-3.5 text-[var(--ink-700)]" />
          <h3 className="text-sm font-medium tracking-tight text-[var(--ink-900)]">
            Current period
          </h3>
        </div>

        {openPeriod ? (
          <>
            <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2.5">
              <div className="flex items-baseline justify-between mb-0.5">
                <span className="text-[10px] uppercase tracking-wider text-emerald-700 font-medium">
                  Open
                </span>
                <span className="text-[10px] text-emerald-700 tabular-nums">
                  Started {format(parseISO(openPeriod.start_date), 'd MMM')}
                </span>
              </div>
              <div className="text-sm text-emerald-900 mt-1">
                {format(parseISO(openPeriod.start_date), 'd MMM yyyy')}
                &nbsp;—&nbsp;
                {format(parseISO(openPeriod.end_date_exclusive), 'd MMM yyyy')}
              </div>
            </div>

            {confirmClose ? (
              <div className="mt-3 space-y-2">
                <p className="text-xs text-[var(--ink-700)] leading-relaxed">
                  Closing freezes every accrued event to <strong>PAID</strong> and
                  generates payout statements. This cannot be undone.
                </p>
                <div className="flex gap-2">
                  <button
                    onClick={handleFinalize}
                    disabled={finalize.isPending}
                    className="inline-flex items-center gap-1.5 rounded-full bg-[var(--ink-900)] text-[var(--linen-50)] px-3 py-1 text-xs font-medium hover:opacity-90 transition-opacity disabled:opacity-40"
                  >
                    {finalize.isPending && <Loader2 className="w-3 h-3 animate-spin" />}
                    <Lock className="w-3 h-3" />
                    Close period
                  </button>
                  <button
                    onClick={() => setConfirmClose(false)}
                    className="text-xs text-[var(--ink-500)] hover:text-[var(--ink-900)] transition-colors px-2"
                  >
                    Cancel
                  </button>
                </div>
                {finalize.isError && (
                  <div className="text-xs text-red-700 bg-red-50 border border-red-200 rounded p-2">
                    {(finalize.error as Error)?.message ?? 'Could not close the period.'}
                  </div>
                )}
              </div>
            ) : (
              <button
                onClick={() => setConfirmClose(true)}
                className="mt-3 inline-flex items-center gap-1.5 text-xs text-[var(--ink-600)] hover:text-[var(--ink-900)] transition-colors"
              >
                <Lock className="w-3 h-3" />
                Close period
              </button>
            )}
          </>
        ) : (
          <div className="text-xs text-[var(--ink-500)] italic">
            No open period. The engine auto-opens one on the next accrual.
          </div>
        )}

        {closedPeriods.length > 0 && (
          <div className="mt-4 pt-3 border-t border-[var(--linen-200)]">
            <div className="text-[10px] uppercase tracking-wider text-[var(--ink-500)] mb-2">
              Past periods
            </div>
            <div className="space-y-1">
              {closedPeriods.slice(0, 6).map(p => (
                <button
                  key={p.id}
                  onClick={() => setSelectedStatement(p.id)}
                  className="w-full flex items-baseline justify-between text-[12px] text-[var(--ink-700)] hover:bg-[var(--linen-50)] transition-colors px-2 py-1 rounded"
                >
                  <span>{format(parseISO(p.start_date), 'MMM yyyy')}</span>
                  <span className="tabular-nums text-[var(--ink-900)] font-medium">
                    {formatINR(p.total_payable)}
                  </span>
                </button>
              ))}
            </div>
          </div>
        )}
      </div>

      {selectedStatement && (
        <StatementsDialog
          branchId={branchId}
          periodId={selectedStatement}
          period={closedPeriods.find(p => p.id === selectedStatement)}
          onClose={() => setSelectedStatement(null)}
        />
      )}
    </>
  )
}

// ── Leaderboard ───────────────────────────────────────────────────────────

function Leaderboard({
  rows, loading,
}: {
  rows: LeaderboardRow[]
  loading: boolean
}) {
  if (loading) {
    return (
      <div className="rounded-2xl border border-[var(--linen-300)] bg-white p-5 h-[360px] animate-pulse">
        <div className="h-4 w-32 bg-stone-200 rounded mb-4" />
        <div className="space-y-2">
          {Array.from({ length: 4 }).map((_, i) => (
            <div key={i} className="h-10 bg-stone-100 rounded" />
          ))}
        </div>
      </div>
    )
  }
  return (
    <div
      className="rounded-2xl border border-[var(--linen-300)] bg-white p-5"
      style={{ boxShadow: 'var(--shadow-xs)' }}
    >
      <div className="flex items-baseline gap-2 mb-4">
        <Award className="w-3.5 h-3.5 text-[var(--ink-700)]" />
        <h3 className="text-sm font-medium tracking-tight text-[var(--ink-900)]">
          Leaderboard
        </h3>
        <span className="text-[11px] text-[var(--ink-500)] ml-auto">
          {rows.length} {rows.length === 1 ? 'earner' : 'earners'}
        </span>
      </div>

      {rows.length === 0 ? (
        <div className="text-xs text-[var(--ink-500)] italic py-4">
          No earnings yet this period. Accruals appear as invoices are finalized.
        </div>
      ) : (
        <div className="space-y-1.5">
          {rows.map((row, idx) => (
            <LeaderboardRowCard key={row.staff_id} row={row} rank={idx + 1} />
          ))}
        </div>
      )}
    </div>
  )
}

function LeaderboardRowCard({ row, rank }: { row: LeaderboardRow; rank: number }) {
  const isNegative = Number(row.total_payable) < 0
  return (
    <div className="flex items-center gap-3 rounded-lg border border-[var(--linen-200)] bg-[var(--linen-50)] px-3 py-2">
      <span className="text-[10px] uppercase tracking-wider text-[var(--ink-500)] tabular-nums w-5">
        #{rank}
      </span>
      <div className="flex-1 min-w-0">
        <div className="text-sm text-[var(--ink-900)] truncate">{row.full_name}</div>
        <div className="text-[10px] text-[var(--ink-500)] uppercase tracking-wider">
          {row.role.replace('_', ' ').toLowerCase()}
        </div>
      </div>
      <div className="text-right">
        <div className={cn(
          'text-sm font-semibold tabular-nums',
          isNegative ? 'text-red-700' : 'text-[var(--ink-900)]',
        )}>
          {formatINR(row.total_payable)}
        </div>
        <div className="text-[10px] text-[var(--ink-500)] tabular-nums">
          {row.event_count} {row.event_count === 1 ? 'event' : 'events'}
        </div>
      </div>
    </div>
  )
}

// ── Statements dialog (for closed periods) ─────────────────────────────────

function StatementsDialog({
  branchId, periodId, period, onClose,
}: {
  branchId: string
  periodId: string
  period?:  PayoutPeriod
  onClose:  () => void
}) {
  const { data: statements, isLoading } = usePayoutStatements(branchId, periodId)

  // Native dialog for keyboard handling consistency with GoalDialog
  const ref = useMemo(() => ({ current: null as HTMLDialogElement | null }), [])
  useState(() => {
    queueMicrotask(() => { ref.current?.showModal() })
    return null
  })

  return (
    <dialog
      ref={ref as any}
      onClose={onClose}
      onClick={e => { if (e.target === ref.current) onClose() }}
      className="rounded-2xl border border-[var(--linen-300)] p-0 backdrop:bg-black/30 backdrop:backdrop-blur-sm w-[680px] max-w-[92vw]"
    >
      <div className="p-6">
        <div className="flex items-baseline justify-between mb-4">
          <h3 className="text-base font-medium text-[var(--ink-900)]">
            Payout statements
          </h3>
          {period && (
            <span className="text-xs text-[var(--ink-500)]">
              {format(parseISO(period.start_date), 'MMMM yyyy')}
            </span>
          )}
        </div>

        {isLoading ? (
          <div className="space-y-2 animate-pulse">
            {Array.from({ length: 3 }).map((_, i) => (
              <div key={i} className="h-12 bg-stone-100 rounded" />
            ))}
          </div>
        ) : statements?.length ? (
          <div className="space-y-1.5 max-h-[60vh] overflow-y-auto">
            {statements.map(s => <StatementRow key={s.id} stmt={s} />)}
          </div>
        ) : (
          <div className="text-sm text-[var(--ink-500)] italic">
            No statements found for this period.
          </div>
        )}

        <div className="mt-5 pt-4 border-t border-[var(--linen-200)] flex justify-end">
          <button
            onClick={onClose}
            className="inline-flex items-center gap-2 rounded-full px-4 py-1.5 text-xs font-medium text-[var(--ink-600)] hover:text-[var(--ink-900)] transition-colors"
          >
            Close
          </button>
        </div>
      </div>
    </dialog>
  )
}

function StatementRow({ stmt }: { stmt: StaffPayoutStatement }) {
  return (
    <div className="grid grid-cols-[1fr_auto_auto_auto] gap-3 items-center px-3 py-2 rounded-lg border border-[var(--linen-200)] bg-white text-xs">
      <div>
        <div className="text-sm text-[var(--ink-900)] font-medium">{stmt.staff_full_name}</div>
        <div className="text-[10px] uppercase tracking-wider text-[var(--ink-500)]">
          {stmt.staff_role.replace('_', ' ').toLowerCase()}
        </div>
      </div>
      <span className="tabular-nums text-emerald-700">
        +{formatINR(stmt.total_accrued)}
      </span>
      <span className="tabular-nums text-red-700">
        {formatINR(stmt.total_reversals)}
      </span>
      <span className="tabular-nums text-[var(--ink-900)] font-semibold w-24 text-right">
        {formatINR(stmt.total_payable)}
      </span>
    </div>
  )
}
