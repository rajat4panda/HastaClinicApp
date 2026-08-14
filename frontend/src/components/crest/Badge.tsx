/**
 * Crest-style Badge — semantic chip with auto-status mapping.
 * Coexists with Hasta's shadcn `badge.tsx` (different name).
 */
import React from 'react'
import styles from './Badge.module.css'

export type BadgeVariant = 'green' | 'amber' | 'red' | 'blue' | 'purple' | 'teal' | 'grey'

interface Props {
  variant?: BadgeVariant
  children: React.ReactNode
  className?: string
  dot?: boolean
}

// Status string → variant — useful for clinical/billing statuses
const STATUS_MAP: Record<string, BadgeVariant> = {
  // Appointment statuses
  completed:    'green',
  confirmed:    'green',
  booked:       'blue',
  in_progress:  'amber',
  checked_in:   'amber',
  cancelled:    'grey',
  no_show:      'red',
  // Invoice statuses
  paid:         'green',
  pending:      'amber',
  partial:      'amber',
  overdue:      'red',
  draft:        'grey',
  void:         'grey',
  // Generic
  active:       'green',
  inactive:     'grey',
  archived:     'grey',
  warning:      'amber',
  failed:       'red',
  success:      'green',
}

export function Badge({ variant = 'grey', children, className, dot }: Props) {
  const cls = [styles.badge, styles[variant], className ?? ''].filter(Boolean).join(' ')
  return (
    <span className={cls}>
      {dot && <span className={styles.dot} />}
      {children}
    </span>
  )
}

export function StatusBadge({ status }: { status: string }) {
  const variant = STATUS_MAP[status?.toLowerCase()] ?? 'grey'
  return (
    <Badge variant={variant} dot>
      {status?.replace(/_/g, ' ') ?? '—'}
    </Badge>
  )
}
