/**
 * useCustomerWallet — React Query hook (P5-07).
 *
 * Fetches GET /api/v1/customer/wallet via the customer-side axios
 * instance (which carries the customer access token automatically and
 * handles 401 → /customer/login redirect).
 *
 * Cache strategy: 60s staleTime, 5min gcTime. Wallet data isn't
 * write-heavy; a session redemption that pushes a package to 80% used
 * goes through the staff-side POST and won't reflect in the customer
 * cache for up to a minute. That's acceptable here — the customer
 * doesn't need real-time updates and over-fetching costs us API
 * round-trips that don't change the rendered output.
 *
 * Manual invalidation is exposed for the renewal flow: when the
 * customer renews a package via the upsell offer (P5-06's
 * /customer/packages/renew route), the success path should call
 * ``queryClient.invalidateQueries({queryKey: ['customer-wallet']})``
 * so the new package shows up immediately.
 */
import { useQuery } from '@tanstack/react-query'

import customerApi from '@/customer/lib/customerApi'
import type { CustomerWallet } from '@/customer/types/wallet'


export const CUSTOMER_WALLET_QUERY_KEY = ['customer-wallet'] as const


async function fetchWallet(): Promise<CustomerWallet> {
  const response = await customerApi.get<CustomerWallet>('/wallet')
  return response.data
}


export function useCustomerWallet() {
  return useQuery({
    queryKey:  CUSTOMER_WALLET_QUERY_KEY,
    queryFn:   fetchWallet,
    staleTime: 60_000,         // 1 min
    gcTime:    5 * 60_000,     // 5 min
    // Retry sparingly — wallet failures shouldn't spam the API; the
    // axios interceptor already handles the 401 case via redirect.
    retry: 1,
  })
}
