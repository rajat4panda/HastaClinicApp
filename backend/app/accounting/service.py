"""
AccountingService — Step 14

Provides:
  get_dsr(branch_id, date)           → Daily Sales Report (computed from invoices+payments)
  get_gst_summary(branch_id, y, m)   → Monthly GST breakdown by rate
  get_pl(branch_id, from_d, to_d)    → Simple P&L (revenue vs COGS)
  create_journal(...)                → Manual journal entry
  list_journals(branch_id, ...)      → Journal ledger
  get_trial_balance(branch_id, y, m) → Account balances from journal lines
  close_period(branch_id, y, m)      → Lock a month
"""
from __future__ import annotations

import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import and_, extract, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models.accounting import (
    AccountingPeriod, JournalEntry, JournalEntryLine,
    CHART_OF_ACCOUNTS, PAYMENT_MODE_TO_ACCOUNT,
)
from app.db.models.invoice import Invoice, InvoiceItem, InvoiceStatus
from app.db.models.payment import Payment, PaymentSplit, PaymentStatus

Q = Decimal("0.01")
D = lambda v: Decimal(str(v or 0)).quantize(Q, rounding=ROUND_HALF_UP)


# ── DSR ───────────────────────────────────────────────────────────────────────

async def get_dsr(
    session: AsyncSession, branch_id: UUID, report_date: datetime.date
) -> dict:
    """
    Daily Sales Report — aggregated from payments and invoices for one date.
    All amounts are ₹ Decimal, serialised as float for JSON.
    """
    # ── Payments for the day ──────────────────────────────────────────────────
    pay_result = await session.execute(
        select(Payment)
        .options(selectinload(Payment.splits), selectinload(Payment.invoice))
        .where(
            Payment.branch_id    == branch_id,
            Payment.business_date == report_date,
            Payment.status       == PaymentStatus.SUCCESS,
        )
    )
    payments = pay_result.scalars().all()

    collections: dict[str, Decimal] = {
        "CASH": D(0), "CARD": D(0), "UPI": D(0),
        "BANK_TRANSFER": D(0), "PACKAGE": D(0), "COMPLIMENTARY": D(0),
    }
    for pmt in payments:
        if pmt.splits:
            for sp in pmt.splits:
                mode = sp.payment_mode.value if hasattr(sp.payment_mode, "value") else str(sp.payment_mode)
                collections[mode] = collections.get(mode, D(0)) + D(sp.amount)
        else:
            mode = pmt.payment_mode.value if hasattr(pmt.payment_mode, "value") else str(pmt.payment_mode)
            collections[mode] = collections.get(mode, D(0)) + D(pmt.total_amount)

    total_collected = sum(collections.values(), D(0))

    # ── Invoices for the day (by invoice_date) ────────────────────────────────
    inv_result = await session.execute(
        select(Invoice)
        .options(selectinload(Invoice.line_items))
        .where(
            Invoice.branch_id    == branch_id,
            Invoice.invoice_date == report_date.isoformat(),
            Invoice.status.notin_(["CANCELLED"]),
        )
    )
    invoices = inv_result.scalars().all()

    subtotal     = sum(D(i.subtotal)      for i in invoices)
    discount     = sum(D(i.discount_amount or 0) for i in invoices)
    cgst         = sum(D(i.cgst_amount)   for i in invoices)
    sgst         = sum(D(i.sgst_amount)   for i in invoices)
    igst         = sum(D(i.igst_amount)   for i in invoices)
    total_gst    = cgst + sgst + igst
    grand_total  = sum(D(i.total_amount)  for i in invoices)
    outstanding  = sum(D(i.balance_due)   for i in invoices)

    # GST breakdown by rate
    gst_by_rate: dict[str, dict[str, Decimal]] = {}
    for inv in invoices:
        for li in (inv.line_items or []):
            rate = str(D(li.gst_rate or 0))
            if rate not in gst_by_rate:
                gst_by_rate[rate] = {"taxable": D(0), "cgst": D(0), "sgst": D(0), "igst": D(0)}
            gst_by_rate[rate]["taxable"] += D(li.taxable_amt)
            gst_by_rate[rate]["cgst"]    += D(li.cgst_amount)
            gst_by_rate[rate]["sgst"]    += D(li.sgst_amount)
            gst_by_rate[rate]["igst"]    += D(li.igst_amount)

    # Invoice count by status
    status_counts: dict[str, int] = {}
    for inv in invoices:
        s = inv.status.value if hasattr(inv.status, "value") else str(inv.status)
        status_counts[s] = status_counts.get(s, 0) + 1

    # ── Appointments ──────────────────────────────────────────────────────────
    from app.db.models.appointment import Appointment, AppointmentStatus
    appt_result = await session.execute(
        select(func.count()).select_from(Appointment).where(
            Appointment.branch_id       == branch_id,
            Appointment.appointment_date == report_date,
        )
    )
    appt_count = appt_result.scalar_one() or 0

    completed_result = await session.execute(
        select(func.count()).select_from(Appointment).where(
            Appointment.branch_id       == branch_id,
            Appointment.appointment_date == report_date,
            Appointment.status          == AppointmentStatus.COMPLETED,
        )
    )
    completed_count = completed_result.scalar_one() or 0

    no_show_result = await session.execute(
        select(func.count()).select_from(Appointment).where(
            Appointment.branch_id       == branch_id,
            Appointment.appointment_date == report_date,
            Appointment.status          == AppointmentStatus.NO_SHOW,
        )
    )
    no_show_count = no_show_result.scalar_one() or 0

    # New patients today
    from app.db.models.patient import Patient
    new_pt_result = await session.execute(
        select(func.count()).select_from(Patient).where(
            Patient.branch_id == branch_id,
            func.date(Patient.created_at) == report_date,
        )
    )
    new_patients = new_pt_result.scalar_one() or 0

    return {
        "report_date":    report_date.isoformat(),
        "branch_id":      str(branch_id),
        "collections": {k: float(v) for k, v in collections.items()},
        "total_collected": float(total_collected),
        "invoices": {
            "count":       len(invoices),
            "by_status":   status_counts,
            "subtotal":    float(subtotal),
            "discount":    float(discount),
            "total_gst":   float(total_gst),
            "cgst":        float(cgst),
            "sgst":        float(sgst),
            "igst":        float(igst),
            "grand_total": float(grand_total),
            "outstanding": float(outstanding),
        },
        "gst_by_rate": {
            rate: {k: float(v) for k, v in vals.items()}
            for rate, vals in sorted(gst_by_rate.items())
        },
        "appointments": {
            "total":     appt_count,
            "completed": completed_count,
            "no_show":   no_show_count,
        },
        "new_patients": new_patients,
    }


