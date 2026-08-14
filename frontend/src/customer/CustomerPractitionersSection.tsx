/**
 * CustomerPractitionersSection — P2-07.
 *
 * Inline practitioners + slot picker rendered on CustomerServiceDetailPagePhase2A
 * below the service info sections. Lets the customer see who is available and
 * pre-select a slot before the booking wizard opens, so the wizard can skip
 * straight to the details step.
 *
 * Design contract:
 *   - Visually identical to StepDoctorPhase2A / StepSlotPhase2A (same tokens,
 *     same avatar, same tile, same calendar). Nothing new is invented.
 *   - Doctor tile selection toggles: tapping the same tile again deselects and
 *     collapses the slot calendar.
 *   - Slot selection does NOT lock the slot (locking happens inside the wizard
 *     once the customer commits). It only signals intent upward.
 *   - onSelectionChange fires on every doctor/slot change so the parent can
 *     update its Book CTA label and URL params.
 *
 * Props:
 *   serviceId          — used by bookingApi.getDoctors + bookingApi.getSlots
 *   branchId           — forwarded from useBranchId()
 *   onSelectionChange  — (doctor, slot) whenever either changes; null clears
 */

import { useCallback, useEffect, useState } from 'react'
import {
  ChevronLeft,
  ChevronRight,
  AlertCircle,
  Check,
  Clock,
} from 'lucide-react'

import { EmptyState }  from '@/customer/components/ui'
import { useStrings }  from '@/lib/strings'
import { bookingApi }  from '@/lib/bookingApi'
import type { BookingDoctor, SlotOut } from '@/lib/bookingApi'

/* ─── Types ──────────────────────────────────────────────────────────────── */

export interface PractitionerSelection {
  doctor:       BookingDoctor
  scheduledAt:  string   // ISO datetime of chosen slot
}

interface Props {
  serviceId:         string
  branchId:          string | null
  onSelectionChange: (sel: PractitionerSelection | null) => void
}

/* ─── Date helpers (identical to StepSlotPhase2A) ────────────────────────── */

function isoDate(d: Date): string {
  return [
    d.getFullYear(),
    String(d.getMonth() + 1).padStart(2, '0'),
    String(d.getDate()).padStart(2, '0'),
  ].join('-')
}
function addDays(d: Date, n: number): Date {
  const r = new Date(d); r.setDate(r.getDate() + n); return r
}
function addMonths(d: Date, n: number): Date {
  const r = new Date(d); r.setMonth(r.getMonth() + n); return r
}
function buildMonthMatrix(anchor: Date): Date[][] {
  const first = new Date(anchor.getFullYear(), anchor.getMonth(), 1)
  const dow   = first.getDay()
  const start = new Date(first)
  start.setDate(first.getDate() - (dow === 0 ? 6 : dow - 1))
  return Array.from({ length: 6 }, (_, w) =>
    Array.from({ length: 7 }, (_, d) => addDays(start, w * 7 + d)),
  )
}
const DAY_LABELS = ['Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa', 'Su']

/* ─── Avatar (same pattern as StepDoctorPhase2A) ─────────────────────────── */

function Avatar({ name, photoUrl }: { name: string; photoUrl?: string }) {
  const [imgError, setImgError] = useState(false)

  const initials = name
    .split(' ')
    .slice(0, 2)
    .map(w => w[0] ?? '')
    .join('')
    .toUpperCase() || '·'

  if (photoUrl && !imgError) {
    return (
      <div
        aria-hidden
        style={{
          width: 52, height: 52, borderRadius: '50%',
          overflow: 'hidden', flexShrink: 0,
          background: 'var(--color-border)',
        }}
      >
        <img
          src={photoUrl}
          alt=""
          onError={() => setImgError(true)}
          style={{ width: '100%', height: '100%', objectFit: 'cover' }}
        />
      </div>
    )
  }

  return (
    <div
      aria-hidden
      style={{
        width: 52, height: 52, borderRadius: '50%',
        background: 'var(--color-primary-lt)', color: 'var(--mon-700)',
        display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
        fontFamily: "var(--font-sans)",
        fontSize: 15, fontWeight: 500, flexShrink: 0, letterSpacing: '0.04em',
      }}
    >
      {initials}
    </div>
  )
}

