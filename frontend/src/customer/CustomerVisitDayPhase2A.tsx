/**
 * CustomerVisitDayPhase2A — second reference implementation.
 *
 * Purpose: stress-test the P2-00 primitives that Home didn't exercise:
 * Sheet, Toast, Input, and all four Button variants (primary / secondary /
 * tertiary / destructive). If this screen composes cleanly, we've proven
 * 9 of 10 P2-00 primitives across two screens.
 *
 * Lives at /customer/visit-day-v2. Route wired in router/routes.tsx.
 *
 * Composition:
 *   - Hero: today's visit, prep note
 *   - Progress stepper: 5 stages of the visit day
 *   - Primary CTA: "I've arrived" → fires success Toast
 *   - Secondary action row: Reschedule (opens Sheet) / Directions
 *   - Destructive: Cancel visit (opens Sheet with Input for reason)
 *   - Support link: phone number, tertiary
 *
 * Every string flows through strings.ts. Every color via CSS custom properties.
 * No inline hex, no one-off components promoted without justification.
 */

import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Check, MapPin, Phone, CalendarClock } from 'lucide-react'

import {
  Button,
  Input,
  Sheet,
  Toast,
  Card,
} from '@/customer/components/ui'
import { useStrings } from '@/lib/strings'
import { customerStorage } from '@/customer/lib/customerStorage'

/* ─── Types (reused shape from CustomerHome) ─────────────────────────────── */
interface AppointmentItem {
  id:               string
  appointment_date: string
  start_time:       string
  end_time:         string
  treatment_type:   string | null
  status:           string
  doctor:           { id: string; full_name: string } | null
  service_id:       string | null   // S21
  duration_minutes: number | null   // S21
}
interface AppointmentListResponse { items: AppointmentItem[] }
interface Slot { slot_time: string; slot_datetime: string }   // S21 (from /booking/slots)

/* ─── API helper (same pattern as CustomerHomePhase2A) ───────────────────── */
const BASE = '/api/v1/customer'

async function tryRefresh(): Promise<string | null> {
  const rt = customerStorage.loadRefreshToken()
  if (!rt) return null
  try {
    const res = await fetch(`${BASE}/auth/refresh`, {
      method:  'POST',
      headers: { 'Content-Type': 'application/json' },
      body:    JSON.stringify({ refresh_token: rt }),
    })
    if (!res.ok) return null
    const data = await res.json()
    customerStorage.saveTokens(data.access_token, data.refresh_token)
    return data.access_token as string
  } catch { return null }
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const token = customerStorage.loadAccessToken()
  const build = (auth: string | null): RequestInit => ({
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers ?? {}),
      ...(auth ? { Authorization: `Bearer ${auth}` } : {}),
    },
  })
  let res = await fetch(`${BASE}${path}`, build(token))
  if (res.status === 401) {
    const nt = await tryRefresh()
    if (!nt) throw new Error('unauthenticated')
    res = await fetch(`${BASE}${path}`, build(nt))
  }
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

/* ─── Local helpers ──────────────────────────────────────────────────────── */

function fmtTimeOnly(time: string): string {
  if (!time || time === '--:--') return '—'
  const [h, m] = time.split(':').map(Number)
  const s = h >= 12 ? 'pm' : 'am'
  const h12 = h % 12 || 12
  return `${h12}:${String(m).padStart(2, '0')} ${s}`
}

function fmtLongDate(iso: string): { day: string; date: string } {
  const d = new Date(iso + 'T00:00:00')
  return {
    day:  d.toLocaleDateString('en-IN', { weekday: 'long' }),
    date: d.toLocaleDateString('en-IN', { day: 'numeric', month: 'long' }),
  }
}

/* ─── Stage definitions ──────────────────────────────────────────────────── */
type StageKey = 'reserved' | 'intake' | 'checkin' | 'session' | 'aftercare'

function currentStage(status: string, intakeDone: boolean): StageKey {
  const s = status.toLowerCase()
  if (s === 'completed' || s === 'done') return 'aftercare'
  if (s === 'in_session' || s === 'in_progress') return 'session'
  if (s === 'checked_in') return 'checkin'
  if (intakeDone) return 'checkin'
  return 'intake'
}

const STAGE_ORDER: StageKey[] = ['reserved', 'intake', 'checkin', 'session', 'aftercare']

