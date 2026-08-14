"""032 audit log triggers (P1-06)

Attaches AFTER INSERT/UPDATE/DELETE triggers to the seven tables holding
PII or financial data so every row mutation is durably recorded in
``audit_logs``. Also replaces the dormant ``fn_audit_trigger`` function
from ``scripts/init-db.sql`` — that version wrote to a table
(``audit_log``, singular) and columns (``before_val``/``after_val``/
``changed_at``) that never actually existed in the schema, so the
function would have crashed if it had ever fired. This migration
replaces it with one that matches the real ``audit_logs`` table.

Finally, hardens permissions so the application role can INSERT into
``audit_logs`` but cannot UPDATE, DELETE, or TRUNCATE it. This enforces
immutability: an attacker with the app's DB credentials can append
audit rows but cannot rewrite history.

Revision ID: 032_audit_log_triggers
Revises: 031_customer_profile
"""
from alembic import op


revision = "032_audit_log_triggers"
down_revision = "031_customer_profile"
branch_labels = None
depends_on = None


AUDITED_TABLES = [
    "patients",
    "users",
    "invoices",
    "payments",
    "clinical_notes",
    "treatment_plans",
    "customers",
]


def upgrade() -> None:
    # ── 1. Replace the audit trigger function ────────────────────────────
    # SECURITY DEFINER means the function runs as the role that OWNS it
    # (typically the superuser running the migration), not the role that
    # invoked the triggering statement. This is what lets app-role INSERTs
    # succeed even after we revoke UPDATE/DELETE — the trigger function
    # writes as the owner, not as the app user.
    op.execute(
        """
        CREATE OR REPLACE FUNCTION fn_audit_row()
        RETURNS TRIGGER
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = public
        AS $$
        DECLARE
            v_old JSONB := NULL;
            v_new JSONB := NULL;
            v_entity_id TEXT := NULL;
        BEGIN
            IF TG_OP IN ('UPDATE', 'DELETE') THEN
                v_old := to_jsonb(OLD);
                v_entity_id := v_old->>'id';
            END IF;

            IF TG_OP IN ('INSERT', 'UPDATE') THEN
                v_new := to_jsonb(NEW);
                IF v_entity_id IS NULL THEN
                    v_entity_id := v_new->>'id';
                END IF;
            END IF;

            INSERT INTO audit_logs (
                action,
                entity_type,
                entity_id,
                old_values,
                new_values,
                notes,
                created_at
            ) VALUES (
                TG_OP,
                TG_TABLE_NAME,
                v_entity_id,
                v_old,
                v_new,
                'DB trigger',
                now()
            );

            -- AFTER triggers ignore the return value, but returning the
            -- row is the convention and keeps us safe if the trigger is
            -- ever converted to BEFORE.
            RETURN COALESCE(NEW, OLD);
        END;
        $$;
        """
    )

    # ── 2. Attach triggers to each audited table ─────────────────────────
    # NOTE: must be two SEPARATE op.execute() calls per table. The env.py
    # uses an asyncpg engine, and asyncpg prepares every statement before
    # executing — prepared statements can hold only one command, so a
    # ``DROP; CREATE;`` block raises ``cannot insert multiple commands
    # into a prepared statement``.
    for tbl in AUDITED_TABLES:
        trigger_name = f"tr_audit_{tbl}"
        op.execute(f"DROP TRIGGER IF EXISTS {trigger_name} ON {tbl}")
        op.execute(
            f"""
            CREATE TRIGGER {trigger_name}
            AFTER INSERT OR UPDATE OR DELETE ON {tbl}
            FOR EACH ROW EXECUTE FUNCTION fn_audit_row()
            """
        )

    # ── 3. Drop the old, broken trigger function ─────────────────────────
    # init-db.sql defined fn_audit_trigger() referencing columns that
    # never existed. Nothing is attached to it (we just confirmed), so
    # dropping is safe. Only fires on existing deployments where the
    # function was created on first DB init.
    op.execute("DROP FUNCTION IF EXISTS fn_audit_trigger() CASCADE;")

    # ── 4. Harden audit_logs permissions (immutability) ──────────────────
    # The app role can INSERT (so triggers and future app-layer writes
    # work) but cannot mutate or truncate existing rows. We use
    # ``current_user`` so the migration works regardless of what role
    # name the deployment uses (dev default: hasta_user).
    #
    # Note: the trigger function itself, marked SECURITY DEFINER, runs as
    # its OWNER and is unaffected by these grants.
    op.execute(
        """
        DO $$
        DECLARE
            app_role TEXT := current_user;
        BEGIN
            EXECUTE format('GRANT INSERT ON audit_logs TO %I', app_role);
            EXECUTE format('GRANT SELECT ON audit_logs TO %I', app_role);
            EXECUTE format('REVOKE UPDATE, DELETE, TRUNCATE ON audit_logs FROM %I', app_role);
            EXECUTE format('REVOKE UPDATE, DELETE, TRUNCATE ON audit_logs FROM PUBLIC');
        END $$;
        """
    )


def downgrade() -> None:
    # Detach triggers; drop the function. audit_logs data is preserved —
    # audit history should not vanish on a schema rollback.
    for tbl in AUDITED_TABLES:
        op.execute(f"DROP TRIGGER IF EXISTS tr_audit_{tbl} ON {tbl};")

    op.execute("DROP FUNCTION IF EXISTS fn_audit_row() CASCADE;")

    # Restore default permissions (let the app role do whatever again).
    op.execute(
        """
        DO $$
        DECLARE
            app_role TEXT := current_user;
        BEGIN
            EXECUTE format('GRANT UPDATE, DELETE, TRUNCATE ON audit_logs TO %I', app_role);
        END $$;
        """
    )
