/**
 * HASTA Customer — Auth persistence (Step C1).
 * Uses localStorage (not sessionStorage) so the customer stays logged in
 * across tabs and app restarts — appropriate for a consumer-facing portal.
 */
import type { CustomerProfile } from '@/customer/types'

const CUSTOMER_USER_KEY    = 'hasta_customer_user'
const CUSTOMER_TOKEN_KEY   = 'hasta_customer_token'
const CUSTOMER_REFRESH_KEY = 'hasta_customer_refresh'

export const customerStorage = {
  saveProfile(profile: CustomerProfile): void {
    localStorage.setItem(CUSTOMER_USER_KEY, JSON.stringify(profile))
  },
  loadProfile(): CustomerProfile | null {
    try {
      const raw = localStorage.getItem(CUSTOMER_USER_KEY)
      return raw ? (JSON.parse(raw) as CustomerProfile) : null
    } catch {
      return null
    }
  },
  saveTokens(accessToken: string, refreshToken: string): void {
    localStorage.setItem(CUSTOMER_TOKEN_KEY, accessToken)
    localStorage.setItem(CUSTOMER_REFRESH_KEY, refreshToken)
  },
  loadAccessToken(): string | null {
    return localStorage.getItem(CUSTOMER_TOKEN_KEY)
  },
  loadRefreshToken(): string | null {
    return localStorage.getItem(CUSTOMER_REFRESH_KEY)
  },
  clear(): void {
    localStorage.removeItem(CUSTOMER_USER_KEY)
    localStorage.removeItem(CUSTOMER_TOKEN_KEY)
    localStorage.removeItem(CUSTOMER_REFRESH_KEY)
  },
}
