"""Staff refresh-token repository — P1-08 / G-M2."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Sequence
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.user import StaffRefreshToken
from app.db.repositories.base import BaseRepository


class StaffRefreshTokenRepository(BaseRepository[StaffRefreshToken]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(StaffRefreshToken, session)

    async def get_active_by_hash(self, token_hash: str) -> StaffRefreshToken | None:
        result = await self.session.execute(
            select(StaffRefreshToken).where(
                StaffRefreshToken.token_hash == token_hash,
                StaffRefreshToken.is_revoked.is_(False),
                StaffRefreshToken.expires_at > datetime.now(timezone.utc),
            )
        )
        return result.scalar_one_or_none()

    async def list_active_for_user(self, user_id: UUID) -> Sequence[StaffRefreshToken]:
        result = await self.session.execute(
            select(StaffRefreshToken).where(
                StaffRefreshToken.user_id == user_id,
                StaffRefreshToken.is_revoked.is_(False),
                StaffRefreshToken.expires_at > datetime.now(timezone.utc),
            )
        )
        return result.scalars().all()

    async def revoke_all_for_user(self, user_id: UUID) -> int:
        stmt = (
            update(StaffRefreshToken)
            .where(
                StaffRefreshToken.user_id == user_id,
                StaffRefreshToken.is_revoked.is_(False),
            )
            .values(is_revoked=True)
            .returning(StaffRefreshToken.id)
        )
        result = await self.session.execute(stmt)
        revoked_ids = result.scalars().all()
        await self.session.flush()
        return len(revoked_ids)
