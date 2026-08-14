"""
EMI admin endpoints — S9-02b.

Endpoints:
  GET  /admin/emi/health    Current EMI mode, last cache refresh, circuit state
  POST /admin/emi/refresh   Trigger an immediate Razorpay catalogue refresh

Permissions: SUPER_ADMIN + BRANCH_MANAGER (managers should be able to
see EMI health for troubleshooting; only SUPER_ADMIN can force a refresh
since it consumes a Razorpay API quota slot).
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from app.core.config import settings
from app.core.dependencies import require_roles
from app.core.redis_client import get_redis
from app.integrations.emi_methods_client import (
    CataloguePlan,
    EmiCatalogueCache,
    EmiCircuitBreaker,
)


router = APIRouter(prefix="/admin/emi", tags=["Admin — EMI"])


# ── Schemas ────────────────────────────────────────────────────────────────


class EmiHealthResponse(BaseModel):
    mode: str
    enabled: bool
    cache_status: str          # "populated" | "empty" | "expired"
    cache_plan_count: int
    cache_fetched_at: str | None
    circuit_failure_count: int
    circuit_tripped: bool
    circuit_tripped_until: str | None
    plans_preview: list[dict] | None = None


class EmiRefreshResponse(BaseModel):
    status: str                # "ok" | "skipped" | "error" | "empty"
    plans: int = 0
    error: str | None = None
    reason: str | None = None


# ── GET /admin/emi/health ──────────────────────────────────────────────────


@router.get(
    "/health",
    response_model=EmiHealthResponse,
    dependencies=[Depends(require_roles("SUPER_ADMIN", "BRANCH_MANAGER"))],
)
async def emi_health():
    """
    Snapshot of EMI infrastructure state. Useful for:
      - "is the cache populated?" (before customer load arrives)
      - "is the circuit breaker open?" (during incident response)
      - "when did we last successfully fetch?" (vendor outage triage)

    Returns a small preview of plans so an admin can eyeball what
    the customer would actually see.
    """
    redis = await get_redis()

    raw       = await redis.get(EmiCatalogueCache.KEY_CATALOGUE)
    fetched   = await redis.get(EmiCatalogueCache.KEY_FETCHED)
    breaker   = EmiCircuitBreaker(redis)
    breaker_state = await breaker.health_snapshot()

    cache_status = "empty"
    cache_count  = 0
    preview      = None

    if raw:
        try:
            data = json.loads(raw if isinstance(raw, str) else raw.decode())
            cache_count = len(data)
            cache_status = "populated"
            # Show first 5 plans for visual confirmation
            preview = data[:5]
        except (json.JSONDecodeError, AttributeError):
            cache_status = "corrupt"

    mode = settings.EMI_PROVIDER_MODE.upper()
    enabled = mode in ("FIXTURE", "SANDBOX", "LIVE")

    return EmiHealthResponse(
        mode                  = mode,
        enabled               = enabled,
        cache_status          = cache_status,
        cache_plan_count      = cache_count,
        cache_fetched_at      = (
            fetched if isinstance(fetched, str)
            else fetched.decode() if fetched else None
        ),
        circuit_failure_count = breaker_state["failure_count"],
        circuit_tripped       = breaker_state["tripped"],
        circuit_tripped_until = breaker_state["tripped_until"],
        plans_preview         = preview,
    )


# ── POST /admin/emi/refresh ────────────────────────────────────────────────


@router.post(
    "/refresh",
    response_model=EmiRefreshResponse,
    dependencies=[Depends(require_roles("SUPER_ADMIN"))],
)
async def emi_refresh_now():
    """
    Force an immediate refresh of the EMI catalogue from Razorpay.

    Runs synchronously (waits for the Celery task to complete) so the
    admin can see the result in the response. Synchronous to keep the
    UX direct — this is a low-frequency operation invoked by humans.

    Returns the same shape the underlying Celery task returns.
    """
    from app.tasks.emi_tasks import refresh_emi_catalogue_now

    # Dispatch + wait. Using .apply() rather than .delay() because we
    # want the result inline; .apply() runs the task in-process which
    # is what we want for a sync admin op.
    #
    # NOTE: .apply() actually runs eagerly in the API worker, so we
    # take the small Razorpay round-trip latency cost here on purpose.
    # If that becomes a problem we can switch to .delay() + poll, but
    # for a manual admin click <10s feels fine.
    result = refresh_emi_catalogue_now.apply().get()
    return EmiRefreshResponse(**result)


# ── S10-08 — EMI repayment tracking ────────────────────────────────────────


from datetime import date as _date
from typing import Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.db.models.emi_repayment import EmiRepaymentEvent, EmiRepaymentSource
from app.db.models.payment_intent import PaymentIntent


class EmiInstallmentIn(BaseModel):
    installment_number: int
    amount:             float
    paid_on:            _date
    note:               Optional[str] = None


class EmiInstallmentOut(BaseModel):
    id:                 UUID
    payment_intent_id:  UUID
    installment_number: int
    amount:             float
    paid_on:            _date
    source:             str
    gateway_payment_id: Optional[str]
    note:               Optional[str]
    confirmed_by:       Optional[UUID]


class EmiRepaymentSummaryOut(BaseModel):
    payment_intent_id: UUID
    tenure_months:     Optional[int]
    monthly_amount:    Optional[float]
    paid_count:        int
    paid_total:        float
    remaining_count:   int
    next_installment:  Optional[int]
    repayments:        list[EmiInstallmentOut]


def _row_to_out(row: EmiRepaymentEvent) -> EmiInstallmentOut:
    return EmiInstallmentOut(
        id                 = row.id,
        payment_intent_id  = row.payment_intent_id,
        installment_number = row.installment_number,
        amount             = float(row.amount),
        paid_on            = row.paid_on,
        source             = row.source.value if hasattr(row.source, "value") else row.source,
        gateway_payment_id = row.gateway_payment_id,
        note               = row.note,
        confirmed_by       = row.confirmed_by,
    )


@router.get(
    "/intents/{intent_id}/repayments",
    response_model=EmiRepaymentSummaryOut,
    dependencies=[Depends(require_roles("SUPER_ADMIN", "BRANCH_MANAGER"))],
    summary="Get EMI repayment status for a payment intent",
)
async def get_emi_repayments(
    intent_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    """
    Returns the schedule + paid installments for an EMI intent.

    Used by the admin EMI panel and the EMI ageing report.
    """
    intent = await db.get(PaymentIntent, intent_id)
    if intent is None:
        raise HTTPException(status_code=404, detail="PaymentIntent not found")
    if not intent.is_emi:
        raise HTTPException(
            status_code=400,
            detail="PaymentIntent is not an EMI order",
        )

    stmt = (
        select(EmiRepaymentEvent)
        .where(EmiRepaymentEvent.payment_intent_id == intent_id)
        .order_by(EmiRepaymentEvent.installment_number.asc())
    )
    rows = list((await db.execute(stmt)).scalars().all())

    paid_count = len(rows)
    paid_total = sum(float(r.amount) for r in rows)
    tenure     = intent.emi_tenure_months
    remaining  = max(0, (tenure or 0) - paid_count)
    next_inst  = (paid_count + 1) if remaining > 0 else None

    return EmiRepaymentSummaryOut(
        payment_intent_id = intent.id,
        tenure_months     = tenure,
        monthly_amount    = float(intent.emi_monthly_amount) if intent.emi_monthly_amount else None,
        paid_count        = paid_count,
        paid_total        = paid_total,
        remaining_count   = remaining,
        next_installment  = next_inst,
        repayments        = [_row_to_out(r) for r in rows],
    )


@router.post(
    "/intents/{intent_id}/repayments",
    response_model=EmiInstallmentOut,
    status_code=status.HTTP_201_CREATED,
    summary="Manually record an EMI installment payment",
)
async def record_emi_installment(
    intent_id: UUID,
    body:      EmiInstallmentIn,
    db:        AsyncSession = Depends(get_db),
    user                    = Depends(get_current_user),
):
    """
    Staff confirmation that an EMI installment was paid (typically
    installment 2..N — installment 1 is auto-recorded from the gateway).

    The customer forwards a bank confirmation SMS or the clinic
    reconciles against a monthly bank statement.

    Refusals:
      - 400: intent isn't EMI / installment number invalid
      - 404: intent not found
      - 409: installment already recorded
    """
    # Permission scoped here rather than as a dependency since we
    # want to track WHO confirmed (current_user).
    if user.role not in ("SUPER_ADMIN", "BRANCH_MANAGER"):
        raise HTTPException(status_code=403, detail="Forbidden")

    intent = await db.get(PaymentIntent, intent_id)
    if intent is None:
        raise HTTPException(status_code=404, detail="PaymentIntent not found")
    if not intent.is_emi:
        raise HTTPException(
            status_code=400,
            detail="PaymentIntent is not an EMI order",
        )
    if body.installment_number < 1:
        raise HTTPException(
            status_code=400,
            detail="installment_number must be >= 1",
        )
    if intent.emi_tenure_months and body.installment_number > intent.emi_tenure_months:
        raise HTTPException(
            status_code=400,
            detail=f"installment_number exceeds tenure ({intent.emi_tenure_months})",
        )
    if body.amount <= 0:
        raise HTTPException(status_code=400, detail="amount must be > 0")

    row = EmiRepaymentEvent(
        payment_intent_id  = intent_id,
        installment_number = body.installment_number,
        amount             = body.amount,
        paid_on            = body.paid_on,
        source             = EmiRepaymentSource.STAFF_CONFIRMED,
        note               = body.note,
        confirmed_by       = user.id,
    )
    db.add(row)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail=f"Installment {body.installment_number} already recorded",
        )
    return _row_to_out(row)
