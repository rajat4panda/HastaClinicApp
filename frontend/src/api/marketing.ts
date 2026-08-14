/**
 * api/marketing.ts — TanStack Query client for the marketing automation
 * engine (S16 backend + S16.5-lite audit endpoints).
 *
 * Backend endpoints (mounted on /api/v1):
 *   GET    /branches/{bid}/marketing/segments
 *   POST   /branches/{bid}/marketing/segments
 *   GET    /marketing/segments/{sid}
 *   PATCH  /marketing/segments/{sid}
 *   GET    /marketing/segments/{sid}/preview
 *
 *   GET    /branches/{bid}/marketing/lists
 *   POST   /branches/{bid}/marketing/lists
 *   GET    /marketing/lists/{lid}/members
 *   POST   /marketing/lists/{lid}/members
 *
 *   GET    /branches/{bid}/marketing/campaigns
 *   POST   /branches/{bid}/marketing/campaigns
 *   GET    /marketing/campaigns/{cid}
 *   PATCH  /marketing/campaigns/{cid}
 *   POST   /marketing/campaigns/{cid}/activate
 *   POST   /marketing/campaigns/{cid}/pause
 *   POST   /marketing/campaigns/{cid}/archive
 *   GET    /marketing/campaigns/{cid}/performance
 *
 *   GET    /marketing/templates
 */
import {
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query'
import apiClient from '@/lib/axios'

// ─── Types ─────────────────────────────────────────────────────────────────

export type SegmentField =
  | 'lead_score'
  | 'last_appointment_days_ago'
  | 'lifetime_spend'
  | 'active_packages_count'
  | 'sessions_remaining'
  | 'birthday_window_days'
  | 'patient_age'
  | 'patient_gender'
  | 'service_category_history'
  | 'is_active'
  | 'marketing_whatsapp_opted_out'
  | 'marketing_email_opted_out'
  | 'marketing_sms_opted_out'

export type SegmentOp =
  | 'eq' | 'neq' | 'gt' | 'lt' | 'gte' | 'lte'
  | 'in' | 'contains' | 'between'

export interface SegmentRule {
  field: SegmentField
  op:    SegmentOp
  value: unknown
}

export interface SegmentResponse {
  id:          string
  branch_id:   string
  name:        string
  description: string | null
  rules:       SegmentRule[]
  is_archived: boolean
  created_at:  string
  updated_at:  string
}

export interface SegmentPreview {
  segment_id:   string
  member_count: number
  sample: Array<{ id: string; hac_code: string; full_name: string }>
}

export interface StaticListResponse {
  id:           string
  branch_id:    string
  name:         string
  description:  string | null
  member_count: number
  created_at:   string
  updated_at:   string
}

export type CampaignChannel = 'whatsapp' | 'email' | 'sms'

export interface CampaignStepVariant {
  variant_id:   string   // "A" | "B" | "_" for single-variant
  template_key: string
  weight?:      number   // 1..100, default 1
}

export interface CampaignStep {
  step_index:       number
  delay_hours:      number     // 0 for step 0
  channel:          CampaignChannel
  variants:         CampaignStepVariant[]
  skip_if_engaged?: boolean
  sms_fallback?:    boolean
}

export interface CampaignResponse {
  id:                  string
  branch_id:           string
  name:                string
  description:         string | null
  status:              'DRAFT' | 'ACTIVE' | 'PAUSED' | 'ARCHIVED'
  audience_kind:       'SEGMENT' | 'STATIC_LIST' | 'TRIGGER_ONLY'
  audience_ref_id:     string | null
  trigger_kind:        'EVENT' | 'CRON' | 'MANUAL'
  trigger_config:      Record<string, unknown>
  steps:               CampaignStep[]
  max_per_day:         number
  quiet_hours_start:   number
  quiet_hours_end:     number
  throttle_days:       number
  start_at:            string | null
  end_at:              string | null
  created_at:          string
  updated_at:          string
}

export interface CampaignPerformance {
  campaign_id:        string
  enrolled_count:     number
  sends_total:        number
  sends_by_status:    Record<string, number>
  sends_by_channel:   Record<string, number>
  skip_reasons:       Record<string, number>
  engagement:         Record<string, number>
  conversions:        number
  attributed_revenue: number
  variant_breakdown:  Record<string, { sends: number }>
  fallback_attempts:  number
  fallback_succeeded: number
}

export interface MarketingTemplate {
  key:                 string
  name:                string
  channels:            CampaignChannel[]
  required_ctx:        string[]
  waba_template_name:  string | null
}

// ─── Segments ──────────────────────────────────────────────────────────────

const segmentsKey = (branchId: string) => ['marketing', 'segments', branchId]

export function useSegments(branchId: string) {
  return useQuery<SegmentResponse[]>({
    queryKey: segmentsKey(branchId),
    queryFn:  async () =>
      (await apiClient.get(`/branches/${branchId}/marketing/segments`)).data,
    enabled: !!branchId,
  })
}

export function useCreateSegment(branchId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (payload: { name: string; description?: string; rules: SegmentRule[] }) =>
      (await apiClient.post<SegmentResponse>(
        `/branches/${branchId}/marketing/segments`, payload,
      )).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: segmentsKey(branchId) }),
  })
}

