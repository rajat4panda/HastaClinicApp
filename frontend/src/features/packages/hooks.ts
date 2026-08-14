import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { createPackage, listPackages, listPatientPackages, purchasePackage, consumePackageSession } from './api'

const packageKeys = {
  all: ['packages'] as const,
  masters: (filters?: object) => ['packages', 'masters', filters] as const,
  entitlements: (filters?: object) => ['packages', 'entitlements', filters] as const,
}

export function usePackageMasters(filters?: { category?: string; activeOnly?: boolean }) {
  return useQuery({ queryKey: packageKeys.masters(filters), queryFn: () => listPackages(filters) })
}

export function usePatientPackages(filters?: { patientId?: string; status?: string }) {
  return useQuery({ queryKey: packageKeys.entitlements(filters), queryFn: () => listPatientPackages(filters) })
}

export function useCreatePackage() {
  const qc = useQueryClient()
  return useMutation({ mutationFn: createPackage, onSuccess: () => qc.invalidateQueries({ queryKey: packageKeys.all }) })
}

export function usePurchasePackage() {
  const qc = useQueryClient()
  return useMutation({ mutationFn: purchasePackage, onSuccess: () => qc.invalidateQueries({ queryKey: packageKeys.all }) })
}

export function useConsumePackageSession() {
  const qc = useQueryClient()
  return useMutation({ mutationFn: ({ patientPackageId, payload }: { patientPackageId: string; payload: any }) => consumePackageSession(patientPackageId, payload), onSuccess: () => qc.invalidateQueries({ queryKey: packageKeys.all }) })
}
