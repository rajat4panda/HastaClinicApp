/**
 * StepDetailsPhase2A — Step 4 of the booking wizard, Crest enterprise edition.
 *
 * Contract preserved byte-for-byte:
 *   - Same PatientDetails type (re-exported from this file).
 *   - Same props: { service, doctor, slot, details, onChange, errors }
 *
 * Visual layer rebuilt:
 *   - Inter throughout (no Fraunces serif on price total)
 *   - Summary card uses linen-50 surface with hairline border (was linen-100)
 *   - Slot/datetime row uses Crest blue accent
 *   - Local Textarea matches the staff-style Input primitive — same focus ring,
 *     same border treatment, same uppercase eyebrow label
 */

import * as React from 'react'

import { Input } from '@/customer/components/ui'
import { useStrings } from '@/lib/strings'
import type { BookingDoctor } from '@/lib/bookingApi'
import type { ServiceItem } from './StepService'

export interface PatientDetails {
  name:  string
  phone: string
  email: string
  notes: string
}

interface Props {
  service:  ServiceItem
  doctor:   BookingDoctor
  slot:     string
  details:  PatientDetails
  onChange: (d: PatientDetails) => void
  errors:   Partial<PatientDetails>
}

/* ─── Summary row ────────────────────────────────────────────────────────── */
function SummaryRow({
  label, value, highlight,
}: {
  label: string
  value: string
  highlight?: boolean
}) {
  return (
    <div
      style={{
        display:        'flex',
        alignItems:     'flex-start',
        justifyContent: 'space-between',
        gap:            12,
      }}
    >
      <span
        style={{
          flexShrink: 0,
          fontSize:   12.5,
          color:      'var(--ink-500)',
        }}
      >
        {label}
      </span>
      <span
        style={{
          textAlign:     'right',
          minWidth:      0,
          fontSize:      13,
          color:         highlight ? 'var(--color-primary-dk)' : 'var(--ink-900)',
          fontWeight:    highlight ? 600 : 500,
          letterSpacing: highlight ? '-0.005em' : 0,
        }}
      >
        {value}
      </span>
    </div>
  )
}

/* ─── Local Textarea — matches staff Input primitive ─────────────────────── */
function Textarea({
  label, hint, value, onChange, placeholder, rows = 3, id,
}: {
  label: string
  hint?: string
  value: string
  onChange: (e: React.ChangeEvent<HTMLTextAreaElement>) => void
  placeholder?: string
  rows?: number
  id?: string
}) {
  const autoId  = React.useId()
  const fieldId = id ?? autoId
  const hintId  = hint ? `${fieldId}-hint` : undefined
  const [focused, setFocused] = React.useState(false)

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
      <label
        htmlFor={fieldId}
        style={{
          fontSize:      11,
          fontWeight:    500,
          color:         'var(--ink-500)',
          letterSpacing: '0.06em',
          textTransform: 'uppercase',
        }}
      >
        {label}
      </label>
      <textarea
        id={fieldId}
        rows={rows}
        value={value}
        onChange={onChange}
        placeholder={placeholder}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
        aria-describedby={hintId}
        style={{
          width:        '100%',
          padding:      '10px 12px',
          borderRadius: 'var(--radius-md)',
          border:       `1px solid ${focused ? 'var(--mon-700)' : 'var(--color-border)'}`,
          boxShadow:    focused ? 'var(--shadow-focus)' : 'none',
          background:   '#fff',
          color:        'var(--ink-900)',
          fontFamily:   'var(--font-sans)',
          fontSize:     13.5,
          lineHeight:   1.5,
          resize:       'vertical',
          outline:      'none',
          transition:   'border-color var(--transition-fast), box-shadow var(--transition-fast)',
        }}
      />
      {hint && (
        <div
          id={hintId}
          style={{
            fontSize:   12,
            color:      'var(--ink-500)',
            lineHeight: 1.4,
          }}
        >
          {hint}
        </div>
      )}
    </div>
  )
}

/* ─── Main component ─────────────────────────────────────────────────────── */

