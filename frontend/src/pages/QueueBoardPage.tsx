/**
 * QueueBoardPage.tsx
 *
 * Live queue board — optimised for front-desk display.
 * Auto-refreshes every 30 seconds via useQueueBoard(date).
 *
 * Cards are colour-coded by status:
 *   BOOKED      → slate
 *   CONFIRMED   → indigo
 *   CHECKED_IN  → amber  (arrived, waiting)
 *   IN_PROGRESS → teal   (with doctor)
 *   COMPLETED   → emerald (dim)
 */
import { format } from 'date-fns'
import { RefreshCw, Users } from 'lucide-react'
import { useState } from 'react'

import { useQueueBoard, useTransitionStatus, type QueueEntry } from '@/api/appointments'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'

// ── Status config ─────────────────────────────────────────────────────────────

const CARD_STYLE: Record<string, { bg: string; token: string; label: string }> = {
  BOOKED:      { bg: 'bg-slate-100  border-slate-200',  token: 'bg-slate-400  text-white', label: 'Waiting'     },
  CONFIRMED:   { bg: 'bg-indigo-50  border-indigo-200', token: 'bg-indigo-500 text-white', label: 'Confirmed'   },
  CHECKED_IN:  { bg: 'bg-amber-50   border-amber-300',  token: 'bg-amber-500  text-white', label: 'Arrived'     },
  IN_PROGRESS: { bg: 'bg-teal-50    border-teal-300',   token: 'bg-teal-600   text-white', label: 'With Doctor' },
  COMPLETED:   { bg: 'bg-emerald-50 border-emerald-200 opacity-50', token: 'bg-emerald-500 text-white', label: 'Done' },
}

const NEXT: Record<string, { label: string; status: string } | null> = {
  BOOKED:      { label: 'Confirm',   status: 'CONFIRMED'   },
  CONFIRMED:   { label: 'Check In',  status: 'CHECKED_IN'  },
  CHECKED_IN:  { label: 'Start',     status: 'IN_PROGRESS' },
  IN_PROGRESS: { label: 'Complete',  status: 'COMPLETED'   },
  COMPLETED:   null,
  CANCELLED:   null,
  NO_SHOW:     null,
}

// ── Component ─────────────────────────────────────────────────────────────────

export default function QueueBoardPage() {
  const [date, setDate] = useState(format(new Date(), 'yyyy-MM-dd'))
  const { data, isFetching, refetch, dataUpdatedAt } = useQueueBoard(date)

  const lastUpdated = dataUpdatedAt
    ? format(new Date(dataUpdatedAt), 'HH:mm:ss')
    : '—'

  return (
    <div className="flex flex-col h-full gap-4 p-6">

      {/* Header */}
      <div className="flex items-center justify-between flex-wrap gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight flex items-center gap-2">
            <Users className="h-6 w-6 text-teal-600" />
            Queue Board
          </h1>
          <p className="text-sm text-muted-foreground mt-0.5">
            {data?.total ?? 0} patient{data?.total !== 1 ? 's' : ''} in queue
            · Updated {lastUpdated}
            · Auto-refreshes every 30s
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Input
            type="date"
            value={date}
            onChange={e => setDate(e.target.value)}
            className="w-44"
          />
          <Button
            variant="outline"
            size="sm"
            onClick={() => refetch()}
            disabled={isFetching}
            className="gap-1"
          >
            <RefreshCw className={cn('h-4 w-4', isFetching && 'animate-spin')} />
            Refresh
          </Button>
        </div>
      </div>

      {/* Status legend */}
      <div className="flex gap-3 flex-wrap">
        {Object.entries(CARD_STYLE).map(([status, style]) => (
          <span key={status} className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <span className={cn('h-2.5 w-2.5 rounded-full', style.token.split(' ')[0])} />
            {style.label}
          </span>
        ))}
      </div>

      {/* Queue cards */}
      {data?.entries.length === 0 ? (
        <div className="flex flex-col items-center justify-center flex-1 text-muted-foreground gap-2">
          <Users className="h-12 w-12 opacity-20" />
          <p className="text-sm">No appointments in queue for {format(new Date(date + 'T00:00:00'), 'dd MMM yyyy')}</p>
        </div>
      ) : (
        <div className="grid gap-3 grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 content-start flex-1 overflow-y-auto">
          {data?.entries.map(entry => (
            <QueueCard key={entry.id} entry={entry} />
          ))}
        </div>
      )}
    </div>
  )
}

// ── Queue card ────────────────────────────────────────────────────────────────

function QueueCard({ entry }: { entry: QueueEntry }) {
  const style      = CARD_STYLE[entry.status] ?? CARD_STYLE['BOOKED']
  const next       = NEXT[entry.status]
  const transition = useTransitionStatus(entry.id)
  const timeStr    = entry.start_time.substring(0, 5)

  return (
    <div className={cn(
      'rounded-xl border-2 p-4 flex flex-col gap-3 transition-all',
      style.bg,
    )}>
      {/* Token + status */}
      <div className="flex items-center justify-between">
        <span className={cn(
          'inline-flex items-center justify-center h-10 w-10 rounded-full text-lg font-bold',
          style.token,
        )}>
          {entry.queue_token}
        </span>
        <span className="text-xs font-medium text-muted-foreground uppercase tracking-wide">
          {style.label}
        </span>
      </div>

      {/* Patient info */}
      <div>
        <p className="font-semibold text-sm leading-tight">{entry.patient_name}</p>
        <p className="text-xs font-mono text-muted-foreground">{entry.hac_code}</p>
      </div>

      {/* Meta */}
      <div className="text-xs text-muted-foreground space-y-0.5">
        <p>⏰ {timeStr}</p>
        {entry.department && <p>🏥 {entry.department}</p>}
        {entry.doctor_name && <p>👨‍⚕️ {entry.doctor_name}</p>}
      </div>

      {/* Action button */}
      {next && (
        <Button
          size="sm"
          className={cn(
            'w-full text-xs h-8 mt-auto',
            entry.status === 'CHECKED_IN'
              ? 'bg-teal-600 hover:bg-teal-700 text-white'
              : '',
          )}
          variant={entry.status === 'CHECKED_IN' ? 'default' : 'outline'}
          disabled={transition.isPending}
          onClick={() => transition.mutate({ status: next.status })}
        >
          {transition.isPending ? '…' : next.label}
        </Button>
      )}
    </div>
  )
}
