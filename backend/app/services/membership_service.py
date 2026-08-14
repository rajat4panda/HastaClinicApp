"""
MembershipService — S9-07.

Owns the membership lifecycle:

  Plan CRUD             create_plan / update_plan / list_plans
  Subscribe             subscribe(patient_id, plan_id) → PENDING + PaymentIntent
  Activate              on webhook capture → ACTIVE + mint entitlements
  Redeem                consume one unit on service performed
  Cancel                CANCELLED (no refund automation in S9)
  Expire                daily sweep — ACTIVE & end_date < today → EXPIRED

Why these are methods on a service (not loose functions):
  - State transitions touch multiple tables (subscription + entitlements
    + redemption ledger) and must be atomic.
  - The webhook handler needs a clear entry point for ACTIVATION that
    mirrors what QuoteService.mark_payment_captured does for quotes.

State machine:

  PENDING ──(payment captured)──→ ACTIVE
  PENDING ──(payment failed)────→ CANCELLED
  ACTIVE  ──(end_date passed)───→ EXPIRED
  ACTIVE  ──(cancel button)─────→ CANCELLED
  EXPIRED, CANCELLED            → terminal

PAUSED enum exists for S10 but no transitions go through it yet.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Sequence
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models.membership import (
    MembershipEntitlement,
    MembershipPlan,
    MembershipRedemption,
    MembershipStatus,
    MembershipSubscription,
    PlanEntitlement,
    RedemptionSource,
)
from app.db.models.payment_intent import (
    PaymentIntent,
    PaymentIntentPurpose,
    PaymentIntentStatus,
)
from app.services.payment_intent_service import PaymentIntentService

logger = logging.getLogger(__name__)


# ── Errors ─────────────────────────────────────────────────────────────────


class MembershipError(Exception):
    """Generic membership operation error."""


class MembershipNotFound(MembershipError):
    pass


class MembershipStateError(MembershipError):
    """Invalid state transition."""


class InsufficientEntitlement(MembershipError):
    """Tried to redeem more units than available."""


# ── DTOs ───────────────────────────────────────────────────────────────────


@dataclass
class PlanEntitlementInput:
    """Used when creating/updating a plan's entitlements."""
    service_id:      UUID
    units_per_cycle: int
    unlimited:       bool = False
    notes:           str | None = None


# ── Service ────────────────────────────────────────────────────────────────


