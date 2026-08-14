"""
Recommendation engine — scheduled tasks (S15-06).

Three Celery tasks:

  sweep_recommendations           daily 04:00 IST — recompute every
                                  eligible patient's recs across every
                                  active branch
  resurface_snoozed_recs          hourly — promote SNOOZED → OPEN where
                                  snoozed_until has passed
  rebuild_cf_matrix               weekly Sun 03:30 IST — recompute the
                                  item-item similarity matrix per branch

Why daily not on-demand
-----------------------
Time-driven rules (lapsed_patient, birthday_window, post_consult_window)
need the engine to wake up even when no event fires. A patient who
lapses today doesn't trigger any event — they just stop coming in.
Without a daily sweep, those rules would only fire when something
else nudged the patient.

Per-patient recompute is also available (the API endpoint) for staff
who want to refresh after editing a patient record. The daily sweep
is the baseline; the on-demand path is for cases where the staff
member doesn't want to wait until tomorrow.

Why hourly resurface
--------------------
A snooze of "7 days" should kick back into the queue ~7 days later.
Hourly gives us ~one-hour resolution on the resurface moment, which
is fine — patients aren't checking the clinic's UI hour-by-hour
waiting for their snoozed recs to come back.

Why weekly CF
-------------
The (patient × service) matrix changes slowly. New invoices each
hour move some cells, but the top-K neighbour list per item is
remarkably stable — a service that's "most similar to laser" today
will still be in the top-3 a week from now. Daily CF would burn
several minutes of Postgres per night for marginal accuracy gain.
"""
from __future__ import annotations

import asyncio
import logging
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.worker import celery_app
from app.core.database import AsyncSessionLocal
from app.db.models.branch import Branch


logger = logging.getLogger(__name__)


def _async_to_sync(coro):
    """Run an async coroutine from a sync Celery task body."""
    return asyncio.get_event_loop().run_until_complete(coro) if asyncio._get_running_loop() is None \
        else asyncio.run(coro)


# ─── Daily sweep ────────────────────────────────────────────────────────────


@celery_app.task(name="recommendations.sweep")
def sweep_recommendations() -> dict:
    """Recompute recs for every eligible patient across every active branch."""
    return asyncio.run(_sweep_async())


async def _sweep_async() -> dict:
    from app.services.recommendation_service import (
        PatientIneligibleError, RecommendationService,
    )

    out: dict = {"branches": 0, "patients": 0, "skipped": 0, "failures": 0}
    async with AsyncSessionLocal() as session:
        # Active branches
        branch_ids = [
            r[0]
            for r in (await session.execute(
                select(Branch.id).where(Branch.is_active.is_(True))
            )).all()
        ]

        for bid in branch_ids:
            out["branches"] += 1
            svc = RecommendationService(session)
            try:
                patient_ids = await svc.eligible_patients_for_branch(bid)
            except Exception:    # noqa: BLE001
                logger.exception("Eligibility scan failed for branch %s", bid)
                continue

            for pid in patient_ids:
                try:
                    await svc.recompute_for_patient(pid)
                    out["patients"] += 1
                except PatientIneligibleError:
                    # Race: eligibility flipped between scan and recompute.
                    out["skipped"] += 1
                except Exception:    # noqa: BLE001
                    logger.exception("Recompute failed for patient %s", pid)
                    out["failures"] += 1

            # Also resurface + expire while we're here. Both are cheap.
            try:
                await svc.resurface_due_snoozes()
                await svc.expire_overdue()
            except Exception:    # noqa: BLE001
                logger.exception("Resurface/expire pass failed for branch %s", bid)

        await session.commit()
    logger.info("Recommendations sweep complete: %s", out)
    return out


# ─── Hourly resurface ──────────────────────────────────────────────────────


@celery_app.task(name="recommendations.resurface_snoozed")
def resurface_snoozed_recs() -> dict:
    return asyncio.run(_resurface_async())


async def _resurface_async() -> dict:
    from app.services.recommendation_service import RecommendationService

    async with AsyncSessionLocal() as session:
        svc = RecommendationService(session)
        resurfaced = await svc.resurface_due_snoozes()
        expired    = await svc.expire_overdue()
        await session.commit()
    out = {"resurfaced": resurfaced, "expired": expired}
    logger.info("Resurface pass: %s", out)
    return out


# ─── Weekly CF matrix rebuild ──────────────────────────────────────────────


@celery_app.task(name="recommendations.rebuild_cf_matrix")
def rebuild_cf_matrix() -> dict:
    return asyncio.run(_rebuild_cf_async())


async def _rebuild_cf_async() -> dict:
    from app.services.cf_matrix_rebuilder import CfMatrixRebuilder

    async with AsyncSessionLocal() as session:
        rebuilder = CfMatrixRebuilder(session)
        result = await rebuilder.rebuild_all_branches()
        await session.commit()
    logger.info("CF matrix rebuilt: %s", result)
    return result
