/**
 * HASTA — Auth persistence.
 * Stores user profile AND access token in sessionStorage.
 * sessionStorage clears when the browser tab closes — appropriate for clinic use.
 */
import type { UserProfile } from '@/types'

const USER_KEY  = 'hasta_user'
const TOKEN_KEY = 'hasta_token'

export const authStorage = {
  saveUser(user: UserProfile): void {
    sessionStorage.setItem(USER_KEY, JSON.stringify(user))
  },
  loadUser(): UserProfile | null {
    try {
      const raw = sessionStorage.getItem(USER_KEY)
      return raw ? (JSON.parse(raw) as UserProfile) : null
    } catch {
      return null
    }
  },
  saveToken(token: string): void {
    sessionStorage.setItem(TOKEN_KEY, token)
  },
  loadToken(): string | null {
    return sessionStorage.getItem(TOKEN_KEY)
  },
  clearUser(): void {
    sessionStorage.removeItem(USER_KEY)
    sessionStorage.removeItem(TOKEN_KEY)
  },
}
