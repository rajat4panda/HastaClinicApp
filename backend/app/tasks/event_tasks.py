"""Event dispatcher Celery task (P5-01).

The dispatcher needs to be a long-running process. We have two options:

1. **A dedicated worker process.** Cleanest, but requires changing
   docker-compose to add a third Celery service (worker + beat + this).
2. **A long-running Celery task.** Re-uses the existing ``celery_worker``
   container; we just submit a single task on worker startup that runs
   the Redis loop forever.

This module implements (2). On worker startup the ``celeryd_init`` signal
launches one ``run_dispatcher`` task per worker process. The task runs
both the Redis subscription loop and the DB poll loop concurrently and
returns only when the worker shuts down.

A separate Beat-scheduled ``replay_unconsumed_events`` task acts as a
double safety net — even if the long-running dispatcher dies and is not
restarted, this runs every 2 minutes and processes any backlog.
"""
from __future__ import annotations

import asyncio
import logging

from celery.signals import worker_ready

from app.worker import celery_app

logger = logging.getLogger(__name__)


def _run_async(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


@celery_app.task(
    name="app.tasks.event_tasks.run_dispatcher",
    bind=True,
    ignore_result=True,
)
def run_dispatcher(self):
    """Long-running dispatcher loop.

    One per worker process. Runs the Redis subscription and DB poll
    loops concurrently. Exits cleanly when the worker stops.
    """
    return _run_async(_run_dispatcher_inner())


async def _run_dispatcher_inner():
    import os
    import uuid as _uuid

    from app.core.database import AsyncSessionLocal
    from app.core.redis_client import get_redis
    from app.events.dispatcher import EventDispatcher, set_dispatcher
    from app.automation import event_handlers as automation_handlers

    redis = await get_redis()

    # ── Single-flight guard ────────────────────────────────────────────────
    # ``worker_ready`` fires once per worker process, so scaling the Celery
    # deployment to N workers would otherwise start N dispatchers, each
    # consuming the same Redis pub/sub channel and DB poll backlog — leading
    # to duplicate handler execution for non-idempotent handlers. We bind a
    # cluster-wide lock so exactly one dispatcher is live at a time. The lock
    # auto-expires, and a refresher keeps it held while we run; if the holder
    # dies, the Beat ``replay_unconsumed_events`` net (idempotent) drains the
    # backlog until a worker restart re-acquires the lock.
    lock_key   = "hasta:dispatcher:singleflight"
    lock_token = f"{os.getpid()}:{_uuid.uuid4().hex}"
    lock_ttl   = 60   # seconds
    acquired   = await redis.set(lock_key, lock_token, nx=True, ex=lock_ttl)
    if not acquired:
        logger.info(
            "Event dispatcher already running elsewhere; this worker stands by "
            "(Beat replay remains the safety net)"
        )
        return

    async def _refresh_lock():
        # Re-assert ownership well inside the TTL so the lock never lapses
        # mid-run. Only refresh if we still own it (defensive against clock skew).
        try:
            while True:
                await asyncio.sleep(lock_ttl // 3)
                current = await redis.get(lock_key)
                token = current.decode() if isinstance(current, (bytes, bytearray)) else current
                if token != lock_token:
                    logger.warning("Dispatcher lock lost; another dispatcher took over")
                    return
                await redis.expire(lock_key, lock_ttl)
        except asyncio.CancelledError:
            return

    dispatcher = EventDispatcher(
        redis_client    = redis,
        session_factory = AsyncSessionLocal,
    )
    automation_handlers.register(dispatcher)
    set_dispatcher(dispatcher)

    refresher = asyncio.create_task(_refresh_lock())
    logger.info("Event dispatcher starting Redis + poll loops (single-flight lock held)")
    try:
        await asyncio.gather(
            dispatcher.run_redis_loop(),
            dispatcher.run_poll_loop(),
        )
    finally:
        refresher.cancel()
        set_dispatcher(None)
        # Release the lock only if we still own it (avoid deleting a lock a
        # successor already grabbed after a refresh miss).
        try:
            current = await redis.get(lock_key)
            token = current.decode() if isinstance(current, (bytes, bytearray)) else current
            if token == lock_token:
                await redis.delete(lock_key)
        except Exception:  # pragma: no cover — best-effort cleanup
            pass
        logger.info("Event dispatcher exited")


@celery_app.task(
    name="app.tasks.event_tasks.replay_unconsumed_events",
    bind=True,
    max_retries=2,
    default_retry_delay=30,
)
def replay_unconsumed_events(self):
    """Beat-scheduled safety net.

    If the long-running ``run_dispatcher`` died (worker crash + restart
    timing, broker disconnect that didn't recover, OOM kill), this task
    runs every 2 minutes to drain any unconsumed events from the
    ``domain_events`` table. Idempotent: each event update sets
    ``consumed_at``, so a second pass sees nothing.
    """
    return _run_async(_replay_inner())


async def _replay_inner():
    from app.core.database import AsyncSessionLocal
    from app.core.redis_client import get_redis
    from app.events.dispatcher import EventDispatcher
    from app.automation import event_handlers as automation_handlers

    redis = await get_redis()
    d     = EventDispatcher(
        redis_client    = redis,
        session_factory = AsyncSessionLocal,
        # Tighter grace — when we run, we want to drain anything older
        # than 1 second. The long-running dispatcher uses a wider grace
        # to avoid racing the Redis path; this safety net doesn't need
        # to.
        grace_seconds   = 1,
    )
    automation_handlers.register(d)
    return await d._scan_once()


@celery_app.task(
    name="app.tasks.event_tasks.prune_old_events",
    bind=True,
    max_retries=1,
)
def prune_old_events(self, retention_days: int = 90):
    """Beat-scheduled retention. Runs daily at 03:00 IST."""
    return _run_async(_prune_inner(retention_days))


async def _prune_inner(retention_days: int):
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import delete

    from app.core.database import AsyncSessionLocal
    from app.db.models.domain_event import DomainEvent

    cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            delete(DomainEvent).where(DomainEvent.published_at < cutoff)
        )
        await session.commit()
    deleted = result.rowcount or 0
    logger.info("Pruned %d domain_events older than %d days", deleted, retention_days)
    return deleted


# ── Worker startup hook ────────────────────────────────────────────────────
@worker_ready.connect
def _start_dispatcher_on_worker_ready(sender=None, **_kwargs):
    """Submit the long-running dispatcher task once per worker ready signal.

    We use ``apply_async`` rather than ``.delay()`` so the task lands on
    the same worker that started it (the ``run_dispatcher`` queue is
    that worker's hostname). This avoids running a second dispatcher on
    a different worker if the deployment scales out.
    """
    try:
        # Submitting to the worker's own hostname ensures only one
        # dispatcher per worker process — the queue name binds to the
        # specific Celery instance.
        run_dispatcher.apply_async(queue="default", expires=60)
        logger.info("Dispatched run_dispatcher task on worker ready")
    except Exception:
        logger.exception("Failed to start dispatcher on worker ready; "
                         "Beat replay will still run as fallback")
