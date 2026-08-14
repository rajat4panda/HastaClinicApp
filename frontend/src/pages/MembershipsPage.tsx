/**
 * HASTA — Memberships · S9-10
 *
 * Admin-facing plan catalogue. Super admins see all plans for their
 * branch, can create new plans, edit existing names/descriptions,
 * and soft-deactivate plans no longer for sale.
 *
 * Per-patient subscription view lives on PatientDetailPage; this
 * page is the *template* side of the system.
 *
 *   ┌──────────────────────────────────────────────────────────────┐
 *   │ Header: title + "New plan" CTA                                │
 *   ├──────────────────────────────────────────────────────────────┤
 *   │ Tab strip: Active | Inactive                                  │
 *   ├──────────────────────────────────────────────────────────────┤
 *   │ Plan cards (grid):                                            │
 *   │   name + price + billing cycle                                │
 *   │   description                                                 │
 *   │   entitlements list (service × units)                         │
 *   │   "Deactivate" button (super_admin only)                      │
 *   └──────────────────────────────────────────────────────────────┘
 *
 * Hooks:
 *   useMembershipPlans()         catalogue
 *   useCreatePlan()              new plan
 *   useDeactivatePlan(id)        soft delete
 */
import { useState, useMemo } from 'react'
import { Plus, Crown, Calendar, Package, Loader2, X, Search, Trash2 } from 'lucide-react'
import { useQuery } from '@tanstack/react-query'

import api from '@/lib/axios'
import {
  useMembershipPlans,
  useCreatePlan,
  useDeactivatePlan,
  type MembershipPlan,
  type BillingCycle,
} from '@/hooks/useMemberships'
import { useAuthStore, selectActiveBranch } from '@/stores/authStore'
import { toast } from '@/hooks/use-toast'
import { useDebounce } from '@/hooks/useDebounce'


// ── Format helpers ──────────────────────────────────────────────────────────

const CYCLE_LABEL: Record<BillingCycle, string> = {
  MONTHLY:   'Monthly',
  QUARTERLY: 'Quarterly',
  ANNUAL:    'Annual',
}

function fmtINR(value: string | number): string {
  const n = typeof value === 'string' ? parseFloat(value) : value
  if (!Number.isFinite(n)) return '—'
  return `₹${n.toLocaleString('en-IN', { maximumFractionDigits: 0 })}`
}


// ── Main page ───────────────────────────────────────────────────────────────

