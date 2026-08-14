"""
app/api/v1/public/callback.py — P2-08

Two routers in one file:

  public_callback_router  — POST /api/v1/public/callback-request
      No auth. Rate limited: 5/hour per IP.
      Stores the row, fires the Celery WhatsApp notification task.

  staff_callback_router   — GET  /api/v1/callback-requests
                          — PATCH /api/v1/callback-requests/{id}
      Requires authentication. FRONT_DESK, BRANCH_MGR, SUPER_ADMIN.
      Returns the queue with optional status/branch filters.

NOTE: from __future__ import annotations is intentionally absent.
FastAPI + Pydantic v2 resolve route parameter annotations at import time;
the future import makes them lazy strings that Pydantic cannot resolve.
"""
import uuid
from datetime import datetime, timezone
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.limiter import limiter
from app.db.models.callback_request import CallbackRequest, CallbackStatus
from app.db.models.user import User, UserRole

# ── Routers ───────────────────────────────────────────────────────────────────

public_callback_router = APIRouter(
    prefix="/public",
    tags=["public-callback"],
)

staff_callback_router = APIRouter(
    prefix="/callback-requests",
    tags=["callback-requests"],
)

# ── Schemas ───────────────────────────────────────────────────────────────────

_PREFERRED_TIME_OPTIONS = {"Morning", "Afternoon", "Evening"}


class CallbackRequestIn(BaseModel):
    name:           str          = Field(..., min_length=2, max_length=200)
    phone:          str          = Field(..., min_length=7, max_length=20)
    preferred_time: Optional[str] = Field(None, max_length=100)
    notes:          Optional[str] = Field(None, max_length=500)
    branch_id:      Optional[UUID] = None
    source:         str           = Field("customer_app", max_length=50)

    @field_validator("phone")
    @classmethod
    def phone_digits(cls, v: str) -> str:
        v = v.strip()
        digits = "".join(c for c in v if c.isdigit())
        if len(digits) < 7:
            raise ValueError("Enter a valid phone number")
        return v

    @field_validator("name")
    @classmethod
    def name_strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Name is required")
        return v


class CallbackRequestOut(BaseModel):
    id:             UUID
    name:           str
    phone:          str
    preferred_time: Optional[str]
    notes:          Optional[str]
    status:         CallbackStatus
    branch_id:      Optional[UUID]
    notified_at:    Optional[datetime]
    contacted_at:   Optional[datetime]
    source:         Optional[str]
    created_at:     datetime

    model_config = {"from_attributes": True}


class CallbackAck(BaseModel):
    id:      UUID
    message: str


class CallbackStatusPatch(BaseModel):
    status: CallbackStatus

# ── Helpers ───────────────────────────────────────────────────────────────────

_STAFF_ROLES_ALLOWED = {
    UserRole.FRONT_DESK, UserRole.BRANCH_MGR, UserRole.SUPER_ADMIN,
}


def _require_staff(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role not in _STAFF_ROLES_ALLOWED:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions",
        )
    return current_user


# ── Public endpoint ───────────────────────────────────────────────────────────

@public_callback_router.post(
    "/callback-request",
    response_model=CallbackAck,
    status_code=status.HTTP_201_CREATED,
    summary="Submit a callback request (public, no auth)",
)
@limiter.limit("5/hour")
async def create_callback_request(
    request: Request,
    payload: CallbackRequestIn,
    db: AsyncSession = Depends(get_db),
) -> CallbackAck:
    """
    Public endpoint — no authentication required.
    Rate limited to 5 requests per hour per IP to deter spam.

    On success:
      1. Writes the row to callback_requests.
      2. Enqueues a Celery task that sends a WhatsApp text to the
         configured CALLBACK_NOTIFY_PHONE (best-effort, non-blocking).
    """
    ip = request.client.host if request.client else None

    row = CallbackRequest(
        id             = uuid.uuid4(),
        name           = payload.name,
        phone          = payload.phone,
        preferred_time = payload.preferred_time,
        notes          = payload.notes,
        branch_id      = payload.branch_id,
        status         = CallbackStatus.PENDING,
        ip_address     = ip,
        source         = payload.source,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)

    # Resolve branch name for the notification message
    branch_name: Optional[str] = None
    if payload.branch_id:
        from app.db.models.branch import Branch
        branch = await db.get(Branch, payload.branch_id)
        if branch:
            branch_name = branch.name

    # Fire WhatsApp notification (async, best-effort)
    _fire_notification(row, branch_name)

    return CallbackAck(
        id      = row.id,
        message = "Your callback request has been received. We'll be in touch shortly.",
    )


def _fire_notification(row: CallbackRequest, branch_name: Optional[str]) -> None:
    """Enqueue Celery task if a notify phone is configured."""
    try:
        from app.core.config import settings
        notify_phone = getattr(settings, "CALLBACK_NOTIFY_PHONE", "").strip()
        if not notify_phone:
            return

        from app.tasks.callback_tasks import notify_callback_request
        notify_callback_request.delay(
            callback_id    = str(row.id),
            name           = row.name,
            phone          = row.phone,
            preferred_time = row.preferred_time,
            branch_name    = branch_name,
            notify_phone   = notify_phone,
        )
    except Exception:
        import logging
        logging.getLogger(__name__).warning(
            "callback: could not enqueue notification task", exc_info=True
        )


# ── Staff queue endpoints ─────────────────────────────────────────────────────

@staff_callback_router.get(
    "",
    response_model=List[CallbackRequestOut],
    summary="List callback requests (front desk queue)",
)
async def list_callback_requests(
    status_filter: Optional[CallbackStatus] = Query(
        None, alias="status",
        description="Filter by status. Omit to see all.",
    ),
    branch_id: Optional[UUID] = Query(None),
    limit:  int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(_require_staff),
) -> List[CallbackRequest]:
    """
    Returns the callback request queue for the authenticated staff member.
    Super Admins and Branch Managers may pass ?branch_id= to filter.
    Front Desk staff see only their own branch.
    """
    q = select(CallbackRequest).order_by(CallbackRequest.created_at.desc())

    # Branch scope
    if current_user.role == UserRole.SUPER_ADMIN:
        if branch_id:
            q = q.where(CallbackRequest.branch_id == branch_id)
    else:
        q = q.where(CallbackRequest.branch_id == current_user.branch_id)

    if status_filter:
        q = q.where(CallbackRequest.status == status_filter)

    q = q.offset(offset).limit(limit)
    result = await db.execute(q)
    return list(result.scalars().all())


@staff_callback_router.patch(
    "/{callback_id}",
    response_model=CallbackRequestOut,
    summary="Update callback request status",
)
async def update_callback_status(
    callback_id: UUID,
    patch: CallbackStatusPatch,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(_require_staff),
) -> CallbackRequest:
    """
    Front desk marks a request as CONTACTED, RESOLVED, or CANCELLED.
    Stamps contacted_by / contacted_at on first CONTACTED transition.
    """
    row = await db.get(CallbackRequest, callback_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Callback request not found")

    # Branch scope — non-super-admin can only touch their own branch
    if current_user.role != UserRole.SUPER_ADMIN:
        if row.branch_id != current_user.branch_id:
            raise HTTPException(status_code=403, detail="Access denied")

    row.status = patch.status

    if (
        patch.status == CallbackStatus.CONTACTED
        and row.contacted_by is None
    ):
        row.contacted_by = current_user.id
        row.contacted_at = datetime.now(timezone.utc)

    await db.commit()
    await db.refresh(row)
    return row
