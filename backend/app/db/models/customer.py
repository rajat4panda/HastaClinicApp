"""
Customer ORM models — Step C1 (Customer Auth).
Completely separate from the staff User model.
"""
from sqlalchemy import Boolean, Column, Date, DateTime, ForeignKey, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship

from app.db.models.base import Base
from app.db.types import EncryptedJSON, EncryptedString


class Customer(Base):
    __tablename__ = "customers"

    id                  = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    phone               = Column(String(15),  nullable=False, unique=True, index=True)
    country_code        = Column(String(5),   nullable=False, server_default="+91")
    full_name           = Column(String(200), nullable=True)
    email               = Column(String(200), nullable=True, index=True)
    dob                 = Column(Date,        nullable=True)
    gender              = Column(String(10),  nullable=True)   # MALE / FEMALE / OTHER
    profile_picture_url = Column(Text,        nullable=True)
    is_active           = Column(Boolean,     nullable=False, default=True)
    is_verified         = Column(Boolean,     nullable=False, default=False)

    # ── Extended profile fields (Step C3) ─────────────────────────────────────
    # NOTE: Encrypted at rest via EncryptedJSON / EncryptedString TypeDecorators
    # (S2.5). Reads transparently decrypt; writes transparently encrypt. The
    # underlying Postgres column types stay JSONB/Text; the migration widened
    # the VARCHAR columns to TEXT to fit Fernet ciphertext.
    medical_history         = Column(EncryptedJSON, nullable=False, server_default=text(
        """'{"conditions":[],"medications":[],"surgical_history":[],"notes":""}'::jsonb"""
    ))
    allergies               = Column(EncryptedJSON, nullable=False, server_default=text("'[]'::jsonb"))
    preferences             = Column(JSONB, nullable=False, server_default=text(
        """'{"sms":true,"email":true,"whatsapp":true,"push":true,"language":"en"}'::jsonb"""
    ))
    address                 = Column(EncryptedString, nullable=True)
    emergency_contact_name  = Column(EncryptedString, nullable=True)
    emergency_contact_phone = Column(EncryptedString, nullable=True)

    created_at          = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    updated_at          = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)

    refresh_tokens = relationship(
        "CustomerRefreshToken",
        back_populates="customer",
        cascade="all, delete-orphan",
    )


class CustomerRefreshToken(Base):
    __tablename__ = "customer_refresh_tokens"

    id          = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    customer_id = Column(UUID(as_uuid=True), ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash  = Column(String(64),  nullable=False, index=True)   # SHA-256 of the raw JWT
    device_info = Column(String(200), nullable=True)
    expires_at  = Column(DateTime(timezone=True), nullable=False)
    is_revoked  = Column(Boolean, nullable=False, default=False)
    created_at  = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)

    customer = relationship("Customer", back_populates="refresh_tokens")
