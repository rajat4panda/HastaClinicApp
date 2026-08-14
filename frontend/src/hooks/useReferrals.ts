/**
 * TanStack Query hooks for referrals + wallet (S9-11).
 *
 * Three flows here, all hung off a patient_id:
 *   useReferralCode(patient_id)      idempotent code minting
 *   usePatientWallet(patient_id)     wallet balance + recent ledger
 *   useApplyReferrerCode()           mutation — attaches code at registration
 *   useRedeemWallet()                mutation — POS debit
 *   useManualWalletCredit()          mutation — admin grant
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import api from '@/lib/axios'

// ── Types (mirror backend Pydantic schemas) ─────────────────────────────────

export type WalletLedgerKind =
  | 'CREDIT_REFERRAL'
  | 'CREDIT_MANUAL'
  | 'DEBIT_REDEEM'
  | 'DEBIT_EXPIRY'
  | 'DEBIT_REVERSAL'

export interface WalletLedgerEntry {
  id:            string
  kind:          WalletLedgerKind
  amount:        string
  balance_after: string
  note:          string | null
  invoice_id:    string | null
  created_at:    string
}

export interface PatientWalletView {
  patient_id:      string
  balance:         string
  lifetime_credit: string
  recent_entries:  WalletLedgerEntry[]
}

export interface ReferralCodeView {
  patient_id:    string
  referral_code: string
}

export interface ApplyReferrerResult {
  event_id:      string
  referrer_id:   string
  referee_id:    string
  status:        'PENDING' | 'CREDITED' | 'VOID'
  credit_amount: string
}

export interface RedeemWalletResult {
  ledger_id:     string
  amount:        string
  balance_after: string
}

// ── Query keys ──────────────────────────────────────────────────────────────

export const referralKeys = {
  code:   (id: string) => ['referral-code', id] as const,
  wallet: (id: string) => ['patient-wallet', id] as const,
}

// ── Reads ───────────────────────────────────────────────────────────────────

export function useReferralCode(patientId: string | undefined) {
  return useQuery({
    queryKey: patientId ? referralKeys.code(patientId) : ['referral-code', 'disabled'],
    queryFn:  async () => {
      const { data } = await api.get<ReferralCodeView>(
        `/patients/${patientId}/referral-code`,
      )
      return data
    },
    enabled:  !!patientId,
    staleTime: 60_000,    // codes don't change; 1-min refetch is plenty
  })
}

export function usePatientWallet(patientId: string | undefined) {
  return useQuery({
    queryKey: patientId ? referralKeys.wallet(patientId) : ['patient-wallet', 'disabled'],
    queryFn:  async () => {
      const { data } = await api.get<PatientWalletView>(
        `/patients/${patientId}/wallet`,
      )
      return data
    },
    enabled:  !!patientId,
    // Wallet changes when ledger entries are added — keep slightly fresh
    staleTime: 15_000,
  })
}

// ── Mutations ───────────────────────────────────────────────────────────────

export function useApplyReferrerCode(patientId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (code: string) => {
      const { data } = await api.post<ApplyReferrerResult>(
        `/patients/${patientId}/apply-referrer`,
        { code },
      )
      return data
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: referralKeys.wallet(patientId) })
    },
  })
}

export function useRedeemWallet(patientId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (input: {
      amount: number
      invoice_id?: string
      note?: string
    }) => {
      const { data } = await api.post<RedeemWalletResult>(
        `/patients/${patientId}/wallet/redeem`,
        input,
      )
      return data
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: referralKeys.wallet(patientId) })
    },
  })
}

export function useManualWalletCredit(patientId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (input: { amount: number; note: string }) => {
      const { data } = await api.post<WalletLedgerEntry>(
        `/admin/wallets/${patientId}/credit`,
        input,
      )
      return data
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: referralKeys.wallet(patientId) })
    },
  })
}
