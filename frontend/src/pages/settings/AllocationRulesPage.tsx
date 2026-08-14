/**
 * AllocationRulesPage — S17-A
 *
 * Settings → Automation → Lead Allocation.
 *
 * Manage the rules that auto-route incoming, unowned leads to staff:
 *   rule = match criteria (sources / min score) → pick from a user pool
 *          via ROUND_ROBIN | LOAD_BALANCED | FIXED, honouring a per-user
 *          open-lead cap, with optional idle-lead rotation.
 *
 * Layout: rules table (priority order) + create/edit dialog + a live
 * workload panel so the manager configuring pools can see current load.
 *
 * Deliberately NOT in this UI (backend supports it):
 *   service_category_ids criteria — needs a staff-readable categories
 *   endpoint; deferred to S17-B alongside the CRM reports work.
 */
import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  GitBranch, Plus, Trash2, ToggleLeft, ToggleRight, Pencil,
  Users, Gauge, RotateCw, Loader2,
} from 'lucide-react'
import axios from '@/lib/axios'
import {
  ALLOCATION_STRATEGIES,
  useAllocationRules,
  useCreateAllocationRule,
  useDeleteAllocationRule,
  useServiceCategories,   // S17-B
  useUpdateAllocationRule,
  useWorkload,
  type AllocationRule,
  type AllocationRulePayload,
  type AllocationStrategy,
} from '@/api/allocation'
import { useCurrentUser } from '@/hooks/useCurrentUser'
import { toast } from '@/hooks/use-toast'
import { cn } from '@/lib/utils'

// Mirrors COMMON_SOURCES in app/schemas/lead.py — suggestions, not a
// constraint; the input also accepts free text.
const COMMON_SOURCES = [
  'customer_app', 'walk_in', 'meta_ad', 'google_ad', 'instagram_dm',
  'whatsapp_dm', 'referral', 'phone_call', 'event',
]

interface StaffMember {
  id: string
  full_name: string
  role: string
  is_active: boolean
}

function useStaff() {
  return useQuery<StaffMember[]>({
    queryKey: ['staff', 'for-allocation'],
    queryFn: () => axios.get('/staff').then(r => r.data),
  })
}

// ── Rule editor dialog ───────────────────────────────────────────────────────

interface EditorState {
  name: string
  strategy: AllocationStrategy
  priority: number
  user_pool: string[]
  sources: string[]
  category_ids: string[]   // S17-B
  min_score: string          // text input; '' = unset
  max_active_leads: string   // text input; '' = uncapped
  reassign_idle_hours: string
}

const EMPTY_EDITOR: EditorState = {
  name: '', strategy: 'ROUND_ROBIN', priority: 100, user_pool: [],
  sources: [], category_ids: [], min_score: '', max_active_leads: '', reassign_idle_hours: '',
}

function editorFromRule(rule: AllocationRule): EditorState {
  return {
    name:      rule.name,
    strategy:  rule.strategy,
    priority:  rule.priority,
    user_pool: rule.user_pool,
    sources:   rule.criteria.sources ?? [],
    category_ids: rule.criteria.service_category_ids ?? [],   // S17-B
    min_score:           rule.criteria.min_score != null ? String(rule.criteria.min_score) : '',
    max_active_leads:    rule.max_active_leads    != null ? String(rule.max_active_leads)    : '',
    reassign_idle_hours: rule.reassign_idle_hours != null ? String(rule.reassign_idle_hours) : '',
  }
}

