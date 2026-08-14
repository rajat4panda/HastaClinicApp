"""Two-line patch for AnalyticsService (P5-13).

The recovery query lives in its own module
(``app/analytics/no_show_recovery.py``); this patch wires it into the
existing ``dashboard_kpis`` so the frontend gets the new sub-dict on
the same call it already makes.

There is no new endpoint. The dashboard KpiCard reads from the
existing ``GET /api/v1/analytics/dashboard`` payload — the only
change is that payload now has one extra key under ``appointments``.

If you want a dedicated endpoint as well (useful for a future
recovery-only page), add it as Hunk #3 below. Skip otherwise.
"""

# ───────────────────────────────────────────────────────────────────────────
# Hunk 1 — top of backend/app/analytics/service.py
# ───────────────────────────────────────────────────────────────────────────
# Add the import alongside the other ``from app.db.models...`` lines:
#
#     from app.analytics.no_show_recovery import fetch_recovery_metric


# ───────────────────────────────────────────────────────────────────────────
# Hunk 2 — inside ``async def dashboard_kpis(self, branch_id: UUID)``
# ───────────────────────────────────────────────────────────────────────────
# Find the line that starts ``return {`` near the end of the method.
# Immediately BEFORE that ``return``, add:
#
#     recovery = await fetch_recovery_metric(self._session, branch_id)
#
# Then in the returned dict, change the ``appointments`` block from:
#
#     "appointments": {
#         "total":     int(appt_today or 0),
#         "completed": int(appt_completed or 0),
#         "pending":   int(appt_pending or 0),
#         "no_shows":  int(no_shows_today or 0),
#     },
#
# to:
#
#     "appointments": {
#         "total":     int(appt_today or 0),
#         "completed": int(appt_completed or 0),
#         "pending":   int(appt_pending or 0),
#         "no_shows":  int(no_shows_today or 0),
#         "recovery":  recovery.to_dict(),       # ← new (P5-13)
#     },
#
# That's the entire backend wiring change — one import + one variable
# + one dict key.


# ───────────────────────────────────────────────────────────────────────────
# Hunk 3 (optional) — dedicated endpoint
# ───────────────────────────────────────────────────────────────────────────
# Skip unless the team wants a recovery-only page. The dashboard tile
# does not need this.
#
# In ``backend/app/analytics/router.py``, add:
#
#     @router.get("/no-show-recovery", dependencies=[Depends(require_roles(_ALLOWED))])
#     async def no_show_recovery(
#         session:   SessionDep,
#         branch_id: BranchIdDep,
#     ) -> dict:
#         from app.analytics.no_show_recovery import fetch_recovery_metric
#         metric = await fetch_recovery_metric(session, branch_id)
#         return metric.to_dict()


# ───────────────────────────────────────────────────────────────────────────
# Why no migration
# ───────────────────────────────────────────────────────────────────────────
# The query reads from the existing ``appointments`` table. No new
# tables, no new indexes (the query plan uses the existing
# ``(branch_id, appointment_date)`` and ``(patient_id)`` indexes). If
# this query becomes a hot path on a high-volume branch, adding a
# partial index ``WHERE status = 'NO_SHOW'`` is a 3-line follow-up
# migration. We're not pre-optimising.