export function StepDetailsPhase2A({
  service, doctor, slot, details, onChange, errors,
}: Props) {
  const { t } = useStrings()

  const set = (key: keyof PatientDetails) =>
    (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
      onChange({ ...details, [key]: e.target.value })

  const slotLabel = (() => {
    try {
      const d = new Date(slot)
      return d.toLocaleString('en-IN', {
        weekday: 'long', day: 'numeric', month: 'long',
        hour: 'numeric', minute: '2-digit',
      })
    } catch {
      return slot
    }
  })()

  const priceINR = `₹${Number(service.price).toLocaleString('en-IN', { maximumFractionDigits: 0 })}`

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20, fontFamily: 'var(--font-sans)' }}>
      {/* ─── Summary card ─────────────────────────────────────────────── */}
      <div
        style={{
          background:   'var(--linen-50)',
          border:       '1px solid var(--color-border)',
          borderRadius: 'var(--radius-lg)',
          padding:      18,
        }}
      >
        <div
          style={{
            fontSize:      11,
            fontWeight:    500,
            letterSpacing: '0.14em',
            textTransform: 'uppercase',
            color:         'var(--ink-400)',
            marginBottom:  14,
          }}
        >
          {t('customer.bookingStepDetails.summaryEyebrow')}
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          <SummaryRow
            label={t('customer.bookingStepDetails.summaryService')}
            value={service.name}
          />
          <SummaryRow
            label={t('customer.bookingStepDetails.summaryDoctor')}
            value={t('customer.bookingStepDetails.summaryDrPrefix', { name: doctor.full_name })}
          />
          <SummaryRow
            label={t('customer.bookingStepDetails.summaryWhen')}
            value={slotLabel}
            highlight
          />
          <SummaryRow
            label={t('customer.bookingStepDetails.summaryDuration')}
            value={t('customer.bookingStepDetails.summaryDuration_mins', {
              minutes: service.duration_minutes,
            })}
          />
        </div>
        <div
          style={{
            display:        'flex',
            alignItems:     'center',
            justifyContent: 'space-between',
            paddingTop:     14,
            marginTop:      14,
            borderTop:      '1px solid var(--color-border)',
          }}
        >
          <span
            style={{
              fontSize:    12.5,
              color:       'var(--ink-500)',
            }}
          >
            {t('customer.bookingStepDetails.summaryTotal')}
          </span>
          <span
            style={{
              fontSize:      22,
              lineHeight:    1,
              color:         'var(--ink-900)',
              fontWeight:    600,
              letterSpacing: '-0.015em',
            }}
          >
            {priceINR}
          </span>
        </div>
      </div>

      {/* ─── Form fields ───────────────────────────────────────────────── */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        <Input
          label={`${t('customer.bookingStepDetails.fieldNameLabel')} *`}
          placeholder={t('customer.bookingStepDetails.fieldNamePlaceholder')}
          value={details.name}
          onChange={set('name')}
          error={errors.name}
          autoComplete="name"
          required
        />
        <Input
          label={`${t('customer.bookingStepDetails.fieldPhoneLabel')} *`}
          placeholder={t('customer.bookingStepDetails.fieldPhonePlaceholder')}
          value={details.phone}
          onChange={set('phone')}
          error={errors.phone}
          type="tel"
          autoComplete="tel"
          inputMode="tel"
          required
        />
        <Input
          label={`${t('customer.bookingStepDetails.fieldEmailLabel')} ${t('customer.bookingStepDetails.optionalSuffix')}`}
          placeholder={t('customer.bookingStepDetails.fieldEmailPlaceholder')}
          value={details.email}
          onChange={set('email')}
          error={errors.email}
          type="email"
          autoComplete="email"
          inputMode="email"
        />
        <Textarea
          label={`${t('customer.bookingStepDetails.fieldNotesLabel')} ${t('customer.bookingStepDetails.optionalSuffix')}`}
          placeholder={t('customer.bookingStepDetails.fieldNotesPlaceholder')}
          value={details.notes}
          onChange={set('notes')}
          rows={3}
        />
      </div>

      {/* ─── Helper footer ─────────────────────────────────────────────── */}
      <p
        style={{
          fontSize:   11.5,
          lineHeight: 1.5,
          color:      'var(--ink-500)',
          margin:     0,
        }}
      >
        {t('customer.bookingStepDetails.helperFooter')}
      </p>
    </div>
  )
}
