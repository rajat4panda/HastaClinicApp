"""048 — domain_events log + branch-scoped indexes (P5-01)

Revision ID: 048_domain_events
Revises:     047_clinical_photos_table

What this migration does
------------------------
1. Creates the ``domain_events`` table — an append-only audit log of every
   domain event the platform publishes (``appointment.no_show``,
   ``invoice.finalized``, ``package.80_used``, etc.).
2. Adds a UNIQUE index on ``event_id`` for idempotent re-publishes (caller
   provides the ID; the bus refuses to insert it twice).
3. Adds branch-scoped + name-scoped lookup indexes for the consumer that
   replays missed events on worker restart.

Why a table at all — we already have Redis pub-sub
--------------------------------------------------
Redis pub/sub is fire-and-forget. If the consumer is not listening at the
exact moment a message is published (worker restart, pod rollout, network
blip), the event is **lost**. For automations like "trigger a no-show fee
within 2 seconds of the status change" we cannot accept loss.

The bus therefore does both: persist the row inside the same DB transaction
that mutated the domain entity, then publish on Redis after commit. The
consumer reads from the channel for low latency AND polls this table on a
short cadence to catch any events Redis dropped. The table is the source
of truth; Redis is a latency optimization.

What it does NOT do
-------------------
* It does NOT replace ``automation_rule_executions`` — that table records
  *rule fires*, not *events*. One event can fire zero or many rules.
* It does NOT enforce a schema on ``payload`` — payloads are JSONB and
  intentionally flexible. Each event name has a documented shape in
  ``app/events/types.py`` but the database does not constrain it.
* It does NOT install triggers. The application is responsible for
  inserting rows; this is a data table, not a side-effect mechanism.

Retention
---------
Events older than 90 days are pruned by ``app.tasks.event_tasks.prune``
(daily Beat job). The migration does not install a retention trigger —
keeping retention in code lets ops adjust the window without DDL.
"""
from __future__ import annotations

from alembic import op


revision      = "048_domain_events"
down_revision = "047_clinical_photos_table"
branch_labels = None
depends_on    = None


def upgrade() -> None:
    # ── domain_events table ───────────────────────────────────────────────
    op.execute(
        """
        CREATE TABLE domain_events (
            id              UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
            event_id        UUID         NOT NULL,
            event_name      VARCHAR(80)  NOT NULL,
            branch_id       UUID         NULL
                              REFERENCES branches(id) ON DELETE CASCADE,
            entity_type     VARCHAR(40)  NULL,
            entity_id       UUID         NULL,
            payload         JSONB        NOT NULL DEFAULT '{}'::jsonb,
            published_at    TIMESTAMPTZ  NOT NULL DEFAULT now(),
            consumed_at     TIMESTAMPTZ  NULL,
            consumer_count  INTEGER      NOT NULL DEFAULT 0,
            created_at      TIMESTAMPTZ  NOT NULL DEFAULT now()
        )
        """
    )

    # Idempotent re-publish: inserting the same event_id twice is a no-op
    # at the application layer (caught by IntegrityError → ignore).
    op.execute(
        "CREATE UNIQUE INDEX uq_domain_events_event_id "
        "ON domain_events (event_id)"
    )

    # Consumer poll: "give me events for branch X with name in (...) "
    # "that were published after my last_seen_at".
    op.execute(
        "CREATE INDEX ix_domain_events_branch_name_published "
        "ON domain_events (branch_id, event_name, published_at)"
    )

    # Replay-after-restart: the consumer remembers the last published_at it
    # processed (per consumer name) and resumes from there on restart.
    op.execute(
        "CREATE INDEX ix_domain_events_published_at "
        "ON domain_events (published_at)"
    )

    # Hot path: "events for entity X" — used by the audit UI and by tests
    # that assert "publishing X mutated entity Y".
    op.execute(
        "CREATE INDEX ix_domain_events_entity "
        "ON domain_events (entity_type, entity_id) "
        "WHERE entity_id IS NOT NULL"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_domain_events_entity")
    op.execute("DROP INDEX IF EXISTS ix_domain_events_published_at")
    op.execute("DROP INDEX IF EXISTS ix_domain_events_branch_name_published")
    op.execute("DROP INDEX IF EXISTS uq_domain_events_event_id")
    op.execute("DROP TABLE IF EXISTS domain_events")
