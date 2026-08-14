/**
 * Shared helpers for the Day / Week / Month calendar variants.
 *
 * All three views share:
 *   - status → visual mapping (block colour + dot + label)
 *   - the hour window (9 AM – 6 PM)
 *   - time-string parsing
 *   - deterministic doctor tint
 *
 * Keeping these in one file means a designer changing a status colour
 * lights up every view at once, with no risk of drift.
 */

// ── Time grid constants ─────────────────────────────────────────────────────

export const HOUR_START = 9       // 9 AM — first hour visible
export const HOUR_END   = 18      // 6 PM — exclusive
export const HOUR_PX    = 64      // vertical pixels per hour in Day/Week
export const TIME_COL   = 68      // width of left-side hour gutter

export const HOURS = Array.from(
  { length: HOUR_END - HOUR_START },
  (_, i) => HOUR_START + i,
)

// ── Status mapping ──────────────────────────────────────────────────────────

export type StatusKey =
  | 'confirmed'
  | 'in_session'
  | 'pending'
  | 'completed'
  | 'cancelled'

export interface StatusStyle {
  bg:    string
  text:  string
  rail:  string
  label: string
  dot:   string
}

/** Backend status (BOOKED, CONFIRMED, …) → visual category. */
export const STATUS_MAP: Record<string, StatusKey> = {
  BOOKED:      'pending',
  CONFIRMED:   'confirmed',
  CHECKED_IN:  'pending',
  IN_PROGRESS: 'in_session',
  COMPLETED:   'completed',
  CANCELLED:   'cancelled',
  NO_SHOW:     'cancelled',
}

export const STATUS_STYLES: Record<StatusKey, StatusStyle> = {
  confirmed: {
    bg:    'var(--mon-100)',
    text:  'var(--mon-800)',
    rail:  'var(--mon-500)',
    label: 'Confirmed',
    dot:   'var(--mon-500)',
  },
  in_session: {
    bg:    'var(--gold-100)',
    text:  'var(--gold-800)',
    rail:  'var(--gold-500)',
    label: 'In session',
    dot:   'var(--gold-500)',
  },
  pending: {
    bg:    'var(--linen-200)',
    text:  'var(--ink-700)',
    rail:  'var(--linen-500)',
    label: 'Pending',
    dot:   'var(--linen-500)',
  },
  completed: {
    bg:    'var(--ink-50)',
    text:  'var(--ink-500)',
    rail:  'var(--ink-300)',
    label: 'Completed',
    dot:   'var(--ink-300)',
  },
  cancelled: {
    bg:    'transparent',
    text:  'var(--ink-300)',
    rail:  'var(--ink-200)',
    label: 'Cancelled',
    dot:   'var(--ink-200)',
  },
}

/** Convenience accessor — backend status string → resolved style. */
export function styleForStatus(status: string): StatusStyle {
  const key = STATUS_MAP[status] ?? 'pending'
  return STATUS_STYLES[key]
}

// ── Helpers ─────────────────────────────────────────────────────────────────

/** Parse "HH:MM[:SS]" into decimal hours. "09:30:00" → 9.5. */
export function timeToHours(timeStr: string | null): number {
  if (!timeStr) return HOUR_START
  const [h, m] = timeStr.split(':').map(Number)
  return (h ?? 0) + ((m ?? 0) / 60)
}

/** Doctor avatar / chip background — deterministic from id. */
export function doctorAvatarBg(id: string): string {
  const tints = [
    'var(--mon-600)', 'var(--mon-500)',
    'var(--gold-500)', 'var(--gold-400)',
    'var(--kumkum-500)',
    '#3D5F7A', // soft info blue from the system
  ]
  let h = 0
  for (let i = 0; i < id.length; i++) h = (h * 31 + id.charCodeAt(i)) | 0
  return tints[Math.abs(h) % tints.length]
}

export function initials(name: string | null | undefined): string {
  if (!name) return '—'
  return name
    .split(' ')
    .filter(Boolean)
    .slice(0, 2)
    .map(w => w[0]!.toUpperCase())
    .join('')
}
