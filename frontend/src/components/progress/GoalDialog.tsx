/**
 * components/progress/GoalDialog.tsx — set or close a measurement goal.
 *
 * Two modes:
 *   • mode='set'    — create a new ACTIVE goal (no existing active goal)
 *   • mode='close'  — close the existing ACTIVE goal (ACHIEVED / ABANDONED)
 *
 * Stays small on purpose: weight is the only target we expose in v1
 * because that covers ~95% of goals at an aesthetic clinic. Additional
 * targets (waist_cm, body_fat_pct) can be added later without changing
 * the API shape (the backend accepts arbitrary keys in target_jsonb).
 *
 * The dialog uses native <dialog> for simplicity. shadcn/ui Dialog is
 * also available in the project if we need richer focus management
 * later; for v1 the native element gives us the right keyboard
 * behaviour out of the box.
 */
import { useEffect, useRef, useState } from 'react'
import { format, addMonths } from 'date-fns'
import { Loader2, Target, X } from 'lucide-react'

import {
  useSetGoal,
  useCloseGoal,
  type Goal,
} from '@/api/progress'
import { cn } from '@/lib/utils'

interface SetProps {
  mode:        'set'
  patientId:   string
  open:        boolean
  onClose:     () => void
  currentWeight?: number  // pre-fill baseline if known
}

interface CloseProps {
  mode:        'close'
  patientId:   string
  open:        boolean
  onClose:     () => void
  goal:        Goal
}

export function GoalDialog(props: SetProps | CloseProps) {
  const dialogRef = useRef<HTMLDialogElement>(null)

  useEffect(() => {
    const dlg = dialogRef.current
    if (!dlg) return
    if (props.open && !dlg.open) dlg.showModal()
    if (!props.open && dlg.open) dlg.close()
  }, [props.open])

  return (
    <dialog
      ref={dialogRef}
      onClose={props.onClose}
      onClick={e => {
        // Click on backdrop closes
        if (e.target === dialogRef.current) props.onClose()
      }}
      className="rounded-2xl border border-[var(--linen-300)] p-0 backdrop:bg-black/30 backdrop:backdrop-blur-sm w-[440px] max-w-[92vw]"
    >
      {props.mode === 'set'
        ? <SetGoalForm {...props} />
        : <CloseGoalForm {...props} />}
    </dialog>
  )
}

// ── Set goal ────────────────────────────────────────────────────────────────

function SetGoalForm({ patientId, onClose, currentWeight }: SetProps) {
  const [targetWeight, setTargetWeight] = useState('')
  const [targetDate,   setTargetDate]   = useState(
    format(addMonths(new Date(), 2), 'yyyy-MM-dd'),
  )
  const [description,  setDescription]  = useState('')

  const setGoal = useSetGoal(patientId)
  const canSubmit = !!targetWeight.trim() && !!targetDate

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!canSubmit) return
    const payload: Parameters<typeof setGoal.mutateAsync>[0] = {
      start_date:  format(new Date(), 'yyyy-MM-dd'),
      target_date: targetDate,
      target_jsonb: { weight_kg: Number(targetWeight) },
    }
    if (currentWeight !== undefined) {
      payload.baseline_jsonb = { weight_kg: currentWeight }
    }
    if (description.trim()) payload.description = description.trim()
    await setGoal.mutateAsync(payload)
    onClose()
  }

  return (
    <form onSubmit={submit} className="p-6">
      <DialogHeader icon={<Target className="w-4 h-4 text-[var(--gold-700)]" />}
                    title="Set measurement goal"
                    onClose={onClose} />

      <div className="space-y-4">
        <FieldGroup label="Target weight" hint="kg">
          <input
            type="number"
            step="0.1"
            min="20"
            max="500"
            value={targetWeight}
            onChange={e => setTargetWeight(e.target.value)}
            placeholder={currentWeight ? `e.g. ${(currentWeight - 5).toFixed(1)}` : 'e.g. 70.0'}
            className={INPUT_CLS + ' tabular-nums'}
            autoFocus
            required
          />
        </FieldGroup>

        <FieldGroup label="Target date">
          <input
            type="date"
            value={targetDate}
            min={format(new Date(), 'yyyy-MM-dd')}
            onChange={e => setTargetDate(e.target.value)}
            className={INPUT_CLS}
            required
          />
        </FieldGroup>

        <FieldGroup
          label="Description"
          hint="Why this goal — shown to the patient"
        >
          <input
            type="text"
            value={description}
            onChange={e => setDescription(e.target.value)}
            placeholder='e.g. "Bridal weight loss — wedding 12 Oct"'
            className={INPUT_CLS}
          />
        </FieldGroup>

        {currentWeight !== undefined && (
          <div className="text-[11px] text-[var(--ink-500)] bg-[var(--linen-50)] border border-[var(--linen-200)] rounded p-2">
            Baseline will be captured as today's reading: <strong>{currentWeight.toFixed(1)} kg</strong>.
          </div>
        )}
      </div>

      {setGoal.isError && (
        <div className="mt-4 text-xs text-red-700 bg-red-50 border border-red-200 rounded p-2">
          {(setGoal.error as Error)?.message ?? 'Could not create the goal.'}
        </div>
      )}

      <DialogFooter>
        <button type="button" onClick={onClose} className={BTN_GHOST}>Cancel</button>
        <button type="submit" disabled={!canSubmit || setGoal.isPending}
                className={cn(BTN_PRIMARY, !canSubmit && 'opacity-40')}>
          {setGoal.isPending && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
          Set goal
        </button>
      </DialogFooter>
    </form>
  )
}

