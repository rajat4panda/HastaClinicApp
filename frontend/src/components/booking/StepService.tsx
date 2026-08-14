// src/components/booking/StepService.tsx — redesigned light theme
import { useEffect, useMemo, useState } from 'react'
import customerApi from '@/customer/lib/customerApi'
import { IconCheck, IconClock } from '@/customer/components/icons'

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

export function StepService({ selected, onSelect }: Props) {
  const [services,       setServices]       = useState<ServiceItem[]>([])
  const [loading,        setLoading]        = useState(true)
  const [error,          setError]          = useState<string | null>(null)
  const [activeCategory, setActiveCategory] = useState('All')

  useEffect(() => {
    const load = async () => {
      try {
        let bid = localStorage.getItem('hasta_branch_id') || ''
        if (!bid) {
          const br = await customerApi.get<{ id: string }[]>('/branches')
          if (br.data.length > 0) {
            bid = br.data[0].id
            localStorage.setItem('hasta_branch_id', bid)
          }
        }
        if (!bid) { setError('No branch configured. Please contact support.'); return }
        const r = await customerApi.get('/services', { params: { branch_id: bid, size: 100 } })
        const items: ServiceItem[] = r.data.items ?? r.data ?? []
        setServices(items.filter(s => s.is_bookable_online !== false))
      } catch (e: any) {
        setError(e.response?.data?.detail ?? e.message ?? 'Failed to load services')
      } finally { setLoading(false) }
    }
    load()
  }, [])

  const categories = useMemo(
    () => ['All', ...Array.from(new Set(services.map(s => s.category_name ?? 'General'))).sort()],
    [services],
  )
  const visible = useMemo(
    () => activeCategory === 'All'
      ? services
      : services.filter(s => (s.category_name ?? 'General') === activeCategory),
    [services, activeCategory],
  )

  if (loading) return <LoadingGrid />
  if (error)   return <ErrMsg msg={error} />

  return (
    <div className="space-y-5">
      <div>
        <h2 className="font-display text-[24px] leading-tight" style={{ color: 'var(--c-ink)', fontWeight: 500 }}>
          What would you like to book?
        </h2>
        <p className="text-[13.5px] mt-1" style={{ color: 'var(--c-ink-muted)' }}>
          Choose a treatment to get started.
        </p>
      </div>

      {/* Category pills */}
      <div className="c-scroll-x flex lg:flex-wrap gap-2 -mx-5 px-5 lg:mx-0 lg:px-0">
        {categories.map(cat => (
          <button
            key={cat}
            onClick={() => setActiveCategory(cat)}
            className="shrink-0 px-4 py-1.5 rounded-full text-[12.5px] font-medium transition-colors border"
            style={{
              background: activeCategory === cat ? 'var(--c-teal)' : 'var(--c-bg-elev)',
              color: activeCategory === cat ? '#FAF8F5' : 'var(--c-ink-soft)',
              borderColor: activeCategory === cat ? 'var(--c-teal)' : 'var(--c-line)',
            }}
          >
            {cat}
          </button>
        ))}
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        {visible.map(svc => {
          const isSelected = selected?.id === svc.id
          return (
            <button
              key={svc.id}
              onClick={() => onSelect(svc)}
              className="text-left rounded-[14px] border p-4 transition-all hover:shadow-md relative"
              style={{
                background: 'var(--c-bg-elev)',
                borderColor: isSelected ? 'var(--c-teal)' : 'var(--c-line)',
                boxShadow: isSelected ? '0 0 0 3px rgba(10,93,84,0.12)' : 'var(--c-shadow-sm)',
              }}
            >
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <p
                    className="font-display text-[16px] leading-snug"
                    style={{ color: 'var(--c-ink)', fontWeight: 500 }}
                  >
                    {svc.name}
                  </p>
                  <p className="text-[11.5px] mt-0.5" style={{ color: 'var(--c-ink-muted)' }}>
                    {svc.category_name ?? 'General'}
                  </p>
                  {svc.short_description && (
                    <p
                      className="text-[12.5px] mt-2 line-clamp-2 leading-snug"
                      style={{ color: 'var(--c-ink-soft)' }}
                    >
                      {svc.short_description}
                    </p>
                  )}
                </div>
                <div className="shrink-0 text-right">
                  <p
                    className="font-display text-[18px] leading-none"
                    style={{ color: 'var(--c-teal-ink)', fontWeight: 500 }}
                  >
                    ₹{Number(svc.price).toLocaleString('en-IN')}
                  </p>
                  <p
                    className="text-[11.5px] mt-1 flex items-center justify-end gap-1"
                    style={{ color: 'var(--c-ink-muted)' }}
                  >
                    <IconClock size={11} />
                    {svc.duration_minutes} min
                  </p>
                </div>
              </div>
              {isSelected && (
                <span
                  className="absolute top-3 right-3 w-5 h-5 rounded-full flex items-center justify-center"
                  style={{ background: 'var(--c-teal)', color: '#FAF8F5' }}
                >
                  <IconCheck size={11} />
                </span>
              )}
            </button>
          )
        })}
      </div>

      {visible.length === 0 && !loading && (
        <p className="text-center py-8 text-[13px]" style={{ color: 'var(--c-ink-muted)' }}>
          No services available in this category.
        </p>
      )}
    </div>
  )
}

function LoadingGrid() {
  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
      {Array.from({ length: 6 }).map((_, i) => (
        <div
          key={i}
          className="h-28 rounded-[14px] animate-pulse border"
          style={{ background: 'var(--c-bg-elev)', borderColor: 'var(--c-line)' }}
        />
      ))}
    </div>
  )
}

function ErrMsg({ msg }: { msg: string }) {
  return (
    <div
      className="rounded-[12px] p-4 text-[13px]"
      style={{ background: 'var(--c-rose-ghost)', color: 'var(--c-rose)' }}
    >
      {msg}
    </div>
  )
}
