/**
 * api/branches.ts — Super Admin branch CRUD client.
 *
 * Backend endpoints (mounted on /api/v1, SUPER_ADMIN only):
 *   GET    /admin/branches?include_inactive=true|false   list
 *   GET    /admin/branches/{id}                          detail
 *   POST   /admin/branches                               create
 *   PATCH  /admin/branches/{id}                          update
 *   POST   /admin/branches/{id}/deactivate               soft-disable
 *   POST   /admin/branches/{id}/reactivate               restore
 *
 * BranchSwitcher in src/components/layout/BranchSwitcher.tsx also calls the
 * list endpoint — both share the `['admin', 'branches']` query key so that
 * mutations here invalidate the switcher too.
 */
import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseQueryOptions,
} from '@tanstack/react-query'
import apiClient from '@/lib/axios'

// ── Types (mirror app/schemas/branch.py) ────────────────────────────────────

export interface Branch {
  id:        string
  name:      string
  code:      string
  address:   string | null
  city:      string | null
  state:     string | null
  pincode:   string | null
  phone:     string | null
  email:     string | null
  gstin:     string | null
  is_active: boolean

  deposit_forfeiture_pct: string   // Decimal serialised as string
  rec_whatsapp_enabled:   boolean

  created_at: string
  updated_at: string
}

export interface BranchCreatePayload {
  name:     string
  code:     string
  city?:    string | null
  state?:   string | null
  pincode?: string | null
  address?: string | null
  phone?:   string | null
  email?:   string | null
  gstin?:   string | null
}

export interface BranchUpdatePayload {
  name?:    string
  code?:    string
  city?:    string | null
  state?:   string | null
  pincode?: string | null
  address?: string | null
  phone?:   string | null
  email?:   string | null
  gstin?:   string | null

  // Policy knobs — edit screen only.
  deposit_forfeiture_pct?: number | string | null
  rec_whatsapp_enabled?:   boolean | null
}

// ── Query keys ──────────────────────────────────────────────────────────────
// `['admin', 'branches']` matches the key used by BranchSwitcher so a single
// invalidate flushes both consumers.
export const branchKeys = {
  all:    () => ['admin', 'branches'] as const,
  list:   (includeInactive: boolean) =>
    ['admin', 'branches', { includeInactive }] as const,
  detail: (id: string) => ['admin', 'branches', 'detail', id] as const,
}

// ── Raw client ──────────────────────────────────────────────────────────────

export const branchesApi = {
  list: async (includeInactive = false): Promise<Branch[]> => {
    const { data } = await apiClient.get<Branch[]>('/admin/branches', {
      params: { include_inactive: includeInactive },
    })
    return data
  },

  get: async (id: string): Promise<Branch> => {
    const { data } = await apiClient.get<Branch>(`/admin/branches/${id}`)
    return data
  },

  create: async (payload: BranchCreatePayload): Promise<Branch> => {
    const { data } = await apiClient.post<Branch>('/admin/branches', payload)
    return data
  },

  update: async (id: string, payload: BranchUpdatePayload): Promise<Branch> => {
    const { data } = await apiClient.patch<Branch>(`/admin/branches/${id}`, payload)
    return data
  },

  deactivate: async (id: string): Promise<Branch> => {
    const { data } = await apiClient.post<Branch>(`/admin/branches/${id}/deactivate`)
    return data
  },

  reactivate: async (id: string): Promise<Branch> => {
    const { data } = await apiClient.post<Branch>(`/admin/branches/${id}/reactivate`)
    return data
  },
}

// ── Hooks ───────────────────────────────────────────────────────────────────

export function useBranches(
  includeInactive = false,
  options?: Partial<UseQueryOptions<Branch[]>>,
) {
  return useQuery({
    queryKey: branchKeys.list(includeInactive),
    queryFn:  () => branchesApi.list(includeInactive),
    staleTime: 60_000,
    ...options,
  })
}

export function useBranch(
  id: string | undefined,
  options?: Partial<UseQueryOptions<Branch>>,
) {
  return useQuery({
    queryKey: branchKeys.detail(id ?? ''),
    queryFn:  () => branchesApi.get(id as string),
    enabled:  !!id,
    ...options,
  })
}

export function useCreateBranch() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: branchesApi.create,
    onSuccess: () => qc.invalidateQueries({ queryKey: branchKeys.all() }),
  })
}

export function useUpdateBranch() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, payload }: { id: string; payload: BranchUpdatePayload }) =>
      branchesApi.update(id, payload),
    onSuccess: (branch) => {
      qc.invalidateQueries({ queryKey: branchKeys.all() })
      qc.setQueryData(branchKeys.detail(branch.id), branch)
    },
  })
}

export function useDeactivateBranch() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: branchesApi.deactivate,
    onSuccess: () => qc.invalidateQueries({ queryKey: branchKeys.all() }),
  })
}

export function useReactivateBranch() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: branchesApi.reactivate,
    onSuccess: () => qc.invalidateQueries({ queryKey: branchKeys.all() }),
  })
}
