"""Pydantic schemas for the Recommendation Engine (S15)."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


REC_TYPES = {
    "NEXT_PACKAGE", "COMPLEMENTARY_SERVICE", "REENGAGEMENT",
    "POST_TREATMENT_FOLLOWUP", "PLATEAU_RESPONSE", "GOAL_REACHED_UPSELL",
    "BIRTHDAY_OFFER",
}
REC_STATUSES = {"OPEN", "SNOOZED", "DISMISSED", "CONVERTED", "EXPIRED"}
REC_CONFIDENCES = {"LOW", "MEDIUM", "HIGH"}
REC_SOURCES = {"RULE", "CF", "HYBRID"}


# ─── Recommendation ────────────────────────────────────────────────────────


class RecommendationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:                 UUID
    patient_id:         UUID
    branch_id:          UUID
    recommendation_type: str
    status:             str
    source:             str
    confidence:         str
    item_id:            UUID | None
    item_kind:          str | None
    score:              Decimal
    reason:             str
    factors_jsonb:      dict[str, Any]
    generated_at:       datetime
    shown_at:           datetime | None
    snoozed_until:      datetime | None
    dismissed_at:       datetime | None
    converted_at:       datetime | None
    converted_invoice_id:      UUID | None
    converted_invoice_item_id: int | None
    expires_at:         datetime | None
    created_at:         datetime


class RecommendationSnooze(BaseModel):
    days: int = Field(default=14, ge=1, le=365)
    note: str | None = None


class RecommendationDismiss(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)


class RecommendationListFilters(BaseModel):
    """Query filter shape for GET /branches/{bid}/recommendations."""
    status:     str | None = None
    confidence: str | None = None
    rec_type:   str | None = None
    limit:      int = Field(default=50, ge=1, le=200)
    offset:     int = Field(default=0,  ge=0)

    @field_validator("status")
    @classmethod
    def _status_valid(cls, v: str | None) -> str | None:
        if v is not None and v not in REC_STATUSES:
            raise ValueError(f"status must be one of {sorted(REC_STATUSES)}")
        return v

    @field_validator("confidence")
    @classmethod
    def _conf_valid(cls, v: str | None) -> str | None:
        if v is not None and v not in REC_CONFIDENCES:
            raise ValueError(f"confidence must be one of {sorted(REC_CONFIDENCES)}")
        return v

    @field_validator("rec_type")
    @classmethod
    def _type_valid(cls, v: str | None) -> str | None:
        if v is not None and v not in REC_TYPES:
            raise ValueError(f"recommendation_type must be one of {sorted(REC_TYPES)}")
        return v


# ─── Interactions ──────────────────────────────────────────────────────────


class RecommendationInteractionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:                UUID
    recommendation_id: UUID
    kind:              str
    actor_user_id:     UUID | None
    note:              str | None
    detail_jsonb:      dict[str, Any]
    occurred_at:       datetime


# ─── Branch settings ───────────────────────────────────────────────────────


class BranchRecSettings(BaseModel):
    """Per-branch eligibility config. Defaults are strict."""
    model_config = ConfigDict(from_attributes=True)

    min_completed_appointments:     int  = Field(ge=0, le=50)
    require_progress_measurement:   bool


class BranchRecSettingsUpdate(BaseModel):
    """Partial update. Only set fields are applied."""
    min_completed_appointments:     int  | None = Field(default=None, ge=0, le=50)
    require_progress_measurement:   bool | None = None


# ─── Summary / dashboard widget payload ────────────────────────────────────


class BranchRecommendationSummary(BaseModel):
    """The "Top recommendations" card on the Branch Manager dashboard."""
    branch_id:        UUID
    open_count:       int
    high_conf_count:  int
    converted_30d:    int
    conversion_rate_30d: Decimal | None  # of recs generated 30d ago, % converted
    # Up to 5 highest-score OPEN recs for the dashboard card preview
    top_recs:         list[RecommendationOut] = Field(default_factory=list)


# ─── Conversion-tracking report ────────────────────────────────────────────


class ConversionByTypeRow(BaseModel):
    recommendation_type: str
    generated_count:     int
    converted_count:     int
    conversion_rate:     Decimal | None
    avg_days_to_convert: Decimal | None


class ConversionReport(BaseModel):
    branch_id: UUID
    period_days: int
    rows: list[ConversionByTypeRow] = Field(default_factory=list)
