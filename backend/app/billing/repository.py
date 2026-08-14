from __future__ import annotations

from datetime import date
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy import cast, func, select, text as sql_text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models.appointment import Appointment
from app.db.models.clinical import TreatmentPlan
from app.db.models.invoice import Invoice, InvoiceItem
from app.db.models.patient import Patient
from app.db.models.payment import DayEndReconciliation, Payment, PaymentSplit, PaymentStatus, ReconciliationStatus


class BillingRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_appointment(self, encounter_id: UUID, branch_id: UUID) -> Appointment | None:
        stmt = (
            select(Appointment)
            .options(
                selectinload(Appointment.patient),
                selectinload(Appointment.doctor),
                selectinload(Appointment.branch),
            )
            .where(Appointment.id == encounter_id, Appointment.branch_id == branch_id)
        )
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def list_plans_by_encounter(self, encounter_id: UUID, branch_id: UUID) -> list[TreatmentPlan]:
        stmt = (
            select(TreatmentPlan)
            .options(selectinload(TreatmentPlan.items))
            .where(TreatmentPlan.encounter_id == encounter_id, TreatmentPlan.branch_id == branch_id)
            .order_by(TreatmentPlan.created_at.asc())
        )
        res = await self.session.execute(stmt)
        return list(res.scalars().unique().all())

    async def get_invoice(self, invoice_id: UUID, branch_id: UUID) -> Invoice | None:
        stmt = (
            select(Invoice)
            .options(
                selectinload(Invoice.items),
                selectinload(Invoice.payments).selectinload(Payment.splits),
                selectinload(Invoice.patient),
                selectinload(Invoice.branch),
                selectinload(Invoice.doctor),
            )
            .where(Invoice.id == invoice_id, Invoice.branch_id == branch_id)
        )
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def get_invoice_by_id(self, invoice_id: UUID) -> Invoice | None:
        """Branch-agnostic lookup — for background tasks (PDF gen, WhatsApp)."""
        stmt = (
            select(Invoice)
            .options(
                selectinload(Invoice.items),
                selectinload(Invoice.payments).selectinload(Payment.splits),
                selectinload(Invoice.patient),
                selectinload(Invoice.branch),
                selectinload(Invoice.doctor),
            )
            .where(Invoice.id == invoice_id)
        )
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def get_invoice_by_encounter(self, encounter_id: UUID, branch_id: UUID) -> Invoice | None:
        stmt = (
            select(Invoice)
            .options(
                selectinload(Invoice.items),
                selectinload(Invoice.payments).selectinload(Payment.splits),
                selectinload(Invoice.patient),
                selectinload(Invoice.branch),
                selectinload(Invoice.doctor),
            )
            .where(Invoice.encounter_id == encounter_id, Invoice.branch_id == branch_id)
            .order_by(Invoice.created_at.desc())
        )
        res = await self.session.execute(stmt)
        return res.scalars().first()

    async def list_invoices(self, branch_id: UUID, page: int, page_size: int, search: str | None = None, status: str | None = None):
        stmt = (
            select(Invoice)
            .options(
                selectinload(Invoice.patient),
                selectinload(Invoice.branch),
                selectinload(Invoice.doctor),
                selectinload(Invoice.items),
                selectinload(Invoice.payments).selectinload(Payment.splits),
            )
            .where(Invoice.branch_id == branch_id)
        )
        count_stmt = select(func.count()).select_from(Invoice).where(Invoice.branch_id == branch_id)
        if status:
            stmt = stmt.where(Invoice.status == status)
            count_stmt = count_stmt.where(Invoice.status == status)
        if search:
            like = f"%{search.strip()}%"
            predicate = (
                (Invoice.invoice_number.ilike(like))
                | (Patient.first_name.ilike(like))
                | (Patient.last_name.ilike(like))
                | (Patient.phone.ilike(like))
            )
            stmt = stmt.join(Patient, Invoice.patient_id == Patient.id).where(predicate)
            count_stmt = count_stmt.join(Patient, Invoice.patient_id == Patient.id).where(predicate)
        total = int((await self.session.execute(count_stmt)).scalar_one() or 0)
        stmt = stmt.order_by(Invoice.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
        items = list((await self.session.execute(stmt)).scalars().unique().all())
        return items, total

    async def next_invoice_sequence(self, branch_id: UUID) -> int:
        await self.session.execute(
            sql_text(
                """
                INSERT INTO invoice_sequences(branch_id, last_value)
                VALUES (:branch_id, 0)
                ON CONFLICT (branch_id) DO NOTHING
                """
            ),
            {"branch_id": str(branch_id)},
        )
        result = await self.session.execute(
            sql_text(
                """
                UPDATE invoice_sequences
                   SET last_value = last_value + 1, updated_at = now()
                 WHERE branch_id = :branch_id
             RETURNING last_value
                """
            ),
            {"branch_id": str(branch_id)},
        )
        return int(result.scalar_one())

    async def next_receipt_sequence(self, branch_id: UUID, business_date: date) -> int:
        stmt = select(func.count()).select_from(Payment).where(Payment.branch_id == branch_id, Payment.business_date == business_date)
        current = int((await self.session.execute(stmt)).scalar_one() or 0)
        return current + 1

    async def create_invoice(self, invoice: Invoice, items: list[InvoiceItem]) -> Invoice:
        self.session.add(invoice)
        await self.session.flush()
        for item in items:
            item.invoice_id = invoice.id
            self.session.add(item)
        await self.session.flush()
        return await self.get_invoice(invoice.id, invoice.branch_id)

    async def replace_invoice_items(self, invoice: Invoice, items: list[InvoiceItem]) -> Invoice:
        await self.session.execute(InvoiceItem.__table__.delete().where(InvoiceItem.invoice_id == invoice.id))
        await self.session.flush()
        for item in items:
            item.invoice_id = invoice.id
            self.session.add(item)
        await self.session.flush()
        return await self.get_invoice(invoice.id, invoice.branch_id)

    async def save_invoice(self, invoice: Invoice) -> Invoice:
        self.session.add(invoice)
        await self.session.flush()
        return await self.get_invoice(invoice.id, invoice.branch_id)

    async def create_payment(self, payment: Payment, splits: list[PaymentSplit] | None = None) -> Payment:
        self.session.add(payment)
        await self.session.flush()
        for split in splits or []:
            split.payment_id = payment.id
            self.session.add(split)
        await self.session.flush()
        return await self.get_payment(payment.id)

    async def get_payment(self, payment_id: UUID) -> Payment | None:
        stmt = select(Payment).options(selectinload(Payment.splits)).where(Payment.id == payment_id)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_patient(self, patient_id: UUID, branch_id: UUID) -> Patient | None:
        stmt = select(Patient).where(Patient.id == patient_id, Patient.branch_id == branch_id).options(selectinload(Patient.branch))
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def list_payments_for_invoice(self, invoice_id: UUID, branch_id: UUID) -> list[Payment]:
        stmt = select(Payment).options(selectinload(Payment.splits)).where(Payment.invoice_id == invoice_id, Payment.branch_id == branch_id).order_by(Payment.created_at.desc())
        return list((await self.session.execute(stmt)).scalars().all())

    async def list_payment_transactions(self, branch_id: UUID, recon_date: date, page: int, page_size: int, payment_mode: str | None = None, status: str | None = None):
        stmt = (
            select(Payment, Invoice, Patient)
            .join(Invoice, Payment.invoice_id == Invoice.id)
            .join(Patient, Invoice.patient_id == Patient.id)
            .options(selectinload(Payment.splits))
            .where(Payment.branch_id == branch_id, Payment.business_date == recon_date)
        )
        count_stmt = select(func.count()).select_from(Payment).where(Payment.branch_id == branch_id, Payment.business_date == recon_date)
        if payment_mode:
            stmt = stmt.where(Payment.payment_mode == payment_mode)
            count_stmt = count_stmt.where(Payment.payment_mode == payment_mode)
        if status:
            stmt = stmt.where(Payment.status == status)
            count_stmt = count_stmt.where(Payment.status == status)
        total = int((await self.session.execute(count_stmt)).scalar_one() or 0)
        stmt = stmt.order_by(Payment.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
        rows = list((await self.session.execute(stmt)).unique().all())
        return rows, total

    async def summarize_payments_by_mode(self, branch_id: UUID, recon_date: date) -> dict[str, float]:
        stmt = (
            select(Payment.payment_mode, func.coalesce(func.sum(Payment.total_amount), 0))
            .where(
                Payment.branch_id == branch_id,
                Payment.business_date == recon_date,
                Payment.status == PaymentStatus.SUCCESS,
            )
            .group_by(Payment.payment_mode)
        )
        rows = (await self.session.execute(stmt)).all()
        return {row[0].value if hasattr(row[0], 'value') else str(row[0]): float(row[1] or 0) for row in rows}

    async def payment_count(self, branch_id: UUID, recon_date: date) -> int:
        stmt = select(func.count()).select_from(Payment).where(Payment.branch_id == branch_id, Payment.business_date == recon_date, Payment.status == PaymentStatus.SUCCESS)
        return int((await self.session.execute(stmt)).scalar_one() or 0)

    async def receipt_count(self, branch_id: UUID, recon_date: date) -> int:
        stmt = select(func.count()).select_from(Payment).where(Payment.branch_id == branch_id, Payment.business_date == recon_date, Payment.receipt_number.is_not(None))
        return int((await self.session.execute(stmt)).scalar_one() or 0)

    async def pending_payment_count(self, branch_id: UUID, recon_date: date) -> int:
        stmt = select(func.count()).select_from(Payment).where(Payment.branch_id == branch_id, Payment.business_date == recon_date, Payment.status == PaymentStatus.PENDING)
        return int((await self.session.execute(stmt)).scalar_one() or 0)

    async def failed_payment_count(self, branch_id: UUID, recon_date: date) -> int:
        stmt = select(func.count()).select_from(Payment).where(Payment.branch_id == branch_id, Payment.business_date == recon_date, Payment.status.in_([PaymentStatus.FAILED, PaymentStatus.REVERSED]))
        return int((await self.session.execute(stmt)).scalar_one() or 0)

    async def invoice_count_for_day(self, branch_id: UUID, recon_date: date) -> int:
        stmt = select(func.count()).select_from(Invoice).where(Invoice.branch_id == branch_id, Invoice.invoice_date == recon_date.isoformat())
        return int((await self.session.execute(stmt)).scalar_one() or 0)

    async def appointment_count_for_day(self, branch_id: UUID, recon_date: date) -> int:
        stmt = select(func.count()).select_from(Appointment).where(Appointment.branch_id == branch_id, Appointment.appointment_date == recon_date)
        return int((await self.session.execute(stmt)).scalar_one() or 0)

    async def new_patient_count_for_day(self, branch_id: UUID, recon_date: date) -> int:
        stmt = select(func.count()).select_from(Patient).where(Patient.branch_id == branch_id, cast(Patient.created_at, sa.Date) == recon_date)
        return int((await self.session.execute(stmt)).scalar_one() or 0)

    async def get_reconciliation(self, branch_id: UUID, recon_date: date) -> DayEndReconciliation | None:
        stmt = select(DayEndReconciliation).where(DayEndReconciliation.branch_id == branch_id, DayEndReconciliation.reconciliation_date == recon_date)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_reconciliations(self, branch_id: UUID, date_from: date, date_to: date) -> list[DayEndReconciliation]:
        stmt = (
            select(DayEndReconciliation)
            .where(
                DayEndReconciliation.branch_id == branch_id,
                DayEndReconciliation.reconciliation_date >= date_from,
                DayEndReconciliation.reconciliation_date <= date_to,
            )
            .order_by(DayEndReconciliation.reconciliation_date.desc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def save_reconciliation(self, entity: DayEndReconciliation) -> DayEndReconciliation:
        self.session.add(entity)
        await self.session.flush()
        await self.session.refresh(entity)
        return entity
