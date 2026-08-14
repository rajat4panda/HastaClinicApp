"""
PaymentIntent model — P2-01 / P2-02.

Upstream lifecycle object for a payment gateway order. Distinct from Payment:
Payment is the post-capture ledger row; PaymentIntent tracks the gateway
handshake itself. See migration 036 for the full rationale.
"""
import enum

from sqlalchemy import (
    BigInteger, Boolean, Column, DateTime, Enum, ForeignKey,
    Numeric, SmallInteger, String, Text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship

from .base import Base, TimestampMixin, UUIDMixin


class PaymentIntentStatus(str, enum.Enum):
    PENDING  = "PENDING"
    CAPTURED = "CAPTURED"
    FAILED   = "FAILED"
    REFUNDED = "REFUNDED"


class PaymentIntentPurpose(str, enum.Enum):
    APPOINTMENT_DEPOSIT    = "APPOINTMENT_DEPOSIT"
    INVOICE_CHECKOUT       = "INVOICE_CHECKOUT"
    QUOTE_DEPOSIT          = "QUOTE_DEPOSIT"          # S8 — partial pay on accept
    QUOTE_FULL             = "QUOTE_FULL"             # S8 — pay full on accept
    MEMBERSHIP_SUBSCRIPTION = "MEMBERSHIP_SUBSCRIPTION"  # S9-06 — pay for membership


class PaymentGatewayProvider(str, enum.Enum):
    RAZORPAY = "RAZORPAY"


# Valid status transitions. Anything not in this dict is rejected by the
# service layer. See services/payment_intent_service.py.
VALID_TRANSITIONS: dict[PaymentIntentStatus, set[PaymentIntentStatus]] = {
    PaymentIntentStatus.PENDING:  {PaymentIntentStatus.CAPTURED,
                                   PaymentIntentStatus.FAILED},
    PaymentIntentStatus.CAPTURED: {PaymentIntentStatus.REFUNDED},
    PaymentIntentStatus.FAILED:   set(),   # terminal
    PaymentIntentStatus.REFUNDED: set(),   # terminal
}


class PaymentIntent(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "payment_intents"

    # ── Scope ──────────────────────────────────────────────────────────────
    branch_id = Column(
        UUID(as_uuid=True),
        ForeignKey("branches.id", ondelete="RESTRICT"),
        nullable=False, index=True,
    )

    # ── What this intent is for (CHECK constraint enforces XOR in DB) ──────
    purpose = Column(
        Enum(PaymentIntentPurpose, name="payment_intent_purpose",
             create_type=False),
        nullable=False,
    )
    appointment_id = Column(
        UUID(as_uuid=True),
        ForeignKey("appointments.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    invoice_id = Column(
        UUID(as_uuid=True),
        ForeignKey("invoices.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    # S8: PaymentIntent can target a Quote (deposit or full payment on
    # the public accept page). The purpose enum determines which scope
    # applies. The CHECK constraint enforcing XOR among
    # appointment_id / invoice_id / quote_id was relaxed in migration
    # 060 — see migration for rationale.
    quote_id = Column(
        UUID(as_uuid=True),
        ForeignKey("quotes.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    # ── Who ────────────────────────────────────────────────────────────────
    customer_id = Column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    patient_id = Column(
        UUID(as_uuid=True),
        ForeignKey("patients.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )

    # ── Money ──────────────────────────────────────────────────────────────
    amount       = Column(Numeric(14, 2), nullable=False)
    amount_paise = Column(BigInteger,     nullable=False)
    currency     = Column(String(3),      nullable=False, default="INR")

    # ── Gateway handshake ──────────────────────────────────────────────────
    gateway = Column(
        Enum(PaymentGatewayProvider, name="payment_gateway_provider",
             create_type=False),
        nullable=False, default=PaymentGatewayProvider.RAZORPAY,
    )
    gateway_order_id   = Column(String(100), nullable=True, unique=True, index=True)
    gateway_payment_id = Column(String(100), nullable=True, index=True)
    gateway_signature  = Column(String(200), nullable=True)
    receipt            = Column(String(80),  nullable=True)

    # ── State ──────────────────────────────────────────────────────────────
    status = Column(
        Enum(PaymentIntentStatus, name="payment_intent_status",
             create_type=False),
        nullable=False, default=PaymentIntentStatus.PENDING, index=True,
    )
    captured_at    = Column(DateTime(timezone=True), nullable=True)
    failed_at      = Column(DateTime(timezone=True), nullable=True)
    failure_code   = Column(String(100), nullable=True)
    failure_reason = Column(Text, nullable=True)

    gateway_metadata = Column(JSONB, nullable=True)

    # ── Idempotency ────────────────────────────────────────────────────────
    idempotency_key = Column(String(100), nullable=True, unique=True, index=True)

    # ── EMI (S8) ───────────────────────────────────────────────────────────
    # is_emi flips true when the customer pays via Razorpay Affordability
    # (cards-with-EMI or BNPL providers). emi_tenure_months + monthly_amount
    # are captured at order-creation time so the receipt + receipt email
    # carry the correct schedule. emi_provider_plan_id is the plan
    # identifier returned by Affordability's /payment_methods endpoint —
    # we persist it for the EMI-aging report (S9+).
    is_emi               = Column(Boolean,     nullable=False, server_default="false")
    emi_tenure_months    = Column(SmallInteger, nullable=True)
    emi_monthly_amount   = Column(Numeric(12, 2), nullable=True)
    emi_provider_plan_id = Column(String(100), nullable=True)

    # ── Relationships (loaded on demand) ───────────────────────────────────
    appointment = relationship("Appointment", foreign_keys=[appointment_id])
    invoice     = relationship("Invoice",     foreign_keys=[invoice_id])
    quote       = relationship("Quote",       foreign_keys=[quote_id])
    patient     = relationship("Patient",     foreign_keys=[patient_id])

    def __repr__(self) -> str:
        return (
            f"<PaymentIntent {self.id} {self.purpose} "
            f"₹{self.amount} [{self.status}]>"
        )
