/**
 * HASTA Customer — Services catalog API hooks (Step C2).
 *
 * Iter 3 hotfix:
 * - Routes calls through customerApi (the customer axios instance) instead of
 *   bare global axios. Both work because we're using same-origin paths, but
 *   routing through customerApi means:
 *     • One source of truth for baseURL resolution (browser-safe)
 *     • Auth header included automatically when present (harmless on public
 *       endpoints, but important once we add per-customer pricing)
 *     • Centralised 401 handling
 * - `useBranchId()` validates the localStorage value is a non-empty UUID-ish
 *   string before returning. Stops hooks from firing with `undefined`/`null`/
 *   empty-string branch_ids that otherwise cause silent empty results.
 */
import { useQuery } from '@tanstack/react-query'
import customerApi from '@/customer/lib/customerApi'
import type { Service, ServiceCategory, ServiceListResponse } from '@/customer/types'

// Branch ID is required for all catalog queries. Resolved from localStorage,
// which is populated by the bootstrap effect inside CustomerLayout.
export function useBranchId(): string | null {
  const v = localStorage.getItem('hasta_branch_id')
  if (!v || v.length < 32) return null
  return v
}

export function useServiceCategories(branchId: string | null) {
  return useQuery<ServiceCategory[]>({
    queryKey: ['customer', 'categories', branchId],
    queryFn: async () => {
      const { data } = await customerApi.get('/categories', {
        params: { branch_id: branchId },
      })
      return data
    },
    enabled: !!branchId,
    staleTime: 5 * 60 * 1000,
  })
}

export function useServices(
  branchId: string | null,
  opts?: { categoryId?: string; search?: string; page?: number; size?: number },
) {
  return useQuery<ServiceListResponse>({
    queryKey: ['customer', 'services', branchId, opts],
    queryFn: async () => {
      const { data } = await customerApi.get('/services', {
        params: {
          branch_id:   branchId,
          category_id: opts?.categoryId,
          search:      opts?.search,
          page:        opts?.page ?? 1,
          size:        opts?.size ?? 20,
        },
      })
      return data
    },
    enabled: !!branchId,
    staleTime: 5 * 60 * 1000,
    retry: 1, // surface failures fast instead of retrying silently
  })
}

export function useService(branchId: string | null, serviceId: string | null) {
  return useQuery<Service>({
    queryKey: ['customer', 'service', branchId, serviceId],
    queryFn: async () => {
      const { data } = await customerApi.get(`/services/${serviceId}`, {
        params: { branch_id: branchId },
      })
      return data
    },
    enabled: !!branchId && !!serviceId,
    staleTime: 5 * 60 * 1000,
  })
}
