/**
 * HASTA — Clinical Workspace · Editorial Wellness
 *
 * The doctor's primary screen during a consultation. Orchestrates the
 * existing editors (SoapNoteEditor, TreatmentPlanEditor, DentalSittingPanel)
 * inside a premium page shell:
 *
 *   Sticky header  → back · patient identity · status · complete CTA
 *   ┌──────────────┬─────────────────────────────────┐
 *   │ Left rail    │  Tab bar                        │
 *   │ 320 px       │   SOAP · Plans · Dental         │
 *   │ ─ identity   │                                 │
 *   │ ─ encounter  │  Active editor (child)          │
 *   │ ─ med history│                                 │
 *   └──────────────┴─────────────────────────────────┘
 *
 * Data wiring preserved:
 *   useEncounterByAppointment · useEncounterById
 *   useUpdateEncounterStatus  · useCreateInvoiceFromEncounter
 *   useTreatmentPlansByEncounter · useTreatmentPlanById
 *   usePatient
 *
 * Child editors are rendered as-is — they'll inherit Phase 1 palette
 * automatically. Their own polish can come in a separate pass.
 */
import { useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { format } from 'date-fns'
import {
  ArrowLeft, Calendar, CheckCircle, ClipboardList, FileText,
  HeartPulse, Loader2, Mail, Phone, Plus, Stethoscope, User,
  ChevronDown,
} from 'lucide-react'
import {
  Dialog, DialogContent, DialogHeader, DialogTitle,
} from '@/components/ui/dialog'
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel,
  AlertDialogContent, AlertDialogDescription, AlertDialogFooter,
  AlertDialogHeader, AlertDialogTitle,
} from '@/components/ui/alert-dialog'

import {
  useEncounterByAppointment,
  useEncounterById,
  useUpdateEncounterStatus,
  useTreatmentPlansByEncounter,
  useTreatmentPlanById,
} from '../hooks/useClinical'
import { usePatient } from '@/api/patients'
import type {
  EncounterResponse,
  TreatmentPlanResponse,
  PlanType,
} from '../types/clinical.types'
import SoapNoteEditor from '../components/SoapNoteEditor'
import TreatmentPlanEditor from '../components/TreatmentPlanEditor'
import DentalSittingPanel from '../components/DentalSittingPanel'
import { useCreateInvoiceFromEncounter } from '@/api/invoices'
import { toast } from '@/hooks/use-toast'

// ── Tint helpers ─────────────────────────────────────────────────────────────

function encounterStatusTint(status: string): { bg: string; text: string; border: string; dot: string } {
  switch (status) {
    case 'IN_PROGRESS':
      return { bg: 'var(--gold-100)',   text: 'var(--gold-800)',   border: 'var(--gold-300)', dot: 'var(--gold-500)' }
    case 'COMPLETED':
      return { bg: 'var(--mon-100)',    text: 'var(--mon-800)',    border: 'var(--mon-200)',  dot: 'var(--mon-600)' }
    case 'CANCELLED':
      return { bg: 'var(--kumkum-50)',  text: 'var(--kumkum-700)', border: 'var(--kumkum-100)', dot: 'var(--kumkum-500)' }
    default:
      return { bg: 'var(--linen-200)',  text: 'var(--ink-700)',    border: 'var(--linen-400)', dot: 'var(--ink-400)' }
  }
}

function planTypeTint(type: PlanType): { bg: string; text: string } {
  switch (type) {
    case 'DENTAL':  return { bg: 'var(--mon-100)',    text: 'var(--mon-800)' }
    case 'SKIN':    return { bg: 'var(--kumkum-100)', text: 'var(--kumkum-700)' }
    case 'HAIR':    return { bg: 'var(--gold-100)',   text: 'var(--gold-800)' }
    case 'GENERAL':
    default:        return { bg: 'var(--linen-200)',  text: 'var(--ink-700)' }
  }
}

function initials(name?: string | null): string {
  if (!name) return '—'
  return name.split(' ').filter(Boolean).slice(0, 2).map(w => w[0]!.toUpperCase()).join('')
}

