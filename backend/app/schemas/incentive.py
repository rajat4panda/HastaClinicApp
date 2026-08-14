"""Pydantic schemas for the Staff Incentive Engine (S14)."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


RULE_KINDS    = {"FLAT_BY_ROLE", "SERVICE_CATEGORY_TIERED"}
EVENT_TYPES   = {"ACCRUAL", "REVERSAL", "ADJUSTMENT"}
EVENT_STATUSES = {"PENDING", "PAID", "VOIDED"}
PERIOD_STATUSES = {"OPEN", "FINALIZED"}


# ─── CommissionRule ─────────────────────────────────────────────────────────

class CommissionRuleCreate(BaseModel):
    name:           str = Field(..., min_length=1, max_length=120)
    kind:           str
    weights_jsonb:  dict[str, Any]
    effective_from: date | None = None

    @field_validator("kind")
    @classmethod
    def _kind_valid(cls, v: str) -> str:
        if v not in RULE_KINDS:
            raise ValueError(f"kind must be one of {sorted(RULE_KINDS)}")
        return v


class CommissionRuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:             UUID
    branch_id:      UUID
    name:           str
    kind:           str
    weights_jsonb:  dict[str, Any]
    is_active:      bool
    effective_from: date
    created_at:     datetime


# ─── PayoutPeriod ───────────────────────────────────────────────────────────

class PayoutPeriodCreate(BaseModel):
    start_date:         date
    end_date_exclusive: date

    @field_validator("end_date_exclusive")
    @classmethod
    def _end_after_start(cls, v: date, info) -> date:
        start = info.data.get("start_date")
        if start and v <= start:
            raise ValueError("end_date_exclusive must be after start_date")
        return v


class PayoutPeriodFinalize(BaseModel):
    note: str | None = None


class PayoutPeriodOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:                 UUID
    branch_id:          UUID
    start_date:         date
    end_date_exclusive: date
    status:             str
    finalized_at:       datetime | None = None
    finalized_by:       UUID | None     = None
    total_accrued:      Decimal
    total_reversals:    Decimal
    total_payable:      Decimal
    staff_count:        int
    note:               str | None = None
    created_at:         datetime


# ─── CommissionEvent ────────────────────────────────────────────────────────

class CommissionEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:                 UUID
    branch_id:          UUID
    staff_id:           UUID
    invoice_id:         UUID | None  = None
    invoice_item_id:    int  | None  = None
    rule_id:            UUID | None  = None
    reverses_event_id:  UUID | None  = None
    event_type:         str
    status:             str
    base_amount:        Decimal
    pct:                Decimal
    commission_amount:  Decimal
    service_category:   str | None = None
    payout_period_id:   UUID | None = None
    accrued_at:         datetime
    note:               str | None = None


class CommissionAdjustment(BaseModel):
    """Body for POST /incentives/adjustments — manual correction."""
    staff_id:    UUID
    amount:      Decimal      # positive credit; negative debit
    reason:      str = Field(..., min_length=3, max_length=500)
    # Optional: when set, the adjustment is scoped to a specific period;
    # otherwise it lands in the current OPEN period.
    period_id:   UUID | None = None


# ─── StaffPayoutStatement ──────────────────────────────────────────────────

class StaffPayoutStatementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:                 UUID
    payout_period_id:   UUID
    branch_id:          UUID
    staff_id:           UUID
    staff_role:         str
    staff_full_name:    str
    accrual_count:      int
    reversal_count:     int
    adjustment_count:   int
    total_accrued:      Decimal
    total_reversals:    Decimal
    total_adjustments:  Decimal
    total_payable:      Decimal
    note:               str | None = None
    created_at:         datetime


# ─── Live "earned so far" summary ──────────────────────────────────────────

class StaffLiveEarnings(BaseModel):
    """The /me/incentives/live response — what therapists see on their dashboard."""
    staff_id:           UUID
    period_id:          UUID | None
    period_start:       date | None
    period_end:         date | None
    accrual_count:      int
    reversal_count:     int
    total_accrued:      Decimal
    total_reversals:    Decimal
    total_payable:      Decimal     # accrued - reversals + adjustments
    # Top 5 most recent events for the activity strip on the dashboard
    recent_events:      list[CommissionEventOut] = Field(default_factory=list)


class BranchIncentiveSummary(BaseModel):
    """Branch-wide rollup for the management dashboard."""
    branch_id:           UUID
    period_id:           UUID | None
    period_start:        date | None
    period_end:          date | None
    total_accrued:       Decimal
    total_reversals:     Decimal
    total_payable:       Decimal
    staff_with_earnings: int
    unattributed_revenue: Decimal   # invoice lines with no performed_by
    # Per-staff leaderboard rows, sorted by total_payable DESC
    leaderboard:         list[dict[str, Any]] = Field(default_factory=list)
