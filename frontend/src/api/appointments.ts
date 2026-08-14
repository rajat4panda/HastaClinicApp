/**
 * src/api/appointments.ts
 * TanStack Query hooks for the Appointments domain.
 */
import {
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query'
import apiClient from '@/lib/axios'

// ── Types ─────────────────────────────────────────────────────────────────────

export interface PatientSnippet {
  id:        string
  hac_code:  string
  full_name: string
  phone:     string
}

export interface DoctorSnippet {
  id:        string
  full_name: string
}

export interface DoctorOption {
  id: string
  full_name: string
}

export interface Appointment {
  id:                  string
  branch_id:           string
  patient_id:          string
  doctor_id:           string | null
  appointment_date:    string      // YYYY-MM-DD
  start_time:          string      // HH:MM:SS
  end_time:            string | null
  duration_minutes:    number
  queue_token:         number | null
  queue_date:          string | null
  treatment_type:      string | null
  department:          string | null
  channel:             string
  status:              string
  notes:               string | null
  cancellation_reason: string | null
  rescheduled_from:    string | null
  created_at:          string
  updated_at:          string
  arrival_notes:       string | null
  checked_in_at:       string | null
  checked_in_by:       string | null
  consultation_started_at: string | null
  consultation_started_by: string | null
  patient:             PatientSnippet | null
  doctor:              DoctorSnippet  | null
}

export interface AppointmentListResponse {
  items:     Appointment[]
  total:     number
  page:      number
  page_size: number
  pages:     number
}

export interface QueueEntry {
  id:           string
  queue_token:  number
  patient_name: string
  hac_code:     string
  status:       string
  doctor_name:  string | null
  department:   string | null
  start_time:   string
}

export interface QueueBoardResponse {
  branch_id: string
  date:      string
  entries:   QueueEntry[]
  total:     number
}

export interface BookingPayload {
  patient_id:       string
  doctor_id?:       string
  appointment_date: string
  start_time:       string
  duration_minutes: number
  treatment_type?:  string
  department?:      string
  channel:          string
  notes?:           string
}

export interface StatusTransitionPayload {
  status:               string
  cancellation_reason?: string
}

export interface AssignDoctorPayload {
  doctor_id: string
  reason?: string
}

export interface CheckInPayload {
  arrival_notes?: string
}

export interface StartConsultationResponse {
  appointment_id: string
  encounter_id: string
  status: string
  redirect_url: string
}

export interface ReschedulePayload {
  appointment_date: string
  start_time:       string
  duration_minutes: number
  doctor_id?:       string
  notes?:           string
}

// ── Query keys ────────────────────────────────────────────────────────────────

export const appointmentKeys = {
  all:    ['appointments'] as const,
  lists:  () => [...appointmentKeys.all, 'list'] as const,
  list:   (p: object) => [...appointmentKeys.lists(), p] as const,
  detail: (id: string) => [...appointmentKeys.all, 'detail', id] as const,
  doctorOptions: () => [...appointmentKeys.all, 'doctors'] as const,
  queue:  (branchId: string, date?: string) =>
            [...appointmentKeys.all, 'queue', branchId, date] as const,
}

// ── API calls ─────────────────────────────────────────────────────────────────

const api = {
  list: (params: object) =>
    apiClient.get<AppointmentListResponse>('/appointments/', { params }).then(r => r.data),

  doctors: () =>
    apiClient.get<DoctorOption[]>('/appointments/doctors').then(r => r.data),

  getById: (id: string) =>
    apiClient.get<Appointment>(`/appointments/${id}`).then(r => r.data),

  book: (payload: BookingPayload) =>
    apiClient.post<Appointment>('/appointments/', payload).then(r => r.data),

  transition: (id: string, payload: StatusTransitionPayload) =>
    apiClient.patch<Appointment>(`/appointments/${id}/status`, payload).then(r => r.data),

  assignDoctor: (id: string, payload: AssignDoctorPayload) =>
    apiClient.post<Appointment>(`/appointments/${id}/assign-doctor`, payload).then(r => r.data),

  checkIn: (id: string, payload: CheckInPayload = {}) =>
    apiClient.post<Appointment>(`/appointments/${id}/check-in`, payload).then(r => r.data),

  startConsultation: (id: string) =>
    apiClient.post<StartConsultationResponse>(`/appointments/${id}/start-consultation`).then(r => r.data),

  reschedule: (id: string, payload: ReschedulePayload) =>
    apiClient.post<Appointment>(`/appointments/${id}/reschedule`, payload).then(r => r.data),

  queue: (date?: string) =>
    apiClient.get<QueueBoardResponse>('/appointments/queue', { params: { date } }).then(r => r.data),
}

// ── Hooks ─────────────────────────────────────────────────────────────────────

export function useAppointments(params: {
  date?:       string   // exact-day filter — wins over date_from/date_to
  date_from?:  string   // YYYY-MM-DD inclusive
  date_to?:    string   // YYYY-MM-DD inclusive
  doctor_id?:  string
  patient_id?: string
  status?:     string
  page?:       number
  page_size?:  number
}) {
  return useQuery({
    queryKey: appointmentKeys.list(params),
    queryFn:  () => api.list(params),
    placeholderData: prev => prev,
  })
}

export function useAppointment(id: string) {
  return useQuery({
    queryKey: appointmentKeys.detail(id),
    queryFn:  () => api.getById(id),
    enabled:  !!id,
  })
}

export function useQueueBoard(date?: string) {
  return useQuery({
    queryKey:        appointmentKeys.queue('current', date),
    queryFn:         () => api.queue(date),
    refetchInterval: 30_000,   // 30-second auto-refresh
    staleTime:       20_000,
  })
}

export function useBookAppointment() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (payload: BookingPayload) => api.book(payload),
    onSuccess:  () => {
      qc.invalidateQueries({ queryKey: appointmentKeys.lists() })
      qc.invalidateQueries({ queryKey: appointmentKeys.all })
    },
  })
}