# ── GST Summary ───────────────────────────────────────────────────────────────

async def get_gst_summary(
    session: AsyncSession, branch_id: UUID, year: int, month: int
) -> dict:
    """Monthly GST summary aggregated from invoice line items."""
    from_date = datetime.date(year, month, 1)
    import calendar
    _, last_day = calendar.monthrange(year, month)
    to_date = datetime.date(year, month, last_day)

    inv_result = await session.execute(
        select(Invoice)
        .options(selectinload(Invoice.line_items))
        .where(
            Invoice.branch_id    == branch_id,
            Invoice.invoice_date >= from_date.isoformat(),
            Invoice.invoice_date <= to_date.isoformat(),
            Invoice.status.notin_(["CANCELLED"]),
        )
    )
    invoices = inv_result.scalars().all()

    by_rate: dict[str, dict[str, Decimal]] = {}
    totals = {"taxable": D(0), "cgst": D(0), "sgst": D(0), "igst": D(0), "total_gst": D(0)}

    for inv in invoices:
        for li in (inv.line_items or []):
            rate_key = f"{float(li.gst_rate or 0):.1f}%"
            if rate_key not in by_rate:
                by_rate[rate_key] = {
                    "rate": float(li.gst_rate or 0),
                    "taxable": D(0), "cgst": D(0), "sgst": D(0), "igst": D(0),
                }
            by_rate[rate_key]["taxable"] += D(li.taxable_amt)
            by_rate[rate_key]["cgst"]    += D(li.cgst_amount)
            by_rate[rate_key]["sgst"]    += D(li.sgst_amount)
            by_rate[rate_key]["igst"]    += D(li.igst_amount)
            totals["taxable"]   += D(li.taxable_amt)
            totals["cgst"]      += D(li.cgst_amount)
            totals["sgst"]      += D(li.sgst_amount)
            totals["igst"]      += D(li.igst_amount)
            totals["total_gst"] += D(li.cgst_amount) + D(li.sgst_amount) + D(li.igst_amount)

    return {
        "year":   year,
        "month":  month,
        "period": f"{from_date.strftime('%B %Y')}",
        "by_rate": [
            {k: float(v) if isinstance(v, Decimal) else v for k, v in row.items()}
            for row in sorted(by_rate.values(), key=lambda x: x["rate"])
        ],
        "totals": {k: float(v) for k, v in totals.items()},
        "invoice_count": len(invoices),
    }


# ── P&L ───────────────────────────────────────────────────────────────────────

