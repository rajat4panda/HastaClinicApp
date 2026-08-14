/**
 * api/progress.ts — Axios calls + TanStack Query hooks for the Clinical
 * Progress module (S11 backend).
 *
 * Backend endpoints (mounted on /api/v1):
 *   POST   /patients/{pid}/progress/measurements      record measurement
 *   GET    /patients/{pid}/progress/measurements      list measurements
 *   GET    /patients/{pid}/progress/trend?days=N      trend + summary + goal
 *   POST   /patients/{pid}/progress/goal              set goal (one active)
 *   PATCH  /progress/goals/{gid}/close                close goal
 *   GET    /branches/{bid}/progress/alerts            open alerts feed
 *   PATCH  /progress/alerts/{aid}                     ack / dismiss / resolve
 *
 * Customer self-view is intentionally not surfaced here — those endpoints
 * live under /customer/progress/* and are handled by the customer app.
 */
import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseQueryOptions,
} from '@tanstack/react-query'
import apiClient from '@/lib/axios'

// ── Types (mirror app/schemas/progress.py) ──────────────────────────────────

export type MeasurementSource =
  | 'STAFF_ENTRY' | 'CUSTOMER_APP' | 'DEVICE_IMPORT' | 'BULK_IMPORT'

export type GoalStatus =
  | 'ACTIVE' | 'ACHIEVED' | 'ABANDONED' | 'EXPIRED'

export type AlertType =
  | 'NO_CHANGE' | 'PLATEAU' | 'GOAL_ACHIEVED' | 'ADHERENCE_LOW' | 'RAPID_LOSS'

export type AlertStatus =
  | 'OPEN' | 'ACKNOWLEDGED' | 'DISMISSED' | 'RESOLVED'

export interface Measurement {
  id:             string
  patient_id:     string
  branch_id:      string
  appointment_id: string | null
  measured_on:    string                // YYYY-MM-DD
  weight_kg:      number | null
  height_cm:      number | null
  body_fat_pct:   number | null
  bmi:            number | null         // computed server-side
  measurements_jsonb: Record<string, number>
  source:         MeasurementSource
  recorded_by:    string | null
  note:           string | null
  created_at:     string
}

export interface MeasurementCreatePayload {
  measured_on:        string
  source:             MeasurementSource
  weight_kg?:         number
  height_cm?:         number
  body_fat_pct?:      number
  measurements_jsonb?: Record<string, number>
  appointment_id?:    string
  note?:              string
}

export interface Goal {
  id:            string
  patient_id:    string
  branch_id:     string
  start_date:    string
  target_date:   string
  target_jsonb:   Record<string, number>
  baseline_jsonb: Record<string, number>
  description:   string | null
  status:        GoalStatus
  closed_at:     string | null
  closed_reason: string | null
  created_by:    string | null
  created_at:    string
}

export interface GoalCreatePayload {
  start_date:     string
  target_date:    string
  target_jsonb:   Record<string, number>
  baseline_jsonb?: Record<string, number>
  description?:   string
}

export interface TrendPoint {
  measured_on:        string
  source:             MeasurementSource
  weight_kg:          number | null
  bmi:                number | null
  body_fat_pct:       number | null
  measurements_jsonb: Record<string, number>
}

export interface TrendSummary {
  first_weight_kg:    number | null
  last_weight_kg:     number | null
  weight_delta_kg:    number | null
  weight_delta_pct:   number | null
  sessions_attended:  number
  sessions_scheduled: number
  adherence_pct:      number | null
  goal_progress_pct:  number | null
}

export interface TrendResponse {
  patient_id:   string
  window_start: string
  window_end:   string
  points:       TrendPoint[]
  summary:      TrendSummary
  active_goal:  Goal | null
}

export interface ProgressAlert {
  id:                string
  patient_id:        string
  branch_id:         string
  goal_id:           string | null
  alert_type:        AlertType
  status:            AlertStatus
  window_start_date: string
  window_end_date:   string
  detail_jsonb:      Record<string, unknown>
  acknowledged_by:   string | null
  acknowledged_at:   string | null
  dismissed_reason:  string | null
  created_at:        string
}

// ── Query keys ──────────────────────────────────────────────────────────────

export const progressKeys = {
  all:           ['progress'] as const,
  measurements:  (patientId: string) => [...progressKeys.all, 'measurements', patientId] as const,
  trend:         (patientId: string, days: number) =>
                   [...progressKeys.all, 'trend', patientId, days] as const,
  alerts:        (branchId: string) => [...progressKeys.all, 'alerts', branchId] as const,
}

// ── API ─────────────────────────────────────────────────────────────────────

