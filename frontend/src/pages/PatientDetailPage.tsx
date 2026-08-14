/**
 * HASTA — Patient Detail · Editorial Wellness
 *
 * Split layout:
 *   Left rail  (360px)  — identity card · clinical snapshot · danger zone
 *   Right col  (flex)   — tabbed detail: Overview / Medical / Consent
 *
 * Data wiring preserved: usePatient, useUpdateMedicalHistory,
 * useRecordConsent, useSetPatientStatus.
 */
import { zodResolver } from '@hookform/resolvers/zod'
import { format } from 'date-fns'
import {
  ArrowLeft, Calendar, Mail, MapPin, Phone, Shield, UserCheck, UserX,
  ClipboardList, AlertCircle, CheckCircle2, Pencil,
  Wallet, Copy, Check, Share2, Gift,
} from 'lucide-react'
import { useState, useMemo, useEffect } from 'react'
import { useForm } from 'react-hook-form'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { z } from 'zod'

import {
  usePatient,
  useRecordConsent,
  useSetPatientStatus,
  useUpdateMedicalHistory,
  type MedicalHistory,
} from '@/api/patients'
import { ConsentSignaturePad } from '@/components/patients/ConsentSignaturePad'
import { MarketingPrefsCard } from '@/components/patients/MarketingPrefsCard'  // S15.10
import { ProgressTab } from '@/components/progress/ProgressTab'   // S13
import { RecommendationsTab } from '@/components/recommendations/RecommendationsTab' // S15.5
import { useMarketingConsentHistory } from '@/api/marketing'  // S16.6
import { useCurrentUser } from '@/hooks/useCurrentUser'
import { useReferralCode, usePatientWallet } from '@/hooks/useReferrals'
import { toast } from '@/hooks/use-toast'
import { cn } from '@/lib/utils'

// ── Schemas ───────────────────────────────────────────────────────────────────
const medHistSchema = z.object({
  allergies: z.string(),
  conditions: z.string(),
  medications: z.string(),
  surgical_history: z.string(),
  notes: z.string().max(2000),
})
type MedHistForm = z.infer<typeof medHistSchema>

const splitCsv = (s: string) => s.split(',').map(x => x.trim()).filter(Boolean)
const joinCsv  = (val: string[] | string | null | undefined): string => {
  if (!val) return ''
  if (Array.isArray(val)) return val.join(', ')
  return val
}

// ── Helpers ──────────────────────────────────────────────────────────────────

function avatarGradient(id: string): string {
  const gradients = [
    'linear-gradient(135deg, var(--mon-500), var(--mon-700))',
    'linear-gradient(135deg, var(--gold-400), var(--gold-600))',
    'linear-gradient(135deg, var(--kumkum-400), var(--kumkum-600))',
    'linear-gradient(135deg, var(--mon-400), var(--mon-600))',
    'linear-gradient(135deg, #3D5F7A, var(--mon-700))',
  ]
  let h = 0
  for (let i = 0; i < id.length; i++) h = (h * 31 + id.charCodeAt(i)) | 0
  return gradients[Math.abs(h) % gradients.length]
}

function initials(name: string): string {
  return name.split(' ').filter(Boolean).slice(0, 2).map(w => w[0]!.toUpperCase()).join('')
}

function age(dob: string | null): number | null {
  if (!dob) return null
  const birth = new Date(dob)
  const now = new Date()
  let a = now.getFullYear() - birth.getFullYear()
  const m = now.getMonth() - birth.getMonth()
  if (m < 0 || (m === 0 && now.getDate() < birth.getDate())) a--
  return a >= 0 ? a : null
}

const GENDER_LABEL: Record<string, string> = {
  MALE: 'Male',
  FEMALE: 'Female',
  OTHER: 'Other',
  PREFER_NOT_TO_SAY: 'Prefer not to say',
}

// ═══════════════════════════════════════════════════════════════════════════

type TabKey = 'overview' | 'medical' | 'consent' | 'referrals' | 'progress' | 'recommendations' | 'marketing'

