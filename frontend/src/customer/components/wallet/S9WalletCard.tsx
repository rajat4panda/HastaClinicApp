/**
 * S9WalletCard — S10-07.
 *
 * Customer-facing card showing:
 *   - Cash wallet balance (referral credits + manual grants)
 *   - Lifetime credit earned
 *   - Their referral code with copy + share-via-WhatsApp
 *
 * Lives inside CustomerWalletPagePhase2A in a new "Your credit" section.
 * Hides itself when the customer has no balance AND no referral code
 * (truly brand-new accounts) — keeps the page from showing dead UI.
 */
import * as React from 'react'
import { Wallet, Copy, Check, Share2, Gift } from 'lucide-react'

import { useCustomerS9Wallet } from '@/customer/hooks/useCustomerS9Wallet'


function formatRupees(value: string | number): string {
  const n = typeof value === 'string' ? parseFloat(value) : value
  if (!Number.isFinite(n)) return '₹0'
  return `₹${n.toLocaleString('en-IN', {
    minimumFractionDigits: 0,
    maximumFractionDigits: 2,
  })}`
}


function prettyKind(kind: string): string {
  switch (kind) {
    case 'CREDIT_REFERRAL': return 'Referral credit'
    case 'CREDIT_MANUAL':   return 'Credit grant'
    case 'DEBIT_REDEEM':    return 'Used at clinic'
    case 'DEBIT_EXPIRY':    return 'Expired'
    case 'DEBIT_REVERSAL':  return 'Reversal'
    default:                return kind
  }
}


