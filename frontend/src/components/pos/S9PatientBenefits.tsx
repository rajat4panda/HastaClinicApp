/**
 * S9PatientBenefits — S10-01 / S10-02
 *
 * Compact POS-side panel showing the patient's S9-era benefits:
 *   - Cash wallet balance (from PatientWallet)
 *   - Active membership subscriptions with remaining entitlements per service
 *
 * Distinct from PatientWalletCard which surfaces the legacy Step-9
 * membership tiers / packages / gift cards. Both render side-by-side
 * during the migration period — staff sees everything available.
 *
 * S10-02: each entitlement row has a "Use" button that asks the parent
 * POSPage to add a membership-redemption line to the cart. Parent owns
 * the lineItems state, so we keep this component dumb and route the
 * action through onRedeem(subscription_id, service_id, plan_name).
 *
 * Wallet-credit-apply lives separately on the totals rail (S10-03).
 */
import { useMemo } from 'react'
import { Wallet, Crown, Infinity as InfinityIcon } from 'lucide-react'
import { parseISO, differenceInDays } from 'date-fns'

import { usePatientWallet } from '@/hooks/useReferrals'
import { usePatientSubscriptions } from '@/hooks/useMemberships'


interface Props {
  patientId: string
  /**
   * Called when the cashier hits "Use" on an entitlement row. The
   * parent injects a ₹0 redemption line into the cart with the
   * subscription + service ids attached.
   */
  onRedeem?: (input: {
    subscriptionId: string
    serviceId:      string
    planName:       string
  }) => void
}


function fmtINR(value: string | number): string {
  const n = typeof value === 'string' ? parseFloat(value) : value
  if (!Number.isFinite(n)) return '₹0'
  return `₹${n.toLocaleString('en-IN', { maximumFractionDigits: 0 })}`
}


export function S9PatientBenefits({ patientId, onRedeem }: Props) {
  const walletQ = usePatientWallet(patientId)
  const subsQ   = usePatientSubscriptions(patientId)

  const activeSubs = useMemo(
    () => (subsQ.data ?? []).filter(s => s.status === 'ACTIVE'),
    [subsQ.data],
  )

  const walletBalance = walletQ.data?.balance
    ? parseFloat(walletQ.data.balance)
    : 0
  const hasWallet = walletBalance > 0
  const hasMembership = activeSubs.length > 0

  // Hide entirely if nothing to show — keeps the POS clean for walk-ins
  // who have no S9 benefits.
  if (!hasWallet && !hasMembership && !walletQ.isLoading && !subsQ.isLoading) {
    return null
  }

  return (
    <div
      className="rounded-md border bg-white px-4 py-3 space-y-3"
      style={{ borderColor: 'var(--linen-300)' }}
    >
      <div
        className="text-[10.5px] uppercase tracking-wider"
        style={{ color: 'var(--ink-500)', letterSpacing: '0.06em' }}
      >
        Patient benefits
      </div>

      {/* Wallet credit */}
      {hasWallet && (
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Wallet size={14} className="text-stone-500" />
            <div className="text-[12.5px] text-stone-700">
              Wallet credit
            </div>
          </div>
          <div
            style={{
              fontFamily: 'var(--font-display)',
              fontSize: '20px',
              fontWeight: 350,
              color: 'var(--ink-900)',
              lineHeight: 1,
            }}
          >
            {fmtINR(walletBalance)}
          </div>
        </div>
      )}

      {/* Membership subscriptions */}
      {activeSubs.map(sub => {
        const daysLeft = sub.end_date
          ? differenceInDays(parseISO(sub.end_date), new Date())
          : null
        return (
          <div
            key={sub.id}
            className="pt-2 space-y-1.5"
            style={{ borderTop: '1px dashed var(--linen-200)' }}
          >
            {/* Plan header */}
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Crown size={14} className="text-stone-500" />
                <div className="text-[12.5px] text-stone-800 font-medium">
                  {sub.plan_name}
                </div>
              </div>
              {daysLeft !== null && (
                <div
                  className="text-[10.5px]"
                  style={{
                    color: daysLeft < 14 ? 'var(--rose-700)' : 'var(--ink-500)',
                  }}
                >
                  {daysLeft >= 0
                    ? `${daysLeft}d left`
                    : `expired ${Math.abs(daysLeft)}d ago`}
                </div>
              )}
            </div>

            {/* Entitlements */}
            <ul className="ml-5 space-y-0.5">
              {sub.entitlements.map(e => {
                const exhausted = e.units_remaining === 0 && !e.unlimited
                const canRedeem = !exhausted && onRedeem
                const handleClick = canRedeem
                  ? () => onRedeem!({
                      subscriptionId: sub.id,
                      serviceId:      e.service_id,
                      planName:       sub.plan_name,
                    })
                  : undefined
                return (
                  <li key={e.service_id}>
                    <button
                      type="button"
                      onClick={handleClick}
                      disabled={!canRedeem}
                      className="flex w-full items-center justify-between text-[11.5px] py-1 px-1.5 -mx-1.5 rounded transition-colors"
                      style={{
                        cursor: canRedeem ? 'pointer' : 'default',
                        opacity: exhausted ? 0.5 : 1,
                      }}
                      onMouseEnter={(ev) => {
                        if (canRedeem) ev.currentTarget.style.background = 'var(--linen-100)'
                      }}
                      onMouseLeave={(ev) => {
                        ev.currentTarget.style.background = 'transparent'
                      }}
                    >
                      <span style={{ color: 'var(--ink-500)' }}>
                        {e.service_name ?? `Service ${e.service_id.slice(0, 6)}…`}
                      </span>
                      <span className="flex items-center gap-2">
                        <span
                          className="font-medium"
                          style={{
                            color: exhausted ? 'var(--ink-300)' : 'var(--ink-700)',
                          }}
                        >
                          {e.unlimited ? (
                            <span className="flex items-center gap-1">
                              <InfinityIcon size={12} /> unlimited
                            </span>
                          ) : (
                            `${e.units_remaining} / ${e.units_granted}`
                          )}
                        </span>
                        {canRedeem && (
                          <span
                            className="px-1.5 py-0.5 rounded text-[10px] font-medium uppercase tracking-wider"
                            style={{
                              background: 'var(--ink-900)',
                              color:      'var(--linen-50)',
                              letterSpacing: '0.06em',
                            }}
                          >
                            Use
                          </span>
                        )}
                      </span>
                    </button>
                  </li>
                )
              })}
            </ul>
          </div>
        )
      })}

      {/* Loading state */}
      {(walletQ.isLoading || subsQ.isLoading) && !hasWallet && !hasMembership && (
        <div className="text-[11.5px] text-stone-400 italic">
          Loading benefits…
        </div>
      )}
    </div>
  )
}