export default function PatientDetailPage() {
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const { user } = useCurrentUser()

  const canEditMedHistory = ['SUPER_ADMIN', 'BRANCH_MGR', 'DOCTOR'].includes(user?.role ?? '')
  const canEditStatus     = ['SUPER_ADMIN', 'BRANCH_MGR'].includes(user?.role ?? '')
  const canCaptureConsent = ['SUPER_ADMIN', 'BRANCH_MGR', 'FRONT_DESK'].includes(user?.role ?? '')

  const [searchParams] = useSearchParams()                         // S15.5
  const initialTab = (searchParams.get('tab') as TabKey) || 'overview'
  const [tab, setTab] = useState<TabKey>(
    ['overview','medical','progress','recommendations','consent','referrals'].includes(initialTab)
      ? initialTab
      : 'overview'
  )
  const [showSignaturePad, setShowSignaturePad] = useState(false)

  const { data: patient, isLoading, isError } = usePatient(id!)

  const updateMedHistory = useUpdateMedicalHistory(id!)
  const recordConsent    = useRecordConsent(id!)
  const setStatus        = useSetPatientStatus(id!)

  const medForm = useForm<MedHistForm>({
    resolver: zodResolver(medHistSchema),
    values: patient ? {
      allergies:        joinCsv(patient.medical_history.allergies ?? []),
      conditions:       joinCsv(patient.medical_history.conditions ?? []),
      medications:      joinCsv(patient.medical_history.medications ?? []),
      surgical_history: joinCsv(patient.medical_history.surgical_history ?? []),
      notes:            patient.medical_history.notes ?? '',
    } : undefined,
  })

  const allergyChips = useMemo(() => {
    if (!patient) return []
    return patient.medical_history.allergies?.filter(Boolean) ?? []
  }, [patient])

  const conditionChips = useMemo(() => {
    if (!patient) return []
    return patient.medical_history.conditions?.filter(Boolean) ?? []
  }, [patient])

  const medicationChips = useMemo(() => {
    if (!patient) return []
    return patient.medical_history.medications?.filter(Boolean) ?? []
  }, [patient])

  if (isLoading) {
    return (
      <div
        className="flex items-center justify-center h-full"
        style={{ background: 'var(--linen-50)', color: 'var(--ink-400)', fontSize: '13px' }}
      >
        Loading patient…
      </div>
    )
  }

  if (isError || !patient) {
    return (
      <div
        className="flex flex-col items-center justify-center h-full gap-4"
        style={{ background: 'var(--linen-50)' }}
      >
        <p style={{ color: 'var(--kumkum-600)', fontSize: '13px' }}>
          Patient not found or access denied.
        </p>
        <button
          onClick={() => navigate(-1)}
          className="inline-flex items-center gap-2 rounded-full px-4 py-2 text-[12.5px]"
          style={{
            background: 'white',
            border: '1px solid var(--linen-300)',
            color: 'var(--ink-800)',
          }}
        >
          <ArrowLeft size={13} />
          Go back
        </button>
      </div>
    )
  }

  const patientAge = age(patient.dob)
  const consentSigned = Boolean(patient.consent_signed_at)

  const handleMedHistSubmit = async (values: MedHistForm) => {
    const payload: MedicalHistory = {
      allergies:        splitCsv(values.allergies),
      conditions:       splitCsv(values.conditions),
      medications:      splitCsv(values.medications),
      surgical_history: splitCsv(values.surgical_history),
      notes:            values.notes,
    }
    await updateMedHistory.mutateAsync(payload)
    toast({ title: 'Medical history updated' })
  }

  const handleConsentSigned = async (signatureUrl: string) => {
    await recordConsent.mutateAsync({ signature_url: signatureUrl })
    toast({ title: 'Consent recorded', description: patient.hac_code })
    setShowSignaturePad(false)
  }

  const handleToggleStatus = async () => {
    await setStatus.mutateAsync(!patient.is_active)
    toast({ title: patient.is_active ? 'Patient deactivated' : 'Patient reactivated' })
  }

  return (
    <div
      className="page-fade"
      style={{ background: 'var(--linen-50)', minHeight: '100%' }}
    >
      <div className="px-8 pt-6 pb-10 max-w-[1400px] mx-auto">
        {/* ── Back + breadcrumb ─────────────────────────────────────────── */}
        <button
          onClick={() => navigate('/patients')}
          className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[12px] transition-colors duration-decisive"
          style={{ color: 'var(--ink-500)' }}
          onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-200)' }}
          onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent' }}
        >
          <ArrowLeft size={13} />
          Patients
        </button>

        {/* ── Split body ───────────────────────────────────────────────── */}
        <div className="mt-4 grid grid-cols-1 lg:grid-cols-[360px_1fr] gap-6">

          {/* ───── LEFT RAIL ──────────────────────────────────────────── */}
          <aside className="space-y-4">
            {/* Identity card */}
            <section
              className="rounded-2xl overflow-hidden"
              style={{
                background: 'white',
                border: '1px solid var(--linen-300)',
                boxShadow: 'var(--shadow-sm)',
              }}
            >
              <div className="p-6 text-center">
                <div
                  className="w-20 h-20 rounded-full mx-auto flex items-center justify-center text-[22px] font-semibold"
                  style={{
                    background: avatarGradient(patient.id),
                    color: 'var(--linen-50)',
                    letterSpacing: '0.02em',
                    boxShadow: '0 2px 8px rgba(11,24,17,0.22), 0 0 0 4px var(--linen-50), 0 0 0 5px var(--linen-300)',
                  }}
                >
                  {initials(patient.full_name)}
                </div>
                <h2
                  className="mt-4"
                  style={{
                    fontFamily: 'var(--font-display)',
                    fontSize: '22px',
                    fontWeight: 400,
                    color: 'var(--ink-900)',
                    letterSpacing: '-0.015em',
                    lineHeight: 1.2,
                  }}
                >
                  {patient.full_name}
                </h2>
                <p
                  className="mt-1"
                  style={{
                    fontFamily: 'var(--font-mono)',
                    fontSize: '11.5px',
                    color: 'var(--mon-700)',
                    letterSpacing: '0.04em',
                  }}
                >
                  {patient.hac_code}
                </p>
                <div className="mt-3 flex items-center justify-center gap-2 flex-wrap">
                  <StatusPill active={patient.is_active} />
                  {consentSigned ? (
                    <span
                      className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full"
                      style={{
                        background: 'var(--mon-100)', color: 'var(--mon-800)',
                        fontSize: '10.5px', fontWeight: 500, letterSpacing: '0.02em', textTransform: 'uppercase',
                      }}
                    >
                      <UserCheck size={10} />
                      Consent
                    </span>
                  ) : (
                    <span
                      className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full"
                      style={{
                        background: 'var(--gold-100)', color: 'var(--gold-800)',
                        fontSize: '10.5px', fontWeight: 500, letterSpacing: '0.02em', textTransform: 'uppercase',
                      }}
                    >
                      <UserX size={10} />
                      Pending
                    </span>
                  )}
                </div>
              </div>

              <div
                className="px-6 py-4 grid grid-cols-2 gap-4"
                style={{ borderTop: '1px solid var(--linen-200)', background: 'var(--linen-50)' }}
              >
                <MetaStat
                  label="Age"
                  value={patientAge !== null ? `${patientAge}` : '—'}
                  unit={patientAge !== null ? 'yrs' : undefined}
                />
                <MetaStat
                  label="Gender"
                  value={patient.gender ? GENDER_LABEL[patient.gender] ?? '—' : '—'}
                />
              </div>
            </section>

            {/* Clinical snapshot */}
            <section
              className="rounded-2xl p-5"
              style={{
                background: 'white',
                border: '1px solid var(--linen-300)',
                boxShadow: 'var(--shadow-sm)',
              }}
            >
              <div className="flex items-center justify-between mb-4">
                <h3
                  style={{
                    fontFamily: 'var(--font-display)',
                    fontSize: '14px',
                    color: 'var(--ink-900)',
                    letterSpacing: '-0.01em',
                  }}
                >
                  Clinical snapshot
                </h3>
                {canEditMedHistory && (
                  <button
                    onClick={() => setTab('medical')}
                    className="inline-flex items-center gap-1 text-[11px]"
                    style={{ color: 'var(--mon-700)' }}
                  >
                    <Pencil size={10} />
                    Edit
                  </button>
                )}
              </div>

              <ChipGroup
                label="Allergies"
                items={allergyChips}
                emptyText="None recorded"
                tone="kumkum"
              />
              <ChipGroup
                label="Conditions"
                items={conditionChips}
                emptyText="None recorded"
                tone="gold"
              />
              <ChipGroup
                label="Medications"
                items={medicationChips}
                emptyText="None recorded"
                tone="monsoon"
                last
              />
            </section>

            {/* Danger / status zone */}
            {canEditStatus && (
              <section
                className="rounded-2xl p-5"
                style={{
                  background: 'var(--linen-50)',
                  border: '1px dashed var(--linen-400)',
                }}
              >
                <p
                  style={{
                    fontSize: '10.5px',
                    fontWeight: 600,
                    letterSpacing: '0.14em',
                    color: 'var(--ink-500)',
                    textTransform: 'uppercase',
                  }}
                >
                  Patient status
                </p>
                <p
                  className="mt-2"
                  style={{ fontSize: '12.5px', color: 'var(--ink-600)', lineHeight: 1.5 }}
                >
                  {patient.is_active
                    ? 'Deactivating hides this patient from bookings and reports. History is preserved.'
                    : 'This patient is currently inactive. Reactivate to restore them to the active directory.'}
                </p>
                <button
                  onClick={handleToggleStatus}
                  disabled={setStatus.isPending}
                  className="mt-3 inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-[12px] transition-colors duration-considered disabled:opacity-50"
                  style={{
                    background: 'white',
                    border: `1px solid ${patient.is_active ? 'var(--kumkum-200)' : 'var(--mon-200)'}`,
                    color:      patient.is_active ? 'var(--kumkum-700)' : 'var(--mon-800)',
                    fontWeight: 500,
                    letterSpacing: '-0.005em',
                  }}
                >
                  {patient.is_active ? 'Deactivate' : 'Reactivate'}
                </button>
              </section>
            )}

            <p
              className="text-center"
              style={{ fontSize: '11px', color: 'var(--ink-400)' }}
            >
              Registered {format(new Date(patient.created_at), 'd MMM yyyy')}
            </p>
          </aside>

          {/* ───── RIGHT COLUMN · Tabs ────────────────────────────────── */}
          <div className="min-w-0">
            <TabBar value={tab} onChange={setTab} consentSigned={consentSigned} />

            <div className="mt-5">
              {tab === 'overview' && <OverviewTab patient={patient} />}
              {tab === 'medical'  && (
                <MedicalTab
                  form={medForm}
                  canEdit={canEditMedHistory}
                  onSubmit={handleMedHistSubmit}
                  isSaving={updateMedHistory.isPending}
                />
              )}
              {tab === 'consent' && (
                <>
                  <ConsentTab
                    patient={patient}
                    canCapture={canCaptureConsent}
                    showSignaturePad={showSignaturePad}
                    setShowSignaturePad={setShowSignaturePad}
                    onSigned={handleConsentSigned}
                    isSaving={recordConsent.isPending}
                  />
                  {/* S15.10 — marketing comms opt-out lives under
                      the consent tab; same compliance neighbourhood. */}
                  <div style={{ marginTop: 16 }}>
                    <MarketingPrefsCard patient={patient} />
                  </div>
                </>
              )}
              {tab === 'referrals' && (
                <ReferralsTab patientId={patient.id} />
              )}
              {tab === 'progress' && (
                // S13 — Clinical Progress (S11 backend)
                <ProgressTab patientId={patient.id} branchId={patient.branch_id} />
              )}
              {tab === 'recommendations' && (
                // S15.5 — AI recommendations (S15 backend)
                <RecommendationsTab patientId={patient.id} />
              )}
              {tab === 'marketing' && (
                // S16.6 — Marketing consent audit log (S16.5-lite backend)
                <MarketingConsentTab patientId={patient.id} />
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Sub-components
// ═══════════════════════════════════════════════════════════════════════════

function StatusPill({ active }: { active: boolean }) {
  return (
    <span
      className="inline-flex items-center px-2 py-0.5 rounded-full"
      style={{
        background: active ? 'var(--mon-100)' : 'var(--linen-200)',
        color:      active ? 'var(--mon-800)' : 'var(--ink-500)',
        fontSize: '10.5px',
        fontWeight: 500,
        letterSpacing: '0.02em',
        textTransform: 'uppercase',
      }}
    >
      {active ? 'Active' : 'Inactive'}
    </span>
  )
}

function MetaStat({ label, value, unit }: { label: string; value: string; unit?: string }) {
  return (
    <div className="text-center">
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
        className="mt-1"
        style={{
          fontFamily: 'var(--font-display)',
          fontSize: '20px',
          color: 'var(--ink-900)',
          letterSpacing: '-0.015em',
          lineHeight: 1.1,
        }}
      >
        {value}
        {unit && (
          <span
            className="ml-1"
            style={{ fontFamily: 'var(--font-sans)', fontSize: '11px', color: 'var(--ink-400)', fontWeight: 400 }}
          >
            {unit}
          </span>
        )}
      </p>
    </div>
  )
}

function ChipGroup({
  label, items, emptyText, tone, last,
}: {
  label: string
  items: string[]
  emptyText: string
  tone: 'kumkum' | 'gold' | 'monsoon'
  last?: boolean
}) {
  const colors = {
    kumkum:  { bg: 'var(--kumkum-50)',  text: 'var(--kumkum-700)', border: 'var(--kumkum-100)' },
    gold:    { bg: 'var(--gold-100)',   text: 'var(--gold-800)',   border: 'var(--gold-300)' },
    monsoon: { bg: 'var(--mon-100)',    text: 'var(--mon-800)',    border: 'var(--mon-200)' },
  }[tone]

  return (
    <div className={cn(!last && 'mb-4')}>
      <p
        className="mb-2"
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
      {items.length === 0 ? (
        <p style={{ fontSize: '12px', color: 'var(--ink-400)', fontStyle: 'italic' }}>{emptyText}</p>
      ) : (
        <div className="flex flex-wrap gap-1.5">
          {items.map((item, i) => (
            <span
              key={i}
              className="inline-flex items-center px-2 py-0.5 rounded-full"
              style={{
                background: colors.bg,
                color: colors.text,
                border: `1px solid ${colors.border}`,
                fontSize: '11.5px',
                fontWeight: 450,
                letterSpacing: '-0.005em',
              }}
            >
              {item}
            </span>
          ))}
        </div>
      )}
    </div>
  )
}

function TabBar({
  value, onChange, consentSigned,
}: {
  value: TabKey
  onChange: (v: TabKey) => void
  consentSigned: boolean
}) {
  const items: { key: TabKey; label: string; dot?: 'gold' }[] = [
    { key: 'overview',  label: 'Overview' },
    { key: 'medical',   label: 'Medical history' },
    { key: 'progress',  label: 'Progress' },                            // S13 — S11 feature
    { key: 'recommendations', label: 'Recommendations' },               // S15.5 — S15 backend
    { key: 'consent',   label: 'Consent', dot: consentSigned ? undefined : 'gold' },
    { key: 'marketing', label: 'Marketing' },                           // S16.6 — consent audit
    { key: 'referrals', label: 'Wallet & Referrals' },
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
            className="px-4 py-1.5 rounded-full transition-all duration-considered ease-considered flex items-center gap-1.5"
            style={{
              fontSize: '12.5px',
              fontWeight: active ? 500 : 450,
              color:      active ? 'var(--linen-50)' : 'var(--ink-500)',
              background: active ? 'var(--ink-900)' : 'transparent',
              letterSpacing: '-0.005em',
            }}
          >
            {it.label}
            {it.dot && (
              <span
                className="w-1.5 h-1.5 rounded-full"
                style={{ background: active ? 'var(--gold-400)' : 'var(--gold-500)' }}
              />
            )}
          </button>
        )
      })}
    </div>
  )
}

