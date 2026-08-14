/**
 * HASTA — Treatment Plan Editor · Editorial Wellness
 *
 * Structured authoring for a treatment plan:
 *   • Header with plan name, type chip, status pill, activate CTA
 *   • Meta row — plan name, plan type select, clinical notes
 *   • Services / procedures table — inline editable rows, per-row net
 *   • Grand total in Fraunces
 *
 * Preserves:
 *   useCreateTreatmentPlan · useUpdateTreatmentPlan
 *   useUpdatePlanStatus    · useDeleteTreatmentPlan
 *   Zod schema · RHF · payload shape identical to prior file
 */
import React from 'react'
import { useFieldArray, useForm, Controller } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { Plus, Trash2, Save, CheckCircle2, ChevronDown, Loader2 } from 'lucide-react'
import {
  useCreateTreatmentPlan,
  useUpdateTreatmentPlan,
  useUpdatePlanStatus,
  useDeleteTreatmentPlan,
} from '../hooks/useClinical'
import type {
  TreatmentPlanResponse,
  CreateTreatmentPlanRequest,
  PlanType,
  PlanStatus,
  ItemStatus,
} from '../types/clinical.types'
import { cn } from '@/lib/utils'

// ── Schemas (preserved verbatim) ─────────────────────────────────────────────

const itemSchema = z.object({
  itemId:      z.number().optional(),
  seqNo:       z.number().optional(),
  serviceName: z.string().min(1, 'Required'),
  serviceCode: z.string().optional(),
  description: z.string().optional(),
  quantity:    z.coerce.number().min(1),
  unitPrice:   z.coerce.number().min(0),
  discountPct: z.coerce.number().min(0).max(100).optional(),
  notes:       z.string().optional(),
  status:      z.string().optional(),
})

const schema = z.object({
  planName: z.string().min(1, 'Plan name is required'),
  planType: z.enum(['GENERAL', 'DENTAL', 'SKIN', 'HAIR']),
  notes:    z.string().optional(),
  items:    z.array(itemSchema),
})

type FormValues = z.infer<typeof schema>

// ── Tint tables ──────────────────────────────────────────────────────────────

function planTypeTint(type: PlanType): { bg: string; text: string } {
  switch (type) {
    case 'DENTAL': return { bg: 'var(--mon-100)',    text: 'var(--mon-800)' }
    case 'SKIN':   return { bg: 'var(--kumkum-100)', text: 'var(--kumkum-700)' }
    case 'HAIR':   return { bg: 'var(--gold-100)',   text: 'var(--gold-800)' }
    case 'GENERAL':
    default:       return { bg: 'var(--linen-200)',  text: 'var(--ink-700)' }
  }
}

function statusTint(status: PlanStatus | string): { bg: string; text: string; border: string } {
  switch (status) {
    case 'DRAFT':
      return { bg: 'var(--linen-200)',  text: 'var(--ink-700)',    border: 'var(--linen-400)' }
    case 'ACTIVE':
      return { bg: 'var(--mon-100)',    text: 'var(--mon-800)',    border: 'var(--mon-200)' }
    case 'COMPLETED':
      return { bg: 'var(--mon-100)',    text: 'var(--mon-800)',    border: 'var(--mon-300)' }
    case 'CANCELLED':
      return { bg: 'var(--kumkum-50)',  text: 'var(--kumkum-700)', border: 'var(--kumkum-100)' }
    default:
      return { bg: 'var(--linen-200)',  text: 'var(--ink-700)',    border: 'var(--linen-400)' }
  }
}

function itemStatusTint(status?: string): { bg: string; text: string } {
  switch (status) {
    case 'COMPLETED':    return { bg: 'var(--mon-100)',   text: 'var(--mon-800)' }
    case 'IN_PROGRESS':  return { bg: 'var(--gold-100)',  text: 'var(--gold-800)' }
    case 'CANCELLED':    return { bg: 'var(--kumkum-50)', text: 'var(--kumkum-700)' }
    case 'PENDING':
    default:             return { bg: 'var(--linen-200)', text: 'var(--ink-700)' }
  }
}

const PLAN_TYPE_LABELS: Record<PlanType, string> = {
  GENERAL: 'General',
  DENTAL:  'Dental',
  SKIN:    'Skin',
  HAIR:    'Hair',
}

