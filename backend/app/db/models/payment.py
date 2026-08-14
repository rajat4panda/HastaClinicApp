"""
Payment models:
  - Payment              — payment header transaction
  - PaymentSplit         — split-tender rows per payment
  - DayEndReconciliation — branch-level daily cash close
"""
import enum

from sqlalchemy import Boolean, Column, Date, Enum, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship

from .base import Base, TimestampMixin, UUIDMixin


class PaymentMode(str, enum.Enum):
    CASH          = "CASH"
    CARD          = "CARD"
    UPI           = "UPI"
    BANK_TRANSFER = "BANK_TRANSFER"
    PACKAGE       = "PACKAGE"
    COMPLIMENTARY = "COMPLIMENTARY"


class PaymentStatus(str, enum.Enum):
    SUCCESS  = "SUCCESS"
    FAILED   = "FAILED"
    PENDING  = "PENDING"
    REFUNDED = "REFUNDED"
    REVERSED = "REVERSED"


class ReconciliationStatus(str, enum.Enum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"
    POST_CLOSE = "POST_CLOSE"


class DayClosureStatus(str, enum.Enum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"


class Payment(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "payments"

    invoice_id          = Column(UUID(as_uuid=True), ForeignKey("invoices.id",  ondelete="RESTRICT"), nullable=False, index=True)
    branch_id           = Column(UUID(as_uuid=True), ForeignKey("branches.id",  ondelete="RESTRICT"), nullable=False, index=True)
    patient_package_id  = Column(UUID(as_uuid=True), ForeignKey("patient_packages.id", ondelete="SET NULL"), nullable=True)
    posted_by_user_id   = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)

    payment_mode     = Column(Enum(PaymentMode, name="payment_mode_enum"), nullable=False)
    status           = Column(Enum(PaymentStatus, name="payment_status_enum"), nullable=False, default=PaymentStatus.SUCCESS)
    amount           = Column(Numeric(14, 2), nullable=False)
    total_amount     = Column(Numeric(14, 2), nullable=False)
    payment_date     = Column(String(20), nullable=False)
    business_date    = Column(Date, nullable=True, index=True)
    receipt_number   = Column(String(100), nullable=True, index=True, unique=True)
    reference_number = Column(String(200))
    payment_reference_summary = Column(String(300))
    gateway_txn_id   = Column(String(200))
    gateway_response = Column(Text)
    notes            = Column(Text)
    is_split_payment = Column(Boolean, nullable=False, default=False)
    reconciliation_status = Column(Enum(ReconciliationStatus, name="payment_reconciliation_status_enum"), nullable=False, default=ReconciliationStatus.OPEN)
    reversed_at      = Column(String(50))
    reversed_reason  = Column(Text)

    invoice = relationship("Invoice", back_populates="payments")
    posted_by = relationship("User", foreign_keys=[posted_by_user_id])
    splits = relationship("PaymentSplit", back_populates="payment", cascade="all, delete-orphan", lazy="selectin")

    def __repr__(self) -> str:
        return f"<Payment {self.payment_mode} ₹{self.total_amount} [{self.status}]>"


class PaymentSplit(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "payment_splits"

    payment_id = Column(UUID(as_uuid=True), ForeignKey("payments.id", ondelete="CASCADE"), nullable=False, index=True)
    payment_mode = Column(Enum(PaymentMode, name="payment_mode_enum"), nullable=False)
    amount = Column(Numeric(14, 2), nullable=False)
    reference_number = Column(String(200))
    gateway_txn_id = Column(String(200))
    remarks = Column(Text)
    metadata_json = Column(JSONB)

    payment = relationship("Payment", back_populates="splits")


class DayEndReconciliation(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "day_end_reconciliations"

    branch_id            = Column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False, index=True)
    confirmed_by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"),  nullable=True)

    reconciliation_date  = Column(Date, nullable=False, index=True)
    closed_business_date = Column(Date, nullable=True)

    total_cash          = Column(Numeric(14, 2), default=0)
    total_card          = Column(Numeric(14, 2), default=0)
    total_upi           = Column(Numeric(14, 2), default=0)
    total_bank_transfer = Column(Numeric(14, 2), default=0)
    total_package       = Column(Numeric(14, 2), default=0)
    total_complimentary = Column(Numeric(14, 2), default=0)
    grand_total         = Column(Numeric(14, 2), default=0)

    invoices_count       = Column(Numeric(8, 0), default=0)
    appointments_count   = Column(Numeric(8, 0), default=0)
    new_patients         = Column(Numeric(8, 0), default=0)
    payments_count       = Column(Integer, default=0)
    receipts_count       = Column(Integer, default=0)
    pending_payments_count = Column(Integer, default=0)
    failed_payments_count  = Column(Integer, default=0)
    exceptions_count     = Column(Integer, default=0)
    variance_amount      = Column(Numeric(14, 2), default=0)
    closure_status       = Column(Enum(DayClosureStatus, name="day_closure_status_enum"), nullable=False, default=DayClosureStatus.CLOSED)
    closure_snapshot_json = Column(JSONB)

    confirmed_at = Column(String(50))
    notes        = Column(Text)

    confirmed_by = relationship("User", foreign_keys=[confirmed_by_user_id])

    def __repr__(self) -> str:
        return f"<DayEnd branch={self.branch_id} date={self.reconciliation_date} total=₹{self.grand_total}>"