// ── Overview tab ─────────────────────────────────────────────────────────────

function OverviewTab({ patient }: { patient: ReturnType<typeof usePatient>['data'] & {} }) {
  return (
    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
      <Panel title="Contact" icon={<Phone size={13} />}>
        <InfoRow icon={Phone}  label="Phone"   value={patient.phone} />
        <InfoRow icon={Mail}   label="Email"   value={patient.email ?? '—'} />
        <InfoRow icon={MapPin} label="Address" value={patient.address ?? '—'} />
      </Panel>

      <Panel title="Demographics" icon={<ClipboardList size={13} />}>
        <InfoRow
          icon={Calendar}
          label="Date of birth"
          value={patient.dob ? format(new Date(patient.dob), 'd MMMM yyyy') : '—'}
        />
        <InfoRow
          label="Gender"
          value={patient.gender ? GENDER_LABEL[patient.gender] ?? '—' : '—'}
        />
        <InfoRow label="Branch" value={patient.branch_id} mono />
      </Panel>
    </div>
  )
}

function Panel({
  title, icon, children,
}: {
  title: string
  icon?: React.ReactNode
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
      <div
        className="flex items-center gap-2 px-5 pt-5 pb-3"
        style={{ borderBottom: '1px solid var(--linen-200)' }}
      >
        {icon && <span style={{ color: 'var(--ink-400)' }}>{icon}</span>}
        <h3
          style={{
            fontFamily: 'var(--font-display)',
            fontSize: '16px',
            color: 'var(--ink-900)',
            letterSpacing: '-0.01em',
          }}
        >
          {title}
        </h3>
      </div>
      <div className="p-5 space-y-3">{children}</div>
    </section>
  )
}

