/**
 * HASTA — Dental Sitting Panel · Editorial Wellness
 *
 * Manages the sequence of sittings for a dental treatment plan.
 * - Header with sitting count, New sitting CTA
 * - Timeline-style list: each sitting is a warm card with a Fraunces
 *   sitting number, status pill, date · duration · procedure count
 * - Expanded detail: procedures list · clinical notes · next-visit
 *   instructions highlighted in Gold
 * - New/edit form inlines with ToothChart + procedure editor
 *
 * Preserves:
 *   useDentalSittingsByPlan   GET /clinical/dental/plans/:id/sittings
 *   useCreateDentalSitting    POST /clinical/dental/sittings
 *   useUpdateDentalSitting    PUT /clinical/dental/sittings/:id
 *   useUpdateSittingStatus    PATCH /clinical/dental/sittings/:id/status
 *   useDeleteDentalSitting    (side effect warm-up)
 */
import React, { useState } from 'react'
import { useFieldArray, useForm, Controller } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { format } from 'date-fns'
import {
  Plus, ChevronDown, ChevronRight, Calendar, Clock, Trash2, Save,
  Play, Pencil, FileText, Wand2, X, Loader2,
} from 'lucide-react'
import {
  useDentalSittingsByPlan,
  useCreateDentalSitting,
  useUpdateDentalSitting,
  useUpdateSittingStatus,
  useDeleteDentalSitting,
} from '../hooks/useClinical'
import type { DentalSittingResponse, SittingStatus, ProcedureStatus } from '../types/clinical.types'
import ToothChart from './ToothChart'
import { cn } from '@/lib/utils'

// ── Schemas (preserved verbatim) ─────────────────────────────────────────────

const itemSchema = z.object({
  toothNumber:   z.string().optional(),
  quadrant:      z.string().optional(),
  surface:       z.string().optional(),
  procedureName: z.string().min(1, 'Required'),
  procedureCode: z.string().optional(),
  status:        z.string().optional(),
  notes:         z.string().optional(),
  amount:        z.coerce.number().min(0).optional(),
})

const schema = z.object({
  sittingDate:    z.string().min(1, 'Required'),
  durationMins:   z.coerce.number().min(1).optional(),
  chiefComplaint: z.string().max(500).optional(),
  clinicalNotes:  z.string().optional(),
  nextVisitNotes: z.string().max(500).optional(),
  sittingItems:   z.array(itemSchema),
})

type FormValues = z.infer<typeof schema>

// ── Tint table ───────────────────────────────────────────────────────────────

function sittingStatusTint(status: SittingStatus | string): { bg: string; text: string; border: string; dot: string } {
  switch (status) {
    case 'SCHEDULED':
      return { bg: 'var(--linen-200)',  text: 'var(--ink-700)',    border: 'var(--linen-400)', dot: 'var(--ink-400)' }
    case 'IN_PROGRESS':
      return { bg: 'var(--gold-100)',   text: 'var(--gold-800)',   border: 'var(--gold-300)',  dot: 'var(--gold-500)' }
    case 'COMPLETED':
      return { bg: 'var(--mon-100)',    text: 'var(--mon-800)',    border: 'var(--mon-200)',   dot: 'var(--mon-600)' }
    case 'MISSED':
      return { bg: 'var(--kumkum-50)',  text: 'var(--kumkum-700)', border: 'var(--kumkum-100)', dot: 'var(--kumkum-500)' }
    case 'CANCELLED':
      return { bg: 'var(--linen-100)',  text: 'var(--ink-400)',    border: 'var(--linen-300)', dot: 'var(--ink-300)' }
    default:
      return { bg: 'var(--linen-200)',  text: 'var(--ink-700)',    border: 'var(--linen-400)', dot: 'var(--ink-400)' }
  }
}

function procedureStatusTint(status: string): { bg: string; text: string } {
  switch (status) {
    case 'COMPLETED':   return { bg: 'var(--mon-100)',    text: 'var(--mon-800)' }
    case 'DEFERRED':    return { bg: 'var(--gold-100)',   text: 'var(--gold-800)' }
    case 'PENDING':
    default:            return { bg: 'var(--linen-200)',  text: 'var(--ink-700)' }
  }
}

function fmtRupees(n: number): string {
  return `₹${n.toLocaleString('en-IN', { minimumFractionDigits: 0, maximumFractionDigits: 2 })}`
}

// ═══════════════════════════════════════════════════════════════════════════
//  Main panel
// ═══════════════════════════════════════════════════════════════════════════