async def get_pl(
    session: AsyncSession, branch_id: UUID,
    from_date: datetime.date, to_date: datetime.date,
) -> dict:
    """Simple P&L: revenue from invoices, COGS from GRN total_value."""
    inv_result = await session.execute(
        select(Invoice).where(
            Invoice.branch_id    == branch_id,
            Invoice.invoice_date >= from_date.isoformat(),
            Invoice.invoice_date <= to_date.isoformat(),
            Invoice.status.notin_(["CANCELLED"]),
        )
    )
    invoices = inv_result.scalars().all()

    total_revenue     = sum(D(i.total_amount)  for i in invoices)
    total_discount    = sum(D(i.discount_amount or 0) for i in invoices)
    total_gst         = sum(D(i.total_tax or 0) for i in invoices)
    net_revenue       = total_revenue - total_gst   # ex-GST

    # COGS from GRN (inventory received in period)
    from app.db.models.inventory import GoodsReceivedNote
    grn_result = await session.execute(
        select(func.coalesce(func.sum(GoodsReceivedNote.total_value), 0))
        .where(
            GoodsReceivedNote.branch_id    == branch_id,
            GoodsReceivedNote.received_date >= from_date,
            GoodsReceivedNote.received_date <= to_date,
        )
    )
    cogs = D(grn_result.scalar_one() or 0)
    gross_profit = net_revenue - cogs
    gross_margin = float((gross_profit / net_revenue * 100) if net_revenue > 0 else 0)

    # Monthly breakdown
    monthly: dict[str, dict[str, float]] = {}
    for inv in invoices:
        # invoice_date is stored as string YYYY-MM-DD
        ym = inv.invoice_date[:7] if isinstance(inv.invoice_date, str) else str(inv.invoice_date)[:7]
        if ym not in monthly:
            monthly[ym] = {"revenue": 0.0, "gst": 0.0, "invoices": 0}
        monthly[ym]["revenue"]  += float(D(inv.total_amount))
        monthly[ym]["gst"]      += float(D(inv.total_tax or 0))
        monthly[ym]["invoices"] += 1

    return {
        "from_date":      from_date.isoformat(),
        "to_date":        to_date.isoformat(),
        "invoice_count":  len(invoices),
        "total_revenue":  float(total_revenue),
        "total_discount": float(total_discount),
        "total_gst":      float(total_gst),
        "net_revenue":    float(net_revenue),
        "cogs":           float(cogs),
        "gross_profit":   float(gross_profit),
        "gross_margin_pct": round(gross_margin, 2),
        "monthly":        dict(sorted(monthly.items())),
    }


# ── Journal Entries ───────────────────────────────────────────────────────────