export const progressApi = {
  listMeasurements: async (patientId: string, limit = 50, offset = 0): Promise<Measurement[]> => {
    const { data } = await apiClient.get(
      `/patients/${patientId}/progress/measurements`,
      { params: { limit, offset } },
    )
    return data
  },
  recordMeasurement: async (
    patientId: string,
    payload: MeasurementCreatePayload,
  ): Promise<Measurement> => {
    const { data } = await apiClient.post(
      `/patients/${patientId}/progress/measurements`,
      payload,
    )
    return data
  },
  getTrend: async (patientId: string, days = 90): Promise<TrendResponse> => {
    const { data } = await apiClient.get(
      `/patients/${patientId}/progress/trend`,
      { params: { days } },
    )
    return data
  },
  setGoal: async (patientId: string, payload: GoalCreatePayload): Promise<Goal> => {
    const { data } = await apiClient.post(`/patients/${patientId}/progress/goal`, payload)
    return data
  },
  closeGoal: async (
    goalId: string,
    payload: { status: 'ACHIEVED' | 'ABANDONED'; reason?: string },
  ): Promise<Goal> => {
    const { data } = await apiClient.patch(`/progress/goals/${goalId}/close`, payload)
    return data
  },
  listAlerts: async (branchId: string, limit = 100): Promise<ProgressAlert[]> => {
    const { data } = await apiClient.get(
      `/branches/${branchId}/progress/alerts`,
      { params: { limit } },
    )
    return data
  },
  acknowledgeAlert: async (
    alertId: string,
    payload: { status: 'ACKNOWLEDGED' | 'DISMISSED' | 'RESOLVED'; reason?: string },
  ): Promise<ProgressAlert> => {
    const { data } = await apiClient.patch(`/progress/alerts/${alertId}`, payload)
    return data
  },
}

// ── Hooks ───────────────────────────────────────────────────────────────────

export function useMeasurements(
  patientId: string,
  options?: Partial<UseQueryOptions<Measurement[]>>,
) {
  return useQuery({
    queryKey: progressKeys.measurements(patientId),
    queryFn:  () => progressApi.listMeasurements(patientId),
    enabled:  !!patientId,
    ...options,
  })
}

export function useTrend(
  patientId: string,
  days = 90,
  options?: Partial<UseQueryOptions<TrendResponse>>,
) {
  return useQuery({
    queryKey: progressKeys.trend(patientId, days),
    queryFn:  () => progressApi.getTrend(patientId, days),
    enabled:  !!patientId,
    ...options,
  })
}

export function useBranchAlerts(
  branchId: string,
  options?: Partial<UseQueryOptions<ProgressAlert[]>>,
) {
  return useQuery({
    queryKey:        progressKeys.alerts(branchId),
    queryFn:         () => progressApi.listAlerts(branchId),
    enabled:         !!branchId,
    refetchInterval: 90 * 1000,  // 90s — alerts feed should feel live
    ...options,
  })
}

export function useRecordMeasurement(patientId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (payload: MeasurementCreatePayload) =>
      progressApi.recordMeasurement(patientId, payload),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: progressKeys.measurements(patientId) })
      qc.invalidateQueries({ queryKey: [...progressKeys.all, 'trend', patientId] })
      // Alert lists may have updated if GOAL_ACHIEVED fired at capture.
      qc.invalidateQueries({ queryKey: [...progressKeys.all, 'alerts'] })
    },
  })
}

export function useSetGoal(patientId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (payload: GoalCreatePayload) => progressApi.setGoal(patientId, payload),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: [...progressKeys.all, 'trend', patientId] })
    },
  })
}

export function useCloseGoal(patientId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ goalId, ...rest }: {
      goalId: string
      status: 'ACHIEVED' | 'ABANDONED'
      reason?: string
    }) => progressApi.closeGoal(goalId, rest),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: [...progressKeys.all, 'trend', patientId] })
    },
  })
}

export function useAcknowledgeAlert(branchId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ alertId, ...rest }: {
      alertId: string
      status: 'ACKNOWLEDGED' | 'DISMISSED' | 'RESOLVED'
      reason?: string
    }) => progressApi.acknowledgeAlert(alertId, rest),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: progressKeys.alerts(branchId) })
    },
  })
}

// ── Display helpers ─────────────────────────────────────────────────────────

export const ALERT_TYPE_LABEL: Record<AlertType, string> = {
  PLATEAU:       'Plateau',
  NO_CHANGE:     'No change',
  RAPID_LOSS:    'Rapid loss',
  ADHERENCE_LOW: 'Low adherence',
  GOAL_ACHIEVED: 'Goal achieved',
}

/** Short copy that explains the alert in one line, ready for a card. */
export function alertHeadline(a: ProgressAlert): string {
  const d = a.detail_jsonb as Record<string, number>
  switch (a.alert_type) {
    case 'PLATEAU':
      return `Weight unchanged for ${d.days ?? 14} days`
    case 'NO_CHANGE':
      return `< 0.5 kg shift over last ${d.sessions ?? 3} sessions`
    case 'RAPID_LOSS':
      return `Losing ${d.kg_per_week?.toFixed?.(1) ?? '?'} kg/week — safety review`
    case 'ADHERENCE_LOW':
      return `Attended ${d.attended ?? 0} of ${d.scheduled ?? 0} sessions (${d.percent ?? 0}%)`
    case 'GOAL_ACHIEVED':
      return `Goal achieved (${d.progress_pct?.toFixed?.(0) ?? 100}%)`
    default:
      return ALERT_TYPE_LABEL[a.alert_type] || a.alert_type
  }
}

/** Editorial tone classes for the alert badge — matches LeadsPage palette. */
export const ALERT_TYPE_TONE: Record<AlertType, string> = {
  PLATEAU:       'bg-[var(--gold-50)]   border-[var(--gold-300)]   text-[var(--gold-800)]',
  NO_CHANGE:     'bg-stone-50           border-stone-300           text-stone-700',
  RAPID_LOSS:    'bg-red-50             border-red-300             text-red-700',
  ADHERENCE_LOW: 'bg-[var(--kumkum-50)] border-[var(--kumkum-300)] text-[var(--kumkum-700)]',
  GOAL_ACHIEVED: 'bg-emerald-50         border-emerald-300         text-emerald-700',
}
