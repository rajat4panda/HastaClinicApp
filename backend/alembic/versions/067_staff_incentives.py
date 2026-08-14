"""067 — Staff incentive engine v1 (S14-01)

Revision ID: 067_staff_incentives
Revises:     066_lead_scoring

What this migration ships
-------------------------
Three new tables, one new column on ``invoice_items``, and the four
enums that scope them. After this migration, the platform can:

  • Attribute each invoice line to a staff member (``performed_by``)
  • Calculate per-line commission events against configurable rules
  • Roll commission events into per-staff payout statements
  • Close monthly periods (FINALIZED → immutable; further edits go
    to the next period as corrections)

  commission_rules         per-branch tuneable: role/service_category → percent
  commission_events        one row per (invoice_line, staff) — accrual ledger
  payout_periods           the month or week window, with FINALIZED status
  staff_payout_statements  per-staff totals within a payout period

What this migration deliberately does NOT do
--------------------------------------------
* **Does not introduce a sales-attribution table.** Front-desk-sold
  packages with no clinical attendee don't generate commission in v1;
  they land in an "unattributed" bucket that surfaces on the
  branch-incentives dashboard so management can see the value at
  stake. The sales attribution flow (split between SDR + closer + the
  doctor who consulted) is its own data model — S14.5.
* **Does not add an admin UI for rule editing.** v1 seeds two
  starter rule sets ("Flat by role" and "Service-category tiered")
  the clinic picks at install. Editing weights goes through the API
  only in v1; admin screen ships when usage shows which weights
  matter — S14.5.
* **Does not denormalise per-staff running totals onto the User row.**
  Tempting for "earned this month" dashboards, but the totals are
  derivable from commission_events in <50ms with the right index, and
  denormalising creates "did we forget to invalidate that cache?"
  bugs. Real-time dashboards aggregate live.

Idempotency
-----------
The composite UNIQUE on ``commission_events (invoice_item_id, staff_id)``
ensures the calculator can re-fire safely. A re-fire updates the
existing row in-place (the service uses ON CONFLICT semantics) rather
than producing a duplicate. The same guard applies to
``staff_payout_statements (period_id, staff_id)``.

Refund handling
---------------
When an invoice is refunded, the service emits a *negative*
``commission_events`` row with ``event_type='REVERSAL'`` referencing
the original event. We do not edit the original — keeping both rows
preserves the audit trail and means the "earned this month" sum
correctly nets out even when a refund spans a payout boundary.

Indexing rationale
------------------
Three query shapes that matter:
  1. "Live earnings for staff X this month"
     → covered by (staff_id, accrued_at DESC) WHERE event_type != 'REVERSAL'
  2. "All accruals in payout period P"
     → covered by (payout_period_id) once the period_id link is set
  3. "Branch-wide commission expense this month"
     → covered by (branch_id, accrued_at DESC)
"""
from __future__ import annotations

from alembic import op


revision      = "067_staff_incentives"
down_revision = "066_lead_scoring"
branch_labels = None
depends_on    = None


