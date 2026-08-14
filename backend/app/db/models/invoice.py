"""
Invoice models — Batch C billing bridge.
"""
import enum

from sqlalchemy import Column, DateTime, Enum, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from .base import Base, TimestampMixin, UUIDMixin


class InvoiceStatus(str, enum.Enum):
    DRAFT           = "DRAFT"
    CONFIRMED       = "CONFIRMED"
    PAID            = "PAID"
    PARTIALLY_PAID  = "PARTIALLY_PAID"
    CANCELLED       = "CANCELLED"
    REFUNDED        = "REFUNDED"
    WRITTEN_OFF     = "WRITTEN_OFF"


class ZohoSyncStatus(str, enum.Enum):
    PENDING = "PENDING"
    SYNCED  = "SYNCED"
    FAILED  = "FAILED"
    SKIPPED = "SKIPPED"


class InvoiceItemType(str, enum.Enum):
    SERVICE               = "SERVICE"
    PRODUCT               = "PRODUCT"
    PACKAGE_PURCHASE      = "PACKAGE_PURCHASE"
    PACKAGE_REDEMPTION    = "PACKAGE_REDEMPTION"
    MEMBERSHIP_REDEMPTION = "MEMBERSHIP_REDEMPTION"   # S10-04
    DISCOUNT              = "DISCOUNT"


class Invoice(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "invoices"

    branch_id  = Column(UUID(as_uuid=True), ForeignKey("branches.id",  ondelete="RESTRICT"), nullable=False, index=True)
    patient_id = Column(UUID(as_uuid=True), ForeignKey("patients.id",  ondelete="RESTRICT"), nullable=False, index=True)
    appointment_id = Column(UUID(as_uuid=True), ForeignKey("appointments.id", ondelete="SET NULL"), nullable=True, index=True)
    encounter_id = Column(UUID(as_uuid=True), ForeignKey("appointments.id", ondelete="SET NULL"), nullable=True, index=True)
    treatment_plan_id = Column(UUID(as_uuid=True), ForeignKey("treatment_plans.id", ondelete="SET NULL"), nullable=True, index=True)
    doctor_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)

    invoice_number  = Column(String(50), unique=True, nullable=False, index=True)
    invoice_date    = Column(String(20), nullable=False)
    due_date        = Column(String(20))

    subtotal        = Column(Numeric(14, 2), nullable=False, default=0)
    discount_type   = Column(String(20))
    discount_value  = Column(Numeric(12, 2), default=0)
    discount_amount = Column(Numeric(12, 2), default=0)
    taxable_amount  = Column(Numeric(14, 2), default=0)
    cgst_amount     = Column(Numeric(12, 2), default=0)
    sgst_amount     = Column(Numeric(12, 2), default=0)
    igst_amount     = Column(Numeric(12, 2), default=0)
    total_tax       = Column(Numeric(12, 2), default=0)
    total_amount    = Column(Numeric(14, 2), nullable=False, default=0)
    amount_paid     = Column(Numeric(14, 2), default=0)
    balance_due     = Column(Numeric(14, 2), default=0)

    status         = Column(Enum(InvoiceStatus, name="invoice_status_enum"), nullable=False, default=InvoiceStatus.DRAFT)
    notes          = Column(Text)
    payment_terms  = Column(String(100))
    terms_conditions = Column(Text)
    finalized_at   = Column(DateTime(timezone=True), nullable=True)

    pdf_url           = Column(Text)
    cancelled_reason  = Column(Text)
    cancelled_at      = Column(DateTime(timezone=True), nullable=True)

    zoho_invoice_id   = Column(String(100), index=True)
    zoho_invoice_url  = Column(Text)
    zoho_sync_status  = Column(Enum(ZohoSyncStatus, name="zoho_sync_status_enum"), nullable=False, default=ZohoSyncStatus.PENDING)
    zoho_synced_at    = Column(String(50))
    zoho_error        = Column(Text)

    branch   = relationship("Branch",   back_populates="invoices")
    patient  = relationship("Patient",  back_populates="invoices")
    doctor   = relationship("User", foreign_keys=[doctor_id])
    appointment = relationship("Appointment", foreign_keys=[appointment_id])
    encounter = relationship("Appointment", foreign_keys=[encounter_id])
    treatment_plan = relationship("TreatmentPlan", foreign_keys=[treatment_plan_id])
    items    = relationship("InvoiceItem", back_populates="invoice", cascade="all, delete-orphan")
    payments = relationship("Payment",  back_populates="invoice", lazy="selectin")

    def __repr__(self) -> str:
        return f"<Invoice {self.invoice_number} [{self.status}] ₹{self.total_amount}>"


class InvoiceItem(Base):
    __tablename__ = "invoice_items"

    id             = Column(Integer, primary_key=True, autoincrement=True)
    invoice_id     = Column(UUID(as_uuid=True), ForeignKey("invoices.id",     ondelete="CASCADE"), nullable=False)
    appointment_id = Column(UUID(as_uuid=True), ForeignKey("appointments.id", ondelete="SET NULL"), nullable=True)
    package_id     = Column(UUID(as_uuid=True), ForeignKey("packages.id",     ondelete="SET NULL"), nullable=True)
    treatment_plan_item_id = Column(Integer, nullable=True)

    item_type    = Column(Enum(InvoiceItemType, name="invoice_item_type_enum"), nullable=False, default=InvoiceItemType.SERVICE)
    description  = Column(String(500), nullable=False)
    service_code = Column(String(100))
    hsn_sac      = Column(String(20))
    quantity     = Column(Numeric(10, 2), nullable=False, default=1)
    unit_price   = Column(Numeric(12, 2), nullable=False, default=0)
    discount_pct = Column(Numeric(5, 2), default=0)
    taxable_amt  = Column(Numeric(12, 2), default=0)
    gst_rate     = Column(Numeric(5, 2), default=0)
    cgst_rate    = Column(Numeric(5, 2), default=0)
    sgst_rate    = Column(Numeric(5, 2), default=0)
    cgst_amount  = Column(Numeric(10, 2), default=0)
    sgst_amount  = Column(Numeric(10, 2), default=0)
    igst_amount  = Column(Numeric(10, 2), default=0)
    total_amount = Column(Numeric(12, 2), nullable=False, default=0)

    # S10-04 — soft link to membership_redemptions when this line was
    # covered by a membership entitlement. NOT a hard FK because the
    # redemption row may be archived later without invalidating the
    # invoice. Nullable: only set on MEMBERSHIP_REDEMPTION-typed lines.
    membership_redemption_id = Column(UUID(as_uuid=True), nullable=True)

    invoice     = relationship("Invoice", back_populates="items")
    appointment = relationship("Appointment", back_populates="invoice_items")
