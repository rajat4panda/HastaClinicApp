/**
 * api/leads.ts — Axios calls + TanStack Query hooks for the lead CRM (S4 backend).
 *
 * Backend endpoints (mounted on /api/v1):
 *   POST   /public/leads                   (no auth, used by ad landings)
 *   GET    /leads                          (filters: stage, owner, source, branch)
 *   GET    /leads/pipeline                 (counts per stage)
 *   POST   /leads                          (staff-created walk-in lead)
 *   GET    /leads/{id}
 *   PATCH  /leads/{id}
 *   POST   /leads/{id}/transition
 *   POST   /leads/{id}/lost
 *   POST   /leads/{id}/convert
 *   POST   /leads/{id}/activities
 */
import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseQueryOptions,
} from '@tanstack/react-query'
import apiClient from '@/lib/axios'

// ── Types (mirror app/schemas/lead.py) ───────────────────────────────────────

export type LeadStage =
  | 'NEW' | 'CONTACTED' | 'QUALIFIED' | 'CONSULTED' | 'WON' | 'LOST'

export const LEAD_STAGES: LeadStage[] = [
  'NEW', 'CONTACTED', 'QUALIFIED', 'CONSULTED', 'WON', 'LOST',
]

export type LeadLostReason =
  | 'PRICE' | 'UNREACHABLE' | 'NOT_ELIGIBLE' | 'COMPETITOR'
  | 'NO_INTEREST' | 'DUPLICATE' | 'OTHER'

export const LEAD_LOST_REASONS: LeadLostReason[] = [
  'PRICE', 'UNREACHABLE', 'NOT_ELIGIBLE', 'COMPETITOR',
  'NO_INTEREST', 'DUPLICATE', 'OTHER',
]

export type LeadActivityType =
  | 'CREATED' | 'ASSIGNED' | 'CONTACTED' | 'NOTE'
  | 'STAGE_CHANGE' | 'CONVERTED' | 'LOST'

export interface LeadActivity {
  id: string
  lead_id: string
  user_id: string | null
  activity_type: LeadActivityType
  channel: string | null
  summary: string | null
  occurred_at: string
}

export interface Lead {
  id: string
  branch_id: string | null
  full_name: string
  phone: string
  email: string | null
  stage: LeadStage
  owner_id: string | null
  source: string
  utm_source:   string | null
  utm_medium:   string | null
  utm_campaign: string | null
  interested_service_ids: string | null
  notes: string | null
  first_contacted_at: string | null
  last_contacted_at:  string | null
  qualified_at: string | null
  consulted_at: string | null
  won_at:  string | null
  lost_at: string | null
  lost_reason: LeadLostReason | null
  lost_notes: string | null
  converted_patient_id: string | null
  // ── S12 — score fields embedded in LeadOut ──────────────────────────────
  score?:            number
  score_bucket?:     'COLD' | 'WARM' | 'HOT' | 'VERY_HOT'
  score_factors?:    Array<{ category: string; factor: string; points: number }>
  score_updated_at?: string | null
  created_at: string
  updated_at: string
}

export interface LeadDetail extends Lead {
  activities: LeadActivity[]
}

export interface LeadListParams {
  branch_id?: string
  stage?:     LeadStage
  owner_id?:  string
  source?:    string
  /** Fuzzy name search (S8) */
  q?:         string
  /** S12 — sort by created_at (default) or score (DESC, hottest first) */
  sort_by?:   'created_at' | 'score'
  /** Aliases accepted by the frontend hook for ergonomic call sites */
  search?:    string   // alias for q
  page?:      number   // computed into offset
  page_size?: number   // alias for limit
  limit?:     number
  offset?:    number
}

export interface LeadCreatePayload {
  full_name: string
  phone: string
  email?: string
  branch_id?: string
  source?: string
  owner_id?: string
  notes?: string
  interested_service_ids?: string[]
}

export interface LeadUpdatePayload {
  full_name?: string
  email?: string
  branch_id?: string
  owner_id?: string
  notes?: string
}

export interface LeadConvertPayload {
  branch_id: string
  first_name?: string
  last_name?: string
  dob?: string
  gender?: string
  address?: string
  medical_history?: {
    allergies?: string[]
    conditions?: string[]
    medications?: string[]
    surgical_history?: string[]
    notes?: string
  }
}

export interface PipelineCount {
  stage: LeadStage
  count: number
}

export interface PipelineSummary {
  counts: PipelineCount[]
  total: number
}

// ── Query keys ───────────────────────────────────────────────────────────────

export const leadKeys = {
  all:        ['leads'] as const,
  lists:      () => [...leadKeys.all, 'list'] as const,
  list:       (params: LeadListParams) => [...leadKeys.lists(), params] as const,
  pipeline:   (branch_id?: string) => [...leadKeys.all, 'pipeline', branch_id ?? 'all'] as const,
  detail:     (id: string) => [...leadKeys.all, 'detail', id] as const,
}

// ── API ──────────────────────────────────────────────────────────────────────

