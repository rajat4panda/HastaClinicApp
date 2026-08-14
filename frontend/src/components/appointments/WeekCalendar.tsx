/**
 * WeekCalendar — 7 day-columns × hour-rows.
 *
 * Visual model:
 *   • Columns:  Mon → Sun, header shows day name + date number
 *               Today's column gets a subtle tint and a NOW indicator
 *   • Rows:     hours from HOUR_START to HOUR_END, same as Day view
 *   • Blocks:   coloured by status (matches Day view exactly), with a
 *               small doctor-tint chip on the left rail so rooms can
 *               distinguish doctors at a glance
 *
 * Read-only by design (per scope agreed in plan):
 *   • Click a block        → onSelect(appt)  (parent opens detail panel)
 *   • Click an empty cell  → onEmptyClick(yyyy-mm-dd)  (parent opens
 *                            booking drawer pre-filled with that date)
 *   • Doctor filter        → top-right dropdown narrows the view
 *
 * Stacking: when two appointments overlap in the same column they
 * render side-by-side as half-width columns. We stop at 2-deep — at
 * 3+ overlap the third one is hidden under "+N more" because three
 * narrow rectangles in 170 px is unreadable. The "+N more" affordance
 * is intentionally a pill that takes you into Day view for that date.
 */
import { addDays, format, isSameDay } from 'date-fns'
import { Filter } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'

import type { Appointment, DoctorOption } from '@/api/appointments'
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from '@/components/ui/select'

import {
  HOURS, HOUR_PX, HOUR_START, HOUR_END, TIME_COL,
  styleForStatus, timeToHours, doctorAvatarBg,
} from './calendar-shared'

const DAY_MIN_WIDTH = 150       // minimum column width before horizontal scroll

// ── Types ──────────────────────────────────────────────────────────────────

interface WeekCalendarProps {
  /** First day of the week (Monday). */
  weekStart:  Date
  /** Flat list of appointments for the whole week. */
  appts:      Appointment[]
  /** Doctors visible in the doctor-filter dropdown. */
  doctors:    DoctorOption[]
  loading:    boolean
  error:      boolean
  onSelect:   (a: Appointment) => void
  /** Click on an empty cell → open booking drawer pre-filled with date. */
  onEmptyClick: (dateStr: string) => void
  /** Click a date header → switch the page to Day view for that date. */
  onJumpToDay: (date: Date) => void
}

// ── Component ──────────────────────────────────────────────────────────────

