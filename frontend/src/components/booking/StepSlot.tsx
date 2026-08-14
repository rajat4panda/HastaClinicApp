// src/components/booking/StepSlot.tsx — redesigned light theme
import { useCallback, useEffect, useState } from 'react'
import type { ServiceItem } from './StepService'
import type { BookingDoctor, SlotOut } from '@/lib/bookingApi'
import { bookingApi } from '@/lib/bookingApi'
import { IconChevronRight, IconArrowLeft, IconCheck } from '@/customer/components/icons'

interface Props {
  service:      ServiceItem
  doctor:       BookingDoctor
  selectedSlot: string | null
  onSelect:     (iso: string) => void
}

function isoDate(d: Date) {
  const y  = d.getFullYear()
  const m  = String(d.getMonth() + 1).padStart(2, '0')
  const dd = String(d.getDate()).padStart(2, '0')
  return `${y}-${m}-${dd}`
}
function addDays(d: Date, n: number) { const r = new Date(d); r.setDate(r.getDate() + n); return r }
function addMonths(d: Date, n: number) {
  const r = new Date(d); r.setMonth(r.getMonth() + n); return r
}

const DAY_LABELS = ['Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa', 'Su']

/** First Monday on/before day-1-of-the-visible-month. Always 6 weeks × 7 days. */
function buildMonthMatrix(monthAnchor: Date): Date[][] {
  const first = new Date(monthAnchor.getFullYear(), monthAnchor.getMonth(), 1)
  const dow   = first.getDay()             // 0 = Sun
  const start = new Date(first)
  start.setDate(first.getDate() - (dow === 0 ? 6 : dow - 1))

  return Array.from({ length: 6 }, (_, w) =>
    Array.from({ length: 7 }, (__, d) => addDays(start, w * 7 + d)),
  )
}

