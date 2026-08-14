from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.appointment import Appointment, AppointmentStatus
from app.db.models.clinical import ClinicalNote, DentalSitting, DentalSittingItem, TreatmentPlan, TreatmentPlanItem


class ClinicalRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_appointment(self, appt_id: UUID, branch_id: UUID | None = None) -> Appointment | None:
        stmt = (
            select(Appointment)
            .options(
                selectinload(Appointment.patient),
                selectinload(Appointment.doctor),
                selectinload(Appointment.branch),
                selectinload(Appointment.clinical_note),
            )
            .where(Appointment.id == appt_id)
        )
        if branch_id is not None:
            stmt = stmt.where(Appointment.branch_id == branch_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_encounters_by_patient(self, patient_id: UUID, branch_id: UUID | None = None) -> list[Appointment]:
        stmt = (
            select(Appointment)
            .options(selectinload(Appointment.patient), selectinload(Appointment.doctor), selectinload(Appointment.branch), selectinload(Appointment.clinical_note))
            .where(
                Appointment.patient_id == patient_id,
                Appointment.status.in_([AppointmentStatus.IN_PROGRESS, AppointmentStatus.COMPLETED, AppointmentStatus.CANCELLED]),
            )
            .order_by(Appointment.updated_at.desc())
        )
        if branch_id is not None:
            stmt = stmt.where(Appointment.branch_id == branch_id)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def list_encounters_by_branch(self, branch_id: UUID, status: str | None = None) -> list[Appointment]:
        stmt = (
            select(Appointment)
            .options(selectinload(Appointment.patient), selectinload(Appointment.doctor), selectinload(Appointment.branch), selectinload(Appointment.clinical_note))
            .where(Appointment.branch_id == branch_id)
            .order_by(Appointment.updated_at.desc())
        )
        if status:
            stmt = stmt.where(Appointment.status == AppointmentStatus(status))
        else:
            stmt = stmt.where(Appointment.status.in_([AppointmentStatus.IN_PROGRESS, AppointmentStatus.COMPLETED, AppointmentStatus.CANCELLED]))
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def save_appointment(self, appt: Appointment) -> Appointment:
        self.session.add(appt)
        await self.session.flush()
        await self.session.refresh(appt)
        return appt

    async def get_soap_by_appointment(self, appt_id: UUID) -> ClinicalNote | None:
        result = await self.session.execute(select(ClinicalNote).where(ClinicalNote.appointment_id == appt_id))
        return result.scalar_one_or_none()

    async def create_soap(self, **kwargs) -> ClinicalNote:
        note = ClinicalNote(**kwargs)
        self.session.add(note)
        await self.session.flush()
        await self.session.refresh(note)
        return note

    async def save_soap(self, note: ClinicalNote) -> ClinicalNote:
        self.session.add(note)
        await self.session.flush()
        await self.session.refresh(note)
        return note

    async def list_plans_by_patient(self, patient_id: UUID, branch_id: UUID | None = None) -> list[TreatmentPlan]:
        stmt = (
            select(TreatmentPlan)
            .options(selectinload(TreatmentPlan.items), selectinload(TreatmentPlan.patient), selectinload(TreatmentPlan.doctor), selectinload(TreatmentPlan.dental_sittings))
            .where(TreatmentPlan.patient_id == patient_id)
            .order_by(TreatmentPlan.updated_at.desc())
        )
        if branch_id is not None:
            stmt = stmt.where(TreatmentPlan.branch_id == branch_id)
        result = await self.session.execute(stmt)
        return list(result.scalars().unique().all())

    async def get_plan(self, plan_id: UUID, branch_id: UUID | None = None) -> TreatmentPlan | None:
        stmt = (
            select(TreatmentPlan)
            .options(selectinload(TreatmentPlan.items), selectinload(TreatmentPlan.patient), selectinload(TreatmentPlan.doctor), selectinload(TreatmentPlan.dental_sittings))
            .where(TreatmentPlan.id == plan_id)
        )
        if branch_id is not None:
            stmt = stmt.where(TreatmentPlan.branch_id == branch_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def create_plan(self, **kwargs) -> TreatmentPlan:
        items = kwargs.pop('items', [])
        plan = TreatmentPlan(**kwargs)
        self.session.add(plan)
        await self.session.flush()
        for item in items:
            self.session.add(TreatmentPlanItem(plan_id=plan.id, **item))
        await self.session.flush()
        return await self.get_plan(plan.id)

    async def update_plan(self, plan: TreatmentPlan, **kwargs) -> TreatmentPlan:
        items = kwargs.pop('items', None)
        for key, value in kwargs.items():
            setattr(plan, key, value)
        self.session.add(plan)
        await self.session.flush()
        if items is not None:
            await self.session.execute(TreatmentPlanItem.__table__.delete().where(TreatmentPlanItem.plan_id == plan.id))
            for item in items:
                self.session.add(TreatmentPlanItem(plan_id=plan.id, **item))
            await self.session.flush()
        return await self.get_plan(plan.id)

    async def delete_plan(self, plan: TreatmentPlan) -> None:
        await self.session.delete(plan)
        await self.session.flush()

    async def count_plans_by_patient(self, patient_id: UUID, branch_id: UUID | None = None) -> int:
        stmt = select(func.count()).select_from(TreatmentPlan).where(TreatmentPlan.patient_id == patient_id)
        if branch_id is not None:
            stmt = stmt.where(TreatmentPlan.branch_id == branch_id)
        res = await self.session.execute(stmt)
        return res.scalar_one() or 0

    async def list_sittings_by_plan(self, plan_id: UUID, branch_id: UUID | None = None) -> list[DentalSitting]:
        stmt = (
            select(DentalSitting)
            .options(selectinload(DentalSitting.patient), selectinload(DentalSitting.doctor), selectinload(DentalSitting.plan), selectinload(DentalSitting.items))
            .where(DentalSitting.treatment_plan_id == plan_id)
            .order_by(DentalSitting.sitting_number.asc(), DentalSitting.created_at.asc())
        )
        if branch_id is not None:
            stmt = stmt.where(DentalSitting.branch_id == branch_id)
        result = await self.session.execute(stmt)
        return list(result.scalars().unique().all())

    async def list_sittings_by_patient(self, patient_id: UUID, branch_id: UUID | None = None) -> list[DentalSitting]:
        stmt = (
            select(DentalSitting)
            .options(selectinload(DentalSitting.patient), selectinload(DentalSitting.doctor), selectinload(DentalSitting.plan), selectinload(DentalSitting.items))
            .where(DentalSitting.patient_id == patient_id)
            .order_by(DentalSitting.created_at.desc())
        )
        if branch_id is not None:
            stmt = stmt.where(DentalSitting.branch_id == branch_id)
        result = await self.session.execute(stmt)
        return list(result.scalars().unique().all())

    async def get_sitting(self, sitting_id: UUID, branch_id: UUID | None = None) -> DentalSitting | None:
        stmt = (
            select(DentalSitting)
            .options(selectinload(DentalSitting.patient), selectinload(DentalSitting.doctor), selectinload(DentalSitting.plan), selectinload(DentalSitting.items))
            .where(DentalSitting.id == sitting_id)
        )
        if branch_id is not None:
            stmt = stmt.where(DentalSitting.branch_id == branch_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def create_sitting(self, **kwargs) -> DentalSitting:
        items = kwargs.pop('items', [])
        sitting = DentalSitting(**kwargs)
        self.session.add(sitting)
        await self.session.flush()
        for item in items:
            self.session.add(DentalSittingItem(sitting_id=sitting.id, **item))
        await self.session.flush()
        return await self.get_sitting(sitting.id)

    async def update_sitting(self, sitting: DentalSitting, **kwargs) -> DentalSitting:
        items = kwargs.pop('items', None)
        for key, value in kwargs.items():
            setattr(sitting, key, value)
        self.session.add(sitting)
        await self.session.flush()
        if items is not None:
            await self.session.execute(DentalSittingItem.__table__.delete().where(DentalSittingItem.sitting_id == sitting.id))
            for item in items:
                self.session.add(DentalSittingItem(sitting_id=sitting.id, **item))
            await self.session.flush()
        return await self.get_sitting(sitting.id)

    async def delete_sitting(self, sitting: DentalSitting) -> None:
        await self.session.delete(sitting)
        await self.session.flush()

    async def next_sitting_number(self, plan_id: UUID) -> int:
        stmt = select(func.coalesce(func.max(DentalSitting.sitting_number), 0)).where(DentalSitting.treatment_plan_id == plan_id)
        result = await self.session.execute(stmt)
        return int(result.scalar_one() or 0) + 1
