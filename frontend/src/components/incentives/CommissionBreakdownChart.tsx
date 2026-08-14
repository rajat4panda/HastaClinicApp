/**
 * components/incentives/CommissionBreakdownChart.tsx — S15.8.
 *
 * Per-category commission rollup for the IncentivesPage. Horizontal
 * bar chart powered by recharts; reads from
 * /branches/{bid}/incentives/category-breakdown.
 *
 * Why horizontal bars
 * -------------------
 * Category names vary in length ("Laser" vs "Consultation" vs the
 * sentinel "_uncategorised"). Horizontal layout keeps the labels
 * readable without rotating them. Bars are sorted by payable DESC
 * so the largest contributor sits at the top.
 *
 * Period selector
 * ---------------
 * Defaults to the OPEN period. Lets the user pick a past period from
 * the same list shown elsewhere on the IncentivesPage. The two views
 * share usePayoutPeriods so they stay coherent.
 *
 * Uncategorised handling
 * ----------------------
 * The backend returns "_uncategorised" as a literal category key for
 * commission events that lack a service_category value. We render
 * that bar in a muted tone with the label "Uncategorised" and a
 * subtitle prompting the manager to categorise services. This is
 * the only actionable signal in the chart that isn't just a number.
 */
import { useMemo, useState } from 'react'
import { format, parseISO } from 'date-fns'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { AlertTriangle, BarChart3 } from 'lucide-react'
import { Link } from 'react-router-dom'

import {
  formatINR,
  useCategoryBreakdown,
  usePayoutPeriods,
  type CategoryBreakdownRow,
} from '@/api/incentives'

interface Props {
  branchId: string
}

// Palette: editorial accents already used elsewhere in the platform.
// Order chosen so the highest-value bar gets the strongest accent.
const BAR_COLORS = [
  'var(--gold-700)',
  'var(--gold-500)',
  'var(--mon-700)',
  'var(--mon-500)',
  'var(--kumkum-500)',
  'var(--ink-700)',
  'var(--ink-500)',
]
const UNCATEGORISED_COLOR = 'var(--ink-300)'

