/**
 * HgppStatements.tsx — the Payout Statement and Year Summary sheets.
 *
 * Statement: pick a month → every doctor's component breakdown side by
 * side (the sheet's exact layout). Year Summary: annual per-doctor
 * rollup + clinic economics with the Healthy / Watch / Tight status.
 */
import { useState } from 'react'
import { Loader2, Lock } from 'lucide-react'

import {
  formatINR,
  type HgppEarnings,
  useHgppStatement,
  useHgppYearSummary,
} from '@/api/hgpp'
import { HgppApiError } from './HgppApiError'
import { cn } from '@/lib/utils'

const COMPONENT_ROWS: Array<[keyof HgppEarnings, string]> = [
  ['base_salary', 'Base salary'],
  ['revenue_bonus', 'Revenue bonus (on collected)'],
  ['conversion_bonus', 'Conversion bonus'],
  ['package_incentive', 'Package incentive'],
  ['procedure_incentive', 'Procedure incentive'],
  ['repeat_incentive', 'Repeat patient incentive'],
  ['reviews_incentive', 'Reviews'],
  ['videos_incentive', 'Social / videos'],
  ['camps_incentive', 'Corporate camps'],
  ['quality_bonus', 'Quality bonus'],
]

const thisMonth = () => new Date().toISOString().slice(0, 7) + '-01'

// ── Payout Statement ────────────────────────────────────────────────────────

