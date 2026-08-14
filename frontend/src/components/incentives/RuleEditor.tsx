/**
 * components/incentives/RuleEditor.tsx — admin UI for commission rules.
 *
 * Lets a Branch Manager view the active rule and create a new one. The
 * backend's "one ACTIVE per branch" partial unique constraint means a
 * new rule auto-deactivates the previous one — so the UI presents this
 * as "switch rule" rather than "edit", which matches what's actually
 * happening underneath.
 *
 * Two kinds:
 *   • FLAT_BY_ROLE              — one pct per role
 *   • SERVICE_CATEGORY_TIERED   — nested role → category → pct map
 *
 * The shape of weights_jsonb depends on kind; the form swaps between
 * a simple list and a 2D matrix view accordingly. Validation is
 * client-side; the server is the source of truth for shape errors
 * (the form surfaces server errors verbatim).
 *
 * Why not a JSON textarea?
 * ------------------------
 * Branch Managers shouldn't be editing JSONB by hand — typos turn
 * into silent zero-commission bugs. The structured editor enforces
 * shape correctness; we accept the cost of more code for the safety.
 */
import { useEffect, useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  AlertCircle, Check, Loader2, Plus, X,
} from 'lucide-react'

import {
  type CommissionRule,
  type CommissionRuleKind,
  useCommissionRules,
  useCreateRule,
} from '@/api/incentives'
import axios from '@/lib/axios'
import { cn } from '@/lib/utils'

// ── Constants ──────────────────────────────────────────────────────────────

const STAFF_ROLES = ['DOCTOR', 'FRONT_DESK', 'CASHIER', 'INVENTORY_MGR', 'BRANCH_MGR'] as const
type StaffRole = typeof STAFF_ROLES[number]

const ROLE_LABEL: Record<StaffRole, string> = {
  DOCTOR:        'Doctor',
  FRONT_DESK:    'Front Desk',
  CASHIER:       'Cashier',
  INVENTORY_MGR: 'Inventory Manager',
  BRANCH_MGR:    'Branch Manager',
}

// Fallback category keys, used when the branch has no catalogue
// categories yet or while the catalogue request is in flight.
// Matches the keys the legacy resolve_service_category prefix sniffer
// emits — so old rules keyed by these strings keep working.
const FALLBACK_CATEGORIES = ['laser', 'facial', 'consult', 'injectable', 'hair', 'retail'] as const

// ── Props ──────────────────────────────────────────────────────────────────

interface Props {
  branchId: string
}

// ── Page-level entry ───────────────────────────────────────────────────────

