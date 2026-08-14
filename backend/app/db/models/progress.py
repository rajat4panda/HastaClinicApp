"""
Clinical progress tracking models — S11-01.

Three tables that solve HCOS §10:

  ProgressMeasurement   one row per measurement event
  MeasurementGoal       open goal anchor (one per patient at a time)
  ProgressAlert         outbox of detected conditions (plateau, no-change, ...)

Why measurements are NOT on ClinicalNote
----------------------------------------
SOAP notes are encounter-scoped — they belong to *one* appointment.
Body measurements are longitudinal — a patient's weight on session 3 is
independent of any single SOAP note. The two get analysed and queried
on different time scales, so we keep the tables separate.

The progress timeline read path joins:
  progress_measurements        (weight, BMI, tape)
+ clinical_photos              (before / after URLs — already exists)
+ measurement_goals            (target overlay)
+ appointments                 (adherence: scheduled vs attended)

into a single ProgressTimelineResponse in the service layer.

Why BMI is not a column
-----------------------
BMI is computed: weight_kg / (height_cm/100)^2. Storing it as a column
creates a denormalised field that lies whenever someone updates weight
without recomputing BMI. The schema returns BMI as a computed field;
the column doesn't exist.

Why goals use JSONB instead of typed columns
--------------------------------------------
A "lose 6kg" goal and a "waist 28 inches" goal must share a row shape
without us adding nullable columns for every conceivable target. The
service layer reads only the keys present in ``target_jsonb`` when
computing achievement, so adding a new target type ("body fat 22%")
needs no migration.
"""
from __future__ import annotations

import enum

