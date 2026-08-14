"""
Customer repository — Step C1.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.customer import Customer, CustomerRefreshToken
from app.db.repositories.base import BaseRepository


class CustomerRepository(BaseRepository[Customer]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(Customer, session)

    async def get_by_phone(self, phone: str) -> Customer | None:
        result = await self.session.execute(
            select(Customer).where(Customer.phone == phone)
        )
        return result.scalar_one_or_none()

    async def get_by_email(self, email: str) -> Customer | None:
        result = await self.session.execute(
            select(Customer).where(Customer.email == email)
        )
        return result.scalar_one_or_none()


class CustomerRefreshTokenRepository(BaseRepository[CustomerRefreshToken]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(CustomerRefreshToken, session)

    async def get_active_by_hash(self, token_hash: str) -> CustomerRefreshToken | None:
        from datetime import datetime, timezone
        result = await self.session.execute(
            select(CustomerRefreshToken).where(
                CustomerRefreshToken.token_hash == token_hash,
                CustomerRefreshToken.is_revoked == False,  # noqa: E712
                CustomerRefreshToken.expires_at > datetime.now(timezone.utc),
            )
        )
        return result.scalar_one_or_none()

    async def revoke_all_for_customer(self, customer_id) -> None:
        from sqlalchemy import update
        await self.session.execute(
            update(CustomerRefreshToken)
            .where(CustomerRefreshToken.customer_id == customer_id)
            .values(is_revoked=True)
        )
        await self.session.flush()
