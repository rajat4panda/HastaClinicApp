"""
Staff incentive engine models — S14-01.

Four tables that together implement per-line commission attribution:

  CommissionRule        per-branch tuneable: role/category → percent
  CommissionEvent       per (invoice_line, staff) accrual ledger row
  PayoutPeriod          the month or week window
  StaffPayoutStatement  per-staff totals within a closed period

Design notes
------------

**Why a ledger of events instead of a denormalised "earned_so_far" column.**
A denormalised column would need invalidation on every refund, every
adjustment, every rule edit. The events table is the source of truth; live
"earned this month" dashboards aggregate over the (small) set of OPEN-period
events for the relevant staff. The query is sub-50ms with the right index;
the denormalisation cost is not worth the cache-staleness risk.

**Why a separate StaffPayoutStatement instead of an aggregate query.**
At month close the clinic generates a *physical* statement per staff that
gets signed off by payroll. After close the events table is the audit log;
the statement is the document. Recomputing from events after the fact would
silently change the document — not OK for payroll.

**Why a soft FK on invoice_id / invoice_item_id (RESTRICT, not CASCADE).**
A FINALIZED invoice that has paid out commission cannot be deleted without
first reversing the commission. CASCADE would let a stale invoice deletion
silently wipe the commission audit trail. RESTRICT forces the operator to
think about it.
"""
from __future__ import annotations

import enum

