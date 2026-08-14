/**
 * HASTA — Services Catalogue · Editorial Wellness
 *
 * The admin surface for managing bookable services and their categories.
 * Mirrors RoomsPage's 2-tab CRUD architecture and shares its primitives.
 *
 *   ┌──────────────────────────────────────────────────────────┐
 *   │ Header + Add CTA                                         │
 *   ├──────────────────────────────────────────────────────────┤
 *   │ Segmented tab pill (Services · Categories)              │
 *   ├──────────────────────────────────────────────────────────┤
 *   │ KPI strip (counts · revenue band · deposit ratio)       │
 *   ├──────────────────────────────────────────────────────────┤
 *   │ Search + Category filter (services tab only)            │
 *   ├──────────────────────────────────────────────────────────┤
 *   │ Service cards (responsive grid) | Category list rows    │
 *   └──────────────────────────────────────────────────────────┘
 *
 * Hooks + endpoints preserved verbatim:
 *   GET    /customer/services?branch_id=X
 *   GET    /customer/categories?branch_id=X
 *   POST   /admin/services
 *   PATCH  /admin/services/:id
 *   DELETE /admin/services/:id
 *   POST   /admin/service-categories
 *   PATCH  /admin/service-categories/:id
 */
import { useState, useMemo } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import {
  Layers, Tag, Plus, Pencil, Check, X, Loader2, Search,
  Clock, Coins, Globe, ShieldCheck, Archive, ImageIcon,
  Trash2, AlertTriangle, Filter, Package,
} from 'lucide-react'
import axios from '@/lib/axios'
import { useAuthStore, selectActiveBranch } from '@/stores/authStore'
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter,
} from '@/components/ui/dialog'
import { toast } from '@/hooks/use-toast'
import ServiceKitDialog from '@/components/services/ServiceKitDialog'  // S20

// ── Types ────────────────────────────────────────────────────────────────────

type DepositType = 'NONE' | 'FIXED' | 'PERCENT'

interface ServiceCategory {
  id:          string
  name:        string
  description: string | null
  icon_url:    string | null
  sort_order:  number
  is_active:   boolean
}

interface Service {
  id:                     string
  branch_id:              string
  category_id:            string | null
  category_name:          string | null
  name:                   string
  description:            string | null
  short_description:      string | null
  price:                  number
  duration_minutes:       number
  gst_rate:               number
  eligibility_notes:      string | null
  contraindications:      string | null
  preparation_notes:      string | null
  aftercare_notes:        string | null
  image_url:              string | null
  sort_order:             number
  is_active:              boolean
  is_bookable_online:     boolean
  deposit_type:           DepositType
  deposit_value:          number
  deposit_forfeiture_pct: number | null
}

interface ServiceListResponse {
  items: Service[]
  total: number
  page:  number
  size:  number
  pages: number
}

interface ServiceFormState {
  category_id:            string
  name:                   string
  short_description:      string
  description:            string
  price:                  string
  duration_minutes:       string
  gst_rate:               string
  eligibility_notes:      string
  contraindications:      string
  preparation_notes:      string
  aftercare_notes:        string
  image_url:              string
  sort_order:             string
  is_bookable_online:     boolean
  deposit_type:           DepositType
  deposit_value:          string
  deposit_forfeiture_pct: string
}

interface CategoryFormState {
  name:        string
  description: string
  icon_url:    string
  sort_order:  string
}

const EMPTY_SERVICE: ServiceFormState = {
  category_id: '', name: '', short_description: '', description: '',
  price: '', duration_minutes: '60', gst_rate: '18',
  eligibility_notes: '', contraindications: '', preparation_notes: '', aftercare_notes: '',
  image_url: '', sort_order: '0', is_bookable_online: true,
  deposit_type: 'NONE', deposit_value: '0', deposit_forfeiture_pct: '',
}

const EMPTY_CATEGORY: CategoryFormState = {
  name: '', description: '', icon_url: '', sort_order: '0',
}

type TabKey = 'services' | 'categories'

// ── Helpers ──────────────────────────────────────────────────────────────────

function fmtRupees(n?: number | string | null): string {
  const v = Number(n ?? 0)
  return `₹${v.toLocaleString('en-IN', { minimumFractionDigits: 0, maximumFractionDigits: 0 })}`
}

function fmtDuration(mins?: number | null): string {
  const m = Number(mins ?? 0)
  if (m < 60) return `${m} min`
  const h = Math.floor(m / 60)
  const r = m % 60
  return r === 0 ? `${h} h` : `${h} h ${r} m`
}

// ── Query hooks (single source of truth — branch-aware) ─────────────────────

function useServices(branchId: string | null) {
  return useQuery<ServiceListResponse>({
    queryKey: ['admin-services', branchId],
    enabled: !!branchId,
    queryFn: async () => {
      const { data } = await axios.get('/customer/services', {
        params: { branch_id: branchId, size: 100 },
      })
      return data
    },
  })
}

function useCategories(branchId: string | null) {
  return useQuery<ServiceCategory[]>({
    queryKey: ['admin-service-categories', branchId],
    enabled: !!branchId,
    queryFn: async () => {
      const { data } = await axios.get('/customer/categories', {
        params: { branch_id: branchId },
      })
      return data
    },
  })
}

// ═══════════════════════════════════════════════════════════════════════════
//  Page
// ═══════════════════════════════════════════════════════════════════════════

