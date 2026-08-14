/**
 * CPLTile — S6.
 *
 * A drop-in dashboard tile that shows top-3 campaigns by spend over the
 * last 7 days, with CPL for each. Designed to slot into DashboardPage at
 * the operator's discretion (same pattern as S5's LeadPipelineTile).
 *
 * Not auto-inserted because DashboardPage uses Crest primitives and the
 * placement is a layout decision, not a logic decision. To slot in:
 *
 *   import { CPLTile } from '@/components/dashboard/CPLTile'
 *   <CPLTile />
 *
 * Click anywhere on the tile to navigate to /ad-attribution for the full
 * dashboard.
 */
import { useNavigate } from 'react-router-dom'
import { ArrowRight, PieChart } from 'lucide-react'

import { useCpl } from '@/api/ads'

function fmtINR(value: string | null | undefined): string {
  if (!value) return '—'
  const n = parseFloat(value)
  if (!Number.isFinite(n)) return '—'
  return `₹${n.toLocaleString('en-IN', { maximumFractionDigits: 0 })}`
}

export function CPLTile() {
  const navigate = useNavigate()
  const { data, isLoading } = useCpl({ days: 7 })

  // Rows are already sorted by spend descending in the backend.
  // Filter out zero-spend rows for this tile — operators want to see
  // money-burning campaigns, not organic-only rows.
  const top3 = (data ?? [])
    .filter(r => parseFloat(r.spend) > 0)
    .slice(0, 3)

  return (
    <div
      onClick={() => navigate('/ad-attribution')}
      className="cursor-pointer rounded-lg border border-stone-200 bg-white p-4 transition hover:border-stone-300 hover:shadow-sm"
    >
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <PieChart size={14} strokeWidth={1.75} className="text-stone-500" />
          <div className="text-[11px] uppercase tracking-wide text-stone-500">
            Top campaigns · last 7d
          </div>
        </div>
        <ArrowRight size={13} strokeWidth={1.75} className="text-stone-400" />
      </div>

      {isLoading ? (
        <div className="mt-3 h-16 animate-pulse rounded bg-stone-100" />
      ) : top3.length === 0 ? (
        <div className="mt-3 text-[12px] text-stone-500">
          No ad spend in the last 7 days.
        </div>
      ) : (
        <div className="mt-3 space-y-2">
          {top3.map(r => (
            <div key={r.campaign_name} className="flex items-baseline justify-between gap-3">
              <div className="min-w-0 truncate text-[13px] text-stone-800">
                {r.campaign_name}
              </div>
              <div className="flex items-baseline gap-2 whitespace-nowrap text-[12px]">
                <span className="font-mono text-stone-600">{fmtINR(r.spend)}</span>
                <span className="text-stone-400">·</span>
                <span className="font-mono text-stone-800">
                  {fmtINR(r.cpl)} CPL
                </span>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
