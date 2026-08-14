"""
LeadAllocationRule model — S17-A.

A routing rule the allocation engine evaluates when a lead arrives
without an explicit owner. Mirrors migration 073_lead_allocation —
see that file's docstring for the full design rationale.

Quick reference
---------------
criteria (JSONB)        — {"sources": [...], "service_category_ids": [...],
                           "min_score": int}; empty dict matches everything.
strategy                — ROUND_ROBIN | LOAD_BALANCED | FIXED (varchar+CHECK,
                          mirrored as a str-enum here for the Python side).
user_pool (UUID[])      — ORDERED assignee candidates.
max_active_leads        — per-user cap over OPEN stages; NULL = uncapped.
reassign_idle_hours     — opt-in idle-lead rotation for the Celery sweep.
last_assigned_user_id   — round-robin pointer, persisted on the rule.
branch_id NULL          — global rule.
"""
from __future__ import annotations

import enum

from sqlalchemy import Boolean, Column, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID

from .base import Base, TimestampMixin, UUIDMixin


class AllocationStrategy(str, enum.Enum):
    ROUND_ROBIN   = "ROUND_ROBIN"
    LOAD_BALANCED = "LOAD_BALANCED"
    FIXED         = "FIXED"


class LeadAllocationRule(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "lead_allocation_rules"

    branch_id = Column(
        UUID(as_uuid=True),
        ForeignKey("branches.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    name      = Column(String(120), nullable=False)
    is_active = Column(Boolean, nullable=False, default=True, server_default="true")
    # Lower number = evaluated first. Branch rules outrank global rules at
    # equal priority (engine-side ordering, not DB-side).
    priority  = Column(Integer, nullable=False, default=100, server_default="100")

    criteria  = Column(JSONB, nullable=False, default=dict, server_default="{}")
    # Plain string column (CHECK-constrained in the migration) — NOT a PG
    # enum, deliberately. See 073 docstring.
    strategy  = Column(String(20), nullable=False,
                       default=AllocationStrategy.ROUND_ROBIN.value,
                       server_default=AllocationStrategy.ROUND_ROBIN.value)

    user_pool           = Column(ARRAY(UUID(as_uuid=True)), nullable=False)
    max_active_leads    = Column(Integer, nullable=True)
    reassign_idle_hours = Column(Integer, nullable=True)

    last_assigned_user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<LeadAllocationRule {self.name} [{self.strategy}] pool={len(self.user_pool or [])}>"
