/**
 * HgppRateCard.tsx — the workbook's Rate Card sheet as a structured editor.
 *
 * Unit rates, three slab tables (revenue / conversion / quality), two
 * qualifying gates, plus the participants roster with base salaries.
 * Saving creates a NEW active card version (never edits in place) —
 * locked months keep the card id they were computed with.
 *
 * No JSON textarea, same rationale as RuleEditor: typos in slab tables
 * become silent zero-bonus bugs.
 */
import { useEffect, useState } from 'react'
import { AlertCircle, Check, Loader2, Plus, Save, Trash2, UserPlus } from 'lucide-react'

import {
  type HgppRateCardConfig,
  type HgppSlab,
  useHgppEligibleStaff,
  useHgppParticipants,
  useHgppRateCard,
  useSaveRateCard,
  useUpsertParticipant,
} from '@/api/hgpp'
import { HgppApiError } from './HgppApiError'
import { cn } from '@/lib/utils'

const inputCls =
  'w-full rounded-md border border-stone-200 bg-white px-2.5 py-1.5 text-sm ' +
  'text-stone-800 focus:outline-none focus:ring-2 focus:ring-emerald-300'

const UNIT_LABELS: Array<[keyof HgppRateCardConfig['unit_rates'], string]> = [
  ['per_package', 'Per package sold'],
  ['per_procedure', 'Per procedure'],
  ['per_repeat_patient', 'Per repeat patient'],
  ['per_google_review', 'Per Google review'],
  ['per_video', 'Per reel / video'],
  ['per_corporate_camp', 'Per corporate camp'],
]

