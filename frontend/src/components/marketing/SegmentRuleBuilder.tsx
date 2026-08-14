/**
 * SegmentRuleBuilder — S16.5.
 *
 * Visual editor for a segment's rule list. Field-aware: picking a field
 * restricts the operator dropdown to whatever the backend validates for
 * that field (mirrors marketing_segments.validate_rules).
 *
 * Why no live preview here
 * ------------------------
 * The preview (member count + sample) is owned by the SegmentEditPage
 * because preview requires the segment to be SAVED first (the API
 * route is /segments/{id}/preview). The builder fires an onChange
 * up to the page; the page handles the save+preview flow.
 */
import { Plus, X } from 'lucide-react'
import { useEffect, useState } from 'react'

import { usePreviewAdhocRules } from '@/api/marketing'
import type { SegmentField, SegmentOp, SegmentRule } from '@/api/marketing'

// Per-field operator whitelist, mirroring backend validate_rules.
const FIELD_OPS: Record<SegmentField, SegmentOp[]> = {
  lead_score:                    ['eq','neq','gt','lt','gte','lte','between'],
  last_appointment_days_ago:     ['eq','neq','gt','lt','gte','lte','between'],
  lifetime_spend:                ['eq','neq','gt','lt','gte','lte','between'],
  active_packages_count:         ['eq','neq','gt','lt','gte','lte','between'],
  sessions_remaining:            ['eq','neq','gt','lt','gte','lte','between'],
  birthday_window_days:          ['eq','neq','gt','lt','gte','lte','between'],
  patient_age:                   ['eq','neq','gt','lt','gte','lte','between'],
  patient_gender:                ['eq','neq','in'],
  service_category_history:      ['contains'],
  is_active:                     ['eq','neq'],
  marketing_whatsapp_opted_out:  ['eq','neq'],
  marketing_email_opted_out:     ['eq','neq'],
  marketing_sms_opted_out:       ['eq','neq'],
}

const FIELD_LABELS: Record<SegmentField, string> = {
  lead_score:                    'Lead score',
  last_appointment_days_ago:     'Days since last appointment',
  lifetime_spend:                'Lifetime spend (₹)',
  active_packages_count:         'Active packages',
  sessions_remaining:            'Sessions remaining',
  birthday_window_days:          'Days to/from birthday',
  patient_age:                   'Age (years)',
  patient_gender:                'Gender',
  service_category_history:      'Has tried category (any of)',
  is_active:                     'Is active patient',
  marketing_whatsapp_opted_out:  'Opted out of WhatsApp marketing',
  marketing_email_opted_out:     'Opted out of email marketing',
  marketing_sms_opted_out:       'Opted out of SMS marketing',
}

const OP_LABELS: Record<SegmentOp, string> = {
  eq: '=', neq: '≠', gt: '>', lt: '<', gte: '≥', lte: '≤',
  in: 'is one of', contains: 'is one of', between: 'between',
}

const FIELDS = Object.keys(FIELD_OPS) as SegmentField[]

// ─── Props ─────────────────────────────────────────────────────────────────

interface Props {
  rules:    SegmentRule[]
  onChange: (next: SegmentRule[]) => void
  // S16.6 — when provided, shows a live "N patients match" preview
  // that ticks as rules change. Optional so the builder can still be
  // used in non-branch contexts (none today, but keeps the component
  // composable).
  branchId?: string
}

