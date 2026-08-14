/**
 * TanStack Query hooks for Patient API.
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import api from '@/lib/axios'
import type { Patient, PatientCreate, PatientListResponse, PatientUpdate } from '@/types'

// ── Query keys ────────────────────────────────────────────────────────────────
export const patientKeys = {
  all:    () => ['patients'] as const,
  list:   (params: Record<string, unknown>) => ['patients', 'list', params] as const,
  detail: (id: string) => ['patients', 'detail', id] as const,
}

// ── List / search ─────────────────────────────────────────────────────────────
export function usePatients(params: { q?: string; page?: number; size?: number } = {}) {
  return useQuery({
    queryKey: patientKeys.list(params),
    queryFn:  async () => {
      const { data } = await api.get<PatientListResponse>('/patients', { params })
      return data
    },
    placeholderData: (prev) => prev,
  })
}

// ── Single patient ─────────────────────────────────────────────────────────────
export function usePatient(id: string | undefined) {
  return useQuery({
    queryKey: patientKeys.detail(id!),
    queryFn:  async () => {
      const { data } = await api.get<Patient>(`/patients/${id}`)
      return data
    },
    enabled: !!id,
  })
}

// ── Register ──────────────────────────────────────────────────────────────────
export function useRegisterPatient() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (payload: PatientCreate) => {
      const { data } = await api.post<Patient>('/patients', payload)
      return data
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: patientKeys.all() }),
  })
}

// ── Update ────────────────────────────────────────────────────────────────────
export function useUpdatePatient(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (payload: PatientUpdate) => {
      const { data } = await api.patch<Patient>(`/patients/${id}`, payload)
      return data
    },
    onSuccess: (updated) => {
      qc.setQueryData(patientKeys.detail(id), updated)
      qc.invalidateQueries({ queryKey: patientKeys.all() })
    },
  })
}

// ── Consent ───────────────────────────────────────────────────────────────────
export function useRecordConsent(patientId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (signatureDataUrl: string) => {
      const { data } = await api.post<Patient>(`/patients/${patientId}/consent`, {
        signature_data_url: signatureDataUrl,
      })
      return data
    },
    onSuccess: (updated) => {
      qc.setQueryData(patientKeys.detail(patientId), updated)
    },
  })
}
