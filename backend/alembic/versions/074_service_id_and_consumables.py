"""
S19 (P5-04b) — appointments.service_id + service_consumables kit + dispersal source

Three additive changes, all idempotent (safe to re-run):

1. appointments.service_id  — nullable FK → services(id) ON DELETE SET NULL,
   indexed. Links an appointment to the catalogue service it fulfils. Powers
   the consumable-kit deduction on completion and (future) slot-validated
   reschedule. Nullable because legacy / walk-in / free-text appointments
   carry only treatment_type.

2. service_consumables       — the per-service "treatment kit": (service_id,
   inventory_item_id, quantity). UNIQUE(service_id, inventory_item_id).

3. stock_dispersals.source   — VARCHAR(20) NOT NULL DEFAULT 'MANUAL'. Marks
   auto-deductions ('AUTO_KIT') vs staff dispersals ('MANUAL'); doubles as the
   idempotency key for the deduction path.

Backfill
--------
service_id is backfilled from treatment_type ONLY where there is exactly one
active service in the same branch whose name matches treatment_type
(case-insensitive, trimmed). Ambiguous (multiple matches) or no-match rows are
left NULL — we never guess. This is best-effort; most historical rows simply
stay NULL and pick up service_id only on future bookings.

Revision: 074_service_id_and_consumables
Revises:  073_lead_allocation
"""
from alembic import op

revision      = "074_service_id_and_consumables"
down_revision = "073_lead_allocation"
branch_labels = None
depends_on    = None


def upgrade() -> None:
    # 1. appointments.service_id (Postgres supports ADD COLUMN IF NOT EXISTS)
    op.execute(
        """
        ALTER TABLE appointments
            ADD COLUMN IF NOT EXISTS service_id UUID
            REFERENCES services(id) ON DELETE SET NULL;
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_appointments_service_id "
        "ON appointments (service_id);"
    )

    # 2. service_consumables (treatment kit)
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS service_consumables (
            id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            service_id        UUID NOT NULL REFERENCES services(id)        ON DELETE CASCADE,
            inventory_item_id UUID NOT NULL REFERENCES inventory_items(id) ON DELETE RESTRICT,
            quantity          NUMERIC(12, 2) NOT NULL,
            created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_service_consumable_item UNIQUE (service_id, inventory_item_id)
        );
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_service_consumables_service_id "
        "ON service_consumables (service_id);"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_service_consumables_item_id "
        "ON service_consumables (inventory_item_id);"
    )

    # 3. stock_dispersals.source
    op.execute(
        """
        ALTER TABLE stock_dispersals
            ADD COLUMN IF NOT EXISTS source VARCHAR(20) NOT NULL DEFAULT 'MANUAL';
        """
    )

    # 4. Conservative backfill of appointments.service_id from treatment_type.
    #    Only unambiguous single matches within the same branch.
    op.execute(
        """
        UPDATE appointments a
        SET service_id = s.id
        FROM services s
        WHERE s.branch_id = a.branch_id
          AND a.service_id IS NULL
          AND a.treatment_type IS NOT NULL
          AND lower(btrim(s.name)) = lower(btrim(a.treatment_type))
          AND (
              SELECT count(*) FROM services s2
              WHERE s2.branch_id = a.branch_id
                AND lower(btrim(s2.name)) = lower(btrim(a.treatment_type))
          ) = 1;
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS service_consumables;")
    op.execute("ALTER TABLE stock_dispersals DROP COLUMN IF EXISTS source;")
    op.execute("DROP INDEX IF EXISTS ix_appointments_service_id;")
    op.execute("ALTER TABLE appointments DROP COLUMN IF EXISTS service_id;")
