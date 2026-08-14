/**
 * CustomerServicesPage — redesigned.
 *
 * Fixes:
 *   - Proper useDebounce hook instead of window.__searchTimer global hack.
 *   - Responsive grid (2 / 3 / 4 cols) instead of fixed 2.
 *   - Richer service cards with image, category chip, duration + price row.
 *   - Category rail uses horizontal scroll on mobile, wraps on desktop.
 */
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useServiceCategories, useServices, useBranchId } from '@/customer/lib/serviceHooks'
import type { Service } from '@/customer/types'
import { Page } from '@/customer/components/CustomerLayout'
import { IconSearch, IconSparkle, IconClock, IconAlert } from '@/customer/components/icons'

/* ─── Local debounce hook — replaces the window.__searchTimer hack ────────── */
function useDebounced<T>(value: T, delay = 300): T {
  const [v, setV] = useState(value)
  useEffect(() => {
    const t = setTimeout(() => setV(value), delay)
    return () => clearTimeout(t)
  }, [value, delay])
  return v
}

function fmtPrice(price: string): string {
  const n = parseFloat(price)
  if (!Number.isFinite(n)) return '—'
  return `₹${n.toLocaleString('en-IN', { maximumFractionDigits: 0 })}`
}

function fmtDuration(minutes: number): string {
  if (!minutes) return '—'
  if (minutes < 60) return `${minutes} min`
  const h = Math.floor(minutes / 60)
  const m = minutes % 60
  return m > 0 ? `${h}h ${m}m` : `${h}h`
}

/* ─── Service card ─────────────────────────────────────────────────────────── */
function ServiceCard({ service, onClick }: { service: Service; onClick: () => void }) {
  return (
    <button
      onClick={onClick}
      className="group text-left rounded-[18px] overflow-hidden border transition-all duration-200 active:scale-[0.99] hover:shadow-md"
      style={{
        background: 'var(--c-bg-elev)',
        borderColor: 'var(--c-line)',
        boxShadow: 'var(--c-shadow-sm)',
      }}
    >
      {/* Media */}
      <div
        className="relative h-36 lg:h-40 overflow-hidden"
        style={{
          background: service.image_url
            ? `url(${service.image_url}) center/cover`
            : 'linear-gradient(135deg, #EDF5F3 0%, #DCE8E4 60%, #C8D9D3 100%)',
        }}
      >
        {!service.image_url && (
          <div className="absolute inset-0 flex items-center justify-center">
            <IconSparkle size={40} style={{ color: 'var(--c-teal-soft)', opacity: 0.5 }} />
          </div>
        )}
        {service.category_name && (
          <span
            className="absolute top-3 left-3 text-[11px] font-medium px-2 py-0.5 rounded-full"
            style={{
              background: 'rgba(255,255,255,0.92)',
              color: 'var(--c-ink)',
              backdropFilter: 'blur(6px)',
            }}
          >
            {service.category_name}
          </span>
        )}
      </div>

      {/* Body */}
      <div className="p-4">
        <h3
          className="font-display text-[17px] leading-snug line-clamp-2"
          style={{ color: 'var(--c-ink)', fontWeight: 500 }}
        >
          {service.name}
        </h3>
        {service.short_description && (
          <p
            className="text-[12.5px] mt-1 line-clamp-2 leading-snug"
            style={{ color: 'var(--c-ink-muted)' }}
          >
            {service.short_description}
          </p>
        )}
        <div
          className="flex items-center justify-between mt-3 pt-3 border-t"
          style={{ borderColor: 'var(--c-line)' }}
        >
          <span
            className="text-[15px] font-semibold"
            style={{ color: 'var(--c-teal-ink)' }}
          >
            {fmtPrice(service.price)}
          </span>
          <span
            className="text-[12px] flex items-center gap-1"
            style={{ color: 'var(--c-ink-muted)' }}
          >
            <IconClock size={13} />
            {fmtDuration(service.duration_minutes)}
          </span>
        </div>
        {service.eligibility_notes && (
          <div
            className="mt-2 flex items-start gap-1.5 text-[11.5px] leading-snug"
            style={{ color: 'var(--c-amber)' }}
          >
            <IconAlert size={13} className="shrink-0 mt-0.5" />
            <span className="line-clamp-1">{service.eligibility_notes}</span>
          </div>
        )}
      </div>
    </button>
  )
}

