"""
Ad accounts admin — S6.

Endpoints:
  GET   /admin/ad-accounts              List all
  POST  /admin/ad-accounts              Create new (encrypted creds stored)
  PATCH /admin/ad-accounts/{id}         Update creds / status / display_name
  POST  /admin/ad-accounts/{id}/sync    Trigger an immediate sync (synchronous)
  POST  /admin/ad-accounts/{id}/backfill Enqueue Celery backfill task
  DELETE /admin/ad-accounts/{id}        Soft-disable (status=DISABLED)
  GET   /admin/ad-accounts/{id}/campaigns  List known campaigns

Permissions: SUPER_ADMIN only. Ad-account credentials are sensitive enough
that branch managers cannot manage them themselves. Branch managers see
campaigns and CPL through the analytics endpoints.

Credentials in / credentials out
--------------------------------
Credentials come IN through schemas that accept plaintext, get persisted
through EncryptedString columns. They NEVER come back out in any
response. The Out schemas omit them entirely; the only credential-related
field returned is ``status``, which a UI can use to render "needs
re-auth" prompts without ever knowing the token value.
"""
from __future__ import annotations

import datetime
import json
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.db.models.ad_platform import (
    AdAccount,
    AdAccountStatus,
    AdCampaign,
    AdProvider,
)
from app.db.models.user import UserRole
from app.services.ad_sync_service import AdSyncService

router = APIRouter(prefix="/admin/ad-accounts", tags=["Admin — Ad Accounts"])


# ─── Schemas ─────────────────────────────────────────────────────────────────


class AdAccountCreate(BaseModel):
    """Create payload. Credentials provided here are persisted encrypted.
    What's required depends on the provider — Meta needs an access_token,
    Google needs developer_token + refresh_token + client_id/secret."""
    provider:             AdProvider
    external_account_id:  str  = Field(..., min_length=1, max_length=50)
    display_name:         str  = Field(..., min_length=1, max_length=200)
    branch_id:            UUID | None = None
    status:               AdAccountStatus = AdAccountStatus.ACTIVE
    # Optional credentials — depend on provider
    access_token:         str | None = None
    refresh_token:        str | None = None
    developer_token:      str | None = None
    # Google needs OAuth client + (optional) MCC login customer ID. We
    # blob these together into extra_credentials_json so the schema is
    # stable across providers.
    client_id:            str | None = None
    client_secret:        str | None = None
    login_customer_id:    str | None = None


class AdAccountUpdate(BaseModel):
    """PATCH semantics. Only supplied fields are touched."""
    display_name:         str | None = None
    status:               AdAccountStatus | None = None
    access_token:         str | None = None
    refresh_token:        str | None = None
    developer_token:      str | None = None
    client_id:            str | None = None
    client_secret:        str | None = None
    login_customer_id:    str | None = None


class AdAccountOut(BaseModel):
    """Output — credentials are deliberately omitted."""
    id:                   UUID
    branch_id:            UUID | None
    provider:             AdProvider
    external_account_id:  str
    display_name:         str
    status:               AdAccountStatus
    last_synced_at:       datetime.datetime | None
    last_error:           str | None
    created_at:           datetime.datetime
    updated_at:           datetime.datetime

    model_config = {"from_attributes": True}


class AdCampaignOut(BaseModel):
    id:                   UUID
    ad_account_id:        UUID
    external_campaign_id: str
    name:                 str
    provider_status:      str | None
    objective:            str | None
    last_seen_at:         datetime.datetime | None
    created_at:           datetime.datetime

    model_config = {"from_attributes": True}


class BackfillRequest(BaseModel):
    since: datetime.date
    until: datetime.date


class SyncResultOut(BaseModel):
    ok:                  bool
    campaigns_seen:      int
    spend_rows_upserted: int
    error:               str | None


# ─── Helpers ─────────────────────────────────────────────────────────────────


def _bundle_extras(body: AdAccountCreate | AdAccountUpdate) -> str | None:
    """Bundle Google OAuth client fields into extra_credentials_json blob."""
    extras = {}
    for k in ("client_id", "client_secret", "login_customer_id"):
        v = getattr(body, k, None)
        if v:
            extras[k] = v
    return json.dumps(extras) if extras else None


async def _get_or_404(db: AsyncSession, account_id: UUID) -> AdAccount:
    account = await db.get(AdAccount, account_id)
    if account is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ad account not found")
    return account


# ─── Endpoints ───────────────────────────────────────────────────────────────


