/**
 * MonthCalendar — 6 rows × 7 cols traditional month grid.
 *
 * Each cell shows:
 *   • Date number (top-right)
 *   • Up to 3 appointments as compact pills (status-coloured)
 *   • "+N more" pill if more
 *   • Subtle density tint behind the cell, scaled to count
 *   • Today gets a tinted background and a bolder date number
 *   • Days outside the current month are dimmed
 *
 * Interactions (read-only per scope):
 *   • Click date number → onJumpToDay(date)  (parent switches to Day view)
 *   • Click a pill      → onSelect(appt)
 *   • Click empty space → onEmptyClick(date) (parent opens booking drawer)
 *
 * Design note on the density tint
 *   Density is computed from the busiest cell in the visible grid, not the
 *   theoretical max. A clinic running at 5 bookings/day everyday looks
 *   uniformly "busy"; one running 5 vs 0 the rest of the week shows
 *   contrast. Scaling against the local max is what makes the heatmap
 *   actually useful as a planning signal.
 */
import {
  addDays, addMonths, endOfMonth, format,
  isSameDay, isSameMonth, startOfMonth, startOfWeek,
} from 'date-fns'
import { useMemo } from 'react'

import type { Appointment } from '@/api/appointments'
import { styleForStatus } from './calendar-shared'

// ── Types ──────────────────────────────────────────────────────────────────

interface MonthCalendarProps {
  /** Any date in the visible month — we'll snap to the start. */
  month:        Date
  appts:        Appointment[]
  loading:      boolean
  error:        boolean
  onSelect:     (a: Appointment) => void
  onEmptyClick: (dateStr: string) => void
  onJumpToDay:  (date: Date) => void
}

const VISIBLE_PILLS = 3   // how many appointment pills before "+N more"

// ── Component ──────────────────────────────────────────────────────────────

export function MonthCalendar({
  month, appts, loading, error,
  onSelect, onEmptyClick, onJumpToDay,
}: MonthCalendarProps) {

  // 6×7 = 42 cells, anchored to the Monday before the 1st.
  const gridStart = useMemo(
    () => startOfWeek(startOfMonth(month), { weekStartsOn: 1 }),
    [month],
  )
  const cells = useMemo(
    () => Array.from({ length: 42 }, (_, i) => addDays(gridStart, i)),
    [gridStart],
  )

  // Group appointments by date. We keep them sorted by start_time so
  // the most useful 3 (the morning-most ones) are the ones rendered.
  const apptsByDate = useMemo(() => {
    const map = new Map<string, Appointment[]>()
    for (const a of appts) {
      const key = a.appointment_date
      if (!map.has(key)) map.set(key, [])
      map.get(key)!.push(a)
    }
    for (const [, list] of map) {
      list.sort((x, y) =>
        (x.start_time ?? '').localeCompare(y.start_time ?? ''),
      )
    }
    return map
  }, [appts])

  // Density max — we cap at 1 to avoid divide-by-zero on empty months.
  const densityMax = useMemo(() => {
    let max = 1
    for (const list of apptsByDate.values()) {
      if (list.length > max) max = list.length
    }
    return max
  }, [apptsByDate])

  // ── Loading / error ───────────────────────────────────────────────────────
  if (loading) {
    return (
      <div
        className="flex items-center justify-center h-full"
        style={{ color: 'var(--ink-400)', fontSize: '13px' }}
      >
        Loading month…
      </div>
    )
  }
  if (error) {
    return (
      <div
        className="flex items-center justify-center h-full"
        style={{ color: 'var(--kumkum-600)', fontSize: '13px' }}
      >
        Failed to load appointments.
      </div>
    )
  }

  // ── Render ────────────────────────────────────────────────────────────────
  return (
    <div className="flex flex-col h-full">

      {/* ── Day-of-week headers ──────────────────────────────────────────── */}
      <div
        className="grid border-b"
        style={{
          gridTemplateColumns: 'repeat(7, 1fr)',
          borderColor: 'var(--linen-300)',
        }}
      >
        {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map(d => (
          <div
            key={d}
            className="py-2.5 text-center"
            style={{
              fontSize: '11px',
              letterSpacing: '0.06em',
              color: 'var(--ink-500)',
              textTransform: 'uppercase',
              fontWeight: 500,
              borderRight: '1px solid var(--linen-200)',
            }}
          >
            {d}
          </div>
        ))}
      </div>

      {/* ── 6×7 grid ─────────────────────────────────────────────────────── */}
      <div
        className="grid flex-1"
        style={{
          gridTemplateColumns: 'repeat(7, 1fr)',
          gridAutoRows: '1fr',
          minHeight: 480,
        }}
      >
        {cells.map((day, idx) => {
          const dateStr  = format(day, 'yyyy-MM-dd')
          const inMonth  = isSameMonth(day, month)
          const isToday  = isSameDay(day, new Date())
          const dayAppts = apptsByDate.get(dateStr) ?? []
          const density  = dayAppts.length / densityMax    // 0..1
          const tintAlpha = inMonth ? Math.min(0.18, density * 0.18) : 0

          return (
            <DayCell
              key={dateStr}
              day={day}
              dateStr={dateStr}
              inMonth={inMonth}
              isToday={isToday}
              appts={dayAppts}
              tintAlpha={tintAlpha}
              isLastCol={(idx + 1) % 7 === 0}
              isLastRow={idx >= 35}
              onSelect={onSelect}
              onEmptyClick={onEmptyClick}
              onJumpToDay={onJumpToDay}
            />
          )
        })}
      </div>
    </div>
  )
}

// ────────────────────────────────────────────────────────────────────────────
// Single day cell
// ────────────────────────────────────────────────────────────────────────────

