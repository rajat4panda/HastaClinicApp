/**
 * HASTA — Lead Detail
 *
 * Single-lead workspace. Three columns on wide screens, stacks on narrow:
 *   ┌──────────────┬───────────────────────┐
 *   │ Profile card │ Activity timeline     │
 *   │ Stage chip   │ + Log call/WA/note    │
 *   │ Quick actions│                       │
 *   ├──────────────┤                       │
 *   │ Convert / Lost                       │
 *   └──────────────┴───────────────────────┘
 */
import { formatDistanceToNow } from 'date-fns'
import {
  ArrowLeft, ArrowRight, CheckCircle2, MessageCircle, Phone, PhoneOff,
  StickyNote, UserCheck, XCircle,
} from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'

import {
  useAddLeadActivity,
  useLead,
  useTransitionLead,
  type LeadActivityType,
  type LeadStage,
} from '@/api/leads'
import { useAssignLead } from '@/api/allocation'   // S17-A
import { useQuery } from '@tanstack/react-query'   // S17-A — staff list for picker
import axios from '@/lib/axios'                    // S17-A
import { LeadConvertDialog } from '@/components/leads/LeadConvertDialog'
import { LeadLostDialog } from '@/components/leads/LeadLostDialog'
import { ScoreBreakdownPanel } from '@/components/leads/scoring/ScoreBreakdownPanel'   // S13
import { useCurrentUser } from '@/hooks/useCurrentUser'
import { cn } from '@/lib/utils'

const STAGE_TONE: Record<LeadStage, string> = {
  NEW:       'bg-[var(--mon-50)]    text-[var(--mon-700)]    border-[var(--mon-200)]',
  CONTACTED: 'bg-[var(--gold-50)]   text-[var(--gold-700)]   border-[var(--gold-200)]',
  QUALIFIED: 'bg-[var(--kumkum-50)] text-[var(--kumkum-700)] border-[var(--kumkum-200)]',
  CONSULTED: 'bg-[var(--mon-50)]    text-[var(--mon-700)]    border-[var(--mon-300)]',
  WON:       'bg-emerald-50         text-emerald-700         border-emerald-200',
  LOST:      'bg-stone-100          text-stone-600           border-stone-300',
}

const NEXT_STAGE: Partial<Record<LeadStage, LeadStage>> = {
  NEW: 'CONTACTED',
  CONTACTED: 'QUALIFIED',
  QUALIFIED: 'CONSULTED',
}

const ACTIVITY_ICON: Record<LeadActivityType, JSX.Element> = {
  CREATED:      <UserCheck     size={14} strokeWidth={1.75} />,
  ASSIGNED:     <UserCheck     size={14} strokeWidth={1.75} />,
  CONTACTED:    <Phone         size={14} strokeWidth={1.75} />,
  NOTE:         <StickyNote    size={14} strokeWidth={1.75} />,
  STAGE_CHANGE: <ArrowRight    size={14} strokeWidth={1.75} />,
  CONVERTED:    <CheckCircle2  size={14} strokeWidth={1.75} />,
  LOST:         <PhoneOff      size={14} strokeWidth={1.75} />,
}

function avatarGradient(id: string): string {
  const gradients = [
    'linear-gradient(135deg, var(--mon-500), var(--mon-700))',
    'linear-gradient(135deg, var(--gold-400), var(--gold-600))',
    'linear-gradient(135deg, var(--kumkum-400), var(--kumkum-600))',
  ]
  let h = 0
  for (let i = 0; i < id.length; i++) h = (h * 31 + id.charCodeAt(i)) | 0
  return gradients[Math.abs(h) % gradients.length]
}

function initials(name: string): string {
  return name.split(' ').filter(Boolean).slice(0, 2).map(w => w[0]!.toUpperCase()).join('')
}

// ── Owner card (S17-A) ───────────────────────────────────────────────────────
// Shows the current owner and lets any staff member reassign (or unassign).
// Mirrors the backend policy: the pipeline is a shared resource, so the
// picker isn't role-gated — every change lands in the activity log.

interface StaffLite { id: string; full_name: string; role: string; is_active: boolean }

