/**
 * StepSlotPhase2A — Step 3 of the booking wizard, Crest enterprise edition.
 *
 * Contract preserved byte-for-byte:
 *   - Same props: { service, doctor, selectedSlot, onSelect }
 *   - Same calendar math: 6-week matrix, Monday-first, today..today+90d bounds
 *   - Same data fetch: bookingApi.getSlots(doctor.id, service.id, ISO date)
 *   - Same lock flow: bookingApi.lockSlot(doctor.id, slot_datetime) before
 *     calling onSelect; on failure, refetch the day
 *   - Same "reserved for 5 minutes" messaging after selection
 *
 * Visual layer rebuilt:
 *   - Inter throughout (no Fraunces month label or selected-day label)
 *   - Calendar surface: white card with shadow-card and hairline border
 *   - Day cells: Crest blue selected state, today shown with thin blue ring
 *   - Slot buttons: monsoon → Crest blue selection
 *   - Lock-failed banner: amber palette
 *   - Reserved-confirmation: Crest blue tint
 */

import { useCallback, useEffect, useState } from 'react'
import { ChevronLeft, ChevronRight, Check, AlertCircle, Clock } from 'lucide-react'

import { EmptyState } from '@/customer/components/ui'
import { useStrings } from '@/lib/strings'
import { bookingApi } from '@/lib/bookingApi'
import type { BookingDoctor, SlotOut } from '@/lib/bookingApi'
import type { ServiceItem } from './StepService'

interface Props {
  service:      ServiceItem
  doctor:       BookingDoctor
  selectedSlot: string | null
  onSelect:     (iso: string) => void
}

/* ─── Date helpers ───────────────────────────────────────────────────────── */

function isoDate(d: Date): string {
  const y  = d.getFullYear()
  const m  = String(d.getMonth() + 1).padStart(2, '0')
  const dd = String(d.getDate()).padStart(2, '0')
  return `${y}-${m}-${dd}`
}
function addDays(d: Date, n: number): Date {
  const r = new Date(d); r.setDate(r.getDate() + n); return r
}
function addMonths(d: Date, n: number): Date {
  const r = new Date(d); r.setMonth(r.getMonth() + n); return r
}

function buildMonthMatrix(monthAnchor: Date): Date[][] {
  const first = new Date(monthAnchor.getFullYear(), monthAnchor.getMonth(), 1)
  const dow   = first.getDay()
  const start = new Date(first)
  start.setDate(first.getDate() - (dow === 0 ? 6 : dow - 1))

  return Array.from({ length: 6 }, (_, w) =>
    Array.from({ length: 7 }, (__, d) => addDays(start, w * 7 + d)),
  )
}

const DAY_LABELS = ['Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa', 'Su']

/* ─── Main component ─────────────────────────────────────────────────────── */

