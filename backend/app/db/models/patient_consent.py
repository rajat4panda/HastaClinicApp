"""
PatientConsent model — P3-16.

Immutable per-treatment consent record. Paired with migration
``046_patient_consents`` which installs a BEFORE UPDATE/DELETE trigger
that blocks modification of every column except ``pdf_url`` /
``pdf_rendered_at`` / ``pdf_sha256`` (and those may transition from
NULL to a value exactly once).

Design notes
------------
* We store ``body_html`` verbatim at signing time so that edits to the
  consent template tomorrow do not retroactively change what a patient
  signed today. The PDF is rendered from this stored body, not from
  the current template file.
* ``signature_image_url`` is a URL to the uploaded signature image
  (typically a data URL converted to PNG and stored via the storage
  adapter). We never store the raw PNG bytes inside the DB row — they
  live in object storage and the URL is signed on read.
* ``patient_name_at_signing`` is captured separately from
  ``Patient.first_name``/``last_name`` because patients can update their
  profile. The snapshot must show the name as signed.
"""
from __future__ import annotations

import enum
from typing import TYPE_CHECKING, Optional

from sqlalchemy import CHAR, Column, DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, relationship

from .base import Base, UUIDMixin

if TYPE_CHECKING:
    from .branch import Branch
    from .patient import Patient
    from .user import User


class ConsentKind(str, enum.Enum):
    """Values MUST exactly match the ``consent_kind_enum`` Postgres type."""

    GENERAL_INTAKE   = "GENERAL_INTAKE"
    LASER            = "LASER"
    INJECTABLES      = "INJECTABLES"
    CHEMICAL_PEEL    = "CHEMICAL_PEEL"
    SURGICAL         = "SURGICAL"
    DENTAL           = "DENTAL"
    PHOTOGRAPHY      = "PHOTOGRAPHY"
    MINOR_GUARDIAN   = "MINOR_GUARDIAN"
    DATA_PROCESSING  = "DATA_PROCESSING"
    OTHER            = "OTHER"


class PatientConsent(UUIDMixin, Base):
    __tablename__ = "patient_consents"

    # ── Scope ─────────────────────────────────────────────────────────────────
    branch_id = Column(
        UUID(as_uuid=True),
        ForeignKey("branches.id", ondelete="RESTRICT"),
        nullable=False,
    )
    patient_id = Column(
        UUID(as_uuid=True),
        ForeignKey("patients.id", ondelete="RESTRICT"),
        nullable=False,
    )
    appointment_id = Column(
        UUID(as_uuid=True),
        ForeignKey("appointments.id", ondelete="RESTRICT"),
        nullable=True,
    )

    # ── Content ───────────────────────────────────────────────────────────────
    # NOTE: SQLAlchemy String == Postgres TEXT when we use postgres_type; the
    # raw SQL migration uses the custom enum type, so on the ORM side we
    # represent it as a plain String(40) — the trigger and the ENUM constraint
    # do the validation. This keeps us off the SQLAlchemy Enum('...') helper
    # which tries to recreate the type.
    kind = Column(String(40), nullable=False)
    treatment_label = Column(String(200), nullable=False)
    body_html = Column(Text, nullable=False)

    # ── Signing proof ─────────────────────────────────────────────────────────
    signed_by_user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    patient_name_at_signing = Column(String(200), nullable=False)
    signature_image_url     = Column(Text, nullable=False)
    ip_address              = Column(String(45), nullable=True)
    user_agent              = Column(String(500), nullable=True)
    signed_at               = Column(DateTime(timezone=True), nullable=False)

    # ── Rendered PDF (written once by the Celery task) ────────────────────────
    pdf_url         = Column(Text, nullable=True)
    pdf_rendered_at = Column(DateTime(timezone=True), nullable=True)
    pdf_sha256      = Column(CHAR(64), nullable=True)

    # ── Book-keeping ──────────────────────────────────────────────────────────
    created_at = Column(DateTime(timezone=True), nullable=False)

    # ── Relationships ─────────────────────────────────────────────────────────
    branch:  Mapped[Optional["Branch"]]  = relationship("Branch",  lazy="selectin")
    patient: Mapped[Optional["Patient"]] = relationship("Patient", lazy="selectin")
    signed_by: Mapped[Optional["User"]]  = relationship(
        "User", foreign_keys=[signed_by_user_id], lazy="selectin"
    )

    def __repr__(self) -> str:
        return (
            f"<PatientConsent {self.kind} "
            f"patient={self.patient_id} signed_at={self.signed_at!s}>"
        )
