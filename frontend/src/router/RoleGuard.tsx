/**
 * HASTA — RoleGuard
 *
 * Wraps a route and redirects to /dashboard if the current user's role
 * is not in allowedRoles.  Shows a short error message via sessionStorage
 * so the Dashboard can surface it as a toast.
 */
import { Navigate } from 'react-router-dom'
import { useAuthStore } from '@/stores/authStore'
import type { UserRole } from '@/types'

interface Props {
  allowedRoles: UserRole[]
  children:     React.ReactNode
}

export function RoleGuard({ allowedRoles, children }: Props) {
  const role = useAuthStore((s) => s.user?.role) as UserRole | undefined

  if (!role || !allowedRoles.includes(role)) {
    // Stash a brief message for the dashboard to surface
    sessionStorage.setItem(
      'hasta_access_denied',
      `You don't have access to that page. Required: ${allowedRoles.join(', ')}.`
    )
    return <Navigate to="/dashboard" replace />
  }

  return <>{children}</>
}
