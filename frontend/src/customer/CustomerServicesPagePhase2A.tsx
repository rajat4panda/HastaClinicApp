/**
 * CustomerServicesPagePhase2A — Crest enterprise edition.
 *
 * Same data hooks (useServices / useServiceCategories / useBranchId), same
 * routing. Visual layer rebuilt:
 *   • Page header pattern matches the dashboard's PatientsPage
 *   • Filter chips repointed to Crest blue active state
 *   • Search input is the new staff-style Input primitive
 *   • Grid uses 280px min cells (was 260) — slightly looser, matches new card
 *     visual weight after the shadow add in iteration 2
 *   • Loading skeleton uses tighter linen-100 with shadow-card
 */

import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Search, X, Sparkles, AlertCircle } from 'lucide-react'

import { ServiceCard, Input, EmptyState } from '@/customer/components/ui'
import { useStrings } from '@/lib/strings'
import { useServiceCategories, useServices, useBranchId } from '@/customer/lib/serviceHooks'
import type { Service } from '@/customer/types'

/* ─── Local helpers ──────────────────────────────────────────────────────── */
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
  return n.toLocaleString('en-IN', { maximumFractionDigits: 0 })
}

function fmtMeta(service: Service): string {
  const min = service.duration_minutes
  const durStr = min < 60
    ? `${min} min`
    : min % 60 === 0
      ? `${min / 60}h`
      : `${Math.floor(min / 60)}h ${min % 60}m`
  return service.category_name ? `${durStr} · ${service.category_name}` : durStr
}

/* ─── Filter chip ────────────────────────────────────────────────────────── */
function CategoryChip({
  label, active, onClick,
}: {
  label: string
  active: boolean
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
        padding:        '6px 14px',
        borderRadius:   'var(--radius-full)',
        border:         `1px solid ${
          active
            ? 'var(--mon-700)'
            : hovered
              ? 'var(--color-border-2)'
              : 'var(--color-border)'
        }`,
        background:     active
          ? 'var(--mon-700)'
          : hovered
            ? 'var(--linen-100)'
            : '#fff',
        color:          active ? '#fff' : 'var(--ink-700)',
        fontFamily:     'var(--font-sans)',
        fontSize:       12.5,
        fontWeight:     active ? 500 : 400,
        letterSpacing:  '-0.005em',
        cursor:         'pointer',
        whiteSpace:     'nowrap',
        flexShrink:     0,
        transition:     'background var(--transition-fast), color var(--transition-fast), border-color var(--transition-fast)',
      }}
    >
      {label}
    </button>
  )
}

/* ─── Loading skeleton ───────────────────────────────────────────────────── */
function LoadingGrid() {
  return (
    <div
      style={{
        display:             'grid',
        gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))',
        gap:                 16,
      }}
    >
      {Array.from({ length: 6 }).map((_, i) => (
        <div
          key={i}
          aria-busy
          style={{
            height:       170,
            background:   '#fff',
            border:       '1px solid var(--color-border)',
            borderRadius: 'var(--radius-lg)',
            boxShadow:    'var(--shadow-card)',
            opacity:      0.6,
          }}
        />
      ))}
    </div>
  )
}

/* ─── Section eyebrow ────────────────────────────────────────────────────── */
function SectionLabel({ children }: { children: React.ReactNode }) {
  return (
    <div
      style={{
        fontSize:      11,
        fontWeight:    500,
        letterSpacing: '0.14em',
        textTransform: 'uppercase',
        color:         'var(--ink-400)',
        marginBottom:  12,
      }}
    >
      {children}
    </div>
  )
}

/* ─── Screen ─────────────────────────────────────────────────────────────── */

