"""
Membership models — S9-06.

Treatment-package model: customer pays upfront for a bundle of services
delivered over a tenure (3/6/12 months typically). Per-service unit
counters decrement as services are performed.

Five tables, mapped 1:1 with migration 061:
  MembershipPlan          template
  PlanEntitlement         what each plan grants per cycle
  MembershipSubscription  patient's actual subscription
  MembershipEntitlement   per-service running counter (one row per
                          subscription × service)
  MembershipRedemption    append-only ledger of decrements

Lifecycle:

  staff creates plan (admin)
    → patient subscribes  → MembershipSubscription PENDING
                          → PaymentIntent minted (purpose=MEMBERSHIP_SUBSCRIPTION)
    → customer pays       → webhook flips PENDING → ACTIVE
                          → MembershipEntitlement rows minted from PlanEntitlement
                          → end_date = today + tenure_months
    → service performed   → matching entitlement.units_remaining -- 1
                          → MembershipRedemption row appended
    → daily sweep         → if end_date < today and status=ACTIVE → EXPIRED
    → renewal             → 3 days before end_date, mint next PaymentIntent
                            and queue WhatsApp pay-link (NOT auto-debit).
                            Customer pays → new subscription minted.

Notes:
  - No pause/resume in S9. PAUSED is reserved in the enum for S10.
  - Unlimited entitlements (e.g. "unlimited consultations") are flagged
    with the unlimited boolean and skip the units_remaining check.
"""
from __future__ import annotations

import enum
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean, CheckConstraint, Column, Date, DateTime, Enum,
    ForeignKey, Numeric, SmallInteger, String, Text, UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.db.models.base import Base


# ── Enums ──────────────────────────────────────────────────────────────────


class MembershipBillingCycle(str, enum.Enum):
    MONTHLY   = "MONTHLY"
    QUARTERLY = "QUARTERLY"
    ANNUAL    = "ANNUAL"


class MembershipStatus(str, enum.Enum):
    PENDING   = "PENDING"
    ACTIVE    = "ACTIVE"
    EXPIRED   = "EXPIRED"
    CANCELLED = "CANCELLED"
    PAUSED    = "PAUSED"          # reserved for S10


class RedemptionSource(str, enum.Enum):
    SERVICE      = "SERVICE"
    INVOICE_LINE = "INVOICE_LINE"
    MANUAL       = "MANUAL"
    REVERSAL     = "REVERSAL"


# ── Plans ──────────────────────────────────────────────────────────────────


