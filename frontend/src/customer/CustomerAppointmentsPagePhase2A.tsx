/**
 * CustomerAppointmentsPagePhase2A — Crest enterprise edition.
 *
 * Same data flow (apiFetch, query keys, cancelAppointment mutation, refresh
 * token retry, query invalidation on cancel). Visual layer rebuilt:
 *   • Inter h1 (was Fraunces 42px italic → 28px sans 600)
 *   • Pill-tab group repointed to enterprise palette
 *   • Loading skeleton uses card surface (not flat linen)
 *   • Prep instructions block uses Crest blue tint
 *   • Mobile FAB repointed to Crest blue
 *   • Cancel sheet error pill uses red palette (was --sem-attention warm)
 */

import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { AlertCircle, Calendar, Plus, Sparkles, ClipboardList } from 'lucide-react'

import {
  AppointmentCard,
  Button,
  EmptyState,
  Sheet,
} from '@/customer/components/ui'
import { useStrings } from '@/lib/strings'
import { customerStorage } from '@/customer/lib/customerStorage'

/* ─── Constants + types ──────────────────────────────────────────────────── */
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
  prep_instructions: string | null
  aftercare_notes:   string | null
}
interface AppointmentListResponse {
  items: AppointmentItem[]
  total: number
  page: number
  page_size: number
  pages: number
}
type Tab = 'upcoming' | 'past'

const CANCELLABLE = new Set(['BOOKED', 'CONFIRMED'])

/* ─── API helpers (unchanged) ─────────────────────────────────────────────── */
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

/* ─── Formatters ─────────────────────────────────────────────────────────── */
const MONTHS = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec']

function dateParts(iso: string): { day: string; month: string; weekday: string } {
  if (!iso) return { day: '—', month: '', weekday: '' }
  const d = new Date(iso + 'T00:00:00')
  return {
    day:     String(d.getDate()),
    month:   MONTHS[d.getMonth()] ?? '',
    weekday: d.toLocaleDateString('en-IN', { weekday: 'short' }),
  }
}
function fmtTime(t: string): string {
  if (!t || t === '--:--') return '—'
  const [h, m] = t.split(':').map(Number)
  const suffix = h >= 12 ? 'pm' : 'am'
  return `${h % 12 || 12}:${String(m).padStart(2, '0')} ${suffix}`
}

/* ─── Server-status → AppointmentCard status mapping ─────────────────────── */
type CardStatus = 'confirmed' | 'in_progress' | 'completed' | 'cancelled' | 'pending'

function mapStatus(serverStatus: string, t: (k: string) => string): {
  cardStatus: CardStatus
  label: string
} {
  switch (serverStatus) {
    case 'BOOKED':      return { cardStatus: 'confirmed',   label: t('customer.visits.statusBooked') }
    case 'CONFIRMED':   return { cardStatus: 'confirmed',   label: t('customer.visits.statusConfirmed') }
    case 'CHECKED_IN':  return { cardStatus: 'in_progress', label: t('customer.visits.statusCheckedIn') }
    case 'IN_PROGRESS': return { cardStatus: 'in_progress', label: t('customer.visits.statusInProgress') }
    case 'COMPLETED':   return { cardStatus: 'completed',   label: t('customer.visits.statusCompleted') }
    case 'CANCELLED':   return { cardStatus: 'cancelled',   label: t('customer.visits.statusCancelled') }
    case 'NO_SHOW':     return { cardStatus: 'cancelled',   label: t('customer.visits.statusNoShow') }
    default:            return { cardStatus: 'pending',     label: serverStatus }
  }
}

/* ─── Tab pill group ─────────────────────────────────────────────────────── */
function Tabs({
  value, onChange, labels,
}: {
  value: Tab
  onChange: (t: Tab) => void
  labels: { upcoming: string; past: string }
}) {
  const tabs: Tab[] = ['upcoming', 'past']
  return (
    <div
      role="tablist"
      style={{
        display:      'inline-flex',
        gap:          2,
        padding:      3,
        borderRadius: 'var(--radius-full)',
        background:   'var(--linen-100)',
        border:       '1px solid var(--color-border)',
      }}
    >
      {tabs.map(tab => {
        const active = tab === value
        return (
          <button
            key={tab}
            type="button"
            role="tab"
            aria-selected={active}
            onClick={() => onChange(tab)}
            style={{
              padding:        '6px 16px',
              borderRadius:   'var(--radius-full)',
              border:         'none',
              background:     active ? '#fff' : 'transparent',
              color:          active ? 'var(--ink-900)' : 'var(--ink-500)',
              fontFamily:     'var(--font-sans)',
              fontSize:       12.5,
              fontWeight:     active ? 500 : 400,
              letterSpacing:  '-0.005em',
              cursor:         'pointer',
              boxShadow:      active ? 'var(--shadow-xs)' : 'none',
              transition:     'background var(--transition-fast), color var(--transition-fast)',
            }}
          >
            {labels[tab]}
          </button>
        )
      })}
    </div>
  )
}

