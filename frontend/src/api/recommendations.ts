/**
 * api/recommendations.ts — TanStack Query client + hooks for the
 * Recommendation Engine (S15 backend).
 *
 * Backend endpoints (mounted on /api/v1):
 *   GET   /patients/{pid}/recommendations              list open + snoozed
 *   GET   /patients/{pid}/recommendations/history      includes terminal states
 *   POST  /recommendations/{rid}/snooze                snooze with days + note
 *   POST  /recommendations/{rid}/dismiss               dismiss with reason
 *   POST  /recommendations/{rid}/mark_shown            UI calls on first view
 *   POST  /patients/{pid}/recommendations/recompute    force per-patient recompute
 *   GET   /branches/{bid}/recommendations/summary      dashboard widget payload
 *   GET   /branches/{bid}/recommendations/conversion   per-type conversion report
 *   GET   /branches/{bid}/recommendations/settings     current eligibility config
 *   PATCH /branches/{bid}/recommendations/settings     tune eligibility
 *   GET   /recommendations/{rid}/interactions          audit log for one rec
 */
import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseQueryOptions,
} from '@tanstack/react-query'
import apiClient from '@/lib/axios'

// ── Types (mirror app/schemas/recommendation.py) ───────────────────────────

export type RecommendationType =
  | 'NEXT_PACKAGE'
  | 'COMPLEMENTARY_SERVICE'
  | 'REENGAGEMENT'
  | 'POST_TREATMENT_FOLLOWUP'
  | 'PLATEAU_RESPONSE'
  | 'GOAL_REACHED_UPSELL'
  | 'BIRTHDAY_OFFER'

export type RecommendationStatus =
  | 'OPEN' | 'SNOOZED' | 'DISMISSED' | 'CONVERTED' | 'EXPIRED'

export type RecommendationConfidence = 'LOW' | 'MEDIUM' | 'HIGH'

export type RecommendationSource = 'RULE' | 'CF' | 'HYBRID'

export type RecInteractionKind =
  | 'GENERATED' | 'SHOWN' | 'SNOOZED' | 'DISMISSED' | 'RESURFACED' | 'CONVERTED'

export interface Recommendation {
  id:                         string
  patient_id:                 string
  branch_id:                  string
  recommendation_type:        RecommendationType
  status:                     RecommendationStatus
  source:                     RecommendationSource
  confidence:                 RecommendationConfidence
  item_id:                    string | null
  item_kind:                  'service' | 'package' | null
  score:                      string    // Decimal serialised
  reason:                     string
  factors_jsonb:              Record<string, unknown>
  generated_at:               string
  shown_at:                   string | null
  snoozed_until:              string | null
  dismissed_at:               string | null
  converted_at:               string | null
  converted_invoice_id:       string | null
  converted_invoice_item_id:  number | null
  expires_at:                 string | null
  created_at:                 string
}

export interface RecommendationInteraction {
  id:                string
  recommendation_id: string
  kind:              RecInteractionKind
  actor_user_id:     string | null
  note:              string | null
  detail_jsonb:      Record<string, unknown>
  occurred_at:       string
}

export interface BranchRecSettings {
  min_completed_appointments:   number
  require_progress_measurement: boolean
}

export interface BranchRecommendationSummary {
  branch_id:           string
  open_count:          number
  high_conf_count:     number
  converted_30d:       number
  conversion_rate_30d: string | null
  top_recs:            Recommendation[]
}

export interface ConversionByTypeRow {
  recommendation_type: RecommendationType
  generated_count:     number
  converted_count:     number
  conversion_rate:     string | null
  avg_days_to_convert: string | null
}

export interface ConversionReport {
  branch_id:   string
  period_days: number
  rows:        ConversionByTypeRow[]
}

// ── Query keys ─────────────────────────────────────────────────────────────