class AccountingService:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def _next_entry_number(self, branch_id: UUID) -> str:
        result = await self._s.execute(
            select(func.count()).select_from(JournalEntry)
            .where(JournalEntry.branch_id == branch_id)
        )
        seq = (result.scalar_one() or 0) + 1
        return f"JE-{seq:05d}"

    async def create_journal(
        self,
        branch_id:    UUID,
        entry_date:   datetime.date,
        description:  str,
        lines:        list[dict],   # [{account_code, debit, credit, description, gst_rate, tax_type}]
        user_id:      UUID,
        entry_type:   str = "MANUAL",
        invoice_id:   Optional[UUID] = None,
        payment_id:   Optional[UUID] = None,
        notes:        Optional[str]  = None,
    ) -> dict:
        total_debit  = sum(D(l.get("debit",  0)) for l in lines)
        total_credit = sum(D(l.get("credit", 0)) for l in lines)
        is_balanced  = abs(total_debit - total_credit) < D("0.01")

        entry_number = await self._next_entry_number(branch_id)
        entry = JournalEntry(
            branch_id=branch_id, created_by_id=user_id,
            entry_number=entry_number, entry_date=entry_date,
            description=description, entry_type=entry_type,
            invoice_id=invoice_id, payment_id=payment_id,
            total_debit=total_debit, total_credit=total_credit,
            is_balanced=is_balanced, is_posted=True, notes=notes,
        )
        self._s.add(entry)
        await self._s.flush()

        for l in lines:
            code = l["account_code"]
            acct = CHART_OF_ACCOUNTS.get(code, (l.get("account_name", code), "ASSET"))
            line = JournalEntryLine(
                journal_entry_id=entry.id,
                account_code=code,
                account_name=l.get("account_name", acct[0]),
                account_type=l.get("account_type", acct[1]),
                debit=D(l.get("debit", 0)),
                credit=D(l.get("credit", 0)),
                description=l.get("description"),
                gst_rate=D(l["gst_rate"]) if l.get("gst_rate") is not None else None,
                tax_type=l.get("tax_type"),
            )
            self._s.add(line)

        await self._s.commit()
        return {"id": str(entry.id), "entry_number": entry_number,
                "is_balanced": is_balanced, "total_debit": float(total_debit)}

    async def list_journals(
        self, branch_id: UUID,
        from_date: Optional[datetime.date] = None,
        to_date:   Optional[datetime.date] = None,
        entry_type: Optional[str] = None,
        limit: int = 100,
    ) -> list[dict]:
        stmt = (
            select(JournalEntry)
            .options(selectinload(JournalEntry.lines))
            .where(JournalEntry.branch_id == branch_id)
        )
        if from_date:
            stmt = stmt.where(JournalEntry.entry_date >= from_date)
        if to_date:
            stmt = stmt.where(JournalEntry.entry_date <= to_date)
        if entry_type:
            stmt = stmt.where(JournalEntry.entry_type == entry_type)
        result = await self._s.execute(
            stmt.order_by(JournalEntry.entry_date.desc()).limit(limit)
        )
        entries = result.scalars().all()
        return [self._entry_to_dict(e) for e in entries]

    async def get_trial_balance(
        self, branch_id: UUID, year: int, month: int
    ) -> list[dict]:
        """Account balances from all posted journal lines up to end of month."""
        import calendar
        _, last_day = calendar.monthrange(year, month)
        cutoff = datetime.date(year, month, last_day)

        result = await self._s.execute(
            select(
                JournalEntryLine.account_code,
                JournalEntryLine.account_name,
                JournalEntryLine.account_type,
                func.sum(JournalEntryLine.debit).label("total_debit"),
                func.sum(JournalEntryLine.credit).label("total_credit"),
            )
            .join(JournalEntry, JournalEntryLine.journal_entry_id == JournalEntry.id)
            .where(
                JournalEntry.branch_id  == branch_id,
                JournalEntry.entry_date <= cutoff,
                JournalEntry.is_posted.is_(True),
            )
            .group_by(
                JournalEntryLine.account_code,
                JournalEntryLine.account_name,
                JournalEntryLine.account_type,
            )
            .order_by(JournalEntryLine.account_code)
        )
        rows = result.all()
        return [
            {
                "account_code": r.account_code,
                "account_name": r.account_name,
                "account_type": r.account_type,
                "total_debit":  float(D(r.total_debit or 0)),
                "total_credit": float(D(r.total_credit or 0)),
                "balance":      float(D(r.total_debit or 0) - D(r.total_credit or 0)),
            }
            for r in rows
        ]

    async def close_period(
        self, branch_id: UUID, year: int, month: int, user_id: UUID
    ) -> dict:
        result = await self._s.execute(
            select(AccountingPeriod).where(
                AccountingPeriod.branch_id == branch_id,
                AccountingPeriod.year      == year,
                AccountingPeriod.month     == month,
            )
        )
        period = result.scalar_one_or_none()
        now = datetime.datetime.utcnow()
        if period:
            if period.status == "CLOSED":
                raise HTTPException(409, f"{year}-{month:02d} is already closed")
            period.status    = "CLOSED"
            period.closed_by_id = user_id
            period.closed_at = now
        else:
            period = AccountingPeriod(
                branch_id=branch_id, year=year, month=month,
                status="CLOSED", closed_by_id=user_id, closed_at=now,
            )
            self._s.add(period)
        await self._s.commit()
        return {"year": year, "month": month, "status": "CLOSED",
                "closed_at": now.isoformat()}

    async def list_periods(self, branch_id: UUID) -> list[dict]:
        result = await self._s.execute(
            select(AccountingPeriod)
            .where(AccountingPeriod.branch_id == branch_id)
            .order_by(AccountingPeriod.year.desc(), AccountingPeriod.month.desc())
        )
        return [
            {"id": str(p.id), "year": p.year, "month": p.month,
             "status": p.status, "closed_at": p.closed_at.isoformat() if p.closed_at else None}
            for p in result.scalars().all()
        ]

    def _entry_to_dict(self, e: JournalEntry) -> dict:
        return {
            "id":           str(e.id),
            "entry_number": e.entry_number,
            "entry_date":   str(e.entry_date),
            "description":  e.description,
            "entry_type":   e.entry_type,
            "total_debit":  float(D(e.total_debit)),
            "total_credit": float(D(e.total_credit)),
            "is_balanced":  e.is_balanced,
            "notes":        e.notes,
            "lines": [
                {
                    "account_code": l.account_code,
                    "account_name": l.account_name,
                    "account_type": l.account_type,
                    "debit":  float(D(l.debit)),
                    "credit": float(D(l.credit)),
                    "description": l.description,
                }
                for l in (e.lines or [])
            ],
        }
