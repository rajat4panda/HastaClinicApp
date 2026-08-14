/**
 * HASTA — ProtectedRoute
 *
 * Guards all authenticated routes.
 * Only checks: is the user logged in?
 * Per-route role checks are handled by <RoleGuard> inside routes.tsx.
 */
import { Navigate, useLocation } from 'react-router-dom'
import { useAuthStore } from '@/stores/authStore'
import ForcePasswordChange from '@/pages/ForcePasswordChange'

interface Props { children: React.ReactNode }

export function ProtectedRoute({ children }: Props) {
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated)
  const mustChange      = useAuthStore((s) => s.user?.must_change_password ?? false)
  const location        = useLocation()

  if (!isAuthenticated) {
    return <Navigate to="/login" state={{ from: location }} replace />
  }

  // S23 — admin-created accounts / post-reset must set their own password
  // before using the app.
  if (mustChange) {
    return <ForcePasswordChange />
  }

  return <>{children}</>
}
