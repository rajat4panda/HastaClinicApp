/**
 * HASTA Customer — Profile API hooks (Step C3).
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import customerApi from '@/customer/lib/customerApi'
import { useCustomerAuthStore } from '@/customer/auth/customerAuthStore'
import type {
  AllergiesUpdate,
  CustomerProfileFull,
  CustomerProfileUpdate,
  MedicalHistoryUpdate,
  PreferencesUpdate,
} from '@/customer/types'

const PROFILE_KEY = ['customer', 'profile']

export function useCustomerProfile() {
  return useQuery<CustomerProfileFull>({
    queryKey: PROFILE_KEY,
    queryFn: async () => {
      const { data } = await customerApi.get('/profile')
      return data
    },
    staleTime: 2 * 60 * 1000,
  })
}

export function useUpdateProfile() {
  const qc            = useQueryClient()
  const updateProfile = useCustomerAuthStore((s) => s.updateProfile)

  return useMutation({
    mutationFn: async (payload: CustomerProfileUpdate) => {
      const { data } = await customerApi.patch<CustomerProfileFull>('/profile', payload)
      return data
    },
    onSuccess: (data) => {
      qc.setQueryData(PROFILE_KEY, data)
      // Keep auth store in sync with updated name
      if (data.full_name) updateProfile({ full_name: data.full_name })
    },
  })
}

export function useUpdateMedicalHistory() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (payload: MedicalHistoryUpdate) => {
      const { data } = await customerApi.patch<CustomerProfileFull>('/profile/medical-history', payload)
      return data
    },
    onSuccess: (data) => qc.setQueryData(PROFILE_KEY, data),
  })
}

export function useUpdateAllergies() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (payload: AllergiesUpdate) => {
      const { data } = await customerApi.patch<CustomerProfileFull>('/profile/allergies', payload)
      return data
    },
    onSuccess: (data) => qc.setQueryData(PROFILE_KEY, data),
  })
}

export function useUpdatePreferences() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (payload: PreferencesUpdate) => {
      const { data } = await customerApi.patch<CustomerProfileFull>('/profile/preferences', payload)
      return data
    },
    onSuccess: (data) => qc.setQueryData(PROFILE_KEY, data),
  })
}

export function useUploadProfilePicture() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (file: File) => {
      const form = new FormData()
      form.append('file', file)
      const { data } = await customerApi.post<{ profile_picture_url: string; message: string }>(
        '/profile/picture',
        form,
        { headers: { 'Content-Type': 'multipart/form-data' } },
      )
      return data
    },
    onSuccess: (data) => {
      qc.invalidateQueries({ queryKey: PROFILE_KEY })
    },
  })
}
