/**
 * PackageCard (P5-07) — one wallet entry for an active treatment package.
 * Crest enterprise edition.
 *
 * Surfaces:
 *   - Package name + category (Laser / Skin / Hair, etc.)
 *   - Sessions remaining vs total, as a progress bar
 *   - Expiry date with tone-flip when close
 *
 * Visual layer rebuilt:
 *   • Inter 600 title (was Fraunces italic)
 *   • Progress bar uses Crest blue (was warm mon-400/500)
 *   • Track uses --color-border slate
 */
import * as React from 'react'

import { Badge, Card } from '@/customer/components/ui'
import type { WalletPackage } from '@/customer/types/wallet'


type Props = {
  pkg: WalletPackage
  /** Optional click handler for renew/details navigation. */
  onClick?: () => void
}


// ── Pure helpers (testable in isolation) ───────────────────────────────────

export function daysUntil(dateStr: string, today = new Date()): number {
  const [y, m, d] = dateStr.split('-').map(Number)
  const expiry = new Date(Date.UTC(y, m - 1, d))
  const now    = new Date(Date.UTC(today.getFullYear(), today.getMonth(), today.getDate()))
  const diffMs = expiry.getTime() - now.getTime()
  return Math.ceil(diffMs / (24 * 60 * 60 * 1000))
}


export type ExpiryTone = 'neutral' | 'caution' | 'urgent'

export function expiryTone(days: number): ExpiryTone {
  if (days <= 14) return 'urgent'
  if (days <= 60) return 'caution'
  return 'neutral'
}


// ── Component ───────────────────────────────────────────────────────────────

export function PackageCard({ pkg, onClick }: Props) {
  const days  = daysUntil(pkg.expiry_date)
  const tone  = expiryTone(days)
  const used  = pkg.sessions_total - pkg.sessions_remaining
  const pct   = pkg.sessions_total > 0
    ? Math.min(100, Math.round((used / pkg.sessions_total) * 100))
    : 0

  return (
    <Card
      padding="md"
      interactive={Boolean(onClick)}
      onClick={onClick}
      aria-label={`${pkg.package_name} package, ${pkg.sessions_remaining} of ${pkg.sessions_total} sessions remaining`}
    >
      {/* Header row — name + category */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 12 }}>
        <div style={{ minWidth: 0 }}>
          <div
            style={{
              fontFamily:    'var(--font-sans)',
              fontSize:      15,
              fontWeight:    600,
              lineHeight:    1.25,
              letterSpacing: '-0.01em',
              color:         'var(--ink-900)',
            }}
          >
            {pkg.package_name}
          </div>
          <div
            style={{
              fontSize:      11,
              fontWeight:    500,
              textTransform: 'uppercase',
              letterSpacing: '0.12em',
              color:         'var(--ink-400)',
              marginTop:     5,
            }}
          >
            {pkg.category}
          </div>
        </div>

        {tone !== 'neutral' && (
          <Badge tone="caution" size="sm">
            Expires in {days} day{days === 1 ? '' : 's'}
          </Badge>
        )}
      </div>

      {/* Sessions progress */}
      <div style={{ marginTop: 14 }}>
        <div
          style={{
            display:        'flex',
            justifyContent: 'space-between',
            fontSize:       12.5,
            color:          'var(--ink-700)',
            marginBottom:   6,
          }}
        >
          <span>
            {pkg.sessions_remaining} of {pkg.sessions_total} sessions left
          </span>
          <span style={{ color: 'var(--ink-500)', fontFamily: 'var(--font-mono)' }}>{pct}%</span>
        </div>
        <div
          style={{
            height:       6,
            borderRadius: 3,
            background:   'var(--color-border)',
            overflow:     'hidden',
          }}
          role="progressbar"
          aria-valuenow={used}
          aria-valuemin={0}
          aria-valuemax={pkg.sessions_total}
        >
          <div
            style={{
              width:      `${pct}%`,
              height:     '100%',
              background: 'var(--mon-700)',
              transition: 'width 200ms ease',
            }}
          />
        </div>
      </div>
    </Card>
  )
}