function DayCell({
  day, dateStr, inMonth, isToday, appts, tintAlpha,
  isLastCol, isLastRow, onSelect, onEmptyClick, onJumpToDay,
}: {
  day:       Date
  dateStr:   string
  inMonth:   boolean
  isToday:   boolean
  appts:     Appointment[]
  /** 0..0.18 — driven by local-max density */
  tintAlpha: number
  isLastCol: boolean
  isLastRow: boolean
  onSelect:     (a: Appointment) => void
  onEmptyClick: (dateStr: string) => void
  onJumpToDay:  (date: Date) => void
}) {
  const visible = appts.slice(0, VISIBLE_PILLS)
  const hidden  = appts.length - visible.length

  return (
    <div
      className="relative flex flex-col"
      style={{
        background: isToday
          ? 'var(--mon-50)'
          : `rgba(58, 95, 122, ${tintAlpha})`,   // matches --mon-500 hue
        opacity: inMonth ? 1 : 0.45,
        borderRight: isLastCol ? 'none' : '1px solid var(--linen-200)',
        borderBottom: isLastRow ? 'none' : '1px solid var(--linen-200)',
        padding: '6px 8px 8px 8px',
        minHeight: 96,
        cursor: 'pointer',
      }}
      onClick={(e) => {
        if ((e.target as HTMLElement).closest('[data-pill]')) return
        if ((e.target as HTMLElement).closest('[data-datelink]')) return
        onEmptyClick(dateStr)
      }}
    >
      {/* Date number (top-right) — clickable to jump into Day view */}
      <div className="flex items-center justify-between mb-1.5">
        {appts.length > 0 && inMonth && (
          <span
            className="px-1.5 rounded-full"
            style={{
              fontSize: '9.5px',
              fontWeight: 500,
              color: 'var(--ink-500)',
              background: 'rgba(255,255,255,0.7)',
            }}
          >
            {appts.length}
          </span>
        )}
        <button
          data-datelink
          onClick={(e) => { e.stopPropagation(); onJumpToDay(day) }}
          className="ml-auto rounded-full transition-colors duration-decisive"
          style={{
            fontSize: '12.5px',
            fontWeight: isToday ? 600 : 500,
            color: isToday ? 'var(--mon-800)' : 'var(--ink-700)',
            width: 22, height: 22,
            display: 'inline-flex',
            alignItems: 'center', justifyContent: 'center',
            background: isToday ? 'var(--mon-200)' : 'transparent',
          }}
          onMouseEnter={(e) => {
            if (!isToday) e.currentTarget.style.background = 'var(--linen-200)'
          }}
          onMouseLeave={(e) => {
            if (!isToday) e.currentTarget.style.background = 'transparent'
          }}
          title={`Open Day view for ${format(day, 'EEE d MMM yyyy')}`}
        >
          {format(day, 'd')}
        </button>
      </div>

      {/* Up to 3 appointment pills */}
      <div className="flex flex-col gap-0.5 min-h-0 flex-1">
        {visible.map(a => (
          <AppointmentPill
            key={a.id}
            appt={a}
            onSelect={onSelect}
          />
        ))}
        {hidden > 0 && (
          <button
            data-pill
            onClick={(e) => { e.stopPropagation(); onJumpToDay(day) }}
            className="text-left rounded transition-colors duration-decisive"
            style={{
              fontSize: '10px',
              fontWeight: 500,
              color: 'var(--ink-500)',
              padding: '1px 4px',
            }}
            onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-200)' }}
            onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent' }}
          >
            +{hidden} more
          </button>
        )}
      </div>
    </div>
  )
}

// ────────────────────────────────────────────────────────────────────────────
// Compact appointment pill (1-line)
// ────────────────────────────────────────────────────────────────────────────

function AppointmentPill({
  appt, onSelect,
}: {
  appt: Appointment
  onSelect: (a: Appointment) => void
}) {
  const style = styleForStatus(appt.status)
  const time  = appt.start_time?.slice(0, 5) ?? ''

  return (
    <button
      data-pill
      onClick={(e) => { e.stopPropagation(); onSelect(appt) }}
      className="text-left rounded truncate flex items-center gap-1.5 transition-shadow duration-decisive"
      style={{
        background: style.bg,
        borderLeft: `2px solid ${style.rail}`,
        padding: '2px 5px',
        fontSize: '10.5px',
        fontWeight: 500,
        color: style.text,
        minHeight: 18,
      }}
      onMouseEnter={(e) => { e.currentTarget.style.boxShadow = 'var(--shadow-xs)' }}
      onMouseLeave={(e) => { e.currentTarget.style.boxShadow = 'none' }}
      title={`${time} · ${appt.patient?.full_name ?? '—'} · ${appt.treatment_type ?? ''}`}
    >
      <span style={{ flexShrink: 0, opacity: 0.75 }}>{time}</span>
      <span className="truncate">{appt.patient?.full_name ?? '—'}</span>
    </button>
  )
}

// ────────────────────────────────────────────────────────────────────────────
// Convenience exports for the parent — month range helpers
// ────────────────────────────────────────────────────────────────────────────

/**
 * For a given month-anchor date, return the [date_from, date_to] strings
 * the API needs. We expand to the full 6×7 grid (Mon-before-1st to
 * Sun-after-last) so the cells outside the month also render their
 * appointments. The API request is one round-trip.
 */
export function monthGridRange(month: Date): { from: string; to: string } {
  const from = startOfWeek(startOfMonth(month), { weekStartsOn: 1 })
  // 41 days after gridStart inclusive = end of grid
  const to   = addDays(from, 41)
  return {
    from: format(from, 'yyyy-MM-dd'),
    to:   format(to,   'yyyy-MM-dd'),
  }
}

/** addMonths re-export so the parent doesn't need its own date-fns import. */
export { addMonths, endOfMonth }
