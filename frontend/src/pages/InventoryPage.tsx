/**
 * HASTA — Inventory · Editorial Wellness
 *
 * The inventory manager's daily surface. Four tabs:
 *
 *   Stock      — item catalogue with live low-stock alerting
 *   GRN        — goods received notes
 *   PO         — purchase orders with status workflow
 *   Movements  — append-only ledger of every stock change
 *
 * Layout:
 *   ┌──────────────────────────────────────────────────────┐
 *   │ Editorial header · reorder-alert CTA (if any)        │
 *   ├──────────────────────────────────────────────────────┤
 *   │ 4 KPI cards (Total items · Low stock · Open POs ·   │
 *   │              GRNs this month)                         │
 *   ├──────────────────────────────────────────────────────┤
 *   │ Segmented tab pill                                    │
 *   ├──────────────────────────────────────────────────────┤
 *   │ Active tab content (warm table + filters + CTA)      │
 *   └──────────────────────────────────────────────────────┘
 *
 * Hooks + payloads preserved verbatim:
 *   GET  /inventory/items                (with search, low_stock_only)
 *   GET  /inventory/grns
 *   GET  /inventory/purchase-orders
 *   GET  /inventory/movements
 *   GET  /inventory/items/alerts/reorder
 *   POST /inventory/items
 *   POST /inventory/grns
 *   POST /inventory/purchase-orders
 *   PATCH /inventory/purchase-orders/:id/status
 */
import { useState } from 'react'
import { format, parseISO, isValid } from 'date-fns'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import {
  Package, Truck, FileText, Activity, Plus, AlertTriangle,
  Search, X, TrendingUp, TrendingDown, CheckCircle2, Send,
  ShoppingCart, ClipboardCheck, Loader2,
} from 'lucide-react'
import axios from '@/lib/axios'
import {
  Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle,
} from '@/components/ui/dialog'
import { useCurrentUser } from '@/hooks/useCurrentUser'
import { toast } from '@/hooks/use-toast'
import { cn } from '@/lib/utils'

// ── Types (unchanged) ────────────────────────────────────────────────────────

interface Item {
  id: string
  name: string
  sku: string
  unit: string
  current_stock: number
  reorder_level: number
  unit_cost?: number
  is_low_stock: boolean
  category_name?: string
  supplier_contact?: string
}

interface GRN {
  id: string
  grn_number: string
  supplier_name: string
  received_date: string
  total_value: number
  items: {
    id: number; item_name: string; item_sku: string
    quantity_received: number; unit_cost: number
    batch_number?: string; expiry_date?: string
  }[]
}

interface PO {
  id: string
  po_number: string
  supplier_name: string
  expected_date?: string
  status: string
  total_value: number
  items: { id: number; item_name: string; quantity_ordered: number; unit_cost: number }[]
}

interface Movement {
  id: string
  created_at: string
  item_name: string
  movement_type: string
  quantity_delta: number
  stock_after: number
  reference_type?: string
  notes?: string
}

interface ReorderAlert {
  inventory_item_id: string
  item_name: string
  sku: string
  unit: string
  current_stock: number
  reorder_level: number
  deficit: number
  supplier_contact?: string
}

// ── Tint helpers ─────────────────────────────────────────────────────────────

function poStatusTint(status: string): { bg: string; text: string; border: string; dot: string } {
  switch (status) {
    case 'DRAFT':
      return { bg: 'var(--linen-200)',  text: 'var(--ink-700)',    border: 'var(--linen-400)', dot: 'var(--ink-400)' }
    case 'SENT':
      return { bg: 'var(--gold-100)',   text: 'var(--gold-800)',   border: 'var(--gold-300)',  dot: 'var(--gold-500)' }
    case 'RECEIVED':
      return { bg: 'var(--mon-100)',    text: 'var(--mon-800)',    border: 'var(--mon-200)',   dot: 'var(--mon-600)' }
    case 'CANCELLED':
      return { bg: 'var(--kumkum-50)',  text: 'var(--kumkum-700)', border: 'var(--kumkum-100)', dot: 'var(--kumkum-500)' }
    default:
      return { bg: 'var(--linen-200)',  text: 'var(--ink-700)',    border: 'var(--linen-400)', dot: 'var(--ink-400)' }
  }
}

function movementTint(type: string): { color: string; bg: string; sign: 'up' | 'down' | 'flat' } {
  switch (type) {
    case 'GRN':        return { color: 'var(--mon-700)',    bg: 'var(--mon-100)',    sign: 'up' }
    case 'DISPERSAL':  return { color: 'var(--kumkum-700)', bg: 'var(--kumkum-50)',  sign: 'down' }
    case 'ADJUSTMENT': return { color: 'var(--gold-700)',   bg: 'var(--gold-100)',   sign: 'flat' }
    case 'RETURN':     return { color: 'var(--mon-600)',    bg: 'var(--mon-100)',    sign: 'up' }
    default:           return { color: 'var(--ink-700)',    bg: 'var(--linen-100)',  sign: 'flat' }
  }
}

