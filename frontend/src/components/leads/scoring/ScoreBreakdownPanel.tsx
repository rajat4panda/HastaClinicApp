/**
 * components/leads/scoring/ScoreBreakdownPanel.tsx — "Why this score?"
 *
 * Renders the factor list returned by GET /leads/{id}/score grouped by
 * category, each line as "+5 Reached qualified" or "-15 No activity 30d"
 * with category subtotals. Includes a Recompute button.
 *
 * Sits in the right-hand rail of the Lead Detail page. The card matches
 * the editorial wellness style used by the patient detail panels.
 */
import { useState } from 'react'
import { RefreshCw, AlertCircle, Plus, Minus } from 'lucide-react'

import {
  CATEGORY_LABEL,
  prettyFactor,
  useLeadScore,
  useRecomputeScore,
  type FactorCategory,
  type ScoreFactor,
} from '@/api/leadScoring'
import { ScoreBadge } from '@/components/leads/scoring/ScoreBadge'
import { cn } from '@/lib/utils'

interface Props {
  leadId: string
}

const CATEGORY_ORDER: FactorCategory[] = [
  'override', 'recency', 'source', 'engagement', 'interest', 'penalty',
]

export function ScoreBreakdownPanel({ leadId }: Props) {
  const { data: score, isLoading, error } = useLeadScore(leadId)
  const recompute = useRecomputeScore(leadId)
  const [justRecomputed, setJustRecomputed] = useState(false)

  if (isLoading) {
    return (
      <div className="rounded-2xl border border-[var(--linen-300)] bg-white p-5 animate-pulse">
        <div className="h-4 w-32 bg-stone-200 rounded mb-3" />
        <div className="h-8 w-24 bg-stone-200 rounded mb-4" />
        <div className="space-y-2">
          {Array.from({ length: 5 }).map((_, i) => (
            <div key={i} className="h-3 w-full bg-stone-100 rounded" />
          ))}
        </div>
      </div>
    )
  }

  if (error || !score) {
    return (
      <div className="rounded-2xl border border-red-200 bg-red-50 p-5 flex items-start gap-3">
        <AlertCircle className="w-4 h-4 text-red-600 mt-0.5 flex-shrink-0" />
        <div className="text-sm text-red-700">
          Could not load score breakdown.
        </div>
      </div>
    )
  }

  // Group factors by category
  const byCategory = new Map<FactorCategory, ScoreFactor[]>()
  for (const f of score.factors) {
    const arr = byCategory.get(f.category) ?? []
    arr.push(f)
    byCategory.set(f.category, arr)
  }

  const handleRecompute = async () => {
    setJustRecomputed(false)
    await recompute.mutateAsync()
    setJustRecomputed(true)
    setTimeout(() => setJustRecomputed(false), 2000)
  }

  return (
    <div
      className="rounded-2xl border border-[var(--linen-300)] bg-white p-5"
      style={{ boxShadow: 'var(--shadow-xs)' }}
    >
      {/* Header: score + recompute */}
      <div className="flex items-start justify-between mb-4">
        <div>
          <div className="text-[11px] uppercase tracking-wider text-[var(--ink-500)] mb-1.5">
            Lead score
          </div>
          <ScoreBadge
            score={score.score}
            bucket={score.bucket}
            updatedAt={score.updated_at}
            size="lg"
          />
        </div>
        <button
          onClick={handleRecompute}
          disabled={recompute.isPending}
          className="inline-flex items-center gap-1.5 text-xs text-[var(--ink-600)] hover:text-[var(--ink-900)] transition-colors disabled:opacity-50"
          title="Force-recompute the score"
        >
          <RefreshCw
            className={cn('w-3.5 h-3.5', recompute.isPending && 'animate-spin')}
          />
          {justRecomputed ? 'Updated' : 'Recompute'}
        </button>
      </div>

      {/* Factor breakdown */}
      <div className="text-[11px] uppercase tracking-wider text-[var(--ink-500)] mb-2">
        Why this score
      </div>

      {score.factors.length === 0 && (
        <div className="text-sm text-[var(--ink-500)] italic">
          No contributing factors yet.
        </div>
      )}

      <div className="space-y-3">
        {CATEGORY_ORDER.map(cat => {
          const factors = byCategory.get(cat)
          if (!factors || factors.length === 0) return null
          const subtotal = factors.reduce((s, f) => s + f.points, 0)
          return (
            <div key={cat}>
              <div className="flex items-baseline justify-between mb-1">
                <span className="text-[11px] font-medium uppercase tracking-wider text-[var(--ink-600)]">
                  {CATEGORY_LABEL[cat]}
                </span>
                <span
                  className={cn(
                    'text-[11px] tabular-nums font-medium',
                    cat === 'penalty' ? 'text-red-700'
                      : cat === 'override' ? 'text-stone-500'
                      : 'text-[var(--ink-700)]',
                  )}
                >
                  {formatPoints(subtotal)}
                </span>
              </div>
              <div className="space-y-0.5">
                {factors.map(f => (
                  <FactorLine key={`${f.category}-${f.factor}`} factor={f} />
                ))}
              </div>
            </div>
          )
        })}
      </div>

      {/* Footnote — explains what determines an automatic recompute */}
      <div className="mt-4 pt-3 border-t border-[var(--linen-200)] text-[11px] text-[var(--ink-500)] leading-relaxed">
        Recomputes automatically on activity logs, stage changes, and the
        nightly decay sweep at 03:30 IST.
      </div>
    </div>
  )
}

function FactorLine({ factor }: { factor: ScoreFactor }) {
  const positive = factor.points > 0
  const negative = factor.points < 0
  return (
    <div className="flex items-center gap-2 text-[12.5px] text-[var(--ink-700)]">
      <span
        className={cn(
          'inline-flex items-center justify-center w-4 h-4 rounded-full',
          positive && 'bg-emerald-50 text-emerald-600',
          negative && 'bg-red-50 text-red-600',
          !positive && !negative && 'bg-stone-100 text-stone-400',
        )}
      >
        {positive && <Plus className="w-2.5 h-2.5" strokeWidth={3} />}
        {negative && <Minus className="w-2.5 h-2.5" strokeWidth={3} />}
      </span>
      <span className="flex-1 truncate">{prettyFactor(factor)}</span>
      <span className="text-[11px] tabular-nums text-[var(--ink-500)]">
        {formatPoints(factor.points)}
      </span>
    </div>
  )
}

function formatPoints(n: number): string {
  if (n > 0) return `+${n}`
  return `${n}`
}
