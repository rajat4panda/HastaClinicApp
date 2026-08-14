"""055 — Lead CRM foundation (S4)

Revision ID: 055_leads
Revises:     054_gdpr_deletion_requests

Creates:
  - leads
  - lead_activities
  - enums: lead_stage, lead_lost_reason, lead_activity_type

Backfill:
  - Every existing callback_requests row is mirrored into leads with
    source='customer_app' and source_callback_request_id pointing back.
    Idempotent via UNIQUE(source_callback_request_id) — re-running picks
    up only callbacks that weren't backfilled yet.

Encryption note
---------------
``leads.phone`` and ``leads.email`` are stored as plaintext TEXT here.
The application layer wraps them in EncryptedString TypeDecorators
(see app/db/models/lead.py + app/db/types.py), so writes after this
migration produce ciphertext. The backfill block below encrypts the
existing callback_request.phone before inserting it, so the leads
table is consistent from row 1.
"""
import json
import os

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import UUID

revision = "055_leads"
down_revision = "054_gdpr_deletion_requests"
branch_labels = None
depends_on = None


def _enc(plaintext) -> str | None:
    """Encrypt a plaintext value for storage in an EncryptedString column."""
    from app.core.encryption import encrypt_str, looks_encrypted

    if plaintext is None:
        return None
    if not isinstance(plaintext, str):
        plaintext = str(plaintext)
    if looks_encrypted(plaintext):
        return plaintext
    return encrypt_str(plaintext)