function avatarGradient(id: string): string {
  const g = [
    'linear-gradient(135deg, var(--mon-500), var(--mon-700))',
    'linear-gradient(135deg, var(--gold-400), var(--gold-600))',
    'linear-gradient(135deg, var(--kumkum-400), var(--kumkum-600))',
    'linear-gradient(135deg, var(--mon-400), var(--mon-600))',
  ]
  let h = 0
  for (let i = 0; i < id.length; i++) h = (h * 31 + id.charCodeAt(i)) | 0
  return g[Math.abs(h) % g.length]
}

function calcAge(dob?: string | null): string {
  if (!dob) return '—'
  const birth = new Date(dob)
  const now = new Date()
  let age = now.getFullYear() - birth.getFullYear()
  const m = now.getMonth() - birth.getMonth()
  if (m < 0 || (m === 0 && now.getDate() < birth.getDate())) age -= 1
  return `${age} yrs`
}

// ═══════════════════════════════════════════════════════════════════════════
//  Left rail · identity + encounter + medical history
// ═══════════════════════════════════════════════════════════════════════════

function LeftRail({ encounter }: { encounter: EncounterResponse }) {
  const { data: patient } = usePatient(encounter.patientId, { staleTime: 60_000 })

  /* S35-FIX: annotated as `unknown` in the value slot. MedicalHistory types
     these as string[], which narrowed the else-branch below to `never` and
     made `.trim()`/`.split()` type errors. The guard is deliberate — this JSONB
     column has historically held comma-joined strings on older rows — so the
     fix is to widen the tuple rather than delete the defensive branch. */
  const medHistoryGroups: ReadonlyArray<readonly [string, unknown, string]> =
    patient?.medical_history
      ? ([
          ['Allergies',   patient.medical_history.allergies,   'kumkum'] as const,
          ['Conditions',  patient.medical_history.conditions,  'gold']   as const,
          ['Medications', patient.medical_history.medications, 'monsoon'] as const,
        ])
      : []

  return (
    <aside className="space-y-4">
      {/* Identity */}
      <section
        className="rounded-2xl overflow-hidden"
        style={{
          background: 'white',
          border: '1px solid var(--linen-300)',
          boxShadow: 'var(--shadow-sm)',
        }}
      >
        <div className="p-5">
          <div className="flex items-start gap-3.5">
            <div
              className="w-14 h-14 rounded-full flex items-center justify-center text-[15px] font-semibold shrink-0"
              style={{
                background: avatarGradient(encounter.patientId),
                color: 'var(--linen-50)',
                letterSpacing: '0.02em',
                boxShadow: '0 2px 6px rgba(11,24,17,0.2), 0 0 0 3px var(--linen-50), 0 0 0 4px var(--linen-300)',
              }}
            >
              {initials(patient?.full_name ?? encounter.patientName)}
            </div>
            <div className="min-w-0 flex-1">
              <h3
                className="truncate"
                style={{
                  fontFamily: 'var(--font-display)',
                  fontSize: '18px',
                  fontWeight: 400,
                  color: 'var(--ink-900)',
                  letterSpacing: '-0.015em',
                  lineHeight: 1.2,
                }}
              >
                {patient?.full_name ?? encounter.patientName}
              </h3>
              {patient?.hac_code && (
                <p
                  className="mt-1"
                  style={{
                    fontFamily: 'var(--font-mono)',
                    fontSize: '11px',
                    color: 'var(--mon-700)',
                    letterSpacing: '0.04em',
                  }}
                >
                  {patient.hac_code}
                </p>
              )}
            </div>
          </div>

          <div
            className="mt-4 grid grid-cols-2"
            style={{ borderTop: '1px solid var(--linen-200)' }}
          >
            <MetaStat label="Gender" value={patient?.gender ?? '—'} />
            <div style={{ borderLeft: '1px solid var(--linen-200)' }}>
              <MetaStat label="Age" value={calcAge(patient?.dob)} />
            </div>
          </div>
        </div>

        {(patient?.phone || patient?.email) && (
          <div
            className="px-5 py-4 space-y-2"
            style={{
              borderTop: '1px solid var(--linen-200)',
              background: 'var(--linen-50)',
            }}
          >
            {patient.phone && (
              <ContactRow icon={<Phone size={12} />} value={patient.phone} />
            )}
            {patient.email && (
              <ContactRow icon={<Mail size={12} />} value={patient.email} />
            )}
          </div>
        )}
      </section>

      {/* Encounter snapshot */}
      <section
        className="rounded-2xl p-5"
        style={{
          background: 'white',
          border: '1px solid var(--linen-300)',
          boxShadow: 'var(--shadow-sm)',
        }}
      >
        <SectionLabel>Encounter</SectionLabel>

        <div className="mt-3 space-y-3">
          <MetaLine
            icon={<Calendar size={12} />}
            label="Date"
            value={
              <span style={{ fontFamily: 'var(--font-mono)', fontSize: '12px' }}>
                {format(new Date(encounter.encounterDate), 'd MMM yyyy')}
              </span>
            }
          />
          <MetaLine
            icon={<User size={12} />}
            label="Practitioner"
            value={
              <span>
                {encounter.doctorName
                  ? <>Dr. {encounter.doctorName}</>
                  : <span style={{ color: 'var(--ink-400)', fontStyle: 'italic' }}>Unassigned</span>}
              </span>
            }
          />
          <div className="flex items-start gap-2.5">
            <HeartPulse
              size={12}
              className="mt-1 shrink-0"
              style={{ color: 'var(--ink-300)' }}
            />
            <div className="min-w-0 flex-1">
              <div
                style={{
                  fontSize: '10px',
                  fontWeight: 600,
                  letterSpacing: '0.12em',
                  textTransform: 'uppercase',
                  color: 'var(--ink-400)',
                }}
              >
                Chief complaint
              </div>
              <p
                className="mt-1"
                style={{
                  fontSize: '12.5px',
                  color: encounter.chiefComplaint ? 'var(--ink-800)' : 'var(--ink-400)',
                  fontStyle: encounter.chiefComplaint ? 'normal' : 'italic',
                  letterSpacing: '-0.005em',
                  lineHeight: 1.5,
                }}
              >
                {encounter.chiefComplaint || 'Not captured yet.'}
              </p>
            </div>
          </div>
        </div>

        <div
          className="mt-4 pt-4 grid grid-cols-2 gap-3"
          style={{ borderTop: '1px solid var(--linen-200)' }}
        >
          <ProgressChip
            label="SOAP"
            value={encounter.hasSoapNote ? 'Saved' : 'Pending'}
            done={encounter.hasSoapNote}
          />
          <ProgressChip
            label="Plans"
            value={String(encounter.treatmentPlanCount)}
            done={encounter.treatmentPlanCount > 0}
          />
        </div>
      </section>

      {/* Medical history */}
      {medHistoryGroups.length > 0 && (
        <section
          className="rounded-2xl p-5"
          style={{
            background: 'white',
            border: '1px solid var(--linen-300)',
            boxShadow: 'var(--shadow-sm)',
          }}
        >
          <SectionLabel>Medical history</SectionLabel>

          <div className="mt-4 space-y-4">
            {medHistoryGroups.map(([label, raw, tone]) => {
              const values: string[] = Array.isArray(raw)
                ? raw
                : typeof raw === 'string' && raw.trim()
                  ? raw.split(',').map((s: string) => s.trim()).filter(Boolean)
                  : []
              return (
                <HistoryGroup
                  key={label}
                  label={label}
                  items={values}
                  tone={tone as 'kumkum' | 'gold' | 'monsoon'}
                />
              )
            })}
          </div>
        </section>
      )}
    </aside>
  )
}

