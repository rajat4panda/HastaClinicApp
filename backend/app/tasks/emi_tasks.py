"""
EMI catalogue refresh tasks — S9-02.

Two Celery tasks:

  refresh_emi_catalogue        — periodic (Beat); fetches from Razorpay,
                                 updates cache, manages circuit breaker.

  refresh_emi_catalogue_now    — manual trigger from /admin/emi/refresh,
                                 same logic minus the Beat scheduling.

Schedule: daily at 04:00 IST (in app.worker.beat_schedule).

The job is intentionally NOT called from the customer request path.
If a customer hits /emi-options with an empty cache, they see FIXTURE
plans, and the next Beat tick fills the cache for everyone else.
"""
from __future__ import annotations

import logging

import httpx
import redis as sync_redis
from celery.utils.log import get_task_logger

from app.core.config import settings
from app.integrations.emi_methods_client import (
    EmiCatalogueCache,
    EmiCircuitBreaker,
    RazorpayMethodsClient,
)
from app.worker import celery_app

logger = get_task_logger(__name__)


# ── Helper — sync Redis client (Celery is sync) ─────────────────────────────


class _SyncRedisShim:
    """
    The cache + breaker classes are written async-first (so the API
    endpoints can use them). Celery tasks are sync. This shim wraps a
    sync redis client with `await`-friendly methods so the same classes
    work in both contexts.

    Implementation detail: we wrap each method as a sync function that
    returns the value directly (no actual await needed in sync code).
    The async caller uses `await` on the sync result, which Python's
    asyncio happily allows for non-coroutine values via asyncio.iscoroutine.

    Actually simpler: we just duplicate the sync paths inline below.
    Not worth the metaprogramming. Sync wrapper deleted.
    """
    pass


def _sync_redis():
    return sync_redis.Redis.from_url(
        settings.REDIS_URL or "redis://redis:6379/0",
        decode_responses=True,
    )


# ── The task ───────────────────────────────────────────────────────────────


@celery_app.task(
    name="emi.refresh_catalogue",
    bind=True,
    max_retries=3,
    default_retry_delay=300,    # 5 min between retries
    queue="default",
)
def refresh_emi_catalogue(self):
    """
    Daily Celery beat task that refreshes the EMI catalogue cache.

    Skipped silently in FIXTURE / DISABLED modes — those modes don't
    consult Razorpay so refreshing the cache would be pointless.

    Trip logic:
      - Each HTTP failure ticks the breaker.
      - After 5 consecutive failures the breaker stays open for 5 min
        and customer-path code falls back to FIXTURE without trying
        Redis (avoids a "stale cache forever" failure mode).
      - One success closes the breaker and resets the counter.
    """
    mode = settings.EMI_PROVIDER_MODE.upper()
    if mode not in ("SANDBOX", "LIVE"):
        logger.info("EMI refresh skipped: mode=%s", mode)
        return {"status": "skipped", "mode": mode}

    r = _sync_redis()

    # ── Pre-check: is the breaker open? ──────────────────────────────────
    # If so, we still try the fetch — a successful response will close
    # it. The breaker only gates DOWNSTREAM reads, not refresh attempts.
    # This is intentional: we want the system to self-heal.

    try:
        client = RazorpayMethodsClient()
        response = client.fetch_methods()
        plans = client.parse_to_plans(response)
    except httpx.HTTPError as e:
        # Bump the breaker; let Celery retry handle the rest.
        count = _bump_failures_sync(r)
        logger.warning(
            "EMI catalogue fetch failed (consecutive failures: %d): %s",
            count, e,
        )
        # Retry up to 3 times. After max_retries Celery gives up;
        # we leave the breaker in whatever state it ended.
        raise self.retry(exc=e)
    except Exception as e:
        # Non-HTTP error (parse failure etc) — log + retry once.
        # These usually indicate Razorpay changed their response shape.
        logger.exception("EMI catalogue parse failed: %s", e)
        _bump_failures_sync(r)
        raise self.retry(exc=e, countdown=600)   # 10 min

    if not plans:
        # KYC issue or merchant has no methods enabled. Treat as
        # success (no failure to record) but don't overwrite cache —
        # serving FIXTURE is better than serving an empty catalogue.
        logger.warning("Razorpay returned 0 EMI plans; keeping existing cache")
        _reset_failures_sync(r)
        return {"status": "empty", "plans": 0}

    # ── Persist + close breaker ──────────────────────────────────────────
    import json
    from datetime import datetime, timezone
    r.set(
        EmiCatalogueCache.KEY_CATALOGUE,
        json.dumps([p.to_dict() for p in plans]),
        ex=60 * 60 * 24 * 2,    # 2 days
    )
    r.set(
        EmiCatalogueCache.KEY_FETCHED,
        datetime.now(timezone.utc).isoformat(),
        ex=60 * 60 * 24 * 2,
    )
    _reset_failures_sync(r)
    logger.info("EMI catalogue refreshed: %d plans cached", len(plans))
    return {"status": "ok", "plans": len(plans)}


def _bump_failures_sync(r) -> int:
    import time as _t
    count = int(r.incr(EmiCircuitBreaker.KEY_FAILURES))
    if count >= 5:    # CIRCUIT_TRIP_THRESHOLD — duplicated to avoid import cycle
        r.set(
            EmiCircuitBreaker.KEY_TRIPPED,
            str(_t.time() + 300),    # CIRCUIT_COOLDOWN_SECONDS
            ex=300 + 60,
        )
    return count


def _reset_failures_sync(r) -> None:
    r.delete(EmiCircuitBreaker.KEY_FAILURES)
    r.delete(EmiCircuitBreaker.KEY_TRIPPED)


@celery_app.task(
    name="emi.refresh_catalogue_now",
    queue="default",
)
def refresh_emi_catalogue_now():
    """
    On-demand wrapper for the admin /emi/refresh endpoint.

    Doesn't retry on failure — the admin will see the result in the
    response and can hit refresh again.
    """
    mode = settings.EMI_PROVIDER_MODE.upper()
    if mode not in ("SANDBOX", "LIVE"):
        return {"status": "skipped", "reason": f"mode={mode}"}

    r = _sync_redis()
    try:
        client = RazorpayMethodsClient()
        response = client.fetch_methods()
        plans = client.parse_to_plans(response)
    except Exception as e:
        _bump_failures_sync(r)
        return {"status": "error", "error": str(e)}

    if not plans:
        _reset_failures_sync(r)
        return {"status": "empty", "plans": 0}

    import json
    from datetime import datetime, timezone
    r.set(
        EmiCatalogueCache.KEY_CATALOGUE,
        json.dumps([p.to_dict() for p in plans]),
        ex=60 * 60 * 24 * 2,
    )
    r.set(
        EmiCatalogueCache.KEY_FETCHED,
        datetime.now(timezone.utc).isoformat(),
        ex=60 * 60 * 24 * 2,
    )
    _reset_failures_sync(r)
    return {"status": "ok", "plans": len(plans)}
