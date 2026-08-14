/**
 * components/recommendations/BranchRecsWidget.tsx — dashboard card.
 *
 * Shows up to 5 HIGH-confidence OPEN recs from the branch. Designed to
 * slot into the DashboardPage grid alongside the other Panel cards.
 *
 * Filtering: the backend `branch_summary` returns top 5 OPEN recs sorted
 * by score. We additionally filter to HIGH-confidence client-side. When
 * fewer than 5 HIGH recs exist, the widget honestly shows fewer rows
 * rather than padding with weaker recs.
 *
 * Each row is a clickable link to the patient detail page's
 * Recommendations tab. The widget header links to
 * /recommendations-performance for the conversion report + settings.
 */
import { Link, useNavigate } from 'react-router-dom'
import { ArrowRight, Sparkles } from 'lucide-react'

import {
  REC_TYPE_LABEL,
  formatScore,
  useBranchRecSummary,
  type Recommendation,
} from '@/api/recommendations'
import { cn } from '@/lib/utils'

interface Props {
  branchId: string
}

export function BranchRecsWidget({ branchId }: Props) {
  const navigate = useNavigate()
  const { data, isLoading, error } = useBranchRecSummary(branchId)

  const highRecs = (data?.top_recs ?? [])
    .filter(r => r.confidence === 'HIGH')
    .slice(0, 5)

  return (
    <div
      className="rounded-2xl border border-[var(--linen-300)] bg-white p-5"
      style={{ boxShadow: 'var(--shadow-xs)' }}
    >
      {/* Header */}
      <div className="flex items-baseline justify-between mb-3">
        <div>
          <div className="flex items-center gap-1.5 text-[11px] uppercase tracking-wider text-[var(--ink-500)] mb-0.5">
            <Sparkles className="w-3 h-3 text-[var(--gold-700)]" />
            Top recommendations
          </div>
          <div className="text-sm text-[var(--ink-700)]">
            High-confidence patient suggestions
          </div>
        </div>
        <button
          onClick={() => navigate('/recommendations-performance')}
          className="inline-flex items-center gap-0.5 text-[11px] text-[var(--ink-600)] hover:text-[var(--ink-900)] transition-colors"
        >
          View performance
          <ArrowRight className="w-3 h-3" />
        </button>
      </div>

      {/* Body */}
      {isLoading ? (
        <div className="space-y-2 animate-pulse">
          {Array.from({ length: 3 }).map((_, i) => (
            <div key={i} className="h-12 bg-stone-100 rounded-lg" />
          ))}
        </div>
      ) : error ? (
        <div className="text-xs text-[var(--ink-500)] italic py-2">
          Could not load recommendations.
        </div>
      ) : highRecs.length === 0 ? (
        <EmptyHighState
          openCount={data?.open_count ?? 0}
          highCount={data?.high_conf_count ?? 0}
        />
      ) : (
        <div className="space-y-1.5">
          {highRecs.map(rec => <RecRow key={rec.id} rec={rec} />)}
        </div>
      )}

      {/* KPI strip at the bottom */}
      {data && (
        <div className="mt-4 pt-3 border-t border-[var(--linen-200)] grid grid-cols-3 gap-2 text-center">
          <Kpi label="Open"    value={data.open_count} />
          <Kpi label="High"    value={data.high_conf_count} tone="emerald" />
          <Kpi label="Converted 30d" value={data.converted_30d} tone="emerald" />
        </div>
      )}
    </div>
  )
}

function RecRow({ rec }: { rec: Recommendation }) {
  return (
    <Link
      to={`/patients/${rec.patient_id}?tab=recommendations`}
      className="block rounded-lg border border-[var(--linen-200)] bg-[var(--linen-50)] hover:bg-white hover:border-[var(--linen-300)] transition-colors px-3 py-2"
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex-1 min-w-0">
          <div className="text-[10px] uppercase tracking-wider text-[var(--ink-500)] mb-0.5">
            {REC_TYPE_LABEL[rec.recommendation_type]}
          </div>
          <div className="text-xs text-[var(--ink-800)] truncate" title={rec.reason}>
            {rec.reason}
          </div>
        </div>
        <span className="text-xs font-semibold tabular-nums text-[var(--ink-900)] flex-shrink-0">
          {formatScore(rec.score)}
        </span>
      </div>
    </Link>
  )
}

function Kpi({
  label, value, tone,
}: {
  label: string; value: number; tone?: 'emerald'
}) {
  return (
    <div>
      <div className={cn(
        'text-lg font-semibold tabular-nums',
        tone === 'emerald' ? 'text-emerald-700' : 'text-[var(--ink-900)]',
      )}>
        {value}
      </div>
      <div className="text-[10px] uppercase tracking-wider text-[var(--ink-500)]">
        {label}
      </div>
    </div>
  )
}

function EmptyHighState({ openCount, highCount }: { openCount: number; highCount: number }) {
  if (openCount === 0) {
    return (
      <div className="text-xs text-[var(--ink-500)] italic py-3 leading-relaxed">
        No active recommendations. The engine runs nightly — check back tomorrow,
        or adjust the eligibility threshold under{' '}
        <Link to="/recommendations-performance" className="underline">
          recommendation performance
        </Link>.
      </div>
    )
  }
  // openCount > 0 but no HIGH-confidence ones — surface the open/high split
  return (
    <div className="text-xs text-[var(--ink-500)] italic py-3 leading-relaxed">
      {openCount} active {openCount === 1 ? 'recommendation' : 'recommendations'},
      none high-confidence yet ({highCount} high-confidence in this branch).
      The engine surfaces more here as patient data accumulates.
    </div>
  )
}
