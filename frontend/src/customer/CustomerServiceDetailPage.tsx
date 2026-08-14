/**
 * CustomerServiceDetailPage — redesigned.
 *
 * Fixes:
 *   - Safe price formatting (guards against NaN).
 *   - Two-column editorial layout on desktop: hero + info on left, sticky
 *     price/CTA card on right.
 *   - Wrapped in the unified layout — no custom back button needed.
 */
import { useParams, useNavigate } from 'react-router-dom'
import { useService, useBranchId } from '@/customer/lib/serviceHooks'
import {
  IconClock, IconSparkle, IconCheck, IconShield,
  IconArrowRight, IconArrowLeft, IconAlert,
} from '@/customer/components/icons'

function safePrice(price: string | number | null | undefined) {
  const n = typeof price === 'number' ? price : parseFloat(String(price ?? ''))
  if (!Number.isFinite(n) || n <= 0) return { total: '—', base: '—', totalNum: 0 }
  const gstBase = n / 1.18
  return {
    total: `₹${n.toLocaleString('en-IN', { maximumFractionDigits: 0 })}`,
    base:  `₹${gstBase.toLocaleString('en-IN', { maximumFractionDigits: 0 })}`,
    totalNum: n,
  }
}

function fmtDuration(minutes: number): string {
  if (minutes < 60) return `${minutes} minutes`
  const h = Math.floor(minutes / 60)
  const m = minutes % 60
  return m > 0 ? `${h} hr ${m} min` : `${h} hour${h > 1 ? 's' : ''}`
}

