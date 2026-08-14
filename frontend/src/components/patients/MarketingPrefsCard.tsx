/**
 * components/patients/MarketingPrefsCard.tsx — S15.10.
 *
 * A single-toggle card for the patient's WhatsApp marketing opt-out.
 * Slots onto the Consent tab of PatientDetailPage; same compliance
 * neighbourhood as digital consent.
 *
 * Behaviour
 * ---------
 * • Reads the current state from PatientDetail.marketing_whatsapp_opted_out
 * • Optimistic toggle: state flips immediately, mutation in flight
 * • On error: revert + show a toast
 * • PATCH endpoint is the existing /patients/{id} — backend accepts
 *   the field via PatientUpdateRequest (S15.10 backend patch)
 *
 * Why a separate component
 * ------------------------
 * PatientDetailPage is already 1300+ lines and growing. Keeping this
 * UI in its own file means future enhancements (SMS opt-out, email
 * opt-out, granular per-channel toggles) have a natural home without
 * bloating the parent.
 */
import { useState } from 'react'
import { Bell, BellOff, Loader2 } from 'lucide-react'

import { useUpdatePatient, type PatientDetail } from '@/api/patients'
import { toast } from '@/hooks/use-toast'
import { cn } from '@/lib/utils'

interface Props {
  patient: PatientDetail
}

export function MarketingPrefsCard({ patient }: Props) {
  // Optimistic local state — flips immediately for snappy UX.
  // Synced with patient.marketing_whatsapp_opted_out on every render,
  // so a successful mutation that updates the cache stays in sync.
  const [optedOut, setOptedOut] = useState(patient.marketing_whatsapp_opted_out)
  const update = useUpdatePatient(patient.id)

  const toggle = () => {
    const next = !optedOut
    setOptedOut(next)
    update.mutate(
      { marketing_whatsapp_opted_out: next },
      {
        onError: () => {
          // Revert + toast on failure
          setOptedOut(!next)
          toast({
            title: 'Could not update marketing preferences',
            variant: 'destructive',
          })
        },
        onSuccess: () => {
          toast({
            title: next
              ? 'Marketing WhatsApp messages disabled'
              : 'Marketing WhatsApp messages enabled',
          })
        },
      },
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
      {/* Header */}
      <div
        className="px-6 pt-5 pb-4 flex items-start gap-2"
        style={{ borderBottom: '1px solid var(--linen-200)' }}
      >
        {optedOut
          ? <BellOff size={16} style={{ color: 'var(--ink-500)', marginTop: 2 }} />
          : <Bell    size={16} style={{ color: 'var(--mon-600)', marginTop: 2 }} />
        }
        <div>
          <h3
            style={{
              fontFamily: 'var(--font-display)',
              fontSize: '18px',
              color: 'var(--ink-900)',
              letterSpacing: '-0.015em',
            }}
          >
            Marketing communications
          </h3>
          <p
            className="mt-1"
            style={{ fontSize: '12.5px', color: 'var(--ink-500)', lineHeight: 1.5 }}
          >
            Controls outbound recommendation-driven WhatsApp messages.
            Doesn't affect appointment reminders or invoice receipts.
          </p>
        </div>
      </div>

      {/* Body */}
      <div className="px-6 py-5">
        <div className="flex items-center justify-between gap-4">
          <div className="flex-1 min-w-0">
            <div
              style={{
                fontSize: '13px',
                color: 'var(--ink-900)',
                fontWeight: 500,
              }}
            >
              WhatsApp marketing messages
            </div>
            <div
              className="mt-0.5"
              style={{ fontSize: '11.5px', color: 'var(--ink-500)', lineHeight: 1.4 }}
            >
              {optedOut
                ? 'OFF — patient will NOT receive recommendation upsells via WhatsApp.'
                : 'ON — patient may receive HIGH-confidence recommendation upsells (max 1 per type per 14 days).'}
            </div>
          </div>

          {/* The switch */}
          <button
            type="button"
            role="switch"
            aria-checked={!optedOut}
            onClick={toggle}
            disabled={update.isPending}
            className={cn(
              'relative inline-flex h-6 w-11 rounded-full transition-colors',
              'focus:outline-none focus:ring-2 focus:ring-offset-1',
              'disabled:opacity-60 disabled:cursor-not-allowed',
            )}
            style={{
              background: optedOut
                ? 'var(--linen-300)'
                : 'var(--mon-600)',
              flexShrink: 0,
            }}
          >
            <span
              className="inline-block h-5 w-5 rounded-full bg-white shadow"
              style={{
                transform: optedOut ? 'translateX(2px)' : 'translateX(22px)',
                transition: 'transform 150ms ease-out',
                marginTop: '2px',
              }}
            />
            {update.isPending && (
              <Loader2
                size={10}
                className="absolute top-2 left-2 animate-spin"
                style={{ color: 'var(--ink-600)' }}
              />
            )}
          </button>
        </div>
      </div>
    </section>
  )
}
