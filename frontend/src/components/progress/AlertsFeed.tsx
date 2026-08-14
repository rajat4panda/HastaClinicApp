/**
 * components/progress/AlertsFeed.tsx — list of OPEN progress alerts.
 *
 * Two variants share the same component:
 *   • patient-scoped: filter the branch-wide feed by patient_id, shown
 *     inside Patient Detail → Progress
 *   • branch-scoped:  shown on a future Branch Alerts page; this
 *     component is the building block.
 *
 * Each card surfaces the alert type, headline, and the source patient.
 * Branch Manager and above can acknowledge or dismiss inline.
 */
import { formatDistanceToNow, parseISO } from 'date-fns'
import { AlertCircle, Check, X } from 'lucide-react'

import {
  ALERT_TYPE_LABEL,
  ALERT_TYPE_TONE,
  alertHeadline,
  useAcknowledgeAlert,
  useBranchAlerts,
  type ProgressAlert,
} from '@/api/progress'
import { cn } from '@/lib/utils'

interface Props {
  branchId:   string
  /** When provided, filter the feed to this patient only. */
  patientId?: string
  /** Max rows to render; defaults to all returned by the API. */
  limit?:     number
  /** Hide the card wrapper — useful when embedded inside another card. */
  bare?:      boolean
  emptyLabel?: string
}

export function AlertsFeed({
  branchId, patientId, limit, bare, emptyLabel,
}: Props) {
  const { data: alerts, isLoading } = useBranchAlerts(branchId)
  const ack = useAcknowledgeAlert(branchId)

  const filtered = (alerts ?? [])
    .filter(a => !patientId || a.patient_id === patientId)
    .slice(0, limit ?? Infinity)

  const Wrapper: React.FC<{ children: React.ReactNode }> = ({ children }) =>
    bare
      ? <div>{children}</div>
      : (
        <div
          className="rounded-2xl border border-[var(--linen-300)] bg-white p-5"
          style={{ boxShadow: 'var(--shadow-xs)' }}
        >
          <div className="flex items-baseline justify-between mb-4">
            <h3 className="text-sm font-medium tracking-tight text-[var(--ink-900)]">
              {patientId ? 'Progress alerts' : 'Open alerts'}
            </h3>
            <span className="text-[11px] uppercase tracking-wider text-[var(--ink-500)]">
              {filtered.length} open
            </span>
          </div>
          {children}
        </div>
      )

  if (isLoading) {
    return (
      <Wrapper>
        <div className="space-y-2 animate-pulse">
          {Array.from({ length: 2 }).map((_, i) => (
            <div key={i} className="h-14 bg-stone-100 rounded-lg" />
          ))}
        </div>
      </Wrapper>
    )
  }

  if (filtered.length === 0) {
    return (
      <Wrapper>
        <div className="text-xs text-[var(--ink-500)] italic py-2">
          {emptyLabel ?? 'No open alerts.'}
        </div>
      </Wrapper>
    )
  }

  return (
    <Wrapper>
      <div className="space-y-2">
        {filtered.map(a => (
          <AlertRow
            key={a.id}
            alert={a}
            onAck={() => ack.mutate({ alertId: a.id, status: 'ACKNOWLEDGED' })}
            onDismiss={() => ack.mutate({
              alertId: a.id,
              status:  'DISMISSED',
              reason:  'Dismissed from feed',
            })}
          />
        ))}
      </div>
    </Wrapper>
  )
}

function AlertRow({
  alert, onAck, onDismiss,
}: {
  alert: ProgressAlert
  onAck: () => void
  onDismiss: () => void
}) {
  return (
    <div
      className={cn(
        'rounded-lg border px-3 py-2.5 flex items-start gap-3',
        ALERT_TYPE_TONE[alert.alert_type],
      )}
    >
      <AlertCircle className="w-4 h-4 mt-0.5 flex-shrink-0 opacity-80" />
      <div className="flex-1 min-w-0">
        <div className="flex items-baseline gap-2 mb-0.5">
          <span className="text-[11px] uppercase tracking-wider font-medium">
            {ALERT_TYPE_LABEL[alert.alert_type]}
          </span>
          <span className="text-[10px] opacity-60 tabular-nums">
            {formatDistanceToNow(parseISO(alert.created_at), { addSuffix: true })}
          </span>
        </div>
        <div className="text-sm leading-snug">
          {alertHeadline(alert)}
        </div>
      </div>
      <div className="flex items-center gap-1 flex-shrink-0">
        <button
          onClick={onAck}
          title="Acknowledge"
          className="w-6 h-6 rounded-full hover:bg-white/60 flex items-center justify-center transition-colors"
        >
          <Check className="w-3.5 h-3.5" />
        </button>
        <button
          onClick={onDismiss}
          title="Dismiss"
          className="w-6 h-6 rounded-full hover:bg-white/60 flex items-center justify-center transition-colors"
        >
          <X className="w-3.5 h-3.5" />
        </button>
      </div>
    </div>
  )
}
