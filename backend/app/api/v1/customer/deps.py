"""
Customer API dependencies — Step C1.
get_current_customer is the customer equivalent of get_current_user.
It reads from CUSTOMER_JWT_SECRET so staff tokens are always rejected.
"""
from __future__ import annotations

from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.customer_security import decode_customer_token
from app.core.database import get_db
from app.db.models.customer import Customer
from app.db.repositories.customer_repo import CustomerRepository

customer_bearer = HTTPBearer(auto_error=True)

_AUTH_EXC = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Invalid or expired customer token.",
    headers={"WWW-Authenticate": "Bearer"},
)


async def get_current_customer(
    credentials: HTTPAuthorizationCredentials = Depends(customer_bearer),
    db: AsyncSession = Depends(get_db),
) -> Customer:
    token = credentials.credentials
    try:
        payload = decode_customer_token(token)
    except JWTError:
        raise _AUTH_EXC

    if payload.get("type") != "customer_access":
        raise _AUTH_EXC

    customer_id = payload.get("sub")
    if not customer_id:
        raise _AUTH_EXC

    customer = await CustomerRepository(db).get_by_id(UUID(customer_id))
    if not customer or not customer.is_active:
        raise _AUTH_EXC

    return customer
