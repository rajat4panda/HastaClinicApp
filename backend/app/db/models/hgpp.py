"""
HGPP (HASTA Growth & Performance Plan) doctor-pay models — S31-02.

Three tables that digitise the HGPP incentive workbook:

  HgppRateCard          per-branch scheme config (Rate Card sheet)
  HgppParticipant       which staff are on the scheme + base salary
  HgppMonthlyRecord     per (staff, month): manual inputs + lock snapshot

Design notes
------------
**Why the rate card is one JSONB config, not normalised slab tables.**
The scheme is a document the owner tunes as a whole (rates + three slab
tables + gates). Normalising slabs into rows buys nothing — no query
ever filters "slabs above ₹700k" — and costs a three-table edit UX.
JSONB + a pure-Python parser (hgpp_calc.RateCardConfig.from_jsonb) keeps
the calc unit-testable and the config atomic. Same call as
lead_allocation_rules.criteria (073).

**Why manual inputs and the lock snapshot share one row.**
They have identical identity (staff, month) and identical lifecycle:
inputs are edited while the month is OPEN; at lock the computed
breakdown is frozen alongside them. Two tables would need a join on
every worksheet read for zero flexibility gain.

**Why LOCKED months store the whole breakdown.**
"A month, once paid, never changes." After lock we NEVER recompute from
payments — rate-card edits, back-dated payments, invoice fixes must not
move a paid month. The snapshot (breakdown_jsonb + the derived cash
figures) IS the statement of record; live recomputation is only for
OPEN months. This mirrors StaffPayoutStatement's rationale (S14).
"""
from __future__ import annotations

import enum

from sqlalchemy import (
    Boolean, Column, Date, DateTime, ForeignKey, Index, Integer,
    Numeric, String, Text, UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship

from .base import Base, TimestampMixin, UUIDMixin


class HgppMonthStatus(str, enum.Enum):
    OPEN = "OPEN"
    LOCKED = "LOCKED"


class HgppRateCard(UUIDMixin, TimestampMixin, Base):
    """Rate Card sheet — the tuneable scheme, versioned by effective_from.

    "Only one ACTIVE per branch" partial unique index lives in raw SQL in
    migration 077 (declarative SQLAlchemy can't express it portably —
    same note as commission_rules).
    """
    __tablename__ = "hgpp_rate_cards"

    branch_id      = Column(UUID(as_uuid=True),
                            ForeignKey("branches.id", ondelete="CASCADE"),
                            nullable=False, index=True)
    name           = Column(String(120), nullable=False,
                            default="HGPP Rate Card", server_default="HGPP Rate Card")
    # Shape documented in hgpp_calc.RateCardConfig.from_jsonb
    config         = Column(JSONB, nullable=False)
    is_active      = Column(Boolean, nullable=False, default=True,
                            server_default="true")
    effective_from = Column(Date, nullable=False)
    note           = Column(Text, nullable=True)


class HgppParticipant(UUIDMixin, TimestampMixin, Base):
    """A staff member on the HGPP scheme, with their monthly base salary.

    Base salary lives here (not on the rate card) so adding a doctor
    doesn't version the whole scheme. Locked months snapshot the salary,
    so later salary edits don't rewrite paid history.
    """
    __tablename__ = "hgpp_participants"
    __table_args__ = (
        UniqueConstraint("branch_id", "staff_id", name="uq_hgpp_participant"),
    )

    branch_id           = Column(UUID(as_uuid=True),
                                 ForeignKey("branches.id", ondelete="CASCADE"),
                                 nullable=False, index=True)
    staff_id            = Column(UUID(as_uuid=True),
                                 ForeignKey("users.id", ondelete="RESTRICT"),
                                 nullable=False)
    base_salary_monthly = Column(Numeric(12, 2), nullable=False, default=0,
                                 server_default="0")
    is_active           = Column(Boolean, nullable=False, default=True,
                                 server_default="true")
    joined_from         = Column(Date, nullable=True)

    staff = relationship("User", foreign_keys=[staff_id], lazy="selectin")


class HgppMonthlyRecord(UUIDMixin, TimestampMixin, Base):
    """One Doctor-sheet row: (staff, month) manual inputs + lock snapshot.

    ``month`` is always the first day of the month.

    While OPEN: only the manual-input columns are authoritative; the cash
    figures and earnings are computed live by hgpp_service.
    When LOCKED: collected/packages/procedures/base_salary/breakdown are
    frozen copies of the computation at lock time.
    """
    __tablename__ = "hgpp_monthly_records"
    __table_args__ = (
        UniqueConstraint("branch_id", "staff_id", "month",
                         name="uq_hgpp_month_record"),
        Index("ix_hgpp_records_branch_month", "branch_id", "month"),
    )

    branch_id = Column(UUID(as_uuid=True),
                       ForeignKey("branches.id", ondelete="CASCADE"),
                       nullable=False)
    staff_id  = Column(UUID(as_uuid=True),
                       ForeignKey("users.id", ondelete="RESTRICT"),
                       nullable=False, index=True)
    month     = Column(Date, nullable=False)

    # ── MONTHLY INPUTS (manual, editable while OPEN) ────────────────────
    consults_seen    = Column(Integer, nullable=False, default=0, server_default="0")
    conversion_pct   = Column(Numeric(6, 4), nullable=False, default=0, server_default="0")
    repeat_patients  = Column(Integer, nullable=False, default=0, server_default="0")
    google_reviews   = Column(Integer, nullable=False, default=0, server_default="0")
    videos           = Column(Integer, nullable=False, default=0, server_default="0")
    camps            = Column(Integer, nullable=False, default=0, server_default="0")
    satisfaction_pct = Column(Numeric(6, 4), nullable=False, default=0, server_default="0")
    responses        = Column(Integer, nullable=False, default=0, server_default="0")

    # ── Lock lifecycle ──────────────────────────────────────────────────
    # VARCHAR + CHECK (not a PG enum) — see migration 077 / 066-068 learnings.
    status    = Column(String(10), nullable=False,
                       default=HgppMonthStatus.OPEN.value,
                       server_default=HgppMonthStatus.OPEN.value)
    locked_at = Column(DateTime(timezone=True), nullable=True)
    locked_by = Column(UUID(as_uuid=True),
                       ForeignKey("users.id", ondelete="SET NULL"),
                       nullable=True)
    note      = Column(Text, nullable=True)

    # ── LOCK SNAPSHOT (NULL while OPEN) ─────────────────────────────────
    snap_collected       = Column(Numeric(14, 2), nullable=True)
    snap_packages_done   = Column(Integer, nullable=True)
    snap_procedures_done = Column(Integer, nullable=True)
    snap_base_salary     = Column(Numeric(12, 2), nullable=True)
    snap_total_take_home = Column(Numeric(12, 2), nullable=True)
    snap_incentive_only  = Column(Numeric(12, 2), nullable=True)
    # Full component breakdown (MonthEarnings.as_dict) + rate card id used.
    snap_breakdown       = Column(JSONB, nullable=True)

    staff  = relationship("User", foreign_keys=[staff_id], lazy="selectin")
    locker = relationship("User", foreign_keys=[locked_by])