@router.get(
    "",
    response_model=list[AdAccountOut],
    dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN))],
)
async def list_accounts(db: AsyncSession = Depends(get_db)) -> list[AdAccount]:
    rows = (await db.execute(
        select(AdAccount).order_by(AdAccount.created_at.desc())
    )).scalars().all()
    return list(rows)


@router.post(
    "",
    response_model=AdAccountOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN))],
)
async def create_account(
    body: AdAccountCreate,
    db: AsyncSession = Depends(get_db),
) -> AdAccount:
    extras = _bundle_extras(body)
    account = AdAccount(
        branch_id=body.branch_id,
        provider=body.provider,
        external_account_id=body.external_account_id,
        display_name=body.display_name,
        status=body.status,
        access_token=body.access_token,
        refresh_token=body.refresh_token,
        developer_token=body.developer_token,
        extra_credentials_json=extras,
    )
    db.add(account)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Ad account {body.provider}:{body.external_account_id} already exists",
        )
    await db.refresh(account)
    return account


@router.patch(
    "/{account_id}",
    response_model=AdAccountOut,
    dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN))],
)
async def update_account(
    account_id: UUID,
    body: AdAccountUpdate,
    db: AsyncSession = Depends(get_db),
) -> AdAccount:
    account = await _get_or_404(db, account_id)

    if body.display_name is not None:
        account.display_name = body.display_name
    if body.status is not None:
        account.status = body.status
    if body.access_token is not None:
        account.access_token = body.access_token
    if body.refresh_token is not None:
        account.refresh_token = body.refresh_token
    if body.developer_token is not None:
        account.developer_token = body.developer_token

    # Merge any new client_id / secret / login_customer_id into the
    # existing extras blob rather than wiping it.
    new_extras = _bundle_extras(body)
    if new_extras:
        existing = {}
        if account.extra_credentials_json:
            try:
                existing = json.loads(account.extra_credentials_json)
            except json.JSONDecodeError:
                existing = {}
        existing.update(json.loads(new_extras))
        account.extra_credentials_json = json.dumps(existing)

    await db.commit()
    await db.refresh(account)
    return account


@router.delete(
    "/{account_id}",
    response_model=AdAccountOut,
    dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN))],
)
async def disable_account(
    account_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> AdAccount:
    """Soft-disable. Hard delete would orphan historical spend data."""
    account = await _get_or_404(db, account_id)
    account.status = AdAccountStatus.DISABLED
    await db.commit()
    await db.refresh(account)
    return account


@router.post(
    "/{account_id}/sync",
    response_model=SyncResultOut,
    dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN))],
)
async def trigger_sync(
    account_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> SyncResultOut:
    """Pull yesterday's spend for this account inline. Useful right after
    pasting fresh credentials — operator wants immediate feedback
    rather than waiting for the 02:30 cron."""
    yesterday = datetime.date.today() - datetime.timedelta(days=1)
    svc = AdSyncService(db)
    result = await svc.sync_account(account_id, since=yesterday, until=yesterday)
    return SyncResultOut(
        ok=result.ok,
        campaigns_seen=result.campaigns_seen,
        spend_rows_upserted=result.spend_rows_upserted,
        error=result.error,
    )


@router.post(
    "/{account_id}/backfill",
    response_model=SyncResultOut,
    dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN))],
)
async def backfill(
    account_id: UUID,
    body: BackfillRequest,
    db: AsyncSession = Depends(get_db),
) -> SyncResultOut:
    """Backfill a date range, inline. For ranges over ~30 days the
    operator should expect a noticeable wait — we run it synchronously
    so the response carries the actual outcome rather than a task ID
    the operator has to poll. Asynchronous version is available via
    the Celery task ``backfill_ad_spend`` for very large ranges."""
    if body.until < body.since:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "until must be on or after since",
        )
    if (body.until - body.since).days > 365:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Range capped at 365 days. Use the Celery backfill task for more.",
        )
    svc = AdSyncService(db)
    result = await svc.sync_account(
        account_id, since=body.since, until=body.until,
    )
    return SyncResultOut(
        ok=result.ok,
        campaigns_seen=result.campaigns_seen,
        spend_rows_upserted=result.spend_rows_upserted,
        error=result.error,
    )


@router.get(
    "/{account_id}/campaigns",
    response_model=list[AdCampaignOut],
    dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN))],
)
async def list_campaigns(
    account_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> list[AdCampaign]:
    await _get_or_404(db, account_id)
    rows = (await db.execute(
        select(AdCampaign)
        .where(AdCampaign.ad_account_id == account_id)
        .order_by(AdCampaign.name)
    )).scalars().all()
    return list(rows)
