/**
 * api/patients.ts — Axios calls + TanStack Query hooks for the patient domain.
 *
 * Mirrors the backend endpoints from Step 5:
 *   POST   /api/v1/patients/
 *   GET    /api/v1/patients/
 *   GET    /api/v1/patients/duplicate-check
 *   GET    /api/v1/patients/{id}
 *   PUT    /api/v1/patients/{id}
 *   POST   /api/v1/patients/{id}/consent
 *   PUT    /api/v1/patients/{id}/medical-history
 *   PATCH  /api/v1/patients/{id}/status
 */

import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseQueryOptions,
} from '@tanstack/react-query'
import apiClient from '@/lib/axios'

// ── Types ─────────────────────────────────────────────────────────────────────

export interface MedicalHistory {
  allergies: string[]
  conditions: string[]
  medications: string[]
  surgical_history: string[]
  notes: string
}

export interface PatientSummary {
  id: string
  hac_code: string
  first_name: string
  last_name: string
  full_name: string
  phone: string
  email: string | null
  gender: string | null
  dob: string | null
  is_active: boolean
  consent_signed_at: string | null
  branch_id: string
  created_at: string
}

export interface PatientDetail extends PatientSummary {
  address: string | null
  medical_history: MedicalHistory
  consent_signature_url: string | null
  created_by: string | null
  updated_at: string
  // S15.10 — patient-level WhatsApp marketing opt-out toggle.
  marketing_whatsapp_opted_out: boolean
}

export interface PatientListResponse {
  items: PatientSummary[]
  total: number
  page: number
  page_size: number
  pages: number
}

export interface DuplicateCheckResult {
  has_duplicate: boolean
  matches: PatientSummary[]
  message: string
}

export interface PatientCreatePayload {
  first_name: string
  last_name: string
  phone: string
  email?: string
  dob?: string
  gender?: string
  address?: string
  medical_history?: Partial<MedicalHistory>
}

export interface PatientUpdatePayload {
  first_name?: string
  last_name?: string
  dob?: string
  gender?: string
  email?: string
  address?: string
  // S15.10 — set true to silence recommendation WhatsApp dispatch
  // for this patient. The PATCH endpoint accepts and returns it.
  marketing_whatsapp_opted_out?: boolean
}

export interface ConsentPayload {
  signature_url: string
  signed_at?: string
}

// ── Query keys ────────────────────────────────────────────────────────────────

export const patientKeys = {
  all: ['patients'] as const,
  lists: () => [...patientKeys.all, 'list'] as const,
  list: (params: object) => [...patientKeys.lists(), params] as const,
  detail: (id: string) => [...patientKeys.all, 'detail', id] as const,
  duplicateCheck: (phone: string, email?: string) =>
    [...patientKeys.all, 'duplicate-check', phone, email] as const,
}

// ── API calls ─────────────────────────────────────────────────────────────────

const patientsApi = {
  list: (params: {
    page?: number
    page_size?: number
    search?: string
    is_active?: boolean
  }) => apiClient.get<PatientListResponse>('/patients', { params }).then(r => r.data),

  getById: (id: string) =>
    apiClient.get<PatientDetail>(`/patients/${id}`).then(r => r.data),

  duplicateCheck: (phone: string, email?: string, excludeId?: string) =>
    apiClient
      .get<DuplicateCheckResult>('/patients/duplicate-check', {
        params: { phone, email, exclude_patient_id: excludeId },
      })
      .then(r => r.data),

  create: (payload: PatientCreatePayload) =>
    apiClient.post<PatientDetail>('/patients', payload).then(r => r.data),

  update: (id: string, payload: PatientUpdatePayload) =>
    apiClient.put<PatientDetail>(`/patients/${id}`, payload).then(r => r.data),

  recordConsent: (id: string, payload: ConsentPayload) =>
    apiClient.post<PatientDetail>(`/patients/${id}/consent`, payload).then(r => r.data),

  updateMedicalHistory: (id: string, payload: MedicalHistory) =>
    apiClient.put<PatientDetail>(`/patients/${id}/medical-history`, payload).then(r => r.data),

  setStatus: (id: string, is_active: boolean) =>
    apiClient
      .patch<PatientDetail>(`/patients/${id}/status`, null, { params: { is_active } })
      .then(r => r.data),
}

// ── Hooks ─────────────────────────────────────────────────────────────────────

export function usePatients(params: {
  page?: number
  page_size?: number
  search?: string
  is_active?: boolean
}) {
  return useQuery({
    queryKey: patientKeys.list(params),
    queryFn: () => patientsApi.list(params),
    placeholderData: prev => prev,
  })
}

export function usePatient(id: string, options?: Partial<UseQueryOptions<PatientDetail>>) {
  return useQuery({
    queryKey: patientKeys.detail(id),
    queryFn: () => patientsApi.getById(id),
    enabled: !!id,
    ...options,
  })
}

export function useDuplicateCheck(phone: string, email?: string, enabled = true) {
  return useQuery({
    queryKey: patientKeys.duplicateCheck(phone, email),
    queryFn: () => patientsApi.duplicateCheck(phone, email),
    enabled: enabled && phone.length >= 7,
    staleTime: 0,
  })
}

export function useRegisterPatient() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (payload: PatientCreatePayload) => patientsApi.create(payload),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: patientKeys.lists() })
    },
  })
}

export function useUpdatePatient(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (payload: PatientUpdatePayload) => patientsApi.update(id, payload),
    onSuccess: data => {
      qc.setQueryData(patientKeys.detail(id), data)
      qc.invalidateQueries({ queryKey: patientKeys.lists() })
    },
  })
}

export function useRecordConsent(patientId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (payload: ConsentPayload) => patientsApi.recordConsent(patientId, payload),
    onSuccess: data => {
      qc.setQueryData(patientKeys.detail(patientId), data)
    },
  })
}

export function useUpdateMedicalHistory(patientId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (payload: MedicalHistory) =>
      patientsApi.updateMedicalHistory(patientId, payload),
    onSuccess: data => {
      qc.setQueryData(patientKeys.detail(patientId), data)
    },
  })
}

export function useSetPatientStatus(patientId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (is_active: boolean) => patientsApi.setStatus(patientId, is_active),
    onSuccess: data => {
      qc.setQueryData(patientKeys.detail(patientId), data)
      qc.invalidateQueries({ queryKey: patientKeys.lists() })
    },
  })
}
