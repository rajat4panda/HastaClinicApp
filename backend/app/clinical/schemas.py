"""
Clinical module Pydantic v2 schemas — Step 8 additions.
All existing schemas preserved; new ones appended.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field

EncounterStatus = Literal["IN_PROGRESS", "COMPLETED", "CANCELLED"]
PlanType = Literal["GENERAL", "DENTAL", "SKIN", "HAIR"]
PlanStatus = Literal["DRAFT", "ACTIVE", "COMPLETED", "ON_HOLD", "CANCELLED"]
SittingStatus = Literal["SCHEDULED", "IN_PROGRESS", "COMPLETED", "MISSED", "CANCELLED"]
ProcedureStatus = Literal["PENDING", "COMPLETED", "DEFERRED"]
PhotoType = Literal["before", "after"]


# ── Existing schemas (unchanged) ──────────────────────────────────────────────

class CreateEncounterRequest(BaseModel):
    appointmentId: UUID
    chiefComplaint: str | None = None
    encounterDate: date | None = None


class UpdateEncounterStatusRequest(BaseModel):
    status: EncounterStatus
    followUpDate: date | None = None
    followUpNotes: str | None = None


class EncounterResponse(BaseModel):
    encounterId: UUID
    appointmentId: UUID
    patientId: UUID
    patientName: str
    branchId: UUID
    branchName: str
    doctorId: UUID | None = None
    doctorName: str | None = None
    encounterDate: str
    chiefComplaint: str = ""
    status: EncounterStatus
    followUpDate: str | None = None
    followUpNotes: str | None = None
    hasSoapNote: bool = False
    treatmentPlanCount: int = 0
    createdAt: datetime
    updatedAt: datetime


class VitalsData(BaseModel):
    vitalBpSys: int | None = None
    vitalBpDia: int | None = None
    vitalPulse: int | None = None
    vitalTemp: float | None = None
    vitalWeight: float | None = None
    vitalHeight: float | None = None
    vitalSpo2: int | None = None
    vitalRr: int | None = None


class SaveSoapNoteRequest(VitalsData):
    subjective: str | None = None
    objective: str | None = None
    assessment: str | None = None
    plan: str | None = None
    allergies: str | None = None
    currentMeds: str | None = None
    # Step 8 additions
    followUpDays: int | None = None
    followUpDate: date | None = None
    prescriptionText: str | None = None
    bodyMapAnnotations: list[dict] = Field(default_factory=list)


class SoapNoteResponse(VitalsData):
    noteId: UUID
    encounterId: UUID
    subjective: str = ""
    objective: str = ""
    assessment: str = ""
    plan: str = ""
    allergies: str = ""
    currentMeds: str = ""
    # Step 8 additions
    followUpDays: int | None = None
    followUpDate: date | None = None
    prescriptionText: str | None = None
    bodyMapAnnotations: list[dict] = Field(default_factory=list)
    beforePhotos: list[str] = Field(default_factory=list)
    afterPhotos: list[str] = Field(default_factory=list)
    createdAt: datetime
    updatedAt: datetime


# ── Step 8: Photo upload ──────────────────────────────────────────────────────

class PhotoUploadResponse(BaseModel):
    photoType: PhotoType
    url: str          # relative path, served via /clinical/photos/{path}
    filename: str
    encounterId: UUID


class PhotoListResponse(BaseModel):
    encounterId: UUID
    beforePhotos: list[str]
    afterPhotos: list[str]


class DeletePhotoRequest(BaseModel):
    photoType: PhotoType
    url: str


# ── Step 8: Body map annotation ───────────────────────────────────────────────

class BodyMapZone(BaseModel):
    """One annotated zone on the body diagram."""
    zone:       str             # e.g. "forehead", "left-cheek", "scalp"
    label:      str             # display label, e.g. "Botox 4U"
    color:      str = "#EF4444" # hex colour for the marker dot
    notes:      str = ""


class SaveBodyMapRequest(BaseModel):
    annotations: list[BodyMapZone] = Field(default_factory=list)


# ── Step 8: Procedure templates ───────────────────────────────────────────────

class TemplateListItem(BaseModel):
    code:       str
    name:       str
    department: str


class TemplateResponse(BaseModel):
    code:           str
    name:           str
    department:     str
    subjective:     str
    objective:      str
    assessment:     str
    plan:           str
    followUpDays:   int


# ── Existing plan / sitting schemas (unchanged) ───────────────────────────────

class TreatmentPlanItemRequest(BaseModel):
    itemId: int | None = None
    seqNo: int | None = None
    serviceName: str
    serviceCode: str | None = None
    description: str | None = None
    quantity: int = 1
    unitPrice: float = 0
    discountPct: float = 0
    notes: str | None = None
    status: str | None = None


class CreateTreatmentPlanRequest(BaseModel):
    encounterId: UUID | None = None
    patientId: UUID
    branchId: UUID | None = None
    doctorId: UUID | None = None
    planName: str
    planType: PlanType = "GENERAL"
    notes: str | None = None
    items: list[TreatmentPlanItemRequest] = Field(default_factory=list)


class UpdatePlanStatusRequest(BaseModel):
    status: PlanStatus


class TreatmentPlanItemResponse(BaseModel):
    itemId: int
    planId: UUID
    seqNo: int
    serviceName: str
    serviceCode: str = ""
    description: str = ""
    quantity: int = 1
    unitPrice: float = 0
    discountPct: float = 0
    netAmount: float = 0
    status: str = "PENDING"
    notes: str = ""


class TreatmentPlanResponse(BaseModel):
    planId: UUID
    encounterId: UUID | None = None
    patientId: UUID
    patientName: str
    branchId: UUID
    doctorId: UUID | None = None
    doctorName: str | None = None
    planName: str
    planType: PlanType
    status: PlanStatus
    notes: str = ""
    totalAmount: float = 0
    items: list[TreatmentPlanItemResponse] = Field(default_factory=list)
    dentalSittingCount: int = 0
    createdAt: datetime
    updatedAt: datetime


class DentalSittingItemRequest(BaseModel):
    itemId: int | None = None
    toothNumber: str | None = None
    quadrant: str | None = None
    surface: str | None = None
    procedureName: str
    procedureCode: str | None = None
    status: ProcedureStatus = "PENDING"
    notes: str | None = None
    amount: Decimal = Decimal("0")


class CreateDentalSittingRequest(BaseModel):
    planId: UUID
    encounterId: UUID | None = None
    patientId: UUID
    branchId: UUID | None = None
    doctorId: UUID | None = None
    sittingDate: date
    durationMins: int = 30
    chiefComplaint: str | None = None
    clinicalNotes: str | None = None
    nextVisitNotes: str | None = None
    sittingItems: list[DentalSittingItemRequest] = Field(default_factory=list)


class UpdateSittingStatusRequest(BaseModel):
    status: SittingStatus


class DentalSittingItemResponse(BaseModel):
    itemId: int
    sittingId: UUID
    toothNumber: str = ""
    quadrant: str = ""
    surface: str = ""
    procedureName: str
    procedureCode: str = ""
    status: ProcedureStatus = "PENDING"
    notes: str = ""
    amount: float = 0


class DentalSittingResponse(BaseModel):
    sittingId: UUID
    planId: UUID
    planName: str = ""
    encounterId: UUID | None = None
    patientId: UUID
    patientName: str
    branchId: UUID
    doctorId: UUID | None = None
    doctorName: str | None = None
    sittingNo: int
    sittingDate: str
    durationMins: int = 30
    status: SittingStatus = "SCHEDULED"
    chiefComplaint: str = ""
    clinicalNotes: str = ""
    nextVisitNotes: str = ""
    sittingItems: list[DentalSittingItemResponse] = Field(default_factory=list)
    createdAt: datetime
    updatedAt: datetime
