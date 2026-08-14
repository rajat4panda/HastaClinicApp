"""
HGPP doctor-pay engine — orchestration service. S31-03.

Responsibilities
----------------
1. Rate card get/put (with the workbook's defaults as the unsaved template).
2. Participant management (doctors on the scheme + base salary).
3. Cash-basis derivation from the payments ledger:
     collected(doctor, month)      = Σ SUCCESS payments in month on
                                     invoices attributed to the doctor
     packages_done(doctor, month)  = PACKAGE_PURCHASE lines on invoices
                                     whose COMPLETING payment lands in month
     procedures_done(...)          = SERVICE lines likewise, excluding
                                     consultation services
4. Live month computation (hgpp_calc) for OPEN months.
5. Lock / unlock — snapshot the breakdown; locked months never recompute.
6. Payout statement (month × all participants) and FY year summary.

The "Completes item?" translation
---------------------------------
The workbook's Payments Log has a manual "Completes item?" column: the
payment that fully settles a package/procedure carries Yes, and the unit
counts in THAT month. In the platform we derive it: order an invoice's
SUCCESS payments by (business_date, created_at); the first payment at
which the running total reaches the invoice's total_amount is the
completing payment. Partial payments therefore contribute to `collected`
in their own months while the unit lands in the completion month —
byte-identical to the sheet's intent, minus the manual column.

Consultation vs procedure
-------------------------
The sheet counts "Procedures done" from Type = Procedure only;
consultations are a separate type and earn no per-unit incentive. In the
platform both are SERVICE invoice lines, so we exclude lines whose
description or service category name contains "consult"
(case-insensitive). Stated default — override by renaming categories.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.hgpp import (
    HgppMonthlyRecord,
    HgppMonthStatus,
    HgppParticipant,
    HgppRateCard,
)
from app.db.models.invoice import Invoice, InvoiceItem, InvoiceItemType, InvoiceStatus
from app.db.models.payment import Payment, PaymentStatus
from app.db.models.user import User, UserRole
from app.services.hgpp_calc import (
    MonthEarnings,
    MonthFacts,
    RateCardConfig,
    compute_month,
    default_rate_card_jsonb,
)

logger = logging.getLogger(__name__)

ZERO = Decimal("0")


# ─── Domain exceptions ──────────────────────────────────────────────────────

class HgppError(Exception):
    """Domain-level HGPP exception that endpoints map to 4xx."""


class MonthLockedError(HgppError):
    """An operation tried to mutate a LOCKED month."""


class NotParticipantError(HgppError):
    """Staff is not an active HGPP participant."""


# ─── Date helpers ───────────────────────────────────────────────────────────

def month_floor(d: date) -> date:
    return d.replace(day=1)


def next_month(d: date) -> date:
    return date(d.year + 1, 1, 1) if d.month == 12 else date(d.year, d.month + 1, 1)


def fy_months(fy_start: date) -> list[date]:
    """12 first-of-month dates starting at fy_start (Apr–Mar by default)."""
    months, m = [], month_floor(fy_start)
    for _ in range(12):
        months.append(m)
        m = next_month(m)
    return months


def _payment_when(p: Payment) -> Optional[date]:
    """Cash-recognition date: business_date, else parsed payment_date."""
    if p.business_date is not None:
        return p.business_date
    try:
        return datetime.strptime(str(p.payment_date)[:10], "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None


def _is_consultation(item: InvoiceItem) -> bool:
    text = f"{item.description or ''} {item.service_code or ''}".lower()
    return "consult" in text


# ─── Service ────────────────────────────────────────────────────────────────

class HgppService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    # ── Rate card ───────────────────────────────────────────────────────

    async def get_rate_card(self, branch_id: UUID) -> dict[str, Any]:
        card = await self._active_card(branch_id)
        if card is None:
            return {
                "id": None,
                "branch_id": str(branch_id),
                "name": "HGPP Rate Card (workbook defaults — not saved)",
                "config": default_rate_card_jsonb(),
                "is_active": False,
                "effective_from": None,
                "is_persisted": False,
            }
        return {
            "id": str(card.id),
            "branch_id": str(card.branch_id),
            "name": card.name,
            "config": card.config,
            "is_active": card.is_active,
            "effective_from": card.effective_from.isoformat(),
            "is_persisted": True,
        }

    async def put_rate_card(
        self, branch_id: UUID, config: dict[str, Any],
        name: str, effective_from: date, note: Optional[str] = None,
    ) -> HgppRateCard:
        """Save a new ACTIVE card, deactivating the previous one.

        Versioned, not edited in place: locked months snapshot the card id
        they were computed with, so the history must survive.
        """
        # Validate by parsing — raises on garbage shapes.
        RateCardConfig.from_jsonb(config)

        current = await self._active_card(branch_id)
        if current is not None:
            current.is_active = False
            self.db.add(current)
            await self.db.flush()   # release the partial-unique slot first

        card = HgppRateCard(
            branch_id=branch_id, name=name, config=config,
            is_active=True, effective_from=effective_from, note=note,
        )
        self.db.add(card)
        await self.db.flush()
        return card

    async def _active_card(self, branch_id: UUID) -> Optional[HgppRateCard]:
        stmt = (
            select(HgppRateCard)
            .where(HgppRateCard.branch_id == branch_id,
                   HgppRateCard.is_active.is_(True))
            .limit(1)
        )
        return (await self.db.execute(stmt)).scalars().first()

    # ── Participants ────────────────────────────────────────────────────

    async def list_participants(self, branch_id: UUID) -> list[HgppParticipant]:
        stmt = (
            select(HgppParticipant)
            .where(HgppParticipant.branch_id == branch_id)
            .order_by(HgppParticipant.created_at)
        )
        return list((await self.db.execute(stmt)).scalars().all())

    async def upsert_participant(
        self, branch_id: UUID, staff_id: UUID,
        base_salary_monthly: Decimal, is_active: bool = True,
    ) -> HgppParticipant:
        staff = await self.db.get(User, staff_id)
        if staff is None:
            raise HgppError("staff not found")

        stmt = select(HgppParticipant).where(
            HgppParticipant.branch_id == branch_id,
            HgppParticipant.staff_id == staff_id,
        )
        row = (await self.db.execute(stmt)).scalars().first()
        if row is None:
            row = HgppParticipant(
                branch_id=branch_id, staff_id=staff_id,
                base_salary_monthly=base_salary_monthly, is_active=is_active,
                joined_from=date.today().replace(day=1),
            )
        else:
            row.base_salary_monthly = base_salary_monthly
            row.is_active = is_active
        self.db.add(row)
        await self.db.flush()
        return row

    async def eligible_staff(self, branch_id: UUID) -> list[User]:
        """Doctors of the branch — the candidate pool for participants."""
        stmt = (
            select(User)
            .where(User.branch_id == branch_id, User.role == UserRole.DOCTOR)
            .order_by(User.full_name)
        )
        return list((await self.db.execute(stmt)).scalars().all())

    # ── Cash-basis derivation ───────────────────────────────────────────

    async def cash_facts(
        self, branch_id: UUID, months: list[date],
    ) -> dict[tuple[Optional[UUID], date], dict[str, Any]]:
        """Derive {(doctor_id | None, month): {collected, packages_done,
        procedures_done, billed}} for the given months.

        doctor_id None = "Clinic (shared)" — invoices with no attributed
        doctor (pharmacy walk-ins etc.), exactly the sheet's shared row.

        One pass over payments + one over invoice items; volumes are
        clinic-scale (thousands/mo), fine to fold in Python. Completion
        detection needs running totals per invoice which SQL window
        functions could do, but the Python fold is simpler to verify
        against the sheet and trivially unit-tested.
        """
        if not months:
            return {}
        span_start, span_end = months[0], next_month(months[-1])
        month_set = set(months)

        # All SUCCESS payments for the branch in the span, with invoice attribution.
        pay_stmt = (
            select(Payment, Invoice.doctor_id, Invoice.total_amount,
                   Invoice.id.label("inv_id"))
            .join(Invoice, Invoice.id == Payment.invoice_id)
            .where(
                Payment.branch_id == branch_id,
                Payment.status == PaymentStatus.SUCCESS,
            )
            .order_by(Payment.business_date, Payment.created_at)
        )
        rows = (await self.db.execute(pay_stmt)).all()

        out: dict[tuple[Optional[UUID], date], dict[str, Any]] = {}

        def bucket(doc: Optional[UUID], m: date) -> dict[str, Any]:
            key = (doc, m)
            if key not in out:
                out[key] = {"collected": ZERO, "packages_done": 0,
                            "procedures_done": 0, "billed": ZERO}
            return out[key]

        # Pass 1 — collected per (doctor, month) + completion month per invoice.
        running: dict[UUID, Decimal] = {}
        completing_month: dict[UUID, date] = {}
        inv_doctor: dict[UUID, Optional[UUID]] = {}
        inv_total: dict[UUID, Decimal] = {}

        for payment, doctor_id, total_amount, inv_id in rows:
            when = _payment_when(payment)
            if when is None:
                continue
            m = month_floor(when)
            inv_doctor[inv_id] = doctor_id
            inv_total[inv_id] = Decimal(total_amount or 0)

            if m in month_set:
                bucket(doctor_id, m)["collected"] += Decimal(payment.amount or 0)

            prev = running.get(inv_id, ZERO)
            now = prev + Decimal(payment.amount or 0)
            running[inv_id] = now
            total = inv_total[inv_id]
            if inv_id not in completing_month and total > ZERO and now >= total:
                completing_month[inv_id] = m   # the sheet's "Completes item? = Yes"

        # Pass 2 — unit counts land in the completion month.
        completed_in_span = [
            iid for iid, m in completing_month.items() if m in month_set
        ]
        if completed_in_span:
            item_stmt = select(InvoiceItem).where(
                InvoiceItem.invoice_id.in_(completed_in_span),
                InvoiceItem.item_type.in_(
                    [InvoiceItemType.SERVICE, InvoiceItemType.PACKAGE_PURCHASE]),
            )
            items = (await self.db.execute(item_stmt)).scalars().all()
            for item in items:
                m = completing_month[item.invoice_id]
                doc = inv_doctor.get(item.invoice_id)
                b = bucket(doc, m)
                qty = int(Decimal(item.quantity or 1))
                if item.item_type == InvoiceItemType.PACKAGE_PURCHASE:
                    b["packages_done"] += qty
                elif not _is_consultation(item):
                    b["procedures_done"] += qty

        # Billed (all FINALIZED/PAID invoices dated in span) — for the
        # Year Summary outstanding figure only.
        billed_stmt = (
            select(Invoice.doctor_id, Invoice.invoice_date, Invoice.total_amount)
            .where(
                Invoice.branch_id == branch_id,
                Invoice.status.in_([
                    InvoiceStatus.CONFIRMED, InvoiceStatus.PAID,
                    InvoiceStatus.PARTIALLY_PAID,
                ]),
            )
        )
        for doctor_id, inv_date, total_amount in (await self.db.execute(billed_stmt)).all():
            try:
                d = datetime.strptime(str(inv_date)[:10], "%Y-%m-%d").date()
            except (ValueError, TypeError):
                continue
            m = month_floor(d)
            if m in month_set:
                bucket(doctor_id, m)["billed"] += Decimal(total_amount or 0)

        return out

    # ── Worksheet (the Doctor sheets, all participants × 12 months) ────

    async def worksheet(self, branch_id: UUID, fy_start: date) -> dict[str, Any]:
        months = fy_months(fy_start)
        participants = [p for p in await self.list_participants(branch_id) if p.is_active]
        card = await self.get_rate_card(branch_id)
        cfg = RateCardConfig.from_jsonb(card["config"])
        facts_map = await self.cash_facts(branch_id, months)
        records = await self._records_for(branch_id, months)

        doctors_out = []
        for p in participants:
            rows = []
            for m in months:
                rec = records.get((p.staff_id, m))
                rows.append(self._month_row(p, m, rec, facts_map, cfg))
            doctors_out.append({
                "staff_id": str(p.staff_id),
                "staff_name": getattr(p.staff, "full_name", None) or "—",
                "base_salary_monthly": str(p.base_salary_monthly),
                "months": rows,
            })

        return {
            "fy_start": fy_start.isoformat(),
            "months": [m.isoformat() for m in months],
            "rate_card": card,
            "doctors": doctors_out,
        }

    def _month_row(
        self,
        p: HgppParticipant,
        m: date,
        rec: Optional[HgppMonthlyRecord],
        facts_map: dict[tuple[Optional[UUID], date], dict[str, Any]],
        cfg: RateCardConfig,
    ) -> dict[str, Any]:
        """One Doctor-sheet row. LOCKED → return the frozen snapshot;
        OPEN → live computation from ledger + manual inputs."""
        if rec is not None and rec.status == HgppMonthStatus.LOCKED.value:
            return {
                "month": m.isoformat(),
                "status": "LOCKED",
                "locked_at": rec.locked_at.isoformat() if rec.locked_at else None,
                "inputs": self._inputs_dict(rec),
                "collected": str(rec.snap_collected or ZERO),
                "packages_done": rec.snap_packages_done or 0,
                "procedures_done": rec.snap_procedures_done or 0,
                "earnings": rec.snap_breakdown or {},
            }

        cash = facts_map.get((p.staff_id, m),
                             {"collected": ZERO, "packages_done": 0,
                              "procedures_done": 0})
        facts = MonthFacts(
            collected=cash["collected"],
            packages_done=cash["packages_done"],
            procedures_done=cash["procedures_done"],
            consults_seen=rec.consults_seen if rec else 0,
            conversion_pct=Decimal(rec.conversion_pct) if rec else ZERO,
            repeat_patients=rec.repeat_patients if rec else 0,
            google_reviews=rec.google_reviews if rec else 0,
            videos=rec.videos if rec else 0,
            camps=rec.camps if rec else 0,
            satisfaction_pct=Decimal(rec.satisfaction_pct) if rec else ZERO,
            responses=rec.responses if rec else 0,
        )
        earnings = compute_month(facts, Decimal(p.base_salary_monthly), cfg)
        return {
            "month": m.isoformat(),
            "status": "OPEN",
            "locked_at": None,
            "inputs": self._inputs_dict(rec),
            "collected": str(cash["collected"]),
            "packages_done": cash["packages_done"],
            "procedures_done": cash["procedures_done"],
            "earnings": earnings.as_dict(),
        }

    @staticmethod
    def _inputs_dict(rec: Optional[HgppMonthlyRecord]) -> dict[str, Any]:
        if rec is None:
            return {"consults_seen": 0, "conversion_pct": "0",
                    "repeat_patients": 0, "google_reviews": 0, "videos": 0,
                    "camps": 0, "satisfaction_pct": "0", "responses": 0}
        return {
            "consults_seen": rec.consults_seen,
            "conversion_pct": str(rec.conversion_pct),
            "repeat_patients": rec.repeat_patients,
            "google_reviews": rec.google_reviews,
            "videos": rec.videos,
            "camps": rec.camps,
            "satisfaction_pct": str(rec.satisfaction_pct),
            "responses": rec.responses,
        }

    async def _records_for(
        self, branch_id: UUID, months: list[date],
    ) -> dict[tuple[UUID, date], HgppMonthlyRecord]:
        stmt = select(HgppMonthlyRecord).where(
            HgppMonthlyRecord.branch_id == branch_id,
            HgppMonthlyRecord.month.in_(months),
        )
        rows = (await self.db.execute(stmt)).scalars().all()
        return {(r.staff_id, r.month): r for r in rows}

    # ── Monthly inputs ──────────────────────────────────────────────────

    async def put_monthly_inputs(
        self, branch_id: UUID, staff_id: UUID, month: date,
        inputs: dict[str, Any],
    ) -> HgppMonthlyRecord:
        month = month_floor(month)
        stmt = select(HgppMonthlyRecord).where(
            HgppMonthlyRecord.branch_id == branch_id,
            HgppMonthlyRecord.staff_id == staff_id,
            HgppMonthlyRecord.month == month,
        )
        rec = (await self.db.execute(stmt)).scalars().first()
        if rec is not None and rec.status == HgppMonthStatus.LOCKED.value:
            raise MonthLockedError(f"{month.isoformat()} is locked for this doctor")
        if rec is None:
            rec = HgppMonthlyRecord(branch_id=branch_id, staff_id=staff_id, month=month)

        for f in ("consults_seen", "repeat_patients", "google_reviews",
                  "videos", "camps", "responses"):
            if f in inputs and inputs[f] is not None:
                setattr(rec, f, max(0, int(inputs[f])))
        for f in ("conversion_pct", "satisfaction_pct"):
            if f in inputs and inputs[f] is not None:
                v = Decimal(str(inputs[f]))
                if not (ZERO <= v <= Decimal("1")):
                    raise HgppError(f"{f} must be between 0 and 1")
                setattr(rec, f, v)

        self.db.add(rec)
        await self.db.flush()
        return rec

    # ── Lock / unlock ───────────────────────────────────────────────────

    async def lock_month(
        self, branch_id: UUID, staff_id: UUID, month: date,
        locked_by: UUID, note: Optional[str] = None,
    ) -> HgppMonthlyRecord:
        """Freeze the month: compute now, snapshot forever."""
        month = month_floor(month)
        participants = {p.staff_id: p for p in await self.list_participants(branch_id)}
        p = participants.get(staff_id)
        if p is None:
            raise NotParticipantError("staff is not an HGPP participant")

        stmt = select(HgppMonthlyRecord).where(
            HgppMonthlyRecord.branch_id == branch_id,
            HgppMonthlyRecord.staff_id == staff_id,
            HgppMonthlyRecord.month == month,
        )
        rec = (await self.db.execute(stmt)).scalars().first()
        if rec is not None and rec.status == HgppMonthStatus.LOCKED.value:
            raise MonthLockedError("month already locked")
        if rec is None:
            rec = HgppMonthlyRecord(branch_id=branch_id, staff_id=staff_id, month=month)

        card = await self.get_rate_card(branch_id)
        cfg = RateCardConfig.from_jsonb(card["config"])
        facts_map = await self.cash_facts(branch_id, [month])
        row = self._month_row(p, month, rec, facts_map, cfg)

        rec.status = HgppMonthStatus.LOCKED.value
        rec.locked_at = datetime.now(timezone.utc)
        rec.locked_by = locked_by
        rec.note = note
        rec.snap_collected = Decimal(row["collected"])
        rec.snap_packages_done = row["packages_done"]
        rec.snap_procedures_done = row["procedures_done"]
        rec.snap_base_salary = Decimal(p.base_salary_monthly)
        rec.snap_total_take_home = Decimal(row["earnings"]["total_take_home"])
        rec.snap_incentive_only = Decimal(row["earnings"]["incentive_only"])
        rec.snap_breakdown = {**row["earnings"], "rate_card_id": card.get("id")}

        self.db.add(rec)
        await self.db.flush()
        return rec

    async def unlock_month(
        self, branch_id: UUID, staff_id: UUID, month: date, note: str,
    ) -> HgppMonthlyRecord:
        """SUPER_ADMIN-only escape hatch. Clears the snapshot; the month
        recomputes live again. The note is mandatory — it is the audit."""
        month = month_floor(month)
        stmt = select(HgppMonthlyRecord).where(
            HgppMonthlyRecord.branch_id == branch_id,
            HgppMonthlyRecord.staff_id == staff_id,
            HgppMonthlyRecord.month == month,
        )
        rec = (await self.db.execute(stmt)).scalars().first()
        if rec is None or rec.status != HgppMonthStatus.LOCKED.value:
            raise HgppError("month is not locked")
        rec.status = HgppMonthStatus.OPEN.value
        rec.note = f"[UNLOCKED] {note} | was locked at {rec.locked_at}"
        rec.locked_at = None
        rec.locked_by = None
        rec.snap_collected = None
        rec.snap_packages_done = None
        rec.snap_procedures_done = None
        rec.snap_base_salary = None
        rec.snap_total_take_home = None
        rec.snap_incentive_only = None
        rec.snap_breakdown = None
        self.db.add(rec)
        await self.db.flush()
        return rec

    # ── Payout statement (one month, all participants) ─────────────────

    async def payout_statement(self, branch_id: UUID, month: date) -> dict[str, Any]:
        month = month_floor(month)
        participants = [p for p in await self.list_participants(branch_id) if p.is_active]
        card = await self.get_rate_card(branch_id)
        cfg = RateCardConfig.from_jsonb(card["config"])
        facts_map = await self.cash_facts(branch_id, [month])
        records = await self._records_for(branch_id, [month])

        doctors = []
        for p in participants:
            rec = records.get((p.staff_id, month))
            row = self._month_row(p, month, rec, facts_map, cfg)
            doctors.append({
                "staff_id": str(p.staff_id),
                "staff_name": getattr(p.staff, "full_name", None) or "—",
                **row,
            })

        shared = facts_map.get((None, month),
                               {"collected": ZERO, "packages_done": 0,
                                "procedures_done": 0})
        return {
            "month": month.isoformat(),
            "doctors": doctors,
            "clinic_shared_collected": str(shared["collected"]),
        }

    # ── Year summary ────────────────────────────────────────────────────

    async def year_summary(self, branch_id: UUID, fy_start: date) -> dict[str, Any]:
        ws = await self.worksheet(branch_id, fy_start)
        months = [date.fromisoformat(m) for m in ws["months"]]
        facts_map = await self.cash_facts(branch_id, months)

        per_doctor = []
        combined_cost = ZERO
        attributed_collected = ZERO
        for doc in ws["doctors"]:
            collected = sum(Decimal(r["collected"]) for r in doc["months"])
            salary = sum(Decimal(r["earnings"].get("base_salary", "0")) for r in doc["months"])
            incentive = sum(Decimal(r["earnings"].get("incentive_only", "0")) for r in doc["months"])
            take_home = sum(Decimal(r["earnings"].get("total_take_home", "0")) for r in doc["months"])
            combined_cost += take_home
            attributed_collected += collected
            per_doctor.append({
                "staff_id": doc["staff_id"], "staff_name": doc["staff_name"],
                "annual_collected": str(collected), "annual_salary": str(salary),
                "annual_incentive": str(incentive), "annual_take_home": str(take_home),
            })

        shared_collected = sum(
            (v["collected"] for (doc, m), v in facts_map.items() if doc is None),
            ZERO,
        )
        # Include collected on invoices attributed to non-participant staff
        # in "shared/passive" as well — money the scheme doesn't pay on.
        participant_ids = {UUID(d["staff_id"]) for d in ws["doctors"]}
        passive_collected = sum(
            (v["collected"] for (doc, m), v in facts_map.items()
             if doc is not None and doc not in participant_ids),
            ZERO,
        )
        shared_total = shared_collected + passive_collected
        clinic_revenue = attributed_collected + shared_total
        total_billed = sum((v["billed"] for v in facts_map.values()), ZERO)
        outstanding = total_billed - clinic_revenue
        cost_pct = (combined_cost / clinic_revenue) if clinic_revenue > ZERO else None
        if cost_pct is None:
            status = "No revenue"
        elif cost_pct <= Decimal("0.35"):
            status = "Healthy"
        elif cost_pct <= Decimal("0.5"):
            status = "Watch"
        else:
            status = "Tight"

        monthly = []
        for m in months:
            m_take = ZERO
            for doc in ws["doctors"]:
                row = next(r for r in doc["months"] if r["month"] == m.isoformat())
                m_take += Decimal(row["earnings"].get("total_take_home", "0"))
            m_attr = sum(
                (v["collected"] for (doc, mm), v in facts_map.items()
                 if mm == m and doc in participant_ids),
                ZERO,
            )
            m_shared = sum(
                (v["collected"] for (doc, mm), v in facts_map.items()
                 if mm == m and (doc is None or doc not in participant_ids)),
                ZERO,
            )
            m_rev = m_attr + m_shared
            monthly.append({
                "month": m.isoformat(),
                "doctor_cost": str(m_take),
                "shared_collected": str(m_shared),
                "clinic_revenue": str(m_rev),
                "cost_pct": str(m_take / m_rev) if m_rev > ZERO else None,
            })

        return {
            "fy_start": fy_start.isoformat(),
            "per_doctor": per_doctor,
            "attributed_collected": str(attributed_collected),
            "shared_collected": str(shared_total),
            "clinic_revenue_collected": str(clinic_revenue),
            "total_billed": str(total_billed),
            "outstanding": str(outstanding),
            "combined_doctor_cost": str(combined_cost),
            "revenue_after_doctors": str(clinic_revenue - combined_cost),
            "doctor_cost_pct": str(cost_pct) if cost_pct is not None else None,
            "status": status,
            "monthly": monthly,
        }