function MetaStat({ label, value }: { label: string; value: string }) {
  return (
    <div className="py-3 pl-0 pr-3">
      <div
        style={{
          fontSize: '9.5px',
          fontWeight: 600,
          letterSpacing: '0.14em',
          textTransform: 'uppercase',
          color: 'var(--ink-400)',
        }}
      >
        {label}
      </div>
      <div
        className="mt-1"
        style={{
          fontSize: '13px',
          color: 'var(--ink-900)',
          fontWeight: 500,
          letterSpacing: '-0.005em',
        }}
      >
        {value}
      </div>
    </div>
  )
}

function ContactRow({ icon, value }: { icon: React.ReactNode; value: string }) {
  return (
    <div
      className="flex items-center gap-2 min-w-0"
      style={{ fontSize: '12px', color: 'var(--ink-600)' }}
    >
      <span className="shrink-0" style={{ color: 'var(--ink-400)' }}>{icon}</span>
      <span className="truncate" style={{ letterSpacing: '-0.005em' }}>{value}</span>
    </div>
  )
}

function MetaLine({
  icon, label, value,
}: {
  icon: React.ReactNode
  label: string
  value: React.ReactNode
}) {
  return (
    <div className="flex items-start gap-2.5">
      <span className="mt-1 shrink-0" style={{ color: 'var(--ink-300)' }}>{icon}</span>
      <div className="min-w-0 flex-1">
        <div
          style={{
            fontSize: '10px',
            fontWeight: 600,
            letterSpacing: '0.12em',
            textTransform: 'uppercase',
            color: 'var(--ink-400)',
          }}
        >
          {label}
        </div>
        <div
          className="mt-0.5"
          style={{ fontSize: '12.5px', color: 'var(--ink-800)', letterSpacing: '-0.005em' }}
        >
          {value}
        </div>
      </div>
    </div>
  )
}