// ── Close goal ──────────────────────────────────────────────────────────────

function CloseGoalForm({ patientId, goal, onClose }: CloseProps) {
  const [status, setStatus] = useState<'ACHIEVED' | 'ABANDONED'>('ACHIEVED')
  const [reason, setReason] = useState('')
  const closeGoal = useCloseGoal(patientId)

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    await closeGoal.mutateAsync({
      goalId: goal.id,
      status,
      reason: reason.trim() || undefined,
    })
    onClose()
  }

  return (
    <form onSubmit={submit} className="p-6">
      <DialogHeader icon={<Target className="w-4 h-4 text-[var(--ink-700)]" />}
                    title="Close goal" onClose={onClose} />

      <div className="space-y-4">
        <FieldGroup label="Outcome">
          <div className="inline-flex rounded-full border border-[var(--linen-300)] bg-[var(--linen-50)] p-0.5">
            {(['ACHIEVED', 'ABANDONED'] as const).map(s => (
              <button
                key={s}
                type="button"
                onClick={() => setStatus(s)}
                className={cn(
                  'px-3 py-1 text-xs rounded-full transition-all',
                  status === s
                    ? 'bg-[var(--ink-900)] text-[var(--linen-50)]'
                    : 'text-[var(--ink-600)] hover:text-[var(--ink-900)]',
                )}
              >
                {s === 'ACHIEVED' ? 'Achieved' : 'Abandoned'}
              </button>
            ))}
          </div>
        </FieldGroup>

        <FieldGroup label="Reason" hint="Optional, but useful for retro">
          <textarea
            value={reason}
            onChange={e => setReason(e.target.value)}
            rows={3}
            placeholder={
              status === 'ACHIEVED'
                ? 'e.g. "Hit target 2 weeks early after package boost"'
                : 'e.g. "Patient moved cities, treatment paused"'
            }
            className={INPUT_CLS + ' resize-none'}
          />
        </FieldGroup>
      </div>

      {closeGoal.isError && (
        <div className="mt-4 text-xs text-red-700 bg-red-50 border border-red-200 rounded p-2">
          {(closeGoal.error as Error)?.message ?? 'Could not close the goal.'}
        </div>
      )}

      <DialogFooter>
        <button type="button" onClick={onClose} className={BTN_GHOST}>Cancel</button>
        <button type="submit" disabled={closeGoal.isPending} className={BTN_PRIMARY}>
          {closeGoal.isPending && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
          Close as {status.toLowerCase()}
        </button>
      </DialogFooter>
    </form>
  )
}

// ── Dialog primitives ───────────────────────────────────────────────────────

function DialogHeader({
  icon, title, onClose,
}: {
  icon: React.ReactNode; title: string; onClose: () => void
}) {
  return (
    <div className="flex items-start justify-between mb-5">
      <div className="flex items-center gap-2">
        {icon}
        <h3 className="text-base font-medium tracking-tight text-[var(--ink-900)]">{title}</h3>
      </div>
      <button type="button" onClick={onClose}
              className="text-[var(--ink-400)] hover:text-[var(--ink-900)] transition-colors">
        <X className="w-4 h-4" />
      </button>
    </div>
  )
}

function DialogFooter({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex items-center justify-end gap-2 mt-6 pt-4 border-t border-[var(--linen-200)]">
      {children}
    </div>
  )
}

function FieldGroup({
  label, hint, children,
}: {
  label: string
  hint?: string
  children: React.ReactNode
}) {
  return (
    <div>
      <div className="flex items-baseline justify-between mb-1">
        <span className="text-[11px] uppercase tracking-wider text-[var(--ink-600)] font-medium">{label}</span>
        {hint && <span className="text-[11px] text-[var(--ink-400)]">{hint}</span>}
      </div>
      {children}
    </div>
  )
}

const INPUT_CLS =
  'w-full rounded-md border border-[var(--linen-300)] bg-white px-3 py-2 ' +
  'text-sm text-[var(--ink-900)] placeholder:text-[var(--ink-400)] ' +
  'focus:outline-none focus:border-[var(--ink-600)] transition-colors'

const BTN_PRIMARY =
  'inline-flex items-center gap-2 rounded-full bg-[var(--ink-900)] text-[var(--linen-50)] ' +
  'px-4 py-1.5 text-xs font-medium transition-opacity disabled:opacity-40 hover:opacity-90'

const BTN_GHOST =
  'inline-flex items-center gap-2 rounded-full px-4 py-1.5 text-xs font-medium ' +
  'text-[var(--ink-600)] hover:text-[var(--ink-900)] transition-colors'
