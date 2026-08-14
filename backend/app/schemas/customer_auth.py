"""
Customer auth schemas — Step C1.
Request bodies and response models for OTP-based customer auth.
"""
from __future__ import annotations

import re
from datetime import date
from uuid import UUID

from pydantic import BaseModel, field_validator


# ── Requests ───────────────────────────────────────────────────────────────────

class SendOTPRequest(BaseModel):
    phone: str
    country_code: str = "+91"

    @field_validator("phone", mode="before")
    @classmethod
    def normalise_phone(cls, v: str) -> str:
        digits = re.sub(r"\D", "", v)
        if len(digits) == 10:
            return digits
        if len(digits) == 12 and digits.startswith("91"):
            return digits[2:]
        if len(digits) == 11 and digits.startswith("0"):
            return digits[1:]
        raise ValueError("Phone must be a 10-digit Indian mobile number")


class VerifyOTPRequest(BaseModel):
    phone: str
    otp: str
    device_info: str | None = None

    @field_validator("phone", mode="before")
    @classmethod
    def normalise_phone(cls, v: str) -> str:
        digits = re.sub(r"\D", "", v)
        if len(digits) == 10:
            return digits
        if len(digits) == 12 and digits.startswith("91"):
            return digits[2:]
        raise ValueError("Invalid phone number")

    @field_validator("otp", mode="before")
    @classmethod
    def validate_otp(cls, v: str) -> str:
        cleaned = v.strip()
        if not re.fullmatch(r"\d{6}", cleaned):
            raise ValueError("OTP must be exactly 6 digits")
        return cleaned


class RefreshTokenRequest(BaseModel):
    refresh_token: str


# ── Responses ──────────────────────────────────────────────────────────────────

class CustomerTokenResponse(BaseModel):
    access_token:  str
    refresh_token: str
    token_type:    str = "bearer"
    expires_in:    int          # seconds


class CustomerProfile(BaseModel):
    id:                  UUID
    phone:               str
    country_code:        str
    full_name:           str | None
    email:               str | None
    dob:                 date | None    # ISO date string
    gender:              str | None
    profile_picture_url: str | None
    is_active:           bool
    is_verified:         bool

    model_config = {"from_attributes": True}


class CustomerAuthResponse(BaseModel):
    tokens:   CustomerTokenResponse
    customer: CustomerProfile
    is_new:   bool    # True if this is first-time registration


class MessageResponse(BaseModel):
    message: str
