/**
 * HASTA — Dashboard ("Aperture" console edition)                       S33-UI
 *
 * Layout:
 *   ── PageHead: title + live fact strip (today's numbers in one line)
 *   ── Notice: the single thing that needs acting on, if anything does
 *   ── Hero band: Clinic health score + three stat tiles
 *   ── Reading: one sentence naming what moved the score
 *   ── Revenue mix composition bar + 30-day trend
 *   ── Top services · today's flow
 *   ── Doctor workload · quick actions
 *   ── CRM pipeline · top agents
 *   ── Mounted feature widgets (unchanged gating)
 *
 * All 8 analytics queries are preserved VERBATIM — same endpoints, same keys,
 * same refetch intervals:
 *   /analytics/dashboard            (KPIs)
 *   /analytics/revenue/trend        (30-day area)
 *   /analytics/appointments/status  (donut)
 *   /analytics/services/top         (horizontal bars)
 *   /analytics/services/mix         (composition bar)
 *   /analytics/crm                  (pipeline)
 *   /analytics/appointments/doctor  (grouped bars)
 *   /analytics/patients/retention   (segment bars)
 *
 * The health score is computed CLIENT-SIDE from the existing KPI payload —
 * see `clinicHealth()` below. No new backend surface. It is deliberately a
 * pure function so the weighting can be unit-tested and retuned without
 * touching this component.
 */
import { useEffect } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  Calendar, Users, Receipt, IndianRupee, Archive,
  RefreshCw, Activity,
  ArrowRight, Stethoscope, ShoppingCart,
} from 'lucide-react'
import {
  AreaChart, Area, BarChart, Bar, PieChart, Pie, Cell,
  XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer,
} from 'recharts'
import { useNavigate } from 'react-router-dom'
import axios from '@/lib/axios'
import { useAuthStore } from '@/stores/authStore'
import { toast } from '@/hooks/use-toast'
import { Panel } from '@/components/crest'
import {
  PageHead, Notice, ScoreCard, StatCard, AiNote,
  CompositionBar, seriesColor,
} from '@/components/crest'
import type { Fact, CompositionSegment, Direction } from '@/components/crest'
import { BranchRecsWidget } from '@/components/recommendations/BranchRecsWidget'  // S15.5
import { MyEarningsWidget } from '@/components/incentives/MyEarningsWidget'        // S15.6
import { LeadPipelineTile } from '@/components/leads/LeadPipelineTile'             // S5
import { CPLTile } from '@/components/dashboard/CPLTile'                           // S6
import styles from './DashboardPage.module.css'

// ── Types ─────────────────────────────────────────────────────────────────────
interface KPIData {
  today:        string
  appointments: { total: number; completed: number; pending: number; no_shows: number }
  revenue:      { today: number; mtd: number; month: string }
  invoices:     { pending_count: number; pending_amount: number }
  patients:     { active: number; new_today: number }
  low_stock_alerts: number
}
interface TrendPoint   { date: string; label: string; revenue: number; invoices: number }
interface StatusPoint  { status: string; count: number; color: string }
interface ServicePoint { name: string; revenue: number; count: number }
interface MixPoint     { label: string; revenue: number; pct: number; color: string }
interface DoctorPoint  { doctor_name: string; total: number; completed: number }

// S17-B — CRM tile
interface CRMSummary {
  created_mtd: number
  contacted_mtd: number
  won_mtd: number
  lost_mtd: number
  conversion_pct: number
  unassigned_open: number
  top_agents: { name: string; won: number }[]
}
interface RetentionData { new_this_month: number; returning: number; lapsed: number }

