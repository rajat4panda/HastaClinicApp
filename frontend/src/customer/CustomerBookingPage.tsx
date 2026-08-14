/**
 * CustomerBookingPage — redesigned, unified light theme.
 *
 * The old page was dark slate-900 (jarring vs the rest of the portal).
 * Now it matches the rest of the portal and feels like one coherent app.
 *
 * NOTE: this page is rendered OUTSIDE CustomerLayout so the wizard can use
 * the full viewport without the persistent navigation competing for attention.
 */
import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { useCustomerAuthStore } from '@/customer/auth/customerAuthStore'
import { bookingApi } from '@/lib/bookingApi'
import type { BookingDoctor, BookingOut } from '@/lib/bookingApi'
import customerApi from '@/customer/lib/customerApi'
import { BookingProgress } from '@/components/booking/BookingProgress'
import { StepService }     from '@/components/booking/StepService'
import type { ServiceItem } from '@/components/booking/StepService'
import { StepDoctor }      from '@/components/booking/StepDoctor'
import { StepSlot }        from '@/components/booking/StepSlot'
import { StepDetails }     from '@/components/booking/StepDetails'
import type { PatientDetails } from '@/components/booking/StepDetails'
import { StepConfirm }     from '@/components/booking/StepConfirm'
import { HastaMark, IconX, IconArrowLeft, IconArrowRight } from '@/customer/components/icons'

type Step = 1 | 2 | 3 | 4 | 5

