"""Package models for Batch E."""
import enum

from sqlalchemy import Boolean, Column, Date, Enum, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from .base import Base, TimestampMixin, UUIDMixin


class PackageCategory(str, enum.Enum):
    SKIN = "SKIN"
    HAIR = "HAIR"
    DENTAL = "DENTAL"
    AESTHETIC = "AESTHETIC"
    WELLNESS = "WELLNESS"


class PackageStatus(str, enum.Enum):
    ACTIVE = "ACTIVE"
    EXPIRED = "EXPIRED"
    EXHAUSTED = "EXHAUSTED"
    CANCELLED = "CANCELLED"


class Package(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "packages"

    branch_id = Column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False, index=True)
    name = Column(String(300), nullable=False)
    description = Column(Text)
    category = Column(Enum(PackageCategory, name="package_category_enum"), nullable=False)
    total_sessions = Column(Integer, nullable=False, default=1)
    validity_days = Column(Integer, nullable=False, default=365)
    price = Column(Numeric(12, 2), nullable=False)
    gst_rate = Column(Numeric(5, 2), default=18.00)
    is_active = Column(Boolean, nullable=False, default=True)

    items = relationship("PackageItem", back_populates="package", cascade="all, delete-orphan", order_by="PackageItem.sort_order", lazy="selectin")
    entitlements = relationship("PatientPackage", back_populates="package", lazy="dynamic")


class PackageItem(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "package_items"

    package_id = Column(UUID(as_uuid=True), ForeignKey("packages.id", ondelete="CASCADE"), nullable=False, index=True)
    service_name = Column(String(200), nullable=False)
    service_code = Column(String(50))
    sessions_included = Column(Integer, nullable=False, default=1)
    sort_order = Column(Integer, nullable=False, default=1)
    notes = Column(Text)

    package = relationship("Package", back_populates="items")


class PatientPackage(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "patient_packages"

    patient_id = Column(UUID(as_uuid=True), ForeignKey("patients.id", ondelete="CASCADE"), nullable=False, index=True)
    package_id = Column(UUID(as_uuid=True), ForeignKey("packages.id", ondelete="RESTRICT"), nullable=False, index=True)
    branch_id = Column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False)
    invoice_id = Column(UUID(as_uuid=True), ForeignKey("invoices.id", ondelete="SET NULL"), nullable=True)
    purchase_date = Column(Date, nullable=False)
    expiry_date = Column(Date, nullable=False)
    sessions_total = Column(Integer, nullable=False)
    sessions_used = Column(Integer, nullable=False, default=0)
    sessions_remaining = Column(Integer, nullable=False)
    status = Column(Enum(PackageStatus, name="package_status_enum"), nullable=False, default=PackageStatus.ACTIVE)
    notes = Column(Text)

    patient = relationship("Patient", back_populates="packages")
    package = relationship("Package", back_populates="entitlements")
    sessions = relationship("PatientPackageSession", back_populates="patient_package", cascade="all, delete-orphan", order_by="PatientPackageSession.session_number", lazy="selectin")


class PatientPackageSession(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "patient_package_sessions"

    patient_package_id = Column(UUID(as_uuid=True), ForeignKey("patient_packages.id", ondelete="CASCADE"), nullable=False, index=True)
    branch_id = Column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False, index=True)
    session_number = Column(Integer, nullable=False)
    consumed_at = Column(Date, nullable=False)
    consultation_id = Column(UUID(as_uuid=True), ForeignKey("appointments.id", ondelete="SET NULL"), nullable=True)
    service_name = Column(String(200))
    notes = Column(Text)

    patient_package = relationship("PatientPackage", back_populates="sessions")
