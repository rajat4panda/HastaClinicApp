/**
 * HASTA — Wallet & Revenue · Editorial Wellness
 *
 * Three tabs:
 *   Memberships  — Tier catalogue + patient enrollment grid
 *   Gift cards   — Search, lookup detail, issuance, list
 *   Promo codes  — Code management with usage + expiry
 *
 * Hooks preserved verbatim:
 *   GET  /wallet/membership-tiers
 *   GET  /wallet/memberships
 *   GET  /wallet/gift-cards
 *   GET  /wallet/gift-cards/:code
 *   GET  /wallet/promo-codes
 *   POST /wallet/membership-tiers
 *   POST /wallet/memberships
 *   PATCH /wallet/memberships/:id/cancel
 *   POST /wallet/gift-cards
 *   POST /wallet/promo-codes
 *   PATCH /wallet/promo-codes/:id/deactivate
 */
import { useState } from 'react'
import { format, parseISO, isValid } from 'date-fns'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import {
  CreditCard, Gift, Tag, Plus, Search, Loader2, Wallet,
} from 'lucide-react'
import axios from '@/lib/axios'
import {
  Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle,
} from '@/components/ui/dialog'
import { useCurrentUser } from '@/hooks/useCurrentUser'
import { cn } from '@/lib/utils'
import { toast } from '@/hooks/use-toast'

// ── Types (unchanged) ────────────────────────────────────────────────────────

interface MembershipTier {
  id: string; name: string; billing_cycle: string
  price: number; gst_rate: number; discount_pct: number
  free_consultations: number; perks: string[]; is_active: boolean
  description?: string
}
interface PatientMembership {
  id: string; patient_id: string; patient_name: string
  tier_id: string; tier_name: string; billing_cycle: string
  discount_pct: number; free_consultations: number; consultations_used: number
  start_date: string; end_date: string; status: string; auto_renew: boolean
}
interface GiftCard {
  id: string; code: string; initial_amount: number; balance: number
  issued_to_patient_id?: string; issued_to_name?: string
  expiry_date?: string; is_active: boolean
  transactions: { id: string; transaction_type: string; amount: number; balance_after: number; created_at: string }[]
}
interface PromoCode {
  id: string; code: string; description?: string
  discount_type: string; discount_value: number
  usage_limit?: number; usage_count: number
  valid_until?: string; is_active: boolean; applicable_to: string
}

// ── Tint helpers ─────────────────────────────────────────────────────────────

function membershipStatusTint(status: string): { bg: string; text: string; border: string; dot: string } {
  switch (status) {
    case 'ACTIVE':
      return { bg: 'var(--mon-100)',   text: 'var(--mon-800)',    border: 'var(--mon-200)',   dot: 'var(--mon-600)' }
    case 'EXPIRED':
      return { bg: 'var(--linen-200)', text: 'var(--ink-600)',    border: 'var(--linen-400)', dot: 'var(--ink-400)' }
    case 'CANCELLED':
      return { bg: 'var(--kumkum-50)', text: 'var(--kumkum-700)', border: 'var(--kumkum-100)', dot: 'var(--kumkum-500)' }
    default:
      return { bg: 'var(--linen-200)', text: 'var(--ink-700)',    border: 'var(--linen-400)', dot: 'var(--ink-400)' }
  }
}

function activeTint(active: boolean, hasBalance = true): { bg: string; text: string; border: string; dot: string } {
  return active && hasBalance
    ? { bg: 'var(--mon-100)',   text: 'var(--mon-800)',  border: 'var(--mon-200)',   dot: 'var(--mon-600)' }
    : { bg: 'var(--linen-200)', text: 'var(--ink-500)',  border: 'var(--linen-400)', dot: 'var(--ink-400)' }
}

function fmtRupees(n: number): string {
  return `₹${Number(n).toLocaleString('en-IN', { minimumFractionDigits: 0, maximumFractionDigits: 2 })}`
}

function safeFormat(value: string | undefined, pattern: string): string {
  if (!value) return '—'
  const d = parseISO(value)
  return isValid(d) ? format(d, pattern) : '—'
}

// ── Data hooks (unchanged) ───────────────────────────────────────────────────

const useWallet = () => {
  const tiers       = useQuery<MembershipTier[]>({
    queryKey: ['wallet-tiers'],
    queryFn: () => axios.get('/wallet/membership-tiers').then(r => r.data),
  })
  const memberships = useQuery<PatientMembership[]>({
    queryKey: ['wallet-memberships'],
    queryFn: () => axios.get('/wallet/memberships').then(r => r.data),
  })
  const giftCards = useQuery<GiftCard[]>({
    queryKey: ['wallet-gift-cards'],
    queryFn: () => axios.get('/wallet/gift-cards').then(r => r.data),
  })
  const promoCodes = useQuery<PromoCode[]>({
    queryKey: ['wallet-promo-codes'],
    queryFn: () => axios.get('/wallet/promo-codes').then(r => r.data),
  })
  return { tiers, memberships, giftCards, promoCodes }
}

// ═══════════════════════════════════════════════════════════════════════════
//  Page
// ═══════════════════════════════════════════════════════════════════════════

type TabKey = 'memberships' | 'gift-cards' | 'promos'

