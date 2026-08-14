"""
S29 — whatsapp_messages (inbound WhatsApp inbox + lead capture)

Creates the durable store for the WhatsApp conversation thread. Holds both
INBOUND (customer → clinic) and OUTBOUND (staff reply) messages. Inbound
rows drive lead creation/attachment.

Idempotent and additive:
  • CREATE TABLE IF NOT EXISTS
  • CREATE INDEX IF NOT EXISTS
  • UNIQUE(wa_message_id) is the webhook dedup key

``direction`` is a plain VARCHAR rather than a PG enum on purpose — only two
values, and keeping it text avoids an enum-creation migration step and the
associated idempotency guards for a field that will never grow.

Revision: 076_whatsapp_inbox
Revises:  075_user_must_change_password
"""
from alembic import op

revision      = "076_whatsapp_inbox"
down_revision = "075_user_must_change_password"
branch_labels = None
depends_on    = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS whatsapp_messages (
            id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            wa_message_id  VARCHAR(128) UNIQUE,
            direction      VARCHAR(10)  NOT NULL,
            wa_id          VARCHAR(32)  NOT NULL,
            profile_name   VARCHAR(200),
            lead_id        UUID REFERENCES leads(id)    ON DELETE SET NULL,
            branch_id      UUID REFERENCES branches(id) ON DELETE SET NULL,
            msg_type       VARCHAR(24)  NOT NULL DEFAULT 'text',
            body           TEXT,
            status         VARCHAR(20),
            wa_timestamp   TIMESTAMPTZ,
            raw            JSONB,
            read_at        TIMESTAMPTZ,
            created_at     TIMESTAMPTZ  NOT NULL DEFAULT now()
        );
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_whatsapp_messages_wa_id "
        "ON whatsapp_messages (wa_id);"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_whatsapp_messages_lead_id "
        "ON whatsapp_messages (lead_id);"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_whatsapp_messages_branch_id "
        "ON whatsapp_messages (branch_id);"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_whatsapp_messages_direction "
        "ON whatsapp_messages (direction);"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_whatsapp_messages_created "
        "ON whatsapp_messages (created_at);"
    )
    # Composite for the inbox thread list (newest per wa_id).
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_wa_messages_wa_id_created "
        "ON whatsapp_messages (wa_id, created_at);"
    )
    # Composite for the unread badge.
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_wa_messages_direction_read "
        "ON whatsapp_messages (direction, read_at);"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS whatsapp_messages;")
