/**
 * StepConfirmPhase2A — Step 6 (final confirmation), Crest enterprise edition.
 *
 * Contract preserved byte-for-byte:
 *   - Same props: { booking: BookingOut, onNewBooking: () => void }
 *   - "Back home" navigates to /customer/home
 *   - "Book another" triggers the shell's onNewBooking handler
 *
 * Visual layer rebuilt:
 *   - Inter throughout (no Fraunces 34px italic title)
 *   - Check badge: solid Crest blue circle inside lighter blue ring
 *   - Reference number stays mono (booking IDs are codes — mono is correct)
 *   - Detail rows in a unified white surface card
 *   - "What happens next" list uses Crest blue icon bubbles
 */

import { useNavigate } from 'react-router-dom'
import { Check, Bell, Calendar, Phone } from 'lucide-react'

import { Button } from '@/customer/components/ui'
import { useStrings } from '@/lib/strings'
import type { BookingOut } from '@/lib/bookingApi'

interface Props {
  booking:      BookingOut
  onNewBooking: () => void
}

/* ─── Summary row ────────────────────────────────────────────────────────── */
function Row({
  label, value, highlight, divided,
}: {
  label: string
  value: string
  highlight?: boolean
  divided?: boolean
}) {
  return (
    <div
      style={{
        display:        'flex',
        alignItems:     'flex-start',
        justifyContent: 'space-between',
        gap:            12,
        padding:        '12px 16px',
        borderTop:      divided ? '1px solid var(--color-border)' : 'none',
      }}
    >
      <span
        style={{
          flexShrink:    0,
          fontSize:      10.5,
          fontWeight:    500,
          letterSpacing: '0.13em',
          textTransform: 'uppercase',
          color:         'var(--ink-400)',
          paddingTop:    2,
        }}
      >
        {label}
      </span>
      <span
        style={{
          textAlign:     'right',
          minWidth:      0,
          fontSize:      13.5,
          lineHeight:    1.4,
          color:         highlight ? 'var(--color-primary-dk)' : 'var(--ink-900)',
          fontWeight:    highlight ? 600 : 500,
        }}
      >
        {value}
      </span>
    </div>
  )
}

/* ─── Next-step bullet ───────────────────────────────────────────────────── */
function NextStep({
  icon, children,
}: {
  icon: React.ReactNode
  children: React.ReactNode
}) {
  return (
    <li
      style={{
        display:    'flex',
        alignItems: 'flex-start',
        gap:        10,
        fontSize:   13,
        lineHeight: 1.5,
        color:      'var(--ink-700)',
      }}
    >
      <span
        aria-hidden
        style={{
          flexShrink:     0,
          width:          22,
          height:         22,
          borderRadius:   '50%',
          background:     'var(--color-primary-lt)',
          color:          'var(--color-primary-dk)',
          display:        'inline-flex',
          alignItems:     'center',
          justifyContent: 'center',
          marginTop:      1,
        }}
      >
        {icon}
      </span>
      <span>{children}</span>
    </li>
  )
}

/* ─── Datetime renderer ──────────────────────────────────────────────────── */
function fmtDatetime(iso: string): string {
  try {
    const d = new Date(iso)
    return d.toLocaleString('en-IN', {
      weekday: 'long', day: 'numeric', month: 'long',
      hour: 'numeric', minute: '2-digit',
    })
  } catch {
    return iso
  }
}

/* ─── Main component ─────────────────────────────────────────────────────── */