function SectionLabel({ children }: { children: React.ReactNode }) {
  return (
    <p
      style={{
        fontSize: '10px',
        fontWeight: 600,
        letterSpacing: '0.14em',
        color: 'var(--ink-400)',
        textTransform: 'uppercase',
      }}
    >
      {children}
    </p>
  )
}

function ProgressChip({
  label, value, done,
}: {
  label: string
  value: string
  done: boolean
}) {
  return (
    <div
      className="rounded-lg px-3 py-2"
      style={{
        background: done ? 'var(--mon-100)' : 'var(--linen-100)',
        border: `1px solid ${done ? 'var(--mon-200)' : 'var(--linen-300)'}`,
      }}
    >
      <div
        style={{
          fontSize: '9.5px',
          fontWeight: 600,
          letterSpacing: '0.14em',
          textTransform: 'uppercase',
          color: done ? 'var(--mon-700)' : 'var(--ink-400)',
        }}
      >
        {label}
      </div>
      <div
        className="mt-1"
        style={{
          fontSize: '13px',
          fontWeight: 500,
          color: done ? 'var(--mon-800)' : 'var(--ink-700)',
          letterSpacing: '-0.005em',
        }}
      >
        {value}
      </div>
    </div>
  )
}

function HistoryGroup({
  label, items, tone,
}: {
  label: string
  items: string[]
  tone: 'kumkum' | 'gold' | 'monsoon'
}) {
  const colors = {
    kumkum:  { bg: 'var(--kumkum-50)',  text: 'var(--kumkum-700)', border: 'var(--kumkum-100)' },
    gold:    { bg: 'var(--gold-100)',   text: 'var(--gold-800)',   border: 'var(--gold-300)' },
    monsoon: { bg: 'var(--mon-100)',    text: 'var(--mon-800)',    border: 'var(--mon-200)' },
  }[tone]

  return (
    <div>
      <p
        className="mb-2"
        style={{
          fontSize: '10px',
          fontWeight: 600,
          letterSpacing: '0.12em',
          textTransform: 'uppercase',
          color: 'var(--ink-400)',
        }}
      >
        {label}
      </p>
      {items.length === 0 ? (
        <p style={{ fontSize: '11.5px', color: 'var(--ink-400)', fontStyle: 'italic' }}>
          None recorded
        </p>
      ) : (
        <div className="flex flex-wrap gap-1.5">
          {items.map((v, i) => (
            <span
              key={`${label}-${i}-${v}`}
              className="inline-flex items-center px-2 py-0.5 rounded-full"
              style={{
                background: colors.bg,
                color: colors.text,
                border: `1px solid ${colors.border}`,
                fontSize: '11px',
                fontWeight: 450,
                letterSpacing: '-0.005em',
              }}
            >
              {v}
            </span>
          ))}
        </div>
      )}
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Tab bar
// ═══════════════════════════════════════════════════════════════════════════

type TabKey = 'soap' | 'plans' | 'dental'

function TabBar({
  value, onChange, planCount, showDental,
}: {
  value: TabKey
  onChange: (k: TabKey) => void
  planCount: number
  showDental: boolean
}) {
  const items: { key: TabKey; label: string; icon: React.ReactNode; badge?: number }[] = [
    { key: 'soap',  label: 'SOAP note',      icon: <FileText size={14} /> },
    { key: 'plans', label: 'Treatment plans', icon: <ClipboardList size={14} />, badge: planCount },
  ]
  if (showDental) {
    items.push({ key: 'dental', label: 'Dental sittings', icon: <Stethoscope size={14} /> })
  }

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
            {it.badge != null && it.badge > 0 && (
              <span
                className="inline-flex items-center justify-center w-4 h-4 rounded-full text-[10px] font-semibold"
                style={{
                  background: active ? 'var(--gold-400)' : 'var(--mon-600)',
                  color: 'var(--linen-50)',
                }}
              >
                {it.badge}
              </span>
            )}
          </button>
        )
      })}
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Workspace (full screen when encounter loaded)
// ═══════════════════════════════════════════════════════════════════════════