export function useSegmentPreview(segmentId: string | null) {
  return useQuery<SegmentPreview>({
    queryKey: ['marketing', 'segment-preview', segmentId],
    queryFn:  async () =>
      (await apiClient.get(`/marketing/segments/${segmentId}/preview`)).data,
    enabled: !!segmentId,
  })
}

// ─── Static lists ──────────────────────────────────────────────────────────

const listsKey = (branchId: string) => ['marketing', 'lists', branchId]

export function useStaticLists(branchId: string) {
  return useQuery<StaticListResponse[]>({
    queryKey: listsKey(branchId),
    queryFn:  async () =>
      (await apiClient.get(`/branches/${branchId}/marketing/lists`)).data,
    enabled: !!branchId,
  })
}

export function useCreateStaticList(branchId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (payload: { name: string; description?: string }) =>
      (await apiClient.post<StaticListResponse>(
        `/branches/${branchId}/marketing/lists`, payload,
      )).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: listsKey(branchId) }),
  })
}

export function useAddListMembers() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async ({
      listId, patientIds,
    }: { listId: string; patientIds: string[] }) =>
      (await apiClient.post<StaticListResponse>(
        `/marketing/lists/${listId}/members`,
        { patient_ids: patientIds },
      )).data,
    onSuccess: (_data) => {
      // Could invalidate list-members keys here; on the create flow we
      // navigate away so a generic invalidation is enough.
      qc.invalidateQueries({ queryKey: ['marketing', 'lists'] })
    },
  })
}

// ─── Campaigns ─────────────────────────────────────────────────────────────

const campaignsKey = (branchId: string) => ['marketing', 'campaigns', branchId]
const campaignKey  = (cid: string)       => ['marketing', 'campaign', cid]

export function useCampaigns(branchId: string) {
  return useQuery<CampaignResponse[]>({
    queryKey: campaignsKey(branchId),
    queryFn:  async () =>
      (await apiClient.get(`/branches/${branchId}/marketing/campaigns`)).data,
    enabled: !!branchId,
  })
}

export function useCampaign(campaignId: string) {
  return useQuery<CampaignResponse>({
    queryKey: campaignKey(campaignId),
    queryFn:  async () =>
      (await apiClient.get(`/marketing/campaigns/${campaignId}`)).data,
    enabled: !!campaignId,
  })
}

export function useCreateCampaign(branchId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (payload: Partial<CampaignResponse>) =>
      (await apiClient.post<CampaignResponse>(
        `/branches/${branchId}/marketing/campaigns`, payload,
      )).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: campaignsKey(branchId) }),
  })
}

export function useUpdateCampaign() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async ({
      campaignId, payload,
    }: { campaignId: string; payload: Partial<CampaignResponse> }) =>
      (await apiClient.patch<CampaignResponse>(
        `/marketing/campaigns/${campaignId}`, payload,
      )).data,
    onSuccess: (data) => {
      qc.invalidateQueries({ queryKey: campaignKey(data.id) })
      qc.invalidateQueries({ queryKey: ['marketing', 'campaigns'] })
    },
  })
}

/** Lifecycle transition — activate/pause/archive map to one of three endpoints. */
export function useCampaignLifecycle() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async ({
      campaignId, action,
    }: { campaignId: string; action: 'activate' | 'pause' | 'archive' }) =>
      (await apiClient.post<CampaignResponse>(
        `/marketing/campaigns/${campaignId}/${action}`,
      )).data,
    onSuccess: (data) => {
      qc.invalidateQueries({ queryKey: campaignKey(data.id) })
      qc.invalidateQueries({ queryKey: ['marketing', 'campaigns'] })
    },
  })
}