def upgrade() -> None:
    # Encryption key required for the backfill block.
    if not os.environ.get("ENCRYPTION_KEY_PRIMARY", "").strip():
        raise RuntimeError(
            "ENCRYPTION_KEY_PRIMARY is not set. The lead backfill needs it "
            "to encrypt phone numbers from callback_requests before insert."
        )

    # ── Enums ────────────────────────────────────────────────────────────
    # We wrap each CREATE TYPE in a DO block that checks pg_type first.
    # Postgres has no `CREATE TYPE IF NOT EXISTS`, and the previous run of
    # this migration may have created the enums before rolling back the
    # table creation on a transient error. The DO-block guard makes the
    # migration idempotent on re-run.
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'lead_stage') THEN
                CREATE TYPE lead_stage AS ENUM
                    ('NEW', 'CONTACTED', 'QUALIFIED', 'CONSULTED', 'WON', 'LOST');
            END IF;
        END$$;
    """)
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'lead_lost_reason') THEN
                CREATE TYPE lead_lost_reason AS ENUM
                    ('PRICE', 'UNREACHABLE', 'NOT_ELIGIBLE', 'COMPETITOR',
                     'NO_INTEREST', 'DUPLICATE', 'OTHER');
            END IF;
        END$$;
    """)
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'lead_activity_type') THEN
                CREATE TYPE lead_activity_type AS ENUM
                    ('CREATED', 'ASSIGNED', 'CONTACTED', 'NOTE',
                     'STAGE_CHANGE', 'CONVERTED', 'LOST');
            END IF;
        END$$;
    """)

    # ── leads ────────────────────────────────────────────────────────────
    op.create_table(
        "leads",
        sa.Column("id", UUID(as_uuid=True),
                  server_default=sa.text("gen_random_uuid()"),
                  primary_key=True),

        sa.Column("branch_id", UUID(as_uuid=True),
                  sa.ForeignKey("branches.id", ondelete="SET NULL"),
                  nullable=True),

        sa.Column("full_name", sa.String(200), nullable=False),
        # phone and email are stored as TEXT to fit Fernet ciphertext (S2.5).
        sa.Column("phone", sa.Text, nullable=False),
        sa.Column("email", sa.Text, nullable=True),

        sa.Column("stage", postgresql.ENUM(
            "NEW", "CONTACTED", "QUALIFIED", "CONSULTED", "WON", "LOST",
            name="lead_stage", create_type=False,
        ), nullable=False, server_default="NEW"),

        sa.Column("owner_id", UUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="SET NULL"),
                  nullable=True),

        sa.Column("source",       sa.String(50),  nullable=False, server_default="unknown"),
        sa.Column("utm_source",   sa.String(100), nullable=True),
        sa.Column("utm_medium",   sa.String(100), nullable=True),
        sa.Column("utm_campaign", sa.String(100), nullable=True),

        sa.Column("interested_service_ids", sa.Text, nullable=True),
        sa.Column("notes",                  sa.Text, nullable=True),

        sa.Column("first_contacted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_contacted_at",  sa.DateTime(timezone=True), nullable=True),
        sa.Column("qualified_at",       sa.DateTime(timezone=True), nullable=True),
        sa.Column("consulted_at",       sa.DateTime(timezone=True), nullable=True),
        sa.Column("won_at",             sa.DateTime(timezone=True), nullable=True),
        sa.Column("lost_at",            sa.DateTime(timezone=True), nullable=True),

        sa.Column("lost_reason", postgresql.ENUM(
            "PRICE", "UNREACHABLE", "NOT_ELIGIBLE", "COMPETITOR",
            "NO_INTEREST", "DUPLICATE", "OTHER",
            name="lead_lost_reason", create_type=False,
        ), nullable=True),
        sa.Column("lost_notes", sa.Text, nullable=True),

        sa.Column("converted_patient_id", UUID(as_uuid=True),
                  sa.ForeignKey("patients.id", ondelete="SET NULL"),
                  nullable=True),

        sa.Column("source_callback_request_id", UUID(as_uuid=True),
                  sa.ForeignKey("callback_requests.id", ondelete="SET NULL"),
                  nullable=True, unique=True),

        sa.Column("created_at", sa.DateTime(timezone=True),
                  nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_leads_branch_id", "leads", ["branch_id"])
    op.create_index("ix_leads_stage", "leads", ["stage"])
    op.create_index("ix_leads_owner_id", "leads", ["owner_id"])
    op.create_index("ix_leads_branch_stage_created",
                    "leads", ["branch_id", "stage", "created_at"])
    op.create_index("ix_leads_owner_stage",
                    "leads", ["owner_id", "stage"])
    op.create_index("ix_leads_converted_patient_id",
                    "leads", ["converted_patient_id"])

    # ── lead_activities ──────────────────────────────────────────────────
    op.create_table(
        "lead_activities",
        sa.Column("id", UUID(as_uuid=True),
                  server_default=sa.text("gen_random_uuid()"),
                  primary_key=True),
        sa.Column("lead_id", UUID(as_uuid=True),
                  sa.ForeignKey("leads.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("user_id", UUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="SET NULL"),
                  nullable=True),
        sa.Column("activity_type", postgresql.ENUM(
            "CREATED", "ASSIGNED", "CONTACTED", "NOTE",
            "STAGE_CHANGE", "CONVERTED", "LOST",
            name="lead_activity_type", create_type=False,
        ), nullable=False),
        sa.Column("channel", sa.String(30), nullable=True),
        sa.Column("summary", sa.Text, nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True),
                  nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_lead_activities_lead_id", "lead_activities", ["lead_id"])

    # ── Backfill from callback_requests ──────────────────────────────────
    # Map:
    #   CallbackRequest.status='PENDING'   → Lead.stage='NEW'
    #   CallbackRequest.status='CONTACTED' → Lead.stage='CONTACTED'
    #   CallbackRequest.status='RESOLVED'  → Lead.stage='QUALIFIED' (we don't
    #       know if they actually converted; QUALIFIED is the right neutral
    #       'we made progress' state)
    #   CallbackRequest.status='CANCELLED' → Lead.stage='LOST', reason=OTHER
    conn = op.get_bind()
    callbacks = conn.execute(sa.text("""
        SELECT id, branch_id, name, phone, notes, status,
               notified_at, contacted_at, source, created_at
        FROM callback_requests
        WHERE id NOT IN (
            SELECT source_callback_request_id FROM leads
            WHERE source_callback_request_id IS NOT NULL
        )
    """)).fetchall()

    inserted = 0
    for cb in callbacks:
        cb_id, branch_id, name, phone, notes, cb_status, notified_at, contacted_at, src, created_at = cb

        stage_map = {
            "PENDING":   ("NEW",       None,      None),
            "CONTACTED": ("CONTACTED", None,      None),
            "RESOLVED":  ("QUALIFIED", None,      None),
            "CANCELLED": ("LOST",      "OTHER",  "Backfilled from cancelled callback request"),
        }
        lead_stage, lost_reason, lost_notes = stage_map.get(
            str(cb_status), ("NEW", None, None)
        )

        conn.execute(sa.text("""
            INSERT INTO leads (
                branch_id, full_name, phone, stage, source,
                first_contacted_at, last_contacted_at,
                lost_reason, lost_notes, lost_at,
                notes,
                source_callback_request_id,
                created_at, updated_at
            ) VALUES (
                :branch_id, :name, :phone, CAST(:stage AS lead_stage), :source,
                :first_contact, :last_contact,
                CAST(:lost_reason AS lead_lost_reason), :lost_notes, :lost_at,
                :notes,
                :cb_id,
                :created_at, :created_at
            )
        """), {
            "branch_id": branch_id,
            "name":      name,
            "phone":     _enc(phone),
            "stage":     lead_stage,
            "source":    src or "customer_app",
            "first_contact": contacted_at,
            "last_contact":  contacted_at,
            "lost_reason": lost_reason,
            "lost_notes":  lost_notes,
            "lost_at":     created_at if lead_stage == "LOST" else None,
            "notes":       notes,
            "cb_id":       cb_id,
            "created_at":  created_at,
        })
        inserted += 1

    print(f"055: backfilled {inserted} lead(s) from callback_requests")


def downgrade() -> None:
    op.drop_index("ix_lead_activities_lead_id", table_name="lead_activities")
    op.drop_table("lead_activities")
    op.drop_index("ix_leads_converted_patient_id", table_name="leads")
    op.drop_index("ix_leads_owner_stage",          table_name="leads")
    op.drop_index("ix_leads_branch_stage_created", table_name="leads")
    op.drop_index("ix_leads_owner_id",             table_name="leads")
    op.drop_index("ix_leads_stage",                table_name="leads")
    op.drop_index("ix_leads_branch_id",            table_name="leads")
    op.drop_table("leads")
    op.execute("DROP TYPE IF EXISTS lead_activity_type")
    op.execute("DROP TYPE IF EXISTS lead_lost_reason")
    op.execute("DROP TYPE IF EXISTS lead_stage")
