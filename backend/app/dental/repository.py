from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models.dental import DentalCourse, DentalCourseMilestone, DentalCourseStatus, DentalMilestoneStatus
from app.db.models.patient import Patient
from app.db.models.clinical import TreatmentPlan
from app.db.models.user import User


class DentalRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_patient(self, patient_id: UUID, branch_id: UUID) -> Patient | None:
        result = await self.session.execute(select(Patient).where(Patient.id == patient_id, Patient.branch_id == branch_id))
        return result.scalar_one_or_none()

    async def get_plan(self, plan_id: UUID | None, branch_id: UUID) -> TreatmentPlan | None:
        if not plan_id:
            return None
        result = await self.session.execute(select(TreatmentPlan).where(TreatmentPlan.id == plan_id, TreatmentPlan.branch_id == branch_id))
        return result.scalar_one_or_none()

    async def get_doctor(self, doctor_id: UUID | None) -> User | None:
        if not doctor_id:
            return None
        result = await self.session.execute(select(User).where(User.id == doctor_id))
        return result.scalar_one_or_none()

    async def create_course(self, **kwargs) -> DentalCourse:
        milestones = kwargs.pop("milestones", [])
        course = DentalCourse(**kwargs)
        course.milestones = [DentalCourseMilestone(**m) for m in milestones]
        self.session.add(course)
        await self.session.flush()
        await self.session.refresh(course)
        return await self.get_course(course.id, course.branch_id)

    async def list_courses(self, branch_id: UUID, patient_id: UUID | None = None, status: str | None = None) -> list[DentalCourse]:
        stmt = select(DentalCourse).options(
            selectinload(DentalCourse.patient),
            selectinload(DentalCourse.doctor),
            selectinload(DentalCourse.plan),
            selectinload(DentalCourse.milestones),
        ).where(DentalCourse.branch_id == branch_id)
        if patient_id:
            stmt = stmt.where(DentalCourse.patient_id == patient_id)
        if status:
            stmt = stmt.where(DentalCourse.status == DentalCourseStatus(status))
        result = await self.session.execute(stmt.order_by(DentalCourse.created_at.desc()))
        return list(result.scalars().all())

    async def get_course(self, course_id: UUID, branch_id: UUID) -> DentalCourse | None:
        stmt = select(DentalCourse).options(
            selectinload(DentalCourse.patient),
            selectinload(DentalCourse.doctor),
            selectinload(DentalCourse.plan),
            selectinload(DentalCourse.milestones),
        ).where(DentalCourse.id == course_id, DentalCourse.branch_id == branch_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def update_course(self, course: DentalCourse, **kwargs) -> DentalCourse:
        milestones = kwargs.pop("milestones", None)
        for key, value in kwargs.items():
            setattr(course, key, value)
        if milestones is not None:
            course.milestones.clear()
            for milestone in milestones:
                course.milestones.append(DentalCourseMilestone(**milestone))
        await self.session.flush()
        await self.session.refresh(course)
        return await self.get_course(course.id, course.branch_id)

    async def update_milestone_status(self, course: DentalCourse, milestone_id: int, *, status: str, completed_at=None, notes=None) -> DentalCourse:
        milestone = next((item for item in course.milestones if item.id == milestone_id), None)
        if not milestone:
            raise ValueError("Milestone not found")
        milestone.status = DentalMilestoneStatus(status)
        if completed_at is not None:
            milestone.completed_at = completed_at
        if notes is not None:
            milestone.notes = notes
        await self.session.flush()
        await self.session.refresh(course)
        return await self.get_course(course.id, course.branch_id)