export default function MembershipsPage() {
  const user = useAuthStore(s => s.user)
  const isSuperAdmin = user?.role === 'SUPER_ADMIN'

  const [showInactive, setShowInactive] = useState(false)
  const [createOpen, setCreateOpen] = useState(false)

  const plansQ = useMembershipPlans(showInactive)
  const deactivate = useDeactivatePlan()

  const handleDeactivate = async (plan: MembershipPlan) => {
    if (!confirm(
      `Deactivate "${plan.name}"? Existing subscriptions continue ` +
      `until expiry; only new sign-ups are blocked.`,
    )) return
    try {
      await deactivate.mutateAsync(plan.id)
      toast({ title: 'Plan deactivated', description: plan.name })
    } catch (e) {
      toast({
        title: 'Failed to deactivate',
        description: (e as Error).message,
        variant: 'destructive',
      })
    }
  }

  return (
    <div className="flex h-full flex-col bg-stone-50">
      {/* Header */}
      <div className="border-b border-stone-200 bg-white px-6 py-4">
        <div className="flex items-end justify-between gap-4">
          <div>
            <div className="font-display font-semibold tracking-tight text-2xl text-stone-900">
              Memberships
            </div>
            <div className="mt-0.5 text-[12px] text-stone-500">
              Treatment-package plans · upfront annual / quarterly · manual renewal
            </div>
          </div>
          {isSuperAdmin && (
            <button
              onClick={() => setCreateOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-md bg-stone-800 px-3 py-1.5 text-[13px] font-medium text-white hover:bg-stone-900"
            >
              <Plus size={14} strokeWidth={1.75} />
              New plan
            </button>
          )}
        </div>

        {/* Filter chips */}
        <div className="mt-4 flex items-center gap-1.5">
          <FilterChip
            active={!showInactive}
            onClick={() => setShowInactive(false)}
            label="Active"
          />
          <FilterChip
            active={showInactive}
            onClick={() => setShowInactive(true)}
            label="Include inactive"
          />
        </div>
      </div>

      {/* Body */}
      <div className="flex-1 overflow-auto p-6">
        {plansQ.isLoading ? (
          <div className="flex h-32 items-center justify-center">
            <Loader2 className="animate-spin text-stone-400" size={20} />
          </div>
        ) : plansQ.isError ? (
          <div className="rounded-md border border-rose-200 bg-rose-50 p-4 text-[13px] text-rose-700">
            Unable to load plans.{' '}
            <button
              onClick={() => plansQ.refetch()}
              className="underline"
            >
              Retry
            </button>
          </div>
        ) : !plansQ.data || plansQ.data.length === 0 ? (
          <EmptyState
            isSuperAdmin={isSuperAdmin}
            onCreate={() => setCreateOpen(true)}
          />
        ) : (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
            {plansQ.data.map(plan => (
              <PlanCard
                key={plan.id}
                plan={plan}
                canDeactivate={isSuperAdmin && plan.is_active}
                onDeactivate={() => handleDeactivate(plan)}
              />
            ))}
          </div>
        )}
      </div>

      {/* Create drawer */}
      {createOpen && (
        <CreatePlanDrawer onClose={() => setCreateOpen(false)} />
      )}
    </div>
  )
}


// ── Filter chip ─────────────────────────────────────────────────────────────

function FilterChip({
  active, onClick, label,
}: {
  active: boolean
  onClick: () => void
  label: string
}) {
  return (
    <button
      onClick={onClick}
      className={
        'px-3 py-1 rounded-full text-[11.5px] transition-all duration-200 ' +
        (active
          ? 'bg-stone-900 text-stone-50 font-medium'
          : 'bg-white text-stone-600 border border-stone-200 hover:bg-stone-50')
      }
    >
      {label}
    </button>
  )
}


// ── Plan card ───────────────────────────────────────────────────────────────

function PlanCard({
  plan, canDeactivate, onDeactivate,
}: {
  plan: MembershipPlan
  canDeactivate: boolean
  onDeactivate: () => void
}) {
  return (
    <div
      className="flex flex-col rounded-lg border bg-white p-5"
      style={{
        borderColor: plan.is_active ? 'var(--linen-300)' : 'var(--linen-200)',
        opacity:     plan.is_active ? 1 : 0.65,
      }}
    >
      {/* Header — name + status */}
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2">
          <Crown size={14} className="text-stone-500" />
          <div
            className="font-display font-semibold tracking-tight text-[18px] text-stone-900 leading-tight"
            style={{ fontWeight: 400 }}
          >
            {plan.name}
          </div>
        </div>
        {!plan.is_active && (
          <span className="rounded-full bg-stone-100 px-2 py-0.5 text-[10px] uppercase tracking-wider text-stone-600">
            Inactive
          </span>
        )}
      </div>

      {/* Description */}
      {plan.description && (
        <p className="mt-2 text-[12.5px] leading-relaxed text-stone-600">
          {plan.description}
        </p>
      )}

      {/* Price + cycle */}
      <div className="mt-4 flex items-baseline gap-2 border-b border-stone-100 pb-3">
        <div
          style={{
            fontFamily: 'var(--font-display)',
            fontSize: '28px',
            fontWeight: 350,
            color: 'var(--ink-900)',
            letterSpacing: '-0.02em',
            lineHeight: 1,
          }}
        >
          {fmtINR(plan.price)}
        </div>
        <div className="flex items-center gap-1 text-[11.5px] text-stone-500">
          <Calendar size={12} />
          {CYCLE_LABEL[plan.billing_cycle]} · {plan.tenure_months} mo
        </div>
      </div>

      {/* Entitlements */}
      <div className="mt-3 flex-1">
        <div className="text-[10.5px] uppercase tracking-wider text-stone-500">
          Includes
        </div>
        {plan.entitlements.length === 0 ? (
          <div className="mt-1 text-[12px] text-stone-500 italic">
            No service entitlements
          </div>
        ) : (
          <ul className="mt-1.5 space-y-1">
            {plan.entitlements.map(e => (
              <li key={e.id} className="flex items-center gap-2 text-[12.5px]">
                <Package size={11} className="text-stone-400" />
                <span className="text-stone-700">
                  {e.unlimited
                    ? 'Unlimited'
                    : `${e.units_per_cycle} ×`}{' '}
                  <span className="text-stone-500">
                    {e.service_name ?? `service ${e.service_id.slice(0, 8)}`}
                  </span>
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>

      {/* Footer */}
      {canDeactivate && (
        <div className="mt-4 border-t border-stone-100 pt-3">
          <button
            onClick={onDeactivate}
            className="text-[11.5px] text-stone-500 underline hover:text-stone-800"
          >
            Deactivate plan
          </button>
        </div>
      )}
    </div>
  )
}


// ── Empty state ─────────────────────────────────────────────────────────────

function EmptyState({
  isSuperAdmin, onCreate,
}: {
  isSuperAdmin: boolean
  onCreate: () => void
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-lg border border-dashed border-stone-300 bg-white p-12 text-center">
      <Crown size={28} className="text-stone-300" />
      <div className="mt-3 font-display font-semibold tracking-tight text-[18px] text-stone-700">
        No plans yet
      </div>
      <p className="mt-1 max-w-sm text-[12.5px] text-stone-500">
        Memberships bundle services for a tenure — e.g. "Glow Annual:
        12 facials + 4 peels for ₹24,000". Patients subscribe upfront
        and redeem at POS.
      </p>
      {isSuperAdmin && (
        <button
          onClick={onCreate}
          className="mt-4 inline-flex items-center gap-1.5 rounded-md bg-stone-800 px-3 py-1.5 text-[13px] font-medium text-white hover:bg-stone-900"
        >
          <Plus size={14} />
          Create first plan
        </button>
      )}
    </div>
  )
}


// ── Create plan drawer ──────────────────────────────────────────────────────


/**
 * Working state for one row of the entitlement table inside the drawer.
 * Keeps service name alongside id so the editor can show what was picked
 * before the payload converts to the API shape.
 */
interface DraftEntitlement {
  service_id:      string
  service_name:    string
  units_per_cycle: number
  unlimited:       boolean
}

interface ServiceRow {
  id:    string
  name:  string
  price?: string | number
}


function CreatePlanDrawer({ onClose }: { onClose: () => void }) {
  const createPlan = useCreatePlan()
  const [name,        setName]        = useState('')
  const [description, setDescription] = useState('')
  const [price,       setPrice]       = useState('')
  const [cycle,       setCycle]       = useState<BillingCycle>('ANNUAL')
  const [tenure,      setTenure]      = useState('12')
  const [entitlements, setEntitlements] = useState<DraftEntitlement[]>([])

  const addEntitlement = (svc: ServiceRow) => {
    if (entitlements.some(e => e.service_id === svc.id)) {
      toast({
        title: 'Already added',
        description: 'This service is already on the plan — adjust its units row instead.',
      })
      return
    }
    setEntitlements(prev => [
      ...prev,
      {
        service_id:      svc.id,
        service_name:    svc.name,
        units_per_cycle: 1,
        unlimited:       false,
      },
    ])
  }

  const updateEntitlement = (idx: number, patch: Partial<DraftEntitlement>) => {
    setEntitlements(prev => prev.map((e, i) => i === idx ? { ...e, ...patch } : e))
  }

  const removeEntitlement = (idx: number) => {
    setEntitlements(prev => prev.filter((_, i) => i !== idx))
  }

  const submit = async () => {
    const priceNum  = parseFloat(price)
    const tenureNum = parseInt(tenure, 10)
    if (!name.trim() || !Number.isFinite(priceNum) || priceNum <= 0
        || !Number.isFinite(tenureNum) || tenureNum < 1) {
      toast({
        title: 'Check the form',
        description: 'Name, price > 0 and tenure ≥ 1 are required.',
        variant: 'destructive',
      })
      return
    }
    // Server-side validation will reject zero-units non-unlimited rows,
    // but surface the message early to save a round-trip.
    const invalidRow = entitlements.find(
      e => !e.unlimited && (!Number.isFinite(e.units_per_cycle) || e.units_per_cycle <= 0),
    )
    if (invalidRow) {
      toast({
        title: 'Check entitlements',
        description: `${invalidRow.service_name} has zero units — set it to unlimited or give it a positive count.`,
        variant: 'destructive',
      })
      return
    }
    try {
      await createPlan.mutateAsync({
        name:          name.trim(),
        description:   description.trim() || undefined,
        price:         priceNum,
        billing_cycle: cycle,
        tenure_months: tenureNum,
        entitlements:  entitlements.map(e => ({
          service_id:      e.service_id,
          units_per_cycle: e.unlimited ? 0 : e.units_per_cycle,
          unlimited:       e.unlimited,
        })),
      })
      toast({ title: 'Plan created', description: name })
      onClose()
    } catch (e) {
      toast({
        title: 'Failed to create plan',
        description: (e as Error).message,
        variant: 'destructive',
      })
    }
  }

  return (
    <div className="fixed inset-0 z-40 flex">
      {/* Backdrop */}
      <div
        className="flex-1 bg-stone-900/30 backdrop-blur-sm"
        onClick={onClose}
      />
      {/* Drawer — wider to accommodate the entitlement table */}
      <div className="w-full max-w-lg bg-white shadow-xl flex flex-col">
        <div className="flex items-center justify-between border-b border-stone-200 px-6 py-4">
          <div className="font-display font-semibold tracking-tight text-xl text-stone-900">
            New membership plan
          </div>
          <button
            onClick={onClose}
            className="rounded-md p-1 text-stone-500 hover:bg-stone-100"
          >
            <X size={16} />
          </button>
        </div>

        <div className="flex-1 space-y-4 overflow-auto p-6">
          <Field label="Plan name">
            <input
              value={name}
              onChange={e => setName(e.target.value)}
              placeholder="Glow Annual"
              className="w-full rounded-md border border-stone-300 px-3 py-2 text-[13px]"
              autoFocus
            />
          </Field>

          <Field label="Description">
            <textarea
              value={description}
              onChange={e => setDescription(e.target.value)}
              placeholder="12 facials + 4 peels over 12 months"
              rows={2}
              className="w-full rounded-md border border-stone-300 px-3 py-2 text-[13px]"
            />
          </Field>

          <div className="grid grid-cols-2 gap-3">
            <Field label="Price (₹)">
              <input
                type="number"
                value={price}
                onChange={e => setPrice(e.target.value)}
                placeholder="24000"
                className="w-full rounded-md border border-stone-300 px-3 py-2 text-[13px]"
              />
            </Field>
            <Field label="Tenure (months)">
              <input
                type="number"
                value={tenure}
                onChange={e => setTenure(e.target.value)}
                placeholder="12"
                min={1}
                max={60}
                className="w-full rounded-md border border-stone-300 px-3 py-2 text-[13px]"
              />
            </Field>
          </div>

          <Field label="Billing cycle">
            <select
              value={cycle}
              onChange={e => setCycle(e.target.value as BillingCycle)}
              className="w-full rounded-md border border-stone-300 px-3 py-2 text-[13px]"
            >
              <option value="MONTHLY">Monthly</option>
              <option value="QUARTERLY">Quarterly</option>
              <option value="ANNUAL">Annual</option>
            </select>
          </Field>

          {/* ── Entitlement editor (S10-06) ─────────────────────────── */}
          <div>
            <div className="mb-1 flex items-baseline justify-between">
              <div className="text-[11px] uppercase tracking-wider text-stone-500">
                Includes
              </div>
              <div className="text-[11px] text-stone-400">
                {entitlements.length === 0
                  ? 'Pick services below'
                  : `${entitlements.length} service${entitlements.length === 1 ? '' : 's'}`}
              </div>
            </div>

            {/* Existing rows */}
            {entitlements.length > 0 && (
              <ul className="mb-2 space-y-1.5">
                {entitlements.map((e, idx) => (
                  <li
                    key={e.service_id}
                    className="flex items-center gap-2 rounded-md border border-stone-200 bg-stone-50 px-2.5 py-2"
                  >
                    <Package size={12} className="shrink-0 text-stone-500" />
                    <div className="flex-1 min-w-0 text-[12.5px] text-stone-800 truncate">
                      {e.service_name}
                    </div>

                    {/* Units OR Unlimited */}
                    {e.unlimited ? (
                      <span className="px-2 py-0.5 rounded text-[10.5px] font-medium uppercase tracking-wider bg-stone-200 text-stone-700">
                        Unlimited
                      </span>
                    ) : (
                      <input
                        type="number"
                        min={1}
                        max={1000}
                        value={e.units_per_cycle}
                        onChange={ev => updateEntitlement(idx, {
                          units_per_cycle: parseInt(ev.target.value, 10) || 0,
                        })}
                        className="w-14 rounded border border-stone-300 px-2 py-1 text-[12px] text-center"
                      />
                    )}

                    <label className="flex items-center gap-1 text-[11px] text-stone-600 cursor-pointer select-none">
                      <input
                        type="checkbox"
                        checked={e.unlimited}
                        onChange={ev => updateEntitlement(idx, {
                          unlimited: ev.target.checked,
                        })}
                      />
                      ∞
                    </label>

                    <button
                      onClick={() => removeEntitlement(idx)}
                      className="p-1 rounded text-stone-400 hover:text-rose-700 hover:bg-rose-50"
                      aria-label="Remove entitlement"
                    >
                      <Trash2 size={13} />
                    </button>
                  </li>
                ))}
              </ul>
            )}

            {/* Service picker */}
            <ServicePicker
              alreadyAdded={entitlements.map(e => e.service_id)}
              onPick={addEntitlement}
            />
          </div>
        </div>

        <div className="border-t border-stone-200 px-6 py-4 flex items-center gap-3">
          <button
            onClick={onClose}
            className="rounded-md px-3 py-2 text-[13px] text-stone-600 hover:bg-stone-100"
          >
            Cancel
          </button>
          <button
            onClick={submit}
            disabled={createPlan.isPending}
            className="flex-1 rounded-md bg-stone-800 px-3 py-2 text-[13px] font-medium text-white hover:bg-stone-900 disabled:opacity-60"
          >
            {createPlan.isPending ? 'Creating…' : 'Create plan'}
          </button>
        </div>
      </div>
    </div>
  )
}


// ── Service picker (typeahead) ─────────────────────────────────────────────


function ServicePicker({
  alreadyAdded, onPick,
}: {
  alreadyAdded: string[]
  onPick: (svc: ServiceRow) => void
}) {
  const branchId = useAuthStore(selectActiveBranch)
  const [query, setQuery] = useState('')
  const debounced = useDebounce(query, 250)
  const [open, setOpen] = useState(false)

  // Use the public /customer/services endpoint — it's already cached
  // and read-only, no role check, no extra round-trip needed for staff.
  const servicesQ = useQuery({
    queryKey: ['services-for-plan', branchId, debounced],
    queryFn: async () => {
      if (!branchId) return { items: [] as ServiceRow[] }
      const { data } = await api.get('/customer/services', {
        params: {
          branch_id: branchId,
          search:    debounced || undefined,
          page:      1,
          size:      20,
        },
      })
      return data as { items: ServiceRow[] }
    },
    enabled: !!branchId && open,
    staleTime: 30_000,
  })

  const filtered = useMemo(() => {
    const items = servicesQ.data?.items ?? []
    return items.filter(s => !alreadyAdded.includes(s.id))
  }, [servicesQ.data, alreadyAdded])

  return (
    <div className="relative">
      <div className="flex items-center gap-2 rounded-md border border-dashed border-stone-300 px-2.5 py-2">
        <Search size={13} className="text-stone-400" />
        <input
          value={query}
          onChange={e => setQuery(e.target.value)}
          onFocus={() => setOpen(true)}
          onBlur={() => setTimeout(() => setOpen(false), 120)}
          placeholder="Search services to add…"
          className="flex-1 text-[12.5px] bg-transparent outline-none placeholder-stone-400"
        />
      </div>

      {open && (
        <div className="absolute z-10 left-0 right-0 mt-1 max-h-56 overflow-auto rounded-md border border-stone-200 bg-white shadow-md">
          {servicesQ.isLoading && (
            <div className="px-3 py-2 text-[12px] text-stone-400 flex items-center gap-2">
              <Loader2 size={12} className="animate-spin" />
              Loading services…
            </div>
          )}
          {!servicesQ.isLoading && filtered.length === 0 && (
            <div className="px-3 py-2 text-[12px] text-stone-400 italic">
              {query
                ? `No services match “${query}”`
                : 'No more services to add'}
            </div>
          )}
          {filtered.map(svc => (
            <button
              key={svc.id}
              type="button"
              onMouseDown={(e) => {
                // mousedown fires before the input's onBlur cancels the panel,
                // so the click actually registers
                e.preventDefault()
                onPick(svc)
                setQuery('')
              }}
              className="flex w-full items-center gap-2 px-3 py-2 text-left text-[12.5px] text-stone-800 hover:bg-stone-100"
            >
              <Package size={11} className="text-stone-400" />
              <span className="flex-1 truncate">{svc.name}</span>
              {svc.price !== undefined && (
                <span className="text-[11px] text-stone-400">
                  ₹{Number(svc.price).toLocaleString('en-IN', { maximumFractionDigits: 0 })}
                </span>
              )}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}


function Field({
  label, children,
}: {
  label: string
  children: React.ReactNode
}) {
  return (
    <label className="block">
      <div className="mb-1 text-[11px] uppercase tracking-wider text-stone-500">
        {label}
      </div>
      {children}
    </label>
  )
}
