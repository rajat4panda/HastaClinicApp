"""Lead scoring nightly sweep (S12-01).

Recomputes every open lead's score once a day. Catches:

* Recency decay — a lead created 2 days ago with no further activity
  should drop from "created_within_24h (+18)" to "created_within_7d
  (+10)" on its own. Without the sweep, the score is stale until the
  next manual touch.
* Stuck-in-NEW penalty kicking in at the 7-day mark.
* No-activity-30d penalty kicking in once a lead has been ignored long
  enough.

Why nightly, not realtime
-------------------------
Score recompute on lead mutations (S12 hooks ``LeadService.create_lead``
/ ``update_lead`` / ``transition_stage`` / ``mark_lost`` /
``_record_activity``) covers everything that's *caused* by staff action.
The sweep only fixes scores that drift because of *time passing*.
24h cadence is plenty — a lead's "stuck for 7 days" status only changes
once a day at most.

Idempotency
-----------
``LeadScoringService.recompute`` is deterministic given the lead +
activities + clock. Re-running on the same dataset produces the same
score; only bucket-up transitions publish events. A duplicate sweep is
a no-op for downstream effects.

Beat schedule (added to ``worker.py``):

    "lead-scoring-decay-sweep": {
        "task":     "tasks.lead_scoring_sweep_all_branches",
        "schedule": crontab(hour=3, minute=30),    # 03:30 IST
    },

03:30 IST is after the existing ad-spend sync (02:30) and quote-expiry
sweep (03:00), staggering the nightly load. The progress-detect sweep
already runs at 02:15.
"""
from __future__ import annotations

import asyncio
import logging
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import settings
from app.db.models.branch import Branch
from app.services.lead_scoring_service import LeadScoringService
from app.worker import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="tasks.lead_scoring_sweep_all_branches")
def lead_scoring_sweep_all_branches() -> dict:
    """Beat entrypoint. Sync wrapper around the async implementation."""
    return asyncio.run(_run_all_branches())


@celery_app.task(name="tasks.lead_scoring_sweep_for_branch")
def lead_scoring_sweep_for_branch(branch_id: str) -> dict:
    """Per-branch entrypoint; useful for backfill / debug."""
    return asyncio.run(_run_for_branch(UUID(branch_id)))


async def _run_all_branches() -> dict:
    engine  = create_async_engine(settings.DATABASE_URL, future=True)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    totals  = {"branches": 0, "scanned": 0, "changed": 0, "promoted": 0}
    try:
        async with factory() as session:
            stmt = select(Branch.id).where(Branch.is_active.is_(True))
            branch_ids = [r for r in (await session.execute(stmt)).scalars().all()]
        for bid in branch_ids:
            try:
                res = await _run_for_branch(bid, factory=factory)
                totals["branches"] += 1
                for k in ("scanned", "changed", "promoted"):
                    totals[k] += res.get(k, 0)
            except Exception as exc:                                   # noqa: BLE001
                logger.exception(
                    "Lead-scoring sweep failed for branch %s: %s", bid, exc,
                )
    finally:
        await engine.dispose()
    logger.info("Lead-scoring sweep complete: %s", totals)
    return totals


async def _run_for_branch(
    branch_id: UUID,
    *,
    factory: async_sessionmaker | None = None,
) -> dict:
    own_engine = None
    if factory is None:
        own_engine = create_async_engine(settings.DATABASE_URL, future=True)
        factory = async_sessionmaker(own_engine, expire_on_commit=False)

    counters = {"scanned": 0, "changed": 0, "promoted": 0}
    try:
        async with factory() as session:
            svc = LeadScoringService(session)
            # 5000 is a generous batch ceiling for nightly work — a clinic
            # with more than 5000 open (non-WON/LOST) leads in a single
            # branch needs paging anyway. Tune via config if it bites.
            res = await svc.recompute_batch(branch_id=branch_id, limit=5000)
            await session.commit()
            counters.update(res)
    finally:
        if own_engine is not None:
            await own_engine.dispose()
    return counters
