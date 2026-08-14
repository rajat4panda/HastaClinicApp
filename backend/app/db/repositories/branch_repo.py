"""Branch repository — needed by PatientService for HAC code generation."""
from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.branch import Branch
from app.db.repositories.base import BaseRepository


class BranchRepository(BaseRepository[Branch]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(Branch, session)

    async def get_by_id(self, branch_id: UUID) -> Branch | None:
        return await self.session.get(Branch, branch_id)

    async def get_code(self, branch_id: UUID) -> str:
        """Return just the branch code string — used for HAC generation."""
        result = await self.session.execute(
            select(Branch.code).where(Branch.id == branch_id)
        )
        return result.scalar_one_or_none() or "MAIN"
