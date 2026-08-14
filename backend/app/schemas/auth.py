"""Auth Pydantic schemas — request bodies and response models."""
from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, EmailStr, field_validator


# ── Requests ───────────────────────────────────────────────────────────────────

class LoginRequest(BaseModel):
    email: EmailStr
    password: str
    device_info: str | None = None

    @field_validator("email", mode="before")
    @classmethod
    def normalise_email(cls, v: str) -> str:
        return v.lower().strip()


class RefreshRequest(BaseModel):
    refresh_token: str


# ── Responses ──────────────────────────────────────────────────────────────────

class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int          # seconds


class UserProfile(BaseModel):
    id: UUID
    email: str
    full_name: str
    role: str
    branch_id: UUID | None
    is_active: bool
    must_change_password: bool = False

    model_config = {"from_attributes": True}


class LoginResponse(BaseModel):
    tokens: TokenResponse
    user: UserProfile


class MessageResponse(BaseModel):
    message: str


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str
