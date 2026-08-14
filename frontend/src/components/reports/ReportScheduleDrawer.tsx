/**
 * HASTA — Report Schedule Drawer · Editorial Wellness
 *
 * Sheet that manages scheduled email deliveries for a single report.
 *
 *   ┌──────────────────────────────────────────────────┐
 *   │ Header: "Schedule delivery" + report title       │
 *   ├──────────────────────────────────────────────────┤
 *   │ Active schedules (if any)                        │
 *   │ ─ per-schedule row: frequency · time · format   │
 *   │                    recipients · pause / delete   │
 *   ├──────────────────────────────────────────────────┤
 *   │ New schedule form                                │
 *   │ ─ Format select                                  │
 *   │ ─ Frequency + send time (2-col)                 │
 *   │ ─ Recipients list (+ add, × remove)             │
 *   │ ─ Save schedule (Monsoon primary)               │
 *   └──────────────────────────────────────────────────┘
 *
 * Hooks preserved verbatim (4 from useReports):
 *   useScheduledDeliveries()
 *   useCreateSchedule()
 *   useDeleteSchedule()
 *   useToggleSchedule()
 *
 * Form still uses react-hook-form + zodResolver, same zod schema,
 * same payload shape in onSubmit.
 */
import { useForm, useFieldArray } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import {
  BellRing, Plus, X, Pause, Play, Trash2, Loader2,
  Mail, Clock, FileText, Repeat, CheckCircle2,
} from 'lucide-react'
import {
  Sheet, SheetContent, SheetHeader, SheetTitle, SheetDescription,
} from '@/components/ui/sheet'
import {
  useCreateSchedule, useDeleteSchedule, useScheduledDeliveries, useToggleSchedule,
} from '@/hooks/useReports'
import type { ExportFormat, ReportMeta, ScheduledDelivery } from '@/types/reports'

// ── Schema (unchanged) ───────────────────────────────────────────────────────

const scheduleSchema = z.object({
  format:     z.enum(['pdf', 'csv', 'xlsx']),
  frequency:  z.enum(['daily', 'weekly', 'monthly']),
  send_time:  z.string().regex(/^\d{2}:\d{2}$/, 'Use HH:MM format'),
  recipients: z.array(z.object({ email: z.string().email('Invalid email') })).min(1, 'Add at least one recipient'),
})

type ScheduleForm = z.infer<typeof scheduleSchema>

// ── Props ────────────────────────────────────────────────────────────────────

interface Props {
  report:  ReportMeta
  open:    boolean
  onClose: () => void
}

// ═══════════════════════════════════════════════════════════════════════════
//  Drawer
// ═══════════════════════════════════════════════════════════════════════════

