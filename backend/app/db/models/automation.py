"""
Automation engine models — Step 13.
"""
from __future__ import annotations

from sqlalchemy import (
    Boolean, Column, DateTime, ForeignKey,
    Integer, String, Text, func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship

from .base import Base, UUIDMixin


class AutomationRule(UUIDMixin, Base):
    """
    An IFTTT-style automation rule.

    trigger_event:  APPOINTMENT_NO_SHOW | APPOINTMENT_COMPLETED |
                    PACKAGE_EXPIRING    | LOW_STOCK | PATIENT_BIRTHDAY |
                    DAILY_SCHEDULE

    conditions: list of [{field, op, value}]
      field  — dotted path: "appointment.doctor_id", "invoice.amount", etc.
      op     — eq | neq | gt | lt | gte | lte | contains | starts_with
      value  — any scalar

    action_type:  SEND_WHATSAPP | SEND_SMS | SEND_EMAIL |
                  APPLY_NO_SHOW_FEE | SEND_INTERNAL_ALERT

    action_config (varies by action_type):
      SEND_WHATSAPP / SEND_SMS:
        { "message": "Hi {{patient_name}}, ..." }
      SEND_EMAIL:
        { "subject": "...", "message": "..." }
      APPLY_NO_SHOW_FEE:
        { "amount": 500, "description": "No-show fee" }
      SEND_INTERNAL_ALERT:
        { "recipient_email": "manager@clinic.com", "subject": "..." }
    """
    __tablename__ = "automation_rules"

    branch_id      = Column(UUID(as_uuid=True),
                            ForeignKey("branches.id", ondelete="CASCADE"),
                            nullable=False, index=True)
    created_by_id  = Column(UUID(as_uuid=True),
                            ForeignKey("users.id", ondelete="SET NULL"),
                            nullable=True)
    name           = Column(String(200), nullable=False)
    description    = Column(Text)
    is_active      = Column(Boolean, nullable=False, default=True, index=True)

    trigger_event  = Column(String(50), nullable=False, index=True)
    conditions     = Column(JSONB, nullable=False, default=list)
    action_type    = Column(String(50), nullable=False)
    action_config  = Column(JSONB, nullable=False, default=dict)
    cooldown_hours = Column(Integer, nullable=False, default=24)

    execution_count  = Column(Integer, nullable=False, default=0)
    last_executed_at = Column(DateTime(timezone=True), nullable=True)

    created_at = Column(DateTime(timezone=True),
                        server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True),
                        server_default=func.now(), nullable=False)

    executions  = relationship("RuleExecution", back_populates="rule",
                               cascade="all, delete-orphan",
                               order_by="RuleExecution.created_at.desc()")
    branch      = relationship("Branch")
    created_by  = relationship("User", foreign_keys=[created_by_id])

    def __repr__(self) -> str:
        return f"<AutomationRule {self.name!r} trigger={self.trigger_event}>"


class RuleExecution(UUIDMixin, Base):
    """Immutable log entry for every rule evaluation that produced an action."""
    __tablename__ = "automation_rule_executions"

    rule_id      = Column(UUID(as_uuid=True),
                          ForeignKey("automation_rules.id", ondelete="CASCADE"),
                          nullable=False, index=True)
    branch_id    = Column(UUID(as_uuid=True),
                          ForeignKey("branches.id", ondelete="CASCADE"),
                          nullable=False, index=True)
    patient_id   = Column(UUID(as_uuid=True),
                          ForeignKey("patients.id", ondelete="SET NULL"),
                          nullable=True, index=True)

    trigger_data  = Column(JSONB, nullable=False, default=dict)
    action_result = Column(JSONB, nullable=False, default=dict)
    status        = Column(String(20), nullable=False)   # SUCCESS | FAILED | SKIPPED
    error         = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True),
                        server_default=func.now(), nullable=False, index=True)

    rule    = relationship("AutomationRule", back_populates="executions")
    patient = relationship("Patient")

    def __repr__(self) -> str:
        return f"<RuleExecution rule={self.rule_id} status={self.status}>"