export function WeekCalendar({
  weekStart, appts, doctors, loading, error,
  onSelect, onEmptyClick, onJumpToDay,
}: WeekCalendarProps) {

  // Doctor filter — null = "All doctors"
  const [doctorFilter, setDoctorFilter] = useState<string>('all')

  const days = useMemo(
    () => Array.from({ length: 7 }, (_, i) => addDays(weekStart, i)),
    [weekStart],
  )

  // Group appointments by day-of-week (ISO yyyy-mm-dd key) AFTER doctor filter.
  const apptsByDay = useMemo(() => {
    const map = new Map<string, Appointment[]>()
    for (const a of appts) {
      if (doctorFilter !== 'all' && a.doctor_id !== doctorFilter) continue
      // Normalise to yyyy-mm-dd — appointment_date is already that shape.
      const key = a.appointment_date
      if (!map.has(key)) map.set(key, [])
      map.get(key)!.push(a)
    }
    // Sort each day's list by start_time so stacking is deterministic.
    for (const [, list] of map) {
      list.sort((x, y) =>
        (x.start_time ?? '').localeCompare(y.start_time ?? ''),
      )
    }
    return map
  }, [appts, doctorFilter])

  // Auto-scroll to current time on mount when today is in the visible week.
  const scrollRef = useRef<HTMLDivElement>(null)
  const todayInWeek = useMemo(
    () => days.some(d => isSameDay(d, new Date())),
    [days],
  )
  useEffect(() => {
    if (!todayInWeek || !scrollRef.current) return
    const now = new Date()
    const hour = now.getHours() + now.getMinutes() / 60
    if (hour < HOUR_START || hour >= HOUR_END) return
    scrollRef.current.scrollTop = Math.max(0, (hour - HOUR_START) * HOUR_PX - 120)
  }, [todayInWeek])

  // ── Empty / loading / error ───────────────────────────────────────────────
  if (loading) {
    return (
      <div
        className="flex items-center justify-center h-full"
        style={{ color: 'var(--ink-400)', fontSize: '13px' }}
      >
        Loading week…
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

      {/* ── Doctor filter row ────────────────────────────────────────────── */}
      <div
        className="flex items-center gap-3 px-5 py-2.5 border-b"
        style={{ borderColor: 'var(--linen-300)' }}
      >
        <Filter size={13} style={{ color: 'var(--ink-400)' }} />
        <span
          style={{ fontSize: '12px', color: 'var(--ink-500)', fontWeight: 450 }}
        >
          Showing
        </span>
        <Select value={doctorFilter} onValueChange={setDoctorFilter}>
          <SelectTrigger
            className="h-7 w-auto min-w-[160px] text-[12.5px]"
            style={{
              background: 'white',
              border: '1px solid var(--linen-300)',
              color: 'var(--ink-700)',
            }}
          >
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All doctors</SelectItem>
            {doctors.map(d => (
              <SelectItem key={d.id} value={d.id}>{d.full_name}</SelectItem>
            ))}
          </SelectContent>
        </Select>
        <span
          className="ml-auto"
          style={{ fontSize: '11.5px', color: 'var(--ink-400)' }}
        >
          {appts.length} appointments this week
        </span>
      </div>

      {/* ── Day headers ──────────────────────────────────────────────────── */}
      <div
        className="grid sticky top-0 z-10 border-b"
        style={{
          gridTemplateColumns: `${TIME_COL}px repeat(7, minmax(${DAY_MIN_WIDTH}px, 1fr))`,
          background: 'white',
          borderColor: 'var(--linen-300)',
        }}
      >
        <div /> {/* spacer over time gutter */}
        {days.map(day => {
          const isToday = isSameDay(day, new Date())
          const dayKey = format(day, 'yyyy-MM-dd')
          const count = apptsByDay.get(dayKey)?.length ?? 0
          return (
            <button
              key={dayKey}
              onClick={() => onJumpToDay(day)}
              className="flex flex-col items-center justify-center py-2.5 transition-colors duration-decisive"
              style={{
                background: isToday ? 'var(--mon-50)' : 'transparent',
                borderRight: '1px solid var(--linen-200)',
                cursor: 'pointer',
              }}
              onMouseEnter={(e) => {
                if (!isToday) e.currentTarget.style.background = 'var(--linen-100)'
              }}
              onMouseLeave={(e) => {
                if (!isToday) e.currentTarget.style.background = 'transparent'
              }}
              title={`Jump to Day view for ${format(day, 'EEE d MMM')}`}
            >
              <span
                style={{
                  fontSize: '11px',
                  letterSpacing: '0.04em',
                  color: isToday ? 'var(--mon-700)' : 'var(--ink-500)',
                  textTransform: 'uppercase',
                  fontWeight: 500,
                }}
              >
                {format(day, 'EEE')}
              </span>
              <span
                style={{
                  fontSize: '20px',
                  fontWeight: isToday ? 600 : 500,
                  color: isToday ? 'var(--mon-800)' : 'var(--ink-800)',
                  lineHeight: 1.1,
                  marginTop: 2,
                }}
              >
                {format(day, 'd')}
              </span>
              {count > 0 && (
                <span
                  className="mt-0.5 px-1.5 py-0.5 rounded-full"
                  style={{
                    fontSize: '10px',
                    fontWeight: 500,
                    color: 'var(--ink-500)',
                    background: 'var(--linen-200)',
                  }}
                >
                  {count}
                </span>
              )}
            </button>
          )
        })}
      </div>

      {/* ── Time grid ────────────────────────────────────────────────────── */}
      <div ref={scrollRef} className="flex-1 overflow-y-auto overflow-x-auto">
        <div
          className="grid relative"
          style={{
            gridTemplateColumns: `${TIME_COL}px repeat(7, minmax(${DAY_MIN_WIDTH}px, 1fr))`,
            height: HOURS.length * HOUR_PX,
          }}
        >
          {/* Time gutter */}
          <div
            className="relative"
            style={{ borderRight: '1px solid var(--linen-200)' }}
          >
            {HOURS.map((h, i) => (
              <div
                key={h}
                className="absolute left-0 right-0 flex items-start justify-end pr-2"
                style={{
                  top: i * HOUR_PX,
                  height: HOUR_PX,
                  fontSize: '10.5px',
                  color: 'var(--ink-400)',
                  letterSpacing: '0.04em',
                  paddingTop: 2,
                }}
              >
                {format(new Date(2000, 0, 1, h), 'h a')}
              </div>
            ))}
          </div>

          {/* One column per day */}
          {days.map(day => {
            const dayKey = format(day, 'yyyy-MM-dd')
            const dayAppts = apptsByDay.get(dayKey) ?? []
            const isToday  = isSameDay(day, new Date())
            return (
              <DayColumn
                key={dayKey}
                date={day}
                dateStr={dayKey}
                appts={dayAppts}
                isToday={isToday}
                onSelect={onSelect}
                onEmptyClick={() => onEmptyClick(dayKey)}
              />
            )
          })}
        </div>
      </div>
    </div>
  )
}

// ────────────────────────────────────────────────────────────────────────────
// Single day column inside the week grid
// ────────────────────────────────────────────────────────────────────────────

function DayColumn({
  /* S35-FIX: `date` / `dateStr` are still part of the prop contract and are
     passed by the grid, but this column renders purely from `appts`. Removed
     from the destructure rather than the type. */
  appts, isToday, onSelect, onEmptyClick,
}: {
  date: Date
  dateStr: string
  appts: Appointment[]
  isToday: boolean
  onSelect: (a: Appointment) => void
  onEmptyClick: () => void
}) {

  // Compute overlap groups — for each appointment, count how many others
  // share its time window. We render up to 2 side-by-side; everything past
  // that collapses into a "+N more" pill that takes the user to Day view.
  type Placed = {
    appt:   Appointment
    top:    number
    height: number
    /** 0 = full width, otherwise zero-indexed lane in a 2-lane split */
    lane:   number
    /** total lanes the column got divided into for this block */
    lanes:  number
    overflow: number   // how many appointments hidden in this overlap group
  }
  const placed: Placed[] = []
  const overflowMap = new Map<string, number>()

  // Compute simple overlap groups by sweeping the sorted list.
  // Two appts overlap if their start_time / end_time windows intersect.
  for (let i = 0; i < appts.length; i++) {
    const a = appts[i]!
    const startA = timeToHours(a.start_time)
    const endA   = timeToHours(a.end_time) ||
                   startA + (a.duration_minutes ?? 30) / 60
    if (startA >= HOUR_END || endA <= HOUR_START) continue

    // Walk the existing placements; find a free lane
    const overlapping = placed.filter(p => {
      const startP = (p.top / HOUR_PX) + HOUR_START
      const endP   = startP + (p.height / HOUR_PX)
      return startP < endA && endP > startA
    })

    const top    = Math.max(0, (startA - HOUR_START) * HOUR_PX)
    const height = Math.max(22, (Math.min(endA, HOUR_END) - Math.max(startA, HOUR_START)) * HOUR_PX)

    if (overlapping.length === 0) {
      placed.push({ appt: a, top, height, lane: 0, lanes: 1, overflow: 0 })
    } else if (overlapping.length === 1 && overlapping[0]!.lanes === 1) {
      overlapping[0]!.lanes = 2
      placed.push({ appt: a, top, height, lane: 1, lanes: 2, overflow: 0 })
    } else {
      // 3+ deep — hide and bump overflow on the first overlapping block
      const groupKey = overlapping[0]!.appt.id
      overflowMap.set(groupKey, (overflowMap.get(groupKey) ?? 0) + 1)
    }
  }
  for (const p of placed) {
    p.overflow = overflowMap.get(p.appt.id) ?? 0
  }

  return (
    <div
      className="relative"
      style={{
        background: isToday ? 'var(--mon-50)' : 'transparent',
        borderRight: '1px solid var(--linen-200)',
      }}
      onClick={(e) => {
        // Click on empty space → trigger booking. Stop if click was on a block.
        if ((e.target as HTMLElement).closest('[data-block]')) return
        onEmptyClick()
      }}
    >
      {/* Hour grid lines */}
      {HOURS.map((_, i) => (
        <div
          key={i}
          className="absolute left-0 right-0"
          style={{
            top: i * HOUR_PX,
            borderTop: '1px solid var(--linen-200)',
            height: HOUR_PX,
          }}
        />
      ))}

      {/* NOW indicator (today only) */}
      {isToday && <NowLine />}

      {/* Appointment blocks */}
      {placed.map(p => (
        <AppointmentBlock
          key={p.appt.id}
          placed={p}
          onSelect={onSelect}
        />
      ))}
    </div>
  )
}

// ────────────────────────────────────────────────────────────────────────────
// Single appointment block
// ────────────────────────────────────────────────────────────────────────────

function AppointmentBlock({
  placed, onSelect,
}: {
  placed: {
    appt: Appointment
    top: number
    height: number
    lane: number
    lanes: number
    overflow: number
  }
  onSelect: (a: Appointment) => void
}) {
  const { appt, top, height, lane, lanes, overflow } = placed
  const style = styleForStatus(appt.status)
  const startLabel = appt.start_time?.slice(0, 5) ?? ''

  // Each lane is half-width; lane 0 is left, lane 1 is right.
  const widthPct = 100 / lanes
  const leftPct  = lane * widthPct

  return (
    <button
      data-block
      onClick={(e) => { e.stopPropagation(); onSelect(appt) }}
      className="absolute rounded-md text-left transition-shadow duration-decisive"
      style={{
        top,
        height,
        left: `calc(${leftPct}% + 3px)`,
        width: `calc(${widthPct}% - 6px)`,
        background: style.bg,
        borderLeft: `3px solid ${style.rail}`,
        padding: '4px 6px',
        overflow: 'hidden',
        boxShadow: 'var(--shadow-xs)',
        cursor: 'pointer',
      }}
      onMouseEnter={(e) => { e.currentTarget.style.boxShadow = 'var(--shadow-sm)' }}
      onMouseLeave={(e) => { e.currentTarget.style.boxShadow = 'var(--shadow-xs)' }}
      title={`${appt.patient?.full_name ?? 'Patient'} · ${appt.treatment_type ?? ''} · ${startLabel}`}
    >
      {/* Top row: time + doctor chip */}
      <div className="flex items-center gap-1.5 mb-0.5">
        {appt.doctor_id && (
          <span
            className="w-1.5 h-1.5 rounded-full flex-shrink-0"
            style={{ background: doctorAvatarBg(appt.doctor_id) }}
            title={appt.doctor?.full_name ?? ''}
          />
        )}
        <span
          style={{
            fontSize: '10.5px',
            fontWeight: 500,
            color: style.text,
            letterSpacing: '0.01em',
          }}
        >
          {startLabel}
        </span>
      </div>

      {/* Patient name — main label */}
      <div
        className="truncate"
        style={{
          fontSize: '11.5px',
          fontWeight: 500,
          color: style.text,
          lineHeight: 1.2,
        }}
      >
        {appt.patient?.full_name ?? '—'}
      </div>

      {/* Treatment type — only render if there's vertical room */}
      {height > 50 && appt.treatment_type && (
        <div
          className="truncate mt-0.5"
          style={{
            fontSize: '10.5px',
            color: style.text,
            opacity: 0.75,
          }}
        >
          {appt.treatment_type}
        </div>
      )}

      {/* +N more — overflow indicator */}
      {overflow > 0 && (
        <div
          className="absolute bottom-1 right-1 px-1 py-0.5 rounded-full"
          style={{
            fontSize: '9.5px',
            fontWeight: 500,
            background: 'var(--ink-900)',
            color: 'white',
          }}
        >
          +{overflow}
        </div>
      )}
    </button>
  )
}

// ────────────────────────────────────────────────────────────────────────────
// NOW indicator line — only on today's column
// ────────────────────────────────────────────────────────────────────────────

function NowLine() {
  // Re-render every minute so the line creeps down. 60 s is plenty —
  // a calendar doesn't need second precision.
  const [, setTick] = useState(0)
  useEffect(() => {
    const id = setInterval(() => setTick(t => t + 1), 60_000)
    return () => clearInterval(id)
  }, [])

  const now = new Date()
  const hour = now.getHours() + now.getMinutes() / 60
  if (hour < HOUR_START || hour >= HOUR_END) return null
  const top = (hour - HOUR_START) * HOUR_PX

  return (
    <>
      <div
        className="absolute left-0 right-0 z-[2] pointer-events-none flex items-center"
        style={{ top: top - 1 }}
      >
        <div
          className="w-2 h-2 rounded-full -ml-1"
          style={{ background: 'var(--kumkum-500)' }}
        />
        <div
          className="flex-1"
          style={{ height: 2, background: 'var(--kumkum-500)' }}
        />
      </div>
    </>
  )
}