export function HgppRateCardPanel({ branchId }: { branchId: string }) {
  const { data: card, isLoading, isError, error } = useHgppRateCard(branchId)
  const save = useSaveRateCard(branchId)
  const [cfg, setCfg] = useState<HgppRateCardConfig | null>(null)
  const [saved, setSaved] = useState(false)

  useEffect(() => { if (card) setCfg(structuredClone(card.config)) }, [card])

  if (isError) return <HgppApiError error={error} what="rate card" />
  if (isLoading || !cfg) {
    return <div className="p-6"><Loader2 className="h-5 w-5 animate-spin text-stone-400" /></div>
  }

  const setSlabs = (key: 'revenue_slabs' | 'conversion_slabs' | 'quality_slabs',
                    rows: HgppSlab[]) =>
    setCfg({ ...cfg, [key]: rows })

  const onSave = () => {
    save.mutate(
      {
        name: 'HGPP Rate Card',
        effective_from: new Date().toISOString().slice(0, 10),
        config: cfg,
      },
      { onSuccess: () => { setSaved(true); setTimeout(() => setSaved(false), 2500) } },
    )
  }

  return (
    <div className="space-y-5">
      {!card?.is_persisted && (
        <div className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>
            Showing the workbook's default scheme — it hasn't been saved for this
            branch yet. Review the rates and slabs, then <strong>Save rate card</strong>.
          </span>
        </div>
      )}

      <ParticipantsCard branchId={branchId} />

      {/* Unit rates */}
      <section className="rounded-xl border border-stone-200 bg-white p-5">
        <h3 className="text-sm font-semibold text-stone-800">Per-unit incentive rates (₹)</h3>
        <div className="mt-3 grid grid-cols-2 gap-3 md:grid-cols-3">
          {UNIT_LABELS.map(([key, label]) => (
            <label key={key} className="block">
              <span className="text-xs text-[var(--ink-500)]">{label}</span>
              <input
                type="number" min={0} className={cn(inputCls, 'mt-1')}
                value={cfg.unit_rates[key]}
                onChange={e => setCfg({
                  ...cfg,
                  unit_rates: { ...cfg.unit_rates, [key]: Number(e.target.value) || 0 },
                })}
              />
            </label>
          ))}
        </div>
      </section>

      {/* Slab tables */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
        <SlabTable
          title="Revenue bonus slabs"
          subtitle="On collected (₹) — cash basis"
          thresholdLabel="From collected (₹)"
          rows={cfg.revenue_slabs}
          onChange={rows => setSlabs('revenue_slabs', rows)}
        />
        <SlabTable
          title="Conversion bonus slabs"
          subtitle={`Gate: ≥ ${cfg.gates.min_consults_for_conversion} consultations`}
          thresholdLabel="From conversion %"
          pct
          rows={cfg.conversion_slabs}
          onChange={rows => setSlabs('conversion_slabs', rows)}
        />
        <SlabTable
          title="Quality bonus slabs"
          subtitle={`Gate: ≥ ${cfg.gates.min_responses_for_quality} responses`}
          thresholdLabel="From satisfaction %"
          pct
          rows={cfg.quality_slabs}
          onChange={rows => setSlabs('quality_slabs', rows)}
        />
      </div>

      {/* Gates */}
      <section className="rounded-xl border border-stone-200 bg-white p-5">
        <h3 className="text-sm font-semibold text-stone-800">Qualifying gates</h3>
        <div className="mt-3 grid grid-cols-2 gap-3 md:max-w-md">
          <label className="block">
            <span className="text-xs text-[var(--ink-500)]">Min consultations (conversion)</span>
            <input type="number" min={0} className={cn(inputCls, 'mt-1')}
              value={cfg.gates.min_consults_for_conversion}
              onChange={e => setCfg({
                ...cfg,
                gates: { ...cfg.gates, min_consults_for_conversion: Number(e.target.value) || 0 },
              })} />
          </label>
          <label className="block">
            <span className="text-xs text-[var(--ink-500)]">Min responses (quality)</span>
            <input type="number" min={0} className={cn(inputCls, 'mt-1')}
              value={cfg.gates.min_responses_for_quality}
              onChange={e => setCfg({
                ...cfg,
                gates: { ...cfg.gates, min_responses_for_quality: Number(e.target.value) || 0 },
              })} />
          </label>
        </div>
      </section>

      <div className="flex items-center gap-3">
        <button
          onClick={onSave}
          disabled={save.isPending}
          className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-700 disabled:opacity-50"
        >
          {save.isPending
            ? <Loader2 className="h-4 w-4 animate-spin" />
            : saved ? <Check className="h-4 w-4" /> : <Save className="h-4 w-4" />}
          {saved ? 'Saved' : 'Save rate card'}
        </button>
        <span className="text-xs text-[var(--ink-500)]">
          Saving creates a new version effective today; locked months keep the old scheme.
        </span>
        {save.isError && (
          <span className="text-xs text-rose-600">
            {(save.error as any)?.response?.data?.detail ?? 'Save failed'}
          </span>
        )}
      </div>
    </div>
  )
}

// ── Slab table ──────────────────────────────────────────────────────────────

function SlabTable({ title, subtitle, thresholdLabel, rows, onChange, pct }: {
  title: string
  subtitle: string
  thresholdLabel: string
  rows: HgppSlab[]
  onChange: (rows: HgppSlab[]) => void
  pct?: boolean
}) {
  const upd = (i: number, patch: Partial<HgppSlab>) =>
    onChange(rows.map((r, idx) => (idx === i ? { ...r, ...patch } : r)))

  return (
    <section className="rounded-xl border border-stone-200 bg-white p-5">
      <h3 className="text-sm font-semibold text-stone-800">{title}</h3>
      <p className="text-xs text-[var(--ink-500)]">{subtitle}</p>
      <table className="mt-3 w-full text-sm">
        <thead>
          <tr className="text-left text-xs text-[var(--ink-500)]">
            <th className="pb-1 font-normal">{thresholdLabel}</th>
            <th className="pb-1 font-normal">Bonus (₹)</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>
              <td className="py-1 pr-2">
                <input type="number" step={pct ? 0.05 : 1000} min={0}
                  max={pct ? 1 : undefined}
                  className={inputCls}
                  value={pct ? r.threshold : r.threshold}
                  onChange={e => upd(i, { threshold: Number(e.target.value) || 0 })} />
              </td>
              <td className="py-1 pr-2">
                <input type="number" min={0} className={inputCls}
                  value={r.bonus}
                  onChange={e => upd(i, { bonus: Number(e.target.value) || 0 })} />
              </td>
              <td className="py-1">
                <button onClick={() => onChange(rows.filter((_, idx) => idx !== i))}
                  className="rounded p-1 text-stone-400 hover:bg-rose-50 hover:text-rose-600">
                  <Trash2 className="h-4 w-4" />
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <button
        onClick={() => onChange([...rows,
          { threshold: pct ? 0.5 : 500000, bonus: 5000 }])}
        className="mt-2 inline-flex items-center gap-1 text-xs text-emerald-700 hover:underline"
      >
        <Plus className="h-3.5 w-3.5" /> Add slab
      </button>
    </section>
  )
}

// ── Participants roster ─────────────────────────────────────────────────────

function ParticipantsCard({ branchId }: { branchId: string }) {
  const { data: participants } = useHgppParticipants(branchId)
  const { data: eligible } = useHgppEligibleStaff(branchId)
  const upsert = useUpsertParticipant(branchId)
  const [addStaff, setAddStaff] = useState('')
  const [addSalary, setAddSalary] = useState('')

  const onRoster = new Set((participants ?? []).map(p => p.staff_id))
  const addable = (eligible ?? []).filter(e => !onRoster.has(e.staff_id))

  return (
    <section className="rounded-xl border border-stone-200 bg-white p-5">
      <h3 className="text-sm font-semibold text-stone-800">Doctors on the scheme</h3>
      <p className="text-xs text-[var(--ink-500)]">
        Base salary is snapshotted when a month is locked — later edits never rewrite paid months.
      </p>

      <div className="mt-3 space-y-2">
        {(participants ?? []).map(p => (
          <div key={p.id} className="flex items-center gap-3">
            <span className={cn('w-48 truncate text-sm',
              p.is_active ? 'text-stone-800' : 'text-stone-400 line-through')}>
              {p.staff_name ?? p.staff_id.slice(0, 8)}
            </span>
            <input
              type="number" min={0} className={cn(inputCls, 'w-36')}
              defaultValue={parseFloat(p.base_salary_monthly)}
              onBlur={e => {
                const v = Number(e.target.value) || 0
                if (v !== parseFloat(p.base_salary_monthly)) {
                  upsert.mutate({ staff_id: p.staff_id, base_salary_monthly: v, is_active: p.is_active })
                }
              }}
            />
            <span className="text-xs text-[var(--ink-500)]">₹ / month base</span>
            <button
              onClick={() => upsert.mutate({
                staff_id: p.staff_id,
                base_salary_monthly: parseFloat(p.base_salary_monthly),
                is_active: !p.is_active,
              })}
              className="text-xs text-emerald-700 hover:underline"
            >
              {p.is_active ? 'Deactivate' : 'Reactivate'}
            </button>
          </div>
        ))}
        {(participants ?? []).length === 0 && (
          <p className="text-sm text-[var(--ink-500)]">No doctors on the scheme yet.</p>
        )}
      </div>

      {addable.length > 0 && (
        <div className="mt-4 flex items-center gap-2 border-t border-stone-100 pt-3">
          <select className={cn(inputCls, 'w-48')} value={addStaff}
            onChange={e => setAddStaff(e.target.value)}>
            <option value="">Add a doctor…</option>
            {addable.map(e => (
              <option key={e.staff_id} value={e.staff_id}>{e.full_name}</option>
            ))}
          </select>
          <input type="number" min={0} placeholder="Base salary ₹/mo"
            className={cn(inputCls, 'w-40')} value={addSalary}
            onChange={e => setAddSalary(e.target.value)} />
          <button
            disabled={!addStaff || upsert.isPending}
            onClick={() => {
              upsert.mutate(
                { staff_id: addStaff, base_salary_monthly: Number(addSalary) || 0, is_active: true },
                { onSuccess: () => { setAddStaff(''); setAddSalary('') } },
              )
            }}
            className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-600 px-3 py-1.5 text-sm text-emerald-700 hover:bg-emerald-50 disabled:opacity-50"
          >
            <UserPlus className="h-4 w-4" /> Add
          </button>
        </div>
      )}
    </section>
  )
}
