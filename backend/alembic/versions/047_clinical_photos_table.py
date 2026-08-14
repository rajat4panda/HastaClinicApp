"""047 — clinical_photos table + backfill from clinical_notes JSONB arrays (P3-02)

Revision ID: 047_clinical_photos_table
Revises:     046_patient_consents

What this migration does
------------------------
1. Creates two Postgres ENUM types: ``clinical_photo_type_enum`` and
   ``clinical_photo_watermark_status_enum``.
2. Creates the ``clinical_photos`` table and its indexes (branch-scoped
   lookups, patient timeline, watermark sweep).
3. Backfills rows from the existing
   ``clinical_notes.before_photos`` / ``after_photos`` JSONB string arrays
   so the table reflects historical photos without requiring any file
   movement on disk.

What it does NOT do
-------------------
* It does NOT remove the JSONB arrays from ``clinical_notes``. Turn 2
  refactors ``ClinicalService.upload_photo`` to dual-write (table + JSONB)
  so reads stay consistent during rollout; a future migration drops the
  JSONB columns once the table is the unambiguous source of truth.
* It does NOT move photo files from local disk to S3 — that's an
  operational migration, not a schema one.

Backfill contract
-----------------
Existing URL format in the JSONB arrays is:
    ``clinical/<branch_id>/<encounter_id>/<filename>``
(verified by reading the existing ``ClinicalService.upload_photo`` that
constructs these paths via ``f"clinical/{branch_id}/{encounter_id}/{unique_name}"``.)

We parse that URL into its four parts via ``string_to_array``:
    parts[1] = 'clinical'
    parts[2] = branch_id      (UUID as text)
    parts[3] = encounter_id   (UUID as text)
    parts[4] = filename
Rows where the URL doesn't match that shape are skipped with a NOTICE
so Ops can investigate rather than silently lose data.

Backfilled rows get ``watermark_status = SKIPPED`` (never attempted) and
``storage_backend = LOCAL`` (the only backend in use pre-P3-02). Their
``size_bytes`` and ``sha256`` are NULL — we refuse to touch the file
system during a migration.
"""
from __future__ import annotations

from alembic import op


revision      = "047_clinical_photos_table"
down_revision = "046_patient_consents"
branch_labels = None
depends_on    = None


