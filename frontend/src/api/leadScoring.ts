/**
 * api/leadScoring.ts — Axios calls + hooks for the Lead Scoring v1
 * module (S12 backend).
 *
 * Backend endpoints (mounted on /api/v1):
 *   GET   /leads/{lead_id}/score              score + factor breakdown
 *   POST  /leads/{lead_id}/score/recompute    force-recompute a single lead
 *   POST  /leads/score/recompute_batch        sweep a branch (or globally)
 *
 * The existing list endpoint GET /leads also gained a `sort_by` query
 * parameter ("created_at" | "score") — the existing leads.ts client
 * passes through unknown query params, so no change needed there. We
 * extend the LeadListParams type via declaration merging below.
 */
import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseQueryOptions,
} from '@tanstack/react-query'
import apiClient from '@/lib/axios'
import { leadKeys } from '@/api/leads'

// ── Types ───────────────────────────────────────────────────────────────────

export type ScoreBucket = 'COLD' | 'WARM' | 'HOT' | 'VERY_HOT'

export type FactorCategory =
  | 'recency' | 'source' | 'engagement' | 'interest' | 'penalty' | 'override'

export interface ScoreFactor {
  category: FactorCategory
  factor:   string   // machine-readable label, e.g. "source_referral"
  points:   number   // negative for penalties; 0 for override
}

export interface LeadScore {
  lead_id:    string
  score:      number              // 0-100
  bucket:     ScoreBucket
  factors:    ScoreFactor[]
  updated_at: string | null
}

export interface BatchRecomputeResponse {
  scanned:    number
  changed:    number
  promoted:   number
  branch_id:  string | null
}

// ── Query keys ──────────────────────────────────────────────────────────────

export const scoringKeys = {
  all:    ['lead-scoring'] as const,
  score:  (leadId: string) => [...scoringKeys.all, 'score', leadId] as const,
}

// ── API ─────────────────────────────────────────────────────────────────────

export const scoringApi = {
  getScore: async (leadId: string): Promise<LeadScore> => {
    const { data } = await apiClient.get(`/leads/${leadId}/score`)
    return data
  },
  recomputeOne: async (leadId: string): Promise<LeadScore> => {
    const { data } = await apiClient.post(`/leads/${leadId}/score/recompute`)
    return data
  },
  recomputeBatch: async (params: { branch_id?: string; limit?: number } = {}): Promise<BatchRecomputeResponse> => {
    const { data } = await apiClient.post('/leads/score/recompute_batch', null, { params })
    return data
  },
}

// ── Hooks ───────────────────────────────────────────────────────────────────

export function useLeadScore(
  leadId: string,
  options?: Partial<UseQueryOptions<LeadScore>>,
) {
  return useQuery({
    queryKey: scoringKeys.score(leadId),
    queryFn:  () => scoringApi.getScore(leadId),
    enabled:  !!leadId,
    ...options,
  })
}

export function useRecomputeScore(leadId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => scoringApi.recomputeOne(leadId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: scoringKeys.score(leadId) })
      qc.invalidateQueries({ queryKey: leadKeys.detail(leadId) })
      qc.invalidateQueries({ queryKey: leadKeys.lists() })
    },
  })
}

export function useRecomputeBatch() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: scoringApi.recomputeBatch,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: scoringKeys.all })
      qc.invalidateQueries({ queryKey: leadKeys.lists() })
    },
  })
}

// ── Display helpers ─────────────────────────────────────────────────────────

export const BUCKET_LABEL: Record<ScoreBucket, string> = {
  COLD:     'Cold',
  WARM:     'Warm',
  HOT:      'Hot',
  VERY_HOT: 'Very hot',
}

/**
 * Editorial tone classes per bucket. Mirrors the LeadsPage palette so
 * the bucket badge feels native in the leads list. Each bucket maps to
 * a distinct semantic — cold/grey, warm/gold, hot/kumkum, very-hot/red.
 */
export const BUCKET_TONE: Record<ScoreBucket, string> = {
  COLD:     'bg-stone-50           border-stone-300           text-stone-700',
  WARM:     'bg-[var(--gold-50)]   border-[var(--gold-300)]   text-[var(--gold-700)]',
  HOT:      'bg-[var(--kumkum-50)] border-[var(--kumkum-300)] text-[var(--kumkum-700)]',
  VERY_HOT: 'bg-red-50             border-red-300             text-red-700',
}

/** Human-readable category label for the breakdown panel. */
export const CATEGORY_LABEL: Record<FactorCategory, string> = {
  recency:    'Recency',
  source:     'Source',
  engagement: 'Engagement',
  interest:   'Interest',
  penalty:    'Penalty',
  override:   'Override',
}

/**
 * Pretty version of the machine factor name. We mostly leave the raw
 * string in place but strip a few conventions ("source_referral" →
 * "Referral", "created_within_24h" → "Created within 24h").
 */
export function prettyFactor(f: ScoreFactor): string {
  let s = f.factor
  // Strip category prefixes the engine emits for clarity in JSON
  for (const pfx of ['source_', 'created_', 'reached_', 'contacted_']) {
    if (s.startsWith(pfx)) {
      // Keep the rest, but prepend a human prefix
      const rest = s.slice(pfx.length).replaceAll('_', ' ')
      if (pfx === 'source_')    return cap(rest)
      if (pfx === 'created_')   return 'Created ' + rest
      if (pfx === 'reached_')   return 'Reached ' + rest.toUpperCase()
      if (pfx === 'contacted_') return 'Contacted ' + rest
    }
  }
  s = s.replaceAll('_', ' ')
  return cap(s)
}

function cap(s: string): string {
  return s.charAt(0).toUpperCase() + s.slice(1)
}
