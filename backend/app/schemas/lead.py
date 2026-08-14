"""Pydantic schemas for the Lead CRM module (S4)."""
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, field_validator


# ─── Enums (mirror the SQLAlchemy ones for OpenAPI) ─────────────────────────

LEAD_STAGES = {"NEW", "CONTACTED", "QUALIFIED", "CONSULTED", "WON", "LOST"}
LOST_REASONS = {"PRICE", "UNREACHABLE", "NOT_ELIGIBLE", "COMPETITOR",
                "NO_INTEREST", "DUPLICATE", "OTHER"}
ACTIVITY_TYPES = {"CREATED", "ASSIGNED", "CONTACTED", "NOTE",
                  "STAGE_CHANGE", "CONVERTED", "LOST"}


# Suggested values for `source` — accepted but not constrained at API level
# because marketing keeps inventing new ones.
COMMON_SOURCES = {
    "customer_app", "walk_in", "meta_ad", "google_ad", "instagram_dm",
    "whatsapp_dm", "referral", "phone_call", "event", "unknown",
}


# ─── Public lead intake (no auth) ───────────────────────────────────────────


class PublicLeadCreate(BaseModel):
    """Body for the public lead-intake endpoint. Used by ad landing pages,
    Meta lead forms, and any external integration that drops a lead in.

    Deliberately permissive: phone is the only must-have. Source goes in
    so marketing can reconcile per campaign.

    Attribution fields (S6) are all optional; when present they let the
    CPL dashboard reconcile this lead back to the campaign that produced
    it and (in S7) feed a conversion event back to the ad platform.
    """
    full_name: str = Field(..., min_length=1, max_length=200)
    phone: str = Field(..., min_length=8, max_length=20)
    email: EmailStr | None = None
    branch_code: str | None = None    # optional — falls through to NULL if unknown
    source: str = Field(default="unknown", max_length=50)
    # UTM 5-tuple
    utm_source:   str | None = Field(default=None, max_length=100)
    utm_medium:   str | None = Field(default=None, max_length=100)
    utm_campaign: str | None = Field(default=None, max_length=100)
    utm_term:     str | None = Field(default=None, max_length=100)
    utm_content:  str | None = Field(default=None, max_length=200)
    # Click identifiers (URL params + browser cookies)
    gclid:  str | None = Field(default=None, max_length=200)
    fbclid: str | None = Field(default=None, max_length=200)
    fbp:    str | None = Field(default=None, max_length=100)
    fbc:    str | None = Field(default=None, max_length=200)
    # Landing context
    referrer:    str | None = Field(default=None, max_length=2000)
    landing_url: str | None = Field(default=None, max_length=2000)
    # Body
    interested_service_ids: list[UUID] | None = None
    notes: str | None = None

    @field_validator("phone")
    @classmethod
    def _strip_phone(cls, v: str) -> str:
        # Normalize: strip spaces and dashes; keep + and digits.
        cleaned = "".join(ch for ch in v if ch.isdigit() or ch == "+")
        if not cleaned:
            raise ValueError("phone has no digits")
        return cleaned


# ─── Staff lead operations ──────────────────────────────────────────────────


class LeadCreate(BaseModel):
    """Body for staff-created leads (e.g. walk-in enquiries)."""
    full_name: str = Field(..., min_length=1, max_length=200)
    phone: str = Field(..., min_length=8, max_length=20)
    email: EmailStr | None = None
    branch_id: UUID | None = None
    source: str = Field(default="walk_in", max_length=50)
    owner_id: UUID | None = None
    interested_service_ids: list[UUID] | None = None
    notes: str | None = None

    @field_validator("phone")
    @classmethod
    def _strip_phone(cls, v: str) -> str:
        cleaned = "".join(ch for ch in v if ch.isdigit() or ch == "+")
        if not cleaned:
            raise ValueError("phone has no digits")
        return cleaned


