/**
 * QuotePaymentSection — S8
 *
 * The four payment options on the customer accept page:
 *   1. Pay full amount now
 *   2. Pay deposit now (if quote.deposit_pct is set)
 *   3. Pay in EMIs (if quote.allow_emi)
 *   4. Pay later — accept-only, the original S7 flow
 *
 * Behaviour:
 *   - The "Pay" buttons each launch Razorpay Checkout with an order
 *     minted server-side via /pay-intent.
 *   - On successful payment, we trigger the accept call so the quote
 *     flips to ACCEPTED and the parent renders the success state.
 *   - "Pay later" calls accept directly without any payment.
 *
 * The Razorpay Checkout SDK loader is lifted from StepPaymentPhase2A
 * (S2 booking flow) — same pattern, deduplicated by checking for
 * window.Razorpay before injecting the script.
 */
import {
  CreditCard, IndianRupee, Calendar, Check,
  Loader2, Banknote, ChevronDown, ChevronUp,
} from 'lucide-react'
import { useState, useMemo } from 'react'

import {
  usePublicEmiOptions, usePublicPayIntent, type QuotePublic,
  type EmiOption,
} from '@/api/quotes'
import { cn } from '@/lib/utils'


const RAZORPAY_SCRIPT = 'https://checkout.razorpay.com/v1/checkout.js'


function loadRazorpayScript(): Promise<void> {
  return new Promise((resolve, reject) => {
    if ((window as any).Razorpay) { resolve(); return }
    const existing = document.querySelector<HTMLScriptElement>(
      `script[src="${RAZORPAY_SCRIPT}"]`,
    )
    if (existing) {
      existing.addEventListener('load', () => resolve())
      existing.addEventListener('error', reject)
      return
    }
    const script = document.createElement('script')
    script.src   = RAZORPAY_SCRIPT
    script.async = true
    script.onload  = () => resolve()
    script.onerror = reject
    document.head.appendChild(script)
  })
}


