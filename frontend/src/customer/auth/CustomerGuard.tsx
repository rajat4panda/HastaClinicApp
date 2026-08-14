/**
 * CustomerGuard — protects customer routes (Step C1, updated C5).
 *
 * On mount, decodes the stored access token and proactively refreshes it
 * if it will expire within the next 5 minutes — so API calls inside the
 * portal always have a fresh token and never hit a reactive 401.
 *
 * Unauthenticated visitors are redirected to /customer/login.
 */
import { useEffect, useRef } from 'react'
import { Navigate, Outlet } from 'react-router-dom'
import { useCustomerAuthStore } from '@/customer/auth/customerAuthStore'
import { customerStorage } from '@/customer/lib/customerStorage'

// ── Token expiry helpers ──────────────────────────────────────────────────────

function getTokenExp(token: string): number | null {
  try {
    const payload = JSON.parse(atob(token.split('.')[1]))
    return typeof payload.exp === 'number' ? payload.exp : null
  } catch {
    return null
  }
}

function isExpiringSoon(token: string, thresholdSeconds = 300): boolean {
  const exp = getTokenExp(token)
  if (exp === null) return true
  return exp - Date.now() / 1000 < thresholdSeconds
}

// ── Guard component ───────────────────────────────────────────────────────────

export default function CustomerGuard() {
  const { isAuthenticated, setAuth, clearAuth, customer } = useCustomerAuthStore()
  const refreshed = useRef(false)

  useEffect(() => {
    if (!isAuthenticated || refreshed.current) return
    refreshed.current = true

    const accessToken  = customerStorage.loadAccessToken()
    const refreshToken = customerStorage.loadRefreshToken()

    if (!accessToken || !refreshToken) return
    if (!isExpiringSoon(accessToken)) return

    ;(async () => {
      try {
        const res = await fetch('/api/v1/customer/auth/refresh', {
          method:  'POST',
          headers: { 'Content-Type': 'application/json' },
          body:    JSON.stringify({ refresh_token: refreshToken }),
        })
        if (!res.ok) { clearAuth(); return }
        const data = await res.json()
        customerStorage.saveTokens(data.access_token, data.refresh_token)
        if (customer) setAuth(customer, data.access_token, data.refresh_token)
      } catch {
        // stay logged in — per-request refresh will handle it
      }
    })()
  }, [isAuthenticated]) // eslint-disable-line react-hooks/exhaustive-deps

  return isAuthenticated ? <Outlet /> : <Navigate to="/customer/login" replace />
}
