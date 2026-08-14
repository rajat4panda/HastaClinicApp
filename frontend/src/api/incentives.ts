/**
 * api/incentives.ts — staff incentive engine client (S14 backend).
 *
 * Backend endpoints (mounted on /api/v1):
 *   GET   /me/incentives/live                                       therapist self
 *   GET   /staff/{sid}/incentives/live                              manager view
 *   GET   /branches/{bid}/incentives/summary                        leaderboard
 *   GET   /branches/{bid}/incentives/periods                        list periods
 *   POST  /branches/{bid}/incentives/periods                        open period
 *   POST  /branches/{bid}/incentives/periods/{pid}/finalize         close period
 *   GET   /branches/{bid}/incentives/periods/{pid}/statements       statements
 *   GET   /branches/{bid}/incentives/rules                          list rules
 *   POST  /branches/{bid}/incentives/rules                          create rule
 *   POST  /branches/{bid}/incentives/adjustments                    record adjustment
 */
import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseQueryOptions,
} from '@tanstack/react-query'
import apiClient from '@/lib/axios'

// ── Types (mirror app/schemas/incentive.py) ────────────────────────────────

export type CommissionRuleKind =
  | 'FLAT_BY_ROLE'
  | 'SERVICE_CATEGORY_TIERED'

export type CommissionEventType =
  | 'ACCRUAL' | 'REVERSAL' | 'ADJUSTMENT'

export type CommissionEventStatus =
  | 'PENDING' | 'PAID' | 'VOIDED'

export type PayoutPeriodStatus =
  | 'OPEN' | 'FINALIZED'

export interface CommissionRule {
  id:             string
  branch_id:      string
  name:           string
  kind:           CommissionRuleKind
  weights_jsonb:  Record<string, unknown>
  is_active:      boolean
  effective_from: string                 // YYYY-MM-DD
  created_at:     string
}

export interface CommissionEvent {
  id:                 string
  branch_id:          string
  staff_id:           string
  invoice_id:         string | null
  invoice_item_id:    number | null
  rule_id:            string | null
  reverses_event_id:  string | null
  event_type:         CommissionEventType
  status:             CommissionEventStatus
  base_amount:        string              // Decimal serialised as string
  pct:                string
  commission_amount:  string
  service_category:   string | null
  payout_period_id:   string | null
  accrued_at:         string
  note:               string | null
}

export interface PayoutPeriod {
  id:                 string
  branch_id:          string
  start_date:         string              // YYYY-MM-DD
  end_date_exclusive: string
  status:             PayoutPeriodStatus
  finalized_at:       string | null
  finalized_by:       string | null
  total_accrued:      string
  total_reversals:    string
  total_payable:      string
  staff_count:        number
  note:               string | null
  created_at:         string
}

export interface StaffPayoutStatement {
  id:                 string
  payout_period_id:   string
  branch_id:          string
  staff_id:           string
  staff_role:         string
  staff_full_name:    string
  accrual_count:      number
  reversal_count:     number
  adjustment_count:   number
  total_accrued:      string
  total_reversals:    string
  total_adjustments:  string
  total_payable:      string
  note:               string | null
  created_at:         string
}

export interface StaffLiveEarnings {
  staff_id:           string
  period_id:          string | null
  period_start:       string | null
  period_end:         string | null
  accrual_count:      number
  reversal_count:     number
  total_accrued:      string
  total_reversals:    string
  total_payable:      string
  recent_events:      CommissionEvent[]
}

export interface LeaderboardRow {
  staff_id:      string
  full_name:     string
  role:          string
  total_payable: string
  event_count:   number
}

export interface BranchIncentiveSummary {
  branch_id:           string
  period_id:           string | null
  period_start:        string | null
  period_end:          string | null
  total_accrued:       string
  total_reversals:     string
  total_payable:       string
  staff_with_earnings: number
  unattributed_revenue: string
  leaderboard:         LeaderboardRow[]
}

// ── Query keys ─────────────────────────────────────────────────────────────