function InfoRow({
  icon: Icon, label, value, mono,
}: {
  icon?: React.ElementType
  label: string
  value: string
  mono?: boolean
}) {
  return (
    <div className="flex items-start gap-2.5">
      {Icon && (
        <Icon
          size={13}
          className="mt-1 shrink-0"
          style={{ color: 'var(--ink-300)' }}
        />
      )}
      <div className="min-w-0 flex-1">
        <p
          style={{
            fontSize: '10px',
            fontWeight: 600,
            letterSpacing: '0.12em',
            color: 'var(--ink-400)',
            textTransform: 'uppercase',
          }}
        >
          {label}
        </p>
        <p
          className="mt-0.5 truncate"
          style={{
            fontSize: mono ? '11.5px' : '13px',
            color: 'var(--ink-800)',
            fontFamily: mono ? 'var(--font-mono)' : 'var(--font-sans)',
            letterSpacing: mono ? '0.02em' : '-0.005em',
          }}
        >
          {value}
        </p>
      </div>
    </div>
  )
}

// ── Medical tab ──────────────────────────────────────────────────────────────

function MedicalTab({
  form, canEdit, onSubmit, isSaving,
}: {
  form: ReturnType<typeof useForm<MedHistForm>>
  canEdit: boolean
  onSubmit: (v: MedHistForm) => Promise<void>
  isSaving: boolean
}) {
  const fields: { name: keyof MedHistForm; label: string; placeholder: string; hint: string }[] = [
    { name: 'allergies',        label: 'Allergies',        placeholder: 'penicillin, latex',              hint: 'Comma-separated' },
    { name: 'conditions',       label: 'Medical conditions', placeholder: 'hypertension, type 2 diabetes', hint: 'Comma-separated' },
    { name: 'medications',      label: 'Current medications', placeholder: 'metformin 500mg, atenolol 25mg', hint: 'Comma-separated' },
    { name: 'surgical_history', label: 'Surgical history',  placeholder: 'appendectomy 2010',            hint: 'Comma-separated' },
  ]

  return (
    <section
      className="rounded-2xl overflow-hidden"
      style={{
        background: 'white',
        border: '1px solid var(--linen-300)',
        boxShadow: 'var(--shadow-sm)',
      }}
    >
      <div
        className="px-6 pt-5 pb-4"
        style={{ borderBottom: '1px solid var(--linen-200)' }}
      >
        <h3
          style={{
            fontFamily: 'var(--font-display)',
            fontSize: '18px',
            color: 'var(--ink-900)',
            letterSpacing: '-0.015em',
          }}
        >
          Medical history
        </h3>
        <p
          className="mt-1"
          style={{ fontSize: '12.5px', color: 'var(--ink-500)', lineHeight: 1.5 }}
        >
          {canEdit
            ? 'Keep this record up to date before every consultation.'
            : 'Read-only — requires Doctor or Branch Manager role to edit.'}
        </p>
      </div>

      <form
        onSubmit={form.handleSubmit(onSubmit)}
        className="px-6 py-5 space-y-5"
      >
        {fields.map(f => (
          <div key={f.name}>
            <FieldLabel>{f.label}</FieldLabel>
            <input
              type="text"
              placeholder={f.placeholder}
              disabled={!canEdit}
              className="w-full rounded-lg px-3 py-2 text-[13.5px] transition-shadow duration-considered"
              style={{
                background: canEdit ? 'white' : 'var(--linen-50)',
                border: '1px solid var(--linen-300)',
                color: 'var(--ink-900)',
                letterSpacing: '-0.005em',
              }}
              onFocus={(e) => {
                e.currentTarget.style.borderColor = 'var(--mon-500)'
                e.currentTarget.style.boxShadow = '0 0 0 3px rgba(46,79,61,0.14)'
              }}
              /* S35-FIX: the register() spread used to sit AFTER onBlur, so
                 react-hook-form's own blur handler silently replaced this one
                 and the focus ring never cleared. Spread first, then compose:
                 RHF's handler runs (validation / touched state), then the
                 style reset. */
              {...form.register(f.name)}
              onBlur={(e) => {
                void form.register(f.name).onBlur(e)
                e.currentTarget.style.borderColor = 'var(--linen-300)'
                e.currentTarget.style.boxShadow = 'none'
              }}
            />
            <p className="mt-1.5" style={{ fontSize: '11px', color: 'var(--ink-400)' }}>{f.hint}</p>
          </div>
        ))}

        <div>
          <FieldLabel>Clinical notes</FieldLabel>
          <textarea
            rows={4}
            placeholder="Additional clinical notes…"
            disabled={!canEdit}
            className="w-full rounded-lg px-3 py-2 text-[13.5px] transition-shadow duration-considered"
            style={{
              background: canEdit ? 'white' : 'var(--linen-50)',
              border: '1px solid var(--linen-300)',
              color: 'var(--ink-900)',
              letterSpacing: '-0.005em',
              resize: 'vertical',
              minHeight: 90,
            }}
            onFocus={(e) => {
              e.currentTarget.style.borderColor = 'var(--mon-500)'
              e.currentTarget.style.boxShadow = '0 0 0 3px rgba(46,79,61,0.14)'
            }}
            /* S35-FIX: see note above — spread must precede the composed
               onBlur or RHF overwrites the style reset. */
            {...form.register('notes')}
            onBlur={(e) => {
              void form.register('notes').onBlur(e)
              e.currentTarget.style.borderColor = 'var(--linen-300)'
              e.currentTarget.style.boxShadow = 'none'
            }}
          />
        </div>

        {canEdit && (
          <div className="flex justify-end">
            <button
              type="submit"
              disabled={isSaving}
              className="inline-flex items-center gap-2 rounded-full px-5 py-2 text-[13px] font-medium transition-all duration-considered ease-considered active:scale-[.98] disabled:opacity-50"
              style={{
                background: 'var(--mon-800)',
                color: 'var(--linen-50)',
                boxShadow: '0 1px 2px rgba(11,24,17,0.3)',
                letterSpacing: '-0.005em',
              }}
            >
              {isSaving ? 'Saving…' : 'Save medical history'}
            </button>
          </div>
        )}
      </form>
    </section>
  )
}

