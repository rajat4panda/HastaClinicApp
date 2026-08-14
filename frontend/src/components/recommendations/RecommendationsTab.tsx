/**
 * components/recommendations/RecommendationsTab.tsx — Patient Detail tab.
 *
 * Layout:
 *   • Header with patient eligibility status + Recompute button
 *   • Active recommendations card list (OPEN + SNOOZED), sorted by score DESC
 *   • Collapsed history section (DISMISSED + EXPIRED + CONVERTED)
 *
 * Side effects on mount:
 *   • For each card visible, call POST /recommendations/{rid}/mark_shown
 *     (idempotent on the backend — first call stamps shown_at)
 *
 * Empty states:
 *   • No active recs → friendly empty state with explanation
 *   • Patient ineligible (recompute call returned 412) → eligibility
 *     reason surfaced, Recompute Force button offered
 */
import { useEffect, useState } from 'react'
import { AlertCircle, Loader2, RefreshCw, Sparkles } from 'lucide-react'
import type { AxiosError } from 'axios'

import {
  usePatientRecommendations,
  usePatientRecHistory,
  useMarkShown,
  useRecomputeRecs,
  type Recommendation,
} from '@/api/recommendations'
import { RecommendationCard } from '@/components/recommendations/RecommendationCard'
import { SnoozeDialog, DismissDialog } from '@/components/recommendations/RecActionDialogs'

interface Props {
  patientId: string
}

