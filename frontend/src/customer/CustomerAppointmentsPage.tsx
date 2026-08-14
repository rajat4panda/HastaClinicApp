/**
 * CustomerAppointmentsPage — redesigned.
 *
 * The old design buried the date/time in a grey 2-column detail grid. This
 * design uses a left-side date badge + prominent time so you can scan the list
 * and instantly see "when is my next visit". Cancellation uses a modal rather
 * than inline-replacing the footer.
 */
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { customerStorage } from '@/customer/lib/customerStorage'
import { Page } from '@/customer/components/CustomerLayout'
import {
  IconCalendar,
  IconClock,
  IconUser,
  IconX,
  IconPlus,
  IconChevronRight,
  IconAlert,
} from '@/customer/components/icons'

/* ─── Constants ────────────────────────────────────────────────────────────── */
const BASE = '/api/v1/customer'

interface DoctorSnippet { id: string; full_name: string }
interface AppointmentItem {
  id:               string
  appointment_date: string
  start_time:       string
  end_time:         string
  treatment_type:   string | null
  department:       string | null
  status:           string
  doctor:           DoctorSnippet | null
  notes:            string | null
  queue_token:      number | null
}
interface AppointmentListResponse {
  items: AppointmentItem[]; total: number; page: number; page_size: number; pages: number
}
type Tab = 'upcoming' | 'past'

/* ─── API helpers (same pattern as before, kept local to page) ────────────── */
function buildHeaders(token: string | null): HeadersInit {
  return { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) }
}
async function tryRefresh(): Promise<string | null> {
  const rt = customerStorage.loadRefreshToken()
  if (!rt) return null
  try {
    const res = await fetch(`${BASE}/auth/refresh`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: rt }),
    })
    if (!res.ok) return null
    const data = await res.json()
    customerStorage.saveTokens(data.access_token, data.refresh_token)
    return data.access_token as string
  } catch { return null }
}
async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  let token = customerStorage.loadAccessToken()
  let res = await fetch(`${BASE}${path}`, { ...init, headers: { ...buildHeaders(token), ...init?.headers } })
  if (res.status === 401) {
    const nt = await tryRefresh()
    if (nt) {
      res = await fetch(`${BASE}${path}`, { ...init, headers: { ...buildHeaders(nt), ...init?.headers } })
    } else {
      customerStorage.clear()
      window.location.href = '/customer/login'
      throw new Error('Session expired')
    }
  }
  if (!res.ok) {
    const d = await res.json().catch(() => ({}))
    throw new Error(d?.detail ?? `HTTP ${res.status}`)
  }
  return res.json() as Promise<T>
}
const fetchAppointments = (tab: Tab, page: number) =>
  apiFetch<AppointmentListResponse>(`/appointments?tab=${tab}&page=${page}&page_size=10`)
const cancelAppointment = (id: string) =>
  apiFetch<AppointmentItem>(`/appointments/${id}/cancel`, { method: 'POST' })

/* ─── Formatters ──────────────────────────────────────────────────────────── */
const MONTHS = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec']

function dateParts(iso: string): { day: string; month: string; weekday: string } {
  if (!iso) return { day: '—', month: '', weekday: '' }
  const d = new Date(iso + 'T00:00:00')
  return {
    day:     String(d.getDate()),
    month:   MONTHS[d.getMonth()]!,
    weekday: d.toLocaleDateString('en-IN', { weekday: 'short' }),
  }
}
const fmtTime = (t: string) => {
  if (!t || t === '--:--') return '—'
  const [h, m] = t.split(':').map(Number)
  const s = h >= 12 ? 'pm' : 'am'
  return `${h % 12 || 12}:${String(m).padStart(2, '0')} ${s}`
}