function fmtINR(v: string | number | null | undefined): string {
  if (v == null || v === '') return '—'
  const n = typeof v === 'string' ? parseFloat(v) : v
  if (!Number.isFinite(n)) return '—'
  return `₹${n.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}


// ── Props ────────────────────────────────────────────────────────────────────


interface Props {
  token:   string
  quote:   QuotePublic
  /** Called after a successful payment OR successful accept-only. */
  onAccepted: (note?: string) => Promise<void> | void
  /** Whether the parent's accept call is pending. */
  acceptPending: boolean
}


type PayMode = 'full' | 'deposit' | 'later'


// ── Main component ──────────────────────────────────────────────────────────


export function QuotePaymentSection(props: Props) {
  const { quote, token, onAccepted, acceptPending } = props

  // Derive what's available given the quote's configuration.
  const hasDeposit = quote.deposit_pct != null
                      && quote.deposit_amount != null
                      && parseFloat(quote.deposit_amount) > 0
  const depositCollected = !!quote.deposit_collected_at
  const fullyPaid        = !!quote.paid_at

  const [mode, setMode] = useState<PayMode>(hasDeposit ? 'deposit' : 'full')
  const [acceptNote, setAcceptNote] = useState('')

  // Already paid? Don't render the payment chooser at all.
  if (fullyPaid) {
    return (
      <div className="mt-5 rounded-xl border border-emerald-200 bg-emerald-50 p-5 text-center">
        <Check className="mx-auto text-emerald-600" size={36} strokeWidth={2} />
        <div className="mt-2 font-display font-semibold tracking-tight text-lg text-emerald-900">
          Paid in full
        </div>
        <div className="mt-1 text-[13px] text-emerald-800">
          Thank you. Our team will reach out to schedule your appointment.
        </div>
      </div>
    )
  }

  return (
    <div className="mt-5 space-y-3">
      {depositCollected && hasDeposit && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-[13px] text-emerald-800">
          <Check size={13} className="mr-1 inline" strokeWidth={1.75} />
          Deposit of {fmtINR(quote.deposit_amount)} already received. Pay the
          balance below to settle the quote.
        </div>
      )}

      <PaymentModeTabs
        active={mode}
        onChange={setMode}
        hasDeposit={hasDeposit && !depositCollected}
      />

      {mode === 'full'    && (
        <PayBlock
          token={token}
          quote={quote}
          scope="full"
          amount={quote.total}
          allowEmi={quote.allow_emi}
          onAccepted={onAccepted}
          acceptPending={acceptPending}
        />
      )}
      {mode === 'deposit' && hasDeposit && (
        <PayBlock
          token={token}
          quote={quote}
          scope="deposit"
          amount={quote.deposit_amount!}
          allowEmi={quote.allow_emi}
          onAccepted={onAccepted}
          acceptPending={acceptPending}
        />
      )}
      {mode === 'later'   && (
        <AcceptLaterBlock
          acceptNote={acceptNote}
          setAcceptNote={setAcceptNote}
          onAccepted={onAccepted}
          pending={acceptPending}
        />
      )}
    </div>
  )
}


// ── Tabs ────────────────────────────────────────────────────────────────────


function PaymentModeTabs(props: {
  active:      PayMode
  onChange:   (m: PayMode) => void
  hasDeposit:  boolean
}) {
  return (
    <div className="grid gap-1.5 rounded-xl bg-stone-100 p-1 sm:grid-cols-3">
      {props.hasDeposit && (
        <TabBtn
          active={props.active === 'deposit'}
          onClick={() => props.onChange('deposit')}
          icon={<Banknote size={13} strokeWidth={1.75} />}
          label="Pay deposit"
        />
      )}
      <TabBtn
        active={props.active === 'full'}
        onClick={() => props.onChange('full')}
        icon={<IndianRupee size={13} strokeWidth={1.75} />}
        label="Pay full"
      />
      <TabBtn
        active={props.active === 'later'}
        onClick={() => props.onChange('later')}
        icon={<Calendar size={13} strokeWidth={1.75} />}
        label="Pay later"
      />
    </div>
  )
}


function TabBtn(props: {
  active: boolean
  onClick: () => void
  icon: React.ReactNode
  label: string
}) {
  return (
    <button
      onClick={props.onClick}
      className={cn(
        'inline-flex items-center justify-center gap-1.5 rounded-md py-2 text-[12px] font-medium transition',
        props.active
          ? 'bg-white text-stone-900 shadow-sm'
          : 'text-stone-500 hover:text-stone-800',
      )}
    >
      {props.icon}
      {props.label}
    </button>
  )
}


// ── Pay block (full or deposit, with optional EMI sub-selector) ─────────────


function PayBlock(props: {
  token:    string
  quote:    QuotePublic
  scope:    'full' | 'deposit'
  amount:   string
  allowEmi: boolean
  onAccepted: (note?: string) => Promise<void> | void
  acceptPending: boolean
}) {
  const [useEmi,    setUseEmi]    = useState(false)
  const [emiPlanId, setEmiPlanId] = useState<string | null>(null)
  const [error,     setError]     = useState<string | null>(null)
  const [busy,      setBusy]      = useState(false)

  const payIntent = usePublicPayIntent(props.token)

  // EMI catalogue — only fetched when EMI is being considered.
  const emi = usePublicEmiOptions(
    props.token,
    props.scope,
    props.allowEmi && useEmi,
  )

  const selectedPlan: EmiOption | undefined = useMemo(() => {
    if (!emi.data?.options || !emiPlanId) return undefined
    return emi.data.options.find(o => o.plan_id === emiPlanId)
  }, [emi.data, emiPlanId])

  const handlePay = async () => {
    setError(null); setBusy(true)
    try {
      await loadRazorpayScript()
      const intent = await payIntent.mutateAsync({
        scope:            props.scope,
        is_emi:           useEmi,
        emi_plan_id:      useEmi ? emiPlanId : null,
        idempotency_key:  null,    // backend allows nulls; checkout is single-shot anyway
      })

      const options = {
        key:        intent.razorpay_key_id,
        amount:     intent.amount_paise,
        currency:   intent.currency,
        name:       props.quote.clinic_name,
        description: `${props.scope === 'deposit' ? 'Deposit' : 'Full payment'} for ${props.quote.title}`,
        order_id:   intent.razorpay_order_id,
        prefill:    {
          name:    props.quote.customer_name ?? '',
          // phone/email not in QuotePublic — Razorpay will collect them.
        },
        theme:      { color: '#1c1917' },     // stone-900
        // EMI hint — Razorpay reads this to default the payment method tab.
        // For BNPL flows we set 'cardless_emi' (Razorpay's terminology).
        method: useEmi ? {
          emi:           selectedPlan?.provider_type === 'card_emi',
          cardless_emi:  selectedPlan?.provider_type === 'cardless_emi',
          paylater:      selectedPlan?.provider_type === 'bnpl',
        } : undefined,
        handler: async function (_response: any) {
          // Payment captured by Checkout. We rely on the webhook for the
          // canonical state update (idempotent), but we also fire the
          // accept call immediately so the user sees confirmation now,
          // not after the webhook roundtrip.
          try { await props.onAccepted(undefined) } catch { /* swallow */ }
          setBusy(false)
        },
        modal: {
          ondismiss: () => {
            setBusy(false)
            setError('Payment cancelled — try again when ready.')
          },
        },
      }
      const rzp = new (window as any).Razorpay(options)
      rzp.open()
    } catch (e: any) {
      setBusy(false)
      setError(
        e?.response?.data?.detail ?? e?.message ?? 'Could not start checkout',
      )
    }
  }

  return (
    <div className="rounded-xl border border-stone-200 bg-white p-4">
      <div className="flex items-baseline justify-between">
        <div className="font-display font-semibold tracking-tight text-lg text-stone-900">
          {props.scope === 'deposit' ? 'Deposit amount' : 'Full amount'}
        </div>
        <div className="font-mono text-xl font-semibold text-stone-900">
          {fmtINR(props.amount)}
        </div>
      </div>

      {/* EMI toggle */}
      {props.allowEmi && (
        <div className="mt-3 rounded-md border border-stone-200 bg-stone-50 p-2">
          <label className="flex cursor-pointer items-center gap-2">
            <input
              type="checkbox"
              checked={useEmi}
              onChange={e => { setUseEmi(e.target.checked); setEmiPlanId(null) }}
              className="h-3.5 w-3.5"
            />
            <CreditCard size={13} strokeWidth={1.75} className="text-stone-600" />
            <span className="text-[12px] text-stone-700">
              Pay in EMIs
            </span>
          </label>

          {useEmi && (
            <EmiPlanSelector
              loading={emi.isLoading}
              options={emi.data?.options ?? []}
              selectedPlanId={emiPlanId}
              onChange={setEmiPlanId}
              empty={!emi.isLoading && (emi.data?.options?.length ?? 0) === 0}
            />
          )}
        </div>
      )}

      {error && (
        <div className="mt-3 rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-[12px] text-rose-700">
          {error}
        </div>
      )}

      <button
        onClick={handlePay}
        disabled={busy || (useEmi && !emiPlanId) || props.acceptPending}
        className="mt-3 inline-flex w-full items-center justify-center gap-2 rounded-md bg-emerald-700 px-4 py-3 text-[15px] font-semibold text-white hover:bg-emerald-800 disabled:opacity-50"
      >
        {busy
          ? <><Loader2 size={14} className="animate-spin" /> Opening checkout…</>
          : <><CreditCard size={14} strokeWidth={2} /> Pay {fmtINR(props.amount)}{useEmi && selectedPlan ? ` in ${selectedPlan.tenure_months} EMIs` : ''}</>
        }
      </button>

      {useEmi && selectedPlan && (
        <div className="mt-2 text-center text-[11px] text-stone-500">
          {selectedPlan.tenure_months} months × {fmtINR(selectedPlan.monthly_amount)}
          {parseFloat(selectedPlan.extra_cost) > 0 && (
            <> (extra cost {fmtINR(selectedPlan.extra_cost)})</>
          )}
        </div>
      )}
    </div>
  )
}


// ── EMI plan selector ───────────────────────────────────────────────────────


function EmiPlanSelector(props: {
  loading: boolean
  options: EmiOption[]
  selectedPlanId: string | null
  onChange: (id: string) => void
  empty: boolean
}) {
  const [showAll, setShowAll] = useState(false)
  const visible = showAll ? props.options : props.options.slice(0, 4)
  return (
    <div className="mt-2 space-y-1.5">
      {props.loading && (
        <div className="flex items-center gap-2 px-2 py-2 text-[11px] text-stone-500">
          <Loader2 size={11} className="animate-spin" /> Checking eligibility…
        </div>
      )}
      {props.empty && (
        <div className="px-2 py-2 text-[11px] text-stone-500">
          No EMI providers available for this amount. Try paying full instead.
        </div>
      )}
      {visible.map(o => (
        <button
          key={o.plan_id}
          onClick={() => props.onChange(o.plan_id)}
          className={cn(
            'flex w-full items-center justify-between rounded-md border bg-white px-3 py-2 text-left text-[12px] transition',
            props.selectedPlanId === o.plan_id
              ? 'border-emerald-600 ring-2 ring-emerald-100'
              : 'border-stone-200 hover:border-stone-300',
          )}
        >
          <span className="min-w-0">
            <div className="font-medium text-stone-800">{o.provider_name}</div>
            <div className="mt-0.5 text-[11px] text-stone-500">
              {o.tenure_months} mo @ {o.interest_pct}% p.a.
            </div>
          </span>
          <span className="shrink-0 text-right">
            <div className="font-mono text-[13px] text-stone-900">
              {fmtINR(o.monthly_amount)}/mo
            </div>
            <div className="text-[10px] text-stone-400">
              {parseFloat(o.extra_cost) === 0
                ? 'no-cost'
                : `+ ${fmtINR(o.extra_cost)} extra`}
            </div>
          </span>
        </button>
      ))}
      {props.options.length > 4 && (
        <button
          onClick={() => setShowAll(s => !s)}
          className="inline-flex w-full items-center justify-center gap-1 py-1 text-[11px] text-stone-500 hover:text-stone-800"
        >
          {showAll
            ? <><ChevronUp size={11} /> Show fewer</>
            : <><ChevronDown size={11} /> Show {props.options.length - 4} more options</>}
        </button>
      )}
    </div>
  )
}


// ── Pay later (accept-only, S7 behaviour) ───────────────────────────────────


function AcceptLaterBlock(props: {
  acceptNote: string
  setAcceptNote: (v: string) => void
  onAccepted: (note?: string) => Promise<void> | void
  pending: boolean
}) {
  return (
    <div className="rounded-xl border border-stone-200 bg-white p-4">
      <div className="text-[13px] text-stone-700">
        Accept this quote now — the clinic will reach out to schedule, and
        you can pay at the appointment or via a follow-up link.
      </div>
      <textarea
        value={props.acceptNote}
        onChange={e => props.setAcceptNote(e.target.value)}
        rows={2}
        placeholder="Optional: a note for the clinic"
        className="mt-3 w-full rounded-md border border-stone-200 px-3 py-2 text-[13px]"
      />
      <button
        onClick={() => props.onAccepted(props.acceptNote || undefined)}
        disabled={props.pending}
        className="mt-3 inline-flex w-full items-center justify-center gap-2 rounded-md bg-stone-800 px-4 py-3 text-[15px] font-semibold text-white hover:bg-stone-900 disabled:opacity-50"
      >
        <Check size={14} strokeWidth={2} />
        {props.pending ? 'Confirming…' : 'Accept this quote'}
      </button>
    </div>
  )
}