export function S9WalletCard() {
  const { data, isLoading, isError } = useCustomerS9Wallet()
  const [copied, setCopied] = React.useState(false)

  React.useEffect(() => {
    if (!copied) return
    const t = setTimeout(() => setCopied(false), 2000)
    return () => clearTimeout(t)
  }, [copied])

  if (isLoading) {
    return (
      <div
        style={{
          padding: '20px 16px',
          borderRadius: 12,
          background: 'var(--linen-50)',
          border: '1px solid var(--linen-200)',
          fontSize: 13,
          color: 'var(--ink-500)',
        }}
      >
        Loading credit balance…
      </div>
    )
  }

  if (isError || !data) {
    return null  // fail-silent — wallet is non-critical context
  }

  const balance = parseFloat(data.balance)
  const lifetime = parseFloat(data.lifetime_credit)
  const hasCode = !!data.referral_code
  const hasBalance = balance > 0
  const hasAnyHistory = data.recent_entries.length > 0 || lifetime > 0

  // Hide entirely for the truly empty state — wallet page already
  // shows a top-level empty state for that case.
  if (!hasBalance && !hasCode && !hasAnyHistory) return null

  const copy = async () => {
    if (!data.referral_code) return
    try {
      await navigator.clipboard.writeText(data.referral_code)
      setCopied(true)
    } catch {
      window.prompt('Copy this referral code:', data.referral_code)
    }
  }

  const shareWA = () => {
    if (!data.referral_code) return
    const msg = encodeURIComponent(
      `Join me at HASTA — use my referral code ${data.referral_code} ` +
      `at registration and we both earn credit.`,
    )
    window.open(`https://wa.me/?text=${msg}`, '_blank', 'noopener')
  }

  return (
    <div
      style={{
        display: 'grid',
        gap: 16,
      }}
    >
      {/* Balance + lifetime */}
      <div
        style={{
          padding: '18px 16px',
          borderRadius: 12,
          background: 'white',
          border: '1px solid var(--linen-200)',
        }}
      >
        <div
          style={{
            fontSize: 11,
            textTransform: 'uppercase',
            letterSpacing: '0.06em',
            color: 'var(--ink-500)',
            display: 'flex',
            alignItems: 'center',
            gap: 6,
          }}
        >
          <Wallet size={12} />
          Wallet credit
        </div>
        <div
          style={{
            marginTop: 8,
            fontFamily: 'var(--font-display)',
            fontSize: 36,
            lineHeight: 1,
            fontWeight: 350,
            color: 'var(--ink-900)',
            letterSpacing: '-0.02em',
          }}
        >
          {formatRupees(balance)}
        </div>
        <div style={{ marginTop: 6, fontSize: 12, color: 'var(--ink-500)' }}>
          Lifetime earned: {formatRupees(lifetime)}
          {data.linked_patients > 1 && (
            <>
              {' '}·{' '}
              <span style={{ color: 'var(--ink-400)' }}>
                across {data.linked_patients} visits
              </span>
            </>
          )}
        </div>

        {data.recent_entries.length > 0 && (
          <div
            style={{
              marginTop: 14,
              paddingTop: 12,
              borderTop: '1px solid var(--linen-200)',
            }}
          >
            <div
              style={{
                fontSize: 11,
                textTransform: 'uppercase',
                letterSpacing: '0.06em',
                color: 'var(--ink-500)',
                marginBottom: 6,
              }}
            >
              Recent activity
            </div>
            <ul style={{ listStyle: 'none', padding: 0, margin: 0, display: 'grid', gap: 4 }}>
              {data.recent_entries.slice(0, 4).map(e => {
                const isCredit = e.kind.startsWith('CREDIT')
                return (
                  <li
                    key={e.id}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      fontSize: 12,
                    }}
                  >
                    <span style={{ color: 'var(--ink-700)' }}>
                      {prettyKind(e.kind)}
                    </span>
                    <span
                      style={{
                        fontWeight: 500,
                        color: isCredit ? 'var(--mon-700)' : 'var(--ink-700)',
                      }}
                    >
                      {isCredit ? '+' : '−'} {formatRupees(e.amount)}
                    </span>
                  </li>
                )
              })}
            </ul>
          </div>
        )}
      </div>

      {/* Referral code */}
      {hasCode && (
        <div
          style={{
            padding: '18px 16px',
            borderRadius: 12,
            background: 'white',
            border: '1px solid var(--linen-200)',
          }}
        >
          <div
            style={{
              fontSize: 11,
              textTransform: 'uppercase',
              letterSpacing: '0.06em',
              color: 'var(--ink-500)',
              display: 'flex',
              alignItems: 'center',
              gap: 6,
            }}
          >
            <Gift size={12} />
            Your referral code
          </div>
          <div
            style={{
              marginTop: 10,
              padding: '14px 12px',
              borderRadius: 8,
              background: 'var(--linen-100)',
              border: '1px dashed var(--linen-400)',
              textAlign: 'center',
              fontFamily: 'monospace',
              fontSize: 26,
              letterSpacing: '0.18em',
              color: 'var(--ink-900)',
              fontWeight: 500,
            }}
          >
            {data.referral_code}
          </div>
          <div style={{ marginTop: 10, display: 'flex', gap: 8 }}>
            <button
              onClick={copy}
              style={{
                flex: 1,
                padding: '9px 12px',
                borderRadius: 999,
                background: copied ? 'var(--mon-100)' : 'var(--ink-900)',
                color:      copied ? 'var(--mon-800)' : 'var(--linen-50)',
                fontSize: 12.5,
                fontWeight: 500,
                border: 'none',
                cursor: 'pointer',
                display: 'inline-flex',
                alignItems: 'center',
                justifyContent: 'center',
                gap: 6,
              }}
            >
              {copied ? <Check size={14} /> : <Copy size={14} />}
              {copied ? 'Copied' : 'Copy code'}
            </button>
            <button
              onClick={shareWA}
              style={{
                flex: 1,
                padding: '9px 12px',
                borderRadius: 999,
                background: 'white',
                color: 'var(--ink-700)',
                border: '1px solid var(--linen-300)',
                fontSize: 12.5,
                fontWeight: 500,
                cursor: 'pointer',
                display: 'inline-flex',
                alignItems: 'center',
                justifyContent: 'center',
                gap: 6,
              }}
            >
              <Share2 size={14} />
              Share
            </button>
          </div>
          <p
            style={{
              marginTop: 10,
              fontSize: 12,
              color: 'var(--ink-500)',
              lineHeight: 1.5,
            }}
          >
            Share your code with friends. When they book their first
            appointment, you'll earn ₹500 in wallet credit.
          </p>
        </div>
      )}
    </div>
  )
}
