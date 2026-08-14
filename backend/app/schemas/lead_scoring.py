"""Pydantic schemas for the lead scoring module (S12)."""
from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


SCORE_BUCKETS = {"COLD", "WARM", "HOT", "VERY_HOT"}


class ScoreFactorOut(BaseModel):
    """One explanation line shown alongside the lead score."""
    category: str       # recency | source | engagement | interest | penalty | override
    factor:   str       # short machine-readable label, e.g. "source_referral"
    points:   int       # can be negative for penalties


class LeadScoreOut(BaseModel):
    """Score breakdown for one lead.

    Returned both by the dedicated score endpoint and embedded in
    ``LeadOut`` so list views show the score inline without an extra
    round-trip.
    """
    model_config = ConfigDict(from_attributes=True)

    lead_id:        UUID
    score:          int = Field(ge=0, le=100)
    bucket:         str
    factors:        list[ScoreFactorOut] = Field(default_factory=list)
    updated_at:     datetime | None = None


class LeadScoreBatchRecomputeResponse(BaseModel):
    """Returned by the manual recompute endpoint."""
    scanned:  int
    changed:  int
    promoted: int      # how many leads moved up a bucket
    branch_id: UUID | None = None
