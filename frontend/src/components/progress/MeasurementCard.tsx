/**
 * components/progress/MeasurementCard.tsx — capture form for a new
 * progress measurement.
 *
 * Drops onto the Progress tab of the Patient Detail page. Inputs:
 *   • measured_on (date, defaults to today)
 *   • weight_kg, height_cm, body_fat_pct (optional numeric)
 *   • waist_cm, hip_cm, chest_cm (optional, into measurements_jsonb)
 *   • note (optional text)
 *
 * The backend requires at least ONE measurable value — the submit
 * button stays disabled until any field is non-empty. Source is hard-
 * coded to STAFF_ENTRY (the customer self-report flow ships in S11.5
 * with a separate form on the customer app).
 *
 * Submission optimistically clears the form so the next reading can be
 * entered quickly — useful at the front desk where multiple patients'
 * weights get captured in a row.
 */
import { useState } from 'react'
import { format } from 'date-fns'
import { Loader2, Save } from 'lucide-react'

import {
  useRecordMeasurement,
  type MeasurementCreatePayload,
} from '@/api/progress'

interface Props {
  patientId: string
}

interface FormState {
  measured_on: string
  weight_kg:   string
  height_cm:   string
  body_fat_pct: string
  waist_cm:    string
  hip_cm:      string
  chest_cm:    string
  note:        string
}

const EMPTY_FORM = (): FormState => ({
  measured_on:  format(new Date(), 'yyyy-MM-dd'),
  weight_kg:    '',
  height_cm:    '',
  body_fat_pct: '',
  waist_cm:     '',
  hip_cm:       '',
  chest_cm:     '',
  note:         '',
})

