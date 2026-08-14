/**
 * pages/RecommendationsPerformancePage.tsx — engine analytics + settings.
 *
 * Branch Manager view. Two sections:
 *
 *   1. Conversion report — per-type table: generated / converted /
 *      conversion rate / avg days to convert. Date-window selector
 *      (30 / 60 / 90 / 180 days).
 *
 *   2. Eligibility settings — the per-branch toggle. Strict by default
 *      (min 5 appointments + require progress measurement). Loosening
 *      should be a deliberate decision; the panel makes that visible.
 *
 * Accessed via the dashboard widget's "View performance" link. No
 * sidebar entry to avoid bloat.
 */
import { useState } from 'react'
import { ArrowLeft, Loader2, Settings2, Sparkles, TrendingUp } from 'lucide-react'
import { Link } from 'react-router-dom'

import {
  REC_TYPE_LABEL,
  formatPct,
  useBranchRecSettings,
  useConversionReport,
  useUpdateSettings,
  type ConversionByTypeRow,
} from '@/api/recommendations'
import { useCurrentUser } from '@/hooks/useCurrentUser'
import { cn } from '@/lib/utils'

const PERIOD_OPTIONS = [
  { label: '30 days',  days: 30  },
  { label: '60 days',  days: 60  },
  { label: '90 days',  days: 90  },
  { label: '180 days', days: 180 },
] as const

export default function RecommendationsPerformancePage() {
  const { user } = useCurrentUser()
  const branchId = user?.branch_id ?? ''
  const [days, setDays] = useState<number>(90)

  if (!branchId) {
    return (
      <div className="px-6 py-6 text-sm text-[var(--ink-500)]">
        No branch selected.
      </div>
    )
  }

  return (
    <div className="px-6 py-6 space-y-5 max-w-[1100px]">
      {/* Header */}
      <div className="flex items-baseline justify-between">
        <div>
          <Link to="/" className="inline-flex items-center gap-1 text-[11px] text-[var(--ink-500)] hover:text-[var(--ink-700)] transition-colors mb-2">
            <ArrowLeft className="w-3 h-3" />
            Back to dashboard
          </Link>
          <h1 className="font-display font-semibold tracking-tight text-2xl text-stone-800">Recommendation performance</h1>
          <p className="mt-1 text-sm text-[var(--ink-500)]">
            Conversion analytics + per-branch engine settings.
          </p>
        </div>
      </div>

      <ConversionReportCard branchId={branchId} days={days} setDays={setDays} />
      <SettingsCard branchId={branchId} />
    </div>
  )
}

// ─── Conversion report ────────────────────────────────────────────────────

function ConversionReportCard({
  branchId, days, setDays,
}: {
  branchId: string; days: number; setDays: (n: number) => void
}) {
  const { data, isLoading } = useConversionReport(branchId, days)

  const totals = (data?.rows ?? []).reduce(
    (acc, r) => ({
      generated: acc.generated + r.generated_count,
      converted: acc.converted + r.converted_count,
    }),
    { generated: 0, converted: 0 },
  )
  const overallRate = totals.generated > 0
    ? (totals.converted / totals.generated) * 100
    : null

  return (
    <div
      className="rounded-2xl border border-[var(--linen-300)] bg-white p-5"
      style={{ boxShadow: 'var(--shadow-xs)' }}
    >
      {/* Header */}
      <div className="flex items-baseline justify-between mb-4">
        <div className="flex items-center gap-1.5">
          <TrendingUp className="w-3.5 h-3.5 text-[var(--ink-700)]" />
          <h3 className="text-sm font-medium tracking-tight text-[var(--ink-900)]">
            Conversion by recommendation type
          </h3>
        </div>
        <div className="inline-flex rounded-full border border-[var(--linen-300)] bg-[var(--linen-50)] p-0.5">
          {PERIOD_OPTIONS.map(opt => (
            <button
              key={opt.days}
              onClick={() => setDays(opt.days)}
              className={cn(
                'px-2.5 py-1 text-[11px] rounded-full transition-all',
                days === opt.days
                  ? 'bg-[var(--ink-900)] text-[var(--linen-50)]'
                  : 'text-[var(--ink-600)] hover:text-[var(--ink-900)]',
              )}
            >
              {opt.label}
            </button>
          ))}
        </div>
      </div>

      {/* Headline */}
      {!isLoading && data && (
        <div className="mb-4 grid grid-cols-3 gap-3">
          <Stat label="Generated"      value={totals.generated.toString()} />
          <Stat label="Converted"      value={totals.converted.toString()} tone="emerald" />
          <Stat
            label="Overall rate"
            value={overallRate != null ? `${overallRate.toFixed(1)}%` : '—'}
            tone="emerald"
          />
        </div>
      )}

      {/* Table */}
      {isLoading ? (
        <div className="space-y-2 animate-pulse">
          {Array.from({ length: 4 }).map((_, i) => (
            <div key={i} className="h-10 bg-stone-100 rounded" />
          ))}
        </div>
      ) : data?.rows && data.rows.length > 0 ? (
        <ConversionTable rows={data.rows} />
      ) : (
        <div className="text-xs text-[var(--ink-500)] italic py-4 text-center">
          No recommendations generated in this window.
        </div>
      )}
    </div>
  )
}