function fmtRupees(n: number): string {
  return `₹${Number(n).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}

function fmtQty(n: number): string {
  return Number(n).toLocaleString('en-IN', { minimumFractionDigits: 0, maximumFractionDigits: 2 })
}

function safeFormat(value: string | undefined, pattern: string): string {
  if (!value) return '—'
  const d = parseISO(value)
  return isValid(d) ? format(d, pattern) : '—'
}

// ═══════════════════════════════════════════════════════════════════════════
//  Page
// ═══════════════════════════════════════════════════════════════════════════

type TabKey = 'stock' | 'grn' | 'po' | 'movements'

export default function InventoryPage() {
  const { user } = useCurrentUser()
  const isMgmt = ['SUPER_ADMIN', 'BRANCH_MGR', 'INVENTORY_MGR'].includes(user?.role ?? '')
  const qc = useQueryClient()

  const [tab, setTab] = useState<TabKey>('stock')
  const [search, setSearch] = useState('')
  const [lowStockOnly, setLowStockOnly] = useState(false)
  const [alertsOpen, setAlertsOpen] = useState(false)

  // Dialogs
  const [itemDialog, setItemDialog] = useState(false)
  const [itemForm, setItemForm] = useState({
    name: '', sku: '', unit: 'ml',
    reorder_level: '0', unit_cost: '',
    supplier_contact: '', notes: '',
  })

  const [grnDialog, setGrnDialog] = useState(false)
  const [grnForm, setGrnForm] = useState({
    supplier_name: '', supplier_invoice_no: '',
    received_date: format(new Date(), 'yyyy-MM-dd'),
    notes: '',
  })
  const [grnLines, setGrnLines] = useState([{ item_id: '', qty: '', cost: '', batch: '', expiry: '' }])

  const [poDialog, setPoDialog] = useState(false)
  const [poForm, setPoForm] = useState({ supplier_name: '', expected_date: '', notes: '' })
  const [poLines, setPoLines] = useState([{ item_id: '', qty: '', cost: '' }])

  // Queries (unchanged)
  const items = useQuery<Item[]>({
    queryKey: ['inv-items', search, lowStockOnly],
    queryFn: () => axios.get('/inventory/items', {
      params: { search: search || undefined, low_stock_only: lowStockOnly },
    }).then(r => r.data),
  })
  const grns = useQuery<GRN[]>({
    queryKey: ['inv-grns'],
    queryFn: () => axios.get('/inventory/grns').then(r => r.data),
  })
  const pos = useQuery<PO[]>({
    queryKey: ['inv-pos'],
    queryFn: () => axios.get('/inventory/purchase-orders').then(r => r.data),
  })
  const movements = useQuery<Movement[]>({
    queryKey: ['inv-movements'],
    queryFn: () => axios.get('/inventory/movements').then(r => r.data),
  })
  const alerts = useQuery<ReorderAlert[]>({
    queryKey: ['inv-alerts'],
    queryFn: () => axios.get('/inventory/items/alerts/reorder').then(r => r.data),
  })

  // Mutations (unchanged)
  const createItem = useMutation({
    mutationFn: () => axios.post('/inventory/items', {
      ...itemForm,
      reorder_level: Number(itemForm.reorder_level),
      unit_cost: itemForm.unit_cost ? Number(itemForm.unit_cost) : undefined,
    }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['inv-items'] })
      setItemDialog(false)
      setItemForm({ name: '', sku: '', unit: 'ml', reorder_level: '0', unit_cost: '', supplier_contact: '', notes: '' })
      toast({ title: 'Item created' })
    },
  })

  const createGRN = useMutation({
    mutationFn: () => axios.post('/inventory/grns', {
      ...grnForm,
      items: grnLines.filter(l => l.item_id && l.qty && l.cost).map(l => ({
        inventory_item_id: l.item_id,
        quantity_received: Number(l.qty),
        unit_cost: Number(l.cost),
        batch_number: l.batch || undefined,
        expiry_date: l.expiry || undefined,
      })),
    }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['inv-grns'] })
      qc.invalidateQueries({ queryKey: ['inv-items'] })
      qc.invalidateQueries({ queryKey: ['inv-movements'] })
      setGrnDialog(false)
      setGrnLines([{ item_id: '', qty: '', cost: '', batch: '', expiry: '' }])
      toast({ title: 'GRN created — stock updated' })
    },
  })

  const createPO = useMutation({
    mutationFn: () => axios.post('/inventory/purchase-orders', {
      ...poForm,
      expected_date: poForm.expected_date || undefined,
      items: poLines.filter(l => l.item_id && l.qty && l.cost).map(l => ({
        inventory_item_id: l.item_id,
        quantity_ordered: Number(l.qty),
        unit_cost: Number(l.cost),
      })),
    }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['inv-pos'] })
      setPoDialog(false)
      setPoLines([{ item_id: '', qty: '', cost: '' }])
      toast({ title: 'Purchase order created' })
    },
  })

  const updatePOStatus = useMutation({
    mutationFn: ({ id, status }: { id: string; status: string }) =>
      axios.patch(`/inventory/purchase-orders/${id}/status`, { status }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['inv-pos'] }),
  })

  const itemOptions = items.data ?? []

  // KPI values
  const totalItems     = items.data?.length ?? 0
  const lowStockCount  = alerts.data?.length ?? 0
  const openPOCount    = (pos.data ?? []).filter(p => p.status === 'DRAFT' || p.status === 'SENT').length
  const grnsThisMonth  = (grns.data ?? []).filter(g => {
    const d = parseISO(g.received_date)
    if (!isValid(d)) return false
    const now = new Date()
    return d.getFullYear() === now.getFullYear() && d.getMonth() === now.getMonth()
  }).length

  return (
    <div className="page-fade min-h-full" style={{ background: 'var(--linen-50)' }}>
      <div className="max-w-[1500px] mx-auto px-6 lg:px-8 py-6 lg:py-8 space-y-6">
        {/* ── Header ──────────────────────────────────────────────────────── */}
        <header className="flex items-start justify-between gap-4 flex-wrap">
          <div>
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
              Inventory
            </h1>
            <p
              className="mt-1.5"
              style={{
                fontSize: '13.5px',
                color: 'var(--ink-500)',
                letterSpacing: '-0.005em',
              }}
            >
              Stock on hand · Goods received · Purchase orders · Movement ledger
            </p>
          </div>

          {lowStockCount > 0 && (
            <button
              onClick={() => setAlertsOpen(true)}
              className="inline-flex items-center gap-2 rounded-full px-4 py-2 transition-colors duration-considered"
              style={{
                background: 'var(--kumkum-50)',
                border: '1px solid var(--kumkum-200)',
                color: 'var(--kumkum-700)',
                fontSize: '12.5px',
                fontWeight: 500,
                letterSpacing: '-0.005em',
              }}
              onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--kumkum-100)' }}
              onMouseLeave={(e) => { e.currentTarget.style.background = 'var(--kumkum-50)' }}
            >
              <AlertTriangle size={13} />
              {lowStockCount} reorder alert{lowStockCount !== 1 ? 's' : ''}
            </button>
          )}
        </header>

        {/* ── KPI strip ───────────────────────────────────────────────────── */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <Kpi label="Total items"     value={String(totalItems)}    icon={<Package size={14} />}        tone="linen" />
          <Kpi label="Low stock"       value={String(lowStockCount)} icon={<AlertTriangle size={14} />}  tone={lowStockCount > 0 ? 'kumkum' : 'mon'} />
          <Kpi label="Open POs"        value={String(openPOCount)}   icon={<ShoppingCart size={14} />}   tone="gold" />
          <Kpi label="GRNs this month" value={String(grnsThisMonth)} icon={<ClipboardCheck size={14} />} tone="mon" />
        </div>

        {/* ── Tab bar ─────────────────────────────────────────────────────── */}
        <TabBar value={tab} onChange={setTab} poCount={openPOCount} />

        {/* ── Tab content ─────────────────────────────────────────────────── */}
        {tab === 'stock' && (
          <StockTab
            items={items}
            search={search} setSearch={setSearch}
            lowStockOnly={lowStockOnly} setLowStockOnly={setLowStockOnly}
            isMgmt={isMgmt}
            onAddItem={() => setItemDialog(true)}
          />
        )}
        {tab === 'grn' && (
          <GrnTab
            grns={grns}
            isMgmt={isMgmt}
            onCreate={() => setGrnDialog(true)}
          />
        )}
        {tab === 'po' && (
          <PoTab
            pos={pos}
            isMgmt={isMgmt}
            onCreate={() => setPoDialog(true)}
            onUpdateStatus={(id, status) => updatePOStatus.mutate({ id, status })}
            updating={updatePOStatus.isPending}
          />
        )}
        {tab === 'movements' && (
          <MovementsTab movements={movements} />
        )}
      </div>

      {/* ── Reorder alerts dialog ─────────────────────────────────────────── */}
      <Dialog open={alertsOpen} onOpenChange={setAlertsOpen}>
        <DialogContent className="sm:max-w-xl">
          <DialogHeader>
            <DialogTitle
              style={{
                fontFamily: 'var(--font-display)',
                fontSize: '22px',
                fontWeight: 400,
                color: 'var(--ink-900)',
                letterSpacing: '-0.015em',
              }}
            >
              Reorder alerts
            </DialogTitle>
          </DialogHeader>
          <div className="space-y-2 max-h-96 overflow-y-auto py-2">
            {(alerts.data ?? []).length === 0 && (
              <p style={{ fontSize: '13px', color: 'var(--ink-500)', fontStyle: 'italic' }}>
                All items are above reorder level.
              </p>
            )}
            {(alerts.data ?? []).map(a => (
              <div
                key={a.inventory_item_id}
                className="rounded-xl p-3.5 flex items-center justify-between gap-3"
                style={{
                  background: 'var(--kumkum-50)',
                  border: '1px solid var(--kumkum-100)',
                }}
              >
                <div className="min-w-0">
                  <p
                    className="truncate"
                    style={{
                      fontSize: '14px',
                      fontWeight: 500,
                      color: 'var(--ink-900)',
                      letterSpacing: '-0.005em',
                    }}
                  >
                    {a.item_name}
                  </p>
                  <p
                    style={{
                      fontFamily: 'var(--font-mono)',
                      fontSize: '11.5px',
                      color: 'var(--kumkum-700)',
                      letterSpacing: '0.02em',
                    }}
                  >
                    {a.sku}
                  </p>
                  {a.supplier_contact && (
                    <p
                      className="mt-0.5"
                      style={{ fontSize: '11.5px', color: 'var(--ink-500)' }}
                    >
                      Supplier: {a.supplier_contact}
                    </p>
                  )}
                </div>
                <div className="text-right shrink-0">
                  <p
                    style={{
                      fontFamily: 'var(--font-mono)',
                      fontSize: '14px',
                      fontWeight: 600,
                      color: 'var(--kumkum-700)',
                      letterSpacing: '0.02em',
                    }}
                  >
                    {fmtQty(a.current_stock)} {a.unit}
                  </p>
                  <p
                    style={{
                      fontSize: '10.5px',
                      color: 'var(--kumkum-600)',
                      letterSpacing: '-0.005em',
                    }}
                  >
                    deficit {fmtQty(a.deficit)} {a.unit}
                  </p>
                </div>
              </div>
            ))}
          </div>
        </DialogContent>
      </Dialog>

      {/* ── Item dialog ───────────────────────────────────────────────────── */}
      <ItemDialog
        open={itemDialog}
        onClose={() => setItemDialog(false)}
        form={itemForm}
        setForm={setItemForm}
        onSubmit={() => createItem.mutate()}
        pending={createItem.isPending}
      />

      {/* ── GRN dialog ────────────────────────────────────────────────────── */}
      <GrnDialog
        open={grnDialog}
        onClose={() => setGrnDialog(false)}
        form={grnForm}
        setForm={setGrnForm}
        lines={grnLines}
        setLines={setGrnLines}
        itemOptions={itemOptions}
        onSubmit={() => createGRN.mutate()}
        pending={createGRN.isPending}
      />

      {/* ── PO dialog ─────────────────────────────────────────────────────── */}
      <PoDialog
        open={poDialog}
        onClose={() => setPoDialog(false)}
        form={poForm}
        setForm={setPoForm}
        lines={poLines}
        setLines={setPoLines}
        itemOptions={itemOptions}
        onSubmit={() => createPO.mutate()}
        pending={createPO.isPending}
      />
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  KPI card
// ═══════════════════════════════════════════════════════════════════════════

function Kpi({
  label, value, icon, tone,
}: {
  label: string
  value: string
  icon: React.ReactNode
  tone: 'mon' | 'gold' | 'kumkum' | 'linen'
}) {
  const palette = {
    mon:    { iconBg: 'var(--mon-100)',    iconFg: 'var(--mon-700)' },
    gold:   { iconBg: 'var(--gold-100)',   iconFg: 'var(--gold-700)' },
    kumkum: { iconBg: 'var(--kumkum-50)',  iconFg: 'var(--kumkum-700)' },
    linen:  { iconBg: 'var(--linen-200)',  iconFg: 'var(--ink-600)' },
  }[tone]

  return (
    <section
      className="rounded-2xl p-4 flex items-center gap-3.5"
      style={{
        background: 'white',
        border: '1px solid var(--linen-300)',
        boxShadow: 'var(--shadow-sm)',
      }}
    >
      <span
        className="shrink-0 w-10 h-10 rounded-full flex items-center justify-center"
        style={{ background: palette.iconBg, color: palette.iconFg }}
      >
        {icon}
      </span>
      <div className="min-w-0">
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
          className="mt-0.5"
          style={{
            fontFamily: 'var(--font-display)',
            fontSize: '24px',
            fontWeight: 400,
            color: 'var(--ink-900)',
            letterSpacing: '-0.02em',
            lineHeight: 1,
          }}
        >
          {value}
        </p>
      </div>
    </section>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Tab bar
// ═══════════════════════════════════════════════════════════════════════════

function TabBar({
  value, onChange, poCount,
}: {
  value: TabKey
  onChange: (k: TabKey) => void
  poCount: number
}) {
  const items: { key: TabKey; label: string; icon: React.ReactNode; badge?: number }[] = [
    { key: 'stock',     label: 'Stock',     icon: <Package size={14} /> },
    { key: 'grn',       label: 'GRN',       icon: <Truck size={14} /> },
    { key: 'po',        label: 'Purchase orders', icon: <FileText size={14} />, badge: poCount },
    { key: 'movements', label: 'Movements', icon: <Activity size={14} /> },
  ]

  return (
    <div
      className="inline-flex items-center rounded-full p-1"
      style={{
        background: 'white',
        border: '1px solid var(--linen-300)',
        boxShadow: 'var(--shadow-xs)',
      }}
    >
      {items.map(it => {
        const active = value === it.key
        return (
          <button
            key={it.key}
            onClick={() => onChange(it.key)}
            className="flex items-center gap-2 px-4 py-1.5 rounded-full transition-all duration-considered ease-considered"
            style={{
              fontSize: '12.5px',
              fontWeight: active ? 500 : 450,
              color:      active ? 'var(--linen-50)' : 'var(--ink-500)',
              background: active ? 'var(--ink-900)' : 'transparent',
              letterSpacing: '-0.005em',
            }}
          >
            {it.icon}
            {it.label}
            {it.badge != null && it.badge > 0 && (
              <span
                className="inline-flex items-center justify-center w-4 h-4 rounded-full text-[10px] font-semibold"
                style={{
                  background: active ? 'var(--gold-400)' : 'var(--mon-600)',
                  color: 'var(--linen-50)',
                }}
              >
                {it.badge}
              </span>
            )}
          </button>
        )
      })}
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Stock tab
// ═══════════════════════════════════════════════════════════════════════════

function StockTab({
  items, search, setSearch, lowStockOnly, setLowStockOnly, isMgmt, onAddItem,
}: {
  items: ReturnType<typeof useQuery<Item[]>>
  search: string
  setSearch: (v: string) => void
  lowStockOnly: boolean
  setLowStockOnly: (v: boolean) => void
  isMgmt: boolean
  onAddItem: () => void
}) {
  return (
    <div className="space-y-4">
      {/* Filter bar */}
      <div className="flex items-center gap-3 flex-wrap">
        <div className="relative flex-1 max-w-sm">
          <Search
            size={14}
            className="absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
            style={{ color: 'var(--ink-400)' }}
          />
          <input
            value={search}
            onChange={e => setSearch(e.target.value)}
            placeholder="Search name or SKU…"
            className="w-full rounded-full pl-9 pr-4 py-2 text-[13px] transition-shadow duration-considered"
            style={{
              background: 'white',
              border: '1px solid var(--linen-300)',
              color: 'var(--ink-900)',
              letterSpacing: '-0.005em',
              boxShadow: 'var(--shadow-xs)',
            }}
            onFocus={focusRing}
            onBlur={blurRing}
          />
        </div>

        <button
          type="button"
          onClick={() => setLowStockOnly(!lowStockOnly)}
          className="inline-flex items-center gap-1.5 rounded-full px-3.5 py-2 text-[12px] transition-colors duration-decisive"
          style={{
            background: lowStockOnly ? 'var(--kumkum-50)' : 'white',
            border: `1px solid ${lowStockOnly ? 'var(--kumkum-200)' : 'var(--linen-300)'}`,
            color: lowStockOnly ? 'var(--kumkum-700)' : 'var(--ink-600)',
            fontWeight: 500,
            letterSpacing: '-0.005em',
          }}
        >
          <AlertTriangle size={11} />
          Low stock only
        </button>

        {isMgmt && (
          <button
            onClick={onAddItem}
            className="ml-auto inline-flex items-center gap-2 rounded-full px-4 py-2 text-[12.5px] font-medium transition-all duration-considered ease-considered active:scale-[.98]"
            style={{
              background: 'var(--mon-800)',
              color: 'var(--linen-50)',
              boxShadow: '0 1px 2px rgba(11,24,17,0.3)',
              letterSpacing: '-0.005em',
            }}
          >
            <Plus size={13} />
            Add item
          </button>
        )}
      </div>

      {/* Items table */}
      <WarmTable
        headers={['Item', 'SKU', 'Category', 'Stock', 'Reorder at', 'Unit cost', 'Status']}
        cols="grid-cols-[minmax(200px,1.8fr)_110px_110px_130px_100px_110px_80px]"
        aligns={['left', 'left', 'left', 'right', 'right', 'right', 'left']}
        loading={items.isLoading}
        empty={!items.isLoading && !items.data?.length}
        emptyLabel="No items found for the current filters."
      >
        {(items.data ?? []).map(item => (
          <WarmRow
            key={item.id}
            cols="grid-cols-[minmax(200px,1.8fr)_110px_110px_130px_100px_110px_80px]"
            tinted={item.is_low_stock}
            tintColor="var(--kumkum-50)"
          >
            <div className="flex items-center gap-2 min-w-0">
              {item.is_low_stock && (
                <AlertTriangle
                  size={13}
                  className="shrink-0"
                  style={{ color: 'var(--kumkum-500)' }}
                />
              )}
              <span
                className="truncate"
                style={{
                  fontSize: '13.5px',
                  fontWeight: 500,
                  color: 'var(--ink-900)',
                  letterSpacing: '-0.005em',
                }}
              >
                {item.name}
              </span>
            </div>
            <span
              className="truncate"
              style={{
                fontFamily: 'var(--font-mono)',
                fontSize: '11.5px',
                color: 'var(--ink-600)',
                letterSpacing: '0.02em',
              }}
            >
              {item.sku}
            </span>
            <span
              style={{
                fontSize: '12px',
                color: item.category_name ? 'var(--ink-600)' : 'var(--ink-300)',
                letterSpacing: '-0.005em',
              }}
            >
              {item.category_name ?? '—'}
            </span>
            <span
              className="text-right"
              style={{
                fontFamily: 'var(--font-mono)',
                fontSize: '13px',
                fontWeight: 500,
                color: item.is_low_stock ? 'var(--kumkum-700)' : 'var(--mon-700)',
                letterSpacing: '0.02em',
              }}
            >
              {fmtQty(item.current_stock)} {item.unit}
            </span>
            <span
              className="text-right"
              style={{
                fontFamily: 'var(--font-mono)',
                fontSize: '11.5px',
                color: 'var(--ink-500)',
                letterSpacing: '0.02em',
              }}
            >
              {fmtQty(item.reorder_level)}
            </span>
            <span
              className="text-right"
              style={{
                fontFamily: 'var(--font-mono)',
                fontSize: '11.5px',
                color: item.unit_cost ? 'var(--ink-700)' : 'var(--ink-300)',
                letterSpacing: '0.02em',
              }}
            >
              {item.unit_cost ? fmtRupees(item.unit_cost) : '—'}
            </span>
            <Pill
              label={item.is_low_stock ? 'Low' : 'OK'}
              {...(item.is_low_stock
                ? { bg: 'var(--kumkum-50)', text: 'var(--kumkum-700)', border: 'var(--kumkum-100)', dot: 'var(--kumkum-500)' }
                : { bg: 'var(--mon-100)',   text: 'var(--mon-800)',    border: 'var(--mon-200)',    dot: 'var(--mon-600)' })}
            />
          </WarmRow>
        ))}
      </WarmTable>
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  GRN tab
// ═══════════════════════════════════════════════════════════════════════════

function GrnTab({
  grns, isMgmt, onCreate,
}: {
  grns: ReturnType<typeof useQuery<GRN[]>>
  isMgmt: boolean
  onCreate: () => void
}) {
  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between flex-wrap gap-3">
        <div>
          <SectionLabel>Recent goods received</SectionLabel>
          <p className="mt-0.5" style={{ fontSize: '11.5px', color: 'var(--ink-400)' }}>
            Stock is incremented immediately on GRN creation.
          </p>
        </div>
        {isMgmt && (
          <button
            onClick={onCreate}
            className="inline-flex items-center gap-2 rounded-full px-4 py-2 text-[12.5px] font-medium transition-all duration-considered ease-considered active:scale-[.98]"
            style={{
              background: 'var(--mon-800)',
              color: 'var(--linen-50)',
              boxShadow: '0 1px 2px rgba(11,24,17,0.3)',
              letterSpacing: '-0.005em',
            }}
          >
            <Plus size={13} />
            Receive stock
          </button>
        )}
      </div>

      <WarmTable
        headers={['GRN #', 'Supplier', 'Date', 'Lines', 'Total']}
        cols="grid-cols-[140px_minmax(200px,1.5fr)_130px_100px_130px]"
        aligns={['left', 'left', 'left', 'left', 'right']}
        loading={grns.isLoading}
        empty={!grns.isLoading && !grns.data?.length}
        emptyLabel="No goods received yet."
      >
        {(grns.data ?? []).map(grn => (
          <WarmRow
            key={grn.id}
            cols="grid-cols-[140px_minmax(200px,1.5fr)_130px_100px_130px]"
          >
            <span
              style={{
                fontFamily: 'var(--font-mono)',
                fontSize: '11.5px',
                color: 'var(--ink-700)',
                letterSpacing: '0.02em',
              }}
            >
              {grn.grn_number}
            </span>
            <span
              className="truncate"
              style={{
                fontSize: '13px',
                fontWeight: 500,
                color: 'var(--ink-900)',
                letterSpacing: '-0.005em',
              }}
            >
              {grn.supplier_name}
            </span>
            <span
              style={{
                fontFamily: 'var(--font-mono)',
                fontSize: '11.5px',
                color: 'var(--ink-500)',
                letterSpacing: '0.02em',
              }}
            >
              {safeFormat(grn.received_date, 'd MMM yyyy')}
            </span>
            <span style={{ fontSize: '12px', color: 'var(--ink-500)' }}>
              {grn.items.length} line{grn.items.length !== 1 ? 's' : ''}
            </span>
            <span
              className="text-right"
              style={{
                fontFamily: 'var(--font-mono)',
                fontSize: '13px',
                fontWeight: 500,
                color: 'var(--ink-900)',
                letterSpacing: '0.02em',
              }}
            >
              {fmtRupees(grn.total_value)}
            </span>
          </WarmRow>
        ))}
      </WarmTable>
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  PO tab
// ═══════════════════════════════════════════════════════════════════════════

function PoTab({
  pos, isMgmt, onCreate, onUpdateStatus, updating,
}: {
  pos: ReturnType<typeof useQuery<PO[]>>
  isMgmt: boolean
  onCreate: () => void
  onUpdateStatus: (id: string, status: string) => void
  updating: boolean
}) {
  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between flex-wrap gap-3">
        <div>
          <SectionLabel>Purchase orders</SectionLabel>
          <p className="mt-0.5" style={{ fontSize: '11.5px', color: 'var(--ink-400)' }}>
            Draft → Sent → Received. Receiving a PO records a matching GRN.
          </p>
        </div>
        {isMgmt && (
          <button
            onClick={onCreate}
            className="inline-flex items-center gap-2 rounded-full px-4 py-2 text-[12.5px] font-medium transition-all duration-considered ease-considered active:scale-[.98]"
            style={{
              background: 'var(--mon-800)',
              color: 'var(--linen-50)',
              boxShadow: '0 1px 2px rgba(11,24,17,0.3)',
              letterSpacing: '-0.005em',
            }}
          >
            <Plus size={13} />
            Create PO
          </button>
        )}
      </div>

      <WarmTable
        headers={['PO #', 'Supplier', 'Expected', 'Status', 'Total', isMgmt ? '' : null].filter(Boolean) as string[]}
        cols={isMgmt
          ? 'grid-cols-[130px_minmax(180px,1.3fr)_130px_120px_110px_140px]'
          : 'grid-cols-[130px_minmax(180px,1.3fr)_130px_120px_110px]'}
        aligns={isMgmt
          ? ['left', 'left', 'left', 'left', 'right', 'right']
          : ['left', 'left', 'left', 'left', 'right']}
        loading={pos.isLoading}
        empty={!pos.isLoading && !pos.data?.length}
        emptyLabel="No purchase orders yet."
      >
        {(pos.data ?? []).map(po => {
          const tint = poStatusTint(po.status)
          return (
            <WarmRow
              key={po.id}
              cols={isMgmt
                ? 'grid-cols-[130px_minmax(180px,1.3fr)_130px_120px_110px_140px]'
                : 'grid-cols-[130px_minmax(180px,1.3fr)_130px_120px_110px]'}
            >
              <span
                style={{
                  fontFamily: 'var(--font-mono)',
                  fontSize: '11.5px',
                  color: 'var(--ink-700)',
                  letterSpacing: '0.02em',
                }}
              >
                {po.po_number}
              </span>
              <span
                className="truncate"
                style={{
                  fontSize: '13px',
                  fontWeight: 500,
                  color: 'var(--ink-900)',
                  letterSpacing: '-0.005em',
                }}
              >
                {po.supplier_name}
              </span>
              <span
                style={{
                  fontFamily: 'var(--font-mono)',
                  fontSize: '11.5px',
                  color: 'var(--ink-500)',
                  letterSpacing: '0.02em',
                }}
              >
                {safeFormat(po.expected_date, 'd MMM yyyy')}
              </span>
              <Pill
                label={po.status}
                bg={tint.bg} text={tint.text} border={tint.border} dot={tint.dot}
              />
              <span
                className="text-right"
                style={{
                  fontFamily: 'var(--font-mono)',
                  fontSize: '13px',
                  fontWeight: 500,
                  color: 'var(--ink-900)',
                  letterSpacing: '0.02em',
                }}
              >
                {fmtRupees(po.total_value)}
              </span>
              {isMgmt && (
                <div className="text-right">
                  {po.status === 'DRAFT' && (
                    <button
                      onClick={() => onUpdateStatus(po.id, 'SENT')}
                      disabled={updating}
                      className="inline-flex items-center gap-1 rounded-full px-3 py-1 text-[11.5px] transition-colors duration-decisive disabled:opacity-50"
                      style={{
                        background: 'white',
                        border: '1px solid var(--gold-300)',
                        color: 'var(--gold-800)',
                        fontWeight: 500,
                        letterSpacing: '-0.005em',
                      }}
                      onMouseEnter={(e) => { if (!updating) e.currentTarget.style.background = 'var(--gold-50)' }}
                      onMouseLeave={(e) => { e.currentTarget.style.background = 'white' }}
                    >
                      <Send size={10} />
                      Mark sent
                    </button>
                  )}
                  {po.status === 'SENT' && (
                    <button
                      onClick={() => onUpdateStatus(po.id, 'RECEIVED')}
                      disabled={updating}
                      className="inline-flex items-center gap-1 rounded-full px-3 py-1 text-[11.5px] transition-colors duration-decisive disabled:opacity-50"
                      style={{
                        background: 'white',
                        border: '1px solid var(--mon-300)',
                        color: 'var(--mon-800)',
                        fontWeight: 500,
                        letterSpacing: '-0.005em',
                      }}
                      onMouseEnter={(e) => { if (!updating) e.currentTarget.style.background = 'var(--mon-50)' }}
                      onMouseLeave={(e) => { e.currentTarget.style.background = 'white' }}
                    >
                      <CheckCircle2 size={10} />
                      Mark received
                    </button>
                  )}
                </div>
              )}
            </WarmRow>
          )
        })}
      </WarmTable>
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Movements tab
// ═══════════════════════════════════════════════════════════════════════════

function MovementsTab({
  movements,
}: {
  movements: ReturnType<typeof useQuery<Movement[]>>
}) {
  return (
    <div className="space-y-4">
      <div>
        <SectionLabel>Stock movement ledger</SectionLabel>
        <p className="mt-0.5" style={{ fontSize: '11.5px', color: 'var(--ink-400)' }}>
          Append-only. Every GRN, dispersal, adjustment, and return is recorded here.
        </p>
      </div>

      <WarmTable
        headers={['When', 'Item', 'Type', 'Delta', 'Stock after', 'Notes']}
        cols="grid-cols-[140px_minmax(200px,1.5fr)_130px_110px_110px_minmax(160px,1.2fr)]"
        aligns={['left', 'left', 'left', 'right', 'right', 'left']}
        loading={movements.isLoading}
        empty={!movements.isLoading && !movements.data?.length}
        emptyLabel="No movements recorded yet."
      >
        {(movements.data ?? []).map(mv => {
          const tint = movementTint(mv.movement_type)
          const delta = Number(mv.quantity_delta)
          const positive = delta >= 0
          return (
            <WarmRow
              key={mv.id}
              cols="grid-cols-[140px_minmax(200px,1.5fr)_130px_110px_110px_minmax(160px,1.2fr)]"
            >
              <span
                style={{
                  fontFamily: 'var(--font-mono)',
                  fontSize: '11.5px',
                  color: 'var(--ink-500)',
                  letterSpacing: '0.02em',
                  whiteSpace: 'nowrap',
                }}
              >
                {safeFormat(mv.created_at, 'd MMM · HH:mm')}
              </span>
              <span
                className="truncate"
                style={{
                  fontSize: '13px',
                  fontWeight: 500,
                  color: 'var(--ink-900)',
                  letterSpacing: '-0.005em',
                }}
              >
                {mv.item_name}
              </span>
              <span
                className="inline-flex items-center px-2 py-0.5 rounded-full self-center"
                style={{
                  background: tint.bg,
                  color: tint.color,
                  fontSize: '10px',
                  fontWeight: 600,
                  letterSpacing: '0.1em',
                  textTransform: 'uppercase',
                  width: 'fit-content',
                }}
              >
                {mv.movement_type}
              </span>
              <span
                className="text-right inline-flex items-center justify-end gap-1"
                style={{
                  fontFamily: 'var(--font-mono)',
                  fontSize: '13px',
                  fontWeight: 600,
                  color: positive ? 'var(--mon-700)' : 'var(--kumkum-700)',
                  letterSpacing: '0.02em',
                }}
              >
                {positive ? <TrendingUp size={11} /> : <TrendingDown size={11} />}
                {positive ? '+' : ''}{fmtQty(delta)}
              </span>
              <span
                className="text-right"
                style={{
                  fontFamily: 'var(--font-mono)',
                  fontSize: '12.5px',
                  color: 'var(--ink-700)',
                  letterSpacing: '0.02em',
                }}
              >
                {fmtQty(mv.stock_after)}
              </span>
              <span
                className="truncate"
                style={{
                  fontSize: '12px',
                  color: mv.notes ? 'var(--ink-600)' : 'var(--ink-300)',
                  letterSpacing: '-0.005em',
                }}
              >
                {mv.notes ?? '—'}
              </span>
            </WarmRow>
          )
        })}
      </WarmTable>
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Warm table + row primitives
// ═══════════════════════════════════════════════════════════════════════════

function WarmTable({
  headers, cols, aligns, loading, empty, emptyLabel, children,
}: {
  headers: string[]
  cols: string
  aligns: ('left' | 'center' | 'right')[]
  loading?: boolean
  empty?: boolean
  emptyLabel?: string
  children: React.ReactNode
}) {
  return (
    <section
      className="rounded-2xl overflow-hidden"
      style={{
        background: 'white',
        border: '1px solid var(--linen-300)',
        boxShadow: 'var(--shadow-sm)',
      }}
    >
      {/* Header */}
      <div
        className={cn('hidden md:grid gap-3 px-4 py-3', cols)}
        style={{
          background: 'var(--linen-50)',
          borderBottom: '1px solid var(--linen-200)',
        }}
      >
        {headers.map((h, i) => (
          <div
            key={i}
            className={cn(
              aligns[i] === 'right' && 'text-right',
              aligns[i] === 'center' && 'text-center',
            )}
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

      {/* Body */}
      {loading ? (
        <div
          className="flex items-center justify-center gap-2 py-14"
          style={{ color: 'var(--ink-400)', fontSize: '13px' }}
        >
          <Loader2 size={14} className="animate-spin" />
          Loading…
        </div>
      ) : empty ? (
        <div
          className="py-14 text-center"
          style={{ color: 'var(--ink-400)', fontSize: '13px', fontStyle: 'italic' }}
        >
          {emptyLabel ?? 'No records yet.'}
        </div>
      ) : (
        <div className="divide-y" style={{ ['--tw-divide-opacity' as any]: 1 }}>
          {children}
        </div>
      )}
    </section>
  )
}

function WarmRow({
  cols, tinted, tintColor, children,
}: {
  cols: string
  tinted?: boolean
  tintColor?: string
  children: React.ReactNode
}) {
  return (
    <div
      className={cn(
        'hidden md:grid gap-3 px-4 py-3 items-center transition-colors duration-decisive',
        cols,
      )}
      style={{
        background: tinted ? tintColor : 'white',
        borderBottom: '1px solid var(--linen-200)',
      }}
      onMouseEnter={(e) => {
        if (!tinted) e.currentTarget.style.background = 'var(--linen-50)'
      }}
      onMouseLeave={(e) => {
        e.currentTarget.style.background = tinted ? (tintColor ?? 'white') : 'white'
      }}
    >
      {children}
    </div>
  )
}

function Pill({
  label, bg, text, border, dot,
}: {
  label: string
  bg: string
  text: string
  border: string
  dot: string
}) {
  return (
    <span
      className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full"
      style={{
        background: bg,
        color: text,
        border: `1px solid ${border}`,
        fontSize: '10px',
        fontWeight: 500,
        letterSpacing: '0.06em',
        textTransform: 'uppercase',
        width: 'fit-content',
      }}
    >
      <span
        className="w-1 h-1 rounded-full"
        style={{ background: dot }}
      />
      {label.toLowerCase()}
    </span>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Item dialog
// ═══════════════════════════════════════════════════════════════════════════

function ItemDialog({
  open, onClose, form, setForm, onSubmit, pending,
}: {
  open: boolean
  onClose: () => void
  form: { name: string; sku: string; unit: string; reorder_level: string; unit_cost: string; supplier_contact: string; notes: string }
  setForm: (updater: (f: any) => any) => void
  onSubmit: () => void
  pending: boolean
}) {
  return (
    <Dialog open={open} onOpenChange={onClose}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle
            style={{
              fontFamily: 'var(--font-display)',
              fontSize: '22px',
              fontWeight: 400,
              color: 'var(--ink-900)',
              letterSpacing: '-0.015em',
            }}
          >
            Add inventory item
          </DialogTitle>
        </DialogHeader>

        <div className="grid gap-4 py-2">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <FieldLabel required>Name</FieldLabel>
              <DialogInput
                value={form.name}
                onChange={(v) => setForm((f: any) => ({ ...f, name: v }))}
                placeholder="Botulinum Toxin A"
              />
            </div>
            <div>
              <FieldLabel required>SKU</FieldLabel>
              <DialogInput
                value={form.sku}
                onChange={(v) => setForm((f: any) => ({ ...f, sku: v.toUpperCase() }))}
                placeholder="BTXA-100U"
                mono
              />
            </div>
          </div>

          <div className="grid grid-cols-3 gap-3">
            <div>
              <FieldLabel required>Unit</FieldLabel>
              <DialogInput
                value={form.unit}
                onChange={(v) => setForm((f: any) => ({ ...f, unit: v }))}
                placeholder="vial / ml / units"
              />
            </div>
            <div>
              <FieldLabel>Reorder at</FieldLabel>
              <DialogInput
                type="number"
                value={form.reorder_level}
                onChange={(v) => setForm((f: any) => ({ ...f, reorder_level: v }))}
                mono
              />
            </div>
            <div>
              <FieldLabel>Unit cost (₹)</FieldLabel>
              <DialogInput
                type="number"
                value={form.unit_cost}
                onChange={(v) => setForm((f: any) => ({ ...f, unit_cost: v }))}
                mono
                prefix="₹"
              />
            </div>
          </div>

          <div>
            <FieldLabel>Supplier contact</FieldLabel>
            <DialogInput
              value={form.supplier_contact}
              onChange={(v) => setForm((f: any) => ({ ...f, supplier_contact: v }))}
              placeholder="Supplier name / phone"
            />
          </div>
        </div>

        <DialogFooter>
          <DialogGhostBtn onClick={onClose}>Cancel</DialogGhostBtn>
          <DialogPrimaryBtn
            onClick={onSubmit}
            disabled={!form.name || !form.sku || pending}
            loading={pending}
          >
            Create item
          </DialogPrimaryBtn>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  GRN dialog
// ═══════════════════════════════════════════════════════════════════════════

function GrnDialog({
  open, onClose, form, setForm, lines, setLines, itemOptions, onSubmit, pending,
}: {
  open: boolean
  onClose: () => void
  form: { supplier_name: string; supplier_invoice_no: string; received_date: string; notes: string }
  setForm: (updater: (f: any) => any) => void
  lines: { item_id: string; qty: string; cost: string; batch: string; expiry: string }[]
  setLines: (updater: (l: any[]) => any[]) => void
  itemOptions: Item[]
  onSubmit: () => void
  pending: boolean
}) {
  const canSubmit = !!form.supplier_name && lines.some(l => l.item_id && l.qty && l.cost)
  const totalValue = lines.reduce((s, l) => s + (Number(l.qty) || 0) * (Number(l.cost) || 0), 0)

  return (
    <Dialog open={open} onOpenChange={onClose}>
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle
            style={{
              fontFamily: 'var(--font-display)',
              fontSize: '22px',
              fontWeight: 400,
              color: 'var(--ink-900)',
              letterSpacing: '-0.015em',
            }}
          >
            Receive stock (GRN)
          </DialogTitle>
          <p
            className="mt-1"
            style={{ fontSize: '12.5px', color: 'var(--ink-500)' }}
          >
            Stock levels and movement ledger update immediately on save.
          </p>
        </DialogHeader>

        <div className="grid gap-4 py-2">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <FieldLabel required>Supplier</FieldLabel>
              <DialogInput
                value={form.supplier_name}
                onChange={(v) => setForm((f: any) => ({ ...f, supplier_name: v }))}
                placeholder="Supplier name"
              />
            </div>
            <div>
              <FieldLabel>Invoice #</FieldLabel>
              <DialogInput
                value={form.supplier_invoice_no}
                onChange={(v) => setForm((f: any) => ({ ...f, supplier_invoice_no: v }))}
                placeholder="Supplier invoice no."
              />
            </div>
          </div>
          <div className="max-w-[220px]">
            <FieldLabel required>Received date</FieldLabel>
            <DialogInput
              type="date"
              value={form.received_date}
              onChange={(v) => setForm((f: any) => ({ ...f, received_date: v }))}
              mono
            />
          </div>

          {/* Line items */}
          <div>
            <div className="flex items-center justify-between mb-2">
              <SectionLabel>Line items</SectionLabel>
              <span
                style={{
                  fontFamily: 'var(--font-mono)',
                  fontSize: '12px',
                  fontWeight: 500,
                  color: 'var(--ink-700)',
                  letterSpacing: '0.02em',
                }}
              >
                Total · {fmtRupees(totalValue)}
              </span>
            </div>

            <div
              className="rounded-xl overflow-hidden"
              style={{
                background: 'white',
                border: '1px solid var(--linen-300)',
              }}
            >
              <div
                className="grid grid-cols-[1fr_70px_80px_90px_100px_32px] gap-1.5 px-3 py-2"
                style={{
                  background: 'var(--linen-50)',
                  borderBottom: '1px solid var(--linen-200)',
                }}
              >
                {['Item', 'Qty', 'Cost', 'Batch', 'Expiry', ''].map((c, i) => (
                  <span
                    key={i}
                    style={{
                      fontSize: '9.5px',
                      fontWeight: 600,
                      letterSpacing: '0.14em',
                      textTransform: 'uppercase',
                      color: 'var(--ink-400)',
                      fontFamily: 'var(--font-mono)',
                    }}
                  >
                    {c}
                  </span>
                ))}
              </div>

              {lines.map((line, i) => (
                <div
                  key={i}
                  className="grid grid-cols-[1fr_70px_80px_90px_100px_32px] gap-1.5 px-3 py-2 items-center"
                  style={{ borderBottom: i < lines.length - 1 ? '1px solid var(--linen-200)' : 'none' }}
                >
                  <LineSelect
                    value={line.item_id}
                    onChange={(v) => { const l = [...lines]; l[i] = { ...l[i], item_id: v }; setLines(() => l) }}
                    options={itemOptions.map(it => ({ value: it.id, label: it.name }))}
                  />
                  <LineInput
                    type="number"
                    value={line.qty}
                    onChange={(v) => { const l = [...lines]; l[i] = { ...l[i], qty: v }; setLines(() => l) }}
                    align="right"
                    mono
                  />
                  <LineInput
                    type="number"
                    value={line.cost}
                    onChange={(v) => { const l = [...lines]; l[i] = { ...l[i], cost: v }; setLines(() => l) }}
                    align="right"
                    mono
                  />
                  <LineInput
                    value={line.batch}
                    onChange={(v) => { const l = [...lines]; l[i] = { ...l[i], batch: v }; setLines(() => l) }}
                    placeholder="Batch"
                    mono
                  />
                  <LineInput
                    type="date"
                    value={line.expiry}
                    onChange={(v) => { const l = [...lines]; l[i] = { ...l[i], expiry: v }; setLines(() => l) }}
                    mono
                  />
                  <button
                    type="button"
                    onClick={() => setLines((l: any[]) => l.filter((_, j) => j !== i))}
                    className="w-7 h-7 rounded-full flex items-center justify-center transition-colors duration-decisive"
                    style={{ color: 'var(--ink-400)' }}
                    onMouseEnter={(e) => {
                      e.currentTarget.style.background = 'var(--kumkum-50)'
                      e.currentTarget.style.color = 'var(--kumkum-600)'
                    }}
                    onMouseLeave={(e) => {
                      e.currentTarget.style.background = 'transparent'
                      e.currentTarget.style.color = 'var(--ink-400)'
                    }}
                  >
                    <X size={13} />
                  </button>
                </div>
              ))}
            </div>

            <button
              type="button"
              onClick={() => setLines((l: any[]) => [...l, { item_id: '', qty: '', cost: '', batch: '', expiry: '' }])}
              className="mt-2 inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-[11.5px] transition-colors duration-decisive"
              style={{
                background: 'transparent',
                color: 'var(--ink-600)',
                fontWeight: 500,
                letterSpacing: '-0.005em',
              }}
              onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-100)' }}
              onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent' }}
            >
              <Plus size={11} />
              Add line
            </button>
          </div>
        </div>

        <DialogFooter>
          <DialogGhostBtn onClick={onClose}>Cancel</DialogGhostBtn>
          <DialogPrimaryBtn
            onClick={onSubmit}
            disabled={!canSubmit || pending}
            loading={pending}
          >
            Create GRN
          </DialogPrimaryBtn>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  PO dialog
// ═══════════════════════════════════════════════════════════════════════════

function PoDialog({
  open, onClose, form, setForm, lines, setLines, itemOptions, onSubmit, pending,
}: {
  open: boolean
  onClose: () => void
  form: { supplier_name: string; expected_date: string; notes: string }
  setForm: (updater: (f: any) => any) => void
  lines: { item_id: string; qty: string; cost: string }[]
  setLines: (updater: (l: any[]) => any[]) => void
  itemOptions: Item[]
  onSubmit: () => void
  pending: boolean
}) {
  const canSubmit = !!form.supplier_name && lines.some(l => l.item_id && l.qty && l.cost)
  const totalValue = lines.reduce((s, l) => s + (Number(l.qty) || 0) * (Number(l.cost) || 0), 0)

  return (
    <Dialog open={open} onOpenChange={onClose}>
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle
            style={{
              fontFamily: 'var(--font-display)',
              fontSize: '22px',
              fontWeight: 400,
              color: 'var(--ink-900)',
              letterSpacing: '-0.015em',
            }}
          >
            Create purchase order
          </DialogTitle>
          <p
            className="mt-1"
            style={{ fontSize: '12.5px', color: 'var(--ink-500)' }}
          >
            POs start as drafts. Mark Sent once confirmed with the supplier.
          </p>
        </DialogHeader>

        <div className="grid gap-4 py-2">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <FieldLabel required>Supplier</FieldLabel>
              <DialogInput
                value={form.supplier_name}
                onChange={(v) => setForm((f: any) => ({ ...f, supplier_name: v }))}
                placeholder="Supplier name"
              />
            </div>
            <div>
              <FieldLabel>Expected delivery</FieldLabel>
              <DialogInput
                type="date"
                value={form.expected_date}
                onChange={(v) => setForm((f: any) => ({ ...f, expected_date: v }))}
                mono
              />
            </div>
          </div>

          <div>
            <div className="flex items-center justify-between mb-2">
              <SectionLabel>Line items</SectionLabel>
              <span
                style={{
                  fontFamily: 'var(--font-mono)',
                  fontSize: '12px',
                  fontWeight: 500,
                  color: 'var(--ink-700)',
                  letterSpacing: '0.02em',
                }}
              >
                Total · {fmtRupees(totalValue)}
              </span>
            </div>

            <div
              className="rounded-xl overflow-hidden"
              style={{
                background: 'white',
                border: '1px solid var(--linen-300)',
              }}
            >
              <div
                className="grid grid-cols-[1fr_90px_90px_32px] gap-1.5 px-3 py-2"
                style={{
                  background: 'var(--linen-50)',
                  borderBottom: '1px solid var(--linen-200)',
                }}
              >
                {['Item', 'Qty', 'Unit cost', ''].map((c, i) => (
                  <span
                    key={i}
                    style={{
                      fontSize: '9.5px',
                      fontWeight: 600,
                      letterSpacing: '0.14em',
                      textTransform: 'uppercase',
                      color: 'var(--ink-400)',
                      fontFamily: 'var(--font-mono)',
                    }}
                  >
                    {c}
                  </span>
                ))}
              </div>

              {lines.map((line, i) => (
                <div
                  key={i}
                  className="grid grid-cols-[1fr_90px_90px_32px] gap-1.5 px-3 py-2 items-center"
                  style={{ borderBottom: i < lines.length - 1 ? '1px solid var(--linen-200)' : 'none' }}
                >
                  <LineSelect
                    value={line.item_id}
                    onChange={(v) => { const l = [...lines]; l[i] = { ...l[i], item_id: v }; setLines(() => l) }}
                    options={itemOptions.map(it => ({ value: it.id, label: it.name }))}
                  />
                  <LineInput
                    type="number"
                    value={line.qty}
                    onChange={(v) => { const l = [...lines]; l[i] = { ...l[i], qty: v }; setLines(() => l) }}
                    align="right"
                    mono
                  />
                  <LineInput
                    type="number"
                    value={line.cost}
                    onChange={(v) => { const l = [...lines]; l[i] = { ...l[i], cost: v }; setLines(() => l) }}
                    align="right"
                    mono
                  />
                  <button
                    type="button"
                    onClick={() => setLines((l: any[]) => l.filter((_, j) => j !== i))}
                    className="w-7 h-7 rounded-full flex items-center justify-center transition-colors duration-decisive"
                    style={{ color: 'var(--ink-400)' }}
                    onMouseEnter={(e) => {
                      e.currentTarget.style.background = 'var(--kumkum-50)'
                      e.currentTarget.style.color = 'var(--kumkum-600)'
                    }}
                    onMouseLeave={(e) => {
                      e.currentTarget.style.background = 'transparent'
                      e.currentTarget.style.color = 'var(--ink-400)'
                    }}
                  >
                    <X size={13} />
                  </button>
                </div>
              ))}
            </div>

            <button
              type="button"
              onClick={() => setLines((l: any[]) => [...l, { item_id: '', qty: '', cost: '' }])}
              className="mt-2 inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-[11.5px] transition-colors duration-decisive"
              style={{
                background: 'transparent',
                color: 'var(--ink-600)',
                fontWeight: 500,
                letterSpacing: '-0.005em',
              }}
              onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-100)' }}
              onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent' }}
            >
              <Plus size={11} />
              Add line
            </button>
          </div>
        </div>

        <DialogFooter>
          <DialogGhostBtn onClick={onClose}>Cancel</DialogGhostBtn>
          <DialogPrimaryBtn
            onClick={onSubmit}
            disabled={!canSubmit || pending}
            loading={pending}
          >
            Create PO
          </DialogPrimaryBtn>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Dialog primitives
// ═══════════════════════════════════════════════════════════════════════════

function FieldLabel({
  children, required,
}: {
  children: React.ReactNode
  required?: boolean
}) {
  return (
    <label
      className="block mb-1.5"
      style={{
        fontSize: '10.5px',
        fontWeight: 600,
        letterSpacing: '0.12em',
        color: 'var(--ink-500)',
        textTransform: 'uppercase',
      }}
    >
      {children}
      {required && (
        <span className="ml-1" style={{ color: 'var(--kumkum-600)' }}>*</span>
      )}
    </label>
  )
}

function SectionLabel({ children }: { children: React.ReactNode }) {
  return (
    <p
      style={{
        fontSize: '10.5px',
        fontWeight: 600,
        letterSpacing: '0.14em',
        color: 'var(--ink-500)',
        textTransform: 'uppercase',
      }}
    >
      {children}
    </p>
  )
}

function DialogInput({
  value, onChange, placeholder, type = 'text', mono, prefix,
}: {
  value: string
  onChange: (v: string) => void
  placeholder?: string
  type?: string
  mono?: boolean
  prefix?: string
}) {
  return (
    <div className="relative">
      {prefix && (
        <span
          className="absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
          style={{ fontSize: '12px', color: 'var(--ink-400)' }}
        >
          {prefix}
        </span>
      )}
      <input
        value={value}
        onChange={e => onChange(e.target.value)}
        placeholder={placeholder}
        type={type}
        className="w-full rounded-lg px-3 py-2 text-[13px] transition-shadow duration-considered"
        style={{
          background: 'white',
          border: '1px solid var(--linen-300)',
          color: 'var(--ink-900)',
          letterSpacing: mono ? '0.02em' : '-0.005em',
          fontFamily: mono ? 'var(--font-mono)' : 'var(--font-sans)',
          paddingLeft: prefix ? 24 : undefined,
        }}
        onFocus={focusRing}
        onBlur={blurRing}
      />
    </div>
  )
}

function LineInput({
  value, onChange, placeholder, type = 'text', align = 'left', mono,
}: {
  value: string
  onChange: (v: string) => void
  placeholder?: string
  type?: string
  align?: 'left' | 'center' | 'right'
  mono?: boolean
}) {
  return (
    <input
      value={value}
      onChange={e => onChange(e.target.value)}
      placeholder={placeholder}
      type={type}
      className="w-full rounded-md px-2 py-1.5 text-[12px] transition-shadow duration-considered"
      style={{
        background: 'white',
        border: '1px solid var(--linen-300)',
        color: 'var(--ink-900)',
        textAlign: align,
        fontFamily: mono ? 'var(--font-mono)' : 'var(--font-sans)',
        letterSpacing: mono ? '0.02em' : '-0.005em',
      }}
      onFocus={focusRing}
      onBlur={blurRing}
    />
  )
}

function LineSelect({
  value, onChange, options,
}: {
  value: string
  onChange: (v: string) => void
  options: { value: string; label: string }[]
}) {
  return (
    <select
      value={value}
      onChange={e => onChange(e.target.value)}
      className="w-full rounded-md px-2 py-1.5 text-[12px] cursor-pointer transition-shadow duration-considered"
      style={{
        background: 'white',
        border: '1px solid var(--linen-300)',
        color: value ? 'var(--ink-900)' : 'var(--ink-400)',
        letterSpacing: '-0.005em',
      }}
      onFocus={focusRing}
      onBlur={blurRing}
    >
      <option value="">— select item —</option>
      {options.map(o => (
        <option key={o.value} value={o.value}>{o.label}</option>
      ))}
    </select>
  )
}

function DialogGhostBtn({
  onClick, children,
}: {
  onClick: () => void
  children: React.ReactNode
}) {
  return (
    <button
      onClick={onClick}
      className="inline-flex items-center rounded-full px-4 py-2 text-[12.5px] transition-colors duration-decisive"
      style={{
        background: 'white',
        border: '1px solid var(--linen-300)',
        color: 'var(--ink-700)',
        fontWeight: 500,
        letterSpacing: '-0.005em',
      }}
      onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-100)' }}
      onMouseLeave={(e) => { e.currentTarget.style.background = 'white' }}
    >
      {children}
    </button>
  )
}

function DialogPrimaryBtn({
  onClick, disabled, loading, children,
}: {
  onClick: () => void
  disabled?: boolean
  loading?: boolean
  children: React.ReactNode
}) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      className="inline-flex items-center gap-2 rounded-full px-4 py-2 text-[12.5px] font-medium transition-all duration-considered ease-considered active:scale-[.98] disabled:opacity-50 disabled:cursor-not-allowed"
      style={{
        background: 'var(--mon-800)',
        color: 'var(--linen-50)',
        boxShadow: '0 1px 2px rgba(11,24,17,0.3)',
        letterSpacing: '-0.005em',
      }}
    >
      {loading && <Loader2 size={12} className="animate-spin" />}
      {children}
    </button>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Focus ring helpers
// ═══════════════════════════════════════════════════════════════════════════

function focusRing(e: React.FocusEvent<HTMLInputElement | HTMLSelectElement>) {
  e.currentTarget.style.borderColor = 'var(--mon-500)'
  e.currentTarget.style.boxShadow = '0 0 0 3px rgba(46,79,61,0.14)'
}

function blurRing(e: React.FocusEvent<HTMLInputElement | HTMLSelectElement>) {
  e.currentTarget.style.borderColor = 'var(--linen-300)'
  e.currentTarget.style.boxShadow = 'none'
}
