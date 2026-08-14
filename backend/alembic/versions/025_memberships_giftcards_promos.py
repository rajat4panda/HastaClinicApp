"""025 — memberships, gift cards, promo codes

New tables:
  membership_tiers        — plan definitions (Monthly Gold, Annual Platinum, etc.)
  patient_memberships     — patient enrollment in a tier
  gift_cards              — issued gift cards with unique codes + balance
  gift_card_transactions  — immutable ledger of every gift card balance change
  promo_codes             — discount codes with usage limits and expiry

Revision ID: 025_memberships_giftcards_promos
Revises:     024_clinical_enhancements
"""
from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID, JSONB
from alembic import op

revision = "025_memberships_giftcards_promos"
down_revision = "024_clinical_enhancements"
branch_labels = None
depends_on = None


def upgrade() -> None:

    # ── membership_tiers ──────────────────────────────────────────────────────
    op.create_table(
        "membership_tiers",
        sa.Column("id", UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("branch_id", UUID(as_uuid=True),
                  sa.ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("name",             sa.String(200), nullable=False),
        sa.Column("description",      sa.Text),
        sa.Column("billing_cycle",    sa.String(20),  nullable=False,  # MONTHLY | ANNUAL | ONE_TIME
                  server_default="MONTHLY"),
        sa.Column("price",            sa.Numeric(12, 2), nullable=False),
        sa.Column("gst_rate",         sa.Numeric(5,  2), server_default="18.0"),
        sa.Column("discount_pct",     sa.Numeric(5,  2), server_default="0"),   # % off all services
        sa.Column("free_consultations", sa.Integer,   server_default="0"),
        sa.Column("perks_json",       JSONB,  server_default=sa.text("'[]'::jsonb")),
        sa.Column("is_active",        sa.Boolean, nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_membership_tiers_branch_id", "membership_tiers", ["branch_id"])

    # ── patient_memberships ────────────────────────────────────────────────────
    op.create_table(
        "patient_memberships",
        sa.Column("id", UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("patient_id", UUID(as_uuid=True),
                  sa.ForeignKey("patients.id", ondelete="CASCADE"), nullable=False),
        sa.Column("tier_id", UUID(as_uuid=True),
                  sa.ForeignKey("membership_tiers.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("branch_id", UUID(as_uuid=True),
                  sa.ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("invoice_id", UUID(as_uuid=True),
                  sa.ForeignKey("invoices.id", ondelete="SET NULL"), nullable=True),
        sa.Column("start_date",  sa.Date, nullable=False),
        sa.Column("end_date",    sa.Date, nullable=False),
        sa.Column("status",      sa.String(20), nullable=False,  # ACTIVE | EXPIRED | CANCELLED
                  server_default="ACTIVE"),
        sa.Column("auto_renew",  sa.Boolean, nullable=False, server_default="false"),
        sa.Column("consultations_used", sa.Integer, server_default="0"),
        sa.Column("notes",       sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_patient_memberships_patient_id", "patient_memberships", ["patient_id"])
    op.create_index("ix_patient_memberships_branch_id",  "patient_memberships", ["branch_id"])
    op.create_index("ix_patient_memberships_status",     "patient_memberships", ["status"])

    # ── gift_cards ─────────────────────────────────────────────────────────────
    op.create_table(
        "gift_cards",
        sa.Column("id", UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("branch_id", UUID(as_uuid=True),
                  sa.ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("code",           sa.String(30), nullable=False, unique=True),
        sa.Column("initial_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("balance",        sa.Numeric(12, 2), nullable=False),
        sa.Column("issued_to_patient_id", UUID(as_uuid=True),
                  sa.ForeignKey("patients.id", ondelete="SET NULL"), nullable=True),
        sa.Column("issued_by_user_id", UUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("expiry_date",    sa.Date, nullable=True),
        sa.Column("is_active",      sa.Boolean, nullable=False, server_default="true"),
        sa.Column("notes",          sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_gift_cards_branch_id", "gift_cards", ["branch_id"])
    op.create_index("ix_gift_cards_code",      "gift_cards", ["code"])

    # ── gift_card_transactions — immutable ledger ──────────────────────────────
    op.create_table(
        "gift_card_transactions",
        sa.Column("id", UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("gift_card_id", UUID(as_uuid=True),
                  sa.ForeignKey("gift_cards.id", ondelete="CASCADE"), nullable=False),
        sa.Column("invoice_id", UUID(as_uuid=True),
                  sa.ForeignKey("invoices.id", ondelete="SET NULL"), nullable=True),
        sa.Column("transaction_type", sa.String(20), nullable=False),  # ISSUE | REDEEM | REFUND | VOID
        sa.Column("amount",           sa.Numeric(12, 2), nullable=False),
        sa.Column("balance_after",    sa.Numeric(12, 2), nullable=False),
        sa.Column("notes",            sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_gift_card_txn_gift_card_id", "gift_card_transactions", ["gift_card_id"])

    # ── promo_codes ────────────────────────────────────────────────────────────
    op.create_table(
        "promo_codes",
        sa.Column("id", UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("branch_id", UUID(as_uuid=True),
                  sa.ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("code",            sa.String(50), nullable=False),
        sa.Column("description",     sa.Text),
        sa.Column("discount_type",   sa.String(10), nullable=False),  # PCT | FIXED
        sa.Column("discount_value",  sa.Numeric(12, 2), nullable=False),
        sa.Column("min_order_amount", sa.Numeric(12, 2), server_default="0"),
        sa.Column("max_discount_amount", sa.Numeric(12, 2), nullable=True),  # cap for PCT codes
        sa.Column("usage_limit",     sa.Integer, nullable=True),   # NULL = unlimited
        sa.Column("usage_count",     sa.Integer, nullable=False, server_default="0"),
        sa.Column("per_patient_limit", sa.Integer, server_default="1"),
        sa.Column("valid_from",      sa.Date, nullable=True),
        sa.Column("valid_until",     sa.Date, nullable=True),
        sa.Column("is_active",       sa.Boolean, nullable=False, server_default="true"),
        sa.Column("applicable_to",   sa.String(30), server_default="ALL"),  # ALL|PACKAGES|SERVICES
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("branch_id", "code", name="uq_promo_code_branch"),
    )
    op.create_index("ix_promo_codes_branch_id", "promo_codes", ["branch_id"])
    op.create_index("ix_promo_codes_code",      "promo_codes", ["code"])


def downgrade() -> None:
    op.drop_index("ix_promo_codes_code",      table_name="promo_codes")
    op.drop_index("ix_promo_codes_branch_id", table_name="promo_codes")
    op.drop_table("promo_codes")

    op.drop_index("ix_gift_card_txn_gift_card_id", table_name="gift_card_transactions")
    op.drop_table("gift_card_transactions")

    op.drop_index("ix_gift_cards_code",      table_name="gift_cards")
    op.drop_index("ix_gift_cards_branch_id", table_name="gift_cards")
    op.drop_table("gift_cards")

    op.drop_index("ix_patient_memberships_status",     table_name="patient_memberships")
    op.drop_index("ix_patient_memberships_branch_id",  table_name="patient_memberships")
    op.drop_index("ix_patient_memberships_patient_id", table_name="patient_memberships")
    op.drop_table("patient_memberships")

    op.drop_index("ix_membership_tiers_branch_id", table_name="membership_tiers")
    op.drop_table("membership_tiers")
