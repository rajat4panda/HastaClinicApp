from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, Field


class PackageItemPayload(BaseModel):
    serviceName: str
    serviceCode: str | None = None
    sessionsIncluded: int = Field(default=1, ge=1)
    sortOrder: int = Field(default=1, ge=1)
    notes: str | None = None


class PackageCreateRequest(BaseModel):
    name: str
    description: str | None = None
    category: str
    totalSessions: int = Field(ge=1)
    validityDays: int = Field(ge=1)
    price: float = Field(ge=0)
    gstRate: float = Field(default=18.0, ge=0)
    isActive: bool = True
    items: list[PackageItemPayload] = Field(default_factory=list)


class PackageUpdateRequest(PackageCreateRequest):
    pass


class PackageItemResponse(BaseModel):
    itemId: UUID
    serviceName: str
    serviceCode: str | None = None
    sessionsIncluded: int
    sortOrder: int
    notes: str | None = None


class PackageResponse(BaseModel):
    packageId: UUID
    branchId: UUID
    name: str
    description: str | None = None
    category: str
    totalSessions: int
    validityDays: int
    price: float
    gstRate: float
    isActive: bool
    items: list[PackageItemResponse] = Field(default_factory=list)
    createdAt: datetime
    updatedAt: datetime


class PatientPackagePurchaseRequest(BaseModel):
    patientId: UUID
    packageId: UUID
    purchaseDate: date | None = None
    notes: str | None = None
    invoiceId: UUID | None = None


class PatientPackageSessionConsumeRequest(BaseModel):
    consumedAt: date | None = None
    consultationId: UUID | None = None
    serviceName: str | None = None
    notes: str | None = None


class PatientPackageSessionResponse(BaseModel):
    sessionId: UUID
    sessionNumber: int
    consumedAt: date
    consultationId: UUID | None = None
    serviceName: str | None = None
    notes: str | None = None
    createdAt: datetime


class PatientPackageResponse(BaseModel):
    patientPackageId: UUID
    patientId: UUID
    patientName: str
    packageId: UUID
    packageName: str
    category: str
    purchaseDate: date
    expiryDate: date
    sessionsTotal: int
    sessionsUsed: int
    sessionsRemaining: int
    status: str
    notes: str | None = None
    sessions: list[PatientPackageSessionResponse] = Field(default_factory=list)
    createdAt: datetime
    updatedAt: datetime