function fmtRupees(n: number): string {
  return `₹${n.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}

// ═══════════════════════════════════════════════════════════════════════════
//  Main component
// ═══════════════════════════════════════════════════════════════════════════

interface Props {
  patientId: string
  branchId: string
  doctorId: string
  encounterId?: string
  existing?: TreatmentPlanResponse
  onSaved?: (plan: TreatmentPlanResponse) => void
  readOnly?: boolean
}

export default function TreatmentPlanEditor({
  patientId, branchId, doctorId, encounterId, existing, onSaved, readOnly = false,
}: Props) {
  const isEdit = Boolean(existing)
  const { mutate: create, isPending: creating } = useCreateTreatmentPlan()
  const { mutate: update, isPending: updating } = useUpdateTreatmentPlan(existing?.planId ?? '')
  const { mutate: updateStatus, isPending: statusPending } = useUpdatePlanStatus(existing?.planId ?? '')
  useDeleteTreatmentPlan()

  const { register, control, handleSubmit, watch, formState: { errors } } = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      planName: existing?.planName ?? '',
      planType: (existing?.planType ?? 'GENERAL') as PlanType,
      notes:    existing?.notes ?? '',
      items:    existing?.items?.map(i => ({
        itemId:      i.itemId,
        seqNo:       i.seqNo,
        serviceName: i.serviceName,
        serviceCode: i.serviceCode ?? '',
        description: i.description ?? '',
        quantity:    i.quantity,
        unitPrice:   i.unitPrice,
        discountPct: i.discountPct ?? 0,
        notes:       i.notes ?? '',
        status:      i.status,
      })) ?? [],
    },
  })

  const { fields, append, remove } = useFieldArray({ control, name: 'items' })
  const items = watch('items')
  const planType = watch('planType')

  const grandTotal = items.reduce((sum, item) => {
    const gross = (item.quantity || 0) * (item.unitPrice || 0)
    const disc  = gross * ((item.discountPct || 0) / 100)
    return sum + gross - disc
  }, 0)

  const onSubmit = (data: FormValues) => {
    const payload: CreateTreatmentPlanRequest = {
      ...(encounterId ? { encounterId } : {}),
      patientId, branchId, doctorId,
      planName: data.planName,
      planType: data.planType,
      notes:    data.notes,
      items: data.items.map((item, idx) => ({
        itemId:      item.itemId,
        seqNo:       idx + 1,
        serviceName: item.serviceName,
        serviceCode: item.serviceCode,
        description: item.description,
        quantity:    item.quantity,
        unitPrice:   item.unitPrice,
        discountPct: item.discountPct ?? 0,
        notes:       item.notes,
        status:      (item.status ?? 'PENDING') as ItemStatus,
      })),
    }
    if (isEdit) update(payload, { onSuccess: onSaved })
    else        create(payload, { onSuccess: onSaved })
  }

  const typeTint  = planTypeTint(planType)
  const existingStatusTint = existing ? statusTint(existing.status) : null

  return (
    <form onSubmit={handleSubmit(onSubmit)} className="space-y-6">
      {/* ── Plan header ────────────────────────────────────────────────── */}
      <div className="flex items-start justify-between gap-4 flex-wrap">
        <div className="min-w-0">
          <h3
            style={{
              fontFamily: 'var(--font-display)',
              fontSize: '22px',
              fontWeight: 400,
              color: 'var(--ink-900)',
              letterSpacing: '-0.015em',
              lineHeight: 1.15,
            }}
          >
            {isEdit ? existing!.planName : 'New treatment plan'}
          </h3>
          <div className="mt-2 flex items-center gap-2 flex-wrap">
            <span
              className="inline-flex items-center px-2 py-0.5 rounded-full"
              style={{
                background: typeTint.bg,
                color:      typeTint.text,
                fontSize: '10.5px',
                fontWeight: 600,
                letterSpacing: '0.1em',
                textTransform: 'uppercase',
              }}
            >
              {PLAN_TYPE_LABELS[planType]}
            </span>
            {existing && existingStatusTint && (
              <span
                className="inline-flex items-center px-2 py-0.5 rounded-full"
                style={{
                  background: existingStatusTint.bg,
                  color:      existingStatusTint.text,
                  border:    `1px solid ${existingStatusTint.border}`,
                  fontSize: '10.5px',
                  fontWeight: 500,
                  letterSpacing: '0.06em',
                  textTransform: 'uppercase',
                }}
              >
                {existing.status.toLowerCase()}
              </span>
            )}
          </div>
        </div>

        {isEdit && existing!.status === 'DRAFT' && !readOnly && (
          <button
            type="button"
            onClick={() => updateStatus({ status: 'ACTIVE' })}
            disabled={statusPending}
            className="inline-flex items-center gap-1.5 rounded-full px-4 py-1.5 text-[12px] font-medium transition-colors duration-considered shrink-0 disabled:opacity-50"
            style={{
              background: 'white',
              border: '1px solid var(--mon-300)',
              color: 'var(--mon-800)',
              letterSpacing: '-0.005em',
            }}
            onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--mon-50)' }}
            onMouseLeave={(e) => { e.currentTarget.style.background = 'white' }}
          >
            <CheckCircle2 size={12} />
            {statusPending ? 'Activating…' : 'Activate plan'}
          </button>
        )}
      </div>

      {/* ── Plan meta ──────────────────────────────────────────────────── */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div className="sm:col-span-2">
          <FieldLabel required>Plan name</FieldLabel>
          <input
            {...register('planName')}
            placeholder="e.g. Root canal treatment — tooth 46"
            disabled={readOnly}
            className="w-full rounded-lg px-3 py-2 text-[13.5px] transition-shadow duration-considered"
            style={inputStyle(readOnly)}
            onFocus={focusRing}
            onBlur={blurRing}
          />
          {errors.planName && (
            <p className="mt-1" style={{ fontSize: '11px', color: 'var(--kumkum-600)' }}>
              {errors.planName.message}
            </p>
          )}
        </div>
        <div>
          <FieldLabel>Type</FieldLabel>
          <Controller
            name="planType"
            control={control}
            render={({ field }) => (
              <div className="relative">
                <select
                  value={field.value}
                  onChange={(e) => field.onChange(e.target.value)}
                  disabled={readOnly}
                  className="appearance-none w-full rounded-lg pl-3 pr-9 py-2 text-[13.5px] transition-shadow duration-considered cursor-pointer"
                  style={inputStyle(readOnly)}
                  onFocus={focusRing}
                  onBlur={blurRing}
                >
                  {Object.entries(PLAN_TYPE_LABELS).map(([v, l]) => (
                    <option key={v} value={v}>{l}</option>
                  ))}
                </select>
                <ChevronDown
                  size={13}
                  className="absolute right-3 top-1/2 -translate-y-1/2 pointer-events-none"
                  style={{ color: 'var(--ink-400)' }}
                />
              </div>
            )}
          />
        </div>
      </div>

      <div>
        <FieldLabel>Clinical notes</FieldLabel>
        <textarea
          {...register('notes')}
          placeholder="Treatment rationale, contraindications, patient instructions…"
          rows={2}
          disabled={readOnly}
          className="w-full rounded-lg px-3 py-2 text-[13.5px] transition-shadow duration-considered resize-none"
          style={inputStyle(readOnly)}
          onFocus={focusRing}
          onBlur={blurRing}
        />
      </div>

      {/* ── Services / procedures ─────────────────────────────────────── */}
      <div>
        <div className="flex items-center justify-between mb-3">
          <div>
            <SectionLabel>Services & procedures</SectionLabel>
            <p className="mt-0.5" style={{ fontSize: '11.5px', color: 'var(--ink-400)' }}>
              Each line contributes to the plan total shown below.
            </p>
          </div>
          {!readOnly && (
            <button
              type="button"
              onClick={() =>
                append({ serviceName: '', quantity: 1, unitPrice: 0, discountPct: 0, status: 'PENDING' })}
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
              Add item
            </button>
          )}
        </div>

        <ItemsTable
          fields={fields}
          items={items}
          register={register}
          remove={remove}
          readOnly={readOnly}
        />

        {/* Grand total */}
        <div
          className="mt-4 rounded-xl px-5 py-3.5 flex items-baseline justify-between"
          style={{
            background: 'var(--linen-50)',
            border: '1px solid var(--linen-300)',
          }}
        >
          <span
            style={{
              fontSize: '10.5px',
              fontWeight: 600,
              letterSpacing: '0.14em',
              textTransform: 'uppercase',
              color: 'var(--ink-500)',
            }}
          >
            Plan total
          </span>
          <span
            style={{
              fontFamily: 'var(--font-display)',
              fontSize: '24px',
              fontWeight: 400,
              color: 'var(--ink-900)',
              letterSpacing: '-0.02em',
              lineHeight: 1,
            }}
          >
            {fmtRupees(grandTotal)}
          </span>
        </div>
      </div>

      {/* ── Submit ─────────────────────────────────────────────────────── */}
      {!readOnly && (
        <div className="flex justify-end">
          <button
            type="submit"
            disabled={creating || updating}
            className="inline-flex items-center gap-2 rounded-full px-5 py-2 text-[13px] font-medium transition-all duration-considered ease-considered active:scale-[.98] disabled:opacity-50"
            style={{
              background: 'var(--mon-800)',
              color: 'var(--linen-50)',
              boxShadow: '0 1px 2px rgba(11,24,17,0.3)',
              letterSpacing: '-0.005em',
            }}
          >
            {creating || updating ? (
              <><Loader2 size={13} className="animate-spin" /> Saving…</>
            ) : (
              <><Save size={13} /> {isEdit ? 'Update plan' : 'Create plan'}</>
            )}
          </button>
        </div>
      )}
    </form>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Items table
// ═══════════════════════════════════════════════════════════════════════════

const ITEMS_COLS = 'grid-cols-[36px_minmax(180px,1.3fr)_90px_62px_104px_62px_100px_86px_32px]'

function ItemsTable({
  fields, items, register, remove, readOnly,
}: {
  fields: { id: string }[]
  items: FormValues['items']
  register: ReturnType<typeof useForm<FormValues>>['register']
  remove: (index: number) => void
  readOnly: boolean
}) {
  return (
    <div
      className="rounded-xl overflow-hidden"
      style={{
        border: '1px solid var(--linen-300)',
        background: 'white',
      }}
    >
      {/* Header */}
      <div
        className={cn('hidden md:grid gap-2 px-3 py-2.5 items-center', ITEMS_COLS)}
        style={{
          background: 'var(--linen-50)',
          borderBottom: '1px solid var(--linen-200)',
        }}
      >
        {['#', 'Service', 'Code', 'Qty', 'Unit ₹', 'Disc %', 'Net ₹', 'Status', ''].map((c, i) => (
          <div
            key={i}
            className={i >= 3 && i <= 5 || i === 6 ? 'text-right' : ''}
            style={{
              fontSize: '9.5px',
              fontWeight: 600,
              letterSpacing: '0.14em',
              textTransform: 'uppercase',
              color: 'var(--ink-400)',
              fontFamily: 'var(--font-mono)',
            }}
          >
            {c}
          </div>
        ))}
      </div>

      {/* Empty state */}
      {fields.length === 0 && (
        <div className="py-10 text-center">
          <p style={{ fontSize: '12.5px', color: 'var(--ink-400)', fontStyle: 'italic' }}>
            No items yet — add a service or procedure to get started.
          </p>
        </div>
      )}

      {/* Rows */}
      {fields.map((field, idx) => {
        const qty  = items[idx]?.quantity    ?? 0
        const up   = items[idx]?.unitPrice   ?? 0
        const disc = items[idx]?.discountPct ?? 0
        const net  = qty * up - (qty * up * disc) / 100
        const itemStatus = items[idx]?.status ?? 'PENDING'
        const iTint = itemStatusTint(itemStatus)

        return (
          <div
            key={field.id}
            className={cn('grid gap-2 px-3 py-2 items-center md:grid', 'grid-cols-1', ITEMS_COLS.replace('grid-cols', 'md:grid-cols'))}
            style={{
              borderBottom: idx < fields.length - 1 ? '1px solid var(--linen-200)' : 'none',
            }}
          >
            <span
              className="hidden md:inline-flex items-center justify-center"
              style={{
                fontFamily: 'var(--font-mono)',
                fontSize: '11px',
                color: 'var(--ink-400)',
                fontWeight: 500,
              }}
            >
              {idx + 1}
            </span>

            <RowInput
              {...register(`items.${idx}.serviceName`)}
              placeholder="Service name"
              readOnly={readOnly}
            />
            <RowInput
              {...register(`items.${idx}.serviceCode`)}
              placeholder="Code"
              readOnly={readOnly}
              mono
            />
            <RowInput
              {...register(`items.${idx}.quantity`, { valueAsNumber: true })}
              type="number"
              min={1}
              readOnly={readOnly}
              align="center"
              mono
            />
            <RowInput
              {...register(`items.${idx}.unitPrice`, { valueAsNumber: true })}
              type="number"
              min={0}
              step="0.01"
              readOnly={readOnly}
              align="right"
              mono
              prefix="₹"
            />
            <RowInput
              {...register(`items.${idx}.discountPct`, { valueAsNumber: true })}
              type="number"
              min={0}
              max={100}
              readOnly={readOnly}
              align="center"
              mono
            />
            <div
              className="text-right truncate"
              style={{
                fontFamily: 'var(--font-mono)',
                fontSize: '12.5px',
                fontWeight: 500,
                color: net > 0 ? 'var(--ink-900)' : 'var(--ink-400)',
                letterSpacing: '0.02em',
              }}
            >
              {fmtRupees(net)}
            </div>
            <div>
              <span
                className="inline-flex items-center px-2 py-0.5 rounded-full"
                style={{
                  background: iTint.bg,
                  color:      iTint.text,
                  fontSize: '9.5px',
                  fontWeight: 600,
                  letterSpacing: '0.1em',
                  textTransform: 'uppercase',
                }}
              >
                {itemStatus.replace(/_/g, ' ')}
              </span>
            </div>
            <div className="flex justify-end">
              {!readOnly ? (
                <button
                  type="button"
                  onClick={() => remove(idx)}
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
                  aria-label="Remove item"
                >
                  <Trash2 size={12} />
                </button>
              ) : (
                <span />
              )}
            </div>
          </div>
        )
      })}
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Row input — editable cell
// ═══════════════════════════════════════════════════════════════════════════

interface RowInputProps extends Omit<React.InputHTMLAttributes<HTMLInputElement>, 'style'> {
  align?: 'left' | 'center' | 'right'
  mono?: boolean
  prefix?: string
}

const RowInput = React.forwardRef<HTMLInputElement, RowInputProps>(function RowInput(
  { align = 'left', mono, prefix, readOnly, ...rest },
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
        readOnly={readOnly}
        {...rest}
        className="w-full rounded-md px-2 py-1.5 text-[12.5px] transition-shadow duration-considered"
        style={{
          background: readOnly ? 'transparent' : 'white',
          border: '1px solid transparent',
          color: 'var(--ink-900)',
          textAlign: align,
          fontFamily: mono ? 'var(--font-mono)' : 'var(--font-sans)',
          letterSpacing: mono ? '0.02em' : '-0.005em',
          paddingLeft: prefix ? 20 : undefined,
        }}
        onFocus={(e) => {
          if (readOnly) return
          e.currentTarget.style.background = 'white'
          e.currentTarget.style.borderColor = 'var(--mon-500)'
          e.currentTarget.style.boxShadow = '0 0 0 3px rgba(46,79,61,0.14)'
        }}
        onBlur={(e) => {
          e.currentTarget.style.background = readOnly ? 'transparent' : 'white'
          e.currentTarget.style.borderColor = 'transparent'
          e.currentTarget.style.boxShadow = 'none'
        }}
        onMouseEnter={(e) => {
          if (readOnly) return
          if (document.activeElement !== e.currentTarget) {
            e.currentTarget.style.borderColor = 'var(--linen-300)'
          }
        }}
        onMouseLeave={(e) => {
          if (document.activeElement !== e.currentTarget) {
            e.currentTarget.style.borderColor = 'transparent'
          }
        }}
      />
    </div>
  )
})

// (RowInput uses React.forwardRef)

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

function inputStyle(readOnly?: boolean): React.CSSProperties {
  return {
    background: readOnly ? 'var(--linen-50)' : 'white',
    border: '1px solid var(--linen-300)',
    color: 'var(--ink-900)',
    letterSpacing: '-0.005em',
    cursor: readOnly ? 'not-allowed' : 'text',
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
