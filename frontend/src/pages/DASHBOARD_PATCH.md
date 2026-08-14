"""Patch instructions for ``DashboardPage.tsx`` (P5-13).

Three edits — import + type extension + grid insertion. None of them
touches existing tile logic, so visual regression risk is low.

Where in the grid the new tile sits matters. The PRD's headline metric
deserves a top-row slot, but the existing four tiles (today's
appointments, MTD revenue, active patients, pending invoices) are all
operational essentials. Recommendation: put the recovery tile in the
SECOND row, far-left position. It's "the metric we're trying to
move" not "the operational signal of the moment", so it gets its own
row label.

If the team prefers it in the top row, swap any existing tile to a
second row; ``Active patients`` is the most demotable in our view
(slow-moving, more reference data than today's signal).
"""

# ───────────────────────────────────────────────────────────────────────────
# Hunk 1 — Imports (top of DashboardPage.tsx)
# ───────────────────────────────────────────────────────────────────────────
# Find the existing block of component imports (around the imports of
# ``KpiCard``, ``Panel``, ``PageHeader`` from ``@/components/crest``).
# Add a sibling import:
#
#     import { NoShowRecoveryTile } from '@/components/NoShowRecoveryTile'


# ───────────────────────────────────────────────────────────────────────────
# Hunk 2 — Extend the KPIData type
# ───────────────────────────────────────────────────────────────────────────
# Find the existing ``interface KPIData`` declaration. Update the
# ``appointments`` block from:
#
#     appointments: { total: number; completed: number; pending: number; no_shows: number }
#
# to:
#
#     appointments: {
#       total: number
#       completed: number
#       pending: number
#       no_shows: number
#       recovery?: {
#         today:        number
#         window_days:  number
#         window: {
#           no_shows:           number
#           completed:          number
#           no_show_rate_pct:   number
#           recovered:          number
#           recovery_rate_pct:  number
#         }
#       }
#     }
#
# The ``?`` makes the field optional so the frontend doesn't crash if
# deployed against a backend that hasn't picked up the P5-13 service
# patch yet (rolling deploy safety).


# ───────────────────────────────────────────────────────────────────────────
# Hunk 3 — Add the tile to the grid
# ───────────────────────────────────────────────────────────────────────────
# Find the existing ``<section className={styles.kpiGrid}>`` block.
# After the closing ``</section>`` of that block (or as a fifth child
# *inside* it if the grid is configured for 5 cells — check
# ``DashboardPage.module.css`` for ``--kpi-cols``), insert:
#
#     <NoShowRecoveryTile
#       data={d?.appointments.recovery}
#       onClick={() => navigate('/reports?report=no_show_recovery')}
#     />
#
# Recommended placement: as a fifth tile in the same grid if the grid
# auto-flows; otherwise as the first tile of a second grid row labelled
# "Performance" or similar.
#
# If you want the tile in the TOP row instead, replace one of the
# existing four cards. Recommended demotion order:
#   1. Active patients   — slowest-moving, most reference-y
#   2. Pending invoices  — already covered by the ledger workflow
#   (Don't demote ``Today's appointments`` — it's the most-glanced KPI.)


# ───────────────────────────────────────────────────────────────────────────
# Hunk 4 (optional) — feature flag
# ───────────────────────────────────────────────────────────────────────────
# If you want to soft-launch the tile to a subset of branches first
# (recommended on the day of pilot cutover), gate the JSX with:
#
#     {settings.FEATURE_NO_SHOW_RECOVERY_TILE && (
#       <NoShowRecoveryTile ... />
#     )}
#
# and read ``FEATURE_NO_SHOW_RECOVERY_TILE`` from a settings query you
# already make on app load. Skip this hunk if your team's release
# discipline doesn't use feature flags for UI changes — the tile is
# safe to ship without.