export default function CustomerServiceDetailPage() {
  const { serviceId } = useParams<{ serviceId: string }>()
  const navigate      = useNavigate()
  const branchId      = useBranchId()

  const { data: service, isLoading, error } = useService(branchId, serviceId ?? null)

  if (isLoading) {
    return (
      <div className="max-w-5xl mx-auto px-5 lg:px-10 pt-6 lg:pt-12 animate-pulse">
        <div className="h-10 w-40 rounded mb-6" style={{ background: 'var(--c-bg-sunken)' }} />
        <div className="grid lg:grid-cols-3 gap-6">
          <div className="lg:col-span-2 space-y-4">
            <div className="h-64 rounded-[18px]" style={{ background: 'var(--c-bg-sunken)' }} />
            <div className="h-6 rounded w-2/3" style={{ background: 'var(--c-bg-sunken)' }} />
            <div className="h-3 rounded w-full" style={{ background: 'var(--c-bg-sunken)' }} />
            <div className="h-3 rounded w-5/6" style={{ background: 'var(--c-bg-sunken)' }} />
          </div>
          <div className="h-64 rounded-[18px]" style={{ background: 'var(--c-bg-sunken)' }} />
        </div>
      </div>
    )
  }

  if (error || !service) {
    return (
      <div className="max-w-5xl mx-auto px-5 pt-12 text-center">
        <p style={{ color: 'var(--c-ink-muted)' }}>Service not found.</p>
        <button
          onClick={() => navigate('/customer/services')}
          className="mt-4 text-[14px] font-medium"
          style={{ color: 'var(--c-teal)' }}
        >
          Back to services
        </button>
      </div>
    )
  }

  const price = safePrice(service.price)

  return (
    <div className="max-w-5xl mx-auto px-5 lg:px-10 pt-6 lg:pt-10 pb-32 lg:pb-12">
      {/* Back link */}
      <button
        onClick={() => navigate('/customer/services')}
        className="inline-flex items-center gap-1.5 text-[13px] font-medium mb-5 group"
        style={{ color: 'var(--c-ink-muted)' }}
      >
        <IconArrowLeft size={14} />
        <span className="group-hover:underline underline-offset-4">All services</span>
      </button>

      <div className="grid lg:grid-cols-3 gap-6 lg:gap-10">
        {/* Left: content */}
        <div className="lg:col-span-2">
          {/* Hero */}
          <div
            className="rounded-[20px] overflow-hidden h-56 lg:h-72 mb-6 relative"
            style={{
              background: service.image_url
                ? `url(${service.image_url}) center/cover`
                : 'linear-gradient(135deg, #EDF5F3 0%, #DCE8E4 60%, #C8D9D3 100%)',
            }}
          >
            {!service.image_url && (
              <div className="absolute inset-0 flex items-center justify-center">
                <IconSparkle size={64} style={{ color: 'var(--c-teal-soft)', opacity: 0.45 }} />
              </div>
            )}
          </div>

          {/* Category + Title */}
          {service.category_name && (
            <span
              className="inline-block text-[11px] font-medium px-2.5 py-1 rounded-full mb-3"
              style={{ background: 'var(--c-teal-ghost)', color: 'var(--c-teal-ink)' }}
            >
              {service.category_name}
            </span>
          )}
          <h1
            className="font-display text-[32px] lg:text-[44px] leading-[1.05]"
            style={{ color: 'var(--c-ink)', fontWeight: 400 }}
          >
            {service.name}
          </h1>
          <div className="flex items-center gap-4 mt-3 text-[13.5px]" style={{ color: 'var(--c-ink-muted)' }}>
            <span className="flex items-center gap-1.5">
              <IconClock size={14} />
              {fmtDuration(service.duration_minutes)}
            </span>
          </div>

          {/* Description */}
          {service.description && (
            <p
              className="text-[15px] leading-relaxed mt-6"
              style={{ color: 'var(--c-ink-soft)' }}
            >
              {service.description}
            </p>
          )}

          {/* Info sections */}
          <div className="mt-8 space-y-4">
            {service.eligibility_notes && (
              <InfoCard
                title="Who is this for?"
                body={service.eligibility_notes}
                tone="teal"
              />
            )}
            {service.preparation_notes && (
              <InfoCard
                title="How to prepare"
                body={service.preparation_notes}
                tone="teal"
              />
            )}
            {service.aftercare_notes && (
              <InfoCard
                title="Aftercare"
                body={service.aftercare_notes}
                tone="teal"
              />
            )}
            {service.contraindications && (
              <InfoCard
                title="Things to consider"
                body={service.contraindications}
                tone="amber"
              />
            )}
          </div>
        </div>

        {/* Right: sticky price + CTA card (desktop) */}
        <aside className="lg:sticky lg:top-6 lg:self-start">
          <div
            className="rounded-[20px] border p-6"
            style={{
              background: 'var(--c-bg-elev)',
              borderColor: 'var(--c-line)',
              boxShadow: 'var(--c-shadow-md)',
            }}
          >
            <p
              className="text-[11px] tracking-[0.18em] uppercase mb-2"
              style={{ color: 'var(--c-ink-muted)' }}
            >
              Treatment price
            </p>
            <div className="flex items-baseline gap-3">
              <span
                className="font-display text-[34px] leading-none"
                style={{ color: 'var(--c-ink)', fontWeight: 500 }}
              >
                {price.total}
              </span>
            </div>
            <p className="text-[12px] mt-2" style={{ color: 'var(--c-ink-muted)' }}>
              Inclusive of 18% GST · Base fee {price.base}
            </p>

            {/* Desktop CTA */}
            <button
              onClick={() => navigate(`/customer/book?service_id=${service.id}`)}
              disabled={!service.is_bookable_online}
              className="hidden lg:flex mt-5 w-full items-center justify-center gap-2 py-3 rounded-[12px] font-medium text-[14px] transition-colors disabled:opacity-50"
              style={{
                background: 'var(--c-teal)',
                color: '#FAF8F5',
              }}
            >
              {service.is_bookable_online ? 'Book this treatment' : 'Call clinic to book'}
              {service.is_bookable_online && <IconArrowRight size={15} />}
            </button>

            {/* Trust bullets */}
            <ul className="mt-6 space-y-2.5 text-[12.5px]" style={{ color: 'var(--c-ink-soft)' }}>
              <TrustLi icon={<IconShield size={14} />} label="Verified practitioners" />
              <TrustLi icon={<IconCheck size={14} />}  label="Free rescheduling" />
              <TrustLi icon={<IconClock size={14} />}  label="Slots hold for 5 minutes" />
            </ul>
          </div>
        </aside>
      </div>

      {/* Mobile sticky CTA */}
      {service.is_bookable_online ? (
        <div
          className="lg:hidden fixed left-0 right-0 z-20 px-5 c-safe-bottom"
          style={{ bottom: '76px' /* clears bottom nav */ }}
        >
          <div
            className="rounded-[16px] p-4 flex items-center justify-between gap-3 border"
            style={{
              background: 'var(--c-bg-elev)',
              borderColor: 'var(--c-line)',
              boxShadow: 'var(--c-shadow-lg)',
            }}
          >
            <div>
              <p className="text-[11px]" style={{ color: 'var(--c-ink-muted)' }}>
                Total (incl. GST)
              </p>
              <p
                className="font-display text-[22px] leading-none mt-0.5"
                style={{ color: 'var(--c-ink)', fontWeight: 500 }}
              >
                {price.total}
              </p>
            </div>
            <button
              onClick={() => navigate(`/customer/book?service_id=${service.id}`)}
              className="flex items-center gap-2 px-5 py-3 rounded-full font-medium text-[14px]"
              style={{ background: 'var(--c-teal)', color: '#FAF8F5' }}
            >
              Book now
              <IconArrowRight size={15} />
            </button>
          </div>
        </div>
      ) : (
        <div
          className="lg:hidden fixed left-0 right-0 z-20 px-5"
          style={{ bottom: '76px' }}
        >
          <div
            className="rounded-[16px] p-4 text-center text-[13px] border"
            style={{
              background: 'var(--c-bg-elev)',
              borderColor: 'var(--c-line)',
              color: 'var(--c-ink-muted)',
              boxShadow: 'var(--c-shadow-md)',
            }}
          >
            Please call us to book this service.
          </div>
        </div>
      )}
    </div>
  )
}

function InfoCard({
  title, body, tone,
}: { title: string; body: string; tone: 'teal' | 'amber' }) {
  const palette = tone === 'amber'
    ? { bg: 'var(--c-amber-ghost)',   border: 'var(--c-amber)',   ink: 'var(--c-ink)', accent: 'var(--c-amber)',   Icon: IconAlert }
    : { bg: 'var(--c-bg-elev)',       border: 'var(--c-line)',    ink: 'var(--c-ink)', accent: 'var(--c-teal)',    Icon: IconSparkle }
  const Icon = palette.Icon
  return (
    <div
      className="rounded-[16px] p-5 border"
      style={{ background: palette.bg, borderColor: palette.border }}
    >
      <div className="flex items-center gap-2 mb-2" style={{ color: palette.accent }}>
        <Icon size={15} />
        <h3 className="text-[11px] tracking-[0.16em] uppercase font-medium">{title}</h3>
      </div>
      <p className="text-[14px] leading-relaxed" style={{ color: palette.ink }}>
        {body}
      </p>
    </div>
  )
}

function TrustLi({ icon, label }: { icon: JSX.Element; label: string }) {
  return (
    <li className="flex items-center gap-2">
      <span style={{ color: 'var(--c-teal)' }}>{icon}</span>
      {label}
    </li>
  )
}