function FieldLabel({ children }: { children: React.ReactNode }) {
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
    </label>
  )
}

// ── Consent tab ──────────────────────────────────────────────────────────────

function ConsentTab({
  patient, canCapture, showSignaturePad, setShowSignaturePad, onSigned, isSaving,
}: {
  patient: NonNullable<ReturnType<typeof usePatient>['data']>
  canCapture: boolean
  showSignaturePad: boolean
  setShowSignaturePad: (v: boolean) => void
  onSigned: (url: string) => Promise<void>
  isSaving: boolean
}) {
  const signed = Boolean(patient.consent_signed_at)

  return (
    <section
      className="rounded-2xl overflow-hidden"
      style={{
        background: 'white',
        border: '1px solid var(--linen-300)',
        boxShadow: 'var(--shadow-sm)',
      }}
    >
      <div
        className="px-6 pt-5 pb-4 flex items-start gap-2"
        style={{ borderBottom: '1px solid var(--linen-200)' }}
      >
        <Shield size={16} style={{ color: 'var(--mon-600)', marginTop: 2 }} />
        <div>
          <h3
            style={{
              fontFamily: 'var(--font-display)',
              fontSize: '18px',
              color: 'var(--ink-900)',
              letterSpacing: '-0.015em',
            }}
          >
            Digital consent
          </h3>
          <p
            className="mt-1"
            style={{ fontSize: '12.5px', color: 'var(--ink-500)', lineHeight: 1.5 }}
          >
            Patient consent must be obtained before any treatment.
          </p>
        </div>
      </div>

      <div className="px-6 py-5 space-y-4">
        {signed ? (
          <div
            className="rounded-xl p-4 flex items-start gap-3"
            style={{
              background: 'var(--mon-100)',
              border: '1px solid var(--mon-200)',
            }}
          >
            <CheckCircle2
              size={18}
              className="shrink-0 mt-0.5"
              style={{ color: 'var(--mon-700)' }}
            />
            <div className="flex-1">
              <p
                style={{
                  fontSize: '13.5px',
                  fontWeight: 500,
                  color: 'var(--mon-800)',
                  letterSpacing: '-0.005em',
                }}
              >
                Consent signed
              </p>
              <p
                className="mt-1"
                style={{ fontSize: '12px', color: 'var(--mon-700)' }}
              >
                Captured on{' '}
                <span style={{ fontFamily: 'var(--font-mono)' }}>
                  {format(new Date(patient.consent_signed_at!), 'd MMM yyyy, HH:mm')}
                </span>
              </p>
              {patient.consent_signature_url && (
                <a
                  href={patient.consent_signature_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center mt-2"
                  style={{
                    fontSize: '12px',
                    color: 'var(--mon-800)',
                    textDecoration: 'underline',
                    textUnderlineOffset: '3px',
                  }}
                >
                  View signature
                </a>
              )}
            </div>
          </div>
        ) : (
          <div
            className="rounded-xl p-4 flex items-start gap-3"
            style={{
              background: 'var(--gold-100)',
              border: '1px solid var(--gold-300)',
            }}
          >
            <AlertCircle
              size={18}
              className="shrink-0 mt-0.5"
              style={{ color: 'var(--gold-700)' }}
            />
            <div>
              <p
                style={{
                  fontSize: '13.5px',
                  fontWeight: 500,
                  color: 'var(--gold-800)',
                  letterSpacing: '-0.005em',
                }}
              >
                Consent not yet captured
              </p>
              <p
                className="mt-1"
                style={{ fontSize: '12px', color: 'var(--gold-700)' }}
              >
                The patient should sign before treatment begins.
              </p>
            </div>
          </div>
        )}

        {canCapture && !showSignaturePad && (
          <button
            onClick={() => setShowSignaturePad(true)}
            className="inline-flex items-center gap-2 rounded-full px-4 py-2 text-[12.5px] font-medium transition-colors duration-considered"
            style={{
              background: 'white',
              border: '1px solid var(--linen-300)',
              color: 'var(--ink-800)',
              letterSpacing: '-0.005em',
              boxShadow: 'var(--shadow-xs)',
            }}
            onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-100)' }}
            onMouseLeave={(e) => { e.currentTarget.style.background = 'white' }}
          >
            <Shield size={13} />
            {signed ? 'Re-capture consent' : 'Capture consent now'}
          </button>
        )}

        {showSignaturePad && (
          <div
            className="rounded-xl overflow-hidden"
            style={{
              border: '1px solid var(--linen-300)',
              background: 'var(--linen-50)',
            }}
          >
            <ConsentSignaturePad
              patientName={patient.full_name}
              onSigned={onSigned}
              onCancel={() => setShowSignaturePad(false)}
              isLoading={isSaving}
            />
          </div>
        )}
      </div>
    </section>
  )
}

