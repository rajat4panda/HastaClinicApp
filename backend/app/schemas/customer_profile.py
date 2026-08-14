"""
Customer profile schemas — Step C3.
"""
from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, field_validator


# ── Nested JSONB schemas ───────────────────────────────────────────────────────

class MedicalHistory(BaseModel):
    conditions:       list[str] = []
    medications:      list[str] = []
    surgical_history: list[str] = []
    notes:            str = ""


class NotificationPreferences(BaseModel):
    sms:       bool = True
    email:     bool = True
    whatsapp:  bool = True
    push:      bool = True
    language:  str  = "en"


# ── Full profile response ──────────────────────────────────────────────────────

class CustomerProfileFull(BaseModel):
    id:                      UUID
    phone:                   str
    country_code:            str
    full_name:               str | None
    email:                   str | None
    dob:                     str | None
    gender:                  str | None
    profile_picture_url:     str | None
    address:                 str | None
    emergency_contact_name:  str | None
    emergency_contact_phone: str | None
    medical_history:         dict = {}
    allergies:               list = []
    preferences:             dict = {}
    is_active:               bool
    is_verified:             bool

    model_config = {"from_attributes": True}


# ── Update request ─────────────────────────────────────────────────────────────

class CustomerProfileUpdate(BaseModel):
    full_name:               str | None = Field(None, min_length=1, max_length=200)
    email:                   EmailStr | None = None
    dob:                     str | None = None     # ISO date: YYYY-MM-DD
    gender:                  str | None = None     # MALE / FEMALE / OTHER / PREFER_NOT_TO_SAY
    address:                 str | None = None
    emergency_contact_name:  str | None = None
    emergency_contact_phone: str | None = None

    @field_validator("gender", mode="before")
    @classmethod
    def validate_gender(cls, v: str | None) -> str | None:
        if v is None:
            return v
        allowed = {"MALE", "FEMALE", "OTHER", "PREFER_NOT_TO_SAY"}
        if v.upper() not in allowed:
            raise ValueError(f"Gender must be one of: {', '.join(sorted(allowed))}")
        return v.upper()

    @field_validator("dob", mode="before")
    @classmethod
    def validate_dob(cls, v: str | None) -> str | None:
        if v is None:
            return v
        import re
        from datetime import date
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
            raise ValueError("DOB must be in YYYY-MM-DD format")
        try:
            parsed = date.fromisoformat(v)
            if parsed >= date.today():
                raise ValueError("DOB must be in the past")
        except ValueError as e:
            raise e
        return v


class MedicalHistoryUpdate(BaseModel):
    conditions:       list[str] | None = None
    medications:      list[str] | None = None
    surgical_history: list[str] | None = None
    notes:            str | None = None


class AllergiesUpdate(BaseModel):
    allergies: list[str] = Field(..., description="Complete list of known allergies")


class PreferencesUpdate(BaseModel):
    sms:      bool | None = None
    email:    bool | None = None
    whatsapp: bool | None = None
    push:     bool | None = None
    language: str | None = None


class ProfilePictureResponse(BaseModel):
    profile_picture_url: str
    message: str


class MessageResponse(BaseModel):
    message: str
