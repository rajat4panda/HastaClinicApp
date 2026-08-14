/**
 * api/ads.ts — Axios calls + TanStack Query hooks for the ad-attribution
 * backend (S6).
 *
 * Backend endpoints (mounted on /api/v1):
 *   GET    /analytics/ads/cpl              CPL per campaign
 *   GET    /analytics/ads/funnel           Pipeline funnel by source
 *   GET    /analytics/ads/roi              Top-line ROI summary
 *
 *   GET    /admin/ad-accounts              List
 *   POST   /admin/ad-accounts              Create
 *   PATCH  /admin/ad-accounts/{id}         Update
 *   DELETE /admin/ad-accounts/{id}         Soft-disable
 *   POST   /admin/ad-accounts/{id}/sync    Inline sync (yesterday)
 *   POST   /admin/ad-accounts/{id}/backfill  Inline backfill date range
 *   GET    /admin/ad-accounts/{id}/campaigns
 */
import {
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query'
import apiClient from '@/lib/axios'

// ── Types ───────────────────────────────────────────────────────────────────

export type AdProvider = 'META' | 'GOOGLE'

export type AdAccountStatus = 'ACTIVE' | 'DISABLED' | 'AUTH_FAILED' | 'FIXTURE'

export interface AdAccount {
  id: string
  branch_id: string | null
  provider: AdProvider
  external_account_id: string
  display_name: string
  status: AdAccountStatus
  last_synced_at: string | null
  last_error: string | null
  created_at: string
  updated_at: string
}

export interface AdAccountCreate {
  provider: AdProvider
  external_account_id: string
  display_name: string
  branch_id?: string | null
  status?: AdAccountStatus
  access_token?: string
  refresh_token?: string
  developer_token?: string
  client_id?: string
  client_secret?: string
  login_customer_id?: string
}

export interface AdAccountUpdate {
  display_name?: string
  status?: AdAccountStatus
  access_token?: string
  refresh_token?: string
  developer_token?: string
  client_id?: string
  client_secret?: string
  login_customer_id?: string
}

export interface SyncResult {
  ok: boolean
  campaigns_seen: number
  spend_rows_upserted: number
  error: string | null
}

export interface AdCampaign {
  id: string
  ad_account_id: string
  external_campaign_id: string
  name: string
  provider_status: string | null
  objective: string | null
  last_seen_at: string | null
  created_at: string
}

export interface CplRow {
  campaign_name: string
  external_campaign_id: string | null
  spend: string                // Decimal serialised as string by FastAPI
  impressions: number
  clicks: number
  leads: number
  won: number
  cpl: string | null
  cpw: string | null
  conversion_rate_pct: string | null
}

export interface FunnelRow {
  source: string
  total: number
  new: number
  contacted: number
  qualified: number
  consulted: number
  won: number
  lost: number
}

export interface RoiSummary {
  since: string
  until: string
  spend: string
  impressions: number
  clicks: number
  total_leads: number
  attributed_leads: number
  won: number
  blended_cpl: string | null
  blended_cpw: string | null
  attribution_rate_pct: string | null
}

// ── Query key factory ───────────────────────────────────────────────────────

export interface DateWindow {
  start?: string   // YYYY-MM-DD
  end?:   string
  days?:  number
  branch_id?: string
}

export const adKeys = {
  all:        ['ads'] as const,
  // Analytics
  analytics:  () => [...adKeys.all, 'analytics'] as const,
  cpl:        (w: DateWindow) => [...adKeys.analytics(), 'cpl', w] as const,
  funnel:     (w: DateWindow) => [...adKeys.analytics(), 'funnel', w] as const,
  roi:        (w: DateWindow) => [...adKeys.analytics(), 'roi', w] as const,
  // Admin
  accounts:   () => [...adKeys.all, 'accounts'] as const,
  account:    (id: string) => [...adKeys.accounts(), id] as const,
  campaigns:  (accountId: string) =>
                [...adKeys.account(accountId), 'campaigns'] as const,
}

// ── Raw API ─────────────────────────────────────────────────────────────────

function buildWindowParams(w: DateWindow): Record<string, string | number> {
  const params: Record<string, string | number> = {}
  if (w.start) params.start = w.start
  if (w.end)   params.end   = w.end
  if (w.days != null && !(w.start && w.end)) params.days = w.days
  if (w.branch_id) params.branch_id = w.branch_id
  return params
}

export const adsApi = {
  // Analytics
  cpl(w: DateWindow): Promise<CplRow[]> {
    return apiClient.get('/analytics/ads/cpl', { params: buildWindowParams(w) })
      .then(r => r.data)
  },
  funnel(w: DateWindow): Promise<FunnelRow[]> {
    return apiClient.get('/analytics/ads/funnel', { params: buildWindowParams(w) })
      .then(r => r.data)
  },
  roi(w: DateWindow): Promise<RoiSummary> {
    return apiClient.get('/analytics/ads/roi', { params: buildWindowParams(w) })
      .then(r => r.data)
  },
  // Admin
  listAccounts(): Promise<AdAccount[]> {
    return apiClient.get('/admin/ad-accounts').then(r => r.data)
  },
  createAccount(body: AdAccountCreate): Promise<AdAccount> {
    return apiClient.post('/admin/ad-accounts', body).then(r => r.data)
  },
  updateAccount(id: string, body: AdAccountUpdate): Promise<AdAccount> {
    return apiClient.patch(`/admin/ad-accounts/${id}`, body).then(r => r.data)
  },
  disableAccount(id: string): Promise<AdAccount> {
    return apiClient.delete(`/admin/ad-accounts/${id}`).then(r => r.data)
  },
  triggerSync(id: string): Promise<SyncResult> {
    return apiClient.post(`/admin/ad-accounts/${id}/sync`).then(r => r.data)
  },
  backfill(id: string, since: string, until: string): Promise<SyncResult> {
    return apiClient.post(`/admin/ad-accounts/${id}/backfill`,
                           { since, until }).then(r => r.data)
  },
  campaigns(id: string): Promise<AdCampaign[]> {
    return apiClient.get(`/admin/ad-accounts/${id}/campaigns`).then(r => r.data)
  },
}

// ── Hooks ───────────────────────────────────────────────────────────────────

// Analytics
export function useCpl(w: DateWindow) {
  return useQuery({
    queryKey: adKeys.cpl(w),
    queryFn:  () => adsApi.cpl(w),
    placeholderData: prev => prev,
  })
}
export function useFunnel(w: DateWindow) {
  return useQuery({
    queryKey: adKeys.funnel(w),
    queryFn:  () => adsApi.funnel(w),
    placeholderData: prev => prev,
  })
}
export function useRoi(w: DateWindow) {
  return useQuery({
    queryKey: adKeys.roi(w),
    queryFn:  () => adsApi.roi(w),
    placeholderData: prev => prev,
  })
}

// Admin
export function useAdAccounts() {
  return useQuery({
    queryKey: adKeys.accounts(),
    queryFn:  adsApi.listAccounts,
  })
}

export function useCreateAdAccount() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: adsApi.createAccount,
    onSuccess: () => qc.invalidateQueries({ queryKey: adKeys.accounts() }),
  })
}

export function useUpdateAdAccount(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: AdAccountUpdate) => adsApi.updateAccount(id, body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: adKeys.accounts() })
      qc.invalidateQueries({ queryKey: adKeys.account(id) })
    },
  })
}

export function useDisableAdAccount() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => adsApi.disableAccount(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: adKeys.accounts() }),
  })
}

export function useTriggerSync() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => adsApi.triggerSync(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: adKeys.accounts() })
      qc.invalidateQueries({ queryKey: adKeys.analytics() })
    },
  })
}

export function useBackfill() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, since, until }: { id: string; since: string; until: string }) =>
      adsApi.backfill(id, since, until),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: adKeys.accounts() })
      qc.invalidateQueries({ queryKey: adKeys.analytics() })
    },
  })
}

export function useCampaigns(id: string) {
  return useQuery({
    queryKey: adKeys.campaigns(id),
    queryFn:  () => adsApi.campaigns(id),
    enabled:  !!id,
  })
}