export function useCampaignPerformance(campaignId: string) {
  return useQuery<CampaignPerformance>({
    queryKey: ['marketing', 'campaign-perf', campaignId],
    queryFn:  async () =>
      (await apiClient.get(`/marketing/campaigns/${campaignId}/performance`)).data,
    enabled: !!campaignId,
    // Performance numbers refresh as sends happen — 30s stale is the
    // right cadence for the dashboard without hammering the API.
    refetchInterval: 30_000,
    staleTime:       30_000,
  })
}

// ─── Templates ─────────────────────────────────────────────────────────────

export function useMarketingTemplates() {
  return useQuery<MarketingTemplate[]>({
    queryKey: ['marketing', 'templates'],
    queryFn:  async () => (await apiClient.get('/marketing/templates')).data,
    // Templates are pure-Python registry, never change at runtime in v1.
    staleTime: Infinity,
  })
}

// ─── S16.6 — Ad-hoc segment preview ────────────────────────────────────────

export interface SegmentPreviewResult {
  segment_id:   string | null
  member_count: number
  sample: Array<{ id: string; hac_code: string; full_name: string }>
}

/**
 * Live "X patients match" preview for the segment editor. Sends the
 * raw rules array to the backend; no persistence. Safe to call on
 * every edit — invalid rules return 0 without raising.
 */
export function usePreviewAdhocRules(
  branchId: string,
  rules:    SegmentRule[],
  options:  { enabled?: boolean; sampleSize?: number } = {},
) {
  const { enabled = true, sampleSize = 10 } = options
  return useQuery<SegmentPreviewResult>({
    queryKey: ['marketing', 'segment-preview-adhoc', branchId, rules, sampleSize],
    queryFn:  async () =>
      (await apiClient.post(
        `/branches/${branchId}/marketing/segments/preview`,
        { rules, sample_size: sampleSize },
      )).data,
    enabled:    enabled && !!branchId,
    // Live editing — short cache window so each edit re-runs.
    staleTime:  500,
    // Don't refetch on window focus while editing (would feel jittery).
    refetchOnWindowFocus: false,
  })
}

// ─── S16.6 — Campaign clone ────────────────────────────────────────────────

export function useCloneCampaign() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (campaignId: string) =>
      (await apiClient.post<CampaignResponse>(
        `/marketing/campaigns/${campaignId}/clone`,
      )).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['marketing', 'campaigns'] }),
  })
}

// ─── S16.6 — Test send ─────────────────────────────────────────────────────

export interface TestSendRequest {
  step_index:  number
  variant_id?: string
  to_channel?: CampaignChannel
  to_user?:    boolean      // default true — send to the calling user
  to_phone?:   string
  to_email?:   string
}

export interface TestSendResult {
  sent:                  boolean
  channel:               string
  template_key:          string
  variant_id:            string | null
  provider_message_id?:  string | null
  rendered_body:         string
  rendered_subject?:     string | null
  error?:                string | null
}

export function useTestSend(campaignId: string) {
  return useMutation<TestSendResult, Error, TestSendRequest>({
    mutationFn: async (payload) =>
      (await apiClient.post<TestSendResult>(
        `/marketing/campaigns/${campaignId}/test-send`,
        payload,
      )).data,
  })
}

// ─── S16.6 — Add list members (patient search → add) ──────────────────────
//
// The patient search itself reuses the existing /patients endpoint.
// This module only exposes the "add to list" mutation, which already
// existed as useAddListMembers above but is re-exposed here under a
// clearer name for the new patient-picker drawer.

// ─── S16.6 — Consent history ───────────────────────────────────────────────

export interface ConsentHistoryEntry {
  id:               string
  channel:          'whatsapp' | 'email' | 'sms'
  was_opted_out:    boolean
  became_opted_out: boolean
  source:           string
  actor_user_id:    string | null
  customer_id:      string | null
  ip:               string | null
  user_agent:       string | null
  note:             string | null
  changed_at:       string
}

export function useMarketingConsentHistory(patientId: string) {
  return useQuery<ConsentHistoryEntry[]>({
    queryKey: ['patient', patientId, 'marketing-consent-history'],
    queryFn:  async () =>
      (await apiClient.get(`/patients/${patientId}/marketing-consent-history`)).data,
    enabled:  !!patientId,
    // Audit log is append-only; once loaded it doesn't move much.
    staleTime: 60_000,
  })
}
