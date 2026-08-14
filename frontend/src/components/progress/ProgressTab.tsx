/**
 * components/progress/ProgressTab.tsx — orchestrator for Patient
 * Detail → Progress tab (S11).
 *
 * Lays out:
 *   • Top row: ProgressTimelineChart on the left, side rail with goal
 *     controls and a recent-readings list on the right.
 *   • Middle: MeasurementCard for entering a new reading.
 *   • Bottom: AlertsFeed scoped to this patient.
 *
 * This is the single import point PatientDetailPage uses — the tab
 * itself is self-contained and only needs (patientId, branchId).
 */
import { useState } from 'react'
import { format, parseISO } from 'date-fns'
import { Target, Plus, ChevronRight } from 'lucide-react'

import {
  useMeasurements,
  useTrend,
} from '@/api/progress'
import { AlertsFeed } from '@/components/progress/AlertsFeed'
import { GoalDialog } from '@/components/progress/GoalDialog'
import { MeasurementCard } from '@/components/progress/MeasurementCard'
import { ProgressTimelineChart } from '@/components/progress/ProgressTimelineChart'

interface Props {
  patientId: string
  branchId:  string
}

export function ProgressTab({ patientId, branchId }: Props) {
  const [goalDialog, setGoalDialog] = useState<'set' | 'close' | null>(null)

  // For the side rail
  const { data: measurements } = useMeasurements(patientId)
  const { data: trend }        = useTrend(patientId, 90)

  const activeGoal = trend?.active_goal ?? null
  const latestWeight = trend?.summary?.last_weight_kg ?? undefined

  return (
    <div className="space-y-5">
      {/* Chart + side rail */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <div className="lg:col-span-2">
          <ProgressTimelineChart patientId={patientId} />
        </div>
        <div className="space-y-5">
          <GoalRail
            hasActive={!!activeGoal}
            activeGoalDescription={activeGoal?.description}
            activeGoalTargetDate={activeGoal?.target_date}
            onSet={() => setGoalDialog('set')}
            onClose={() => setGoalDialog('close')}
          />
          <RecentReadingsRail
            measurements={measurements?.slice(0, 5)}
          />
        </div>
      </div>

      {/* Capture form */}
      <MeasurementCard patientId={patientId} />

      {/* Patient-scoped alerts */}
      <AlertsFeed
        branchId={branchId}
        patientId={patientId}
        emptyLabel="No open alerts for this patient."
      />

      {/* Dialogs */}
      {goalDialog === 'set' && (
        <GoalDialog
          mode="set"
          patientId={patientId}
          open
          onClose={() => setGoalDialog(null)}
          currentWeight={latestWeight ?? undefined}
        />
      )}
      {goalDialog === 'close' && activeGoal && (
        <GoalDialog
          mode="close"
          patientId={patientId}
          open
          onClose={() => setGoalDialog(null)}
          goal={activeGoal}
        />
      )}
    </div>
  )
}

// ── Side rail: goal status / controls ───────────────────────────────────────

function GoalRail({
  hasActive, activeGoalDescription, activeGoalTargetDate, onSet, onClose,
}: {
  hasActive: boolean
  activeGoalDescription?: string | null
  activeGoalTargetDate?: string
  onSet: () => void
  onClose: () => void
}) {
  return (
    <div
      className="rounded-2xl border border-[var(--linen-300)] bg-white p-5"
      style={{ boxShadow: 'var(--shadow-xs)' }}
    >
      <div className="flex items-center gap-1.5 text-[11px] uppercase tracking-wider text-[var(--ink-500)] mb-2.5">
        <Target className="w-3 h-3" />
        Goal
      </div>
      {hasActive ? (
        <>
          <div className="text-sm text-[var(--ink-900)] leading-snug mb-1">
            {activeGoalDescription || 'Active measurement goal'}
          </div>
          {activeGoalTargetDate && (
            <div className="text-[11px] text-[var(--ink-500)]">
              Target {format(parseISO(activeGoalTargetDate), 'd MMM yyyy')}
            </div>
          )}
          <button
            onClick={onClose}
            className="mt-3 inline-flex items-center gap-1 text-xs text-[var(--ink-600)] hover:text-[var(--ink-900)] transition-colors"
          >
            Close goal
            <ChevronRight className="w-3 h-3" />
          </button>
        </>
      ) : (
        <>
          <div className="text-xs text-[var(--ink-500)] mb-3 leading-relaxed">
            No active goal. Set one so the trend chart can overlay the
            target and the engine can detect goal-achieved.
          </div>
          <button
            onClick={onSet}
            className="inline-flex items-center gap-1.5 rounded-full bg-[var(--ink-900)] text-[var(--linen-50)] px-3 py-1 text-xs font-medium hover:opacity-90 transition-opacity"
          >
            <Plus className="w-3 h-3" />
            Set goal
          </button>
        </>
      )}
    </div>
  )
}

// ── Side rail: last 5 readings ──────────────────────────────────────────────

function RecentReadingsRail({
  measurements,
}: {
  measurements?: ReturnType<typeof useMeasurements>['data']
}) {
  return (
    <div
      className="rounded-2xl border border-[var(--linen-300)] bg-white p-5"
      style={{ boxShadow: 'var(--shadow-xs)' }}
    >
      <div className="text-[11px] uppercase tracking-wider text-[var(--ink-500)] mb-3">
        Recent readings
      </div>
      {!measurements || measurements.length === 0 ? (
        <div className="text-xs text-[var(--ink-500)] italic">
          No measurements yet.
        </div>
      ) : (
        <div className="space-y-2">
          {measurements.map(m => (
            <div key={m.id} className="flex items-baseline justify-between gap-2 text-sm">
              <div className="text-[12px] text-[var(--ink-600)] tabular-nums">
                {format(parseISO(m.measured_on), 'd MMM')}
              </div>
              <div className="text-[12px] text-[var(--ink-900)] tabular-nums">
                {m.weight_kg != null ? `${m.weight_kg.toFixed(1)} kg` : '—'}
                {m.bmi != null && (
                  <span className="ml-2 text-[var(--ink-500)]">
                    BMI {m.bmi.toFixed(1)}
                  </span>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
