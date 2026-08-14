"""
Zoho Books integration model:
  - ZohoSyncLog — tracks every sync attempt for invoices, payments, contacts
"""
import enum

from sqlalchemy import Column, Enum, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from .base import Base

from sqlalchemy import DateTime, func


class ZohoEntityType(str, enum.Enum):
    CONTACT  = "CONTACT"
    INVOICE  = "INVOICE"
    PAYMENT  = "PAYMENT"
    CREDIT   = "CREDIT"


class ZohoStatus(str, enum.Enum):
    PENDING = "PENDING"
    SUCCESS = "SUCCESS"
    FAILED  = "FAILED"
    SKIPPED = "SKIPPED"
    RETRY   = "RETRY"


class ZohoSyncLog(Base):
    __tablename__ = "zoho_sync_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)

    entity_type   = Column(Enum(ZohoEntityType, name="zoho_entity_type_enum"), nullable=False, index=True)
    entity_id     = Column(UUID(as_uuid=True), nullable=False, index=True)     # local record UUID
    zoho_id       = Column(String(100), index=True)                            # Zoho's ID once synced
    zoho_url      = Column(Text)

    status        = Column(Enum(ZohoStatus, name="zoho_status_enum"), nullable=False, default=ZohoStatus.PENDING)
    attempt_count = Column(Integer, nullable=False, default=0)
    last_error    = Column(Text)
    payload_hash  = Column(String(64))     # SHA-256 of the outbound payload — detect duplicates

    synced_at  = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    def __repr__(self) -> str:
        return f"<ZohoSyncLog {self.entity_type}:{self.entity_id} [{self.status}]>"