/* ─── Main page ────────────────────────────────────────────────────────────── */
export default function CustomerServicesPage() {
  const navigate = useNavigate()
  const branchId = useBranchId()

  const [selectedCat, setSelectedCat] = useState<string | undefined>()
  const [search, setSearch] = useState('')
  const debouncedSearch = useDebounced(search, 300)

  const { data: categories } = useServiceCategories(branchId)
  const { data: servicesData, isLoading } = useServices(branchId, {
    categoryId: selectedCat,
    search:     debouncedSearch || undefined,
  })

  return (
    <Page title="Our services" subtitle="Evidence-based treatments, delivered by licensed practitioners.">
      {/* Search */}
      <div
        className="flex items-center gap-2.5 rounded-[14px] px-4 py-3 mb-4 border"
        style={{ background: 'var(--c-bg-elev)', borderColor: 'var(--c-line)' }}
      >
        <IconSearch size={18} style={{ color: 'var(--c-ink-muted)' }} />
        <input
          type="search"
          placeholder="Search treatments…"
          value={search}
          onChange={e => setSearch(e.target.value)}
          className="flex-1 bg-transparent border-none outline-none text-[14.5px] p-0"
          style={{ color: 'var(--c-ink)' }}
        />
        {search && (
          <button
            onClick={() => setSearch('')}
            className="text-[12px]"
            style={{ color: 'var(--c-ink-muted)' }}
          >
            Clear
          </button>
        )}
      </div>

      {/* Category chips */}
      {categories && categories.length > 0 && (
        <div className="c-scroll-x flex lg:flex-wrap gap-2 mb-6 -mx-5 px-5 lg:mx-0 lg:px-0">
          <CatChip
            label="All treatments"
            active={!selectedCat}
            onClick={() => setSelectedCat(undefined)}
          />
          {categories.map(cat => (
            <CatChip
              key={cat.id}
              label={cat.name}
              active={selectedCat === cat.id}
              onClick={() => setSelectedCat(cat.id === selectedCat ? undefined : cat.id)}
            />
          ))}
        </div>
      )}

      {/* Result count */}
      {!isLoading && servicesData && (
        <p className="text-[13px] mb-4" style={{ color: 'var(--c-ink-muted)' }}>
          {servicesData.total} {servicesData.total === 1 ? 'treatment' : 'treatments'} available
        </p>
      )}

      {/* Grid */}
      {isLoading ? (
        <div className="grid grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3 lg:gap-4">
          {Array.from({ length: 8 }).map((_, i) => (
            <div
              key={i}
              className="rounded-[18px] overflow-hidden animate-pulse"
              style={{ background: 'var(--c-bg-elev)', border: '1px solid var(--c-line)' }}
            >
              <div className="h-36 lg:h-40" style={{ background: 'var(--c-bg-sunken)' }} />
              <div className="p-4 space-y-2">
                <div className="h-4 rounded w-3/4" style={{ background: 'var(--c-bg-sunken)' }} />
                <div className="h-3 rounded w-full" style={{ background: 'var(--c-bg-sunken)' }} />
                <div className="h-4 rounded w-1/3 mt-3" style={{ background: 'var(--c-bg-sunken)' }} />
              </div>
            </div>
          ))}
        </div>
      ) : servicesData && servicesData.items.length > 0 ? (
        <div className="grid grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3 lg:gap-4">
          {servicesData.items.map(svc => (
            <ServiceCard
              key={svc.id}
              service={svc}
              onClick={() => navigate(`/customer/services/${svc.id}`)}
            />
          ))}
        </div>
      ) : (
        <div
          className="rounded-[18px] p-12 text-center border"
          style={{ background: 'var(--c-bg-elev)', borderColor: 'var(--c-line)' }}
        >
          <div
            className="w-14 h-14 rounded-full mx-auto mb-3 flex items-center justify-center"
            style={{ background: 'var(--c-bg-sunken)' }}
          >
            <IconSearch size={22} style={{ color: 'var(--c-ink-muted)' }} />
          </div>
          <p className="font-display text-[18px]" style={{ color: 'var(--c-ink)', fontWeight: 400 }}>
            No treatments found
          </p>
          <p className="text-[13px] mt-1" style={{ color: 'var(--c-ink-muted)' }}>
            Try a different search term or category.
          </p>
          {(search || selectedCat) && (
            <button
              onClick={() => { setSearch(''); setSelectedCat(undefined) }}
              className="mt-4 text-[13px] font-medium"
              style={{ color: 'var(--c-teal)' }}
            >
              Clear filters
            </button>
          )}
        </div>
      )}

      {!branchId && (
        <div
          className="rounded-[14px] p-5 text-center text-[13px] mt-4"
          style={{ background: 'var(--c-rose-ghost)', color: 'var(--c-rose)' }}
        >
          Branch information not found. Please sign in again.
        </div>
      )}
    </Page>
  )
}

/* ─── Category chip ────────────────────────────────────────────────────────── */
function CatChip({
  label, active, onClick,
}: { label: string; active: boolean; onClick: () => void }) {
  return (
    <button
      onClick={onClick}
      className="shrink-0 px-4 py-1.5 rounded-full text-[12.5px] font-medium transition-colors border"
      style={{
        background: active ? 'var(--c-teal)' : 'var(--c-bg-elev)',
        color: active ? '#FAF8F5' : 'var(--c-ink-soft)',
        borderColor: active ? 'var(--c-teal)' : 'var(--c-line)',
      }}
    >
      {label}
    </button>
  )
}