export default function WalletPage() {
  const { user } = useCurrentUser()
  const isAdmin = ['SUPER_ADMIN', 'BRANCH_MGR'].includes(user?.role ?? '')
  const qc = useQueryClient()
  const { tiers, memberships, giftCards, promoCodes } = useWallet()

  const [tab, setTab] = useState<TabKey>('memberships')

  // Gift card lookup
  const [gcCode, setGcCode] = useState('')
  const [lookedUpGC, setLookedUpGC] = useState<GiftCard | null>(null)
  const [gcLookupLoading, setGcLookupLoading] = useState(false)

  // Dialogs
  const [tierDialog, setTierDialog] = useState(false)
  const [tierForm, setTierForm] = useState({
    name: '', billing_cycle: 'MONTHLY',
    price: '', discount_pct: '0', free_consultations: '0', description: '',
  })

  const [memberDialog, setMemberDialog] = useState(false)
  const [memberForm, setMemberForm] = useState({
    patient_id: '', tier_id: '',
    start_date: format(new Date(), 'yyyy-MM-dd'), auto_renew: false,
  })

  const [gcDialog, setGcDialog] = useState(false)
  const [gcForm, setGcForm] = useState({
    amount: '', issued_to_patient_id: '', expiry_date: '', notes: '',
  })

  const [promoDialog, setPromoDialog] = useState(false)
  const [promoForm, setPromoForm] = useState({
    code: '', discount_type: 'PCT', discount_value: '',
    valid_until: '', usage_limit: '', description: '',
  })

  // Mutations (unchanged)
  const createTier = useMutation({
    mutationFn: () => axios.post('/wallet/membership-tiers', {
      ...tierForm,
      price: Number(tierForm.price),
      discount_pct: Number(tierForm.discount_pct),
      free_consultations: Number(tierForm.free_consultations),
      gst_rate: 18, perks: [],
    }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['wallet-tiers'] })
      setTierDialog(false)
      setTierForm({ name: '', billing_cycle: 'MONTHLY', price: '', discount_pct: '0', free_consultations: '0', description: '' })
      toast({ title: 'Tier created' })
    },
  })

  const enrolMember = useMutation({
    mutationFn: () => axios.post('/wallet/memberships', memberForm),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['wallet-memberships'] })
      setMemberDialog(false)
      setMemberForm({ patient_id: '', tier_id: '', start_date: format(new Date(), 'yyyy-MM-dd'), auto_renew: false })
      toast({ title: 'Membership enrolled' })
    },
  })

  const cancelMembership = useMutation({
    mutationFn: (id: string) => axios.patch(`/wallet/memberships/${id}/cancel`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['wallet-memberships'] })
      toast({ title: 'Membership cancelled' })
    },
  })

  const issueGC = useMutation({
    mutationFn: () => axios.post('/wallet/gift-cards', {
      amount: Number(gcForm.amount),
      issued_to_patient_id: gcForm.issued_to_patient_id || undefined,
      expiry_date: gcForm.expiry_date || undefined,
      notes: gcForm.notes || undefined,
    }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['wallet-gift-cards'] })
      setGcDialog(false)
      setGcForm({ amount: '', issued_to_patient_id: '', expiry_date: '', notes: '' })
      toast({ title: 'Gift card issued' })
    },
  })

  const createPromo = useMutation({
    mutationFn: () => axios.post('/wallet/promo-codes', {
      ...promoForm,
      code: promoForm.code.toUpperCase(),
      discount_value: Number(promoForm.discount_value),
      usage_limit: promoForm.usage_limit ? Number(promoForm.usage_limit) : undefined,
      valid_until: promoForm.valid_until || undefined,
      applicable_to: 'ALL',
    }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['wallet-promo-codes'] })
      setPromoDialog(false)
      setPromoForm({ code: '', discount_type: 'PCT', discount_value: '', valid_until: '', usage_limit: '', description: '' })
      toast({ title: 'Promo code created' })
    },
  })

  const deactivatePromo = useMutation({
    mutationFn: (id: string) => axios.patch(`/wallet/promo-codes/${id}/deactivate`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['wallet-promo-codes'] }),
  })

  async function lookupGC() {
    if (!gcCode.trim()) return
    setGcLookupLoading(true)
    try {
      const r = await axios.get(`/wallet/gift-cards/${gcCode.trim().toUpperCase()}`)
      setLookedUpGC(r.data)
    } catch {
      toast({ title: 'Gift card not found', variant: 'destructive' })
      setLookedUpGC(null)
    } finally {
      setGcLookupLoading(false)
    }
  }

  // KPIs
  const activeMemberships = (memberships.data ?? []).filter(m => m.status === 'ACTIVE').length
  const giftCardLiability = (giftCards.data ?? []).reduce((s, g) => s + (g.is_active ? Number(g.balance) : 0), 0)
  const activePromos      = (promoCodes.data ?? []).filter(p => p.is_active).length

  return (
    <div className="page-fade min-h-full" style={{ background: 'var(--linen-50)' }}>
      <div className="max-w-[1500px] mx-auto px-6 lg:px-8 py-6 lg:py-8 space-y-6">
        {/* ── Header ──────────────────────────────────────────────────────── */}
        <header>
          <h1
            style={{
              fontFamily: 'var(--font-display)',
              fontSize: '32px',
              fontWeight: 400,
              color: 'var(--ink-900)',
              letterSpacing: '-0.02em',
              lineHeight: 1.1,
            }}
          >
            Wallet &amp; revenue
          </h1>
          <p
            className="mt-1.5"
            style={{ fontSize: '13.5px', color: 'var(--ink-500)', letterSpacing: '-0.005em' }}
          >
            Membership tiers · gift cards · promo codes — the recurring revenue surface.
          </p>
        </header>

        {/* ── KPI strip ───────────────────────────────────────────────────── */}
        <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
          <Kpi label="Active memberships"    value={String(activeMemberships)} icon={<CreditCard size={14} />} tone="mon" />
          <Kpi label="Gift card liability"   value={fmtRupees(giftCardLiability)} icon={<Gift size={14} />} tone="gold" mono />
          <Kpi label="Active promo codes"    value={String(activePromos)} icon={<Tag size={14} />} tone="kumkum" />
        </div>

        {/* ── Tab bar ─────────────────────────────────────────────────────── */}
        <TabBar value={tab} onChange={setTab} />

        {/* ── Memberships tab ─────────────────────────────────────────────── */}
        {tab === 'memberships' && (
          <div className="space-y-5">
            {/* Tiers */}
            <section
              className="rounded-2xl overflow-hidden"
              style={{
                background: 'white',
                border: '1px solid var(--linen-300)',
                boxShadow: 'var(--shadow-sm)',
              }}
            >
              <div
                className="px-5 py-3.5 flex items-center justify-between gap-3 flex-wrap"
                style={{ borderBottom: '1px solid var(--linen-200)' }}
              >
                <div>
                  <h2
                    style={{
                      fontFamily: 'var(--font-display)',
                      fontSize: '17px',
                      fontWeight: 400,
                      color: 'var(--ink-900)',
                      letterSpacing: '-0.015em',
                    }}
                  >
                    Membership tiers
                  </h2>
                  <p className="mt-0.5" style={{ fontSize: '11.5px', color: 'var(--ink-400)' }}>
                    Price bands, discount %, and free consultation allowance.
                  </p>
                </div>
                {isAdmin && (
                  <PrimaryBtn onClick={() => setTierDialog(true)} icon={<Plus size={13} />}>
                    New tier
                  </PrimaryBtn>
                )}
              </div>

              <div className="p-5">
                {(tiers.data ?? []).length === 0 ? (
                  <p className="text-center py-8" style={{ fontSize: '12.5px', color: 'var(--ink-400)', fontStyle: 'italic' }}>
                    No tiers yet.
                  </p>
                ) : (
                  <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                    {(tiers.data ?? []).map(t => (
                      <TierCard key={t.id} tier={t} />
                    ))}
                  </div>
                )}
              </div>
            </section>

            {/* Patient enrollments */}
            <section
              className="rounded-2xl overflow-hidden"
              style={{
                background: 'white',
                border: '1px solid var(--linen-300)',
                boxShadow: 'var(--shadow-sm)',
              }}
            >
              <div
                className="px-5 py-3.5 flex items-center justify-between gap-3 flex-wrap"
                style={{ borderBottom: '1px solid var(--linen-200)' }}
              >
                <div>
                  <h2
                    style={{
                      fontFamily: 'var(--font-display)',
                      fontSize: '17px',
                      fontWeight: 400,
                      color: 'var(--ink-900)',
                      letterSpacing: '-0.015em',
                    }}
                  >
                    Patient enrollments
                  </h2>
                  <p className="mt-0.5" style={{ fontSize: '11.5px', color: 'var(--ink-400)' }}>
                    Each enrollment defines a patient's discount band and consultation allowance.
                  </p>
                </div>
                <GhostBtn onClick={() => setMemberDialog(true)} icon={<Plus size={13} />}>
                  Enrol patient
                </GhostBtn>
              </div>

              <WarmTable
                headers={['Patient', 'Tier', 'Period', 'Status', 'Consults', isAdmin ? '' : null].filter(c => c !== null) as string[]}
                cols={isAdmin
                  ? 'grid-cols-[minmax(180px,1.5fr)_minmax(130px,1fr)_180px_130px_130px_110px]'
                  : 'grid-cols-[minmax(180px,1.5fr)_minmax(130px,1fr)_180px_130px_130px]'}
                aligns={isAdmin
                  ? ['left', 'left', 'left', 'left', 'left', 'right']
                  : ['left', 'left', 'left', 'left', 'left']}
                loading={memberships.isLoading}
                empty={!memberships.isLoading && !memberships.data?.length}
                emptyLabel="No patients enrolled in any tier yet."
              >
                {(memberships.data ?? []).map(m => {
                  const tint = membershipStatusTint(m.status)
                  return (
                    <WarmRow
                      key={m.id}
                      cols={isAdmin
                        ? 'grid-cols-[minmax(180px,1.5fr)_minmax(130px,1fr)_180px_130px_130px_110px]'
                        : 'grid-cols-[minmax(180px,1.5fr)_minmax(130px,1fr)_180px_130px_130px]'}
                    >
                      <span
                        className="truncate"
                        style={{
                          fontSize: '13px',
                          fontWeight: 500,
                          color: 'var(--ink-900)',
                          letterSpacing: '-0.005em',
                        }}
                      >
                        {m.patient_name}
                      </span>
                      <span
                        className="truncate"
                        style={{
                          fontSize: '12.5px',
                          color: 'var(--ink-700)',
                          letterSpacing: '-0.005em',
                        }}
                      >
                        {m.tier_name}
                      </span>
                      <span
                        style={{
                          fontFamily: 'var(--font-mono)',
                          fontSize: '11.5px',
                          color: 'var(--ink-500)',
                          letterSpacing: '0.02em',
                        }}
                      >
                        {safeFormat(m.start_date, 'd MMM yy')} → {safeFormat(m.end_date, 'd MMM yy')}
                      </span>
                      <Pill label={m.status} {...tint} />
                      <span
                        style={{
                          fontFamily: 'var(--font-mono)',
                          fontSize: '12px',
                          color: 'var(--ink-700)',
                          letterSpacing: '0.02em',
                        }}
                      >
                        {m.consultations_used} / {m.free_consultations}
                      </span>
                      {isAdmin && (
                        <div className="text-right">
                          {m.status === 'ACTIVE' && (
                            <button
                              onClick={() => cancelMembership.mutate(m.id)}
                              className="inline-flex items-center rounded-full px-2.5 py-1 text-[11px] transition-colors duration-decisive"
                              style={{
                                background: 'transparent',
                                color: 'var(--kumkum-600)',
                                fontWeight: 500,
                                letterSpacing: '-0.005em',
                              }}
                              onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--kumkum-50)' }}
                              onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent' }}
                            >
                              Cancel
                            </button>
                          )}
                        </div>
                      )}
                    </WarmRow>
                  )
                })}
              </WarmTable>
            </section>
          </div>
        )}

        {/* ── Gift cards tab ──────────────────────────────────────────────── */}
        {tab === 'gift-cards' && (
          <div className="space-y-4">
            {/* Search + issue */}
            <div className="flex items-center gap-3 flex-wrap">
              <div className="relative flex-1 min-w-[240px] max-w-md">
                <Search
                  size={14}
                  className="absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                  style={{ color: 'var(--ink-400)' }}
                />
                <input
                  value={gcCode}
                  onChange={(e) => setGcCode(e.target.value)}
                  placeholder="Search code, e.g. GC-A3X9-K7MQ"
                  onKeyDown={(e) => e.key === 'Enter' && lookupGC()}
                  className="w-full rounded-full pl-9 pr-4 py-2 text-[12.5px] transition-shadow duration-considered"
                  style={{
                    background: 'white',
                    border: '1px solid var(--linen-300)',
                    color: 'var(--ink-900)',
                    fontFamily: 'var(--font-mono)',
                    letterSpacing: '0.02em',
                    boxShadow: 'var(--shadow-xs)',
                  }}
                  onFocus={focusRing}
                  onBlur={blurRing}
                />
              </div>
              <button
                onClick={lookupGC}
                disabled={gcLookupLoading}
                className="inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-[12.5px] transition-colors duration-decisive disabled:opacity-50"
                style={{
                  background: 'white',
                  border: '1px solid var(--linen-300)',
                  color: 'var(--ink-700)',
                  fontWeight: 500,
                  letterSpacing: '-0.005em',
                }}
                onMouseEnter={(e) => { if (!gcLookupLoading) e.currentTarget.style.background = 'var(--linen-100)' }}
                onMouseLeave={(e) => { e.currentTarget.style.background = 'white' }}
              >
                {gcLookupLoading ? <Loader2 size={12} className="animate-spin" /> : <Search size={12} />}
                Lookup
              </button>
              <PrimaryBtn
                onClick={() => setGcDialog(true)}
                icon={<Plus size={13} />}
                className="ml-auto"
              >
                Issue gift card
              </PrimaryBtn>
            </div>

            {/* Lookup result */}
            {lookedUpGC && (
              <section
                className="rounded-2xl overflow-hidden"
                style={{
                  background: 'linear-gradient(135deg, var(--gold-100), #F1EDE4)',
                  border: '1px solid var(--gold-300)',
                  boxShadow: 'var(--shadow-sm)',
                }}
              >
                <div className="px-5 py-4 flex items-start justify-between gap-4 flex-wrap">
                  <div className="min-w-0">
                    <p
                      className="truncate"
                      style={{
                        fontFamily: 'var(--font-mono)',
                        fontSize: '18px',
                        fontWeight: 600,
                        color: 'var(--gold-800)',
                        letterSpacing: '0.04em',
                      }}
                    >
                      {lookedUpGC.code}
                    </p>
                    <p
                      className="mt-1.5"
                      style={{ fontSize: '11.5px', color: 'var(--gold-800)' }}
                    >
                      Issued to: <span style={{ fontWeight: 500 }}>{lookedUpGC.issued_to_name ?? 'Anyone'}</span>
                      {lookedUpGC.expiry_date && (
                        <>
                          <span style={{ color: 'var(--ink-400)' }}> · </span>
                          Expires <span style={{ fontFamily: 'var(--font-mono)' }}>{safeFormat(lookedUpGC.expiry_date, 'd MMM yyyy')}</span>
                        </>
                      )}
                    </p>
                  </div>
                  <div className="text-right shrink-0">
                    <p
                      style={{
                        fontFamily: 'var(--font-display)',
                        fontSize: '28px',
                        fontWeight: 400,
                        color: 'var(--gold-800)',
                        letterSpacing: '-0.02em',
                        lineHeight: 1,
                      }}
                    >
                      {fmtRupees(lookedUpGC.balance)}
                    </p>
                    <p
                      className="mt-0.5"
                      style={{ fontSize: '10.5px', color: 'var(--ink-500)' }}
                    >
                      of {fmtRupees(lookedUpGC.initial_amount)} initial
                    </p>
                  </div>
                </div>
              </section>
            )}

            {/* List */}
            <WarmTable
              headers={['Code', 'Issued to', 'Balance', 'Expiry', 'Status']}
              cols="grid-cols-[170px_minmax(160px,1.3fr)_200px_130px_110px]"
              aligns={['left', 'left', 'left', 'left', 'left']}
              loading={giftCards.isLoading}
              empty={!giftCards.isLoading && !giftCards.data?.length}
              emptyLabel="No gift cards issued yet."
            >
              {(giftCards.data ?? []).map(gc => {
                const active = gc.is_active && Number(gc.balance) > 0
                const tint   = activeTint(gc.is_active, Number(gc.balance) > 0)
                return (
                  <WarmRow
                    key={gc.id}
                    cols="grid-cols-[170px_minmax(160px,1.3fr)_200px_130px_110px]"
                    onClick={() => { setGcCode(gc.code); setLookedUpGC(gc) }}
                    clickable
                  >
                    <span
                      style={{
                        fontFamily: 'var(--font-mono)',
                        fontSize: '11.5px',
                        fontWeight: 500,
                        color: 'var(--ink-800)',
                        letterSpacing: '0.02em',
                      }}
                    >
                      {gc.code}
                    </span>
                    <span
                      className="truncate"
                      style={{
                        fontSize: '12.5px',
                        color: gc.issued_to_name ? 'var(--ink-800)' : 'var(--ink-400)',
                        letterSpacing: '-0.005em',
                      }}
                    >
                      {gc.issued_to_name ?? '—'}
                    </span>
                    <div className="flex items-baseline gap-1.5">
                      <span
                        style={{
                          fontFamily: 'var(--font-mono)',
                          fontSize: '13px',
                          fontWeight: 600,
                          color: active ? 'var(--mon-700)' : 'var(--ink-400)',
                          letterSpacing: '0.02em',
                        }}
                      >
                        {fmtRupees(gc.balance)}
                      </span>
                      <span
                        style={{
                          fontSize: '10.5px',
                          color: 'var(--ink-400)',
                        }}
                      >
                        / {fmtRupees(gc.initial_amount)}
                      </span>
                    </div>
                    <span
                      style={{
                        fontFamily: 'var(--font-mono)',
                        fontSize: '11.5px',
                        color: 'var(--ink-500)',
                        letterSpacing: '0.02em',
                      }}
                    >
                      {safeFormat(gc.expiry_date, 'd MMM yyyy')}
                    </span>
                    <Pill label={active ? 'Active' : 'Inactive'} {...tint} />
                  </WarmRow>
                )
              })}
            </WarmTable>
          </div>
        )}

        {/* ── Promo codes tab ─────────────────────────────────────────────── */}
        {tab === 'promos' && (
          <div className="space-y-4">
            <div className="flex justify-end">
              {isAdmin && (
                <PrimaryBtn onClick={() => setPromoDialog(true)} icon={<Plus size={13} />}>
                  Create code
                </PrimaryBtn>
              )}
            </div>

            <WarmTable
              headers={['Code', 'Discount', 'Usage', 'Valid until', 'Status', isAdmin ? '' : null].filter(c => c !== null) as string[]}
              cols={isAdmin
                ? 'grid-cols-[minmax(180px,1.2fr)_130px_130px_140px_110px_110px]'
                : 'grid-cols-[minmax(180px,1.2fr)_130px_130px_140px_110px]'}
              aligns={isAdmin
                ? ['left', 'left', 'left', 'left', 'left', 'right']
                : ['left', 'left', 'left', 'left', 'left']}
              loading={promoCodes.isLoading}
              empty={!promoCodes.isLoading && !promoCodes.data?.length}
              emptyLabel="No promo codes yet."
            >
              {(promoCodes.data ?? []).map(p => {
                const tint = activeTint(p.is_active)
                return (
                  <WarmRow
                    key={p.id}
                    cols={isAdmin
                      ? 'grid-cols-[minmax(180px,1.2fr)_130px_130px_140px_110px_110px]'
                      : 'grid-cols-[minmax(180px,1.2fr)_130px_130px_140px_110px]'}
                  >
                    <div className="min-w-0">
                      <p
                        style={{
                          fontFamily: 'var(--font-mono)',
                          fontSize: '13px',
                          fontWeight: 600,
                          color: 'var(--ink-900)',
                          letterSpacing: '0.04em',
                        }}
                      >
                        {p.code}
                      </p>
                      {p.description && (
                        <p
                          className="truncate mt-0.5"
                          style={{
                            fontSize: '11px',
                            color: 'var(--ink-500)',
                            letterSpacing: '-0.005em',
                          }}
                        >
                          {p.description}
                        </p>
                      )}
                    </div>
                    <span
                      style={{
                        fontFamily: 'var(--font-mono)',
                        fontSize: '12.5px',
                        fontWeight: 500,
                        color: 'var(--ink-900)',
                        letterSpacing: '0.02em',
                      }}
                    >
                      {p.discount_type === 'PCT'
                        ? `${p.discount_value}% off`
                        : `${fmtRupees(p.discount_value)} off`}
                    </span>
                    <span
                      style={{
                        fontFamily: 'var(--font-mono)',
                        fontSize: '11.5px',
                        color: 'var(--ink-600)',
                        letterSpacing: '0.02em',
                      }}
                    >
                      {p.usage_count}{p.usage_limit ? ` / ${p.usage_limit}` : ''}
                    </span>
                    <span
                      style={{
                        fontFamily: 'var(--font-mono)',
                        fontSize: '11.5px',
                        color: 'var(--ink-500)',
                        letterSpacing: '0.02em',
                      }}
                    >
                      {safeFormat(p.valid_until, 'd MMM yyyy')}
                    </span>
                    <Pill label={p.is_active ? 'Active' : 'Inactive'} {...tint} />
                    {isAdmin && (
                      <div className="text-right">
                        {p.is_active && (
                          <button
                            onClick={() => deactivatePromo.mutate(p.id)}
                            className="inline-flex items-center rounded-full px-2.5 py-1 text-[11px] transition-colors duration-decisive"
                            style={{
                              background: 'transparent',
                              color: 'var(--kumkum-600)',
                              fontWeight: 500,
                              letterSpacing: '-0.005em',
                            }}
                            onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--kumkum-50)' }}
                            onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent' }}
                          >
                            Deactivate
                          </button>
                        )}
                      </div>
                    )}
                  </WarmRow>
                )
              })}
            </WarmTable>
          </div>
        )}
      </div>

      {/* ── Dialogs ─────────────────────────────────────────────────────── */}
      <TierDialog
        open={tierDialog}
        onClose={() => setTierDialog(false)}
        form={tierForm}
        setForm={setTierForm}
        onSubmit={() => createTier.mutate()}
        pending={createTier.isPending}
      />
      <MemberDialog
        open={memberDialog}
        onClose={() => setMemberDialog(false)}
        form={memberForm}
        setForm={setMemberForm}
        tiers={tiers.data ?? []}
        onSubmit={() => enrolMember.mutate()}
        pending={enrolMember.isPending}
      />
      <GcDialog
        open={gcDialog}
        onClose={() => setGcDialog(false)}
        form={gcForm}
        setForm={setGcForm}
        onSubmit={() => issueGC.mutate()}
        pending={issueGC.isPending}
      />
      <PromoDialog
        open={promoDialog}
        onClose={() => setPromoDialog(false)}
        form={promoForm}
        setForm={setPromoForm}
        onSubmit={() => createPromo.mutate()}
        pending={createPromo.isPending}
      />
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  KPI
// ═══════════════════════════════════════════════════════════════════════════