export function SegmentRuleBuilder({ rules, onChange, branchId }: Props) {
  const updateRule = (idx: number, patch: Partial<SegmentRule>) => {
    const next = rules.slice()
    next[idx] = { ...next[idx], ...patch }
    onChange(next)
  }

  const addRule = () => {
    onChange([
      ...rules,
      { field: 'lead_score', op: 'gte', value: 80 },
    ])
  }

  const removeRule = (idx: number) =>
    onChange(rules.filter((_, i) => i !== idx))

  // Debounced live preview — the backend POST endpoint is cheap (count
  // + 10 sample), but firing on every keystroke would still spam.
  const debouncedRules = useDebounced(rules, 250)
  const preview = usePreviewAdhocRules(
    branchId ?? '',
    debouncedRules,
    { enabled: !!branchId },
  )

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      <div
        style={{
          display:        'flex',
          justifyContent: 'space-between',
          alignItems:     'center',
          gap:            10,
          flexWrap:       'wrap',
        }}
      >
        <div style={{ fontSize: 12, color: 'var(--ink-500)', lineHeight: 1.5 }}>
          Patients must match <strong>all</strong> rules below. Empty
          list matches every active patient in the branch.
        </div>
        {branchId && (
          <LivePreviewBadge
            count={preview.data?.member_count}
            isFetching={preview.isFetching}
            error={!!preview.error}
          />
        )}
      </div>

      {rules.length === 0 && (
        <div
          style={{
            padding:    '14px 16px',
            background: 'var(--linen-50)',
            border:     '1px dashed var(--color-border)',
            borderRadius: 'var(--radius-md)',
            fontSize:   13,
            color:      'var(--ink-500)',
          }}
        >
          No rules yet. Click <em>+ Add rule</em> to start.
        </div>
      )}

      {rules.map((rule, idx) => (
        <RuleRow
          key={idx}
          rule={rule}
          onChange={(patch) => updateRule(idx, patch)}
          onRemove={() => removeRule(idx)}
        />
      ))}

      <button
        type="button"
        onClick={addRule}
        style={{
          alignSelf:     'flex-start',
          background:    'transparent',
          border:        '1px dashed var(--color-border)',
          borderRadius:  'var(--radius-md)',
          padding:       '8px 14px',
          cursor:        'pointer',
          fontSize:      13,
          color:         'var(--color-primary-dk)',
          display:       'flex',
          alignItems:    'center',
          gap:           6,
          fontFamily:    'var(--font-sans)',
        }}
      >
        <Plus size={14} /> Add rule
      </button>
    </div>
  )
}

// ─── Single row ────────────────────────────────────────────────────────────

function RuleRow({
  rule, onChange, onRemove,
}: {
  rule:     SegmentRule
  onChange: (patch: Partial<SegmentRule>) => void
  onRemove: () => void
}) {
  const ops = FIELD_OPS[rule.field] ?? []

  // When the field changes, default the operator to one valid for the
  // new field — otherwise the user can end up with an invalid combo
  // that won't save.
  const onFieldChange = (field: SegmentField) => {
    const newOps = FIELD_OPS[field]
    const op     = newOps.includes(rule.op) ? rule.op : newOps[0]
    onChange({ field, op, value: defaultValueFor(field, op) })
  }

  const onOpChange = (op: SegmentOp) => {
    onChange({ op, value: defaultValueFor(rule.field, op) })
  }

  return (
    <div
      style={{
        display:        'flex',
        gap:            8,
        alignItems:     'center',
        background:     '#fff',
        border:         '1px solid var(--color-border)',
        borderRadius:   'var(--radius-md)',
        padding:        10,
        flexWrap:       'wrap',
      }}
    >
      <select
        value={rule.field}
        onChange={(e) => onFieldChange(e.target.value as SegmentField)}
        style={selectStyle}
      >
        {FIELDS.map((f) => (
          <option key={f} value={f}>{FIELD_LABELS[f]}</option>
        ))}
      </select>

      <select
        value={rule.op}
        onChange={(e) => onOpChange(e.target.value as SegmentOp)}
        style={selectStyle}
      >
        {ops.map((o) => (
          <option key={o} value={o}>{OP_LABELS[o]}</option>
        ))}
      </select>

      <ValueInput rule={rule} onChange={onChange} />

      <button
        type="button"
        onClick={onRemove}
        title="Remove this rule"
        aria-label="Remove this rule"
        style={{
          marginLeft:   'auto',
          background:   'transparent',
          border:       'none',
          color:        'var(--ink-500)',
          cursor:       'pointer',
          padding:      4,
        }}
      >
        <X size={16} />
      </button>
    </div>
  )
}

// ─── Value cell — depends on field + op ────────────────────────────────────

