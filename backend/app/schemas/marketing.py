"""
Marketing automation engine — Pydantic schemas (S16-03).

Validation surface for the HTTP API. Three groups:

* SegmentCreate / SegmentResponse / SegmentPreview
* StaticListCreate / StaticListResponse / StaticListAddMembers
* CampaignCreate / CampaignUpdate / CampaignResponse / CampaignPerformance
* CampaignStep — validated as a separate model so a campaign's
  ``steps`` list is structurally checked rather than left as raw JSON.

Why a separate ``CampaignStep`` schema
--------------------------------------
The legacy automation rules used dict[str, Any] for action configs.
That's a recipe for runtime KeyErrors. Modelling a step as its own
Pydantic class catches bad inputs at the boundary and gives the
frontend a typed contract.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


# ── Segment ─────────────────────────────────────────────────────────────────


SEGMENT_FIELDS = Literal[
    "lead_score",                  # int 0-100; only patients converted from leads
    "last_appointment_days_ago",   # int; computed
    "lifetime_spend",              # numeric; sum of finalised invoices
    "active_packages_count",       # int
    "sessions_remaining",          # int; min across active packages
    "birthday_window_days",        # int; days until birthday
    "patient_age",                 # int; years
    "patient_gender",              # MALE / FEMALE / OTHER
    "service_category_history",    # contains check; list of category_keys
    "is_active",                   # bool
    "marketing_whatsapp_opted_out",  # bool
    "marketing_email_opted_out",     # bool
]

SEGMENT_OPS = Literal[
    "eq", "neq", "gt", "lt", "gte", "lte", "contains", "in", "between"
]


class SegmentRule(BaseModel):
    """One clause in a segment query."""
    field: SEGMENT_FIELDS
    op:    SEGMENT_OPS
    value: Any


class SegmentCreate(BaseModel):
    name:        str           = Field(..., max_length=200)
    description: Optional[str] = None
    rules:       list[SegmentRule] = Field(default_factory=list)


class SegmentUpdate(BaseModel):
    name:        Optional[str]              = None
    description: Optional[str]              = None
    rules:       Optional[list[SegmentRule]] = None
    is_archived: Optional[bool]              = None


class SegmentResponse(BaseModel):
    id:          UUID
    branch_id:   UUID
    name:        str
    description: Optional[str]
    rules:       list[dict]
    is_archived: bool
    created_at:  datetime
    updated_at:  datetime
    model_config = ConfigDict(from_attributes=True)


class SegmentPreview(BaseModel):
    """Returned by GET /segments/{id}/preview AND POST /segments/preview.

    For the POST flow (S16.6 live preview), segment_id is None — the rules
    aren't saved anywhere yet, they're just being evaluated.
    """
    segment_id:   Optional[UUID] = None
    member_count: int
    sample:       list[dict] = Field(
        default_factory=list,
        description="First 10 patients matching the segment "
                    "(id, hac_code, full_name only).",
    )


class SegmentPreviewRequest(BaseModel):
    """POST /branches/{bid}/marketing/segments/preview body.

    Lets the campaign builder show "X patients match" live as the user
    types rules, without forcing them to save an incomplete segment
    first."""
    rules: list[SegmentRule] = Field(default_factory=list)
    # Optional sample size override (1-25). Defaults to 10 to match the
    # GET-by-id preview.
    sample_size: int = Field(10, ge=0, le=25)


# ── Static lists ────────────────────────────────────────────────────────────


class StaticListCreate(BaseModel):
    name:        str           = Field(..., max_length=200)
    description: Optional[str] = None


class StaticListAddMembers(BaseModel):
    patient_ids: list[UUID] = Field(..., min_length=1, max_length=5000)


class StaticListResponse(BaseModel):
    id:           UUID
    branch_id:    UUID
    name:         str
    description:  Optional[str]
    member_count: int
    created_at:   datetime
    model_config = ConfigDict(from_attributes=True)


# ── Campaign step ───────────────────────────────────────────────────────────


CAMPAIGN_CHANNELS = Literal["whatsapp", "email", "sms"]


class CampaignStepVariant(BaseModel):
    """One A/B variant of a step. A step without variants is equivalent to
    having a single variant with variant_id='_' and weight=1 — internally
    the dispatcher normalises one-template steps into this shape."""
    variant_id:   str = Field(..., max_length=20, examples=["A", "B"])
    template_key: str = Field(..., max_length=120)
    # Relative weight in the random selection. Two variants of weight 1
    # each get ~50%; weights 3 + 1 give 75% / 25%. Stable per enrollment
    # via hash(enrollment_id + step_index), so a given patient always
    # sees the same variant on re-trigger.
    weight:       int = Field(1, ge=1, le=100)


class CampaignStep(BaseModel):
    step_index:      int               = Field(..., ge=0, le=4)
    delay_hours:     int               = Field(0, ge=0, le=24 * 60)
    channel:         CAMPAIGN_CHANNELS
    variants:        list[CampaignStepVariant] = Field(..., min_length=1, max_length=4)
    # For step 1+: skip if any engagement (READ / CLICKED / REPLIED) was
    # recorded on the previous step's send. Step 0 always runs.
    skip_if_engaged: bool              = False
    # When True and channel='whatsapp', a WABA send failure triggers an
    # automatic SMS retry to the same phone (gated on patient SMS opt-out).
    # No-op for non-whatsapp channels.
    sms_fallback:    bool              = False

    @field_validator("variants")
    @classmethod
    def _unique_variant_ids(cls, vs: list[CampaignStepVariant]) -> list[CampaignStepVariant]:
        ids = [v.variant_id for v in vs]
        if len(set(ids)) != len(ids):
            raise ValueError("variant_id must be unique within a step")
        return vs


# ── Campaign ────────────────────────────────────────────────────────────────


AUDIENCE_KINDS = Literal["SEGMENT", "STATIC_LIST", "TRIGGER_ONLY"]
TRIGGER_KINDS  = Literal["EVENT", "CRON", "MANUAL"]
CAMPAIGN_STATUSES = Literal["DRAFT", "ACTIVE", "PAUSED", "ARCHIVED"]


class CampaignCreate(BaseModel):
    name:              str             = Field(..., max_length=200)
    description:       Optional[str]   = None
    audience_kind:     AUDIENCE_KINDS
    audience_ref_id:   Optional[UUID]  = None
    trigger_kind:      TRIGGER_KINDS
    trigger_config:    dict            = Field(default_factory=dict)
    steps:             list[CampaignStep] = Field(..., min_length=1, max_length=5)
    max_per_day:       int             = Field(500, ge=1,  le=10_000)
    quiet_hours_start: int             = Field(9,   ge=0,  le=23)
    quiet_hours_end:   int             = Field(21,  ge=1,  le=24)
    throttle_days:     int             = Field(14,  ge=0,  le=365)
    start_at:          Optional[datetime] = None
    end_at:            Optional[datetime] = None

    @model_validator(mode="after")
    def _check_audience_ref(self) -> "CampaignCreate":
        # SEGMENT and STATIC_LIST require an audience_ref_id; TRIGGER_ONLY
        # explicitly disallows one (it's defined by trigger_config alone).
        if self.audience_kind in ("SEGMENT", "STATIC_LIST") and not self.audience_ref_id:
            raise ValueError(
                f"audience_kind={self.audience_kind} requires audience_ref_id",
            )
        if self.audience_kind == "TRIGGER_ONLY" and self.audience_ref_id:
            raise ValueError(
                "audience_kind=TRIGGER_ONLY must NOT have audience_ref_id",
            )
        return self

    @model_validator(mode="after")
    def _check_quiet_hours(self) -> "CampaignCreate":
        if self.quiet_hours_start >= self.quiet_hours_end:
            raise ValueError("quiet_hours_start must be < quiet_hours_end")
        return self

    @model_validator(mode="after")
    def _check_step_indices(self) -> "CampaignCreate":
        # Indices must be 0, 1, ... contiguous starting at 0.
        expected = list(range(len(self.steps)))
        actual   = sorted(s.step_index for s in self.steps)
        if actual != expected:
            raise ValueError(
                f"step_index sequence must be {expected} got {actual}",
            )
        # Step 0 must have delay_hours=0.
        step0 = next((s for s in self.steps if s.step_index == 0), None)
        if step0 and step0.delay_hours != 0:
            raise ValueError("step 0 must have delay_hours=0 (fires at enrollment)")
        return self


class CampaignUpdate(BaseModel):
    name:              Optional[str]   = None
    description:       Optional[str]   = None
    max_per_day:       Optional[int]   = Field(None, ge=1, le=10_000)
    quiet_hours_start: Optional[int]   = Field(None, ge=0, le=23)
    quiet_hours_end:   Optional[int]   = Field(None, ge=1, le=24)
    throttle_days:     Optional[int]   = Field(None, ge=0, le=365)
    end_at:            Optional[datetime] = None


class CampaignResponse(BaseModel):
    id:                UUID
    branch_id:         UUID
    name:              str
    description:       Optional[str]
    status:            CAMPAIGN_STATUSES
    audience_kind:     AUDIENCE_KINDS
    audience_ref_id:   Optional[UUID]
    trigger_kind:      TRIGGER_KINDS
    trigger_config:    dict
    steps:             list[dict]
    max_per_day:       int
    quiet_hours_start: int
    quiet_hours_end:   int
    throttle_days:     int
    start_at:          Optional[datetime]
    end_at:            Optional[datetime]
    created_at:        datetime
    updated_at:        datetime
    model_config = ConfigDict(from_attributes=True)


class CampaignPerformance(BaseModel):
    """Returned by GET /campaigns/{id}/performance."""
    campaign_id:        UUID
    enrolled_count:     int
    sends_total:        int
    sends_by_status:    dict[str, int]   # SENT / FAILED / SKIPPED
    sends_by_channel:   dict[str, int]   # whatsapp / email / sms
    skip_reasons:       dict[str, int]   # quiet_hours, throttled, opted_out, ...
    engagement:         dict[str, int]   # DELIVERED / READ / CLICKED / BOUNCED
    conversions:        int
    attributed_revenue: float
    # Per (step_index, variant_id) breakdown: dict keyed "step:variant" →
    # {sends, engagements, conversions}. Lets the report surface
    # "variant A converts 8%, variant B converts 3% on step 0".
    variant_breakdown:  dict[str, dict[str, int]] = Field(default_factory=dict)
    # Fallback-chain stats: how many WABA failures triggered an SMS retry,
    # and of those, how many succeeded. Both 0 if no campaign step has
    # sms_fallback=True.
    fallback_attempts:  int = 0
    fallback_succeeded: int = 0