function OwnerCard({ leadId, ownerId }: { leadId: string; ownerId: string | null }) {
  const { data: staff = [] } = useQuery<StaffLite[]>({
    queryKey: ['staff', 'for-allocation'],
    queryFn: () => axios.get('/staff').then(r => r.data),
  })
  const assign = useAssignLead(leadId)
  const owner = staff.find(s => s.id === ownerId)

  return (
    <div className="rounded-lg border border-stone-200 bg-white p-4">
      <div className="mb-2 text-[11px] font-medium uppercase tracking-wider text-stone-400">
        Owner
      </div>
      <div className="flex items-center gap-2">
        <select
          value={ownerId ?? ''}
          onChange={e => assign.mutate(e.target.value === '' ? null : e.target.value)}
          disabled={assign.isPending}
          className="h-8 w-full rounded-md border border-stone-200 bg-white px-2 text-[13px] text-stone-700 focus:border-[var(--mon-400)] focus:outline-none disabled:opacity-50"
        >
          <option value="">Unassigned</option>
          {staff.filter(s => s.is_active).map(s => (
            <option key={s.id} value={s.id}>
              {s.full_name} ({s.role})
            </option>
          ))}
        </select>
      </div>
      {ownerId && !owner && (
        <div className="mt-1.5 text-[11px] text-stone-400">
          Current owner is not in this branch's staff list.
        </div>
      )}
    </div>
  )
}

// ── Activity composer ───────────────────────────────────────────────────────

function ActivityComposer({ leadId }: { leadId: string }) {
  const [channel, setChannel] = useState<'call' | 'whatsapp' | 'email' | 'in_person' | 'note'>('call')
  const [summary, setSummary] = useState('')
  const add = useAddLeadActivity(leadId)

  const submit = () => {
    if (!summary.trim()) return
    const isNote = channel === 'note'
    add.mutate(
      {
        activity_type: isNote ? 'NOTE' : 'CONTACTED',
        channel: isNote ? undefined : channel,
        summary: summary.trim(),
      },
      { onSuccess: () => setSummary('') },
    )
  }

  const channels: { key: typeof channel; label: string; icon: JSX.Element }[] = [
    { key: 'call',      label: 'Call',     icon: <Phone        size={13} strokeWidth={1.75} /> },
    { key: 'whatsapp',  label: 'WhatsApp', icon: <MessageCircle size={13} strokeWidth={1.75} /> },
    { key: 'email',     label: 'Email',    icon: <MessageCircle size={13} strokeWidth={1.75} /> },
    { key: 'in_person', label: 'In-person',icon: <UserCheck    size={13} strokeWidth={1.75} /> },
    { key: 'note',      label: 'Note',     icon: <StickyNote   size={13} strokeWidth={1.75} /> },
  ]

  return (
    <div className="rounded-lg border border-stone-200 bg-white p-3">
      <div className="mb-2 flex gap-1">
        {channels.map(c => (
          <button
            key={c.key}
            onClick={() => setChannel(c.key)}
            className={cn(
              'inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[11px]',
              channel === c.key
                ? 'border-[var(--mon-300)] bg-[var(--mon-50)] text-[var(--mon-700)]'
                : 'border-stone-200 bg-white text-stone-500 hover:bg-stone-50',
            )}
          >
            {c.icon}
            {c.label}
          </button>
        ))}
      </div>
      <textarea
        rows={2}
        value={summary}
        onChange={(e) => setSummary(e.target.value)}
        placeholder={
          channel === 'note'
            ? 'Add an internal note (visible to staff only)…'
            : `What happened on the ${channel}?`
        }
        className="w-full resize-none rounded-md border border-stone-200 bg-white p-2 text-[13px] placeholder:text-stone-400 focus:border-[var(--mon-400)] focus:outline-none"
      />
      <div className="mt-2 flex justify-end">
        <button
          onClick={submit}
          disabled={!summary.trim() || add.isPending}
          className="rounded-md bg-[var(--mon-700)] px-3 py-1.5 text-[12px] font-medium text-white hover:bg-[var(--mon-800)] disabled:opacity-50"
        >
          {add.isPending ? 'Logging…' : 'Log'}
        </button>
      </div>
    </div>
  )
}

