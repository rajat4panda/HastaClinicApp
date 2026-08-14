/**
 * components/recommendations/RecActionDialogs.tsx — snooze + dismiss modals.
 *
 * Both use the native <dialog> element (same pattern as GoalDialog in S13).
 * Kept in one file because the shape is identical: header + body + footer,
 * single textfield or button group.
 */
import { useEffect, useRef, useState } from 'react'
import { Clock, Loader2, X } from 'lucide-react'

import {
  type Recommendation,
  useDismissRec,
  useSnoozeRec,
} from '@/api/recommendations'
import { cn } from '@/lib/utils'

// ─── Snooze ────────────────────────────────────────────────────────────────

const SNOOZE_OPTIONS = [
  { label: '7 days',  days: 7  },
  { label: '14 days', days: 14 },
  { label: '30 days', days: 30 },
  { label: '60 days', days: 60 },
] as const

export function SnoozeDialog({
  rec, patientId, open, onClose,
}: {
  rec:        Recommendation
  patientId:  string
  open:       boolean
  onClose:    () => void
}) {
  const [days, setDays] = useState<number>(14)
  const [note, setNote] = useState('')
  const snooze = useSnoozeRec(patientId)

  const dialogRef = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dlg = dialogRef.current
    if (!dlg) return
    if (open && !dlg.open) dlg.showModal()
    if (!open && dlg.open) dlg.close()
  }, [open])

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    await snooze.mutateAsync({
      rid:  rec.id,
      days,
      note: note.trim() || undefined,
    })
    onClose()
  }

  return (
    <dialog
      ref={dialogRef}
      onClose={onClose}
      onClick={e => { if (e.target === dialogRef.current) onClose() }}
      className="rounded-2xl border border-[var(--linen-300)] p-0 backdrop:bg-black/30 backdrop:backdrop-blur-sm w-[440px] max-w-[92vw]"
    >
      <form onSubmit={submit} className="p-6">
        <DialogHeader
          icon={<Clock className="w-4 h-4 text-[var(--gold-700)]" />}
          title="Snooze recommendation"
          onClose={onClose}
        />

        <div className="text-xs text-[var(--ink-500)] mb-4 leading-relaxed">
          The card will hide until the window expires, then automatically
          resurface in the list.
        </div>

        <FieldGroup label="Snooze for">
          <div className="inline-flex rounded-full border border-[var(--linen-300)] bg-[var(--linen-50)] p-0.5">
            {SNOOZE_OPTIONS.map(opt => (
              <button
                key={opt.days}
                type="button"
                onClick={() => setDays(opt.days)}
                className={cn(
                  'px-3 py-1 text-xs rounded-full transition-all',
                  days === opt.days
                    ? 'bg-[var(--ink-900)] text-[var(--linen-50)]'
                    : 'text-[var(--ink-600)] hover:text-[var(--ink-900)]',
                )}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </FieldGroup>

        <FieldGroup label="Note (optional)" hint="Why are you snoozing?">
          <input
            type="text"
            value={note}
            onChange={e => setNote(e.target.value)}
            placeholder='e.g. "patient on vacation"'
            className={INPUT_CLS}
            maxLength={200}
          />
        </FieldGroup>

        {snooze.isError && (
          <div className="mt-3 text-xs text-red-700 bg-red-50 border border-red-200 rounded p-2">
            {(snooze.error as Error)?.message ?? 'Could not snooze.'}
          </div>
        )}

        <DialogFooter>
          <button type="button" onClick={onClose} className={BTN_GHOST}>Cancel</button>
          <button type="submit" disabled={snooze.isPending} className={BTN_PRIMARY}>
            {snooze.isPending && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
            Snooze {days}d
          </button>
        </DialogFooter>
      </form>
    </dialog>
  )
}

// ─── Dismiss ───────────────────────────────────────────────────────────────

export function DismissDialog({
  rec, patientId, open, onClose,
}: {
  rec:        Recommendation
  patientId:  string
  open:       boolean
  onClose:    () => void
}) {
  const [reason, setReason] = useState('')
  const dismiss = useDismissRec(patientId)

  const dialogRef = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dlg = dialogRef.current
    if (!dlg) return
    if (open && !dlg.open) dlg.showModal()
    if (!open && dlg.open) dlg.close()
  }, [open])

  const canSubmit = reason.trim().length >= 3

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!canSubmit) return
    await dismiss.mutateAsync({ rid: rec.id, reason: reason.trim() })
    onClose()
  }

  return (
    <dialog
      ref={dialogRef}
      onClose={onClose}
      onClick={e => { if (e.target === dialogRef.current) onClose() }}
      className="rounded-2xl border border-[var(--linen-300)] p-0 backdrop:bg-black/30 backdrop:backdrop-blur-sm w-[460px] max-w-[92vw]"
    >
      <form onSubmit={submit} className="p-6">
        <DialogHeader
          icon={<X className="w-4 h-4 text-red-600" />}
          title="Dismiss recommendation"
          onClose={onClose}
        />

        <div className="text-xs text-[var(--ink-600)] mb-4 leading-relaxed">
          Dismissing hides this rec permanently for this patient. The
          engine won't re-generate it on the next sweep. Use{' '}
          <strong>Snooze</strong> if you want it back later.
        </div>

        <FieldGroup label="Why dismiss?" hint="Used for the audit log and rule tuning">
          <textarea
            value={reason}
            onChange={e => setReason(e.target.value)}
            placeholder='e.g. "patient already declined this package twice"'
            className={INPUT_CLS + ' resize-none'}
            rows={3}
            autoFocus
            required
            minLength={3}
            maxLength={500}
          />
        </FieldGroup>

        {dismiss.isError && (
          <div className="mt-3 text-xs text-red-700 bg-red-50 border border-red-200 rounded p-2">
            {(dismiss.error as Error)?.message ?? 'Could not dismiss.'}
          </div>
        )}

        <DialogFooter>
          <button type="button" onClick={onClose} className={BTN_GHOST}>Cancel</button>
          <button
            type="submit"
            disabled={!canSubmit || dismiss.isPending}
            className={cn(
              'inline-flex items-center gap-2 rounded-full bg-red-600 text-white',
              'px-4 py-1.5 text-xs font-medium transition-opacity disabled:opacity-40 hover:opacity-90',
            )}
          >
            {dismiss.isPending && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
            Dismiss
          </button>
        </DialogFooter>
      </form>
    </dialog>
  )
}

// ─── Dialog primitives ─────────────────────────────────────────────────────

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
}: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <div className="mb-4">
      <div className="flex items-baseline justify-between mb-1">
        <span className="text-[11px] uppercase tracking-wider text-[var(--ink-600)] font-medium">
          {label}
        </span>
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