/* ─── Language chips ─────────────────────────────────────────────────────── */

function LanguageChips({ languages }: { languages: string }) {
  const codes = languages
    .split(',')
    .map(s => s.trim().toUpperCase())
    .filter(Boolean)
    .slice(0, 4)
  if (codes.length === 0) return null
  return (
    <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap', marginTop: 4 }}>
      {codes.map(code => (
        <span
          key={code}
          style={{
            fontFamily: "var(--font-sans)",
            fontSize: 10, fontWeight: 500, letterSpacing: '0.08em',
            color: 'var(--ink-500)', background: 'var(--color-border)',
            borderRadius: 4, padding: '1px 5px',
          }}
        >
          {code}
        </span>
      ))}
    </div>
  )
}

/* ─── Doctor tile ─────────────────────────────────────────────────────────── */

function DoctorTile({
  doctor, selected, onClick,
}: {
  doctor:   BookingDoctor
  selected: boolean
  onClick:  () => void
}) {
  const hasProfile = !!(doctor.bio || doctor.years_experience || doctor.languages)

  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={selected}
      style={{
        width: '100%', textAlign: 'left',
        padding: hasProfile ? '16px 16px 14px' : 16,
        borderRadius: 'var(--radius-lg)',
        background:  selected ? 'var(--color-primary-lt)' : '#FFFFFF',
        border: `0.5px solid ${selected ? 'var(--mon-700)' : 'var(--color-border)'}`,
        boxShadow: selected
          ? '0 0 0 3px rgba(20, 72, 194, 0.12)'
          : '0 1px 2px rgba(26, 31, 42, 0.04)',
        cursor: 'pointer',
        display: 'flex',
        alignItems: hasProfile ? 'flex-start' : 'center',
        gap: 14,
        transition:
          'background var(--transition-fast), ' +
          'border-color var(--transition-fast), ' +
          'box-shadow var(--transition-fast)',
      }}
    >
      <Avatar name={doctor.full_name} photoUrl={doctor.photo_url} />

      <div style={{ flex: 1, minWidth: 0 }}>
        <div
          style={{
            fontFamily: "var(--font-sans)",
            fontSize: 17, fontWeight: 400, lineHeight: 1.25,
            color: 'var(--ink-800)',
            overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
          }}
        >
          Dr. {doctor.full_name}
        </div>

        {(doctor.specialization || doctor.years_experience) && (
          <div
            style={{
              fontFamily: "var(--font-sans)",
              fontSize: 12.5, color: 'var(--ink-500)', marginTop: 2,
              display: 'flex', alignItems: 'center', gap: 6, overflow: 'hidden',
            }}
          >
            {doctor.specialization && (
              <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                {doctor.specialization}
              </span>
            )}
            {doctor.specialization && doctor.years_experience && (
              <span aria-hidden style={{ color: 'var(--color-border-2)' }}>·</span>
            )}
            {doctor.years_experience && (
              <span style={{ whiteSpace: 'nowrap', flexShrink: 0 }}>
                {doctor.years_experience} yrs
              </span>
            )}
          </div>
        )}

        {doctor.bio && (
          <div
            style={{
              fontFamily: "var(--font-sans)",
              fontSize: 12, lineHeight: 1.5, color: 'var(--ink-500)', marginTop: 5,
              display: '-webkit-box',
              WebkitLineClamp: 2,
              WebkitBoxOrient: 'vertical',
              overflow: 'hidden',
            }}
          >
            {doctor.bio}
          </div>
        )}

        {doctor.languages && <LanguageChips languages={doctor.languages} />}
      </div>

      {selected && (
        <span
          aria-label="Selected"
          style={{
            width: 24, height: 24, borderRadius: '50%',
            background: 'var(--mon-700)', color: 'var(--linen-100)',
            display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
            flexShrink: 0, marginTop: hasProfile ? 2 : 0,
          }}
        >
          <Check size={13} strokeWidth={2.5} />
        </span>
      )}
    </button>
  )
}

