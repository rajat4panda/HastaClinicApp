// src/components/booking/StepConfirm.tsx — redesigned light theme
import { useNavigate } from 'react-router-dom'
import type { BookingOut } from '@/lib/bookingApi'
import { IconCheck, IconPhone, IconBell, IconCalendar } from '@/customer/components/icons'

interface Props {
  booking:     BookingOut
  onNewBooking: () => void
}

export function StepConfirm({ booking, onNewBooking }: Props) {
  const navigate = useNavigate()

  return (
    <div className="flex flex-col items-center text-center space-y-6 py-4">
      {/* Animated checkmark */}
      <div className="relative">
        <div
          className="w-20 h-20 rounded-full flex items-center justify-center c-pulse"
          style={{ background: 'var(--c-teal-ghost)' }}
        >
          <div
            className="w-14 h-14 rounded-full flex items-center justify-center"
            style={{ background: 'var(--c-teal)', color: '#FAF8F5' }}
          >
            <IconCheck size={28} strokeWidth={2.2} />
          </div>
        </div>
      </div>

      <div>
        <h2
          className="font-display text-[30px] lg:text-[36px] leading-tight"
          style={{ color: 'var(--c-ink)', fontWeight: 400 }}
        >
          Booking confirmed
        </h2>
        <p
          className="text-[14px] mt-2 max-w-sm mx-auto"
          style={{ color: 'var(--c-ink-muted)' }}
        >
          Your appointment has been received. Our team will confirm within 30 minutes.
        </p>
      </div>

      {/* Reference */}
      <div
        className="rounded-[14px] border px-8 py-4"
        style={{
          background: 'var(--c-gold-ghost)',
          borderColor: '#E4D0A5',
        }}
      >
        <p
          className="text-[11px] tracking-[0.18em] uppercase"
          style={{ color: 'var(--c-gold)' }}
        >
          Booking reference
        </p>
        <p
          className="font-display text-[26px] mt-1 tracking-wider"
          style={{ color: 'var(--c-ink)', fontWeight: 500, fontFamily: 'ui-monospace, SFMono-Regular, monospace' }}
        >
          {booking.reference}
        </p>
      </div>

      {/* Summary */}
      <div
        className="w-full rounded-[14px] border divide-y overflow-hidden"
        style={{ background: 'var(--c-bg-elev)', borderColor: 'var(--c-line)' }}
      >
        <Row label="Patient"     value={booking.patient_name} />
        <Row label="Service"     value={booking.service_name} />
        <Row label="Practitioner" value={`Dr. ${booking.doctor_name}`} />
        <Row label="Date & time" value={booking.appointment_datetime} highlight />
      </div>

      {/* Next steps */}
      <div
        className="w-full rounded-[14px] p-4 space-y-2.5 text-left"
        style={{ background: 'var(--c-bg-sunken)' }}
      >
        <NextStep
          icon={<IconBell size={15} />}
          text="You'll receive a WhatsApp or SMS confirmation shortly."
        />
        <NextStep
          icon={<IconCalendar size={15} />}
          text={
            <>
              Status:{' '}
              <span className="font-medium capitalize" style={{ color: 'var(--c-amber)' }}>
                {booking.status.toLowerCase()}
              </span>{' '}
              — our team will confirm within 30 minutes.
            </>
          }
        />
        <NextStep
          icon={<IconPhone size={15} />}
          text="To reschedule or cancel, visit My Visits or contact the clinic."
        />
      </div>

      <div className="flex flex-col sm:flex-row gap-2 w-full">
        <button
          onClick={() => navigate('/customer/home')}
          className="flex-1 py-3 rounded-full font-medium text-[14px]"
          style={{ background: 'var(--c-teal)', color: '#FAF8F5' }}
        >
          Back to home
        </button>
        <button
          onClick={onNewBooking}
          className="flex-1 py-3 rounded-full font-medium text-[14px] border"
          style={{
            background: 'var(--c-bg-elev)',
            borderColor: 'var(--c-line)',
            color: 'var(--c-ink)',
          }}
        >
          Book another
        </button>
      </div>
    </div>
  )
}

function Row({
  label, value, highlight,
}: { label: string; value: string; highlight?: boolean }) {
  return (
    <div
      className="flex items-start justify-between px-4 py-3 gap-3"
      style={{ borderColor: 'var(--c-line)' }}
    >
      <span
        className="text-[11px] tracking-[0.14em] uppercase shrink-0"
        style={{ color: 'var(--c-ink-muted)' }}
      >
        {label}
      </span>
      <span
        className="text-[13.5px] text-right min-w-0"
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

function NextStep({ icon, text }: { icon: JSX.Element; text: React.ReactNode }) {
  return (
    <div className="flex items-start gap-2 text-[13px]" style={{ color: 'var(--c-ink-soft)' }}>
      <span className="mt-0.5 shrink-0" style={{ color: 'var(--c-teal)' }}>{icon}</span>
      <span>{text}</span>
    </div>
  )
}