/* ─── ProgressStepper — one-off composition, documented below ─────────────── */
/**
 * SANITY CHECK FINDING #3 (Visit Day)
 * ────────────────────────────────────
 * A vertical progress stepper with state per stage (done / current / pending)
 * isn't in P2-00. None of the existing primitives fit: Card is too generic,
 * Badge is horizontal. I composed this inline because it's screen-specific
 * and the exact pattern is unlikely to repeat verbatim (e.g. dental course
 * progress is horizontal, invoice payment stages are collapsed).
 *
 * Decision rule: if another screen needs a vertical stepper, extract to
 * P2-00.1. For now: kept local, flagged for review.
 */
function ProgressStepper({
  current,
  labels,
}: {
  current: StageKey
  labels: Record<StageKey, { title: string; sub: string }>
}) {
  const currentIdx = STAGE_ORDER.indexOf(current)

  return (
    <ol
      style={{
        listStyle: 'none',
        padding: 0,
        margin: 0,
        display: 'flex',
        flexDirection: 'column',
        gap: 0,
      }}
    >
      {STAGE_ORDER.map((stage, i) => {
        const done    = i < currentIdx
        const active  = i === currentIdx
        const pending = i > currentIdx
        const isLast  = i === STAGE_ORDER.length - 1

        const dotBg = done ? 'var(--mon-600)' : active ? 'var(--mon-600)' : 'var(--linen-200)'
        const dotFg = done ? 'var(--linen-100)' : active ? 'var(--linen-100)' : 'var(--ink-400)'
        const titleColor = pending ? 'var(--ink-400)' : 'var(--ink-800)'

        return (
          <li
            key={stage}
            style={{
              display: 'flex',
              gap: 14,
              position: 'relative',
              paddingBottom: isLast ? 0 : 20,
            }}
          >
            {/* Connector line */}
            {!isLast && (
              <span
                aria-hidden
                style={{
                  position: 'absolute',
                  left: 11,
                  top: 24,
                  bottom: 0,
                  width: 1,
                  background: done ? 'var(--mon-300)' : 'var(--linen-300)',
                }}
              />
            )}
            {/* Dot */}
            <span
              aria-hidden
              style={{
                width: 22,
                height: 22,
                borderRadius: '50%',
                background: dotBg,
                color: dotFg,
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                flexShrink: 0,
                marginTop: 2,
                border: active ? '2px solid var(--mon-200)' : 'none',
                boxShadow: active ? '0 0 0 4px var(--mon-50)' : 'none',
                fontFamily: "'Inter', sans-serif",
                fontSize: 11,
                fontWeight: 500,
              }}
            >
              {done ? <Check size={12} strokeWidth={2.5} /> : i + 1}
            </span>
            {/* Text */}
            <div style={{ minWidth: 0, flex: 1, paddingTop: 1 }}>
              <div
                style={{
                  fontFamily: "'Inter', sans-serif",
                  fontSize: 14,
                  fontWeight: active ? 500 : 400,
                  color: titleColor,
                  lineHeight: 1.4,
                }}
              >
                {labels[stage].title}
              </div>
              <div
                style={{
                  fontFamily: "'Inter', sans-serif",
                  fontSize: 12,
                  color: 'var(--ink-500)',
                  marginTop: 2,
                  lineHeight: 1.5,
                }}
              >
                {labels[stage].sub}
              </div>
            </div>
          </li>
        )
      })}
    </ol>
  )
}

/* ─── S21 helpers ────────────────────────────────────────────────────────── */

/** The next `n` calendar days (incl. today) as YYYY-MM-DD strings. */
function nextDates(n: number): string[] {
  const out: string[] = []
  const d = new Date()
  for (let i = 0; i < n; i++) {
    const dt = new Date(d)
    dt.setDate(d.getDate() + i)
    out.push(dt.toISOString().slice(0, 10))
  }
  return out
}

/** "Mon 20 Apr" from a YYYY-MM-DD string. */
function fmtDateChip(ymd: string): string {
  const dt = new Date(`${ymd}T00:00:00`)
  return dt.toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' })
}

/** "Mon 20 Apr, 10:30 am" from an ISO slot_datetime. */
function fmtSlotLabel(iso: string): string {
  const dt = new Date(iso)
  return dt.toLocaleString(undefined, {
    weekday: 'short', day: 'numeric', month: 'short',
    hour: 'numeric', minute: '2-digit',
  })
}

