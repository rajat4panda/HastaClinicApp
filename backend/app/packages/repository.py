from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models.package import Package, PatientPackage, PatientPackageSession
from app.db.models.patient import Patient


class PackageRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_packages(self, branch_id: UUID, category: str | None = None, active_only: bool = False) -> list[Package]:
        stmt = select(Package).where(Package.branch_id == branch_id)
        if category:
            stmt = stmt.where(Package.category == category)
        if active_only:
            stmt = stmt.where(Package.is_active.is_(True))
        stmt = stmt.options(selectinload(Package.items)).order_by(Package.created_at.desc())
        result = await self.session.execute(stmt)
        return list(result.scalars().unique().all())

    async def get_package(self, package_id: UUID, branch_id: UUID) -> Package | None:
        stmt = select(Package).where(Package.id == package_id, Package.branch_id == branch_id).options(selectinload(Package.items))
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def save(self, entity):
        self.session.add(entity)
        await self.session.flush()
        return entity

    async def get_patient(self, patient_id: UUID, branch_id: UUID) -> Patient | None:
        stmt = select(Patient).where(Patient.id == patient_id, Patient.branch_id == branch_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def create_patient_package(self, patient_package: PatientPackage) -> PatientPackage:
        self.session.add(patient_package)
        await self.session.flush()
        return await self.get_patient_package(patient_package.id, patient_package.branch_id)

    async def get_patient_package(self, patient_package_id: UUID, branch_id: UUID | None) -> PatientPackage | None:
        stmt = select(PatientPackage).where(PatientPackage.id == patient_package_id)
        if branch_id is not None:
            stmt = stmt.where(PatientPackage.branch_id == branch_id)
        stmt = stmt.options(
            selectinload(PatientPackage.package).selectinload(Package.items),
            selectinload(PatientPackage.patient),
            selectinload(PatientPackage.sessions),
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_patient_packages(self, branch_id: UUID, patient_id: UUID | None = None, status: str | None = None) -> list[PatientPackage]:
        stmt = select(PatientPackage).where(PatientPackage.branch_id == branch_id)
        if patient_id:
            stmt = stmt.where(PatientPackage.patient_id == patient_id)
        if status:
            stmt = stmt.where(PatientPackage.status == status)
        stmt = stmt.options(
            selectinload(PatientPackage.package),
            selectinload(PatientPackage.patient),
            selectinload(PatientPackage.sessions),
        ).order_by(PatientPackage.created_at.desc())
        result = await self.session.execute(stmt)
        return list(result.scalars().unique().all())

    async def next_session_number(self, patient_package_id: UUID) -> int:
        stmt = select(func.coalesce(func.max(PatientPackageSession.session_number), 0)).where(PatientPackageSession.patient_package_id == patient_package_id)
        result = await self.session.execute(stmt)
        return int(result.scalar_one() or 0) + 1

    async def create_session(self, session_log: PatientPackageSession) -> PatientPackageSession:
        self.session.add(session_log)
        await self.session.flush()
        await self.session.refresh(session_log)
        return session_log