class MembershipService:
    """
    Stateless service — pass the AsyncSession in to each method.
    Mirrors the pattern in QuoteService / LeadService.
    """

    # ── Plan CRUD ────────────────────────────────────────────────────

    async def create_plan(
        self,
        session: AsyncSession,
        *,
        branch_id:      UUID,
        name:           str,
        price:          Decimal,
        billing_cycle:  str,        # MONTHLY | QUARTERLY | ANNUAL
        tenure_months:  int,
        description:    str | None = None,
        entitlements:   Sequence[PlanEntitlementInput] = (),
    ) -> MembershipPlan:
        """
        Create a plan + its entitlement rows in one transaction.
        Entitlements are optional — a plan with zero entitlements is
        valid (e.g. a "Welcome" plan that just unlocks discounts via
        S10's discount engine, not implemented here).
        """
        plan = MembershipPlan(
            branch_id     = branch_id,
            name          = name,
            description   = description,
            price         = price,
            billing_cycle = billing_cycle,
            tenure_months = tenure_months,
            is_active     = True,
        )
        session.add(plan)
        await session.flush()

        for ent in entitlements:
            row = PlanEntitlement(
                plan_id        = plan.id,
                service_id     = ent.service_id,
                units_per_cycle= ent.units_per_cycle,
                unlimited      = ent.unlimited,
                notes          = ent.notes,
            )
            session.add(row)
        await session.flush()
        return plan

    async def list_plans(
        self,
        session: AsyncSession,
        *,
        branch_id: UUID,
        include_inactive: bool = False,
    ) -> list[MembershipPlan]:
        stmt = (
            select(MembershipPlan)
            .where(MembershipPlan.branch_id == branch_id)
            .options(selectinload(MembershipPlan.entitlements))
            .order_by(MembershipPlan.name.asc())
        )
        if not include_inactive:
            stmt = stmt.where(MembershipPlan.is_active.is_(True))
        return list((await session.execute(stmt)).scalars().all())

    async def get_plan(
        self,
        session: AsyncSession,
        plan_id: UUID,
    ) -> MembershipPlan:
        stmt = (
            select(MembershipPlan)
            .where(MembershipPlan.id == plan_id)
            .options(selectinload(MembershipPlan.entitlements))
        )
        plan = (await session.execute(stmt)).scalar_one_or_none()
        if plan is None:
            raise MembershipNotFound(f"Plan {plan_id} not found")
        return plan

    async def deactivate_plan(
        self,
        session: AsyncSession,
        plan_id: UUID,
    ) -> MembershipPlan:
        """
        Soft delete. Existing subscriptions on this plan continue to run
        until their end_date; only new subscriptions are blocked.
        """
        plan = await self.get_plan(session, plan_id)
        plan.is_active = False
        await session.flush()
        return plan

    # ── Subscribe (mints PaymentIntent — does NOT activate) ─────────────

    async def subscribe(
        self,
        session: AsyncSession,
        *,
        branch_id:  UUID,
        patient_id: UUID,
        plan_id:    UUID,
        idempotency_key: str | None = None,
    ) -> tuple[MembershipSubscription, PaymentIntent]:
        """
        Create a PENDING subscription + a PaymentIntent for the customer
        to pay through Razorpay. The subscription activates ONLY when
        the webhook delivers a CAPTURED event.

        Why we mint the subscription in PENDING (and not on capture):
          - The customer-facing pay page needs an artifact to attach to.
          - If the payment is abandoned, the PENDING row is a useful
            "abandoned subscription" lead. (Cleanup is S10.)
          - Idempotency keys can be stable per (patient, plan, attempt).
        """
        plan = await self.get_plan(session, plan_id)
        if not plan.is_active:
            raise MembershipStateError(f"Plan {plan_id} is inactive")

        # 1. Mint subscription PENDING
        sub = MembershipSubscription(
            patient_id    = patient_id,
            plan_id       = plan_id,
            branch_id     = branch_id,
            status        = MembershipStatus.PENDING,
            tenure_months = plan.tenure_months,
            # price_paid / start_date / end_date filled on activation
        )
        session.add(sub)
        await session.flush()    # so sub.id is available for receipt text

        # 2. Mint PaymentIntent
        pi_service = PaymentIntentService(session)
        intent = await pi_service.create_for_membership(
            branch_id        = branch_id,
            subscription_id  = sub.id,
            patient_id       = patient_id,
            amount           = plan.price,
            receipt          = f"MEMSUB-{sub.id.hex[:12]}",
            idempotency_key  = idempotency_key,
        )

        # 3. Link
        sub.payment_intent_id = intent.id
        await session.flush()
        logger.info(
            "Membership subscription PENDING: sub=%s patient=%s plan=%s amount=₹%s",
            sub.id, patient_id, plan_id, plan.price,
        )
        return sub, intent

    # ── Activate (webhook callback) ─────────────────────────────────────

    async def activate_on_payment_captured(
        self,
        session: AsyncSession,
        subscription_id: UUID,
    ) -> MembershipSubscription:
        """
        Called from the Razorpay webhook handler when a captured event
        arrives for a PaymentIntent with purpose=MEMBERSHIP_SUBSCRIPTION.

        Transitions PENDING → ACTIVE atomically:
          - sets start_date = today, end_date = today + tenure_months
          - mints MembershipEntitlement rows from PlanEntitlement
          - price_paid snapshotted from plan.price at activation time

        Idempotent: if the subscription is already ACTIVE, no-op.
        If CANCELLED/EXPIRED, raises MembershipStateError — that means
        a webhook arrived for a subscription the staff already killed
        and needs investigation.
        """
        stmt = (
            select(MembershipSubscription)
            .where(MembershipSubscription.id == subscription_id)
            .options(
                selectinload(MembershipSubscription.plan).selectinload(
                    MembershipPlan.entitlements
                ),
            )
        )
        sub = (await session.execute(stmt)).scalar_one_or_none()
        if sub is None:
            raise MembershipNotFound(f"Subscription {subscription_id} not found")

        if sub.status == MembershipStatus.ACTIVE:
            logger.info("Membership %s already ACTIVE — webhook replay", sub.id)
            return sub
        if sub.status != MembershipStatus.PENDING:
            raise MembershipStateError(
                f"Cannot activate subscription in status {sub.status}"
            )

        today = date.today()
        sub.start_date = today
        sub.end_date   = today + timedelta(days=30 * sub.tenure_months)
        sub.price_paid = sub.plan.price
        sub.status     = MembershipStatus.ACTIVE

        # Mint entitlements
        for plan_ent in sub.plan.entitlements:
            ent = MembershipEntitlement(
                subscription_id = sub.id,
                service_id      = plan_ent.service_id,
                units_granted   = plan_ent.units_per_cycle,
                units_remaining = plan_ent.units_per_cycle,
                unlimited       = plan_ent.unlimited,
            )
            session.add(ent)

        await session.flush()
        logger.info(
            "Membership ACTIVE: sub=%s patient=%s end_date=%s entitlements=%d",
            sub.id, sub.patient_id, sub.end_date, len(sub.plan.entitlements),
        )
        return sub

    # ── Redeem (decrement one unit on service performed) ────────────────

    async def redeem(
        self,
        session: AsyncSession,
        *,
        subscription_id: UUID,
        service_id:      UUID,
        units:           int = 1,
        source:          str = "SERVICE",
        invoice_id:      UUID | None = None,
        appointment_id:  UUID | None = None,
        performed_by:    UUID | None = None,
        note:            str | None = None,
    ) -> MembershipRedemption:
        """
        Decrement a service entitlement and append a redemption row.

        Raises:
          MembershipNotFound       — no matching entitlement
          InsufficientEntitlement  — units_remaining < units
          MembershipStateError     — subscription not ACTIVE

        Returns the persisted MembershipRedemption.
        """
        # Lock the entitlement row to prevent two redemptions racing
        # to the same balance. Postgres SELECT ... FOR UPDATE.
        stmt = (
            select(MembershipEntitlement)
            .where(MembershipEntitlement.subscription_id == subscription_id)
            .where(MembershipEntitlement.service_id == service_id)
            .with_for_update()
        )
        ent = (await session.execute(stmt)).scalar_one_or_none()
        if ent is None:
            raise MembershipNotFound(
                f"No entitlement for sub={subscription_id} service={service_id}"
            )

        # Verify subscription is ACTIVE
        sub = await session.get(MembershipSubscription, subscription_id)
        if sub.status != MembershipStatus.ACTIVE:
            raise MembershipStateError(
                f"Cannot redeem from subscription in status {sub.status}"
            )

        if not ent.unlimited:
            if ent.units_remaining < units:
                raise InsufficientEntitlement(
                    f"Need {units} units, only {ent.units_remaining} remaining"
                )
            ent.units_remaining -= units

        red = MembershipRedemption(
            entitlement_id        = ent.id,
            subscription_id       = subscription_id,
            source                = source,
            invoice_id            = invoice_id,
            appointment_id        = appointment_id,
            units_redeemed        = units,
            units_remaining_after = ent.units_remaining,
            performed_by          = performed_by,
            note                  = note,
        )
        session.add(red)
        await session.flush()
        return red

    # ── Cancel ─────────────────────────────────────────────────────────

    async def cancel(
        self,
        session: AsyncSession,
        *,
        subscription_id: UUID,
        reason: str | None = None,
    ) -> MembershipSubscription:
        """
        Mark a subscription CANCELLED. No refund automation in S9 —
        staff handles refunds manually if applicable.

        Allowed from PENDING or ACTIVE.
        """
        sub = await session.get(MembershipSubscription, subscription_id)
        if sub is None:
            raise MembershipNotFound(f"Subscription {subscription_id} not found")
        if sub.status not in (MembershipStatus.PENDING, MembershipStatus.ACTIVE):
            raise MembershipStateError(
                f"Cannot cancel subscription in status {sub.status}"
            )
        sub.status              = MembershipStatus.CANCELLED
        sub.cancelled_at        = datetime.now(timezone.utc)
        sub.cancellation_reason = reason
        await session.flush()
        return sub

    # ── Expire sweep (called from daily Celery task) ────────────────────

    async def expire_due(
        self,
        session: AsyncSession,
        *,
        as_of: date | None = None,
    ) -> int:
        """
        Walk ACTIVE subscriptions where end_date <= as_of and flip them
        to EXPIRED. Returns the count.

        Idempotent: rerunning the same day is a no-op the second time
        because the WHERE filters out already-expired rows.
        """
        as_of = as_of or date.today()
        stmt = (
            select(MembershipSubscription)
            .where(MembershipSubscription.status == MembershipStatus.ACTIVE)
            .where(MembershipSubscription.end_date.isnot(None))
            .where(MembershipSubscription.end_date <= as_of)
        )
        due = list((await session.execute(stmt)).scalars().all())
        for sub in due:
            sub.status = MembershipStatus.EXPIRED
        await session.flush()
        logger.info("Expired %d memberships as of %s", len(due), as_of)
        return len(due)

    # ── Reads ──────────────────────────────────────────────────────────

    async def get_patient_active_subscription(
        self,
        session: AsyncSession,
        patient_id: UUID,
    ) -> MembershipSubscription | None:
        """
        Most-recent ACTIVE subscription for a patient. The POS hook uses
        this to check whether a service can be redeemed for free under
        the patient's current membership.
        """
        stmt = (
            select(MembershipSubscription)
            .where(MembershipSubscription.patient_id == patient_id)
            .where(MembershipSubscription.status == MembershipStatus.ACTIVE)
            .options(selectinload(MembershipSubscription.entitlements))
            .order_by(MembershipSubscription.end_date.desc())
            .limit(1)
        )
        return (await session.execute(stmt)).scalar_one_or_none()


# ── Module-level singleton ─────────────────────────────────────────────────

membership_service = MembershipService()
