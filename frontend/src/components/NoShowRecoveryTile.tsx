/**
 * No-show recovery dashboard tile (P5-13).
 *
 * Renders a single ``KpiCard`` showing the PRD's headline metric:
 * the rolling 30-day no-show rate, with the recovery rate as the
 * secondary line. One screen real-estate slot, three numbers.
 *
 * Visual rules
 * ------------
 * - Primary value is the no-show rate ("X%"). That's the metric the
 *   PRD targets ("no-show rate ↓ 30%"). The recovery rate is the
 *   secondary line — it's the *direction of travel* for the same
 *   number and matters more day-to-day.
 * - ``metaTone`` flips by recovery rate, not by no-show rate. A high
 *   no-show rate is the bad news; a high recovery rate is the
 *   redemption. A clinic with 25% no-shows but 80% recovery is doing
 *   *better* than a clinic with 12% no-shows and 0% recovery, because
 *   they're actively pulling missed patients back.
 *     - recovery ≥ 50%   → 'good' (green meta line)
 *     - recovery 25–49%  → 'warn' (amber)
 *     - recovery <  25%  → 'bad'  (red)  — only when no_shows > 0
 *     - no_shows == 0    → 'default'     — nothing to recover from
 * - Card ``tone`` is amber: this is information, not an alert. A red
 *   card here would visually shout louder than the pending-invoices
 *   card, which is a financial risk; we don't want to teach the
 *   manager that no-shows are scarier than unpaid invoices.
 * - Click target: ``/reports?report=no_show_recovery`` (existing
 *   reports page; the team can add a dedicated view later).
 *
 * Why a separate component, not inline in DashboardPage
 * -----------------------------------------------------
 * Three reasons:
 * - The metaTone logic is non-trivial and we want it testable.
 * - The same tile will live on the retention dashboard from P5-12;
 *   reusing the component avoids drift between the two pages.
 * - DashboardPage.tsx is already ~600 lines; one more inline branch
 *   makes the file harder to scan.
 */
import * as React from 'react'
import { TrendingDown } from 'lucide-react'

import { KpiCard } from '@/components/crest'


// ── Types ────────────────────────────────────────────────────────────────────

export interface NoShowRecoveryWindow {
  no_shows:          number
  completed:         number
  no_show_rate_pct:  number
  recovered:         number
  recovery_rate_pct: number
}

export interface NoShowRecoveryData {
  today:        number
  window_days:  number
  window:       NoShowRecoveryWindow
}

interface Props {
  data?:    NoShowRecoveryData
  onClick?: () => void
}


// ── Pure helper for visual tone (testable in isolation) ─────────────────────

export type MetaTone = 'default' | 'good' | 'warn' | 'bad'

export function recoveryMetaTone(
  noShows: number, recoveryRatePct: number,
): MetaTone {
  // Nothing to recover from → neutral. Don't paint a green card just
  // because a clinic had zero no-shows; that's not a P5-03 success,
  // it's just a slow week.
  if (noShows === 0) return 'default'
  if (recoveryRatePct >= 50)  return 'good'
  if (recoveryRatePct >= 25)  return 'warn'
  return 'bad'
}


// ── Component ───────────────────────────────────────────────────────────────

export function NoShowRecoveryTile({ data, onClick }: Props) {
  // Loading state — match the surrounding KPI grid's skeleton conventions.
  if (!data) {
    return (
      <KpiCard
        icon={<TrendingDown size={15} strokeWidth={1.75} />}
        label={`No-show rate · ${30}-day`}
        value="—"
        meta="Loading…"
        tone="amber"
      />
    )
  }

  const { window, today, window_days } = data
  const { no_shows, recovery_rate_pct } = window

  // Primary value: no-show rate as a percentage with one decimal.
  // Render '0%' (not '0.0%') when the value is an integer, to match
  // the cleanness of the other numeric tiles.
  const valueDisplay = formatPercent(window.no_show_rate_pct)

  // Secondary line. Three states:
  //  - No no-shows in the window      → "No missed appointments — nothing to recover"
  //  - No-shows but no recoveries     → "X missed · 0 recovered"
  //  - At least one recovery          → "Y of X missed recovered (Z%)"
  let meta: string
  if (no_shows === 0) {
    meta = `No missed appointments in ${window_days} days`
  } else if (window.recovered === 0) {
    meta = `${no_shows} missed · 0 recovered yet`
  } else {
    meta = `${window.recovered} of ${no_shows} recovered (${formatPercent(recovery_rate_pct)})`
  }

  // "Today" suffix — only when there's a no-show today, to avoid
  // cluttering the tile on a quiet day.
  if (today > 0) {
    meta = `${today} today · ` + meta
  }

  return (
    <KpiCard
      icon={<TrendingDown size={15} strokeWidth={1.75} />}
      label={`No-show rate · ${window_days}-day`}
      value={valueDisplay}
      meta={meta}
      metaTone={recoveryMetaTone(no_shows, recovery_rate_pct)}
      tone="amber"
      onClick={onClick}
    />
  )
}


// ── Helpers ─────────────────────────────────────────────────────────────────

function formatPercent(n: number): string {
  // Single decimal unless it's a clean integer. Aligns visual length
  // across the KPI grid.
  if (Number.isInteger(n)) return `${n}%`
  return `${n.toFixed(1)}%`
}
