/**
 * CustomerHomePhase2A — Crest enterprise edition.
 *
 * Same data flow as before — only the rendering layer changed:
 *   • Inter throughout (no Fraunces italic hero)
 *   • Page-header pattern matches the staff dashboard (26px title + slate sub)
 *   • Greeting becomes a small eyebrow above title, not the title itself
 *   • Category tiles redrawn — flat surface, blue icon tile, mono count
 *   • Floating callback button repointed to Crest blue
 *
 * Bug fixes (the existing file shipped with these — verified against routes.tsx):
 *   • navigate('/services') → '/customer/services'
 *   • navigate('/appointments/${id}') → '/customer/appointments'
 *     (no /customer/appointments/:id route exists; list view is the right
 *      destination — the user can act on the appointment from there)
 *   • navigate('/services?category=skin') → '/customer/services?category=skin'
 */

import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Sparkles, Scissors, Leaf, Hand, Calendar, Phone } from 'lucide-react'

import { AppointmentCard, EmptyState } from '@/customer/components/ui'
import { CustomerCallbackSheet } from '@/customer/CustomerCallbackSheet'
import { useStrings } from '@/lib/strings'
import { useCustomerAuthStore } from '@/customer/auth/customerAuthStore'
import { customerStorage } from '@/customer/lib/customerStorage'

/* ─── Types ──────────────────────────────────────────────────────────────── */
interface AppointmentItem {
  id:               string
  appointment_date: string
  start_time:       string
  end_time:         string
  treatment_type:   string | null
  status:           string
  doctor:           { id: string; full_name: string } | null
}
interface AppointmentListResponse { items: AppointmentItem[] }

/* ─── API helpers (unchanged) ─────────────────────────────────────────────── */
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

