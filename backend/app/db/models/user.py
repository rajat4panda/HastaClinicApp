"""User model — staff accounts with role-based access.

P2-06: therapist profile fields added (bio, specialization, years_experience,
       photo_url, languages) to match migration 038_therapist_profile_fields.
"""
import enum

from sqlalchemy import Boolean, Column, DateTime, Enum, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from .base import Base, TimestampMixin, UUIDMixin


class UserRole(str, enum.Enum):
    SUPER_ADMIN   = "SUPER_ADMIN"
    BRANCH_MGR    = "BRANCH_MGR"
    DOCTOR        = "DOCTOR"
    FRONT_DESK    = "FRONT_DESK"
    CASHIER       = "CASHIER"
    INVENTORY_MGR = "INVENTORY_MGR"


class User(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "users"

    branch_id       = Column(UUID(as_uuid=True), ForeignKey("branches.id", ondelete="SET NULL"),
                             nullable=True)
    email           = Column(String(200), unique=True, nullable=False, index=True)
    hashed_password = Column(String(255), nullable=False)
    full_name       = Column(String(200), nullable=False)
    phone           = Column(String(20))
    role            = Column(Enum(UserRole, name="user_role_enum"), nullable=False)
    is_active       = Column(Boolean, nullable=False, default=True)
    # S23 — forces a password change on next login (set for admin-created staff
    # and admin password resets; cleared by POST /auth/change-password).
    must_change_password = Column(Boolean, nullable=False, default=False, server_default="false")
    last_login_at   = Column(String(50))

    # ── Therapist profile (P2-06 / migration 038) ─────────────────────────────
    # All nullable — existing records are unaffected. The booking flow shows
    # photo + bio when present, gracefully falls back to initials + role label.
    bio              = Column(String(500), nullable=True)
    specialization   = Column(String(200), nullable=True)
    years_experience = Column(Integer,     nullable=True)
    photo_url        = Column(Text,        nullable=True)
    # Comma-separated language codes, e.g. "en,ml,hi". Rendered as a tag list
    # in the booking UI. Kept as a simple string for now.
    languages        = Column(String(200), nullable=True)

    branch               = relationship("Branch", back_populates="users")
    appointments_handled = relationship("Appointment", back_populates="doctor",
                                        foreign_keys="Appointment.doctor_id", lazy="dynamic")
    clinical_notes       = relationship("ClinicalNote", back_populates="doctor", lazy="dynamic")
    schedules            = relationship("StaffSchedule", back_populates="user",
                                        foreign_keys="StaffSchedule.user_id", lazy="selectin")
    leaves               = relationship("StaffLeave", back_populates="user",
                                        foreign_keys="StaffLeave.user_id", lazy="dynamic")
    refresh_tokens       = relationship("StaffRefreshToken", back_populates="user",
                                        cascade="all, delete-orphan", lazy="dynamic")

    def __repr__(self) -> str:
        return f"<User {self.email} [{self.role}]>"


class StaffRefreshToken(UUIDMixin, Base):
    """Server-side refresh-token store for staff users (P1-08 / G-M2)."""
    __tablename__ = "staff_refresh_tokens"

    user_id     = Column(UUID(as_uuid=True),
                         ForeignKey("users.id", ondelete="CASCADE"),
                         nullable=False, index=True)
    token_hash  = Column(String(64), nullable=False, index=True)
    device_info = Column(String(200), nullable=True)
    expires_at  = Column(DateTime(timezone=True), nullable=False)
    is_revoked  = Column(Boolean, nullable=False, default=False, server_default="false")
    created_at  = Column(DateTime(timezone=True),
                         server_default=func.now(), nullable=False)

    user = relationship("User", back_populates="refresh_tokens")

    def __repr__(self) -> str:
        status = "revoked" if self.is_revoked else "active"
        return f"<StaffRefreshToken user={self.user_id} {status}>"
