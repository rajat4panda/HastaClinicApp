/**
 * HASTA Customer — Auth Zustand store (Step C1).
 * Completely separate from the staff useAuthStore.
 */
import { create } from 'zustand'
import { customerStorage } from '@/customer/lib/customerStorage'
import type { CustomerProfile } from '@/customer/types'

interface CustomerAuthState {
  customer:        CustomerProfile | null
  accessToken:     string | null
  isAuthenticated: boolean

  setAuth:   (customer: CustomerProfile, accessToken: string, refreshToken: string) => void
  clearAuth: () => void
  updateProfile: (updates: Partial<CustomerProfile>) => void
}

export const useCustomerAuthStore = create<CustomerAuthState>()((set, get) => ({
  customer:        customerStorage.loadProfile(),
  accessToken:     customerStorage.loadAccessToken(),
  isAuthenticated: !!customerStorage.loadProfile() && !!customerStorage.loadAccessToken(),

  setAuth: (customer, accessToken, refreshToken) => {
    customerStorage.saveProfile(customer)
    customerStorage.saveTokens(accessToken, refreshToken)
    set({ customer, accessToken, isAuthenticated: true })
  },

  clearAuth: () => {
    customerStorage.clear()
    set({ customer: null, accessToken: null, isAuthenticated: false })
  },

  updateProfile: (updates) => {
    const current = get().customer
    if (!current) return
    const updated = { ...current, ...updates }
    customerStorage.saveProfile(updated)
    set({ customer: updated })
  },
}))
