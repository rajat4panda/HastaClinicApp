"""
Appointment Pydantic v2 schemas — Step 7 update.
Adds: room_id, equipment_id, deposit_amount to create/response.
"""
from __future__ import annotations

import datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


# ── Enums (mirror DB) ─────────────────────────────────────────────────────────

VALID_STATUSES = {"BOOKED","CONFIRMED","CHECKED_IN","IN_PROGRESS","COMPLETED","CANCELLED","NO_SHOW"}
VALID_CHANNELS = {"WALK_IN","WHATSAPP","WEB","PHONE"}

# ── State machine ─────────────────────────────────────────────────────────────
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "BOOKED":      {"CONFIRMED", "CANCELLED"},
    "CONFIRMED":   {"CHECKED_IN", "CANCELLED", "NO_SHOW"},
    "CHECKED_IN":  {"IN_PROGRESS", "CANCELLED"},
    "IN_PROGRESS": {"COMPLETED"},
    "COMPLETED":   set(),
    "CANCELLED":   set(),
    "NO_SHOW":     set(),
}


# ── Create ────────────────────────────────────────────────────────────────────

class AppointmentCreateRequest(BaseModel):
    patient_id:       UUID
    doctor_id:        Optional[UUID] = None
    room_id:          Optional[UUID] = None        # Step 7
    equipment_id:     Optional[UUID] = None        # Step 7
    appointment_date: datetime.date  = Field(..., description="YYYY-MM-DD")
    start_time:       datetime.time  = Field(..., description="HH:MM")
    duration_minutes: int            = Field(30, ge=10, le=240)
    treatment_type:   Optional[str]  = Field(None, max_length=200)
    department:       Optional[str]  = Field(None, max_length=100)
    service_id:       Optional[UUID] = None        # S19
    channel:          str            = Field("WALK_IN")
    notes:            Optional[str]  = None
    deposit_amount:   Decimal        = Field(Decimal("0"), ge=0)  # Step 7

    @field_validator("channel")
    @classmethod
    def validate_channel(cls, v: str) -> str:
        if v.upper() not in VALID_CHANNELS:
            raise ValueError(f"channel must be one of {sorted(VALID_CHANNELS)}")
        return v.upper()

    @field_validator("appointment_date")
    @classmethod
    def validate_date(cls, v: datetime.date) -> datetime.date:
        if v < datetime.date.today():
            raise ValueError("appointment_date cannot be in the past")
        return v


# ── Reschedule ────────────────────────────────────────────────────────────────

class RescheduleRequest(BaseModel):
    appointment_date: datetime.date
    start_time:       datetime.time
    duration_minutes: int  = Field(30, ge=10, le=240)
    doctor_id:        Optional[UUID] = None
    room_id:          Optional[UUID] = None
    equipment_id:     Optional[UUID] = None
    notes:            Optional[str]  = None

    @field_validator("appointment_date")
    @classmethod
    def validate_date(cls, v: datetime.date) -> datetime.date:
        if v < datetime.date.today():
            raise ValueError("appointment_date cannot be in the past")
        return v


# ── Status transition ─────────────────────────────────────────────────────────

class AssignDoctorRequest(BaseModel):
    doctor_id: UUID
    reason:    str | None = None


class CheckInRequest(BaseModel):
    arrival_notes: str | None = None


class StartConsultationResponse(BaseModel):
    appointment_id: UUID
    encounter_id:   UUID
    status:         str
    redirect_url:   str


class StatusTransitionRequest(BaseModel):
    status:              str
    cancellation_reason: Optional[str] = None

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str) -> str:
        if v.upper() not in VALID_STATUSES:
            raise ValueError(f"status must be one of {sorted(VALID_STATUSES)}")
        return v.upper()


# ── Nested snippets ───────────────────────────────────────────────────────────

class PatientSnippet(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id:        UUID
    hac_code:  str
    full_name: str
    phone:     str


class DoctorSnippet(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id:        UUID
    full_name: str


class DoctorOption(BaseModel):
    id:        UUID
    full_name: str


class RoomSnippet(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id:   UUID
    name: str
    code: str


class EquipmentSnippet(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id:   UUID
    name: str
    code: str


# ── Response ──────────────────────────────────────────────────────────────────

class AppointmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:               UUID
    branch_id:        UUID
    patient_id:       UUID
    doctor_id:        Optional[UUID]
    room_id:          Optional[UUID]       # Step 7
    equipment_id:     Optional[UUID]       # Step 7
    appointment_date: datetime.date
    start_time:       datetime.time
    end_time:         Optional[datetime.time]
    duration_minutes: int
    queue_token:      Optional[int]
    queue_date:       Optional[datetime.date]
    treatment_type:   Optional[str]
    department:       Optional[str]
    channel:          str
    status:           str
    notes:            Optional[str]
    arrival_notes:    Optional[str] = None
    deposit_amount:   Optional[Decimal] = Decimal("0")   # Step 7
    deposit_paid:     bool = False                        # Step 7
    deposit_paid_at:  Optional[datetime.datetime] = None  # Step 7
    checked_in_at:    Optional[datetime.datetime] = None
    checked_in_by:    Optional[UUID] = None
    consultation_started_at:  Optional[datetime.datetime] = None
    consultation_started_by:  Optional[UUID] = None
    cancellation_reason: Optional[str]
    rescheduled_from:    Optional[UUID]
    created_at:       datetime.datetime
    updated_at:       datetime.datetime

    # Nested
    patient:   Optional[PatientSnippet]   = None
    doctor:    Optional[DoctorSnippet]    = None
    room:      Optional[RoomSnippet]      = None      # Step 7
    equipment: Optional[EquipmentSnippet] = None      # Step 7


class AppointmentListResponse(BaseModel):
    items:     list[AppointmentResponse]
    total:     int
    page:      int
    page_size: int
    pages:     int


# ── Queue board ───────────────────────────────────────────────────────────────

class QueueEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:           UUID
    queue_token:  int
    patient_name: str
    hac_code:     str
    status:       str
    doctor_name:  Optional[str]
    department:   Optional[str]
    room_name:    Optional[str]    # Step 7
    start_time:   datetime.time


class QueueBoardResponse(BaseModel):
    branch_id: UUID
    date:      datetime.date
    entries:   list[QueueEntry]
    total:     int


# ── Slot availability ─────────────────────────────────────────────────────────

class SlotResponse(BaseModel):
    start_time:   datetime.time
    end_time:     datetime.time
    is_available: bool
    doctor_id:    Optional[UUID]
