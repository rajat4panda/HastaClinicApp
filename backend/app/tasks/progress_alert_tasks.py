"""Progress alert detection sweep (S11-01).

Runs nightly. For every patient with a measurement in the last 90 days
(scoped to a branch), runs ``ProgressService.detect_alerts`` and
persists any new candidates. The persist step publishes
``PROGRESS_ALERT_RAISED`` events, which the progress-alert event
handler routes through the rule engine.

Why nightly, not realtime
-------------------------
GOAL_ACHIEVED is detected at capture time (cheap, opportunistic — see
``ProgressService._post_capture_detect``). The other alert types
(PLATEAU, NO_CHANGE, ADHERENCE_LOW, RAPID_LOSS) need a window scan and
appointment-attendance context. Running these on every capture would
duplicate work without changing latency in any meaningful way — a
patient who is plateauing today was plateauing yesterday. A 24-hour
detection cadence is plenty.

Beat schedule (add to ``worker.py`` ``beat_schedule``):

    "progress-detect-nightly": {
        "task":     "tasks.detect_progress_alerts_all_branches",
        "schedule": crontab(hour=2, minute=15),    # 02:15 IST
    },

Idempotency
-----------
The ``uq_progress_alert_dedup`` unique index on
``(patient_id, alert_type, window_start_date, window_end_date)``
guarantees that re-running the sweep produces no duplicate alerts.
The same alert raised the next night with a slightly different window
end-date is treated as a fresh alert (because the window changed) —
this is the right behaviour: if a patient is *still* plateauing today,
we want a new alert against today's window.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import date, timedelta
from uuid import UUID

from sqlalchemy import distinct, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings
from app.db.models.branch import Branch
from app.db.models.progress import ProgressMeasurement
from app.services.progress_service import ProgressService
from app.worker import celery_app

logger = logging.getLogger(__name__)


# How far back we look when deciding "this patient is active enough to
# check". A patient who hasn't had a measurement in 90 days is dormant
# and we skip them — alerting on dormant patients is noise.
ACTIVE_WINDOW_DAYS = 90


@celery_app.task(name="tasks.detect_progress_alerts_all_branches")
def detect_progress_alerts_all_branches() -> dict:
    """Beat-scheduled entry point.

    Sync wrapper around the async implementation; Celery's task table
    expects a sync function. The async runtime lives inside the task.
    """
    return asyncio.run(_run_all_branches())


@celery_app.task(name="tasks.detect_progress_alerts_for_branch")
def detect_progress_alerts_for_branch(branch_id: str) -> dict:
    """Per-branch entry point, callable manually for backfill / debug."""
    return asyncio.run(_run_for_branch(UUID(branch_id)))


async def _run_all_branches() -> dict:
    engine = create_async_engine(settings.DATABASE_URL, future=True)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    counters = {"branches": 0, "patients_checked": 0, "alerts_raised": 0}
    try:
        async with factory() as session:
            stmt = select(Branch.id).where(Branch.is_active.is_(True))
            branch_ids = [r for r in (await session.execute(stmt)).scalars().all()]
        for bid in branch_ids:
            res = await _run_for_branch(bid, factory=factory)
            counters["branches"]         += 1
            counters["patients_checked"] += res.get("patients_checked", 0)
            counters["alerts_raised"]    += res.get("alerts_raised", 0)
    finally:
        await engine.dispose()
    logger.info("Progress sweep complete: %s", counters)
    return counters


async def _run_for_branch(
    branch_id: UUID,
    *,
    factory: async_sessionmaker | None = None,
) -> dict:
    """Detection sweep scoped to one branch.

    Each patient gets its own session-scope so a failure on one patient
    doesn't poison the whole batch. The sweep continues past per-patient
    errors and logs them.
    """
    own_engine = None
    if factory is None:
        own_engine = create_async_engine(settings.DATABASE_URL, future=True)
        factory = async_sessionmaker(own_engine, expire_on_commit=False)

    today  = date.today()
    cutoff = today - timedelta(days=ACTIVE_WINDOW_DAYS)
    counters = {"patients_checked": 0, "alerts_raised": 0}

    try:
        async with factory() as session:
            stmt = (
                select(distinct(ProgressMeasurement.patient_id))
                .where(
                    ProgressMeasurement.branch_id   == branch_id,
                    ProgressMeasurement.measured_on >= cutoff,
                )
            )
            patient_ids = [r for r in (await session.execute(stmt)).scalars().all()]

        for pid in patient_ids:
            try:
                async with factory() as session:
                    n = await _detect_and_persist_for_patient(
                        session = session,
                        patient_id = pid,
                        branch_id  = branch_id,
                        today      = today,
                    )
                counters["patients_checked"] += 1
                counters["alerts_raised"]    += n
            except Exception as exc:                                   # noqa: BLE001
                logger.exception(
                    "Progress sweep failed for patient %s in branch %s: %s",
                    pid, branch_id, exc,
                )
    finally:
        if own_engine is not None:
            await own_engine.dispose()

    return counters


async def _detect_and_persist_for_patient(
    *,
    session:    AsyncSession,
    patient_id: UUID,
    branch_id:  UUID,
    today:      date,
) -> int:
    """Return the number of NEW alerts persisted for this patient."""
    svc = ProgressService(session)

    # Pull the last 120 days for the detector — gives room for the
    # 30-day adherence window plus headroom for RAPID_LOSS pacing.
    window_start = today - timedelta(days=120)
    stmt = (
        select(ProgressMeasurement)
        .where(
            ProgressMeasurement.patient_id   == patient_id,
            ProgressMeasurement.measured_on >= window_start,
        )
        .order_by(ProgressMeasurement.measured_on.asc())
    )
    measurements = list((await session.execute(stmt)).scalars().all())
    if not measurements:
        return 0

    attended, scheduled, _ = await svc._adherence(patient_id, window_start, today)
    goal = await svc.get_active_goal(patient_id)

    candidates = svc.detect_alerts(
        measurements      = measurements,
        sessions_attended = attended,
        sessions_scheduled = scheduled,
        active_goal       = goal,
        today             = today,
    )
    if not candidates:
        return 0

    persisted = await svc.persist_alerts(
        patient_id = patient_id,
        branch_id  = branch_id,
        candidates = candidates,
    )
    await session.commit()
    return len(persisted)
