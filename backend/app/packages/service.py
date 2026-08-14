from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.package import Package, PackageCategory, PackageItem, PackageStatus, PatientPackage, PatientPackageSession

from .repository import PackageRepository
from .schemas import PackageCreateRequest, PackageItemResponse, PackageResponse, PackageUpdateRequest, PatientPackagePurchaseRequest, PatientPackageResponse, PatientPackageSessionConsumeRequest, PatientPackageSessionResponse


class PackageService:
    def __init__(self, session: AsyncSession) -> None:
        self.repo = PackageRepository(session)

    async def list_packages(self, branch_id: UUID, category: str | None = None, active_only: bool = False) -> list[PackageResponse]:
        items = await self.repo.list_packages(branch_id, category=category, active_only=active_only)
        return [self._to_package_response(item) for item in items]

    async def create_package(self, branch_id: UUID, body: PackageCreateRequest) -> PackageResponse:
        package = Package(
            branch_id=branch_id,
            name=body.name.strip(),
            description=body.description,
            category=self._parse_category(body.category),
            total_sessions=body.totalSessions,
            validity_days=body.validityDays,
            price=Decimal(str(body.price)),
            gst_rate=Decimal(str(body.gstRate)),
            is_active=body.isActive,
        )
        package.items = [PackageItem(service_name=i.serviceName.strip(), service_code=i.serviceCode, sessions_included=i.sessionsIncluded, sort_order=i.sortOrder, notes=i.notes) for i in body.items]
        await self.repo.save(package)
        return self._to_package_response(package)

    async def update_package(self, package_id: UUID, branch_id: UUID, body: PackageUpdateRequest) -> PackageResponse:
        package = await self.repo.get_package(package_id, branch_id)
        if not package:
            raise HTTPException(status_code=404, detail='Package not found')
        package.name = body.name.strip()
        package.description = body.description
        package.category = self._parse_category(body.category)
        package.total_sessions = body.totalSessions
        package.validity_days = body.validityDays
        package.price = Decimal(str(body.price))
        package.gst_rate = Decimal(str(body.gstRate))
        package.is_active = body.isActive
        package.items.clear()
        package.items.extend([PackageItem(service_name=i.serviceName.strip(), service_code=i.serviceCode, sessions_included=i.sessionsIncluded, sort_order=i.sortOrder, notes=i.notes) for i in body.items])
        await self.repo.save(package)
        return self._to_package_response(package)

    async def list_patient_packages(self, branch_id: UUID, patient_id: UUID | None = None, status: str | None = None) -> list[PatientPackageResponse]:
        rows = await self.repo.list_patient_packages(branch_id, patient_id=patient_id, status=status)
        for row in rows:
            self._refresh_status(row, date.today())
        return [self._to_patient_package_response(row) for row in rows]

    async def purchase_package(self, branch_id: UUID, body: PatientPackagePurchaseRequest) -> PatientPackageResponse:
        patient = await self.repo.get_patient(body.patientId, branch_id)
        if not patient:
            raise HTTPException(status_code=404, detail='Patient not found')
        package = await self.repo.get_package(body.packageId, branch_id)
        if not package:
            raise HTTPException(status_code=404, detail='Package not found')
        purchase_date = body.purchaseDate or date.today()
        entity = PatientPackage(
            patient_id=patient.id,
            package_id=package.id,
            branch_id=branch_id,
            invoice_id=body.invoiceId,
            purchase_date=purchase_date,
            expiry_date=purchase_date + timedelta(days=int(package.validity_days or 0)),
            sessions_total=int(package.total_sessions or 0),
            sessions_used=0,
            sessions_remaining=int(package.total_sessions or 0),
            status=PackageStatus.ACTIVE,
            notes=body.notes,
        )
        entity = await self.repo.create_patient_package(entity)
        return self._to_patient_package_response(entity)

    async def consume_session(self, patient_package_id: UUID, branch_id: UUID, body: PatientPackageSessionConsumeRequest) -> PatientPackageResponse:
        entity = await self.repo.get_patient_package(patient_package_id, branch_id)
        if not entity:
            raise HTTPException(status_code=404, detail='Patient package not found')
        today = body.consumedAt or date.today()
        self._refresh_status(entity, today)
        if entity.status != PackageStatus.ACTIVE:
            raise HTTPException(status_code=422, detail=f'Package is not active. Current status: {entity.status.value}')
        if int(entity.sessions_remaining or 0) <= 0:
            entity.status = PackageStatus.EXHAUSTED
            raise HTTPException(status_code=422, detail='No sessions remaining for this package')
        session = PatientPackageSession(patient_package_id=entity.id, branch_id=branch_id, session_number=await self.repo.next_session_number(entity.id), consumed_at=today, consultation_id=body.consultationId, service_name=body.serviceName or entity.package.name, notes=body.notes)
        await self.repo.create_session(session)
        entity.sessions_used = int(entity.sessions_used or 0) + 1
        entity.sessions_remaining = max(int(entity.sessions_total or 0) - int(entity.sessions_used or 0), 0)
        if entity.sessions_remaining <= 0:
            entity.status = PackageStatus.EXHAUSTED
        await self.repo.save(entity)
        entity = await self.repo.get_patient_package(entity.id, branch_id)
        return self._to_patient_package_response(entity)

    def _parse_category(self, category: str) -> PackageCategory:
        try:
            return PackageCategory(category)
        except Exception:
            raise HTTPException(status_code=422, detail='Invalid package category')

    def _refresh_status(self, entity: PatientPackage, today: date) -> None:
        if entity.status == PackageStatus.CANCELLED:
            return
        if entity.expiry_date and entity.expiry_date < today and int(entity.sessions_remaining or 0) > 0:
            entity.status = PackageStatus.EXPIRED
        elif int(entity.sessions_remaining or 0) <= 0:
            entity.status = PackageStatus.EXHAUSTED
        else:
            entity.status = PackageStatus.ACTIVE

    def _to_package_item_response(self, item: PackageItem) -> PackageItemResponse:
        return PackageItemResponse(itemId=item.id, serviceName=item.service_name, serviceCode=item.service_code, sessionsIncluded=int(item.sessions_included or 0), sortOrder=int(item.sort_order or 0), notes=item.notes)

    def _to_package_response(self, package: Package) -> PackageResponse:
        return PackageResponse(packageId=package.id, branchId=package.branch_id, name=package.name, description=package.description, category=package.category.value if hasattr(package.category, 'value') else str(package.category), totalSessions=int(package.total_sessions or 0), validityDays=int(package.validity_days or 0), price=float(package.price or 0), gstRate=float(package.gst_rate or 0), isActive=bool(package.is_active), items=[self._to_package_item_response(i) for i in list(package.items or [])], createdAt=package.created_at, updatedAt=package.updated_at)

    def _to_session_response(self, session: PatientPackageSession) -> PatientPackageSessionResponse:
        return PatientPackageSessionResponse(sessionId=session.id, sessionNumber=int(session.session_number or 0), consumedAt=session.consumed_at, consultationId=session.consultation_id, serviceName=session.service_name, notes=session.notes, createdAt=session.created_at)

    def _to_patient_package_response(self, entity: PatientPackage) -> PatientPackageResponse:
        return PatientPackageResponse(patientPackageId=entity.id, patientId=entity.patient_id, patientName=getattr(entity.patient, 'full_name', ''), packageId=entity.package_id, packageName=getattr(entity.package, 'name', ''), category=entity.package.category.value if hasattr(entity.package.category, 'value') else str(entity.package.category), purchaseDate=entity.purchase_date, expiryDate=entity.expiry_date, sessionsTotal=int(entity.sessions_total or 0), sessionsUsed=int(entity.sessions_used or 0), sessionsRemaining=int(entity.sessions_remaining or 0), status=entity.status.value if hasattr(entity.status, 'value') else str(entity.status), notes=entity.notes, sessions=[self._to_session_response(s) for s in list(entity.sessions or [])], createdAt=entity.created_at, updatedAt=entity.updated_at)
