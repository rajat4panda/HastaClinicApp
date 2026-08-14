"""Branch model — represents a clinic branch/location.

P2-04: deposit_forfeiture_pct added to match migration 035_deposit_policy_fields.
"""
from sqlalchemy import Boolean, Column, Numeric, String, Text
from sqlalchemy.orm import relationship

from .base import Base, TimestampMixin, UUIDMixin


class Branch(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "branches"

    name      = Column(String(200), nullable=False)
    code      = Column(String(20),  unique=True, nullable=False)
    address   = Column(Text)
    city      = Column(String(100))
    state     = Column(String(100))
    pincode   = Column(String(10))
    phone     = Column(String(20))
    email     = Column(String(200))
    gstin     = Column(String(20))
    is_active = Column(Boolean, nullable=False, default=True)

    # ── Deposit forfeiture default (P2-04 / migration 035) ────────────────────
    # Percentage of a deposit that is KEPT on a no-show.
    # Remainder is credited to the patient wallet.
    # Service-level deposit_forfeiture_pct overrides this when set.
    deposit_forfeiture_pct = Column(
        Numeric(5, 2),
        nullable=False,
        server_default="50.00",
    )

    # ── Recommendation WhatsApp dispatch toggle (S15.7) ───────────────────────
    # When false, the recommendation WhatsApp handler skips every patient in
    # this branch, even for HIGH-confidence recs. Default true.
    rec_whatsapp_enabled = Column(
        Boolean, nullable=False, default=True, server_default="true",
    )

    # ── Marketing automation engine toggle (S16) ──────────────────────────────
    # When false, NO marketing campaigns dispatch from this branch — Beat
    # ticks skip enrollments belonging to disabled branches, and event-driven
    # enrollers refuse to create new enrollments. Default true; existing
    # branches pick it up via migration 071's server default.
    marketing_campaigns_enabled = Column(
        Boolean, nullable=False, default=True, server_default="true",
    )

    # Relationships
    users           = relationship("User",        back_populates="branch",    lazy="dynamic")
    patients        = relationship("Patient",     back_populates="branch",    lazy="dynamic")
    appointments    = relationship("Appointment", back_populates="branch",    lazy="dynamic")
    invoices        = relationship("Invoice",     back_populates="branch",    lazy="dynamic")
    rooms           = relationship("Room",        back_populates="branch",    lazy="dynamic")
    equipment_items = relationship("Equipment",   back_populates="branch",    lazy="dynamic")

    def __repr__(self) -> str:
        return f"<Branch {self.code} — {self.name}>"
