/**
 * StepServicePhase2A — Step 1 of the booking wizard, Crest enterprise edition.
 *
 * Contract preserved byte-for-byte:
 *   - Same exported ServiceItem type (re-exported for compatibility).
 *   - Same props interface: { selected, onSelect }.
 *   - Same data fetch: GET /services?branch_id=...&size=100
 *   - Same filter: is_bookable_online !== false
 *   - Same selection behavior: tap card → onSelect → shell advances to step 2
 *
 * Visual layer rebuilt:
 *   - Inter throughout (no Fraunces serif on titles or prices)
 *   - Filter chips repointed to Crest blue active state with hover wash
 *   - Service tile: white surface with shadow-card; selected state uses
 *     Crest blue border + lifted shadow + filled check badge
 */

import { useEffect, useMemo, useState } from 'react'
import { AlertCircle, Check, Clock } from 'lucide-react'

import { EmptyState } from '@/customer/components/ui'
import { useStrings } from '@/lib/strings'
import customerApi from '@/customer/lib/customerApi'

/* ─── Types (re-exported for compatibility with legacy call sites) ────────── */

export interface ServiceItem {
  id:                 string
  name:               string
  description?:       string
  short_description?: string
  price:              string | number
  duration_minutes:   number
  category_name?:     string
  is_bookable_online?: boolean
}

interface Props {
  selected: ServiceItem | null
  onSelect: (s: ServiceItem) => void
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

/* ─── Service tile ───────────────────────────────────────────────────────── */
function ServiceTile({
  service, selected, onClick, selectedLabel,
}: {
  service: ServiceItem
  selected: boolean
  onClick: () => void
  selectedLabel: string
}) {
  const [hovered, setHovered] = useState(false)
  return (
    <button
      type="button"
      onClick={onClick}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      aria-pressed={selected}
      style={{
        width:          '100%',
        textAlign:      'left',
        padding:        16,
        borderRadius:   'var(--radius-lg)',
        background:     '#fff',
        border:         `1px solid ${selected ? 'var(--mon-700)' : hovered ? 'var(--color-border-2)' : 'var(--color-border)'}`,
        boxShadow:      selected
          ? '0 0 0 3px rgba(20, 72, 194, 0.12), var(--shadow-card)'
          : hovered
            ? 'var(--shadow-sm)'
            : 'var(--shadow-card)',
        cursor:         'pointer',
        position:       'relative',
        fontFamily:     'var(--font-sans)',
        transition:     'border-color var(--transition-fast), box-shadow var(--transition-fast)',
      }}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, alignItems: 'flex-start' }}>
        <div style={{ minWidth: 0, flex: 1 }}>
          <div
            style={{
              fontSize:      14.5,
              fontWeight:    600,
              lineHeight:    1.25,
              color:         'var(--ink-900)',
              letterSpacing: '-0.01em',
              marginBottom:  service.category_name ? 4 : (service.short_description ? 6 : 0),
              paddingRight:  selected ? 28 : 0,
            }}
          >
            {service.name}
          </div>
          {service.category_name && (
            <div
              style={{
                fontSize:      10.5,
                fontWeight:    500,
                letterSpacing: '0.12em',
                textTransform: 'uppercase',
                color:         'var(--ink-400)',
                marginBottom:  service.short_description ? 8 : 0,
              }}
            >
              {service.category_name}
            </div>
          )}
          {service.short_description && (
            <div
              style={{
                fontSize:    13,
                lineHeight:  1.5,
                color:       'var(--ink-600)',
                display:     '-webkit-box',
                WebkitLineClamp: 2,
                WebkitBoxOrient: 'vertical',
                overflow:    'hidden',
              }}
            >
              {service.short_description}
            </div>
          )}
        </div>
        <div style={{ textAlign: 'right', flexShrink: 0 }}>
          <div
            style={{
              fontSize:      18,
              fontWeight:    600,
              color:         'var(--ink-900)',
              lineHeight:    1,
              letterSpacing: '-0.015em',
            }}
          >
            ₹{Number(service.price).toLocaleString('en-IN', { maximumFractionDigits: 0 })}
          </div>
          <div
            style={{
              fontSize:    11,
              color:       'var(--ink-500)',
              marginTop:   6,
              display:     'inline-flex',
              alignItems:  'center',
              justifyContent: 'flex-end',
              gap:         4,
              fontFamily:  'var(--font-mono)',
            }}
          >
            <Clock size={11} strokeWidth={1.75} />
            {service.duration_minutes} min
          </div>
        </div>
      </div>
      {selected && (
        <span
          aria-label={selectedLabel}
          style={{
            position:    'absolute',
            top:         12,
            right:       12,
            width:       20,
            height:      20,
            borderRadius: '50%',
            background:  'var(--mon-700)',
            color:       '#fff',
            display:     'inline-flex',
            alignItems:  'center',
            justifyContent: 'center',
          }}
        >
          <Check size={11} strokeWidth={2.5} />
        </span>
      )}
    </button>
  )
}

