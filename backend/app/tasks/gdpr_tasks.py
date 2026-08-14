"""
GDPR anonymization tasks (S2.4).

Two tasks:

  1. ``anonymize_one`` — Called per request_id. Idempotent.
  2. ``sweep_due_deletions`` — Scheduled hourly by Celery Beat. Finds every
     REQUESTED row whose scheduled_anonymization_at is in the past and
     enqueues anonymize_one for each.

We prefer a sweep + per-row task over a per-row scheduled task at request
time because:

- Celery Beat scheduling 30-day-out tasks introduces operational risk if Beat
  state is lost.
- The sweep is also a self-healing mechanism: any anonymization that failed
  the previous hour gets retried on the next sweep automatically.

Scheduling
----------
Add to ``app/worker.py`` celery_app.conf.beat_schedule:

    "gdpr-anonymization-sweep": {
        "task":     "app.tasks.gdpr_tasks.sweep_due_deletions",
        "schedule": crontab(minute="5"),  # every hour at :05
    },

This file does NOT mutate beat_schedule on import; wiring is in
S2_PATCH_NOTES.md.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.models.gdpr_deletion_request import (
    DeletionStatus,
    GDPRDeletionRequest,
)
from app.services.gdpr_service import GDPRService
from app.worker import celery_app

logger = logging.getLogger(__name__)


def _run_async(coro):
    """Run an async coroutine from a sync Celery worker."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


async def _make_session() -> AsyncSession:
    """
    Build a fresh AsyncSession for the worker. We deliberately do NOT use
    the FastAPI dependency-injection AsyncSessionLocal here because Celery
    workers have a different lifecycle and we want full control over commit
    and close.
    """
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    engine = create_async_engine(settings.DATABASE_URL, pool_pre_ping=True)
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)()


# ─── PER-REQUEST TASK ──────────────────────────────────────────────────────


@celery_app.task(
    name="app.tasks.gdpr_tasks.anonymize_one",
    bind=True,
    max_retries=3,
    default_retry_delay=300,   # 5 minutes between retries
    autoretry_for=(Exception,),
)
def anonymize_one(self, request_id: str) -> dict:
    """Anonymize a single GDPRDeletionRequest. Idempotent on request_id."""
    logger.info("gdpr.anonymize_one.start", extra={"request_id": request_id})

    async def _run() -> bool:
        session = await _make_session()
        try:
            svc = GDPRService(session)
            return await svc.anonymize_now(request_id)
        finally:
            await session.close()

    try:
        ran = _run_async(_run())
        return {"request_id": request_id, "anonymized": bool(ran)}
    except Exception as exc:
        # autoretry_for handles the retry. Log here so we have visibility.
        logger.exception(
            "gdpr.anonymize_one.error",
            extra={"request_id": request_id, "attempt": self.request.retries + 1},
        )
        raise exc


# ─── HOURLY SWEEP ──────────────────────────────────────────────────────────


@celery_app.task(name="app.tasks.gdpr_tasks.sweep_due_deletions")
def sweep_due_deletions() -> dict:
    """
    Find every REQUESTED deletion whose scheduled time has passed and enqueue
    anonymize_one for each. Designed for Beat invocation every hour.
    """
    logger.info("gdpr.sweep.start")

    async def _run() -> list[str]:
        session = await _make_session()
        try:
            stmt = (
                select(GDPRDeletionRequest.id)
                .where(GDPRDeletionRequest.status == DeletionStatus.REQUESTED.value)
                .where(GDPRDeletionRequest.scheduled_anonymization_at <= datetime.now(timezone.utc))
            )
            rows = (await session.execute(stmt)).all()
            return [str(r[0]) for r in rows]
        finally:
            await session.close()

    request_ids = _run_async(_run())
    for rid in request_ids:
        # apply_async to keep this sweep fast even if many rows are due.
        anonymize_one.apply_async(args=[rid])

    logger.info("gdpr.sweep.dispatched", extra={"count": len(request_ids)})
    return {"dispatched": len(request_ids)}
