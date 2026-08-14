/**
 * CampaignStepBuilder — S16.5.
 *
 * Editor for a campaign's `steps[]` array. Backend validates:
 *   * step 0 must have delay_hours = 0
 *   * step_index values must be 0..N-1 contiguous
 *   * up to 5 steps, up to 4 variants per step, variant_ids unique
 *
 * We rebuild the indices on every change so the user can drop a step
 * from the middle and the rest renumber automatically.
 */
import { ArrowDown, ArrowUp, ChevronDown, ChevronUp, GripVertical, Plus, X } from 'lucide-react'
import { useState } from 'react'

import type {
  CampaignChannel, CampaignStep, CampaignStepVariant, MarketingTemplate,
} from '@/api/marketing'

interface Props {
  steps:     CampaignStep[]
  templates: MarketingTemplate[]
  onChange:  (next: CampaignStep[]) => void
}

const MAX_STEPS    = 5
const MAX_VARIANTS = 4

export function CampaignStepBuilder({ steps, templates, onChange }: Props) {
  // S16.6 — drag state. dragIdx tracks the step being lifted; overIdx
  // tracks where it would drop. We render a thin "drop indicator" line
  // above the over-row to make the target obvious.
  const [dragIdx, setDragIdx] = useState<number | null>(null)
  const [overIdx, setOverIdx] = useState<number | null>(null)

  const updateStep = (idx: number, patch: Partial<CampaignStep>) => {
    const next = steps.slice()
    next[idx]  = { ...next[idx], ...patch }
    onChange(next)
  }

  const removeStep = (idx: number) => {
    const next = steps
      .filter((_, i) => i !== idx)
      .map((s, i) => ({ ...s, step_index: i,
                        // After removal step 0 must have delay 0
                        delay_hours: i === 0 ? 0 : s.delay_hours }))
    onChange(next)
  }

  /** Move step `from` → `to`, renumbering step_index and enforcing the
   *  step-0-must-have-delay-0 rule. No-op when from === to. */
  const reorderStep = (from: number, to: number) => {
    if (from === to || from < 0 || to < 0 || from >= steps.length || to >= steps.length) {
      return
    }
    const next = steps.slice()
    const [moved] = next.splice(from, 1)
    next.splice(to, 0, moved)
    onChange(next.map((s, i) => ({
      ...s,
      step_index:  i,
      delay_hours: i === 0 ? 0 : s.delay_hours,
    })))
  }

  const addStep = () => {
    if (steps.length >= MAX_STEPS) return
    const idx = steps.length
    onChange([
      ...steps,
      {
        step_index:      idx,
        delay_hours:     idx === 0 ? 0 : 72,
        channel:         'whatsapp',
        variants:        [{ variant_id: '_', template_key: templates[0]?.key ?? '' }],
        skip_if_engaged: idx > 0,
        sms_fallback:    false,
      },
    ])
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      {steps.length === 0 && (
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
          No steps yet. Every campaign needs at least one step.
        </div>
      )}

      {steps.map((step, idx) => (
        <div
          key={idx}
          draggable
          onDragStart={(e) => {
            setDragIdx(idx)
            e.dataTransfer.effectAllowed = 'move'
            // Some browsers require data to start a drag at all
            e.dataTransfer.setData('text/plain', String(idx))
          }}
          onDragOver={(e) => {
            if (dragIdx === null || dragIdx === idx) return
            e.preventDefault()
            e.dataTransfer.dropEffect = 'move'
            setOverIdx(idx)
          }}
          onDragLeave={() => {
            if (overIdx === idx) setOverIdx(null)
          }}
          onDrop={(e) => {
            e.preventDefault()
            if (dragIdx !== null) reorderStep(dragIdx, idx)
            setDragIdx(null)
            setOverIdx(null)
          }}
          onDragEnd={() => {
            setDragIdx(null)
            setOverIdx(null)
          }}
          style={{
            position:     'relative',
            opacity:      dragIdx === idx ? 0.45 : 1,
            transition:   'opacity 120ms ease',
          }}
        >
          {overIdx === idx && dragIdx !== null && dragIdx !== idx && (
            <div
              aria-hidden
              style={{
                position:     'absolute',
                top:          -8,
                left:         0,
                right:        0,
                height:       2,
                background:   'var(--color-primary)',
                borderRadius: 1,
              }}
            />
          )}
          <StepCard
            step={step}
            stepIndex={idx}
            isFirst={idx === 0}
            templates={templates}
            onChange={(patch) => updateStep(idx, patch)}
            onRemove={() => removeStep(idx)}
            onMoveUp={idx > 0 ? () => reorderStep(idx, idx - 1) : undefined}
            onMoveDown={idx < steps.length - 1 ? () => reorderStep(idx, idx + 1) : undefined}
          />
        </div>
      ))}

      {steps.length < MAX_STEPS && (
        <button
          type="button"
          onClick={addStep}
          style={{
            alignSelf:    'flex-start',
            background:   'transparent',
            border:       '1px dashed var(--color-border)',
            borderRadius: 'var(--radius-md)',
            padding:      '10px 16px',
            cursor:       'pointer',
            fontSize:     13,
            color:        'var(--color-primary-dk)',
            display:      'flex',
            alignItems:   'center',
            gap:          6,
            fontFamily:   'var(--font-sans)',
          }}
        >
          <Plus size={14} /> Add step ({steps.length} / {MAX_STEPS})
        </button>
      )}
    </div>
  )
}

