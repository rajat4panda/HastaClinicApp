/**
 * StepPaymentPhase2A — Step 5 of the booking wizard (deposit path), Crest enterprise edition.
 *
 * Inserted between Step 4 (details) and Step 6 (confirmation) ONLY when the
 * service requires a deposit. When no deposit is required, this component
 * is never mounted — the wizard jumps straight to Step 6.
 *
 * Mechanics preserved byte-for-byte:
 *   1. Razorpay Checkout SDK loaded dynamically from CDN
 *   2. Auto-opens checkout modal once SDK is ready (and not already dismissed)
 *   3. handler.success → onPaymentSuccess(paymentId, orderId, signature)
 *   4. modal.ondismiss → "dismissed" UI with retry / cancel options
 *   5. Frontend never verifies signature — backend webhook is authoritative
 *
 * Visual layer rebuilt:
 *   - Razorpay theme color: Crest blue (#0FA67E) instead of warm green
 *   - Inter throughout (no Fraunces serif on headings)
 *   - Error state uses red palette (was warm sem-attention)
 *   - Spinner uses Crest blue
 */

import { useEffect, useRef, useState } from 'react'
import { CreditCard, AlertTriangle, Loader2 } from 'lucide-react'

import { Button } from '@/customer/components/ui'
import { useStrings } from '@/lib/strings'
import type { BookingDepositOut } from '@/lib/bookingApi'

/* ─── Razorpay SDK type declaration ───────────────────────────────────────── */
interface RazorpayOptions {
  key:          string
  amount:       number
  currency:     string
  name:         string
  description:  string
  order_id:     string
  prefill?:     { name?: string; contact?: string; email?: string }
  theme?:       { color?: string }
  modal?:       { ondismiss?: () => void; animation?: boolean }
  handler:      (response: RazorpayPaymentResponse) => void
}

interface RazorpayPaymentResponse {
  razorpay_payment_id: string
  razorpay_order_id:   string
  razorpay_signature:  string
}

declare global {
  interface Window {
    Razorpay?: new (options: RazorpayOptions) => { open: () => void }
  }
}

/* ─── SDK loader ─────────────────────────────────────────────────────────── */
const RAZORPAY_SCRIPT = 'https://checkout.razorpay.com/v1/checkout.js'

function loadRazorpayScript(): Promise<void> {
  return new Promise((resolve, reject) => {
    if (window.Razorpay) { resolve(); return }
    const existing = document.querySelector<HTMLScriptElement>(
      `script[src="${RAZORPAY_SCRIPT}"]`,
    )
    if (existing) {
      existing.addEventListener('load', () => resolve())
      existing.addEventListener('error', reject)
      return
    }
    const script = document.createElement('script')
    script.src = RAZORPAY_SCRIPT
    script.async = true
    script.onload  = () => resolve()
    script.onerror = reject
    document.head.appendChild(script)
  })
}

/* ─── Props ──────────────────────────────────────────────────────────────── */
interface Props {
  booking:          BookingDepositOut
  patientName:      string
  patientPhone:     string
  patientEmail?:    string
  onPaymentSuccess: (paymentId: string, orderId: string, signature: string) => void
  onPaymentCancel:  () => void
}