function Kpi({
  label, value, icon, tone, mono,
}: {
  label: string
  value: string
  icon: React.ReactNode
  tone: 'mon' | 'gold' | 'kumkum' | 'linen'
  mono?: boolean
}) {
  const palette = {
    mon:    { iconBg: 'var(--mon-100)',    iconFg: 'var(--mon-700)' },
    gold:   { iconBg: 'var(--gold-100)',   iconFg: 'var(--gold-700)' },
    kumkum: { iconBg: 'var(--kumkum-50)',  iconFg: 'var(--kumkum-700)' },
    linen:  { iconBg: 'var(--linen-200)',  iconFg: 'var(--ink-600)' },
  }[tone]

  return (
    <section
      className="rounded-2xl p-4 flex items-center gap-3.5"
      style={{
        background: 'white',
        border: '1px solid var(--linen-300)',
        boxShadow: 'var(--shadow-sm)',
      }}
    >
      <span
        className="shrink-0 w-10 h-10 rounded-full flex items-center justify-center"
        style={{ background: palette.iconBg, color: palette.iconFg }}
      >
        {icon}
      </span>
      <div className="min-w-0">
        <p
          style={{
            fontSize: '10px',
            fontWeight: 600,
            letterSpacing: '0.14em',
            textTransform: 'uppercase',
            color: 'var(--ink-400)',
          }}
        >
          {label}
        </p>
        <p
          className="mt-0.5 truncate"
          style={{
            fontFamily: mono ? 'var(--font-mono)' : 'var(--font-display)',
            fontSize: mono ? '18px' : '24px',
            fontWeight: mono ? 600 : 400,
            color: 'var(--ink-900)',
            letterSpacing: mono ? '0.02em' : '-0.02em',
            lineHeight: 1,
          }}
        >
          {value}
        </p>
      </div>
    </section>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Tab bar
// ═══════════════════════════════════════════════════════════════════════════

function TabBar({
  value, onChange,
}: {
  value: TabKey
  onChange: (k: TabKey) => void
}) {
  const items: { key: TabKey; label: string; icon: React.ReactNode }[] = [
    { key: 'memberships', label: 'Memberships', icon: <CreditCard size={14} /> },
    { key: 'gift-cards',  label: 'Gift cards',  icon: <Gift size={14} /> },
    { key: 'promos',      label: 'Promo codes', icon: <Tag size={14} /> },
  ]

  return (
    <div
      className="inline-flex items-center rounded-full p-1"
      style={{
        background: 'white',
        border: '1px solid var(--linen-300)',
        boxShadow: 'var(--shadow-xs)',
      }}
    >
      {items.map(it => {
        const active = value === it.key
        return (
          <button
            key={it.key}
            onClick={() => onChange(it.key)}
            className="flex items-center gap-2 px-4 py-1.5 rounded-full transition-all duration-considered ease-considered"
            style={{
              fontSize: '12.5px',
              fontWeight: active ? 500 : 450,
              color:      active ? 'var(--linen-50)' : 'var(--ink-500)',
              background: active ? 'var(--ink-900)' : 'transparent',
              letterSpacing: '-0.005em',
            }}
          >
            {it.icon}
            {it.label}
          </button>
        )
      })}
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Tier card
// ═══════════════════════════════════════════════════════════════════════════

function TierCard({ tier }: { tier: MembershipTier }) {
  const cycleLabel =
    tier.billing_cycle === 'MONTHLY' ? 'per month'
    : tier.billing_cycle === 'ANNUAL' ? 'per year'
    : 'one-time'

  return (
    <div
      className="rounded-xl p-4"
      style={{
        background: 'white',
        border: '1px solid var(--linen-300)',
        boxShadow: 'var(--shadow-xs)',
      }}
    >
      <div className="flex items-start justify-between gap-3 mb-3">
        <span
          style={{
            fontFamily: 'var(--font-display)',
            fontSize: '15px',
            fontWeight: 400,
            color: 'var(--ink-900)',
            letterSpacing: '-0.01em',
          }}
        >
          {tier.name}
        </span>
        <span
          className="inline-flex items-center px-1.5 py-0.5 rounded-full shrink-0"
          style={{
            background: tier.is_active ? 'var(--mon-100)' : 'var(--linen-200)',
            color: tier.is_active ? 'var(--mon-800)' : 'var(--ink-500)',
            fontSize: '9.5px',
            fontWeight: 600,
            letterSpacing: '0.1em',
            textTransform: 'uppercase',
          }}
        >
          {tier.billing_cycle}
        </span>
      </div>
      <div className="flex items-baseline gap-1.5 mb-2">
        <span
          style={{
            fontFamily: 'var(--font-display)',
            fontSize: '26px',
            fontWeight: 400,
            color: 'var(--ink-900)',
            letterSpacing: '-0.02em',
            lineHeight: 1,
          }}
        >
          ₹{Number(tier.price).toLocaleString('en-IN')}
        </span>
        <span style={{ fontSize: '11px', color: 'var(--ink-500)' }}>
          {cycleLabel}
        </span>
      </div>
      <ul className="space-y-0.5" style={{ fontSize: '11.5px', color: 'var(--ink-600)' }}>
        <li>• {tier.discount_pct}% off all services</li>
        {tier.free_consultations > 0 && <li>• {tier.free_consultations} free consultations</li>}
      </ul>
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Warm table primitives
// ═══════════════════════════════════════════════════════════════════════════

function WarmTable({
  headers, cols, aligns, loading, empty, emptyLabel, children,
}: {
  headers: string[]
  cols: string
  aligns: ('left' | 'center' | 'right')[]
  loading?: boolean
  empty?: boolean
  emptyLabel?: string
  children: React.ReactNode
}) {
  return (
    <section
      className="rounded-2xl overflow-hidden"
      style={{
        background: 'white',
        border: '1px solid var(--linen-300)',
        boxShadow: 'var(--shadow-sm)',
      }}
    >
      {/* Header row — full table rendered inline without nesting inside CardHeader (which we've seen already) */}
      <div
        className={cn('hidden md:grid gap-3 px-4 py-3', cols)}
        style={{
          background: 'var(--linen-50)',
          borderBottom: '1px solid var(--linen-200)',
        }}
      >
        {headers.map((h, i) => (
          <div
            key={i}
            className={cn(
              aligns[i] === 'right' && 'text-right',
              aligns[i] === 'center' && 'text-center',
            )}
            style={{
              fontSize: '9.5px',
              fontWeight: 600,
              letterSpacing: '0.14em',
              textTransform: 'uppercase',
              color: 'var(--ink-400)',
              fontFamily: 'var(--font-mono)',
            }}
          >
            {h}
          </div>
        ))}
      </div>

      {loading ? (
        <div
          className="flex items-center justify-center gap-2 py-14"
          style={{ color: 'var(--ink-400)', fontSize: '13px' }}
        >
          <Loader2 size={14} className="animate-spin" />
          Loading…
        </div>
      ) : empty ? (
        <div
          className="py-14 text-center"
          style={{ color: 'var(--ink-400)', fontSize: '13px', fontStyle: 'italic' }}
        >
          {emptyLabel ?? 'No records yet.'}
        </div>
      ) : (
        <div>{children}</div>
      )}
    </section>
  )
}

function WarmRow({
  cols, clickable, onClick, children,
}: {
  cols: string
  clickable?: boolean
  onClick?: () => void
  children: React.ReactNode
}) {
  return (
    <div
      onClick={onClick}
      className={cn(
        'hidden md:grid gap-3 px-4 py-3 items-center transition-colors duration-decisive',
        cols,
        clickable && 'cursor-pointer',
      )}
      style={{
        background: 'white',
        borderBottom: '1px solid var(--linen-200)',
      }}
      onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-50)' }}
      onMouseLeave={(e) => { e.currentTarget.style.background = 'white' }}
    >
      {children}
    </div>
  )
}

function Pill({
  label, bg, text, border, dot,
}: {
  label: string
  bg: string
  text: string
  border: string
  dot: string
}) {
  return (
    <span
      className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full"
      style={{
        background: bg,
        color: text,
        border: `1px solid ${border}`,
        fontSize: '10px',
        fontWeight: 500,
        letterSpacing: '0.06em',
        textTransform: 'uppercase',
        width: 'fit-content',
      }}
    >
      <span className="w-1 h-1 rounded-full" style={{ background: dot }} />
      {label.toLowerCase()}
    </span>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Buttons
// ═══════════════════════════════════════════════════════════════════════════

function PrimaryBtn({
  onClick, disabled, children, icon, className,
}: {
  onClick: () => void
  disabled?: boolean
  children: React.ReactNode
  icon?: React.ReactNode
  className?: string
}) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      className={cn(
        'inline-flex items-center gap-2 rounded-full px-4 py-2 text-[12.5px] font-medium transition-all duration-considered ease-considered active:scale-[.98] disabled:opacity-50',
        className,
      )}
      style={{
        background: 'var(--mon-800)',
        color: 'var(--linen-50)',
        boxShadow: '0 1px 2px rgba(11,24,17,0.3)',
        letterSpacing: '-0.005em',
      }}
    >
      {icon}
      {children}
    </button>
  )
}

function GhostBtn({
  onClick, children, icon,
}: {
  onClick: () => void
  children: React.ReactNode
  icon?: React.ReactNode
}) {
  return (
    <button
      onClick={onClick}
      className="inline-flex items-center gap-2 rounded-full px-4 py-2 text-[12.5px] transition-colors duration-decisive"
      style={{
        background: 'white',
        border: '1px solid var(--linen-300)',
        color: 'var(--ink-700)',
        fontWeight: 500,
        letterSpacing: '-0.005em',
      }}
      onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-100)' }}
      onMouseLeave={(e) => { e.currentTarget.style.background = 'white' }}
    >
      {icon}
      {children}
    </button>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Dialog primitives
// ═══════════════════════════════════════════════════════════════════════════

function FieldLabel({
  children, required,
}: {
  children: React.ReactNode
  required?: boolean
}) {
  return (
    <label
      className="block mb-1.5"
      style={{
        fontSize: '10.5px',
        fontWeight: 600,
        letterSpacing: '0.12em',
        color: 'var(--ink-500)',
        textTransform: 'uppercase',
      }}
    >
      {children}
      {required && <span className="ml-1" style={{ color: 'var(--kumkum-600)' }}>*</span>}
    </label>
  )
}

function DialogInput({
  value, onChange, placeholder, type = 'text', mono, prefix,
}: {
  value: string
  onChange: (v: string) => void
  placeholder?: string
  type?: string
  mono?: boolean
  prefix?: string
}) {
  return (
    <div className="relative">
      {prefix && (
        <span
          className="absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
          style={{ fontSize: '12px', color: 'var(--ink-400)' }}
        >
          {prefix}
        </span>
      )}
      <input
        value={value}
        onChange={e => onChange(e.target.value)}
        placeholder={placeholder}
        type={type}
        className="w-full rounded-lg px-3 py-2 text-[13px] transition-shadow duration-considered"
        style={{
          background: 'white',
          border: '1px solid var(--linen-300)',
          color: 'var(--ink-900)',
          letterSpacing: mono ? '0.02em' : '-0.005em',
          fontFamily: mono ? 'var(--font-mono)' : 'var(--font-sans)',
          paddingLeft: prefix ? 24 : undefined,
        }}
        onFocus={focusRing}
        onBlur={blurRing}
      />
    </div>
  )
}

function DialogSelect({
  value, onChange, options,
}: {
  value: string
  onChange: (v: string) => void
  options: { value: string; label: string }[]
}) {
  return (
    <select
      value={value}
      onChange={e => onChange(e.target.value)}
      className="w-full rounded-lg px-3 py-2 text-[13px] cursor-pointer transition-shadow duration-considered"
      style={{
        background: 'white',
        border: '1px solid var(--linen-300)',
        color: value ? 'var(--ink-900)' : 'var(--ink-400)',
        letterSpacing: '-0.005em',
      }}
      onFocus={focusRing}
      onBlur={blurRing}
    >
      {options.map(o => (
        <option key={o.value} value={o.value}>{o.label}</option>
      ))}
    </select>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Four dialogs
// ═══════════════════════════════════════════════════════════════════════════

function TierDialog({
  open, onClose, form, setForm, onSubmit, pending,
}: {
  open: boolean
  onClose: () => void
  form: any
  setForm: (u: (f: any) => any) => void
  onSubmit: () => void
  pending: boolean
}) {
  return (
    <Dialog open={open} onOpenChange={onClose}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle style={dialogTitleStyle}>Create membership tier</DialogTitle>
        </DialogHeader>
        <div className="grid gap-3 py-2">
          <div>
            <FieldLabel required>Name</FieldLabel>
            <DialogInput
              value={form.name}
              onChange={(v) => setForm((f: any) => ({ ...f, name: v }))}
              placeholder="Monthly Gold"
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <FieldLabel>Billing cycle</FieldLabel>
              <DialogSelect
                value={form.billing_cycle}
                onChange={(v) => setForm((f: any) => ({ ...f, billing_cycle: v }))}
                options={[
                  { value: 'MONTHLY',  label: 'Monthly' },
                  { value: 'ANNUAL',   label: 'Annual' },
                  { value: 'ONE_TIME', label: 'One-time' },
                ]}
              />
            </div>
            <div>
              <FieldLabel required>Price (₹)</FieldLabel>
              <DialogInput
                type="number"
                value={form.price}
                onChange={(v) => setForm((f: any) => ({ ...f, price: v }))}
                placeholder="999"
                mono
                prefix="₹"
              />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <FieldLabel>Discount %</FieldLabel>
              <DialogInput
                type="number"
                value={form.discount_pct}
                onChange={(v) => setForm((f: any) => ({ ...f, discount_pct: v }))}
                mono
              />
            </div>
            <div>
              <FieldLabel>Free consultations</FieldLabel>
              <DialogInput
                type="number"
                value={form.free_consultations}
                onChange={(v) => setForm((f: any) => ({ ...f, free_consultations: v }))}
                mono
              />
            </div>
          </div>
        </div>
        <DialogFooter>
          <GhostBtn onClick={onClose}>Cancel</GhostBtn>
          <PrimaryBtn
            onClick={onSubmit}
            disabled={!form.name || !form.price || pending}
          >
            {pending && <Loader2 size={12} className="animate-spin" />}
            Create tier
          </PrimaryBtn>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function MemberDialog({
  open, onClose, form, setForm, tiers, onSubmit, pending,
}: {
  open: boolean
  onClose: () => void
  form: any
  setForm: (u: (f: any) => any) => void
  tiers: MembershipTier[]
  onSubmit: () => void
  pending: boolean
}) {
  return (
    <Dialog open={open} onOpenChange={onClose}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle style={dialogTitleStyle}>Enrol patient in membership</DialogTitle>
        </DialogHeader>
        <div className="grid gap-3 py-2">
          <div>
            <FieldLabel required>Patient UUID</FieldLabel>
            <DialogInput
              value={form.patient_id}
              onChange={(v) => setForm((f: any) => ({ ...f, patient_id: v }))}
              placeholder="Paste patient UUID"
              mono
            />
          </div>
          <div>
            <FieldLabel required>Tier</FieldLabel>
            <DialogSelect
              value={form.tier_id}
              onChange={(v) => setForm((f: any) => ({ ...f, tier_id: v }))}
              options={[
                { value: '', label: 'Select a tier…' },
                ...tiers.filter(t => t.is_active).map(t => ({
                  value: t.id,
                  label: `${t.name} — ₹${Number(t.price).toLocaleString('en-IN')}`,
                })),
              ]}
            />
          </div>
          <div>
            <FieldLabel required>Start date</FieldLabel>
            <DialogInput
              type="date"
              value={form.start_date}
              onChange={(v) => setForm((f: any) => ({ ...f, start_date: v }))}
              mono
            />
          </div>
        </div>
        <DialogFooter>
          <GhostBtn onClick={onClose}>Cancel</GhostBtn>
          <PrimaryBtn
            onClick={onSubmit}
            disabled={!form.patient_id || !form.tier_id || pending}
          >
            {pending && <Loader2 size={12} className="animate-spin" />}
            Enrol
          </PrimaryBtn>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function GcDialog({
  open, onClose, form, setForm, onSubmit, pending,
}: {
  open: boolean
  onClose: () => void
  form: any
  setForm: (u: (f: any) => any) => void
  onSubmit: () => void
  pending: boolean
}) {
  return (
    <Dialog open={open} onOpenChange={onClose}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle style={dialogTitleStyle}>Issue gift card</DialogTitle>
        </DialogHeader>
        <div className="grid gap-3 py-2">
          <div>
            <FieldLabel required>Amount (₹)</FieldLabel>
            <DialogInput
              type="number"
              value={form.amount}
              onChange={(v) => setForm((f: any) => ({ ...f, amount: v }))}
              placeholder="500"
              mono
              prefix="₹"
            />
          </div>
          <div>
            <FieldLabel>Issue to patient (optional)</FieldLabel>
            <DialogInput
              value={form.issued_to_patient_id}
              onChange={(v) => setForm((f: any) => ({ ...f, issued_to_patient_id: v }))}
              placeholder="Leave blank for generic card"
              mono
            />
          </div>
          <div>
            <FieldLabel>Expiry date</FieldLabel>
            <DialogInput
              type="date"
              value={form.expiry_date}
              onChange={(v) => setForm((f: any) => ({ ...f, expiry_date: v }))}
              mono
            />
          </div>
          <div>
            <FieldLabel>Notes</FieldLabel>
            <DialogInput
              value={form.notes}
              onChange={(v) => setForm((f: any) => ({ ...f, notes: v }))}
              placeholder="e.g. Birthday gift"
            />
          </div>
        </div>
        <DialogFooter>
          <GhostBtn onClick={onClose}>Cancel</GhostBtn>
          <PrimaryBtn
            onClick={onSubmit}
            disabled={!form.amount || pending}
          >
            {pending && <Loader2 size={12} className="animate-spin" />}
            Issue gift card
          </PrimaryBtn>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function PromoDialog({
  open, onClose, form, setForm, onSubmit, pending,
}: {
  open: boolean
  onClose: () => void
  form: any
  setForm: (u: (f: any) => any) => void
  onSubmit: () => void
  pending: boolean
}) {
  return (
    <Dialog open={open} onOpenChange={onClose}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle style={dialogTitleStyle}>Create promo code</DialogTitle>
        </DialogHeader>
        <div className="grid gap-3 py-2">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <FieldLabel required>Code</FieldLabel>
              <DialogInput
                value={form.code}
                onChange={(v) => setForm((f: any) => ({ ...f, code: v.toUpperCase() }))}
                placeholder="SAVE20"
                mono
              />
            </div>
            <div>
              <FieldLabel required>Type</FieldLabel>
              <DialogSelect
                value={form.discount_type}
                onChange={(v) => setForm((f: any) => ({ ...f, discount_type: v }))}
                options={[
                  { value: 'PCT',   label: 'Percentage' },
                  { value: 'FIXED', label: 'Fixed (₹)' },
                ]}
              />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <FieldLabel required>Value</FieldLabel>
              <DialogInput
                type="number"
                value={form.discount_value}
                onChange={(v) => setForm((f: any) => ({ ...f, discount_value: v }))}
                placeholder={form.discount_type === 'PCT' ? '20' : '500'}
                mono
              />
            </div>
            <div>
              <FieldLabel>Usage limit</FieldLabel>
              <DialogInput
                type="number"
                value={form.usage_limit}
                onChange={(v) => setForm((f: any) => ({ ...f, usage_limit: v }))}
                placeholder="Unlimited"
                mono
              />
            </div>
          </div>
          <div>
            <FieldLabel>Valid until</FieldLabel>
            <DialogInput
              type="date"
              value={form.valid_until}
              onChange={(v) => setForm((f: any) => ({ ...f, valid_until: v }))}
              mono
            />
          </div>
          <div>
            <FieldLabel>Description</FieldLabel>
            <DialogInput
              value={form.description}
              onChange={(v) => setForm((f: any) => ({ ...f, description: v }))}
              placeholder="Summer sale 20% off"
            />
          </div>
        </div>
        <DialogFooter>
          <GhostBtn onClick={onClose}>Cancel</GhostBtn>
          <PrimaryBtn
            onClick={onSubmit}
            disabled={!form.code || !form.discount_value || pending}
          >
            {pending && <Loader2 size={12} className="animate-spin" />}
            Create code
          </PrimaryBtn>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

const dialogTitleStyle: React.CSSProperties = {
  fontFamily: 'var(--font-display)',
  fontSize: '22px',
  fontWeight: 400,
  color: 'var(--ink-900)',
  letterSpacing: '-0.015em',
}

// ═══════════════════════════════════════════════════════════════════════════
//  Focus ring helpers
// ═══════════════════════════════════════════════════════════════════════════

function focusRing(e: React.FocusEvent<HTMLInputElement | HTMLSelectElement>) {
  e.currentTarget.style.borderColor = 'var(--mon-500)'
  e.currentTarget.style.boxShadow = '0 0 0 3px rgba(46,79,61,0.14)'
}

function blurRing(e: React.FocusEvent<HTMLInputElement | HTMLSelectElement>) {
  e.currentTarget.style.borderColor = 'var(--linen-300)'
  e.currentTarget.style.boxShadow = 'none'
}