// ─── Single step ───────────────────────────────────────────────────────────

function StepCard({
  step, stepIndex, isFirst, templates, onChange, onRemove, onMoveUp, onMoveDown,
}: {
  step:        CampaignStep
  stepIndex:   number
  isFirst:     boolean
  templates:   MarketingTemplate[]
  onChange:    (patch: Partial<CampaignStep>) => void
  onRemove:    () => void
  // S16.6 — keyboard-accessible reorder (drag uses HTML5 native which
  // isn't keyboard-driven). Undefined when at the bounds.
  onMoveUp?:   () => void
  onMoveDown?: () => void
}) {
  const [open, setOpen] = useState(true)

  const channelTemplates = templates.filter(
    (t) => t.channels.includes(step.channel),
  )

  const updateVariant = (vIdx: number, patch: Partial<CampaignStepVariant>) => {
    const next = step.variants.slice()
    next[vIdx] = { ...next[vIdx], ...patch }
    onChange({ variants: next })
  }

  const addVariant = () => {
    if (step.variants.length >= MAX_VARIANTS) return
    const existingIds = new Set(step.variants.map((v) => v.variant_id))
    // Find next free letter
    const letters = ['A', 'B', 'C', 'D', 'E']
    const nextId  = letters.find((l) => !existingIds.has(l)) ?? `V${step.variants.length}`
    onChange({
      variants: [
        ...step.variants,
        { variant_id: nextId, template_key: channelTemplates[0]?.key ?? '', weight: 1 },
      ],
    })
  }

  const removeVariant = (vIdx: number) => {
    if (step.variants.length <= 1) return
    onChange({ variants: step.variants.filter((_, i) => i !== vIdx) })
  }

  return (
    <div
      style={{
        background:   '#fff',
        border:       '1px solid var(--color-border)',
        borderRadius: 'var(--radius-lg)',
        boxShadow:    'var(--shadow-card)',
        overflow:     'hidden',
      }}
    >
      {/* Header */}
      <div
        style={{
          padding:      '12px 16px',
          background:   'var(--linen-50)',
          borderBottom: open ? '1px solid var(--color-border)' : 'none',
          display:      'flex',
          alignItems:   'center',
          gap:          8,
        }}
      >
        {/* S16.6 — drag handle. The parent div is `draggable`, so the
            handle is mostly a visual affordance; cursor changes here
            to make it obvious where to grab. */}
        <span
          aria-hidden
          title="Drag to reorder"
          style={{
            display:    'inline-flex',
            alignItems: 'center',
            color:      'var(--ink-500)',
            cursor:     'grab',
            padding:    2,
          }}
        >
          <GripVertical size={14} />
        </span>
        <button
          type="button"
          onClick={() => setOpen(!open)}
          aria-label={open ? 'Collapse step' : 'Expand step'}
          style={{
            background: 'transparent',
            border:     'none',
            cursor:     'pointer',
            padding:    2,
            color:      'var(--ink-600)',
          }}
        >
          {open ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
        </button>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ fontWeight: 600, fontSize: 14 }}>
            Step {stepIndex + 1}
            {step.variants.length > 1 && (
              <span
                style={{
                  marginLeft:   8,
                  fontSize:     11,
                  fontWeight:   500,
                  background:   'var(--color-primary-lt)',
                  color:        'var(--color-primary-dk)',
                  padding:      '2px 6px',
                  borderRadius: 4,
                }}
              >
                A/B · {step.variants.length} variants
              </span>
            )}
          </div>
          <div style={{ fontSize: 12, color: 'var(--ink-500)', marginTop: 2 }}>
            {step.channel.toUpperCase()} · delay {step.delay_hours}h
            {step.skip_if_engaged && ' · skips if engaged'}
            {step.sms_fallback && step.channel === 'whatsapp' && ' · SMS fallback'}
          </div>
        </div>
        {/* S16.6 — keyboard-driven reorder buttons. Disabled at bounds. */}
        <button
          type="button"
          onClick={onMoveUp}
          disabled={!onMoveUp}
          aria-label="Move step up"
          style={{
            background: 'transparent',
            border:     'none',
            color:      onMoveUp ? 'var(--ink-500)' : 'var(--color-border)',
            cursor:     onMoveUp ? 'pointer' : 'default',
            padding:    4,
          }}
        >
          <ArrowUp size={14} />
        </button>
        <button
          type="button"
          onClick={onMoveDown}
          disabled={!onMoveDown}
          aria-label="Move step down"
          style={{
            background: 'transparent',
            border:     'none',
            color:      onMoveDown ? 'var(--ink-500)' : 'var(--color-border)',
            cursor:     onMoveDown ? 'pointer' : 'default',
            padding:    4,
          }}
        >
          <ArrowDown size={14} />
        </button>
        <button
          type="button"
          onClick={onRemove}
          aria-label="Remove step"
          style={{
            background: 'transparent',
            border:     'none',
            color:      'var(--ink-500)',
            cursor:     'pointer',
            padding:    4,
          }}
        >
          <X size={16} />
        </button>
      </div>

      {/* Body */}
      {open && (
        <div style={{ padding: 16, display: 'flex', flexDirection: 'column', gap: 14 }}>
          <FieldRow label="Channel">
            <select
              value={step.channel}
              onChange={(e) => {
                const ch = e.target.value as CampaignChannel
                // Reset template choice when channel changes — old template
                // may not support the new channel.
                const newTemplates = templates.filter((t) => t.channels.includes(ch))
                const fallbackKey  = newTemplates[0]?.key ?? ''
                onChange({
                  channel:  ch,
                  variants: step.variants.map((v) => ({
                    ...v,
                    template_key: newTemplates.some((t) => t.key === v.template_key)
                      ? v.template_key
                      : fallbackKey,
                  })),
                })
              }}
              style={selectStyle}
            >
              <option value="whatsapp">WhatsApp</option>
              <option value="email">Email</option>
              <option value="sms">SMS</option>
            </select>
          </FieldRow>

          <FieldRow label="Delay before this step">
            <input
              type="number"
              min={0}
              max={24 * 60}
              disabled={isFirst}
              value={step.delay_hours}
              onChange={(e) => onChange({ delay_hours: Number(e.target.value) })}
              style={{ ...inputStyle, width: 100 }}
            />
            <span style={{ fontSize: 12, color: 'var(--ink-500)', marginLeft: 6 }}>
              hours{isFirst && ' (step 1 fires immediately)'}
            </span>
          </FieldRow>

          {!isFirst && (
            <FieldRow label="Skip if previous step engaged">
              <Switch
                value={step.skip_if_engaged ?? false}
                onChange={(v) => onChange({ skip_if_engaged: v })}
              />
              <span style={{ fontSize: 12, color: 'var(--ink-500)', marginLeft: 8 }}>
                Don't send if the patient read or replied to the previous step
              </span>
            </FieldRow>
          )}

          {step.channel === 'whatsapp' && (
            <FieldRow label="Fall back to SMS on WhatsApp failure">
              <Switch
                value={step.sms_fallback ?? false}
                onChange={(v) => onChange({ sms_fallback: v })}
              />
              <span style={{ fontSize: 12, color: 'var(--ink-500)', marginLeft: 8 }}>
                Retry via SMS if WhatsApp couldn't deliver
              </span>
            </FieldRow>
          )}

          {/* Variants */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8, marginTop: 4 }}>
            <div style={{ fontSize: 12, fontWeight: 600, color: 'var(--ink-700)' }}>
              Templates{step.variants.length > 1 && ' (A/B variants)'}
            </div>
            {step.variants.map((v, vIdx) => (
              <VariantRow
                key={vIdx}
                variant={v}
                showVariantId={step.variants.length > 1}
                templates={channelTemplates}
                onChange={(patch) => updateVariant(vIdx, patch)}
                onRemove={
                  step.variants.length > 1 ? () => removeVariant(vIdx) : undefined
                }
              />
            ))}
            {step.variants.length < MAX_VARIANTS && (
              <button
                type="button"
                onClick={addVariant}
                style={{
                  alignSelf:    'flex-start',
                  background:   'transparent',
                  border:       '1px dashed var(--color-border)',
                  borderRadius: 'var(--radius-md)',
                  padding:      '6px 12px',
                  cursor:       'pointer',
                  fontSize:     12,
                  color:        'var(--color-primary-dk)',
                  display:      'flex',
                  alignItems:   'center',
                  gap:          4,
                  fontFamily:   'var(--font-sans)',
                }}
              >
                <Plus size={12} /> Add variant ({step.variants.length} / {MAX_VARIANTS})
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  )
}

function VariantRow({
  variant, showVariantId, templates, onChange, onRemove,
}: {
  variant:       CampaignStepVariant
  showVariantId: boolean
  templates:     MarketingTemplate[]
  onChange:      (patch: Partial<CampaignStepVariant>) => void
  onRemove?:     () => void
}) {
  return (
    <div
      style={{
        display:        'flex',
        gap:            8,
        alignItems:     'center',
        background:     'var(--linen-50)',
        border:         '1px solid var(--color-border)',
        borderRadius:   'var(--radius-md)',
        padding:        '8px 10px',
        flexWrap:       'wrap',
      }}
    >
      {showVariantId && (
        <span
          style={{
            fontFamily:   'var(--font-mono)',
            fontSize:     12,
            fontWeight:   600,
            background:   'var(--color-primary-lt)',
            color:        'var(--color-primary-dk)',
            padding:      '2px 8px',
            borderRadius: 4,
          }}
        >
          {variant.variant_id}
        </span>
      )}
      <select
        value={variant.template_key}
        onChange={(e) => onChange({ template_key: e.target.value })}
        style={{ ...selectStyle, flex: 1, minWidth: 220 }}
      >
        {templates.length === 0 && <option value="">(no templates for this channel)</option>}
        {templates.map((t) => {
          // S16.6 — Mark WABA-approved templates so the user knows
          // which can deliver outside the 24h reply window. Non-WABA
          // channels (email/sms) ignore this field; for those we just
          // show the name.
          const isWaba = t.channels.includes('whatsapp')
          const approved = !!t.waba_template_name
          const suffix =
            isWaba && approved ? '  ✓ WABA approved'
            : isWaba           ? '  ⚠ free-form (24h only)'
            :                    ''
          return (
            <option key={t.key} value={t.key}>{t.name}{suffix}</option>
          )
        })}
      </select>
      {/* Inline pill for the SELECTED template — more visible than the
          option-text suffix above. */}
      {(() => {
        const t = templates.find((x) => x.key === variant.template_key)
        if (!t || !t.channels.includes('whatsapp')) return null
        const approved = !!t.waba_template_name
        return (
          <span
            title={
              approved
                ? 'Meta-approved WhatsApp template — delivers outside 24h window'
                : 'Free-form WhatsApp send — only delivers within 24h customer-reply window'
            }
            style={{
              fontSize:     10.5,
              fontWeight:   500,
              padding:      '2px 6px',
              borderRadius: 3,
              background:   approved ? '#dcfce7' : '#fef3c7',
              color:        approved ? '#15803d' : '#a16207',
              whiteSpace:   'nowrap',
            }}
          >
            {approved ? 'WABA ✓' : '24h only'}
          </span>
        )
      })()}
      {showVariantId && (
        <span style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
          <span style={{ fontSize: 11, color: 'var(--ink-500)' }}>weight</span>
          <input
            type="number"
            min={1}
            max={100}
            value={variant.weight ?? 1}
            onChange={(e) => onChange({ weight: Number(e.target.value) })}
            style={{ ...inputStyle, width: 56 }}
          />
        </span>
      )}
      {onRemove && (
        <button
          type="button"
          onClick={onRemove}
          aria-label="Remove variant"
          style={{
            background: 'transparent',
            border:     'none',
            color:      'var(--ink-500)',
            cursor:     'pointer',
            padding:    2,
          }}
        >
          <X size={14} />
        </button>
      )}
    </div>
  )
}

// ─── Primitives ────────────────────────────────────────────────────────────

function FieldRow({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div style={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
      <label
        style={{
          flex:        '0 0 200px',
          fontSize:    13,
          fontWeight:  500,
          color:       'var(--ink-700)',
        }}
      >
        {label}
      </label>
      <div style={{ display: 'flex', alignItems: 'center', flex: 1, flexWrap: 'wrap' }}>
        {children}
      </div>
    </div>
  )
}

function Switch({ value, onChange }: { value: boolean; onChange: (v: boolean) => void }) {
  return (
    <button
      type="button"
      onClick={() => onChange(!value)}
      aria-pressed={value}
      style={{
        width:        38,
        height:       22,
        borderRadius: 11,
        border:       'none',
        background:   value ? 'var(--color-primary)' : 'var(--color-border)',
        position:     'relative',
        cursor:       'pointer',
        flexShrink:   0,
      }}
    >
      <span
        style={{
          position:     'absolute',
          top:          2,
          left:         value ? 18 : 2,
          width:        18,
          height:       18,
          borderRadius: 9,
          background:   '#fff',
          boxShadow:    'var(--shadow-sm)',
          transition:   'left 120ms ease',
        }}
      />
    </button>
  )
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
