import * as React from 'react'

export interface AppointmentCardProps {
  day: string | number
  month: string
  title: string
  meta: string
  status: 'confirmed' | 'in_progress' | 'completed' | 'cancelled' | 'pending'
  statusLabel?: string
  actionLabel?: string
  onAction?: () => void
  tone?: 'default' | 'past'
}

/**
 * Canonical Phase 2A AppointmentCard — Crest enterprise edition.
 *
 * The primary unit of the visit timeline. Date block on the left uses Crest
 * blue accent for upcoming, slate ink-600 for past. Status dot + label.
 * Action link (Manage / View notes) on the right.
 *
 * Visual layer rebuilt:
 *   • Date number is Inter 600 mono-style (was Fraunces 400)
 *   • Title is Inter 600 (was Fraunces 400)
 *   • Action CTA color is Crest blue (was monsoon green)
 *   • Border + hairline divider use slate `--color-border`
 *   • Status colors use enterprise palette tokens
 */

const statusConfig: Record<AppointmentCardProps['status'], { color: string; defaultLabel: string }> = {
  confirmed:   { color: 'var(--color-primary)',  defaultLabel: 'Confirmed' },
  in_progress: { color: 'var(--color-blue)',     defaultLabel: 'In session' },
  completed:   { color: 'var(--ink-400)',        defaultLabel: 'Completed' },
  cancelled:   { color: 'var(--color-red)',      defaultLabel: 'Cancelled' },
  pending:     { color: 'var(--color-amber)',    defaultLabel: 'Pending' },
}

export const AppointmentCard: React.FC<AppointmentCardProps> = ({
  day,
  month,
  title,
  meta,
  status,
  statusLabel,
  actionLabel,
  onAction,
  tone = 'default',
}) => {
  const cfg = statusConfig[status]
  const dateBlockBg = tone === 'past' ? 'var(--ink-500)' : 'var(--mon-700)'

  return (
    <div
      style={{
        background:   '#fff',
        border:       '1px solid var(--color-border)',
        borderRadius: 'var(--radius-lg)',
        boxShadow:    'var(--shadow-card)',
        padding:      18,
        fontFamily:   'var(--font-sans)',
      }}
    >
      <div style={{ display: 'flex', gap: 14, alignItems: 'flex-start' }}>
        <div
          aria-hidden
          style={{
            width:          52,
            height:         52,
            background:     dateBlockBg,
            borderRadius:   'var(--radius-md)',
            color:          '#fff',
            display:        'flex',
            flexDirection:  'column',
            alignItems:     'center',
            justifyContent: 'center',
            flexShrink:     0,
          }}
        >
          <span
            style={{
              fontSize:      20,
              fontWeight:    600,
              lineHeight:    1,
              letterSpacing: '-0.02em',
            }}
          >
            {day}
          </span>
          <span
            style={{
              fontSize:      9,
              fontWeight:    500,
              letterSpacing: '0.14em',
              textTransform: 'uppercase',
              marginTop:     3,
              opacity:       0.85,
              fontFamily:    'var(--font-mono)',
            }}
          >
            {month}
          </span>
        </div>
        <div style={{ minWidth: 0, flex: 1 }}>
          <div
            style={{
              fontSize:      14.5,
              fontWeight:    600,
              color:         'var(--ink-900)',
              lineHeight:    1.3,
              letterSpacing: '-0.01em',
            }}
          >
            {title}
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
        </div>
      </div>
      <div
        style={{
          display:        'flex',
          justifyContent: 'space-between',
          alignItems:     'center',
          marginTop:      14,
          paddingTop:     12,
          borderTop:      '1px solid var(--color-border)',
        }}
      >
        <span
          style={{
            fontSize:    11,
            color:       cfg.color,
            display:     'inline-flex',
            alignItems:  'center',
            gap:         5,
            fontWeight:  500,
          }}
        >
          <span
            aria-hidden
            style={{
              width:        6,
              height:       6,
              borderRadius: '50%',
              background:   cfg.color,
              display:      'inline-block',
            }}
          />
          {statusLabel ?? cfg.defaultLabel}
        </span>
        {onAction && actionLabel && (
          <button
            type="button"
            onClick={onAction}
            style={{
              background:    'transparent',
              border:        'none',
              fontSize:      12,
              color:         'var(--mon-700)',
              fontWeight:    600,
              cursor:        'pointer',
              padding:       0,
              fontFamily:    'inherit',
              letterSpacing: '-0.005em',
            }}
          >
            {actionLabel}
          </button>
        )}
      </div>
    </div>
  )
}

export default AppointmentCard
