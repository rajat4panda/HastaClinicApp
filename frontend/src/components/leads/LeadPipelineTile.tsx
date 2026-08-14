/**
 * LeadPipelineTile.tsx — compact pipeline funnel for the dashboard.
 *
 * Drops into DashboardPage.tsx. Drives off useLeadPipeline so it stays
 * live (1-min refetch) without the dashboard caring about the details.
 *
 *   ┌──────────────────────────────────┐
 *   │ Lead pipeline      View all  →   │
 *   │ ▓▓▓▓▓▓▓▓▓▓▓▓▓ NEW          14    │
 *   │ ▓▓▓▓▓▓▓▓     CONTACTED      8    │
 *   │ ▓▓▓▓         QUALIFIED      4    │
 *   │ ▓▓           CONSULTED      2    │
 *   │ ▓            WON             1    │
 *   │              LOST            3    │
 *   └──────────────────────────────────┘
 */
import { ArrowRight } from 'lucide-react'
import { Link } from 'react-router-dom'

import { LEAD_STAGES, useLeadPipeline, type LeadStage } from '@/api/leads'
import { useCurrentUser } from '@/hooks/useCurrentUser'
import { cn } from '@/lib/utils'

const STAGE_LABEL: Record<LeadStage, string> = {
  NEW: 'New', CONTACTED: 'Contacted', QUALIFIED: 'Qualified',
  CONSULTED: 'Consulted', WON: 'Won', LOST: 'Lost',
}

const STAGE_BAR: Record<LeadStage, string> = {
  NEW:       'bg-[var(--mon-400)]',
  CONTACTED: 'bg-[var(--gold-400)]',
  QUALIFIED: 'bg-[var(--kumkum-400)]',
  CONSULTED: 'bg-[var(--mon-600)]',
  WON:       'bg-emerald-500',
  LOST:      'bg-stone-400',
}

export function LeadPipelineTile() {
  const { user } = useCurrentUser()
  const { data, isLoading } = useLeadPipeline(user?.branch_id ?? undefined)

  const countMap: Record<LeadStage, number> = {
    NEW: 0, CONTACTED: 0, QUALIFIED: 0, CONSULTED: 0, WON: 0, LOST: 0,
  }
  for (const row of data?.counts ?? []) countMap[row.stage] = row.count

  // Funnel: scale bars to the largest count (excluding LOST so a
  // pile of LOST doesn't dwarf the open pipeline).
  const activeMax = Math.max(
    1,
    countMap.NEW, countMap.CONTACTED, countMap.QUALIFIED,
    countMap.CONSULTED, countMap.WON,
  )

  return (
    <div className="rounded-lg border border-stone-200 bg-white p-4">
      <div className="mb-3 flex items-center justify-between">
        <div>
          <div className="font-display font-semibold tracking-tight text-[15px] text-stone-800">Lead pipeline</div>
          <div className="text-[11px] text-stone-500">
            {isLoading ? '…' : `${data?.total ?? 0} total leads`}
          </div>
        </div>
        <Link
          to="/leads"
          className="inline-flex items-center gap-1 text-[12px] text-[var(--mon-700)] hover:underline"
        >
          View all
          <ArrowRight size={11} strokeWidth={1.75} />
        </Link>
      </div>

      <ul className="space-y-1.5">
        {LEAD_STAGES.map(stage => {
          const count = countMap[stage]
          const widthPct = stage === 'LOST'
            ? 100   // baseline bar
            : Math.max(2, Math.round((count / activeMax) * 100))

          return (
            <li key={stage} className="flex items-center gap-2 text-[12px]">
              <span className="w-20 text-stone-500">{STAGE_LABEL[stage]}</span>
              <div className="relative h-2 flex-1 overflow-hidden rounded-full bg-stone-100">
                <div
                  className={cn(
                    'absolute inset-y-0 left-0',
                    stage === 'LOST' ? 'bg-stone-200' : STAGE_BAR[stage],
                  )}
                  style={{ width: `${widthPct}%` }}
                />
              </div>
              <span className="w-6 text-right tabular-nums text-stone-700">{count}</span>
            </li>
          )
        })}
      </ul>

      <ConversionStrip counts={countMap} />
    </div>
  )
}

function ConversionStrip({ counts }: { counts: Record<LeadStage, number> }) {
  const closed = counts.WON + counts.LOST
  const conv = closed > 0 ? (counts.WON / closed) * 100 : null

  return (
    <div className="mt-4 grid grid-cols-3 gap-2 border-t border-stone-100 pt-3 text-[11px]">
      <Stat label="Won (30d)"     value={counts.WON}  tone="emerald" />
      <Stat label="Lost (30d)"    value={counts.LOST} tone="stone" />
      <Stat
        label="Conversion"
        value={conv === null ? '—' : `${conv.toFixed(0)}%`}
        tone={conv !== null && conv >= 50 ? 'emerald' : 'stone'}
      />
    </div>
  )
}

function Stat({ label, value, tone }: { label: string; value: number | string; tone: 'emerald' | 'stone' }) {
  return (
    <div>
      <div className="text-stone-500">{label}</div>
      <div className={cn(
        'mt-0.5 font-display font-semibold tracking-tight text-base',
        tone === 'emerald' ? 'text-emerald-700' : 'text-stone-700',
      )}>
        {value}
      </div>
    </div>
  )
}