/* ─── Status visuals ──────────────────────────────────────────────────────── */
const STATUS: Record<string, { label: string; bg: string; fg: string; ring: string }> = {
  BOOKED:      { label: 'Booked',      bg: 'var(--c-teal-ghost)',   fg: 'var(--c-teal-ink)', ring: 'var(--c-teal)' },
  CONFIRMED:   { label: 'Confirmed',   bg: 'var(--c-teal-ghost)',   fg: 'var(--c-teal-ink)', ring: 'var(--c-teal)' },
  CHECKED_IN:  { label: 'Checked in',  bg: 'var(--c-amber-ghost)',  fg: 'var(--c-amber)',    ring: 'var(--c-amber)' },
  IN_PROGRESS: { label: 'In progress', bg: 'var(--c-amber-ghost)',  fg: 'var(--c-amber)',    ring: 'var(--c-amber)' },
  COMPLETED:   { label: 'Completed',   bg: 'var(--c-emerald-ghost)', fg: 'var(--c-emerald)', ring: 'var(--c-emerald)' },
  CANCELLED:   { label: 'Cancelled',   bg: 'var(--c-bg-sunken)',    fg: 'var(--c-ink-muted)', ring: 'var(--c-ink-muted)' },
  NO_SHOW:     { label: 'No show',     bg: 'var(--c-rose-ghost)',   fg: 'var(--c-rose)',     ring: 'var(--c-rose)' },
}
const CANCELLABLE = new Set(['BOOKED', 'CONFIRMED'])