/* ─── Screen ─────────────────────────────────────────────────────────────── */

export default function CustomerAppointmentsPagePhase2A() {
  const navigate = useNavigate()
  const { t } = useStrings()
  const qc = useQueryClient()

  const [tab, setTab] = useState<Tab>('upcoming')
  const [page, setPage] = useState(1)
  const [cancelTarget, setCancelTarget] = useState<AppointmentItem | null>(null)
  const [cancelError, setCancelError] = useState<string | null>(null)

  const { data, isLoading, isError, refetch } = useQuery({
    queryKey:  ['customer-appointments', tab, page],
    queryFn:   () => fetchAppointments(tab, page),
    staleTime: 30_000,
  })

  const cancelMut = useMutation({
    mutationFn: cancelAppointment,
    onSuccess: () => {
      setCancelTarget(null); setCancelError(null)
      qc.invalidateQueries({ queryKey: ['customer-appointments'] })
      qc.invalidateQueries({ queryKey: ['customer-home-appointments'] })
      qc.invalidateQueries({ queryKey: ['customer-home-v2'] })
    },
    onError: (e: unknown) => {
      const err = e as { message?: string }
      setCancelError(err?.message ?? t('customer.visits.cancelModalError'))
    },
  })

  const switchTab = (newTab: Tab) => {
    setTab(newTab); setPage(1); setCancelError(null)
  }

  const goBook = () => navigate('/customer/book')

  const buildMeta = (a: AppointmentItem): string => {
    const timeStr = fmtTime(a.start_time)
    const treatment = a.treatment_type ?? t('customer.visits.treatmentFallback')
    return a.doctor
      ? t('customer.visits.metaLineWithDoctor', {
          time: timeStr, treatment, doctor: a.doctor.full_name,
        })
      : t('customer.visits.metaLine', { time: timeStr, treatment })
  }

  return (
    <div
      style={{
        margin:   '0 auto',
        padding:  '24px 20px 100px',
        maxWidth: 'var(--content-max-width)',
      }}
    >
      {/* ─── Page header ───────────────────────────────────────────────── */}
      <header
        style={{
          display:        'flex',
          alignItems:     'flex-start',
          justifyContent: 'space-between',
          gap:            16,
          marginBottom:   22,
          flexWrap:       'wrap',
        }}
      >
        <div style={{ minWidth: 0 }}>
          <h1
            style={{
              fontFamily:    'var(--font-sans)',
              fontWeight:    600,
              fontSize:      28,
              lineHeight:    1.15,
              letterSpacing: '-0.02em',
              color:         'var(--ink-900)',
              margin:        0,
              marginBottom:  6,
            }}
          >
            {t('customer.visits.heroTitle')}
          </h1>
          <p
            style={{
              fontSize:   13.5,
              lineHeight: 1.55,
              color:      'var(--ink-500)',
              margin:     0,
              maxWidth:   480,
            }}
          >
            {t('customer.visits.heroSub')}
          </p>
        </div>
        <div className="phase2a-desktop-book" style={{ display: 'none' }}>
          <Button
            variant="primary"
            size="md"
            leadingIcon={<Plus size={14} strokeWidth={2} />}
            onClick={goBook}
          >
            {t('customer.visits.newBookingCta')}
          </Button>
        </div>
      </header>

      {/* ─── Tabs ─────────────────────────────────────────────────────── */}
      <div style={{ marginBottom: 18 }}>
        <Tabs
          value={tab}
          onChange={switchTab}
          labels={{
            upcoming: t('customer.visits.tabUpcoming'),
            past:     t('customer.visits.tabPast'),
          }}
        />
      </div>

      {/* ─── Content ──────────────────────────────────────────────────── */}
      {isLoading ? (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          {Array.from({ length: 3 }).map((_, i) => (
            <div
              key={i}
              aria-busy
              style={{
                height:       96,
                background:   '#fff',
                border:       '1px solid var(--color-border)',
                borderRadius: 'var(--radius-lg)',
                boxShadow:    'var(--shadow-card)',
                opacity:      0.6,
              }}
            />
          ))}
        </div>
      ) : isError ? (
        <EmptyState
          icon={<AlertCircle size={20} strokeWidth={1.75} />}
          title={t('customer.visits.loadErrorTitle')}
          body={t('customer.visits.loadErrorSub')}
          cta={{
            label: t('customer.visits.retryCta'),
            onClick: () => refetch(),
          }}
          tone="neutral"
        />
      ) : !data || data.items.length === 0 ? (
        <EmptyState
          icon={<Calendar size={20} strokeWidth={1.75} />}
          title={tab === 'upcoming'
            ? t('customer.visits.emptyUpcomingTitle')
            : t('customer.visits.emptyPastTitle')}
          body={tab === 'upcoming'
            ? t('customer.visits.emptyUpcomingSub')
            : t('customer.visits.emptyPastSub')}
          cta={tab === 'upcoming' ? {
            label: t('customer.visits.emptyBookCta'),
            onClick: goBook,
          } : undefined}
          tone="neutral"
        />
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          {data.items.map(appt => {
            const parts = dateParts(appt.appointment_date)
            const { cardStatus, label } = mapStatus(appt.status, t)
            const canCancel = CANCELLABLE.has(appt.status)
            const showPrep = tab === 'upcoming'
              && appt.prep_instructions
              && (appt.status === 'BOOKED' || appt.status === 'CONFIRMED')
            const showAftercare = appt.status === 'COMPLETED' && tab === 'past'
            return (
              <div key={appt.id}>
                <AppointmentCard
                  day={parts.day}
                  month={parts.month}
                  title={appt.treatment_type ?? t('customer.visits.treatmentFallback')}
                  meta={buildMeta(appt)}
                  status={cardStatus}
                  statusLabel={label}
                  actionLabel={canCancel ? t('customer.visits.cancelCta') : undefined}
                  onAction={canCancel
                    ? () => { setCancelTarget(appt); setCancelError(null) }
                    : undefined}
                  tone={tab === 'past' ? 'past' : 'default'}
                />

                {/* Prep instructions */}
                {showPrep && (
                  <div
                    style={{
                      margin:       '6px 0 4px',
                      padding:      '12px 14px',
                      borderRadius: 'var(--radius-md)',
                      background:   'var(--color-primary-lt)',
                      border:       '1px solid rgba(26, 86, 219, 0.18)',
                    }}
                  >
                    <div
                      style={{
                        display:        'inline-flex',
                        alignItems:     'center',
                        gap:            6,
                        fontSize:       11,
                        fontWeight:     500,
                        letterSpacing:  '0.12em',
                        textTransform:  'uppercase',
                        color:          'var(--color-primary-dk)',
                        marginBottom:   6,
                      }}
                    >
                      <ClipboardList size={12} strokeWidth={2} />
                      Prep instructions
                    </div>
                    <div
                      style={{
                        fontSize:   12.5,
                        lineHeight: 1.55,
                        color:      'var(--color-primary-ink)',
                        whiteSpace: 'pre-wrap',
                      }}
                    >
                      {appt.prep_instructions}
                    </div>
                  </div>
                )}

                {/* Aftercare CTA on completed appointments */}
                {showAftercare && (
                  <div style={{ margin: '6px 0 4px' }}>
                    <Button
                      variant="secondary"
                      size="sm"
                      leadingIcon={<Sparkles size={13} strokeWidth={1.75} />}
                      onClick={() => navigate(`/customer/aftercare/${appt.id}`)}
                    >
                      View aftercare instructions
                    </Button>
                  </div>
                )}
              </div>
            )
          })}
        </div>
      )}

      {/* ─── Pagination ───────────────────────────────────────────────── */}
      {data && data.pages > 1 && (
        <div
          style={{
            display:        'flex',
            alignItems:     'center',
            justifyContent: 'space-between',
            marginTop:      18,
            paddingTop:     14,
            borderTop:      '1px solid var(--color-border)',
            fontSize:       12.5,
            color:          'var(--ink-500)',
          }}
        >
          <span>
            {t('customer.visits.pageOf', { current: data.page, total: data.pages })}
          </span>
          <div style={{ display: 'flex', gap: 8 }}>
            <Button
              variant="secondary"
              size="sm"
              disabled={page === 1}
              onClick={() => setPage(p => p - 1)}
            >
              {t('customer.visits.pagePrev')}
            </Button>
            <Button
              variant="secondary"
              size="sm"
              disabled={page === data.pages}
              onClick={() => setPage(p => p + 1)}
            >
              {t('customer.visits.pageNext')}
            </Button>
          </div>
        </div>
      )}

      {/* ─── Mobile FAB ───────────────────────────────────────────────── */}
      <button
        type="button"
        onClick={goBook}
        aria-label={t('customer.visits.fabAria')}
        className="phase2a-mobile-fab"
        style={{
          position:       'fixed',
          right:          20,
          bottom:         96,
          zIndex:         20,
          width:          52,
          height:         52,
          borderRadius:   '50%',
          background:     'var(--mon-700)',
          color:          '#fff',
          border:         'none',
          display:        'inline-flex',
          alignItems:     'center',
          justifyContent: 'center',
          boxShadow:      '0 4px 16px rgba(20, 72, 194, 0.32)',
          cursor:         'pointer',
          transition:     'background var(--transition-fast), transform var(--transition-fast)',
        }}
      >
        <Plus size={22} strokeWidth={2} />
      </button>

      {/* ─── Cancel confirmation Sheet ───────────────────────────────── */}
      <Sheet
        open={!!cancelTarget}
        onOpenChange={open => {
          if (!open) { setCancelTarget(null); setCancelError(null) }
        }}
        title={t('customer.visits.cancelModalTitle')}
        description={cancelTarget ? buildCancelDescription(cancelTarget, t) : undefined}
      >
        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <div
            style={{
              fontSize:   12.5,
              color:      'var(--ink-500)',
              lineHeight: 1.5,
            }}
          >
            {t('customer.visits.cancelModalReassure')}
          </div>

          {cancelError && (
            <div
              role="alert"
              style={{
                padding:      '10px 14px',
                borderRadius: 'var(--radius-md)',
                background:   'var(--color-red-lt)',
                color:        'var(--color-red)',
                border:       '1px solid rgba(190, 58, 58, 0.18)',
                fontSize:     12.5,
                lineHeight:   1.5,
              }}
            >
              {cancelError}
            </div>
          )}

          <div style={{ display: 'flex', gap: 10 }}>
            <Button
              variant="secondary"
              fullWidth
              disabled={cancelMut.isPending}
              onClick={() => { setCancelTarget(null); setCancelError(null) }}
            >
              {t('customer.visits.cancelModalKeep')}
            </Button>
            <Button
              variant="destructive"
              fullWidth
              loading={cancelMut.isPending}
              onClick={() => cancelTarget && cancelMut.mutate(cancelTarget.id)}
            >
              {cancelMut.isPending
                ? t('customer.visits.cancelModalConfirming')
                : t('customer.visits.cancelModalConfirm')}
            </Button>
          </div>
        </div>
      </Sheet>

      {/* Responsive CTAs: hide FAB on desktop, show header button; vice versa */}
      <style>{`
        @media (min-width: 640px) {
          .phase2a-mobile-fab { display: none !important; }
          .phase2a-desktop-book { display: block !important; }
        }
      `}</style>
    </div>
  )
}

/* ─── Helper: build the cancel description sentence ──────────────────────── */
function buildCancelDescription(
  appt: AppointmentItem,
  t: (k: string, v?: Record<string, string | number>) => string,
): string {
  const parts = dateParts(appt.appointment_date)
  const treatment = appt.treatment_type ?? t('customer.visits.treatmentFallback')
  const doctorSuffix = appt.doctor
    ? t('customer.visits.cancelModalDoctorSuffix', { name: appt.doctor.full_name })
    : ''
  return t('customer.visits.cancelModalBody', {
    treatment,
    doctorSuffix,
    day:   parts.day,
    month: parts.month,
    time:  fmtTime(appt.start_time),
  })
}