/* ─── Loading skeleton ────────────────────────────────────────────────────── */

function SkeletonList() {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      {Array.from({ length: 3 }).map((_, i) => (
        <div
          key={i}
          aria-busy
          style={{
            height: 76,
            background: 'var(--linen-100)',
            borderRadius: 'var(--radius-lg)',
            opacity: 0.6,
          }}
        />
      ))}
    </div>
  )
}

/* ─── Inline slot calendar ────────────────────────────────────────────────── */

function SlotCalendar({
  doctor,
  serviceId,
  selectedSlot,
  onSlotSelect,
}: {
  doctor:        BookingDoctor
  serviceId:     string
  selectedSlot:  string | null
  onSlotSelect:  (iso: string) => void
}) {
  const { t } = useStrings()

  const today = new Date(); today.setHours(0, 0, 0, 0)
  const maxDate = addDays(today, 90)

  const [selectedDate, setSelectedDate] = useState<Date>(today)
  const [viewMonth,    setViewMonth]    = useState<Date>(
    new Date(today.getFullYear(), today.getMonth(), 1),
  )
  const [slots,    setSlots]    = useState<SlotOut[]>([])
  const [loading,  setLoading]  = useState(false)
  const [error,    setError]    = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)

  const fetchSlots = useCallback(async (d: Date) => {
    setLoading(true); setError(null)
    try {
      const result = await bookingApi.getSlots(doctor.id, serviceId, isoDate(d))
      setSlots(result)
    } catch (e: unknown) {
      const err = e as { response?: { data?: { detail?: string } }; message?: string }
      setError(err.response?.data?.detail ?? err.message ?? t('customer.bookingStepSlot.loadErrorSub'))
    } finally {
      setLoading(false)
    }
  }, [doctor.id, serviceId, t])

  useEffect(() => {
    fetchSlots(selectedDate)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fetchSlots, selectedDate, reloadKey])

  const weeks      = buildMonthMatrix(viewMonth)
  const canPrev    = viewMonth > new Date(today.getFullYear(), today.getMonth(), 1)
  const canNext    = viewMonth < new Date(maxDate.getFullYear(), maxDate.getMonth(), 1)
  const availCount = slots.filter(s => s.available).length

  return (
    <div
      style={{
        marginTop: 20,
        borderTop: '0.5px solid var(--color-border)',
        paddingTop: 20,
        animation: 'practitioner-fade-in 0.2s ease',
      }}
    >
      {/* "Available with..." label */}
      <div
        style={{
          fontFamily: "var(--font-sans)",
          fontSize: 10, fontWeight: 500, letterSpacing: '0.15em',
          textTransform: 'uppercase', color: 'var(--ink-500)', marginBottom: 16,
        }}
      >
        Available with Dr. {doctor.full_name.split(' ')[0]}
      </div>

      {/* Calendar */}
      <div
        style={{
          background: '#FFFFFF',
          border: '0.5px solid var(--color-border)',
          borderRadius: 'var(--radius-lg)',
          padding: 16,
          marginBottom: 20,
        }}
      >
        {/* Month header */}
        <div
          style={{
            display: 'flex', alignItems: 'center',
            justifyContent: 'space-between', marginBottom: 12,
          }}
        >
          <button
            type="button"
            disabled={!canPrev}
            onClick={() => canPrev && setViewMonth(addMonths(viewMonth, -1))}
            aria-label={t('customer.bookingStepSlot.prevMonth')}
            style={{
              width: 32, height: 32, borderRadius: 'var(--radius-full)',
              background: 'transparent', border: 'none',
              color: 'var(--ink-500)',
              cursor: canPrev ? 'pointer' : 'not-allowed',
              opacity: canPrev ? 1 : 0.3,
              display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
            }}
          >
            <ChevronLeft size={16} strokeWidth={1.75} />
          </button>

          <div
            style={{
              fontFamily: "var(--font-sans)",
              fontSize: 15, fontWeight: 600, letterSpacing: '-0.01em', color: 'var(--ink-900)',
            }}
          >
            {viewMonth.toLocaleString('en-IN', { month: 'long', year: 'numeric' })}
          </div>

          <button
            type="button"
            disabled={!canNext}
            onClick={() => canNext && setViewMonth(addMonths(viewMonth, 1))}
            aria-label={t('customer.bookingStepSlot.nextMonth')}
            style={{
              width: 32, height: 32, borderRadius: 'var(--radius-full)',
              background: 'transparent', border: 'none',
              color: 'var(--ink-500)',
              cursor: canNext ? 'pointer' : 'not-allowed',
              opacity: canNext ? 1 : 0.3,
              display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
            }}
          >
            <ChevronRight size={16} strokeWidth={1.75} />
          </button>
        </div>

        {/* Weekday headers */}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(7, 1fr)', marginBottom: 4 }}>
          {DAY_LABELS.map(d => (
            <span
              key={d}
              style={{
                textAlign: 'center',
                fontFamily: "var(--font-sans)",
                fontSize: 10, fontWeight: 500, letterSpacing: '0.08em',
                textTransform: 'uppercase', color: 'var(--ink-500)', padding: '4px 0',
              }}
            >
              {d}
            </span>
          ))}
        </div>

        {/* Day grid */}
        {weeks.map((week, wi) => (
          <div key={wi} style={{ display: 'grid', gridTemplateColumns: 'repeat(7, 1fr)', gap: 2 }}>
            {week.map((d, di) => {
              const isPast     = d < today
              const isFuture   = d > maxDate
              const isDisabled = isPast || isFuture
              const isToday    = isoDate(d) === isoDate(today)
              const isSelected = isoDate(d) === isoDate(selectedDate)
              const inMonth    = d.getMonth() === viewMonth.getMonth()

              const bg = isSelected ? 'var(--mon-700)' : isToday ? 'var(--color-primary-lt)' : 'transparent'
              const fg = isSelected
                ? 'var(--linen-100)'
                : isDisabled || !inMonth
                  ? 'var(--ink-400)'
                  : isToday
                    ? 'var(--mon-700)'
                    : 'var(--ink-800)'

              return (
                <button
                  key={di}
                  type="button"
                  disabled={isDisabled}
                  onClick={() => setSelectedDate(new Date(d))}
                  aria-pressed={isSelected}
                  style={{
                    aspectRatio: '1 / 1',
                    display: 'flex', alignItems: 'center', justifyContent: 'center',
                    borderRadius: 8, border: 'none',
                    background: bg, color: fg,
                    fontFamily: "var(--font-sans)",
                    fontSize: 13,
                    fontWeight: isSelected || isToday ? 500 : 400,
                    cursor: isDisabled ? 'not-allowed' : 'pointer',
                    opacity: isDisabled ? 0.4 : 1,
                    transition:
                      'background var(--transition-fast), ' +
                      'color var(--transition-fast)',
                  }}
                >
                  {d.getDate()}
                </button>
              )
            })}
          </div>
        ))}
      </div>

      {/* Slot grid header */}
      <div
        style={{
          display: 'flex', alignItems: 'baseline',
          justifyContent: 'space-between', marginBottom: 12, gap: 12,
        }}
      >
        <div
          style={{
            fontFamily: "var(--font-sans)",
            fontSize: 15, fontWeight: 600, letterSpacing: '-0.01em', color: 'var(--ink-900)',
          }}
        >
          {selectedDate.toLocaleDateString('en-IN', {
            weekday: 'long', day: 'numeric', month: 'long',
          })}
        </div>
        {!loading && !error && slots.length > 0 && (
          <span
            style={{
              fontFamily: "var(--font-sans)",
              fontSize: 12, color: 'var(--ink-500)', whiteSpace: 'nowrap',
            }}
          >
            {availCount === 0
              ? t('customer.bookingStepSlot.slotCountNone')
              : availCount === 1
                ? t('customer.bookingStepSlot.slotCountOne',  { count: availCount })
                : t('customer.bookingStepSlot.slotCountMany', { count: availCount })}
          </span>
        )}
      </div>

      {/* Slots */}
      {loading ? (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(80px, 1fr))', gap: 8 }}>
          {Array.from({ length: 8 }).map((_, i) => (
            <div
              key={i}
              aria-busy
              style={{
                height: 40, background: 'var(--linen-100)',
                borderRadius: 10, opacity: 0.6,
              }}
            />
          ))}
        </div>
      ) : error ? (
        <EmptyState
          icon={<AlertCircle size={22} strokeWidth={1.5} />}
          title={t('customer.bookingStepSlot.loadErrorTitle')}
          body={error}
          cta={{ label: t('customer.bookingStepSlot.retryCta'), onClick: () => setReloadKey(k => k + 1) }}
          tone="neutral"
        />
      ) : slots.length === 0 ? (
        <EmptyState
          icon={<Clock size={22} strokeWidth={1.5} />}
          title={t('customer.bookingStepSlot.emptyDayTitle')}
          body={t('customer.bookingStepSlot.emptyDaySub')}
          tone="neutral"
        />
      ) : (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(80px, 1fr))', gap: 8 }}>
          {slots.map(slot => {
            const isSelected  = slot.slot_datetime === selectedSlot
            const unavailable = !slot.available

            return (
              <button
                key={slot.slot_datetime}
                type="button"
                disabled={unavailable}
                onClick={() => !unavailable && onSlotSelect(slot.slot_datetime)}
                aria-pressed={isSelected}
                style={{
                  padding: '10px 0',
                  borderRadius: 10,
                  border: `0.5px solid ${isSelected ? 'var(--mon-700)' : 'var(--color-border)'}`,
                  background: isSelected ? 'var(--mon-700)' : unavailable ? 'var(--color-border)' : '#FFFFFF',
                  color: isSelected ? 'var(--linen-100)' : unavailable ? 'var(--ink-400)' : 'var(--ink-800)',
                  fontFamily: "var(--font-sans)",
                  fontSize: 13, fontWeight: isSelected ? 500 : 400,
                  cursor: unavailable ? 'not-allowed' : 'pointer',
                  textDecoration: unavailable ? 'line-through' : 'none',
                  transition:
                    'background var(--transition-fast), ' +
                    'color var(--transition-fast), ' +
                    'border-color var(--transition-fast)',
                }}
              >
                {slot.slot_time}
              </button>
            )
          })}
        </div>
      )}

      {/* Selection confirmation note */}
      {selectedSlot && (
        <div
          style={{
            marginTop: 16,
            padding: '12px 14px',
            borderRadius: 'var(--radius-md)',
            background: 'var(--color-primary-lt)',
            border: '0.5px solid rgba(26, 86, 219, 0.18)',
            color: 'var(--color-primary-ink)',
            fontFamily: "var(--font-sans)",
            fontSize: 13, lineHeight: 1.5,
            display: 'flex', alignItems: 'center', gap: 8,
          }}
        >
          <Check size={14} strokeWidth={2} />
          Slot reserved. Tap <strong>Book now</strong> below to confirm.
        </div>
      )}

      <style>{`
        @keyframes practitioner-fade-in {
          from { opacity: 0; transform: translateY(6px); }
          to   { opacity: 1; transform: translateY(0); }
        }
      `}</style>
    </div>
  )
}

