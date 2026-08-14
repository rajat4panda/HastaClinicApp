import * as React from 'react'
import { Badge, type BadgeVariant } from './Badge'

export interface ServiceCardProps {
  name: string
  meta: string
  priceFromLabel?: string
  priceAmount: string
  currency?: string
  chip?: { label: string; variant?: Extract<BadgeVariant, 'new' | 'popular' | 'package'> }
  onReserve?: () => void
  reserveLabel?: string
}

/**
 * Canonical Phase 2A ServiceCard — Crest enterprise edition.
 *
 * Visual layer rebuilt from warm/Fraunces to slate/Inter:
 *   • Title is Inter 600 (was Fraunces 400)
 *   • Price is Inter 600 (was Fraunces 400)
 *   • Reserve CTA color is Crest blue (was monsoon green)
 *   • Border + hairline divider use `--color-border` slate hairline
 *   • Hover state uses shadow lift, not transform
 */
export const ServiceCard: React.FC<ServiceCardProps> = ({
  name,
  meta,
  priceFromLabel = 'From',
  priceAmount,
  currency = '₹',
  chip,
  onReserve,
  reserveLabel = 'Reserve →',
}) => {
  const [hovered, setHovered] = React.useState(false)

  return (
    <div
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      style={{
        background:   '#fff',
        border:       `1px solid ${hovered ? 'var(--color-border-2)' : 'var(--color-border)'}`,
        borderRadius: 'var(--radius-lg)',
        padding:      18,
        fontFamily:   'var(--font-sans)',
        boxShadow:    hovered ? 'var(--shadow-sm)' : 'var(--shadow-card)',
        transition:   'border-color var(--transition-fast), box-shadow var(--transition-fast)',
      }}
    >
      {chip && (
        <div style={{ marginBottom: 10 }}>
          <Badge variant={chip.variant ?? 'popular'}>{chip.label}</Badge>
        </div>
      )}
      <div
        style={{
          fontSize:      15,
          fontWeight:    600,
          color:         'var(--ink-900)',
          lineHeight:    1.25,
          letterSpacing: '-0.01em',
        }}
      >
        {name}
      </div>
      <div
        style={{
          fontSize:  12,
          color:     'var(--ink-500)',
          marginTop: 4,
        }}
      >
        {meta}
      </div>
      <div
        style={{
          display:        'flex',
          justifyContent: 'space-between',
          alignItems:     'flex-end',
          marginTop:      16,
          paddingTop:     14,
          borderTop:      '1px solid var(--color-border)',
        }}
      >
        <div>
          <div
            style={{
              fontSize:      10,
              color:         'var(--ink-400)',
              textTransform: 'uppercase',
              letterSpacing: '0.12em',
              fontWeight:    500,
            }}
          >
            {priceFromLabel}
          </div>
          <div
            style={{
              fontSize:      18,
              fontWeight:    600,
              color:         'var(--ink-900)',
              letterSpacing: '-0.015em',
              marginTop:     3,
            }}
          >
            {currency}
            {priceAmount}
          </div>
        </div>
        {onReserve && (
          <button
            onClick={onReserve}
            type="button"
            style={{
              background:    'transparent',
              color:         'var(--mon-700)',
              border:        'none',
              fontSize:      12,
              fontWeight:    600,
              cursor:        'pointer',
              padding:       0,
              fontFamily:    'inherit',
              letterSpacing: '-0.005em',
            }}
          >
            {reserveLabel}
          </button>
        )}
      </div>
    </div>
  )
}

export default ServiceCard