def upgrade() -> None:
    # ── Enums ──────────────────────────────────────────────────────────────
    op.execute("""
        DO $$ BEGIN
            CREATE TYPE clinical_photo_type_enum AS ENUM (
                'BEFORE', 'AFTER', 'DURING', 'REFERENCE'
            );
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
    """)

    op.execute("""
        DO $$ BEGIN
            CREATE TYPE clinical_photo_watermark_status_enum AS ENUM (
                'PENDING', 'COMPLETED', 'FAILED', 'SKIPPED'
            );
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
    """)

    op.execute("""
        DO $$ BEGIN
            CREATE TYPE clinical_photo_storage_backend_enum AS ENUM (
                'LOCAL', 'S3'
            );
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
    """)

    # ── Table ──────────────────────────────────────────────────────────────
    op.execute("""
        CREATE TABLE IF NOT EXISTS clinical_photos (
            id                UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
            branch_id         UUID        NOT NULL
                              REFERENCES branches(id) ON DELETE RESTRICT,
            encounter_id      UUID        NOT NULL
                              REFERENCES appointments(id) ON DELETE CASCADE,
            patient_id        UUID        NOT NULL
                              REFERENCES patients(id) ON DELETE CASCADE,
            clinical_note_id  UUID        REFERENCES clinical_notes(id) ON DELETE SET NULL,

            photo_type        clinical_photo_type_enum NOT NULL,

            storage_key       TEXT        NOT NULL,
            storage_backend   clinical_photo_storage_backend_enum NOT NULL,

            content_type      VARCHAR(100) NOT NULL DEFAULT 'image/jpeg',
            size_bytes        BIGINT,
            original_filename VARCHAR(255),
            sha256            CHAR(64),

            watermark_status  clinical_photo_watermark_status_enum NOT NULL DEFAULT 'PENDING',
            watermark_key     TEXT,
            watermark_error   TEXT,

            uploaded_by_id    UUID        REFERENCES users(id) ON DELETE SET NULL,
            uploaded_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            deleted_at        TIMESTAMPTZ,

            created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
    """)

    # ── Indexes ────────────────────────────────────────────────────────────
    # Hot path 1: list photos for an encounter, filtered by type, excluding soft-deleted.
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_clinical_photos_encounter_type_active
            ON clinical_photos (encounter_id, photo_type)
            WHERE deleted_at IS NULL
    """)
    # Hot path 2: patient timeline, newest first, excluding soft-deleted.
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_clinical_photos_patient_uploaded
            ON clinical_photos (patient_id, uploaded_at DESC)
            WHERE deleted_at IS NULL
    """)
    # Hot path 3: branch-scoped audit / compliance queries.
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_clinical_photos_branch_uploaded
            ON clinical_photos (branch_id, uploaded_at DESC)
            WHERE deleted_at IS NULL
    """)
    # Hot path 4: watermark sweep — tiny index that only includes pending rows.
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_clinical_photos_watermark_pending
            ON clinical_photos (uploaded_at ASC)
            WHERE watermark_status = 'PENDING' AND deleted_at IS NULL
    """)
    # Hot path 5: lookup by storage_key (e.g. during S3 migration).
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_clinical_photos_storage_key
            ON clinical_photos (storage_key)
    """)

    # ── Backfill from JSONB ───────────────────────────────────────────────
    # Two inserts, one per array column. Each:
    #   1. Flattens the JSONB array with jsonb_array_elements_text
    #   2. Splits the URL on '/' and validates the 4-part shape
    #   3. Joins clinical_notes -> appointments to recover branch_id
    #      (clinical_notes itself has no branch_id column)
    #   4. Seeds watermark_status = SKIPPED (never attempted)
    #
    # The WHERE clause filters out malformed URLs so they don't break the
    # insert; a NOTICE is raised afterwards so Ops can grep the log.
    for photo_type in ("before_photos", "after_photos"):
        kind = "BEFORE" if photo_type == "before_photos" else "AFTER"
        op.execute(f"""
            WITH parsed AS (
                SELECT
                    cn.id                         AS clinical_note_id,
                    cn.appointment_id,
                    cn.patient_id,
                    cn.updated_at                 AS observed_at,
                    photo_url,
                    string_to_array(photo_url, '/') AS parts
                FROM clinical_notes cn
                CROSS JOIN LATERAL jsonb_array_elements_text(cn.{photo_type}) AS photo_url
                WHERE jsonb_typeof(cn.{photo_type}) = 'array'
                  AND jsonb_array_length(cn.{photo_type}) > 0
            )
            INSERT INTO clinical_photos (
                id, branch_id, encounter_id, patient_id, clinical_note_id,
                photo_type, storage_key, storage_backend,
                content_type, size_bytes, original_filename, sha256,
                watermark_status, uploaded_by_id,
                uploaded_at, created_at, updated_at
            )
            SELECT
                gen_random_uuid(),
                a.branch_id,
                p.appointment_id,
                p.patient_id,
                p.clinical_note_id,
                '{kind}'::clinical_photo_type_enum,
                p.photo_url,
                'LOCAL'::clinical_photo_storage_backend_enum,
                CASE
                    WHEN lower(p.parts[array_length(p.parts, 1)]) LIKE '%.png'  THEN 'image/png'
                    WHEN lower(p.parts[array_length(p.parts, 1)]) LIKE '%.webp' THEN 'image/webp'
                    ELSE 'image/jpeg'
                END,
                NULL,                             -- size_bytes: unknown at migration time
                p.parts[array_length(p.parts, 1)],-- original_filename (best-effort)
                NULL,                             -- sha256: unknown
                'SKIPPED'::clinical_photo_watermark_status_enum,
                NULL,                             -- uploaded_by_id: unrecoverable
                COALESCE(p.observed_at, NOW()),
                NOW(),
                NOW()
            FROM parsed p
            JOIN appointments a ON a.id = p.appointment_id
            -- Shape validation: must be 'clinical/<branch>/<encounter>/<file>'
            WHERE array_length(p.parts, 1) = 4
              AND p.parts[1] = 'clinical'
              AND p.parts[2] ~ '^[0-9a-fA-F-]{{36}}$'
              AND p.parts[3] ~ '^[0-9a-fA-F-]{{36}}$'
              -- Do not duplicate a row already in the target (rerun-safety).
              AND NOT EXISTS (
                  SELECT 1 FROM clinical_photos cp
                  WHERE cp.storage_key = p.photo_url
              )
        """)

    # Surface anything we couldn't backfill so Ops can chase it.
    op.execute("""
        DO $$
        DECLARE
            skipped INTEGER;
        BEGIN
            SELECT COUNT(*) INTO skipped
            FROM clinical_notes cn
            CROSS JOIN LATERAL (
                SELECT photo_url
                FROM jsonb_array_elements_text(cn.before_photos) photo_url
                UNION ALL
                SELECT photo_url
                FROM jsonb_array_elements_text(cn.after_photos) photo_url
            ) urls
            WHERE NOT EXISTS (
                SELECT 1 FROM clinical_photos cp WHERE cp.storage_key = urls.photo_url
            );
            IF skipped > 0 THEN
                RAISE NOTICE 'P3-02 backfill: % photo URLs in clinical_notes JSONB did not match the expected shape and were skipped. '
                             'Query clinical_notes.before_photos/after_photos to inspect them.', skipped;
            END IF;
        END $$;
    """)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_clinical_photos_storage_key")
    op.execute("DROP INDEX IF EXISTS ix_clinical_photos_watermark_pending")
    op.execute("DROP INDEX IF EXISTS ix_clinical_photos_branch_uploaded")
    op.execute("DROP INDEX IF EXISTS ix_clinical_photos_patient_uploaded")
    op.execute("DROP INDEX IF EXISTS ix_clinical_photos_encounter_type_active")
    op.execute("DROP TABLE IF EXISTS clinical_photos")
    op.execute("DROP TYPE  IF EXISTS clinical_photo_storage_backend_enum")
    op.execute("DROP TYPE  IF EXISTS clinical_photo_watermark_status_enum")
    op.execute("DROP TYPE  IF EXISTS clinical_photo_type_enum")