export function StepSlot({ service, doctor, selectedSlot, onSelect }: Props) {
  const today = new Date(); today.setHours(0, 0, 0, 0)
  const [selectedDate, setSelectedDate] = useState<Date>(today)
  const [viewMonth,    setViewMonth]    = useState<Date>(
    new Date(today.getFullYear(), today.getMonth(), 1),
  )
  const [slots,   setSlots]   = useState<SlotOut[]>([])
  const [loading, setLoading] = useState(false)
  const [error,   setError]   = useState<string | null>(null)
  const [locking, setLocking] = useState<string | null>(null)

  const fetchSlots = useCallback(async (d: Date) => {
    setLoading(true); setError(null)
    try {
      const result = await bookingApi.getSlots(doctor.id, service.id, isoDate(d))
      setSlots(result)
    } catch (e: any) {
      setError(e.response?.data?.detail ?? e.message)
    } finally { setLoading(false) }
  }, [doctor.id, service.id])

  useEffect(() => { fetchSlots(selectedDate) }, [fetchSlots, selectedDate])

  const handleSlotClick = async (slot: SlotOut) => {
    if (!slot.available) return
    setLocking(slot.slot_datetime)
    try {
      await bookingApi.lockSlot(doctor.id, slot.slot_datetime)
      onSelect(slot.slot_datetime)
    } catch { await fetchSlots(selectedDate) }
    finally { setLocking(null) }
  }

  const weeks      = buildMonthMatrix(viewMonth)
  const maxDate    = addDays(today, 90)
  const availCount = slots.filter(s => s.available).length
  const canPrev    = viewMonth > new Date(today.getFullYear(), today.getMonth(), 1)
  const canNext    = viewMonth < new Date(maxDate.getFullYear(), maxDate.getMonth(), 1)

  return (
    <div className="space-y-5">
      <div>
        <h2
          className="font-display text-[24px] leading-tight"
          style={{ color: 'var(--c-ink)', fontWeight: 500 }}
        >
          Pick a date and time
        </h2>
        <p className="text-[13.5px] mt-1" style={{ color: 'var(--c-ink-muted)' }}>
          {service.name} · {service.duration_minutes} min with Dr. {doctor.full_name}
        </p>
      </div>

      {/* Calendar */}
      <div
        className="rounded-[14px] border p-4 lg:p-5"
        style={{ background: 'var(--c-bg-elev)', borderColor: 'var(--c-line)' }}
      >
        <div className="flex items-center justify-between mb-3">
          <button
            onClick={() => canPrev && setViewMonth(addMonths(viewMonth, -1))}
            disabled={!canPrev}
            className="p-1.5 rounded-md disabled:opacity-30 hover:bg-black/5"
            style={{ color: 'var(--c-ink-soft)' }}
            aria-label="Previous month"
          >
            <IconArrowLeft size={16} />
          </button>
          <p
            className="font-display text-[16px] lg:text-[17px]"
            style={{ color: 'var(--c-ink)', fontWeight: 500 }}
          >
            {viewMonth.toLocaleString('en-IN', { month: 'long', year: 'numeric' })}
          </p>
          <button
            onClick={() => canNext && setViewMonth(addMonths(viewMonth, 1))}
            disabled={!canNext}
            className="p-1.5 rounded-md disabled:opacity-30 hover:bg-black/5"
            style={{ color: 'var(--c-ink-soft)' }}
            aria-label="Next month"
          >
            <IconChevronRight size={16} />
          </button>
        </div>

        <div className="grid grid-cols-7 mb-1">
          {DAY_LABELS.map(d => (
            <span
              key={d}
              className="text-center text-[11px] py-1"
              style={{ color: 'var(--c-ink-muted)' }}
            >
              {d}
            </span>
          ))}
        </div>

        {weeks.map((week, wi) => (
          <div key={wi} className="grid grid-cols-7 gap-0.5">
            {week.map((d, di) => {
              const isPast     = d < today
              const isFuture   = d > maxDate
              const isDisabled = isPast || isFuture
              const isToday    = isoDate(d) === isoDate(today)
              const isSelected = isoDate(d) === isoDate(selectedDate)
              const inMonth    = d.getMonth() === viewMonth.getMonth()

              return (
                <button
                  key={di}
                  disabled={isDisabled}
                  onClick={() => setSelectedDate(new Date(d))}
                  className="aspect-square flex items-center justify-center rounded-lg text-[13px] transition-colors"
                  style={{
                    background: isSelected
                      ? 'var(--c-teal)'
                      : isToday
                      ? 'var(--c-teal-ghost)'
                      : 'transparent',
                    color: isSelected
                      ? '#FAF8F5'
                      : isDisabled
                      ? 'var(--c-ink-faint)'
                      : !inMonth
                      ? 'var(--c-ink-faint)'
                      : isToday
                      ? 'var(--c-teal-ink)'
                      : 'var(--c-ink)',
                    fontWeight: isSelected || isToday ? 500 : 400,
                    cursor: isDisabled ? 'not-allowed' : 'pointer',
                    opacity: isDisabled ? 0.35 : 1,
                  }}
                >
                  {d.getDate()}
                </button>
              )
            })}
          </div>
        ))}
      </div>

      {/* Time slots */}
      <div>
        <div className="flex items-center justify-between mb-3">
          <p className="text-[14px] font-medium" style={{ color: 'var(--c-ink)' }}>
            {selectedDate.toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'long' })}
          </p>
          {!loading && (
            <span className="text-[12px]" style={{ color: 'var(--c-ink-muted)' }}>
              {availCount} slot{availCount !== 1 ? 's' : ''} available
            </span>
          )}
        </div>

        {loading ? (
          <div className="grid grid-cols-3 sm:grid-cols-4 lg:grid-cols-5 gap-2">
            {Array.from({ length: 15 }).map((_, i) => (
              <div
                key={i}
                className="h-10 rounded-[10px] animate-pulse"
                style={{ background: 'var(--c-bg-sunken)' }}
              />
            ))}
          </div>
        ) : error ? (
          <div
            className="rounded-[12px] p-4 text-[13px]"
            style={{ background: 'var(--c-rose-ghost)', color: 'var(--c-rose)' }}
          >
            {error}
          </div>
        ) : slots.length === 0 ? (
          <p className="text-center py-6 text-[13px]" style={{ color: 'var(--c-ink-muted)' }}>
            No slots available on this day. Try picking a different date.
          </p>
        ) : (
          <div className="grid grid-cols-3 sm:grid-cols-4 lg:grid-cols-5 gap-2">
            {slots.map(slot => {
              const isSelected   = slot.slot_datetime === selectedSlot
              const isProcessing = locking === slot.slot_datetime
              return (
                <button
                  key={slot.slot_datetime}
                  disabled={!slot.available || !!isProcessing}
                  onClick={() => handleSlotClick(slot)}
                  className="py-2.5 rounded-[10px] text-[13px] font-medium transition-all border"
                  style={{
                    background: isSelected
                      ? 'var(--c-teal)'
                      : slot.available
                      ? 'var(--c-bg-elev)'
                      : 'var(--c-bg-sunken)',
                    color: isSelected
                      ? '#FAF8F5'
                      : slot.available
                      ? 'var(--c-ink)'
                      : 'var(--c-ink-faint)',
                    borderColor: isSelected
                      ? 'var(--c-teal)'
                      : 'var(--c-line)',
                    cursor: !slot.available ? 'not-allowed' : 'pointer',
                    textDecoration: !slot.available ? 'line-through' : 'none',
                    opacity: isProcessing ? 0.5 : 1,
                  }}
                >
                  {slot.slot_time}
                </button>
              )
            })}
          </div>
        )}
      </div>

      {selectedSlot && (
        <div
          className="rounded-[12px] border px-4 py-3 text-[13px] flex items-center gap-2"
          style={{
            background: 'var(--c-teal-ghost)',
            borderColor: 'var(--c-teal)',
            color: 'var(--c-teal-ink)',
          }}
        >
          <IconCheck size={14} />
          Slot reserved for 5 minutes while you complete your booking.
        </div>
      )}
    </div>
  )
}
