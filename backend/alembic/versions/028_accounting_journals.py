"""028 — accounting: journal entries + accounting periods

New tables:
  accounting_periods    — monthly/quarterly lock periods
  journal_entries       — double-entry journal header
  journal_entry_lines   — debit / credit lines per entry

These tables power:
  - Manual adjustment journals
  - Auto-posted entries from payments (Step 15 Zoho prep)
  - Trial balance / P&L queries

Revision ID: 028_accounting_journals
Revises:     027_automation_rules
"""
from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID, JSONB
from alembic import op

revision = "028_accounting_journals"
down_revision = "027_automation_rules"
branch_labels = None
depends_on = None


def upgrade() -> None:

    # ── accounting_periods ─────────────────────────────────────────────────────
    op.create_table(
        "accounting_periods",
        sa.Column("id", UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("branch_id", UUID(as_uuid=True),
                  sa.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("period_type", sa.String(10), nullable=False,  # MONTHLY | QUARTERLY
                  server_default="MONTHLY"),
        sa.Column("year",        sa.Integer, nullable=False),
        sa.Column("month",       sa.Integer, nullable=True),     # 1-12 for MONTHLY
        sa.Column("quarter",     sa.Integer, nullable=True),     # 1-4 for QUARTERLY
        sa.Column("status",      sa.String(10), nullable=False,  # OPEN | CLOSED
                  server_default="OPEN"),
        sa.Column("closed_by_id", UUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("branch_id", "year", "month",
                            name="uq_accounting_period_branch_ym"),
    )
    op.create_index("ix_accounting_periods_branch_id",
                    "accounting_periods", ["branch_id"])

    # ── journal_entries ────────────────────────────────────────────────────────
    op.create_table(
        "journal_entries",
        sa.Column("id", UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("branch_id", UUID(as_uuid=True),
                  sa.ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_by_id", UUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),

        sa.Column("entry_number", sa.String(50),  nullable=False),
        sa.Column("entry_date",   sa.Date,         nullable=False),
        sa.Column("description",  sa.String(500),  nullable=False),
        sa.Column("entry_type",   sa.String(30),   nullable=False,  # MANUAL | AUTO_PAYMENT | AUTO_REFUND
                  server_default="MANUAL"),

        # Source reference (optional)
        sa.Column("invoice_id",  UUID(as_uuid=True),
                  sa.ForeignKey("invoices.id", ondelete="SET NULL"), nullable=True),
        sa.Column("payment_id",  UUID(as_uuid=True),
                  sa.ForeignKey("payments.id", ondelete="SET NULL"), nullable=True),

        sa.Column("total_debit",  sa.Numeric(14, 2), nullable=False),
        sa.Column("total_credit", sa.Numeric(14, 2), nullable=False),
        sa.Column("is_balanced",  sa.Boolean, nullable=False, server_default="true"),
        sa.Column("is_posted",    sa.Boolean, nullable=False, server_default="true"),
        sa.Column("notes", sa.Text),

        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("branch_id", "entry_number",
                            name="uq_journal_entry_number"),
    )
    op.create_index("ix_journal_entries_branch_id",
                    "journal_entries", ["branch_id"])
    op.create_index("ix_journal_entries_entry_date",
                    "journal_entries", ["entry_date"])
    op.create_index("ix_journal_entries_entry_type",
                    "journal_entries", ["entry_type"])

    # ── journal_entry_lines ────────────────────────────────────────────────────
    op.create_table(
        "journal_entry_lines",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("journal_entry_id", UUID(as_uuid=True),
                  sa.ForeignKey("journal_entries.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("account_code",  sa.String(20),  nullable=False),
        sa.Column("account_name",  sa.String(200), nullable=False),
        sa.Column("account_type",  sa.String(20),  nullable=False),  # ASSET|LIABILITY|EQUITY|REVENUE|EXPENSE
        sa.Column("debit",         sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("credit",        sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("description",   sa.String(500)),
        sa.Column("gst_rate",      sa.Numeric(5, 2),  nullable=True),
        sa.Column("tax_type",      sa.String(10),     nullable=True),  # CGST|SGST|IGST|NONE
    )
    op.create_index("ix_journal_lines_entry_id",
                    "journal_entry_lines", ["journal_entry_id"])
    op.create_index("ix_journal_lines_account_code",
                    "journal_entry_lines", ["account_code"])


def downgrade() -> None:
    op.drop_index("ix_journal_lines_account_code",
                  table_name="journal_entry_lines")
    op.drop_index("ix_journal_lines_entry_id",
                  table_name="journal_entry_lines")
    op.drop_table("journal_entry_lines")

    op.drop_index("ix_journal_entries_entry_type",
                  table_name="journal_entries")
    op.drop_index("ix_journal_entries_entry_date",
                  table_name="journal_entries")
    op.drop_index("ix_journal_entries_branch_id",
                  table_name="journal_entries")
    op.drop_table("journal_entries")

    op.drop_index("ix_accounting_periods_branch_id",
                  table_name="accounting_periods")
    op.drop_table("accounting_periods")
