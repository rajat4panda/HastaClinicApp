"""
Generic async repository — all domain repositories inherit from this.
Provides standard CRUD ops with branch-scoping and pagination.
"""
from __future__ import annotations

import uuid
from typing import Any, Generic, List, Optional, Sequence, Type, TypeVar

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.base import Base

ModelT = TypeVar("ModelT", bound=Base)


class BaseRepository(Generic[ModelT]):
    def __init__(self, model: Type[ModelT], session: AsyncSession) -> None:
        self.model = model
        self.session = session

    # ── Read ──────────────────────────────────────────────────────────────────

    async def get_by_id(self, record_id: uuid.UUID) -> Optional[ModelT]:
        result = await self.session.get(self.model, record_id)
        return result

    async def get_by_id_and_branch(
        self, record_id: uuid.UUID, branch_id: uuid.UUID
    ) -> Optional[ModelT]:
        stmt = select(self.model).where(
            self.model.id == record_id,
            self.model.branch_id == branch_id,   # type: ignore[attr-defined]
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_by_branch(
        self,
        branch_id: uuid.UUID,
        *,
        offset: int = 0,
        limit: int = 20,
        order_by: Any = None,
    ) -> Sequence[ModelT]:
        stmt = (
            select(self.model)
            .where(self.model.branch_id == branch_id)  # type: ignore[attr-defined]
            .offset(offset)
            .limit(limit)
        )
        if order_by is not None:
            stmt = stmt.order_by(order_by)
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def count_by_branch(self, branch_id: uuid.UUID) -> int:
        stmt = select(func.count()).select_from(self.model).where(
            self.model.branch_id == branch_id  # type: ignore[attr-defined]
        )
        result = await self.session.execute(stmt)
        return result.scalar_one()

    # ── Write ─────────────────────────────────────────────────────────────────

    async def create(self, **kwargs: Any) -> ModelT:
        instance = self.model(**kwargs)
        self.session.add(instance)
        await self.session.flush()   # get DB-generated defaults without committing
        await self.session.refresh(instance)
        return instance

    async def update(self, instance: ModelT, **kwargs: Any) -> ModelT:
        for field, value in kwargs.items():
            setattr(instance, field, value)
        self.session.add(instance)
        await self.session.flush()
        await self.session.refresh(instance)
        return instance

    async def delete(self, instance: ModelT) -> None:
        await self.session.delete(instance)
        await self.session.flush()

    # ── Helpers ───────────────────────────────────────────────────────────────

    async def exists(self, **filters: Any) -> bool:
        conditions = [
            getattr(self.model, k) == v for k, v in filters.items()
        ]
        stmt = select(func.count()).select_from(self.model).where(*conditions)
        result = await self.session.execute(stmt)
        return (result.scalar_one() or 0) > 0
