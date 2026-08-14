/**
 * HASTA Phase 2A · Customer UI components (P2-00)
 *
 * Canonical primitives for the customer app. Every screen in Phase 2B
 * composes from this set — no one-off components, no inline styling
 * outside these primitives.
 *
 * Usage:
 *   import { Button, ServiceCard, Sheet } from '@/customer/components/ui'
 *
 * Guardrails:
 *   - These components render ONLY inside an element with className="hasta-customer"
 *     so the CSS custom properties resolve. Usually that's the CustomerLayout.
 *   - They do NOT consume the root Tailwind theme — they use var(--mon-*), etc.
 *     from src/styles/customer.css.
 *   - All copy should come from useStrings() via src/lib/strings.ts, never inlined.
 */

export { Button } from './Button'
export type { ButtonProps } from './Button'

export { Input } from './Input'
export type { InputProps } from './Input'

export { OtpInput } from './OtpInput'
export type { OtpInputProps } from './OtpInput'

export { Card } from './Card'
export type { CardProps } from './Card'

export { ServiceCard } from './ServiceCard'
export type { ServiceCardProps } from './ServiceCard'

export { AppointmentCard } from './AppointmentCard'
export type { AppointmentCardProps } from './AppointmentCard'

export { Sheet } from './Sheet'
export type { SheetProps } from './Sheet'

export { Toast, ToastProvider } from './Toast'
export type { ToastProps, ToastVariant } from './Toast'

export { EmptyState } from './EmptyState'
export type { EmptyStateProps } from './EmptyState'

export { Badge } from './Badge'
export type { BadgeProps, BadgeVariant } from './Badge'
