"""Dental course management models for Batch D."""
from __future__ import annotations

import enum

from sqlalchemy import Boolean, Column, Date, Enum, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from .base import Base, TimestampMixin, UUIDMixin


class DentalCourseStatus(str, enum.Enum):
    PLANNED = "PLANNED"
    ACTIVE = "ACTIVE"
    COMPLETED = "COMPLETED"
    ON_HOLD = "ON_HOLD"
    CANCELLED = "CANCELLED"


class DentalMilestoneStatus(str, enum.Enum):
    PENDING = "PENDING"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    SKIPPED = "SKIPPED"


class DentalCourse(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "dental_courses"

    branch_id = Column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False, index=True)
    patient_id = Column(UUID(as_uuid=True), ForeignKey("patients.id", ondelete="CASCADE"), nullable=False, index=True)
    treatment_plan_id = Column(UUID(as_uuid=True), ForeignKey("treatment_plans.id", ondelete="SET NULL"), nullable=True, index=True)
    doctor_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    course_name = Column(String(300), nullable=False)
    protocol_name = Column(String(200), nullable=True)
    status = Column(Enum(DentalCourseStatus, name="dental_course_status_enum"), nullable=False, default=DentalCourseStatus.PLANNED)
    total_planned_sittings = Column(Integer, nullable=False, default=1)
    completed_sittings = Column(Integer, nullable=False, default=0)
    current_phase = Column(String(120), nullable=True)
    start_date = Column(Date, nullable=True)
    target_end_date = Column(Date, nullable=True)
    next_visit_date = Column(Date, nullable=True)
    reminder_enabled = Column(Boolean, nullable=False, default=True)
    progress_notes = Column(Text, nullable=True)

    patient = relationship("Patient", backref="dental_courses")
    doctor = relationship("User", foreign_keys=[doctor_id])
    plan = relationship("TreatmentPlan", backref="dental_courses")
    milestones = relationship("DentalCourseMilestone", back_populates="course", cascade="all, delete-orphan", order_by="DentalCourseMilestone.seq_no")


class DentalCourseMilestone(Base):
    __tablename__ = "dental_course_milestones"

    id = Column(Integer, primary_key=True, autoincrement=True)
    course_id = Column(UUID(as_uuid=True), ForeignKey("dental_courses.id", ondelete="CASCADE"), nullable=False, index=True)
    seq_no = Column(Integer, nullable=False, default=1)
    title = Column(String(300), nullable=False)
    description = Column(Text, nullable=True)
    sitting_number = Column(Integer, nullable=True)
    due_date = Column(Date, nullable=True)
    completed_at = Column(Date, nullable=True)
    status = Column(Enum(DentalMilestoneStatus, name="dental_milestone_status_enum"), nullable=False, default=DentalMilestoneStatus.PENDING)
    reminder_offset_hours = Column(Integer, nullable=True)
    notes = Column(Text, nullable=True)

    course = relationship("DentalCourse", back_populates="milestones")