function WorkspaceTabs({ encounter }: { encounter: EncounterResponse }) {
  const navigate = useNavigate()
  const [tab, setTab] = useState<TabKey>('soap')
  const [selectedPlanId, setSelectedPlanId] = useState<string | undefined>()
  const [showNewPlan, setShowNewPlan] = useState(false)
  const [confirmComplete, setConfirmComplete] = useState(false)

  const { data: plans = [], isLoading: plansLoading } = useTreatmentPlansByEncounter(encounter.encounterId)
  const { data: selectedPlan } = useTreatmentPlanById(selectedPlanId)
  const { mutate: updateStatus, isPending: statusPending } = useUpdateEncounterStatus(encounter.encounterId)
  const createInvoice = useCreateInvoiceFromEncounter(encounter.encounterId)

  const isDentalPlan = selectedPlan?.planType === 'DENTAL'
  const isCompleted  = encounter.status === 'COMPLETED'
  const statusInfo   = encounterStatusTint(encounter.status)

  return (
    <div
      className="page-fade min-h-full"
      style={{ background: 'var(--linen-50)' }}
    >
      {/* ── Sticky header ───────────────────────────────────────────────── */}
      <div
        className="sticky top-0 z-10"
        style={{
          background: 'rgba(253, 251, 246, 0.90)',
          borderBottom: '1px solid var(--linen-300)',
          backdropFilter: 'saturate(140%) blur(12px)',
          WebkitBackdropFilter: 'saturate(140%) blur(12px)',
        }}
      >
        <div className="max-w-[1500px] mx-auto px-6 lg:px-8 py-4 flex items-center justify-between gap-4 flex-wrap">
          <div className="flex items-center gap-3 min-w-0">
            <button
              onClick={() => navigate('/appointments')}
              className="w-9 h-9 rounded-full flex items-center justify-center transition-colors duration-decisive shrink-0"
              style={{
                color: 'var(--ink-500)',
                background: 'white',
                border: '1px solid var(--linen-300)',
              }}
              onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-100)' }}
              onMouseLeave={(e) => { e.currentTarget.style.background = 'white' }}
              aria-label="Back to appointments"
            >
              <ArrowLeft size={14} />
            </button>

            <div className="min-w-0">
              <div className="flex items-center gap-2.5 flex-wrap">
                <h1
                  className="truncate"
                  style={{
                    fontFamily: 'var(--font-display)',
                    fontSize: '22px',
                    fontWeight: 400,
                    color: 'var(--ink-900)',
                    letterSpacing: '-0.015em',
                    lineHeight: 1.15,
                  }}
                >
                  {encounter.patientName}
                </h1>
                <span
                  className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full"
                  style={{
                    background: statusInfo.bg,
                    color: statusInfo.text,
                    border: `1px solid ${statusInfo.border}`,
                    fontSize: '10.5px',
                    fontWeight: 500,
                    letterSpacing: '0.06em',
                    textTransform: 'uppercase',
                  }}
                >
                  <span
                    className="w-1.5 h-1.5 rounded-full"
                    style={{ background: statusInfo.dot }}
                  />
                  {encounter.status.replace('_', ' ').toLowerCase()}
                </span>
              </div>
              <div
                className="mt-1 flex items-center gap-2 flex-wrap"
                style={{ fontSize: '12px', color: 'var(--ink-500)' }}
              >
                <span className="flex items-center gap-1">
                  <User size={11} style={{ color: 'var(--ink-400)' }} />
                  {encounter.doctorName ? <>Dr. {encounter.doctorName}</> : 'Unassigned'}
                </span>
                <span style={{ color: 'var(--ink-300)' }}>·</span>
                <span
                  className="flex items-center gap-1"
                  style={{ fontFamily: 'var(--font-mono)', fontSize: '11.5px' }}
                >
                  <Calendar size={11} style={{ color: 'var(--ink-400)' }} />
                  {format(new Date(encounter.encounterDate), 'd MMM yyyy')}
                </span>
                {encounter.chiefComplaint && (
                  <>
                    <span style={{ color: 'var(--ink-300)' }}>·</span>
                    <span
                      className="truncate max-w-[280px]"
                      style={{
                        fontFamily: 'var(--font-display)',
                        fontStyle: 'italic',
                        color: 'var(--ink-600)',
                        fontSize: '12.5px',
                      }}
                    >
                      “{encounter.chiefComplaint}”
                    </span>
                  </>
                )}
              </div>
            </div>
          </div>

          {encounter.status === 'IN_PROGRESS' && (
            <button
              onClick={() => setConfirmComplete(true)}
              disabled={statusPending}
              className="inline-flex items-center gap-2 rounded-full px-4 py-2 text-[12.5px] font-medium transition-all duration-considered ease-considered active:scale-[.98] disabled:opacity-50"
              style={{
                background: 'var(--mon-800)',
                color: 'var(--linen-50)',
                boxShadow: '0 1px 2px rgba(11,24,17,0.3)',
                letterSpacing: '-0.005em',
              }}
            >
              <CheckCircle size={13} />
              Complete & generate invoice
            </button>
          )}
        </div>
      </div>

      {/* ── Body ────────────────────────────────────────────────────────── */}
      <div className="max-w-[1500px] mx-auto px-6 lg:px-8 py-6 grid grid-cols-1 xl:grid-cols-[320px_minmax(0,1fr)] gap-5">
        <LeftRail encounter={encounter} />

        <div className="min-w-0">
          <div className="flex items-center justify-between gap-3 mb-4 flex-wrap">
            <TabBar
              value={tab}
              onChange={setTab}
              planCount={plans.length}
              showDental={Boolean(isDentalPlan)}
            />
          </div>

          {/* SOAP */}
          {tab === 'soap' && (
            <EditorShell>
              <SoapNoteEditor
                encounterId={encounter.encounterId}
                readOnly={isCompleted}
              />
            </EditorShell>
          )}

          {/* Plans */}
          {tab === 'plans' && (
            <div className="space-y-4">
              <div className="flex items-center gap-3 flex-wrap">
                {plans.length > 0 && (
                  <PlanSelect
                    plans={plans}
                    selectedPlanId={selectedPlanId}
                    onSelect={(id) => setSelectedPlanId(id)}
                  />
                )}
                {encounter.status === 'IN_PROGRESS' && (
                  <button
                    onClick={() => { setSelectedPlanId(undefined); setShowNewPlan(true) }}
                    className="inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-[12.5px] font-medium transition-all duration-considered ease-considered active:scale-[.98]"
                    style={{
                      background: 'var(--mon-800)',
                      color: 'var(--linen-50)',
                      boxShadow: '0 1px 2px rgba(11,24,17,0.3)',
                      letterSpacing: '-0.005em',
                    }}
                  >
                    <Plus size={13} />
                    New plan
                  </button>
                )}
              </div>

              <Dialog open={showNewPlan} onOpenChange={setShowNewPlan}>
                <DialogContent className="max-w-4xl max-h-[85vh] overflow-y-auto">
                  <DialogHeader>
                    <DialogTitle
                      style={{
                        fontFamily: 'var(--font-display)',
                        fontSize: '22px',
                        fontWeight: 400,
                        color: 'var(--ink-900)',
                        letterSpacing: '-0.015em',
                      }}
                    >
                      Create treatment plan
                    </DialogTitle>
                  </DialogHeader>
                  <TreatmentPlanEditor
                    patientId={encounter.patientId}
                    branchId={encounter.branchId}
                    doctorId={encounter.doctorId}
                    encounterId={encounter.encounterId}
                    onSaved={(plan: TreatmentPlanResponse) => {
                      setShowNewPlan(false)
                      setSelectedPlanId(plan.planId)
                    }}
                  />
                </DialogContent>
              </Dialog>

              {selectedPlan && (
                <EditorShell>
                  <TreatmentPlanEditor
                    patientId={encounter.patientId}
                    branchId={encounter.branchId}
                    doctorId={encounter.doctorId}
                    encounterId={encounter.encounterId}
                    existing={selectedPlan}
                    readOnly={isCompleted}
                    onSaved={() => {}}
                  />
                </EditorShell>
              )}

              {!plansLoading && plans.length === 0 && !showNewPlan && (
                <EditorShell>
                  <div className="py-12 px-6 text-center">
                    <div
                      className="w-12 h-12 rounded-full mx-auto flex items-center justify-center mb-4"
                      style={{ background: 'var(--linen-200)', color: 'var(--ink-400)' }}
                    >
                      <ClipboardList size={18} />
                    </div>
                    <p
                      style={{
                        fontFamily: 'var(--font-display)',
                        fontSize: '17px',
                        color: 'var(--ink-800)',
                        letterSpacing: '-0.01em',
                      }}
                    >
                      No treatment plans yet
                    </p>
                    <p
                      className="mt-1.5 max-w-xs mx-auto"
                      style={{ fontSize: '12.5px', color: 'var(--ink-500)', lineHeight: 1.55 }}
                    >
                      Build a structured plan for this consultation so the patient's journey is trackable end-to-end.
                    </p>
                    {encounter.status === 'IN_PROGRESS' && (
                      <button
                        onClick={() => setShowNewPlan(true)}
                        className="mt-5 inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-[12.5px] font-medium"
                        style={{
                          background: 'var(--mon-700)',
                          color: 'var(--linen-50)',
                          boxShadow: '0 1px 2px rgba(11,24,17,0.3)',
                        }}
                      >
                        <Plus size={13} />
                        Create first plan
                      </button>
                    )}
                  </div>
                </EditorShell>
              )}
            </div>
          )}

          {/* Dental */}
          {tab === 'dental' && isDentalPlan && selectedPlan && (
            <EditorShell>
              <DentalSittingPanel
                planId={selectedPlan.planId}
                patientId={encounter.patientId}
                branchId={encounter.branchId}
                doctorId={encounter.doctorId}
                encounterId={encounter.encounterId}
                readOnly={isCompleted}
              />
            </EditorShell>
          )}
        </div>
      </div>

      {/* ── Complete encounter confirmation ───────────────────────────── */}
      <AlertDialog open={confirmComplete} onOpenChange={setConfirmComplete}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle
              style={{
                fontFamily: 'var(--font-display)',
                fontSize: '20px',
                fontWeight: 400,
                color: 'var(--ink-900)',
                letterSpacing: '-0.015em',
              }}
            >
              Complete this consultation?
            </AlertDialogTitle>
            <AlertDialogDescription style={{ color: 'var(--ink-600)', lineHeight: 1.55 }}>
              SOAP notes and treatment plans become read-only after
              completion. A draft invoice will be generated automatically.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Not yet</AlertDialogCancel>
            <AlertDialogAction
              style={{
                background: 'var(--mon-800)',
                color: 'var(--linen-50)',
                letterSpacing: '-0.005em',
              }}
              onClick={async () => {
                updateStatus({ status: 'COMPLETED' })
                try {
                  const inv = await createInvoice.mutateAsync()
                  toast({
                    title: 'Consultation completed',
                    description: 'Invoice draft created successfully.',
                  })
                  navigate(`/invoices?invoiceId=${inv.invoiceId}`)
                } catch (e) {
                  toast({
                    title: 'Consultation completed',
                    description: 'Invoice could not be generated automatically.',
                    variant: 'destructive',
                  })
                }
                setConfirmComplete(false)
              }}
            >
              Yes, complete
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}

