/**
 * CustomerHome — redesigned.
 *
 * The old page was 4 tappable pastel squares and a promo. This one leads with
 * real content: your next upcoming appointment, outstanding balance (if any),
 * and a short list of recommended treatments. Navigation lives in the layout
 * shell — this page focuses on signal, not links.
 */
import { useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { useCustomerAuthStore } from '@/customer/auth/customerAuthStore'
import customerApi from '@/customer/lib/customerApi'
import { customerStorage } from '@/customer/lib/customerStorage'
import { useServices, useBranchId } from '@/customer/lib/serviceHooks'
import {
  IconArrowRight,
  IconCalendar,
  IconClock,
  IconSparkle,
  IconShield,
  IconReceipt,
} from '@/customer/components/icons'
import { Page } from '@/customer/components/CustomerLayout'

/* ─── Types reused from existing customer pages ───────────────────────────── */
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

interface InvoiceSummary {
  id:             string
  invoice_number: string
  total_amount:   number
  balance_due:    number
  status:         string
}
interface InvoiceListResponse { items: InvoiceSummary[] }

/* ─── API helpers (reuse the refresh flow from existing pages) ────────────── */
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
  let token = customerStorage.loadAccessToken()
  let res = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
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

/* ─── Formatters ───────────────────────────────────────────────────────────── */
const fmtDate = (s: string) =>
  new Date(s + 'T00:00:00').toLocaleDateString('en-IN', {
    weekday: 'long', day: 'numeric', month: 'long',
  })

const fmtTime = (t: string) => {
  if (!t || t === '--:--') return '—'
  const [h, m] = t.split(':').map(Number)
  const s = h >= 12 ? 'pm' : 'am'
  const h12 = h % 12 || 12
  return `${h12}:${String(m).padStart(2, '0')} ${s}`
}

const fmtINR = (n: number) =>
  new Intl.NumberFormat('en-IN', {
    style: 'currency', currency: 'INR', maximumFractionDigits: 0,
  }).format(n)

const relativeDay = (iso: string): string => {
  const today = new Date(); today.setHours(0, 0, 0, 0)
  const d = new Date(iso + 'T00:00:00'); d.setHours(0, 0, 0, 0)
  const diff = Math.round((d.getTime() - today.getTime()) / 86_400_000)
  if (diff === 0) return 'Today'
  if (diff === 1) return 'Tomorrow'
  if (diff > 1 && diff < 7) return `In ${diff} days`
  return fmtDate(iso)
}

/* ─── Greeting ─────────────────────────────────────────────────────────────── */
function greeting(): string {
  const h = new Date().getHours()
  if (h < 5)  return 'Good night'
  if (h < 12) return 'Good morning'
  if (h < 17) return 'Good afternoon'
  if (h < 21) return 'Good evening'
  return 'Good night'
}

/* ─── Main component ───────────────────────────────────────────────────────── */
export default function CustomerHome() {
  const { customer } = useCustomerAuthStore()
  const navigate     = useNavigate()
  const branchId     = useBranchId()

  /* Resolve branch id on first mount — same as before */
  useEffect(() => {
    customerApi
      .get<{ id: string }[]>('/branches')
      .then(r => {
        if (r.data.length > 0) localStorage.setItem('hasta_branch_id', r.data[0].id)
      })
      .catch(() => {
        const fb = import.meta.env.VITE_DEFAULT_BRANCH_ID || ''
        if (!localStorage.getItem('hasta_branch_id') && fb) {
          localStorage.setItem('hasta_branch_id', fb)
        }
      })
  }, [])

  /* Next upcoming appointment */
  const { data: appts } = useQuery<AppointmentListResponse>({
    queryKey: ['customer-home-appointments'],
    queryFn:  () => apiFetch('/appointments?tab=upcoming&page=1&page_size=1'),
    staleTime: 30_000,
  })
  const nextAppt = appts?.items?.[0]

  /* Outstanding balance: sum of balance_due across first page of invoices */
  const { data: invoices } = useQuery<InvoiceListResponse>({
    queryKey: ['customer-home-invoices'],
    queryFn:  () => apiFetch('/invoices?page=1&page_size=20'),
    staleTime: 60_000,
  })
  const outstanding = (invoices?.items ?? [])
    .filter(i => i.status !== 'CANCELLED')
    .reduce((sum, i) => sum + (i.balance_due || 0), 0)

  /* Featured services */
  const { data: services } = useServices(branchId, {})
  const featured = (services?.items ?? []).slice(0, 4)

  const firstName = customer?.full_name?.split(' ')[0]

  return (
    <Page
      title={`${greeting()}${firstName ? `, ${firstName}` : ''}`}
      subtitle="Welcome to your clinic portal."
    >
      {/* ── Hero: Book an Appointment ──────────────────────────────────────── */}
      <section className="relative overflow-hidden rounded-[24px] mb-6 c-fade-up">
        <div
          className="relative px-6 py-7 lg:px-10 lg:py-10"
          style={{
            background:
              'radial-gradient(120% 140% at 0% 0%, #0F7066 0%, #0A5D54 45%, #06342E 100%)',
          }}
        >
          {/* Decorative sparkle motif */}
          <div className="absolute top-0 right-0 opacity-[0.08] pointer-events-none">
            <svg width="220" height="220" viewBox="0 0 220 220" fill="none">
              <path
                d="M110 30l12 32 32 12-32 12-12 32-12-32-32-12 32-12 12-32z"
                stroke="#FAF8F5"
                strokeWidth="1"
              />
              <path
                d="M175 120l6 16 16 6-16 6-6 16-6-16-16-6 16-6 6-16z"
                stroke="#FAF8F5"
                strokeWidth="1"
              />
            </svg>
          </div>

          <div className="relative">
            <p
              className="text-[11px] tracking-[0.22em] uppercase mb-2"
              style={{ color: 'rgba(246, 239, 225, 0.7)' }}
            >
              Ready when you are
            </p>
            <h2
              className="font-display text-[28px] lg:text-[38px] leading-[1.05] max-w-md"
              style={{ color: '#FAF8F5', fontWeight: 400 }}
            >
              Book your next <em style={{ color: '#F0D9A8' }}>visit</em>
            </h2>
            <p
              className="mt-3 text-[14px] lg:text-[15px] max-w-md"
              style={{ color: 'rgba(246, 239, 225, 0.74)' }}
            >
              Pick a treatment, choose your practitioner, and reserve a time in under a minute.
            </p>

            <button
              onClick={() => navigate('/customer/book')}
              className="mt-6 inline-flex items-center gap-2 px-5 py-2.5 rounded-full transition-transform active:scale-[0.98]"
              style={{ background: '#F6EFE1', color: '#06342E' }}
            >
              <span className="text-[14px] font-medium">Start booking</span>
              <IconArrowRight size={16} />
            </button>
          </div>
        </div>
      </section>

      {/* ── Two-column on desktop: next visit + balance ────────────────────── */}
      <div className="grid lg:grid-cols-3 gap-4 mb-8">
        {/* Next appointment — spans 2 on desktop */}
        <div className="lg:col-span-2">
          <NextAppointmentCard appt={nextAppt ?? null} onBook={() => navigate('/customer/book')} />
        </div>

        {/* Balance card */}
        <BalanceCard
          amount={outstanding}
          invoiceCount={invoices?.items?.length ?? 0}
          onView={() => navigate('/customer/invoices')}
        />
      </div>

      {/* ── Featured services ──────────────────────────────────────────────── */}
      <section className="mb-10">
        <div className="flex items-end justify-between mb-4">
          <h3
            className="font-display text-[22px] lg:text-[26px]"
            style={{ color: 'var(--c-ink)', fontWeight: 400 }}
          >
            Explore our treatments
          </h3>
          <button
            onClick={() => navigate('/customer/services')}
            className="text-[13px] flex items-center gap-1 transition-colors"
            style={{ color: 'var(--c-teal)' }}
          >
            View all
            <IconArrowRight size={14} />
          </button>
        </div>

        {featured.length === 0 ? (
          <div
            className="rounded-[18px] p-8 text-center text-[14px]"
            style={{ background: 'var(--c-bg-sunken)', color: 'var(--c-ink-muted)' }}
          >
            Our service menu is loading…
          </div>
        ) : (
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            {featured.map(s => (
              <button
                key={s.id}
                onClick={() => navigate(`/customer/services/${s.id}`)}
                className="group text-left rounded-[18px] overflow-hidden border transition-shadow"
                style={{
                  background: 'var(--c-bg-elev)',
                  borderColor: 'var(--c-line)',
                  boxShadow: 'var(--c-shadow-sm)',
                }}
              >
                <div
                  className="h-28 lg:h-32 relative overflow-hidden"
                  style={{
                    background: s.image_url
                      ? `url(${s.image_url}) center/cover`
                      : 'linear-gradient(135deg, #EDF5F3 0%, #DCE8E4 100%)',
                  }}
                >
                  {!s.image_url && (
                    <div className="absolute inset-0 flex items-center justify-center">
                      <IconSparkle size={32} style={{ color: 'var(--c-teal-soft)', opacity: 0.5 }} />
                    </div>
                  )}
                </div>
                <div className="p-3.5">
                  <p
                    className="text-[13.5px] font-medium leading-snug line-clamp-2"
                    style={{ color: 'var(--c-ink)' }}
                  >
                    {s.name}
                  </p>
                  <div className="flex items-center justify-between mt-2">
                    <span className="text-[13px] font-semibold" style={{ color: 'var(--c-teal-ink)' }}>
                      ₹{Math.round(parseFloat(s.price || '0')).toLocaleString('en-IN')}
                    </span>
                    <span className="text-[11px]" style={{ color: 'var(--c-ink-muted)' }}>
                      {s.duration_minutes} min
                    </span>
                  </div>
                </div>
              </button>
            ))}
          </div>
        )}
      </section>

      {/* ── Trust row ──────────────────────────────────────────────────────── */}
      <section
        className="rounded-[18px] border px-5 py-5 mb-4 grid sm:grid-cols-3 gap-4"
        style={{ background: 'var(--c-bg-elev)', borderColor: 'var(--c-line)' }}
      >
        <TrustItem
          icon={<IconShield size={18} />}
          title="Verified practitioners"
          body="Every doctor is licensed and credentialed."
        />
        <TrustItem
          icon={<IconCalendar size={18} />}
          title="Easy rescheduling"
          body="Cancel or move your booking free of charge."
        />
        <TrustItem
          icon={<IconReceipt size={18} />}
          title="Transparent pricing"
          body="GST-inclusive quotes — no surprise fees."
        />
      </section>
    </Page>
  )
}

/* ─── Next appointment card ────────────────────────────────────────────────── */
function NextAppointmentCard({
  appt,
  onBook,
}: {
  appt: AppointmentItem | null
  onBook: () => void
}) {
  const navigate = useNavigate()

  if (!appt) {
    return (
      <div
        className="rounded-[18px] border border-dashed p-6 h-full flex flex-col justify-between min-h-[180px]"
        style={{ borderColor: 'var(--c-line-strong)' }}
      >
        <div>
          <p
            className="text-[11px] tracking-[0.18em] uppercase mb-2"
            style={{ color: 'var(--c-ink-muted)' }}
          >
            Your next visit
          </p>
          <p className="font-display text-[22px]" style={{ color: 'var(--c-ink)', fontWeight: 400 }}>
            Nothing scheduled yet
          </p>
          <p className="text-[13px] mt-1.5" style={{ color: 'var(--c-ink-muted)' }}>
            Book your first appointment to see it here.
          </p>
        </div>
        <button
          onClick={onBook}
          className="mt-4 self-start inline-flex items-center gap-1.5 text-[13px] font-medium"
          style={{ color: 'var(--c-teal)' }}
        >
          Book an appointment
          <IconArrowRight size={14} />
        </button>
      </div>
    )
  }

  return (
    <div
      className="relative rounded-[18px] border p-5 lg:p-6 overflow-hidden h-full"
      style={{
        background: 'var(--c-bg-elev)',
        borderColor: 'var(--c-line)',
        boxShadow: 'var(--c-shadow-sm)',
      }}
    >
      {/* Accent rail */}
      <div
        className="absolute top-5 left-0 bottom-5 w-1 rounded-r"
        style={{ background: 'var(--c-teal)' }}
      />

      <div className="pl-3">
        <div className="flex items-start justify-between gap-3 mb-3">
          <div>
            <p
              className="text-[11px] tracking-[0.18em] uppercase mb-1"
              style={{ color: 'var(--c-teal)' }}
            >
              Your next visit — {relativeDay(appt.appointment_date)}
            </p>
            <h3
              className="font-display text-[22px] lg:text-[26px] leading-tight"
              style={{ color: 'var(--c-ink)', fontWeight: 400 }}
            >
              {appt.treatment_type || 'Appointment'}
            </h3>
            {appt.doctor && (
              <p className="text-[13.5px] mt-1" style={{ color: 'var(--c-ink-soft)' }}>
                with <span className="font-medium">Dr. {appt.doctor.full_name}</span>
              </p>
            )}
          </div>
          <StatusPill status={appt.status} />
        </div>

        <div
          className="flex items-center gap-5 pt-3 mt-3 border-t text-[13px]"
          style={{ borderColor: 'var(--c-line)', color: 'var(--c-ink-soft)' }}
        >
          <span className="flex items-center gap-1.5">
            <IconCalendar size={15} style={{ color: 'var(--c-ink-muted)' }} />
            {fmtDate(appt.appointment_date)}
          </span>
          <span className="flex items-center gap-1.5">
            <IconClock size={15} style={{ color: 'var(--c-ink-muted)' }} />
            {fmtTime(appt.start_time)}
          </span>
        </div>

        <button
          onClick={() => navigate('/customer/appointments')}
          className="mt-4 inline-flex items-center gap-1.5 text-[13px] font-medium"
          style={{ color: 'var(--c-teal)' }}
        >
          Manage appointment
          <IconArrowRight size={14} />
        </button>
      </div>
    </div>
  )
}

/* ─── Balance card ─────────────────────────────────────────────────────────── */
function BalanceCard({
  amount,
  invoiceCount,
  onView,
}: {
  amount:       number
  invoiceCount: number
  onView:       () => void
}) {
  const hasBalance = amount > 0
  return (
    <div
      className="rounded-[18px] border p-5 lg:p-6 h-full flex flex-col justify-between min-h-[180px]"
      style={{
        background: hasBalance ? 'var(--c-amber-ghost)' : 'var(--c-bg-elev)',
        borderColor: hasBalance ? 'var(--c-amber)' : 'var(--c-line)',
        boxShadow: 'var(--c-shadow-sm)',
      }}
    >
      <div>
        <p
          className="text-[11px] tracking-[0.18em] uppercase mb-2"
          style={{ color: hasBalance ? 'var(--c-amber)' : 'var(--c-ink-muted)' }}
        >
          {hasBalance ? 'Outstanding balance' : 'Billing'}
        </p>
        {hasBalance ? (
          <p
            className="font-display text-[30px] lg:text-[34px] leading-none"
            style={{ color: 'var(--c-ink)', fontWeight: 500 }}
          >
            {fmtINR(amount)}
          </p>
        ) : (
          <p
            className="font-display text-[22px] lg:text-[24px]"
            style={{ color: 'var(--c-ink)', fontWeight: 400 }}
          >
            All settled
          </p>
        )}
        <p className="text-[13px] mt-2" style={{ color: 'var(--c-ink-muted)' }}>
          {invoiceCount === 0
            ? 'No invoices yet.'
            : `${invoiceCount} invoice${invoiceCount > 1 ? 's' : ''} on record.`}
        </p>
      </div>

      <button
        onClick={onView}
        className="mt-4 self-start inline-flex items-center gap-1.5 text-[13px] font-medium"
        style={{ color: hasBalance ? 'var(--c-amber)' : 'var(--c-teal)' }}
      >
        {hasBalance ? 'View invoices' : 'View billing history'}
        <IconArrowRight size={14} />
      </button>
    </div>
  )
}

function TrustItem({
  icon, title, body,
}: { icon: JSX.Element; title: string; body: string }) {
  return (
    <div className="flex items-start gap-3">
      <div
        className="w-9 h-9 rounded-full flex items-center justify-center shrink-0"
        style={{ background: 'var(--c-teal-ghost)', color: 'var(--c-teal)' }}
      >
        {icon}
      </div>
      <div>
        <p className="text-[13.5px] font-medium" style={{ color: 'var(--c-ink)' }}>
          {title}
        </p>
        <p className="text-[12.5px] mt-0.5 leading-snug" style={{ color: 'var(--c-ink-muted)' }}>
          {body}
        </p>
      </div>
    </div>
  )
}

function StatusPill({ status }: { status: string }) {
  const map: Record<string, { bg: string; fg: string; label: string }> = {
    BOOKED:      { bg: 'var(--c-teal-ghost)',    fg: 'var(--c-teal-ink)', label: 'Booked'      },
    CONFIRMED:   { bg: 'var(--c-teal-ghost)',    fg: 'var(--c-teal-ink)', label: 'Confirmed'   },
    CHECKED_IN:  { bg: 'var(--c-amber-ghost)',   fg: 'var(--c-amber)',    label: 'Checked in'  },
    IN_PROGRESS: { bg: 'var(--c-amber-ghost)',   fg: 'var(--c-amber)',    label: 'In progress' },
    COMPLETED:   { bg: 'var(--c-emerald-ghost)', fg: 'var(--c-emerald)',  label: 'Completed'   },
    CANCELLED:   { bg: 'var(--c-bg-sunken)',     fg: 'var(--c-ink-muted)', label: 'Cancelled'  },
    NO_SHOW:     { bg: 'var(--c-rose-ghost)',    fg: 'var(--c-rose)',     label: 'No show'     },
  }
  const s = map[status] ?? { bg: 'var(--c-bg-sunken)', fg: 'var(--c-ink-muted)', label: status }
  return (
    <span
      className="text-[11px] font-medium px-2.5 py-1 rounded-full whitespace-nowrap"
      style={{ background: s.bg, color: s.fg }}
    >
      {s.label}
    </span>
  )
}