// ── Page ────────────────────────────────────────────────────────────────────

export default function LeadDetailPage() {
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const { user: currentUser } = useCurrentUser()
  const [convertOpen, setConvertOpen] = useState(false)
  const [lostOpen, setLostOpen] = useState(false)

  const { data: lead, isLoading } = useLead(id ?? '')
  const transition = useTransitionLead(id ?? '')

  if (isLoading) {
    return <div className="grid h-full place-items-center text-stone-400">Loading…</div>
  }
  if (!lead) {
    return (
      <div className="grid h-full place-items-center text-stone-400">
        Lead not found.
      </div>
    )
  }

  const nextStage = NEXT_STAGE[lead.stage]
  const isTerminal = lead.stage === 'WON' || lead.stage === 'LOST'

  return (
    <div className="px-6 py-6">
      {/* ── Breadcrumb ─────────────────────────────────────────────────────── */}
      <Link
        to="/leads"
        className="inline-flex items-center gap-1 text-[12px] text-stone-500 hover:text-stone-800"
      >
        <ArrowLeft size={12} strokeWidth={1.75} />
        Back to pipeline
      </Link>

      {/* ── Header ─────────────────────────────────────────────────────────── */}
      <div className="mt-3 flex items-start justify-between gap-4">
        <div className="flex items-center gap-3">
          <div
            className="grid h-14 w-14 place-items-center rounded-full text-[16px] font-semibold text-white"
            style={{ background: avatarGradient(lead.id) }}
          >
            {initials(lead.full_name)}
          </div>
          <div>
            <h1 className="font-display font-semibold tracking-tight text-2xl text-stone-800">{lead.full_name}</h1>
            <div className="mt-0.5 flex items-center gap-2 text-[12px] text-stone-500">
              <span className="font-mono">{lead.phone}</span>
              {lead.email && <span>· {lead.email}</span>}
              <span className="rounded-full bg-stone-100 px-2 py-0.5 text-[10px] uppercase tracking-wide text-stone-600">
                {lead.source}
              </span>
            </div>
          </div>
        </div>
        <span className={cn(
          'rounded-full border px-3 py-1 text-[11px] font-medium uppercase tracking-wider',
          STAGE_TONE[lead.stage],
        )}>
          {lead.stage}
        </span>
      </div>

      {/* ── Body grid ──────────────────────────────────────────────────────── */}
      <div className="mt-6 grid gap-4 lg:grid-cols-[320px_1fr]">
        {/* Left column — actions */}
        <div className="space-y-3">
          <div className="rounded-lg border border-stone-200 bg-white p-4">
            <div className="mb-3 text-[11px] font-medium uppercase tracking-wider text-stone-400">
              Quick actions
            </div>
            {!isTerminal && nextStage && (
              <button
                onClick={() => transition.mutate({ new_stage: nextStage })}
                disabled={transition.isPending}
                className="mb-2 inline-flex w-full items-center justify-center gap-1.5 rounded-md border border-[var(--mon-300)] bg-[var(--mon-50)] px-3 py-2 text-[13px] font-medium text-[var(--mon-700)] hover:bg-[var(--mon-100)] disabled:opacity-50"
              >
                <ArrowRight size={14} strokeWidth={2} />
                Move to {nextStage}
              </button>
            )}
            {!isTerminal && (
              <button
                onClick={() => setConvertOpen(true)}
                className="mb-2 inline-flex w-full items-center justify-center gap-1.5 rounded-md bg-emerald-600 px-3 py-2 text-[13px] font-medium text-white hover:bg-emerald-700"
              >
                <CheckCircle2 size={14} strokeWidth={2} />
                Convert to patient
              </button>
            )}
            {!isTerminal && (
              <button
                onClick={() => setLostOpen(true)}
                className="inline-flex w-full items-center justify-center gap-1.5 rounded-md border border-stone-200 bg-white px-3 py-2 text-[13px] text-stone-600 hover:bg-stone-50"
              >
                <XCircle size={14} strokeWidth={2} />
                Mark as lost
              </button>
            )}
            {lead.stage === 'WON' && lead.converted_patient_id && (
              <Link
                to={`/patients/${lead.converted_patient_id}`}
                className="inline-flex w-full items-center justify-center gap-1.5 rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-[13px] font-medium text-emerald-700 hover:bg-emerald-100"
              >
                <UserCheck size={14} strokeWidth={2} />
                View patient record
              </Link>
            )}
            {lead.stage === 'LOST' && (
              <div className="rounded-md border border-stone-200 bg-stone-50 p-2 text-[12px] text-stone-600">
                <div className="font-medium">Lost: {lead.lost_reason}</div>
                {lead.lost_notes && <div className="mt-0.5 text-stone-500">{lead.lost_notes}</div>}
              </div>
            )}
          </div>

          {/* S17-A — owner assignment */}
          <OwnerCard leadId={lead.id} ownerId={lead.owner_id} />

          {/* S13 — Score breakdown panel ("Why this score?") */}
          <ScoreBreakdownPanel leadId={lead.id} />

          <div className="rounded-lg border border-stone-200 bg-white p-4 text-[12px] text-stone-600">
            <div className="mb-2 text-[11px] font-medium uppercase tracking-wider text-stone-400">
              Source
            </div>
            <div className="space-y-0.5">
              <div><span className="text-stone-400">source:</span> {lead.source}</div>
              {lead.utm_source &&  <div><span className="text-stone-400">utm_source:</span> {lead.utm_source}</div>}
              {lead.utm_medium &&  <div><span className="text-stone-400">utm_medium:</span> {lead.utm_medium}</div>}
              {lead.utm_campaign && <div><span className="text-stone-400">campaign:</span> {lead.utm_campaign}</div>}
            </div>
            {lead.notes && (
              <>
                <div className="mt-3 text-[11px] font-medium uppercase tracking-wider text-stone-400">
                  Intake notes
                </div>
                <div className="mt-1 whitespace-pre-wrap text-stone-700">{lead.notes}</div>
              </>
            )}
          </div>
        </div>

        {/* Right column — timeline */}
        <div className="space-y-3">
          {!isTerminal && <ActivityComposer leadId={lead.id} />}

          <div className="rounded-lg border border-stone-200 bg-white">
            <div className="border-b border-stone-100 px-4 py-2.5 text-[11px] font-medium uppercase tracking-wider text-stone-400">
              Activity timeline
            </div>
            {lead.activities.length === 0 ? (
              <div className="p-6 text-center text-[13px] text-stone-400">No activity yet.</div>
            ) : (
              <ol className="divide-y divide-stone-100">
                {lead.activities.map(a => (
                  <li key={a.id} className="flex gap-3 px-4 py-3">
                    <div className="mt-0.5 grid h-6 w-6 flex-shrink-0 place-items-center rounded-full bg-stone-100 text-stone-600">
                      {ACTIVITY_ICON[a.activity_type]}
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-baseline gap-2">
                        <span className="text-[12px] font-medium uppercase tracking-wider text-stone-700">
                          {a.activity_type.replace('_', ' ')}
                        </span>
                        {a.channel && (
                          <span className="rounded-full bg-stone-50 px-1.5 py-0.5 text-[10px] text-stone-500">
                            {a.channel}
                          </span>
                        )}
                        <span className="ml-auto text-[11px] text-stone-400">
                          {formatDistanceToNow(new Date(a.occurred_at), { addSuffix: true })}
                        </span>
                      </div>
                      {a.summary && (
                        <div className="mt-1 whitespace-pre-wrap text-[13px] text-stone-700">{a.summary}</div>
                      )}
                    </div>
                  </li>
                ))}
              </ol>
            )}
          </div>
        </div>
      </div>

      <LeadConvertDialog
        leadId={lead.id}
        defaultName={lead.full_name}
        defaultBranchId={lead.branch_id ?? currentUser?.branch_id ?? ''}
        open={convertOpen}
        onOpenChange={setConvertOpen}
        onSuccess={(patientId) => {
          setConvertOpen(false)
          navigate(`/patients/${patientId}`)
        }}
      />

      <LeadLostDialog
        leadId={lead.id}
        open={lostOpen}
        onOpenChange={setLostOpen}
      />
    </div>
  )
}
