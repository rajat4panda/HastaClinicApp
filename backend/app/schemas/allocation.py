"""Pydantic schemas for the lead allocation engine (S17-A)."""
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

STRATEGIES = {"ROUND_ROBIN", "LOAD_BALANCED", "FIXED"}


class AllocationCriteria(BaseModel):
    """Matching conditions. Every field optional; empty = match all."""
    sources: list[str] | None = None
    service_category_ids: list[UUID] | None = None
    min_score: int | None = Field(default=None, ge=0, le=100)

    def to_jsonb(self) -> dict:
        out: dict = {}
        if self.sources:
            out["sources"] = self.sources
        if self.service_category_ids:
            out["service_category_ids"] = [str(c) for c in self.service_category_ids]
        if self.min_score is not None:
            out["min_score"] = self.min_score
        return out


class AllocationRuleCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    branch_id: UUID | None = None          # None = global rule
    is_active: bool = True
    priority: int = Field(default=100, ge=0, le=10_000)
    criteria: AllocationCriteria = Field(default_factory=AllocationCriteria)
    strategy: str = "ROUND_ROBIN"
    user_pool: list[UUID] = Field(..., min_length=1)
    max_active_leads: int | None = Field(default=None, ge=1)
    reassign_idle_hours: int | None = Field(default=None, ge=1)

    @field_validator("strategy")
    @classmethod
    def _strategy_known(cls, v: str) -> str:
        if v not in STRATEGIES:
            raise ValueError(f"strategy must be one of {sorted(STRATEGIES)}")
        return v


class AllocationRuleUpdate(BaseModel):
    """Partial update — every field optional. is_active toggles included."""
    name: str | None = Field(default=None, min_length=1, max_length=120)
    is_active: bool | None = None
    priority: int | None = Field(default=None, ge=0, le=10_000)
    criteria: AllocationCriteria | None = None
    strategy: str | None = None
    user_pool: list[UUID] | None = Field(default=None, min_length=1)
    max_active_leads: int | None = Field(default=None, ge=1)
    reassign_idle_hours: int | None = Field(default=None, ge=1)

    @field_validator("strategy")
    @classmethod
    def _strategy_known(cls, v: str | None) -> str | None:
        if v is not None and v not in STRATEGIES:
            raise ValueError(f"strategy must be one of {sorted(STRATEGIES)}")
        return v


class AllocationRuleOut(BaseModel):
    id: UUID
    branch_id: UUID | None
    name: str
    is_active: bool
    priority: int
    criteria: dict
    strategy: str
    user_pool: list[UUID]
    max_active_leads: int | None
    reassign_idle_hours: int | None
    last_assigned_user_id: UUID | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ── Assignment bodies ────────────────────────────────────────────────────────


class LeadAssignBody(BaseModel):
    """owner_id=None explicitly unassigns."""
    owner_id: UUID | None = None


class BulkAssignBody(BaseModel):
    lead_ids: list[UUID] = Field(..., min_length=1, max_length=500)
    owner_id: UUID | None = None           # all leads → one user
    user_ids: list[UUID] | None = None     # distribute round-robin


class BulkAssignResult(BaseModel):
    assigned: int
    skipped_lead_ids: list[str]
    total_requested: int


class WorkloadRow(BaseModel):
    user_id: UUID
    full_name: str
    role: str
    by_stage: dict[str, int]
    total: int
