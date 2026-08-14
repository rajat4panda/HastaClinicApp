"""
ReportSchedule — configuration for scheduled report email delivery.

Added to Alembic chain at 045_report_schedules. Dispatched by
app.tasks.report_schedule_tasks.dispatch_due_schedules (Celery Beat, */1 min).
"""
from __future__ import annotations

from sqlalchemy import (
    ARRAY, Boolean, Column, DateTime, Enum, ForeignKey, String, Text, func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from .base import Base, UUIDMixin, TimestampMixin


class ReportSchedule(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "report_schedules"

    branch_id     = Column(
        UUID(as_uuid=True),
        ForeignKey("branches.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    created_by_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    report_name = Column(String(50), nullable=False)
    format      = Column(
        Enum("PDF", "CSV", "XLSX",
             name="report_export_format_enum",
             create_type=False),
        nullable=False,
    )
    frequency   = Column(
        Enum("DAILY", "WEEKLY", "MONTHLY",
             name="report_frequency_enum",
             create_type=False),
        nullable=False,
    )

    send_time   = Column(String(5), nullable=False, default="21:00")
    recipients  = Column(ARRAY(Text), nullable=False, default=list)
    is_active   = Column(Boolean, nullable=False, default=True)

    last_sent_at = Column(DateTime(timezone=True), nullable=True)
    last_error   = Column(Text, nullable=True)

    branch     = relationship("Branch")
    created_by = relationship("User", foreign_keys=[created_by_id])

    def __repr__(self) -> str:
        return f"<ReportSchedule {self.report_name} {self.frequency}@{self.send_time}>"