export const recKeys = {
  all:            ['recommendations'] as const,
  patient:        (pid: string) => [...recKeys.all, 'patient', pid] as const,
  patientHistory: (pid: string) => [...recKeys.all, 'patient', pid, 'history'] as const,
  interactions:   (rid: string) => [...recKeys.all, 'interactions', rid] as const,
  branchSummary:  (bid: string) => [...recKeys.all, 'branch', bid, 'summary'] as const,
  branchConv:     (bid: string, days: number) =>
                    [...recKeys.all, 'branch', bid, 'conversion', days] as const,
  branchSettings: (bid: string) => [...recKeys.all, 'branch', bid, 'settings'] as const,
}

// ── API ────────────────────────────────────────────────────────────────────

export const recApi = {
  listForPatient: async (pid: string): Promise<Recommendation[]> => {
    const { data } = await apiClient.get(`/patients/${pid}/recommendations`)
    return data
  },
  patientHistory: async (pid: string): Promise<Recommendation[]> => {
    const { data } = await apiClient.get(`/patients/${pid}/recommendations/history`)
    return data
  },
  snooze: async (rid: string, body: { days: number; note?: string }): Promise<Recommendation> => {
    const { data } = await apiClient.post(`/recommendations/${rid}/snooze`, body)
    return data
  },
  dismiss: async (rid: string, body: { reason: string }): Promise<Recommendation> => {
    const { data } = await apiClient.post(`/recommendations/${rid}/dismiss`, body)
    return data
  },
  markShown: async (rid: string): Promise<void> => {
    await apiClient.post(`/recommendations/${rid}/mark_shown`)
  },
  recompute: async (pid: string, force = false): Promise<Recommendation[]> => {
    const { data } = await apiClient.post(
      `/patients/${pid}/recommendations/recompute`,
      null,
      { params: { force } },
    )
    return data
  },
  branchSummary: async (bid: string): Promise<BranchRecommendationSummary> => {
    const { data } = await apiClient.get(`/branches/${bid}/recommendations/summary`)
    return data
  },
  branchConversion: async (bid: string, days = 90): Promise<ConversionReport> => {
    const { data } = await apiClient.get(
      `/branches/${bid}/recommendations/conversion`,
      { params: { days } },
    )
    return data
  },
  getSettings: async (bid: string): Promise<BranchRecSettings> => {
    const { data } = await apiClient.get(`/branches/${bid}/recommendations/settings`)
    return data
  },
  updateSettings: async (
    bid: string,
    body: Partial<BranchRecSettings>,
  ): Promise<BranchRecSettings> => {
    const { data } = await apiClient.patch(`/branches/${bid}/recommendations/settings`, body)
    return data
  },
  listInteractions: async (rid: string): Promise<RecommendationInteraction[]> => {
    const { data } = await apiClient.get(`/recommendations/${rid}/interactions`)
    return data
  },
}

// ── Hooks ──────────────────────────────────────────────────────────────────

export function usePatientRecommendations(
  pid: string,
  options?: Partial<UseQueryOptions<Recommendation[]>>,
) {
  return useQuery({
    queryKey: recKeys.patient(pid),
    queryFn:  () => recApi.listForPatient(pid),
    enabled:  !!pid,
    ...options,
  })
}

export function usePatientRecHistory(
  pid: string,
  enabled = false,
  options?: Partial<UseQueryOptions<Recommendation[]>>,
) {
  return useQuery({
    queryKey: recKeys.patientHistory(pid),
    queryFn:  () => recApi.patientHistory(pid),
    enabled:  !!pid && enabled,
    ...options,
  })
}

export function useBranchRecSummary(
  bid: string,
  options?: Partial<UseQueryOptions<BranchRecommendationSummary>>,
) {
  return useQuery({
    queryKey:        recKeys.branchSummary(bid),
    queryFn:         () => recApi.branchSummary(bid),
    enabled:         !!bid,
    refetchInterval: 5 * 60 * 1000,  // 5 min — the daily sweep is the real refresh
    ...options,
  })
}