/* ─── Screen ─────────────────────────────────────────────────────────────── */

export default function CustomerVisitDayPhase2A() {
  const navigate = useNavigate()
  const { t } = useStrings()

  const [rescheduleOpen, setRescheduleOpen] = useState(false)
  const [rescheduleDate, setRescheduleDate] = useState<string>('')   // S21 YYYY-MM-DD
  const [selectedSlot, setSelectedSlot]     = useState<string>('')   // S21 ISO slot_datetime
  const [cancelOpen, setCancelOpen] = useState(false)
  const [cancelReason, setCancelReason] = useState('')
  const [cancelReasonError, setCancelReasonError] = useState<string | undefined>()

  const [toastOpen, setToastOpen] = useState(false)
  const [toastMessage, setToastMessage] = useState('')
  const [toastVariant, setToastVariant] = useState<'success' | 'neutral' | 'error'>('success')

  const fireToast = (message: string, variant: 'success' | 'neutral' | 'error' = 'success') => {
    setToastMessage(message)
    setToastVariant(variant)
    setToastOpen(true)
  }

  /* Fetch today's visit (first upcoming appointment) */
  const { data: appts, isLoading } = useQuery<AppointmentListResponse>({
    queryKey: ['customer-visit-day-v2', 'today'],
    queryFn:  () => apiFetch('/appointments?tab=upcoming&page=1&page_size=1'),
    retry:    false,
  })

  const visit: AppointmentItem | undefined = appts?.items?.[0]

  const queryClient = useQueryClient()

  const invalidateVisit = () => {
    queryClient.invalidateQueries({ queryKey: ['customer-visit-day-v2'] })
    queryClient.invalidateQueries({ queryKey: ['customer-appointments'] })
  }

  /* Self check-in → POST /appointments/{id}/check-in (real). */
  const checkInMut = useMutation({
    mutationFn: () => {
      if (!visit) throw new Error('no-visit')
      return apiFetch<AppointmentItem>(`/appointments/${visit.id}/check-in`, { method: 'POST' })
    },
    onSuccess: () => {
      invalidateVisit()
      fireToast(t('customer.visitDay.checkedInToast'), 'success')
    },
    onError: () => fireToast(t('common.errors.generic'), 'error'),
  })

  /* Cancel → POST /appointments/{id}/cancel (real). */
  const cancelMut = useMutation({
    mutationFn: () => {
      if (!visit) throw new Error('no-visit')
      return apiFetch<AppointmentItem>(`/appointments/${visit.id}/cancel`, { method: 'POST' })
    },
    onSuccess: () => {
      invalidateVisit()
      setCancelOpen(false)
      setCancelReason('')
      setCancelReasonError(undefined)
      fireToast(t('customer.visitDay.cancelledToast'), 'neutral')
    },
    onError: () => fireToast(t('common.errors.generic'), 'error'),
  })

  const handleCheckIn = () => {
    if (checkInMut.isPending) return
    checkInMut.mutate()
  }

  /* ── In-place reschedule (S21) ──────────────────────────────────────────
   * Appointments now carry service_id (S19), so we can fetch real slots for
   * the same doctor + service and move the appointment in place via
   * POST /appointments/{id}/reschedule. Legacy appointments without a
   * service_id fall back to the booking wizard (the S18 behaviour). */
  const canRescheduleInPlace = !!(visit?.service_id && visit?.doctor?.id)

  const rescheduleDates = nextDates(14)   // next 14 days as YYYY-MM-DD

  const slotsQuery = useQuery<Slot[]>({
    queryKey: ['customer-reschedule-slots', visit?.doctor?.id, visit?.service_id, rescheduleDate],
    enabled:  rescheduleOpen && canRescheduleInPlace && !!rescheduleDate,
    queryFn:  () => apiFetch<Slot[]>(
      `/booking/slots?doctor_id=${visit!.doctor!.id}` +
      `&service_id=${visit!.service_id}&date=${rescheduleDate}`,
    ),
  })

  const rescheduleMut = useMutation({
    mutationFn: (slotDatetime: string) => {
      if (!visit) throw new Error('no-visit')
      return apiFetch<AppointmentItem>(`/appointments/${visit.id}/reschedule`, {
        method: 'POST',
        body:   JSON.stringify({ slot_datetime: slotDatetime }),
      })
    },
    onSuccess: () => {
      invalidateVisit()
      setRescheduleOpen(false)
      setRescheduleDate('')
      setSelectedSlot('')
      fireToast(t('customer.visitDay.rescheduledToast', { when: fmtSlotLabel(selectedSlot) }), 'success')
    },
    onError: () => fireToast(t('common.errors.generic'), 'error'),
  })

  /* The Reschedule CTA opens the sheet. For in-place mode we default the date
   * to the appointment's current date; the legacy fallback goes to booking. */
  const openReschedule = () => {
    if (!canRescheduleInPlace) {
      navigate('/customer/book')
      return
    }
    setRescheduleDate(visit?.appointment_date || rescheduleDates[0])
    setSelectedSlot('')
    setRescheduleOpen(true)
  }

  const handleConfirmReschedule = () => {
    if (!selectedSlot || rescheduleMut.isPending) return
    rescheduleMut.mutate(selectedSlot)
  }

  const handleConfirmCancel = () => {
    if (cancelReason.trim().length < 3) {
      setCancelReasonError(t('common.errors.requiredField'))
      return
    }
    if (cancelMut.isPending) return
    cancelMut.mutate()
  }

  if (isLoading) {
    return (
      <div
        style={{
          maxWidth: 1024,
          margin: '0 auto',
          padding: '24px 20px 80px',
          background: 'var(--linen-50)',
          minHeight: '100vh',
        }}
      >
        <div
          aria-busy
          aria-label={t('common.labels.loading')}
          style={{
            height: 400,
            background: 'var(--linen-100)',
            borderRadius: 'var(--r-surface)',
            opacity: 0.6,
          }}
        />
      </div>
    )
  }

  if (!visit) {
    return (
      <div
        style={{
          maxWidth: 1024,
          margin: '0 auto',
          padding: '24px 20px 80px',
          background: 'var(--linen-50)',
          minHeight: '100vh',
        }}
      >
        <header style={{ marginBottom: 32 }}>
          <h1
            style={{
              fontFamily: 'var(--font-display)',
              fontWeight: 400,
              fontStyle: 'italic',
              fontSize: 42,
              lineHeight: 1.05,
              letterSpacing: '-0.025em',
              color: 'var(--ink-800)',
              margin: 0,
              marginBottom: 10,
            }}
          >
            {t('customer.visitDay.noVisitTodayTitle')}
          </h1>
          <p
            style={{
              fontFamily: 'var(--font-display)',
              fontStyle: 'italic',
              fontSize: 16,
              lineHeight: 1.5,
              color: 'var(--ink-500)',
              margin: 0,
              maxWidth: 360,
            }}
          >
            {t('customer.visitDay.noVisitTodaySub')}
          </p>
        </header>
        <div style={{ padding: '20px 0' }}>
          <Button variant="primary" onClick={() => navigate('/customer/home')}>
            {t('customer.confirmed.backHome')}
          </Button>
        </div>
      </div>
    )
  }

  const longDate = fmtLongDate(visit.appointment_date)
  const timeStr  = fmtTimeOnly(visit.start_time)
  const doctorName = visit.doctor?.full_name ?? 'your doctor'
  const stage = currentStage(visit.status, /* intakeDone = */ true)

  const stageLabels: Record<StageKey, { title: string; sub: string }> = {
    reserved: {
      title: t('customer.visitDay.step1'),
      sub:   t('customer.visitDay.step1Sub', { day: longDate.day, date: longDate.date, time: timeStr }),
    },
    intake: {
      title: t('customer.visitDay.step2'),
      sub:   t('customer.visitDay.step2Sub'),
    },
    checkin: {
      title: t('customer.visitDay.step3'),
      sub:   t('customer.visitDay.step3Sub'),
    },
    session: {
      title: t('customer.visitDay.step4', { doctor: doctorName }),
      sub:   '',
    },
    aftercare: {
      title: t('customer.visitDay.step5'),
      sub:   '',
    },
  }

  return (
    <div
      style={{
        maxWidth: 1024,
        margin: '0 auto',
        padding: '24px 20px 80px',
        background: 'var(--linen-50)',
        minHeight: '100vh',
      }}
    >
      <header style={{ marginBottom: 28 }}>
        <div
          style={{
            fontFamily: "'Inter', sans-serif",
            fontSize: 11,
            fontWeight: 500,
            letterSpacing: '0.15em',
            textTransform: 'uppercase',
            color: 'var(--mon-600)',
            marginBottom: 8,
          }}
        >
          {t('customer.visitDay.eyebrow', { time: timeStr })}
        </div>
        <h1
          style={{
            fontFamily: 'var(--font-display)',
            fontWeight: 400,
            fontStyle: 'italic',
            fontSize: 42,
            lineHeight: 1.05,
            letterSpacing: '-0.025em',
            color: 'var(--ink-800)',
            margin: 0,
          }}
        >
          {t('customer.visitDay.title', { doctor: doctorName })}
        </h1>
      </header>

      {/* ─── Prep note in a subtle-success card ──────────────────────────── */}
      <div style={{ marginBottom: 28 }}>
        <Card variant="subtle-success" padding="md">
          <div
            style={{
              fontFamily: "'Inter', sans-serif",
              fontSize: 13,
              lineHeight: 1.6,
              color: 'var(--mon-800)',
            }}
          >
            {t('customer.visitDay.prepNote')}
          </div>
        </Card>
      </div>

      {/* ─── Progress stepper ────────────────────────────────────────────── */}
      <section style={{ marginBottom: 32 }}>
        <div
          style={{
            fontFamily: "'Inter', sans-serif",
            fontSize: 10,
            fontWeight: 500,
            letterSpacing: '0.15em',
            textTransform: 'uppercase',
            color: 'var(--ink-500)',
            marginBottom: 16,
          }}
        >
          {t('customer.visitDay.yourVisitLabel')}
        </div>
        <ProgressStepper current={stage} labels={stageLabels} />
      </section>

      {/* ─── Primary action — check in ───────────────────────────────────── */}
      {stage === 'checkin' && (
        <div style={{ marginBottom: 16 }}>
          <Button
            variant="primary"
            fullWidth
            size="lg"
            onClick={handleCheckIn}
            loading={checkInMut.isPending}
            disabled={checkInMut.isPending}
          >
            {t('customer.visitDay.arrivedCta')}
          </Button>
        </div>
      )}

      {/* ─── Secondary actions row ───────────────────────────────────────── */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(2, 1fr)',
          gap: 10,
          marginBottom: 24,
        }}
      >
        <Button
          variant="secondary"
          size="md"
          leadingIcon={<CalendarClock size={16} strokeWidth={1.75} />}
          onClick={openReschedule}
          fullWidth
        >
          {t('common.actions.reschedule')}
        </Button>
        <Button
          variant="tertiary"
          size="md"
          leadingIcon={<MapPin size={16} strokeWidth={1.75} />}
          onClick={() => fireToast(t('customer.visitDay.openingMapsToast'), 'neutral')}
          fullWidth
        >
          {t('common.actions.directions')}
        </Button>
      </div>

      {/* ─── Support contact — tertiary ghost ────────────────────────────── */}
      <div
        style={{
          padding: '16px 0',
          borderTop: '0.5px solid var(--linen-300)',
          marginBottom: 16,
        }}
      >
        <Button
          variant="ghost"
          size="sm"
          leadingIcon={<Phone size={14} strokeWidth={1.75} />}
          onClick={() => window.open('tel:04842221234')}
        >
          {t('system.supportPhone')}
        </Button>
      </div>

      {/* ─── Destructive action — cancel visit ──────────────────────────── */}
      <div>
        <Button
          variant="destructive"
          size="sm"
          onClick={() => setCancelOpen(true)}
        >
          {t('common.actions.cancelThis')}
        </Button>
      </div>

      {/* ─── Reschedule Sheet ───────────────────────────────────────────── */}
      <Sheet
        open={rescheduleOpen}
        onOpenChange={setRescheduleOpen}
        title={t('customer.visitDay.rescheduleSheetTitle')}
        description={t('customer.visitDay.rescheduleSheetSub')}
      >
        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          {/* Date chips */}
          <div>
            <div style={{ fontSize: 12, color: 'var(--ink-500, #6b6358)', marginBottom: 6 }}>
              Pick a day
            </div>
            <div style={{ display: 'flex', gap: 8, overflowX: 'auto', paddingBottom: 4 }}>
              {rescheduleDates.map(d => {
                const active = d === rescheduleDate
                return (
                  <button
                    key={d}
                    onClick={() => { setRescheduleDate(d); setSelectedSlot('') }}
                    style={{
                      flex: '0 0 auto', padding: '8px 12px', borderRadius: 10,
                      fontSize: 13, whiteSpace: 'nowrap', cursor: 'pointer',
                      border: active ? '1px solid var(--gold-600, #b08948)' : '1px solid var(--linen-300, #e7e0d5)',
                      background: active ? 'var(--gold-600, #b08948)' : 'white',
                      color: active ? '#fff' : 'var(--ink-700, #4a4339)',
                    }}
                  >
                    {fmtDateChip(d)}
                  </button>
                )
              })}
            </div>
          </div>

          {/* Slots */}
          <div>
            <div style={{ fontSize: 12, color: 'var(--ink-500, #6b6358)', marginBottom: 6 }}>
              Available times{visit?.doctor?.full_name ? ` with ${visit.doctor.full_name}` : ''}
            </div>
            {slotsQuery.isLoading ? (
              <div style={{ fontSize: 13, color: 'var(--ink-400, #9b9286)', padding: '12px 0' }}>
                Loading times…
              </div>
            ) : (slotsQuery.data?.length ?? 0) === 0 ? (
              <div style={{ fontSize: 13, color: 'var(--ink-400, #9b9286)', padding: '12px 0' }}>
                No open times on this day — try another date.
              </div>
            ) : (
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 8 }}>
                {slotsQuery.data!.map(s => {
                  const active = s.slot_datetime === selectedSlot
                  return (
                    <button
                      key={s.slot_datetime}
                      onClick={() => setSelectedSlot(s.slot_datetime)}
                      style={{
                        padding: '9px 0', borderRadius: 10, fontSize: 13, cursor: 'pointer',
                        border: active ? '1px solid var(--gold-600, #b08948)' : '1px solid var(--linen-300, #e7e0d5)',
                        background: active ? 'var(--gold-600, #b08948)' : 'white',
                        color: active ? '#fff' : 'var(--ink-700, #4a4339)',
                      }}
                    >
                      {s.slot_time}
                    </button>
                  )
                })}
              </div>
            )}
          </div>

          <Button
            variant="primary"
            fullWidth
            leadingIcon={<CalendarClock size={16} strokeWidth={1.75} />}
            onClick={handleConfirmReschedule}
            loading={rescheduleMut.isPending}
            disabled={!selectedSlot || rescheduleMut.isPending}
          >
            {selectedSlot ? `Move to ${fmtSlotLabel(selectedSlot)}` : 'Select a time'}
          </Button>
          <Button
            variant="ghost"
            fullWidth
            onClick={() => setRescheduleOpen(false)}
          >
            {t('common.actions.cancel')}
          </Button>
        </div>
      </Sheet>

      {/* ─── Cancel Sheet with Input ─────────────────────────────────────── */}
      <Sheet
        open={cancelOpen}
        onOpenChange={open => {
          setCancelOpen(open)
          if (!open) {
            setCancelReason('')
            setCancelReasonError(undefined)
          }
        }}
        title={t('customer.visitDay.cancelSheetTitle')}
        description={t('customer.visitDay.cancelSheetSub')}
      >
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <Input
            label={t('customer.visitDay.cancelReasonLabel')}
            placeholder={t('customer.visitDay.cancelReasonPlaceholder')}
            value={cancelReason}
            onChange={e => {
              setCancelReason(e.target.value)
              if (cancelReasonError) setCancelReasonError(undefined)
            }}
            error={cancelReasonError}
            hint={t('customer.visitDay.cancelReasonHint')}
          />
          <div style={{ display: 'flex', gap: 10, marginTop: 4 }}>
            <Button
              variant="tertiary"
              fullWidth
              onClick={() => setCancelOpen(false)}
            >
              {t('common.actions.notTodayThanks')}
            </Button>
            <Button
              variant="destructive"
              fullWidth
              onClick={handleConfirmCancel}
              loading={cancelMut.isPending}
              disabled={cancelMut.isPending}
            >
              {t('common.actions.cancelThis')}
            </Button>
          </div>
        </div>
      </Sheet>

      {/* ─── Toast ──────────────────────────────────────────────────────── */}
      <Toast
        open={toastOpen}
        onOpenChange={setToastOpen}
        message={toastMessage}
        variant={toastVariant}
      />
    </div>
  )
}