export function RecommendationsTab({ patientId }: Props) {
  const { data: active, isLoading } = usePatientRecommendations(patientId)
  const [historyOpen, setHistoryOpen] = useState(false)
  const { data: history } = usePatientRecHistory(patientId, historyOpen)

  const [snoozeTarget,  setSnoozeTarget]  = useState<Recommendation | null>(null)
  const [dismissTarget, setDismissTarget] = useState<Recommendation | null>(null)

  // Mark-shown side effect — fire for each OPEN rec the first time we see it.
  // We track ids we've already marked locally to avoid hammering the endpoint
  // (backend is idempotent but it's cheap to skip the network round trip).
  const markShown = useMarkShown()
  const [markedIds, setMarkedIds] = useState<Set<string>>(new Set())
  useEffect(() => {
    if (!active) return
    for (const rec of active) {
      if (rec.status !== 'OPEN') continue
      if (rec.shown_at) continue
      if (markedIds.has(rec.id)) continue
      markShown.mutate(rec.id)
      setMarkedIds(prev => new Set(prev).add(rec.id))
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active])

  return (
    <div className="space-y-5">
      <Header patientId={patientId} count={active?.length ?? 0} />

      {/* Active recommendations */}
      {isLoading ? (
        <div className="space-y-3">
          {Array.from({ length: 3 }).map((_, i) => (
            <div key={i} className="h-32 rounded-2xl bg-stone-100 animate-pulse" />
          ))}
        </div>
      ) : active && active.length > 0 ? (
        <div className="space-y-3">
          {active.map(rec => (
            <RecommendationCard
              key={rec.id}
              rec={rec}
              onSnooze={setSnoozeTarget}
              onDismiss={setDismissTarget}
            />
          ))}
        </div>
      ) : (
        <EmptyState />
      )}

      {/* History toggle */}
      <details
        open={historyOpen}
        onToggle={e => setHistoryOpen((e.currentTarget as HTMLDetailsElement).open)}
        className="rounded-2xl border border-[var(--linen-300)] bg-white p-4"
        style={{ boxShadow: 'var(--shadow-xs)' }}
      >
        <summary className="cursor-pointer text-sm font-medium text-[var(--ink-700)] hover:text-[var(--ink-900)] transition-colors flex items-center justify-between">
          <span>History (dismissed, converted, expired)</span>
          <span className="text-[11px] text-[var(--ink-500)] uppercase tracking-wider">
            {history ? `${historyTerminalCount(history)} entries` : ''}
          </span>
        </summary>
        {historyOpen && history && (
          <div className="mt-3 space-y-2">
            {history.filter(r => isTerminal(r.status)).length === 0 ? (
              <div className="text-xs text-[var(--ink-500)] italic py-2">
                No history yet.
              </div>
            ) : history
              .filter(r => isTerminal(r.status))
              .map(rec => (
                <RecommendationCard
                  key={rec.id}
                  rec={rec}
                  onSnooze={() => {}}      // no-ops for terminal states
                  onDismiss={() => {}}
                />
              ))}
          </div>
        )}
      </details>

      {/* Dialogs */}
      {snoozeTarget && (
        <SnoozeDialog
          rec={snoozeTarget}
          patientId={patientId}
          open
          onClose={() => setSnoozeTarget(null)}
        />
      )}
      {dismissTarget && (
        <DismissDialog
          rec={dismissTarget}
          patientId={patientId}
          open
          onClose={() => setDismissTarget(null)}
        />
      )}
    </div>
  )
}

// ─── Header with Recompute ──────────────────────────────────────────────────

function Header({ patientId, count }: { patientId: string; count: number }) {
  const recompute = useRecomputeRecs(patientId)
  const [showForce, setShowForce] = useState(false)

  const handleRecompute = async (force = false) => {
    try {
      await recompute.mutateAsync(force)
      setShowForce(false)
    } catch (err) {
      const ax = err as AxiosError<{ detail?: string }>
      // 412 Precondition Failed = ineligible
      if (ax.response?.status === 412) {
        setShowForce(true)
      }
    }
  }

  const errorDetail = (recompute.error as AxiosError<{ detail?: string }>)?.response?.data?.detail

  return (
    <div
      className="rounded-2xl border border-[var(--linen-300)] bg-white p-5"
      style={{ boxShadow: 'var(--shadow-xs)' }}
    >
      <div className="flex items-start justify-between mb-3">
        <div>
          <div className="flex items-center gap-1.5 text-[11px] uppercase tracking-wider text-[var(--ink-500)] mb-1">
            <Sparkles className="w-3 h-3 text-[var(--gold-700)]" />
            Recommendations
          </div>
          <div className="text-sm text-[var(--ink-700)]">
            {count > 0
              ? `${count} active suggestion${count === 1 ? '' : 's'} for this patient.`
              : 'No active suggestions for this patient.'}
          </div>
        </div>
        <button
          onClick={() => handleRecompute(false)}
          disabled={recompute.isPending}
          className="inline-flex items-center gap-1.5 rounded-full border border-[var(--linen-300)] bg-white px-3 py-1 text-xs text-[var(--ink-700)] hover:bg-stone-50 transition-colors disabled:opacity-50"
        >
          {recompute.isPending
            ? <Loader2 className="w-3 h-3 animate-spin" />
            : <RefreshCw className="w-3 h-3" />}
          Recompute
        </button>
      </div>

      {recompute.isError && errorDetail && (
        <div className="mt-2 rounded-md border border-amber-200 bg-amber-50 p-3 text-xs leading-relaxed">
          <div className="flex items-start gap-2">
            <AlertCircle className="w-3.5 h-3.5 text-amber-700 mt-0.5 flex-shrink-0" />
            <div className="flex-1">
              <div className="text-amber-900 font-medium mb-1">
                Patient does not meet eligibility threshold
              </div>
              <div className="text-amber-800 mb-2">
                {errorDetail}
              </div>
              {showForce && (
                <button
                  onClick={() => handleRecompute(true)}
                  disabled={recompute.isPending}
                  className="inline-flex items-center gap-1.5 rounded-full bg-amber-700 text-white px-3 py-1 text-xs hover:opacity-90 transition-opacity disabled:opacity-50"
                >
                  {recompute.isPending && <Loader2 className="w-3 h-3 animate-spin" />}
                  Recompute anyway
                </button>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

function EmptyState() {
  return (
    <div
      className="rounded-2xl border border-[var(--linen-300)] bg-white p-8 text-center"
      style={{ boxShadow: 'var(--shadow-xs)' }}
    >
      <Sparkles className="w-6 h-6 mx-auto mb-3 text-[var(--ink-300)]" />
      <div className="text-sm text-[var(--ink-700)] font-medium mb-1">
        No active recommendations
      </div>
      <div className="text-xs text-[var(--ink-500)] max-w-sm mx-auto leading-relaxed">
        The engine reviews this patient nightly. If nothing surfaces,
        it usually means the patient doesn't fit any current rule trigger.
        Try the Recompute button above to refresh.
      </div>
    </div>
  )
}

// ─── Helpers ───────────────────────────────────────────────────────────────

function isTerminal(s: Recommendation['status']): boolean {
  return s === 'DISMISSED' || s === 'EXPIRED' || s === 'CONVERTED'
}

function historyTerminalCount(history: Recommendation[]): number {
  return history.filter(r => isTerminal(r.status)).length
}