export function useConversionReport(
  bid: string,
  days = 90,
  options?: Partial<UseQueryOptions<ConversionReport>>,
) {
  return useQuery({
    queryKey: recKeys.branchConv(bid, days),
    queryFn:  () => recApi.branchConversion(bid, days),
    enabled:  !!bid,
    ...options,
  })
}

export function useBranchRecSettings(
  bid: string,
  options?: Partial<UseQueryOptions<BranchRecSettings>>,
) {
  return useQuery({
    queryKey: recKeys.branchSettings(bid),
    queryFn:  () => recApi.getSettings(bid),
    enabled:  !!bid,
    ...options,
  })
}

export function useSnoozeRec(pid: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ rid, days, note }: { rid: string; days: number; note?: string }) =>
      recApi.snooze(rid, { days, note }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: recKeys.patient(pid) })
      qc.invalidateQueries({ queryKey: [...recKeys.all, 'branch'] })
    },
  })
}

export function useDismissRec(pid: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ rid, reason }: { rid: string; reason: string }) =>
      recApi.dismiss(rid, { reason }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: recKeys.patient(pid) })
      qc.invalidateQueries({ queryKey: recKeys.patientHistory(pid) })
      qc.invalidateQueries({ queryKey: [...recKeys.all, 'branch'] })
    },
  })
}

export function useMarkShown() {
  // No invalidation — first view stamps shown_at on the server; the UI
  // doesn't need to react to the change.
  return useMutation({
    mutationFn: (rid: string) => recApi.markShown(rid),
  })
}

export function useRecomputeRecs(pid: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (force?: boolean) => recApi.recompute(pid, force ?? false),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: recKeys.patient(pid) })
    },
  })
}

export function useUpdateSettings(bid: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Partial<BranchRecSettings>) => recApi.updateSettings(bid, body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: recKeys.branchSettings(bid) })
    },
  })
}

// ── Display helpers ────────────────────────────────────────────────────────

export const REC_TYPE_LABEL: Record<RecommendationType, string> = {
  NEXT_PACKAGE:            'Next package',
  COMPLEMENTARY_SERVICE:   'Complementary service',
  REENGAGEMENT:            'Re-engagement',
  POST_TREATMENT_FOLLOWUP: 'Post-treatment follow-up',
  PLATEAU_RESPONSE:        'Plateau response',
  GOAL_REACHED_UPSELL:     'Goal-reached upsell',
  BIRTHDAY_OFFER:          'Birthday offer',
}

export const CONFIDENCE_TONE: Record<RecommendationConfidence, string> = {
  LOW:    'bg-stone-50           border-stone-300           text-stone-600',
  MEDIUM: 'bg-[var(--gold-50)]   border-[var(--gold-300)]   text-[var(--gold-800)]',
  HIGH:   'bg-emerald-50         border-emerald-300         text-emerald-700',
}

export const STATUS_TONE: Record<RecommendationStatus, string> = {
  OPEN:      'bg-emerald-50    border-emerald-300    text-emerald-700',
  SNOOZED:   'bg-[var(--gold-50)] border-[var(--gold-300)] text-[var(--gold-700)]',
  DISMISSED: 'bg-stone-100     border-stone-300      text-stone-600',
  CONVERTED: 'bg-emerald-100   border-emerald-400    text-emerald-800',
  EXPIRED:   'bg-stone-50      border-stone-200      text-stone-500',
}

/** Format a Decimal-as-string score "0.823" as "82%". */
export function formatScore(s: string | number | null | undefined): string {
  if (s == null) return '—'
  const n = typeof s === 'number' ? s : Number(s)
  if (Number.isNaN(n)) return '—'
  return `${Math.round(n * 100)}%`
}

/** Convert Decimal-as-string percentage "23.45" to "23%". */
export function formatPct(s: string | number | null | undefined): string {
  if (s == null) return '—'
  const n = typeof s === 'number' ? s : Number(s)
  if (Number.isNaN(n)) return '—'
  return `${n.toFixed(1)}%`
}
