/**
 * EmptyState — Crest enterprise edition.
 *
 * Drop Fraunces, drop the warm icon-bubble palette. Tighter typography,
 * cooler tones. Same prop surface area as before.
 *
 *   <EmptyState
 *     icon={<Calendar size={20} />}
 *     title="No upcoming visits yet"
 *     body="Reserve a treatment to see it here with prep notes and reminders."
 *     cta={{ label: 'Browse services', onClick: handleExplore }}
 *   />
 */
import * as React from 'react'
import { Button } from './Button'

export interface EmptyStateProps {
  icon?: React.ReactNode
  title: string
  body?: string
  cta?: { label: string; onClick: () => void; variant?: 'primary' | 'secondary' }
  tone?: 'success' | 'caution' | 'neutral' | 'info'
}

const toneStyles: Record<NonNullable<EmptyStateProps['tone']>, { bg: string; color: string }> = {
  info:    { bg: 'var(--color-primary-lt)', color: 'var(--color-primary-dk)' },
  success: { bg: 'var(--color-green-lt)',   color: 'var(--color-green)' },
  caution: { bg: 'var(--color-amber-lt)',   color: 'var(--color-amber)' },
  neutral: { bg: 'var(--linen-200)',        color: 'var(--ink-500)' },
}

export const EmptyState: React.FC<EmptyStateProps> = ({
  icon,
  title,
  body,
  cta,
  tone = 'info',
}) => {
  const colors = toneStyles[tone]

  return (
    <div
      style={{
        textAlign:    'center',
        padding:      '32px 24px',
        background:   '#fff',
        border:       '1px solid var(--color-border)',
        borderRadius: 'var(--radius-lg)',
        boxShadow:    'var(--shadow-card)',
      }}
    >
      {icon && (
        <div
          aria-hidden
          style={{
            width:         44,
            height:        44,
            margin:        '0 auto 14px',
            borderRadius:  '50%',
            background:    colors.bg,
            color:         colors.color,
            display:       'flex',
            alignItems:    'center',
            justifyContent:'center',
          }}
        >
          {icon}
        </div>
      )}
      <div
        style={{
          fontFamily:    'var(--font-sans)',
          fontSize:      15,
          fontWeight:    600,
          color:         'var(--ink-900)',
          letterSpacing: '-0.01em',
          marginBottom:  6,
          lineHeight:    1.3,
        }}
      >
        {title}
      </div>
      {body && (
        <div
          style={{
            fontFamily:   'var(--font-sans)',
            fontSize:     13,
            color:        'var(--ink-500)',
            marginBottom: 16,
            lineHeight:   1.55,
            maxWidth:     320,
            marginLeft:   'auto',
            marginRight:  'auto',
          }}
        >
          {body}
        </div>
      )}
      {cta && (
        <Button variant={cta.variant ?? 'primary'} size="sm" onClick={cta.onClick}>
          {cta.label}
        </Button>
      )}
    </div>
  )
}

export default EmptyState