/* ─── Component ───────────────────────────────────────────────────────────── */
export default function CustomerAppointmentsPage() {
  const navigate = useNavigate()
  const qc = useQueryClient()

  const [tab, setTab] = useState<Tab>('upcoming')
  const [page, setPage] = useState(1)
  const [cancelTarget, setCancelTarget] = useState<AppointmentItem | null>(null)
  const [cancelError, setCancelError] = useState<string | null>(null)

  const { data, isLoading, isError } = useQuery({
    queryKey: ['customer-appointments', tab, page],
    queryFn:  () => fetchAppointments(tab, page),
    staleTime: 30_000,
  })

  const cancelMut = useMutation({
    mutationFn: cancelAppointment,
    onSuccess: () => {
      setCancelTarget(null); setCancelError(null)
      qc.invalidateQueries({ queryKey: ['customer-appointments'] })
      qc.invalidateQueries({ queryKey: ['customer-home-appointments'] })
    },
    onError: (e: any) => setCancelError(e?.message ?? 'Could not cancel. Please try again.'),
  })

  const switchTab = (t: Tab) => { setTab(t); setPage(1); setCancelError(null) }

  return (
    <Page
      title="My visits"
      subtitle="Your appointments, past and upcoming."
      action={
        <button
          onClick={() => navigate('/customer/book')}
          className="hidden sm:inline-flex items-center gap-1.5 px-4 py-2.5 rounded-full text-[13px] font-medium transition-colors"
          style={{ background: 'var(--c-teal)', color: '#FAF8F5' }}
        >
          <IconPlus size={15} />
          New booking
        </button>
      }
    >
      {/* Tabs */}
      <div
        className="inline-flex rounded-full p-1 mb-6 border"
        style={{ background: 'var(--c-bg-sunken)', borderColor: 'var(--c-line)' }}
      >
        {(['upcoming', 'past'] as Tab[]).map(t => (
          <button
            key={t}
            onClick={() => switchTab(t)}
            className="px-5 py-1.5 rounded-full text-[13px] font-medium transition-colors capitalize"
            style={{
              background: tab === t ? 'var(--c-bg-elev)' : 'transparent',
              color: tab === t ? 'var(--c-ink)' : 'var(--c-ink-muted)',
              boxShadow: tab === t ? 'var(--c-shadow-sm)' : 'none',
            }}
          >
            {t}
          </button>
        ))}
      </div>

      {/* Content */}
      {isLoading ? (
        <div className="space-y-3">
          {[1,2,3].map(i => (
            <div
              key={i}
              className="rounded-[16px] p-5 animate-pulse border"
              style={{ background: 'var(--c-bg-elev)', borderColor: 'var(--c-line)' }}
            >
              <div className="flex gap-4">
                <div className="w-14 h-14 rounded-xl" style={{ background: 'var(--c-bg-sunken)' }} />
                <div className="flex-1 space-y-2">
                  <div className="h-4 rounded w-2/5" style={{ background: 'var(--c-bg-sunken)' }} />
                  <div className="h-3 rounded w-1/3" style={{ background: 'var(--c-bg-sunken)' }} />
                </div>
              </div>
            </div>
          ))}
        </div>
      ) : isError ? (
        <ErrState message="Could not load your appointments. Please try again." />
      ) : !data?.items?.length ? (
        <EmptyState tab={tab} onBook={() => navigate('/customer/book')} />
      ) : (
        <div className="space-y-3">
          {data.items.map(appt => (
            <AppointmentRow
              key={appt.id}
              appt={appt}
              onCancel={() => { setCancelTarget(appt); setCancelError(null) }}
            />
          ))}
        </div>
      )}

      {/* Pagination */}
      {data && data.pages > 1 && (
        <div
          className="flex items-center justify-between pt-4 mt-4 text-[13px] border-t"
          style={{ borderColor: 'var(--c-line)', color: 'var(--c-ink-muted)' }}
        >
          <span>Page {data.page} of {data.pages}</span>
          <div className="flex gap-2">
            <button
              disabled={page === 1}
              onClick={() => setPage(p => p - 1)}
              className="px-3 py-1.5 rounded-lg border disabled:opacity-40"
              style={{ borderColor: 'var(--c-line)', background: 'var(--c-bg-elev)' }}
            >
              Previous
            </button>
            <button
              disabled={page === data.pages}
              onClick={() => setPage(p => p + 1)}
              className="px-3 py-1.5 rounded-lg border disabled:opacity-40"
              style={{ borderColor: 'var(--c-line)', background: 'var(--c-bg-elev)' }}
            >
              Next
            </button>
          </div>
        </div>
      )}

      {/* Mobile FAB for new booking */}
      <button
        onClick={() => navigate('/customer/book')}
        className="sm:hidden fixed right-5 bottom-[86px] z-20 w-14 h-14 rounded-full flex items-center justify-center"
        style={{
          background: 'var(--c-teal)',
          color: '#FAF8F5',
          boxShadow: 'var(--c-shadow-lg)',
        }}
        aria-label="New booking"
      >
        <IconPlus size={24} />
      </button>

      {/* Cancel modal */}
      {cancelTarget && (
        <CancelModal
          appt={cancelTarget}
          pending={cancelMut.isPending}
          error={cancelError}
          onClose={() => { setCancelTarget(null); setCancelError(null) }}
          onConfirm={() => cancelMut.mutate(cancelTarget.id)}
        />
      )}
    </Page>
  )
}

