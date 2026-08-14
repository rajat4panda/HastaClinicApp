"""
Staff incentive engine — orchestration service (S14-02).

The service does five things:

1. ``accrue_for_invoice``      — walk a finalized invoice's lines and
                                  create per-(line, staff) ACCRUAL events.
                                  Idempotent on (invoice_item_id, staff_id).
2. ``reverse_for_invoice``     — walk a refunded invoice's accrued events
                                  and emit matching REVERSAL events.
3. ``record_adjustment``       — explicit manual correction (audited).
4. ``finalize_period``         — close an OPEN period, freeze events,
                                  generate StaffPayoutStatement rows.
5. ``live_earnings_for_staff`` — read-side aggregation; this is the
                                  query that powers the therapist
                                  dashboard.

Why accrue at INVOICE_FINALIZED, not at payment capture
-------------------------------------------------------
Finalization is the moment the invoice's numbering and amounts lock
(see S2-04). Until then, line edits are still expected — accruing
earlier would mean we'd need a "the line changed, recompute" feedback
loop, which is exactly the cache-staleness mess this design avoids.
A FINALIZED line's amounts cannot change; the accrual is safe.

Why reverse on REFUND, not on PAYMENT_REFUNDED
----------------------------------------------
A refund maps cleanly to the invoice. A PAYMENT_REFUNDED event could be
a partial — e.g. EMI installment 1 refunded but 2 not yet collected.
For v1 we use ``payment_intent.refunded`` (full refund only) as the
trigger and reverse the full set of accruals against the invoice.
Partial refunds become S14.5 once we know they happen.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import and_, case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.appointment import Appointment
from app.db.models.incentive import (
    CommissionEvent,
    CommissionEventStatus,
    CommissionEventType,
    CommissionRule,
    CommissionRuleKind,
    PayoutPeriod,
    PayoutPeriodStatus,
    StaffPayoutStatement,
)
from app.db.models.invoice import Invoice, InvoiceItem
from app.db.models.user import User, UserRole
from app.services.commission_rules import (
    RuleError,
    RuleInput,
    evaluate,
    evaluate_reversal,
    resolve_service_category,
)

logger = logging.getLogger(__name__)


# ─── Domain exceptions ─────────────────────────────────────────────────────


class IncentiveError(Exception):
    """Domain-level incentive exception that endpoints map to 4xx."""


class PeriodClosedError(IncentiveError):
    """An operation tried to mutate a FINALIZED period."""


class NoActiveRuleError(IncentiveError):
    """No ACTIVE commission rule for the branch."""


# ─── Service ───────────────────────────────────────────────────────────────


class IncentiveService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    # ── Accrual ────────────────────────────────────────────────────────────

    async def accrue_for_invoice(self, invoice_id: UUID) -> list[CommissionEvent]:
        """Walk the invoice's lines and create accrual events.

        Returns the list of newly-created (or updated) events. Idempotent —
        re-running on a freshly-modified invoice updates existing rows in
        place rather than duplicating.

        The caller is responsible for committing the session.
        """
        invoice = await self.db.get(Invoice, invoice_id)
        if invoice is None:
            raise IncentiveError("invoice not found")

        # Pull lines + the source appointment (for fallback attendee).
        items_stmt = select(InvoiceItem).where(InvoiceItem.invoice_id == invoice.id)
        items = list((await self.db.execute(items_stmt)).scalars().all())
        if not items:
            return []

        # Resolve the branch's active rule.
        rule = await self._active_rule(invoice.branch_id)
        if rule is None:
            raise NoActiveRuleError(
                f"no ACTIVE commission rule for branch {invoice.branch_id}"
            )

        # Cache the source appointment doctor for fallback.
        appt_doctor_id: Optional[UUID] = None
        if invoice.appointment_id:
            appt = await self.db.get(Appointment, invoice.appointment_id)
            if appt is not None:
                appt_doctor_id = appt.doctor_id

        # Resolve the current OPEN period for this branch.
        period = await self._open_period_for(invoice.branch_id)

        accrued_at = invoice.finalized_at or datetime.now(timezone.utc)

        # S15.8 — Build a (service_code → category_name) cache for this
        # branch by joining Services with their ServiceCategory. The
        # category-aware path produces a much more accurate label than
        # the prefix sniffer used as a fallback below. We do this once,
        # outside the per-item loop, since it's the same query for
        # every line on this invoice.
        from app.db.models.service import Service, ServiceCategory  # local import to avoid top-level coupling
        svc_rows = (await self.db.execute(
            select(Service.name, Service.id, ServiceCategory.name)
            .join(ServiceCategory, ServiceCategory.id == Service.category_id, isouter=True)
            .where(Service.branch_id == invoice.branch_id, Service.is_active.is_(True))
        )).all()
        # Two indexes — by lowercased service NAME and by lowercased service code if
        # we ever add that column. The line's `description` is the matching key
        # for now, since `service_code` on invoice items can be sparse.
        cat_by_svc_name: dict[str, str] = {}
        for svc_name, _svc_id, cat_name in svc_rows:
            if svc_name and cat_name:
                cat_by_svc_name[svc_name.strip().lower()] = cat_name.strip().lower()

        out: list[CommissionEvent] = []
        for item in items:
            # Skip zero-value lines (memberships, freebies). They have no
            # base to commission against and add noise to the audit log.
            if (item.total_amount or Decimal(0)) <= 0:
                continue

            staff_id = item.performed_by or appt_doctor_id
            if staff_id is None:
                # Unattributed — surfaced in the branch dashboard as
                # "unattributed_revenue". v1 does NOT create a placeholder
                # event; the rollup query reads the raw lines.
                continue

            # Need the staff's role to drive the rule.
            staff = await self.db.get(User, staff_id)
            if staff is None:
                continue

            base = self._line_base_amount(item)
            # S15.8 — Category resolution. Prefer the catalogue match
            # (description→service→category), fall back to the legacy
            # prefix sniffer when nothing's catalogued.
            category = None
            if item.description:
                category = cat_by_svc_name.get(item.description.strip().lower())
            if category is None:
                category = resolve_service_category(
                    item.item_type.value if hasattr(item.item_type, "value") else str(item.item_type),
                    item.service_code,
                )

            try:
                result = evaluate(
                    rule.kind.value if hasattr(rule.kind, "value") else str(rule.kind),
                    rule.weights_jsonb or {},
                    RuleInput(
                        staff_role        = staff.role.value if hasattr(staff.role, "value") else str(staff.role),
                        service_category  = category,
                        base_amount       = base,
                    ),
                )
            except RuleError as exc:
                logger.exception("Rule evaluation failed for invoice_item=%s: %s",
                                 item.id, exc)
                continue

            if result.commission_amount == 0:
                # Zero-pct role — record nothing. The audit story is
                # "this role doesn't earn commission", which is captured
                # in the rule's weights.
                continue

            event = await self._upsert_accrual(
                branch_id        = invoice.branch_id,
                staff_id         = staff_id,
                invoice_id       = invoice.id,
                invoice_item_id  = item.id,
                rule_id          = rule.id,
                base_amount      = base,
                pct              = result.pct,
                commission_amount = result.commission_amount,
                service_category = category,
                payout_period_id = period.id if period else None,
                accrued_at       = accrued_at,
            )
            out.append(event)

        return out

    # ── Reversal ───────────────────────────────────────────────────────────

    async def reverse_for_invoice(self, invoice_id: UUID) -> list[CommissionEvent]:
        """Emit REVERSAL events matching the ACCRUAL events on this invoice.

        Does NOT mutate the original ACCRUAL rows. The pair (ACCRUAL,
        REVERSAL) preserves the audit trail; aggregates net them out.
        Idempotent — re-running does not create duplicate reversals.
        """
        invoice = await self.db.get(Invoice, invoice_id)
        if invoice is None:
            raise IncentiveError("invoice not found")

        accruals_stmt = select(CommissionEvent).where(
            CommissionEvent.invoice_id == invoice.id,
            CommissionEvent.event_type == CommissionEventType.ACCRUAL,
        )
        accruals = list((await self.db.execute(accruals_stmt)).scalars().all())

        if not accruals:
            return []

        # Existing reversal lookup — for idempotency.
        existing_reversal_stmt = select(CommissionEvent.reverses_event_id).where(
            CommissionEvent.invoice_id == invoice.id,
            CommissionEvent.event_type == CommissionEventType.REVERSAL,
        )
        already_reversed = {
            r for r in (await self.db.execute(existing_reversal_stmt)).scalars().all()
        }

        period = await self._open_period_for(invoice.branch_id)
        now = datetime.now(timezone.utc)

        out: list[CommissionEvent] = []
        for acc in accruals:
            if acc.id in already_reversed:
                continue
            # Reuse the original pct so accrual + reversal sums to zero.
            res = evaluate_reversal(
                original_pct    = acc.pct,
                refunded_amount = acc.base_amount,
            )
            ev = CommissionEvent(
                branch_id         = acc.branch_id,
                staff_id          = acc.staff_id,
                invoice_id        = invoice.id,
                invoice_item_id   = acc.invoice_item_id,
                rule_id           = acc.rule_id,
                reverses_event_id = acc.id,
                event_type        = CommissionEventType.REVERSAL,
                status            = CommissionEventStatus.PENDING,
                base_amount       = res.base_amount,
                pct               = res.pct,
                commission_amount = res.commission_amount,
                service_category  = acc.service_category,
                payout_period_id  = period.id if period else None,
                accrued_at        = now,
                note              = f"Reversal of accrual {acc.id}",
            )
            self.db.add(ev)
            out.append(ev)

        if out:
            await self.db.flush()
        return out

    # ── Adjustment (manual) ────────────────────────────────────────────────

    async def record_adjustment(
        self,
        *,
        branch_id:  UUID,
        staff_id:   UUID,
        amount:     Decimal,
        reason:     str,
        period_id:  Optional[UUID] = None,
        recorded_by: Optional[UUID] = None,
    ) -> CommissionEvent:
        """One-off ADJUSTMENT against a staff's balance. Audited via ``note``."""
        if not reason or len(reason.strip()) < 3:
            raise IncentiveError("adjustment requires a non-trivial reason")

        target_period = (
            await self.db.get(PayoutPeriod, period_id)
            if period_id is not None
            else await self._open_period_for(branch_id)
        )
        if target_period is not None and target_period.status == PayoutPeriodStatus.FINALIZED:
            raise PeriodClosedError(
                "cannot record adjustment against a FINALIZED period; create "
                "the adjustment in the current OPEN period instead"
            )

        author = f" by {recorded_by}" if recorded_by else ""
        ev = CommissionEvent(
            branch_id         = branch_id,
            staff_id          = staff_id,
            invoice_id        = None,
            invoice_item_id   = None,
            rule_id           = None,
            reverses_event_id = None,
            event_type        = CommissionEventType.ADJUSTMENT,
            status            = CommissionEventStatus.PENDING,
            base_amount       = Decimal("0.00"),     # adjustments have no base
            pct               = Decimal("0.00"),     # adjustments have no pct
            commission_amount = Decimal(str(amount)),
            service_category  = None,
            payout_period_id  = target_period.id if target_period else None,
            accrued_at        = datetime.now(timezone.utc),
            note              = f"{reason.strip()}{author}",
        )
        self.db.add(ev)
        await self.db.flush()
        return ev

    # ── Period management ─────────────────────────────────────────────────

    async def open_period_if_needed(
        self,
        branch_id: UUID,
        *,
        today: Optional[date] = None,
    ) -> PayoutPeriod:
        """Idempotently ensure an OPEN period exists for the branch.

        Default window is the calendar month containing ``today``. Once a
        period is closed and the calendar rolls into the next month, this
        opens the next one.
        """
        today = today or date.today()
        existing = await self._open_period_for(branch_id)
        if existing is not None:
            return existing

        start = today.replace(day=1)
        # Roll to first of next month
        if start.month == 12:
            next_month = start.replace(year=start.year + 1, month=1)
        else:
            next_month = start.replace(month=start.month + 1)

        period = PayoutPeriod(
            branch_id          = branch_id,
            start_date         = start,
            end_date_exclusive = next_month,
            status             = PayoutPeriodStatus.OPEN,
        )
        self.db.add(period)
        await self.db.flush()
        return period

    async def finalize_period(
        self,
        period_id: UUID,
        *,
        finalized_by: Optional[UUID] = None,
        note: Optional[str] = None,
    ) -> tuple[PayoutPeriod, list[StaffPayoutStatement]]:
        """Close a period: freeze events, generate statements, lock totals.

        Re-running on an already-FINALIZED period is a no-op (returns the
        existing period + statements). The caller is responsible for
        committing the session.
        """
        period = await self.db.get(PayoutPeriod, period_id)
        if period is None:
            raise IncentiveError("period not found")
        if period.status == PayoutPeriodStatus.FINALIZED:
            stmts_q = select(StaffPayoutStatement).where(
                StaffPayoutStatement.payout_period_id == period.id
            )
            existing = list((await self.db.execute(stmts_q)).scalars().all())
            return period, existing

        # Gather all events on this period — sum by staff.
        evs_q = select(CommissionEvent).where(
            CommissionEvent.payout_period_id == period.id
        )
        events = list((await self.db.execute(evs_q)).scalars().all())

        per_staff: dict[UUID, dict[str, Any]] = {}
        for ev in events:
            row = per_staff.setdefault(ev.staff_id, {
                "accrual_count":     0,
                "reversal_count":    0,
                "adjustment_count":  0,
                "total_accrued":     Decimal("0.00"),
                "total_reversals":   Decimal("0.00"),
                "total_adjustments": Decimal("0.00"),
            })
            if ev.event_type == CommissionEventType.ACCRUAL:
                row["accrual_count"] += 1
                row["total_accrued"]  = (row["total_accrued"] + ev.commission_amount).quantize(Decimal("0.01"))
            elif ev.event_type == CommissionEventType.REVERSAL:
                row["reversal_count"] += 1
                row["total_reversals"] = (row["total_reversals"] + ev.commission_amount).quantize(Decimal("0.01"))
            else:  # ADJUSTMENT
                row["adjustment_count"] += 1
                row["total_adjustments"] = (row["total_adjustments"] + ev.commission_amount).quantize(Decimal("0.01"))

        statements: list[StaffPayoutStatement] = []
        for staff_id, row in per_staff.items():
            staff = await self.db.get(User, staff_id)
            if staff is None:
                logger.warning("Skipping payout statement for missing staff %s", staff_id)
                continue
            total_payable = (
                row["total_accrued"]
                + row["total_reversals"]      # already negative
                + row["total_adjustments"]
            ).quantize(Decimal("0.01"))

            stmt = StaffPayoutStatement(
                payout_period_id   = period.id,
                branch_id          = period.branch_id,
                staff_id           = staff_id,
                staff_role         = staff.role.value if hasattr(staff.role, "value") else str(staff.role),
                staff_full_name    = staff.full_name,
                accrual_count      = row["accrual_count"],
                reversal_count     = row["reversal_count"],
                adjustment_count   = row["adjustment_count"],
                total_accrued      = row["total_accrued"],
                total_reversals    = row["total_reversals"],
                total_adjustments  = row["total_adjustments"],
                total_payable      = total_payable,
            )
            self.db.add(stmt)
            statements.append(stmt)

        # Roll up to the period.
        period_accrued    = sum((s.total_accrued    for s in statements), Decimal("0.00"))
        period_reversals  = sum((s.total_reversals  for s in statements), Decimal("0.00"))
        period_adjustments = sum((s.total_adjustments for s in statements), Decimal("0.00"))
        period.total_accrued    = period_accrued
        period.total_reversals  = period_reversals
        period.total_payable    = (period_accrued + period_reversals + period_adjustments).quantize(Decimal("0.01"))
        period.staff_count      = len(statements)
        period.status           = PayoutPeriodStatus.FINALIZED
        period.finalized_at     = datetime.now(timezone.utc)
        period.finalized_by     = finalized_by
        if note:
            period.note = note

        # Mark every PENDING event in this period as PAID.
        for ev in events:
            if ev.status == CommissionEventStatus.PENDING:
                ev.status = CommissionEventStatus.PAID

        await self.db.flush()
        return period, statements

    # ── Read paths ────────────────────────────────────────────────────────

    async def live_earnings_for_staff(
        self,
        staff_id: UUID,
    ) -> dict[str, Any]:
        """Return the "earned so far this month" payload.

        Aggregates over events in the staff's current OPEN period.
        Sub-50ms on a 10k-event table thanks to the
        (staff_id, accrued_at) index.
        """
        # Find the staff's branch — they only ever earn against their primary.
        staff = await self.db.get(User, staff_id)
        if staff is None:
            raise IncentiveError("staff not found")

        period = await self._open_period_for(staff.branch_id)
        period_id = period.id if period else None
        period_start = period.start_date if period else None
        period_end = period.end_date_exclusive if period else None

        if period is None:
            return {
                "staff_id": staff_id,
                "period_id": None,
                "period_start": None,
                "period_end": None,
                "accrual_count": 0,
                "reversal_count": 0,
                "total_accrued": Decimal("0.00"),
                "total_reversals": Decimal("0.00"),
                "total_payable": Decimal("0.00"),
                "recent_events": [],
            }

        # Sum by event type in one round-trip.
        sums_q = select(
            CommissionEvent.event_type,
            func.count(CommissionEvent.id),
            func.coalesce(func.sum(CommissionEvent.commission_amount), Decimal("0")),
        ).where(
            CommissionEvent.staff_id == staff_id,
            CommissionEvent.payout_period_id == period_id,
        ).group_by(CommissionEvent.event_type)
        rows = (await self.db.execute(sums_q)).all()

        accrual_count = reversal_count = 0
        total_accrued = Decimal("0.00")
        total_reversals = Decimal("0.00")
        total_adjustments = Decimal("0.00")
        for et, count, amt in rows:
            et_val = et.value if hasattr(et, "value") else et
            if et_val == "ACCRUAL":
                accrual_count = count
                total_accrued = Decimal(str(amt)).quantize(Decimal("0.01"))
            elif et_val == "REVERSAL":
                reversal_count = count
                total_reversals = Decimal(str(amt)).quantize(Decimal("0.01"))
            else:
                total_adjustments = Decimal(str(amt)).quantize(Decimal("0.01"))

        total_payable = (total_accrued + total_reversals + total_adjustments).quantize(Decimal("0.01"))

        # Last 5 events for the activity strip.
        recent_q = (
            select(CommissionEvent)
            .where(
                CommissionEvent.staff_id == staff_id,
                CommissionEvent.payout_period_id == period_id,
            )
            .order_by(CommissionEvent.accrued_at.desc())
            .limit(5)
        )
        recent = list((await self.db.execute(recent_q)).scalars().all())

        return {
            "staff_id": staff_id,
            "period_id": period_id,
            "period_start": period_start,
            "period_end": period_end,
            "accrual_count": accrual_count,
            "reversal_count": reversal_count,
            "total_accrued": total_accrued,
            "total_reversals": total_reversals,
            "total_payable": total_payable,
            "recent_events": recent,
        }

    async def branch_summary(self, branch_id: UUID) -> dict[str, Any]:
        """Branch-level rollup for the management dashboard."""
        period = await self._open_period_for(branch_id)
        if period is None:
            return {
                "branch_id": branch_id,
                "period_id": None,
                "period_start": None,
                "period_end": None,
                "total_accrued": Decimal("0.00"),
                "total_reversals": Decimal("0.00"),
                "total_payable": Decimal("0.00"),
                "staff_with_earnings": 0,
                "unattributed_revenue": Decimal("0.00"),
                "leaderboard": [],
            }

        # Leaderboard: per-staff sums within the OPEN period.
        leaderboard_q = (
            select(
                CommissionEvent.staff_id,
                User.full_name,
                User.role,
                func.coalesce(func.sum(CommissionEvent.commission_amount), Decimal("0")),
                func.count(CommissionEvent.id),
            )
            .join(User, User.id == CommissionEvent.staff_id)
            .where(
                CommissionEvent.branch_id == branch_id,
                CommissionEvent.payout_period_id == period.id,
            )
            .group_by(CommissionEvent.staff_id, User.full_name, User.role)
        )
        leaderboard_rows = (await self.db.execute(leaderboard_q)).all()
        leaderboard = sorted(
            [
                {
                    "staff_id":      sid,
                    "full_name":     name,
                    "role":          role.value if hasattr(role, "value") else str(role),
                    "total_payable": Decimal(str(amt)).quantize(Decimal("0.01")),
                    "event_count":   count,
                }
                for sid, name, role, amt, count in leaderboard_rows
            ],
            key=lambda r: r["total_payable"],
            reverse=True,
        )

        total_accrued   = sum((r["total_payable"] for r in leaderboard if r["total_payable"] > 0),
                              Decimal("0.00"))
        total_reversals = sum((r["total_payable"] for r in leaderboard if r["total_payable"] < 0),
                              Decimal("0.00"))
        total_payable   = sum((r["total_payable"] for r in leaderboard), Decimal("0.00")).quantize(Decimal("0.01"))

        # Unattributed: invoice lines whose performed_by is NULL AND whose
        # invoice has no source appointment doctor. These are revenue
        # the engine can't currently commission against. Surfaced so
        # management knows the value at stake.
        unattributed_q = (
            select(func.coalesce(func.sum(InvoiceItem.total_amount), Decimal("0")))
            .join(Invoice, Invoice.id == InvoiceItem.invoice_id)
            .outerjoin(Appointment, Appointment.id == Invoice.appointment_id)
            .where(
                Invoice.branch_id == branch_id,
                Invoice.finalized_at >= datetime.combine(period.start_date, datetime.min.time(),
                                                        tzinfo=timezone.utc),
                Invoice.finalized_at < datetime.combine(period.end_date_exclusive, datetime.min.time(),
                                                       tzinfo=timezone.utc),
                InvoiceItem.performed_by.is_(None),
                Appointment.doctor_id.is_(None),
                InvoiceItem.total_amount > 0,
            )
        )
        unattributed = Decimal(str((await self.db.execute(unattributed_q)).scalar() or 0)).quantize(Decimal("0.01"))

        return {
            "branch_id":            branch_id,
            "period_id":            period.id,
            "period_start":         period.start_date,
            "period_end":           period.end_date_exclusive,
            "total_accrued":        total_accrued.quantize(Decimal("0.01")),
            "total_reversals":      total_reversals.quantize(Decimal("0.01")),
            "total_payable":        total_payable,
            "staff_with_earnings":  len(leaderboard),
            "unattributed_revenue": unattributed,
            "leaderboard":          leaderboard,
        }

    async def category_breakdown(
        self,
        branch_id:  UUID,
        *,
        period_id:  Optional[UUID] = None,
    ) -> dict[str, Any]:
        """Aggregate commission events for a period, grouped by service_category.

        S15.8 — powers the CommissionBreakdownChart on the Incentives page.

        When ``period_id`` is None, defaults to the branch's OPEN period.
        Returns shape:
            {
                "branch_id":    UUID,
                "period_id":    UUID | None,
                "period_label": str | None,
                "total_payable": Decimal,
                "rows": [
                    {
                        "category": str,           # e.g. "laser"; "_uncategorised" for None
                        "accrued":  Decimal,
                        "reversals": Decimal,
                        "payable":  Decimal,
                        "event_count": int,
                    },
                    ...sorted by payable DESC
                ]
            }
        """
        # Resolve period
        if period_id is None:
            period = await self._open_period_for(branch_id)
        else:
            period = await self.db.get(PayoutPeriod, period_id)
            if period is None or period.branch_id != branch_id:
                raise IncentiveError("period not found in this branch")

        if period is None:
            return {
                "branch_id":     branch_id,
                "period_id":     None,
                "period_label":  None,
                "total_payable": Decimal("0.00"),
                "rows":          [],
            }

        # Aggregate by service_category. Treat NULL as a distinct bucket
        # so the UI can show "uncategorised" volume as the human-actionable
        # signal it is.
        category_col = func.coalesce(
            CommissionEvent.service_category, "_uncategorised"
        )
        agg_q = (
            select(
                category_col.label("category"),
                func.sum(
                    case(
                        (CommissionEvent.event_type == CommissionEventType.ACCRUAL,
                         CommissionEvent.commission_amount),
                        else_=Decimal(0),
                    )
                ).label("accrued"),
                func.sum(
                    case(
                        (CommissionEvent.event_type == CommissionEventType.REVERSAL,
                         CommissionEvent.commission_amount),
                        else_=Decimal(0),
                    )
                ).label("reversals"),
                func.sum(CommissionEvent.commission_amount).label("payable"),
                func.count(CommissionEvent.id).label("event_count"),
            )
            .where(
                CommissionEvent.branch_id == branch_id,
                CommissionEvent.payout_period_id == period.id,
            )
            .group_by(category_col)
            .order_by(func.sum(CommissionEvent.commission_amount).desc())
        )
        rows_raw = (await self.db.execute(agg_q)).all()

        rows = []
        total_payable = Decimal("0.00")
        for row in rows_raw:
            payable = Decimal(str(row.payable or 0)).quantize(Decimal("0.01"))
            total_payable += payable
            rows.append({
                "category":    row.category,
                "accrued":     Decimal(str(row.accrued or 0)).quantize(Decimal("0.01")),
                "reversals":   Decimal(str(row.reversals or 0)).quantize(Decimal("0.01")),
                "payable":     payable,
                "event_count": int(row.event_count or 0),
            })

        return {
            "branch_id":     branch_id,
            "period_id":     period.id,
            "period_label":  f"{period.start_date.isoformat()} – {period.end_date_exclusive.isoformat()}",
            "total_payable": total_payable,
            "rows":          rows,
        }

    # ── Internal helpers ──────────────────────────────────────────────────

    async def _active_rule(self, branch_id: UUID) -> Optional[CommissionRule]:
        stmt = (
            select(CommissionRule)
            .where(
                CommissionRule.branch_id == branch_id,
                CommissionRule.is_active.is_(True),
            )
            .limit(1)
        )
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def _open_period_for(self, branch_id: UUID) -> Optional[PayoutPeriod]:
        stmt = (
            select(PayoutPeriod)
            .where(
                PayoutPeriod.branch_id == branch_id,
                PayoutPeriod.status == PayoutPeriodStatus.OPEN,
            )
            .limit(1)
        )
        return (await self.db.execute(stmt)).scalar_one_or_none()

    def _line_base_amount(self, item: InvoiceItem) -> Decimal:
        """Commission base: line total minus taxes.

        Tax-exclusive — therapists don't earn commission on the GST the
        clinic collects on the patient's behalf. Falls back to
        ``total_amount`` when ``taxable_amt`` is unset (very old invoices).
        """
        base = item.taxable_amt if item.taxable_amt and item.taxable_amt > 0 else item.total_amount
        return Decimal(str(base or 0)).quantize(Decimal("0.01"))

    async def _upsert_accrual(
        self,
        *,
        branch_id:        UUID,
        staff_id:         UUID,
        invoice_id:       UUID,
        invoice_item_id:  int,
        rule_id:          UUID,
        base_amount:      Decimal,
        pct:              Decimal,
        commission_amount: Decimal,
        service_category: Optional[str],
        payout_period_id: Optional[UUID],
        accrued_at:       datetime,
    ) -> CommissionEvent:
        """Insert-or-update on (invoice_item_id, staff_id).

        The composite unique index makes a naive INSERT race-safe. We
        check first to keep the common case branchless; on collision we
        update in place.
        """
        existing_q = select(CommissionEvent).where(
            CommissionEvent.invoice_item_id == invoice_item_id,
            CommissionEvent.staff_id        == staff_id,
            CommissionEvent.event_type      == CommissionEventType.ACCRUAL,
        )
        existing = (await self.db.execute(existing_q)).scalar_one_or_none()
        if existing is not None:
            existing.base_amount       = base_amount
            existing.pct               = pct
            existing.commission_amount = commission_amount
            existing.service_category  = service_category
            existing.rule_id           = rule_id
            existing.payout_period_id  = payout_period_id or existing.payout_period_id
            existing.accrued_at        = accrued_at
            await self.db.flush()
            return existing

        ev = CommissionEvent(
            branch_id         = branch_id,
            staff_id          = staff_id,
            invoice_id        = invoice_id,
            invoice_item_id   = invoice_item_id,
            rule_id           = rule_id,
            event_type        = CommissionEventType.ACCRUAL,
            status            = CommissionEventStatus.PENDING,
            base_amount       = base_amount,
            pct               = pct,
            commission_amount = commission_amount,
            service_category  = service_category,
            payout_period_id  = payout_period_id,
            accrued_at        = accrued_at,
        )
        self.db.add(ev)
        try:
            await self.db.flush()
        except IntegrityError:
            # Concurrent insert raced past our pre-check.
            await self.db.rollback()
            existing = (await self.db.execute(existing_q)).scalar_one_or_none()
            if existing is None:
                raise IncentiveError("concurrent insert collision on commission accrual")
            return existing
        return ev
