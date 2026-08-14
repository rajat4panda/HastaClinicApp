"""
Accounting models — Step 14.
"""
from __future__ import annotations

from sqlalchemy import (
    Boolean, Column, Date, DateTime, ForeignKey,
    Integer, Numeric, String, Text, UniqueConstraint, func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from .base import Base, UUIDMixin


# ── Chart of Accounts — static constants (no DB table needed) ─────────────────

CHART_OF_ACCOUNTS = {
    # ASSETS
    "1001": ("Cash in Hand",        "ASSET"),
    "1002": ("Cash at Bank",        "ASSET"),
    "1003": ("Accounts Receivable", "ASSET"),
    "1004": ("Inventory Assets",    "ASSET"),
    # LIABILITIES
    "2001": ("GST Payable — CGST",  "LIABILITY"),
    "2002": ("GST Payable — SGST",  "LIABILITY"),
    "2003": ("GST Payable — IGST",  "LIABILITY"),
    "2004": ("Accounts Payable",    "LIABILITY"),
    "2005": ("Gift Card Liability", "LIABILITY"),
    # EQUITY
    "3001": ("Retained Earnings",   "EQUITY"),
    # REVENUE
    "4001": ("Service Revenue",     "REVENUE"),
    "4002": ("Package Revenue",     "REVENUE"),
    "4003": ("Product Sales",       "REVENUE"),
    "4004": ("Membership Revenue",  "REVENUE"),
    "4005": ("No-Show Fee Revenue", "REVENUE"),   # moved from 5003
    # EXPENSE
    "5001": ("Cost of Goods Sold",  "EXPENSE"),
    "5002": ("Consumables Used",    "EXPENSE"),
    "5003": ("Complimentary / Write-off", "EXPENSE"),   # was a misnumbered REVENUE row
}

PAYMENT_MODE_TO_ACCOUNT = {
    "CASH":          ("1001", "Cash in Hand"),
    "CARD":          ("1002", "Cash at Bank"),
    "UPI":           ("1002", "Cash at Bank"),
    "BANK_TRANSFER": ("1002", "Cash at Bank"),
    "PACKAGE":       ("4002", "Package Revenue"),
    "COMPLIMENTARY": ("5003", "Complimentary / Write-off"),
}


# ── AccountingPeriod ──────────────────────────────────────────────────────────

class AccountingPeriod(UUIDMixin, Base):
    """
    Monthly accounting lock period.
    Once CLOSED, journals for that period cannot be added without reopening.
    """
    __tablename__ = "accounting_periods"
    __table_args__ = (
        UniqueConstraint("branch_id", "year", "month",
                         name="uq_accounting_period_branch_ym"),
    )

    branch_id    = Column(UUID(as_uuid=True),
                          ForeignKey("branches.id", ondelete="CASCADE"),
                          nullable=False, index=True)
    period_type  = Column(String(10), nullable=False, default="MONTHLY")
    year         = Column(Integer, nullable=False)
    month        = Column(Integer, nullable=True)    # 1-12
    quarter      = Column(Integer, nullable=True)    # 1-4
    status       = Column(String(10), nullable=False, default="OPEN")
    closed_by_id = Column(UUID(as_uuid=True),
                          ForeignKey("users.id", ondelete="SET NULL"),
                          nullable=True)
    closed_at    = Column(DateTime(timezone=True), nullable=True)
    notes        = Column(Text)
    created_at   = Column(DateTime(timezone=True),
                          server_default=func.now(), nullable=False)

    branch    = relationship("Branch")
    closed_by = relationship("User", foreign_keys=[closed_by_id])

    def __repr__(self) -> str:
        return f"<AccountingPeriod {self.year}-{self.month:02d} [{self.status}]>"


# ── JournalEntry ──────────────────────────────────────────────────────────────

class JournalEntry(UUIDMixin, Base):
    """
    Double-entry journal header.
    entry_type: MANUAL | AUTO_PAYMENT | AUTO_REFUND
    total_debit must equal total_credit (is_balanced = True).
    """
    __tablename__ = "journal_entries"
    __table_args__ = (
        UniqueConstraint("branch_id", "entry_number",
                         name="uq_journal_entry_number"),
    )

    branch_id     = Column(UUID(as_uuid=True),
                           ForeignKey("branches.id", ondelete="RESTRICT"),
                           nullable=False, index=True)
    created_by_id = Column(UUID(as_uuid=True),
                           ForeignKey("users.id", ondelete="SET NULL"),
                           nullable=True)
    invoice_id    = Column(UUID(as_uuid=True),
                           ForeignKey("invoices.id", ondelete="SET NULL"),
                           nullable=True)
    payment_id    = Column(UUID(as_uuid=True),
                           ForeignKey("payments.id", ondelete="SET NULL"),
                           nullable=True)

    entry_number  = Column(String(50),  nullable=False)
    entry_date    = Column(Date,         nullable=False, index=True)
    description   = Column(String(500), nullable=False)
    entry_type    = Column(String(30),  nullable=False, default="MANUAL", index=True)
    total_debit   = Column(Numeric(14, 2), nullable=False)
    total_credit  = Column(Numeric(14, 2), nullable=False)
    is_balanced   = Column(Boolean, nullable=False, default=True)
    is_posted     = Column(Boolean, nullable=False, default=True)
    notes         = Column(Text)
    created_at    = Column(DateTime(timezone=True),
                           server_default=func.now(), nullable=False)
    updated_at    = Column(DateTime(timezone=True),
                           server_default=func.now(), nullable=False)

    lines      = relationship("JournalEntryLine", back_populates="entry",
                              cascade="all, delete-orphan")
    branch     = relationship("Branch")
    created_by = relationship("User", foreign_keys=[created_by_id])

    def __repr__(self) -> str:
        return f"<JournalEntry {self.entry_number} ₹{self.total_debit}>"


# ── JournalEntryLine ──────────────────────────────────────────────────────────

class JournalEntryLine(Base):
    """
    A single debit or credit line in a journal entry.
    Exactly one of debit or credit will be non-zero per line.
    """
    __tablename__ = "journal_entry_lines"

    id                = Column(Integer, primary_key=True, autoincrement=True)
    journal_entry_id  = Column(UUID(as_uuid=True),
                               ForeignKey("journal_entries.id", ondelete="CASCADE"),
                               nullable=False, index=True)
    account_code      = Column(String(20),  nullable=False, index=True)
    account_name      = Column(String(200), nullable=False)
    account_type      = Column(String(20),  nullable=False)
    debit             = Column(Numeric(14, 2), nullable=False, default=0)
    credit            = Column(Numeric(14, 2), nullable=False, default=0)
    description       = Column(String(500))
    gst_rate          = Column(Numeric(5, 2), nullable=True)
    tax_type          = Column(String(10),    nullable=True)  # CGST|SGST|IGST|NONE

    entry = relationship("JournalEntry", back_populates="lines")

    def __repr__(self) -> str:
        side = f"Dr {self.debit}" if self.debit else f"Cr {self.credit}"
        return f"<JournalLine {self.account_code} {side}>"