export function RuleEditor({ branchId }: Props) {
  const { data: rules, isLoading } = useCommissionRules(branchId)
  const [editorOpen, setEditorOpen] = useState(false)

  // S15.8 — Pull catalogue categories so the tiered editor shows real
  // category names (and so saved rules reference category keys that
  // map back to actual catalogue entries).
  const { data: branchCategories } = useQuery<Array<{ id: string; name: string }>>({
    queryKey: ['rule-editor-categories', branchId],
    queryFn:  async () => {
      const { data } = await axios.get('/customer/categories', { params: { branch_id: branchId } })
      return data
    },
    enabled: !!branchId,
  })

  // Lowercased names — keeps backward compatibility with the legacy
  // prefix-sniffer keys ("laser", "facial", ...) and matches how the
  // rule scorer reads them. Empty → fall back to the static list.
  const categoryKeys: string[] = useMemo(() => {
    const fromCatalogue = (branchCategories ?? [])
      .map(c => c.name.trim().toLowerCase())
      .filter(Boolean)
    if (fromCatalogue.length > 0) return fromCatalogue
    return [...FALLBACK_CATEGORIES]
  }, [branchCategories])

  const active = rules?.find(r => r.is_active)
  const history = rules?.filter(r => !r.is_active) ?? []

  if (isLoading) {
    return (
      <div className="rounded-2xl border border-[var(--linen-300)] bg-white p-5 animate-pulse">
        <div className="h-4 w-32 bg-stone-200 rounded mb-3" />
        <div className="h-24 bg-stone-100 rounded" />
      </div>
    )
  }

  return (
    <div
      className="rounded-2xl border border-[var(--linen-300)] bg-white p-5"
      style={{ boxShadow: 'var(--shadow-xs)' }}
    >
      <div className="flex items-baseline justify-between mb-4">
        <div>
          <h3 className="text-sm font-medium tracking-tight text-[var(--ink-900)]">
            Commission rules
          </h3>
          <p className="text-[11px] text-[var(--ink-500)] mt-0.5">
            Per-branch tuneable. New rules deactivate the previous one;
            past invoices keep the rate they accrued at.
          </p>
        </div>
        <button
          onClick={() => setEditorOpen(true)}
          className="inline-flex items-center gap-1.5 rounded-full bg-[var(--ink-900)] text-[var(--linen-50)] px-3 py-1 text-xs font-medium hover:opacity-90 transition-opacity"
        >
          <Plus className="w-3 h-3" />
          New rule
        </button>
      </div>

      {/* Active rule */}
      {active ? (
        <ActiveRuleCard rule={active} categoryKeys={categoryKeys} />
      ) : (
        <div className="text-xs text-[var(--ink-500)] italic py-2">
          No active commission rule. Create one to start accruing.
        </div>
      )}

      {/* History (collapsed by default) */}
      {history.length > 0 && (
        <details className="mt-4">
          <summary className="cursor-pointer text-[11px] uppercase tracking-wider text-[var(--ink-500)] hover:text-[var(--ink-700)] transition-colors">
            Past rules ({history.length})
          </summary>
          <div className="mt-2 space-y-2">
            {history.map(r => <HistoryRow key={r.id} rule={r} />)}
          </div>
        </details>
      )}

      {/* Editor dialog */}
      {editorOpen && (
        <NewRuleDialog
          branchId={branchId}
          previousActive={active}
          categoryKeys={categoryKeys}
          open
          onClose={() => setEditorOpen(false)}
        />
      )}
    </div>
  )
}

// ── Active rule card ───────────────────────────────────────────────────────

function ActiveRuleCard({
  rule, categoryKeys,
}: {
  rule: CommissionRule
  categoryKeys: string[]
}) {
  return (
    <div className="rounded-lg border border-[var(--linen-200)] bg-[var(--linen-50)] p-3">
      <div className="flex items-baseline justify-between mb-2">
        <div>
          <span className="text-sm font-medium text-[var(--ink-900)]">{rule.name}</span>
          <span className="ml-2 text-[10px] uppercase tracking-wider text-emerald-700 bg-emerald-50 border border-emerald-200 rounded-full px-1.5 py-0.5">
            Active
          </span>
        </div>
        <span className="text-[11px] text-[var(--ink-500)]">
          Since {rule.effective_from}
        </span>
      </div>
      <div className="text-[11px] uppercase tracking-wider text-[var(--ink-500)] mb-1.5">
        {rule.kind === 'FLAT_BY_ROLE' ? 'Flat by role' : 'Service-category tiered'}
      </div>
      <WeightsTable kind={rule.kind} weights={rule.weights_jsonb} categoryKeys={categoryKeys} readOnly />
    </div>
  )
}

function HistoryRow({ rule }: { rule: CommissionRule }) {
  return (
    <div className="flex items-baseline justify-between text-xs text-[var(--ink-600)] px-2">
      <span>{rule.name}</span>
      <span className="text-[11px] text-[var(--ink-500)] tabular-nums">
        {rule.effective_from}
      </span>
    </div>
  )
}

// ── New-rule dialog ────────────────────────────────────────────────────────

