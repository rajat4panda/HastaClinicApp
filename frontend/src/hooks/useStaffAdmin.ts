/**
 * useStaffAdmin — S23.
 *
 * Mutations over the S23 admin endpoints. The staff *list* still comes from
 * GET /staff (useStaff in StaffPage); these handle create / edit / reset and
 * invalidate ['staff'] so the list refreshes.
 *
 *   POST  /admin/users                  → { user, temporary_password }
 *   PATCH /admin/users/:id              → updated staff
 *   POST  /admin/users/:id/reset-password → { user_id, temporary_password }
 */
import { useMutation, useQueryClient } from '@tanstack/react-query'

import axios from '@/lib/axios'

export interface StaffCreatePayload {
  full_name: string
  email:     string
  phone?:    string | null
  role:      string
  branch_id?: string | null
}

export interface StaffUpdatePayload {
  full_name?: string
  email?:     string
  phone?:     string | null
  role?:      string
  branch_id?: string | null
  is_active?: boolean
}

export interface StaffCreatedResult {
  user: { id: string; full_name: string; email: string; role: string }
  temporary_password: string
}

export interface TempPasswordResult {
  user_id: string
  temporary_password: string
}

export function useCreateStaff() {
  const qc = useQueryClient()
  return useMutation<StaffCreatedResult, unknown, StaffCreatePayload>({
    mutationFn: (payload) => axios.post('/admin/users', payload).then((r) => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['staff'] }),
  })
}

export function useUpdateStaff(userId: string) {
  const qc = useQueryClient()
  return useMutation<unknown, unknown, StaffUpdatePayload>({
    mutationFn: (payload) => axios.patch(`/admin/users/${userId}`, payload).then((r) => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['staff'] }),
  })
}

export function useResetStaffPassword() {
  const qc = useQueryClient()
  return useMutation<TempPasswordResult, unknown, string>({
    mutationFn: (userId) =>
      axios.post(`/admin/users/${userId}/reset-password`).then((r) => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['staff'] }),
  })
}