/* ─── Component ──────────────────────────────────────────────────────────── */
export function StepPaymentPhase2A({
  booking,
  patientName,
  patientPhone,
  patientEmail,
  onPaymentSuccess,
  onPaymentCancel,
}: Props) {
  const { t } = useStrings()

  const [sdkReady,    setSdkReady]    = useState(false)
  const [sdkError,    setSdkError]    = useState(false)
  const [processing,  setProcessing]  = useState(false)
  const [payError,    setPayError]    = useState<string | null>(null)
  const [dismissed,   setDismissed]   = useState(false)
  const rzpRef = useRef<{ open: () => void } | null>(null)

  // Load SDK on mount
  useEffect(() => {
    loadRazorpayScript()
      .then(() => setSdkReady(true))
      .catch(() => setSdkError(true))
  }, [])

  // Auto-open when SDK ready, unless dismissed
  useEffect(() => {
    if (sdkReady && !dismissed && !processing) {
      openCheckout()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sdkReady])

  const openCheckout = () => {
    if (!window.Razorpay) { setSdkError(true); return }
    if (!booking.razorpay_order_id || !booking.razorpay_key_id) {
      setPayError('Payment configuration missing. Please try again.')
      return
    }

    setPayError(null)
    setProcessing(false)

    const options: RazorpayOptions = {
      key:         booking.razorpay_key_id,
      amount:      Math.round(booking.deposit_amount * 100),
      currency:    'INR',
      name:        'HASTA Aesthetic Clinic',
      description: `Deposit for ${booking.service_name}`,
      order_id:    booking.razorpay_order_id,
      prefill: {
        name:    patientName,
        contact: patientPhone,
        ...(patientEmail ? { email: patientEmail } : {}),
      },
      theme: {
        color: '#0FA67E',  // --mon-700 (Crest blue) — matches the rest of the app
      },
      modal: {
        ondismiss: () => {
          setProcessing(false)
          setDismissed(true)
        },
        animation: true,
      },
      handler: (response: RazorpayPaymentResponse) => {
        setProcessing(true)
        onPaymentSuccess(
          response.razorpay_payment_id,
          response.razorpay_order_id,
          response.razorpay_signature,
        )
      },
    }

    rzpRef.current = new window.Razorpay(options)
    rzpRef.current.open()
  }

  const fmtAmount = (rupees: number) =>
    new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 })
      .format(rupees)

  const depositDisplay = fmtAmount(booking.deposit_amount)

  // ── Processing state — waiting for webhook confirmation ─────────────────
  if (processing) {
    return (
      <div
        style={{
          display:       'flex',
          flexDirection: 'column',
          alignItems:    'center',
          textAlign:     'center',
          padding:       '40px 20px',
          gap:           20,
          fontFamily:    'var(--font-sans)',
        }}
      >
        <Loader2
          size={36}
          strokeWidth={1.75}
          style={{
            color:     'var(--mon-700)',
            animation: 'hasta-payment-spin 1s linear infinite',
          }}
        />
        <style>{`
          @keyframes hasta-payment-spin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }
        `}</style>
        <div>
          <div
            style={{
              fontSize:      22,
              fontWeight:    600,
              letterSpacing: '-0.015em',
              color:         'var(--ink-900)',
              marginBottom:  8,
            }}
          >
            {t('customer.payment.processingTitle')}
          </div>
          <div
            style={{
              fontSize:   13.5,
              color:      'var(--ink-500)',
              lineHeight: 1.55,
            }}
          >
            {t('customer.payment.processingSub')}
          </div>
        </div>
      </div>
    )
  }

  // ── SDK error ────────────────────────────────────────────────────────────
  if (sdkError) {
    return (
      <div
        style={{
          display:       'flex',
          flexDirection: 'column',
          alignItems:    'center',
          textAlign:     'center',
          padding:       '32px 20px',
          gap:           14,
          fontFamily:    'var(--font-sans)',
        }}
      >
        <AlertTriangle size={32} strokeWidth={1.75} color="var(--color-red)" />
        <div>
          <div
            style={{
              fontSize:    15,
              fontWeight:  600,
              color:       'var(--ink-900)',
              marginBottom: 6,
            }}
          >
            Couldn't load the payment page.
          </div>
          <div style={{ fontSize: 13, color: 'var(--ink-500)', lineHeight: 1.5 }}>
            Check your connection, then try again.
          </div>
        </div>
        <div style={{ display: 'flex', gap: 8, flexDirection: 'column', width: '100%', maxWidth: 280 }}>
          <Button
            variant="primary"
            size="md"
            fullWidth
            onClick={() => {
              setSdkError(false)
              loadRazorpayScript().then(() => setSdkReady(true)).catch(() => setSdkError(true))
            }}
          >
            Try again
          </Button>
          <Button variant="ghost" size="sm" onClick={onPaymentCancel}>
            Go back
          </Button>
        </div>
      </div>
    )
  }

  // ── Dismissed — modal closed by customer ─────────────────────────────────
  if (dismissed) {
    return (
      <div
        style={{
          display:       'flex',
          flexDirection: 'column',
          gap:           18,
          fontFamily:    'var(--font-sans)',
        }}
      >
        <div>
          <div
            style={{
              fontSize:      11,
              fontWeight:    500,
              letterSpacing: '0.14em',
              textTransform: 'uppercase',
              color:         'var(--color-primary-dk)',
              marginBottom:  8,
            }}
          >
            {t('customer.payment.backLabel')}
          </div>
          <h2
            style={{
              fontSize:      24,
              fontWeight:    600,
              lineHeight:    1.15,
              letterSpacing: '-0.02em',
              color:         'var(--ink-900)',
              margin:        0,
              marginBottom:  6,
            }}
          >
            {t('customer.payment.failedTitle')}
          </h2>
          <p
            style={{
              fontSize:   14,
              lineHeight: 1.55,
              color:      'var(--ink-500)',
              margin:     0,
            }}
          >
            {t('customer.payment.failedSub')}
          </p>
        </div>

        {/* Deposit amount reminder */}
        <div
          style={{
            padding:      '14px 16px',
            background:   'var(--linen-50)',
            borderRadius: 'var(--radius-md)',
            border:       '1px solid var(--color-border)',
            fontSize:     13,
            color:        'var(--ink-700)',
            lineHeight:   1.5,
          }}
        >
          {t('customer.payment.eyebrow', { amount: depositDisplay })}
        </div>

        {payError && (
          <div
            role="alert"
            style={{
              padding:      '10px 14px',
              borderRadius: 'var(--radius-md)',
              background:   'var(--color-red-lt)',
              color:        'var(--color-red)',
              border:       '1px solid rgba(190, 58, 58, 0.18)',
              fontSize:     12.5,
              lineHeight:   1.5,
            }}
          >
            {payError}
          </div>
        )}

        {/* Actions */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          <Button
            variant="primary"
            size="md"
            fullWidth
            onClick={() => { setDismissed(false); openCheckout() }}
            leadingIcon={<CreditCard size={14} strokeWidth={1.75} />}
          >
            {t('customer.payment.payCta', { amount: depositDisplay })}
          </Button>
          <Button
            variant="ghost"
            size="md"
            fullWidth
            onClick={onPaymentCancel}
          >
            {t('customer.payment.failedCash')}
          </Button>
        </div>
      </div>
    )
  }

  // ── Loading SDK ──────────────────────────────────────────────────────────
  return (
    <div
      style={{
        display:       'flex',
        flexDirection: 'column',
        alignItems:    'center',
        textAlign:     'center',
        padding:       '40px 20px',
        gap:           14,
        fontFamily:    'var(--font-sans)',
      }}
    >
      <Loader2
        size={28}
        strokeWidth={1.75}
        style={{
          color:     'var(--mon-700)',
          animation: 'hasta-payment-spin 1s linear infinite',
        }}
      />
      <style>{`
        @keyframes hasta-payment-spin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }
      `}</style>
      <div
        style={{
          fontSize: 13.5,
          color:    'var(--ink-500)',
        }}
      >
        Opening payment page…
      </div>
    </div>
  )
}
