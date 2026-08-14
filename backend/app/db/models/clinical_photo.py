"""
ClinicalPhoto model — P3-02 Turn 1.

Replaces the two JSONB string-arrays (``clinical_notes.before_photos`` and
``clinical_notes.after_photos``) with a proper entity so we can:

* attach metadata we could not carry on a string — size, original
  filename, who uploaded, when, SHA-256, watermark state;
* back a watermark worker whose state machine (``pending`` →
  ``completed`` / ``failed`` / ``skipped``) cannot live in a JSONB
  array of URLs;
* migrate from local disk to S3 without mass-editing JSONB values —
  the column values here are storage keys, not disk paths, and the
  ``storage_backend`` snapshot tells us where to find each file even
  during the migration period when some rows are local and some are S3.

The JSONB columns on ``clinical_notes`` stay put this turn. Turn 2
refactors ``ClinicalService.upload_photo`` to dual-write (table + JSONB)
so reads stay consistent during rollout. A later migration drops the
JSONB arrays once the table is the source of truth.

See ``alembic/versions/047_clinical_photos_table.py`` for the DDL and
the backfill that seeds this table from existing JSONB data.
"""
from __future__ import annotations

import enum
from typing import TYPE_CHECKING, Optional

from sqlalchemy import (
    BigInteger,
    CHAR,
    Column,
    DateTime,
    ForeignKey,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, relationship

from .base import Base, TimestampMixin, UUIDMixin

if TYPE_CHECKING:
    from .appointment import Appointment
    from .branch import Branch
    from .clinical import ClinicalNote
    from .patient import Patient
    from .user import User


class PhotoType(str, enum.Enum):
    """Matches ``clinical_photo_type_enum`` in migration 047.

    BEFORE/AFTER are the primary pair used in treatment comparisons.
    DURING captures intra-procedure photos (sterile field, batch labels).
    REFERENCE is for non-comparative clinical reference photos (body maps,
    allergy sites, markup photos).
    """

    BEFORE    = "BEFORE"
    AFTER     = "AFTER"
    DURING    = "DURING"
    REFERENCE = "REFERENCE"


class WatermarkStatus(str, enum.Enum):
    """State machine for the watermark Celery task (Turn 2).

    PENDING   — file uploaded, watermark task enqueued, not yet run
    COMPLETED — watermark task succeeded, watermark_key is populated
    FAILED    — watermark task exhausted its retries (sweep will retry)
    SKIPPED   — backfilled photos without a watermark pipeline; never
                attempted. Distinct from FAILED so the sweep ignores
                them and Ops can tell "never tried" from "tried and gave up".
    """

    PENDING   = "PENDING"
    COMPLETED = "COMPLETED"
    FAILED    = "FAILED"
    SKIPPED   = "SKIPPED"


class StorageBackendName(str, enum.Enum):
    """Snapshot of where the file physically lives.

    Recorded on the row so a row written when STORAGE_BACKEND=local can
    still be read correctly after an ops-level migration to S3. Without
    this column, flipping the config would strand every existing row.
    """

    LOCAL = "LOCAL"
    S3    = "S3"


class ClinicalPhoto(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "clinical_photos"

    # ── Scope ─────────────────────────────────────────────────────────────────
    branch_id = Column(
        UUID(as_uuid=True),
        ForeignKey("branches.id", ondelete="RESTRICT"),
        nullable=False,
    )

    # ``encounter_id`` is the appointment the photo was taken at — that's how
    # the rest of the clinical module already uses the word.
    encounter_id = Column(
        UUID(as_uuid=True),
        ForeignKey("appointments.id", ondelete="CASCADE"),
        nullable=False,
    )

    # Denormalised for patient-timeline queries. CASCADE on patient delete
    # is acceptable — deleting a patient already cascades to appointments
    # (which cascade to here via encounter_id).
    patient_id = Column(
        UUID(as_uuid=True),
        ForeignKey("patients.id", ondelete="CASCADE"),
        nullable=False,
    )

    # Optional link to the SOAP note this photo is attached to. Nullable
    # because a photo can exist before the note is written.
    clinical_note_id = Column(
        UUID(as_uuid=True),
        ForeignKey("clinical_notes.id", ondelete="SET NULL"),
        nullable=True,
    )

    # ── Classification ────────────────────────────────────────────────────────
    # Enum type created as Postgres ENUM in migration 047; ORM-side we use a
    # plain String to avoid SQLAlchemy trying to re-create the type. The DB
    # constraint does the validation.
    photo_type = Column(String(20), nullable=False)

    # ── Storage ───────────────────────────────────────────────────────────────
    # ``storage_key`` is the adapter-agnostic key — e.g.
    # ``clinical/<branch>/<encounter>/<uuid>.png``. The adapter knows how to
    # turn this into a disk path or an S3 object key.
    storage_key     = Column(Text,        nullable=False)
    storage_backend = Column(String(10),  nullable=False)

    # ── File metadata ─────────────────────────────────────────────────────────
    content_type      = Column(String(100), nullable=False)
    size_bytes        = Column(BigInteger, nullable=True)  # nullable — backfill cannot measure
    original_filename = Column(String(255), nullable=True)
    sha256            = Column(CHAR(64),    nullable=True) # populated on upload (Turn 2)

    # ── Watermark state (Turn 2 populates; Turn 1 seeds backfill with SKIPPED) ─
    watermark_status = Column(String(20), nullable=False)
    watermark_key    = Column(Text, nullable=True)   # non-null iff status=COMPLETED
    watermark_error  = Column(Text, nullable=True)   # failure reason, for Ops

    # ── Audit ─────────────────────────────────────────────────────────────────
    uploaded_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    uploaded_at = Column(DateTime(timezone=True), nullable=False)
    deleted_at  = Column(DateTime(timezone=True), nullable=True)  # soft delete

    # ── Relationships (all selectin, all optional to tolerate partial loads) ──
    branch:      Mapped[Optional["Branch"]]       = relationship("Branch",       lazy="selectin")
    patient:     Mapped[Optional["Patient"]]      = relationship("Patient",      lazy="selectin")
    encounter:   Mapped[Optional["Appointment"]]  = relationship("Appointment",  lazy="selectin")
    note:        Mapped[Optional["ClinicalNote"]] = relationship("ClinicalNote", lazy="selectin")
    uploaded_by: Mapped[Optional["User"]]         = relationship(
        "User", foreign_keys=[uploaded_by_id], lazy="selectin",
    )

    def __repr__(self) -> str:
        return (
            f"<ClinicalPhoto {self.photo_type} "
            f"encounter={self.encounter_id} key={self.storage_key!r}>"
        )
