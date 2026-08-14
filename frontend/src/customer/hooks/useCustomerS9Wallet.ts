/**
 * useCustomerS9Wallet — S10-07.
 *
 * Fetches the customer's S9 wallet (cash credit + referral code) via
 * GET /api/v1/customer/s9-wallet. Separate from useCustomerWallet
 * which surfaces the legacy Step-9 packages/memberships/gift cards.
 *
 * Both render side-by-side on the wallet page during the transition.
 *
 * Cache: 60s staleTime — referral codes don't change, and balance
 * updates from POS-side redemptions take a moment to propagate
 * anyway. The cost of a stale read is negligible (UI re-renders on
 * tab refocus or manual pull-to-refresh).
 */
import { useQuery } from '@tanstack/react-query'

import customerApi from '@/customer/lib/customerApi'


export interface CustomerS9LedgerEntry {
  id:            string
  kind:          string
  amount:        string
  balance_after: string
  note:          string | null
  created_at:    string
}

export interface CustomerS9Wallet {
  balance:         string
  lifetime_credit: string
  referral_code:   string | null
  recent_entries:  CustomerS9LedgerEntry[]
  linked_patients: number
}


export const CUSTOMER_S9_WALLET_QUERY_KEY = ['customer-s9-wallet'] as const


export function useCustomerS9Wallet() {
  return useQuery({
    queryKey:  CUSTOMER_S9_WALLET_QUERY_KEY,
    queryFn:   async () => {
      const { data } = await customerApi.get<CustomerS9Wallet>('/s9-wallet')
      return data
    },
    staleTime: 60_000,
    gcTime:    5 * 60_000,
    retry: 1,
  })
}
