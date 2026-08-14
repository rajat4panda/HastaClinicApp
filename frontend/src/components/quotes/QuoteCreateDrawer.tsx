/**
 * QuoteCreateDrawer — S7
 *
 * Right-side drawer for creating a new DRAFT quote. Three sections:
 *
 *   1. Customer — pick a Patient OR a Lead (one required). Phone-search
 *      typeahead for both. The two pickers are mutually-exclusive
 *      visually: filling one greys out the other.
 *
 *   2. Header — title, validity days (default 14), optional notes/terms.
 *
 *   3. Line items — repeating rows with description, qty, unit price,
 *      discount %, tax %. Live totals at the bottom recalculated on
 *      every keystroke (mirrors the backend math).
 *
 * Submit creates a DRAFT. The detail page is where SEND happens.
 */
import { Trash2, Plus, X } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'

import { useCreateQuote, type QuoteLineItemIn } from '@/api/quotes'
import {
  CustomerTypeahead, type SelectedCustomer,
} from '@/components/quotes/CustomerTypeahead'
import { cn } from '@/lib/utils'


// ── Local form types ────────────────────────────────────────────────────────

interface FormLineItem {
  id:          string   // local UUID only, not sent
  description: string
  quantity:    string
  unit_price:  string
  discount_pct: string
  tax_pct:     string
  hsn_sac_code: string
}

const EMPTY_LINE = (): FormLineItem => ({
  id:          crypto.randomUUID(),
  description: '',
  quantity:    '1',
  unit_price:  '0',
  discount_pct: '0',
  tax_pct:     '18',
  hsn_sac_code: '',
})


// ── Live totals (mirrors backend QuoteService._compute_line_total) ──────────

function parseDecimal(v: string): number {
  const n = parseFloat(v)
  return Number.isFinite(n) ? n : 0
}

function computeLine(line: FormLineItem) {
  const qty   = parseDecimal(line.quantity)
  const price = parseDecimal(line.unit_price)
  const disc  = parseDecimal(line.discount_pct)
  const tax   = parseDecimal(line.tax_pct)
  const sub      = qty * price
  const discAmt  = sub * disc / 100
  const net      = sub - discAmt
  const taxAmt   = net * tax / 100
  const total    = net + taxAmt
  return { sub, discAmt, taxAmt, total }
}

