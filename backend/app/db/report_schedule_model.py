# app/db/models.py — ADD THIS CLASS
# ─────────────────────────────────────────────────────────────────────────────
# Add the ReportSchedule model to your existing models.py file.
# Place it after the existing ZohoSyncLog model.
# ─────────────────────────────────────────────────────────────────────────────

from sqlalchemy import (
    ARRAY, Boolean, Column, ForeignKey, String, Text, TIMESTAMP
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func

from app.db.session import Base   # your existing declarative Base


class ReportSchedule(Base):
    """
    Stores scheduled report delivery configurations per branch.
    Each row drives the Celery dispatch_due_schedules task.
    """
    __tablename__ = 'report_schedules'

    id           = Column(UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    branch_id    = Column(UUID(as_uuid=True), ForeignKey('branches.id', ondelete='CASCADE'), nullable=False)
    created_by   = Column(UUID(as_uuid=True), ForeignKey('users.id'), nullable=False)

    report_name  = Column(String(50),  nullable=False)              # e.g. 'dsr'
    format       = Column(String(10),  nullable=False)              # pdf | csv | xlsx
    frequency    = Column(String(10),  nullable=False)              # daily | weekly | monthly
    send_time    = Column(String(5),   nullable=False, default='21:00')  # HH:MM IST
    recipients   = Column(ARRAY(Text), nullable=False, default=list)
    is_active    = Column(Boolean,     nullable=False, default=True)

    last_sent_at = Column(TIMESTAMP(timezone=True), nullable=True)
    created_at   = Column(TIMESTAMP(timezone=True), server_default=func.now())
    updated_at   = Column(TIMESTAMP(timezone=True), server_default=func.now(), onupdate=func.now())