function RuleEditorDialog({
  open, onClose, editing, staff, branchId,
}: {
  open: boolean
  onClose: () => void
  editing: AllocationRule | null
  staff: StaffMember[]
  branchId: string | null
}) {
  const [form, setForm] = useState<EditorState>(
    editing ? editorFromRule(editing) : EMPTY_EDITOR,
  )
  const create = useCreateAllocationRule()
  const update = useUpdateAllocationRule()
  const { data: categories = [] } = useServiceCategories()   // S17-B
  const busy = create.isPending || update.isPending

  if (!open) return null

  const set = <K extends keyof EditorState>(k: K, v: EditorState[K]) =>
    setForm(f => ({ ...f, [k]: v }))

  const togglePoolUser = (id: string) =>
    set('user_pool', form.user_pool.includes(id)
      ? form.user_pool.filter(u => u !== id)
      : [...form.user_pool, id])

  const toggleSource = (s: string) =>
    set('sources', form.sources.includes(s)
      ? form.sources.filter(x => x !== s)
      : [...form.sources, s])

  const toggleCategory = (id: string) =>   // S17-B
    set('category_ids', form.category_ids.includes(id)
      ? form.category_ids.filter(x => x !== id)
      : [...form.category_ids, id])

  const submit = () => {
    if (!form.name.trim()) { toast({ title: 'Name is required', variant: 'destructive' }); return }
    if (form.user_pool.length === 0) { toast({ title: 'Pick at least one pool member', variant: 'destructive' }); return }
    const payload: AllocationRulePayload = {
      name:      form.name.trim(),
      branch_id: branchId,
      priority:  form.priority,
      strategy:  form.strategy,
      user_pool: form.user_pool,
      criteria: {
        ...(form.sources.length ? { sources: form.sources } : {}),
        ...(form.category_ids.length ? { service_category_ids: form.category_ids } : {}),   // S17-B
        ...(form.min_score !== '' ? { min_score: Number(form.min_score) } : {}),
      },
      max_active_leads:    form.max_active_leads    !== '' ? Number(form.max_active_leads)    : null,
      reassign_idle_hours: form.reassign_idle_hours !== '' ? Number(form.reassign_idle_hours) : null,
    }
    const onErr = (e: any) =>
      toast({ title: 'Save failed', description: e?.response?.data?.detail ?? String(e), variant: 'destructive' })
    if (editing) {
      update.mutate({ id: editing.id, payload }, {
        onSuccess: () => { toast({ title: 'Rule updated' }); onClose() }, onError: onErr,
      })
    } else {
      create.mutate(payload, {
        onSuccess: () => { toast({ title: 'Rule created' }); onClose() }, onError: onErr,
      })
    }
  }

  // Pool order matters for ROUND_ROBIN / FIXED — show the picked order.
  const poolIndex = (id: string) => form.user_pool.indexOf(id)

  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-black/30 p-4" onClick={onClose}>
      <div
        className="max-h-[88vh] w-full max-w-xl overflow-y-auto rounded-xl border border-stone-200 bg-white p-6 shadow-xl"
        onClick={e => e.stopPropagation()}
      >
        <h2 className="font-display font-semibold tracking-tight text-xl text-stone-800">
          {editing ? 'Edit allocation rule' : 'New allocation rule'}
        </h2>
        <p className="mt-0.5 text-[12px] text-stone-500">
          Incoming unowned leads matching the criteria are routed to the pool.
        </p>

        {/* Name + priority */}
        <div className="mt-4 grid grid-cols-[1fr_120px] gap-3">
          <div>
            <label className="text-[11px] font-medium uppercase tracking-wider text-stone-400">Name</label>
            <input
              value={form.name}
              onChange={e => set('name', e.target.value)}
              placeholder="e.g. Meta ads → counselors"
              className="mt-1 h-9 w-full rounded-md border border-stone-200 px-3 text-[13px] focus:border-[var(--mon-400)] focus:outline-none"
            />
          </div>
          <div>
            <label className="text-[11px] font-medium uppercase tracking-wider text-stone-400" title="Lower runs first">
              Priority
            </label>
            <input
              type="number" min={0} max={10000}
              value={form.priority}
              onChange={e => set('priority', Number(e.target.value))}
              className="mt-1 h-9 w-full rounded-md border border-stone-200 px-3 text-[13px] focus:border-[var(--mon-400)] focus:outline-none"
            />
          </div>
        </div>

        {/* Criteria */}
        <div className="mt-4">
          <label className="text-[11px] font-medium uppercase tracking-wider text-stone-400">
            Match sources <span className="normal-case text-stone-300">(none selected = all sources)</span>
          </label>
          <div className="mt-1.5 flex flex-wrap gap-1">
            {COMMON_SOURCES.map(s => (
              <button
                key={s}
                onClick={() => toggleSource(s)}
                className={cn(
                  'rounded-full border px-2 py-0.5 text-[11px]',
                  form.sources.includes(s)
                    ? 'border-stone-800 bg-stone-800 text-white'
                    : 'border-stone-200 bg-white text-stone-600 hover:bg-stone-50',
                )}
              >
                {s}
              </button>
            ))}
          </div>
        </div>

        {/* S17-B — service-category criteria */}
        {categories.length > 0 && (
          <div className="mt-3">
            <label className="text-[11px] font-medium uppercase tracking-wider text-stone-400">
              Match interested categories <span className="normal-case text-stone-300">(none = any)</span>
            </label>
            <div className="mt-1.5 flex flex-wrap gap-1">
              {categories.map(c => (
                <button
                  key={c.id}
                  onClick={() => toggleCategory(c.id)}
                  className={cn(
                    'rounded-full border px-2 py-0.5 text-[11px]',
                    form.category_ids.includes(c.id)
                      ? 'border-[var(--kumkum-600)] bg-[var(--kumkum-600)] text-white'
                      : 'border-stone-200 bg-white text-stone-600 hover:bg-stone-50',
                  )}
                >
                  {c.name}
                </button>
              ))}
            </div>
          </div>
        )}

        <div className="mt-3 grid grid-cols-3 gap-3">
          <div>
            <label className="text-[11px] font-medium uppercase tracking-wider text-stone-400">Min score</label>
            <input
              type="number" min={0} max={100} placeholder="any"
              value={form.min_score}
              onChange={e => set('min_score', e.target.value)}
              className="mt-1 h-9 w-full rounded-md border border-stone-200 px-3 text-[13px] focus:border-[var(--mon-400)] focus:outline-none"
            />
          </div>
          <div>
            <label className="text-[11px] font-medium uppercase tracking-wider text-stone-400" title="Open leads per user; blank = unlimited">
              Cap / user
            </label>
            <input
              type="number" min={1} placeholder="∞"
              value={form.max_active_leads}
              onChange={e => set('max_active_leads', e.target.value)}
              className="mt-1 h-9 w-full rounded-md border border-stone-200 px-3 text-[13px] focus:border-[var(--mon-400)] focus:outline-none"
            />
          </div>
          <div>
            <label className="text-[11px] font-medium uppercase tracking-wider text-stone-400" title="Rotate leads untouched for N hours; blank = never">
              Idle rotate (h)
            </label>
            <input
              type="number" min={1} placeholder="off"
              value={form.reassign_idle_hours}
              onChange={e => set('reassign_idle_hours', e.target.value)}
              className="mt-1 h-9 w-full rounded-md border border-stone-200 px-3 text-[13px] focus:border-[var(--mon-400)] focus:outline-none"
            />
          </div>
        </div>

        {/* Strategy */}
        <div className="mt-4">
          <label className="text-[11px] font-medium uppercase tracking-wider text-stone-400">Strategy</label>
          <div className="mt-1.5 grid grid-cols-3 gap-2">
            {ALLOCATION_STRATEGIES.map(s => (
              <button
                key={s.value}
                onClick={() => set('strategy', s.value)}
                className={cn(
                  'rounded-lg border p-2 text-left',
                  form.strategy === s.value
                    ? 'border-[var(--mon-400)] bg-[var(--mon-50)]'
                    : 'border-stone-200 bg-white hover:bg-stone-50',
                )}
              >
                <div className="text-[12px] font-medium text-stone-800">{s.label}</div>
                <div className="mt-0.5 text-[10px] leading-tight text-stone-500">{s.desc}</div>
              </button>
            ))}
          </div>
        </div>

        {/* Pool */}
        <div className="mt-4">
          <label className="text-[11px] font-medium uppercase tracking-wider text-stone-400">
            User pool <span className="normal-case text-stone-300">(click order = rotation order)</span>
          </label>
          <div className="mt-1.5 max-h-44 space-y-1 overflow-y-auto rounded-md border border-stone-200 p-2">
            {staff.filter(u => u.is_active).map(u => {
              const idx = poolIndex(u.id)
              const picked = idx >= 0
              return (
                <button
                  key={u.id}
                  onClick={() => togglePoolUser(u.id)}
                  className={cn(
                    'flex w-full items-center justify-between rounded-md px-2 py-1.5 text-left text-[13px]',
                    picked ? 'bg-[var(--mon-50)] text-[var(--mon-800)]' : 'hover:bg-stone-50 text-stone-700',
                  )}
                >
                  <span>{u.full_name} <span className="text-[10px] uppercase text-stone-400">{u.role}</span></span>
                  {picked && (
                    <span className="grid h-5 w-5 place-items-center rounded-full bg-[var(--mon-700)] text-[10px] font-semibold text-white">
                      {idx + 1}
                    </span>
                  )}
                </button>
              )
            })}
            {staff.length === 0 && (
              <div className="p-2 text-center text-[12px] text-stone-400">No staff found</div>
            )}
          </div>
        </div>

        {/* Footer */}
        <div className="mt-5 flex justify-end gap-2">
          <button
            onClick={onClose}
            className="rounded-md border border-stone-200 bg-white px-3 py-1.5 text-[13px] text-stone-600 hover:bg-stone-50"
          >
            Cancel
          </button>
          <button
            onClick={submit}
            disabled={busy}
            className="inline-flex items-center gap-1.5 rounded-md bg-[var(--mon-700)] px-3 py-1.5 text-[13px] font-medium text-white hover:bg-[var(--mon-800)] disabled:opacity-50"
          >
            {busy && <Loader2 size={13} className="animate-spin" />}
            {editing ? 'Save changes' : 'Create rule'}
          </button>
        </div>
      </div>
    </div>
  )
}

