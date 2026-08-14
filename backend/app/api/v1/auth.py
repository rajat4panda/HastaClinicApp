"""
Auth routes:
  POST /api/v1/auth/login    → email+password → access+refresh tokens
  POST /api/v1/auth/refresh  → rotate refresh token
  POST /api/v1/auth/logout   → revoke tokens
  GET  /api/v1/auth/me       → current user profile

Rate limits (P1-04):
  /login    5/minute per IP   (brute-force protection)
  /refresh  20/minute per IP  (token rotation abuse prevention)

Note: deliberately NOT using ``from __future__ import annotations`` here.
With that pragma active, every annotation becomes a string at runtime; the
``@limiter.limit`` decorator wraps the function with different ``__globals__``,
and FastAPI's forward-reference resolution fails to find Pydantic schemas
like ``LoginRequest``. Keeping real annotations avoids that interaction.
"""

from fastapi import APIRouter, Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.limiter import limiter
from app.core.redis_client import get_redis
from app.db.models.user import User
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    LoginResponse,
    MessageResponse,
    RefreshRequest,
    TokenResponse,
    UserProfile,
)
from app.services.auth_service import AuthService
from app.services.staff_admin_service import StaffAdminService

router = APIRouter(prefix="/auth", tags=["Authentication"])
bearer = HTTPBearer(auto_error=False)


def _service(db: AsyncSession = Depends(get_db), redis=Depends(get_redis)) -> AuthService:
    return AuthService(db, redis)


@router.post("/login", response_model=LoginResponse, summary="Login with email + password")
@limiter.limit(settings.RATE_LIMIT_AUTH)
async def login(
    request: Request,
    payload: LoginRequest,
    service: AuthService = Depends(_service),
) -> LoginResponse:
    return await service.login(payload)


@router.post("/refresh", response_model=TokenResponse, summary="Rotate refresh token")
@limiter.limit(settings.RATE_LIMIT_REFRESH)
async def refresh(
    request: Request,
    payload: RefreshRequest,
    service: AuthService = Depends(_service),
) -> TokenResponse:
    return await service.refresh(payload.refresh_token)


@router.post("/logout", response_model=MessageResponse, summary="Revoke tokens")
async def logout(
    credentials: HTTPAuthorizationCredentials = Depends(bearer),
    payload: RefreshRequest | None = None,
    service: AuthService = Depends(_service),
) -> MessageResponse:
    access_token  = credentials.credentials if credentials else None
    refresh_token = payload.refresh_token if payload else None
    if access_token:
        await service.logout(access_token, refresh_token)
    return MessageResponse(message="Logged out successfully")


@router.get("/me", response_model=UserProfile, summary="Get current user profile")
async def me(current_user: User = Depends(get_current_user)) -> UserProfile:
    return UserProfile.model_validate(current_user)


@router.post("/change-password", response_model=MessageResponse,
             summary="Change your own password (clears the forced-change flag)")
async def change_password(
    body:         ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db:           AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Self-service password change. Verifies the current password, enforces a
    minimum length and that the new password differs, and clears
    ``must_change_password`` — used both for routine changes and to satisfy the
    forced reset on first login for admin-created accounts."""
    await StaffAdminService(db).change_own_password(
        current_user, body.old_password, body.new_password
    )
    return MessageResponse(message="Password updated successfully.")
