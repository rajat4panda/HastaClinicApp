/**
 * CustomerBookingPagePhase2A — booking wizard shell (Patch 10a + P2-05).
 *
 * P2-05 adds a deposit payment flow between Step 4 (details) and the
 * confirmation screen. The step count depends on whether a deposit is needed:
 *
 *   NO DEPOSIT (deposit_required = false):
 *     Step 1 → Step 2 → Step 3 → Step 4 → [submit] → Step 6 (confirmed)
 *
 *   WITH DEPOSIT (deposit_required = true):
 *     Step 1 → Step 2 → Step 3 → Step 4 → [submit] → Step 5 (payment)
 *                                                          ↓ success
 *                                                       [poll]
 *                                                          ↓ CONFIRMED
 *                                                       Step 6 (confirmed)
 *
 * Steps 1-4 are unchanged from Patch 10a. Steps 5 and 6 are new.
 *
 * Step 6 reuses StepConfirmPhase2A for no-deposit bookings (same component,
 * same contract — it just receives the booking object). For deposit-confirmed
 * bookings the parent swaps the booking object once the deposit is confirmed.
 *
 * Polling:
 *   After a successful Razorpay payment the frontend polls
 *   GET /booking/{id}/deposit-status with exponential backoff (2s, 4s, 8s…
 *   up to 16s, then every 16s) for up to 2 minutes. The backend webhook
 *   transitions BOOKED → CONFIRMED via Celery, typically in < 5s.
 */

