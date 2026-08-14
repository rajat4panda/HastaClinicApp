"""
Ad sync Celery tasks — S6.

Two tasks:

  sync_ad_spend_yesterday   — daily 02:30 IST. Pulls yesterday's spend
                              for every active account. The 02:30 hour
                              is late enough that Meta and Google have
                              finalised the previous day's numbers but
                              early enough that the morning dashboard
                              shows them.

  backfill_ad_spend         — manual trigger from the AdAccounts admin
                              page. Takes a date range and walks it
                              one account at a time.

Both tasks open their own AsyncSession (via the shared session factory)
and dispatch into AdSyncService. They do NOT retry on AdPlatformError —
the service has already persisted the error to last_error and the
operator will see it on the AdAccounts page. Retrying hot would just
burn rate-limit budget. The daily task will re-attempt 24h later.

Why we don't celery_retry on auth failures
------------------------------------------
A 401 means the credentials are wrong. Retrying with the same
credentials produces the same 401, an hour later. The right repair is
human: re-paste a refresh token. We surface the failure in the UI
instead of grinding.
"""
from __future__ import annotations

import asyncio
import datetime
import logging
from uuid import UUID

from app.core.database import AsyncSessionLocal
from app.services.ad_sync_service import AdSyncService
from app.worker import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="app.tasks.ad_sync_tasks.sync_ad_spend_yesterday")
def sync_ad_spend_yesterday() -> dict:
    """Daily run — pull yesterday's spend.

    Returns a small dict so the result backend captures something
    inspectable. Use ``len(results)`` / ``n_failures`` to triage from
    flower or the API.
    """
    today     = datetime.date.today()
    yesterday = today - datetime.timedelta(days=1)
    summary   = asyncio.run(_run_sync(yesterday, yesterday))
    logger.info("ad sync daily: %d accounts, %d failures, %d spend rows",
                len(summary.results), summary.n_failures, summary.total_spend_rows)
    return {
        "accounts":   len(summary.results),
        "failures":   summary.n_failures,
        "spend_rows": summary.total_spend_rows,
        "since":      yesterday.isoformat(),
        "until":      yesterday.isoformat(),
    }


@celery_app.task(name="app.tasks.ad_sync_tasks.backfill_ad_spend")
def backfill_ad_spend(account_id: str, since: str, until: str) -> dict:
    """Manually backfill one account over a date range.

    Arguments are strings because Celery serialises arguments via JSON
    and ``date`` is not JSON-native.
    """
    account_uuid = UUID(account_id)
    since_d = datetime.date.fromisoformat(since)
    until_d = datetime.date.fromisoformat(until)
    result = asyncio.run(_run_backfill(account_uuid, since_d, until_d))
    return {
        "ok":                  result.ok,
        "campaigns_seen":      result.campaigns_seen,
        "spend_rows_upserted": result.spend_rows_upserted,
        "error":               result.error,
    }


# ── Async wrappers ──────────────────────────────────────────────────────────


async def _run_sync(since: datetime.date, until: datetime.date):
    async with AsyncSessionLocal() as db:
        svc = AdSyncService(db)
        return await svc.sync_all_active(since=since, until=until)


async def _run_backfill(account_id: UUID, since: datetime.date,
                         until: datetime.date):
    async with AsyncSessionLocal() as db:
        svc = AdSyncService(db)
        return await svc.sync_account(account_id, since=since, until=until)
