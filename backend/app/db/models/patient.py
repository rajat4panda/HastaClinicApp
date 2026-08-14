"""
Patient SQLAlchemy model — HASTA platform.

Maps to the `patients` table created in migration 003_create_patients.py.
"""
from __future__ import annotations

import enum
from typing import TYPE_CHECKING, Optional

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, relationship

from .base import Base, TimestampMixin, UUIDMixin
from app.db.types import EncryptedJSON, EncryptedString

if TYPE_CHECKING:
    from .branch import Branch
    from .user import User


class Gender(str, enum.Enum):
    MALE = "MALE"
    FEMALE = "FEMALE"
    OTHER = "OTHER"
    PREFER_NOT_TO_SAY = "PREFER_NOT_TO_SAY"


class Patient(UUIDMixin, TimestampMixin, Base):
    """
    Core patient record.

    Branch-scoped — every query MUST filter by branch_id unless the caller
    is a SUPER_ADMIN performing a cross-branch lookup.

    medical_history shape (JSONB):
    {
      "allergies": ["penicillin", ...],
      "conditions": ["hypertension", ...],
      "medications": ["metformin 500mg", ...],
      "surgical_history": ["appendectomy 2010", ...],
      "notes": "free text"
    }
    """

    __tablename__ = "patients"

    # ── Branch scope ──────────────────────────────────────────────────────────
    branch_id = Column(
        UUID(as_uuid=True),
        ForeignKey("branches.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    # ── Identity ──────────────────────────────────────────────────────────────
    hac_code = Column(String(20), unique=True, nullable=False, index=True)
    first_name = Column(String(100), nullable=False)
    last_name = Column(String(100), nullable=False)
    dob = Column(Date, nullable=True)
    gender = Column(String(20), nullable=True)  # Gender enum value

    # ── Contact ───────────────────────────────────────────────────────────────
    phone = Column(String(20), nullable=False, index=True)
    email = Column(String(255), nullable=True, index=True)
    # Encrypted at rest (S2.5) — see app/db/types.py.
    address = Column(EncryptedString, nullable=True)

    # ── Medical ───────────────────────────────────────────────────────────────
    # Encrypted at rest (S2.5). Reads/writes go through EncryptedJSON, which
    # JSON-serializes the dict, encrypts the result, and stores ciphertext as
    # a JSON scalar string inside the JSONB column.
    medical_history = Column(
        EncryptedJSON,
        nullable=False,
        server_default='{"allergies":[],"conditions":[],"medications":[],"surgical_history":[],"notes":""}',
    )

    # ── Consent ───────────────────────────────────────────────────────────────
    consent_signed_at = Column(DateTime(timezone=True), nullable=True)
    consent_signature_url = Column(EncryptedString, nullable=True)  # S3 / object-store URL

    # ── Marketing comms opt-out (S15.7 + S16) ─────────────────────────────────
    # When true, the recommendation WhatsApp handler skips this patient even
    # if a HIGH-confidence rec is generated. Defaults to false (opted in)
    # for existing patients per migration 070.
    marketing_whatsapp_opted_out = Column(
        Boolean, nullable=False, default=False, server_default="false",
    )
    # S16 — separate flag for marketing email. Per migration 071.
    # Decoupled from WhatsApp because patients commonly want one channel
    # but not the other.
    marketing_email_opted_out = Column(
        Boolean, nullable=False, default=False, server_default="false",
    )
    # S16 — separate flag for marketing SMS. Used both for direct SMS
    # campaigns and to gate the WhatsApp → SMS fallback (if WABA send
    # fails and SMS-opt-out is true, we don't retry via SMS).
    marketing_sms_opted_out = Column(
        Boolean, nullable=False, default=False, server_default="false",
    )

    # ── Status ────────────────────────────────────────────────────────────────
    is_active = Column(Boolean, nullable=False, default=True, server_default="true")

    # ── Referrals (S9-11) ────────────────────────────────────────────────────
    # 6-char unique code each patient can share. Minted lazily — column is
    # nullable, the service mints on first request.
    referral_code    = Column(String(6), nullable=True, unique=False)
    # Code of whoever referred this patient (if anyone). Not an FK — we
    # resolve to the referrer's patient_id only at credit time, so a
    # referrer being later soft-deleted doesn't void historical credit.
    referred_by_code = Column(String(6), nullable=True)

    # ── Audit ─────────────────────────────────────────────────────────────────
    created_by = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    # ── Relationships ─────────────────────────────────────────────────────────
    branch: Mapped[Optional["Branch"]] = relationship("Branch", back_populates="patients", lazy="selectin")
    creator: Mapped[Optional["User"]]  = relationship("User", foreign_keys=[created_by], lazy="selectin")
    appointments    = relationship("Appointment",   back_populates="patient", lazy="dynamic")
    clinical_notes  = relationship("ClinicalNote",  back_populates="patient", lazy="dynamic")
    dental_sittings = relationship("DentalSitting", back_populates="patient", lazy="dynamic")
    packages        = relationship("PatientPackage", back_populates="patient", lazy="dynamic")
    invoices        = relationship("Invoice",        back_populates="patient", lazy="dynamic")

    # ── Convenience ───────────────────────────────────────────────────────────
    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"

    def __repr__(self) -> str:
        return f"<Patient {self.hac_code} — {self.full_name}>"