function NewRuleDialog({
  branchId, previousActive, categoryKeys, open, onClose,
}: {
  branchId: string
  previousActive?: CommissionRule
  categoryKeys: string[]
  open: boolean
  onClose: () => void
}) {
  const createRule = useCreateRule(branchId)

  // Form state
  const [name, setName] = useState(() => previousActive ? `${previousActive.name} (v2)` : 'New rule')
  const [kind, setKind] = useState<CommissionRuleKind>(
    previousActive?.kind ?? 'FLAT_BY_ROLE',
  )
  // Pre-populated from the previous rule when possible — preserves the
  // operator's prior choices rather than starting from a blank slate.
  const [weights, setWeights] = useState<Record<string, any>>(() => {
    if (previousActive?.kind === kind) {
      // Deep copy
      return JSON.parse(JSON.stringify(previousActive.weights_jsonb || {}))
    }
    return defaultWeightsFor(kind)
  })

  // Reset weights when kind changes
  useEffect(() => {
    if (previousActive?.kind === kind) {
      setWeights(JSON.parse(JSON.stringify(previousActive.weights_jsonb || {})))
    } else {
      setWeights(defaultWeightsFor(kind))
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [kind])

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!name.trim()) return
    await createRule.mutateAsync({
      name:           name.trim(),
      kind,
      weights_jsonb:  weights,
    })
    onClose()
  }

  return (
    <Dialog open={open} onClose={onClose}>
      <form onSubmit={submit}>
        <DialogHeader title="New commission rule" onClose={onClose} />

        {previousActive && (
          <div className="mb-4 text-[11px] text-[var(--ink-500)] bg-[var(--gold-50)] border border-[var(--gold-200)] rounded p-2 flex items-start gap-2">
            <AlertCircle className="w-3.5 h-3.5 mt-0.5 flex-shrink-0 text-[var(--gold-700)]" />
            <span>
              Saving will deactivate the previous rule
              (<span className="font-medium">{previousActive.name}</span>). Past invoices
              keep the rate they accrued at — only future accruals use the new rule.
            </span>
          </div>
        )}

        {/* Name + kind */}
        <FormRow label="Rule name">
          <input
            type="text"
            value={name}
            onChange={e => setName(e.target.value)}
            className={INPUT_CLS}
            autoFocus
            required
            maxLength={120}
          />
        </FormRow>

        <FormRow label="Structure">
          <div className="inline-flex rounded-full border border-[var(--linen-300)] bg-[var(--linen-50)] p-0.5">
            {([
              { v: 'FLAT_BY_ROLE',           l: 'Flat by role' },
              { v: 'SERVICE_CATEGORY_TIERED', l: 'Service-category tiered' },
            ] as { v: CommissionRuleKind; l: string }[]).map(opt => (
              <button
                key={opt.v}
                type="button"
                onClick={() => setKind(opt.v)}
                className={cn(
                  'px-3 py-1 text-xs rounded-full transition-all',
                  kind === opt.v
                    ? 'bg-[var(--ink-900)] text-[var(--linen-50)]'
                    : 'text-[var(--ink-600)] hover:text-[var(--ink-900)]',
                )}
              >
                {opt.l}
              </button>
            ))}
          </div>
        </FormRow>

        {/* Weights editor */}
        <FormRow label="Commission percentages">
          <WeightsTable kind={kind} weights={weights} setWeights={setWeights} categoryKeys={categoryKeys} />
        </FormRow>

        {createRule.isError && (
          <div className="text-xs text-red-700 bg-red-50 border border-red-200 rounded p-2 mt-3">
            {(createRule.error as Error)?.message ?? 'Could not save the rule.'}
          </div>
        )}

        <DialogFooter>
          <button type="button" onClick={onClose} className={BTN_GHOST}>Cancel</button>
          <button type="submit" disabled={createRule.isPending} className={BTN_PRIMARY}>
            {createRule.isPending && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
            <Check className="w-3.5 h-3.5" />
            Save rule
          </button>
        </DialogFooter>
      </form>
    </Dialog>
  )
}

// ── Weights table — works for both kinds ───────────────────────────────────

function WeightsTable({
  kind, weights, setWeights, categoryKeys, readOnly,
}: {
  kind:        CommissionRuleKind
  weights:     Record<string, any>
  setWeights?: (w: Record<string, any>) => void
  categoryKeys: string[]
  readOnly?:   boolean
}) {
  if (kind === 'FLAT_BY_ROLE') {
    return <FlatWeightsTable weights={weights} setWeights={setWeights} readOnly={readOnly} />
  }
  return <TieredWeightsTable weights={weights} setWeights={setWeights} categoryKeys={categoryKeys} readOnly={readOnly} />
}

function FlatWeightsTable({
  weights, setWeights, readOnly,
}: {
  weights:     Record<string, any>
  setWeights?: (w: Record<string, any>) => void
  readOnly?:   boolean
}) {
  const set = (role: string, raw: string) => {
    if (!setWeights) return
    const next = { ...weights }
    const parsed = parsePct(raw)
    if (parsed == null) {
      delete next[role]
    } else {
      next[role] = parsed
    }
    setWeights(next)
  }
  return (
    <div className="rounded-md border border-[var(--linen-300)] overflow-hidden">
      <table className="w-full text-sm">
        <thead>
          <tr className="bg-[var(--linen-100)] text-[10px] uppercase tracking-wider text-[var(--ink-500)]">
            <th className="text-left  py-2 px-3 font-medium">Role</th>
            <th className="text-right py-2 px-3 font-medium">Commission %</th>
          </tr>
        </thead>
        <tbody>
          {STAFF_ROLES.map(role => (
            <tr key={role} className="border-t border-[var(--linen-200)]">
              <td className="py-2 px-3 text-[var(--ink-700)]">{ROLE_LABEL[role]}</td>
              <td className="py-1 px-3 text-right">
                {readOnly ? (
                  <span className="tabular-nums text-[var(--ink-900)]">
                    {weights[role] ?? 0}%
                  </span>
                ) : (
                  <PctInput value={weights[role]} onChange={v => set(role, v)} />
                )}
              </td>
            </tr>
          ))}
          {/* Default fallback row */}
          <tr className="border-t border-[var(--linen-200)] bg-[var(--linen-50)]">
            <td className="py-2 px-3 text-[var(--ink-500)] italic text-xs">
              Default (any other role)
            </td>
            <td className="py-1 px-3 text-right">
              {readOnly ? (
                <span className="tabular-nums text-[var(--ink-600)]">
                  {weights._default ?? 0}%
                </span>
              ) : (
                <PctInput value={weights._default} onChange={v => set('_default', v)} />
              )}
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  )
}

function TieredWeightsTable({
  weights, setWeights, categoryKeys, readOnly,
}: {
  weights:     Record<string, any>
  setWeights?: (w: Record<string, any>) => void
  categoryKeys: string[]
  readOnly?:   boolean
}) {
  const setCell = (role: string, cat: string, raw: string) => {
    if (!setWeights) return
    const next = JSON.parse(JSON.stringify(weights))
    if (!next[role] || typeof next[role] !== 'object') next[role] = {}
    const parsed = parsePct(raw)
    if (parsed == null) delete next[role][cat]
    else next[role][cat] = parsed
    setWeights(next)
  }
  // S15.8 — In read-only mode we also surface any "orphan" category keys
  // that exist in the saved weights but aren't in the current catalogue
  // (e.g. clinic deleted a category after writing the rule). They render
  // greyed-out so the editor sees the data without losing it.
  const displayCategories = useMemo(() => {
    if (!readOnly) return categoryKeys
    const extras = new Set<string>()
    for (const role of STAFF_ROLES) {
      const blob = weights[role]
      if (blob && typeof blob === 'object') {
        for (const k of Object.keys(blob)) {
          if (k === '_default') continue
          if (!categoryKeys.includes(k)) extras.add(k)
        }
      }
    }
    const dflt = weights._default
    if (dflt && typeof dflt === 'object') {
      for (const k of Object.keys(dflt)) {
        if (k === '_default') continue
        if (!categoryKeys.includes(k)) extras.add(k)
      }
    }
    return [...categoryKeys, ...Array.from(extras).sort()]
  }, [categoryKeys, weights, readOnly])
  return (
    <div className="rounded-md border border-[var(--linen-300)] overflow-x-auto">
      <table className="w-full text-xs">
        <thead>
          <tr className="bg-[var(--linen-100)] text-[10px] uppercase tracking-wider text-[var(--ink-500)]">
            <th className="text-left py-2 px-3 font-medium sticky left-0 bg-[var(--linen-100)]">
              Role / category
            </th>
            {displayCategories.map(cat => (
              <th
                key={cat}
                className="text-right py-2 px-3 font-medium"
                style={!categoryKeys.includes(cat)
                  ? { color: 'var(--ink-300)', fontStyle: 'italic' }
                  : undefined}
                title={!categoryKeys.includes(cat)
                  ? 'Category no longer in catalogue (legacy weight)'
                  : undefined}
              >
                {cat}
              </th>
            ))}
            <th className="text-right py-2 px-3 font-medium italic">default</th>
          </tr>
        </thead>
        <tbody>
          {STAFF_ROLES.map(role => (
            <tr key={role} className="border-t border-[var(--linen-200)]">
              <td className="py-2 px-3 text-[var(--ink-700)] sticky left-0 bg-white">
                {ROLE_LABEL[role]}
              </td>
              {displayCategories.map(cat => {
                const v = weights[role]?.[cat]
                return (
                  <td key={cat} className="py-1 px-2 text-right">
                    {readOnly ? (
                      <span className="tabular-nums text-[var(--ink-700)]">
                        {v == null ? '·' : `${v}%`}
                      </span>
                    ) : (
                      <PctInput value={v} onChange={raw => setCell(role, cat, raw)} compact />
                    )}
                  </td>
                )
              })}
              <td className="py-1 px-2 text-right">
                {readOnly ? (
                  <span className="tabular-nums text-[var(--ink-500)] italic">
                    {weights[role]?._default == null ? '0' : weights[role]._default}%
                  </span>
                ) : (
                  <PctInput
                    value={weights[role]?._default}
                    onChange={raw => setCell(role, '_default', raw)}
                    compact
                  />
                )}
              </td>
            </tr>
          ))}
          {/* Global default row */}
          <tr className="border-t border-[var(--linen-200)] bg-[var(--linen-50)]">
            <td className="py-2 px-3 text-[var(--ink-500)] italic sticky left-0 bg-[var(--linen-50)]">
              Default (any other role)
            </td>
            {displayCategories.map(cat => (
              <td key={cat} className="py-1 px-2 text-right">
                {readOnly ? (
                  <span className="tabular-nums text-[var(--ink-500)] italic">
                    {weights._default?.[cat] == null ? '·' : `${weights._default[cat]}%`}
                  </span>
                ) : (
                  <PctInput
                    value={weights._default?.[cat]}
                    onChange={raw => setCell('_default', cat, raw)}
                    compact
                  />
                )}
              </td>
            ))}
            <td className="py-1 px-2 text-right">
              {readOnly ? (
                <span className="tabular-nums text-[var(--ink-500)] italic">
                  {weights._default?._default ?? 0}%
                </span>
              ) : (
                <PctInput
                  value={weights._default?._default}
                  onChange={raw => setCell('_default', '_default', raw)}
                  compact
                />
              )}
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  )
}

// ── Form primitives ────────────────────────────────────────────────────────

function PctInput({
  value, onChange, compact,
}: {
  value:    number | undefined
  onChange: (raw: string) => void
  compact?: boolean
}) {
  const [local, setLocal] = useState(value != null ? String(value) : '')
  useEffect(() => { setLocal(value != null ? String(value) : '') }, [value])
  return (
    <div className="inline-flex items-center gap-0.5">
      <input
        type="text"
        inputMode="decimal"
        value={local}
        onChange={e => { setLocal(e.target.value); onChange(e.target.value) }}
        className={cn(
          'rounded border border-[var(--linen-300)] bg-white text-right',
          'tabular-nums text-[var(--ink-900)] focus:outline-none focus:border-[var(--ink-600)]',
          compact ? 'w-12 py-0.5 px-1 text-[11px]' : 'w-16 py-1 px-1.5 text-xs',
        )}
        placeholder="—"
      />
      <span className="text-[10px] text-[var(--ink-500)]">%</span>
    </div>
  )
}

function FormRow({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="mb-4">
      <div className="text-[11px] uppercase tracking-wider text-[var(--ink-600)] font-medium mb-1">
        {label}
      </div>
      {children}
    </div>
  )
}

// ── Dialog primitives (native <dialog>, matches GoalDialog style) ──────────

function Dialog({
  open, onClose, children,
}: {
  open: boolean
  onClose: () => void
  children: React.ReactNode
}) {
  const ref = useDialogRef(open, onClose)
  return (
    <dialog
      ref={ref}
      onClose={onClose}
      onClick={e => { if (e.target === ref.current) onClose() }}
      className="rounded-2xl border border-[var(--linen-300)] p-0 backdrop:bg-black/30 backdrop:backdrop-blur-sm w-[640px] max-w-[92vw]"
    >
      <div className="p-6">{children}</div>
    </dialog>
  )
}

function useDialogRef(open: boolean, onClose: () => void) {
  const ref = useMemo(() => ({ current: null as HTMLDialogElement | null }), [])
  useEffect(() => {
    const dlg = ref.current
    if (!dlg) return
    if (open && !dlg.open) dlg.showModal()
    if (!open && dlg.open) dlg.close()
  }, [open, ref, onClose])
  return ref as unknown as React.RefObject<HTMLDialogElement>
}

function DialogHeader({ title, onClose }: { title: string; onClose: () => void }) {
  return (
    <div className="flex items-start justify-between mb-5">
      <h3 className="text-base font-medium tracking-tight text-[var(--ink-900)]">{title}</h3>
      <button type="button" onClick={onClose}
              className="text-[var(--ink-400)] hover:text-[var(--ink-900)] transition-colors">
        <X className="w-4 h-4" />
      </button>
    </div>
  )
}

function DialogFooter({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex items-center justify-end gap-2 mt-6 pt-4 border-t border-[var(--linen-200)]">
      {children}
    </div>
  )
}

const INPUT_CLS =
  'w-full rounded-md border border-[var(--linen-300)] bg-white px-3 py-2 ' +
  'text-sm text-[var(--ink-900)] placeholder:text-[var(--ink-400)] ' +
  'focus:outline-none focus:border-[var(--ink-600)] transition-colors'

const BTN_PRIMARY =
  'inline-flex items-center gap-2 rounded-full bg-[var(--ink-900)] text-[var(--linen-50)] ' +
  'px-4 py-1.5 text-xs font-medium transition-opacity disabled:opacity-40 hover:opacity-90'

const BTN_GHOST =
  'inline-flex items-center gap-2 rounded-full px-4 py-1.5 text-xs font-medium ' +
  'text-[var(--ink-600)] hover:text-[var(--ink-900)] transition-colors'

// ── Helpers ────────────────────────────────────────────────────────────────

function parsePct(raw: string): number | null {
  const t = raw.trim()
  if (!t) return null
  const n = Number(t)
  if (Number.isNaN(n)) return null
  if (n < 0 || n > 100) return null  // clamp at the form level; server also validates
  return n
}

function defaultWeightsFor(kind: CommissionRuleKind): Record<string, any> {
  if (kind === 'FLAT_BY_ROLE') {
    return {
      DOCTOR:        12,
      FRONT_DESK:    0,
      CASHIER:       0,
      INVENTORY_MGR: 0,
      BRANCH_MGR:    0,
      _default:      0,
    }
  }
  return {
    DOCTOR: {
      laser:      10,
      facial:      8,
      consult:     5,
      injectable: 15,
      hair:        8,
      retail:      0,
      _default:    8,
    },
    FRONT_DESK: { retail: 3, _default: 0 },
    _default:   { _default: 0 },
  }
}
