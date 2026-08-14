"""
Clinical module models — Step 8 update.

Changes to ClinicalNote:
  - body_map_annotations JSONB  — annotated body diagram zones
  - follow_up_date       Date   — concrete follow-up date for Celery queries
"""
import enum

from sqlalchemy import Column, Date, DateTime, Enum, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship

from .base import Base, TimestampMixin, UUIDMixin


# ─── SOAP Clinical Note ────────────────────────────────────────────────────────

class ClinicalNote(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "clinical_notes"

    appointment_id = Column(UUID(as_uuid=True), ForeignKey("appointments.id", ondelete="CASCADE"),
                            nullable=False, unique=True)
    patient_id     = Column(UUID(as_uuid=True), ForeignKey("patients.id",     ondelete="CASCADE"),
                            nullable=False, index=True)
    doctor_id      = Column(UUID(as_uuid=True), ForeignKey("users.id",        ondelete="SET NULL"),
                            nullable=True)

    # SOAP
    subjective = Column(Text)
    objective  = Column(Text)
    assessment = Column(Text)
    plan       = Column(Text)

    # Photos — list of relative paths: "clinical/{branch_id}/{encounter_id}/before_{name}"
    before_photos = Column(JSONB, nullable=False, server_default="'[]'::jsonb")
    after_photos  = Column(JSONB, nullable=False, server_default="'[]'::jsonb")

    # Step 8 additions
    body_map_annotations = Column(JSONB, nullable=True, server_default="'[]'::jsonb")
    follow_up_date       = Column(Date, nullable=True, index=True)

    # Existing — prescription field holds vitals JSON (legacy; keep untouched)
    prescription   = Column(Text)
    follow_up_days = Column(Integer)

    appointment = relationship("Appointment", back_populates="clinical_note")
    patient     = relationship("Patient",     back_populates="clinical_notes")
    doctor      = relationship("User",        back_populates="clinical_notes")


# ─── Treatment Plan ────────────────────────────────────────────────────────────

class TreatmentPlanStatus(str, enum.Enum):
    DRAFT     = "DRAFT"
    ACTIVE    = "ACTIVE"
    COMPLETED = "COMPLETED"
    ON_HOLD   = "ON_HOLD"
    CANCELLED = "CANCELLED"


class TreatmentPlan(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "treatment_plans"

    patient_id   = Column(UUID(as_uuid=True), ForeignKey("patients.id",      ondelete="CASCADE"),  nullable=False, index=True)
    doctor_id    = Column(UUID(as_uuid=True), ForeignKey("users.id",         ondelete="SET NULL"),  nullable=True)
    branch_id    = Column(UUID(as_uuid=True), ForeignKey("branches.id",      ondelete="RESTRICT"),  nullable=False)
    encounter_id = Column(UUID(as_uuid=True), ForeignKey("appointments.id",  ondelete="SET NULL"),  nullable=True, index=True)

    title              = Column(String(300), nullable=False)
    description        = Column(Text)
    department         = Column(String(100))
    status             = Column(Enum(TreatmentPlanStatus, name="treatment_plan_status_enum"),
                                nullable=False, default=TreatmentPlanStatus.DRAFT)
    total_sessions     = Column(Integer, default=1)
    completed_sessions = Column(Integer, default=0)

    patient  = relationship("Patient",   backref="treatment_plans")
    doctor   = relationship("User",      foreign_keys=[doctor_id])
    encounter = relationship("Appointment", foreign_keys=[encounter_id])
    items    = relationship("TreatmentPlanItem", back_populates="plan",
                            cascade="all, delete-orphan")


class TreatmentPlanItem(Base):
    __tablename__ = "treatment_plan_items"

    id           = Column(Integer, primary_key=True, autoincrement=True)
    plan_id      = Column(UUID(as_uuid=True), ForeignKey("treatment_plans.id", ondelete="CASCADE"), nullable=False)
    service_name = Column(String(300), nullable=False)
    service_code = Column(String(100))
    quantity     = Column(Integer, default=1)
    unit_price   = Column(Numeric(12, 2), nullable=False, default=0)
    discount_pct = Column(Numeric(5, 2),  nullable=False, default=0)
    status       = Column(String(30), nullable=False, default="PENDING")
    session_number = Column(Integer)
    notes        = Column(Text)

    plan = relationship("TreatmentPlan", back_populates="items")


# ─── Dental Sittings ──────────────────────────────────────────────────────────

class DentalSitting(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "dental_sittings"

    patient_id        = Column(UUID(as_uuid=True), ForeignKey("patients.id",      ondelete="CASCADE"),  nullable=False, index=True)
    appointment_id    = Column(UUID(as_uuid=True), ForeignKey("appointments.id",  ondelete="SET NULL"),  nullable=True)
    treatment_plan_id = Column(UUID(as_uuid=True), ForeignKey("treatment_plans.id", ondelete="SET NULL"), nullable=True, index=True)
    doctor_id         = Column(UUID(as_uuid=True), ForeignKey("users.id",         ondelete="SET NULL"),  nullable=True)
    branch_id         = Column(UUID(as_uuid=True), ForeignKey("branches.id",      ondelete="RESTRICT"),  nullable=False)

    sitting_number     = Column(Integer, nullable=False, default=1)
    sitting_date       = Column(Date)
    duration_mins      = Column(Integer, nullable=False, default=30)
    status             = Column(String(30), nullable=False, default="SCHEDULED")
    chief_complaint    = Column(Text)
    tooth_numbers      = Column(JSONB, default=list)
    procedure          = Column(String(300))
    material_used      = Column(String(200))
    clinical_notes     = Column(Text)
    next_sitting_notes = Column(Text)
    x_ray_urls         = Column(JSONB, default=list)

    patient     = relationship("Patient",      back_populates="dental_sittings")
    appointment = relationship("Appointment",  back_populates="dental_sittings")
    doctor      = relationship("User",         foreign_keys=[doctor_id])
    plan        = relationship("TreatmentPlan", backref="dental_sittings")
    items       = relationship("DentalSittingItem", back_populates="sitting",
                               cascade="all, delete-orphan")


class DentalSittingItem(Base):
    __tablename__ = "dental_sitting_items"

    id             = Column(Integer, primary_key=True, autoincrement=True)
    sitting_id     = Column(UUID(as_uuid=True), ForeignKey("dental_sittings.id", ondelete="CASCADE"), nullable=False, index=True)
    tooth_number   = Column(String(20))
    quadrant       = Column(String(20))
    surface        = Column(String(20))
    procedure_name = Column(String(300), nullable=False)
    procedure_code = Column(String(100))
    status         = Column(String(30), nullable=False, default="PENDING")
    notes          = Column(Text)
    amount         = Column(Numeric(12, 2), nullable=False, default=0)

    sitting = relationship("DentalSitting", back_populates="items")