function fmtINR(n: number): string {
  if (!Number.isFinite(n)) return '—'
  return `₹${n.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}


// ── Props ───────────────────────────────────────────────────────────────────

interface QuoteCreateDrawerProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  /** Pre-fill the patient picker. Useful when opening from PatientDetailPage. */
  initialPatientId?: string
  /** Pre-fill the lead picker. Useful when opening from LeadDetailPage. */
  initialLeadId?: string
  /** Customer name to display in the picker chip when ID is pre-filled. */
  initialCustomerName?: string
}


export function QuoteCreateDrawer(props: QuoteCreateDrawerProps) {
  const navigate = useNavigate()
  const create = useCreateQuote()

  // S8 — single selected-customer object replaces the paste-in flow.
  // We seed it from the props if a parent (LeadDetailPage, PatientDetailPage)
  // wants to pre-fill the picker.
  const [selected, setSelected] = useState<SelectedCustomer | null>(
    props.initialPatientId
      ? { kind: 'patient', id: props.initialPatientId, name: props.initialCustomerName ?? '' }
      : props.initialLeadId
      ? { kind: 'lead', id: props.initialLeadId, name: props.initialCustomerName ?? '' }
      : null,
  )

  const [title,      setTitle]      = useState('')
  const [notes,      setNotes]      = useState('')
  const [terms,      setTerms]      = useState('')
  const [validDays,  setValidDays]  = useState('14')

  // S8 — payment policy fields. Default deposit_pct empty (no deposit).
  // Default allow_emi false (low-value quotes shouldn't show EMI UI).
  const [depositPct, setDepositPct] = useState('')
  const [allowEmi,   setAllowEmi]   = useState(false)

  const [items, setItems] = useState<FormLineItem[]>([EMPTY_LINE()])
  const [error, setError] = useState<string | null>(null)

  // ── Totals ────────────────────────────────────────────────────────────────
  const totals = useMemo(() => {
    let sub = 0, discAmt = 0, taxAmt = 0, total = 0
    for (const line of items) {
      const t = computeLine(line)
      sub     += t.sub
      discAmt += t.discAmt
      taxAmt  += t.taxAmt
      total   += t.total
    }
    return { sub, discAmt, taxAmt, total }
  }, [items])

  // ── Handlers ──────────────────────────────────────────────────────────────
  const setLine = (id: string, patch: Partial<FormLineItem>) => {
    setItems(it => it.map(l => l.id === id ? { ...l, ...patch } : l))
  }
  const addLine    = () => setItems(it => [...it, EMPTY_LINE()])
  const removeLine = (id: string) =>
    setItems(it => it.length > 1 ? it.filter(l => l.id !== id) : it)

  const submit = async () => {
    setError(null)
    if (!selected) {
      setError('Select either a patient or a lead'); return
    }
    if (!title.trim()) {
      setError('Title is required'); return
    }
    if (items.length === 0 || items.some(l => !l.description.trim())) {
      setError('Every line item needs a description'); return
    }
    const depositPctNum = depositPct.trim()
      ? parseDecimal(depositPct)
      : null
    if (depositPctNum !== null && (depositPctNum < 0 || depositPctNum > 100)) {
      setError('Deposit % must be between 0 and 100'); return
    }
    const payloadItems: QuoteLineItemIn[] = items.map((l, idx) => ({
      description:  l.description.trim(),
      quantity:     parseDecimal(l.quantity)   || 1,
      unit_price:   parseDecimal(l.unit_price) || 0,
      discount_pct: parseDecimal(l.discount_pct) || 0,
      tax_pct:      parseDecimal(l.tax_pct),
      hsn_sac_code: l.hsn_sac_code.trim() || null,
      sort_order:   idx,
    }))
    try {
      const result = await create.mutateAsync({
        patient_id:  selected.kind === 'patient' ? selected.id : null,
        lead_id:     selected.kind === 'lead'    ? selected.id : null,
        title:       title.trim(),
        notes:       notes.trim() || null,
        terms:       terms.trim() || null,
        valid_days:  parseInt(validDays, 10) || 14,
        items:       payloadItems,
        deposit_pct: depositPctNum,
        allow_emi:   allowEmi,
      })
      props.onOpenChange(false)
      navigate(`/quotes/${result.id}`)
    } catch (e: any) {
      setError(e?.response?.data?.detail ?? 'Failed to create quote')
    }
  }

  if (!props.open) return null

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-stone-900/40">
      <div className="flex h-full w-full max-w-3xl flex-col bg-white shadow-2xl">
        {/* ── Header ─────────────────────────────────────────────────────── */}
        <div className="flex items-center justify-between border-b border-stone-200 px-5 py-3">
          <div>
            <div className="font-display font-semibold tracking-tight text-lg text-stone-900">New quote</div>
            <div className="mt-0.5 text-[11px] text-stone-500">
              Creates a DRAFT. Send from the detail page.
            </div>
          </div>
          <button
            onClick={() => props.onOpenChange(false)}
            className="rounded-md p-1.5 text-stone-500 hover:bg-stone-100"
          >
            <X size={16} strokeWidth={1.75} />
          </button>
        </div>

        {/* ── Body ───────────────────────────────────────────────────────── */}
        <div className="flex-1 overflow-y-auto p-5">
          {/* Customer picker */}
          <Section title="Customer">
            <CustomerTypeahead
              selected={selected}
              onSelect={setSelected}
              onClear={() => setSelected(null)}
            />
          </Section>

          {/* Header */}
          <Section title="Quote details">
            <div className="grid grid-cols-2 gap-3">
              <Field label="Title *">
                <input
                  value={title}
                  onChange={e => setTitle(e.target.value)}
                  placeholder="e.g. Laser Hair Removal — 6 sessions"
                  className="w-full rounded-md border border-stone-200 px-2 py-1.5 text-[13px]"
                />
              </Field>
              <Field label="Valid for">
                <div className="flex items-center gap-1.5">
                  <input
                    type="number"
                    min={1} max={365}
                    value={validDays}
                    onChange={e => setValidDays(e.target.value)}
                    className="w-20 rounded-md border border-stone-200 px-2 py-1.5 text-[13px]"
                  />
                  <span className="text-[12px] text-stone-600">days</span>
                </div>
              </Field>
            </div>
            <Field label="Notes (optional, visible to customer)">
              <textarea
                value={notes} onChange={e => setNotes(e.target.value)}
                rows={2}
                className="w-full rounded-md border border-stone-200 px-2 py-1.5 text-[13px]"
              />
            </Field>
            <Field label="Terms & conditions (optional)">
              <textarea
                value={terms} onChange={e => setTerms(e.target.value)}
                rows={2} placeholder="Default: Payment due on receipt"
                className="w-full rounded-md border border-stone-200 px-2 py-1.5 text-[13px]"
              />
            </Field>
          </Section>

          {/* S8: Payment policy */}
          <Section title="Payment policy">
            <div className="grid grid-cols-2 gap-3">
              <Field label="Deposit on accept (optional)">
                <div className="flex items-center gap-1.5">
                  <input
                    type="number"
                    min={0} max={100}
                    value={depositPct}
                    onChange={e => setDepositPct(e.target.value)}
                    placeholder="0"
                    className="w-20 rounded-md border border-stone-200 px-2 py-1.5 text-right text-[13px]"
                  />
                  <span className="text-[12px] text-stone-600">%</span>
                  <span className="ml-2 text-[11px] text-stone-400">
                    Empty = pay full or pay later only
                  </span>
                </div>
              </Field>
              <Field label="EMI on customer accept page">
                <label className="flex cursor-pointer items-center gap-2 rounded-md border border-stone-200 bg-white px-2.5 py-1.5">
                  <input
                    type="checkbox"
                    checked={allowEmi}
                    onChange={e => setAllowEmi(e.target.checked)}
                    className="h-3.5 w-3.5"
                  />
                  <span className="text-[12px] text-stone-700">
                    Enable EMI (Razorpay Affordability)
                  </span>
                </label>
              </Field>
            </div>
          </Section>

          {/* Line items */}
          <Section title="Line items">
            <div className="space-y-2">
              {items.map((line, idx) => (
                <LineItemRow
                  key={line.id}
                  index={idx}
                  line={line}
                  computed={computeLine(line)}
                  onChange={patch => setLine(line.id, patch)}
                  onRemove={() => removeLine(line.id)}
                  disableRemove={items.length === 1}
                />
              ))}
            </div>
            <button
              onClick={addLine}
              className="mt-3 inline-flex items-center gap-1.5 rounded-md border border-dashed border-stone-300 px-3 py-1.5 text-[12px] text-stone-600 hover:border-stone-400 hover:text-stone-800"
            >
              <Plus size={13} strokeWidth={1.75} />
              Add line
            </button>

            {/* Totals */}
            <div className="mt-4 rounded-md bg-stone-50 p-3 text-[13px]">
              <TotalRow label="Subtotal"  value={fmtINR(totals.sub)} />
              <TotalRow label="Discount"  value={`– ${fmtINR(totals.discAmt)}`} />
              <TotalRow label="Tax (GST)" value={fmtINR(totals.taxAmt)} />
              <div className="mt-1 border-t border-stone-200 pt-1">
                <TotalRow label="Total"   value={fmtINR(totals.total)} grand />
              </div>
            </div>
          </Section>

          {error && (
            <div className="mt-3 rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-[12px] text-rose-700">
              {error}
            </div>
          )}
        </div>

        {/* ── Footer ─────────────────────────────────────────────────────── */}
        <div className="flex justify-end gap-2 border-t border-stone-200 bg-stone-50 px-5 py-3">
          <button
            onClick={() => props.onOpenChange(false)}
            className="rounded-md border border-stone-200 bg-white px-3 py-1.5 text-[13px] text-stone-700 hover:bg-stone-50"
          >
            Cancel
          </button>
          <button
            onClick={submit}
            disabled={create.isPending}
            className="rounded-md bg-stone-800 px-3 py-1.5 text-[13px] font-medium text-white hover:bg-stone-900 disabled:opacity-50"
          >
            {create.isPending ? 'Creating…' : 'Create draft'}
          </button>
        </div>
      </div>
    </div>
  )
}



// ── Subcomponents ───────────────────────────────────────────────────────────

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="mb-5">
      <div className="mb-2 text-[11px] uppercase tracking-wide text-stone-500">{title}</div>
      <div className="space-y-2">{children}</div>
    </div>
  )
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <div className="mb-1 text-[11px] text-stone-500">{label}</div>
      {children}
    </div>
  )
}

function LineItemRow(props: {
  index: number
  line: FormLineItem
  computed: { total: number }
  onChange: (patch: Partial<FormLineItem>) => void
  onRemove: () => void
  disableRemove: boolean
}) {
  const { line, computed } = props
  return (
    <div className="rounded-md border border-stone-200 bg-white p-2">
      <div className="grid grid-cols-12 gap-2">
        <div className="col-span-12">
          <input
            value={line.description}
            onChange={e => props.onChange({ description: e.target.value })}
            placeholder={`Item ${props.index + 1} description`}
            className="w-full rounded-md border border-stone-200 px-2 py-1.5 text-[12px]"
          />
        </div>
        <NumInput label="Qty"      value={line.quantity}    onChange={v => props.onChange({ quantity: v })}    cols={2} />
        <NumInput label="Price"    value={line.unit_price}  onChange={v => props.onChange({ unit_price: v })}  cols={3} />
        <NumInput label="Disc %"   value={line.discount_pct} onChange={v => props.onChange({ discount_pct: v })} cols={2} />
        <NumInput label="GST %"    value={line.tax_pct}     onChange={v => props.onChange({ tax_pct: v })}     cols={2} />
        <div className="col-span-2 flex flex-col">
          <div className="text-[10px] text-stone-500">Line total</div>
          <div className="mt-1 truncate text-[12px] font-mono text-stone-800">
            {fmtINR(computed.total)}
          </div>
        </div>
        <div className="col-span-1 flex justify-end">
          <button
            onClick={props.onRemove}
            disabled={props.disableRemove}
            className="text-stone-400 hover:text-rose-600 disabled:opacity-30"
            title="Remove line"
          >
            <Trash2 size={13} strokeWidth={1.75} />
          </button>
        </div>
      </div>
    </div>
  )
}

function NumInput(props: {
  label: string; value: string; onChange: (v: string) => void; cols: number
}) {
  return (
    <div className={`col-span-${props.cols}`}>
      <div className="text-[10px] text-stone-500">{props.label}</div>
      <input
        value={props.value}
        onChange={e => props.onChange(e.target.value)}
        className="mt-1 w-full rounded-md border border-stone-200 px-2 py-1 text-right text-[12px] font-mono"
      />
    </div>
  )
}

function TotalRow({ label, value, grand }: {
  label: string; value: string; grand?: boolean
}) {
  return (
    <div className={cn(
      'flex justify-between',
      grand ? 'text-[14px] font-semibold text-stone-900' : 'text-[12px] text-stone-700',
    )}>
      <span>{label}</span>
      <span className="font-mono">{value}</span>
    </div>
  )
}