function ConversionTable({ rows }: { rows: ConversionByTypeRow[] }) {
  // Sort so the highest-volume types come first
  const sorted = [...rows].sort((a, b) => b.generated_count - a.generated_count)
  return (
    <div className="rounded-md border border-[var(--linen-300)] overflow-hidden">
      <table className="w-full text-sm">
        <thead>
          <tr className="bg-[var(--linen-100)] text-[10px] uppercase tracking-wider text-[var(--ink-500)]">
            <th className="text-left  py-2 px-3 font-medium">Type</th>
            <th className="text-right py-2 px-3 font-medium">Generated</th>
            <th className="text-right py-2 px-3 font-medium">Converted</th>
            <th className="text-right py-2 px-3 font-medium">Rate</th>
            <th className="text-right py-2 px-3 font-medium">Avg days</th>
          </tr>
        </thead>
        <tbody>
          {sorted.map(row => (
            <tr key={row.recommendation_type} className="border-t border-[var(--linen-200)]">
              <td className="py-2 px-3 text-[var(--ink-700)]">
                {REC_TYPE_LABEL[row.recommendation_type]}
              </td>
              <td className="py-2 px-3 text-right tabular-nums text-[var(--ink-900)]">
                {row.generated_count.toLocaleString()}
              </td>
              <td className="py-2 px-3 text-right tabular-nums text-emerald-700">
                {row.converted_count.toLocaleString()}
              </td>
              <td className="py-2 px-3 text-right tabular-nums text-[var(--ink-900)] font-medium">
                {formatPct(row.conversion_rate)}
              </td>
              <td className="py-2 px-3 text-right tabular-nums text-[var(--ink-500)]">
                {row.avg_days_to_convert ?? '—'}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Stat({
  label, value, tone,
}: {
  label: string; value: string; tone?: 'emerald'
}) {
  return (
    <div className="rounded-lg border border-[var(--linen-200)] bg-[var(--linen-50)] p-3">
      <div className="text-[10px] uppercase tracking-wider text-[var(--ink-500)] mb-1">
        {label}
      </div>
      <div className={cn(
        'text-xl font-semibold tabular-nums',
        tone === 'emerald' ? 'text-emerald-700' : 'text-[var(--ink-900)]',
      )}>
        {value}
      </div>
    </div>
  )
}

// ─── Settings ─────────────────────────────────────────────────────────────

function SettingsCard({ branchId }: { branchId: string }) {
  const { data: settings, isLoading } = useBranchRecSettings(branchId)
  const update = useUpdateSettings(branchId)

  const [minAppts, setMinAppts] = useState<string>('')
  const [requireProg, setRequireProg] = useState<boolean>(true)
  const [dirty, setDirty] = useState(false)

  // Sync from server when first loaded
  if (settings && !dirty && minAppts === '') {
    setMinAppts(String(settings.min_completed_appointments))
    setRequireProg(settings.require_progress_measurement)
  }

  const handleMinChange = (raw: string) => {
    setMinAppts(raw)
    setDirty(true)
  }
  const handleProgChange = (v: boolean) => {
    setRequireProg(v)
    setDirty(true)
  }

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault()
    const min = Number(minAppts)
    if (Number.isNaN(min) || min < 0 || min > 50) return
    await update.mutateAsync({
      min_completed_appointments:   min,
      require_progress_measurement: requireProg,
    })
    setDirty(false)
  }

  const isStrictDefault = minAppts === '5' && requireProg
  const isLoose = Number(minAppts) < 5 || !requireProg

  return (
    <form
      onSubmit={handleSave}
      className="rounded-2xl border border-[var(--linen-300)] bg-white p-5"
      style={{ boxShadow: 'var(--shadow-xs)' }}
    >
      <div className="flex items-baseline justify-between mb-4">
        <div className="flex items-center gap-1.5">
          <Settings2 className="w-3.5 h-3.5 text-[var(--ink-700)]" />
          <h3 className="text-sm font-medium tracking-tight text-[var(--ink-900)]">
            Engine eligibility
          </h3>
        </div>
        {settings && (
          <span className="text-[10px] uppercase tracking-wider text-[var(--ink-500)]">
            {isStrictDefault ? 'Strict (default)' : isLoose ? 'Loosened' : 'Tighter than default'}
          </span>
        )}
      </div>

      <p className="text-xs text-[var(--ink-600)] leading-relaxed mb-4">
        Controls which patients the engine generates recommendations for.
        Strict by default. Loosen if you have many new patients and want
        the engine to surface NEXT_PACKAGE / COMPLEMENTARY_SERVICE recs
        for them before they've built deep history.
      </p>

      {isLoading ? (
        <div className="h-20 bg-stone-100 rounded animate-pulse" />
      ) : (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 mb-4">
            <FieldGroup
              label="Minimum completed appointments"
              hint="0–50; default 5"
            >
              <input
                type="number"
                inputMode="numeric"
                min="0"
                max="50"
                value={minAppts}
                onChange={e => handleMinChange(e.target.value)}
                className="w-24 rounded-md border border-[var(--linen-300)] bg-white px-2.5 py-1.5 text-sm text-[var(--ink-900)] tabular-nums focus:outline-none focus:border-[var(--ink-600)] transition-colors"
              />
            </FieldGroup>
            <FieldGroup
              label="Require progress measurement"
              hint="At least one measurement on file"
            >
              <div className="inline-flex rounded-full border border-[var(--linen-300)] bg-[var(--linen-50)] p-0.5">
                <button
                  type="button"
                  onClick={() => handleProgChange(true)}
                  className={cn(
                    'px-3 py-1 text-xs rounded-full transition-all',
                    requireProg
                      ? 'bg-[var(--ink-900)] text-[var(--linen-50)]'
                      : 'text-[var(--ink-600)] hover:text-[var(--ink-900)]',
                  )}
                >
                  Required
                </button>
                <button
                  type="button"
                  onClick={() => handleProgChange(false)}
                  className={cn(
                    'px-3 py-1 text-xs rounded-full transition-all',
                    !requireProg
                      ? 'bg-[var(--ink-900)] text-[var(--linen-50)]'
                      : 'text-[var(--ink-600)] hover:text-[var(--ink-900)]',
                  )}
                >
                  Optional
                </button>
              </div>
            </FieldGroup>
          </div>

          {isLoose && (
            <div className="mb-4 rounded-md border border-amber-200 bg-amber-50 p-2.5 text-xs text-amber-800 flex items-start gap-2">
              <Sparkles className="w-3.5 h-3.5 mt-0.5 flex-shrink-0 text-amber-700" />
              <div className="leading-relaxed">
                You're below the default threshold. The engine will surface
                more recs, including some with weaker signals. Conversion
                rates may drop initially — watch the report above.
              </div>
            </div>
          )}

          {update.isError && (
            <div className="mb-4 text-xs text-red-700 bg-red-50 border border-red-200 rounded p-2">
              {(update.error as Error)?.message ?? 'Could not save settings.'}
            </div>
          )}

          <div className="flex items-center justify-end pt-3 border-t border-[var(--linen-200)]">
            <button
              type="submit"
              disabled={!dirty || update.isPending}
              className="inline-flex items-center gap-2 rounded-full bg-[var(--ink-900)] text-[var(--linen-50)] px-4 py-1.5 text-xs font-medium transition-opacity disabled:opacity-40 hover:opacity-90"
            >
              {update.isPending && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
              {dirty ? 'Save changes' : 'Saved'}
            </button>
          </div>
        </>
      )}
    </form>
  )
}

function FieldGroup({
  label, hint, children,
}: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <div>
      <div className="flex items-baseline justify-between mb-1.5">
        <span className="text-[11px] uppercase tracking-wider text-[var(--ink-600)] font-medium">
          {label}
        </span>
        {hint && <span className="text-[10px] text-[var(--ink-400)]">{hint}</span>}
      </div>
      {children}
    </div>
  )
}