from sqlalchemy import (
    Column, Date, DateTime, Enum, ForeignKey, Index, Numeric, String, Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship

from .base import Base, TimestampMixin, UUIDMixin


# ─── Enums (mirror the Postgres enums; create_type=False because the
#           migration created them already) ───────────────────────────────────

class MeasurementSource(str, enum.Enum):
    STAFF_ENTRY   = "STAFF_ENTRY"
    CUSTOMER_APP  = "CUSTOMER_APP"
    DEVICE_IMPORT = "DEVICE_IMPORT"
    BULK_IMPORT   = "BULK_IMPORT"


class MeasurementGoalStatus(str, enum.Enum):
    ACTIVE    = "ACTIVE"
    ACHIEVED  = "ACHIEVED"
    ABANDONED = "ABANDONED"
    EXPIRED   = "EXPIRED"


class ProgressAlertType(str, enum.Enum):
    NO_CHANGE     = "NO_CHANGE"
    PLATEAU       = "PLATEAU"
    GOAL_ACHIEVED = "GOAL_ACHIEVED"
    ADHERENCE_LOW = "ADHERENCE_LOW"
    RAPID_LOSS    = "RAPID_LOSS"


class ProgressAlertStatus(str, enum.Enum):
    OPEN         = "OPEN"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    DISMISSED    = "DISMISSED"
    RESOLVED     = "RESOLVED"


# ─── ProgressMeasurement ────────────────────────────────────────────────────

class ProgressMeasurement(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "progress_measurements"
    __table_args__ = (
        UniqueConstraint(
            "patient_id", "measured_on", "source",
            name="uq_progress_measurement_patient_day_source",
        ),
        Index("ix_progress_measurements_patient_measured", "patient_id", "measured_on"),
        Index("ix_progress_measurements_branch_measured",  "branch_id",  "measured_on"),
    )

    patient_id = Column(
        UUID(as_uuid=True),
        ForeignKey("patients.id", ondelete="CASCADE"),
        nullable=False,
    )
    branch_id = Column(
        UUID(as_uuid=True),
        ForeignKey("branches.id", ondelete="RESTRICT"),
        nullable=False,
    )
    appointment_id = Column(
        UUID(as_uuid=True),
        ForeignKey("appointments.id", ondelete="SET NULL"),
        nullable=True,
    )

    measured_on = Column(Date, nullable=False)

    weight_kg    = Column(Numeric(5, 2), nullable=True)
    height_cm    = Column(Numeric(5, 2), nullable=True)
    body_fat_pct = Column(Numeric(4, 2), nullable=True)

    measurements_jsonb = Column(JSONB, nullable=False, server_default="'{}'::jsonb")

    source = Column(
        Enum(MeasurementSource, name="measurement_source", create_type=False),
        nullable=False,
    )
    recorded_by = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    note = Column(Text, nullable=True)

    patient     = relationship("Patient",     foreign_keys=[patient_id])
    appointment = relationship("Appointment", foreign_keys=[appointment_id])
    recorder    = relationship("User",        foreign_keys=[recorded_by])


# ─── MeasurementGoal ────────────────────────────────────────────────────────

class MeasurementGoal(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "measurement_goals"
    __table_args__ = (
        Index("ix_measurement_goals_branch_status", "branch_id", "status"),
        # The "one ACTIVE per patient" partial unique index is created in
        # the migration; SQLAlchemy can't express partial indexes
        # declaratively across all dialects, so it lives in raw SQL.
    )

    patient_id = Column(
        UUID(as_uuid=True),
        ForeignKey("patients.id", ondelete="CASCADE"),
        nullable=False,
    )
    branch_id = Column(
        UUID(as_uuid=True),
        ForeignKey("branches.id", ondelete="RESTRICT"),
        nullable=False,
    )

    start_date  = Column(Date, nullable=False)
    target_date = Column(Date, nullable=False)

    target_jsonb   = Column(JSONB, nullable=False)
    baseline_jsonb = Column(JSONB, nullable=False, server_default="'{}'::jsonb")

    description = Column(Text, nullable=True)

    status = Column(
        Enum(MeasurementGoalStatus, name="measurement_goal_status", create_type=False),
        nullable=False,
        default=MeasurementGoalStatus.ACTIVE,
        server_default=MeasurementGoalStatus.ACTIVE.value,
    )
    closed_at     = Column(DateTime(timezone=True), nullable=True)
    closed_reason = Column(Text, nullable=True)

    created_by = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    patient = relationship("Patient", foreign_keys=[patient_id])
    creator = relationship("User",    foreign_keys=[created_by])


# ─── ProgressAlert ──────────────────────────────────────────────────────────

class ProgressAlert(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "progress_alerts"
    __table_args__ = (
        UniqueConstraint(
            "patient_id", "alert_type", "window_start_date", "window_end_date",
            name="uq_progress_alert_dedup",
        ),
        Index(
            "ix_progress_alerts_branch_status_created",
            "branch_id", "status", "created_at",
        ),
    )

    patient_id = Column(
        UUID(as_uuid=True),
        ForeignKey("patients.id", ondelete="CASCADE"),
        nullable=False,
    )
    branch_id = Column(
        UUID(as_uuid=True),
        ForeignKey("branches.id", ondelete="RESTRICT"),
        nullable=False,
    )
    goal_id = Column(
        UUID(as_uuid=True),
        ForeignKey("measurement_goals.id", ondelete="SET NULL"),
        nullable=True,
    )

    alert_type = Column(
        Enum(ProgressAlertType, name="progress_alert_type", create_type=False),
        nullable=False,
    )
    status = Column(
        Enum(ProgressAlertStatus, name="progress_alert_status", create_type=False),
        nullable=False,
        default=ProgressAlertStatus.OPEN,
        server_default=ProgressAlertStatus.OPEN.value,
    )

    window_start_date = Column(Date, nullable=False)
    window_end_date   = Column(Date, nullable=False)

    detail_jsonb = Column(JSONB, nullable=False, server_default="'{}'::jsonb")

    acknowledged_by  = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    acknowledged_at  = Column(DateTime(timezone=True), nullable=True)
    dismissed_reason = Column(Text, nullable=True)

    patient = relationship("Patient", foreign_keys=[patient_id])
    goal    = relationship("MeasurementGoal", foreign_keys=[goal_id])
    ack_by  = relationship("User",    foreign_keys=[acknowledged_by])