export function HgppStatementPanel({ branchId }: { branchId: string }) {
  const [month, setMonth] = useState(thisMonth())
  const { data, isLoading, isError, error } = useHgppStatement(branchId, month)

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-3">
        <label className="text-sm text-[var(--ink-500)]">Payout month</label>
        <input
          type="month"
          value={month.slice(0, 7)}
          onChange={e => setMonth(e.target.value + '-01')}
          className="rounded-md border border-stone-200 bg-white px-2.5 py-1.5 text-sm"
        />
        <span className="text-xs text-[var(--ink-500)]">
          Once a doctor's month is locked, this statement never changes.
        </span>
      </div>

      {isError && <HgppApiError error={error} what="payout statement" />}
      {isLoading && <Loader2 className="h-5 w-5 animate-spin text-stone-400" />}

      {data && (
        <div className="overflow-x-auto rounded-xl border border-stone-200 bg-white">
          <table className="w-full min-w-[520px] text-sm">
            <thead>
              <tr className="border-b border-stone-100 bg-stone-50">
                <th className="px-4 py-2.5 text-left text-[11px] font-medium uppercase tracking-wide text-[var(--ink-500)]">
                  Component
                </th>
                {data.doctors.map(d => (
                  <th key={d.staff_id}
                    className="px-4 py-2.5 text-right text-sm font-semibold text-stone-800">
                    <span className="inline-flex items-center gap-1.5">
                      {d.staff_name}
                      {d.status === 'LOCKED' && <Lock className="h-3.5 w-3.5 text-stone-400" />}
                    </span>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {COMPONENT_ROWS.map(([key, label]) => (
                <tr key={key} className="border-b border-stone-50">
                  <td className="px-4 py-1.5 text-stone-600">{label}</td>
                  {data.doctors.map(d => {
                    const v = parseFloat(d.earnings[key] ?? '0')
                    return (
                      <td key={d.staff_id}
                        className={cn('px-4 py-1.5 text-right tabular-nums',
                          v > 0 ? 'text-stone-800' : 'text-stone-300')}>
                        {formatINR(v)}
                      </td>
                    )
                  })}
                </tr>
              ))}
              <tr className="border-t border-stone-200 bg-emerald-50/50 font-semibold text-stone-900">
                <td className="px-4 py-2.5">TOTAL PAYOUT</td>
                {data.doctors.map(d => (
                  <td key={d.staff_id} className="px-4 py-2.5 text-right tabular-nums">
                    {formatINR(d.earnings.total_take_home)}
                  </td>
                ))}
              </tr>
            </tbody>
            <tfoot>
              <tr className="text-xs text-[var(--ink-500)]">
                <td className="px-4 py-2">This month — collected</td>
                {data.doctors.map(d => (
                  <td key={d.staff_id} className="px-4 py-2 text-right tabular-nums">
                    {formatINR(d.collected)}
                  </td>
                ))}
              </tr>
              <tr className="text-xs text-[var(--ink-500)]">
                <td className="px-4 py-2">Packages / procedures completed</td>
                {data.doctors.map(d => (
                  <td key={d.staff_id} className="px-4 py-2 text-right tabular-nums">
                    {d.packages_done} / {d.procedures_done}
                  </td>
                ))}
              </tr>
              <tr className="text-xs text-[var(--ink-500)]">
                <td className="px-4 py-2">Clinic (shared) collected</td>
                <td className="px-4 py-2 text-right tabular-nums"
                  colSpan={data.doctors.length}>
                  {formatINR(data.clinic_shared_collected)}
                </td>
              </tr>
            </tfoot>
          </table>
        </div>
      )}
    </div>
  )
}

// ── Year Summary ────────────────────────────────────────────────────────────

const STATUS_STYLES: Record<string, string> = {
  Healthy: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  Watch: 'bg-amber-50 text-amber-700 border-amber-200',
  Tight: 'bg-rose-50 text-rose-700 border-rose-200',
  'No revenue': 'bg-stone-50 text-stone-500 border-stone-200',
}

export function HgppYearSummaryPanel({ branchId, fyStart }: {
  branchId: string; fyStart: string
}) {
  const { data, isLoading, isError, error } = useHgppYearSummary(branchId, fyStart)

  if (isError) return <HgppApiError error={error} what="year summary" />
  if (isLoading || !data) {
    return <div className="p-6"><Loader2 className="h-5 w-5 animate-spin text-stone-400" /></div>
  }

  const costPct = data.doctor_cost_pct !== null
    ? `${(parseFloat(data.doctor_cost_pct) * 100).toFixed(1)}%` : '—'

  return (
    <div className="space-y-5">
      {/* Clinic economics */}
      <section className="rounded-xl border border-stone-200 bg-white p-5">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-semibold text-stone-800">Annual — clinic (cash basis)</h3>
          <span className={cn('rounded-full border px-3 py-1 text-xs font-medium',
            STATUS_STYLES[data.status] ?? STATUS_STYLES['No revenue'])}>
            {data.status}
          </span>
        </div>
        <dl className="mt-4 grid grid-cols-2 gap-x-6 gap-y-3 text-sm md:grid-cols-4">
          <Metric label="Attributed collected" value={formatINR(data.attributed_collected)} />
          <Metric label="Shared / passive collected" value={formatINR(data.shared_collected)} />
          <Metric label="Total clinic revenue" value={formatINR(data.clinic_revenue_collected)} />
          <Metric label="Total billed" value={formatINR(data.total_billed)} />
          <Metric label="Outstanding (billed − collected)" value={formatINR(data.outstanding)} />
          <Metric label="Combined doctor cost" value={formatINR(data.combined_doctor_cost)} />
          <Metric label="Revenue after doctors" value={formatINR(data.revenue_after_doctors)} />
          <Metric label="Doctor cost % of revenue" value={costPct} />
        </dl>
      </section>

      {/* Per doctor */}
      <section className="rounded-xl border border-stone-200 bg-white p-5">
        <h3 className="text-sm font-semibold text-stone-800">Annual — per doctor</h3>
        <table className="mt-3 w-full text-sm">
          <thead>
            <tr className="text-left text-[11px] uppercase tracking-wide text-[var(--ink-500)]">
              <th className="pb-2 font-medium">Doctor</th>
              <th className="pb-2 text-right font-medium">Collected</th>
              <th className="pb-2 text-right font-medium">Salary</th>
              <th className="pb-2 text-right font-medium">Incentive</th>
              <th className="pb-2 text-right font-medium">Take-home</th>
            </tr>
          </thead>
          <tbody>
            {data.per_doctor.map(d => (
              <tr key={d.staff_id} className="border-t border-stone-50">
                <td className="py-2 text-stone-800">{d.staff_name}</td>
                <td className="py-2 text-right tabular-nums">{formatINR(d.annual_collected)}</td>
                <td className="py-2 text-right tabular-nums">{formatINR(d.annual_salary)}</td>
                <td className="py-2 text-right tabular-nums text-emerald-700">{formatINR(d.annual_incentive)}</td>
                <td className="py-2 text-right font-medium tabular-nums">{formatINR(d.annual_take_home)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      {/* Month by month */}
      <section className="rounded-xl border border-stone-200 bg-white p-5">
        <h3 className="text-sm font-semibold text-stone-800">Month by month</h3>
        <table className="mt-3 w-full text-sm">
          <thead>
            <tr className="text-left text-[11px] uppercase tracking-wide text-[var(--ink-500)]">
              <th className="pb-2 font-medium">Month</th>
              <th className="pb-2 text-right font-medium">Clinic revenue</th>
              <th className="pb-2 text-right font-medium">Shared</th>
              <th className="pb-2 text-right font-medium">Doctor cost</th>
              <th className="pb-2 text-right font-medium">Cost %</th>
            </tr>
          </thead>
          <tbody>
            {data.monthly.map(m => (
              <tr key={m.month} className="border-t border-stone-50">
                <td className="py-1.5 text-stone-700">
                  {new Intl.DateTimeFormat('en-IN', { month: 'short', year: '2-digit' })
                    .format(new Date(m.month))}
                </td>
                <td className="py-1.5 text-right tabular-nums">{formatINR(m.clinic_revenue)}</td>
                <td className="py-1.5 text-right tabular-nums">{formatINR(m.shared_collected)}</td>
                <td className="py-1.5 text-right tabular-nums">{formatINR(m.doctor_cost)}</td>
                <td className="py-1.5 text-right tabular-nums">
                  {m.cost_pct !== null ? `${(parseFloat(m.cost_pct) * 100).toFixed(0)}%` : '—'}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  )
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-xs text-[var(--ink-500)]">{label}</dt>
      <dd className="mt-0.5 font-medium tabular-nums text-stone-800">{value}</dd>
    </div>
  )
}