export const incentiveKeys = {
  all:           ['incentives'] as const,
  myLive:        () => [...incentiveKeys.all, 'me', 'live'] as const,
  staffLive:     (sid: string) => [...incentiveKeys.all, 'staff', sid, 'live'] as const,
  branchSummary: (bid: string) => [...incentiveKeys.all, 'branch', bid, 'summary'] as const,
  periods:       (bid: string) => [...incentiveKeys.all, 'branch', bid, 'periods'] as const,
  statements:    (bid: string, pid: string) =>
                   [...incentiveKeys.all, 'branch', bid, 'periods', pid, 'statements'] as const,
  rules:         (bid: string) => [...incentiveKeys.all, 'branch', bid, 'rules'] as const,
  categoryBreakdown: (bid: string, pid?: string) =>
                   [...incentiveKeys.all, 'branch', bid, 'category-breakdown', pid ?? 'open'] as const,  // S15.8
}

// ── API ────────────────────────────────────────────────────────────────────

export const incentivesApi = {
  myLive: async (): Promise<StaffLiveEarnings> => {
    const { data } = await apiClient.get('/me/incentives/live')
    return data
  },
  staffLive: async (sid: string): Promise<StaffLiveEarnings> => {
    const { data } = await apiClient.get(`/staff/${sid}/incentives/live`)
    return data
  },
  branchSummary: async (bid: string): Promise<BranchIncentiveSummary> => {
    const { data } = await apiClient.get(`/branches/${bid}/incentives/summary`)
    return data
  },
  listPeriods: async (bid: string, limit = 24): Promise<PayoutPeriod[]> => {
    const { data } = await apiClient.get(`/branches/${bid}/incentives/periods`,
                                          { params: { limit } })
    return data
  },
  openPeriod: async (bid: string): Promise<PayoutPeriod> => {
    const { data } = await apiClient.post(`/branches/${bid}/incentives/periods`)
    return data
  },
  finalizePeriod: async (
    bid: string,
    pid: string,
    note?: string,
  ): Promise<PayoutPeriod> => {
    const { data } = await apiClient.post(
      `/branches/${bid}/incentives/periods/${pid}/finalize`,
      { note },
    )
    return data
  },
  listStatements: async (bid: string, pid: string): Promise<StaffPayoutStatement[]> => {
    const { data } = await apiClient.get(
      `/branches/${bid}/incentives/periods/${pid}/statements`,
    )
    return data
  },
  listRules: async (bid: string): Promise<CommissionRule[]> => {
    const { data } = await apiClient.get(`/branches/${bid}/incentives/rules`)
    return data
  },
  createRule: async (
    bid: string,
    payload: {
      name:           string
      kind:           CommissionRuleKind
      weights_jsonb:  Record<string, unknown>
      effective_from?: string
    },
  ): Promise<CommissionRule> => {
    const { data } = await apiClient.post(`/branches/${bid}/incentives/rules`, payload)
    return data
  },
  recordAdjustment: async (
    bid: string,
    payload: {
      staff_id: string
      amount:   number | string
      reason:   string
      period_id?: string
    },
  ): Promise<CommissionEvent> => {
    const { data } = await apiClient.post(
      `/branches/${bid}/incentives/adjustments`,
      payload,
    )
    return data
  },
  // S15.8 — Commission breakdown by service category for a period.
  categoryBreakdown: async (
    bid: string,
    periodId?: string,
  ): Promise<CategoryBreakdown> => {
    const { data } = await apiClient.get(
      `/branches/${bid}/incentives/category-breakdown`,
      { params: periodId ? { period_id: periodId } : {} },
    )
    return data
  },
}

// ── Hooks ──────────────────────────────────────────────────────────────────

export function useMyLiveEarnings(options?: Partial<UseQueryOptions<StaffLiveEarnings>>) {
  return useQuery({
    queryKey: incentiveKeys.myLive(),
    queryFn:  incentivesApi.myLive,
    refetchInterval: 60 * 1000,   // live dashboard updates each minute
    ...options,
  })
}

export function useStaffLiveEarnings(
  sid: string,
  options?: Partial<UseQueryOptions<StaffLiveEarnings>>,
) {
  return useQuery({
    queryKey: incentiveKeys.staffLive(sid),
    queryFn:  () => incentivesApi.staffLive(sid),
    enabled:  !!sid,
    ...options,
  })
}

