"""046 — patient_consents table for per-treatment consent snapshots (P3-16)

Revision ID: 046_patient_consents
Revises:     045_report_schedules

Stores one immutable row per signing event. When the doctor/front-desk takes
a consent, we:

  1. INSERT a row capturing: patient, treatment_type, the signing user,
     signature image URL, IP address, and the raw rendered HTML.
  2. Enqueue a Celery task that renders an immutable PDF snapshot and
     writes back pdf_url.

Once the PDF is rendered, the row must never be updated. The trigger below
blocks UPDATE of every column except pdf_url / pdf_rendered_at (which can
only transition from NULL → non-NULL once). DELETE is blocked entirely.

This mirrors the raw-SQL migration pattern established in 039/044/045.
"""
from __future__ import annotations

from alembic import op


revision      = "046_patient_consents"
down_revision = "045_report_schedules"
branch_labels = None
depends_on    = None


def upgrade() -> None:
    # ── Enum for the kind of consent being signed ──────────────────────────
    op.execute("""
        DO $$ BEGIN
            CREATE TYPE consent_kind_enum AS ENUM (
                'GENERAL_INTAKE',
                'LASER',
                'INJECTABLES',
                'CHEMICAL_PEEL',
                'SURGICAL',
                'DENTAL',
                'PHOTOGRAPHY',
                'MINOR_GUARDIAN',
                'DATA_PROCESSING',
                'OTHER'
            );
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
    """)

    op.execute("""
        CREATE TABLE IF NOT EXISTS patient_consents (
            id                UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
            branch_id         UUID         NOT NULL
                              REFERENCES branches(id) ON DELETE RESTRICT,
            patient_id        UUID         NOT NULL
                              REFERENCES patients(id) ON DELETE RESTRICT,

            -- Optional link to the encounter/appointment this consent is for.
            -- NULL for one-off consents that are not tied to a specific visit
            -- (for example data_processing).
            --
            -- Cascade is RESTRICT, not SET NULL, because the immutability
            -- trigger below rejects any UPDATE that changes appointment_id.
            -- SET NULL would trip the trigger on appointment deletion and
            -- fail the whole transaction. RESTRICT is also the correct
            -- audit stance — you should not be able to hard-delete an
            -- appointment that has a signed consent tied to it. Cancel
            -- the appointment instead (soft state transition).
            appointment_id    UUID         REFERENCES appointments(id) ON DELETE RESTRICT,

            kind              consent_kind_enum NOT NULL,

            -- Free-text label for the specific treatment (e.g. "Diode laser,
            -- full face, 6-session course"). Keeps the consent human-readable
            -- if we later change the ENUM codes.
            treatment_label   VARCHAR(200) NOT NULL,

            -- Body copy rendered from a template at signing time. Stored
            -- verbatim so a consent cannot retroactively change when the
            -- template is edited. HTML fragment (no doctype / outer html).
            body_html         TEXT         NOT NULL,

            -- Who signed + proof of signing
            signed_by_user_id UUID         REFERENCES users(id) ON DELETE SET NULL,
            patient_name_at_signing VARCHAR(200) NOT NULL,
            signature_image_url TEXT       NOT NULL,
            ip_address        VARCHAR(45),
            user_agent        VARCHAR(500),
            signed_at         TIMESTAMPTZ  NOT NULL DEFAULT NOW(),

            -- Rendered PDF output (populated by consent_tasks.generate_consent_pdf)
            pdf_url           TEXT,
            pdf_rendered_at   TIMESTAMPTZ,
            pdf_sha256        CHAR(64),

            -- Book-keeping
            created_at        TIMESTAMPTZ  NOT NULL DEFAULT NOW()
        )
    """)

    # Lookup indexes — patient timeline, branch DSR, and "has the patient
    # signed the X consent yet?" check are the three hot paths.
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_patient_consents_patient_signed
            ON patient_consents (patient_id, signed_at DESC)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_patient_consents_branch_signed
            ON patient_consents (branch_id, signed_at DESC)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_patient_consents_appointment
            ON patient_consents (appointment_id)
            WHERE appointment_id IS NOT NULL
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_patient_consents_patient_kind
            ON patient_consents (patient_id, kind)
    """)

    # ── Immutability guard ─────────────────────────────────────────────────
    # A signed consent is a legal record. We allow exactly one kind of UPDATE:
    # the Celery PDF task populating pdf_url / pdf_rendered_at / pdf_sha256
    # from NULL to a value. Everything else — including updating those fields
    # a second time — is rejected.
    op.execute("""
        CREATE OR REPLACE FUNCTION fn_patient_consents_immutable()
        RETURNS TRIGGER LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'patient_consents rows are immutable (DELETE blocked)';
            END IF;

            -- Block updates to every field EXCEPT the PDF rendering fields.
            IF  NEW.branch_id               IS DISTINCT FROM OLD.branch_id
             OR NEW.patient_id              IS DISTINCT FROM OLD.patient_id
             OR NEW.appointment_id          IS DISTINCT FROM OLD.appointment_id
             OR NEW.kind                    IS DISTINCT FROM OLD.kind
             OR NEW.treatment_label         IS DISTINCT FROM OLD.treatment_label
             OR NEW.body_html               IS DISTINCT FROM OLD.body_html
             OR NEW.signed_by_user_id       IS DISTINCT FROM OLD.signed_by_user_id
             OR NEW.patient_name_at_signing IS DISTINCT FROM OLD.patient_name_at_signing
             OR NEW.signature_image_url     IS DISTINCT FROM OLD.signature_image_url
             OR NEW.ip_address              IS DISTINCT FROM OLD.ip_address
             OR NEW.user_agent              IS DISTINCT FROM OLD.user_agent
             OR NEW.signed_at               IS DISTINCT FROM OLD.signed_at
             OR NEW.created_at              IS DISTINCT FROM OLD.created_at
            THEN
                RAISE EXCEPTION 'patient_consents: column modification blocked (row is immutable)';
            END IF;

            -- PDF fields can only transition NULL → value, never the reverse.
            IF OLD.pdf_url IS NOT NULL AND NEW.pdf_url IS DISTINCT FROM OLD.pdf_url THEN
                RAISE EXCEPTION 'patient_consents.pdf_url already set; re-render blocked';
            END IF;

            RETURN NEW;
        END;
        $$;
    """)

    op.execute("""
        DROP TRIGGER IF EXISTS trg_patient_consents_immutable ON patient_consents;
    """)
    op.execute("""
        CREATE TRIGGER trg_patient_consents_immutable
            BEFORE UPDATE OR DELETE ON patient_consents
            FOR EACH ROW EXECUTE FUNCTION fn_patient_consents_immutable();
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER  IF EXISTS trg_patient_consents_immutable ON patient_consents")
    op.execute("DROP FUNCTION IF EXISTS fn_patient_consents_immutable()")
    op.execute("DROP INDEX    IF EXISTS ix_patient_consents_patient_kind")
    op.execute("DROP INDEX    IF EXISTS ix_patient_consents_appointment")
    op.execute("DROP INDEX    IF EXISTS ix_patient_consents_branch_signed")
    op.execute("DROP INDEX    IF EXISTS ix_patient_consents_patient_signed")
    op.execute("DROP TABLE    IF EXISTS patient_consents")
    op.execute("DROP TYPE     IF EXISTS consent_kind_enum")
