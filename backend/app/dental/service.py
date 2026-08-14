from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.dental import DentalCourseStatus
from app.db.models.user import User

from .repository import DentalRepository
from .schemas import (
    CreateDentalCourseRequest,
    DentalCourseMilestoneResponse,
    DentalCourseResponse,
    UpdateDentalCourseStatusRequest,
    UpdateMilestoneStatusRequest,
)


def _full_name(entity) -> str | None:
    if not entity:
        return None
    return getattr(entity, "full_name", None) or " ".join(filter(None, [getattr(entity, "first_name", None), getattr(entity, "last_name", None)])).strip() or None


class DentalService:
    def __init__(self, session: AsyncSession) -> None:
        self.repo = DentalRepository(session)

    async def create_course(self, branch_id: UUID, data: CreateDentalCourseRequest, current_user: User) -> DentalCourseResponse:
        patient = await self.repo.get_patient(data.patientId, branch_id)
        if not patient:
            raise HTTPException(status_code=404, detail="Patient not found")
        plan = await self.repo.get_plan(data.treatmentPlanId, branch_id)
        milestones = [
            {
                "seq_no": item.seqNo or index + 1,
                "title": item.title,
                "description": item.description,
                "sitting_number": item.sittingNumber,
                "due_date": item.dueDate,
                "reminder_offset_hours": item.reminderOffsetHours,
                "status": item.status,
                "notes": item.notes,
            }
            for index, item in enumerate(data.milestones)
        ]
        if not milestones:
            for number in range(1, max(data.totalPlannedSittings, 1) + 1):
                milestones.append({
                    "seq_no": number,
                    "title": f"Sitting {number}",
                    "description": f"Auto-generated milestone for sitting {number}",
                    "sitting_number": number,
                    "reminder_offset_hours": 24,
                    "status": "PENDING",
                })
        course = await self.repo.create_course(
            branch_id=branch_id,
            patient_id=data.patientId,
            treatment_plan_id=data.treatmentPlanId,
            doctor_id=data.doctorId or (plan.doctor_id if plan else None) or current_user.id,
            course_name=data.courseName,
            protocol_name=data.protocolName,
            status=DentalCourseStatus.PLANNED,
            total_planned_sittings=max(data.totalPlannedSittings, 1),
            completed_sittings=0,
            current_phase=data.currentPhase,
            start_date=data.startDate,
            target_end_date=data.targetEndDate,
            next_visit_date=data.nextVisitDate,
            reminder_enabled=data.reminderEnabled,
            progress_notes=data.progressNotes,
            milestones=milestones,
        )
        return self._to_response(course)

    async def list_courses(self, branch_id: UUID, patient_id: UUID | None = None, status: str | None = None) -> list[DentalCourseResponse]:
        courses = await self.repo.list_courses(branch_id, patient_id, status)
        return [self._to_response(item) for item in courses]

    async def get_course(self, course_id: UUID, branch_id: UUID) -> DentalCourseResponse:
        course = await self.repo.get_course(course_id, branch_id)
        if not course:
            raise HTTPException(status_code=404, detail="Dental course not found")
        return self._to_response(course)

    async def update_course(self, course_id: UUID, branch_id: UUID, data: CreateDentalCourseRequest, current_user: User) -> DentalCourseResponse:
        course = await self.repo.get_course(course_id, branch_id)
        if not course:
            raise HTTPException(status_code=404, detail="Dental course not found")
        plan = await self.repo.get_plan(data.treatmentPlanId, branch_id)
        milestones = [
            {
                "seq_no": item.seqNo or index + 1,
                "title": item.title,
                "description": item.description,
                "sitting_number": item.sittingNumber,
                "due_date": item.dueDate,
                "reminder_offset_hours": item.reminderOffsetHours,
                "status": item.status,
                "notes": item.notes,
            }
            for index, item in enumerate(data.milestones)
        ]
        updated = await self.repo.update_course(
            course,
            patient_id=data.patientId,
            treatment_plan_id=data.treatmentPlanId,
            doctor_id=data.doctorId or (plan.doctor_id if plan else None) or course.doctor_id or current_user.id,
            course_name=data.courseName,
            protocol_name=data.protocolName,
            total_planned_sittings=max(data.totalPlannedSittings, 1),
            current_phase=data.currentPhase,
            start_date=data.startDate,
            target_end_date=data.targetEndDate,
            next_visit_date=data.nextVisitDate,
            reminder_enabled=data.reminderEnabled,
            progress_notes=data.progressNotes,
            milestones=milestones,
        )
        return self._to_response(updated)

    async def update_course_status(self, course_id: UUID, branch_id: UUID, data: UpdateDentalCourseStatusRequest) -> DentalCourseResponse:
        course = await self.repo.get_course(course_id, branch_id)
        if not course:
            raise HTTPException(status_code=404, detail="Dental course not found")
        completed_sittings = data.completedSittings if data.completedSittings is not None else course.completed_sittings
        updated = await self.repo.update_course(
            course,
            status=DentalCourseStatus(data.status),
            completed_sittings=max(0, min(completed_sittings, course.total_planned_sittings or completed_sittings)),
            current_phase=data.currentPhase,
            next_visit_date=data.nextVisitDate,
        )
        return self._to_response(updated)

    async def update_milestone_status(self, course_id: UUID, milestone_id: int, branch_id: UUID, data: UpdateMilestoneStatusRequest) -> DentalCourseResponse:
        course = await self.repo.get_course(course_id, branch_id)
        if not course:
            raise HTTPException(status_code=404, detail="Dental course not found")
        try:
            updated = await self.repo.update_milestone_status(course, milestone_id, status=data.status, completed_at=data.completedAt, notes=data.notes)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        completed_count = sum(1 for item in updated.milestones if item.status.value == "COMPLETED")
        if completed_count != updated.completed_sittings:
            updated = await self.repo.update_course(updated, completed_sittings=min(completed_count, updated.total_planned_sittings))
        return self._to_response(updated)

    def _to_response(self, course) -> DentalCourseResponse:
        total = max(course.total_planned_sittings or 0, 1)
        progress = round(((course.completed_sittings or 0) / total) * 100)
        milestones = [
            DentalCourseMilestoneResponse(
                milestoneId=item.id,
                courseId=course.id,
                seqNo=item.seq_no,
                title=item.title,
                description=item.description or "",
                sittingNumber=item.sitting_number,
                dueDate=item.due_date.isoformat() if item.due_date else None,
                completedAt=item.completed_at.isoformat() if item.completed_at else None,
                status=item.status.value,
                reminderOffsetHours=item.reminder_offset_hours,
                notes=item.notes or "",
            )
            for item in course.milestones
        ]
        return DentalCourseResponse(
            courseId=course.id,
            patientId=course.patient_id,
            patientName=_full_name(course.patient) or "Unknown Patient",
            treatmentPlanId=course.treatment_plan_id,
            treatmentPlanName=getattr(course.plan, "title", None),
            branchId=course.branch_id,
            doctorId=course.doctor_id,
            doctorName=_full_name(course.doctor),
            courseName=course.course_name,
            protocolName=course.protocol_name,
            status=course.status.value,
            totalPlannedSittings=course.total_planned_sittings or 0,
            completedSittings=course.completed_sittings or 0,
            progressPercent=progress,
            currentPhase=course.current_phase,
            startDate=course.start_date.isoformat() if course.start_date else None,
            targetEndDate=course.target_end_date.isoformat() if course.target_end_date else None,
            nextVisitDate=course.next_visit_date.isoformat() if course.next_visit_date else None,
            reminderEnabled=bool(course.reminder_enabled),
            progressNotes=course.progress_notes or "",
            milestones=milestones,
            createdAt=course.created_at,
            updatedAt=course.updated_at,
        )
