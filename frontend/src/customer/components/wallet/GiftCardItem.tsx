/**
 * GiftCardItem (P5-07) — one wallet entry for a gift-card balance.
 * Crest enterprise edition.
 *
 * Visual layer rebuilt:
 *   • Balance is Inter 600 (was Fraunces italic)
 *   • Border + tone colors use slate / amber tokens
 */
import * as React from 'react'

import { daysUntil, expiryTone } from './PackageCard'
import type { WalletGiftCard } from '@/customer/types/wallet'


type Props = {
  giftCard: WalletGiftCard
}


// ── Helpers ─────────────────────────────────────────────────────────────────

export function formatRupees(decimalString: string): string {
  const num = parseFloat(decimalString)
  if (!Number.isFinite(num)) return decimalString
  return `₹${num.toLocaleString('en-IN', {
    minimumFractionDigits: 0,
    maximumFractionDigits: 2,
  })}`
}


// ── Component ───────────────────────────────────────────────────────────────

export function GiftCardItem({ giftCard }: Props) {
  const tone = giftCard.expiry_date
    ? expiryTone(daysUntil(giftCard.expiry_date))
    : 'neutral'

  const expiryLabel = giftCard.expiry_date
    ? (tone !== 'neutral'
        ? `Expires in ${daysUntil(giftCard.expiry_date)} day${
            daysUntil(giftCard.expiry_date) === 1 ? '' : 's'
          }`
        : `Valid through ${formatExpiryDate(giftCard.expiry_date)}`)
    : 'No expiry'

  return (
    <div
      role="listitem"
      style={{
        display:        'flex',
        justifyContent: 'space-between',
        alignItems:     'center',
        padding:        '14px 16px',
        background:     '#fff',
        border:         '1px solid var(--color-border)',
        borderRadius:   'var(--radius-md)',
        boxShadow:      'var(--shadow-card)',
        gap:            12,
        fontFamily:     'var(--font-sans)',
      }}
      aria-label={`Gift card ${giftCard.code}, balance ${formatRupees(giftCard.balance)}`}
    >
      {/* Left column — code + expiry */}
      <div style={{ minWidth: 0, flex: 1 }}>
        <div
          style={{
            fontFamily:   'var(--font-mono)',
            fontSize:     13,
            fontWeight:   500,
            color:        'var(--ink-800)',
            overflow:     'hidden',
            textOverflow: 'ellipsis',
            whiteSpace:   'nowrap',
            letterSpacing: '0.02em',
          }}
        >
          {giftCard.code}
        </div>
        <div
          style={{
            fontSize:  12,
            color:     tone === 'urgent' ? 'var(--color-amber)' : 'var(--ink-500)',
            marginTop: 3,
          }}
        >
          {expiryLabel}
        </div>
      </div>

      {/* Right column — balance */}
      <div style={{ flexShrink: 0 }}>
        <div
          style={{
            fontFamily:    'var(--font-sans)',
            fontSize:      17,
            fontWeight:    600,
            letterSpacing: '-0.015em',
            color:         'var(--ink-900)',
            textAlign:     'right',
          }}
        >
          {formatRupees(giftCard.balance)}
        </div>
      </div>
    </div>
  )
}


// ── Date formatting ────────────────────────────────────────────────────────

function formatExpiryDate(dateStr: string): string {
  const [y, m, d] = dateStr.split('-').map(Number)
  if (!y || !m || !d) return dateStr
  const date = new Date(Date.UTC(y, m - 1, d))
  return date.toLocaleDateString('en-IN', {
    day:      'numeric',
    month:    'short',
    year:     'numeric',
    timeZone: 'UTC',
  })
}