/* ─── Skeleton ───────────────────────────────────────────────────────────── */
function LoadingGrid() {
  return (
    <div
      style={{
        display:             'grid',
        gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))',
        gap:                 12,
      }}
    >
      {Array.from({ length: 6 }).map((_, i) => (
        <div
          key={i}
          aria-busy
          style={{
            height:       110,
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

/* ─── Main component ─────────────────────────────────────────────────────── */

export function StepServicePhase2A({ selected, onSelect }: Props) {
  const { t } = useStrings()
  const [services,       setServices]       = useState<ServiceItem[]>([])
  const [loading,        setLoading]        = useState(true)
  const [error,          setError]          = useState<string | null>(null)
  const [activeCategory, setActiveCategory] = useState('__all__')
  const [reloadKey,      setReloadKey]      = useState(0)

  useEffect(() => {
    let cancelled = false
    const load = async () => {
      setLoading(true); setError(null)
      try {
        let bid = localStorage.getItem('hasta_branch_id') || ''
        if (!bid) {
          const br = await customerApi.get<{ id: string }[]>('/branches')
          if (br.data.length > 0) {
            bid = br.data[0].id
            localStorage.setItem('hasta_branch_id', bid)
          }
        }
        if (!bid) {
          if (!cancelled) setError(t('customer.bookingStepService.loadErrorSub'))
          return
        }
        const r = await customerApi.get('/services', { params: { branch_id: bid, size: 100 } })
        const items: ServiceItem[] = r.data.items ?? r.data ?? []
        if (!cancelled) setServices(items.filter(s => s.is_bookable_online !== false))
      } catch (e: unknown) {
        if (cancelled) return
        const err = e as { response?: { data?: { detail?: string } }; message?: string }
        setError(
          err.response?.data?.detail ??
          err.message ??
          t('customer.bookingStepService.loadErrorSub'),
        )
      } finally {
        if (!cancelled) setLoading(false)
      }
    }
    load()
    return () => { cancelled = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [reloadKey])

  const categories = useMemo(() => {
    const unique = Array.from(new Set(services.map(s => s.category_name ?? 'General'))).sort()
    return ['__all__', ...unique]
  }, [services])

  const visible = useMemo(
    () => activeCategory === '__all__'
      ? services
      : services.filter(s => (s.category_name ?? 'General') === activeCategory),
    [services, activeCategory],
  )

  /* ─── Error ──────────────────────────────────────────────────────────── */
  if (error && !loading) {
    return (
      <EmptyState
        icon={<AlertCircle size={20} strokeWidth={1.75} />}
        title={t('customer.bookingStepService.loadErrorTitle')}
        body={error}
        cta={{
          label: t('customer.bookingStepService.retryCta'),
          onClick: () => setReloadKey(k => k + 1),
        }}
        tone="neutral"
      />
    )
  }

  /* ─── Loading ────────────────────────────────────────────────────────── */
  if (loading) return <LoadingGrid />

  /* ─── No bookable services ───────────────────────────────────────────── */
  if (services.length === 0) {
    return (
      <EmptyState
        icon={<AlertCircle size={20} strokeWidth={1.75} />}
        title={t('customer.bookingStepService.emptyAllTitle')}
        body={t('customer.bookingStepService.emptyAllSub')}
        tone="neutral"
      />
    )
  }

  /* ─── Main render ────────────────────────────────────────────────────── */
  return (
    <div>
      {/* Category rail */}
      {categories.length > 1 && (
        <div
          style={{
            display:                 'flex',
            gap:                     8,
            marginBottom:            20,
            overflowX:               'auto',
            paddingBottom:           4,
            scrollbarWidth:          'none',
            WebkitOverflowScrolling: 'touch',
          }}
        >
          {categories.map(cat => (
            <CategoryChip
              key={cat}
              label={cat === '__all__' ? t('customer.bookingStepService.allChip') : cat}
              active={activeCategory === cat}
              onClick={() => setActiveCategory(cat)}
            />
          ))}
        </div>
      )}

      {/* Results grid */}
      {visible.length > 0 ? (
        <div
          style={{
            display:             'grid',
            gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))',
            gap:                 12,
          }}
        >
          {visible.map(svc => (
            <ServiceTile
              key={svc.id}
              service={svc}
              selected={selected?.id === svc.id}
              onClick={() => onSelect(svc)}
              selectedLabel={t('customer.bookingStepService.selectedLabel')}
            />
          ))}
        </div>
      ) : (
        <div style={{ padding: '24px 0' }}>
          <EmptyState
            icon={<AlertCircle size={20} strokeWidth={1.75} />}
            title={t('customer.bookingStepService.emptyCategoryTitle')}
            body={t('customer.bookingStepService.emptyCategorySub')}
            cta={{
              label: t('customer.bookingStepService.allChip'),
              onClick: () => setActiveCategory('__all__'),
              variant: 'secondary',
            }}
            tone="neutral"
          />
        </div>
      )}
    </div>
  )
}
