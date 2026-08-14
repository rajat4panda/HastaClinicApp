/**
 * HASTA — Appointments · Editorial Wellness
 *
 * Swimlane calendar — one column per doctor, one row per hour.
 * Appointments render as colored blocks positioned by start_time + duration.
 * A live "NOW" indicator crosses the grid at the current time.
 *
 * Data wiring (unchanged from old table view):
 *   • useAppointments({ date })  — paged list of appointments for the day
 *   • useDoctors()               — column headers
 *   • Action hooks:              transition, checkIn, startConsultation, assignDoctor
 *
 * Views: Day is fully implemented; Week / Month show a graceful placeholder
 * so the toggle isn't dead. Those can land in a follow-up.
 */
import {
  addDays, format, isSameDay, parseISO, startOfToday,
  endOfWeek, startOfMonth, startOfWeek,
} from 'date-fns'
import {
  ChevronLeft, ChevronRight, Plus, Calendar as CalIcon,
  Clock, UserCheck, Play, Stethoscope, X,
} from 'lucide-react'
import { useEffect, useMemo, useState, useRef, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'

import {
  useAppointments,
  useAssignDoctor,
  useCheckInAppointment,
  useDoctors,
  useStartConsultation,
  useTransitionStatus,
  type Appointment,
} from '@/api/appointments'
import { BookingDrawer } from '@/components/appointments/BookingDrawer'
import { WeekCalendar } from '@/components/appointments/WeekCalendar'
import {
  MonthCalendar, monthGridRange, addMonths,
} from '@/components/appointments/MonthCalendar'
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from '@/components/ui/select'
import { useCurrentUser } from '@/hooks/useCurrentUser'
import { cn } from '@/lib/utils'

// ── Tuning constants ────────────────────────────────────────────────────────
const HOUR_START = 9        // first hour shown (9 AM)
const HOUR_END   = 18       // last hour shown (exclusive — up to 6 PM)
const HOUR_PX    = 64       // vertical pixels per hour
const TIME_COL   = 68       // width of left time column
const MIN_COL    = 170      // min width of each doctor column
const UNASSIGNED_ID = '__unassigned__'

const HOURS = Array.from({ length: HOUR_END - HOUR_START }, (_, i) => HOUR_START + i)

const BOOKING_ROLES = ['SUPER_ADMIN', 'BRANCH_MGR', 'FRONT_DESK']
const CLINICAL_START_ROLES = ['SUPER_ADMIN', 'BRANCH_MGR', 'DOCTOR']

// ═══════════════════════════════════════════════════════════════════════════
//  Status → visual mapping
// ═══════════════════════════════════════════════════════════════════════════
type StatusKey = 'confirmed' | 'in_session' | 'pending' | 'completed' | 'cancelled'

interface StatusStyle {
  bg:     string
  text:   string
  rail:   string
  label:  string
  dot:    string
}

const STATUS_MAP: Record<string, StatusKey> = {
  BOOKED:      'pending',
  CONFIRMED:   'confirmed',
  CHECKED_IN:  'pending',
  IN_PROGRESS: 'in_session',
  COMPLETED:   'completed',
  CANCELLED:   'cancelled',
  NO_SHOW:     'cancelled',
}

const STATUS_STYLES: Record<StatusKey, StatusStyle> = {
  confirmed: {
    bg:    'var(--mon-100)',
    text:  'var(--mon-800)',
    rail:  'var(--mon-500)',
    label: 'Confirmed',
    dot:   'var(--mon-500)',
  },
  in_session: {
    bg:    'var(--gold-100)',
    text:  'var(--gold-800)',
    rail:  'var(--gold-500)',
    label: 'In session',
    dot:   'var(--gold-500)',
  },
  pending: {
    bg:    'var(--linen-200)',
    text:  'var(--ink-700)',
    rail:  'var(--linen-500)',
    label: 'Pending',
    dot:   'var(--linen-500)',
  },
  completed: {
    bg:    'var(--ink-50)',
    text:  'var(--ink-500)',
    rail:  'var(--ink-300)',
    label: 'Completed',
    dot:   'var(--ink-300)',
  },
  cancelled: {
    bg:    'transparent',
    text:  'var(--ink-300)',
    rail:  'var(--ink-200)',
    label: 'Cancelled',
    dot:   'var(--ink-200)',
  },
}

// ═══════════════════════════════════════════════════════════════════════════
//  Helpers
// ═══════════════════════════════════════════════════════════════════════════

/** Parse "HH:MM[:SS]" into decimal hours. "09:30:00" → 9.5 */
function timeToHours(timeStr: string | null): number {
  if (!timeStr) return HOUR_START
  const [h, m] = timeStr.split(':').map(Number)
  return (h ?? 0) + ((m ?? 0) / 60)
}

function initials(name: string | null | undefined): string {
  if (!name) return '—'
  return name.split(' ').filter(Boolean).slice(0, 2).map(w => w[0]!.toUpperCase()).join('')
}

/** Deterministic tint per doctor id so avatars stay consistent. */
function doctorAvatarBg(id: string): string {
  const tints = [
    'var(--mon-600)', 'var(--mon-500)',
    'var(--gold-500)', 'var(--gold-400)',
    'var(--kumkum-500)',
    '#3D5F7A', // soft info blue from the system
  ]
  let h = 0
  for (let i = 0; i < id.length; i++) h = (h * 31 + id.charCodeAt(i)) | 0
  return tints[Math.abs(h) % tints.length]
}

// ═══════════════════════════════════════════════════════════════════════════
//  Page
// ═══════════════════════════════════════════════════════════════════════════

type ViewMode = 'day' | 'week' | 'month'

export default function AppointmentsPage() {
  const { user } = useCurrentUser()
  const canBook = BOOKING_ROLES.includes(user?.role ?? '')

  const [date, setDate] = useState<Date>(startOfToday())
  const [view, setView] = useState<ViewMode>('day')
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [bookingDefault, setBookingDefault] = useState<{ date?: string }>({ date: undefined })
  const [selected, setSelected] = useState<Appointment | null>(null)

  const dateStr = format(date, 'yyyy-MM-dd')

  // Compute the API range based on view. Day still uses an exact `date`
  // filter so the existing day-view query cache key is preserved.
  const queryParams = useMemo(() => {
    if (view === 'day') {
      return { date: dateStr, page: 1, page_size: 100 }
    }
    if (view === 'week') {
      const from = startOfWeek(date, { weekStartsOn: 1 })
      const to   = endOfWeek(date,   { weekStartsOn: 1 })
      return {
        date_from: format(from, 'yyyy-MM-dd'),
        date_to:   format(to,   'yyyy-MM-dd'),
        page: 1,
        page_size: 200,   // 7 days × ~25 appts ≈ 175 worst-case
      }
    }
    // month — fetch the full 6×7 grid range
    const { from, to } = monthGridRange(date)
    return { date_from: from, date_to: to, page: 1, page_size: 500 }
  }, [view, date, dateStr])

  const { data, isFetching, isError } = useAppointments(queryParams)
  const { data: doctors = [] } = useDoctors()

  // Build doctor columns — one "Unassigned" column appears only if there
  // are unassigned appointments for the selected day.
  const columns = useMemo(() => {
    const appts = data?.items ?? []
    const hasUnassigned = appts.some(a => !a.doctor_id)
    const cols: Array<{ id: string; name: string; specialization?: string | null }> = doctors.map(d => ({
      id: d.id,
      name: d.full_name,
      specialization: null,
    }))
    if (hasUnassigned) {
      cols.push({ id: UNASSIGNED_ID, name: 'Unassigned', specialization: null })
    }
    return cols
  }, [data?.items, doctors])

  // Group appointments by doctor column.
  const apptsByDoctor = useMemo(() => {
    const map = new Map<string, Appointment[]>()
    for (const a of data?.items ?? []) {
      const key = a.doctor_id ?? UNASSIGNED_ID
      if (!map.has(key)) map.set(key, [])
      map.get(key)!.push(a)
    }
    return map
  }, [data?.items])

  const isToday = isSameDay(date, startOfToday())

  const openBooking = (prefillDate?: string) => {
    setBookingDefault({ date: prefillDate ?? dateStr })
    setDrawerOpen(true)
  }

  return (
    <div
      className="flex flex-col h-full page-fade"
      style={{ background: 'var(--linen-50)' }}
    >
      {/* ── Page header ───────────────────────────────────────────────────── */}
      <div className="px-8 pt-8 pb-4">
        <div className="flex items-end justify-between flex-wrap gap-4">
          <div>
            <h1
              className="t-h1"
              style={{ fontSize: '32px', color: 'var(--ink-900)' }}
            >
              Appointments
            </h1>
            <p
              className="mt-1.5 text-[13px]"
              style={{ color: 'var(--ink-500)' }}
            >
              {data
                ? `${data.total} scheduled ${data.total === 1 ? 'visit' : 'visits'} · ${format(date, 'EEE · d MMM yyyy')}`
                : '—'}
            </p>
          </div>
          {canBook && (
            <button
              onClick={() => openBooking()}
              className="inline-flex items-center gap-2 rounded-full px-5 py-2.5 text-[13px] font-medium transition-all duration-considered ease-considered active:scale-[.98]"
              style={{
                background: 'var(--mon-800)',
                color: 'var(--linen-50)',
                boxShadow: '0 1px 2px rgba(11,24,17,0.3), 0 0 0 1px rgba(0,0,0,0.04)',
                letterSpacing: '-0.005em',
              }}
            >
              <Plus size={15} />
              New booking
            </button>
          )}
        </div>
      </div>

      {/* ── Date nav + view toggle + legend ───────────────────────────────── */}
      <div className="px-8 pb-5 flex items-center gap-4 flex-wrap">
        <DateNav date={date} onChange={setDate} isToday={isToday} view={view} />
        <ViewToggle value={view} onChange={setView} />
        <StatusLegend />
      </div>

      {/* ── Calendar body ─────────────────────────────────────────────────── */}
      <div className="flex-1 overflow-hidden px-8 pb-8">
        <div
          className="h-full rounded-2xl overflow-hidden"
          style={{
            background: 'white',
            border: '1px solid var(--linen-300)',
            boxShadow: 'var(--shadow-sm)',
          }}
        >
          {view === 'day' && (
            <DayCalendar
              columns={columns}
              apptsByDoctor={apptsByDoctor}
              isToday={isToday}
              loading={isFetching && !data}
              error={isError}
              onSelect={setSelected}
              onEmptyClick={openBooking}
            />
          )}
          {view === 'week' && (
            <WeekCalendar
              weekStart={startOfWeek(date, { weekStartsOn: 1 })}
              appts={data?.items ?? []}
              doctors={doctors}
              loading={isFetching && !data}
              error={isError}
              onSelect={setSelected}
              onEmptyClick={(dateStr) => {
                setBookingDefault({ date: dateStr })
                setDrawerOpen(true)
              }}
              onJumpToDay={(d) => { setDate(d); setView('day') }}
            />
          )}
          {view === 'month' && (
            <MonthCalendar
              month={startOfMonth(date)}
              appts={data?.items ?? []}
              loading={isFetching && !data}
              error={isError}
              onSelect={setSelected}
              onEmptyClick={(dateStr) => {
                setBookingDefault({ date: dateStr })
                setDrawerOpen(true)
              }}
              onJumpToDay={(d) => { setDate(d); setView('day') }}
            />
          )}
        </div>
      </div>

      {/* ── Drawers ───────────────────────────────────────────────────────── */}
      <BookingDrawer
        open={drawerOpen}
        onOpenChange={setDrawerOpen}
        defaultDate={bookingDefault.date}
        onSuccess={() => setDrawerOpen(false)}
      />
      <AppointmentDetailPanel
        appt={selected}
        currentRole={user?.role}
        currentUserId={user?.id}
        onClose={() => setSelected(null)}
      />
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Date nav
// ═══════════════════════════════════════════════════════════════════════════

function DateNav({
  date, onChange, isToday, view,
}: {
  date: Date
  onChange: (d: Date) => void
  isToday: boolean
  view: ViewMode
}) {
  // Step depends on view: day = ±1 day, week = ±7 days, month = ±1 month
  const step = (dir: -1 | 1) => {
    if (view === 'day')   return onChange(addDays(date, dir))
    if (view === 'week')  return onChange(addDays(date, dir * 7))
    return onChange(addMonths(date, dir))
  }

  // Label format follows the view: weekday + date for day,
  // range for week, month-only for month.
  const label = (() => {
    if (view === 'day')  return format(date, 'EEE · d MMM yyyy')
    if (view === 'week') {
      const from = startOfWeek(date, { weekStartsOn: 1 })
      const to   = endOfWeek(date,   { weekStartsOn: 1 })
      // Same day-of-month (rare): "5 May 2026"
      // Same month: "5 – 11 May 2026"
      // Cross-month: "29 Apr – 5 May 2026"
      return format(from, 'd MMM') === format(to, 'd MMM')
        ? format(from, 'd MMM yyyy')
        : format(from, 'MMM') === format(to, 'MMM')
          ? `${format(from, 'd')} – ${format(to, 'd MMM yyyy')}`
          : `${format(from, 'd MMM')} – ${format(to, 'd MMM yyyy')}`
    }
    return format(date, 'MMMM yyyy')
  })()

  return (
    <div className="flex items-center gap-2">
      <div
        className="inline-flex items-center gap-1 rounded-full pl-1 pr-3 py-1"
        style={{
          background: 'white',
          border: '1px solid var(--linen-300)',
          boxShadow: 'var(--shadow-xs)',
        }}
      >
        <button
          onClick={() => step(-1)}
          className="w-7 h-7 rounded-full flex items-center justify-center transition-colors duration-decisive"
          style={{ color: 'var(--ink-500)' }}
          onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-100)' }}
          onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent' }}
        >
          <ChevronLeft size={15} />
        </button>
        <span
          className="px-2 select-none"
          style={{
            fontSize: '13px',
            color: 'var(--ink-800)',
            fontWeight: 500,
            letterSpacing: '-0.005em',
            minWidth: 170,
            textAlign: 'center',
          }}
        >
          {label}
        </span>
        <button
          onClick={() => step(1)}
          className="w-7 h-7 rounded-full flex items-center justify-center transition-colors duration-decisive"
          style={{ color: 'var(--ink-500)' }}
          onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-100)' }}
          onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent' }}
        >
          <ChevronRight size={15} />
        </button>
      </div>

      <button
        onClick={() => onChange(startOfToday())}
        disabled={isToday}
        className="text-[12.5px] px-3 py-1.5 rounded-full transition-all duration-decisive disabled:opacity-40 disabled:cursor-default"
        style={{
          color: isToday ? 'var(--ink-400)' : 'var(--mon-700)',
          fontWeight: 500,
          letterSpacing: '-0.005em',
        }}
      >
        Today
      </button>
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  View toggle · Day / Week / Month
// ═══════════════════════════════════════════════════════════════════════════

function ViewToggle({
  value, onChange,
}: {
  value: ViewMode
  onChange: (v: ViewMode) => void
}) {
  const items: { key: ViewMode; label: string }[] = [
    { key: 'day',   label: 'Day' },
    { key: 'week',  label: 'Week' },
    { key: 'month', label: 'Month' },
  ]
  return (
    <div
      className="inline-flex items-center rounded-full p-1"
      style={{
        background: 'white',
        border: '1px solid var(--linen-300)',
        boxShadow: 'var(--shadow-xs)',
      }}
    >
      {items.map(it => {
        const active = value === it.key
        return (
          <button
            key={it.key}
            onClick={() => onChange(it.key)}
            className="px-3.5 py-1.5 rounded-full transition-all duration-considered ease-considered"
            style={{
              fontSize: '12.5px',
              fontWeight: active ? 500 : 450,
              color: active ? 'var(--linen-50)' : 'var(--ink-500)',
              background: active ? 'var(--ink-900)' : 'transparent',
              letterSpacing: '-0.005em',
            }}
          >
            {it.label}
          </button>
        )
      })}
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Status legend
// ═══════════════════════════════════════════════════════════════════════════

function StatusLegend() {
  const items: StatusKey[] = ['confirmed', 'in_session', 'pending', 'completed']
  return (
    <div className="hidden md:flex items-center gap-4 ml-auto">
      {items.map(k => {
        const s = STATUS_STYLES[k]
        return (
          <span
            key={k}
            className="flex items-center gap-1.5"
            style={{ fontSize: '11.5px', color: 'var(--ink-500)' }}
          >
            <span
              className="w-2 h-2 rounded-full"
              style={{ background: s.dot }}
            />
            {s.label}
          </span>
        )
      })}
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Day calendar (swim-lane)
// ═══════════════════════════════════════════════════════════════════════════

interface Column {
  id: string
  name: string
  specialization?: string | null
}

function DayCalendar({
  columns, apptsByDoctor, isToday, loading, error, onSelect, onEmptyClick,
}: {
  columns: Column[]
  apptsByDoctor: Map<string, Appointment[]>
  isToday: boolean
  loading: boolean
  error: boolean
  onSelect: (a: Appointment) => void
  onEmptyClick: () => void
}) {
  const scrollRef = useRef<HTMLDivElement>(null)

  // Scroll to current time on mount (if it's today and inside the window)
  useEffect(() => {
    if (!isToday || !scrollRef.current) return
    const now = new Date()
    const hour = now.getHours() + now.getMinutes() / 60
    if (hour < HOUR_START || hour >= HOUR_END) return
    const top = (hour - HOUR_START) * HOUR_PX - 120
    scrollRef.current.scrollTop = Math.max(0, top)
  }, [isToday])

  if (loading) {
    return (
      <div
        className="flex items-center justify-center h-full"
        style={{ color: 'var(--ink-400)', fontSize: '13px' }}
      >
        Loading appointments…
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
  if (columns.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center h-full px-6 text-center">
        <div
          className="w-12 h-12 rounded-full flex items-center justify-center mb-4"
          style={{ background: 'var(--linen-200)', color: 'var(--ink-400)' }}
        >
          <CalIcon size={20} />
        </div>
        <p
          className="t-h2"
          style={{ fontSize: '18px', color: 'var(--ink-800)' }}
        >
          No doctors available
        </p>
        <p
          className="mt-1.5"
          style={{ fontSize: '13px', color: 'var(--ink-500)', maxWidth: 320 }}
        >
          Add doctors or therapists under Operations · Staff to start
          scheduling appointments on this day.
        </p>
      </div>
    )
  }

  return (
    <div className="flex flex-col h-full">
      {/* ── Column headers — doctor avatars ─────────────────────────────── */}
      <div
        className="flex shrink-0"
        style={{
          borderBottom: '1px solid var(--linen-300)',
          background: 'var(--linen-50)',
        }}
      >
        <div
          style={{
            width: TIME_COL,
            borderRight: '1px solid var(--linen-300)',
            background: 'var(--linen-50)',
          }}
        >
          <div
            className="h-[64px] flex items-center justify-center"
            style={{
              fontSize: '10px',
              letterSpacing: '0.14em',
              color: 'var(--ink-300)',
              textTransform: 'uppercase',
              fontWeight: 500,
              fontFamily: 'var(--font-mono)',
            }}
          >
            TIME
          </div>
        </div>
        {columns.map((col, i) => (
          <div
            key={col.id}
            className="flex-1 flex items-center gap-2.5 px-3 py-3"
            style={{
              minWidth: MIN_COL,
              borderRight: i < columns.length - 1 ? '1px solid var(--linen-300)' : 'none',
              height: 64,
            }}
          >
            <div
              className="w-8 h-8 rounded-full flex items-center justify-center shrink-0 text-[11px] font-semibold"
              style={{
                background: col.id === UNASSIGNED_ID
                  ? 'var(--linen-300)'
                  : doctorAvatarBg(col.id),
                color: col.id === UNASSIGNED_ID ? 'var(--ink-500)' : 'var(--linen-50)',
                letterSpacing: '0.02em',
              }}
            >
              {col.id === UNASSIGNED_ID ? '—' : initials(col.name)}
            </div>
            <div className="min-w-0 leading-tight">
              <p
                className="truncate"
                style={{
                  fontSize: '13px',
                  fontWeight: 500,
                  color: 'var(--ink-900)',
                  letterSpacing: '-0.005em',
                }}
              >
                {col.id === UNASSIGNED_ID ? 'Unassigned' : col.name}
              </p>
              <p
                className="mt-0.5 truncate"
                style={{
                  fontSize: '11px',
                  color: 'var(--ink-400)',
                }}
              >
                {col.id === UNASSIGNED_ID ? 'Needs a doctor' : (col.specialization ?? 'Practitioner')}
              </p>
            </div>
          </div>
        ))}
      </div>

      {/* ── Grid body ────────────────────────────────────────────────────── */}
      <div
        ref={scrollRef}
        className="flex-1 overflow-y-auto hasta-scroll-x"
        style={{ background: 'white' }}
      >
        <div
          className="flex relative"
          style={{ minHeight: HOURS.length * HOUR_PX }}
        >
          {/* Time column */}
          <div
            className="shrink-0"
            style={{
              width: TIME_COL,
              borderRight: '1px solid var(--linen-300)',
              background: 'var(--linen-50)',
            }}
          >
            {HOURS.map(h => (
              <div
                key={h}
                className="flex items-start justify-end pr-3 pt-1"
                style={{
                  height: HOUR_PX,
                  fontFamily: 'var(--font-mono)',
                  fontSize: '10.5px',
                  color: 'var(--ink-400)',
                  letterSpacing: '0.02em',
                }}
              >
                {formatHour(h)}
              </div>
            ))}
          </div>

          {/* Doctor columns */}
          {columns.map((col, colIdx) => (
            <div
              key={col.id}
              className="flex-1 relative"
              style={{
                minWidth: MIN_COL,
                borderRight: colIdx < columns.length - 1 ? '1px solid var(--linen-200)' : 'none',
              }}
            >
              {/* Hour grid lines */}
              {HOURS.map((h, i) => (
                <div
                  key={h}
                  onClick={() => onEmptyClick()}
                  className="cursor-pointer transition-colors duration-decisive"
                  style={{
                    height: HOUR_PX,
                    borderBottom: i < HOURS.length - 1 ? '1px solid var(--linen-200)' : 'none',
                  }}
                  onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-50)' }}
                  onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent' }}
                />
              ))}

              {/* Appointment blocks */}
              {(apptsByDoctor.get(col.id) ?? []).map(a => (
                <AppointmentBlock key={a.id} appt={a} onClick={() => onSelect(a)} />
              ))}
            </div>
          ))}

          {/* NOW indicator — spans all doctor columns, not the time column */}
          {isToday && <NowIndicator />}
        </div>
      </div>
    </div>
  )
}

function formatHour(h: number): string {
  const period = h < 12 ? 'am' : 'pm'
  const display = h === 0 ? 12 : h > 12 ? h - 12 : h
  return `${display}:00 ${period}`
}

// ═══════════════════════════════════════════════════════════════════════════
//  Appointment block
// ═══════════════════════════════════════════════════════════════════════════

function AppointmentBlock({ appt, onClick }: { appt: Appointment; onClick: () => void }) {
  const startH = timeToHours(appt.start_time)
  if (startH < HOUR_START || startH >= HOUR_END) return null

  const top    = (startH - HOUR_START) * HOUR_PX
  const height = Math.max(28, (appt.duration_minutes / 60) * HOUR_PX - 2)

  const key = STATUS_MAP[appt.status] ?? 'pending'
  const style = STATUS_STYLES[key]

  const label = appt.treatment_type ?? 'Consult'
  const name  = appt.patient?.full_name ?? 'Walk-in'
  const cancelled = key === 'cancelled'

  return (
    <button
      onClick={onClick}
      className="absolute left-1 right-1 rounded-md overflow-hidden text-left transition-all duration-decisive active:scale-[.99]"
      style={{
        top,
        height,
        background: style.bg,
        borderLeft: `3px solid ${style.rail}`,
        opacity: cancelled ? 0.55 : 1,
        padding: '6px 8px 6px 10px',
        cursor: 'pointer',
      }}
      onMouseEnter={(e) => {
        e.currentTarget.style.transform = 'translateY(-1px)'
        e.currentTarget.style.boxShadow = 'var(--shadow-md)'
      }}
      onMouseLeave={(e) => {
        e.currentTarget.style.transform = 'translateY(0)'
        e.currentTarget.style.boxShadow = 'none'
      }}
    >
      <div
        className="truncate"
        style={{
          fontSize: '12px',
          fontWeight: 500,
          color: style.text,
          letterSpacing: '-0.005em',
          textDecoration: cancelled ? 'line-through' : 'none',
        }}
      >
        {name}
      </div>
      <div
        className="truncate mt-0.5"
        style={{
          fontSize: '10.5px',
          color: style.text,
          opacity: 0.75,
        }}
      >
        {label}
      </div>
    </button>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  NOW indicator — red line showing current time
// ═══════════════════════════════════════════════════════════════════════════

function NowIndicator() {
  const [now, setNow] = useState(new Date())
  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), 60_000)
    return () => clearInterval(id)
  }, [])

  const hour = now.getHours() + now.getMinutes() / 60
  if (hour < HOUR_START || hour >= HOUR_END) return null

  const top = (hour - HOUR_START) * HOUR_PX
  const timeLabel = format(now, 'h:mm a').toLowerCase()

  return (
    <div
      className="absolute left-0 right-0 pointer-events-none z-10"
      style={{ top }}
    >
      <div
        className="w-full flex items-center"
        style={{ height: 1 }}
      >
        <span
          className="w-2.5 h-2.5 rounded-full shrink-0 -ml-[5px]"
          style={{
            background: 'var(--kumkum-500)',
            boxShadow: '0 0 0 3px rgba(184,84,56,0.15)',
          }}
        />
        <div
          className="flex-1"
          style={{ height: 1, background: 'var(--kumkum-500)' }}
        />
        <span
          className="-mr-1 ml-2 px-2 py-0.5 rounded-full shrink-0"
          style={{
            fontSize: '10px',
            fontWeight: 600,
            letterSpacing: '0.08em',
            color: 'var(--kumkum-700)',
            background: 'var(--kumkum-50)',
            border: '1px solid var(--kumkum-200)',
            textTransform: 'uppercase',
            fontFamily: 'var(--font-mono)',
          }}
        >
          NOW · {timeLabel}
        </span>
      </div>
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Appointment detail panel (slides up from the right)
// ═══════════════════════════════════════════════════════════════════════════

function AppointmentDetailPanel({
  appt, currentRole, currentUserId, onClose,
}: {
  appt: Appointment | null
  currentRole?: string
  currentUserId?: string
  onClose: () => void
}) {
  const { data: doctors = [] } = useDoctors()
  const navigate = useNavigate()

  const apptId = appt?.id ?? ''
  const transition = useTransitionStatus(apptId)
  const assignDoctor = useAssignDoctor(apptId)
  const checkIn = useCheckInAppointment(apptId)
  const startConsultation = useStartConsultation(apptId)

  // Close when the appt becomes stale (status transitions, etc.)
  useEffect(() => {
    if (!appt) return
    const anyPending =
      transition.isPending || assignDoctor.isPending ||
      checkIn.isPending || startConsultation.isPending
    // noop — just keeps deps happy; action success triggers refetch via hooks
    void anyPending
  }, [appt, transition.isPending, assignDoctor.isPending, checkIn.isPending, startConsultation.isPending])

  if (!appt) return null

  const canAssign = BOOKING_ROLES.includes(currentRole ?? '')
  const canStart  = CLINICAL_START_ROLES.includes(currentRole ?? '')
  const canDoctorStart = currentRole !== 'DOCTOR' || !appt.doctor_id || appt.doctor_id === currentUserId

  const statusKey = STATUS_MAP[appt.status] ?? 'pending'
  const statusStyle = STATUS_STYLES[statusKey]
  const timeStr = appt.start_time ? appt.start_time.substring(0, 5) : '—'
  const endTimeStr = appt.end_time ? appt.end_time.substring(0, 5) : null

  const actions: Array<{ label: string; onClick: () => void; icon: ReactNode; primary?: boolean }> = []
  if (appt.status === 'BOOKED') {
    actions.push({
      label: 'Confirm',
      onClick: () => transition.mutate({ status: 'CONFIRMED' }),
      icon: <UserCheck size={14} />,
      primary: true,
    })
  }
  if (appt.status === 'CONFIRMED' && appt.doctor_id) {
    actions.push({
      label: 'Check in',
      onClick: () => checkIn.mutate({}),
      icon: <UserCheck size={14} />,
      primary: true,
    })
  }
  if (appt.status === 'CHECKED_IN' && canStart && canDoctorStart) {
    actions.push({
      label: 'Start consultation',
      onClick: () => startConsultation.mutate(undefined, {
        onSuccess: (data) => navigate(data.redirect_url),
      }),
      icon: <Play size={14} />,
      primary: true,
    })
  }
  if (appt.status === 'IN_PROGRESS') {
    actions.push({
      label: 'Open consultation',
      onClick: () => navigate(`/clinical?appointmentId=${appt.id}&encounterId=${appt.id}`),
      icon: <Stethoscope size={14} />,
      primary: true,
    })
  }

  const isPending =
    transition.isPending || assignDoctor.isPending ||
    checkIn.isPending || startConsultation.isPending

  return (
    <>
      {/* Scrim */}
      <div
        className="fixed inset-0 z-40 transition-opacity duration-considered"
        style={{ background: 'rgba(11,24,17,0.32)' }}
        onClick={onClose}
      />
      {/* Panel */}
      <aside
        className="fixed left-1/2 -translate-x-1/2 top-12 sm:top-16 z-50 w-[calc(100%-2rem)] max-w-[480px] max-h-[calc(100vh-6rem)] flex flex-col rounded-xl"
        style={{
          background: 'var(--linen-50)',
          border: '1px solid var(--linen-300)',
          boxShadow: 'var(--shadow-lg)',
          animation: 'hasta-fade-up 240ms cubic-bezier(0.65, 0, 0.35, 1) both',
        }}
      >
        {/* Header */}
        <div
          className="flex items-start justify-between gap-4 px-6 pt-6 pb-5"
          style={{ borderBottom: '1px solid var(--linen-300)' }}
        >
          <div className="min-w-0">
            <div className="flex items-center gap-2 mb-2">
              <span
                className="w-2 h-2 rounded-full"
                style={{ background: statusStyle.dot }}
              />
              <span
                style={{
                  fontSize: '10.5px',
                  fontWeight: 600,
                  letterSpacing: '0.12em',
                  color: statusStyle.text,
                  textTransform: 'uppercase',
                }}
              >
                {statusStyle.label}
              </span>
            </div>
            <h2
              className="t-h2"
              style={{ fontSize: '22px', color: 'var(--ink-900)' }}
            >
              {appt.patient?.full_name ?? 'Walk-in patient'}
            </h2>
            {appt.patient?.hac_code && (
              <p
                className="mt-1"
                style={{
                  fontSize: '11.5px',
                  color: 'var(--ink-400)',
                  fontFamily: 'var(--font-mono)',
                  letterSpacing: '0.02em',
                }}
              >
                {appt.patient.hac_code}
              </p>
            )}
          </div>
          <button
            onClick={onClose}
            className="w-8 h-8 rounded-full flex items-center justify-center shrink-0 transition-colors duration-decisive"
            style={{ color: 'var(--ink-500)', background: 'var(--linen-100)' }}
            onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-200)' }}
            onMouseLeave={(e) => { e.currentTarget.style.background = 'var(--linen-100)' }}
            aria-label="Close"
          >
            <X size={15} />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto px-6 py-5 space-y-5">
          <DetailRow label="Time">
            <span className="inline-flex items-center gap-1.5" style={{ color: 'var(--ink-800)' }}>
              <Clock size={13} style={{ color: 'var(--ink-400)' }} />
              {timeStr}{endTimeStr ? ` – ${endTimeStr}` : ''}{' '}
              <span style={{ color: 'var(--ink-400)' }}>· {appt.duration_minutes} min</span>
            </span>
          </DetailRow>

          <DetailRow label="Date">
            <span style={{ color: 'var(--ink-800)' }}>
              {format(parseISO(appt.appointment_date), 'EEEE, d MMMM yyyy')}
            </span>
          </DetailRow>

          {appt.treatment_type && (
            <DetailRow label="Treatment">
              <span style={{ color: 'var(--ink-800)' }}>{appt.treatment_type}</span>
            </DetailRow>
          )}

          {appt.department && (
            <DetailRow label="Department">
              <span style={{ color: 'var(--ink-800)' }}>{appt.department}</span>
            </DetailRow>
          )}

          <DetailRow label="Practitioner">
            {appt.doctor ? (
              <div className="flex items-center gap-2">
                <span
                  className="w-6 h-6 rounded-full flex items-center justify-center text-[9.5px] font-semibold"
                  style={{
                    background: doctorAvatarBg(appt.doctor.id),
                    color: 'var(--linen-50)',
                  }}
                >
                  {initials(appt.doctor.full_name)}
                </span>
                <span style={{ color: 'var(--ink-800)' }}>{appt.doctor.full_name}</span>
              </div>
            ) : canAssign ? (
              <Select
                onValueChange={(doctorId) => assignDoctor.mutate({ doctor_id: doctorId })}
              >
                <SelectTrigger className="h-8 w-full text-[12.5px]">
                  <SelectValue placeholder="Assign a doctor…" />
                </SelectTrigger>
                <SelectContent>
                  {doctors.map((doctor) => (
                    <SelectItem key={doctor.id} value={doctor.id}>
                      {doctor.full_name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            ) : (
              <span style={{ color: 'var(--gold-700)', fontSize: '12.5px' }}>
                Unassigned — ask front desk
              </span>
            )}
          </DetailRow>

          <DetailRow label="Channel">
            <span
              className="inline-flex items-center px-2 py-0.5 rounded-full border"
              style={{
                fontSize: '11px',
                background: 'var(--linen-100)',
                borderColor: 'var(--linen-300)',
                color: 'var(--ink-700)',
                letterSpacing: '0.02em',
                textTransform: 'capitalize',
              }}
            >
              {appt.channel.replace('_', ' ').toLowerCase()}
            </span>
          </DetailRow>

          {appt.notes && (
            <DetailRow label="Notes">
              <p style={{ color: 'var(--ink-700)', fontSize: '13px', lineHeight: 1.55 }}>
                {appt.notes}
              </p>
            </DetailRow>
          )}

          {appt.cancellation_reason && (
            <div
              className="rounded-lg px-4 py-3"
              style={{
                background: 'var(--kumkum-50)',
                border: '1px solid var(--kumkum-100)',
              }}
            >
              <p
                style={{
                  fontSize: '10.5px',
                  fontWeight: 600,
                  letterSpacing: '0.12em',
                  textTransform: 'uppercase',
                  color: 'var(--kumkum-700)',
                }}
              >
                Cancelled
              </p>
              <p className="mt-1.5" style={{ fontSize: '13px', color: 'var(--kumkum-800)' }}>
                {appt.cancellation_reason}
              </p>
            </div>
          )}
        </div>

        {/* Footer actions */}
        {actions.length > 0 && (
          <div
            className="px-6 py-4 flex items-center gap-2"
            style={{ borderTop: '1px solid var(--linen-300)', background: 'white' }}
          >
            {actions.map((a, i) => (
              <button
                key={a.label}
                onClick={a.onClick}
                disabled={isPending}
                className={cn(
                  'inline-flex items-center gap-2 rounded-full px-4 py-2 text-[12.5px] transition-all duration-considered ease-considered active:scale-[.98] disabled:opacity-50 disabled:cursor-not-allowed',
                )}
                style={{
                  background: a.primary || i === 0 ? 'var(--mon-700)' : 'white',
                  color: a.primary || i === 0 ? 'var(--linen-50)' : 'var(--ink-800)',
                  border: a.primary || i === 0 ? 'none' : '1px solid var(--linen-300)',
                  fontWeight: 500,
                  letterSpacing: '-0.005em',
                  boxShadow: a.primary || i === 0
                    ? '0 1px 2px rgba(11,24,17,0.3)'
                    : 'var(--shadow-xs)',
                }}
              >
                {a.icon}
                {a.label}
              </button>
            ))}
          </div>
        )}
      </aside>
    </>
  )
}

function DetailRow({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <p
        style={{
          fontSize: '10px',
          fontWeight: 600,
          letterSpacing: '0.14em',
          color: 'var(--ink-400)',
          textTransform: 'uppercase',
          marginBottom: 6,
        }}
      >
        {label}
      </p>
      <div style={{ fontSize: '13px', color: 'var(--ink-800)' }}>
        {children}
      </div>
    </div>
  )
}

