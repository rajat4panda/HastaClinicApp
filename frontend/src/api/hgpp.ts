/**
 * api/hgpp.ts — HGPP doctor-pay client (S31 backend).
 *
 * Backend endpoints (mounted on /api/v1):
 *   GET  /branches/{bid}/hgpp/rate-card
 *   PUT  /branches/{bid}/hgpp/rate-card
 *   GET  /branches/{bid}/hgpp/participants
 *   GET  /branches/{bid}/hgpp/eligible-staff
 *   PUT  /branches/{bid}/hgpp/participants
 *   GET  /branches/{bid}/hgpp/worksheet?fy_start=
 *   PUT  /branches/{bid}/hgpp/months/{staff}/{month}
 *   POST /branches/{bid}/hgpp/months/{staff}/{month}/lock
 *   POST /branches/{bid}/hgpp/months/{staff}/{month}/unlock
 *   GET  /branches/{bid}/hgpp/statement?month=
 *   GET  /branches/{bid}/hgpp/year-summary?fy_start=
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import apiClient from '@/lib/axios'

// ── Types ───────────────────────────────────────────────────────────────────

export interface HgppSlab {
  threshold: number
  bonus: number
}

export interface HgppRateCardConfig {
  unit_rates: {
    per_package: number
    per_procedure: number
    per_repeat_patient: number
    per_google_review: number
    per_video: number
    per_corporate_camp: number
  }
  revenue_slabs: HgppSlab[]
  conversion_slabs: HgppSlab[]
  quality_slabs: HgppSlab[]
  gates: {
    min_consults_for_conversion: number
    min_responses_for_quality: number
  }
}

export interface HgppRateCard {
  id: string | null
  branch_id: string
  name: string
  config: HgppRateCardConfig
  is_active: boolean
  effective_from: string | null
  is_persisted: boolean
}

export interface HgppParticipant {
  id: string
  staff_id: string
  staff_name: string | null
  base_salary_monthly: string
  is_active: boolean
}

export interface HgppEligibleStaff {
  staff_id: string
  full_name: string
}

export interface HgppMonthlyInputs {
  consults_seen: number
  conversion_pct: string
  repeat_patients: number
  google_reviews: number
  videos: number
  camps: number
  satisfaction_pct: string
  responses: number
}

export interface HgppEarnings {
  base_salary: string
  revenue_bonus: string
  conversion_bonus: string
  package_incentive: string
  procedure_incentive: string
  repeat_incentive: string
  reviews_incentive: string
  videos_incentive: string
  camps_incentive: string
  quality_bonus: string
  total_take_home: string
  incentive_only: string
}

export interface HgppMonthRow {
  month: string               // YYYY-MM-01
  status: 'OPEN' | 'LOCKED'
  locked_at: string | null
  inputs: HgppMonthlyInputs
  collected: string
  packages_done: number
  procedures_done: number
  earnings: HgppEarnings
}

export interface HgppWorksheetDoctor {
  staff_id: string
  staff_name: string
  base_salary_monthly: string
  months: HgppMonthRow[]
}

export interface HgppWorksheet {
  fy_start: string
  months: string[]
  rate_card: HgppRateCard
  doctors: HgppWorksheetDoctor[]
}

export interface HgppStatement {
  month: string
  doctors: Array<HgppMonthRow & { staff_id: string; staff_name: string }>
  clinic_shared_collected: string
}

export interface HgppYearSummary {
  fy_start: string
  per_doctor: Array<{
    staff_id: string
    staff_name: string
    annual_collected: string
    annual_salary: string
    annual_incentive: string
    annual_take_home: string
  }>
  attributed_collected: string
  shared_collected: string
  clinic_revenue_collected: string
  total_billed: string
  outstanding: string
  combined_doctor_cost: string
  revenue_after_doctors: string
  doctor_cost_pct: string | null
  status: string
  monthly: Array<{
    month: string
    doctor_cost: string
    shared_collected: string
    clinic_revenue: string
    cost_pct: string | null
  }>
}

// ── Helpers ─────────────────────────────────────────────────────────────────

export const formatINR = (v: string | number | null | undefined): string => {
  const n = typeof v === 'string' ? parseFloat(v) : (v ?? 0)
  if (!isFinite(n)) return '₹0'
  return '₹' + n.toLocaleString('en-IN', { maximumFractionDigits: 0 })
}

/** Current Indian FY start (Apr 1). */
export const defaultFyStart = (): string => {
  const now = new Date()
  const year = now.getMonth() + 1 >= 4 ? now.getFullYear() : now.getFullYear() - 1
  return `${year}-04-01`
}