function EditorShell({ children }: { children: React.ReactNode }) {
  return (
    <section
      className="rounded-2xl overflow-hidden"
      style={{
        background: 'white',
        border: '1px solid var(--linen-300)',
        boxShadow: 'var(--shadow-sm)',
      }}
    >
      <div className="p-5 lg:p-6">{children}</div>
    </section>
  )
}

function PlanSelect({
  plans, selectedPlanId, onSelect,
}: {
  plans: TreatmentPlanResponse[]
  selectedPlanId?: string
  onSelect: (id: string) => void
}) {
  const selected = plans.find(p => String(p.planId) === String(selectedPlanId))

  return (
    <div className="relative min-w-[260px]">
      <select
        value={selectedPlanId ? String(selectedPlanId) : ''}
        onChange={(e) => onSelect(e.target.value)}
        className="appearance-none w-full rounded-full pl-3.5 pr-9 py-2 text-[12.5px] cursor-pointer transition-shadow duration-considered"
        style={{
          background: 'white',
          border: '1px solid var(--linen-300)',
          color: selected ? 'var(--ink-800)' : 'var(--ink-400)',
          letterSpacing: '-0.005em',
          boxShadow: 'var(--shadow-xs)',
        }}
        onFocus={(e) => {
          e.currentTarget.style.borderColor = 'var(--mon-500)'
          e.currentTarget.style.boxShadow = '0 0 0 3px rgba(46,79,61,0.14)'
        }}
        onBlur={(e) => {
          e.currentTarget.style.borderColor = 'var(--linen-300)'
          e.currentTarget.style.boxShadow = 'var(--shadow-xs)'
        }}
      >
        <option value="">Select a treatment plan…</option>
        {plans.map((p) => (
          <option key={p.planId} value={String(p.planId)}>
            {p.planType} · {p.planName} · {p.status}
          </option>
        ))}
      </select>
      <ChevronDown
        size={13}
        className="absolute right-3 top-1/2 -translate-y-1/2 pointer-events-none"
        style={{ color: 'var(--ink-400)' }}
      />
      {selected && (
        <div
          className="absolute left-3.5 top-1/2 -translate-y-1/2 flex items-center gap-1.5 pointer-events-none"
          style={{ background: 'white', paddingRight: 8 }}
        >
          <span
            className="inline-flex items-center px-1.5 py-0.5 rounded-full"
            style={{
              background: planTypeTint(selected.planType as PlanType).bg,
              color:      planTypeTint(selected.planType as PlanType).text,
              fontSize: '9.5px',
              fontWeight: 600,
              letterSpacing: '0.1em',
              textTransform: 'uppercase',
            }}
          >
            {selected.planType}
          </span>
        </div>
      )}
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Top-level page wrapper — unchanged logic from previous file
// ═══════════════════════════════════════════════════════════════════════════

export default function ClinicalWorkspacePage() {
  const [searchParams] = useSearchParams()
  const appointmentId = searchParams.get('appointmentId') ?? undefined
  const encounterId   = searchParams.get('encounterId') ?? undefined

  const { data: encounterByAppt, isLoading: loadingByAppt, error: apptError } = useEncounterByAppointment(appointmentId)
  const { data: encounterById,   isLoading: loadingById }                     = useEncounterById(encounterId)
  const encounter  = encounterByAppt ?? encounterById
  const isLoading  = loadingByAppt || loadingById
  const showCreate = appointmentId && !isLoading && apptError

  if (isLoading) {
    return (
      <div
        className="flex flex-col items-center justify-center h-full gap-3"
        style={{ background: 'var(--linen-50)', color: 'var(--ink-400)' }}
      >
        <Loader2 size={28} className="animate-spin" style={{ color: 'var(--mon-600)' }} />
        <span style={{ fontSize: '13px' }}>Loading clinical workspace…</span>
      </div>
    )
  }

  if (!appointmentId && !encounterId) {
    return <EmptyState
      title="Open via an appointment or encounter link"
      body="From Appointments, check in the patient and press Start Consultation — you'll land here."
    />
  }

  if (showCreate) {
    return <EmptyState
      title="Consultation not started yet"
      body="Go back to Appointments and use Start Consultation after checking in the patient."
    />
  }

  if (!encounter) return null
  return <WorkspaceTabs encounter={encounter} />
}

function EmptyState({ title, body }: { title: string; body: string }) {
  return (
    <div
      className="flex flex-col items-center justify-center h-full px-6 text-center"
      style={{ background: 'var(--linen-50)' }}
    >
      <div
        className="w-14 h-14 rounded-full flex items-center justify-center mb-4"
        style={{ background: 'var(--linen-200)', color: 'var(--ink-400)' }}
      >
        <Stethoscope size={22} />
      </div>
      <p
        style={{
          fontFamily: 'var(--font-display)',
          fontSize: '20px',
          color: 'var(--ink-800)',
          letterSpacing: '-0.015em',
          lineHeight: 1.2,
        }}
      >
        {title}
      </p>
      <p
        className="mt-2 max-w-sm"
        style={{ fontSize: '13px', color: 'var(--ink-500)', lineHeight: 1.6 }}
      >
        {body}
      </p>
    </div>
  )
}
