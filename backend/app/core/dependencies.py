"""
FastAPI dependencies — unified for Steps 3–12.
Exports new names + backward-compatible aliases used in the Step 1 router.py.
"""
from __future__ import annotations
from uuid import UUID

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.redis_client import get_redis
from app.core.security import decode_token, token_fingerprint
from app.db.models.user import User, UserRole
from app.db.repositories.user_repo import UserRepository

bearer_scheme = HTTPBearer(auto_error=True)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
    redis=Depends(get_redis),
) -> User:
    token = credentials.credentials
    exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired token",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = decode_token(token)
    except JWTError:
        raise exc
    if payload.get("type") != "access":
        raise exc
    if await redis.exists(f"blocklist:{token_fingerprint(token)}"):
        raise exc
    user_id = payload.get("sub")
    if not user_id:
        raise exc
    user = await UserRepository(db).get_by_id(UUID(user_id))
    if not user or not user.is_active:
        raise exc
    return user


def require_roles(*roles: UserRole):
    """Dependency factory — gates a route to specific roles."""
    async def _check(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Required role(s): {[r.value for r in roles]}",
            )
        return current_user
    return _check


# Backward-compatible alias (used in Step-1 router.py)
def require_role(*roles: UserRole):
    return require_roles(*roles)


async def get_branch_id(
    current_user: User = Depends(get_current_user),
    x_branch_id: str | None = Header(default=None),
) -> UUID:
    if current_user.role == UserRole.SUPER_ADMIN:
        if x_branch_id:
            try:
                return UUID(x_branch_id)
            except ValueError:
                raise HTTPException(status_code=400, detail="Invalid X-Branch-Id header")
        if current_user.branch_id:
            return current_user.branch_id
        raise HTTPException(status_code=400, detail="SUPER_ADMIN must supply X-Branch-Id header")
    if not current_user.branch_id:
        raise HTTPException(status_code=400, detail="User has no branch assigned")
    return current_user.branch_id


# Backward-compatible alias (used in Step-1 router.py)
async def branch_scope(
    current_user: User = Depends(get_current_user),
    x_branch_id: str | None = Header(default=None),
) -> UUID:
    return await get_branch_id(current_user, x_branch_id)