function ValueInput({
  rule, onChange,
}: {
  rule:     SegmentRule
  onChange: (patch: Partial<SegmentRule>) => void
}) {
  // Boolean fields → yes/no
  if (rule.field.includes('opted_out') || rule.field === 'is_active') {
    return (
      <select
        value={String(Boolean(rule.value))}
        onChange={(e) => onChange({ value: e.target.value === 'true' })}
        style={selectStyle}
      >
        <option value="true">Yes</option>
        <option value="false">No</option>
      </select>
    )
  }

  // Gender field
  if (rule.field === 'patient_gender') {
    if (rule.op === 'in') {
      return (
        <input
          type="text"
          value={Array.isArray(rule.value) ? rule.value.join(', ') : ''}
          placeholder="MALE, FEMALE"
          onChange={(e) =>
            onChange({ value: e.target.value.split(',').map((s) => s.trim()).filter(Boolean) })
          }
          style={inputStyle}
        />
      )
    }
    return (
      <select
        value={String(rule.value ?? '')}
        onChange={(e) => onChange({ value: e.target.value })}
        style={selectStyle}
      >
        <option value="">—</option>
        <option value="MALE">Male</option>
        <option value="FEMALE">Female</option>
        <option value="OTHER">Other</option>
        <option value="PREFER_NOT_TO_SAY">Prefer not to say</option>
      </select>
    )
  }

  // service_category_history → comma list
  if (rule.field === 'service_category_history') {
    return (
      <input
        type="text"
        value={Array.isArray(rule.value) ? rule.value.join(', ') : ''}
        placeholder="LASER, FACIAL"
        onChange={(e) =>
          onChange({ value: e.target.value.split(',').map((s) => s.trim()).filter(Boolean) })
        }
        style={inputStyle}
      />
    )
  }

  // between → two number inputs
  if (rule.op === 'between') {
    const v = Array.isArray(rule.value) ? rule.value : [0, 0]
    return (
      <span style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
        <input
          type="number"
          value={Number(v[0])}
          onChange={(e) => onChange({ value: [Number(e.target.value), Number(v[1])] })}
          style={{ ...inputStyle, width: 80 }}
        />
        <span style={{ color: 'var(--ink-500)', fontSize: 12 }}>and</span>
        <input
          type="number"
          value={Number(v[1])}
          onChange={(e) => onChange({ value: [Number(v[0]), Number(e.target.value)] })}
          style={{ ...inputStyle, width: 80 }}
        />
      </span>
    )
  }

  // Default — numeric input
  return (
    <input
      type="number"
      value={typeof rule.value === 'number' ? rule.value : Number(rule.value) || 0}
      onChange={(e) => onChange({ value: Number(e.target.value) })}
      style={{ ...inputStyle, width: 110 }}
    />
  )
}

function defaultValueFor(field: SegmentField, op: SegmentOp): unknown {
  if (field.includes('opted_out') || field === 'is_active') return false
  if (field === 'patient_gender') return op === 'in' ? [] : 'FEMALE'
  if (field === 'service_category_history') return []
  if (op === 'between') return [0, 0]
  return 0
}

const selectStyle: React.CSSProperties = {
  border:        '1px solid var(--color-border)',
  borderRadius:  'var(--radius-md)',
  padding:       '6px 10px',
  fontSize:      13,
  background:    '#fff',
  fontFamily:    'var(--font-sans)',
}

const inputStyle: React.CSSProperties = {
  border:        '1px solid var(--color-border)',
  borderRadius:  'var(--radius-md)',
  padding:       '6px 10px',
  fontSize:      13,
  background:    '#fff',
  fontFamily:    'var(--font-sans)',
}

// ─── S16.6 helpers ─────────────────────────────────────────────────────────

/** Debounce a value — returns the input value after `delay` ms of no change. */
function useDebounced<T>(value: T, delay: number): T {
  const [debounced, setDebounced] = useState(value)
  useEffect(() => {
    const t = window.setTimeout(() => setDebounced(value), delay)
    return () => window.clearTimeout(t)
  }, [value, delay])
  return debounced
}

function LivePreviewBadge({
  count, isFetching, error,
}: {
  count?:     number
  isFetching: boolean
  error:      boolean
}) {
  const label = error
    ? '— matches'
    : count === undefined
      ? (isFetching ? '…' : '—')
      : count === 1
        ? '1 patient'
        : `${count.toLocaleString()} patients`

  return (
    <span
      style={{
        display:        'inline-flex',
        alignItems:     'center',
        gap:            6,
        fontSize:       12,
        fontWeight:     500,
        background:     error ? '#fef3c7' : 'var(--color-primary-lt)',
        color:          error ? '#a16207' : 'var(--color-primary-dk)',
        padding:        '3px 10px',
        borderRadius:   12,
        whiteSpace:     'nowrap',
        opacity:        isFetching ? 0.7 : 1,
        transition:     'opacity 120ms ease',
      }}
      aria-live="polite"
    >
      <span
        aria-hidden
        style={{
          width:          6,
          height:         6,
          borderRadius:   3,
          background:     error ? '#a16207' : 'var(--color-primary)',
          flexShrink:     0,
        }}
      />
      {label} match
    </span>
  )
}
