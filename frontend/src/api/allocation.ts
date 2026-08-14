/**
 * api/allocation.ts — Axios calls + TanStack Query hooks for the lead
 * allocation engine (S17-A backend).
 *
 * Backend endpoints (mounted on /api/v1):
 *   GET    /allocation/rules              list (branch + global)
 *   POST   /allocation/rules              create
 *   PATCH  /allocation/rules/{id}         partial update / enable-disable
 *   DELETE /allocation/rules/{id}
 *   GET    /allocation/workload           open-lead counts per user
 *   POST   /leads/{id}/assign             set/clear owner
 *   POST   /leads/bulk-assign             assign batch (one user or distribute)
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import apiClient from '@/lib/axios'
import { leadKeys, type Lead } from '@/api/leads'

// ── Types (mirror app/schemas/allocation.py) ─────────────────────────────────

export type AllocationStrategy = 'ROUND_ROBIN' | 'LOAD_BALANCED' | 'FIXED'

export const ALLOCATION_STRATEGIES: { value: AllocationStrategy; label: string; desc: string }[] = [
  { value: 'ROUND_ROBIN',   label: 'Round robin',   desc: 'Rotate through the pool in order' },
  { value: 'LOAD_BALANCED', label: 'Load balanced', desc: 'Whoever has the fewest open leads' },
  { value: 'FIXED',         label: 'Fixed',         desc: 'First in the pool; spill over only when capped' },
]

export interface AllocationCriteria {
  sources?: string[]
  service_category_ids?: string[]
  min_score?: number
}

export interface AllocationRule {
  id: string
  branch_id: string | null
  name: string
  is_active: boolean
  priority: number
  criteria: AllocationCriteria
  strategy: AllocationStrategy
  user_pool: string[]
  max_active_leads: number | null
  reassign_idle_hours: number | null
  last_assigned_user_id: string | null
  created_at: string
  updated_at: string
}

export interface AllocationRulePayload {
  name: string
  branch_id?: string | null
  is_active?: boolean
  priority?: number
  criteria?: AllocationCriteria
  strategy?: AllocationStrategy
  user_pool: string[]
  max_active_leads?: number | null
  reassign_idle_hours?: number | null
}

export interface WorkloadRow {
  user_id: string
  full_name: string
  role: string
  by_stage: Record<string, number>
  total: number
}

export interface ServiceCategoryLite {   // S17-B
  id: string
  name: string
}

export interface BulkAssignResult {
  assigned: number
  skipped_lead_ids: string[]
  total_requested: number
}

// ── Query keys ───────────────────────────────────────────────────────────────

export const allocationKeys = {
  all:      ['allocation'] as const,
  rules:    () => [...allocationKeys.all, 'rules'] as const,
  workload: (branch_id?: string) =>
    [...allocationKeys.all, 'workload', branch_id ?? 'mine'] as const,
}

// ── API ──────────────────────────────────────────────────────────────────────

export const allocationApi = {
  listRules: async (): Promise<AllocationRule[]> => {
    const { data } = await apiClient.get('/allocation/rules')
    return data
  },
  createRule: async (payload: AllocationRulePayload): Promise<AllocationRule> => {
    const { data } = await apiClient.post('/allocation/rules', payload)
    return data
  },
  updateRule: async (id: string, payload: Partial<AllocationRulePayload>): Promise<AllocationRule> => {
    const { data } = await apiClient.patch(`/allocation/rules/${id}`, payload)
    return data
  },
  deleteRule: async (id: string): Promise<void> => {
    await apiClient.delete(`/allocation/rules/${id}`)
  },
  serviceCategories: async (): Promise<ServiceCategoryLite[]> => {   // S17-B
    const { data } = await apiClient.get('/allocation/service-categories')
    return data
  },
  workload: async (branch_id?: string): Promise<WorkloadRow[]> => {
    const { data } = await apiClient.get('/allocation/workload', {
      params: branch_id ? { branch_id } : undefined,
    })
    return data
  },
  assignLead: async (leadId: string, ownerId: string | null): Promise<Lead> => {
    const { data } = await apiClient.post(`/leads/${leadId}/assign`, { owner_id: ownerId })
    return data
  },
  bulkAssign: async (payload: {
    lead_ids: string[]
    owner_id?: string
    user_ids?: string[]
  }): Promise<BulkAssignResult> => {
    const { data } = await apiClient.post('/leads/bulk-assign', payload)
    return data
  },
}

// ── Hooks ────────────────────────────────────────────────────────────────────

export function useAllocationRules() {
  return useQuery({
    queryKey: allocationKeys.rules(),
    queryFn: allocationApi.listRules,
  })
}

export function useCreateAllocationRule() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: allocationApi.createRule,
    onSuccess: () => qc.invalidateQueries({ queryKey: allocationKeys.rules() }),
  })
}

export function useUpdateAllocationRule() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, payload }: { id: string; payload: Partial<AllocationRulePayload> }) =>
      allocationApi.updateRule(id, payload),
    onSuccess: () => qc.invalidateQueries({ queryKey: allocationKeys.rules() }),
  })
}

export function useDeleteAllocationRule() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: allocationApi.deleteRule,
    onSuccess: () => qc.invalidateQueries({ queryKey: allocationKeys.rules() }),
  })
}

export function useServiceCategories() {   // S17-B
  return useQuery({
    queryKey: [...allocationKeys.all, 'service-categories'],
    queryFn: allocationApi.serviceCategories,
    staleTime: 5 * 60_000,
  })
}

export function useWorkload(branch_id?: string, enabled = true) {
  return useQuery({
    queryKey: allocationKeys.workload(branch_id),
    queryFn: () => allocationApi.workload(branch_id),
    enabled,
    staleTime: 30_000,
  })
}

export function useAssignLead(leadId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (ownerId: string | null) => allocationApi.assignLead(leadId, ownerId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: leadKeys.detail(leadId) })
      qc.invalidateQueries({ queryKey: leadKeys.lists() })
      qc.invalidateQueries({ queryKey: allocationKeys.all })
    },
  })
}

export function useBulkAssign() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: allocationApi.bulkAssign,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: leadKeys.all })
      qc.invalidateQueries({ queryKey: allocationKeys.all })
    },
  })
}
