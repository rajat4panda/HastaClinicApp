/**
 * components/progress/ProgressTimelineChart.tsx — weight + BMI trend
 * with active-goal target overlay.
 *
 * Reads from useTrend(patientId, days). Renders a single Recharts line
 * chart (weight in kg, primary axis). When an active goal exists with
 * a weight_kg target, draws a dashed reference line at the target
 * value and a vertical reference line at the target_date. The summary
 * card above the chart shows first→last delta, adherence, and goal
 * progress percentage.
 *
 * Source-coded dot colours: STAFF_ENTRY = ink, CUSTOMER_APP = gold,
 * DEVICE_IMPORT = teal-ish. Keeps the trend honest about which
 * source recorded which reading.
 */
import { useState } from 'react'
import { format, parseISO } from 'date-fns'
import {
  Activity, Calendar, Target, TrendingDown, TrendingUp,
} from 'lucide-react'
import {
  CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer,
  Tooltip, XAxis, YAxis, Dot,
} from 'recharts'

import { useTrend, type MeasurementSource, type TrendPoint } from '@/api/progress'
import { cn } from '@/lib/utils'

interface Props {
  patientId: string
}

const WINDOW_OPTIONS: { label: string; days: number }[] = [
  { label: '30d', days: 30 },
  { label: '90d', days: 90 },
  { label: '6m',  days: 180 },
  { label: '1y',  days: 365 },
]

const SOURCE_DOT_FILL: Record<MeasurementSource, string> = {
  STAFF_ENTRY:   'var(--ink-700)',
  CUSTOMER_APP:  'var(--gold-600)',
  DEVICE_IMPORT: '#2A8A8A',
  BULK_IMPORT:   'var(--ink-300)',
}