export function ReportScheduleDrawer({ report, open, onClose }: Props) {
  const { data: allSchedules } = useScheduledDeliveries()
  const createSchedule = useCreateSchedule()
  const deleteSchedule = useDeleteSchedule()
  const toggleSchedule = useToggleSchedule()

  const existingSchedules = (allSchedules ?? []).filter(s => s.report_name === report.name)

  const {
    register,
    handleSubmit,
    control,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<ScheduleForm>({
    resolver: zodResolver(scheduleSchema),
    defaultValues: {
      format:     report.formats[0] as ExportFormat,
      frequency:  'daily',
      send_time:  '21:00',
      recipients: [{ email: '' }],
    },
  })

  const { fields, append, remove } = useFieldArray({ control, name: 'recipients' })

  const onSubmit = async (values: ScheduleForm) => {
    await createSchedule.mutateAsync({
      report_name: report.name,
      format:      values.format,
      frequency:   values.frequency,
      send_time:   values.send_time,
      recipients:  values.recipients.map(r => r.email),
    })
    reset()
  }

  return (
    <Sheet open={open} onOpenChange={(v) => !v && onClose()}>
      <SheetContent
        className="w-full sm:max-w-md overflow-y-auto p-0"
        style={{ background: 'var(--linen-50)' }}
      >
        {/* Header — editorial, with gold wedge */}
        <SheetHeader
          className="px-6 pt-6 pb-5 mb-0 space-y-0 text-left"
          style={{
            background: 'white',
            borderBottom: '1px solid var(--linen-300)',
          }}
        >
          <div className="flex items-center gap-2 mb-2">
            <span
              className="w-7 h-7 rounded-full flex items-center justify-center"
              style={{ background: 'var(--gold-400)', color: 'var(--ink-900)' }}
            >
              <BellRing size={14} />
            </span>
            <span
              style={{
                fontSize: '10px',
                fontWeight: 600,
                letterSpacing: '0.18em',
                textTransform: 'uppercase',
                color: 'var(--gold-700)',
                fontFamily: 'var(--font-mono)',
              }}
            >
              Scheduled delivery
            </span>
          </div>
          <SheetTitle
            className="m-0 p-0"
            style={{
              fontFamily: 'var(--font-display)',
              fontSize: '22px',
              fontWeight: 400,
              color: 'var(--ink-900)',
              letterSpacing: '-0.015em',
              lineHeight: 1.2,
            }}
          >
            {report.title}
          </SheetTitle>
          <SheetDescription
            className="mt-1"
            style={{
              fontSize: '12px',
              color: 'var(--ink-500)',
              letterSpacing: '-0.005em',
            }}
          >
            Auto-generate this report on a recurring schedule and email it to your team.
          </SheetDescription>
        </SheetHeader>

        <div className="px-6 py-5 space-y-6">
          {/* ── Existing schedules ────────────────────────────────────── */}
          {existingSchedules.length > 0 && (
            <section>
              <SectionLabel>Active schedules</SectionLabel>
              <div className="mt-3 space-y-2">
                {existingSchedules.map(s => (
                  <ScheduleRow
                    key={s.id}
                    schedule={s}
                    onDelete={() => deleteSchedule.mutate(s.id)}
                    onToggle={(active) => toggleSchedule.mutate({ id: s.id, is_active: active })}
                    toggling={toggleSchedule.isPending}
                    deleting={deleteSchedule.isPending}
                  />
                ))}
              </div>
            </section>
          )}

          {/* ── New schedule form ─────────────────────────────────────── */}
          <form onSubmit={handleSubmit(onSubmit)} className="space-y-5">
            <SectionLabel>
              {existingSchedules.length > 0 ? 'Add another schedule' : 'New schedule'}
            </SectionLabel>

            {/* Format */}
            <div>
              <FieldLabel icon={<FileText size={11} />}>Format</FieldLabel>
              <select
                {...register('format')}
                className="w-full rounded-lg px-3 py-2 text-[13px] cursor-pointer transition-shadow duration-considered"
                style={{
                  background: 'white',
                  border: '1px solid var(--linen-300)',
                  color: 'var(--ink-900)',
                  letterSpacing: '-0.005em',
                }}
                onFocus={focusRing}
                onBlur={blurRing}
              >
                {report.formats.map(f => (
                  <option key={f} value={f}>{f.toUpperCase()}</option>
                ))}
              </select>
            </div>

            {/* Frequency + time */}
            <div className="grid grid-cols-2 gap-3">
              <div>
                <FieldLabel icon={<Repeat size={11} />}>Frequency</FieldLabel>
                <select
                  {...register('frequency')}
                  className="w-full rounded-lg px-3 py-2 text-[13px] cursor-pointer transition-shadow duration-considered"
                  style={{
                    background: 'white',
                    border: '1px solid var(--linen-300)',
                    color: 'var(--ink-900)',
                    letterSpacing: '-0.005em',
                  }}
                  onFocus={focusRing}
                  onBlur={blurRing}
                >
                  <option value="daily">Daily</option>
                  <option value="weekly">Weekly</option>
                  <option value="monthly">Monthly</option>
                </select>
              </div>
              <div>
                <FieldLabel icon={<Clock size={11} />} required>Send at (IST)</FieldLabel>
                <input
                  {...register('send_time')}
                  type="time"
                  className="w-full rounded-lg px-3 py-2 text-[13px] transition-shadow duration-considered"
                  style={{
                    background: 'white',
                    border: '1px solid var(--linen-300)',
                    color: 'var(--ink-900)',
                    fontFamily: 'var(--font-mono)',
                    letterSpacing: '0.02em',
                  }}
                  onFocus={focusRing}
                  onBlur={blurRing}
                />
                {errors.send_time && (
                  <p
                    className="mt-1"
                    style={{ fontSize: '11px', color: 'var(--kumkum-600)' }}
                  >
                    {errors.send_time.message}
                  </p>
                )}
              </div>
            </div>

            {/* Recipients */}
            <div>
              <FieldLabel icon={<Mail size={11} />} required>Recipients</FieldLabel>
              <div className="space-y-2">
                {fields.map((field, idx) => (
                  <div key={field.id} className="flex gap-2 items-start">
                    <div className="flex-1 min-w-0">
                      <input
                        {...register(`recipients.${idx}.email`)}
                        type="email"
                        placeholder="email@clinic.in"
                        className="w-full rounded-lg px-3 py-2 text-[13px] transition-shadow duration-considered"
                        style={{
                          background: 'white',
                          border: `1px solid ${errors.recipients?.[idx]?.email ? 'var(--kumkum-300)' : 'var(--linen-300)'}`,
                          color: 'var(--ink-900)',
                          letterSpacing: '-0.005em',
                        }}
                        onFocus={focusRing}
                        onBlur={blurRing}
                      />
                      {errors.recipients?.[idx]?.email && (
                        <p
                          className="mt-1"
                          style={{ fontSize: '11px', color: 'var(--kumkum-600)' }}
                        >
                          {errors.recipients[idx]?.email?.message}
                        </p>
                      )}
                    </div>
                    {fields.length > 1 && (
                      <button
                        type="button"
                        onClick={() => remove(idx)}
                        className="shrink-0 w-9 h-9 rounded-lg flex items-center justify-center transition-colors duration-decisive mt-0"
                        style={{
                          background: 'white',
                          border: '1px solid var(--linen-300)',
                          color: 'var(--ink-400)',
                        }}
                        onMouseEnter={(e) => {
                          e.currentTarget.style.background = 'var(--kumkum-50)'
                          e.currentTarget.style.borderColor = 'var(--kumkum-200)'
                          e.currentTarget.style.color = 'var(--kumkum-600)'
                        }}
                        onMouseLeave={(e) => {
                          e.currentTarget.style.background = 'white'
                          e.currentTarget.style.borderColor = 'var(--linen-300)'
                          e.currentTarget.style.color = 'var(--ink-400)'
                        }}
                      >
                        <X size={13} />
                      </button>
                    )}
                  </div>
                ))}
              </div>
              {errors.recipients?.root && (
                <p
                  className="mt-1.5"
                  style={{ fontSize: '11px', color: 'var(--kumkum-600)' }}
                >
                  {errors.recipients.root.message}
                </p>
              )}
              <button
                type="button"
                onClick={() => append({ email: '' })}
                className="mt-2 inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11.5px] transition-colors duration-decisive"
                style={{
                  background: 'transparent',
                  color: 'var(--ink-600)',
                  fontWeight: 500,
                  letterSpacing: '-0.005em',
                }}
                onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--linen-100)' }}
                onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent' }}
              >
                <Plus size={11} />
                Add recipient
              </button>
            </div>

            {/* Save button */}
            <button
              type="submit"
              disabled={isSubmitting}
              className="w-full inline-flex items-center justify-center gap-2 rounded-full px-4 py-2.5 text-[13px] font-medium transition-all duration-considered ease-considered active:scale-[.98] disabled:opacity-50"
              style={{
                background: 'var(--mon-800)',
                color: 'var(--linen-50)',
                boxShadow: '0 1px 2px rgba(11,24,17,0.3)',
                letterSpacing: '-0.005em',
              }}
            >
              {isSubmitting ? (
                <><Loader2 size={13} className="animate-spin" /> Saving…</>
              ) : (
                <><CheckCircle2 size={13} /> Save schedule</>
              )}
            </button>
          </form>
        </div>
      </SheetContent>
    </Sheet>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Schedule row
// ═══════════════════════════════════════════════════════════════════════════

function ScheduleRow({
  schedule, onDelete, onToggle, toggling, deleting,
}: {
  schedule: ScheduledDelivery
  onDelete: () => void
  onToggle: (active: boolean) => void
  toggling: boolean
  deleting: boolean
}) {
  const isActive = schedule.is_active

  return (
    <div
      className="rounded-xl overflow-hidden"
      style={{
        background: 'white',
        border: `1px solid ${isActive ? 'var(--mon-200)' : 'var(--linen-300)'}`,
        boxShadow: 'var(--shadow-xs)',
      }}
    >
      {/* Header row */}
      <div
        className="px-3.5 py-2.5 flex items-center gap-2 flex-wrap"
        style={{
          background: isActive ? 'var(--mon-50)' : 'var(--linen-100)',
          borderBottom: '1px solid var(--linen-200)',
        }}
      >
        <span
          className="inline-flex items-center gap-1.5 rounded-full px-2 py-0.5"
          style={{
            background: isActive ? 'var(--mon-100)' : 'var(--linen-200)',
            color:      isActive ? 'var(--mon-800)' : 'var(--ink-600)',
            fontSize: '10px',
            fontWeight: 500,
            letterSpacing: '0.06em',
            textTransform: 'uppercase',
          }}
        >
          <span
            className="w-1 h-1 rounded-full"
            style={{ background: isActive ? 'var(--mon-600)' : 'var(--ink-400)' }}
          />
          {isActive ? 'Active' : 'Paused'}
        </span>

        <span
          style={{
            fontSize: '12.5px',
            fontWeight: 500,
            color: 'var(--ink-900)',
            letterSpacing: '-0.005em',
            textTransform: 'capitalize',
          }}
        >
          {schedule.frequency}
        </span>

        <span style={{ color: 'var(--ink-400)' }}>·</span>

        <span
          className="inline-flex items-center gap-1"
          style={{
            fontSize: '12px',
            color: 'var(--ink-600)',
            fontFamily: 'var(--font-mono)',
            letterSpacing: '0.02em',
          }}
        >
          <Clock size={10} style={{ color: 'var(--ink-400)' }} />
          {schedule.send_time}
          <span style={{ fontFamily: 'var(--font-sans)', fontSize: '10.5px', color: 'var(--ink-400)', marginLeft: 2 }}>
            IST
          </span>
        </span>

        <span
          className="ml-auto inline-flex items-center rounded-full px-2 py-0.5"
          style={{
            background: 'var(--gold-100)',
            color: 'var(--gold-800)',
            fontSize: '10px',
            fontWeight: 600,
            letterSpacing: '0.06em',
            fontFamily: 'var(--font-mono)',
          }}
        >
          {schedule.format.toUpperCase()}
        </span>
      </div>

      {/* Body */}
      <div className="px-3.5 py-3">
        <div className="flex items-start gap-2">
          <Mail
            size={11}
            className="mt-0.5 shrink-0"
            style={{ color: 'var(--ink-400)' }}
          />
          <p
            className="flex-1 min-w-0"
            style={{
              fontSize: '11.5px',
              color: 'var(--ink-600)',
              letterSpacing: '-0.005em',
              lineHeight: 1.45,
              wordBreak: 'break-word',
            }}
          >
            {schedule.recipients.join(', ')}
          </p>
        </div>

        {/* Actions */}
        <div className="mt-2.5 flex items-center gap-1.5">
          <button
            onClick={() => onToggle(!isActive)}
            disabled={toggling}
            className="inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] transition-colors duration-decisive disabled:opacity-50"
            style={{
              background: 'white',
              border: '1px solid var(--linen-300)',
              color: 'var(--ink-700)',
              fontWeight: 500,
              letterSpacing: '-0.005em',
            }}
            onMouseEnter={(e) => { if (!toggling) e.currentTarget.style.background = 'var(--linen-100)' }}
            onMouseLeave={(e) => { e.currentTarget.style.background = 'white' }}
          >
            {isActive ? <><Pause size={10} /> Pause</> : <><Play size={10} /> Resume</>}
          </button>
          <button
            onClick={onDelete}
            disabled={deleting}
            className="inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] transition-colors duration-decisive disabled:opacity-50"
            style={{
              background: 'white',
              border: '1px solid var(--linen-300)',
              color: 'var(--kumkum-600)',
              fontWeight: 500,
              letterSpacing: '-0.005em',
            }}
            onMouseEnter={(e) => {
              if (!deleting) {
                e.currentTarget.style.background = 'var(--kumkum-50)'
                e.currentTarget.style.borderColor = 'var(--kumkum-200)'
              }
            }}
            onMouseLeave={(e) => {
              e.currentTarget.style.background = 'white'
              e.currentTarget.style.borderColor = 'var(--linen-300)'
            }}
          >
            <Trash2 size={10} />
            Delete
          </button>
        </div>
      </div>
    </div>
  )
}

// ═══════════════════════════════════════════════════════════════════════════
//  Primitives
// ═══════════════════════════════════════════════════════════════════════════

function SectionLabel({ children }: { children: React.ReactNode }) {
  return (
    <p
      style={{
        fontSize: '10px',
        fontWeight: 600,
        letterSpacing: '0.16em',
        color: 'var(--gold-700)',
        textTransform: 'uppercase',
        fontFamily: 'var(--font-mono)',
      }}
    >
      {children}
    </p>
  )
}

function FieldLabel({
  children, icon, required,
}: {
  children: React.ReactNode
  icon?: React.ReactNode
  required?: boolean
}) {
  return (
    <label
      className="flex items-center gap-1 mb-1.5"
      style={{
        fontSize: '10.5px',
        fontWeight: 600,
        letterSpacing: '0.12em',
        color: 'var(--ink-500)',
        textTransform: 'uppercase',
      }}
    >
      {icon && <span style={{ color: 'var(--ink-400)' }}>{icon}</span>}
      {children}
      {required && <span style={{ color: 'var(--kumkum-600)', marginLeft: 2 }}>*</span>}
    </label>
  )
}

function focusRing(e: React.FocusEvent<HTMLInputElement | HTMLSelectElement>) {
  e.currentTarget.style.borderColor = 'var(--mon-500)'
  e.currentTarget.style.boxShadow = '0 0 0 3px rgba(46,79,61,0.14)'
}

function blurRing(e: React.FocusEvent<HTMLInputElement | HTMLSelectElement>) {
  e.currentTarget.style.borderColor = 'var(--linen-300)'
  e.currentTarget.style.boxShadow = 'none'
}
