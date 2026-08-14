// src/components/booking/StepDetails.tsx — redesigned light theme
import type { ServiceItem } from './StepService'
import type { BookingDoctor } from '@/lib/bookingApi'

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

export function StepDetails({ service, doctor, slot, details, onChange, errors }: Props) {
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
    } catch { return slot }
  })()

  const priceINR = `₹${Number(service.price).toLocaleString('en-IN')}`

  return (
    <div className="space-y-5">
      <div>
        <h2
          className="font-display text-[24px] leading-tight"
          style={{ color: 'var(--c-ink)', fontWeight: 500 }}
        >
          Confirm your details
        </h2>
        <p className="text-[13.5px] mt-1" style={{ color: 'var(--c-ink-muted)' }}>
          Review everything and add any notes for your practitioner.
        </p>
      </div>

      {/* Booking summary */}
      <div
        className="rounded-[14px] border p-5"
        style={{ background: 'var(--c-bg-sunken)', borderColor: 'var(--c-line)' }}
      >
        <p
          className="text-[11px] tracking-[0.14em] uppercase mb-3"
          style={{ color: 'var(--c-ink-muted)' }}
        >
          Your booking
        </p>
        <div className="space-y-2.5">
          <SummaryItem label="Service"  value={service.name} />
          <SummaryItem label="Doctor"   value={`Dr. ${doctor.full_name}`} />
          <SummaryItem label="When"     value={slotLabel} highlight />
          <SummaryItem label="Duration" value={`${service.duration_minutes} minutes`} />
          <div
            className="flex items-center justify-between pt-2 mt-2 border-t"
            style={{ borderColor: 'var(--c-line)' }}
          >
            <span className="text-[12.5px]" style={{ color: 'var(--c-ink-muted)' }}>
              Total (incl. GST)
            </span>
            <span
              className="font-display text-[20px]"
              style={{ color: 'var(--c-ink)', fontWeight: 500 }}
            >
              {priceINR}
            </span>
          </div>
        </div>
      </div>

      {/* Form */}
      <div className="space-y-4">
        <Field
          label="Full name"
          required
          placeholder="Priya Sharma"
          value={details.name}
          onChange={set('name')}
          error={errors.name}
          autoComplete="name"
        />
        <Field
          label="Mobile number"
          required
          placeholder="98765 43210"
          value={details.phone}
          onChange={set('phone')}
          error={errors.phone}
          type="tel"
          autoComplete="tel"
        />
        <Field
          label="Email address"
          placeholder="priya@example.com"
          value={details.email}
          onChange={set('email')}
          error={errors.email}
          type="email"
          autoComplete="email"
        />
        <div className="space-y-1.5">
          <label
            className="block text-[11px] tracking-[0.14em] uppercase"
            style={{ color: 'var(--c-ink-muted)' }}
          >
            Notes for your practitioner
          </label>
          <textarea
            rows={3}
            value={details.notes}
            onChange={set('notes')}
            placeholder="Any allergies, concerns, or special requests…"
            className="resize-none text-[14px]"
          />
        </div>
      </div>

      <p className="text-[11.5px]" style={{ color: 'var(--c-ink-muted)' }}>
        Required fields are marked with an asterisk. Your phone number is used to identify your patient record.
      </p>
    </div>
  )
}

function SummaryItem({
  label, value, highlight,
}: { label: string; value: string; highlight?: boolean }) {
  return (
    <div className="flex items-start justify-between gap-3 text-[13.5px]">
      <span className="shrink-0" style={{ color: 'var(--c-ink-muted)' }}>{label}</span>
      <span
        className="text-right min-w-0"
        style={{
          color: highlight ? 'var(--c-teal-ink)' : 'var(--c-ink)',
          fontWeight: highlight ? 500 : 400,
        }}
      >
        {value}
      </span>
    </div>
  )
}

interface FieldProps {
  label:        string
  placeholder:  string
  value:        string
  onChange:     (e: React.ChangeEvent<HTMLInputElement>) => void
  error?:       string
  type?:        string
  autoComplete?: string
  required?:    boolean
}
function Field({
  label, placeholder, value, onChange, error, type = 'text', autoComplete, required,
}: FieldProps) {
  return (
    <div className="space-y-1.5">
      <label
        className="block text-[11px] tracking-[0.14em] uppercase"
        style={{ color: 'var(--c-ink-muted)' }}
      >
        {label}{required && <span style={{ color: 'var(--c-rose)' }}> *</span>}
      </label>
      <input
        type={type}
        value={value}
        onChange={onChange}
        placeholder={placeholder}
        autoComplete={autoComplete}
        className="text-[14.5px]"
        style={error ? { borderColor: 'var(--c-rose)' } : undefined}
      />
      {error && (
        <p className="text-[12px]" style={{ color: 'var(--c-rose)' }}>
          {error}
        </p>
      )}
    </div>
  )
}
