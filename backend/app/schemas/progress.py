"""Pydantic schemas for the Clinical Progress module (S11)."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


# ─── Enum string sets (mirror the SQLAlchemy enums for OpenAPI) ─────────────

MEASUREMENT_SOURCES = {"STAFF_ENTRY", "CUSTOMER_APP", "DEVICE_IMPORT", "BULK_IMPORT"}
GOAL_STATUSES       = {"ACTIVE", "ACHIEVED", "ABANDONED", "EXPIRED"}
ALERT_TYPES         = {"NO_CHANGE", "PLATEAU", "GOAL_ACHIEVED", "ADHERENCE_LOW", "RAPID_LOSS"}
ALERT_STATUSES      = {"OPEN", "ACKNOWLEDGED", "DISMISSED", "RESOLVED"}


# ─── Helper: compute BMI on the fly (no stored column) ─────────────────────

def _compute_bmi(weight_kg: Decimal | float | None,
                 height_cm: Decimal | float | None) -> float | None:
    if weight_kg is None or height_cm is None:
        return None
    try:
        w = float(weight_kg)
        h = float(height_cm) / 100.0
        if h <= 0:
            return None
        return round(w / (h * h), 2)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


# ─── Measurement: capture ───────────────────────────────────────────────────

class MeasurementCreate(BaseModel):
    """Body for capturing a new measurement.

    At least one of weight_kg / height_cm / body_fat_pct / measurements_jsonb
    must be present (enforced by ``_at_least_one_measurable``).
    """
    measured_on:  date
    appointment_id: UUID | None = None

    weight_kg:    Decimal | None = Field(default=None, ge=0,  le=500)
    height_cm:    Decimal | None = Field(default=None, ge=30, le=275)
    body_fat_pct: Decimal | None = Field(default=None, ge=0,  le=80)

    measurements_jsonb: dict[str, Any] = Field(default_factory=dict)

    source: str = Field(..., max_length=30)
    note:   str | None = None

    @field_validator("source")
    @classmethod
    def _source_allowed(cls, v: str) -> str:
        if v not in MEASUREMENT_SOURCES:
            raise ValueError(f"source must be one of {sorted(MEASUREMENT_SOURCES)}")
        return v

    @model_validator(mode="after")
    def _at_least_one_measurable(self):
        if (self.weight_kg is None
                and self.height_cm is None
                and self.body_fat_pct is None
                and not self.measurements_jsonb):
            raise ValueError(
                "at least one of weight_kg, height_cm, body_fat_pct, or "
                "measurements_jsonb must be provided"
            )
        return self


class MeasurementOut(BaseModel):
    """Single measurement row, with computed BMI."""
    model_config = ConfigDict(from_attributes=True)

    id:             UUID
    patient_id:     UUID
    branch_id:      UUID
    appointment_id: UUID | None = None
    measured_on:    date

    weight_kg:    Decimal | None = None
    height_cm:    Decimal | None = None
    body_fat_pct: Decimal | None = None
    bmi:          float | None   = None

    measurements_jsonb: dict[str, Any] = Field(default_factory=dict)
    source:             str
    recorded_by:        UUID | None = None
    note:               str | None  = None

    created_at: datetime

    @model_validator(mode="before")
    @classmethod
    def _populate_bmi(cls, data: Any):
        # ``data`` may be a dict (API construction) or an ORM row
        # (from_attributes). Handle both.
        if isinstance(data, dict):
            data.setdefault(
                "bmi",
                _compute_bmi(data.get("weight_kg"), data.get("height_cm")),
            )
            return data
        # ORM mode: compute and attach as attribute fallback.
        w = getattr(data, "weight_kg", None)
        h = getattr(data, "height_cm", None)
        # Pydantic v2 will read ``bmi`` from ``data`` via from_attributes;
        # the ORM model doesn't have a ``bmi`` attr, so we wrap into a dict
        # that augments the attribute fetch.
        return _ORMWithBmi(data, bmi=_compute_bmi(w, h))


class _ORMWithBmi:
    """Thin attribute-forwarder so ``MeasurementOut.model_validate(orm_row)``
    sees a computed ``bmi`` attribute even though the ORM model does not
    define one. Keeps the schema BMI-only without touching the model.
    """
    __slots__ = ("_obj", "_extras")

    def __init__(self, obj: Any, **extras: Any) -> None:
        self._obj    = obj
        self._extras = extras

    def __getattr__(self, name: str) -> Any:
        if name in self._extras:
            return self._extras[name]
        return getattr(self._obj, name)


# ─── Goal: set / update ─────────────────────────────────────────────────────

class GoalCreate(BaseModel):
    start_date:  date
    target_date: date
    target_jsonb:   dict[str, float | int]
    baseline_jsonb: dict[str, float | int] = Field(default_factory=dict)
    description: str | None = None

    @model_validator(mode="after")
    def _dates_ordered(self):
        if self.target_date <= self.start_date:
            raise ValueError("target_date must be after start_date")
        if not self.target_jsonb:
            raise ValueError("target_jsonb must specify at least one target metric")
        return self


class GoalClose(BaseModel):
    status: str = Field(..., description="ACHIEVED | ABANDONED")
    reason: str | None = None

    @field_validator("status")
    @classmethod
    def _closeable_status(cls, v: str) -> str:
        if v not in {"ACHIEVED", "ABANDONED"}:
            raise ValueError("status must be ACHIEVED or ABANDONED")
        return v


class GoalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:          UUID
    patient_id:  UUID
    branch_id:   UUID
    start_date:  date
    target_date: date

    target_jsonb:   dict[str, Any]
    baseline_jsonb: dict[str, Any]
    description:    str | None = None

    status:        str
    closed_at:     datetime | None = None
    closed_reason: str | None      = None
    created_by:    UUID | None     = None

    created_at: datetime


# ─── Trend: aggregated read response ────────────────────────────────────────

class TrendPoint(BaseModel):
    """One point on the progress timeline."""
    measured_on:  date
    source:       str
    weight_kg:    Decimal | None = None
    bmi:          float | None   = None
    body_fat_pct: Decimal | None = None
    measurements_jsonb: dict[str, Any] = Field(default_factory=dict)


class TrendSummary(BaseModel):
    """Roll-up over the requested window."""
    first_weight_kg: Decimal | None = None
    last_weight_kg:  Decimal | None = None
    weight_delta_kg: Decimal | None = None
    weight_delta_pct: float | None  = None
    sessions_attended:  int = 0
    sessions_scheduled: int = 0
    adherence_pct: float | None = None
    # When a goal is open, this is the percent of the goal achieved
    # so far based on the metrics in ``target_jsonb``.
    goal_progress_pct: float | None = None


class TrendResponse(BaseModel):
    patient_id: UUID
    window_start: date
    window_end:   date
    points:  list[TrendPoint]
    summary: TrendSummary
    active_goal: GoalOut | None = None


# ─── Alerts ────────────────────────────────────────────────────────────────

class AlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:           UUID
    patient_id:   UUID
    branch_id:    UUID
    goal_id:      UUID | None = None
    alert_type:   str
    status:       str
    window_start_date: date
    window_end_date:   date
    detail_jsonb: dict[str, Any] = Field(default_factory=dict)
    acknowledged_by: UUID | None      = None
    acknowledged_at: datetime | None  = None
    dismissed_reason: str | None      = None
    created_at:   datetime


class AlertAck(BaseModel):
    """Body for PATCH /progress/alerts/{id} — acknowledge or dismiss."""
    status: str
    reason: str | None = None

    @field_validator("status")
    @classmethod
    def _ack_status(cls, v: str) -> str:
        if v not in {"ACKNOWLEDGED", "DISMISSED", "RESOLVED"}:
            raise ValueError("status must be ACKNOWLEDGED, DISMISSED, or RESOLVED")
        return v
