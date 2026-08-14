/**
 * MembershipCard (P5-07) — the customer's active membership tier.
 * Crest enterprise edition.
 *
 * Visual layer rebuilt:
 *   • Inter 600 tier name and stat values (was Fraunces italic)
 *   • "Membership" eyebrow uses Crest blue (was monsoon green)
 */
import * as React from 'react'

import { Badge, Card } from '@/customer/components/ui'
import { daysUntil, expiryTone } from './PackageCard'
import type { WalletMembership } from '@/customer/types/wallet'


type Props = {
  membership: WalletMembership
}

export function MembershipCard({ membership }: Props) {
  const days  = daysUntil(membership.end_date)
  const tone  = expiryTone(days)
  const consultsLeft = Math.max(
    0,
    membership.free_consultations - membership.consultations_used,
  )

  return (
    <Card
      padding="md"
      variant="subtle-success"
      aria-label={`${membership.tier_name} membership, ${consultsLeft} free consultation${consultsLeft === 1 ? '' : 's'} remaining`}
    >
      {/* Header row — tier + renewal pill */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 12 }}>
        <div style={{ minWidth: 0 }}>
          <div
            style={{
              fontSize:      11,
              fontWeight:    500,
              textTransform: 'uppercase',
              letterSpacing: '0.14em',
              color:         'var(--color-primary-dk)',
            }}
          >
            Membership
          </div>
          <div
            style={{
              fontFamily:    'var(--font-sans)',
              fontSize:      20,
              fontWeight:    600,
              lineHeight:    1.15,
              letterSpacing: '-0.02em',
              color:         'var(--ink-900)',
              marginTop:     4,
            }}
          >
            {membership.tier_name}
          </div>
        </div>

        {tone !== 'neutral' && (
          <Badge tone="caution" size="sm">
            Renews in {days} day{days === 1 ? '' : 's'}
          </Badge>
        )}
      </div>

      {/* Two-stat row — discount + free consultations */}
      <div
        style={{
          display:             'grid',
          gridTemplateColumns: '1fr 1fr',
          gap:                 16,
          marginTop:           16,
        }}
      >
        <div>
          <div
            style={{
              fontSize:      11,
              fontWeight:    500,
              textTransform: 'uppercase',
              letterSpacing: '0.12em',
              color:         'var(--ink-400)',
            }}
          >
            Discount
          </div>
          <div
            style={{
              fontFamily:    'var(--font-sans)',
              fontSize:      18,
              fontWeight:    600,
              letterSpacing: '-0.015em',
              color:         'var(--ink-900)',
              marginTop:     3,
            }}
          >
            {parseFloat(membership.discount_pct).toFixed(0)}% off
          </div>
        </div>
        <div>
          <div
            style={{
              fontSize:      11,
              fontWeight:    500,
              textTransform: 'uppercase',
              letterSpacing: '0.12em',
              color:         'var(--ink-400)',
            }}
          >
            Free consults
          </div>
          <div
            style={{
              fontFamily:    'var(--font-sans)',
              fontSize:      18,
              fontWeight:    600,
              letterSpacing: '-0.015em',
              color:         'var(--ink-900)',
              marginTop:     3,
            }}
          >
            {consultsLeft}
            <span
              style={{
                fontSize:   13,
                fontWeight: 400,
                color:      'var(--ink-500)',
                marginLeft: 4,
              }}
            >
              of {membership.free_consultations}
            </span>
          </div>
        </div>
      </div>
    </Card>
  )
}
