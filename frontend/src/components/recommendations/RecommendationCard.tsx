/**
 * components/recommendations/RecommendationCard.tsx — one recommendation row.
 *
 * Renders:
 *   • Status + confidence badges (left)
 *   • Type label + reason (centre)
 *   • Score, snooze, dismiss actions (right)
 *   • CONVERTED outcome banner if applicable
 *   • Link to the recommended item (service or package) if item_id present
 *
 * Optimistic UX: clicking snooze/dismiss animates the card out
 * (opacity-0) immediately, the mutation runs in background. On error
 * the parent's invalidation will re-show the card.
 */
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { format, formatDistanceToNow, parseISO } from 'date-fns'
import {
  CheckCircle2, ChevronRight, Clock, ExternalLink,
  Hourglass, MoreHorizontal, Sparkles,
} from 'lucide-react'

import {
  CONFIDENCE_TONE,
  REC_TYPE_LABEL,
  STATUS_TONE,
  formatScore,
  type Recommendation,
} from '@/api/recommendations'
import { cn } from '@/lib/utils'

interface Props {
  rec:        Recommendation
  onSnooze:   (rec: Recommendation) => void
  onDismiss:  (rec: Recommendation) => void
  /** True when the parent is mid-mutation for this card — fades it out. */
  isExiting?: boolean
}

export function RecommendationCard({ rec, onSnooze, onDismiss, isExiting }: Props) {
  const [actionsOpen, setActionsOpen] = useState(false)
  const terminal = rec.status === 'DISMISSED' || rec.status === 'CONVERTED' || rec.status === 'EXPIRED'

  return (
    <div
      className={cn(
        'rounded-2xl border border-[var(--linen-300)] bg-white p-4 transition-opacity',
        isExiting && 'opacity-30 pointer-events-none',
      )}
      style={{ boxShadow: 'var(--shadow-xs)' }}
    >
      {/* Top row — badges + score */}
      <div className="flex items-center justify-between mb-2.5">
        <div className="flex items-center gap-2">
          {/* Status pill */}
          <span className={cn(
            'inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] uppercase tracking-wider font-medium',
            STATUS_TONE[rec.status],
          )}>
            {rec.status === 'SNOOZED' && <Clock className="w-2.5 h-2.5" />}
            {rec.status === 'CONVERTED' && <CheckCircle2 className="w-2.5 h-2.5" />}
            {rec.status === 'EXPIRED' && <Hourglass className="w-2.5 h-2.5" />}
            {rec.status}
          </span>
          {/* Confidence pill */}
          <span className={cn(
            'inline-flex items-center rounded-full border px-2 py-0.5 text-[10px] uppercase tracking-wider font-medium',
            CONFIDENCE_TONE[rec.confidence],
          )}>
            {rec.confidence}
          </span>
          {/* Source badge */}
          <span className="text-[10px] text-[var(--ink-500)] uppercase tracking-wider">
            {rec.source === 'HYBRID' ? 'Rule + CF' : rec.source === 'CF' ? 'Pattern match' : 'Rule'}
          </span>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-sm font-semibold tabular-nums text-[var(--ink-900)]">
            {formatScore(rec.score)}
          </span>
          {!terminal && (
            <div className="relative">
              <button
                onClick={() => setActionsOpen(v => !v)}
                className="w-7 h-7 rounded-full hover:bg-stone-100 flex items-center justify-center text-[var(--ink-500)] transition-colors"
                aria-label="More actions"
              >
                <MoreHorizontal className="w-4 h-4" />
              </button>
              {actionsOpen && (
                <>
                  {/* Click-outside catcher */}
                  <div
                    className="fixed inset-0 z-10"
                    onClick={() => setActionsOpen(false)}
                  />
                  <div className="absolute right-0 top-8 z-20 rounded-lg border border-[var(--linen-300)] bg-white py-1 min-w-[140px]"
                       style={{ boxShadow: 'var(--shadow-md)' }}>
                    <button
                      onClick={() => { setActionsOpen(false); onSnooze(rec) }}
                      className="w-full text-left px-3 py-1.5 text-xs text-[var(--ink-700)] hover:bg-stone-50 transition-colors"
                    >
                      Snooze…
                    </button>
                    <button
                      onClick={() => { setActionsOpen(false); onDismiss(rec) }}
                      className="w-full text-left px-3 py-1.5 text-xs text-red-600 hover:bg-red-50 transition-colors"
                    >
                      Dismiss…
                    </button>
                  </div>
                </>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Type label */}
      <div className="flex items-baseline gap-1.5 mb-1.5">
        <Sparkles className="w-3 h-3 text-[var(--gold-700)] flex-shrink-0 mt-0.5" />
        <span className="text-[11px] uppercase tracking-wider text-[var(--ink-600)] font-medium">
          {REC_TYPE_LABEL[rec.recommendation_type]}
        </span>
      </div>

      {/* Reason */}
      <div className="text-sm text-[var(--ink-800)] leading-relaxed mb-2">
        {rec.reason}
      </div>

      {/* Item link (if applicable) */}
      {rec.item_id && rec.item_kind && (
        <ItemLink itemId={rec.item_id} itemKind={rec.item_kind} />
      )}

      {/* Status-specific footer */}
      {rec.status === 'SNOOZED' && rec.snoozed_until && (
        <div className="mt-2 flex items-center gap-1.5 text-[11px] text-[var(--gold-700)]">
          <Clock className="w-3 h-3" />
          Resurfaces {formatDistanceToNow(parseISO(rec.snoozed_until), { addSuffix: true })}
        </div>
      )}
      {rec.status === 'CONVERTED' && rec.converted_at && (
        <div className="mt-2 rounded-md bg-emerald-50 border border-emerald-200 px-2 py-1.5 flex items-center justify-between gap-2 text-[11px]">
          <span className="text-emerald-800">
            <CheckCircle2 className="inline w-3 h-3 mr-1 -mt-0.5" />
            Converted {format(parseISO(rec.converted_at), 'd MMM yyyy')}
          </span>
          {rec.converted_invoice_id && (
            <Link
              to={`/invoices/${rec.converted_invoice_id}`}
              className="inline-flex items-center gap-0.5 text-emerald-700 hover:text-emerald-900 transition-colors"
            >
              View invoice
              <ExternalLink className="w-2.5 h-2.5" />
            </Link>
          )}
        </div>
      )}
      {rec.status === 'DISMISSED' && rec.dismissed_at && (
        <div className="mt-2 text-[11px] text-[var(--ink-500)] italic">
          Dismissed {formatDistanceToNow(parseISO(rec.dismissed_at), { addSuffix: true })}
        </div>
      )}
      {rec.status === 'EXPIRED' && (
        <div className="mt-2 text-[11px] text-[var(--ink-500)] italic">
          Expired without action
        </div>
      )}

      {/* Generated time stamp — always present, faint */}
      <div className="mt-2 text-[10px] text-[var(--ink-400)] tabular-nums">
        Generated {formatDistanceToNow(parseISO(rec.generated_at), { addSuffix: true })}
      </div>
    </div>
  )
}

function ItemLink({
  itemId, itemKind,
}: {
  itemId: string; itemKind: 'service' | 'package'
}) {
  const to = itemKind === 'package' ? `/packages/${itemId}` : `/services-catalog?service=${itemId}`
  const label = itemKind === 'package' ? 'View package' : 'View service'
  return (
    <Link
      to={to}
      className="inline-flex items-center gap-0.5 text-xs text-[var(--ink-600)] hover:text-[var(--ink-900)] transition-colors"
    >
      {label}
      <ChevronRight className="w-3 h-3" />
    </Link>
  )
}