export function StepConfirmPhase2A({ booking, onNewBooking }: Props) {
  const navigate = useNavigate()
  const { t } = useStrings()

  const statusLabel = booking.status.toLowerCase()

  return (
    <div
      style={{
        display:       'flex',
        flexDirection: 'column',
        alignItems:    'center',
        textAlign:     'center',
        padding:       '8px 0',
        gap:           24,
        fontFamily:    'var(--font-sans)',
      }}
    >
      {/* ─── Check badge ─────────────────────────────────────────────── */}
      <div
        aria-hidden
        style={{
          width:          68,
          height:         68,
          borderRadius:   '50%',
          background:     'var(--color-primary-lt)',
          display:        'inline-flex',
          alignItems:     'center',
          justifyContent: 'center',
        }}
      >
        <div
          style={{
            width:          48,
            height:         48,
            borderRadius:   '50%',
            background:     'var(--mon-700)',
            color:          '#fff',
            display:        'inline-flex',
            alignItems:     'center',
            justifyContent: 'center',
          }}
        >
          <Check size={24} strokeWidth={2.4} />
        </div>
      </div>

      {/* ─── Title + sub ─────────────────────────────────────────────── */}
      <div>
        <h2
          style={{
            fontFamily:    'var(--font-sans)',
            fontWeight:    600,
            fontSize:      26,
            lineHeight:    1.15,
            letterSpacing: '-0.02em',
            color:         'var(--ink-900)',
            margin:        0,
            marginBottom:  8,
          }}
        >
          {t('customer.bookingStepConfirm.title')}
        </h2>
        <p
          style={{
            fontSize:   14,
            lineHeight: 1.55,
            color:      'var(--ink-500)',
            margin:     0,
            maxWidth:   380,
          }}
        >
          {t('customer.bookingStepConfirm.sub')}
        </p>
      </div>

      {/* ─── Unified summary card ───────────────────────────────────── */}
      <div
        style={{
          width:        '100%',
          background:   '#fff',
          border:       '1px solid var(--color-border)',
          borderRadius: 'var(--radius-lg)',
          boxShadow:    'var(--shadow-card)',
          overflow:     'hidden',
        }}
      >
        {/* Reference block */}
        <div
          style={{
            padding:      '20px 16px',
            textAlign:    'center',
            background:   'var(--linen-50)',
            borderBottom: '1px solid var(--color-border)',
          }}
        >
          <div
            style={{
              fontSize:      10.5,
              fontWeight:    500,
              letterSpacing: '0.16em',
              textTransform: 'uppercase',
              color:         'var(--ink-400)',
              marginBottom:  6,
            }}
          >
            {t('customer.bookingStepConfirm.referenceLabel')}
          </div>
          <div
            style={{
              fontFamily:    'var(--font-mono)',
              fontSize:      22,
              fontWeight:    600,
              letterSpacing: '0.04em',
              color:         'var(--ink-900)',
            }}
          >
            {booking.reference}
          </div>
        </div>

        <Row
          label={t('customer.bookingStepConfirm.summaryPatient')}
          value={booking.patient_name}
        />
        <Row
          label={t('customer.bookingStepConfirm.summaryService')}
          value={booking.service_name}
          divided
        />
        <Row
          label={t('customer.bookingStepConfirm.summaryDoctor')}
          value={t('customer.bookingStepConfirm.summaryDrPrefix', { name: booking.doctor_name })}
          divided
        />
        <Row
          label={t('customer.bookingStepConfirm.summaryDatetime')}
          value={fmtDatetime(booking.appointment_datetime)}
          highlight
          divided
        />
      </div>

      {/* ─── What happens next ──────────────────────────────────────── */}
      <div
        style={{
          width:        '100%',
          textAlign:    'left',
          background:   'var(--linen-50)',
          border:       '1px solid var(--color-border)',
          borderRadius: 'var(--radius-lg)',
          padding:      16,
        }}
      >
        <div
          style={{
            fontSize:      11,
            fontWeight:    500,
            letterSpacing: '0.14em',
            textTransform: 'uppercase',
            color:         'var(--ink-400)',
            marginBottom:  12,
          }}
        >
          {t('customer.bookingStepConfirm.nextStepsLabel')}
        </div>
        <ul
          style={{
            listStyle:     'none',
            padding:       0,
            margin:        0,
            display:       'flex',
            flexDirection: 'column',
            gap:           10,
          }}
        >
          <NextStep icon={<Bell size={12} strokeWidth={2} />}>
            {t('customer.bookingStepConfirm.nextStepConfirm')}
          </NextStep>
          <NextStep icon={<Calendar size={12} strokeWidth={2} />}>
            {t('customer.bookingStepConfirm.nextStepStatus', { status: statusLabel })}
          </NextStep>
          <NextStep icon={<Phone size={12} strokeWidth={2} />}>
            {t('customer.bookingStepConfirm.nextStepChange')}
          </NextStep>
        </ul>
      </div>

      {/* ─── CTAs ───────────────────────────────────────────────────── */}
      <div
        className="phase2a-confirm-ctas"
        style={{
          display:       'flex',
          flexDirection: 'column',
          gap:           10,
          width:         '100%',
        }}
      >
        <Button
          variant="primary"
          size="md"
          fullWidth
          onClick={() => navigate('/customer/home')}
        >
          {t('customer.bookingStepConfirm.backHomeCta')}
        </Button>
        <Button
          variant="secondary"
          size="md"
          fullWidth
          onClick={onNewBooking}
        >
          {t('customer.bookingStepConfirm.newBookingCta')}
        </Button>
      </div>

      <style>{`
        @media (min-width: 520px) {
          .phase2a-confirm-ctas {
            flex-direction: row !important;
          }
          .phase2a-confirm-ctas > * {
            flex: 1;
          }
        }
      `}</style>
    </div>
  )
}
