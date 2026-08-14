/**
 * Card — Crest enterprise edition.
 *
 * Flat white surface with hairline border + a subtle card shadow (matches
 * the staff app's inventory/invoice/patient table cards). No more
 * unstyled flat boxes — there's now a faint elevation that helps cards
 * separate from the cool grey page background.
 *
 * Variants:
 *   default        — standard surface card
 *   sunken         — slightly recessed (linen-100 fill, no shadow)
 *   subtle-success — soft blue wash (info treatment)
 *   subtle-caution — soft amber wash
 *
 * Behavioral surface area unchanged.
 *   <Card>...</Card>
 *   <Card variant="subtle-success" padding="lg">...</Card>
 *   <Card interactive onClick={...}>...</Card>
 */
import * as React from 'react'

export interface CardProps extends React.HTMLAttributes<HTMLDivElement> {
  variant?: 'default' | 'sunken' | 'subtle-success' | 'subtle-caution'
  padding?: 'none' | 'sm' | 'md' | 'lg'
  interactive?: boolean
}

const paddingMap: Record<NonNullable<CardProps['padding']>, string> = {
  none: '0',
  sm:   '12px',
  md:   '16px',
  lg:   '20px',
}

const variantMap: Record<NonNullable<CardProps['variant']>, React.CSSProperties> = {
  default: {
    background: '#fff',
    border:     '1px solid var(--color-border)',
    boxShadow:  'var(--shadow-card)',
  },
  sunken: {
    background: 'var(--linen-100)',
    border:     '1px solid var(--color-border)',
    boxShadow:  'none',
  },
  'subtle-success': {
    background: 'var(--mon-50)',
    border:     '1px solid var(--mon-200)',
    boxShadow:  'none',
  },
  'subtle-caution': {
    background: 'var(--color-amber-lt)',
    border:     '1px solid rgba(146, 64, 14, 0.18)',
    boxShadow:  'none',
  },
}

export const Card = React.forwardRef<HTMLDivElement, CardProps>(
  (
    { variant = 'default', padding = 'md', interactive = false, style, children, onMouseEnter, onMouseLeave, ...rest },
    ref,
  ) => {
    const [hovered, setHovered] = React.useState(false)

    const interactiveOverlay: React.CSSProperties = interactive && hovered
      ? {
          borderColor: 'var(--color-border-2)',
          boxShadow:   variant === 'default' ? 'var(--shadow-sm)' : variantMap[variant].boxShadow,
        }
      : {}

    return (
      <div
        ref={ref}
        style={{
          borderRadius: 'var(--radius-lg)',
          padding:      paddingMap[padding],
          transition:   interactive
            ? 'border-color var(--transition-fast), box-shadow var(--transition-fast)'
            : undefined,
          cursor: interactive ? 'pointer' : undefined,
          ...variantMap[variant],
          ...interactiveOverlay,
          ...style,
        }}
        onMouseEnter={(e) => { if (interactive) setHovered(true);  onMouseEnter?.(e) }}
        onMouseLeave={(e) => { if (interactive) setHovered(false); onMouseLeave?.(e) }}
        {...rest}
      >
        {children}
      </div>
    )
  },
)
Card.displayName = 'Card'

export default Card