export function ProgressTimelineChart({ patientId }: Props) {
  const [days, setDays] = useState(90)
  const { data: trend, isLoading } = useTrend(patientId, days)

  if (isLoading) {
    return (
      <div className="rounded-2xl border border-[var(--linen-300)] bg-white p-5 h-[360px] animate-pulse">
        <div className="h-4 w-32 bg-stone-200 rounded mb-4" />
        <div className="h-72 bg-stone-100 rounded" />
      </div>
    )
  }

  if (!trend) {
    return null
  }

  const hasData = trend.points.length > 0
  const goalWeight = trend.active_goal?.target_jsonb?.weight_kg as number | undefined
  const goalDate   = trend.active_goal?.target_date
  const baselineWeight = trend.active_goal?.baseline_jsonb?.weight_kg as number | undefined

  // Chart data: parse measured_on to a sortable date string, expose
  // weight_kg as the primary y series.
  const chartData = trend.points.map(p => ({
    ...p,
    label: format(parseISO(p.measured_on), 'd MMM'),
  }))

  // Y-axis domain — pad slightly around the visible range plus the goal
  // line so neither lands on a chart edge.
  const weights = trend.points.map(p => p.weight_kg).filter(Boolean) as number[]
  if (goalWeight !== undefined) weights.push(goalWeight)
  if (baselineWeight !== undefined) weights.push(baselineWeight)
  const yMin = weights.length ? Math.min(...weights) - 1 : 0
  const yMax = weights.length ? Math.max(...weights) + 1 : 100

  return (
    <div
      className="rounded-2xl border border-[var(--linen-300)] bg-white p-5"
      style={{ boxShadow: 'var(--shadow-xs)' }}
    >
      {/* Header: title + window selector */}
      <div className="flex items-baseline justify-between mb-4">
        <div>
          <h3 className="text-sm font-medium tracking-tight text-[var(--ink-900)]">
            Progress trend
          </h3>
          <p className="text-[11px] text-[var(--ink-500)] mt-0.5">
            {format(parseISO(trend.window_start), 'd MMM')}
            &nbsp;→&nbsp;
            {format(parseISO(trend.window_end), 'd MMM')}
          </p>
        </div>
        <div className="inline-flex rounded-full border border-[var(--linen-300)] bg-[var(--linen-50)] p-0.5">
          {WINDOW_OPTIONS.map(w => (
            <button
              key={w.days}
              onClick={() => setDays(w.days)}
              className={cn(
                'px-2.5 py-1 text-[11px] rounded-full transition-all',
                days === w.days
                  ? 'bg-[var(--ink-900)] text-[var(--linen-50)]'
                  : 'text-[var(--ink-600)] hover:text-[var(--ink-900)]',
              )}
            >
              {w.label}
            </button>
          ))}
        </div>
      </div>

      {/* Summary tiles */}
      <SummaryTiles trend={trend} />

      {/* Active goal banner */}
      {trend.active_goal && (
        <ActiveGoalBanner
          targetDate={trend.active_goal.target_date}
          targetJsonb={trend.active_goal.target_jsonb}
          description={trend.active_goal.description}
          progressPct={trend.summary.goal_progress_pct}
        />
      )}

      {/* Chart */}
      {!hasData ? (
        <EmptyState />
      ) : (
        <div className="h-[280px] mt-4">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={chartData} margin={{ top: 8, right: 12, left: -8, bottom: 0 }}>
              <CartesianGrid stroke="var(--linen-200)" strokeDasharray="3 3" />
              <XAxis
                dataKey="label"
                tick={{ fill: 'var(--ink-500)', fontSize: 11 }}
                tickLine={false}
                axisLine={{ stroke: 'var(--linen-300)' }}
              />
              <YAxis
                domain={[yMin, yMax]}
                tick={{ fill: 'var(--ink-500)', fontSize: 11 }}
                tickLine={false}
                axisLine={{ stroke: 'var(--linen-300)' }}
                label={{
                  value: 'kg',
                  angle: -90,
                  position: 'insideLeft',
                  offset: 15,
                  style: { fill: 'var(--ink-500)', fontSize: 10 },
                }}
              />
              <Tooltip
                content={<CustomTooltip />}
                cursor={{ stroke: 'var(--ink-300)', strokeDasharray: '3 3' }}
              />
              {goalWeight !== undefined && (
                <ReferenceLine
                  y={goalWeight}
                  stroke="var(--gold-600)"
                  strokeDasharray="4 4"
                  label={{
                    value: `Goal · ${goalWeight} kg`,
                    fill: 'var(--gold-700)',
                    fontSize: 10,
                    position: 'right',
                  }}
                />
              )}
              {baselineWeight !== undefined && (
                <ReferenceLine
                  y={baselineWeight}
                  stroke="var(--ink-300)"
                  strokeDasharray="2 4"
                />
              )}
              <Line
                type="monotone"
                dataKey="weight_kg"
                stroke="var(--ink-900)"
                strokeWidth={1.75}
                isAnimationActive
                animationDuration={400}
                dot={<SourceDot />}
                activeDot={{ r: 5, stroke: 'var(--ink-900)', fill: 'white', strokeWidth: 2 }}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* Legend */}
      {hasData && (
        <div className="flex items-center gap-4 mt-3 text-[11px] text-[var(--ink-500)]">
          <LegendSwatch fill={SOURCE_DOT_FILL.STAFF_ENTRY}  label="Staff entry" />
          <LegendSwatch fill={SOURCE_DOT_FILL.CUSTOMER_APP} label="Customer self-report" />
          <LegendSwatch fill={SOURCE_DOT_FILL.DEVICE_IMPORT} label="Device" />
          {goalWeight !== undefined && (
            <span className="inline-flex items-center gap-1.5 ml-auto">
              <span
                className="w-3 border-t-2 border-dashed"
                style={{ borderColor: 'var(--gold-600)' }}
              />
              Goal
            </span>
          )}
        </div>
      )}
    </div>
  )
}

// ── Summary tiles ───────────────────────────────────────────────────────────

function SummaryTiles({ trend }: { trend: ReturnType<typeof useTrend>['data'] & {} }) {
  const s = trend.summary
  const delta = s.weight_delta_kg
  const deltaPct = s.weight_delta_pct
  const adherence = s.adherence_pct

  return (
    <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mb-4">
      <Tile
        label="Latest"
        value={s.last_weight_kg != null ? `${s.last_weight_kg.toFixed(1)} kg` : '—'}
        icon={<Activity className="w-3.5 h-3.5" />}
      />
      <Tile
        label="Change"
        value={
          delta != null
            ? `${delta > 0 ? '+' : ''}${delta.toFixed(1)} kg`
            : '—'
        }
        sub={deltaPct != null ? `${deltaPct > 0 ? '+' : ''}${deltaPct.toFixed(1)}%` : undefined}
        icon={
          delta == null ? <Activity className="w-3.5 h-3.5" />
          : delta < 0 ? <TrendingDown className="w-3.5 h-3.5 text-emerald-600" />
          : <TrendingUp className="w-3.5 h-3.5 text-red-600" />
        }
      />
      <Tile
        label="Adherence"
        value={adherence != null ? `${adherence.toFixed(0)}%` : '—'}
        sub={
          s.sessions_scheduled
            ? `${s.sessions_attended}/${s.sessions_scheduled} sessions`
            : undefined
        }
        icon={<Calendar className="w-3.5 h-3.5" />}
      />
      <Tile
        label="Goal progress"
        value={s.goal_progress_pct != null ? `${s.goal_progress_pct.toFixed(0)}%` : '—'}
        icon={<Target className="w-3.5 h-3.5" />}
      />
    </div>
  )
}

function Tile({
  label, value, sub, icon,
}: {
  label: string; value: string; sub?: string; icon: React.ReactNode
}) {
  return (
    <div className="rounded-lg border border-[var(--linen-200)] bg-[var(--linen-50)] px-3 py-2">
      <div className="flex items-center gap-1.5 text-[10px] uppercase tracking-wider text-[var(--ink-500)] mb-1">
        {icon}
        {label}
      </div>
      <div className="text-base font-semibold tabular-nums text-[var(--ink-900)]">{value}</div>
      {sub && <div className="text-[11px] text-[var(--ink-500)] tabular-nums">{sub}</div>}
    </div>
  )
}

// ── Active goal banner ──────────────────────────────────────────────────────

function ActiveGoalBanner({
  targetDate, targetJsonb, description, progressPct,
}: {
  targetDate: string
  targetJsonb: Record<string, number>
  description: string | null
  progressPct: number | null
}) {
  const targets = Object.entries(targetJsonb)
    .map(([k, v]) => `${prettyMetric(k)} · ${v}`)
    .join('   ·   ')
  return (
    <div
      className="rounded-lg border border-[var(--gold-300)] bg-[var(--gold-50)] px-3 py-2 mb-4 flex items-start justify-between gap-3"
    >
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-1.5 text-[10px] uppercase tracking-wider text-[var(--gold-800)] mb-0.5">
          <Target className="w-3 h-3" />
          Active goal · target {format(parseISO(targetDate), 'd MMM yyyy')}
        </div>
        <div className="text-sm text-[var(--gold-900)] truncate" title={description ?? ''}>
          {description || targets}
        </div>
        {description && (
          <div className="text-[11px] text-[var(--gold-700)] mt-0.5 truncate">{targets}</div>
        )}
      </div>
      {progressPct != null && (
        <div className="text-right">
          <div className="text-lg font-semibold tabular-nums text-[var(--gold-900)]">
            {progressPct.toFixed(0)}%
          </div>
          <div className="text-[10px] text-[var(--gold-700)] uppercase tracking-wider">
            progress
          </div>
        </div>
      )}
    </div>
  )
}

function prettyMetric(key: string): string {
  if (key === 'weight_kg') return 'Weight (kg)'
  if (key === 'body_fat_pct') return 'Body fat (%)'
  if (key === 'waist_cm') return 'Waist (cm)'
  if (key === 'hip_cm') return 'Hip (cm)'
  if (key === 'chest_cm') return 'Chest (cm)'
  return key
}

// ── Custom dot — colored by measurement source ──────────────────────────────

function SourceDot(props: any) {
  const { cx, cy, payload } = props
  if (cx == null || cy == null) return null
  const source = (payload as TrendPoint).source
  const fill = SOURCE_DOT_FILL[source] || 'var(--ink-700)'
  return (
    <Dot cx={cx} cy={cy} r={3.5} fill={fill} stroke="white" strokeWidth={1.5} />
  )
}

// ── Custom tooltip — minimal, branded ──────────────────────────────────────

function CustomTooltip({ active, payload }: any) {
  if (!active || !payload?.length) return null
  const p = payload[0].payload as TrendPoint & { label: string }
  return (
    <div
      className="rounded-lg border border-[var(--linen-300)] bg-white px-3 py-2 text-xs"
      style={{ boxShadow: 'var(--shadow-md)' }}
    >
      <div className="text-[10px] uppercase tracking-wider text-[var(--ink-500)] mb-0.5">
        {p.label} · {p.source.replace('_', ' ').toLowerCase()}
      </div>
      {p.weight_kg != null && (
        <div className="tabular-nums">
          <span className="text-[var(--ink-500)]">Weight</span>{' '}
          <span className="font-medium text-[var(--ink-900)]">{p.weight_kg.toFixed(1)} kg</span>
        </div>
      )}
      {p.bmi != null && (
        <div className="tabular-nums">
          <span className="text-[var(--ink-500)]">BMI</span>{' '}
          <span className="font-medium text-[var(--ink-900)]">{p.bmi.toFixed(1)}</span>
        </div>
      )}
      {p.body_fat_pct != null && (
        <div className="tabular-nums">
          <span className="text-[var(--ink-500)]">Body fat</span>{' '}
          <span className="font-medium text-[var(--ink-900)]">{p.body_fat_pct.toFixed(1)}%</span>
        </div>
      )}
    </div>
  )
}

// ── Empty state ────────────────────────────────────────────────────────────

function EmptyState() {
  return (
    <div className="h-[200px] flex flex-col items-center justify-center text-center mt-4">
      <div className="text-sm text-[var(--ink-700)] font-medium">No measurements yet</div>
      <div className="text-xs text-[var(--ink-500)] mt-1 max-w-xs">
        Capture a measurement above and the trend chart will draw itself.
      </div>
    </div>
  )
}

function LegendSwatch({ fill, label }: { fill: string; label: string }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <span
        className="w-2 h-2 rounded-full border border-white"
        style={{ background: fill, boxShadow: '0 0 0 1px var(--linen-300)' }}
      />
      {label}
    </span>
  )
}