import { useEffect, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { ArrowLeft, ArrowRight, X, Check } from 'lucide-react'

import { Button, Sheet } from '@/customer/components/ui'
import { useStrings } from '@/lib/strings'
import { useCustomerAuthStore } from '@/customer/auth/customerAuthStore'
import { bookingApi } from '@/lib/bookingApi'
import type { BookingDoctor, BookingOut, BookingDepositOut } from '@/lib/bookingApi'
import customerApi from '@/customer/lib/customerApi'

import type { ServiceItem } from '@/components/booking/StepService'
import { StepServicePhase2A } from '@/components/booking/StepServicePhase2A'
import { StepDoctorPhase2A } from '@/components/booking/StepDoctorPhase2A'
import { StepSlotPhase2A } from '@/components/booking/StepSlotPhase2A'
import { StepDetailsPhase2A } from '@/components/booking/StepDetailsPhase2A'
import type { PatientDetails } from '@/components/booking/StepDetailsPhase2A'
import { StepConfirmPhase2A } from '@/components/booking/StepConfirmPhase2A'
import { StepPaymentPhase2A } from '@/components/booking/StepPaymentPhase2A'  // P2-05

// Wizard steps: 1-4 standard, 5 = deposit payment, 6 = confirmed
type Step = 1 | 2 | 3 | 4 | 5 | 6

interface WizardState {
  step:             Step
  service:          ServiceItem          | null
  doctor:           BookingDoctor        | null
  slot:             string               | null
  details:          PatientDetails
  // After submission: one of these is set
  booking:          BookingOut           | null  // no-deposit confirmed booking
  depositBooking:   BookingDepositOut    | null  // deposit required, awaiting payment
  confirmedBooking: BookingOut           | null  // deposit paid and confirmed (converted)
}

function validateDetails(d: PatientDetails): Partial<PatientDetails> {
  const errors: Partial<PatientDetails> = {}
  if (!d.name.trim())  errors.name  = 'Name is required'
  if (!d.phone.trim()) errors.phone = 'Phone number is required'
  else if (!/^[+\d\s\-()\d]{7,15}$/.test(d.phone.trim()))
    errors.phone = 'Enter a valid phone number'
  if (d.email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(d.email))
    errors.email = 'Enter a valid email address'
  return errors
}

/* ─── Polling helper ──────────────────────────────────────────────────────── */
const POLL_MAX_MS  = 2 * 60 * 1000   // 2 minutes total
const POLL_BACKOFF = [2000, 4000, 8000, 16000]  // ms between each attempt

async function pollUntilConfirmed(
  appointmentId: string,
  onConfirmed: (data: BookingOut) => void,
  onTimeout:   () => void,
  signal:      AbortSignal,
): Promise<void> {
  const start = Date.now()
  let attempt = 0

  while (Date.now() - start < POLL_MAX_MS) {
    if (signal.aborted) return

    try {
      const result = await bookingApi.getDepositStatus(appointmentId)
      if (result.status === 'CONFIRMED') {
        // Convert DepositStatusOut + existing depositBooking info into a BookingOut-like
        // object the confirmation screen can render.
        // The full booking details live in the depositBooking state — we merge them.
        onConfirmed(result as unknown as BookingOut)
        return
      }
      if (result.status === 'CANCELLED') {
        // Unexpected — slot released while we were polling
        onTimeout()
        return
      }
    } catch {
      // Network error — keep polling
    }

    const delay = POLL_BACKOFF[Math.min(attempt, POLL_BACKOFF.length - 1)]
    attempt++
    await new Promise(r => setTimeout(r, delay))
  }

  onTimeout()
}

/* ─── Progress bar ───────────────────────────────────────────────────────── */
function WizardProgress({
  current, labels, onStepClick,
}: {
  current: number; labels: string[]; onStepClick?: (step: number) => void
}) {
  return (
    <div role="list" aria-label="Booking progress"
      style={{ display: 'flex', alignItems: 'center', gap: 0, marginBottom: 24 }}
    >
      {labels.map((label, i) => {
        const stepNum   = i + 1
        const done      = stepNum < current
        const active    = stepNum === current
        const pending   = stepNum > current
        const clickable = done && !!onStepClick
        const isLast    = i === labels.length - 1
        return (
          <div key={label} role="listitem"
            style={{ display: 'flex', alignItems: 'center', flex: isLast ? '0 0 auto' : '1 1 0', minWidth: 0 }}
          >
            <button type="button" disabled={!clickable} onClick={() => clickable && onStepClick?.(stepNum)}
              aria-current={active ? 'step' : undefined}
              style={{ display: 'flex', alignItems: 'center', gap: 8, background: 'transparent',
                       border: 'none', padding: 0, cursor: clickable ? 'pointer' : 'default', minWidth: 0 }}
            >
              <span aria-hidden style={{
                width: 26, height: 26, borderRadius: '50%',
                background: done || active ? 'var(--mon-600)' : 'var(--linen-200)',
                color: done || active ? 'var(--linen-100)' : 'var(--ink-500)',
                display: 'flex', alignItems: 'center', justifyContent: 'center',
                fontFamily: "'Inter', sans-serif", fontSize: 12, fontWeight: 500,
                border: active ? '2px solid var(--mon-200)' : 'none',
                boxShadow: active ? '0 0 0 3px var(--mon-50)' : 'none', flexShrink: 0,
              }}>
                {done ? <Check size={13} strokeWidth={2.5} /> : stepNum}
              </span>
              <span style={{
                fontFamily: "'Inter', sans-serif", fontSize: 12,
                fontWeight: active ? 500 : 400,
                color: pending ? 'var(--ink-400)' : 'var(--ink-800)',
                whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis',
              }} className="phase2a-wizard-step-label">
                {label}
              </span>
            </button>
            {!isLast && (
              <div aria-hidden style={{
                flex: 1, height: 1,
                background: done ? 'var(--mon-300)' : 'var(--linen-300)',
                margin: '0 12px', minWidth: 16,
              }} />
            )}
          </div>
        )
      })}
      <style>{`@media (max-width: 640px) { .phase2a-wizard-step-label { display: none; } }`}</style>
    </div>
  )
}

/* ─── Page ───────────────────────────────────────────────────────────────── */

export default function CustomerBookingPagePhase2A() {
  const { customer } = useCustomerAuthStore()
  const navigate     = useNavigate()
  const { t } = useStrings()
  const [searchParams] = useSearchParams()
  const preselectServiceId = searchParams.get('service_id')
  // P2-07 — pre-selection from CustomerServiceDetailPagePhase2A
  const preselectDoctorId  = searchParams.get('doctor_id')
  const preselectSlot      = searchParams.get('slot_datetime')

  const [state, setState] = useState<WizardState>({
    step:             1,
    service:          null,
    doctor:           null,
    slot:             null,
    details:          { name: customer?.full_name ?? '', phone: customer?.phone ?? '', email: customer?.email ?? '', notes: '' },
    booking:          null,
    depositBooking:   null,
    confirmedBooking: null,
  })

  const [detailErrors, setDetailErrors] = useState<Partial<PatientDetails>>({})
  const [submitting,   setSubmitting]   = useState(false)
  const [submitError,  setSubmitError]  = useState<string | null>(null)
  const [exitOpen,     setExitOpen]     = useState(false)
  const [pollTimeout,  setPollTimeout]  = useState(false)

  // AbortController for the polling loop — cancelled when component unmounts
  const pollAbortRef = useRef<AbortController | null>(null)

  // Cleanup poll on unmount
  useEffect(() => {
    return () => { pollAbortRef.current?.abort() }
  }, [])

  const update = (patch: Partial<WizardState>) =>
    setState(prev => ({ ...prev, ...patch }))

  /* Preselect service (and optionally doctor + slot) from Service Detail page.
   *
   * Three cases from P2-07 deep-link:
   *   ?service_id=X                         → step 2 (choose doctor)
   *   ?service_id=X&doctor_id=Y             → step 3 (choose slot)
   *   ?service_id=X&doctor_id=Y&slot_datetime=Z → step 4 (details) — fast path
   */
  useEffect(() => {
    if (!preselectServiceId || state.service) return
    const bid = localStorage.getItem('hasta_branch_id') || ''
    if (!bid) return

    customerApi
      .get<ServiceItem>(`/services/${preselectServiceId}`, { params: { branch_id: bid } })
      .then(async r => {
        const service = r.data

        // No doctor pre-selected — land on step 2 as before
        if (!preselectDoctorId) {
          update({ service, step: 2 })
          return
        }

        // Doctor pre-selected — fetch the doctor object from the doctors list
        try {
          const doctorsResp = await customerApi.get<BookingDoctor[]>(
            '/booking/doctors',
            { params: { branch_id: bid, service_id: service.id } },
          )
          const doctor = doctorsResp.data.find(d => d.id === preselectDoctorId) ?? null

          if (!doctor) {
            // Doctor not found — fall back to step 2
            update({ service, step: 2 })
            return
          }

          if (preselectSlot) {
            // Full pre-selection — skip straight to details (step 4)
            update({ service, doctor, slot: preselectSlot, step: 4 })
          } else {
            // Doctor known but no slot — land on step 3 (slot picker)
            update({ service, doctor, step: 3 })
          }
        } catch {
          // Doctor fetch failed — fall back gracefully
          update({ service, step: 2 })
        }
      })
      .catch(() => {})
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [preselectServiceId])

  const branchId = localStorage.getItem('hasta_branch_id') || ''

  const onServiceSelect = (service: ServiceItem) =>
    update({ service, doctor: null, slot: null, step: 2 })
  const onDoctorSelect  = (doctor: BookingDoctor) => update({ doctor, slot: null, step: 3 })
  const onSlotSelect    = (slot: string)          => update({ slot, step: 4 })
  const onDetailsChange = (details: PatientDetails) => {
    update({ details })
    if (Object.keys(detailErrors).length) setDetailErrors(validateDetails(details))
  }

  /* Submit booking — forks on deposit_required ─────────────────────────── */
  const onSubmit = async () => {
    const errors = validateDetails(state.details)
    if (Object.keys(errors).length) { setDetailErrors(errors); return }
    if (!state.service || !state.doctor || !state.slot || !branchId) return

    setSubmitting(true); setSubmitError(null)
    try {
      const result = await bookingApi.createBooking({
        service_id:    state.service.id,
        branch_id:     branchId,
        doctor_id:     state.doctor.id,
        slot_datetime: state.slot,
        patient_name:  state.details.name.trim(),
        patient_phone: state.details.phone.trim(),
        patient_email: state.details.email.trim() || undefined,
        notes:         state.details.notes.trim()  || undefined,
      })

      if (result.deposit_required) {
        // Deposit path — go to payment step
        update({ depositBooking: result as BookingDepositOut, step: 5 })
      } else {
        // No deposit — immediately confirmed
        update({ booking: result as BookingOut, step: 6 })
      }
    } catch (e: unknown) {
      const err = e as { response?: { data?: { detail?: string } }; message?: string }
      setSubmitError(
        err.response?.data?.detail ?? err.message ?? t('customer.bookingShell.confirmError')
      )
    } finally {
      setSubmitting(false)
    }
  }

  /* Razorpay payment success — start polling ──────────────────────────────*/
  const onPaymentSuccess = (
    _paymentId: string, _orderId: string, _signature: string,
  ) => {
    if (!state.depositBooking) return

    const ctrl = new AbortController()
    pollAbortRef.current = ctrl

    pollUntilConfirmed(
      state.depositBooking.booking_id,
      (confirmedData) => {
        // Build a BookingOut-like object from the deposit booking details
        // combined with the confirmed status from the polling endpoint.
        const syntheticBooking: BookingOut = {
          booking_id:           state.depositBooking!.booking_id,
          reference:            state.depositBooking!.reference,
          service_name:         state.depositBooking!.service_name,
          branch_name:          state.depositBooking!.branch_name,
          doctor_name:          state.depositBooking!.doctor_name,
          appointment_datetime: state.depositBooking!.appointment_datetime,
          patient_name:         state.depositBooking!.patient_name,
          status:               confirmedData.status ?? 'CONFIRMED',
          deposit_required:     false,  // show normal confirm screen now
        }
        update({ confirmedBooking: syntheticBooking, step: 6 })
      },
      () => setPollTimeout(true),
      ctrl.signal,
    )
  }

  /* Razorpay modal dismissed — back to Step 4 ────────────────────────────*/
  const onPaymentCancel = () => {
    update({ depositBooking: null, step: 4 })
  }

  const onNewBooking = () => setState(prev => ({
    ...prev,
    step: 1, service: null, doctor: null, slot: null,
    booking: null, depositBooking: null, confirmedBooking: null,
    details: { name: customer?.full_name ?? '', phone: customer?.phone ?? '', email: customer?.email ?? '', notes: '' },
  }))

  const goBack = () => {
    if (state.step > 1 && state.step < 5) update({ step: (state.step - 1) as Step })
  }

  const attemptClose = () => {
    const inProgress = state.step > 1 && state.step < 6
    if (inProgress) setExitOpen(true)
    else navigate('/customer/home')
  }

  const stepLabels = [
    t('customer.bookingShell.stepService'),
    t('customer.bookingShell.stepDoctor'),
    t('customer.bookingShell.stepSlot'),
    t('customer.bookingShell.stepDetails'),
  ]

  // The booking shown on the confirm screen (step 6)
  const confirmBooking = state.confirmedBooking ?? state.booking

  return (
    <div style={{ minHeight: '100vh', background: 'var(--linen-50)', display: 'flex', flexDirection: 'column' }}>

      {/* ─── Sticky header ────────────────────────────────────────────── */}
      <header style={{
        position: 'sticky', top: 0, zIndex: 20,
        background: 'rgba(253, 251, 246, 0.88)',
        borderBottom: '0.5px solid var(--linen-300)',
        backdropFilter: 'saturate(140%) blur(10px)',
        WebkitBackdropFilter: 'saturate(140%) blur(10px)',
      }}>
        <div style={{ maxWidth: 768, margin: '0 auto', padding: '14px 20px',
                      display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 16 }}>
          <div>
            <div style={{ fontFamily: 'var(--font-display)', fontSize: 16, fontWeight: 400, color: 'var(--ink-800)' }}>
              {t('customer.bookingShell.heroTitle')}
            </div>
            {state.step < 6 && state.step !== 5 && (
              <div style={{ fontFamily: "'Inter', sans-serif", fontSize: 10, fontWeight: 500,
                            letterSpacing: '0.14em', textTransform: 'uppercase', color: 'var(--mon-600)', marginTop: 2 }}>
                {t('customer.bookingShell.stepLabel', { current: Math.min(state.step, 4), total: 4 })}
              </div>
            )}
          </div>
          <button type="button" onClick={attemptClose} aria-label={t('customer.bookingShell.close')}
            style={{ width: 36, height: 36, border: 'none', background: 'transparent', borderRadius: '50%',
                     cursor: 'pointer', display: 'flex', alignItems: 'center', justifyContent: 'center',
                     color: 'var(--ink-500)', transition: 'background var(--motion-decisive-dur) var(--motion-decisive-ease)' }}
            onMouseEnter={e => { e.currentTarget.style.background = 'var(--linen-200)' }}
            onMouseLeave={e => { e.currentTarget.style.background = 'transparent' }}
          >
            <X size={18} strokeWidth={1.75} />
          </button>
        </div>
      </header>

      {/* ─── Main content ─────────────────────────────────────────────── */}
      <main style={{ flex: 1, width: '100%', maxWidth: 768, margin: '0 auto', padding: '24px 20px 40px' }}>

        {/* Progress bar — steps 1-4 only */}
        {state.step <= 4 && (
          <WizardProgress current={state.step} labels={stepLabels}
            onStepClick={s => { if (s < state.step) update({ step: s as Step }) }} />
        )}

        {/* Hero copy — only step 1 */}
        {state.step === 1 && (
          <header style={{ marginBottom: 24 }}>
            <h1 style={{ fontFamily: 'var(--font-display)', fontWeight: 400, fontStyle: 'italic',
                         fontSize: 32, lineHeight: 1.1, letterSpacing: '-0.02em', color: 'var(--ink-800)',
                         margin: 0, marginBottom: 8 }}>
              {t('customer.bookingShell.heroTitle')}
            </h1>
            <p style={{ fontFamily: 'var(--font-display)', fontStyle: 'italic', fontSize: 15,
                        lineHeight: 1.5, color: 'var(--ink-500)', margin: 0 }}>
              {t('customer.bookingShell.heroSub')}
            </p>
          </header>
        )}

        {/* Step body */}
        <div style={{
          background:    state.step < 6 ? '#FFFFFF' : 'transparent',
          border:        state.step < 6 ? '0.5px solid var(--linen-300)' : 'none',
          borderRadius:  state.step < 6 ? 'var(--r-surface)' : 0,
          padding:       state.step < 6 ? 24 : 0,
        }}>
          {state.step === 1 && (
            <StepServicePhase2A selected={state.service} onSelect={onServiceSelect} />
          )}
          {state.step === 2 && state.service && (
            <StepDoctorPhase2A service={state.service} selected={state.doctor} onSelect={onDoctorSelect} />
          )}
          {state.step === 3 && state.service && state.doctor && (
            <StepSlotPhase2A service={state.service} doctor={state.doctor}
              selectedSlot={state.slot} onSelect={onSlotSelect} />
          )}
          {state.step === 4 && state.service && state.doctor && state.slot && (
            <div>
              <StepDetailsPhase2A
                service={state.service} doctor={state.doctor} slot={state.slot}
                details={state.details} errors={detailErrors} onChange={onDetailsChange}
              />
              {submitError && (
                <div role="alert" style={{ marginTop: 14, padding: '10px 14px',
                  borderRadius: 'var(--r-default)', background: 'var(--sem-attention-subtle)',
                  color: 'var(--sem-attention-ink)', fontFamily: "'Inter', sans-serif",
                  fontSize: 13, lineHeight: 1.5 }}>
                  {submitError}
                </div>
              )}
            </div>
          )}

          {/* ─── Step 5 — deposit payment (P2-05) ──────────────────────── */}
          {state.step === 5 && state.depositBooking && (
            <div>
              {pollTimeout ? (
                /* Polling timed out — show a fallback message */
                <div style={{ textAlign: 'center', padding: '32px 16px' }}>
                  <div style={{ fontFamily: 'var(--font-display)', fontStyle: 'italic',
                                fontSize: 24, color: 'var(--ink-800)', marginBottom: 12 }}>
                    Payment received.
                  </div>
                  <div style={{ fontFamily: "'Inter', sans-serif", fontSize: 14,
                                color: 'var(--ink-500)', lineHeight: 1.5, marginBottom: 24 }}>
                    Your payment was successful. Your booking confirmation will arrive
                    on WhatsApp shortly.
                  </div>
                  <Button variant="primary" size="md" onClick={() => navigate('/customer/home')}>
                    Back to home
                  </Button>
                </div>
              ) : (
                <StepPaymentPhase2A
                  booking={state.depositBooking}
                  patientName={state.details.name}
                  patientPhone={state.details.phone}
                  patientEmail={state.details.email || undefined}
                  onPaymentSuccess={onPaymentSuccess}
                  onPaymentCancel={onPaymentCancel}
                />
              )}
            </div>
          )}

          {/* ─── Step 6 — confirmation ─────────────────────────────────── */}
          {state.step === 6 && confirmBooking && (
            <StepConfirmPhase2A booking={confirmBooking} onNewBooking={onNewBooking} />
          )}
        </div>

        {/* Footer nav — only steps 1-4 */}
        {state.step < 5 && (
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between',
                        marginTop: 24, gap: 12 }}>
            <Button variant="ghost" size="sm" onClick={goBack} disabled={state.step === 1}
              leadingIcon={<ArrowLeft size={14} strokeWidth={1.75} />}
              style={{ visibility: state.step === 1 ? 'hidden' : 'visible' }}>
              {t('customer.bookingShell.back')}
            </Button>

            {state.step === 4 && (
              <Button variant="primary" size="md" onClick={onSubmit} loading={submitting}
                trailingIcon={!submitting ? <ArrowRight size={15} strokeWidth={1.75} /> : undefined}>
                {submitting
                  ? t('customer.bookingShell.confirming')
                  : t('customer.bookingShell.confirmCta')}
              </Button>
            )}
          </div>
        )}
      </main>

      {/* Exit confirmation sheet */}
      <Sheet open={exitOpen} onOpenChange={setExitOpen}
        title={t('customer.bookingShell.exitConfirmTitle')}
        description={t('customer.bookingShell.exitConfirmSub')}>
        <div style={{ display: 'flex', gap: 10 }}>
          <Button variant="tertiary" fullWidth onClick={() => setExitOpen(false)}>
            {t('customer.bookingShell.exitConfirmStay')}
          </Button>
          <Button variant="destructive" fullWidth onClick={() => navigate('/customer/home')}>
            {t('customer.bookingShell.exitConfirmLeave')}
          </Button>
        </div>
      </Sheet>
    </div>
  )
}