// ── Wallet & Referrals tab (S9-12) ──────────────────────────────────────────

function ReferralsTab({ patientId }: { patientId: string }) {
  const codeQ   = useReferralCode(patientId)
  const walletQ = usePatientWallet(patientId)
  const [copied, setCopied] = useState(false)

  // Reset copied indicator after 2 seconds
  useEffect(() => {
    if (!copied) return
    const t = setTimeout(() => setCopied(false), 2000)
    return () => clearTimeout(t)
  }, [copied])

  const copyToClipboard = async () => {
    if (!codeQ.data?.referral_code) return
    try {
      await navigator.clipboard.writeText(codeQ.data.referral_code)
      setCopied(true)
    } catch {
      // Older browsers — fall back to a prompt
      window.prompt('Copy this referral code:', codeQ.data.referral_code)
    }
  }

  const shareViaWhatsApp = () => {
    if (!codeQ.data?.referral_code) return
    const message = encodeURIComponent(
      `Join me at HASTA — use my referral code ${codeQ.data.referral_code} ` +
      `at registration and we both earn credit.`,
    )
    window.open(`https://wa.me/?text=${message}`, '_blank', 'noopener')
  }

  return (
    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">

      {/* Wallet balance panel */}
      <Panel title="Wallet" icon={<Wallet size={13} />}>
        {walletQ.isLoading ? (
          <p className="text-sm" style={{ color: 'var(--ink-500)' }}>Loading…</p>
        ) : walletQ.isError ? (
          <p className="text-sm" style={{ color: 'var(--rose-700)' }}>
            Unable to load wallet
          </p>
        ) : (
          <>
            <div className="mb-3">
              <div
                className="text-xs uppercase tracking-wider mb-1"
                style={{ color: 'var(--ink-500)', letterSpacing: '0.06em' }}
              >
                Available balance
              </div>
              <div
                style={{
                  fontFamily: 'var(--font-display)',
                  fontSize: '36px',
                  fontWeight: 350,
                  color: 'var(--ink-900)',
                  letterSpacing: '-0.02em',
                  lineHeight: 1,
                }}
              >
                ₹{Number(walletQ.data?.balance ?? 0).toLocaleString('en-IN', {
                  minimumFractionDigits: 2,
                })}
              </div>
              <div className="text-xs mt-1" style={{ color: 'var(--ink-500)' }}>
                Lifetime earned: ₹
                {Number(walletQ.data?.lifetime_credit ?? 0).toLocaleString('en-IN', {
                  minimumFractionDigits: 2,
                })}
              </div>
            </div>
            {/* Recent activity */}
            {walletQ.data?.recent_entries && walletQ.data.recent_entries.length > 0 && (
              <div
                className="mt-4 pt-3"
                style={{ borderTop: '1px solid var(--linen-200)' }}
              >
                <div
                  className="text-xs uppercase tracking-wider mb-2"
                  style={{ color: 'var(--ink-500)', letterSpacing: '0.06em' }}
                >
                  Recent activity
                </div>
                <ul className="space-y-1">
                  {walletQ.data.recent_entries.slice(0, 5).map(e => {
                    const isCredit = e.kind.startsWith('CREDIT')
                    return (
                      <li
                        key={e.id}
                        className="flex items-center justify-between text-xs"
                      >
                        <div>
                          <span style={{ color: 'var(--ink-700)' }}>
                            {prettyKind(e.kind)}
                          </span>
                          {e.note && (
                            <span
                              className="ml-1"
                              style={{ color: 'var(--ink-500)' }}
                            >
                              · {e.note}
                            </span>
                          )}
                        </div>
                        <div
                          style={{
                            fontWeight: 500,
                            color: isCredit ? 'var(--mon-700)' : 'var(--ink-700)',
                          }}
                        >
                          {isCredit ? '+' : '−'} ₹{Number(e.amount).toLocaleString('en-IN')}
                        </div>
                      </li>
                    )
                  })}
                </ul>
              </div>
            )}
            {(!walletQ.data?.recent_entries || walletQ.data.recent_entries.length === 0) && (
              <p
                className="text-xs mt-2"
                style={{ color: 'var(--ink-500)', fontStyle: 'italic' }}
              >
                No activity yet. Share the referral code to start earning credit.
              </p>
            )}
          </>
        )}
      </Panel>

      {/* Referral code panel */}
      <Panel title="Referral Code" icon={<Gift size={13} />}>
        {codeQ.isLoading ? (
          <p className="text-sm" style={{ color: 'var(--ink-500)' }}>
            Minting code…
          </p>
        ) : codeQ.isError ? (
          <p className="text-sm" style={{ color: 'var(--rose-700)' }}>
            Unable to load referral code
          </p>
        ) : (
          <>
            <div
              className="text-xs uppercase tracking-wider mb-2"
              style={{ color: 'var(--ink-500)', letterSpacing: '0.06em' }}
            >
              Share this code
            </div>
            <div
              className="flex items-center justify-center p-4 rounded-md mb-3"
              style={{
                background: 'var(--linen-100)',
                border: '1px dashed var(--linen-400)',
                fontFamily: 'monospace',
                fontSize: '28px',
                letterSpacing: '0.18em',
                color: 'var(--ink-900)',
                fontWeight: 500,
              }}
            >
              {codeQ.data?.referral_code}
            </div>
            <div className="flex gap-2">
              <button
                onClick={copyToClipboard}
                className="flex-1 px-3 py-2 rounded-full transition-all duration-200 flex items-center justify-center gap-1.5"
                style={{
                  background: copied ? 'var(--mon-100)' : 'var(--ink-900)',
                  color:      copied ? 'var(--mon-800)' : 'var(--linen-50)',
                  fontSize: '12.5px',
                  fontWeight: 500,
                }}
              >
                {copied ? <Check size={14} /> : <Copy size={14} />}
                {copied ? 'Copied' : 'Copy code'}
              </button>
              <button
                onClick={shareViaWhatsApp}
                className="flex-1 px-3 py-2 rounded-full transition-all duration-200 flex items-center justify-center gap-1.5"
                style={{
                  background: 'white',
                  color:      'var(--ink-700)',
                  border:     '1px solid var(--linen-300)',
                  fontSize: '12.5px',
                  fontWeight: 500,
                }}
              >
                <Share2 size={14} />
                Share via WhatsApp
              </button>
            </div>
            <p
              className="text-xs mt-3"
              style={{ color: 'var(--ink-500)', lineHeight: 1.5 }}
            >
              When someone uses this code at registration and completes
              their first appointment, ₹500 is credited to this wallet.
            </p>
          </>
        )}
      </Panel>

    </div>
  )
}

