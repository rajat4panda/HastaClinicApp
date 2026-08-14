/**
 * HASTA — Ad Attribution · Editorial Wellness
 *
 * S6 dashboard. Three panels:
 *
 *   1. ROI summary cards — total spend, leads, attributed leads, won,
 *      blended CPL, blended CPW, attribution rate.
 *
 *   2. CPL by campaign table — one row per campaign that either incurred
 *      spend or produced leads in the window. Unmatched leads (utm_campaign
 *      not in ad_campaigns) appear in their own "(unmatched)" rows.
 *
 *   3. Funnel by source — grouped by utm_source / lead.source, showing
 *      counts at every stage. Renders as a horizontal stacked summary.
 *
 * Date window: 7 / 30 / 90 day rolling buttons. The window is a TanStack
 * query key so changing it refetches with cache reuse if the previous
 * window's data is still warm.
 */
import { format, subDays } from 'date-fns'
import { Info } from 'lucide-react'
import { useMemo, useState } from 'react'

import { useCpl, useFunnel, useRoi } from '@/api/ads'
import type { CplRow, FunnelRow, RoiSummary } from '@/api/ads'
import { cn } from '@/lib/utils'


// ── Helpers ─────────────────────────────────────────────────────────────────

function fmtINR(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === '') return '—'
  const n = typeof value === 'string' ? parseFloat(value) : value
  if (!Number.isFinite(n)) return '—'
  return n.toLocaleString('en-IN', {
    style: 'currency', currency: 'INR', maximumFractionDigits: 0,
  })
}

function fmtPct(value: string | null | undefined): string {
  if (!value) return '—'
  const n = parseFloat(value)
  if (!Number.isFinite(n)) return '—'
  return `${n.toFixed(1)}%`
}

function fmtNum(value: number | null | undefined): string {
  if (value === null || value === undefined) return '—'
  return value.toLocaleString('en-IN')
}


const DAYS_OPTIONS = [7, 30, 90] as const
type DaysOption = (typeof DAYS_OPTIONS)[number]


// ── Page ────────────────────────────────────────────────────────────────────

