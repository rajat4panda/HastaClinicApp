"""
Customer GDPR endpoints — /api/v1/customer/me/*

    GET    /export         Article 15 — return all personal data we hold
    POST   /delete         Article 17 — schedule erasure 30 days out
    POST   /delete/cancel  Cancel a pending erasure request
    GET    /delete/status  Inspect current erasure state

Rate limits
-----------
- export:  3/hour — preventing data scraping; the response is large.
- delete:  3/day  — destructive action, no need for higher.
- cancel: 10/hour — generous; cancellation should always be available.
- status:  no extra limit (covered by general rate limit).
"""
# NOTE: do NOT add `from __future__ import annotations` here. FastAPI plus
# Pydantic 2 plus the slowapi `@limiter.limit(...)` decorator combine in a
# way that loses the module namespace when resolving stringified Pydantic
# body annotations, raising NameError at startup. Keeping annotations as
# real Python objects sidesteps the problem.

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.customer.deps import get_current_customer
from app.core.database import get_db
from app.core.limiter import limiter
from app.db.models.customer import Customer
from app.schemas.gdpr import (
    CancelDeletionRequest,
    CustomerDataExport,
    DeletionRequest,
    DeletionRequestResponse,
    DeletionStatusResponse,
)
from app.services.gdpr_service import GDPRError, GDPRService

router = APIRouter(prefix="/me", tags=["Customer — GDPR"])


def _svc(db: AsyncSession = Depends(get_db)) -> GDPRService:
    return GDPRService(db)


# ─── EXPORT ────────────────────────────────────────────────────────────────


@router.get(
    "/export",
    response_model=CustomerDataExport,
    summary="GDPR Art. 15 — Export all personal data",
)
@limiter.limit("3/hour")
async def export_my_data(
    request: Request,                                              # required by slowapi
    current: Customer = Depends(get_current_customer),
    svc: GDPRService = Depends(_svc),
) -> CustomerDataExport:
    return await svc.export_for_customer(current)


# ─── DELETE: request ───────────────────────────────────────────────────────


@router.post(
    "/delete",
    response_model=DeletionRequestResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="GDPR Art. 17 — Schedule account deletion (30-day window)",
)
@limiter.limit("3/day")
async def request_my_deletion(
    request: Request,                                              # required by slowapi
    body: DeletionRequest,
    current: Customer = Depends(get_current_customer),
    svc: GDPRService = Depends(_svc),
) -> DeletionRequestResponse:
    try:
        req = await svc.request_deletion(
            customer=current,
            confirm_phrase=body.confirm_phrase,
            reason=body.reason,
            requester_ip=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
        )
    except GDPRError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    return DeletionRequestResponse(
        request_id=req.id,
        status=req.status,
        requested_at=req.requested_at,
        scheduled_anonymization_at=req.scheduled_anonymization_at,
    )


# ─── DELETE: cancel ────────────────────────────────────────────────────────


@router.post(
    "/delete/cancel",
    response_model=DeletionStatusResponse,
    summary="Cancel a pending deletion request",
)
@limiter.limit("10/hour")
async def cancel_my_deletion(
    request: Request,                                              # required by slowapi
    body: CancelDeletionRequest,
    current: Customer = Depends(get_current_customer),
    svc: GDPRService = Depends(_svc),
) -> DeletionStatusResponse:
    try:
        await svc.cancel_pending_deletion(current, reason=body.reason)
    except GDPRError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    # Return fresh status (no pending request now).
    return await svc.get_status(current)


# ─── DELETE: status ────────────────────────────────────────────────────────


@router.get(
    "/delete/status",
    response_model=DeletionStatusResponse,
    summary="Get current deletion-request status",
)
async def get_my_deletion_status(
    current: Customer = Depends(get_current_customer),
    svc: GDPRService = Depends(_svc),
) -> DeletionStatusResponse:
    return await svc.get_status(current)