class LeadUpdate(BaseModel):
    """Partial update for staff edits to a lead. Stage transitions go
    through the dedicated endpoint, not this one — keeps the audit log
    clean and the side-effects predictable."""
    full_name: str | None = Field(default=None, max_length=200)
    email: EmailStr | None = None
    branch_id: UUID | None = None
    owner_id: UUID | None = None
    interested_service_ids: list[UUID] | None = None
    notes: str | None = None


class LeadStageTransition(BaseModel):
    """Body for POST /leads/{id}/transition. The service computes the
    correct timestamp updates and emits an activity row for the change."""
    new_stage: str
    summary: str | None = Field(
        default=None,
        description="Optional human-readable note; appears in the activity log.",
    )

    @field_validator("new_stage")
    @classmethod
    def _valid_stage(cls, v: str) -> str:
        if v not in LEAD_STAGES:
            raise ValueError(f"new_stage must be one of {sorted(LEAD_STAGES)}")
        return v


class LeadMarkLost(BaseModel):
    reason: str
    notes: str | None = None

    @field_validator("reason")
    @classmethod
    def _valid_reason(cls, v: str) -> str:
        if v not in LOST_REASONS:
            raise ValueError(f"reason must be one of {sorted(LOST_REASONS)}")
        return v


class LeadConvertToPatient(BaseModel):
    """Body for POST /leads/{id}/convert. Promotes the lead to a Patient.
    The service uses the lead's contact details by default but lets the
    caller override / supplement.
    """
    branch_id: UUID
    first_name: str | None = Field(default=None, max_length=100)
    last_name:  str | None = Field(default=None, max_length=100)
    dob:        str | None = Field(default=None, description="YYYY-MM-DD")
    gender:     str | None = Field(default=None, description="MALE|FEMALE|OTHER")
    address:    str | None = None
    medical_history: dict[str, Any] | None = None


# ─── Activity ──────────────────────────────────────────────────────────────


class LeadActivityCreate(BaseModel):
    activity_type: str = Field(default="NOTE")
    channel: str | None = None  # "call" | "whatsapp" | "email" | "in_person"
    summary: str | None = None

    @field_validator("activity_type")
    @classmethod
    def _valid_type(cls, v: str) -> str:
        if v not in ACTIVITY_TYPES:
            raise ValueError(f"activity_type must be one of {sorted(ACTIVITY_TYPES)}")
        return v


class LeadActivityOut(BaseModel):
    id: UUID
    lead_id: UUID
    user_id: UUID | None
    activity_type: str
    channel: str | None
    summary: str | None
    occurred_at: datetime

    model_config = {"from_attributes": True}


# ─── Output ─────────────────────────────────────────────────────────────────


class LeadOut(BaseModel):
    id: UUID
    branch_id: UUID | None
    full_name: str
    phone: str
    email: str | None
    stage: str
    owner_id: UUID | None
    source: str
    utm_source: str | None
    utm_medium: str | None
    utm_campaign: str | None
    utm_term: str | None
    utm_content: str | None
    gclid: str | None
    fbclid: str | None
    referrer: str | None
    landing_url: str | None
    attribution_captured_at: datetime | None
    interested_service_ids: str | None  # stored as comma-separated
    notes: str | None
    first_contacted_at: datetime | None
    last_contacted_at:  datetime | None
    qualified_at: datetime | None
    consulted_at: datetime | None
    won_at:  datetime | None
    lost_at: datetime | None
    lost_reason: str | None
    lost_notes: str | None
    converted_patient_id: UUID | None
    # S12-01 — score fields embedded so list/detail responses include
    # them without an extra round-trip
    score:            int = 0
    score_bucket:     str = "COLD"
    score_factors:    list[dict] = Field(default_factory=list)
    score_updated_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class LeadDetailOut(LeadOut):
    activities: list[LeadActivityOut] = Field(default_factory=list)


class LeadPipelineCount(BaseModel):
    """Row in the pipeline summary endpoint."""
    stage: str
    count: int


class LeadPipelineSummary(BaseModel):
    counts: list[LeadPipelineCount]
    total: int