export default function AdAttributionPage() {
  const [days, setDays] = useState<DaysOption>(30)

  const window = useMemo(() => ({ days }), [days])

  const { data: roi, isLoading: roiLoading } = useRoi(window)
  const { data: cpl, isLoading: cplLoading } = useCpl(window)
  const { data: funnel, isLoading: funnelLoading } = useFunnel(window)

  const dateRangeLabel = useMemo(() => {
    const end = new Date()
    const start = subDays(end, days - 1)
    return `${format(start, 'd MMM')} – ${format(end, 'd MMM yyyy')}`
  }, [days])

  return (
    <div className="flex h-full flex-col bg-stone-50">
      {/* ── Header ─────────────────────────────────────────────────────────── */}
      <div className="border-b border-stone-200 bg-white px-6 py-4">
        <div className="flex items-end justify-between gap-4">
          <div>
            <div className="font-display font-semibold tracking-tight text-2xl text-stone-900">
              Ad Attribution
            </div>
            <div className="mt-0.5 text-[12px] text-stone-500">
              {dateRangeLabel}
            </div>
          </div>
          <div className="flex items-center gap-1.5 rounded-full border border-stone-200 bg-stone-50 p-0.5">
            {DAYS_OPTIONS.map(d => (
              <button
                key={d}
                onClick={() => setDays(d)}
                className={cn(
                  'rounded-full px-3 py-1 text-[12px] transition',
                  days === d
                    ? 'bg-stone-800 text-white'
                    : 'text-stone-600 hover:bg-white',
                )}
              >
                Last {d}d
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* ── Body ───────────────────────────────────────────────────────────── */}
      <div className="flex-1 space-y-6 overflow-y-auto p-6">
        <RoiCards data={roi} isLoading={roiLoading} />

        <section>
          <SectionHead
            title="By Campaign"
            hint="Spend, leads, conversion, CPL per campaign. Unmatched rows are leads whose utm_campaign did not match a known ad campaign."
          />
          <CplTable rows={cpl ?? []} isLoading={cplLoading} />
        </section>

        <section>
          <SectionHead
            title="By Source"
            hint="Pipeline funnel grouped by utm_source (when present) or the lead's recorded source."
          />
          <FunnelTable rows={funnel ?? []} isLoading={funnelLoading} />
        </section>
      </div>
    </div>
  )
}


// ── Sub-components ──────────────────────────────────────────────────────────

function SectionHead({ title, hint }: { title: string; hint: string }) {
  return (
    <div className="mb-2 flex items-center gap-2">
      <h2 className="font-display font-semibold tracking-tight text-lg text-stone-800">{title}</h2>
      <span
        title={hint}
        className="text-stone-400 hover:text-stone-600"
      >
        <Info size={13} strokeWidth={1.75} />
      </span>
    </div>
  )
}


function RoiCards({ data, isLoading }: { data?: RoiSummary; isLoading: boolean }) {
  // 4 stat cards in a row; on narrow viewports they stack via grid.
  const cards = [
    {
      label: 'Total Spend',
      value: fmtINR(data?.spend),
      sub: `${fmtNum(data?.clicks)} clicks`,
    },
    {
      label: 'Total Leads',
      value: fmtNum(data?.total_leads),
      sub: `${fmtNum(data?.attributed_leads)} attributed · ${fmtPct(data?.attribution_rate_pct)}`,
    },
    {
      label: 'Blended CPL',
      value: fmtINR(data?.blended_cpl),
      sub: 'spend ÷ all leads (incl. organic)',
    },
    {
      label: 'Won',
      value: fmtNum(data?.won),
      sub: `${fmtINR(data?.blended_cpw)} cost / win`,
    },
  ]
  return (
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      {cards.map(c => (
        <div
          key={c.label}
          className="rounded-lg border border-stone-200 bg-white p-4"
        >
          <div className="text-[11px] uppercase tracking-wide text-stone-500">
            {c.label}
          </div>
          <div className="mt-1 font-display font-semibold tracking-tight text-2xl text-stone-900">
            {isLoading ? '—' : c.value}
          </div>
          <div className="mt-1 text-[11px] text-stone-500">
            {isLoading ? '...' : c.sub}
          </div>
        </div>
      ))}
    </div>
  )
}


function CplTable({ rows, isLoading }: { rows: CplRow[]; isLoading: boolean }) {
  if (isLoading) {
    return (
      <div className="grid h-40 place-items-center rounded-lg border border-stone-200 bg-white text-stone-400">
        Loading…
      </div>
    )
  }
  if (rows.length === 0) {
    return (
      <div className="grid h-40 place-items-center rounded-lg border border-stone-200 bg-white text-stone-500">
        <div className="text-center">
          <div className="text-sm">No campaign data in this window.</div>
          <div className="mt-1 text-[11px] text-stone-400">
            Connect an ad account on the Ad Accounts page, or wait for the
            next daily sync (02:30 IST).
          </div>
        </div>
      </div>
    )
  }
  return (
    <div className="overflow-hidden rounded-lg border border-stone-200 bg-white">
      <table className="w-full text-[13px]">
        <thead>
          <tr className="border-b border-stone-200 bg-stone-50 text-left text-[11px] uppercase tracking-wide text-stone-500">
            <th className="px-4 py-2.5 font-medium">Campaign</th>
            <th className="px-4 py-2.5 text-right font-medium">Spend</th>
            <th className="px-4 py-2.5 text-right font-medium">Clicks</th>
            <th className="px-4 py-2.5 text-right font-medium">Leads</th>
            <th className="px-4 py-2.5 text-right font-medium">Won</th>
            <th className="px-4 py-2.5 text-right font-medium">CPL</th>
            <th className="px-4 py-2.5 text-right font-medium">CPW</th>
            <th className="px-4 py-2.5 text-right font-medium">Conv.</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => {
            const unmatched = r.external_campaign_id === null
            return (
              <tr
                key={`${r.campaign_name}-${i}`}
                className="border-b border-stone-100 last:border-0 hover:bg-stone-50"
              >
                <td className="px-4 py-2.5">
                  <div className={cn(
                    'font-medium',
                    unmatched ? 'text-stone-500 italic' : 'text-stone-800',
                  )}>
                    {r.campaign_name || '(unmatched)'}
                  </div>
                  {unmatched && (
                    <div className="text-[10px] text-stone-400">
                      Leads with this utm_campaign exist but no matching ad campaign
                    </div>
                  )}
                </td>
                <td className="px-4 py-2.5 text-right font-mono text-stone-700">
                  {fmtINR(r.spend)}
                </td>
                <td className="px-4 py-2.5 text-right font-mono text-stone-600">
                  {fmtNum(r.clicks)}
                </td>
                <td className="px-4 py-2.5 text-right font-mono text-stone-700">
                  {fmtNum(r.leads)}
                </td>
                <td className="px-4 py-2.5 text-right font-mono text-emerald-700">
                  {fmtNum(r.won)}
                </td>
                <td className="px-4 py-2.5 text-right font-mono text-stone-700">
                  {fmtINR(r.cpl)}
                </td>
                <td className="px-4 py-2.5 text-right font-mono text-stone-700">
                  {fmtINR(r.cpw)}
                </td>
                <td className="px-4 py-2.5 text-right font-mono text-stone-600">
                  {fmtPct(r.conversion_rate_pct)}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}


function FunnelTable({ rows, isLoading }: { rows: FunnelRow[]; isLoading: boolean }) {
  if (isLoading) {
    return (
      <div className="grid h-40 place-items-center rounded-lg border border-stone-200 bg-white text-stone-400">
        Loading…
      </div>
    )
  }
  if (rows.length === 0) {
    return (
      <div className="grid h-40 place-items-center rounded-lg border border-stone-200 bg-white text-stone-500">
        No leads in this window.
      </div>
    )
  }
  // Find max total across rows so we can scale the bar widths.
  const maxTotal = Math.max(1, ...rows.map(r => r.total))
  return (
    <div className="overflow-hidden rounded-lg border border-stone-200 bg-white">
      <table className="w-full text-[13px]">
        <thead>
          <tr className="border-b border-stone-200 bg-stone-50 text-left text-[11px] uppercase tracking-wide text-stone-500">
            <th className="px-4 py-2.5 font-medium">Source</th>
            <th className="px-4 py-2.5 text-right font-medium">Total</th>
            <th className="px-4 py-2.5 text-right font-medium">New</th>
            <th className="px-4 py-2.5 text-right font-medium">Contacted</th>
            <th className="px-4 py-2.5 text-right font-medium">Qualified</th>
            <th className="px-4 py-2.5 text-right font-medium">Consulted</th>
            <th className="px-4 py-2.5 text-right font-medium">Won</th>
            <th className="px-4 py-2.5 text-right font-medium">Lost</th>
            <th className="w-32 px-4 py-2.5 font-medium">Volume</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(r => {
            const pct = (r.total / maxTotal) * 100
            return (
              <tr
                key={r.source}
                className="border-b border-stone-100 last:border-0 hover:bg-stone-50"
              >
                <td className="px-4 py-2.5 font-medium text-stone-800">{r.source}</td>
                <td className="px-4 py-2.5 text-right font-mono text-stone-700">{fmtNum(r.total)}</td>
                <td className="px-4 py-2.5 text-right font-mono text-stone-600">{fmtNum(r.new)}</td>
                <td className="px-4 py-2.5 text-right font-mono text-stone-600">{fmtNum(r.contacted)}</td>
                <td className="px-4 py-2.5 text-right font-mono text-stone-600">{fmtNum(r.qualified)}</td>
                <td className="px-4 py-2.5 text-right font-mono text-stone-600">{fmtNum(r.consulted)}</td>
                <td className="px-4 py-2.5 text-right font-mono text-emerald-700">{fmtNum(r.won)}</td>
                <td className="px-4 py-2.5 text-right font-mono text-rose-600">{fmtNum(r.lost)}</td>
                <td className="px-4 py-2.5">
                  <div className="h-1.5 w-full rounded-full bg-stone-100">
                    <div
                      className="h-1.5 rounded-full bg-stone-700"
                      style={{ width: `${pct}%` }}
                    />
                  </div>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
