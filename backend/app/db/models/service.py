"""
Services catalog ORM models — Step C2.
ServiceCategory and Service are branch-scoped and publicly browsable.

P2-04: deposit_type, deposit_value, deposit_forfeiture_pct added to Service
       to match migration 035_deposit_policy_fields.
"""
import enum

from sqlalchemy import Boolean, Column, Enum, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.db.models.base import Base, TimestampMixin, UUIDMixin


class DepositType(str, enum.Enum):
    """
    How the deposit amount is calculated for a service.

    NONE    — no deposit required; booking is confirmed immediately.
    FIXED   — deposit_value is a fixed rupee amount (e.g. ₹500).
    PERCENT — deposit_value is a % of the service price (e.g. 25.00 → 25%).
    """
    NONE    = "NONE"
    FIXED   = "FIXED"
    PERCENT = "PERCENT"


class ServiceCategory(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "service_categories"

    branch_id   = Column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False, index=True)
    name        = Column(String(100), nullable=False)
    description = Column(Text,        nullable=True)
    icon_url    = Column(Text,        nullable=True)
    sort_order  = Column(Integer,     nullable=False, default=0)
    is_active   = Column(Boolean,     nullable=False, default=True)

    services = relationship(
        "Service",
        back_populates="category",
        lazy="selectin",
        primaryjoin="and_(ServiceCategory.id == Service.category_id, Service.is_active == True)",
        order_by="Service.sort_order",
    )


class Service(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "services"

    branch_id          = Column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False, index=True)
    category_id        = Column(UUID(as_uuid=True), ForeignKey("service_categories.id", ondelete="SET NULL"), nullable=True, index=True)
    name               = Column(String(200), nullable=False)
    description        = Column(Text,        nullable=True)
    short_description  = Column(String(300), nullable=True)
    price              = Column(Numeric(12, 2), nullable=False)
    duration_minutes   = Column(Integer,     nullable=False, default=60)
    gst_rate           = Column(Numeric(5, 2),  nullable=False, default=18.00)
    eligibility_notes  = Column(Text,        nullable=True)
    contraindications  = Column(Text,        nullable=True)
    preparation_notes  = Column(Text,        nullable=True)
    aftercare_notes    = Column(Text,        nullable=True)
    image_url          = Column(Text,        nullable=True)
    sort_order         = Column(Integer,     nullable=False, default=0)
    is_active          = Column(Boolean,     nullable=False, default=True)
    is_bookable_online = Column(Boolean,     nullable=False, default=True)

    # ── Deposit policy (P2-04 / migration 035) ────────────────────────────────
    deposit_type = Column(
        Enum(DepositType, name="service_deposit_type", create_type=False),
        nullable=False,
        server_default="NONE",
    )
    deposit_value = Column(
        Numeric(12, 2),
        nullable=False,
        server_default="0",
    )
    # Nullable — falls back to Branch.deposit_forfeiture_pct when NULL.
    deposit_forfeiture_pct = Column(
        Numeric(5, 2),
        nullable=True,
    )

    category = relationship("ServiceCategory", back_populates="services", lazy="selectin")
    # S19 (P5-04b) — treatment kit: items consumed when this service completes.
    consumables = relationship(
        "ServiceConsumable",
        back_populates="service",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