export function MeasurementCard({ patientId }: Props) {
  const [form, setForm] = useState<FormState>(EMPTY_FORM)
  const [justSaved, setJustSaved] = useState(false)
  const record = useRecordMeasurement(patientId)

  const set = <K extends keyof FormState>(k: K, v: FormState[K]) =>
    setForm(prev => ({ ...prev, [k]: v }))

  const hasMeasurableValue =
    !!form.weight_kg.trim() ||
    !!form.height_cm.trim() ||
    !!form.body_fat_pct.trim() ||
    !!form.waist_cm.trim() ||
    !!form.hip_cm.trim() ||
    !!form.chest_cm.trim()

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!hasMeasurableValue) return

    const payload: MeasurementCreatePayload = {
      measured_on: form.measured_on,
      source:      'STAFF_ENTRY',
    }
    if (form.weight_kg.trim())    payload.weight_kg    = Number(form.weight_kg)
    if (form.height_cm.trim())    payload.height_cm    = Number(form.height_cm)
    if (form.body_fat_pct.trim()) payload.body_fat_pct = Number(form.body_fat_pct)
    const tape: Record<string, number> = {}
    if (form.waist_cm.trim()) tape.waist_cm = Number(form.waist_cm)
    if (form.hip_cm.trim())   tape.hip_cm   = Number(form.hip_cm)
    if (form.chest_cm.trim()) tape.chest_cm = Number(form.chest_cm)
    if (Object.keys(tape).length) payload.measurements_jsonb = tape
    if (form.note.trim())         payload.note = form.note.trim()

    await record.mutateAsync(payload)
    setJustSaved(true)
    setForm(EMPTY_FORM())
    setTimeout(() => setJustSaved(false), 1800)
  }

  return (
    <form
      onSubmit={handleSubmit}
      className="rounded-2xl border border-[var(--linen-300)] bg-white p-5"
      style={{ boxShadow: 'var(--shadow-xs)' }}
    >
      <div className="flex items-baseline justify-between mb-4">
        <h3 className="text-sm font-medium tracking-tight text-[var(--ink-900)]">
          Capture measurement
        </h3>
        <span className="text-[11px] uppercase tracking-wider text-[var(--ink-500)]">
          Source · Staff entry
        </span>
      </div>

      {/* Row 1 — date */}
      <FieldRow>
        <Field label="Date">
          <input
            type="date"
            value={form.measured_on}
            onChange={e => set('measured_on', e.target.value)}
            max={format(new Date(), 'yyyy-MM-dd')}
            className={INPUT_CLS}
            required
          />
        </Field>
      </FieldRow>

      {/* Row 2 — anthropometrics */}
      <FieldRow>
        <Field label="Weight" unit="kg">
          <NumInput value={form.weight_kg} onChange={v => set('weight_kg', v)}
            placeholder="—" step="0.1" min="0" max="500" />
        </Field>
        <Field label="Height" unit="cm">
          <NumInput value={form.height_cm} onChange={v => set('height_cm', v)}
            placeholder="—" step="0.1" min="30" max="275" />
        </Field>
        <Field label="Body fat" unit="%">
          <NumInput value={form.body_fat_pct} onChange={v => set('body_fat_pct', v)}
            placeholder="—" step="0.1" min="0" max="80" />
        </Field>
      </FieldRow>

      {/* Row 3 — tape */}
      <FieldRow>
        <Field label="Waist" unit="cm">
          <NumInput value={form.waist_cm} onChange={v => set('waist_cm', v)}
            placeholder="—" step="0.1" />
        </Field>
        <Field label="Hip" unit="cm">
          <NumInput value={form.hip_cm} onChange={v => set('hip_cm', v)}
            placeholder="—" step="0.1" />
        </Field>
        <Field label="Chest" unit="cm">
          <NumInput value={form.chest_cm} onChange={v => set('chest_cm', v)}
            placeholder="—" step="0.1" />
        </Field>
      </FieldRow>

      {/* Row 4 — note */}
      <FieldRow>
        <Field label="Note (optional)">
          <input
            type="text"
            value={form.note}
            onChange={e => set('note', e.target.value)}
            placeholder='e.g. "wore shoes, deduct 0.5kg"'
            className={INPUT_CLS}
          />
        </Field>
      </FieldRow>

      {/* Submit */}
      <div className="flex items-center justify-between pt-4 border-t border-[var(--linen-200)]">
        <div className="text-[11px] text-[var(--ink-500)]">
          {hasMeasurableValue
            ? 'Will save and update the trend chart.'
            : 'Enter at least one measurement to save.'}
        </div>
        <button
          type="submit"
          disabled={!hasMeasurableValue || record.isPending}
          className="inline-flex items-center gap-2 rounded-full bg-[var(--ink-900)] text-[var(--linen-50)] px-4 py-1.5 text-xs font-medium transition-opacity disabled:opacity-40 hover:opacity-90"
        >
          {record.isPending ? (
            <Loader2 className="w-3.5 h-3.5 animate-spin" />
          ) : (
            <Save className="w-3.5 h-3.5" />
          )}
          {justSaved ? 'Saved' : 'Save reading'}
        </button>
      </div>

      {record.isError && (
        <div className="mt-3 text-xs text-red-700 bg-red-50 border border-red-200 rounded p-2">
          {(record.error as Error)?.message ?? 'Could not save the measurement.'}
        </div>
      )}
    </form>
  )
}

// ── Tiny styled helpers ─────────────────────────────────────────────────────

const INPUT_CLS =
  'w-full rounded-md border border-[var(--linen-300)] bg-white px-2.5 py-1.5 ' +
  'text-sm text-[var(--ink-900)] placeholder:text-[var(--ink-400)] ' +
  'focus:outline-none focus:border-[var(--ink-600)] transition-colors'

function FieldRow({ children }: { children: React.ReactNode }) {
  return <div className="flex gap-3 mb-3 last:mb-0">{children}</div>
}

function Field({
  label, unit, children,
}: {
  label: string
  unit?: string
  children: React.ReactNode
}) {
  return (
    <label className="flex-1 min-w-0">
      <span className="block text-[11px] uppercase tracking-wider text-[var(--ink-500)] mb-1">
        {label}
        {unit && <span className="ml-1 normal-case opacity-70">({unit})</span>}
      </span>
      {children}
    </label>
  )
}

function NumInput({
  value, onChange, ...rest
}: {
  value: string
  onChange: (v: string) => void
} & Omit<React.InputHTMLAttributes<HTMLInputElement>, 'value' | 'onChange'>) {
  return (
    <input
      type="number"
      inputMode="decimal"
      value={value}
      onChange={e => onChange(e.target.value)}
      className={INPUT_CLS + ' tabular-nums'}
      {...rest}
    />
  )
}