export function useBranchIncentiveSummary(
  bid: string,
  options?: Partial<UseQueryOptions<BranchIncentiveSummary>>,
) {
  return useQuery({
    queryKey: incentiveKeys.branchSummary(bid),
    queryFn:  () => incentivesApi.branchSummary(bid),
    enabled:  !!bid,
    refetchInterval: 60 * 1000,
    ...options,
  })
}

export function usePayoutPeriods(
  bid: string,
  options?: Partial<UseQueryOptions<PayoutPeriod[]>>,
) {
  return useQuery({
    queryKey: incentiveKeys.periods(bid),
    queryFn:  () => incentivesApi.listPeriods(bid),
    enabled:  !!bid,
    ...options,
  })
}

export function usePayoutStatements(
  bid: string,
  pid: string,
  options?: Partial<UseQueryOptions<StaffPayoutStatement[]>>,
) {
  return useQuery({
    queryKey: incentiveKeys.statements(bid, pid),
    queryFn:  () => incentivesApi.listStatements(bid, pid),
    enabled:  !!bid && !!pid,
    ...options,
  })
}

export function useCommissionRules(
  bid: string,
  options?: Partial<UseQueryOptions<CommissionRule[]>>,
) {
  return useQuery({
    queryKey: incentiveKeys.rules(bid),
    queryFn:  () => incentivesApi.listRules(bid),
    enabled:  !!bid,
    ...options,
  })
}

export function useOpenPeriod(bid: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => incentivesApi.openPeriod(bid),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: incentiveKeys.periods(bid) })
      qc.invalidateQueries({ queryKey: incentiveKeys.branchSummary(bid) })
    },
  })
}

export function useFinalizePeriod(bid: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ pid, note }: { pid: string; note?: string }) =>
      incentivesApi.finalizePeriod(bid, pid, note),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: incentiveKeys.periods(bid) })
      qc.invalidateQueries({ queryKey: incentiveKeys.branchSummary(bid) })
      // statements appear after close
      qc.invalidateQueries({ queryKey: [...incentiveKeys.all, 'branch', bid] })
    },
  })
}

export function useCreateRule(bid: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: incentivesApi.createRule.bind(null, bid),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: incentiveKeys.rules(bid) })
      // New rule changes future accruals — refresh summary as a courtesy
      qc.invalidateQueries({ queryKey: incentiveKeys.branchSummary(bid) })
    },
  })
}

export function useRecordAdjustment(bid: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: incentivesApi.recordAdjustment.bind(null, bid),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: incentiveKeys.branchSummary(bid) })
      qc.invalidateQueries({ queryKey: incentiveKeys.staffLive('') })  // any
    },
  })
}

// ── Helpers ────────────────────────────────────────────────────────────────

/**
 * Format an INR money string ("1234.50") as "₹1,234.50". Backend
 * serialises Decimal as a string so we don't lose precision; we
 * format for display only.
 */
export function formatINR(s: string | number | null | undefined): string {
  if (s == null) return '—'
  const n = typeof s === 'number' ? s : Number(s)
  if (Number.isNaN(n)) return '—'
  return `₹${n.toLocaleString('en-IN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`
}

// ── Category breakdown (S15.8) ─────────────────────────────────────────────

export interface CategoryBreakdownRow {
  category:    string
  accrued:     string
  reversals:   string
  payable:     string
  event_count: number
}

export interface CategoryBreakdown {
  branch_id:     string
  period_id:     string | null
  period_label:  string | null
  total_payable: string
  rows:          CategoryBreakdownRow[]
}

export function useCategoryBreakdown(
  bid: string,
  periodId?: string,
  options?: Partial<UseQueryOptions<CategoryBreakdown>>,
) {
  return useQuery({
    queryKey: incentiveKeys.categoryBreakdown(bid, periodId),
    queryFn:  () => incentivesApi.categoryBreakdown(bid, periodId),
    enabled:  !!bid,
    ...options,
  })
}