interface WizardState {
  step:    Step
  service: ServiceItem   | null
  doctor:  BookingDoctor | null
  slot:    string        | null
  details: PatientDetails
  booking: BookingOut    | null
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

export default function CustomerBookingPage() {
  const { customer } = useCustomerAuthStore()
  const navigate     = useNavigate()
  const [searchParams] = useSearchParams()
  const preselectServiceId = searchParams.get('service_id')

  const [state, setState] = useState<WizardState>({
    step:    1,
    service: null,
    doctor:  null,
    slot:    null,
    details: {
      name:  customer?.full_name ?? '',
      phone: customer?.phone     ?? '',
      email: customer?.email     ?? '',
      notes: '',
    },
    booking: null,
  })

  const [detailErrors, setDetailErrors] = useState<Partial<PatientDetails>>({})
  const [submitting,   setSubmitting]   = useState(false)
  const [submitError,  setSubmitError]  = useState<string | null>(null)

  const update = (patch: Partial<WizardState>) =>
    setState(prev => ({ ...prev, ...patch }))

  /* Preselect service if `?service_id=…` came from the Service Detail page */
  useEffect(() => {
    if (!preselectServiceId || state.service) return
    const bid = localStorage.getItem('hasta_branch_id') || ''
    if (!bid) return
    customerApi
      .get<ServiceItem>(`/services/${preselectServiceId}`, { params: { branch_id: bid } })
      .then(r => update({ service: r.data, step: 2 }))
      .catch(() => { /* fall through to normal service picking */ })
  }, [preselectServiceId]) // eslint-disable-line react-hooks/exhaustive-deps

  const branchId = localStorage.getItem('hasta_branch_id') || ''

  const onServiceSelect = (service: ServiceItem) =>
    update({ service, doctor: null, slot: null, step: 2 })
  const onDoctorSelect  = (doctor: BookingDoctor) => update({ doctor, slot: null, step: 3 })
  const onSlotSelect    = (slot: string)          => update({ slot, step: 4 })

  const onDetailsChange = (details: PatientDetails) => {
    update({ details })
    if (Object.keys(detailErrors).length) setDetailErrors(validateDetails(details))
  }

  const onSubmit = async () => {
    const errors = validateDetails(state.details)
    if (Object.keys(errors).length) { setDetailErrors(errors); return }
    if (!state.service || !state.doctor || !state.slot || !branchId) return

    setSubmitting(true); setSubmitError(null)
    try {
      const booking = await bookingApi.createBooking({
        service_id:    state.service.id,
        branch_id:     branchId,
        doctor_id:     state.doctor.id,
        slot_datetime: state.slot,
        patient_name:  state.details.name.trim(),
        patient_phone: state.details.phone.trim(),
        patient_email: state.details.email.trim() || undefined,
        notes:         state.details.notes.trim()  || undefined,
      })
      /* S35-FIX: createBooking returns BookingOut | BookingDepositOut. This
         legacy flow has no Razorpay step, so it cannot complete a booking that
         demands a deposit. Narrow on the discriminant and fail loudly rather
         than casting — a cast would drop the user on a "confirmed" screen for
         an appointment that is still unpaid and will be swept by the slot
         release job. The Phase2A flow at /customer/book handles deposits. */
      if (booking.deposit_required) {
        setSubmitError(
          'This service requires a deposit. Please use the current booking flow to complete payment.',
        )
        return
      }
      update({ booking, step: 5 })
    } catch (e: any) {
      setSubmitError(e.response?.data?.detail ?? e.message ?? 'Booking failed. Please try again.')
    } finally {
      setSubmitting(false)
    }
  }

  const onNewBooking = () => setState(prev => ({
    ...prev,
    step: 1, service: null, doctor: null, slot: null, booking: null,
    details: {
      name:  customer?.full_name ?? '',
      phone: customer?.phone     ?? '',
      email: customer?.email     ?? '',
      notes: '',
    },
  }))

  const goBack = () => {
    if (state.step > 1 && state.step < 5) update({ step: (state.step - 1) as Step })
  }

  return (
    <div className="hasta-customer min-h-screen flex flex-col">
      {/* Header */}
      <header
        className="sticky top-0 z-20 border-b"
        style={{
          background: 'rgba(250, 248, 245, 0.88)',
          borderColor: 'var(--c-line)',
          backdropFilter: 'saturate(140%) blur(10px)',
          WebkitBackdropFilter: 'saturate(140%) blur(10px)',
        }}
      >
        <div className="max-w-3xl mx-auto px-5 lg:px-8 py-3.5 flex items-center justify-between gap-4">
          <div className="flex items-center gap-2.5">
            <HastaMark size={28} />
            <div className="leading-tight">
              <p className="font-display text-[15px]" style={{ color: 'var(--c-ink)' }}>
                Book an appointment
              </p>
              {state.step < 5 && (
                <p
                  className="text-[11px] tracking-[0.14em] uppercase"
                  style={{ color: 'var(--c-ink-muted)' }}
                >
                  Step {state.step} of 4
                </p>
              )}
            </div>
          </div>
          <button
            onClick={() => navigate('/customer/home')}
            className="p-2 rounded-full hover:bg-black/5 transition-colors"
            style={{ color: 'var(--c-ink-muted)' }}
            aria-label="Close"
          >
            <IconX size={18} />
          </button>
        </div>
      </header>

      {/* Main */}
      <main className="flex-1 w-full max-w-3xl mx-auto px-5 lg:px-8 py-6 lg:py-10">
        {state.step < 5 && (
          <BookingProgress
            current={state.step}
            onStepClick={step => {
              if (step < state.step) update({ step: step as Step })
            }}
          />
        )}

        <div
          className={state.step < 5
            ? "rounded-[20px] border p-5 lg:p-7"
            : ""}
          style={state.step < 5 ? {
            background: 'var(--c-bg-elev)',
            borderColor: 'var(--c-line)',
            boxShadow: 'var(--c-shadow-sm)',
          } : undefined}
        >
          {state.step === 1 && (
            <StepService selected={state.service} onSelect={onServiceSelect} />
          )}
          {state.step === 2 && state.service && (
            <StepDoctor
              service={state.service}
              selected={state.doctor}
              onSelect={onDoctorSelect}
            />
          )}
          {state.step === 3 && state.service && state.doctor && (
            <StepSlot
              service={state.service}
              doctor={state.doctor}
              selectedSlot={state.slot}
              onSelect={onSlotSelect}
            />
          )}
          {state.step === 4 && state.service && state.doctor && state.slot && (
            <div className="space-y-4">
              <StepDetails
                service={state.service}
                doctor={state.doctor}
                slot={state.slot}
                details={state.details}
                onChange={onDetailsChange}
                errors={detailErrors}
              />
              {submitError && (
                <div
                  className="rounded-[12px] p-3 text-[13px]"
                  style={{ background: 'var(--c-rose-ghost)', color: 'var(--c-rose)' }}
                >
                  {submitError}
                </div>
              )}
            </div>
          )}
          {state.step === 5 && state.booking && (
            <StepConfirm booking={state.booking} onNewBooking={onNewBooking} />
          )}
        </div>

        {/* Footer nav */}
        {state.step < 5 && (
          <div className="flex items-center justify-between mt-6">
            <button
              onClick={goBack}
              disabled={state.step === 1}
              className="flex items-center gap-1.5 px-4 py-2.5 rounded-full text-[13px] font-medium transition-colors disabled:invisible"
              style={{ color: 'var(--c-ink-soft)' }}
            >
              <IconArrowLeft size={14} />
              Back
            </button>

            {state.step === 4 && (
              <button
                onClick={onSubmit}
                disabled={submitting}
                className="flex items-center gap-2 px-6 py-3 rounded-full font-medium text-[14px] transition-colors disabled:opacity-50"
                style={{ background: 'var(--c-teal)', color: '#FAF8F5' }}
              >
                {submitting ? (
                  <>
                    <span
                      className="w-4 h-4 rounded-full border-2 animate-spin"
                      style={{ borderColor: 'rgba(250,248,245,0.3)', borderTopColor: '#FAF8F5' }}
                    />
                    Confirming…
                  </>
                ) : (
                  <>
                    Confirm booking
                    <IconArrowRight size={15} />
                  </>
                )}
              </button>
            )}
          </div>
        )}
      </main>
    </div>
  )
}
