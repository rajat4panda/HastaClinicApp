"""027 — automation rules engine

Two new tables:
  automation_rules           — rule definitions (trigger → conditions → action)
  automation_rule_executions — immutable log of every rule firing

Trigger events:
  APPOINTMENT_NO_SHOW | APPOINTMENT_COMPLETED | PACKAGE_EXPIRING
  LOW_STOCK | PATIENT_BIRTHDAY | DAILY_SCHEDULE

Action types:
  SEND_WHATSAPP | SEND_SMS | SEND_EMAIL
  APPLY_NO_SHOW_FEE | SEND_INTERNAL_ALERT

Revision ID: 027_automation_rules
Revises:     026_inventory_purchase_orders
"""
from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID
from alembic import op

revision = "027_automation_rules"
down_revision = "026_inventory_purchase_orders"
branch_labels = None
depends_on = None


def upgrade() -> None:

    # ── automation_rules ──────────────────────────────────────────────────────
    op.create_table(
        "automation_rules",
        sa.Column("id", UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("branch_id", UUID(as_uuid=True),
                  sa.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_by_id", UUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),

        # Rule identity
        sa.Column("name",        sa.String(200), nullable=False),
        sa.Column("description", sa.Text),
        sa.Column("is_active",   sa.Boolean, nullable=False, server_default="true"),

        # Trigger
        sa.Column("trigger_event", sa.String(50), nullable=False),
        # Conditions: [{field, op, value}]  — empty = always fires
        sa.Column("conditions", JSONB, nullable=False,
                  server_default=sa.text("'[]'::jsonb")),

        # Action
        sa.Column("action_type",   sa.String(50), nullable=False),
        # Action config varies by type:
        #   SEND_WHATSAPP / SEND_SMS / SEND_EMAIL: {message_template}
        #   APPLY_NO_SHOW_FEE:                     {amount, description}
        #   SEND_INTERNAL_ALERT:                   {recipient_email, subject}
        sa.Column("action_config", JSONB, nullable=False,
                  server_default=sa.text("'{}'::jsonb")),

        # Throttling — don't fire more than once per patient per N hours
        sa.Column("cooldown_hours", sa.Integer, nullable=False,
                  server_default="24"),

        # Stats
        sa.Column("execution_count",  sa.Integer, nullable=False,
                  server_default="0"),
        sa.Column("last_executed_at", sa.DateTime(timezone=True), nullable=True),

        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_automation_rules_branch_id",
                    "automation_rules", ["branch_id"])
    op.create_index("ix_automation_rules_trigger_event",
                    "automation_rules", ["trigger_event"])
    op.create_index("ix_automation_rules_is_active",
                    "automation_rules", ["is_active"])

    # ── automation_rule_executions ─────────────────────────────────────────────
    op.create_table(
        "automation_rule_executions",
        sa.Column("id", UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("rule_id", UUID(as_uuid=True),
                  sa.ForeignKey("automation_rules.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("branch_id", UUID(as_uuid=True),
                  sa.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("patient_id", UUID(as_uuid=True),
                  sa.ForeignKey("patients.id", ondelete="SET NULL"), nullable=True),

        # What triggered this execution
        sa.Column("trigger_data", JSONB, nullable=False,
                  server_default=sa.text("'{}'::jsonb")),
        # What the action did
        sa.Column("action_result", JSONB, nullable=False,
                  server_default=sa.text("'{}'::jsonb")),

        sa.Column("status", sa.String(20), nullable=False),  # SUCCESS|FAILED|SKIPPED
        sa.Column("error",  sa.Text, nullable=True),

        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_rule_executions_rule_id",
                    "automation_rule_executions", ["rule_id"])
    op.create_index("ix_rule_executions_branch_id",
                    "automation_rule_executions", ["branch_id"])
    op.create_index("ix_rule_executions_patient_id",
                    "automation_rule_executions", ["patient_id"])
    op.create_index("ix_rule_executions_created_at",
                    "automation_rule_executions", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_rule_executions_created_at",
                  table_name="automation_rule_executions")
    op.drop_index("ix_rule_executions_patient_id",
                  table_name="automation_rule_executions")
    op.drop_index("ix_rule_executions_branch_id",
                  table_name="automation_rule_executions")
    op.drop_index("ix_rule_executions_rule_id",
                  table_name="automation_rule_executions")
    op.drop_table("automation_rule_executions")

    op.drop_index("ix_automation_rules_is_active",   table_name="automation_rules")
    op.drop_index("ix_automation_rules_trigger_event", table_name="automation_rules")
    op.drop_index("ix_automation_rules_branch_id",   table_name="automation_rules")
    op.drop_table("automation_rules")
