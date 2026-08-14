"""
Ad sync service — S6.

Glues an AdPlatformAdapter to the database. Two operations:

  sync_account(account_id, since, until)
      Refresh the campaign list for one ad_account, then pull spend
      for the date window and upsert into ad_spend_daily.

  sync_all_active(since, until)
      Fan-out helper for the Celery task: walks every ACTIVE / FIXTURE
      account, calls sync_account for each, accumulates a per-account
      result so the task can log a single summary.

Idempotency
-----------
The hot path is the upsert into ad_spend_daily. We use Postgres
``INSERT ... ON CONFLICT (ad_campaign_id, spend_date) DO UPDATE``. That
unique constraint exists in migration 058 specifically so this code can
re-run safely (re-running yesterday is normal — providers revise their
own numbers within 72h).

Error handling
--------------
The sync wraps each account in try/except. A failure on one account
sets that account's last_error column and flips to AUTH_FAILED for
401/403; other accounts continue. We DO NOT raise out of the per-account
call because a single misconfigured Google Ads account should not stop
the Meta sync from running.

What this service does NOT do
-----------------------------
- Decide WHEN to run. That's Celery beat's job (worker.py beat_schedule).
- Decrypt credentials. EncryptedString does that automatically on read.
- Compute CPL. That's the analytics layer's job. The sync only persists
  the raw spend.

Why we never delete campaigns
-----------------------------
A campaign that disappears from the provider may still have historical
spend records. Deleting the row would orphan those records (or cascade
them away, which is worse). We update ``last_seen_at`` on every sync;
the analytics layer can use it to indicate stale campaigns in the UI.
"""
from __future__ import annotations

import datetime
import json
import logging
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.ad_platform import (
    AdAccount,
    AdAccountStatus,
    AdCampaign,
    AdProvider,
    AdSpendDaily,
)
from app.integrations.ad_platforms import (
    AdAuthError,
    AdCampaignRow,
    AdPlatformAdapter,
    AdPlatformError,
    AdSpendRow,
)
from app.integrations.ad_platforms.fixture import FixtureAdapter
from app.integrations.ad_platforms.google import GoogleAdsAdapter
from app.integrations.ad_platforms.meta import MetaAdsAdapter

logger = logging.getLogger(__name__)


@dataclass
class SyncResult:
    """Per-account sync result. Returned to callers so they can log /
    surface a summary in the UI."""
    account_id:        UUID
    provider:          AdProvider
    ok:                bool
    campaigns_seen:    int = 0
    spend_rows_upserted: int = 0
    error:             str | None = None


@dataclass
class SyncSummary:
    """Aggregate of all per-account results from one sync run."""
    started_at: datetime.datetime
    ended_at:   datetime.datetime
    results:    list[SyncResult] = field(default_factory=list)

    @property
    def total_spend_rows(self) -> int:
        return sum(r.spend_rows_upserted for r in self.results)

    @property
    def n_failures(self) -> int:
        return sum(1 for r in self.results if not r.ok)