export default function CustomerServicesPagePhase2A() {
  const navigate = useNavigate()
  const { t } = useStrings()
  const branchId = useBranchId()

  const [selectedCat, setSelectedCat] = useState<string | undefined>()
  const [search, setSearch] = useState('')
  const debouncedSearch = useDebounced(search, 300)

  const { data: categories } = useServiceCategories(branchId)
  const { data: servicesData, isLoading, isError, error, refetch } = useServices(branchId, {
    categoryId: selectedCat,
    search:     debouncedSearch || undefined,
  })

  const hasResults = servicesData && servicesData.items.length > 0
  const isSearching = search.trim().length > 0
  const countStr = servicesData
    ? servicesData.total === 1
      ? t('customer.catalogue.countOne', { count: servicesData.total })
      : t('customer.catalogue.countMany', { count: servicesData.total })
    : ''

  // Friendly error message extraction
  const errorMessage = isError
    ? (error as any)?.response?.data?.detail
      ?? (error as any)?.message
      ?? 'Unknown error'
    : null

  return (
    <div
      style={{
        margin:   '0 auto',
        padding:  '24px 20px 80px',
        maxWidth: 'var(--content-max-width)',
      }}
    >
      {/* ─── Page header ───────────────────────────────────────────────── */}
      <header style={{ marginBottom: 24 }}>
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
          {t('customer.catalogue.heroTitle')}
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
          {t('customer.catalogue.heroSub')}
        </p>
      </header>

      {/* ─── Search input ─────────────────────────────────────────────── */}
      <div style={{ marginBottom: 14, maxWidth: 440 }}>
        <Input
          placeholder={t('customer.catalogue.searchPlaceholder')}
          value={search}
          onChange={e => setSearch(e.target.value)}
          leadingIcon={<Search size={14} strokeWidth={1.75} />}
          trailingIcon={
            search ? (
              <button
                type="button"
                onClick={() => setSearch('')}
                aria-label={t('customer.catalogue.searchClear')}
                style={{
                  background: 'transparent',
                  border:     'none',
                  padding:    4,
                  cursor:     'pointer',
                  display:    'inline-flex',
                  alignItems: 'center',
                  color:      'var(--ink-400)',
                }}
              >
                <X size={14} strokeWidth={1.75} />
              </button>
            ) : undefined
          }
        />
      </div>

      {/* ─── Category chips ──────────────────────────────────────────── */}
      {categories && categories.length > 0 && (
        <div
          style={{
            display:                 'flex',
            gap:                     8,
            marginBottom:            22,
            overflowX:               'auto',
            paddingBottom:           4,
            scrollbarWidth:          'none',
            WebkitOverflowScrolling: 'touch',
          }}
        >
          <CategoryChip
            label={t('customer.catalogue.allCategoriesChip')}
            active={!selectedCat}
            onClick={() => setSelectedCat(undefined)}
          />
          {categories.map(cat => (
            <CategoryChip
              key={cat.id}
              label={cat.name}
              active={selectedCat === cat.id}
              onClick={() => setSelectedCat(cat.id === selectedCat ? undefined : cat.id)}
            />
          ))}
        </div>
      )}

      {/* ─── Result count ─────────────────────────────────────────────── */}
      {!isLoading && servicesData && servicesData.total > 0 && (
        <SectionLabel>{countStr}</SectionLabel>
      )}

      {/* ─── Grid / Loading / Error / Empty ────────────────────────────── */}
      {isLoading ? (
        <LoadingGrid />
      ) : isError ? (
        <EmptyState
          icon={<AlertCircle size={20} strokeWidth={1.75} />}
          title="Something went wrong"
          body={`We couldn't load the catalogue. ${errorMessage}`}
          cta={{
            label: 'Try again',
            onClick: () => refetch(),
          }}
          tone="neutral"
        />
      ) : hasResults ? (
        <div
          style={{
            display:             'grid',
            gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))',
            gap:                 16,
          }}
        >
          {servicesData.items.map(svc => (
            <ServiceCard
              key={svc.id}
              name={svc.name}
              meta={fmtMeta(svc)}
              priceAmount={fmtPrice(svc.price)}
              priceFromLabel={t('customer.catalogue.fromPriceLabel')}
              onReserve={() => navigate(`/customer/services/${svc.id}`)}
            />
          ))}
        </div>
      ) : isSearching ? (
        <EmptyState
          icon={<Search size={20} strokeWidth={1.75} />}
          title={t('customer.catalogue.emptySearch')}
          body={t('customer.catalogue.emptySearchSub')}
          cta={{
            label: t('customer.catalogue.emptySearchClear'),
            onClick: () => setSearch(''),
            variant: 'secondary',
          }}
          tone="neutral"
        />
      ) : (
        <EmptyState
          icon={<Sparkles size={20} strokeWidth={1.75} />}
          title={t('customer.catalogue.emptyFirstLoad')}
          body={t('customer.catalogue.emptyFirstLoadSub')}
          tone="neutral"
        />
      )}
    </div>
  )
}
