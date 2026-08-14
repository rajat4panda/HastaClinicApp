"""
Patient Pydantic v2 schemas — request / response contracts for the patient API.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator


# ── Shared validators ─────────────────────────────────────────────────────────

PHONE_RE = re.compile(r"^\+?[0-9\s\-().]{7,20}$")


def _validate_phone(v: str) -> str:
    digits = re.sub(r"\D", "", v)
    if len(digits) < 7 or len(digits) > 15:
        raise ValueError("Phone must contain 7–15 digits")
    if not PHONE_RE.match(v):
        raise ValueError("Invalid phone format")
    return v.strip()


# ── Medical history ───────────────────────────────────────────────────────────


class MedicalHistorySchema(BaseModel):
    """Structured sub-document stored as JSONB in the DB."""

    allergies: list[str] = Field(default_factory=list)
    conditions: list[str] = Field(default_factory=list)
    medications: list[str] = Field(default_factory=list)
    surgical_history: list[str] = Field(default_factory=list, alias="surgical_history")
    notes: str = Field(default="", max_length=2000)

    model_config = ConfigDict(populate_by_name=True)

    @field_validator("allergies", "conditions", "medications", "surgical_history", mode="before")
    @classmethod
    def _strip_items(cls, v: list[Any]) -> list[str]:
        return [str(item).strip() for item in v if str(item).strip()]


# ── Registration request ──────────────────────────────────────────────────────


class PatientCreateRequest(BaseModel):
    """Payload to register a new patient."""

    first_name: str = Field(..., min_length=1, max_length=100, examples=["Priya"])
    last_name: str = Field(..., min_length=1, max_length=100, examples=["Sharma"])
    dob: Optional[date] = Field(None, examples=["1990-05-20"])
    gender: Optional[str] = Field(
        None,
        examples=["FEMALE"],
        description="MALE | FEMALE | OTHER | PREFER_NOT_TO_SAY",
    )
    phone: str = Field(..., examples=["+919876543210"])
    email: Optional[EmailStr] = Field(None, examples=["priya@example.com"])
    address: Optional[str] = Field(None, max_length=500)
    medical_history: Optional[MedicalHistorySchema] = None

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        return _validate_phone(v)

    @field_validator("gender")
    @classmethod
    def validate_gender(cls, v: Optional[str]) -> Optional[str]:
        allowed = {"MALE", "FEMALE", "OTHER", "PREFER_NOT_TO_SAY"}
        if v is not None and v.upper() not in allowed:
            raise ValueError(f"gender must be one of {sorted(allowed)}")
        return v.upper() if v else v

    @field_validator("dob")
    @classmethod
    def validate_dob(cls, v: Optional[date]) -> Optional[date]:
        if v and v >= date.today():
            raise ValueError("Date of birth must be in the past")
        return v


# ── Update request ────────────────────────────────────────────────────────────


class PatientUpdateRequest(BaseModel):
    """Partial update — all fields optional."""

    first_name: Optional[str] = Field(None, min_length=1, max_length=100)
    last_name: Optional[str] = Field(None, min_length=1, max_length=100)
    dob: Optional[date] = None
    gender: Optional[str] = None
    email: Optional[EmailStr] = None
    address: Optional[str] = Field(None, max_length=500)
    # S15.10 — patient-level WhatsApp marketing opt-out. Set true to silence
    # recommendation-driven WhatsApp dispatch for this patient.
    marketing_whatsapp_opted_out: Optional[bool] = None

    @field_validator("phone", mode="before", check_fields=False)
    @classmethod
    def validate_phone(cls, v: Optional[str]) -> Optional[str]:
        return _validate_phone(v) if v else v

    @field_validator("gender")
    @classmethod
    def validate_gender(cls, v: Optional[str]) -> Optional[str]:
        allowed = {"MALE", "FEMALE", "OTHER", "PREFER_NOT_TO_SAY"}
        if v is not None and v.upper() not in allowed:
            raise ValueError(f"gender must be one of {sorted(allowed)}")
        return v.upper() if v else v


# ── Medical history update ────────────────────────────────────────────────────


class MedicalHistoryUpdateRequest(BaseModel):
    """Replace the full medical_history JSONB document."""

    allergies: list[str] = Field(default_factory=list)
    conditions: list[str] = Field(default_factory=list)
    medications: list[str] = Field(default_factory=list)
    surgical_history: list[str] = Field(default_factory=list)
    notes: str = Field(default="", max_length=2000)

    @field_validator("allergies", "conditions", "medications", "surgical_history", mode="before")
    @classmethod
    def _strip_items(cls, v: list[Any]) -> list[str]:
        return [str(item).strip() for item in v if str(item).strip()]


# ── Consent request ───────────────────────────────────────────────────────────


class ConsentRecordRequest(BaseModel):
    """Record that a patient has signed the digital consent form."""

    signature_url: str = Field(
        ...,
        description="S3/CDN URL of the stored signature image",
        examples=["https://cdn.hasta.in/consent/sig_abc123.png"],
    )
    signed_at: Optional[datetime] = Field(
        None,
        description="Timestamp of signing; defaults to server now() if omitted",
    )


# ── Response schemas ──────────────────────────────────────────────────────────


class PatientSummary(BaseModel):
    """Lightweight patient record for list views."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    hac_code: str
    first_name: str
    last_name: str
    full_name: str
    phone: str
    email: Optional[str]
    gender: Optional[str]
    dob: Optional[date]
    is_active: bool
    consent_signed_at: Optional[datetime]
    branch_id: UUID
    created_at: datetime


class PatientDetail(PatientSummary):
    """Full patient record including medical history and address."""

    address: Optional[str]
    medical_history: dict[str, Any]
    consent_signature_url: Optional[str]
    created_by: Optional[UUID]
    updated_at: datetime
    # S15.10 — surfaced on PatientDetailPage as a toggle.
    marketing_whatsapp_opted_out: bool = False


# ── Pagination / search ───────────────────────────────────────────────────────


class PatientListResponse(BaseModel):
    """Paginated patient list."""

    items: list[PatientSummary]
    total: int
    page: int
    page_size: int
    pages: int


# ── Duplicate check response ──────────────────────────────────────────────────


class DuplicateCheckResult(BaseModel):
    has_duplicate: bool
    matches: list[PatientSummary] = Field(default_factory=list)
    message: str
