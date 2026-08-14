/**
 * HASTA — Point of Sale · Editorial Wellness
 *
 * Cashier screen — the iPad often gets turned around to the patient, so
 * visual polish on this page is patient-facing. Keep the density tight so
 * numbers fit at a glance, but lean warm and editorial on chrome.
 *
 * Layout (desktop):
 *   ┌────────────────────────────────────┬──────────────────────┐
 *   │ 1 · Patient dock                   │                      │
 *   │    (search OR selected + wallet)   │                      │
 *   │────────────────────────────────────│  Totals rail         │
 *   │ 2 · Line items                     │  Discount block      │
 *   │    header · rows · add-row         │  Payment splits      │
 *   │                                    │  Confirm CTA         │
 *   └────────────────────────────────────┴──────────────────────┘
 *
 * All 3 queries + 3 mutations preserved verbatim:
 *   useQuery  ['pos-patients', patientSearch]  → GET /patients
 *   useMutation applyGCMutation    → GET /wallet/gift-cards/:code
 *   useMutation applyPromoMutation → POST /wallet/promo-codes/validate
 *   useMutation checkoutMutation   → POST /pos/checkout
 */
import { useState, useMemo, useEffect } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import {
  Plus, Trash2, Tag, Gift, Check, Loader2, Search, Receipt, X,
  ChevronDown, ArrowDown, Sparkles,
} from 'lucide-react'
import axios from '@/lib/axios'
import { PatientWalletCard } from '@/components/patients/PatientWalletCard'
import { S9PatientBenefits } from '@/components/pos/S9PatientBenefits'
import { usePatientWallet } from '@/hooks/useReferrals'
import { toast } from '@/hooks/use-toast'
import { cn } from '@/lib/utils'

// ── Types ─────────────────────────────────────────────────────────────────────

interface Patient { id: string; full_name: string; phone: string; hac_code: string }
interface PatientListResponse { items: Patient[]; total: number }
interface QuickPOSResponse {
  invoice_id: string; invoice_number: string
  grand_total: number; amount_paid: number; balance_due: number
  receipt_number?: string; status: string
}

type PaymentMode = 'CASH' | 'CARD' | 'UPI' | 'BANK_TRANSFER'

interface LineItem {
  id: number
  description: string
  quantity: number
  unitPrice: number
  discountPct: number
  gstPct: number
  serviceCode: string
  // S10-02 — when set, this line is covered by a membership entitlement.
  // The line renders as ₹0 in totals and the POS payload sends both ids
  // so the backend can mint the redemption + zero the invoice line.
  membershipSubscriptionId?: string
  membershipServiceId?:      string
  membershipPlanName?:       string  // display-only
  // S15.6 — optional staff attribution. When set, drives commission
  // accrual directly. When unset, the engine falls back to the source
  // appointment's doctor_id, or counts as unattributed revenue.
  performedById?: string
}

interface Split {
  id: number
  paymentMethod: PaymentMode
  amount: string
  referenceNumber: string
}

// ── Helpers ───────────────────────────────────────────────────────────────────

let _id = 0
const uid = () => ++_id

function calcLine(li: LineItem) {
  // Membership-redemption lines are ₹0 across the board.
  if (li.membershipSubscriptionId) {
    return { gross: 0, discount: 0, taxable: 0, gst: 0, total: 0 }
  }
  const gross    = li.quantity * li.unitPrice
  const discount = gross * (li.discountPct / 100)
  const taxable  = gross - discount
  const gst      = taxable * (li.gstPct / 100)
  return { gross, discount, taxable, gst, total: taxable + gst }
}

