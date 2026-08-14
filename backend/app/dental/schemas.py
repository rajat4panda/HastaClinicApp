from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

CourseStatus = Literal["PLANNED", "ACTIVE", "COMPLETED", "ON_HOLD", "CANCELLED"]
MilestoneStatus = Literal["PENDING", "IN_PROGRESS", "COMPLETED", "SKIPPED"]


class DentalCourseMilestoneRequest(BaseModel):
    milestoneId: int | None = None
    seqNo: int | None = None
    title: str
    description: str | None = None
    sittingNumber: int | None = None
    dueDate: date | None = None
    reminderOffsetHours: int | None = 24
    status: MilestoneStatus = "PENDING"
    notes: str | None = None


class CreateDentalCourseRequest(BaseModel):
    patientId: UUID
    treatmentPlanId: UUID | None = None
    doctorId: UUID | None = None
    courseName: str
    protocolName: str | None = None
    totalPlannedSittings: int = 1
    currentPhase: str | None = None
    startDate: date | None = None
    targetEndDate: date | None = None
    nextVisitDate: date | None = None
    reminderEnabled: bool = True
    progressNotes: str | None = None
    milestones: list[DentalCourseMilestoneRequest] = Field(default_factory=list)


class UpdateDentalCourseStatusRequest(BaseModel):
    status: CourseStatus
    completedSittings: int | None = None
    currentPhase: str | None = None
    nextVisitDate: date | None = None


class UpdateMilestoneStatusRequest(BaseModel):
    status: MilestoneStatus
    completedAt: date | None = None
    notes: str | None = None


class DentalCourseMilestoneResponse(BaseModel):
    milestoneId: int
    courseId: UUID
    seqNo: int
    title: str
    description: str = ""
    sittingNumber: int | None = None
    dueDate: str | None = None
    completedAt: str | None = None
    status: MilestoneStatus
    reminderOffsetHours: int | None = None
    notes: str = ""


class DentalCourseResponse(BaseModel):
    courseId: UUID
    patientId: UUID
    patientName: str
    treatmentPlanId: UUID | None = None
    treatmentPlanName: str | None = None
    branchId: UUID
    doctorId: UUID | None = None
    doctorName: str | None = None
    courseName: str
    protocolName: str | None = None
    status: CourseStatus
    totalPlannedSittings: int
    completedSittings: int
    progressPercent: int
    currentPhase: str | None = None
    startDate: str | None = None
    targetEndDate: str | None = None
    nextVisitDate: str | None = None
    reminderEnabled: bool = True
    progressNotes: str = ""
    milestones: list[DentalCourseMilestoneResponse] = Field(default_factory=list)
    createdAt: datetime
    updatedAt: datetime