export const leadsApi = {
  list: async (params: LeadListParams = {}): Promise<Lead[]> => {
    // Normalize ergonomic aliases the frontend uses (search/page/page_size)
    // into the backend's actual query params (q/limit/offset).
    const limit  = params.limit     ?? params.page_size ?? 50
    const offset = params.offset
                ?? (params.page ? (params.page - 1) * limit : undefined)
    const q      = params.q ?? params.search
    const out: Record<string, string | number> = { limit }
    if (offset != null)       out.offset    = offset
    if (q && q.trim())        out.q         = q.trim()
    if (params.branch_id)     out.branch_id = params.branch_id
    if (params.stage)         out.stage     = params.stage
    if (params.owner_id)      out.owner_id  = params.owner_id
    if (params.source)        out.source    = params.source
    if (params.sort_by)       out.sort_by   = params.sort_by   // S12
    const { data } = await apiClient.get('/leads', { params: out })
    return data
  },
  pipeline: async (branch_id?: string): Promise<PipelineSummary> => {
    const { data } = await apiClient.get('/leads/pipeline', {
      params: branch_id ? { branch_id } : undefined,
    })
    return data
  },
  getById: async (id: string): Promise<LeadDetail> => {
    const { data } = await apiClient.get(`/leads/${id}`)
    return data
  },
  create: async (payload: LeadCreatePayload): Promise<Lead> => {
    const { data } = await apiClient.post('/leads', payload)
    return data
  },
  update: async (id: string, payload: LeadUpdatePayload): Promise<Lead> => {
    const { data } = await apiClient.patch(`/leads/${id}`, payload)
    return data
  },
  transition: async (id: string, new_stage: LeadStage, summary?: string): Promise<Lead> => {
    const { data } = await apiClient.post(`/leads/${id}/transition`, { new_stage, summary })
    return data
  },
  markLost: async (id: string, reason: LeadLostReason, notes?: string): Promise<Lead> => {
    const { data } = await apiClient.post(`/leads/${id}/lost`, { reason, notes })
    return data
  },
  convert: async (id: string, payload: LeadConvertPayload): Promise<LeadDetail> => {
    const { data } = await apiClient.post(`/leads/${id}/convert`, payload)
    return data
  },
  addActivity: async (
    id: string,
    payload: { activity_type: LeadActivityType; channel?: string; summary?: string },
  ): Promise<LeadActivity> => {
    const { data } = await apiClient.post(`/leads/${id}/activities`, payload)
    return data
  },
}

// ── Hooks ────────────────────────────────────────────────────────────────────

export function useLeads(params: LeadListParams = {}) {
  return useQuery({
    queryKey: leadKeys.list(params),
    queryFn: () => leadsApi.list(params),
    placeholderData: prev => prev,
  })
}

export function useLeadPipeline(branch_id?: string) {
  return useQuery({
    queryKey: leadKeys.pipeline(branch_id),
    queryFn: () => leadsApi.pipeline(branch_id),
    refetchInterval: 60 * 1000,   // 1 min — pipeline view should feel live
  })
}

export function useLead(id: string, options?: Partial<UseQueryOptions<LeadDetail>>) {
  return useQuery({
    queryKey: leadKeys.detail(id),
    queryFn: () => leadsApi.getById(id),
    enabled: !!id,
    ...options,
  })
}

export function useCreateLead() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: leadsApi.create,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: leadKeys.lists() })
      qc.invalidateQueries({ queryKey: [...leadKeys.all, 'pipeline'] })
    },
  })
}

export function useUpdateLead(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (payload: LeadUpdatePayload) => leadsApi.update(id, payload),
    onSuccess: data => {
      qc.setQueryData(leadKeys.detail(id), data)
      qc.invalidateQueries({ queryKey: leadKeys.lists() })
    },
  })
}

export function useTransitionLead(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ new_stage, summary }: { new_stage: LeadStage; summary?: string }) =>
      leadsApi.transition(id, new_stage, summary),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: leadKeys.detail(id) })
      qc.invalidateQueries({ queryKey: leadKeys.lists() })
      qc.invalidateQueries({ queryKey: [...leadKeys.all, 'pipeline'] })
    },
  })
}

export function useMarkLostLead(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ reason, notes }: { reason: LeadLostReason; notes?: string }) =>
      leadsApi.markLost(id, reason, notes),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: leadKeys.detail(id) })
      qc.invalidateQueries({ queryKey: leadKeys.lists() })
      qc.invalidateQueries({ queryKey: [...leadKeys.all, 'pipeline'] })
    },
  })
}

export function useConvertLead(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (payload: LeadConvertPayload) => leadsApi.convert(id, payload),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: leadKeys.detail(id) })
      qc.invalidateQueries({ queryKey: leadKeys.lists() })
      qc.invalidateQueries({ queryKey: [...leadKeys.all, 'pipeline'] })
      qc.invalidateQueries({ queryKey: ['patients'] })
    },
  })
}

export function useAddLeadActivity(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (payload: { activity_type: LeadActivityType; channel?: string; summary?: string }) =>
      leadsApi.addActivity(id, payload),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: leadKeys.detail(id) })
      qc.invalidateQueries({ queryKey: leadKeys.lists() })
      qc.invalidateQueries({ queryKey: [...leadKeys.all, 'pipeline'] })
    },
  })
}

// ── Helpers ──────────────────────────────────────────────────────────────────

/**
 * "stale" heuristic for the pipeline UI — mirrors the SLA logic in
 * app/tasks/lead_sla_tasks.py so we can show a red dot before the
 * backend gets around to actually alerting.
 */
export function isStale(lead: Lead): boolean {
  const now = Date.now()
  const hoursSince = (iso: string) => (now - new Date(iso).getTime()) / 36e5
  if (lead.stage === 'NEW' && hoursSince(lead.created_at) > 24) return true
  if (lead.stage === 'CONTACTED' && lead.last_contacted_at && hoursSince(lead.last_contacted_at) > 72) return true
  if (lead.stage === 'CONTACTED' && !lead.last_contacted_at && hoursSince(lead.created_at) > 72) return true
  return false
}