// ── Formatting ────────────────────────────────────────────────────────────────
function fmt(n: number) {
  if (n >= 10000000) return `₹${(n / 10000000).toFixed(1)}Cr`
  if (n >= 100000)   return `₹${(n / 100000).toFixed(1)}L`
  if (n >= 1000)     return `₹${(n / 1000).toFixed(1)}K`
  return `₹${n.toFixed(0)}`
}
function fmtFull(n: number) {
  return `₹${Number(n).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}

// ── Clinic health score ───────────────────────────────────────────────────────
/**
 * A 0–100 composite of the four things a branch manager can actually act on
 * in a day. Each component is independently null-safe; weights are
 * renormalised over whichever components have data, so an empty morning does
 * not read as a failing clinic.
 *
 * Retuning this is a matter of editing the weights below — nothing downstream
 * depends on the specific numbers.
 */
export interface HealthComponent {
  key:    string
  label:  string
  score:  number   // 0–100
  weight: number
  /** Plain-language reading of this component, used by the note line. */
  reading: string
}

export interface ClinicHealth {
  score: number
  components: HealthComponent[]
  /** Lowest-scoring component that has data — the thing to fix first. */
  weakest: HealthComponent | null
}

export function clinicHealth(d: KPIData | undefined): ClinicHealth | null {
  if (!d) return null
  const parts: HealthComponent[] = []
  const a = d.appointments

  if (a.total > 0) {
    const kept = Math.max(0, a.total - a.no_shows)
    parts.push({
      key: 'attendance',
      label: 'Attendance',
      score: (kept / a.total) * 100,
      weight: 30,
      reading: `${a.no_shows} of ${a.total} booked slots were no-shows`,
    })
    parts.push({
      key: 'throughput',
      label: 'Throughput',
      score: (a.completed / a.total) * 100,
      weight: 25,
      reading: `${a.completed} of ${a.total} appointments are complete`,
    })
  }

  const collected = Math.max(0, d.revenue.today)
  const owed      = Math.max(0, d.invoices.pending_amount)
  if (collected + owed > 0) {
    parts.push({
      key: 'collection',
      label: 'Collection',
      score: (collected / (collected + owed)) * 100,
      weight: 30,
      reading: `${fmtFull(owed)} is still outstanding across ${d.invoices.pending_count} invoice${d.invoices.pending_count === 1 ? '' : 's'}`,
    })
  }

  parts.push({
    key: 'stock',
    label: 'Stock cover',
    score: Math.max(0, 100 - d.low_stock_alerts * 12),
    weight: 15,
    reading: d.low_stock_alerts === 0
      ? 'every tracked item is above its reorder level'
      : `${d.low_stock_alerts} item${d.low_stock_alerts === 1 ? ' is' : 's are'} below reorder level`,
  })

  const totalWeight = parts.reduce((s, p) => s + p.weight, 0)
  if (totalWeight === 0) return null

  const score = parts.reduce((s, p) => s + p.score * p.weight, 0) / totalWeight
  const weakest = parts.reduce<HealthComponent | null>(
    (lo, p) => (lo === null || p.score < lo.score ? p : lo), null
  )

  return { score, components: parts, weakest }
}

// ── Chart chrome ──────────────────────────────────────────────────────────────
function statusColor(status: string): string {
  const s = status.toLowerCase()
  if (s.includes('completed')) return 'var(--color-green)'
  if (s.includes('progress'))  return 'var(--series-4)'
  if (s.includes('checked'))   return 'var(--series-1)'
  if (s.includes('confirmed')) return 'var(--color-primary-dk)'
  if (s.includes('booked'))    return 'var(--series-5)'
  if (s.includes('cancel'))    return 'var(--color-ink-5)'
  if (s.includes('no'))        return 'var(--color-red)'
  return 'var(--color-ink-4)'
}

function ChartTip({ active, payload, label }: any) {
  if (!active || !payload?.length) return null
  return (
    <div className={styles.chartTip}>
      {label && <div className={styles.chartTipLabel}>{label}</div>}
      {payload.map((p: any, i: number) => (
        <div key={i} className={styles.chartTipRow}>
          <span className={styles.chartTipDot} style={{ background: p.color }} />
          <span className={styles.chartTipName}>
            {String(p.name).replace(/_/g, ' ')}
          </span>
          <span className={styles.chartTipValue}>
            {typeof p.value === 'number' && p.value >= 1000
              ? p.value.toLocaleString('en-IN')
              : p.value}
          </span>
        </div>
      ))}
    </div>
  )
}

// ── Component ─────────────────────────────────────────────────────────────────
export function DashboardPage() {
  const navigate = useNavigate()
  const { user } = useAuthStore()

  useEffect(() => {
    const msg = sessionStorage.getItem('hasta_access_denied')
    if (msg) {
      sessionStorage.removeItem('hasta_access_denied')
      toast({ title: 'Access denied', description: msg, variant: 'destructive' })
    }
  }, [])

  // ── Queries — preserved verbatim ───────────────────────────────────────────
  const kpis = useQuery<KPIData>({
    queryKey: ['analytics-kpis'],
    queryFn:  () => axios.get('/analytics/dashboard').then(r => r.data),
    refetchInterval: 60_000,
  })
  const trend = useQuery<TrendPoint[]>({
    queryKey: ['analytics-trend'],
    queryFn:  () => axios.get('/analytics/revenue/trend', { params: { days: 30 } }).then(r => r.data),
    refetchInterval: 120_000,
  })
  const statuses = useQuery<StatusPoint[]>({
    queryKey: ['analytics-statuses'],
    queryFn:  () => axios.get('/analytics/appointments/status').then(r => r.data),
    refetchInterval: 60_000,
  })
  const topSvcs = useQuery<ServicePoint[]>({
    queryKey: ['analytics-top-services'],
    queryFn:  () => axios.get('/analytics/services/top', { params: { limit: 8 } }).then(r => r.data),
    refetchInterval: 120_000,
  })
  const mix = useQuery<MixPoint[]>({
    queryKey: ['analytics-mix'],
    queryFn:  () => axios.get('/analytics/services/mix').then(r => r.data),
    refetchInterval: 120_000,
  })
  const crm = useQuery<CRMSummary>({
    queryKey: ['analytics', 'crm'],
    queryFn:  () => axios.get('/analytics/crm').then(r => r.data),
  })   // S17-B
  const doctors = useQuery<DoctorPoint[]>({
    queryKey: ['analytics-doctors'],
    queryFn:  () => axios.get('/analytics/appointments/doctor').then(r => r.data),
    refetchInterval: 120_000,
  })
  const retention = useQuery<RetentionData>({
    queryKey: ['analytics-retention'],
    queryFn:  () => axios.get('/analytics/patients/retention').then(r => r.data),
    refetchInterval: 300_000,
  })

  const d = kpis.data
  const health = clinicHealth(d)

  const trendData = (trend.data ?? []).map((p, i, arr) => ({
    ...p,
    displayLabel: (i === 0 || i === arr.length - 1 || i % 7 === 0) ? p.label : '',
  }))

  // Day-over-day revenue movement — derived from real trend points, not
  // invented. Renders nothing when there aren't two days to compare.
  const points = trend.data ?? []
  const today  = points.length >= 1 ? points[points.length - 1].revenue : null
  const prior  = points.length >= 2 ? points[points.length - 2].revenue : null
  let revDelta: string | undefined
  let revDir: Direction = 'flat'
  if (today != null && prior != null && prior > 0) {
    const pct = ((today - prior) / prior) * 100
    revDir = pct > 0.5 ? 'up' : pct < -0.5 ? 'down' : 'flat'
    revDelta = `${pct > 0 ? '+' : ''}${pct.toFixed(0)}%`
  }

  const refresh = () => {
    kpis.refetch(); trend.refetch(); statuses.refetch()
    topSvcs.refetch(); mix.refetch(); crm.refetch()
    doctors.refetch(); retention.refetch()
  }

  const firstName = user?.full_name?.split(' ')[0] ?? 'there'

  // ── The fact strip — this page's live numbers in one line ────────────────
  const facts: Fact[] = []
  if (d) {
    facts.push({ key: 'date', label: d.today })
    facts.push({ key: 'appts', label: `${d.appointments.total} booked`, strong: true })
    facts.push({ key: 'done', label: `${d.appointments.completed} seen` })
    if (d.appointments.no_shows > 0) {
      facts.push({ key: 'ns', label: `${d.appointments.no_shows} no-show${d.appointments.no_shows === 1 ? '' : 's'}`, alert: true })
    }
    facts.push({ key: 'rev', label: `${fmt(d.revenue.today)} collected` })
    if (d.invoices.pending_count > 0) {
      facts.push({ key: 'due', label: `${fmt(d.invoices.pending_amount)} outstanding` })
    }
  }

  // ── Revenue mix → composition bar ────────────────────────────────────────
  const mixRows = mix.data ?? []
  const mixTop: CompositionSegment[] = mixRows.slice(0, 5).map((m, i) => ({
    name: m.label,
    value: m.revenue,
    display: `${m.pct}%`,
    color: seriesColor(i),
  }))
  const mixRest = mixRows.slice(5)
  const mixRestPct = mixRest.reduce((s, m) => s + m.pct, 0)

  return (
    <div className={`${styles.page} page-fade`}>

      {/* ── Page head ───────────────────────────────────────────────────── */}
      <PageHead
        title={`Good ${new Date().getHours() < 12 ? 'morning' : new Date().getHours() < 17 ? 'afternoon' : 'evening'}, ${firstName}`}
        facts={facts}
        description={d ? undefined : 'Loading today’s numbers…'}
        actions={
          <button className={styles.refreshBtn} onClick={refresh}>
            <RefreshCw size={13} className={kpis.isFetching ? styles.spinning : ''} />
            Refresh
          </button>
        }
      />

      {/* ── The one thing that needs acting on ──────────────────────────── */}
      {d && d.low_stock_alerts > 0 && (
        <Notice
          lead={`${d.low_stock_alerts} inventory item${d.low_stock_alerts === 1 ? ' is' : 's are'} below reorder level.`}
          onClick={() => navigate('/inventory')}
        >
          Reorder before the next clinic day to avoid cancelling treatments.
        </Notice>
      )}

      {/* ── Hero: health score + stat tiles ─────────────────────────────── */}
      <section className={styles.heroGrid}>
        <ScoreCard
          label="Clinic health score · today"
          value={health?.score ?? 0}
          max={100}
          footLeft={
            d ? `${d.appointments.completed} of ${d.appointments.total} appointments complete`
              : 'Waiting for today’s data'
          }
          footRight={
            d && d.appointments.total > 0
              ? `${Math.round((d.appointments.completed / d.appointments.total) * 100)}%`
              : undefined
          }
          actions={[
            { label: 'Queue',     onClick: () => navigate('/queue') },
            { label: 'Collect',   onClick: () => navigate('/invoices') },
            { label: 'Reorder',   onClick: () => navigate('/inventory') },
            { label: 'Book slot', onClick: () => navigate('/appointments') },
          ]}
        />

        <StatCard
          icon={<IndianRupee size={13} strokeWidth={2} />}
          label={`Revenue · ${d?.revenue.month ?? 'MTD'}`}
          value={d ? fmt(d.revenue.mtd) : '—'}
          delta={revDelta}
          deltaDir={revDir}
          note={d ? `${fmt(d.revenue.today)} today` : 'Loading…'}
          onClick={() => navigate('/reports')}
        />

        <StatCard
          icon={<Users size={13} strokeWidth={2} />}
          label="Active patients"
          value={d ? d.patients.active.toLocaleString('en-IN') : '—'}
          delta={d && d.patients.new_today > 0 ? `+${d.patients.new_today}` : undefined}
          deltaDir={d && d.patients.new_today > 0 ? 'up' : 'flat'}
          note={d ? 'registered today' : 'Loading…'}
          onClick={() => navigate('/patients')}
        />

        <StatCard
          icon={<Receipt size={13} strokeWidth={2} />}
          label="Unpaid invoices"
          value={d ? String(d.invoices.pending_count) : '—'}
          delta={d && d.invoices.pending_count > 0 ? fmt(d.invoices.pending_amount) : undefined}
          deltaDir={d && d.invoices.pending_count > 0 ? 'up' : 'flat'}
          upIsGood={false}
          note={d && d.invoices.pending_count > 0 ? 'outstanding' : 'all settled'}
          onClick={() => navigate('/invoices')}
        />
      </section>

      {/* ── The reading — names what actually moved the score ───────────── */}
      {health?.weakest && (
        <AiNote label="Reading">
          <strong>{health.weakest.label}</strong> is the weakest component at{' '}
          <strong>{Math.round(health.weakest.score)}/100</strong> — {health.weakest.reading}.
        </AiNote>
      )}

      {/* ── Revenue mix + 30-day trend ──────────────────────────────────── */}
      <section className={styles.contentGrid_2_1}>
        <Panel
          eyebrow="Revenue"
          title="30-day trend"
          subtitle="Daily collected revenue"
        >
          {trend.isLoading ? (
            <div className={styles.chartSkeleton} />
          ) : !trendData.length ? (
            <div className={styles.emptyChart}>No revenue recorded in the last 30 days</div>
          ) : (
            <ResponsiveContainer width="100%" height={220}>
              <AreaChart data={trendData} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
                <defs>
                  <linearGradient id="revenueFill" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%"   stopColor="var(--color-primary)" stopOpacity={0.20} />
                    <stop offset="100%" stopColor="var(--color-primary)" stopOpacity={0.01} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="2 4" stroke="var(--color-border)" vertical={false} />
                <XAxis
                  dataKey="displayLabel"
                  interval={0}
                  tick={{ fontSize: 10, fill: 'var(--color-ink-4)' }}
                  tickLine={false}
                  axisLine={{ stroke: 'var(--color-border)' }}
                />
                <YAxis
                  tick={{ fontSize: 10, fill: 'var(--color-ink-4)' }}
                  tickFormatter={v => v >= 1000 ? `${(v / 1000).toFixed(0)}K` : String(v)}
                  width={40}
                  tickLine={false}
                  axisLine={false}
                />
                <Tooltip content={<ChartTip />} cursor={{ stroke: 'var(--color-primary)', strokeWidth: 1, strokeOpacity: 0.35 }} />
                <Area
                  type="monotone"
                  dataKey="revenue"
                  name="Revenue"
                  stroke="var(--color-primary)"
                  strokeWidth={2}
                  fill="url(#revenueFill)"
                  dot={false}
                  activeDot={{ r: 4, fill: 'var(--color-primary)', stroke: 'var(--color-surface)', strokeWidth: 2 }}
                />
              </AreaChart>
            </ResponsiveContainer>
          )}
        </Panel>

        <Panel eyebrow="Mix" title="Where revenue comes from" subtitle="Share by service type">
          {mixTop.length ? (
            <CompositionBar
              segments={mixTop}
              remainder={mixRest.length ? {
                name: `${mixRest.length} other${mixRest.length === 1 ? '' : 's'}`,
                display: `${mixRestPct.toFixed(0)}%`,
              } : undefined}
            />
          ) : (
            <div className={styles.emptyChart}>No revenue to break down yet</div>
          )}
        </Panel>
      </section>

      {/* ── Top services + today's flow ─────────────────────────────────── */}
      <section className={styles.contentGrid_2_1}>
        <Panel eyebrow="Services" title="Top revenue drivers" subtitle="Last 30 days">
          {!topSvcs.data?.length ? (
            <div className={styles.emptyChart}>No service revenue in the last 30 days</div>
          ) : (
            <ResponsiveContainer width="100%" height={240}>
              <BarChart
                data={topSvcs.data}
                layout="vertical"
                margin={{ top: 4, right: 24, left: 0, bottom: 0 }}
              >
                <CartesianGrid strokeDasharray="2 4" stroke="var(--color-border)" horizontal={false} />
                <XAxis
                  type="number"
                  tick={{ fontSize: 10, fill: 'var(--color-ink-4)' }}
                  tickFormatter={v => v >= 1000 ? `${(v / 1000).toFixed(0)}K` : String(v)}
                  tickLine={false}
                  axisLine={{ stroke: 'var(--color-border)' }}
                />
                <YAxis
                  type="category"
                  dataKey="name"
                  width={140}
                  tick={{ fontSize: 11, fill: 'var(--color-ink-2)' }}
                  tickFormatter={v => v.length > 20 ? v.slice(0, 20) + '…' : v}
                  tickLine={false}
                  axisLine={false}
                />
                <Tooltip content={<ChartTip />} cursor={{ fill: 'var(--color-surface-2)' }} />
                <Bar dataKey="revenue" name="Revenue" fill="var(--color-primary)" radius={[0, 5, 5, 0]} />
              </BarChart>
            </ResponsiveContainer>
          )}
        </Panel>

        <div className={styles.sideStack}>
          <Panel eyebrow="Operations" title="Today’s flow" subtitle="By appointment status">
            {!statuses.data?.length ? (
              <div className={styles.emptyChart}>Nothing booked today</div>
            ) : (
              <>
                <ResponsiveContainer width="100%" height={140}>
                  <PieChart>
                    <Pie
                      data={statuses.data}
                      dataKey="count"
                      cx="50%" cy="50%"
                      innerRadius={44}
                      outerRadius={66}
                      paddingAngle={2}
                      strokeWidth={0}
                    >
                      {statuses.data.map((s, i) => (
                        <Cell key={i} fill={statusColor(s.status)} />
                      ))}
                    </Pie>
                    <Tooltip
                      content={<ChartTip />}
                      formatter={(v, n) => [v, String(n).replace(/_/g, ' ')]}
                    />
                  </PieChart>
                </ResponsiveContainer>
                <div className={styles.legendList}>
                  {statuses.data.slice(0, 5).map(s => (
                    <div key={s.status} className={styles.legendRow}>
                      <span className={styles.legendDot} style={{ background: statusColor(s.status) }} />
                      <span className={styles.legendLabel}>
                        {s.status.replace(/_/g, ' ').toLowerCase()}
                      </span>
                      <span className={styles.legendValue}>{s.count}</span>
                    </div>
                  ))}
                </div>
              </>
            )}
          </Panel>

          <Panel eyebrow="Retention" title="Patient segments">
            {retention.data ? (
              <div className={styles.segmentList}>
                {([
                  { label: 'New this month',  value: retention.data.new_this_month, color: 'var(--color-primary)' },
                  { label: 'Returning (30d)', value: retention.data.returning,      color: 'var(--color-green)' },
                  { label: 'Lapsed (60d+)',   value: retention.data.lapsed,         color: 'var(--color-red)' },
                ] as const).map(seg => {
                  const total = retention.data!.new_this_month + retention.data!.returning + retention.data!.lapsed
                  const pct = total > 0 ? Math.round(seg.value / total * 100) : 0
                  return (
                    <div key={seg.label} className={styles.segmentRow}>
                      <div className={styles.segmentHeader}>
                        <span className={styles.segmentLabel}>{seg.label}</span>
                        <span className={styles.segmentValue}>
                          <strong>{seg.value}</strong>
                          <span className={styles.segmentPct}>{pct}%</span>
                        </span>
                      </div>
                      <div className={styles.segmentTrack}>
                        <div className={styles.segmentFill} style={{ width: `${pct}%`, background: seg.color }} />
                      </div>
                    </div>
                  )
                })}
              </div>
            ) : (
              <div className={styles.emptyChart}>No retention data yet</div>
            )}
          </Panel>
        </div>
      </section>

      {/* ── Doctor workload + quick actions ─────────────────────────────── */}
      <section className={styles.contentGrid_2_1}>
        <Panel
          eyebrow="Workload"
          title="Doctor workload"
          subtitle="Last 30 days · booked against completed"
        >
          {!doctors.data?.length ? (
            <div className={styles.emptyChart}>No appointments assigned in the last 30 days</div>
          ) : (
            <>
              <ResponsiveContainer width="100%" height={190}>
                <BarChart
                  data={doctors.data}
                  margin={{ top: 8, right: 8, left: 0, bottom: 24 }}
                  barCategoryGap="30%"
                >
                  <CartesianGrid strokeDasharray="2 4" stroke="var(--color-border)" vertical={false} />
                  <XAxis
                    dataKey="doctor_name"
                    tick={{ fontSize: 10, fill: 'var(--color-ink-4)' }}
                    angle={-20}
                    textAnchor="end"
                    interval={0}
                    tickFormatter={v => {
                      const parts = v.split(' ')
                      return parts.length > 1 ? `${parts[0][0]}. ${parts.slice(1).join(' ')}` : v
                    }}
                    tickLine={false}
                    axisLine={{ stroke: 'var(--color-border)' }}
                  />
                  <YAxis
                    tick={{ fontSize: 10, fill: 'var(--color-ink-4)' }}
                    tickLine={false}
                    axisLine={false}
                  />
                  <Tooltip content={<ChartTip />} cursor={{ fill: 'var(--color-surface-2)' }} />
                  <Bar dataKey="total"     name="Booked"    fill="var(--color-primary-md)" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="completed" name="Completed" fill="var(--color-primary)"    radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
              <div className={styles.legendBar}>
                <span className={styles.legendBarItem}>
                  <span className={styles.legendDot} style={{ background: 'var(--color-primary-md)' }} />
                  Booked
                </span>
                <span className={styles.legendBarItem}>
                  <span className={styles.legendDot} style={{ background: 'var(--color-primary)' }} />
                  Completed
                </span>
              </div>
            </>
          )}
        </Panel>

        <Panel eyebrow="Shortcuts" title="Jump to">
          <div className={styles.actionList}>
            {([
              { label: 'New appointment',  to: '/appointments', icon: <Calendar     size={14} strokeWidth={1.9} /> },
              { label: 'Register patient', to: '/patients',     icon: <Users        size={14} strokeWidth={1.9} /> },
              { label: 'POS checkout',     to: '/pos',          icon: <ShoppingCart size={14} strokeWidth={1.9} /> },
              { label: 'Clinical notes',   to: '/clinical',     icon: <Stethoscope  size={14} strokeWidth={1.9} /> },
              { label: 'Inventory alerts', to: '/inventory',    icon: <Archive      size={14} strokeWidth={1.9} /> },
              { label: 'Queue board',      to: '/queue',        icon: <Activity     size={14} strokeWidth={1.9} /> },
            ] as const).map(link => (
              <button
                key={link.to}
                onClick={() => navigate(link.to)}
                className={styles.actionRow}
              >
                <span className={styles.actionIcon}>{link.icon}</span>
                <span className={styles.actionLabel}>{link.label}</span>
                <ArrowRight size={13} className={styles.actionArrow} />
              </button>
            ))}
          </div>
        </Panel>
      </section>

      {/* ── CRM pipeline pulse (S17-B) ──────────────────────────────────── */}
      <section className={styles.contentGrid_2_1}>
        <Panel
          eyebrow="CRM"
          title="Lead pipeline"
          subtitle="This month · created through won"
        >
          {!crm.data ? (
            <div className={styles.emptyChart}>No leads recorded this month</div>
          ) : (
            <div className={styles.crmRow}>
              {([
                { label: 'Created',    value: crm.data.created_mtd },
                { label: 'Contacted',  value: crm.data.contacted_mtd },
                { label: 'Won',        value: crm.data.won_mtd },
                { label: 'Conversion', value: `${crm.data.conversion_pct}%` },
                { label: 'Unassigned', value: crm.data.unassigned_open, alert: crm.data.unassigned_open > 0 },
              ] as { label: string; value: number | string; alert?: boolean }[]).map(stat => (
                <div key={stat.label} className={styles.crmStat}>
                  <span className={`${styles.crmValue} ${stat.alert ? styles.crmValueAlert : ''}`}>
                    {stat.value}
                  </span>
                  <span className={styles.crmLabel}>{stat.label}</span>
                </div>
              ))}
            </div>
          )}
        </Panel>

        <Panel eyebrow="Team" title="Top agents" subtitle="Leads won this month">
          {!crm.data?.top_agents.length ? (
            <div className={styles.emptyChart}>No conversions yet this month</div>
          ) : (
            <div>
              {crm.data.top_agents.map((a, i) => (
                <div key={a.name} className={styles.agentRow}>
                  <span className={styles.agentRank}>{i + 1}</span>
                  <span className={styles.agentName}>{a.name}</span>
                  <span className={styles.agentWon}>{a.won}</span>
                </div>
              ))}
            </div>
          )}
        </Panel>
      </section>

      {/* S5 + S6 — Lead pipeline funnel + cost-per-lead, management roles only. */}
      {(user?.role === 'BRANCH_MGR' || user?.role === 'SUPER_ADMIN') && (
        <section className={styles.widgetRow}>
          <LeadPipelineTile />
          <CPLTile />
        </section>
      )}

      {/* S15.6 — Therapist self-view; all roles except SUPER_ADMIN. */}
      {user?.role && user.role !== 'SUPER_ADMIN' && (
        <section className={styles.widgetFull}>
          <MyEarningsWidget />
        </section>
      )}

      {/* S15.5 — Branch recommendation widget, managers only */}
      {(user?.role === 'BRANCH_MGR' || user?.role === 'SUPER_ADMIN') && user?.branch_id && (
        <section className={styles.widgetFull}>
          <BranchRecsWidget branchId={user.branch_id} />
        </section>
      )}
    </div>
  )
}

export default DashboardPage