export function CommissionBreakdownChart({ branchId }: Props) {
  const [periodId, setPeriodId] = useState<string | undefined>(undefined)
  const { data: periods } = usePayoutPeriods(branchId)
  const { data, isLoading, isError } = useCategoryBreakdown(branchId, periodId)

  // Sort rows by payable DESC, format category label for display.
  // The backend already sorts but the chart can produce data in any
  // order based on grouping; re-sort defensively.
  const chartRows = useMemo(() => {
    if (!data?.rows) return []
    return [...data.rows]
      .map(r => ({
        ...r,
        label:         labelFor(r.category),
        payableNumber: Number(r.payable) || 0,
        isUncategorised: r.category === '_uncategorised',
      }))
      // Drop zero-only rows that the backend may include
      .filter(r => r.payableNumber !== 0)
      .sort((a, b) => b.payableNumber - a.payableNumber)
  }, [data])

  const hasData = chartRows.length > 0
  const uncategorisedRow = chartRows.find(r => r.isUncategorised)

  return (
    <div
      className="rounded-2xl border border-[var(--linen-300)] bg-white p-5"
      style={{ boxShadow: 'var(--shadow-xs)' }}
    >
      {/* Header */}
      <div className="flex items-baseline justify-between mb-4">
        <div className="flex items-center gap-1.5">
          <BarChart3 className="w-3.5 h-3.5 text-[var(--ink-700)]" />
          <h3 className="text-sm font-medium tracking-tight text-[var(--ink-900)]">
            Commission by category
          </h3>
        </div>
        <PeriodSelector
          periods={periods ?? []}
          value={periodId}
          onChange={setPeriodId}
        />
      </div>

      {/* Period label */}
      {data?.period_label && (
        <div className="text-[11px] text-[var(--ink-500)] mb-3 tabular-nums">
          {data.period_label}
        </div>
      )}

      {/* Body */}
      {isLoading ? (
        <ChartSkeleton />
      ) : isError ? (
        <div className="text-xs text-[var(--ink-500)] italic py-4 text-center">
          Could not load breakdown.
        </div>
      ) : !hasData ? (
        <EmptyState hasPeriod={!!data?.period_id} />
      ) : (
        <>
          <div style={{ width: '100%', height: chartRows.length * 36 + 40 }}>
            <ResponsiveContainer>
              <BarChart
                data={chartRows}
                layout="vertical"
                margin={{ top: 4, right: 32, bottom: 4, left: 8 }}
              >
                <CartesianGrid
                  strokeDasharray="2 4"
                  stroke="var(--linen-300)"
                  horizontal={false}
                />
                <XAxis
                  type="number"
                  tick={{ fontSize: 10, fill: 'var(--ink-500)', fontFamily: 'var(--font-mono)' }}
                  axisLine={false}
                  tickLine={false}
                  tickFormatter={v => formatINR(v).replace('₹', '₹')}
                />
                <YAxis
                  type="category"
                  dataKey="label"
                  tick={{ fontSize: 11, fill: 'var(--ink-700)' }}
                  axisLine={false}
                  tickLine={false}
                  width={130}
                />
                <Tooltip content={<ChartTip />} cursor={{ fill: 'var(--linen-50)' }} />
                <Bar dataKey="payableNumber" radius={[0, 3, 3, 0]}>
                  {chartRows.map((row, idx) => (
                    <Cell
                      key={row.category}
                      fill={row.isUncategorised
                        ? UNCATEGORISED_COLOR
                        : BAR_COLORS[idx % BAR_COLORS.length]}
                    />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>

          {/* Footer — totals + uncategorised nudge */}
          <div className="mt-3 pt-3 border-t border-[var(--linen-200)] flex items-baseline justify-between gap-3">
            <span className="text-[11px] uppercase tracking-wider text-[var(--ink-500)]">
              Total payable
            </span>
            <span className="text-sm font-semibold tabular-nums text-[var(--ink-900)]">
              {formatINR(data?.total_payable)}
            </span>
          </div>

          {uncategorisedRow && (
            <UncategorisedNudge row={uncategorisedRow} />
          )}
        </>
      )}
    </div>
  )
}

// ─── Sub-components ────────────────────────────────────────────────────────

function PeriodSelector({
  periods, value, onChange,
}: {
  periods: Array<{ id: string; start_date: string; end_date_exclusive: string; status: string }>
  value:    string | undefined
  onChange: (v: string | undefined) => void
}) {
  // OPEN first, then FINALIZED newest-first (mirrors the existing list ordering).
  const opts = useMemo(() => {
    const open    = periods.filter(p => p.status === 'OPEN')
    const closed  = periods.filter(p => p.status === 'FINALIZED').slice(0, 6)
    return [...open, ...closed]
  }, [periods])

  return (
    <select
      value={value ?? ''}
      onChange={e => onChange(e.target.value || undefined)}
      className="rounded-md px-2 py-1 text-[11px]"
      style={{
        border: '1px solid var(--linen-300)',
        background: 'white',
        color: 'var(--ink-700)',
      }}
    >
      <option value="">Current period</option>
      {opts.map(p => (
        <option key={p.id} value={p.id}>
          {format(parseISO(p.start_date), 'MMM yyyy')}
          {p.status === 'OPEN' ? ' (open)' : ''}
        </option>
      ))}
    </select>
  )
}

function ChartTip({ active, payload }: any) {
  if (!active || !payload?.length) return null
  const row = payload[0].payload as CategoryBreakdownRow & {
    payableNumber: number; label: string; isUncategorised: boolean
  }
  return (
    <div
      className="rounded-lg border border-[var(--linen-300)] bg-white px-3 py-2 text-xs"
      style={{ boxShadow: 'var(--shadow-md)' }}
    >
      <div className="font-medium text-[var(--ink-900)] mb-1">{row.label}</div>
      <div className="grid grid-cols-[auto_auto] gap-x-3 gap-y-0.5 text-[11px]">
        <span className="text-[var(--ink-500)]">Accrued</span>
        <span className="text-right tabular-nums text-emerald-700">
          {formatINR(row.accrued)}
        </span>
        <span className="text-[var(--ink-500)]">Reversals</span>
        <span className="text-right tabular-nums text-red-700">
          {formatINR(row.reversals)}
        </span>
        <span className="text-[var(--ink-500)] font-medium">Payable</span>
        <span className="text-right tabular-nums text-[var(--ink-900)] font-semibold">
          {formatINR(row.payable)}
        </span>
        <span className="text-[var(--ink-500)]">Events</span>
        <span className="text-right tabular-nums text-[var(--ink-700)]">
          {row.event_count}
        </span>
      </div>
    </div>
  )
}

function ChartSkeleton() {
  return (
    <div className="space-y-2 animate-pulse">
      {Array.from({ length: 5 }).map((_, i) => (
        <div key={i} className="flex items-center gap-3">
          <div className="w-24 h-3 bg-stone-200 rounded" />
          <div className="flex-1 h-6 bg-stone-100 rounded" style={{
            width: `${100 - i * 12}%`,
          }} />
        </div>
      ))}
    </div>
  )
}

function EmptyState({ hasPeriod }: { hasPeriod: boolean }) {
  return (
    <div className="rounded-lg border border-[var(--linen-200)] bg-[var(--linen-50)] p-5 text-center">
      <div className="text-sm text-[var(--ink-700)] font-medium mb-1">
        No commission events in this period
      </div>
      <div className="text-xs text-[var(--ink-500)] leading-relaxed max-w-md mx-auto">
        {hasPeriod
          ? 'Events appear as invoices finalise. Try the current period or wait for the next checkout.'
          : 'No payout period is open yet. The next checkout will open one automatically.'}
      </div>
    </div>
  )
}

function UncategorisedNudge({
  row,
}: {
  row: { payable: string; event_count: number }
}) {
  return (
    <div
      className="mt-2 px-2.5 py-1.5 rounded-md flex items-start gap-2"
      style={{
        fontSize: '11px',
        color: 'var(--gold-800)',
        background: 'var(--gold-50)',
        border: '1px solid var(--gold-200)',
        letterSpacing: '0.01em',
        lineHeight: 1.4,
      }}
    >
      <AlertTriangle className="w-3 h-3 mt-0.5 flex-shrink-0 text-[var(--gold-700)]" />
      <span className="flex-1">
        <strong>{formatINR(row.payable)}</strong> across{' '}
        <strong>{row.event_count}</strong>{' '}
        {row.event_count === 1 ? 'event is' : 'events are'} uncategorised.{' '}
        <Link
          to="/services-catalog?filter=uncategorised"
          className="underline underline-offset-2 hover:text-[var(--gold-900)]"
        >
          Categorise services
        </Link>{' '}
        to sharpen this breakdown.
      </span>
    </div>
  )
}

// ─── Helpers ───────────────────────────────────────────────────────────────

function labelFor(category: string): string {
  if (category === '_uncategorised') return 'Uncategorised'
  // Title-case single-word category keys (the legacy prefix sniffer emits
  // lowercase "laser", "facial", etc.). For multi-word category names
  // (S15.8 catalogue-driven), keep them as-is — the catalogue has its
  // own canonical casing.
  if (category.length <= 1) return category.toUpperCase()
  if (category === category.toLowerCase()) {
    return category[0].toUpperCase() + category.slice(1)
  }
  return category
}