function prettyKind(kind: string): string {
  switch (kind) {
    case 'CREDIT_REFERRAL': return 'Referral credit'
    case 'CREDIT_MANUAL':   return 'Manual credit'
    case 'DEBIT_REDEEM':    return 'POS redemption'
    case 'DEBIT_EXPIRY':    return 'Expired'
    case 'DEBIT_REVERSAL':  return 'Reversal'
    default:                return kind
  }
}

// ─── S16.6 — Marketing Consent Tab ──────────────────────────────────────────

function MarketingConsentTab({ patientId }: { patientId: string }) {
  const { data, isLoading, error } = useMarketingConsentHistory(patientId)

  if (isLoading) {
    return <div style={{ padding: 16, fontSize: 13, color: 'var(--ink-500)' }}>Loading…</div>
  }
  if (error) {
    return <div style={{ padding: 16, fontSize: 13, color: 'var(--color-red)' }}>Failed to load consent history.</div>
  }
  if (!data || data.length === 0) {
    return (
      <div style={{ padding: 16, fontSize: 13, color: 'var(--ink-500)' }}>
        No marketing preference changes recorded for this patient.
      </div>
    )
  }

  return (
    <div style={{ padding: 16, fontFamily: 'var(--font-sans)' }}>
      <div style={{ fontSize: 13, color: 'var(--ink-500)', marginBottom: 12, lineHeight: 1.5 }}>
        Every change to this patient's marketing channel preferences,
        across WhatsApp / email / SMS. The most recent change appears
        first. DPDP §6 audit record.
      </div>
      <div
        style={{
          background:   '#fff',
          border:       '1px solid var(--linen-300)',
          borderRadius: 'var(--radius-md)',
          overflow:     'hidden',
        }}
      >
        {data.map((entry, idx) => (
          <div
            key={entry.id}
            style={{
              display:        'grid',
              gridTemplateColumns: 'auto 1fr auto',
              gap:            12,
              padding:        '10px 14px',
              borderBottom:   idx === data.length - 1 ? 'none' : '1px solid var(--linen-300)',
              alignItems:     'center',
              fontSize:       13,
            }}
          >
            <span
              style={{
                fontFamily:   'var(--font-mono)',
                fontSize:     11,
                background:   'var(--linen-100)',
                color:        'var(--ink-700)',
                padding:      '2px 8px',
                borderRadius: 3,
                textTransform: 'uppercase',
              }}
            >
              {entry.channel}
            </span>
            <div>
              <div style={{ color: 'var(--ink-900)' }}>
                {entry.was_opted_out === false && entry.became_opted_out === true && 'Opted OUT'}
                {entry.was_opted_out === true  && entry.became_opted_out === false && 'Opted IN'}
                {entry.was_opted_out === entry.became_opted_out && 'No change'}
              </div>
              <div style={{ fontSize: 11, color: 'var(--ink-500)', marginTop: 2 }}>
                via <code style={{ fontFamily: 'var(--font-mono)' }}>{entry.source}</code>
                {entry.ip && ` · ${entry.ip}`}
                {entry.note && ` · ${entry.note}`}
              </div>
            </div>
            <div style={{ fontSize: 11, color: 'var(--ink-500)', fontFamily: 'var(--font-mono)' }}>
              {new Date(entry.changed_at).toLocaleString()}
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