function fmt(n: number) {
  return `₹${n.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}

const MODE_LABELS: Record<PaymentMode, string> = {
  CASH: 'Cash', CARD: 'Card', UPI: 'UPI', BANK_TRANSFER: 'Bank Transfer',
}

const MODE_TINTS: Record<PaymentMode, { bg: string; text: string }> = {
  CASH:           { bg: 'var(--mon-100)',    text: 'var(--mon-800)' },
  CARD:           { bg: 'var(--gold-100)',   text: 'var(--gold-800)' },
  UPI:            { bg: 'var(--kumkum-100)', text: 'var(--kumkum-700)' },
  BANK_TRANSFER:  { bg: 'var(--linen-200)',  text: 'var(--ink-700)' },
}

function initials(name: string): string {
  return name.split(' ').filter(Boolean).slice(0, 2).map(w => w[0]!.toUpperCase()).join('')
}

function avatarGradient(id: string): string {
  const g = [
    'linear-gradient(135deg, var(--mon-500), var(--mon-700))',
    'linear-gradient(135deg, var(--gold-400), var(--gold-600))',
    'linear-gradient(135deg, var(--kumkum-400), var(--kumkum-600))',
    'linear-gradient(135deg, var(--mon-400), var(--mon-600))',
  ]
  let h = 0
  for (let i = 0; i < id.length; i++) h = (h * 31 + id.charCodeAt(i)) | 0
  return g[Math.abs(h) % g.length]
}

// ═══════════════════════════════════════════════════════════════════════════
//  Main component
// ═══════════════════════════════════════════════════════════════════════════

export default function POSPage() {
  const qc = useQueryClient()

  // Patient selection
  const [patientSearch, setPatientSearch] = useState('')
  const [selectedPatient, setSelectedPatient] = useState<Patient | null>(null)

  // Line items
  const [lineItems, setLineItems] = useState<LineItem[]>([
    { id: uid(), description: '', quantity: 1, unitPrice: 0, discountPct: 0, gstPct: 18, serviceCode: '' },
  ])

  // Discounts
  const [gcCode, setGcCode] = useState('')
  const [promoCode, setPromoCode] = useState('')
  const [appliedGC, setAppliedGC] = useState<string | null>(null)
  const [appliedPromo, setAppliedPromo] = useState<string | null>(null)
  const [manualDiscount, setManualDiscount] = useState(0)
  const [walletApplied, setWalletApplied] = useState(0)  // S10-03

  // Payment splits
  const [splits, setSplits] = useState<Split[]>([
    { id: uid(), paymentMethod: 'CASH', amount: '', referenceNumber: '' },
  ])

  // Receipt
  const [receipt, setReceipt] = useState<QuickPOSResponse | null>(null)

  // Patient search
  const { data: patientData, isFetching: isSearching } = useQuery<PatientListResponse>({
    queryKey: ['pos-patients', patientSearch],
    queryFn: () => axios
      .get('/patients', { params: { search: patientSearch, page: 1, page_size: 8 } })
      .then(r => r.data),
    enabled: patientSearch.length >= 2,
  })
  const patients = patientData?.items ?? []

  // S15.6 — branch staff list for the "Performed by" picker on line rows.
  // Filtered to commission-earning roles (Doctor + Branch Manager by default;
  // a future enhancement could read the active commission rule to derive
  // this list precisely, but for v1 the typical clinic rule covers it).
  const { data: branchStaff = [] } = useQuery<Array<{
    id: string; full_name: string; role: string; is_active: boolean
  }>>({
    queryKey: ['pos-staff-for-attribution'],
    queryFn:  () => axios.get('/staff').then(r => r.data),
  })
  const eligibleStaff = useMemo(
    () => branchStaff
      .filter(s => s.is_active && (s.role === 'DOCTOR' || s.role === 'BRANCH_MGR'))
      .sort((a, b) => a.full_name.localeCompare(b.full_name)),
    [branchStaff],
  )

  // ── Calculations ─────────────────────────────────────────────────────────────

  const totals = useMemo(() => {
    const subtotal  = lineItems.reduce((s, li) => s + calcLine(li).gross, 0)
    const discount  = lineItems.reduce((s, li) => s + calcLine(li).discount, 0)
    const gst       = lineItems.reduce((s, li) => s + calcLine(li).gst, 0)
    const lineTotal = lineItems.reduce((s, li) => s + calcLine(li).total, 0)
    const afterWallet = lineTotal - manualDiscount - walletApplied
    return { subtotal, discount, gst, lineTotal, afterWallet: Math.max(0, afterWallet) }
  }, [lineItems, manualDiscount, walletApplied])

  const totalPaid = useMemo(
    () => splits.reduce((s, sp) => s + (parseFloat(sp.amount) || 0), 0),
    [splits],
  )
  const balanceDue = Math.max(0, totals.afterWallet - totalPaid)

  // ── Line item actions ────────────────────────────────────────────────────────

  function addLine() {
    setLineItems(prev => [...prev, {
      id: uid(), description: '', quantity: 1, unitPrice: 0, discountPct: 0, gstPct: 18, serviceCode: '',
    }])
  }
  function removeLine(id: number) {
    setLineItems(prev => prev.filter(li => li.id !== id))
  }
  function updateLine(id: number, field: keyof LineItem, value: string | number) {
    setLineItems(prev => prev.map(li => li.id === id ? { ...li, [field]: value } : li))
  }

  /**
   * S10-02: cashier hit "Use" on an entitlement row in the benefits panel.
   * Inject a ₹0 line item carrying the membership ids. On checkout the
   * backend mints the redemption + decrements the entitlement counter.
   *
   * Defensive: don't re-add the same (subscription, service) combo if
   * one's already in the cart — protects against double-tap.
   */
  function redeemFromMembership(input: {
    subscriptionId: string
    serviceId:      string
    planName:       string
    serviceName?:   string | null
  }) {
    const dup = lineItems.some(
      li => li.membershipSubscriptionId === input.subscriptionId
         && li.membershipServiceId === input.serviceId,
    )
    if (dup) {
      toast({
        title: 'Already in cart',
        description: 'This entitlement is already added — remove the line if you want to re-add.',
      })
      return
    }
    const desc = input.serviceName
      ? `${input.serviceName} (${input.planName})`
      : `${input.planName} · membership service`
    setLineItems(prev => [
      ...prev,
      {
        id: uid(),
        description: desc,
        quantity: 1,
        unitPrice: 0,
        discountPct: 0,
        gstPct: 0,
        serviceCode: '',
        membershipSubscriptionId: input.subscriptionId,
        membershipServiceId:      input.serviceId,
        membershipPlanName:       input.planName,
      },
    ])
    toast({ title: 'Membership redemption added', description: input.planName })
  }

  // ── Split actions ────────────────────────────────────────────────────────────

  function addSplit() {
    setSplits(prev => [...prev, {
      id: uid(), paymentMethod: 'CARD', amount: '', referenceNumber: '',
    }])
  }
  function removeSplit(id: number) {
    setSplits(prev => prev.filter(sp => sp.id !== id))
  }
  function updateSplit(id: number, field: keyof Split, value: string) {
    setSplits(prev => prev.map(sp => sp.id === id ? { ...sp, [field]: value } : sp))
  }
  function fillBalance(splitId: number) {
    const others = splits.filter(sp => sp.id !== splitId).reduce((s, sp) => s + (parseFloat(sp.amount) || 0), 0)
    const fill = Math.max(0, totals.afterWallet - others)
    updateSplit(splitId, 'amount', fill.toFixed(2))
  }

  // ── Mutations — data contracts unchanged from old file ─────────────────────

  const applyGCMutation = useMutation({
    mutationFn: async () => {
      const r = await axios.get(`/wallet/gift-cards/${gcCode.trim().toUpperCase()}`)
      return r.data
    },
    onSuccess: (gc) => {
      const available = Math.min(Number(gc.balance), totals.lineTotal)
      setManualDiscount(prev => Math.min(prev + available, totals.lineTotal))
      setAppliedGC(gcCode.trim().toUpperCase())
      toast({ title: `Gift card applied — ₹${available.toFixed(2)} off` })
    },
    onError: () => toast({ title: 'Gift card not found', variant: 'destructive' }),
  })

  const applyPromoMutation = useMutation({
    mutationFn: async () => {
      const r = await axios.post('/wallet/promo-codes/validate', {
        code: promoCode.trim().toUpperCase(),
        order_amount: totals.lineTotal,
        patient_id: selectedPatient?.id,
      })
      return r.data
    },
    onSuccess: (result) => {
      if (!result.valid) {
        toast({ title: result.message, variant: 'destructive' })
        return
      }
      setManualDiscount(prev => Math.min(prev + Number(result.discount_amount), totals.lineTotal))
      setAppliedPromo(promoCode.trim().toUpperCase())
      toast({ title: `Promo applied — ₹${result.discount_amount} off` })
    },
    onError: () => toast({ title: 'Promo validation failed', variant: 'destructive' }),
  })

  const checkoutMutation = useMutation({
    mutationFn: async () => {
      const body = {
        patientId: selectedPatient!.id,
        lineItems: lineItems
          .filter(li => li.description.trim())
          .map(li => ({
            description: li.description,
            quantity: li.quantity,
            unitPrice: li.unitPrice,
            discountPct: li.discountPct,
            gstPct: li.gstPct,
            serviceCode: li.serviceCode || undefined,
            itemType: li.membershipSubscriptionId
              ? 'MEMBERSHIP_REDEMPTION'
              : 'SERVICE',
            // S10-02 — pass-through for membership-covered lines
            membershipSubscriptionId: li.membershipSubscriptionId,
            membershipServiceId:      li.membershipServiceId,
            // S15.6 — optional staff attribution for commission. Empty
            // string from the dropdown becomes undefined here so the
            // backend treats it the same as "never set".
            performedById:            li.performedById?.trim() ? li.performedById : undefined,
          })),
        splits: splits
          .filter(sp => parseFloat(sp.amount) > 0)
          .map(sp => ({
            paymentMethod: sp.paymentMethod,
            amount: parseFloat(sp.amount),
            referenceNumber: sp.referenceNumber || undefined,
          })),
        giftCardCode: appliedGC || undefined,
        promoCode: appliedPromo || undefined,
        walletApplyAmount: walletApplied > 0 ? walletApplied : undefined,
      }
      const r = await axios.post('/pos/checkout', body)
      return r.data as QuickPOSResponse
    },
    onSuccess: (data) => {
      setReceipt(data)
      qc.invalidateQueries({ queryKey: ['invoices'] })
      // S10-02 — refresh wallet + entitlement counters after checkout.
      // Cheap to do unconditionally; matches what S9-Part-3 hooks key on.
      qc.invalidateQueries({ queryKey: ['patient-wallet', selectedPatient?.id] })
      qc.invalidateQueries({ queryKey: ['memberships-by-patient', selectedPatient?.id] })
    },
    onError: (err: any) => {
      toast({ title: err?.response?.data?.detail ?? 'Checkout failed', variant: 'destructive' })
    },
  })

  function resetPOS() {
    setSelectedPatient(null)
    setPatientSearch('')
    setLineItems([{ id: uid(), description: '', quantity: 1, unitPrice: 0, discountPct: 0, gstPct: 18, serviceCode: '' }])
    setSplits([{ id: uid(), paymentMethod: 'CASH', amount: '', referenceNumber: '' }])
    setGcCode(''); setPromoCode('')
    setAppliedGC(null); setAppliedPromo(null)
    setManualDiscount(0)
    setWalletApplied(0)
    setReceipt(null)
  }

  function clearDiscount() {
    setAppliedGC(null); setAppliedPromo(null); setManualDiscount(0)
    setWalletApplied(0)
    setGcCode(''); setPromoCode('')
  }

  const canCheckout = Boolean(
    selectedPatient &&
    lineItems.some(li => li.description.trim() && li.unitPrice > 0) &&
    splits.some(sp => parseFloat(sp.amount) > 0) &&
    Math.abs(balanceDue) < 0.02,
  )

  // Receipt screen takes over the whole page
  if (receipt) {
    return <ReceiptSuccess receipt={receipt} patientName={selectedPatient?.full_name ?? '—'} onNewSale={resetPOS} />
  }

  return (
    <div
      className="flex h-full overflow-hidden page-fade"
      style={{ background: 'var(--linen-50)' }}
    >
      {/* ════ LEFT · PATIENT + LINE ITEMS ════════════════════════════════ */}
      <div className="flex-1 flex flex-col overflow-y-auto min-w-0">
        <div className="px-8 pt-8 pb-4">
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
            Point of sale
          </h1>
          <p className="mt-1.5" style={{ fontSize: '13px', color: 'var(--ink-500)' }}>
            Build the cart, apply credits, take payment.
          </p>
        </div>

        <div className="px-8 pb-8 space-y-5">
          <PatientDock
            selected={selectedPatient}
            search={patientSearch}
            onSearchChange={setPatientSearch}
            results={patients}
            isSearching={isSearching}
            onSelect={(p) => { setSelectedPatient(p); setPatientSearch('') }}
            onClear={() => setSelectedPatient(null)}
            onRedeemMembership={redeemFromMembership}
          />

          <LineItemsPanel
            items={lineItems}
            onAdd={addLine}
            onRemove={removeLine}
            onUpdate={updateLine}
            staff={eligibleStaff}                                 /* S15.6 */
          />
        </div>
      </div>

      {/* ════ RIGHT · TOTALS RAIL ════════════════════════════════════════ */}
      <aside
        className="w-[360px] shrink-0 flex flex-col overflow-y-auto"
        style={{
          background: 'white',
          borderLeft: '1px solid var(--linen-300)',
        }}
      >
        <div className="flex-1 p-6 space-y-5">
          <TotalsBlock
            subtotal={totals.subtotal}
            discount={totals.discount}
            gst={totals.gst}
            manualDiscount={manualDiscount}
            appliedGC={appliedGC}
            appliedPromo={appliedPromo}
            afterWallet={totals.afterWallet}
            unattributedLineCount={
              lineItems.filter(li =>
                li.description.trim() &&
                !li.membershipSubscriptionId &&
                !li.performedById
              ).length
            }
          />

          <DiscountBlock
            gcCode={gcCode}
            setGcCode={setGcCode}
            promoCode={promoCode}
            setPromoCode={setPromoCode}
            appliedGC={appliedGC}
            appliedPromo={appliedPromo}
            applyGC={() => applyGCMutation.mutate()}
            applyPromo={() => applyPromoMutation.mutate()}
            gcBusy={applyGCMutation.isPending}
            promoBusy={applyPromoMutation.isPending}
            patientSelected={Boolean(selectedPatient)}
            onClear={clearDiscount}
          />

          <WalletApplyBlock
            patientId={selectedPatient?.id ?? null}
            walletApplied={walletApplied}
            onApply={setWalletApplied}
            cartTotal={totals.lineTotal - manualDiscount}
          />

          <PaymentBlock
            splits={splits}
            total={totals.afterWallet}
            totalPaid={totalPaid}
            balanceDue={balanceDue}
            onAdd={addSplit}
            onRemove={removeSplit}
            onUpdate={updateSplit}
            onFill={fillBalance}
          />
        </div>

        {/* Sticky confirm footer */}
        <div
          className="p-6 space-y-2"
          style={{ borderTop: '1px solid var(--linen-300)', background: 'var(--linen-50)' }}
        >
          <button
            onClick={() => checkoutMutation.mutate()}
            disabled={!canCheckout || checkoutMutation.isPending}
            className="w-full inline-flex items-center justify-center gap-2 rounded-full py-3 text-[14px] font-medium transition-all duration-considered ease-considered active:scale-[.99] disabled:opacity-45 disabled:cursor-not-allowed"
            style={{
              background: canCheckout ? 'var(--mon-800)' : 'var(--ink-300)',
              color: 'var(--linen-50)',
              boxShadow: canCheckout ? '0 2px 6px rgba(11,24,17,0.28)' : 'none',
              letterSpacing: '-0.005em',
            }}
          >
            {checkoutMutation.isPending ? (
              <>
                <Loader2 size={15} className="animate-spin" />
                Processing…
              </>
            ) : (
              <>
                <Receipt size={15} />
                Confirm {fmt(totals.afterWallet)}
              </>
            )}
          </button>

          <p
            className="text-center"
            style={{ fontSize: '11px', color: 'var(--ink-400)', lineHeight: 1.5 }}
          >
            {!selectedPatient
              ? 'Select a patient to begin checkout'
              : !lineItems.some(li => li.description.trim() && li.unitPrice > 0)
                ? 'Add at least one line item'
                : balanceDue > 0.02
                  ? `Enter payment amounts totalling ${fmt(totals.afterWallet)}`
                  : 'All set — ready to take payment'}
          </p>
        </div>
      </aside>
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Patient dock
// ═══════════════════════════════════════════════════════════════════════════

function PatientDock({
  selected, search, onSearchChange, results, isSearching, onSelect, onClear,
  onRedeemMembership,
}: {
  selected: Patient | null
  search: string
  onSearchChange: (s: string) => void
  results: Patient[]
  isSearching: boolean
  onSelect: (p: Patient) => void
  onClear: () => void
  onRedeemMembership?: (input: {
    subscriptionId: string
    serviceId:      string
    planName:       string
  }) => void
}) {
  if (selected) {
    return (
      <section
        className="rounded-2xl overflow-hidden"
        style={{
          background: 'white',
          border: '1px solid var(--linen-300)',
          boxShadow: 'var(--shadow-sm)',
        }}
      >
        <div className="p-5 flex items-center gap-4">
          <div
            className="w-12 h-12 rounded-full flex items-center justify-center text-[13px] font-semibold shrink-0"
            style={{
              background: avatarGradient(selected.id),
              color: 'var(--linen-50)',
              letterSpacing: '0.02em',
              boxShadow: '0 1px 3px rgba(11,24,17,0.2)',
            }}
          >
            {initials(selected.full_name)}
          </div>
          <div className="flex-1 min-w-0">
            <p
              className="truncate"
              style={{
                fontFamily: 'var(--font-display)',
                fontSize: '18px',
                fontWeight: 400,
                color: 'var(--ink-900)',
                letterSpacing: '-0.01em',
              }}
            >
              {selected.full_name}
            </p>
            <p
              className="mt-0.5"
              style={{ fontSize: '12px', color: 'var(--ink-500)' }}
            >
              <span>{selected.phone}</span>
              <span
                className="mx-2"
                style={{ color: 'var(--ink-300)' }}
              >
                ·
              </span>
              <span style={{ fontFamily: 'var(--font-mono)', color: 'var(--mon-700)' }}>
                {selected.hac_code}
              </span>
            </p>
          </div>
          <button
            onClick={onClear}
            className="w-8 h-8 rounded-full flex items-center justify-center transition-colors duration-decisive"
            style={{ color: 'var(--ink-500)', background: 'var(--linen-100)' }}
            onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-200)' }}
            onMouseLeave={(e) => { e.currentTarget.style.background = 'var(--linen-100)' }}
            aria-label="Clear patient"
          >
            <X size={14} />
          </button>
        </div>

        <div
          className="px-5 py-4 space-y-3"
          style={{ borderTop: '1px solid var(--linen-200)', background: 'var(--linen-50)' }}
        >
          <PatientWalletCard patientId={selected.id} compact />
          <S9PatientBenefits
            patientId={selected.id}
            onRedeem={onRedeemMembership}
          />
        </div>
      </section>
    )
  }

  return (
    <section
      className="rounded-2xl overflow-hidden"
      style={{
        background: 'white',
        border: '1px solid var(--linen-300)',
        boxShadow: 'var(--shadow-sm)',
      }}
    >
      <div className="p-5">
        <label
          className="block mb-2"
          style={{
            fontSize: '10.5px',
            fontWeight: 600,
            letterSpacing: '0.14em',
            color: 'var(--ink-500)',
            textTransform: 'uppercase',
          }}
        >
          Patient
        </label>

        <div className="relative">
          <Search
            size={15}
            className="absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none"
            style={{ color: 'var(--ink-400)' }}
          />
          <input
            type="text"
            value={search}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="Search name, phone or HAC code…"
            autoFocus
            className="w-full rounded-lg pl-10 pr-4 py-2.5 text-[13.5px] transition-shadow duration-considered"
            style={{
              background: 'white',
              border: '1px solid var(--linen-300)',
              color: 'var(--ink-900)',
              letterSpacing: '-0.005em',
            }}
            onFocus={(e) => {
              e.currentTarget.style.borderColor = 'var(--mon-500)'
              e.currentTarget.style.boxShadow = '0 0 0 3px rgba(46,79,61,0.14)'
            }}
            onBlur={(e) => {
              e.currentTarget.style.borderColor = 'var(--linen-300)'
              e.currentTarget.style.boxShadow = 'none'
            }}
          />
          {isSearching && (
            <Loader2
              size={13}
              className="absolute right-3.5 top-1/2 -translate-y-1/2 animate-spin"
              style={{ color: 'var(--ink-400)' }}
            />
          )}
        </div>

        {search.length > 0 && search.length < 2 && (
          <p className="mt-2" style={{ fontSize: '11.5px', color: 'var(--ink-400)' }}>
            Keep typing — at least 2 characters.
          </p>
        )}

        {results.length > 0 && (
          <div
            className="mt-3 rounded-lg overflow-hidden"
            style={{ border: '1px solid var(--linen-300)' }}
          >
            {results.map((p, i) => (
              <button
                key={p.id}
                onClick={() => onSelect(p)}
                className="w-full px-3.5 py-2.5 text-left flex items-center gap-3 transition-colors duration-decisive"
                style={{
                  background: 'white',
                  borderTop: i > 0 ? '1px solid var(--linen-200)' : 'none',
                }}
                onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-50)' }}
                onMouseLeave={(e) => { e.currentTarget.style.background = 'white' }}
              >
                <div
                  className="w-8 h-8 rounded-full flex items-center justify-center text-[10.5px] font-semibold shrink-0"
                  style={{
                    background: avatarGradient(p.id),
                    color: 'var(--linen-50)',
                    letterSpacing: '0.02em',
                  }}
                >
                  {initials(p.full_name)}
                </div>
                <div className="min-w-0 flex-1">
                  <div
                    className="truncate"
                    style={{
                      fontSize: '13.5px',
                      fontWeight: 500,
                      color: 'var(--ink-900)',
                      letterSpacing: '-0.005em',
                    }}
                  >
                    {p.full_name}
                  </div>
                  <div style={{ fontSize: '11.5px', color: 'var(--ink-500)' }}>
                    {p.phone}
                  </div>
                </div>
                <span
                  style={{
                    fontSize: '11px',
                    fontFamily: 'var(--font-mono)',
                    color: 'var(--mon-700)',
                    letterSpacing: '0.02em',
                  }}
                >
                  {p.hac_code}
                </span>
              </button>
            ))}
          </div>
        )}

        {search.length >= 2 && !isSearching && results.length === 0 && (
          <p className="mt-3" style={{ fontSize: '12px', color: 'var(--ink-400)' }}>
            No patients matching “{search}”.
          </p>
        )}
      </div>
    </section>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Line items
// ═══════════════════════════════════════════════════════════════════════════

const LINE_COLS = 'grid-cols-[1fr_72px_110px_72px_64px_36px]'

function LineItemsPanel({
  items, onAdd, onRemove, onUpdate, staff,
}: {
  items: LineItem[]
  onAdd: () => void
  onRemove: (id: number) => void
  onUpdate: (id: number, field: keyof LineItem, value: string | number) => void
  /** S15.6 — commission-earning staff for the inline "Performed by" picker.
   *  Empty list is fine; the picker simply renders no options and the
   *  line gets attributed via the appointment doctor fallback (or stays
   *  unattributed). */
  staff: Array<{ id: string; full_name: string; role: string }>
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
      <div
        className="flex items-center justify-between px-5 pt-5 pb-3"
        style={{ borderBottom: '1px solid var(--linen-200)' }}
      >
        <div>
          <h3
            style={{
              fontFamily: 'var(--font-display)',
              fontSize: '17px',
              color: 'var(--ink-900)',
              letterSpacing: '-0.01em',
            }}
          >
            Line items
          </h3>
          <p className="mt-0.5" style={{ fontSize: '11.5px', color: 'var(--ink-400)' }}>
            Enter service or product, quantity and price.
          </p>
        </div>
        <button
          onClick={onAdd}
          className="inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-[12px] transition-colors duration-considered"
          style={{
            background: 'white',
            border: '1px solid var(--linen-300)',
            color: 'var(--ink-800)',
            fontWeight: 500,
            letterSpacing: '-0.005em',
          }}
          onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-100)' }}
          onMouseLeave={(e) => { e.currentTarget.style.background = 'white' }}
        >
          <Plus size={12} />
          Add row
        </button>
      </div>

      {/* Column header */}
      <div
        className={cn('grid gap-2 px-5 py-2.5', LINE_COLS)}
        style={{ background: 'var(--linen-50)', borderBottom: '1px solid var(--linen-200)' }}
      >
        {['Description', 'Qty', 'Unit price', 'Disc %', 'GST %', ''].map((c, i) => (
          <div
            key={i}
            style={{
              fontSize: '10px',
              fontWeight: 600,
              letterSpacing: '0.14em',
              textTransform: 'uppercase',
              color: 'var(--ink-400)',
              fontFamily: 'var(--font-mono)',
            }}
          >
            {c}
          </div>
        ))}
      </div>

      {/* Rows */}
      <div className="px-5 py-3 space-y-2">
        {items.map(li => {
          const { total } = calcLine(li)
          return (
            <div key={li.id}>
              <div className={cn('grid gap-2 items-center', LINE_COLS)}>
                <LineInput
                  value={li.description}
                  onChange={(v) => onUpdate(li.id, 'description', v)}
                  placeholder="e.g. HydraFacial · Signature"
                />
                <LineInput
                  value={String(li.quantity)}
                  type="number"
                  onChange={(v) => onUpdate(li.id, 'quantity', parseFloat(v) || 1)}
                  align="center"
                />
                <LineInput
                  value={String(li.unitPrice || '')}
                  type="number"
                  onChange={(v) => onUpdate(li.id, 'unitPrice', parseFloat(v) || 0)}
                  placeholder="0.00"
                  mono
                  prefix="₹"
                />
                <LineInput
                  value={String(li.discountPct)}
                  type="number"
                  onChange={(v) => onUpdate(li.id, 'discountPct', parseFloat(v) || 0)}
                  align="center"
                />
                <LineInput
                  value={String(li.gstPct)}
                  type="number"
                  onChange={(v) => onUpdate(li.id, 'gstPct', parseFloat(v) || 0)}
                  align="center"
                />
                <button
                  onClick={() => onRemove(li.id)}
                  className="w-8 h-8 rounded-full flex items-center justify-center transition-colors duration-decisive"
                  style={{ color: 'var(--ink-400)' }}
                  onMouseEnter={(e) => {
                    e.currentTarget.style.background = 'var(--kumkum-50)'
                    e.currentTarget.style.color = 'var(--kumkum-600)'
                  }}
                  onMouseLeave={(e) => {
                    e.currentTarget.style.background = 'transparent'
                    e.currentTarget.style.color = 'var(--ink-400)'
                  }}
                  aria-label="Remove line"
                >
                  <Trash2 size={13} />
                </button>
              </div>
              {/* Per-line total */}
              {total > 0 && (
                <div
                  className="mt-1 text-right pr-12"
                  style={{
                    fontSize: '11px',
                    fontFamily: 'var(--font-mono)',
                    color: 'var(--ink-500)',
                    letterSpacing: '0.02em',
                  }}
                >
                  = {fmt(total)}
                </div>
              )}
              {/* S15.6 — inline "Performed by" picker. Optional. Only on
                  real, commissionable lines (description set, no membership
                  redemption flag). Helps the cashier attribute commission
                  without forcing a separate step. */}
              {li.description.trim() && !li.membershipSubscriptionId && staff.length > 0 && (
                <div
                  className="mt-1 flex items-center gap-1.5"
                  style={{
                    fontSize: '11px',
                    color: 'var(--ink-500)',
                  }}
                >
                  <span style={{ letterSpacing: '0.02em' }}>Performed by</span>
                  <select
                    value={li.performedById ?? ''}
                    onChange={(e) => onUpdate(li.id, 'performedById', e.target.value)}
                    className="rounded-md px-2 py-0.5"
                    style={{
                      fontSize: '11px',
                      border: '1px solid var(--linen-300)',
                      background: li.performedById ? 'var(--linen-50)' : 'white',
                      color: 'var(--ink-700)',
                    }}
                  >
                    <option value="">— optional —</option>
                    {staff.map(s => (
                      <option key={s.id} value={s.id}>
                        {s.full_name}
                      </option>
                    ))}
                  </select>
                </div>
              )}
            </div>
          )
        })}
      </div>
    </section>
  )
}

function LineInput({
  value, onChange, placeholder, type = 'text', align = 'left', mono, prefix,
}: {
  value: string
  onChange: (v: string) => void
  placeholder?: string
  type?: 'text' | 'number'
  align?: 'left' | 'center'
  mono?: boolean
  prefix?: string
}) {
  return (
    <div className="relative">
      {prefix && (
        <span
          className="absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none"
          style={{ fontSize: '12px', color: 'var(--ink-400)' }}
        >
          {prefix}
        </span>
      )}
      <input
        type={type}
        value={value}
        placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)}
        className="w-full rounded-lg px-2.5 py-1.5 text-[13px] transition-shadow duration-considered"
        style={{
          background: 'white',
          border: '1px solid var(--linen-300)',
          color: 'var(--ink-900)',
          textAlign: align,
          fontFamily: mono ? 'var(--font-mono)' : 'var(--font-sans)',
          letterSpacing: mono ? '0.02em' : '-0.005em',
          paddingLeft: prefix ? 22 : undefined,
        }}
        onFocus={(e) => {
          e.currentTarget.style.borderColor = 'var(--mon-500)'
          e.currentTarget.style.boxShadow = '0 0 0 3px rgba(46,79,61,0.14)'
        }}
        onBlur={(e) => {
          e.currentTarget.style.borderColor = 'var(--linen-300)'
          e.currentTarget.style.boxShadow = 'none'
        }}
      />
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Totals block
// ═══════════════════════════════════════════════════════════════════════════

function TotalsBlock({
  subtotal, discount, gst, manualDiscount, appliedGC, appliedPromo, afterWallet,
  unattributedLineCount,
}: {
  subtotal: number
  discount: number
  gst: number
  manualDiscount: number
  appliedGC: string | null
  appliedPromo: string | null
  afterWallet: number
  /** S15.6 — number of real, non-membership lines lacking performedById.
   *  Informational; rendered as a small note near "Total due". Not a
   *  blocker — cashier may finalize without it. */
  unattributedLineCount: number
}) {
  return (
    <div>
      <SectionLabel>Summary</SectionLabel>

      <div
        className="mt-3 space-y-2.5"
        style={{ fontSize: '13px' }}
      >
        <Row label="Subtotal" value={fmt(subtotal)} muted />
        {discount > 0 && (
          <Row
            label="Line discounts"
            value={`− ${fmt(discount)}`}
            tint="var(--gold-700)"
          />
        )}
        <Row label="GST" value={fmt(gst)} muted />
        {manualDiscount > 0 && (
          <Row
            icon={<Gift size={12} />}
            label={
              appliedGC ? `Gift card · ${appliedGC}`
              : appliedPromo ? `Promo · ${appliedPromo}`
              : 'Wallet discount'
            }
            value={`− ${fmt(manualDiscount)}`}
            tint="var(--mon-700)"
          />
        )}
      </div>

      <div
        className="mt-4 pt-4 flex items-baseline justify-between"
        style={{ borderTop: '1px solid var(--linen-300)' }}
      >
        <span
          style={{
            fontSize: '10.5px',
            fontWeight: 600,
            letterSpacing: '0.14em',
            textTransform: 'uppercase',
            color: 'var(--ink-500)',
          }}
        >
          Total due
        </span>
        <span
          style={{
            fontFamily: 'var(--font-display)',
            fontSize: '28px',
            fontWeight: 400,
            color: 'var(--ink-900)',
            letterSpacing: '-0.02em',
            lineHeight: 1,
          }}
        >
          {fmt(afterWallet)}
        </span>
      </div>

      {/* S15.6 — non-blocking attribution hint */}
      {unattributedLineCount > 0 && (
        <div
          className="mt-2 px-2.5 py-1.5 rounded-md"
          style={{
            fontSize: '11px',
            color: 'var(--gold-800)',
            background: 'var(--gold-50)',
            border: '1px solid var(--gold-200)',
            letterSpacing: '0.01em',
            lineHeight: 1.4,
          }}
        >
          {unattributedLineCount} {unattributedLineCount === 1 ? 'line has' : 'lines have'} no
          performer set — will fall back to the appointment doctor or count
          as unattributed branch revenue.
        </div>
      )}
    </div>
  )
}

function Row({
  label, value, muted, tint, icon,
}: {
  label: string
  value: string
  muted?: boolean
  tint?: string
  icon?: React.ReactNode
}) {
  return (
    <div className="flex items-center justify-between">
      <span
        className="inline-flex items-center gap-1.5"
        style={{ color: tint ?? (muted ? 'var(--ink-500)' : 'var(--ink-800)') }}
      >
        {icon}
        {label}
      </span>
      <span
        style={{
          fontFamily: 'var(--font-mono)',
          color: tint ?? 'var(--ink-900)',
          fontWeight: 500,
          letterSpacing: '0.02em',
        }}
      >
        {value}
      </span>
    </div>
  )
}

function SectionLabel({ children }: { children: React.ReactNode }) {
  return (
    <p
      style={{
        fontSize: '10px',
        fontWeight: 600,
        letterSpacing: '0.14em',
        color: 'var(--ink-400)',
        textTransform: 'uppercase',
      }}
    >
      {children}
    </p>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Discount block
// ═══════════════════════════════════════════════════════════════════════════

function DiscountBlock({
  gcCode, setGcCode, promoCode, setPromoCode,
  appliedGC, appliedPromo, applyGC, applyPromo,
  gcBusy, promoBusy, patientSelected, onClear,
}: {
  gcCode: string
  setGcCode: (v: string) => void
  promoCode: string
  setPromoCode: (v: string) => void
  appliedGC: string | null
  appliedPromo: string | null
  applyGC: () => void
  applyPromo: () => void
  gcBusy: boolean
  promoBusy: boolean
  patientSelected: boolean
  onClear: () => void
}) {
  const hasAny = Boolean(appliedGC || appliedPromo)
  return (
    <div>
      <SectionLabel>Apply discount</SectionLabel>

      <div className="mt-3 space-y-2.5">
        <CodeInput
          icon={<Gift size={13} />}
          value={gcCode}
          onChange={(v) => setGcCode(v.toUpperCase())}
          placeholder="GC-XXXX-XXXX-XXXX"
          applied={appliedGC}
          onApply={applyGC}
          busy={gcBusy}
          disabled={false}
        />
        <CodeInput
          icon={<Tag size={13} />}
          value={promoCode}
          onChange={(v) => setPromoCode(v.toUpperCase())}
          placeholder="Promo code"
          applied={appliedPromo}
          onApply={applyPromo}
          busy={promoBusy}
          disabled={!patientSelected}
          disabledHint={!patientSelected ? 'Select a patient first' : undefined}
        />
      </div>

      {hasAny && (
        <button
          onClick={onClear}
          className="mt-3 inline-flex items-center gap-1 text-[11px] transition-colors duration-decisive"
          style={{ color: 'var(--kumkum-600)' }}
        >
          <X size={11} />
          Remove discount
        </button>
      )}
    </div>
  )
}

function CodeInput({
  icon, value, onChange, placeholder, applied, onApply, busy, disabled, disabledHint,
}: {
  icon: React.ReactNode
  value: string
  onChange: (v: string) => void
  placeholder: string
  applied: string | null
  onApply: () => void
  busy: boolean
  disabled: boolean
  disabledHint?: string
}) {
  if (applied) {
    return (
      <div
        className="rounded-lg px-3 py-2 flex items-center gap-2"
        style={{
          background: 'var(--mon-100)',
          border: '1px solid var(--mon-200)',
        }}
      >
        <Check size={13} style={{ color: 'var(--mon-700)' }} />
        <span
          className="flex-1 truncate"
          style={{
            fontFamily: 'var(--font-mono)',
            fontSize: '12px',
            color: 'var(--mon-800)',
            letterSpacing: '0.02em',
          }}
        >
          {applied}
        </span>
        <span
          style={{
            fontSize: '10.5px',
            color: 'var(--mon-700)',
            textTransform: 'uppercase',
            letterSpacing: '0.1em',
            fontWeight: 500,
          }}
        >
          Applied
        </span>
      </div>
    )
  }

  return (
    <div>
      <div className="flex gap-1.5">
        <div className="relative flex-1">
          <span
            className="absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none"
            style={{ color: 'var(--ink-400)' }}
          >
            {icon}
          </span>
          <input
            type="text"
            value={value}
            onChange={(e) => onChange(e.target.value)}
            placeholder={placeholder}
            disabled={disabled}
            className="w-full rounded-lg pl-9 pr-3 py-1.5 text-[12.5px] transition-shadow duration-considered disabled:opacity-50 disabled:cursor-not-allowed"
            style={{
              background: 'white',
              border: '1px solid var(--linen-300)',
              color: 'var(--ink-900)',
              fontFamily: 'var(--font-mono)',
              letterSpacing: '0.02em',
            }}
            onFocus={(e) => {
              e.currentTarget.style.borderColor = 'var(--mon-500)'
              e.currentTarget.style.boxShadow = '0 0 0 3px rgba(46,79,61,0.14)'
            }}
            onBlur={(e) => {
              e.currentTarget.style.borderColor = 'var(--linen-300)'
              e.currentTarget.style.boxShadow = 'none'
            }}
          />
        </div>
        <button
          onClick={onApply}
          disabled={!value || disabled || busy}
          className="px-3 rounded-lg text-[12px] transition-colors duration-decisive disabled:opacity-40 disabled:cursor-not-allowed"
          style={{
            background: 'var(--ink-900)',
            color: 'var(--linen-50)',
            fontWeight: 500,
            letterSpacing: '-0.005em',
          }}
        >
          {busy ? <Loader2 size={13} className="animate-spin" /> : 'Apply'}
        </button>
      </div>
      {disabledHint && (
        <p className="mt-1.5" style={{ fontSize: '10.5px', color: 'var(--ink-400)' }}>
          {disabledHint}
        </p>
      )}
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Wallet apply block (S10-03)
// ═══════════════════════════════════════════════════════════════════════════

function WalletApplyBlock({
  patientId, walletApplied, onApply, cartTotal,
}: {
  patientId: string | null
  walletApplied: number
  onApply: (amount: number) => void
  cartTotal: number
}) {
  // Avoid a query when there's no patient selected
  const walletQ = usePatientWallet(patientId ?? undefined)
  const [draft, setDraft] = useState<string>('')

  if (!patientId) return null

  const available = walletQ.data?.balance ? parseFloat(walletQ.data.balance) : 0
  // Nothing useful to show if the patient has no wallet credit and
  // nothing applied — keep the rail clean.
  if (available <= 0 && walletApplied <= 0) return null

  // Cap is min(available, current cart total). The backend re-clamps
  // to balance_due, but UI should not let the cashier ask for more
  // than the cart costs in the first place.
  const cap = Math.min(available, Math.max(cartTotal, 0))

  const apply = () => {
    const n = parseFloat(draft)
    if (!Number.isFinite(n) || n <= 0) {
      toast({ title: 'Enter a positive amount', variant: 'destructive' })
      return
    }
    if (n > cap) {
      toast({
        title: 'Amount too high',
        description: `Available: ₹${cap.toFixed(2)}`,
        variant: 'destructive',
      })
      return
    }
    onApply(n)
    setDraft('')
  }

  const remove = () => {
    onApply(0)
    setDraft('')
  }

  return (
    <section
      className="rounded-2xl overflow-hidden"
      style={{
        background: 'white',
        border: '1px solid var(--linen-300)',
        boxShadow: 'var(--shadow-sm)',
      }}
    >
      <div className="px-5 pt-4 pb-3" style={{ borderBottom: '1px solid var(--linen-200)' }}>
        <h3
          style={{
            fontFamily: 'var(--font-display)',
            fontSize: '15px',
            color: 'var(--ink-900)',
            letterSpacing: '-0.01em',
          }}
        >
          Wallet credit
        </h3>
        <p className="mt-0.5 text-[11.5px]" style={{ color: 'var(--ink-500)' }}>
          Available: ₹{available.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
        </p>
      </div>
      <div className="px-5 py-3">
        {walletApplied > 0 ? (
          <div className="flex items-center justify-between">
            <div>
              <div className="text-[11px] uppercase tracking-wider" style={{ color: 'var(--ink-500)' }}>
                Applied
              </div>
              <div
                style={{
                  fontFamily: 'var(--font-display)',
                  fontSize: '22px',
                  fontWeight: 350,
                  color: 'var(--ink-900)',
                  lineHeight: 1,
                }}
              >
                − ₹{walletApplied.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
              </div>
            </div>
            <button
              onClick={remove}
              className="text-[11.5px] underline"
              style={{ color: 'var(--ink-500)' }}
            >
              Remove
            </button>
          </div>
        ) : (
          <div className="flex items-center gap-2">
            <input
              type="number"
              value={draft}
              onChange={e => setDraft(e.target.value)}
              placeholder={`up to ₹${cap.toFixed(0)}`}
              min={0}
              max={cap}
              step="0.01"
              className="flex-1 rounded-md border px-3 py-2 text-[13px]"
              style={{ borderColor: 'var(--linen-300)' }}
            />
            <button
              onClick={apply}
              disabled={!draft || cap <= 0}
              className="px-3 py-2 rounded-md text-[12.5px] font-medium transition-colors"
              style={{
                background: cap > 0 ? 'var(--ink-900)' : 'var(--linen-200)',
                color: cap > 0 ? 'var(--linen-50)' : 'var(--ink-400)',
              }}
            >
              Apply
            </button>
          </div>
        )}
      </div>
    </section>
  )
}


// ═══════════════════════════════════════════════════════════════════════════
//  Payment block
// ═══════════════════════════════════════════════════════════════════════════

function PaymentBlock({
  splits, total, totalPaid, balanceDue, onAdd, onRemove, onUpdate, onFill,
}: {
  splits: Split[]
  total: number
  totalPaid: number
  balanceDue: number
  onAdd: () => void
  onRemove: (id: number) => void
  onUpdate: (id: number, field: keyof Split, value: string) => void
  onFill: (id: number) => void
}) {
  const paid = totalPaid >= total - 0.01

  return (
    <div>
      <div className="flex items-center justify-between">
        <SectionLabel>Payment</SectionLabel>
        <button
          onClick={onAdd}
          className="inline-flex items-center gap-1 text-[11px] transition-colors duration-decisive"
          style={{ color: 'var(--mon-700)' }}
        >
          <Plus size={11} />
          Split
        </button>
      </div>

      <div className="mt-3 space-y-3">
        {splits.map((sp) => (
          <SplitRow
            key={sp.id}
            split={sp}
            canRemove={splits.length > 1}
            onChange={(field, value) => onUpdate(sp.id, field, value)}
            onRemove={() => onRemove(sp.id)}
            onFill={() => onFill(sp.id)}
          />
        ))}
      </div>

      <div
        className="mt-4 pt-3 space-y-1.5"
        style={{ borderTop: '1px solid var(--linen-300)', fontSize: '12.5px' }}
      >
        <Row
          label="Paid"
          value={fmt(totalPaid)}
          tint={paid ? 'var(--mon-700)' : undefined}
          muted={!paid}
        />
        {balanceDue > 0.01 && (
          <Row
            label="Remaining"
            value={fmt(balanceDue)}
            tint="var(--gold-700)"
          />
        )}
      </div>
    </div>
  )
}

function SplitRow({
  split, canRemove, onChange, onRemove, onFill,
}: {
  split: Split
  canRemove: boolean
  onChange: (field: keyof Split, value: string) => void
  onRemove: () => void
  onFill: () => void
}) {
  const needsRef = split.paymentMethod !== 'CASH'
  const tint = MODE_TINTS[split.paymentMethod]

  return (
    <div
      className="rounded-lg p-2.5 space-y-2"
      style={{
        background: 'var(--linen-50)',
        border: '1px solid var(--linen-300)',
      }}
    >
      <div className="flex items-center gap-2">
        {/* Mode select — custom native select styled */}
        <div className="relative">
          <select
            value={split.paymentMethod}
            onChange={(e) => onChange('paymentMethod', e.target.value)}
            className="appearance-none rounded-md pl-2.5 pr-7 py-1.5 text-[12px] cursor-pointer"
            style={{
              background: tint.bg,
              color: tint.text,
              border: 'none',
              fontWeight: 500,
              letterSpacing: '-0.005em',
              minWidth: 96,
            }}
          >
            {Object.entries(MODE_LABELS).map(([k, v]) => (
              <option key={k} value={k}>{v}</option>
            ))}
          </select>
          <ChevronDown
            size={11}
            className="absolute right-2 top-1/2 -translate-y-1/2 pointer-events-none"
            style={{ color: tint.text }}
          />
        </div>

        {/* Amount input */}
        <div className="flex-1 relative">
          <span
            className="absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none"
            style={{ fontSize: '12px', color: 'var(--ink-400)' }}
          >
            ₹
          </span>
          <input
            type="number"
            value={split.amount}
            onChange={(e) => onChange('amount', e.target.value)}
            placeholder="0.00"
            className="w-full rounded-md pl-6 pr-8 py-1.5 text-[13px] transition-shadow duration-considered"
            style={{
              background: 'white',
              border: '1px solid var(--linen-300)',
              color: 'var(--ink-900)',
              fontFamily: 'var(--font-mono)',
              letterSpacing: '0.02em',
            }}
            onFocus={(e) => {
              e.currentTarget.style.borderColor = 'var(--mon-500)'
              e.currentTarget.style.boxShadow = '0 0 0 3px rgba(46,79,61,0.14)'
            }}
            onBlur={(e) => {
              e.currentTarget.style.borderColor = 'var(--linen-300)'
              e.currentTarget.style.boxShadow = 'none'
            }}
          />
          <button
            onClick={onFill}
            title="Fill balance"
            className="absolute right-1.5 top-1/2 -translate-y-1/2 w-5 h-5 rounded-full flex items-center justify-center transition-colors duration-decisive"
            style={{ color: 'var(--ink-400)' }}
            onMouseEnter={(e) => {
              e.currentTarget.style.background = 'var(--mon-100)'
              e.currentTarget.style.color = 'var(--mon-700)'
            }}
            onMouseLeave={(e) => {
              e.currentTarget.style.background = 'transparent'
              e.currentTarget.style.color = 'var(--ink-400)'
            }}
          >
            <ArrowDown size={11} />
          </button>
        </div>

        {canRemove && (
          <button
            onClick={onRemove}
            className="w-6 h-6 rounded-full flex items-center justify-center transition-colors duration-decisive"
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
            <X size={12} />
          </button>
        )}
      </div>

      {needsRef && (
        <input
          type="text"
          value={split.referenceNumber}
          onChange={(e) => onChange('referenceNumber', e.target.value)}
          placeholder="Ref / Txn ID"
          className="w-full rounded-md px-2.5 py-1.5 text-[11.5px] transition-shadow duration-considered"
          style={{
            background: 'white',
            border: '1px solid var(--linen-300)',
            color: 'var(--ink-800)',
            fontFamily: 'var(--font-mono)',
            letterSpacing: '0.02em',
          }}
          onFocus={(e) => {
            e.currentTarget.style.borderColor = 'var(--mon-500)'
            e.currentTarget.style.boxShadow = '0 0 0 3px rgba(46,79,61,0.14)'
          }}
          onBlur={(e) => {
            e.currentTarget.style.borderColor = 'var(--linen-300)'
            e.currentTarget.style.boxShadow = 'none'
          }}
        />
      )}
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Receipt success screen
// ═══════════════════════════════════════════════════════════════════════════

function ReceiptSuccess({
  receipt, patientName, onNewSale,
}: {
  receipt: QuickPOSResponse
  patientName: string
  onNewSale: () => void
}) {
  // Little celebratory state on mount — deliberately brief and quiet
  const [visible, setVisible] = useState(false)
  useEffect(() => {
    const id = setTimeout(() => setVisible(true), 40)
    return () => clearTimeout(id)
  }, [])

  return (
    <div
      className="flex flex-col items-center justify-center h-full p-6"
      style={{ background: 'var(--linen-50)' }}
    >
      <div
        className="w-full max-w-[420px] rounded-2xl overflow-hidden transition-all duration-considered ease-considered"
        style={{
          background: 'white',
          border: '1px solid var(--linen-300)',
          boxShadow: 'var(--shadow-lg)',
          transform: visible ? 'translateY(0)' : 'translateY(12px)',
          opacity: visible ? 1 : 0,
        }}
      >
        {/* Hero */}
        <div
          className="has-grain relative px-8 py-10 text-center"
          style={{
            background: 'linear-gradient(160deg, var(--mon-700), var(--mon-900))',
            color: 'var(--linen-50)',
          }}
        >
          <div
            className="w-14 h-14 rounded-full mx-auto flex items-center justify-center mb-4"
            style={{
              background: 'rgba(205,168,102,0.18)',
              boxShadow: '0 0 0 2px rgba(205,168,102,0.35)',
            }}
          >
            <Check size={26} style={{ color: 'var(--gold-300)' }} />
          </div>
          <p
            style={{
              fontSize: '10.5px',
              fontWeight: 600,
              letterSpacing: '0.2em',
              textTransform: 'uppercase',
              color: 'var(--gold-300)',
            }}
          >
            Payment complete
          </p>
          <h2
            className="mt-2"
            style={{
              fontFamily: 'var(--font-display)',
              fontSize: '28px',
              fontWeight: 400,
              letterSpacing: '-0.015em',
            }}
          >
            {fmt(receipt.grand_total)}
          </h2>
          <p
            className="mt-2"
            style={{
              fontFamily: 'var(--font-mono)',
              fontSize: '11.5px',
              letterSpacing: '0.04em',
              color: 'rgba(245,242,237,0.65)',
            }}
          >
            {receipt.invoice_number}
          </p>
        </div>

        {/* Details */}
        <div className="px-6 py-5 space-y-3" style={{ fontSize: '13px' }}>
          <Row label="Patient" value={patientName} muted />
          <Row label="Paid" value={fmt(receipt.amount_paid)} tint="var(--mon-700)" />
          {receipt.balance_due > 0.01 && (
            <Row label="Balance due" value={fmt(receipt.balance_due)} tint="var(--gold-700)" />
          )}
          {receipt.receipt_number && (
            <div className="flex items-center justify-between">
              <span style={{ color: 'var(--ink-500)' }}>Receipt #</span>
              <span style={{ fontFamily: 'var(--font-mono)', fontSize: '12px', color: 'var(--ink-800)' }}>
                {receipt.receipt_number}
              </span>
            </div>
          )}
        </div>

        <div
          className="px-6 py-4"
          style={{ borderTop: '1px solid var(--linen-200)', background: 'var(--linen-50)' }}
        >
          <button
            onClick={onNewSale}
            className="w-full inline-flex items-center justify-center gap-2 rounded-full py-2.5 text-[13px] font-medium transition-all duration-considered ease-considered active:scale-[.99]"
            style={{
              background: 'var(--mon-800)',
              color: 'var(--linen-50)',
              boxShadow: '0 1px 2px rgba(11,24,17,0.3)',
              letterSpacing: '-0.005em',
            }}
          >
            <Sparkles size={13} />
            New sale
          </button>
        </div>
      </div>
    </div>
  )
}