class MembershipPlan(Base):
    __tablename__ = "membership_plans"

    id        = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    branch_id = Column(PG_UUID(as_uuid=True), ForeignKey("branches.id"),
                       nullable=False)
    name        = Column(String(120), nullable=False)
    description = Column(Text, nullable=True)
    price       = Column(Numeric(12, 2), nullable=False)
    billing_cycle = Column(
        Enum(MembershipBillingCycle, name="membership_billing_cycle",
             create_type=False),
        nullable=False,
    )
    tenure_months = Column(SmallInteger, nullable=False)
    is_active     = Column(Boolean, nullable=False, server_default="true")
    created_at    = Column(DateTime(timezone=True), server_default=func.now(),
                           nullable=False)
    updated_at    = Column(DateTime(timezone=True), server_default=func.now(),
                           onupdate=func.now(), nullable=False)

    entitlements = relationship(
        "PlanEntitlement",
        back_populates="plan",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class PlanEntitlement(Base):
    __tablename__ = "plan_entitlements"
    __table_args__ = (
        UniqueConstraint("plan_id", "service_id",
                         name="uq_plan_entitlements_plan_service"),
    )

    id      = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    plan_id = Column(PG_UUID(as_uuid=True),
                     ForeignKey("membership_plans.id", ondelete="CASCADE"),
                     nullable=False)
    service_id = Column(PG_UUID(as_uuid=True), ForeignKey("services.id"),
                        nullable=False)
    units_per_cycle = Column(SmallInteger, nullable=False)
    unlimited = Column(Boolean, nullable=False, server_default="false")
    notes     = Column(Text, nullable=True)

    plan    = relationship("MembershipPlan", back_populates="entitlements")
    service = relationship("Service")


# ── Subscriptions ──────────────────────────────────────────────────────────


class MembershipSubscription(Base):
    __tablename__ = "membership_subscriptions"

    id         = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    patient_id = Column(PG_UUID(as_uuid=True), ForeignKey("patients.id"),
                        nullable=False)
    plan_id    = Column(PG_UUID(as_uuid=True),
                        ForeignKey("membership_plans.id"), nullable=False)
    branch_id  = Column(PG_UUID(as_uuid=True), ForeignKey("branches.id"),
                        nullable=False)

    status = Column(
        Enum(MembershipStatus, name="membership_status", create_type=False),
        nullable=False, server_default="PENDING",
    )
    start_date = Column(Date, nullable=True)
    end_date   = Column(Date, nullable=True)
    cancelled_at = Column(DateTime(timezone=True), nullable=True)
    cancellation_reason = Column(Text, nullable=True)

    payment_intent_id = Column(PG_UUID(as_uuid=True),
                               ForeignKey("payment_intents.id"), nullable=True)
    # Snapshot — preserved even if plan.price changes later
    price_paid     = Column(Numeric(12, 2), nullable=True)
    tenure_months  = Column(SmallInteger, nullable=False)

    renewal_reminder_t7_sent_at = Column(DateTime(timezone=True), nullable=True)
    renewal_reminder_t1_sent_at = Column(DateTime(timezone=True), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now(),
                        nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(),
                        onupdate=func.now(), nullable=False)

    patient = relationship("Patient")
    plan    = relationship("MembershipPlan")
    payment_intent = relationship("PaymentIntent", foreign_keys=[payment_intent_id])
    entitlements = relationship(
        "MembershipEntitlement",
        back_populates="subscription",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class MembershipEntitlement(Base):
    __tablename__ = "membership_entitlements"
    __table_args__ = (
        UniqueConstraint("subscription_id", "service_id",
                         name="uq_membership_ent_sub_service"),
        CheckConstraint("units_remaining >= 0",
                        name="ck_membership_ent_remaining_nonneg"),
    )

    id              = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    subscription_id = Column(
        PG_UUID(as_uuid=True),
        ForeignKey("membership_subscriptions.id", ondelete="CASCADE"),
        nullable=False,
    )
    service_id      = Column(PG_UUID(as_uuid=True), ForeignKey("services.id"),
                             nullable=False)
    units_granted   = Column(SmallInteger, nullable=False)
    units_remaining = Column(SmallInteger, nullable=False)
    unlimited       = Column(Boolean, nullable=False, server_default="false")
    created_at      = Column(DateTime(timezone=True), server_default=func.now(),
                             nullable=False)
    updated_at      = Column(DateTime(timezone=True), server_default=func.now(),
                             onupdate=func.now(), nullable=False)

    subscription = relationship("MembershipSubscription",
                                back_populates="entitlements")
    service      = relationship("Service")


class MembershipRedemption(Base):
    __tablename__ = "membership_redemptions"

    id              = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    entitlement_id  = Column(
        PG_UUID(as_uuid=True),
        ForeignKey("membership_entitlements.id"),
        nullable=False,
    )
    subscription_id = Column(
        PG_UUID(as_uuid=True),
        ForeignKey("membership_subscriptions.id"),
        nullable=False,
    )
    source = Column(
        Enum(RedemptionSource, name="redemption_source", create_type=False),
        nullable=False,
    )
    invoice_id     = Column(PG_UUID(as_uuid=True),
                            ForeignKey("invoices.id"), nullable=True)
    appointment_id = Column(PG_UUID(as_uuid=True),
                            ForeignKey("appointments.id"), nullable=True)
    units_redeemed = Column(SmallInteger, nullable=False)
    units_remaining_after = Column(SmallInteger, nullable=False)
    note          = Column(Text, nullable=True)
    performed_by  = Column(PG_UUID(as_uuid=True), ForeignKey("users.id"),
                           nullable=True)
    created_at    = Column(DateTime(timezone=True), server_default=func.now(),
                           nullable=False)