export function StepSlotPhase2A({ service, doctor, selectedSlot, onSelect }: Props) {
  const { t } = useStrings()

  const today = new Date(); today.setHours(0, 0, 0, 0)
  const [selectedDate, setSelectedDate] = useState<Date>(today)
  const [viewMonth,    setViewMonth]    = useState<Date>(
    new Date(today.getFullYear(), today.getMonth(), 1),
  )
  const [slots,    setSlots]    = useState<SlotOut[]>([])
  const [loading,  setLoading]  = useState(false)
  const [error,    setError]    = useState<string | null>(null)
  const [locking,  setLocking]  = useState<string | null>(null)
  const [lockFail, setLockFail] = useState<boolean>(false)
  const [reloadKey, setReloadKey] = useState(0)

  const fetchSlots = useCallback(async (d: Date) => {
    setLoading(true); setError(null); setLockFail(false)
    try {
      const result = await bookingApi.getSlots(doctor.id, service.id, isoDate(d))
      setSlots(result)
    } catch (e: unknown) {
      const err = e as { response?: { data?: { detail?: string } }; message?: string }
      setError(
        err.response?.data?.detail ??
        err.message ??
        t('customer.bookingStepSlot.loadErrorSub'),
      )
    } finally {
      setLoading(false)
    }
  }, [doctor.id, service.id, t])

  useEffect(() => {
    fetchSlots(selectedDate)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fetchSlots, selectedDate, reloadKey])

  const handleSlotClick = async (slot: SlotOut) => {
    if (!slot.available) return
    setLocking(slot.slot_datetime); setLockFail(false)
    try {
      await bookingApi.lockSlot(doctor.id, slot.slot_datetime)
      onSelect(slot.slot_datetime)
    } catch {
      setLockFail(true)
      await fetchSlots(selectedDate)
    } finally {
      setLocking(null)
    }
  }

  const weeks      = buildMonthMatrix(viewMonth)
  const maxDate    = addDays(today, 90)
  const availCount = slots.filter(s => s.available).length
  const canPrev    = viewMonth > new Date(today.getFullYear(), today.getMonth(), 1)
  const canNext    = viewMonth < new Date(maxDate.getFullYear(), maxDate.getMonth(), 1)

  const countLabel = loading
    ? ''
    : availCount === 0
      ? t('customer.bookingStepSlot.slotCountNone')
      : availCount === 1
        ? t('customer.bookingStepSlot.slotCountOne',  { count: availCount })
        : t('customer.bookingStepSlot.slotCountMany', { count: availCount })

  /* ─── Context line ───────────────────────────────────────────────────── */
  const contextLine = (
    <div
      style={{
        fontSize:      11,
        fontWeight:    500,
        letterSpacing: '0.14em',
        textTransform: 'uppercase',
        color:         'var(--ink-400)',
        marginBottom:  16,
      }}
    >
      {t('customer.bookingStepSlot.contextLine', {
        service: service.name,
        minutes: service.duration_minutes,
        doctor:  doctor.full_name,
      })}
    </div>
  )

  return (
    <div style={{ fontFamily: 'var(--font-sans)' }}>
      {contextLine}

      {/* ─── Calendar card ──────────────────────────────────────────── */}
      <div
        style={{
          background:   '#fff',
          border:       '1px solid var(--color-border)',
          borderRadius: 'var(--radius-lg)',
          boxShadow:    'var(--shadow-card)',
          padding:      16,
          marginBottom: 20,
        }}
      >
        {/* Month header */}
        <div
          style={{
            display:        'flex',
            alignItems:     'center',
            justifyContent: 'space-between',
            marginBottom:   12,
          }}
        >
          <button
            type="button"
            onClick={() => canPrev && setViewMonth(addMonths(viewMonth, -1))}
            disabled={!canPrev}
            aria-label={t('customer.bookingStepSlot.prevMonth')}
            style={{
              width:          30,
              height:         30,
              borderRadius:   'var(--radius-full)',
              background:     'transparent',
              border:         'none',
              color:          'var(--ink-500)',
              cursor:         canPrev ? 'pointer' : 'not-allowed',
              opacity:        canPrev ? 1 : 0.3,
              display:        'inline-flex',
              alignItems:     'center',
              justifyContent: 'center',
              transition:     'background var(--transition-fast)',
            }}
            onMouseEnter={e => { if (canPrev) e.currentTarget.style.background = 'var(--linen-100)' }}
            onMouseLeave={e => { e.currentTarget.style.background = 'transparent' }}
          >
            <ChevronLeft size={15} strokeWidth={2} />
          </button>
          <div
            style={{
              fontSize:      15,
              fontWeight:    600,
              letterSpacing: '-0.01em',
              color:         'var(--ink-900)',
            }}
          >
            {viewMonth.toLocaleString('en-IN', { month: 'long', year: 'numeric' })}
          </div>
          <button
            type="button"
            onClick={() => canNext && setViewMonth(addMonths(viewMonth, 1))}
            disabled={!canNext}
            aria-label={t('customer.bookingStepSlot.nextMonth')}
            style={{
              width:          30,
              height:         30,
              borderRadius:   'var(--radius-full)',
              background:     'transparent',
              border:         'none',
              color:          'var(--ink-500)',
              cursor:         canNext ? 'pointer' : 'not-allowed',
              opacity:        canNext ? 1 : 0.3,
              display:        'inline-flex',
              alignItems:     'center',
              justifyContent: 'center',
              transition:     'background var(--transition-fast)',
            }}
            onMouseEnter={e => { if (canNext) e.currentTarget.style.background = 'var(--linen-100)' }}
            onMouseLeave={e => { e.currentTarget.style.background = 'transparent' }}
          >
            <ChevronRight size={15} strokeWidth={2} />
          </button>
        </div>

        {/* Weekday headers */}
        <div
          style={{
            display:             'grid',
            gridTemplateColumns: 'repeat(7, 1fr)',
            marginBottom:        4,
          }}
        >
          {DAY_LABELS.map(d => (
            <span
              key={d}
              style={{
                textAlign:     'center',
                fontSize:      10,
                fontWeight:    500,
                letterSpacing: '0.08em',
                textTransform: 'uppercase',
                color:         'var(--ink-400)',
                padding:       '4px 0',
                fontFamily:    'var(--font-mono)',
              }}
            >
              {d}
            </span>
          ))}
        </div>

        {/* Day grid */}
        {weeks.map((week, wi) => (
          <div
            key={wi}
            style={{
              display:             'grid',
              gridTemplateColumns: 'repeat(7, 1fr)',
              gap:                 2,
            }}
          >
            {week.map((d, di) => {
              const isPast     = d < today
              const isFuture   = d > maxDate
              const isDisabled = isPast || isFuture
              const isToday    = isoDate(d) === isoDate(today)
              const isSelected = isoDate(d) === isoDate(selectedDate)
              const inMonth    = d.getMonth() === viewMonth.getMonth()

              const bg = isSelected
                ? 'var(--mon-700)'
                : 'transparent'
              const fg = isSelected
                ? '#fff'
                : isDisabled || !inMonth
                  ? 'var(--ink-400)'
                  : isToday
                    ? 'var(--mon-700)'
                    : 'var(--ink-800)'
              const ring = isToday && !isSelected
                ? 'inset 0 0 0 1px var(--mon-700)'
                : 'none'

              return (
                <button
                  key={di}
                  type="button"
                  disabled={isDisabled}
                  onClick={() => setSelectedDate(new Date(d))}
                  aria-label={d.toLocaleDateString('en-IN', {
                    weekday: 'long', day: 'numeric', month: 'long',
                  })}
                  aria-pressed={isSelected}
                  style={{
                    aspectRatio:    '1 / 1',
                    display:        'flex',
                    alignItems:     'center',
                    justifyContent: 'center',
                    borderRadius:   'var(--radius-md)',
                    border:         'none',
                    boxShadow:      ring,
                    background:     bg,
                    color:          fg,
                    fontFamily:     'var(--font-sans)',
                    fontSize:       13,
                    fontWeight:     isSelected || isToday ? 600 : 400,
                    cursor:         isDisabled ? 'not-allowed' : 'pointer',
                    opacity:        isDisabled ? 0.4 : 1,
                    transition:     'background var(--transition-fast), color var(--transition-fast)',
                  }}
                >
                  {d.getDate()}
                </button>
              )
            })}
          </div>
        ))}
      </div>

      {/* ─── Slot grid header ──────────────────────────────────────── */}
      <div
        style={{
          display:        'flex',
          alignItems:     'baseline',
          justifyContent: 'space-between',
          marginBottom:   12,
          gap:            12,
        }}
      >
        <div
          style={{
            fontSize:      15,
            fontWeight:    600,
            letterSpacing: '-0.01em',
            color:         'var(--ink-900)',
          }}
        >
          {selectedDate.toLocaleDateString('en-IN', {
            weekday: 'long', day: 'numeric', month: 'long',
          })}
        </div>
        {!loading && !error && slots.length > 0 && (
          <span
            style={{
              fontSize:    12,
              color:       'var(--ink-500)',
              whiteSpace:  'nowrap',
              fontFamily:  'var(--font-mono)',
            }}
          >
            {countLabel}
          </span>
        )}
      </div>

      {/* ─── Lock-failed banner ────────────────────────────────────── */}
      {lockFail && !loading && (
        <div
          role="alert"
          style={{
            padding:      '10px 14px',
            borderRadius: 'var(--radius-md)',
            background:   'var(--color-amber-lt)',
            color:        'var(--color-amber)',
            border:       '1px solid rgba(217, 119, 6, 0.18)',
            fontSize:     13,
            lineHeight:   1.5,
            marginBottom: 12,
          }}
        >
          <div style={{ fontWeight: 600, marginBottom: 2 }}>
            {t('customer.bookingStepSlot.lockFailedTitle')}
          </div>
          {t('customer.bookingStepSlot.lockFailedSub')}
        </div>
      )}

      {/* ─── Slot grid body ────────────────────────────────────────── */}
      {loading ? (
        <div
          style={{
            display:             'grid',
            gridTemplateColumns: 'repeat(auto-fill, minmax(80px, 1fr))',
            gap:                 8,
          }}
        >
          {Array.from({ length: 12 }).map((_, i) => (
            <div
              key={i}
              aria-busy
              style={{
                height:       38,
                background:   '#fff',
                border:       '1px solid var(--color-border)',
                borderRadius: 'var(--radius-md)',
                opacity:      0.6,
              }}
            />
          ))}
        </div>
      ) : error ? (
        <EmptyState
          icon={<AlertCircle size={20} strokeWidth={1.75} />}
          title={t('customer.bookingStepSlot.loadErrorTitle')}
          body={error}
          cta={{
            label: t('customer.bookingStepSlot.retryCta'),
            onClick: () => setReloadKey(k => k + 1),
          }}
          tone="neutral"
        />
      ) : slots.length === 0 ? (
        <EmptyState
          icon={<Clock size={20} strokeWidth={1.75} />}
          title={t('customer.bookingStepSlot.emptyDayTitle')}
          body={t('customer.bookingStepSlot.emptyDaySub')}
          tone="neutral"
        />
      ) : (
        <div
          style={{
            display:             'grid',
            gridTemplateColumns: 'repeat(auto-fill, minmax(80px, 1fr))',
            gap:                 8,
          }}
        >
          {slots.map(slot => {
            const isSelected   = slot.slot_datetime === selectedSlot
            const isProcessing = locking === slot.slot_datetime
            const unavailable  = !slot.available

            const bg = isSelected
              ? 'var(--mon-700)'
              : unavailable
                ? 'var(--linen-100)'
                : '#fff'
            const fg = isSelected
              ? '#fff'
              : unavailable
                ? 'var(--ink-400)'
                : 'var(--ink-800)'
            const border = isSelected
              ? 'var(--mon-700)'
              : 'var(--color-border)'

            return (
              <button
                key={slot.slot_datetime}
                type="button"
                disabled={unavailable || !!isProcessing}
                onClick={() => handleSlotClick(slot)}
                aria-pressed={isSelected}
                aria-label={unavailable
                  ? `${slot.slot_time} — ${t('customer.bookingStepSlot.unavailableLabel')}`
                  : slot.slot_time}
                style={{
                  padding:        '8px 0',
                  borderRadius:   'var(--radius-md)',
                  border:         `1px solid ${border}`,
                  background:     bg,
                  color:          fg,
                  fontFamily:     'var(--font-mono)',
                  fontSize:       12.5,
                  fontWeight:     isSelected ? 600 : 500,
                  cursor:         unavailable ? 'not-allowed' : 'pointer',
                  textDecoration: unavailable ? 'line-through' : 'none',
                  opacity:        isProcessing ? 0.5 : 1,
                  transition:     'background var(--transition-fast), color var(--transition-fast), border-color var(--transition-fast)',
                }}
              >
                {slot.slot_time}
              </button>
            )
          })}
        </div>
      )}

      {/* ─── Reservation confirmation ──────────────────────────────── */}
      {selectedSlot && !lockFail && (
        <div
          style={{
            marginTop:    16,
            padding:      '12px 14px',
            borderRadius: 'var(--radius-md)',
            background:   'var(--color-primary-lt)',
            border:       '1px solid rgba(26, 86, 219, 0.18)',
            color:        'var(--color-primary-ink)',
            fontSize:     13,
            lineHeight:   1.5,
            display:      'flex',
            alignItems:   'center',
            gap:          8,
          }}
        >
          <Check size={14} strokeWidth={2} />
          {t('customer.bookingStepSlot.lockedNote')}
        </div>
      )}
    </div>
  )
}