async function apiFetch<T>(path: string): Promise<T> {
  const token = customerStorage.loadAccessToken()
  let res = await fetch(`${BASE}${path}`, {
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
  })
  if (res.status === 401) {
    const nt = await tryRefresh()
    if (!nt) throw new Error('unauthenticated')
    res = await fetch(`${BASE}${path}`, {
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${nt}` },
    })
  }
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

/* ─── Local helpers ──────────────────────────────────────────────────────── */
function splitDate(iso: string): { day: number; month: string } {
  const d = new Date(iso + 'T00:00:00')
  return {
    day: d.getDate(),
    month: d.toLocaleDateString('en-IN', { month: 'short' }).toUpperCase(),
  }
}

function fmtMeta(iso: string, time: string, doctorName: string | null): string {
  const d = new Date(iso + 'T00:00:00')
  const dow = d.toLocaleDateString('en-IN', { weekday: 'short' })
  let timeStr = '—'
  if (time && time !== '--:--') {
    const [h, m] = time.split(':').map(Number)
    const s = h >= 12 ? 'pm' : 'am'
    const h12 = h % 12 || 12
    timeStr = `${h12}:${String(m).padStart(2, '0')} ${s}`
  }
  return doctorName ? `${dow} ${timeStr} · ${doctorName}` : `${dow} ${timeStr}`
}

function mapStatus(s: string): 'confirmed' | 'in_progress' | 'completed' | 'cancelled' | 'pending' {
  const k = s.toLowerCase()
  if (k === 'confirmed' || k === 'scheduled') return 'confirmed'
  if (k === 'in_session' || k === 'in_progress' || k === 'checked_in') return 'in_progress'
  if (k === 'completed' || k === 'done') return 'completed'
  if (k === 'cancelled' || k === 'canceled') return 'cancelled'
  return 'pending'
}

function greetingKey(): 'customer.home.greetingMorning' | 'customer.home.greetingAfternoon' | 'customer.home.greetingEvening' {
  const h = new Date().getHours()
  if (h < 12) return 'customer.home.greetingMorning'
  if (h < 17) return 'customer.home.greetingAfternoon'
  return 'customer.home.greetingEvening'
}

/* ─── Section eyebrow label ──────────────────────────────────────────────── */
function SectionLabel({ children }: { children: React.ReactNode }) {
  return (
    <div
      style={{
        fontSize:      11,
        fontWeight:    500,
        letterSpacing: '0.14em',
        textTransform: 'uppercase',
        color:         'var(--ink-400)',
        marginBottom:  10,
      }}
    >
      {children}
    </div>
  )
}

/* ─── Category tile ──────────────────────────────────────────────────────── */
function CategoryTile({
  icon, label, count, onClick,
}: {
  icon: React.ReactNode
  label: string
  count: string
  onClick: () => void
}) {
  const [hovered, setHovered] = useState(false)
  return (
    <button
      type="button"
      onClick={onClick}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      style={{
        display:        'flex',
        flexDirection:  'column',
        alignItems:     'flex-start',
        gap:            10,
        padding:        16,
        background:     '#fff',
        border:         `1px solid ${hovered ? 'var(--color-border-2)' : 'var(--color-border)'}`,
        borderRadius:   'var(--radius-lg)',
        boxShadow:      hovered ? 'var(--shadow-sm)' : 'var(--shadow-card)',
        cursor:         'pointer',
        textAlign:      'left',
        fontFamily:     'var(--font-sans)',
        transition:     'border-color var(--transition-fast), box-shadow var(--transition-fast)',
      }}
    >
      <div
        aria-hidden
        style={{
          width:          32,
          height:         32,
          borderRadius:   'var(--radius-md)',
          background:     'var(--color-primary-lt)',
          color:          'var(--color-primary-dk)',
          display:        'flex',
          alignItems:     'center',
          justifyContent: 'center',
        }}
      >
        {icon}
      </div>
      <div
        style={{
          fontSize:      14.5,
          fontWeight:    600,
          color:         'var(--ink-900)',
          letterSpacing: '-0.01em',
          lineHeight:    1.2,
          marginTop:     2,
        }}
      >
        {label}
      </div>
      <div
        style={{
          fontSize:   11.5,
          color:      'var(--ink-500)',
          fontFamily: 'var(--font-mono)',
        }}
      >
        {count}
      </div>
    </button>
  )
}

/* ─── Screen ─────────────────────────────────────────────────────────────── */

export default function CustomerHomePhase2A() {
  const navigate = useNavigate()
  const { t } = useStrings()
  const firstName = useCustomerAuthStore(
    s => s.customer?.full_name?.split(' ')[0] ?? null,
  )

  const [callbackOpen, setCallbackOpen] = useState(false)

  const { data: appts, isLoading } = useQuery<AppointmentListResponse>({
    queryKey: ['customer-home-v2', 'next-appointment'],
    queryFn:  () => apiFetch('/appointments?tab=upcoming&page=1&page_size=1'),
    retry:    false,
  })

  const nextVisit: AppointmentItem | undefined = appts?.items?.[0]

  const categories = useMemo(
    () => [
      {
        key:   'skin',
        icon:  <Sparkles size={16} strokeWidth={1.75} />,
        label: t('customer.home.categorySkin'),
        count: t('customer.home.categoryTreatmentCount', { count: 12 }),
        path:  '/customer/services?category=skin',
      },
      {
        key:   'hair',
        icon:  <Scissors size={16} strokeWidth={1.75} />,
        label: t('customer.home.categoryHair'),
        count: t('customer.home.categoryTreatmentCount', { count: 8 }),
        path:  '/customer/services?category=hair',
      },
      {
        key:   'wellness',
        icon:  <Leaf size={16} strokeWidth={1.75} />,
        label: t('customer.home.categoryWellness'),
        count: t('customer.home.categoryTreatmentCount', { count: 6 }),
        path:  '/customer/services?category=wellness',
      },
      {
        key:   'body',
        icon:  <Hand size={16} strokeWidth={1.75} />,
        label: t('customer.home.categoryBody'),
        count: t('customer.home.categoryTreatmentCount', { count: 9 }),
        path:  '/customer/services?category=body',
      },
    ],
    [t],
  )

  const heroTitle = firstName ? t(greetingKey()) : 'Welcome back.'

  return (
    <div
      style={{
        margin:  '0 auto',
        padding: '24px 20px 80px',
        maxWidth: 'var(--content-max-width)',
      }}
    >
      {/* ─── Page header ───────────────────────────────────────────────── */}
      <header style={{ marginBottom: 28 }}>
        {firstName && (
          <div
            style={{
              fontSize:       11,
              fontWeight:     500,
              letterSpacing:  '0.14em',
              textTransform:  'uppercase',
              color:          'var(--ink-400)',
              marginBottom:   8,
            }}
          >
            {t('customer.home.greeting', { name: firstName })}
          </div>
        )}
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
          {heroTitle}
        </h1>
        <p
          style={{
            fontSize:    13.5,
            lineHeight:  1.55,
            color:       'var(--ink-500)',
            margin:      0,
            maxWidth:    420,
          }}
        >
          {t('customer.home.weatherNote')}
        </p>
      </header>

      {/* ─── Next visit ───────────────────────────────────────────────── */}
      <section style={{ marginBottom: 28 }}>
        <SectionLabel>{t('customer.home.nextVisitLabel')}</SectionLabel>

        {isLoading ? (
          <div
            style={{
              height:       96,
              background:   '#fff',
              border:       '1px solid var(--color-border)',
              borderRadius: 'var(--radius-lg)',
              boxShadow:    'var(--shadow-card)',
              opacity:      0.6,
            }}
            aria-busy
            aria-label={t('common.labels.loading')}
          />
        ) : nextVisit ? (
          <AppointmentCard
            day={splitDate(nextVisit.appointment_date).day}
            month={splitDate(nextVisit.appointment_date).month}
            title={nextVisit.treatment_type ?? t('common.labels.service')}
            meta={fmtMeta(
              nextVisit.appointment_date,
              nextVisit.start_time,
              nextVisit.doctor?.full_name ?? null,
            )}
            status={mapStatus(nextVisit.status)}
            actionLabel={t('customer.visits.manageCta')}
            onAction={() => navigate('/customer/appointments')}
          />
        ) : (
          <EmptyState
            icon={<Calendar size={20} strokeWidth={1.75} />}
            title={t('customer.home.noVisitsYet')}
            body={t('customer.home.noVisitsYetSub')}
            cta={{
              label: t('common.actions.explore'),
              onClick: () => navigate('/customer/services'),
            }}
          />
        )}
      </section>

      {/* ─── Explore ──────────────────────────────────────────────────── */}
      <section>
        <SectionLabel>{t('customer.home.exploreLabel')}</SectionLabel>
        <div
          style={{
            display:             'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))',
            gap:                 12,
          }}
        >
          {categories.map(c => (
            <CategoryTile
              key={c.key}
              icon={c.icon}
              label={c.label}
              count={c.count}
              onClick={() => navigate(c.path)}
            />
          ))}
        </div>
      </section>

      {/* ─── Floating callback button (P2-09) ─────────────────────────── */}
      <button
        type="button"
        onClick={() => setCallbackOpen(true)}
        aria-label="Request a callback"
        style={{
          position:       'fixed',
          right:          20,
          bottom:         88, // clears CustomerLayout bottom nav (~64px) + 24px gap
          zIndex:         30,
          display:        'flex',
          alignItems:     'center',
          gap:            8,
          padding:        '10px 16px',
          borderRadius:   'var(--radius-full)',
          background:     'var(--mon-700)',
          color:          '#fff',
          border:         'none',
          cursor:         'pointer',
          fontFamily:     'var(--font-sans)',
          fontSize:       13,
          fontWeight:     500,
          letterSpacing:  '-0.005em',
          boxShadow:      '0 4px 16px rgba(20, 72, 194, 0.30)',
          transition:     'background var(--transition-fast), box-shadow var(--transition-fast), transform var(--transition-fast)',
        }}
        onMouseEnter={e => {
          e.currentTarget.style.background = 'var(--mon-800)'
          e.currentTarget.style.transform  = 'translateY(-1px)'
          e.currentTarget.style.boxShadow  = '0 6px 20px rgba(20, 72, 194, 0.36)'
        }}
        onMouseLeave={e => {
          e.currentTarget.style.background = 'var(--mon-700)'
          e.currentTarget.style.transform  = 'translateY(0)'
          e.currentTarget.style.boxShadow  = '0 4px 16px rgba(20, 72, 194, 0.30)'
        }}
      >
        <Phone size={14} strokeWidth={1.75} aria-hidden />
        Request callback
      </button>

      {/* Callback sheet */}
      <CustomerCallbackSheet
        open={callbackOpen}
        onOpenChange={setCallbackOpen}
      />
    </div>
  )
}