const keys = {
  rateCard: (bid: string) => ['hgpp', 'rate-card', bid] as const,
  participants: (bid: string) => ['hgpp', 'participants', bid] as const,
  eligible: (bid: string) => ['hgpp', 'eligible', bid] as const,
  worksheet: (bid: string, fy: string) => ['hgpp', 'worksheet', bid, fy] as const,
  statement: (bid: string, m: string) => ['hgpp', 'statement', bid, m] as const,
  yearSummary: (bid: string, fy: string) => ['hgpp', 'year-summary', bid, fy] as const,
}

// ── Queries ─────────────────────────────────────────────────────────────────

export function useHgppRateCard(branchId: string) {
  return useQuery({
    queryKey: keys.rateCard(branchId),
    queryFn: async () =>
      (await apiClient.get<HgppRateCard>(`/branches/${branchId}/hgpp/rate-card`)).data,
    enabled: !!branchId,
  })
}

export function useHgppParticipants(branchId: string) {
  return useQuery({
    queryKey: keys.participants(branchId),
    queryFn: async () =>
      (await apiClient.get<HgppParticipant[]>(`/branches/${branchId}/hgpp/participants`)).data,
    enabled: !!branchId,
  })
}

export function useHgppEligibleStaff(branchId: string) {
  return useQuery({
    queryKey: keys.eligible(branchId),
    queryFn: async () =>
      (await apiClient.get<HgppEligibleStaff[]>(`/branches/${branchId}/hgpp/eligible-staff`)).data,
    enabled: !!branchId,
  })
}

export function useHgppWorksheet(branchId: string, fyStart: string) {
  return useQuery({
    queryKey: keys.worksheet(branchId, fyStart),
    queryFn: async () =>
      (await apiClient.get<HgppWorksheet>(
        `/branches/${branchId}/hgpp/worksheet`, { params: { fy_start: fyStart } })).data,
    enabled: !!branchId,
  })
}

export function useHgppStatement(branchId: string, month: string) {
  return useQuery({
    queryKey: keys.statement(branchId, month),
    queryFn: async () =>
      (await apiClient.get<HgppStatement>(
        `/branches/${branchId}/hgpp/statement`, { params: { month } })).data,
    enabled: !!branchId && !!month,
  })
}

export function useHgppYearSummary(branchId: string, fyStart: string) {
  return useQuery({
    queryKey: keys.yearSummary(branchId, fyStart),
    queryFn: async () =>
      (await apiClient.get<HgppYearSummary>(
        `/branches/${branchId}/hgpp/year-summary`, { params: { fy_start: fyStart } })).data,
    enabled: !!branchId,
  })
}

// ── Mutations ───────────────────────────────────────────────────────────────

function useInvalidateHgpp() {
  const qc = useQueryClient()
  return () => qc.invalidateQueries({ queryKey: ['hgpp'] })
}

export function useSaveRateCard(branchId: string) {
  const invalidate = useInvalidateHgpp()
  return useMutation({
    mutationFn: async (body: {
      name: string; effective_from: string; note?: string
      config: HgppRateCardConfig
    }) => (await apiClient.put(`/branches/${branchId}/hgpp/rate-card`, body)).data,
    onSuccess: invalidate,
  })
}

export function useUpsertParticipant(branchId: string) {
  const invalidate = useInvalidateHgpp()
  return useMutation({
    mutationFn: async (body: {
      staff_id: string; base_salary_monthly: number; is_active: boolean
    }) => (await apiClient.put(`/branches/${branchId}/hgpp/participants`, body)).data,
    onSuccess: invalidate,
  })
}

export function useSaveMonthlyInputs(branchId: string) {
  const invalidate = useInvalidateHgpp()
  return useMutation({
    mutationFn: async ({ staffId, month, inputs }: {
      staffId: string; month: string
      inputs: Partial<Record<keyof HgppMonthlyInputs, number>>
    }) => (await apiClient.put(
      `/branches/${branchId}/hgpp/months/${staffId}/${month}`, inputs)).data,
    onSuccess: invalidate,
  })
}

export function useLockMonth(branchId: string) {
  const invalidate = useInvalidateHgpp()
  return useMutation({
    mutationFn: async ({ staffId, month, note }: {
      staffId: string; month: string; note?: string
    }) => (await apiClient.post(
      `/branches/${branchId}/hgpp/months/${staffId}/${month}/lock`, { note })).data,
    onSuccess: invalidate,
  })
}

export function useUnlockMonth(branchId: string) {
  const invalidate = useInvalidateHgpp()
  return useMutation({
    mutationFn: async ({ staffId, month, note }: {
      staffId: string; month: string; note: string
    }) => (await apiClient.post(
      `/branches/${branchId}/hgpp/months/${staffId}/${month}/unlock`, { note })).data,
    onSuccess: invalidate,
  })
}