/* ─── Row card ────────────────────────────────────────────────────────────── */
function AppointmentRow({
  appt, onCancel,
}: { appt: AppointmentItem; onCancel: () => void }) {
  const d = dateParts(appt.appointment_date)
  const s = STATUS[appt.status] ?? STATUS.BOOKED!
  const canCancel = CANCELLABLE.has(appt.status)

  return (
    <div
      className="rounded-[16px] border overflow-hidden transition-shadow hover:shadow-md"
      style={{
        background: 'var(--c-bg-elev)',
        borderColor: 'var(--c-line)',
        boxShadow: 'var(--c-shadow-sm)',
      }}
    >
      <div className="flex gap-4 p-4 lg:p-5">
        {/* Date badge */}
        <div
          className="flex flex-col items-center justify-center w-[64px] h-[72px] rounded-[12px] shrink-0"
          style={{ background: 'var(--c-bg-sunken)' }}
        >
          <span
            className="text-[10px] tracking-[0.16em] uppercase"
            style={{ color: 'var(--c-ink-muted)' }}
          >
            {d.weekday}
          </span>
          <span
            className="font-display text-[24px] leading-none mt-0.5"
            style={{ color: 'var(--c-ink)', fontWeight: 500 }}
          >
            {d.day}
          </span>
          <span
            className="text-[10px] uppercase mt-0.5"
            style={{ color: 'var(--c-ink-muted)' }}
          >
            {d.month}
          </span>
        </div>

        {/* Main */}
        <div className="flex-1 min-w-0">
          <div className="flex items-start justify-between gap-3 mb-1.5">
            <div className="min-w-0">
              <h3
                className="font-display text-[17px] lg:text-[19px] leading-tight truncate"
                style={{ color: 'var(--c-ink)', fontWeight: 500 }}
              >
                {appt.treatment_type || 'Appointment'}
              </h3>
              {appt.doctor && (
                <p
                  className="text-[13px] mt-0.5 truncate flex items-center gap-1.5"
                  style={{ color: 'var(--c-ink-soft)' }}
                >
                  <IconUser size={12} style={{ color: 'var(--c-ink-muted)' }} />
                  Dr. {appt.doctor.full_name}
                </p>
              )}
            </div>
            <span
              className="text-[11px] font-medium px-2.5 py-1 rounded-full whitespace-nowrap"
              style={{ background: s.bg, color: s.fg }}
            >
              {s.label}
            </span>
          </div>

          <div
            className="flex items-center gap-4 text-[12.5px] mt-1.5"
            style={{ color: 'var(--c-ink-muted)' }}
          >
            <span className="flex items-center gap-1">
              <IconClock size={12} />
              {fmtTime(appt.start_time)} – {fmtTime(appt.end_time)}
            </span>
            {appt.queue_token != null && (
              <span>· Queue #{appt.queue_token}</span>
            )}
          </div>

          {appt.notes && (
            <p
              className="text-[12.5px] mt-2 italic line-clamp-1"
              style={{ color: 'var(--c-ink-muted)' }}
            >
              "{appt.notes}"
            </p>
          )}
        </div>
      </div>

      {canCancel && (
        <div
          className="px-4 lg:px-5 py-2.5 border-t flex items-center justify-between"
          style={{ borderColor: 'var(--c-line)' }}
        >
          <button
            onClick={onCancel}
            className="text-[12.5px] font-medium transition-colors"
            style={{ color: 'var(--c-rose)' }}
          >
            Cancel appointment
          </button>
          <IconChevronRight size={14} style={{ color: 'var(--c-ink-faint)' }} />
        </div>
      )}
    </div>
  )
}

/* ─── Empty / error states ─────────────────────────────────────────────────── */
function EmptyState({ tab, onBook }: { tab: Tab; onBook: () => void }) {
  return (
    <div
      className="rounded-[18px] p-12 text-center border"
      style={{ background: 'var(--c-bg-elev)', borderColor: 'var(--c-line)' }}
    >
      <div
        className="w-14 h-14 rounded-full mx-auto mb-4 flex items-center justify-center"
        style={{ background: 'var(--c-teal-ghost)', color: 'var(--c-teal)' }}
      >
        <IconCalendar size={22} />
      </div>
      <p
        className="font-display text-[20px]"
        style={{ color: 'var(--c-ink)', fontWeight: 400 }}
      >
        {tab === 'upcoming' ? 'No upcoming visits' : 'No past visits yet'}
      </p>
      <p
        className="text-[13.5px] mt-1.5 max-w-sm mx-auto"
        style={{ color: 'var(--c-ink-muted)' }}
      >
        {tab === 'upcoming'
          ? 'Ready to book? Pick a treatment and reserve a time that works for you.'
          : 'Your completed appointments will show up here.'}
      </p>
      {tab === 'upcoming' && (
        <button
          onClick={onBook}
          className="mt-5 inline-flex items-center gap-1.5 px-5 py-2.5 rounded-full text-[13px] font-medium"
          style={{ background: 'var(--c-teal)', color: '#FAF8F5' }}
        >
          <IconPlus size={15} />
          Book appointment
        </button>
      )}
    </div>
  )
}

