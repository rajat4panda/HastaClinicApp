"""
Membership, gift card, and promo code models — Step 9.
"""
from __future__ import annotations

from sqlalchemy import (
    Boolean, Column, Date, DateTime, ForeignKey,
    Integer, Numeric, String, Text, UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship

from .base import Base, TimestampMixin, UUIDMixin


# ── MembershipTier ────────────────────────────────────────────────────────────

class MembershipTier(UUIDMixin, TimestampMixin, Base):
    """
    Plan definition — e.g. "Monthly Gold", "Annual Platinum".
    billing_cycle: MONTHLY | ANNUAL | ONE_TIME
    """
    __tablename__ = "membership_tiers"

    branch_id           = Column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="RESTRICT"),
                                 nullable=False, index=True)
    name                = Column(String(200), nullable=False)
    description         = Column(Text)
    billing_cycle       = Column(String(20),  nullable=False, default="MONTHLY")
    price               = Column(Numeric(12, 2), nullable=False)
    gst_rate            = Column(Numeric(5,  2), default=18.0)
    discount_pct        = Column(Numeric(5,  2), default=0)    # % off all services
    free_consultations  = Column(Integer, default=0)
    perks_json          = Column(JSONB, default=list)          # list of perk strings
    is_active           = Column(Boolean, nullable=False, default=True)

    branch      = relationship("Branch")
    enrollments = relationship("PatientMembership", back_populates="tier", lazy="dynamic")

    def __repr__(self) -> str:
        return f"<MembershipTier {self.name}>"


# ── PatientMembership ─────────────────────────────────────────────────────────

class PatientMembership(UUIDMixin, TimestampMixin, Base):
    """
    A patient's active enrollment in a membership tier.
    status: ACTIVE | EXPIRED | CANCELLED
    """
    __tablename__ = "patient_memberships"

    patient_id          = Column(UUID(as_uuid=True), ForeignKey("patients.id",       ondelete="CASCADE"),
                                 nullable=False, index=True)
    tier_id             = Column(UUID(as_uuid=True), ForeignKey("membership_tiers.id", ondelete="RESTRICT"),
                                 nullable=False)
    branch_id           = Column(UUID(as_uuid=True), ForeignKey("branches.id",       ondelete="RESTRICT"),
                                 nullable=False, index=True)
    invoice_id          = Column(UUID(as_uuid=True), ForeignKey("invoices.id",       ondelete="SET NULL"),
                                 nullable=True)
    start_date          = Column(Date, nullable=False)
    end_date            = Column(Date, nullable=False)
    status              = Column(String(20), nullable=False, default="ACTIVE", index=True)
    auto_renew          = Column(Boolean, nullable=False, default=False)
    consultations_used  = Column(Integer, default=0)
    notes               = Column(Text)

    patient = relationship("Patient")
    tier    = relationship("MembershipTier", back_populates="enrollments")
    branch  = relationship("Branch")

    def __repr__(self) -> str:
        return f"<PatientMembership patient={self.patient_id} [{self.status}]>"


# ── GiftCard ──────────────────────────────────────────────────────────────────

class GiftCard(UUIDMixin, TimestampMixin, Base):
    """
    An issued gift card with a unique code and a running balance.
    Balance is updated on each redemption; history is in gift_card_transactions.
    """
    __tablename__ = "gift_cards"

    branch_id             = Column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="RESTRICT"),
                                   nullable=False, index=True)
    code                  = Column(String(30), nullable=False, unique=True, index=True)
    initial_amount        = Column(Numeric(12, 2), nullable=False)
    balance               = Column(Numeric(12, 2), nullable=False)
    issued_to_patient_id  = Column(UUID(as_uuid=True), ForeignKey("patients.id",  ondelete="SET NULL"),
                                   nullable=True)
    issued_by_user_id     = Column(UUID(as_uuid=True), ForeignKey("users.id",     ondelete="SET NULL"),
                                   nullable=True)
    expiry_date           = Column(Date, nullable=True)
    is_active             = Column(Boolean, nullable=False, default=True)
    notes                 = Column(Text)

    branch       = relationship("Branch")
    issued_to    = relationship("Patient",  foreign_keys=[issued_to_patient_id])
    issued_by    = relationship("User",     foreign_keys=[issued_by_user_id])
    transactions = relationship("GiftCardTransaction", back_populates="gift_card",
                                cascade="all, delete-orphan",
                                order_by="GiftCardTransaction.created_at", lazy="selectin")

    def __repr__(self) -> str:
        return f"<GiftCard {self.code} balance={self.balance}>"


# ── GiftCardTransaction — immutable ledger ─────────────────────────────────────

class GiftCardTransaction(UUIDMixin, Base):
    """
    Immutable ledger entry for every gift card balance change.
    transaction_type: ISSUE | REDEEM | REFUND | VOID
    No TimestampMixin — created_at only, no updated_at.
    """
    __tablename__ = "gift_card_transactions"

    gift_card_id      = Column(UUID(as_uuid=True), ForeignKey("gift_cards.id", ondelete="CASCADE"),
                               nullable=False, index=True)
    invoice_id        = Column(UUID(as_uuid=True), ForeignKey("invoices.id",   ondelete="SET NULL"),
                               nullable=True)
    transaction_type  = Column(String(20), nullable=False)
    amount            = Column(Numeric(12, 2), nullable=False)
    balance_after     = Column(Numeric(12, 2), nullable=False)
    notes             = Column(Text)
    created_at        = Column(DateTime(timezone=True), nullable=False)

    gift_card = relationship("GiftCard", back_populates="transactions")

    def __repr__(self) -> str:
        return f"<GiftCardTransaction {self.transaction_type} {self.amount}>"


# ── PromoCode ─────────────────────────────────────────────────────────────────

class PromoCode(UUIDMixin, TimestampMixin, Base):
    """
    Discount codes.
    discount_type: PCT (percentage off) | FIXED (fixed rupee amount off)
    applicable_to: ALL | PACKAGES | SERVICES
    """
    __tablename__ = "promo_codes"

    branch_id           = Column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="RESTRICT"),
                                 nullable=False, index=True)
    code                = Column(String(50), nullable=False, index=True)
    description         = Column(Text)
    discount_type       = Column(String(10), nullable=False)
    discount_value      = Column(Numeric(12, 2), nullable=False)
    min_order_amount    = Column(Numeric(12, 2), default=0)
    max_discount_amount = Column(Numeric(12, 2), nullable=True)
    usage_limit         = Column(Integer, nullable=True)
    usage_count         = Column(Integer, nullable=False, default=0)
    per_patient_limit   = Column(Integer, default=1)
    valid_from          = Column(Date, nullable=True)
    valid_until         = Column(Date, nullable=True)
    is_active           = Column(Boolean, nullable=False, default=True)
    applicable_to       = Column(String(30), default="ALL")

    __table_args__ = (
        UniqueConstraint("branch_id", "code", name="uq_promo_code_branch"),
    )

    branch = relationship("Branch")

    def __repr__(self) -> str:
        return f"<PromoCode {self.code} [{self.discount_type} {self.discount_value}]>"
