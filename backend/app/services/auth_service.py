"""Auth service — login, refresh, logout (P1-08)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from jose import JWTError
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    token_fingerprint,
    verify_password,
)
from app.db.repositories.staff_refresh_token_repo import StaffRefreshTokenRepository
from app.db.repositories.user_repo import UserRepository
from app.schemas.auth import LoginRequest, LoginResponse, TokenResponse, UserProfile


class AuthService:
    def __init__(self, db: AsyncSession, redis: Redis) -> None:
        self.db = db
        self.redis = redis
        self.user_repo = UserRepository(db)
        self.token_repo = StaffRefreshTokenRepository(db)

    async def login(self, payload: LoginRequest) -> LoginResponse:
        user = await self.user_repo.get_by_email(payload.email)

        if not user or not verify_password(payload.password, user.hashed_password):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Incorrect email or password",
            )

        if not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Account is disabled. Contact your administrator.",
            )

        access_token  = create_access_token(
            str(user.id), user.role.value, str(user.branch_id) if user.branch_id else None
        )
        refresh_token = create_refresh_token(str(user.id))

        await self.token_repo.create(
            user_id=user.id,
            token_hash=token_fingerprint(refresh_token),
            device_info=payload.device_info,
            expires_at=datetime.now(timezone.utc)
                       + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        )

        await self.user_repo.update(user, last_login_at=datetime.now(timezone.utc).isoformat())
        await self.db.commit()

        return LoginResponse(
            tokens=TokenResponse(
                access_token=access_token,
                refresh_token=refresh_token,
                expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
            ),
            user=UserProfile.model_validate(user),
        )

    async def refresh(self, refresh_token: str) -> TokenResponse:
        invalid_exc = HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token",
        )
        try:
            payload = decode_token(refresh_token)
        except JWTError:
            raise invalid_exc

        if payload.get("type") != "refresh":
            raise invalid_exc

        token_hash = token_fingerprint(refresh_token)
        token_record = await self.token_repo.get_active_by_hash(token_hash)
        if not token_record:
            raise invalid_exc

        user = await self.user_repo.get_by_id(token_record.user_id)
        if not user or not user.is_active:
            raise invalid_exc

        await self.token_repo.update(token_record, is_revoked=True)

        new_access  = create_access_token(
            str(user.id), user.role.value, str(user.branch_id) if user.branch_id else None
        )
        new_refresh = create_refresh_token(str(user.id))

        await self.token_repo.create(
            user_id=user.id,
            token_hash=token_fingerprint(new_refresh),
            device_info=token_record.device_info,
            expires_at=datetime.now(timezone.utc)
                       + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        )
        await self.db.commit()

        return TokenResponse(
            access_token=new_access,
            refresh_token=new_refresh,
            expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        )

    async def logout(self, access_token: str, refresh_token: str | None = None) -> None:
        if access_token:
            try:
                payload = decode_token(access_token)
                exp: int = payload.get("exp", 0)
                ttl = max(exp - int(datetime.now(timezone.utc).timestamp()), 1)
                await self.redis.setex(
                    f"blocklist:{token_fingerprint(access_token)}", ttl, "1",
                )
            except JWTError:
                pass

        if refresh_token:
            token_record = await self.token_repo.get_active_by_hash(
                token_fingerprint(refresh_token)
            )
            if token_record:
                await self.token_repo.update(token_record, is_revoked=True)
                await self.db.commit()
