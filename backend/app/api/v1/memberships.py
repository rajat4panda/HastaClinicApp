"""
Memberships API — S9-07.

  GET    /admin/membership-plans               List plans (super_admin + branch_manager)
  POST   /admin/membership-plans               Create plan
  GET    /admin/membership-plans/{id}          Read plan
  PATCH  /admin/membership-plans/{id}          Update plan (name/description/active)
  DELETE /admin/membership-plans/{id}          Soft-deactivate

  POST   /memberships/subscribe                Staff: subscribe a patient (mints PaymentIntent)
  POST   /memberships/{id}/cancel              Staff: cancel a subscription
  GET    /memberships/by-patient/{patient_id}  Staff: patient's subscriptions

Membership entitlements + redemption sit on the POS path (S9-08) — not here.

Permissions:
  - Plan CRUD: SUPER_ADMIN only (commercial config; one bad plan can be
    cloned across branches and cause finance pain).
  - Subscribe / cancel: SUPER_ADMIN + BRANCH_MANAGER + RECEPTIONIST.
  - Read patient subscriptions: all staff who can see patients.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.db.models.membership import (
    MembershipPlan,
    MembershipSubscription,
    MembershipStatus,
)
from app.services.membership_service import (
    InsufficientEntitlement,
    MembershipError,
    MembershipNotFound,
    MembershipStateError,
    PlanEntitlementInput,
    membership_service,
)


# ── Schemas ────────────────────────────────────────────────────────────────


class PlanEntitlementIn(BaseModel):
    service_id:      UUID
    units_per_cycle: int = Field(..., ge=0, le=1000)
    unlimited:       bool = False
    notes:           str | None = None


class PlanEntitlementOut(BaseModel):
    id:              UUID
    service_id:      UUID
    service_name:    str | None = None     # S10-05 — resolved server-side
    units_per_cycle: int
    unlimited:       bool
    notes:           str | None = None


class MembershipPlanIn(BaseModel):
    name:           str = Field(..., min_length=2, max_length=120)
    description:    str | None = None
    price:          Decimal = Field(..., gt=0, le=Decimal("1000000"))
    billing_cycle:  Literal["MONTHLY", "QUARTERLY", "ANNUAL"]
    tenure_months:  int = Field(..., ge=1, le=60)
    entitlements:   list[PlanEntitlementIn] = []


class MembershipPlanPatch(BaseModel):
    name:         str | None = None
    description:  str | None = None
    is_active:    bool | None = None


class MembershipPlanOut(BaseModel):
    id:            UUID
    branch_id:     UUID
    name:          str
    description:   str | None
    price:         Decimal
    billing_cycle: str
    tenure_months: int
    is_active:     bool
    entitlements:  list[PlanEntitlementOut]
    created_at:    datetime
    updated_at:    datetime

    class Config:
        from_attributes = True


class SubscribeIn(BaseModel):
    patient_id:      UUID
    plan_id:         UUID
    idempotency_key: str | None = None


class SubscribeOut(BaseModel):
    subscription_id:    UUID
    status:             str
    payment_intent_id:  UUID
    razorpay_order_id:  str | None
    amount:             Decimal


class CancelIn(BaseModel):
    reason: str | None = None


class MembershipEntitlementOut(BaseModel):
    service_id:      UUID
    service_name:    str | None = None     # S10-05 — resolved server-side
    units_granted:   int
    units_remaining: int
    unlimited:       bool


class MembershipSubscriptionOut(BaseModel):
    id:             UUID
    patient_id:     UUID
    plan_id:        UUID
    plan_name:      str
    status:         str
    start_date:     date | None
    end_date:       date | None
    price_paid:     Decimal | None
    tenure_months:  int
    entitlements:   list[MembershipEntitlementOut]
    created_at:     datetime


# ── Routers ────────────────────────────────────────────────────────────────


admin_router = APIRouter(
    prefix="/admin/membership-plans",
    tags=["Admin — Memberships"],
)
member_router = APIRouter(
    prefix="/memberships",
    tags=["Memberships"],
)


# ── Helpers ────────────────────────────────────────────────────────────────


def _plan_to_out(
    plan: MembershipPlan,
    service_names: dict[UUID, str] | None = None,
) -> MembershipPlanOut:
    names = service_names or {}
    return MembershipPlanOut(
        id            = plan.id,
        branch_id     = plan.branch_id,
        name          = plan.name,
        description   = plan.description,
        price         = plan.price,
        billing_cycle = (
            plan.billing_cycle.value
            if hasattr(plan.billing_cycle, "value")
            else plan.billing_cycle
        ),
        tenure_months = plan.tenure_months,
        is_active     = plan.is_active,
        entitlements  = [
            PlanEntitlementOut(
                id              = e.id,
                service_id      = e.service_id,
                service_name    = names.get(e.service_id),
                units_per_cycle = e.units_per_cycle,
                unlimited       = e.unlimited,
                notes           = e.notes,
            )
            for e in plan.entitlements
        ],
        created_at    = plan.created_at,
        updated_at    = plan.updated_at,
    )


async def _resolve_service_names(
    session, service_ids: list[UUID],
) -> dict[UUID, str]:
    """Batch-resolve service ids to display names for plan responses."""
    if not service_ids:
        return {}
    from app.db.models.service import Service
    from sqlalchemy import select
    stmt = select(Service.id, Service.name).where(Service.id.in_(service_ids))
    rows = (await session.execute(stmt)).all()
    return {row.id: row.name for row in rows}


async def _plan_to_out_resolved(session, plan: MembershipPlan) -> MembershipPlanOut:
    """Convenience: resolves service names for a single plan."""
    names = await _resolve_service_names(
        session, [e.service_id for e in plan.entitlements],
    )
    return _plan_to_out(plan, names)


def _sub_to_out(
    sub: MembershipSubscription,
    plan_name: str,
    service_names: dict[UUID, str] | None = None,
) -> MembershipSubscriptionOut:
    names = service_names or {}
    return MembershipSubscriptionOut(
        id            = sub.id,
        patient_id    = sub.patient_id,
        plan_id       = sub.plan_id,
        plan_name     = plan_name,
        status        = sub.status.value if hasattr(sub.status, "value") else sub.status,
        start_date    = sub.start_date,
        end_date      = sub.end_date,
        price_paid    = sub.price_paid,
        tenure_months = sub.tenure_months,
        entitlements  = [
            MembershipEntitlementOut(
                service_id      = e.service_id,
                service_name    = names.get(e.service_id),
                units_granted   = e.units_granted,
                units_remaining = e.units_remaining,
                unlimited       = e.unlimited,
            )
            for e in (sub.entitlements or [])
        ],
        created_at    = sub.created_at,
    )


# ── Plan CRUD ──────────────────────────────────────────────────────────────


@admin_router.get(
    "",
    response_model=list[MembershipPlanOut],
)
async def list_plans(
    include_inactive: bool = False,
    db: AsyncSession = Depends(get_db),
    user=Depends(require_roles("SUPER_ADMIN", "BRANCH_MANAGER")),
):
    plans = await membership_service.list_plans(
        db,
        branch_id=user.branch_id,
        include_inactive=include_inactive,
    )
    # S10-05 — batch-resolve service ids across all entitlements
    service_ids = list({
        e.service_id for p in plans for e in p.entitlements
    })
    names = await _resolve_service_names(db, service_ids)
    return [_plan_to_out(p, names) for p in plans]


@admin_router.post(
    "",
    response_model=MembershipPlanOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_plan(
    body: MembershipPlanIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(require_roles("SUPER_ADMIN")),
):
    plan = await membership_service.create_plan(
        db,
        branch_id     = user.branch_id,
        name          = body.name,
        price         = body.price,
        billing_cycle = body.billing_cycle,
        tenure_months = body.tenure_months,
        description   = body.description,
        entitlements  = [
            PlanEntitlementInput(
                service_id      = e.service_id,
                units_per_cycle = e.units_per_cycle,
                unlimited       = e.unlimited,
                notes           = e.notes,
            )
            for e in body.entitlements
        ],
    )
    await db.commit()
    return await _plan_to_out_resolved(db, plan)


@admin_router.get(
    "/{plan_id}",
    response_model=MembershipPlanOut,
    dependencies=[Depends(require_roles("SUPER_ADMIN", "BRANCH_MANAGER"))],
)
async def get_plan(plan_id: UUID, db: AsyncSession = Depends(get_db)):
    try:
        plan = await membership_service.get_plan(db, plan_id)
    except MembershipNotFound:
        raise HTTPException(status_code=404, detail="Plan not found")
    return await _plan_to_out_resolved(db, plan)


@admin_router.patch(
    "/{plan_id}",
    response_model=MembershipPlanOut,
    dependencies=[Depends(require_roles("SUPER_ADMIN"))],
)
async def update_plan(
    plan_id: UUID,
    body: MembershipPlanPatch,
    db: AsyncSession = Depends(get_db),
):
    try:
        plan = await membership_service.get_plan(db, plan_id)
    except MembershipNotFound:
        raise HTTPException(status_code=404, detail="Plan not found")
    if body.name        is not None: plan.name        = body.name
    if body.description is not None: plan.description = body.description
    if body.is_active   is not None: plan.is_active   = body.is_active
    await db.commit()
    return await _plan_to_out_resolved(db, plan)


@admin_router.delete(
    "/{plan_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_roles("SUPER_ADMIN"))],
)
async def deactivate_plan(plan_id: UUID, db: AsyncSession = Depends(get_db)):
    try:
        await membership_service.deactivate_plan(db, plan_id)
    except MembershipNotFound:
        raise HTTPException(status_code=404, detail="Plan not found")
    await db.commit()


# ── Subscribe / cancel / read ──────────────────────────────────────────────


@member_router.post(
    "/subscribe",
    response_model=SubscribeOut,
    status_code=status.HTTP_201_CREATED,
)
async def subscribe(
    body: SubscribeIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(require_roles(
        "SUPER_ADMIN", "BRANCH_MANAGER", "RECEPTIONIST",
    )),
):
    """
    Mint a PENDING subscription + PaymentIntent. The customer pays via
    Razorpay; the webhook activates the subscription on capture.
    """
    try:
        sub, intent = await membership_service.subscribe(
            db,
            branch_id  = user.branch_id,
            patient_id = body.patient_id,
            plan_id    = body.plan_id,
            idempotency_key = body.idempotency_key,
        )
    except MembershipNotFound:
        raise HTTPException(status_code=404, detail="Plan not found")
    except MembershipStateError as e:
        raise HTTPException(status_code=409, detail=str(e))

    await db.commit()
    return SubscribeOut(
        subscription_id   = sub.id,
        status            = sub.status.value if hasattr(sub.status, "value") else sub.status,
        payment_intent_id = intent.id,
        razorpay_order_id = intent.gateway_order_id,
        amount            = intent.amount,
    )


@member_router.post(
    "/{subscription_id}/cancel",
    response_model=MembershipSubscriptionOut,
    dependencies=[Depends(require_roles("SUPER_ADMIN", "BRANCH_MANAGER"))],
)
async def cancel_subscription(
    subscription_id: UUID,
    body: CancelIn,
    db: AsyncSession = Depends(get_db),
):
    try:
        sub = await membership_service.cancel(
            db, subscription_id=subscription_id, reason=body.reason,
        )
    except MembershipNotFound:
        raise HTTPException(status_code=404, detail="Subscription not found")
    except MembershipStateError as e:
        raise HTTPException(status_code=409, detail=str(e))

    # Load plan name for response
    plan = await db.get(MembershipPlan, sub.plan_id)
    await db.commit()
    names = await _resolve_service_names(
        db, [e.service_id for e in (sub.entitlements or [])],
    )
    return _sub_to_out(sub, plan.name if plan else "—", names)


@member_router.get(
    "/by-patient/{patient_id}",
    response_model=list[MembershipSubscriptionOut],
    dependencies=[Depends(require_roles(
        "SUPER_ADMIN", "BRANCH_MANAGER", "RECEPTIONIST", "DOCTOR",
    ))],
)
async def list_patient_subscriptions(
    patient_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    """All subscriptions for a patient, ordered most-recent first."""
    stmt = (
        select(MembershipSubscription, MembershipPlan.name)
        .join(MembershipPlan, MembershipPlan.id == MembershipSubscription.plan_id)
        .where(MembershipSubscription.patient_id == patient_id)
        .options(selectinload(MembershipSubscription.entitlements))
        .order_by(MembershipSubscription.created_at.desc())
    )
    rows = (await db.execute(stmt)).all()
    # S10-05 — batch-resolve service ids across all rows' entitlements
    all_service_ids = list({
        e.service_id
        for sub, _ in rows
        for e in (sub.entitlements or [])
    })
    names = await _resolve_service_names(db, all_service_ids)
    return [_sub_to_out(sub, plan_name, names) for sub, plan_name in rows]


# ── Redemption (S9-08) ─────────────────────────────────────────────────────


class RedeemIn(BaseModel):
    subscription_id: UUID
    service_id:      UUID
    units:           int = Field(1, ge=1, le=100)
    appointment_id:  UUID | None = None
    invoice_id:      UUID | None = None
    note:            str | None = None


class RedeemOut(BaseModel):
    redemption_id:           UUID
    subscription_id:         UUID
    service_id:              UUID
    units_redeemed:          int
    units_remaining_after:   int
    note:                    str | None


@member_router.post(
    "/redeem",
    response_model=RedeemOut,
    status_code=status.HTTP_201_CREATED,
)
async def redeem_entitlement(
    body: RedeemIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(require_roles(
        "SUPER_ADMIN", "BRANCH_MANAGER", "RECEPTIONIST", "DOCTOR",
    )),
):
    """
    Decrement one (or more) units of a service entitlement under a
    subscription. Hit by:
      - Cashier ringing up a service the patient's membership covers.
      - Doctor recording a clinical visit covered by membership.

    A redemption ledger entry is created. Refusal scenarios:
      - 404 if entitlement doesn't exist for (subscription, service).
      - 409 InsufficientEntitlement if units_remaining < requested.
      - 409 MembershipStateError if subscription isn't ACTIVE.
    """
    try:
        red = await membership_service.redeem(
            db,
            subscription_id = body.subscription_id,
            service_id      = body.service_id,
            units           = body.units,
            source          = "SERVICE",
            invoice_id      = body.invoice_id,
            appointment_id  = body.appointment_id,
            performed_by    = user.id,
            note            = body.note,
        )
    except MembershipNotFound:
        raise HTTPException(status_code=404,
            detail="No entitlement for that service on this subscription")
    except InsufficientEntitlement as e:
        raise HTTPException(status_code=409, detail=str(e))
    except MembershipStateError as e:
        raise HTTPException(status_code=409, detail=str(e))

    await db.commit()
    return RedeemOut(
        redemption_id         = red.id,
        subscription_id       = red.subscription_id,
        service_id            = body.service_id,
        units_redeemed        = red.units_redeemed,
        units_remaining_after = red.units_remaining_after,
        note                  = red.note,
    )