export function useTransitionStatus(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (payload: StatusTransitionPayload) => api.transition(id, payload),
    onSuccess:  (data) => {
      qc.setQueryData(appointmentKeys.detail(id), data)
      qc.invalidateQueries({ queryKey: appointmentKeys.lists() })
      qc.invalidateQueries({ queryKey: appointmentKeys.all })
    },
  })
}

export function useReschedule(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (payload: ReschedulePayload) => api.reschedule(id, payload),
    onSuccess:  () => {
      qc.invalidateQueries({ queryKey: appointmentKeys.lists() })
      qc.invalidateQueries({ queryKey: appointmentKeys.all })
    },
  })
}


export function useAssignDoctor(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (payload: AssignDoctorPayload) => api.assignDoctor(id, payload),
    onSuccess: (data) => {
      qc.setQueryData(appointmentKeys.detail(id), data)
      qc.invalidateQueries({ queryKey: appointmentKeys.lists() })
      qc.invalidateQueries({ queryKey: appointmentKeys.all })
    },
  })
}

export function useCheckInAppointment(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (payload: CheckInPayload = {}) => api.checkIn(id, payload),
    onSuccess: (data) => {
      qc.setQueryData(appointmentKeys.detail(id), data)
      qc.invalidateQueries({ queryKey: appointmentKeys.lists() })
      qc.invalidateQueries({ queryKey: appointmentKeys.all })
    },
  })
}

export function useStartConsultation(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => api.startConsultation(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: appointmentKeys.lists() })
      qc.invalidateQueries({ queryKey: appointmentKeys.all })
    },
  })
}


export function useDoctors() {
  return useQuery({
    queryKey: appointmentKeys.doctorOptions(),
    queryFn: () => api.doctors(),
    staleTime: 5 * 60 * 1000,
  })
}
