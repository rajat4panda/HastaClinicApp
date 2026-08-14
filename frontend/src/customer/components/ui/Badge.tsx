/**
 * Badge — Crest enterprise edition.
 *
 * All variants repointed to the staff semantic palette:
 *   success → green
 *   warning → amber
 *   danger  → red
 *   info    → Crest blue
 *   neutral → slate
 *   new/popular/package — chip variants in blue/slate tones
 *
 * Pill shape preserved. Letter-spacing tightened (was 0.06em; reads cramped
 * at 10px). 11px font (was 10px) — staff dashboard standard.
 *
 * Behavioral surface area unchanged.
 *   <Badge variant="success">Confirmed</Badge>
 *   <Badge variant="popular" showDot={false}>Most booked</Badge>
 */
import * as React from 'react'

export type BadgeVariant =
  | 'success'
  | 'warning'
  | 'danger'
  | 'neutral'
  | 'info'
  | 'new'
  | 'popular'
  | 'package'

export interface BadgeProps {
  children: React.ReactNode
  variant?: BadgeVariant
  showDot?: boolean
  size?: 'sm' | 'md'
}

const variantStyles: Record<BadgeVariant, { bg: string; color: string; dot: string }> = {
  // ── Status ────────────────────────────────────────────────────────────
  success: {
    bg:    'var(--color-green-lt)',
    color: 'var(--color-green)',
    dot:   'var(--color-green)',
  },
  warning: {
    bg:    'var(--color-amber-lt)',
    color: 'var(--color-amber)',
    dot:   'var(--color-amber)',
  },
  danger: {
    bg:    'var(--color-red-lt)',
    color: 'var(--color-red)',
    dot:   'var(--color-red)',
  },
  info: {
    bg:    'var(--color-primary-lt)',
    color: 'var(--color-primary-dk)',
    dot:   'var(--color-primary)',
  },
  neutral: {
    bg:    'var(--linen-100)',
    color: 'var(--ink-700)',
    dot:   'var(--ink-500)',
  },
  // ── Chip ──────────────────────────────────────────────────────────────
  new: {
    bg:    'var(--color-primary-lt)',
    color: 'var(--color-primary-dk)',
    dot:   'var(--color-primary)',
  },
  popular: {
    bg:    'var(--linen-200)',
    color: 'var(--ink-700)',
    dot:   'var(--ink-500)',
  },
  package: {
    bg:    'var(--color-purple-lt)',
    color: 'var(--color-purple)',
    dot:   'var(--color-purple)',
  },
}

export const Badge: React.FC<BadgeProps> = ({
  children,
  variant = 'popular',
  showDot,
  size = 'sm',
}) => {
  const cfg = variantStyles[variant]
  const isStatus = ['success', 'warning', 'danger', 'neutral', 'info'].includes(variant)
  const resolvedShowDot = showDot ?? isStatus

  return (
    <span
      style={{
        display:        'inline-flex',
        alignItems:     'center',
        gap:            5,
        padding:        size === 'md' ? '4px 10px' : '3px 9px',
        borderRadius:   'var(--radius-full)',
        fontFamily:     'var(--font-sans)',
        fontSize:       size === 'md' ? 11.5 : 10.5,
        fontWeight:     500,
        letterSpacing:  isStatus ? '-0.005em' : '0.04em',
        textTransform:  isStatus ? 'none' : 'uppercase',
        background:     cfg.bg,
        color:          cfg.color,
        whiteSpace:     'nowrap',
      }}
    >
      {resolvedShowDot && (
        <span
          aria-hidden
          style={{
            width:        5,
            height:       5,
            borderRadius: '50%',
            background:   cfg.dot,
            display:      'inline-block',
            flexShrink:   0,
          }}
        />
      )}
      {children}
    </span>
  )
}

export default Badge
