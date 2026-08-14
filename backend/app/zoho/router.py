"""
Zoho Books API Router — /api/v1/zoho  (Step 15)

Static paths before dynamic routes:

GET  /zoho/status              Connection health + org info
POST /zoho/sync/contact/{id}   Manual contact sync
POST /zoho/sync/invoice/{id}   Manual invoice sync
POST /zoho/sync/payment/{id}   Manual payment sync
POST /zoho/sync/retry          Retry all failed syncs
GET  /zoho/logs                Sync log
POST /zoho/webhook             Receive Zoho webhook events
"""
from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_branch_id, require_roles
from app.db.models.user import UserRole
from app.zoho.client import ZohoClient
from app.zoho.service import ZohoSyncService

router = APIRouter(prefix="/zoho", tags=["Zoho Books"])

_ADMIN = [UserRole.SUPER_ADMIN, UserRole.BRANCH_MGR]

SessionDep  = Annotated[AsyncSession, Depends(get_db)]
BranchIdDep = Annotated[UUID, Depends(get_branch_id)]


def _svc(session: SessionDep) -> ZohoSyncService:
    return ZohoSyncService(session)


# ── Connection status ─────────────────────────────────────────────────────────

@router.get("/status", dependencies=[Depends(require_roles(*_ADMIN))])
async def zoho_status(svc: ZohoSyncService = Depends(_svc)) -> dict:
    """Test Zoho connection and return org info."""
    client = ZohoClient()
    if not client.is_configured():
        return {
            "configured": False,
            "connected":  False,
            "message":    "Zoho credentials not configured in .env",
        }
    resp = await client.test_connection()
    if resp.success:
        orgs = resp.data.get("organizations", [{}])
        org  = orgs[0] if orgs else {}
        return {
            "configured":        True,
            "connected":         True,
            "organization_name": org.get("name"),
            "organization_id":   org.get("organization_id"),
            "country":           org.get("country_code"),
            "currency":          org.get("currency_code"),
        }
    return {
        "configured": True,
        "connected":  False,
        "message":    resp.error_msg,
    }


# ── Manual sync endpoints ─────────────────────────────────────────────────────

@router.post(
    "/sync/contact/{patient_id}",
    dependencies=[Depends(require_roles(*_ADMIN))],
)
async def sync_contact(
    patient_id: UUID,
    svc: ZohoSyncService = Depends(_svc),
) -> dict:
    log = await svc.sync_contact(patient_id)
    return {
        "status":   log.status.value,
        "zoho_id":  log.zoho_id,
        "error":    log.last_error,
        "attempts": log.attempt_count,
    }


@router.post(
    "/sync/invoice/{invoice_id}",
    dependencies=[Depends(require_roles(*_ADMIN))],
)
async def sync_invoice(
    invoice_id: UUID,
    svc: ZohoSyncService = Depends(_svc),
) -> dict:
    log = await svc.sync_invoice(invoice_id)
    return {
        "status":   log.status.value,
        "zoho_id":  log.zoho_id,
        "error":    log.last_error,
        "attempts": log.attempt_count,
    }


@router.post(
    "/sync/payment/{payment_id}",
    dependencies=[Depends(require_roles(*_ADMIN))],
)
async def sync_payment(
    payment_id: UUID,
    svc: ZohoSyncService = Depends(_svc),
) -> dict:
    log = await svc.sync_payment(payment_id)
    return {
        "status":   log.status.value,
        "zoho_id":  log.zoho_id,
        "error":    log.last_error,
        "attempts": log.attempt_count,
    }


@router.post(
    "/sync/retry",
    dependencies=[Depends(require_roles(*_ADMIN))],
)
async def retry_failed_syncs(svc: ZohoSyncService = Depends(_svc)) -> dict:
    """Manually trigger retry of all PENDING/RETRY log entries."""
    return await svc.retry_failed()


# ── Sync log ──────────────────────────────────────────────────────────────────

@router.get("/logs", dependencies=[Depends(require_roles(*_ADMIN))])
async def sync_logs(
    limit: int = Query(100, ge=1, le=500),
    svc:   ZohoSyncService = Depends(_svc),
) -> list[dict]:
    return await svc.list_logs(limit)


# ── Zoho Webhook receiver ─────────────────────────────────────────────────────

@router.post("/webhook")
async def zoho_webhook(
    request: Request,
    session: AsyncSession = Depends(get_db),
) -> dict:
    """
    Receive Zoho Books event webhooks (invoice.*, payment.*).

    Verifies the HMAC signature, then reconciles local Invoice status / balance /
    amount_paid — idempotently (see app/zoho/webhook.py). Always returns 200 on
    accepted events so Zoho stops retrying; raises 401 only on a bad signature.
    """
    from app.zoho.webhook import process_zoho_event
    return await process_zoho_event(request, session)
