/**
 * PatientWalletCard — Step 9
 * Reusable compact wallet summary for a patient.
 * Used on: PatientDetailPage, BookingDrawer, POS screen.
 * Shows active packages (sessions remaining), active membership, gift card balance.
 */
import { useQuery } from '@tanstack/react-query'
import { Package, CreditCard, Gift, AlertCircle } from 'lucide-react'
import axios from '@/lib/axios'
import { format, parseISO } from 'date-fns'
import { cn } from '@/lib/utils'

interface WalletPackageItem {
  patient_package_id: string; package_name: string; category: string
  sessions_remaining: number; sessions_total: number; expiry_date: string; status: string
}
interface WalletMembershipItem {
  patient_membership_id: string; tier_name: string; billing_cycle: string
  discount_pct: number; free_consultations: number; consultations_used: number
  end_date: string; status: string
}
interface WalletGiftCardItem {
  gift_card_id: string; code: string; balance: number; expiry_date?: string
}
interface PatientWallet {
  patient_id: string; patient_name: string
  packages: WalletPackageItem[]
  active_membership: WalletMembershipItem | null
  gift_cards: WalletGiftCardItem[]
  total_gift_balance: number
}

const CATEGORY_COLOR: Record<string, string> = {
  SKIN:      'bg-pink-100 text-pink-800',
  HAIR:      'bg-purple-100 text-purple-800',
  DENTAL:    'bg-blue-100 text-blue-800',
  AESTHETIC: 'bg-amber-100 text-amber-800',
  WELLNESS:  'bg-green-100 text-green-800',
}

interface Props {
  patientId: string
  compact?:  boolean   // true = one-liner mode for drawers/POS
}

export function PatientWalletCard({ patientId, compact = false }: Props) {
  const { data: wallet, isLoading, isError } = useQuery<PatientWallet>({
    queryKey: ['patient-wallet', patientId],
    queryFn: () => axios.get(`/wallet/patient/${patientId}`).then(r => r.data),
    enabled: !!patientId,
    staleTime: 30_000,
  })

  if (isLoading) return (
    <div className="h-10 rounded-lg bg-muted animate-pulse" />
  )

  if (isError || !wallet) return null

  const hasAnything =
    wallet.packages.length > 0 ||
    wallet.active_membership ||
    wallet.total_gift_balance > 0

  if (!hasAnything) {
    if (compact) return null
    return (
      <div className="rounded-lg border border-dashed p-3 text-xs text-muted-foreground text-center">
        No active packages, memberships, or gift cards
      </div>
    )
  }

  if (compact) {
    // Compact mode: single row of badges
    return (
      <div className="flex flex-wrap gap-1.5">
        {wallet.packages.map(p => (
          <span key={p.patient_package_id}
            className={cn("inline-flex items-center gap-1 text-[10px] font-medium px-2 py-0.5 rounded-full",
              CATEGORY_COLOR[p.category] ?? 'bg-slate-100 text-slate-700')}>
            <Package className="h-2.5 w-2.5" />
            {p.package_name} · {p.sessions_remaining} left
          </span>
        ))}
        {wallet.active_membership && (
          <span className="inline-flex items-center gap-1 text-[10px] font-medium px-2 py-0.5 rounded-full bg-indigo-100 text-indigo-800">
            <CreditCard className="h-2.5 w-2.5" />
            {wallet.active_membership.tier_name} · {wallet.active_membership.discount_pct}% off
          </span>
        )}
        {wallet.total_gift_balance > 0 && (
          <span className="inline-flex items-center gap-1 text-[10px] font-medium px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800">
            <Gift className="h-2.5 w-2.5" />
            ₹{Number(wallet.total_gift_balance).toLocaleString()} GC
          </span>
        )}
      </div>
    )
  }

  // Full card mode
  return (
    <div className="rounded-lg border bg-gradient-to-br from-teal-50/50 to-white space-y-3 p-4">
      <h4 className="text-xs font-semibold text-teal-800 uppercase tracking-wide">Wallet</h4>

      {/* Packages */}
      {wallet.packages.length > 0 && (
        <div className="space-y-1.5">
          <div className="text-[10px] text-muted-foreground uppercase tracking-wide flex items-center gap-1">
            <Package className="h-3 w-3" /> Packages
          </div>
          {wallet.packages.map(p => {
            const pct = Math.round((p.sessions_remaining / p.sessions_total) * 100)
            const isLow = pct <= 25
            return (
              <div key={p.patient_package_id} className="flex items-center gap-2">
                <span className={cn("text-[10px] font-medium px-1.5 py-0.5 rounded-full shrink-0",
                  CATEGORY_COLOR[p.category] ?? 'bg-slate-100 text-slate-700')}>
                  {p.category}
                </span>
                <div className="flex-1 min-w-0">
                  <div className="text-xs font-medium truncate">{p.package_name}</div>
                  <div className="flex items-center gap-1.5 mt-0.5">
                    <div className="flex-1 h-1.5 bg-gray-200 rounded-full overflow-hidden">
                      <div className={cn("h-full rounded-full", isLow ? 'bg-amber-500' : 'bg-teal-500')}
                        style={{ width: `${pct}%` }} />
                    </div>
                    <span className={cn("text-[10px] font-medium", isLow ? 'text-amber-700' : 'text-teal-700')}>
                      {p.sessions_remaining}/{p.sessions_total}
                    </span>
                  </div>
                </div>
                {isLow && <AlertCircle className="h-3 w-3 text-amber-500 shrink-0" />}
              </div>
            )
          })}
        </div>
      )}

      {/* Membership */}
      {wallet.active_membership && (
        <div className="rounded-lg bg-indigo-50 border border-indigo-100 px-3 py-2">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-1.5">
              <CreditCard className="h-3.5 w-3.5 text-indigo-600" />
              <span className="text-xs font-medium text-indigo-800">
                {wallet.active_membership.tier_name}
              </span>
            </div>
            <span className="text-[10px] text-indigo-600">
              {wallet.active_membership.discount_pct}% off all services
            </span>
          </div>
          <div className="text-[10px] text-indigo-500 mt-0.5">
            Valid until {format(parseISO(wallet.active_membership.end_date), 'dd MMM yyyy')}
            {wallet.active_membership.free_consultations > 0 && (
              <> · {wallet.active_membership.free_consultations - wallet.active_membership.consultations_used} free consults left</>
            )}
          </div>
        </div>
      )}

      {/* Gift cards */}
      {wallet.total_gift_balance > 0 && (
        <div className="rounded-lg bg-emerald-50 border border-emerald-100 px-3 py-2">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-1.5">
              <Gift className="h-3.5 w-3.5 text-emerald-600" />
              <span className="text-xs font-medium text-emerald-800">Gift Cards</span>
            </div>
            <span className="text-sm font-bold text-emerald-700">
              ₹{Number(wallet.total_gift_balance).toLocaleString()}
            </span>
          </div>
          {wallet.gift_cards.map(gc => (
            <div key={gc.gift_card_id} className="text-[10px] text-emerald-600 mt-0.5">
              {gc.code} · ₹{Number(gc.balance).toLocaleString()}
              {gc.expiry_date && ` · exp ${format(parseISO(gc.expiry_date), 'dd MMM yy')}`}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