// ── Page ─────────────────────────────────────────────────────────────────────

export default function AllocationRulesPage() {
  const { user } = useCurrentUser()
  const { data: rules = [], isLoading } = useAllocationRules()
  const { data: staff = [] } = useStaff()
  const { data: workload = [] } = useWorkload(user?.branch_id ?? undefined)
  const update = useUpdateAllocationRule()
  const del = useDeleteAllocationRule()

  const [editorOpen, setEditorOpen] = useState(false)
  const [editing, setEditing] = useState<AllocationRule | null>(null)

  const staffName = useMemo(() => {
    const m = new Map(staff.map(s => [s.id, s.full_name]))
    return (id: string) => m.get(id) ?? '—'
  }, [staff])

  const openCreate = () => { setEditing(null); setEditorOpen(true) }
  const openEdit = (r: AllocationRule) => { setEditing(r); setEditorOpen(true) }

  const maxLoad = Math.max(1, ...workload.map(w => w.total))

  return (
    <div className="px-6 py-6">
      {/* Header */}
      <div className="mb-4 flex items-center justify-between">
        <div>
          <h1 className="flex items-center gap-2 font-display font-semibold tracking-tight text-2xl text-stone-800">
            <GitBranch size={20} strokeWidth={1.75} className="text-[var(--mon-600)]" />
            Lead Allocation
          </h1>
          <p className="mt-0.5 text-[12px] text-stone-500">
            Auto-route incoming leads to the right people. Rules run top-down by priority;
            the first match wins. Unmatched leads stay unassigned.
          </p>
        </div>
        <button
          onClick={openCreate}
          className="inline-flex items-center gap-1.5 rounded-md bg-[var(--mon-700)] px-3 py-1.5 text-[13px] font-medium text-white hover:bg-[var(--mon-800)]"
        >
          <Plus size={14} strokeWidth={2} />
          New Rule
        </button>
      </div>

      <div className="grid gap-4 lg:grid-cols-[1fr_300px]">
        {/* Rules table */}
        <div className="rounded-lg border border-stone-200 bg-white">
          {isLoading ? (
            <div className="p-8 text-center text-stone-400">Loading…</div>
          ) : rules.length === 0 ? (
            <div className="p-8 text-center text-[13px] text-stone-400">
              No rules yet — every incoming lead currently lands unassigned.
              Create a rule to start auto-routing.
            </div>
          ) : (
            <table className="w-full text-[13px]">
              <thead>
                <tr className="border-b border-stone-100 text-left text-[11px] uppercase tracking-wider text-stone-400">
                  <th className="px-4 py-2.5 font-medium">Rule</th>
                  <th className="px-3 py-2.5 font-medium">Matches</th>
                  <th className="px-3 py-2.5 font-medium">Strategy</th>
                  <th className="px-3 py-2.5 font-medium">Pool</th>
                  <th className="px-3 py-2.5 font-medium">Cap</th>
                  <th className="px-3 py-2.5 font-medium">Idle</th>
                  <th className="px-3 py-2.5" />
                </tr>
              </thead>
              <tbody className="divide-y divide-stone-50">
                {rules.map(r => (
                  <tr key={r.id} className={cn(!r.is_active && 'opacity-45')}>
                    <td className="px-4 py-3">
                      <div className="font-medium text-stone-800">{r.name}</div>
                      <div className="text-[11px] text-stone-400">
                        priority {r.priority}{r.branch_id ? '' : ' · global'}
                      </div>
                    </td>
                    <td className="px-3 py-3 text-[12px] text-stone-600">
                      {r.criteria.sources?.length
                        ? r.criteria.sources.join(', ')
                        : 'all sources'}
                      {(r.criteria.service_category_ids?.length ?? 0) > 0 && (
                        <div className="text-[11px] text-stone-400">
                          {r.criteria.service_category_ids!.length} categor{r.criteria.service_category_ids!.length === 1 ? 'y' : 'ies'}
                        </div>
                      )}
                      {r.criteria.min_score != null && (
                        <div className="text-[11px] text-stone-400">score ≥ {r.criteria.min_score}</div>
                      )}
                    </td>
                    <td className="px-3 py-3">
                      <span className="rounded-full bg-stone-100 px-2 py-0.5 text-[10px] uppercase tracking-wide text-stone-600">
                        {r.strategy.replace('_', ' ')}
                      </span>
                    </td>
                    <td className="px-3 py-3 text-[12px] text-stone-600" title={r.user_pool.map(staffName).join(' → ')}>
                      <span className="inline-flex items-center gap-1">
                        <Users size={12} strokeWidth={1.75} />
                        {r.user_pool.length}
                      </span>
                    </td>
                    <td className="px-3 py-3 text-[12px] text-stone-600">
                      {r.max_active_leads ?? '∞'}
                    </td>
                    <td className="px-3 py-3 text-[12px] text-stone-600">
                      {r.reassign_idle_hours ? (
                        <span className="inline-flex items-center gap-1">
                          <RotateCw size={11} strokeWidth={1.75} />{r.reassign_idle_hours}h
                        </span>
                      ) : '—'}
                    </td>
                    <td className="px-3 py-3">
                      <div className="flex items-center justify-end gap-1">
                        <button
                          onClick={() => update.mutate({ id: r.id, payload: { is_active: !r.is_active } })}
                          title={r.is_active ? 'Disable' : 'Enable'}
                          className="rounded p-1 text-stone-400 hover:bg-stone-50 hover:text-stone-700"
                        >
                          {r.is_active
                            ? <ToggleRight size={16} strokeWidth={1.75} className="text-[var(--mon-600)]" />
                            : <ToggleLeft size={16} strokeWidth={1.75} />}
                        </button>
                        <button
                          onClick={() => openEdit(r)}
                          title="Edit"
                          className="rounded p-1 text-stone-400 hover:bg-stone-50 hover:text-stone-700"
                        >
                          <Pencil size={14} strokeWidth={1.75} />
                        </button>
                        <button
                          onClick={() => {
                            if (confirm(`Delete rule "${r.name}"? Existing assignments are untouched.`)) {
                              del.mutate(r.id, { onSuccess: () => toast({ title: 'Rule deleted' }) })
                            }
                          }}
                          title="Delete"
                          className="rounded p-1 text-stone-400 hover:bg-rose-50 hover:text-rose-600"
                        >
                          <Trash2 size={14} strokeWidth={1.75} />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>

        {/* Workload panel */}
        <div className="h-fit rounded-lg border border-stone-200 bg-white p-4">
          <div className="mb-3 flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wider text-stone-400">
            <Gauge size={13} strokeWidth={1.75} />
            Current workload
          </div>
          {workload.length === 0 ? (
            <div className="text-[12px] text-stone-400">No staff with open leads.</div>
          ) : (
            <div className="space-y-2.5">
              {workload.map(w => (
                <div key={w.user_id}>
                  <div className="flex items-baseline justify-between text-[12px]">
                    <span className="truncate text-stone-700">{w.full_name}</span>
                    <span className="tabular-nums text-stone-500">{w.total}</span>
                  </div>
                  <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-stone-100">
                    <div
                      className="h-full rounded-full bg-[var(--mon-500)]"
                      style={{ width: `${(w.total / maxLoad) * 100}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {editorOpen && (
        <RuleEditorDialog
          key={editing?.id ?? 'new'}
          open={editorOpen}
          onClose={() => setEditorOpen(false)}
          editing={editing}
          staff={staff}
          branchId={user?.branch_id ?? null}
        />
      )}
    </div>
  )
}