export default function ServicesPage() {
  const branchId = useAuthStore(selectActiveBranch)
  const [tab,             setTab]             = useState<TabKey>('services')
  const [search,          setSearch]          = useState('')
  const [categoryFilter,  setCategoryFilter]  = useState<string>('all')
  const [serviceDialog,   setServiceDialog]   = useState<{ mode: 'create' | 'edit'; service?: Service } | null>(null)
  const [categoryDialog,  setCategoryDialog]  = useState<{ mode: 'create' | 'edit'; category?: ServiceCategory } | null>(null)
  const [confirmDelete,   setConfirmDelete]   = useState<Service | null>(null)
  const [kitService,      setKitService]      = useState<Service | null>(null)  // S20

  const services   = useServices(branchId)
  const categories = useCategories(branchId)

  // Filtered list
  const filteredServices = useMemo(() => {
    const items = services.data?.items ?? []
    return items.filter(s => {
      // S15.8 — special "uncategorized" sentinel
      if (categoryFilter === '__uncategorized__') {
        if (s.category_id !== null) return false
      } else if (categoryFilter !== 'all' && s.category_id !== categoryFilter) return false
      if (!search) return true
      const q = search.toLowerCase()
      return (
        s.name.toLowerCase().includes(q) ||
        (s.short_description ?? '').toLowerCase().includes(q) ||
        (s.description ?? '').toLowerCase().includes(q)
      )
    })
  }, [services.data, search, categoryFilter])

  // KPI computations
  const stats = useMemo(() => {
    const items = services.data?.items ?? []
    if (items.length === 0) return { total: 0, online: 0, deposit: 0, lowest: 0, highest: 0 }
    const online = items.filter(s => s.is_bookable_online).length
    const deposit = items.filter(s => s.deposit_type !== 'NONE').length
    const prices = items.map(s => Number(s.price)).filter(p => p > 0)
    const lowest = prices.length ? Math.min(...prices) : 0
    const highest = prices.length ? Math.max(...prices) : 0
    return { total: items.length, online, deposit, lowest, highest }
  }, [services.data])

  return (
    <div className="page-fade min-h-full" style={{ background: 'var(--linen-50)' }}>
      <div className="max-w-[1400px] mx-auto px-6 lg:px-8 py-6 lg:py-8 space-y-6">
        {/* ── Header ──────────────────────────────────────────────────────── */}
        <header className="flex items-start justify-between gap-4 flex-wrap">
          <div className="min-w-0">
            <h1
              style={{
                fontFamily: 'var(--font-display)',
                fontSize: '32px',
                fontWeight: 400,
                color: 'var(--ink-900)',
                letterSpacing: '-0.02em',
                lineHeight: 1.1,
              }}
            >
              Services catalogue
            </h1>
            <p
              className="mt-1.5"
              style={{ fontSize: '13.5px', color: 'var(--ink-500)', letterSpacing: '-0.005em' }}
            >
              Manage bookable services, pricing, deposit policy, and category structure.
            </p>
          </div>

          <button
            onClick={() => {
              if (tab === 'services') setServiceDialog({ mode: 'create' })
              else                    setCategoryDialog({ mode: 'create' })
            }}
            className="inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-[13px] font-medium transition-all duration-considered ease-considered active:scale-[.98]"
            style={{
              background: 'var(--mon-800)',
              color: 'var(--linen-50)',
              boxShadow: '0 1px 2px rgba(11,24,17,0.3)',
              letterSpacing: '-0.005em',
            }}
          >
            <Plus size={13} />
            New {tab === 'services' ? 'service' : 'category'}
          </button>
        </header>

        {/* ── Segmented tabs ─────────────────────────────────────────────── */}
        <SegmentedTab
          tabs={[
            { key: 'services',   label: 'Services',   icon: <Layers size={12} />, count: services.data?.items.length ?? 0 },
            { key: 'categories', label: 'Categories', icon: <Tag size={12} />,    count: categories.data?.length ?? 0 },
          ]}
          value={tab}
          onChange={setTab}
        />

        {/* ── Tab content ────────────────────────────────────────────────── */}
        {tab === 'services' ? (
          <ServicesTab
            services={filteredServices}
            allCategories={categories.data ?? []}
            stats={stats}
            loading={services.isLoading}
            search={search}
            setSearch={setSearch}
            categoryFilter={categoryFilter}
            setCategoryFilter={setCategoryFilter}
            onEdit={(s) => setServiceDialog({ mode: 'edit', service: s })}
            onDelete={(s) => setConfirmDelete(s)}
            onManageKit={(s) => setKitService(s)}
          />
        ) : (
          <CategoriesTab
            categories={categories.data ?? []}
            services={services.data?.items ?? []}
            loading={categories.isLoading}
            onEdit={(c) => setCategoryDialog({ mode: 'edit', category: c })}
          />
        )}

      </div>

      {/* ── Service drawer ─────────────────────────────────────────────── */}
      {serviceDialog && (
        <ServiceDialog
          mode={serviceDialog.mode}
          service={serviceDialog.service}
          categories={categories.data ?? []}
          onClose={() => setServiceDialog(null)}
        />
      )}

      {/* ── Treatment kit dialog (S20) ─────────────────────────────────── */}
      {kitService && (
        <ServiceKitDialog
          service={{ id: kitService.id, name: kitService.name }}
          onClose={() => setKitService(null)}
        />
      )}

      {/* ── Category drawer ────────────────────────────────────────────── */}
      {categoryDialog && (
        <CategoryDialog
          mode={categoryDialog.mode}
          category={categoryDialog.category}
          onClose={() => setCategoryDialog(null)}
        />
      )}

      {/* ── Delete confirm ─────────────────────────────────────────────── */}
      {confirmDelete && (
        <DeleteConfirmDialog
          service={confirmDelete}
          onClose={() => setConfirmDelete(null)}
        />
      )}
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Segmented tab pill
// ═══════════════════════════════════════════════════════════════════════════

function SegmentedTab<K extends string>({
  tabs, value, onChange,
}: {
  tabs: Array<{ key: K; label: string; icon: React.ReactNode; count?: number }>
  value: K
  onChange: (key: K) => void
}) {
  return (
    <div
      className="inline-flex items-center gap-1 rounded-full p-1"
      style={{
        background: 'var(--ink-900)',
        boxShadow: 'inset 0 1px 2px rgba(0,0,0,0.4)',
      }}
    >
      {tabs.map(t => {
        const active = value === t.key
        return (
          <button
            key={t.key}
            onClick={() => onChange(t.key)}
            className="inline-flex items-center gap-1.5 rounded-full px-4 py-1.5 text-[12.5px] transition-colors duration-decisive"
            style={{
              background: active ? 'var(--linen-50)' : 'transparent',
              color:      active ? 'var(--ink-900)' : 'rgba(247,241,232,0.65)',
              fontWeight: active ? 500 : 450,
              letterSpacing: '-0.005em',
            }}
          >
            {t.icon}
            {t.label}
            {typeof t.count === 'number' && (
              <span
                className="inline-flex items-center justify-center rounded-full"
                style={{
                  background: active ? 'var(--ink-900)' : 'rgba(247,241,232,0.12)',
                  color:      active ? 'var(--linen-50)' : 'rgba(247,241,232,0.65)',
                  fontSize: '10px',
                  fontWeight: 600,
                  fontFamily: 'var(--font-mono)',
                  letterSpacing: '0.02em',
                  padding: '0 6px',
                  minWidth: 18,
                  height: 16,
                  marginLeft: 2,
                }}
              >
                {t.count}
              </span>
            )}
          </button>
        )
      })}
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Services tab
// ═══════════════════════════════════════════════════════════════════════════

function ServicesTab({
  services, allCategories, stats, loading,
  search, setSearch, categoryFilter, setCategoryFilter,
  onEdit, onDelete, onManageKit,
}: {
  services: Service[]
  allCategories: ServiceCategory[]
  stats: { total: number; online: number; deposit: number; lowest: number; highest: number }
  loading: boolean
  search: string
  setSearch: (v: string) => void
  categoryFilter: string
  setCategoryFilter: (v: string) => void
  onEdit: (s: Service) => void
  onDelete: (s: Service) => void
  onManageKit: (s: Service) => void
}) {
  return (
    <div className="space-y-5">
      {/* KPI strip */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <Kpi label="Services" value={String(stats.total)} icon={<Layers size={12} />} tone="mon" />
        <Kpi label="Online bookable" value={`${stats.online}`} sub={stats.total > 0 ? `${Math.round((stats.online / stats.total) * 100)}%` : ''} icon={<Globe size={12} />} tone="gold" />
        <Kpi label="With deposit" value={`${stats.deposit}`} sub={stats.total > 0 ? `${Math.round((stats.deposit / stats.total) * 100)}%` : ''} icon={<ShieldCheck size={12} />} tone="kumkum" />
        <Kpi
          label="Price band"
          value={stats.total > 0 ? `${fmtRupees(stats.lowest)} – ${fmtRupees(stats.highest)}` : '—'}
          icon={<Coins size={12} />}
          tone="linen"
          mono
        />
      </div>

      {/* Filters */}
      <div className="flex items-center gap-2 flex-wrap">
        <div className="relative flex-1 min-w-[240px] max-w-[420px]">
          <Search
            size={13}
            className="absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
            style={{ color: 'var(--ink-400)' }}
          />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search services by name or description…"
            className="w-full rounded-full pl-9 pr-3 py-2 text-[13px] transition-shadow duration-considered"
            style={{
              background: 'white',
              border: '1px solid var(--linen-300)',
              color: 'var(--ink-900)',
              letterSpacing: '-0.005em',
            }}
            onFocus={focusRing}
            onBlur={blurRing}
          />
        </div>

        <div
          className="inline-flex items-center gap-2 rounded-full px-3 py-1.5"
          style={{
            background: 'white',
            border: '1px solid var(--linen-300)',
          }}
        >
          <Filter size={11} style={{ color: 'var(--ink-500)' }} />
          <select
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            className="bg-transparent outline-none text-[12.5px] cursor-pointer pr-1"
            style={{
              color: 'var(--ink-700)',
              letterSpacing: '-0.005em',
            }}
          >
            <option value="all">All categories</option>
            <option value="__uncategorized__">Uncategorized</option>
            {allCategories.map(c => (
              <option key={c.id} value={c.id}>{c.name}</option>
            ))}
          </select>
        </div>

        {(search || categoryFilter !== 'all') && (
          <button
            onClick={() => { setSearch(''); setCategoryFilter('all') }}
            className="inline-flex items-center gap-1 rounded-full px-3 py-1.5 text-[11.5px] transition-colors duration-decisive"
            style={{
              background: 'transparent',
              color: 'var(--ink-500)',
              letterSpacing: '-0.005em',
            }}
            onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-100)' }}
            onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent' }}
          >
            <X size={11} />
            Clear
          </button>
        )}

        <span
          className="ml-auto"
          style={{
            fontSize: '12px',
            color: 'var(--ink-500)',
            fontFamily: 'var(--font-mono)',
            letterSpacing: '0.02em',
          }}
        >
          {services.length} of {stats.total}
        </span>
      </div>

      {/* Service grid */}
      {loading ? (
        <div className="flex items-center justify-center gap-2 py-16" style={{ color: 'var(--ink-400)', fontSize: '13px' }}>
          <Loader2 size={14} className="animate-spin" />
          Loading services…
        </div>
      ) : services.length === 0 ? (
        <EmptyState search={search} categoryFilter={categoryFilter} totalServices={stats.total} />
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {services.map(s => (
            <ServiceCard key={s.id} service={s} onEdit={() => onEdit(s)} onDelete={() => onDelete(s)} onManageKit={() => onManageKit(s)} />
          ))}
        </div>
      )}
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Service card
// ═══════════════════════════════════════════════════════════════════════════

function ServiceCard({
  service, onEdit, onDelete, onManageKit,
}: {
  service: Service
  onEdit: () => void
  onDelete: () => void
  onManageKit: () => void
}) {
  const hasDeposit = service.deposit_type !== 'NONE'
  const inactive   = !service.is_active

  return (
    <article
      className="rounded-2xl overflow-hidden flex flex-col"
      style={{
        background: 'white',
        border: '1px solid var(--linen-300)',
        boxShadow: 'var(--shadow-sm)',
        opacity: inactive ? 0.62 : 1,
      }}
    >
      {/* Image / placeholder */}
      <div
        className="relative aspect-[16/9] flex items-center justify-center"
        style={{
          background: service.image_url ? 'var(--linen-100)' : 'linear-gradient(135deg, var(--mon-50), #F1EDE4)',
        }}
      >
        {service.image_url ? (
          <img
            src={service.image_url}
            alt={service.name}
            className="absolute inset-0 w-full h-full object-cover"
            onError={(e) => { (e.currentTarget as HTMLImageElement).style.display = 'none' }}
          />
        ) : (
          <ImageIcon size={28} style={{ color: 'var(--mon-500)' }} />
        )}

        {/* Top-right pills */}
        <div className="absolute top-2.5 right-2.5 flex items-center gap-1.5">
          {service.is_bookable_online && (
            <Pill icon={<Globe size={9} />} text="Online" bg="rgba(255,255,255,0.92)" fg="var(--gold-700)" />
          )}
          {hasDeposit ? (
            <Pill icon={<ShieldCheck size={9} />} text="Deposit" bg="rgba(255,255,255,0.92)" fg="var(--kumkum-700)" />
          ) : (
            <Pill icon={<AlertTriangle size={9} />} text="Pay at visit" bg="rgba(255,255,255,0.92)" fg="var(--gold-700)" />
          )}
        </div>

        {/* Bottom-left category */}
        {service.category_name && (
          <div className="absolute bottom-2.5 left-2.5">
            <Pill icon={<Tag size={9} />} text={service.category_name} bg="var(--ink-900)" fg="var(--linen-50)" />
          </div>
        )}

        {/* Inactive overlay strip */}
        {inactive && (
          <div
            className="absolute top-2.5 left-2.5 inline-flex items-center gap-1.5 rounded-full px-2 py-0.5"
            style={{
              background: 'var(--ink-900)',
              color: 'var(--linen-50)',
              fontSize: '9.5px',
              fontWeight: 500,
              letterSpacing: '0.1em',
              textTransform: 'uppercase',
            }}
          >
            <Archive size={9} />
            Archived
          </div>
        )}
      </div>

      {/* Body */}
      <div className="p-4 flex-1 flex flex-col">
        <h3
          className="line-clamp-1"
          style={{
            fontFamily: 'var(--font-display)',
            fontSize: '17px',
            fontWeight: 400,
            color: 'var(--ink-900)',
            letterSpacing: '-0.015em',
            lineHeight: 1.2,
          }}
        >
          {service.name}
        </h3>

        {service.short_description && (
          <p
            className="mt-1 line-clamp-2"
            style={{
              fontSize: '12.5px',
              color: 'var(--ink-500)',
              letterSpacing: '-0.005em',
              lineHeight: 1.45,
            }}
          >
            {service.short_description}
          </p>
        )}

        {/* Price + duration row */}
        <div
          className="mt-3 pt-3 flex items-center gap-3 flex-wrap"
          style={{ borderTop: '1px solid var(--linen-200)' }}
        >
          <span
            style={{
              fontFamily: 'var(--font-mono)',
              fontSize: '17px',
              fontWeight: 600,
              color: 'var(--ink-900)',
              letterSpacing: '0.02em',
            }}
          >
            {fmtRupees(service.price)}
          </span>
          <span
            className="inline-flex items-center gap-1"
            style={{
              fontSize: '11.5px',
              color: 'var(--ink-500)',
              fontFamily: 'var(--font-mono)',
              letterSpacing: '0.02em',
            }}
          >
            <Clock size={10} />
            {fmtDuration(service.duration_minutes)}
          </span>
          <span
            style={{
              fontSize: '10.5px',
              color: 'var(--ink-400)',
              fontFamily: 'var(--font-mono)',
              letterSpacing: '0.04em',
            }}
          >
            GST {service.gst_rate}%
          </span>
        </div>

        {/* Deposit policy line — always shown so the payment behavior is obvious */}
        {hasDeposit ? (
          <div
            className="mt-2 inline-flex items-center gap-1.5 rounded-md px-2 py-1 self-start"
            style={{
              background: 'var(--kumkum-50)',
              border: '1px solid var(--kumkum-100)',
            }}
          >
            <ShieldCheck size={10} style={{ color: 'var(--kumkum-700)' }} />
            <span
              style={{
                fontSize: '10.5px',
                color: 'var(--kumkum-700)',
                fontFamily: 'var(--font-mono)',
                letterSpacing: '0.02em',
              }}
            >
              {service.deposit_type === 'PERCENT'
                ? `${service.deposit_value}% deposit`
                : `${fmtRupees(service.deposit_value)} deposit`}
              {service.deposit_forfeiture_pct ? ` · ${service.deposit_forfeiture_pct}% forfeit` : ''}
            </span>
          </div>
        ) : (
          <div
            className="mt-2 inline-flex items-center gap-1.5 rounded-md px-2 py-1 self-start"
            style={{
              background: 'var(--gold-50)',
              border: '1px solid var(--gold-200)',
            }}
            title="Bookings for this service skip the payment step and go straight to confirmation. Set a deposit type if you want to collect at booking."
          >
            <AlertTriangle size={10} style={{ color: 'var(--gold-700)' }} />
            <span
              style={{
                fontSize: '10.5px',
                color: 'var(--gold-700)',
                fontFamily: 'var(--font-mono)',
                letterSpacing: '0.02em',
              }}
            >
              No deposit · skips payment step
            </span>
          </div>
        )}

        {/* Actions */}
        <div
          className="mt-3 pt-3 flex items-center justify-end gap-1.5"
          style={{ borderTop: '1px solid var(--linen-200)' }}
        >
          <GhostButton onClick={onDelete} tone="kumkum">
            <Trash2 size={11} />
            Archive
          </GhostButton>
          <GhostButton onClick={onManageKit}>
            <Package size={11} />
            Kit
          </GhostButton>
          <GhostButton onClick={onEdit}>
            <Pencil size={11} />
            Edit
          </GhostButton>
        </div>
      </div>
    </article>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Categories tab
// ═══════════════════════════════════════════════════════════════════════════

function CategoriesTab({
  categories, services, loading, onEdit,
}: {
  categories: ServiceCategory[]
  services: Service[]
  loading: boolean
  onEdit: (c: ServiceCategory) => void
}) {
  if (loading) {
    return (
      <div className="flex items-center justify-center gap-2 py-16" style={{ color: 'var(--ink-400)', fontSize: '13px' }}>
        <Loader2 size={14} className="animate-spin" />
        Loading categories…
      </div>
    )
  }

  if (categories.length === 0) {
    return (
      <div
        className="rounded-2xl p-10 text-center"
        style={{
          background: 'white',
          border: '1px dashed var(--linen-300)',
        }}
      >
        <div
          className="mx-auto w-12 h-12 rounded-full flex items-center justify-center mb-3"
          style={{ background: 'var(--mon-50)', color: 'var(--mon-700)' }}
        >
          <Tag size={18} />
        </div>
        <p style={{ fontFamily: 'var(--font-display)', fontSize: '17px', color: 'var(--ink-800)', letterSpacing: '-0.015em' }}>
          No categories yet
        </p>
        <p className="mt-1.5" style={{ fontSize: '12.5px', color: 'var(--ink-500)', maxWidth: 360, marginInline: 'auto', lineHeight: 1.5 }}>
          Categories help customers browse the catalogue. Add your first category — for example "Skin" or "Hair" — to start grouping services.
        </p>
      </div>
    )
  }

  // Compute service counts per category for sub-meta
  const countByCategory = services.reduce<Record<string, number>>((acc, s) => {
    if (s.category_id) acc[s.category_id] = (acc[s.category_id] ?? 0) + 1
    return acc
  }, {})

  return (
    <div
      className="rounded-2xl overflow-hidden"
      style={{
        background: 'white',
        border: '1px solid var(--linen-300)',
        boxShadow: 'var(--shadow-sm)',
      }}
    >
      {/* Table header */}
      <div
        className="hidden md:grid gap-3 px-5 py-2.5"
        style={{
          gridTemplateColumns: '60px minmax(180px, 1fr) minmax(220px, 2fr) 110px 90px 100px',
          background: 'var(--linen-50)',
          borderBottom: '1px solid var(--linen-200)',
        }}
      >
        {['Order', 'Name', 'Description', 'Services', 'Status', ''].map((h, i) => (
          <div key={i}
            style={{
              fontSize: '9.5px',
              fontWeight: 600,
              letterSpacing: '0.14em',
              textTransform: 'uppercase',
              color: 'var(--ink-400)',
              fontFamily: 'var(--font-mono)',
            }}
          >
            {h}
          </div>
        ))}
      </div>

      {categories
        .slice()
        .sort((a, b) => a.sort_order - b.sort_order || a.name.localeCompare(b.name))
        .map(c => {
          const count = countByCategory[c.id] ?? 0
          return (
            <div
              key={c.id}
              className="md:grid block gap-3 px-5 py-3.5 items-center transition-colors duration-decisive"
              style={{
                gridTemplateColumns: '60px minmax(180px, 1fr) minmax(220px, 2fr) 110px 90px 100px',
                borderBottom: '1px solid var(--linen-200)',
                background: 'white',
                opacity: c.is_active ? 1 : 0.55,
              }}
              onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-50)' }}
              onMouseLeave={(e) => { e.currentTarget.style.background = 'white' }}
            >
              <span
                style={{
                  fontFamily: 'var(--font-mono)',
                  fontSize: '12px',
                  color: 'var(--ink-500)',
                  letterSpacing: '0.04em',
                }}
              >
                #{c.sort_order}
              </span>
              <span
                style={{
                  fontSize: '13.5px',
                  fontWeight: 500,
                  color: 'var(--ink-900)',
                  letterSpacing: '-0.005em',
                }}
              >
                {c.name}
              </span>
              <span
                className="line-clamp-2"
                style={{
                  fontSize: '12.5px',
                  color: c.description ? 'var(--ink-600)' : 'var(--ink-400)',
                  fontStyle: c.description ? 'normal' : 'italic',
                  letterSpacing: '-0.005em',
                  lineHeight: 1.45,
                }}
              >
                {c.description || 'No description'}
              </span>
              <span
                className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 self-start"
                style={{
                  background: count > 0 ? 'var(--mon-100)' : 'var(--linen-200)',
                  color:      count > 0 ? 'var(--mon-800)' : 'var(--ink-500)',
                  fontSize: '10.5px',
                  fontWeight: 500,
                  fontFamily: 'var(--font-mono)',
                  letterSpacing: '0.02em',
                  width: 'fit-content',
                }}
              >
                {count} {count === 1 ? 'service' : 'services'}
              </span>
              <Pill
                icon={c.is_active ? <Check size={9} /> : <X size={9} />}
                text={c.is_active ? 'Active' : 'Archived'}
                bg={c.is_active ? 'var(--mon-100)' : 'var(--linen-200)'}
                fg={c.is_active ? 'var(--mon-800)' : 'var(--ink-500)'}
              />
              <div className="flex justify-end">
                <GhostButton onClick={() => onEdit(c)}>
                  <Pencil size={11} />
                  Edit
                </GhostButton>
              </div>
            </div>
          )
        })}
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Service dialog (create / edit)
// ═══════════════════════════════════════════════════════════════════════════

function ServiceDialog({
  mode, service, categories, onClose,
}: {
  mode: 'create' | 'edit'
  service?: Service
  categories: ServiceCategory[]
  onClose: () => void
}) {
  const queryClient = useQueryClient()

  const [form, setForm] = useState<ServiceFormState>(() => {
    if (mode === 'edit' && service) {
      return {
        category_id:            service.category_id ?? '',
        name:                   service.name,
        short_description:      service.short_description ?? '',
        description:            service.description ?? '',
        price:                  String(service.price),
        duration_minutes:       String(service.duration_minutes),
        gst_rate:               String(service.gst_rate),
        eligibility_notes:      service.eligibility_notes ?? '',
        contraindications:      service.contraindications ?? '',
        preparation_notes:      service.preparation_notes ?? '',
        aftercare_notes:        service.aftercare_notes ?? '',
        image_url:              service.image_url ?? '',
        sort_order:             String(service.sort_order),
        is_bookable_online:     service.is_bookable_online,
        deposit_type:           service.deposit_type,
        deposit_value:          String(service.deposit_value),
        deposit_forfeiture_pct: service.deposit_forfeiture_pct ? String(service.deposit_forfeiture_pct) : '',
      }
    }
    return EMPTY_SERVICE
  })

  const set = <K extends keyof ServiceFormState>(k: K, v: ServiceFormState[K]) =>
    setForm(prev => ({ ...prev, [k]: v }))

  const save = useMutation({
    mutationFn: async () => {
      const payload: any = {
        name:                   form.name,
        category_id:            form.category_id || null,
        short_description:      form.short_description || null,
        description:            form.description || null,
        price:                  Number(form.price),
        duration_minutes:       Number(form.duration_minutes),
        gst_rate:               Number(form.gst_rate),
        eligibility_notes:      form.eligibility_notes || null,
        contraindications:      form.contraindications || null,
        preparation_notes:      form.preparation_notes || null,
        aftercare_notes:        form.aftercare_notes || null,
        image_url:              form.image_url || null,
        sort_order:             Number(form.sort_order || 0),
        is_bookable_online:     form.is_bookable_online,
        deposit_type:           form.deposit_type,
        deposit_value:          Number(form.deposit_value || 0),
        deposit_forfeiture_pct: form.deposit_forfeiture_pct ? Number(form.deposit_forfeiture_pct) : null,
      }

      if (mode === 'edit' && service) {
        return axios.patch(`/admin/services/${service.id}`, payload).then(r => r.data)
      }
      return axios.post('/admin/services', payload).then(r => r.data)
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-services'] })
      toast({ title: mode === 'edit' ? 'Service updated' : 'Service created' })
      onClose()
    },
    onError: (err: any) => {
      toast({
        title: mode === 'edit' ? 'Update failed' : 'Create failed',
        description: err?.response?.data?.detail ?? err?.message ?? 'Please try again.',
        variant: 'destructive',
      })
    },
  })

  // Validation: require name + price + duration
  const canSave = !!form.name.trim() && Number(form.price) > 0 && Number(form.duration_minutes) > 0

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent
        className="max-w-3xl p-0 max-h-[calc(100vh-6rem)] overflow-hidden flex flex-col"
        style={{ background: 'var(--linen-50)' }}
      >
        <DialogHeader
          className="px-6 pt-6 pb-4"
          style={{
            background: 'white',
            borderBottom: '1px solid var(--linen-300)',
          }}
        >
          {/* S35-FIX: DialogTitle already renders an <h2>. This previously
              used asChild (which this local dialog.tsx does not implement, so
              it was a type error) and briefly became a nested <h2> in <h2>.
              The inner element's styling is merged up instead. */}
          <DialogTitle
            className="m-0"
            style={{
                fontFamily: 'var(--font-display)',
                fontSize: '22px',
                fontWeight: 400,
                color: 'var(--ink-900)',
                letterSpacing: '-0.015em',
                lineHeight: 1.2,
            }}
          >
            {mode === 'edit' ? 'Edit service' : 'New service'}
          </DialogTitle>
          <p
            className="mt-1"
            style={{
              fontSize: '12.5px',
              color: 'var(--ink-500)',
              letterSpacing: '-0.005em',
            }}
          >
            Configure pricing, duration, deposit policy, and clinical notes that appear in the booking flow.
          </p>
        </DialogHeader>

        <div className="flex-1 overflow-y-auto px-6 py-5 space-y-6">
          {/* Section: Identity */}
          <FormSection label="Identity">
            <div className="grid grid-cols-1 md:grid-cols-[2fr_1fr] gap-3">
              <Field label="Service name" required>
                <input
                  value={form.name}
                  onChange={(e) => set('name', e.target.value)}
                  placeholder="e.g. Hydrafacial Glow"
                  className="text-input"
                  style={inputStyle}
                  onFocus={focusRing}
                  onBlur={blurRing}
                />
              </Field>
              <Field label="Category">
                <select
                  value={form.category_id}
                  onChange={(e) => set('category_id', e.target.value)}
                  className="text-input cursor-pointer"
                  style={inputStyle}
                  onFocus={focusRing}
                  onBlur={blurRing}
                >
                  <option value="">— Uncategorised —</option>
                  {categories.filter(c => c.is_active).map(c => (
                    <option key={c.id} value={c.id}>{c.name}</option>
                  ))}
                </select>
              </Field>
            </div>

            <Field label="Short description" hint="Shown on customer cards (≤300 chars)">
              <input
                value={form.short_description}
                onChange={(e) => set('short_description', e.target.value)}
                maxLength={300}
                placeholder="One-line summary that appears under the service title."
                className="text-input"
                style={inputStyle}
                onFocus={focusRing}
                onBlur={blurRing}
              />
            </Field>

            <Field label="Long description" hint="Full marketing copy (optional)">
              <textarea
                value={form.description}
                onChange={(e) => set('description', e.target.value)}
                rows={3}
                placeholder="Describe what's included, who it's for, and what makes it distinctive."
                className="text-input resize-none"
                style={inputStyle}
                onFocus={focusRing}
                onBlur={blurRing}
              />
            </Field>
          </FormSection>

          {/* Section: Pricing & duration */}
          <FormSection label="Pricing & duration">
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
              <Field label="Price (₹)" required>
                <input
                  type="number"
                  inputMode="decimal"
                  step="0.01"
                  min="0"
                  value={form.price}
                  onChange={(e) => set('price', e.target.value)}
                  placeholder="0.00"
                  className="text-input"
                  style={{ ...inputStyle, fontFamily: 'var(--font-mono)', letterSpacing: '0.02em' }}
                  onFocus={focusRing}
                  onBlur={blurRing}
                />
              </Field>
              <Field label="Duration (min)" required>
                <input
                  type="number"
                  inputMode="numeric"
                  min="1"
                  value={form.duration_minutes}
                  onChange={(e) => set('duration_minutes', e.target.value)}
                  className="text-input"
                  style={{ ...inputStyle, fontFamily: 'var(--font-mono)', letterSpacing: '0.02em' }}
                  onFocus={focusRing}
                  onBlur={blurRing}
                />
              </Field>
              <Field label="GST rate (%)">
                <input
                  type="number"
                  inputMode="decimal"
                  step="0.01"
                  min="0"
                  value={form.gst_rate}
                  onChange={(e) => set('gst_rate', e.target.value)}
                  className="text-input"
                  style={{ ...inputStyle, fontFamily: 'var(--font-mono)', letterSpacing: '0.02em' }}
                  onFocus={focusRing}
                  onBlur={blurRing}
                />
              </Field>
              <Field label="Sort order">
                <input
                  type="number"
                  inputMode="numeric"
                  value={form.sort_order}
                  onChange={(e) => set('sort_order', e.target.value)}
                  className="text-input"
                  style={{ ...inputStyle, fontFamily: 'var(--font-mono)', letterSpacing: '0.02em' }}
                  onFocus={focusRing}
                  onBlur={blurRing}
                />
              </Field>
            </div>
          </FormSection>

          {/* Section: Deposit policy */}
          <FormSection label="Deposit policy" caption="Optional booking deposit collected at appointment confirmation.">
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <Field label="Deposit type">
                <select
                  value={form.deposit_type}
                  onChange={(e) => {
                    const t = e.target.value as DepositType
                    set('deposit_type', t)
                    if (t === 'NONE') {
                      set('deposit_value', '0')
                      set('deposit_forfeiture_pct', '')
                    }
                  }}
                  className="text-input cursor-pointer"
                  style={inputStyle}
                  onFocus={focusRing}
                  onBlur={blurRing}
                >
                  <option value="NONE">None</option>
                  <option value="FIXED">Fixed amount (₹)</option>
                  <option value="PERCENT">Percent of price (%)</option>
                </select>
              </Field>
              <Field
                label={form.deposit_type === 'PERCENT' ? 'Deposit (%)' : 'Deposit (₹)'}
                hint={form.deposit_type === 'NONE' ? 'Disabled' : undefined}
              >
                <input
                  type="number"
                  inputMode="decimal"
                  step="0.01"
                  min="0"
                  max={form.deposit_type === 'PERCENT' ? 100 : undefined}
                  disabled={form.deposit_type === 'NONE'}
                  value={form.deposit_value}
                  onChange={(e) => set('deposit_value', e.target.value)}
                  className="text-input disabled:opacity-50 disabled:cursor-not-allowed"
                  style={{ ...inputStyle, fontFamily: 'var(--font-mono)', letterSpacing: '0.02em' }}
                  onFocus={focusRing}
                  onBlur={blurRing}
                />
              </Field>
              <Field label="Forfeit on no-show (%)" hint="Optional">
                <input
                  type="number"
                  inputMode="decimal"
                  step="1"
                  min="0"
                  max="100"
                  disabled={form.deposit_type === 'NONE'}
                  value={form.deposit_forfeiture_pct}
                  onChange={(e) => set('deposit_forfeiture_pct', e.target.value)}
                  placeholder="e.g. 100"
                  className="text-input disabled:opacity-50 disabled:cursor-not-allowed"
                  style={{ ...inputStyle, fontFamily: 'var(--font-mono)', letterSpacing: '0.02em' }}
                  onFocus={focusRing}
                  onBlur={blurRing}
                />
              </Field>
            </div>
          </FormSection>

          {/* Section: Clinical notes */}
          <FormSection label="Clinical notes" caption="Surface contraindications, prep, and aftercare to customers and staff.">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <Field label="Eligibility notes">
                <textarea
                  value={form.eligibility_notes}
                  onChange={(e) => set('eligibility_notes', e.target.value)}
                  rows={2}
                  placeholder="Who is this service for?"
                  className="text-input resize-none"
                  style={inputStyle}
                  onFocus={focusRing}
                  onBlur={blurRing}
                />
              </Field>
              <Field label="Contraindications">
                <textarea
                  value={form.contraindications}
                  onChange={(e) => set('contraindications', e.target.value)}
                  rows={2}
                  placeholder="Conditions where this service should not be performed."
                  className="text-input resize-none"
                  style={inputStyle}
                  onFocus={focusRing}
                  onBlur={blurRing}
                />
              </Field>
              <Field label="Preparation notes">
                <textarea
                  value={form.preparation_notes}
                  onChange={(e) => set('preparation_notes', e.target.value)}
                  rows={2}
                  placeholder="Pre-treatment instructions sent to the customer."
                  className="text-input resize-none"
                  style={inputStyle}
                  onFocus={focusRing}
                  onBlur={blurRing}
                />
              </Field>
              <Field label="Aftercare notes">
                <textarea
                  value={form.aftercare_notes}
                  onChange={(e) => set('aftercare_notes', e.target.value)}
                  rows={2}
                  placeholder="Post-treatment care instructions."
                  className="text-input resize-none"
                  style={inputStyle}
                  onFocus={focusRing}
                  onBlur={blurRing}
                />
              </Field>
            </div>
          </FormSection>

          {/* Section: Visibility */}
          <FormSection label="Visibility">
            <Field label="Image URL" hint="Public URL of a square or 16:9 hero image">
              <input
                value={form.image_url}
                onChange={(e) => set('image_url', e.target.value)}
                placeholder="https://…"
                className="text-input"
                style={{ ...inputStyle, fontFamily: 'var(--font-mono)', letterSpacing: '0.01em' }}
                onFocus={focusRing}
                onBlur={blurRing}
              />
            </Field>
            <label
              className="flex items-center gap-2.5 rounded-lg p-3 cursor-pointer transition-colors duration-decisive"
              style={{
                background: form.is_bookable_online ? 'var(--mon-50)' : 'white',
                border: `1px solid ${form.is_bookable_online ? 'var(--mon-200)' : 'var(--linen-300)'}`,
              }}
            >
              <input
                type="checkbox"
                checked={form.is_bookable_online}
                onChange={(e) => set('is_bookable_online', e.target.checked)}
                className="sr-only"
              />
              <span
                className="inline-flex items-center justify-center w-4 h-4 rounded shrink-0"
                style={{
                  background: form.is_bookable_online ? 'var(--mon-700)' : 'white',
                  border: `1px solid ${form.is_bookable_online ? 'var(--mon-700)' : 'var(--linen-400)'}`,
                  color: 'var(--linen-50)',
                }}
              >
                {form.is_bookable_online && <Check size={11} strokeWidth={3} />}
              </span>
              <div className="min-w-0 flex-1">
                <p
                  style={{
                    fontSize: '13px',
                    fontWeight: 500,
                    color: 'var(--ink-900)',
                    letterSpacing: '-0.005em',
                  }}
                >
                  Bookable online
                </p>
                <p
                  className="mt-0.5"
                  style={{ fontSize: '11.5px', color: 'var(--ink-500)' }}
                >
                  Customers can book this service through the public booking widget. If unchecked, only staff can book.
                </p>
              </div>
            </label>
          </FormSection>
        </div>

        <DialogFooter
          className="px-6 py-4"
          style={{
            background: 'white',
            borderTop: '1px solid var(--linen-300)',
          }}
        >
          <button
            onClick={onClose}
            className="inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-[13px] transition-colors duration-decisive"
            style={{
              background: 'transparent',
              color: 'var(--ink-600)',
              fontWeight: 500,
              letterSpacing: '-0.005em',
            }}
            onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-100)' }}
            onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent' }}
          >
            Cancel
          </button>
          <button
            onClick={() => save.mutate()}
            disabled={!canSave || save.isPending}
            className="inline-flex items-center gap-1.5 rounded-full px-5 py-2 text-[13px] font-medium transition-all duration-considered ease-considered active:scale-[.98] disabled:opacity-50 disabled:cursor-not-allowed"
            style={{
              background: 'var(--mon-800)',
              color: 'var(--linen-50)',
              boxShadow: '0 1px 2px rgba(11,24,17,0.3)',
              letterSpacing: '-0.005em',
            }}
          >
            {save.isPending ? (
              <><Loader2 size={13} className="animate-spin" /> Saving…</>
            ) : (
              <><Check size={13} /> {mode === 'edit' ? 'Save changes' : 'Create service'}</>
            )}
          </button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Category dialog (create / edit)
// ═══════════════════════════════════════════════════════════════════════════

function CategoryDialog({
  mode, category, onClose,
}: {
  mode: 'create' | 'edit'
  category?: ServiceCategory
  onClose: () => void
}) {
  const queryClient = useQueryClient()

  const [form, setForm] = useState<CategoryFormState>(() => {
    if (mode === 'edit' && category) {
      return {
        name:        category.name,
        description: category.description ?? '',
        icon_url:    category.icon_url ?? '',
        sort_order:  String(category.sort_order),
      }
    }
    return EMPTY_CATEGORY
  })

  const [isActive, setIsActive] = useState<boolean>(category?.is_active ?? true)

  const set = <K extends keyof CategoryFormState>(k: K, v: CategoryFormState[K]) =>
    setForm(prev => ({ ...prev, [k]: v }))

  const save = useMutation({
    mutationFn: async () => {
      const payload: any = {
        name:        form.name,
        description: form.description || null,
        icon_url:    form.icon_url || null,
        sort_order:  Number(form.sort_order || 0),
      }

      if (mode === 'edit' && category) {
        // PATCH supports is_active toggle
        payload.is_active = isActive
        return axios.patch(`/admin/service-categories/${category.id}`, payload).then(r => r.data)
      }
      return axios.post('/admin/service-categories', payload).then(r => r.data)
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-service-categories'] })
      queryClient.invalidateQueries({ queryKey: ['admin-services'] })
      toast({ title: mode === 'edit' ? 'Category updated' : 'Category created' })
      onClose()
    },
    onError: (err: any) => {
      toast({
        title: mode === 'edit' ? 'Update failed' : 'Create failed',
        description: err?.response?.data?.detail ?? err?.message ?? 'Please try again.',
        variant: 'destructive',
      })
    },
  })

  const canSave = !!form.name.trim()

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent
        className="max-w-md p-0 overflow-hidden"
        style={{ background: 'var(--linen-50)' }}
      >
        <DialogHeader
          className="px-6 pt-6 pb-4"
          style={{
            background: 'white',
            borderBottom: '1px solid var(--linen-300)',
          }}
        >
          {/* S35-FIX: DialogTitle already renders an <h2>. This previously
              used asChild (which this local dialog.tsx does not implement, so
              it was a type error) and briefly became a nested <h2> in <h2>.
              The inner element's styling is merged up instead. */}
          <DialogTitle
            className="m-0"
            style={{
                fontFamily: 'var(--font-display)',
                fontSize: '22px',
                fontWeight: 400,
                color: 'var(--ink-900)',
                letterSpacing: '-0.015em',
                lineHeight: 1.2,
            }}
          >
            {mode === 'edit' ? 'Edit category' : 'New category'}
          </DialogTitle>
          <p
            className="mt-1"
            style={{ fontSize: '12.5px', color: 'var(--ink-500)' }}
          >
            Categories group services in the customer-facing booking flow.
          </p>
        </DialogHeader>

        <div className="px-6 py-5 space-y-3">
          <Field label="Name" required>
            <input
              value={form.name}
              onChange={(e) => set('name', e.target.value)}
              placeholder="e.g. Skin"
              className="text-input"
              style={inputStyle}
              onFocus={focusRing}
              onBlur={blurRing}
            />
          </Field>

          <Field label="Description">
            <textarea
              value={form.description}
              onChange={(e) => set('description', e.target.value)}
              rows={2}
              placeholder="Optional — visible to customers on the catalogue page."
              className="text-input resize-none"
              style={inputStyle}
              onFocus={focusRing}
              onBlur={blurRing}
            />
          </Field>

          <div className="grid grid-cols-[1fr_100px] gap-3">
            <Field label="Icon URL">
              <input
                value={form.icon_url}
                onChange={(e) => set('icon_url', e.target.value)}
                placeholder="https://…"
                className="text-input"
                style={{ ...inputStyle, fontFamily: 'var(--font-mono)', letterSpacing: '0.01em' }}
                onFocus={focusRing}
                onBlur={blurRing}
              />
            </Field>
            <Field label="Sort order">
              <input
                type="number"
                inputMode="numeric"
                value={form.sort_order}
                onChange={(e) => set('sort_order', e.target.value)}
                className="text-input"
                style={{ ...inputStyle, fontFamily: 'var(--font-mono)', letterSpacing: '0.02em' }}
                onFocus={focusRing}
                onBlur={blurRing}
              />
            </Field>
          </div>

          {mode === 'edit' && (
            <label
              className="flex items-center gap-2.5 rounded-lg p-3 cursor-pointer transition-colors duration-decisive"
              style={{
                background: !isActive ? 'var(--kumkum-50)' : 'white',
                border: `1px solid ${!isActive ? 'var(--kumkum-100)' : 'var(--linen-300)'}`,
              }}
            >
              <input
                type="checkbox"
                checked={!isActive}
                onChange={(e) => setIsActive(!e.target.checked)}
                className="sr-only"
              />
              <span
                className="inline-flex items-center justify-center w-4 h-4 rounded shrink-0"
                style={{
                  background: !isActive ? 'var(--kumkum-600)' : 'white',
                  border: `1px solid ${!isActive ? 'var(--kumkum-600)' : 'var(--linen-400)'}`,
                  color: 'var(--linen-50)',
                }}
              >
                {!isActive && <Check size={11} strokeWidth={3} />}
              </span>
              <div className="min-w-0 flex-1">
                <p style={{ fontSize: '13px', fontWeight: 500, color: 'var(--ink-900)', letterSpacing: '-0.005em' }}>
                  Archive this category
                </p>
                <p className="mt-0.5" style={{ fontSize: '11.5px', color: 'var(--ink-500)' }}>
                  Hides from customers; existing services remain functional.
                </p>
              </div>
            </label>
          )}
        </div>

        <DialogFooter
          className="px-6 py-4"
          style={{
            background: 'white',
            borderTop: '1px solid var(--linen-300)',
          }}
        >
          <button
            onClick={onClose}
            className="inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-[13px] transition-colors duration-decisive"
            style={{
              background: 'transparent',
              color: 'var(--ink-600)',
              fontWeight: 500,
              letterSpacing: '-0.005em',
            }}
            onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-100)' }}
            onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent' }}
          >
            Cancel
          </button>
          <button
            onClick={() => save.mutate()}
            disabled={!canSave || save.isPending}
            className="inline-flex items-center gap-1.5 rounded-full px-5 py-2 text-[13px] font-medium transition-all duration-considered ease-considered active:scale-[.98] disabled:opacity-50 disabled:cursor-not-allowed"
            style={{
              background: 'var(--mon-800)',
              color: 'var(--linen-50)',
              boxShadow: '0 1px 2px rgba(11,24,17,0.3)',
              letterSpacing: '-0.005em',
            }}
          >
            {save.isPending ? (
              <><Loader2 size={13} className="animate-spin" /> Saving…</>
            ) : (
              <><Check size={13} /> {mode === 'edit' ? 'Save changes' : 'Create category'}</>
            )}
          </button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Delete confirm
// ═══════════════════════════════════════════════════════════════════════════

function DeleteConfirmDialog({
  service, onClose,
}: {
  service: Service
  onClose: () => void
}) {
  const queryClient = useQueryClient()

  const remove = useMutation({
    mutationFn: () => axios.delete(`/admin/services/${service.id}`),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-services'] })
      toast({ title: 'Service archived', description: `"${service.name}" is no longer bookable.` })
      onClose()
    },
    onError: (err: any) => {
      toast({
        title: 'Archive failed',
        description: err?.response?.data?.detail ?? err?.message ?? 'Please try again.',
        variant: 'destructive',
      })
    },
  })

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent
        className="max-w-md p-0 overflow-hidden"
        style={{ background: 'var(--linen-50)' }}
      >
        <div
          className="px-6 pt-6 pb-5 text-center"
          style={{
            background: 'linear-gradient(135deg, var(--kumkum-50), #F1EDE4)',
            borderBottom: '1px solid var(--kumkum-100)',
          }}
        >
          <div
            className="mx-auto w-12 h-12 rounded-full flex items-center justify-center mb-3"
            style={{ background: 'var(--kumkum-100)', color: 'var(--kumkum-700)' }}
          >
            <AlertTriangle size={20} />
          </div>
          <h2
            style={{
              fontFamily: 'var(--font-display)',
              fontSize: '22px',
              fontWeight: 400,
              color: 'var(--ink-900)',
              letterSpacing: '-0.015em',
              lineHeight: 1.2,
            }}
          >
            Archive this service?
          </h2>
          <p
            className="mt-1.5 mx-auto"
            style={{
              fontSize: '12.5px',
              color: 'var(--ink-600)',
              letterSpacing: '-0.005em',
              lineHeight: 1.5,
              maxWidth: 320,
            }}
          >
            "<span style={{ fontWeight: 500, color: 'var(--ink-900)' }}>{service.name}</span>" will be hidden from customers and cannot be booked. Existing appointments are preserved.
          </p>
        </div>

        <DialogFooter
          className="px-6 py-4"
          style={{
            background: 'white',
            borderTop: '1px solid var(--linen-300)',
          }}
        >
          <button
            onClick={onClose}
            className="inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-[13px] transition-colors duration-decisive"
            style={{
              background: 'transparent',
              color: 'var(--ink-600)',
              fontWeight: 500,
              letterSpacing: '-0.005em',
            }}
            onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-100)' }}
            onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent' }}
          >
            Cancel
          </button>
          <button
            onClick={() => remove.mutate()}
            disabled={remove.isPending}
            className="inline-flex items-center gap-1.5 rounded-full px-5 py-2 text-[13px] font-medium transition-all duration-considered ease-considered active:scale-[.98] disabled:opacity-50"
            style={{
              background: 'var(--kumkum-600)',
              color: 'var(--linen-50)',
              boxShadow: '0 1px 2px rgba(184,84,56,0.3)',
              letterSpacing: '-0.005em',
            }}
          >
            {remove.isPending ? (
              <><Loader2 size={13} className="animate-spin" /> Archiving…</>
            ) : (
              <><Trash2 size={13} /> Archive service</>
            )}
          </button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Empty state
// ═══════════════════════════════════════════════════════════════════════════

function EmptyState({
  search, categoryFilter, totalServices,
}: {
  search: string
  categoryFilter: string
  totalServices: number
}) {
  const isFiltered = !!search || categoryFilter !== 'all'

  return (
    <div
      className="rounded-2xl p-10 text-center"
      style={{
        background: 'white',
        border: '1px dashed var(--linen-300)',
      }}
    >
      <div
        className="mx-auto w-12 h-12 rounded-full flex items-center justify-center mb-3"
        style={{
          background: isFiltered ? 'var(--linen-100)' : 'var(--mon-50)',
          color:      isFiltered ? 'var(--ink-500)'  : 'var(--mon-700)',
        }}
      >
        {isFiltered ? <Search size={18} /> : <Layers size={18} />}
      </div>
      <p style={{ fontFamily: 'var(--font-display)', fontSize: '17px', color: 'var(--ink-800)', letterSpacing: '-0.015em' }}>
        {isFiltered ? 'No matches found' : 'No services yet'}
      </p>
      <p className="mt-1.5" style={{ fontSize: '12.5px', color: 'var(--ink-500)', maxWidth: 360, marginInline: 'auto', lineHeight: 1.5 }}>
        {isFiltered
          ? totalServices === 0
            ? 'Add your first service to get started.'
            : 'Try a different search term or category filter.'
          : 'Click "New service" above to create your first bookable service. You can add categories first to keep things organised.'}
      </p>
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Primitives
// ═══════════════════════════════════════════════════════════════════════════

function Kpi({
  label, value, sub, icon, tone, mono,
}: {
  label: string
  value: string
  sub?: string
  icon: React.ReactNode
  tone: 'mon' | 'gold' | 'kumkum' | 'linen'
  mono?: boolean
}) {
  const palette = {
    mon:    { bg: 'var(--mon-100)',    fg: 'var(--mon-700)' },
    gold:   { bg: 'var(--gold-100)',   fg: 'var(--gold-700)' },
    kumkum: { bg: 'var(--kumkum-50)',  fg: 'var(--kumkum-700)' },
    linen:  { bg: 'var(--linen-200)',  fg: 'var(--ink-700)' },
  }[tone]

  return (
    <section
      className="rounded-2xl p-4 flex items-center gap-3"
      style={{
        background: 'white',
        border: '1px solid var(--linen-300)',
        boxShadow: 'var(--shadow-sm)',
      }}
    >
      <span
        className="shrink-0 w-9 h-9 rounded-full flex items-center justify-center"
        style={{ background: palette.bg, color: palette.fg }}
      >
        {icon}
      </span>
      <div className="min-w-0 flex-1">
        <p
          style={{
            fontSize: '10px',
            fontWeight: 600,
            letterSpacing: '0.14em',
            textTransform: 'uppercase',
            color: 'var(--ink-400)',
          }}
        >
          {label}
        </p>
        <p
          className="mt-0.5 truncate"
          style={{
            fontFamily: mono ? 'var(--font-mono)' : 'var(--font-display)',
            fontSize: mono ? '14px' : '17px',
            fontWeight: mono ? 600 : 400,
            color: 'var(--ink-900)',
            letterSpacing: mono ? '0.02em' : '-0.015em',
            lineHeight: 1.15,
          }}
        >
          {value}
          {sub && (
            <span
              className="ml-1.5"
              style={{
                fontSize: '11.5px',
                fontWeight: 500,
                color: 'var(--ink-400)',
                fontFamily: 'var(--font-mono)',
                letterSpacing: '0.02em',
              }}
            >
              {sub}
            </span>
          )}
        </p>
      </div>
    </section>
  )
}

function Pill({
  icon, text, bg, fg,
}: {
  icon?: React.ReactNode
  text: string
  bg: string
  fg: string
}) {
  return (
    <span
      className="inline-flex items-center gap-1 rounded-full px-2 py-0.5"
      style={{
        background: bg,
        color: fg,
        fontSize: '10px',
        fontWeight: 500,
        letterSpacing: '0.06em',
        textTransform: 'uppercase',
        width: 'fit-content',
      }}
    >
      {icon}
      {text}
    </span>
  )
}

function GhostButton({
  children, onClick, tone,
}: {
  children: React.ReactNode
  onClick: () => void
  tone?: 'kumkum'
}) {
  const fg = tone === 'kumkum' ? 'var(--kumkum-600)' : 'var(--ink-700)'
  return (
    <button
      onClick={onClick}
      className="inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] transition-colors duration-decisive"
      style={{
        background: 'white',
        border: '1px solid var(--linen-300)',
        color: fg,
        fontWeight: 500,
        letterSpacing: '-0.005em',
      }}
      onMouseEnter={(e) => {
        e.currentTarget.style.background = tone === 'kumkum' ? 'var(--kumkum-50)' : 'var(--linen-100)'
        if (tone === 'kumkum') e.currentTarget.style.borderColor = 'var(--kumkum-200)'
      }}
      onMouseLeave={(e) => {
        e.currentTarget.style.background = 'white'
        e.currentTarget.style.borderColor = 'var(--linen-300)'
      }}
    >
      {children}
    </button>
  )
}

function FormSection({
  label, caption, children,
}: {
  label: string
  caption?: string
  children: React.ReactNode
}) {
  return (
    <section className="space-y-3">
      <div>
        <p
          style={{
            fontSize: '10px',
            fontWeight: 600,
            letterSpacing: '0.16em',
            color: 'var(--gold-700)',
            textTransform: 'uppercase',
            fontFamily: 'var(--font-mono)',
          }}
        >
          {label}
        </p>
        {caption && (
          <p className="mt-1" style={{ fontSize: '11.5px', color: 'var(--ink-500)', letterSpacing: '-0.005em' }}>
            {caption}
          </p>
        )}
      </div>
      {children}
    </section>
  )
}

function Field({
  label, hint, required, children,
}: {
  label: string
  hint?: string
  required?: boolean
  children: React.ReactNode
}) {
  return (
    <div>
      <label
        className="flex items-center gap-1 mb-1.5"
        style={{
          fontSize: '10.5px',
          fontWeight: 600,
          letterSpacing: '0.12em',
          color: 'var(--ink-500)',
          textTransform: 'uppercase',
        }}
      >
        {label}
        {required && <span style={{ color: 'var(--kumkum-600)' }}>*</span>}
        {hint && (
          <span
            className="ml-auto"
            style={{
              fontSize: '10px',
              color: 'var(--ink-400)',
              fontWeight: 400,
              letterSpacing: '-0.005em',
              textTransform: 'none',
            }}
          >
            {hint}
          </span>
        )}
      </label>
      {children}
    </div>
  )
}

const inputStyle: React.CSSProperties = {
  width: '100%',
  background: 'white',
  border: '1px solid var(--linen-300)',
  color: 'var(--ink-900)',
  fontSize: '13px',
  letterSpacing: '-0.005em',
  borderRadius: 8,
  padding: '8px 12px',
  transition: 'box-shadow 250ms, border-color 250ms',
}

function focusRing(e: React.FocusEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) {
  e.currentTarget.style.borderColor = 'var(--mon-500)'
  e.currentTarget.style.boxShadow = '0 0 0 3px rgba(46,79,61,0.14)'
}

function blurRing(e: React.FocusEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) {
  e.currentTarget.style.borderColor = 'var(--linen-300)'
  e.currentTarget.style.boxShadow = 'none'
}
