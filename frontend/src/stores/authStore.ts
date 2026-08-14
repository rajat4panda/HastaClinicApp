/**
 * HASTA — Auth Zustand store.
 * Persists BOTH user profile AND access token to sessionStorage
 * so both survive page refresh within the same browser tab.
 */
import { create } from 'zustand'
import { authStorage } from '@/lib/authStorage'
import type { UserProfile, UserRole } from '@/types'

interface AuthState {
  user:            UserProfile | null
  accessToken:     string | null
  isAuthenticated: boolean
  /** P3-15: Super Admin branch context override. Sent as X-Branch-Id header. */
  activeBranchId:  string | null

  setAuth:         (user: UserProfile, token: string) => void
  clearAuth:       () => void
  updateToken:     (token: string) => void
  /** S23: merge fields into the current user (e.g. clear must_change_password). */
  patchUser:       (partial: Partial<UserProfile>) => void
  /** P3-15: Switch branch context (Super Admin only). */
  setActiveBranch: (branchId: string | null) => void
}

export const useAuthStore = create<AuthState>()((set) => ({
  user:            authStorage.loadUser(),
  accessToken:     authStorage.loadToken(),
  isAuthenticated: !!authStorage.loadUser() && !!authStorage.loadToken(),
  activeBranchId:  sessionStorage.getItem('hasta_active_branch') ?? null,

  setAuth: (user, accessToken) => {
    authStorage.saveUser(user)
    authStorage.saveToken(accessToken)
    set({ user, accessToken, isAuthenticated: true })
  },

  clearAuth: () => {
    authStorage.clearUser()
    sessionStorage.removeItem('hasta_active_branch')
    set({ user: null, accessToken: null, isAuthenticated: false, activeBranchId: null })
  },

  updateToken: (accessToken) => {
    authStorage.saveToken(accessToken)
    set({ accessToken })
  },

  patchUser: (partial) =>
    set((s) => {
      if (!s.user) return s
      const merged = { ...s.user, ...partial }
      authStorage.saveUser(merged)
      return { user: merged }
    }),

  setActiveBranch: (branchId) => {
    if (branchId) sessionStorage.setItem('hasta_active_branch', branchId)
    else sessionStorage.removeItem('hasta_active_branch')
    set({ activeBranchId: branchId })
  },
}))

export const selectRole         = (s: AuthState): UserRole | null => s.user?.role ?? null
export const selectUser         = (s: AuthState): UserProfile | null => s.user
export const selectToken        = (s: AuthState): string | null => s.accessToken
export const selectActiveBranch = (s: AuthState): string | null =>
  s.activeBranchId ?? s.user?.branch_id ?? null
