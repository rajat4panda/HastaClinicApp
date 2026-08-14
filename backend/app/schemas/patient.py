"""Patient Pydantic schemas — request/response models."""
from __future__ import annotations

from datetime import date
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, field_validator


class PatientBase(BaseModel):
    full_name:        str             = Field(..., min_length=2, max_length=200)
    phone:            str             = Field(..., min_length=10, max_length=20)
    alt_phone:        str | None      = None
    email:            EmailStr | None = None
    date_of_birth:    date | None     = None
    gender:           str | None      = None
    address:          str | None      = None
    city:             str | None      = None
    pincode:          str | None      = None
    blood_group:      str | None      = None
    allergies:        list[str]       = Field(default_factory=list)
    medical_history:  dict            = Field(default_factory=dict)
    known_conditions: str | None      = None
    referral_source:  str | None      = None

    @field_validator("phone", "alt_phone", mode="before")
    @classmethod
    def clean_phone(cls, v: str | None) -> str | None:
        if v is None:
            return v
        return v.strip().replace(" ", "").replace("-", "")


class PatientCreate(PatientBase):
    pass


class PatientUpdate(BaseModel):
    """All fields optional — PATCH semantics."""
    full_name:        str | None      = None
    phone:            str | None      = None
    alt_phone:        str | None      = None
    email:            EmailStr | None = None
    date_of_birth:    date | None     = None
    gender:           str | None      = None
    address:          str | None      = None
    city:             str | None      = None
    pincode:          str | None      = None
    blood_group:      str | None      = None
    allergies:        list[str] | None = None
    medical_history:  dict | None     = None
    known_conditions: str | None      = None
    referral_source:  str | None      = None


class ConsentUpdate(BaseModel):
    signature_data_url: str   # base64 PNG from signature pad


class PatientResponse(PatientBase):
    id:                    UUID
    branch_id:             UUID
    hac_code:              str
    consent_signed:        bool
    consent_signed_at:     str | None
    consent_signature_url: str | None
    created_at:            str
    updated_at:            str

    model_config = {"from_attributes": True}

    @field_validator("created_at", "updated_at", mode="before")
    @classmethod
    def dt_to_str(cls, v) -> str:
        return str(v) if v else ""


class PatientListResponse(BaseModel):
    items:  list[PatientResponse]
    total:  int
    page:   int
    size:   int
    pages:  int
