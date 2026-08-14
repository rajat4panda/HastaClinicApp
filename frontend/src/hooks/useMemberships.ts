/**
 * TanStack Query hooks for memberships (S9-10).
 *
 *   useMembershipPlans()           — admin plan catalogue
 *   useMembershipPlan(id)          — single plan
 *   useCreatePlan()                — admin: new plan
 *   useUpdatePlan(id)              — admin: edit name/desc/active
 *   useDeactivatePlan(id)          — admin: soft delete
 *
 *   usePatientSubscriptions(pid)   — list of subs for a patient
 *   useSubscribe()                 — mint a new subscription + PaymentIntent
 *   useCancelSubscription(id)      — staff: cancel
 *   useRedeemMembership()          — POS: decrement entitlement
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import api from '@/lib/axios'

// ── Types (mirror backend Pydantic) ─────────────────────────────────────────

export type BillingCycle = 'MONTHLY' | 'QUARTERLY' | 'ANNUAL'
export type MembershipStatus =
  | 'PENDING' | 'ACTIVE' | 'EXPIRED' | 'CANCELLED' | 'PAUSED'

export interface PlanEntitlement {
  id:              string
  service_id:      string
  service_name:    string | null   // S10-05 — resolved server-side
  units_per_cycle: number
  unlimited:       boolean
  notes:           string | null
}

export interface MembershipPlan {
  id:             string
  branch_id:      string
  name:           string
  description:    string | null
  price:          string
  billing_cycle:  BillingCycle
  tenure_months:  number
  is_active:      boolean
  entitlements:   PlanEntitlement[]
  created_at:     string
  updated_at:     string
}

export interface MembershipPlanInput {
  name:           string
  description?:   string
  price:          number
  billing_cycle:  BillingCycle
  tenure_months:  number
  entitlements:   Array<{
    service_id:      string
    units_per_cycle: number
    unlimited?:      boolean
    notes?:          string
  }>
}

export interface MembershipEntitlement {
  service_id:      string
  service_name:    string | null    // S10-05 — resolved server-side
  units_granted:   number
  units_remaining: number
  unlimited:       boolean
}

export interface MembershipSubscription {
  id:             string
  patient_id:     string
  plan_id:        string
  plan_name:      string
  status:         MembershipStatus
  start_date:     string | null
  end_date:       string | null
  price_paid:     string | null
  tenure_months:  number
  entitlements:   MembershipEntitlement[]
  created_at:     string
}

export interface SubscribeResult {
  subscription_id:   string
  status:            MembershipStatus
  payment_intent_id: string
  razorpay_order_id: string | null
  amount:            string
}

export interface RedeemInput {
  subscription_id: string
  service_id:      string
  units?:          number
  appointment_id?: string
  invoice_id?:     string
  note?:           string
}

export interface RedeemResult {
  redemption_id:         string
  subscription_id:       string
  service_id:            string
  units_redeemed:        number
  units_remaining_after: number
  note:                  string | null
}

// ── Query keys ──────────────────────────────────────────────────────────────

export const membershipKeys = {
  plans:   (includeInactive = false) =>
    ['membership-plans', { includeInactive }] as const,
  plan:    (id: string) => ['membership-plans', id] as const,
  byPatient: (pid: string) => ['memberships-by-patient', pid] as const,
}

// ── Plan CRUD ───────────────────────────────────────────────────────────────

export function useMembershipPlans(includeInactive = false) {
  return useQuery({
    queryKey: membershipKeys.plans(includeInactive),
    queryFn:  async () => {
      const { data } = await api.get<MembershipPlan[]>(
        '/admin/membership-plans',
        { params: { include_inactive: includeInactive } },
      )
      return data
    },
  })
}

export function useMembershipPlan(planId: string | undefined) {
  return useQuery({
    queryKey: planId ? membershipKeys.plan(planId) : ['membership-plans', 'disabled'],
    queryFn: async () => {
      const { data } = await api.get<MembershipPlan>(
        `/admin/membership-plans/${planId}`,
      )
      return data
    },
    enabled: !!planId,
  })
}

export function useCreatePlan() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (input: MembershipPlanInput) => {
      const { data } = await api.post<MembershipPlan>(
        '/admin/membership-plans', input,
      )
      return data
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['membership-plans'] })
    },
  })
}

export function useUpdatePlan(planId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (patch: {
      name?: string; description?: string; is_active?: boolean
    }) => {
      const { data } = await api.patch<MembershipPlan>(
        `/admin/membership-plans/${planId}`, patch,
      )
      return data
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['membership-plans'] })
    },
  })
}

export function useDeactivatePlan() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (planId: string) => {
      await api.delete(`/admin/membership-plans/${planId}`)
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['membership-plans'] })
    },
  })
}

// ── Patient subscriptions ───────────────────────────────────────────────────

export function usePatientSubscriptions(patientId: string | undefined) {
  return useQuery({
    queryKey: patientId
      ? membershipKeys.byPatient(patientId)
      : ['memberships-by-patient', 'disabled'],
    queryFn: async () => {
      const { data } = await api.get<MembershipSubscription[]>(
        `/memberships/by-patient/${patientId}`,
      )
      return data
    },
    enabled: !!patientId,
  })
}

export function useSubscribe() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (input: {
      patient_id:       string
      plan_id:          string
      idempotency_key?: string
    }) => {
      const { data } = await api.post<SubscribeResult>(
        '/memberships/subscribe', input,
      )
      return data
    },
    onSuccess: (_data, vars) => {
      qc.invalidateQueries({ queryKey: membershipKeys.byPatient(vars.patient_id) })
    },
  })
}

export function useCancelSubscription() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (input: {
      subscription_id: string
      reason?:         string
    }) => {
      const { data } = await api.post<MembershipSubscription>(
        `/memberships/${input.subscription_id}/cancel`,
        { reason: input.reason },
      )
      return data
    },
    onSuccess: (data) => {
      qc.invalidateQueries({ queryKey: membershipKeys.byPatient(data.patient_id) })
    },
  })
}

export function useRedeemMembership() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (input: RedeemInput) => {
      const { data } = await api.post<RedeemResult>(
        '/memberships/redeem', input,
      )
      return data
    },
    onSuccess: () => {
      // Caller knows which patient — caller invalidates if needed.
      qc.invalidateQueries({ queryKey: ['memberships-by-patient'] })
    },
  })
}