/* ─── Main export ─────────────────────────────────────────────────────────── */

export function CustomerPractitionersSection({
  serviceId,
  branchId,
  onSelectionChange,
}: Props) {
  const { t } = useStrings()

  const [doctors,    setDoctors]    = useState<BookingDoctor[]>([])
  const [loading,    setLoading]    = useState(true)
  const [error,      setError]      = useState<string | null>(null)
  const [reloadKey,  setReloadKey]  = useState(0)

  const [selectedDoctor, setSelectedDoctor] = useState<BookingDoctor | null>(null)
  const [selectedSlot,   setSelectedSlot]   = useState<string | null>(null)

  useEffect(() => {
    if (!branchId) { setLoading(false); return }
    let cancelled = false
    setLoading(true); setError(null)
    bookingApi.getDoctors(branchId, serviceId)
      .then(list => { if (!cancelled) setDoctors(list) })
      .catch((e: unknown) => {
        if (cancelled) return
        const err = e as { response?: { data?: { detail?: string } }; message?: string }
        setError(err.response?.data?.detail ?? err.message ?? t('customer.bookingStepDoctor.loadErrorSub'))
      })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [serviceId, branchId, reloadKey])

  function handleDoctorClick(doctor: BookingDoctor) {
    if (selectedDoctor?.id === doctor.id) {
      // Deselect
      setSelectedDoctor(null)
      setSelectedSlot(null)
      onSelectionChange(null)
    } else {
      setSelectedDoctor(doctor)
      setSelectedSlot(null)
      onSelectionChange(null) // clear slot until one is chosen
    }
  }

  function handleSlotSelect(scheduledAt: string) {
    setSelectedSlot(scheduledAt)
    if (selectedDoctor) {
      onSelectionChange({ doctor: selectedDoctor, scheduledAt })
    }
  }

  /* ── Section heading ──────────────────────────────────────────────────── */
  const heading = (
    <div
      style={{
        fontFamily: "var(--font-sans)",
        fontSize: 10, fontWeight: 500, letterSpacing: '0.15em',
        textTransform: 'uppercase', color: 'var(--ink-500)',
        marginBottom: 14,
      }}
    >
      {t('customer.bookingStepDoctor.subtitleFor', { service: '' }).trim() ||
        'Our practitioners'}
    </div>
  )

  if (!branchId) return null

  if (error && !loading) {
    return (
      <div>
        {heading}
        <EmptyState
          icon={<AlertCircle size={22} strokeWidth={1.5} />}
          title={t('customer.bookingStepDoctor.loadErrorTitle')}
          body={error}
          cta={{ label: t('customer.bookingStepDoctor.retryCta'), onClick: () => setReloadKey(k => k + 1) }}
          tone="neutral"
        />
      </div>
    )
  }

  if (loading) {
    return <div>{heading}<SkeletonList /></div>
  }

  if (doctors.length === 0) {
    return (
      <div>
        {heading}
        <EmptyState
          icon={<AlertCircle size={22} strokeWidth={1.5} />}
          title={t('customer.bookingStepDoctor.emptyTitle')}
          body={t('customer.bookingStepDoctor.emptySub')}
          tone="neutral"
        />
      </div>
    )
  }

  return (
    <div>
      {heading}

      {/* Doctor tiles */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        {doctors.map(d => (
          <DoctorTile
            key={d.id}
            doctor={d}
            selected={selectedDoctor?.id === d.id}
            onClick={() => handleDoctorClick(d)}
          />
        ))}
      </div>

      {/* Slot calendar — shown only when a doctor is selected */}
      {selectedDoctor && (
        <SlotCalendar
          doctor={selectedDoctor}
          serviceId={serviceId}
          selectedSlot={selectedSlot}
          onSlotSelect={handleSlotSelect}
        />
      )}
    </div>
  )
}