class AdSyncService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    # ── Public entrypoints ───────────────────────────────────────────────────

    async def sync_account(
        self,
        account_id: UUID,
        *,
        since: datetime.date,
        until: datetime.date,
    ) -> SyncResult:
        account = await self.db.get(AdAccount, account_id)
        if account is None:
            return SyncResult(
                account_id=account_id,
                provider=AdProvider.META,   # placeholder; account is gone
                ok=False,
                error=f"AdAccount {account_id} not found",
            )

        result = SyncResult(account_id=account.id, provider=account.provider, ok=False)
        try:
            adapter = self._adapter_for(account)
            # Campaigns first — spend rows reference campaign rows via FK,
            # so the metadata write has to win the race.
            campaigns = adapter.list_campaigns()
            result.campaigns_seen = len(campaigns)
            id_map = await self._upsert_campaigns(account.id, campaigns)

            # Spend second — only for campaigns we recognise. A spend
            # row for an external_campaign_id we did not see in
            # list_campaigns is dropped with a warning rather than
            # blowing up the whole sync.
            spend_rows = adapter.fetch_spend(since=since, until=until)
            upserted = await self._upsert_spend(account.id, id_map, spend_rows)
            result.spend_rows_upserted = upserted

            account.status         = AdAccountStatus.ACTIVE if (
                account.status != AdAccountStatus.FIXTURE
            ) else AdAccountStatus.FIXTURE
            account.last_synced_at = datetime.datetime.now(datetime.timezone.utc)
            account.last_error     = None
            await self.db.commit()
            result.ok = True
        except AdAuthError as exc:
            logger.warning("ad sync auth failed for account=%s: %s",
                           account.id, exc)
            account.status     = AdAccountStatus.AUTH_FAILED
            account.last_error = str(exc)[:1000]
            await self.db.commit()
            result.error = str(exc)
        except AdPlatformError as exc:
            logger.warning("ad sync provider error for account=%s: %s",
                           account.id, exc)
            account.last_error = str(exc)[:1000]
            await self.db.commit()
            result.error = str(exc)
        except Exception as exc:   # defence in depth
            logger.exception("ad sync unexpected error for account=%s", account.id)
            account.last_error = f"unexpected: {exc!r}"[:1000]
            await self.db.commit()
            result.error = str(exc)
        return result

    async def sync_all_active(
        self,
        *,
        since: datetime.date,
        until: datetime.date,
    ) -> SyncSummary:
        started = datetime.datetime.now(datetime.timezone.utc)
        # ACTIVE and FIXTURE both sync. DISABLED and AUTH_FAILED skip
        # until manually reset (the UI surface for that lives in the
        # AdAccounts admin page).
        stmt = select(AdAccount).where(
            AdAccount.status.in_([AdAccountStatus.ACTIVE, AdAccountStatus.FIXTURE])
        )
        rows = (await self.db.execute(stmt)).scalars().all()

        summary = SyncSummary(started_at=started, ended_at=started)
        for account in rows:
            result = await self.sync_account(account.id, since=since, until=until)
            summary.results.append(result)
        summary.ended_at = datetime.datetime.now(datetime.timezone.utc)
        return summary

    # ── Internals ────────────────────────────────────────────────────────────

    def _adapter_for(self, account: AdAccount) -> AdPlatformAdapter:
        """Construct the right adapter for one account. Decrypts on read."""
        if account.status == AdAccountStatus.FIXTURE:
            return FixtureAdapter(account.external_account_id)

        if account.provider == AdProvider.META:
            if not account.access_token:
                raise AdAuthError("Meta account is missing access_token")
            return MetaAdsAdapter(
                external_account_id=account.external_account_id,
                access_token=account.access_token,
            )

        if account.provider == AdProvider.GOOGLE:
            if not (account.developer_token and account.refresh_token):
                raise AdAuthError(
                    "Google account is missing developer_token or refresh_token"
                )
            extras = self._decode_extras(account.extra_credentials_json)
            return GoogleAdsAdapter.from_account(account, decrypted_extras=extras)

        raise AdPlatformError(f"Unknown provider: {account.provider}")

    @staticmethod
    def _decode_extras(blob: str | None) -> dict[str, Any]:
        if not blob:
            return {}
        try:
            return json.loads(blob)
        except json.JSONDecodeError:
            logger.warning("ad account extras is not valid JSON; ignoring")
            return {}

    async def _upsert_campaigns(
        self,
        account_id: UUID,
        rows: list[AdCampaignRow],
    ) -> dict[str, UUID]:
        """
        Upsert each AdCampaign row. Returns external_id → internal UUID
        so the spend upsert can resolve FKs without another query.
        """
        now = datetime.datetime.now(datetime.timezone.utc)
        id_map: dict[str, UUID] = {}

        for row in rows:
            stmt = pg_insert(AdCampaign.__table__).values(
                ad_account_id        = account_id,
                external_campaign_id = row.external_id,
                name                 = row.name,
                provider_status      = row.status,
                objective            = row.objective,
                adset_id             = row.adset_id,
                ad_id                = row.ad_id,
                last_seen_at         = now,
            ).on_conflict_do_update(
                constraint="uq_ad_campaigns_account_external",
                set_={
                    "name":            row.name,
                    "provider_status": row.status,
                    "objective":       row.objective,
                    "adset_id":        row.adset_id,
                    "ad_id":           row.ad_id,
                    "last_seen_at":    now,
                    "updated_at":      now,
                },
            ).returning(AdCampaign.__table__.c.id,
                        AdCampaign.__table__.c.external_campaign_id)
            res = await self.db.execute(stmt)
            for internal_id, ext_id in res.fetchall():
                id_map[ext_id] = internal_id
        return id_map

    async def _upsert_spend(
        self,
        account_id: UUID,
        campaign_id_map: dict[str, UUID],
        rows: list[AdSpendRow],
    ) -> int:
        n = 0
        for row in rows:
            campaign_id = campaign_id_map.get(row.external_campaign_id)
            if campaign_id is None:
                logger.debug(
                    "skipping spend row for unknown campaign external_id=%s",
                    row.external_campaign_id,
                )
                continue
            stmt = pg_insert(AdSpendDaily.__table__).values(
                ad_account_id  = account_id,
                ad_campaign_id = campaign_id,
                spend_date     = row.spend_date,
                impressions    = row.impressions,
                clicks         = row.clicks,
                spend          = row.spend,
                currency       = row.currency,
                last_synced_at = datetime.datetime.now(datetime.timezone.utc),
            ).on_conflict_do_update(
                constraint="uq_ad_spend_campaign_date",
                set_={
                    "impressions":    row.impressions,
                    "clicks":         row.clicks,
                    "spend":          row.spend,
                    "currency":       row.currency,
                    "last_synced_at": datetime.datetime.now(datetime.timezone.utc),
                },
            )
            await self.db.execute(stmt)
            n += 1
        return n