interface Props {
  planId: string
  patientId: string
  branchId: string
  doctorId: string
  encounterId?: string
  readOnly?: boolean
}

export default function DentalSittingPanel({
  planId, patientId, branchId, doctorId, encounterId, readOnly = false,
}: Props) {
  const { data: sittings = [], isLoading } = useDentalSittingsByPlan(planId)
  useDeleteDentalSitting()

  const [showForm, setShowForm]       = useState(false)
  const [editSitting, setEditSitting] = useState<DentalSittingResponse | null>(null)
  const [openSittings, setOpenSittings] = useState<Set<string>>(new Set())

  const toggleOpen = (id: string) => {
    setOpenSittings(prev => {
      const next = new Set(prev)
      next.has(id) ? next.delete(id) : next.add(id)
      return next
    })
  }

  if (isLoading) {
    return (
      <div
        className="flex items-center justify-center gap-2 py-12"
        style={{ color: 'var(--ink-400)', fontSize: '13px' }}
      >
        <Loader2 size={14} className="animate-spin" />
        Loading sittings…
      </div>
    )
  }

  return (
    <div className="space-y-5">
      {/* ── Header ────────────────────────────────────────────────────── */}
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div>
          <h3
            style={{
              fontFamily: 'var(--font-display)',
              fontSize: '18px',
              fontWeight: 400,
              color: 'var(--ink-900)',
              letterSpacing: '-0.015em',
              lineHeight: 1.15,
            }}
          >
            Dental sittings
          </h3>
          <p className="mt-0.5" style={{ fontSize: '12px', color: 'var(--ink-500)' }}>
            {sittings.length === 0
              ? 'No sittings scheduled yet.'
              : `${sittings.length} ${sittings.length === 1 ? 'sitting' : 'sittings'} across this plan.`}
          </p>
        </div>

        {!readOnly && !showForm && (
          <button
            type="button"
            onClick={() => setShowForm(true)}
            className="inline-flex items-center gap-2 rounded-full px-4 py-2 text-[12.5px] font-medium transition-all duration-considered ease-considered active:scale-[.98]"
            style={{
              background: 'var(--mon-800)',
              color: 'var(--linen-50)',
              boxShadow: '0 1px 2px rgba(11,24,17,0.3)',
              letterSpacing: '-0.005em',
            }}
          >
            <Plus size={13} />
            New sitting
          </button>
        )}
      </div>

      {/* ── New-sitting form ──────────────────────────────────────────── */}
      {showForm && !editSitting && (
        <SittingForm
          planId={planId}
          patientId={patientId}
          branchId={branchId}
          doctorId={doctorId}
          encounterId={encounterId}
          onSaved={() => setShowForm(false)}
          onCancel={() => setShowForm(false)}
        />
      )}

      {/* ── Empty state ───────────────────────────────────────────────── */}
      {sittings.length === 0 && !showForm && (
        <div
          className="rounded-2xl p-10 text-center"
          style={{
            background: 'var(--linen-50)',
            border: '1px dashed var(--linen-400)',
          }}
        >
          <div
            className="w-12 h-12 rounded-full mx-auto flex items-center justify-center mb-3"
            style={{ background: 'white', color: 'var(--mon-600)', border: '1px solid var(--linen-300)' }}
          >
            <Calendar size={18} />
          </div>
          <p
            style={{
              fontFamily: 'var(--font-display)',
              fontSize: '16px',
              color: 'var(--ink-800)',
              letterSpacing: '-0.01em',
            }}
          >
            Ready to schedule the first sitting
          </p>
          <p
            className="mt-1.5 max-w-sm mx-auto"
            style={{ fontSize: '12.5px', color: 'var(--ink-500)', lineHeight: 1.55 }}
          >
            Break the treatment plan into scheduled sittings — each one tracks its own procedures, teeth, notes, and next-visit instructions.
          </p>
        </div>
      )}

      {/* ── Sittings list ─────────────────────────────────────────────── */}
      {sittings.length > 0 && (
        <div className="space-y-2.5">
          {sittings.map(sitting => (
            <div key={sitting.sittingId}>
              {editSitting?.sittingId === sitting.sittingId ? (
                <SittingForm
                  planId={planId}
                  patientId={patientId}
                  branchId={branchId}
                  doctorId={doctorId}
                  encounterId={encounterId}
                  existing={sitting}
                  onSaved={() => setEditSitting(null)}
                  onCancel={() => setEditSitting(null)}
                />
              ) : (
                <SittingCard
                  sitting={sitting}
                  open={openSittings.has(sitting.sittingId)}
                  onToggle={() => toggleOpen(sitting.sittingId)}
                  onEdit={() => setEditSitting(sitting)}
                  readOnly={readOnly}
                />
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Sitting card (collapsed + expanded content)
// ═══════════════════════════════════════════════════════════════════════════

function SittingCard({
  sitting, open, onToggle, onEdit, readOnly,
}: {
  sitting: DentalSittingResponse
  open: boolean
  onToggle: () => void
  onEdit: () => void
  readOnly: boolean
}) {
  const tint = sittingStatusTint(sitting.status)

  return (
    <section
      className="rounded-2xl overflow-hidden transition-colors duration-decisive"
      style={{
        background: 'white',
        border: `1px solid ${open ? tint.border : 'var(--linen-300)'}`,
        boxShadow: 'var(--shadow-sm)',
      }}
    >
      {/* Header — clickable */}
      <button
        type="button"
        onClick={onToggle}
        className="w-full flex items-center justify-between gap-3 px-4 py-3.5 text-left transition-colors duration-decisive"
        onMouseEnter={(e) => { if (!open) e.currentTarget.style.background = 'var(--linen-50)' }}
        onMouseLeave={(e) => { if (!open) e.currentTarget.style.background = 'transparent' }}
        style={{ background: open ? 'var(--linen-50)' : 'transparent' }}
      >
        <div className="flex items-center gap-3.5 min-w-0">
          <span
            className="shrink-0 transition-transform duration-decisive"
            style={{
              color: 'var(--ink-400)',
              transform: open ? 'rotate(90deg)' : 'rotate(0)',
            }}
          >
            <ChevronRight size={14} />
          </span>

          {/* Sitting number badge */}
          <div
            className="shrink-0 w-10 h-10 rounded-full flex items-center justify-center"
            style={{
              background: tint.bg,
              border: `1px solid ${tint.border}`,
              fontFamily: 'var(--font-display)',
              fontSize: '15px',
              fontWeight: 400,
              color: tint.text,
              letterSpacing: '-0.01em',
            }}
          >
            {sitting.sittingNo}
          </div>

          <div className="min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <span
                style={{
                  fontFamily: 'var(--font-display)',
                  fontSize: '16px',
                  fontWeight: 400,
                  color: 'var(--ink-900)',
                  letterSpacing: '-0.01em',
                }}
              >
                Sitting {sitting.sittingNo}
              </span>
              <span
                className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full"
                style={{
                  background: tint.bg,
                  color: tint.text,
                  border: `1px solid ${tint.border}`,
                  fontSize: '10px',
                  fontWeight: 500,
                  letterSpacing: '0.06em',
                  textTransform: 'uppercase',
                }}
              >
                <span
                  className="w-1 h-1 rounded-full"
                  style={{ background: tint.dot }}
                />
                {sitting.status.replace(/_/g, ' ').toLowerCase()}
              </span>
            </div>
            <div
              className="mt-1 flex items-center gap-3 flex-wrap"
              style={{ fontSize: '11.5px', color: 'var(--ink-500)' }}
            >
              <span className="flex items-center gap-1">
                <Calendar size={11} style={{ color: 'var(--ink-400)' }} />
                <span style={{ fontFamily: 'var(--font-mono)' }}>
                  {format(new Date(sitting.sittingDate), 'd MMM yyyy')}
                </span>
              </span>
              {sitting.durationMins && (
                <span className="flex items-center gap-1">
                  <Clock size={11} style={{ color: 'var(--ink-400)' }} />
                  <span style={{ fontFamily: 'var(--font-mono)' }}>
                    {sitting.durationMins} min
                  </span>
                </span>
              )}
              {sitting.sittingItems?.length > 0 && (
                <span className="flex items-center gap-1">
                  <span style={{ color: 'var(--ink-300)' }}>·</span>
                  {sitting.sittingItems.length} procedure{sitting.sittingItems.length === 1 ? '' : 's'}
                </span>
              )}
            </div>
          </div>
        </div>

        {!readOnly && (
          <div
            className="flex items-center gap-1.5 shrink-0"
            onClick={(e) => e.stopPropagation()}
          >
            {sitting.status === 'SCHEDULED' && (
              <StartButton sittingId={sitting.sittingId} />
            )}
            <button
              type="button"
              onClick={onEdit}
              className="inline-flex items-center gap-1 rounded-full px-3 py-1.5 text-[11.5px] transition-colors duration-decisive"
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
              <Pencil size={11} />
              Edit
            </button>
          </div>
        )}
      </button>

      {/* Expanded detail */}
      {open && (
        <div
          className="px-5 py-4 space-y-4"
          style={{
            borderTop: `1px solid ${tint.border}`,
            background: 'var(--linen-50)',
          }}
        >
          {sitting.chiefComplaint && (
            <DetailSection label="Chief complaint">
              <p style={{ fontSize: '13px', color: 'var(--ink-800)', letterSpacing: '-0.005em', lineHeight: 1.55 }}>
                {sitting.chiefComplaint}
              </p>
            </DetailSection>
          )}

          {sitting.sittingItems?.length > 0 && (
            <DetailSection label="Procedures">
              <div className="space-y-1.5">
                {sitting.sittingItems.map(item => {
                  const pTint = procedureStatusTint(item.status)
                  return (
                    <div
                      key={item.itemId}
                      className="rounded-lg px-3 py-2 flex items-center justify-between gap-3"
                      style={{
                        background: 'white',
                        border: '1px solid var(--linen-300)',
                      }}
                    >
                      <div className="flex items-center gap-2 min-w-0 flex-1">
                        {item.toothNumber && (
                          <span
                            className="inline-flex items-center justify-center w-7 h-7 rounded-md shrink-0"
                            style={{
                              background: 'var(--mon-100)',
                              color: 'var(--mon-800)',
                              fontSize: '11px',
                              fontWeight: 600,
                              fontFamily: 'var(--font-mono)',
                              letterSpacing: '0.02em',
                              border: '1px solid var(--mon-200)',
                            }}
                          >
                            {item.toothNumber}
                          </span>
                        )}
                        <span
                          className="truncate"
                          style={{
                            fontSize: '13px',
                            color: 'var(--ink-900)',
                            letterSpacing: '-0.005em',
                          }}
                        >
                          {item.procedureName}
                        </span>
                      </div>
                      <div className="flex items-center gap-2 shrink-0">
                        {item.amount > 0 && (
                          <span
                            style={{
                              fontFamily: 'var(--font-mono)',
                              fontSize: '11.5px',
                              color: 'var(--ink-600)',
                              letterSpacing: '0.02em',
                            }}
                          >
                            {fmtRupees(item.amount)}
                          </span>
                        )}
                        <span
                          className="inline-flex items-center px-1.5 py-0.5 rounded-full"
                          style={{
                            background: pTint.bg,
                            color: pTint.text,
                            fontSize: '9.5px',
                            fontWeight: 600,
                            letterSpacing: '0.1em',
                            textTransform: 'uppercase',
                          }}
                        >
                          {item.status}
                        </span>
                      </div>
                    </div>
                  )
                })}
              </div>
            </DetailSection>
          )}

          {sitting.clinicalNotes && (
            <DetailSection label="Clinical notes" icon={<FileText size={11} />}>
              <p
                style={{
                  fontSize: '13px',
                  color: 'var(--ink-800)',
                  letterSpacing: '-0.005em',
                  lineHeight: 1.65,
                  whiteSpace: 'pre-wrap',
                }}
              >
                {sitting.clinicalNotes}
              </p>
            </DetailSection>
          )}

          {sitting.nextVisitNotes && (
            <div
              className="rounded-lg px-3 py-3"
              style={{
                background: 'var(--gold-100)',
                border: '1px solid var(--gold-300)',
              }}
            >
              <p
                style={{
                  fontSize: '10px',
                  fontWeight: 600,
                  letterSpacing: '0.14em',
                  textTransform: 'uppercase',
                  color: 'var(--gold-800)',
                }}
              >
                Next visit
              </p>
              <p
                className="mt-1"
                style={{
                  fontSize: '12.5px',
                  color: 'var(--gold-800)',
                  letterSpacing: '-0.005em',
                  lineHeight: 1.55,
                }}
              >
                {sitting.nextVisitNotes}
              </p>
            </div>
          )}
        </div>
      )}
    </section>
  )
}

function DetailSection({
  label, icon, children,
}: {
  label: string
  icon?: React.ReactNode
  children: React.ReactNode
}) {
  return (
    <div>
      <p
        className="mb-1.5 inline-flex items-center gap-1.5"
        style={{
          fontSize: '10px',
          fontWeight: 600,
          letterSpacing: '0.14em',
          textTransform: 'uppercase',
          color: 'var(--ink-500)',
        }}
      >
        {icon && <span style={{ color: 'var(--ink-400)' }}>{icon}</span>}
        {label}
      </p>
      {children}
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Start button — needs its own hook call (rules of hooks)
// ═══════════════════════════════════════════════════════════════════════════

function StartButton({ sittingId }: { sittingId: string }) {
  const { mutate, isPending } = useUpdateSittingStatus(sittingId)
  return (
    <button
      type="button"
      onClick={() => mutate({ status: 'IN_PROGRESS' })}
      disabled={isPending}
      className="inline-flex items-center gap-1 rounded-full px-3 py-1.5 text-[11.5px] transition-colors duration-decisive disabled:opacity-50"
      style={{
        background: 'white',
        border: '1px solid var(--gold-300)',
        color: 'var(--gold-800)',
        fontWeight: 500,
        letterSpacing: '-0.005em',
      }}
      onMouseEnter={(e) => { if (!isPending) e.currentTarget.style.background = 'var(--gold-50)' }}
      onMouseLeave={(e) => { e.currentTarget.style.background = 'white' }}
    >
      {isPending ? <Loader2 size={11} className="animate-spin" /> : <Play size={11} />}
      Start
    </button>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Sitting form (create + edit)
// ═══════════════════════════════════════════════════════════════════════════

interface SittingFormProps {
  planId: string
  patientId: string
  branchId: string
  doctorId: string
  encounterId?: string
  existing?: DentalSittingResponse
  onSaved?: () => void
  onCancel?: () => void
}

function SittingForm({
  planId, patientId, branchId, doctorId, encounterId, existing, onSaved, onCancel,
}: SittingFormProps) {
  const [selectedTeeth, setSelectedTeeth] = useState<string[]>([])
  const { mutate: create, isPending: creating } = useCreateDentalSitting()
  const { mutate: update, isPending: updating } = useUpdateDentalSitting(existing?.sittingId ?? '')

  const { register, control, handleSubmit, watch, formState: { errors } } = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      sittingDate:    existing?.sittingDate ?? format(new Date(), 'yyyy-MM-dd'),
      durationMins:   existing?.durationMins ?? 30,
      chiefComplaint: existing?.chiefComplaint ?? '',
      clinicalNotes:  existing?.clinicalNotes ?? '',
      nextVisitNotes: existing?.nextVisitNotes ?? '',
      sittingItems:   existing?.sittingItems?.map(i => ({
        toothNumber:   i.toothNumber ?? '',
        quadrant:      i.quadrant ?? '',
        surface:       i.surface ?? '',
        procedureName: i.procedureName,
        procedureCode: i.procedureCode ?? '',
        status:        i.status,
        notes:         i.notes ?? '',
        amount:        i.amount ?? 0,
      })) ?? [],
    },
  })

  const { fields, append, remove } = useFieldArray({ control, name: 'sittingItems' })
  const items = watch('sittingItems')

  const handleToothToggle = (tooth: string) => {
    setSelectedTeeth(prev =>
      prev.includes(tooth) ? prev.filter(t => t !== tooth) : [...prev, tooth],
    )
  }

  const addToothProcedure = () => {
    selectedTeeth.forEach(tooth => {
      append({ toothNumber: tooth, procedureName: '', status: 'PENDING', amount: 0 })
    })
    setSelectedTeeth([])
  }

  const onSubmit = (data: FormValues) => {
    const payload = {
      planId, patientId, branchId, doctorId,
      ...(encounterId ? { encounterId } : {}),
      sittingDate:    data.sittingDate,
      durationMins:   data.durationMins,
      chiefComplaint: data.chiefComplaint,
      clinicalNotes:  data.clinicalNotes,
      nextVisitNotes: data.nextVisitNotes,
      sittingItems:   data.sittingItems.map(i => ({
        toothNumber:   i.toothNumber,
        quadrant:      i.quadrant,
        surface:       i.surface,
        procedureName: i.procedureName,
        procedureCode: i.procedureCode,
        status:        (i.status as ProcedureStatus) ?? 'PENDING',
        notes:         i.notes,
        amount:        i.amount ?? 0,
      })),
    }
    if (existing) update(payload, { onSuccess: onSaved })
    else          create(payload, { onSuccess: onSaved })
  }

  const totalAmount = items.reduce((s, i) => s + (i.amount || 0), 0)

  return (
    <form
      onSubmit={handleSubmit(onSubmit)}
      className="rounded-2xl overflow-hidden"
      style={{
        background: 'white',
        border: `2px solid var(--mon-300)`,
        boxShadow: 'var(--shadow-md)',
      }}
    >
      <div
        className="px-5 py-4 flex items-center justify-between gap-3"
        style={{
          background: 'linear-gradient(135deg, var(--mon-50), #F1EDE4)',
          borderBottom: '1px solid var(--mon-200)',
        }}
      >
        <div>
          <h4
            style={{
              fontFamily: 'var(--font-display)',
              fontSize: '17px',
              fontWeight: 400,
              color: 'var(--ink-900)',
              letterSpacing: '-0.015em',
            }}
          >
            {existing ? `Edit sitting ${existing.sittingNo}` : 'New sitting'}
          </h4>
          <p className="mt-0.5" style={{ fontSize: '11.5px', color: 'var(--mon-800)' }}>
            {existing ? 'Update the clinical record.' : 'Schedule the next visit and plan procedures.'}
          </p>
        </div>
        {onCancel && (
          <button
            type="button"
            onClick={onCancel}
            className="w-8 h-8 rounded-full flex items-center justify-center transition-colors duration-decisive shrink-0"
            style={{ background: 'white', border: '1px solid var(--linen-300)', color: 'var(--ink-500)' }}
            onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-100)' }}
            onMouseLeave={(e) => { e.currentTarget.style.background = 'white' }}
            aria-label="Cancel"
          >
            <X size={14} />
          </button>
        )}
      </div>

      <div className="px-5 py-5 space-y-5">
        {/* Meta row */}
        <div className="grid grid-cols-2 sm:grid-cols-3 gap-4">
          <div>
            <FieldLabel required>Sitting date</FieldLabel>
            <input
              type="date"
              {...register('sittingDate')}
              className="w-full rounded-lg px-3 py-2 text-[13.5px] transition-shadow duration-considered"
              style={{
                ...inputStyle(),
                fontFamily: 'var(--font-mono)',
                letterSpacing: '0.02em',
              }}
              onFocus={focusRing}
              onBlur={blurRing}
            />
            {errors.sittingDate && (
              <p className="mt-1" style={{ fontSize: '11px', color: 'var(--kumkum-600)' }}>
                {errors.sittingDate.message}
              </p>
            )}
          </div>
          <div>
            <FieldLabel>Duration (min)</FieldLabel>
            <input
              type="number"
              min={1}
              {...register('durationMins')}
              placeholder="30"
              className="w-full rounded-lg px-3 py-2 text-[13.5px] transition-shadow duration-considered"
              style={{
                ...inputStyle(),
                fontFamily: 'var(--font-mono)',
                letterSpacing: '0.02em',
              }}
              onFocus={focusRing}
              onBlur={blurRing}
            />
          </div>
        </div>

        <div>
          <FieldLabel>Chief complaint</FieldLabel>
          <input
            type="text"
            {...register('chiefComplaint')}
            placeholder="Patient's primary complaint for this sitting"
            className="w-full rounded-lg px-3 py-2 text-[13.5px] transition-shadow duration-considered"
            style={inputStyle()}
            onFocus={focusRing}
            onBlur={blurRing}
          />
        </div>

        {/* Tooth chart */}
        <div>
          <FieldLabel>Odontogram</FieldLabel>
          <ToothChart selected={selectedTeeth} onToggle={handleToothToggle} />
        </div>

        {selectedTeeth.length > 0 && (
          <button
            type="button"
            onClick={addToothProcedure}
            className="inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-[12px] transition-colors duration-considered"
            style={{
              background: 'var(--mon-100)',
              border: '1px solid var(--mon-300)',
              color: 'var(--mon-800)',
              fontWeight: 500,
              letterSpacing: '-0.005em',
            }}
            onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--mon-200)' }}
            onMouseLeave={(e) => { e.currentTarget.style.background = 'var(--mon-100)' }}
          >
            <Wand2 size={12} />
            Add procedure row for {selectedTeeth.length === 1 ? selectedTeeth[0] : `${selectedTeeth.length} teeth`}
          </button>
        )}

        {/* Procedures */}
        <div>
          <div className="flex items-center justify-between mb-2.5">
            <div>
              <SectionLabel>Procedures</SectionLabel>
              <p className="mt-0.5" style={{ fontSize: '11px', color: 'var(--ink-400)' }}>
                One row per procedure. Tooth/surface is optional when not tooth-specific.
              </p>
            </div>
            <button
              type="button"
              onClick={() => append({ procedureName: '', status: 'PENDING', amount: 0 })}
              className="inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-[12px] transition-colors duration-considered"
              style={{
                background: 'white',
                border: '1px solid var(--linen-300)',
                color: 'var(--ink-800)',
                fontWeight: 500,
                letterSpacing: '-0.005em',
              }}
              onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-100)' }}
              onMouseLeave={(e) => { e.currentTarget.style.background = 'white' }}
            >
              <Plus size={12} />
              Add row
            </button>
          </div>

          {fields.length === 0 ? (
            <div
              className="rounded-lg py-6 text-center"
              style={{
                background: 'var(--linen-50)',
                border: '1px dashed var(--linen-400)',
              }}
            >
              <p style={{ fontSize: '12px', color: 'var(--ink-400)', fontStyle: 'italic' }}>
                No procedures added yet. Select teeth above or click Add row.
              </p>
            </div>
          ) : (
            <div className="space-y-1.5">
              {fields.map((field, idx) => (
                <ProcedureRow
                  key={field.id}
                  idx={idx}
                  register={register}
                  control={control}
                  onRemove={() => remove(idx)}
                />
              ))}
            </div>
          )}

          {fields.length > 0 && (
            <div
              className="mt-3 flex items-baseline justify-between px-3 py-2 rounded-lg"
              style={{ background: 'var(--linen-50)', border: '1px solid var(--linen-300)' }}
            >
              <span
                style={{
                  fontSize: '10px',
                  fontWeight: 600,
                  letterSpacing: '0.14em',
                  textTransform: 'uppercase',
                  color: 'var(--ink-500)',
                }}
              >
                Sitting total
              </span>
              <span
                style={{
                  fontFamily: 'var(--font-display)',
                  fontSize: '16px',
                  fontWeight: 400,
                  color: 'var(--ink-900)',
                  letterSpacing: '-0.015em',
                }}
              >
                {fmtRupees(totalAmount)}
              </span>
            </div>
          )}
        </div>

        {/* Clinical notes */}
        <div>
          <FieldLabel>Clinical notes</FieldLabel>
          <textarea
            {...register('clinicalNotes')}
            placeholder="Findings, materials used, observations…"
            rows={3}
            className="w-full rounded-lg px-3 py-2 text-[13.5px] transition-shadow duration-considered resize-none"
            style={inputStyle()}
            onFocus={focusRing}
            onBlur={blurRing}
          />
        </div>

        {/* Next visit */}
        <div>
          <FieldLabel>Next visit instructions</FieldLabel>
          <input
            type="text"
            {...register('nextVisitNotes')}
            placeholder="Instructions for next appointment"
            className="w-full rounded-lg px-3 py-2 text-[13.5px] transition-shadow duration-considered"
            style={inputStyle()}
            onFocus={focusRing}
            onBlur={blurRing}
          />
        </div>
      </div>

      {/* Footer actions */}
      <div
        className="px-5 py-4 flex justify-end gap-2"
        style={{
          background: 'var(--linen-50)',
          borderTop: '1px solid var(--linen-200)',
        }}
      >
        {onCancel && (
          <button
            type="button"
            onClick={onCancel}
            className="inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-[12.5px] transition-colors duration-considered"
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
            Cancel
          </button>
        )}
        <button
          type="submit"
          disabled={creating || updating}
          className="inline-flex items-center gap-2 rounded-full px-5 py-2 text-[12.5px] font-medium transition-all duration-considered ease-considered active:scale-[.98] disabled:opacity-50"
          style={{
            background: 'var(--mon-800)',
            color: 'var(--linen-50)',
            boxShadow: '0 1px 2px rgba(11,24,17,0.3)',
            letterSpacing: '-0.005em',
          }}
        >
          {creating || updating ? (
            <><Loader2 size={12} className="animate-spin" /> Saving…</>
          ) : (
            <><Save size={12} /> {existing ? 'Update sitting' : 'Schedule sitting'}</>
          )}
        </button>
      </div>
    </form>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Procedure row
// ═══════════════════════════════════════════════════════════════════════════

const PROC_COLS = 'grid-cols-[56px_58px_minmax(160px,1fr)_70px_110px_96px_32px]'

function ProcedureRow({
  idx, register, control, onRemove,
}: {
  idx: number
  register: ReturnType<typeof useForm<FormValues>>['register']
  control: ReturnType<typeof useForm<FormValues>>['control']
  onRemove: () => void
}) {
  return (
    <div
      className={cn('grid gap-1.5 items-center rounded-lg p-1.5', PROC_COLS)}
      style={{
        background: 'white',
        border: '1px solid var(--linen-300)',
      }}
    >
      <InlineInput
        {...register(`sittingItems.${idx}.toothNumber`)}
        placeholder="Tooth"
        align="center"
        mono
      />
      <InlineInput
        {...register(`sittingItems.${idx}.surface`)}
        placeholder="Surf"
        align="center"
        mono
      />
      <InlineInput
        {...register(`sittingItems.${idx}.procedureName`)}
        placeholder="Procedure name *"
      />
      <InlineInput
        {...register(`sittingItems.${idx}.procedureCode`)}
        placeholder="Code"
        align="center"
        mono
      />
      <Controller
        name={`sittingItems.${idx}.status`}
        control={control}
        render={({ field: f }) => (
          <div className="relative">
            <select
              value={f.value ?? 'PENDING'}
              onChange={(e) => f.onChange(e.target.value)}
              className="appearance-none w-full rounded-md pl-2 pr-6 py-1.5 text-[11.5px] cursor-pointer"
              style={{
                background: 'white',
                border: '1px solid var(--linen-300)',
                color: 'var(--ink-800)',
                letterSpacing: '-0.005em',
              }}
              onFocus={focusRing}
              onBlur={blurRing}
            >
              {['PENDING', 'COMPLETED', 'DEFERRED'].map(s => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
            <ChevronDown
              size={11}
              className="absolute right-1.5 top-1/2 -translate-y-1/2 pointer-events-none"
              style={{ color: 'var(--ink-400)' }}
            />
          </div>
        )}
      />
      <InlineInput
        {...register(`sittingItems.${idx}.amount`, { valueAsNumber: true })}
        type="number"
        placeholder="0"
        align="right"
        mono
        prefix="₹"
      />
      <button
        type="button"
        onClick={onRemove}
        className="w-7 h-7 rounded-full flex items-center justify-center transition-colors duration-decisive"
        style={{ color: 'var(--ink-400)' }}
        onMouseEnter={(e) => {
          e.currentTarget.style.background = 'var(--kumkum-50)'
          e.currentTarget.style.color = 'var(--kumkum-600)'
        }}
        onMouseLeave={(e) => {
          e.currentTarget.style.background = 'transparent'
          e.currentTarget.style.color = 'var(--ink-400)'
        }}
        aria-label="Remove procedure"
      >
        <Trash2 size={12} />
      </button>
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Inline input (for procedure rows)
// ═══════════════════════════════════════════════════════════════════════════

interface InlineInputProps extends Omit<React.InputHTMLAttributes<HTMLInputElement>, 'style'> {
  align?: 'left' | 'center' | 'right'
  mono?: boolean
  prefix?: string
}

const InlineInput = React.forwardRef<HTMLInputElement, InlineInputProps>(function InlineInput(
  { align = 'left', mono, prefix, ...rest },
  ref,
) {
  return (
    <div className="relative">
      {prefix && (
        <span
          className="absolute left-2 top-1/2 -translate-y-1/2 pointer-events-none"
          style={{ fontSize: '11px', color: 'var(--ink-400)' }}
        >
          {prefix}
        </span>
      )}
      <input
        ref={ref}
        {...rest}
        className="w-full rounded-md px-2 py-1.5 text-[11.5px] transition-shadow duration-considered"
        style={{
          background: 'white',
          border: '1px solid var(--linen-300)',
          color: 'var(--ink-900)',
          textAlign: align,
          fontFamily: mono ? 'var(--font-mono)' : 'var(--font-sans)',
          letterSpacing: mono ? '0.02em' : '-0.005em',
          paddingLeft: prefix ? 20 : undefined,
        }}
        onFocus={focusRing}
        onBlur={blurRing}
      />
    </div>
  )
})

// ═══════════════════════════════════════════════════════════════════════════
//  Shared primitives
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
      {required && (
        <span className="ml-1" style={{ color: 'var(--kumkum-600)' }}>*</span>
      )}
    </label>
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

function inputStyle(): React.CSSProperties {
  return {
    background: 'white',
    border: '1px solid var(--linen-300)',
    color: 'var(--ink-900)',
    letterSpacing: '-0.005em',
  }
}

function focusRing(e: React.FocusEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) {
  e.currentTarget.style.borderColor = 'var(--mon-500)'
  e.currentTarget.style.boxShadow = '0 0 0 3px rgba(46,79,61,0.14)'
}

function blurRing(e: React.FocusEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) {
  e.currentTarget.style.borderColor = 'var(--linen-300)'
  e.currentTarget.style.boxShadow = 'none'
}
