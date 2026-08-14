import api from '@/lib/axios'
import type { PackageMaster, PatientPackage } from './types'

export interface PackageMasterPayload {
  name: string
  description?: string
  category: string
  totalSessions: number
  validityDays: number
  price: number
  gstRate: number
  isActive: boolean
  items: Array<{ serviceName: string; serviceCode?: string; sessionsIncluded: number; sortOrder: number; notes?: string }>
}

export interface PurchasePackagePayload {
  patientId: string
  packageId: string
  purchaseDate?: string
  notes?: string
}

export interface ConsumeSessionPayload {
  consumedAt?: string
  consultationId?: string
  serviceName?: string
  notes?: string
}

export async function listPackages(params?: { category?: string; activeOnly?: boolean }) {
  const { data } = await api.get<PackageMaster[]>('/packages', { params: { category: params?.category, active_only: params?.activeOnly } })
  return data
}

export async function createPackage(payload: PackageMasterPayload) {
  const { data } = await api.post<PackageMaster>('/packages', payload)
  return data
}

export async function listPatientPackages(params?: { patientId?: string; status?: string }) {
  const { data } = await api.get<PatientPackage[]>('/packages/patient-entitlements', { params: { patient_id: params?.patientId, status: params?.status } })
  return data
}

export async function purchasePackage(payload: PurchasePackagePayload) {
  const { data } = await api.post<PatientPackage>('/packages/patient-entitlements', payload)
  return data
}

export async function consumePackageSession(patientPackageId: string, payload: ConsumeSessionPayload) {
  const { data } = await api.post<PatientPackage>(`/packages/patient-entitlements/${patientPackageId}/consume`, payload)
  return data
}
