"""
Audit log — append-only compliance trail for every mutation across the system.
Captured by a service-layer hook or FastAPI middleware.
"""
from sqlalchemy import Column, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship

from .base import Base

from sqlalchemy import DateTime, func


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)

    # Who
    user_id    = Column(UUID(as_uuid=True), nullable=True)   # null for system actions
    user_email = Column(String(200))                          # denormalised for speed
    user_role  = Column(String(50))
    branch_id  = Column(UUID(as_uuid=True), nullable=True)
    ip_address = Column(String(50))
    user_agent = Column(String(500))

    # What
    action       = Column(String(100), nullable=False)        # CREATE | UPDATE | DELETE | LOGIN | etc.
    entity_type  = Column(String(100), nullable=False)        # "Patient" | "Invoice" | …
    entity_id    = Column(String(100))                        # UUID as string

    # Change snapshot
    old_values   = Column(JSONB)                              # null on CREATE
    new_values   = Column(JSONB)                              # null on DELETE

    # Context
    http_method  = Column(String(10))
    http_path    = Column(String(500))
    status_code  = Column(Integer)
    notes        = Column(Text)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)

    def __repr__(self) -> str:
        return f"<AuditLog {self.action} {self.entity_type}:{self.entity_id} by {self.user_email}>"