function ErrState({ message }: { message: string }) {
  return (
    <div
      className="rounded-[16px] p-5 flex items-start gap-3"
      style={{ background: 'var(--c-rose-ghost)', color: 'var(--c-rose)' }}
    >
      <IconAlert size={18} className="shrink-0 mt-0.5" />
      <p className="text-[13.5px]">{message}</p>
    </div>
  )
}

/* ─── Cancel modal ────────────────────────────────────────────────────────── */
function CancelModal({
  appt, pending, error, onClose, onConfirm,
}: {
  appt:     AppointmentItem
  pending:  boolean
  error:    string | null
  onClose:  () => void
  onConfirm: () => void
}) {
  return (
    <div
      className="fixed inset-0 z-50 flex items-end sm:items-center justify-center p-0 sm:p-4 c-fade-up"
      style={{ background: 'rgba(6, 52, 46, 0.4)', backdropFilter: 'blur(4px)' }}
      onClick={onClose}
    >
      <div
        onClick={e => e.stopPropagation()}
        className="w-full sm:max-w-md rounded-t-[20px] sm:rounded-[20px] p-6"
        style={{ background: 'var(--c-bg-elev)', boxShadow: 'var(--c-shadow-lg)' }}
      >
        <div className="flex items-start justify-between gap-4 mb-4">
          <div
            className="w-10 h-10 rounded-full flex items-center justify-center"
            style={{ background: 'var(--c-rose-ghost)', color: 'var(--c-rose)' }}
          >
            <IconAlert size={18} />
          </div>
          <button
            onClick={onClose}
            className="p-1 -mr-1 rounded-md"
            style={{ color: 'var(--c-ink-muted)' }}
          >
            <IconX size={18} />
          </button>
        </div>

        <h2
          className="font-display text-[22px] leading-tight"
          style={{ color: 'var(--c-ink)', fontWeight: 400 }}
        >
          Cancel this appointment?
        </h2>
        <p className="text-[13.5px] mt-2" style={{ color: 'var(--c-ink-muted)' }}>
          <span className="font-medium" style={{ color: 'var(--c-ink-soft)' }}>
            {appt.treatment_type || 'Appointment'}
          </span>
          {appt.doctor && <> with Dr. {appt.doctor.full_name}</>} on{' '}
          {dateParts(appt.appointment_date).weekday}, {dateParts(appt.appointment_date).day}{' '}
          {dateParts(appt.appointment_date).month} at {fmtTime(appt.start_time)}.
        </p>
        <p className="text-[12.5px] mt-3" style={{ color: 'var(--c-ink-muted)' }}>
          You can rebook any time — cancellation is free.
        </p>

        {error && (
          <div
            className="mt-4 rounded-[12px] px-3 py-2.5 text-[13px]"
            style={{ background: 'var(--c-rose-ghost)', color: 'var(--c-rose)' }}
          >
            {error}
          </div>
        )}

        <div className="flex gap-2 mt-6">
          <button
            onClick={onClose}
            disabled={pending}
            className="flex-1 py-3 rounded-full text-[13px] font-medium border disabled:opacity-50"
            style={{
              background: 'var(--c-bg-elev)',
              borderColor: 'var(--c-line)',
              color: 'var(--c-ink)',
            }}
          >
            Keep it
          </button>
          <button
            onClick={onConfirm}
            disabled={pending}
            className="flex-1 py-3 rounded-full text-[13px] font-medium text-white disabled:opacity-50"
            style={{ background: 'var(--c-rose)' }}
          >
            {pending ? 'Cancelling…' : 'Yes, cancel'}
          </button>
        </div>
      </div>
    </div>
  )
}