def upgrade() -> None:
    # ── Enums ─────────────────────────────────────────────────────────────
    op.execute(
        """
        CREATE TYPE commission_rule_kind AS ENUM (
            'FLAT_BY_ROLE',          -- weight keyed on role only
            'SERVICE_CATEGORY_TIERED' -- weight keyed on (role, service_category)
        )
        """
    )

    op.execute(
        """
        CREATE TYPE commission_event_type AS ENUM (
            'ACCRUAL',   -- positive earning from a finalized invoice line
            'REVERSAL',  -- negative, when the source line was refunded
            'ADJUSTMENT' -- manual correction by Branch Manager (audited)
        )
        """
    )

    op.execute(
        """
        CREATE TYPE commission_event_status AS ENUM (
            'PENDING',   -- accrued but not yet attached to a closed period
            'PAID',      -- frozen into a FINALIZED period
            'VOIDED'     -- explicitly nulled before payout (e.g. wrong staff)
        )
        """
    )

    op.execute(
        """
        CREATE TYPE payout_period_status AS ENUM (
            'OPEN',      -- accruals can land here
            'FINALIZED'  -- frozen; further edits go to next period
        )
        """
    )

    # ── Add performed_by to invoice_items ────────────────────────────────
    # Nullable: many existing lines don't have this and we don't want to
    # block the migration on a backfill. The service falls back to the
    # appointment's doctor_id when this is NULL.
    op.execute(
        """
        ALTER TABLE invoice_items
            ADD COLUMN IF NOT EXISTS performed_by UUID NULL
                REFERENCES users(id) ON DELETE SET NULL
        """
    )

    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_invoice_items_performed_by
            ON invoice_items (performed_by)
            WHERE performed_by IS NOT NULL
        """
    )

    # ── commission_rules ──────────────────────────────────────────────────
    # The rule table is intentionally minimal. The actual percent-by-key
    # mapping lives in a JSONB column so changing the shape (adding a
    # service category, switching to a tiered slab structure) doesn't
    # require a migration — the service interprets the JSONB.
    op.execute(
        """
        CREATE TABLE commission_rules (
            id          UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
            branch_id   UUID         NOT NULL
                          REFERENCES branches(id) ON DELETE CASCADE,
            name        VARCHAR(120) NOT NULL,
            kind        commission_rule_kind NOT NULL,
            -- For FLAT_BY_ROLE: {"DOCTOR": 12, "FRONT_DESK": 0, ...}
            -- For SERVICE_CATEGORY_TIERED:
            --   {"DOCTOR": {"laser": 10, "consult": 5, "_default": 8}, ...}
            weights_jsonb JSONB      NOT NULL,
            is_active     BOOLEAN    NOT NULL DEFAULT true,
            effective_from DATE      NOT NULL DEFAULT CURRENT_DATE,
            created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )

    # Only one ACTIVE rule per branch at a time. Switching plans requires
    # explicitly deactivating the old rule first — prevents accidental
    # double-counting if a new rule is added without retiring the old.
    op.execute(
        """
        CREATE UNIQUE INDEX uq_commission_rule_active_per_branch
            ON commission_rules (branch_id)
            WHERE is_active = true
        """
    )

    # ── payout_periods ────────────────────────────────────────────────────
    op.execute(
        """
        CREATE TABLE payout_periods (
            id          UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
            branch_id   UUID         NOT NULL
                          REFERENCES branches(id) ON DELETE CASCADE,
            -- The window the period covers, half-open: [start, end_exclusive).
            -- Day-aligned in IST; ledger rows whose accrued_at falls in this
            -- window are eligible for inclusion when the period closes.
            start_date           DATE NOT NULL,
            end_date_exclusive   DATE NOT NULL,
            status               payout_period_status NOT NULL DEFAULT 'OPEN',
            finalized_at         TIMESTAMPTZ NULL,
            finalized_by         UUID NULL
                                   REFERENCES users(id) ON DELETE SET NULL,
            -- Cached aggregates set on FINALIZED. Read-only after that.
            total_accrued        NUMERIC(14, 2) NOT NULL DEFAULT 0,
            total_reversals      NUMERIC(14, 2) NOT NULL DEFAULT 0,
            total_payable        NUMERIC(14, 2) NOT NULL DEFAULT 0,
            staff_count          INTEGER NOT NULL DEFAULT 0,
            note                 TEXT NULL,
            created_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at           TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )

    # One OPEN period per branch — accruals always have a single home.
    op.execute(
        """
        CREATE UNIQUE INDEX uq_payout_period_open_per_branch
            ON payout_periods (branch_id)
            WHERE status = 'OPEN'
        """
    )
    op.execute(
        """
        CREATE INDEX ix_payout_periods_branch_dates
            ON payout_periods (branch_id, start_date DESC)
        """
    )
    # Range-safety: ensure no two periods overlap for the same branch.
    # Postgres EXCLUDE constraint with gist/range; we keep it simple
    # with the OPEN partial unique above plus app-layer guard on FINALIZE.

    # ── commission_events ────────────────────────────────────────────────
    op.execute(
        """
        CREATE TABLE commission_events (
            id              UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
            -- Scope
            branch_id       UUID         NOT NULL
                              REFERENCES branches(id) ON DELETE CASCADE,
            staff_id        UUID         NOT NULL
                              REFERENCES users(id) ON DELETE RESTRICT,
            -- Source line (NULL only for ADJUSTMENT events)
            invoice_id      UUID         NULL
                              REFERENCES invoices(id) ON DELETE RESTRICT,
            invoice_item_id INTEGER      NULL
                              REFERENCES invoice_items(id) ON DELETE RESTRICT,
            -- Optional pointer back to the rule that produced this row;
            -- helps recompute and audit. Allowed to be NULL because
            -- ADJUSTMENT events aren't rule-derived.
            rule_id         UUID         NULL
                              REFERENCES commission_rules(id) ON DELETE SET NULL,
            -- For REVERSAL events: the ACCRUAL event being reversed.
            reverses_event_id UUID       NULL
                              REFERENCES commission_events(id) ON DELETE SET NULL,

            event_type   commission_event_type   NOT NULL,
            status       commission_event_status NOT NULL DEFAULT 'PENDING',

            -- Amounts. ``base_amount`` is the line's net amount (post
            -- discount + tax-exclusive); ``pct`` is the rule weight that
            -- produced ``commission_amount = base_amount * pct / 100``.
            -- REVERSAL events store negatives.
            base_amount     NUMERIC(12, 2) NOT NULL,
            pct             NUMERIC(5, 2)  NOT NULL,
            commission_amount NUMERIC(12, 2) NOT NULL,

            -- Service category at the time of accrual — cached so the
            -- audit log doesn't break if the category is renamed later.
            service_category VARCHAR(80) NULL,

            -- Period this event belongs to. Set on accrual if there is
            -- an OPEN period; NULL only for the brief window when an
            -- event lands while no OPEN period exists yet (the sweep
            -- creates the period and back-links).
            payout_period_id UUID NULL
                          REFERENCES payout_periods(id) ON DELETE SET NULL,

            -- Ledger anchor: the moment this was earned.
            -- For ACCRUAL this is the source invoice's finalized_at.
            -- For REVERSAL it's the refund timestamp.
            accrued_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
            note        TEXT NULL,

            created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )

    # ACCRUAL idempotency: one row per (line, staff). REVERSAL and
    # ADJUSTMENT rows are exempt — many can exist per source line.
    op.execute(
        """
        CREATE UNIQUE INDEX uq_commission_event_accrual_per_line_staff
            ON commission_events (invoice_item_id, staff_id)
            WHERE event_type = 'ACCRUAL'
        """
    )

    # "Live this month" — staff dashboards filter by staff + period.
    op.execute(
        """
        CREATE INDEX ix_commission_events_staff_accrued
            ON commission_events (staff_id, accrued_at DESC)
        """
    )
    # Period close — walk every event in a period.
    op.execute(
        """
        CREATE INDEX ix_commission_events_period
            ON commission_events (payout_period_id)
            WHERE payout_period_id IS NOT NULL
        """
    )
    # Branch-level expense reports.
    op.execute(
        """
        CREATE INDEX ix_commission_events_branch_accrued
            ON commission_events (branch_id, accrued_at DESC)
        """
    )

    # ── staff_payout_statements ──────────────────────────────────────────
    # One row per (period, staff). Created on period FINALIZE.
    op.execute(
        """
        CREATE TABLE staff_payout_statements (
            id              UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
            payout_period_id UUID        NOT NULL
                              REFERENCES payout_periods(id) ON DELETE CASCADE,
            branch_id       UUID         NOT NULL
                              REFERENCES branches(id) ON DELETE CASCADE,
            staff_id        UUID         NOT NULL
                              REFERENCES users(id) ON DELETE RESTRICT,
            -- Snapshot of staff context at close — surviving role/branch
            -- changes after the fact.
            staff_role      VARCHAR(40) NOT NULL,
            staff_full_name VARCHAR(200) NOT NULL,
            -- Aggregates
            accrual_count       INTEGER NOT NULL DEFAULT 0,
            reversal_count      INTEGER NOT NULL DEFAULT 0,
            adjustment_count    INTEGER NOT NULL DEFAULT 0,
            total_accrued       NUMERIC(12, 2) NOT NULL DEFAULT 0,
            total_reversals     NUMERIC(12, 2) NOT NULL DEFAULT 0,
            total_adjustments   NUMERIC(12, 2) NOT NULL DEFAULT 0,
            total_payable       NUMERIC(12, 2) NOT NULL DEFAULT 0,
            note            TEXT NULL,
            created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )

    op.execute(
        """
        CREATE UNIQUE INDEX uq_payout_statement_period_staff
            ON staff_payout_statements (payout_period_id, staff_id)
        """
    )
    op.execute(
        """
        CREATE INDEX ix_payout_statements_staff
            ON staff_payout_statements (staff_id, created_at DESC)
        """
    )

    # ── Seed: default starter rules per existing branch ─────────────────
    # On first install / new branch creation, the application can also
    # call the service to seed; for existing data we proactively create
    # the "Flat by role" template so the engine is operational from
    # day one. Clinics can switch to SERVICE_CATEGORY_TIERED via the
    # API once they decide.
    op.execute(
        """
        INSERT INTO commission_rules
            (branch_id, name, kind, weights_jsonb, is_active, effective_from)
        SELECT
            b.id,
            'Flat by role (default)',
            'FLAT_BY_ROLE',
            '{"DOCTOR": 12, "FRONT_DESK": 0, "CASHIER": 0,
              "INVENTORY_MGR": 0, "BRANCH_MGR": 0, "SUPER_ADMIN": 0}'::jsonb,
            true,
            CURRENT_DATE
        FROM branches b
        WHERE b.is_active = true
          AND NOT EXISTS (
              SELECT 1 FROM commission_rules cr
              WHERE cr.branch_id = b.id AND cr.is_active = true
          )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS staff_payout_statements")
    op.execute("DROP TABLE IF EXISTS commission_events")
    op.execute("DROP TABLE IF EXISTS payout_periods")
    op.execute("DROP TABLE IF EXISTS commission_rules")
    op.execute("DROP INDEX IF EXISTS ix_invoice_items_performed_by")
    op.execute("ALTER TABLE invoice_items DROP COLUMN IF EXISTS performed_by")
    op.execute("DROP TYPE IF EXISTS payout_period_status")
    op.execute("DROP TYPE IF EXISTS commission_event_status")
    op.execute("DROP TYPE IF EXISTS commission_event_type")
    op.execute("DROP TYPE IF EXISTS commission_rule_kind")
