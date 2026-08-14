/**
 * QuoteAcceptPage — S7
 *
 * Public, no-auth accept page rendered when a customer taps the link
 * inside the WhatsApp message. The token is in the URL path:
 *
 *     /quote/accept/:token
 *
 * Three render states:
 *   1. Loading — fetching the quote
 *   2. Found — render the quote contents + Accept / Decline CTAs (or
 *      a status banner if not in an accept-able state)
 *   3. Error — invalid / unknown token
 *
 * Deliberate UX choices:
 *   • No app shell, no sidebar — public page lives at the root URL.
 *   • Mobile-first layout (most customers tap from a phone).
 *   • Single visible Accept button, Decline tucked at the bottom.
 *   • Post-accept confirmation is a full-screen success state, not a
 *     toast — the customer should feel the moment.
 */
import { format } from 'date-fns'
import { Check, X, FileText, AlertCircle } from 'lucide-react'
import { useState } from 'react'
import { useParams } from 'react-router-dom'

import {
  usePublicQuote, usePublicAcceptQuote, usePublicDeclineQuote,
  type QuoteStatus,
} from '@/api/quotes'
import { QuotePaymentSection } from '@/customer/QuotePaymentSection'
import { cn } from '@/lib/utils'


function fmtINR(v: string | number | null | undefined): string {
  if (v == null || v === '') return '—'
  const n = typeof v === 'string' ? parseFloat(v) : v
  if (!Number.isFinite(n)) return '—'
  return `₹${n.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}


export default function QuoteAcceptPage() {
  const { token } = useParams<{ token: string }>()
  const { data: quote, isLoading, error } = usePublicQuote(token || '')

  const accept  = usePublicAcceptQuote(token || '')
  const decline = usePublicDeclineQuote(token || '')

  const [showDecline, setShowDecline] = useState(false)
  const [declineReason, setDeclineReason] = useState('')

  // ── Loading ────────────────────────────────────────────────────────────────
  if (isLoading) {
    return (
      <FullScreen>
        <div className="text-stone-400">Loading your quote…</div>
      </FullScreen>
    )
  }

  // ── Bad token / not found ──────────────────────────────────────────────────
  if (error || !quote) {
    return (
      <FullScreen>
        <div className="max-w-sm text-center">
          <AlertCircle className="mx-auto text-rose-400" size={36} strokeWidth={1.5} />
          <div className="mt-3 font-display font-semibold tracking-tight text-xl text-stone-900">
            Quote not found
          </div>
          <div className="mt-1 text-[13px] text-stone-500">
            The link may have expired, or the quote may have been cancelled.
            Please get in touch with the clinic.
          </div>
        </div>
      </FullScreen>
    )
  }

  // ── Already in a terminal state ────────────────────────────────────────────
  // Show a friendly summary banner instead of the accept CTA.
  const canAcceptNow = ['SENT', 'VIEWED'].includes(quote.status)

  return (
    <div className="min-h-screen bg-stone-100 px-4 py-6 sm:py-10">
      <div className="mx-auto max-w-lg">
        {/* ── Brand header ─────────────────────────────────────────────────── */}
        <div className="mb-3 text-center">
          <div className="font-display font-semibold tracking-tight text-2xl text-stone-900">HASTA</div>
          <div className="text-[11px] uppercase tracking-wide text-stone-500">
            Aesthetic &amp; Wellness Clinic
          </div>
        </div>

        {/* ── Status banner (if terminal) ──────────────────────────────────── */}
        {!canAcceptNow && (
          <StatusBanner status={quote.status} />
        )}

        {/* ── Quote card ───────────────────────────────────────────────────── */}
        <div className="overflow-hidden rounded-xl border border-stone-200 bg-white shadow-sm">
          {/* Header */}
          <div className="border-b border-stone-200 bg-stone-50 px-5 py-4">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <div className="font-mono text-[11px] text-stone-500">{quote.quote_number}</div>
                <div className="mt-1 font-display font-semibold tracking-tight text-lg text-stone-900">{quote.title}</div>
                <div className="mt-1 text-[12px] text-stone-500">
                  For: <span className="text-stone-800">{quote.customer_name || 'You'}</span>
                </div>
              </div>
              <div className="text-right">
                <div className="text-[11px] uppercase tracking-wide text-stone-500">Total</div>
                <div className="font-display font-semibold tracking-tight text-2xl text-stone-900">
                  {fmtINR(quote.total)}
                </div>
              </div>
            </div>
          </div>

          {/* Line items */}
          <div className="divide-y divide-stone-100 px-5">
            {quote.items.map(it => (
              <div key={it.id} className="flex items-baseline justify-between gap-3 py-3 text-[13px]">
                <div className="min-w-0">
                  <div className="text-stone-800">{it.description}</div>
                  <div className="mt-0.5 text-[11px] text-stone-500">
                    {it.quantity} × {fmtINR(it.unit_price)}
                    {parseFloat(it.discount_pct) > 0 && (
                      <> · {it.discount_pct}% off</>
                    )}
                  </div>
                </div>
                <div className="shrink-0 font-mono text-stone-800">
                  {fmtINR(it.line_total)}
                </div>
              </div>
            ))}
          </div>

          {/* Totals row */}
          <div className="border-t border-stone-200 bg-stone-50 px-5 py-3 text-[13px]">
            <div className="flex justify-between text-stone-600">
              <span>Subtotal</span>
              <span className="font-mono">{fmtINR(quote.subtotal)}</span>
            </div>
            {parseFloat(quote.discount_amount) > 0 && (
              <div className="flex justify-between text-stone-600">
                <span>Discount</span>
                <span className="font-mono">– {fmtINR(quote.discount_amount)}</span>
              </div>
            )}
            <div className="flex justify-between text-stone-600">
              <span>Tax (GST)</span>
              <span className="font-mono">{fmtINR(quote.tax_amount)}</span>
            </div>
            <div className="mt-1.5 flex justify-between border-t border-stone-200 pt-1.5 text-[15px] font-semibold text-stone-900">
              <span>Total</span>
              <span className="font-mono">{fmtINR(quote.total)}</span>
            </div>
          </div>

          {/* Validity */}
          <div className="border-t border-stone-200 px-5 py-3 text-center text-[12px] text-stone-500">
            Valid until <span className="text-stone-800 font-medium">
              {format(new Date(quote.valid_until), 'd MMM yyyy')}
            </span>
          </div>
        </div>

        {/* ── Notes (clinic-visible) ───────────────────────────────────────── */}
        {quote.notes && (
          <div className="mt-3 rounded-xl border border-stone-200 bg-white p-4">
            <div className="text-[11px] uppercase tracking-wide text-stone-500">From the clinic</div>
            <div className="mt-1 whitespace-pre-wrap text-[13px] text-stone-700">
              {quote.notes}
            </div>
          </div>
        )}

        {/* ── Accept CTA + Payment options ────────────────────────────────── */}
        {canAcceptNow && !accept.isSuccess && (
          <>
            <QuotePaymentSection
              token={token!}
              quote={quote}
              onAccepted={async (note?: string) => {
                await accept.mutateAsync(note)
              }}
              acceptPending={accept.isPending}
            />
            <button
              onClick={() => setShowDecline(true)}
              className="mt-3 inline-flex w-full items-center justify-center gap-1.5 text-[12px] text-stone-500 hover:text-stone-700"
            >
              <X size={12} strokeWidth={1.75} />
              No thanks — decline this quote
            </button>
          </>
        )}

        {/* ── Accept success ───────────────────────────────────────────────── */}
        {accept.isSuccess && (
          <div className="mt-5 rounded-xl border border-emerald-200 bg-emerald-50 p-5 text-center">
            <Check className="mx-auto text-emerald-600" size={40} strokeWidth={2} />
            <div className="mt-2 font-display font-semibold tracking-tight text-xl text-emerald-900">
              Thank you!
            </div>
            <div className="mt-1 text-[13px] text-emerald-800">
              We've notified the clinic. Someone will get in touch shortly.
            </div>
          </div>
        )}

        {/* ── Decline confirmation modal ───────────────────────────────────── */}
        {showDecline && !decline.isSuccess && (
          <DeclineModal
            value={declineReason}
            onChange={setDeclineReason}
            onCancel={() => setShowDecline(false)}
            onConfirm={() => decline.mutate(declineReason || undefined)}
            pending={decline.isPending}
          />
        )}
        {decline.isSuccess && (
          <div className="mt-5 rounded-xl border border-stone-200 bg-stone-50 p-5 text-center">
            <div className="font-display font-semibold tracking-tight text-lg text-stone-800">Got it.</div>
            <div className="mt-1 text-[13px] text-stone-600">
              Thanks for letting us know. We won't follow up on this quote.
            </div>
          </div>
        )}

        {/* ── Footer ───────────────────────────────────────────────────────── */}
        <div className="mt-6 flex items-center justify-center gap-1.5 text-[11px] text-stone-400">
          <FileText size={11} strokeWidth={1.5} />
          Quote from {quote.clinic_name}
        </div>
      </div>
    </div>
  )
}


// ── Subcomponents ───────────────────────────────────────────────────────────

function FullScreen({ children }: { children: React.ReactNode }) {
  return (
    <div className="grid min-h-screen place-items-center bg-stone-100 p-4">
      {children}
    </div>
  )
}

const TERMINAL_COPY: Record<string, { title: string; note: string; tone: string }> = {
  ACCEPTED:  { title: "You've accepted this quote",
               note:  'Our team will follow up shortly.',
               tone:  'bg-emerald-50 border-emerald-200 text-emerald-800' },
  DECLINED:  { title: 'This quote was declined',
               note:  'Need it back? Get in touch with the clinic.',
               tone:  'bg-stone-50 border-stone-200 text-stone-700' },
  EXPIRED:   { title: 'This quote has expired',
               note:  'Please contact the clinic for a fresh quote.',
               tone:  'bg-amber-50 border-amber-200 text-amber-900' },
  CANCELLED: { title: 'This quote has been cancelled',
               note:  'Please contact the clinic if this is unexpected.',
               tone:  'bg-stone-50 border-stone-200 text-stone-700' },
  DRAFT:     { title: 'Quote not ready yet',
               note:  "The clinic hasn't finished preparing this one.",
               tone:  'bg-amber-50 border-amber-200 text-amber-900' },
}

function StatusBanner({ status }: { status: QuoteStatus }) {
  const copy = TERMINAL_COPY[status]
  if (!copy) return null
  return (
    <div className={cn('mb-3 rounded-xl border p-3 text-center', copy.tone)}>
      <div className="font-semibold">{copy.title}</div>
      <div className="mt-0.5 text-[12px] opacity-80">{copy.note}</div>
    </div>
  )
}

function DeclineModal(props: {
  value: string
  onChange: (v: string) => void
  onCancel: () => void
  onConfirm: () => void
  pending: boolean
}) {
  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-stone-900/40 p-4">
      <div className="w-full max-w-sm rounded-xl bg-white p-5 shadow-2xl">
        <div className="font-display font-semibold tracking-tight text-lg text-stone-900">Decline this quote?</div>
        <div className="mt-1 text-[12px] text-stone-500">
          Optionally tell the clinic why — it helps us serve you better.
        </div>
        <textarea
          value={props.value}
          onChange={e => props.onChange(e.target.value)}
          rows={3}
          placeholder="Reason (optional)"
          className="mt-3 w-full rounded-md border border-stone-200 px-2 py-1.5 text-[13px]"
        />
        <div className="mt-3 flex justify-end gap-2">
          <button
            onClick={props.onCancel}
            className="rounded-md border border-stone-200 bg-white px-3 py-1.5 text-[12px] text-stone-700 hover:bg-stone-50"
          >
            Cancel
          </button>
          <button
            onClick={props.onConfirm}
            disabled={props.pending}
            className="rounded-md bg-rose-700 px-3 py-1.5 text-[12px] text-white hover:bg-rose-800 disabled:opacity-50"
          >
            {props.pending ? 'Declining…' : 'Decline'}
          </button>
        </div>
      </div>
    </div>
  )
}