from sqlalchemy import (
    Column, Date, DateTime, Enum, ForeignKey, Index, Integer, Numeric, String,
    Text, Boolean, UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship

from .base import Base, TimestampMixin, UUIDMixin


# ─── Enums ──────────────────────────────────────────────────────────────────

class CommissionRuleKind(str, enum.Enum):
    FLAT_BY_ROLE             = "FLAT_BY_ROLE"
    SERVICE_CATEGORY_TIERED  = "SERVICE_CATEGORY_TIERED"


class CommissionEventType(str, enum.Enum):
    ACCRUAL    = "ACCRUAL"
    REVERSAL   = "REVERSAL"
    ADJUSTMENT = "ADJUSTMENT"


class CommissionEventStatus(str, enum.Enum):
    PENDING = "PENDING"
    PAID    = "PAID"
    VOIDED  = "VOIDED"


class PayoutPeriodStatus(str, enum.Enum):
    OPEN      = "OPEN"
    FINALIZED = "FINALIZED"


# ─── CommissionRule ─────────────────────────────────────────────────────────

class CommissionRule(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "commission_rules"
    # The "only one ACTIVE per branch" partial unique index lives in raw SQL
    # in the migration — declarative SQLAlchemy can't express it portably.

    branch_id      = Column(UUID(as_uuid=True),
                            ForeignKey("branches.id", ondelete="CASCADE"),
                            nullable=False)
    name           = Column(String(120), nullable=False)
    kind           = Column(Enum(CommissionRuleKind,
                                 name="commission_rule_kind", create_type=False),
                            nullable=False)
    # Shape depends on ``kind``:
    #   FLAT_BY_ROLE              : {"DOCTOR": 12, "FRONT_DESK": 0, ...}
    #   SERVICE_CATEGORY_TIERED   : {"DOCTOR": {"laser": 10, "_default": 8}, ...}
    weights_jsonb  = Column(JSONB, nullable=False)
    is_active      = Column(Boolean, nullable=False, default=True,
                            server_default="true")
    effective_from = Column(Date, nullable=False)


# ─── PayoutPeriod ───────────────────────────────────────────────────────────

class PayoutPeriod(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "payout_periods"
    __table_args__ = (
        Index("ix_payout_periods_branch_dates", "branch_id", "start_date"),
        # "one OPEN per branch" partial unique lives in raw SQL (migration).
    )

    branch_id          = Column(UUID(as_uuid=True),
                                ForeignKey("branches.id", ondelete="CASCADE"),
                                nullable=False)
    start_date         = Column(Date, nullable=False)
    end_date_exclusive = Column(Date, nullable=False)
    status             = Column(Enum(PayoutPeriodStatus,
                                     name="payout_period_status", create_type=False),
                                nullable=False,
                                default=PayoutPeriodStatus.OPEN,
                                server_default=PayoutPeriodStatus.OPEN.value)
    finalized_at       = Column(DateTime(timezone=True), nullable=True)
    finalized_by       = Column(UUID(as_uuid=True),
                                ForeignKey("users.id", ondelete="SET NULL"),
                                nullable=True)
    total_accrued      = Column(Numeric(14, 2), nullable=False, default=0,
                                server_default="0")
    total_reversals    = Column(Numeric(14, 2), nullable=False, default=0,
                                server_default="0")
    total_payable      = Column(Numeric(14, 2), nullable=False, default=0,
                                server_default="0")
    staff_count        = Column(Integer, nullable=False, default=0,
                                server_default="0")
    note               = Column(Text, nullable=True)

    finalizer = relationship("User", foreign_keys=[finalized_by])


# ─── CommissionEvent ────────────────────────────────────────────────────────

class CommissionEvent(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "commission_events"
    __table_args__ = (
        # The ACCRUAL uniqueness partial index lives in raw SQL (migration).
        Index("ix_commission_events_staff_accrued", "staff_id", "accrued_at"),
        Index("ix_commission_events_branch_accrued", "branch_id", "accrued_at"),
    )

    branch_id          = Column(UUID(as_uuid=True),
                                ForeignKey("branches.id", ondelete="CASCADE"),
                                nullable=False)
    staff_id           = Column(UUID(as_uuid=True),
                                ForeignKey("users.id", ondelete="RESTRICT"),
                                nullable=False)
    invoice_id         = Column(UUID(as_uuid=True),
                                ForeignKey("invoices.id", ondelete="RESTRICT"),
                                nullable=True)
    invoice_item_id    = Column(Integer,
                                ForeignKey("invoice_items.id", ondelete="RESTRICT"),
                                nullable=True)
    rule_id            = Column(UUID(as_uuid=True),
                                ForeignKey("commission_rules.id", ondelete="SET NULL"),
                                nullable=True)
    reverses_event_id  = Column(UUID(as_uuid=True),
                                ForeignKey("commission_events.id", ondelete="SET NULL"),
                                nullable=True)
    event_type         = Column(Enum(CommissionEventType,
                                     name="commission_event_type", create_type=False),
                                nullable=False)
    status             = Column(Enum(CommissionEventStatus,
                                     name="commission_event_status", create_type=False),
                                nullable=False,
                                default=CommissionEventStatus.PENDING,
                                server_default=CommissionEventStatus.PENDING.value)
    base_amount        = Column(Numeric(12, 2), nullable=False)
    pct                = Column(Numeric(5, 2), nullable=False)
    commission_amount  = Column(Numeric(12, 2), nullable=False)
    service_category   = Column(String(80), nullable=True)
    payout_period_id   = Column(UUID(as_uuid=True),
                                ForeignKey("payout_periods.id", ondelete="SET NULL"),
                                nullable=True)
    accrued_at         = Column(DateTime(timezone=True), nullable=False)
    note               = Column(Text, nullable=True)

    staff      = relationship("User", foreign_keys=[staff_id])
    invoice    = relationship("Invoice", foreign_keys=[invoice_id])
    rule       = relationship("CommissionRule", foreign_keys=[rule_id])
    period     = relationship("PayoutPeriod", foreign_keys=[payout_period_id])


# ─── StaffPayoutStatement ──────────────────────────────────────────────────

class StaffPayoutStatement(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "staff_payout_statements"
    __table_args__ = (
        UniqueConstraint("payout_period_id", "staff_id",
                         name="uq_payout_statement_period_staff"),
        Index("ix_payout_statements_staff", "staff_id", "created_at"),
    )

    payout_period_id   = Column(UUID(as_uuid=True),
                                ForeignKey("payout_periods.id", ondelete="CASCADE"),
                                nullable=False)
    branch_id          = Column(UUID(as_uuid=True),
                                ForeignKey("branches.id", ondelete="CASCADE"),
                                nullable=False)
    staff_id           = Column(UUID(as_uuid=True),
                                ForeignKey("users.id", ondelete="RESTRICT"),
                                nullable=False)
    staff_role         = Column(String(40), nullable=False)
    staff_full_name    = Column(String(200), nullable=False)
    accrual_count      = Column(Integer, nullable=False, default=0, server_default="0")
    reversal_count     = Column(Integer, nullable=False, default=0, server_default="0")
    adjustment_count   = Column(Integer, nullable=False, default=0, server_default="0")
    total_accrued      = Column(Numeric(12, 2), nullable=False, default=0,
                                server_default="0")
    total_reversals    = Column(Numeric(12, 2), nullable=False, default=0,
                                server_default="0")
    total_adjustments  = Column(Numeric(12, 2), nullable=False, default=0,
                                server_default="0")
    total_payable      = Column(Numeric(12, 2), nullable=False, default=0,
                                server_default="0")
    note               = Column(Text, nullable=True)

    period = relationship("PayoutPeriod", foreign_keys=[payout_period_id])
    staff  = relationship("User", foreign_keys=[staff_id])
