"""
Service catalog repository — Step C2.
"""
from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.service import Service, ServiceCategory
from app.db.repositories.base import BaseRepository


class ServiceCategoryRepository(BaseRepository[ServiceCategory]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(ServiceCategory, session)

    async def list_active(self, branch_id: UUID) -> list[ServiceCategory]:
        result = await self.session.execute(
            select(ServiceCategory)
            .where(
                ServiceCategory.branch_id == branch_id,
                ServiceCategory.is_active == True,  # noqa: E712
            )
            .order_by(ServiceCategory.sort_order, ServiceCategory.name)
        )
        return list(result.scalars().all())


class ServiceRepository(BaseRepository[Service]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(Service, session)

    async def list_active(
        self,
        branch_id: UUID,
        category_id: UUID | None = None,
        search: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[Service], int]:
        base = (
            select(Service)
            .where(
                Service.branch_id == branch_id,
                Service.is_active == True,  # noqa: E712
            )
        )
        if category_id:
            base = base.where(Service.category_id == category_id)
        if search:
            term = f"%{search.lower()}%"
            base = base.where(
                Service.name.ilike(term) | Service.short_description.ilike(term)
            )

        count_q = select(func.count()).select_from(base.subquery())
        total = (await self.session.execute(count_q)).scalar_one()

        items_q = base.order_by(Service.sort_order, Service.name).offset(offset).limit(limit)
        items = list((await self.session.execute(items_q)).scalars().all())
        return items, total

    async def get_active_by_id(self, service_id: UUID, branch_id: UUID) -> Service | None:
        result = await self.session.execute(
            select(Service).where(
                Service.id == service_id,
                Service.branch_id == branch_id,
                Service.is_active == True,  # noqa: E712
            )
        )
        return result.scalar_one_or_none()
