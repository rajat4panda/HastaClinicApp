"""014 align patient name schema

Revision ID: 014_align_patient_name_schema
Revises: 013_expand_dental_sittings
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "014_align_patient_name_schema"
down_revision = "013_expand_dental_sittings"
branch_labels = None
depends_on = None


def _column_exists(bind, table_name: str, column_name: str) -> bool:
    return bind.execute(sa.text("""
        SELECT EXISTS (
            SELECT 1
            FROM information_schema.columns
            WHERE table_schema = current_schema()
              AND table_name = :table_name
              AND column_name = :column_name
        )
    """), {"table_name": table_name, "column_name": column_name}).scalar()


def _index_exists(bind, index_name: str) -> bool:
    return bind.execute(sa.text("""
        SELECT EXISTS (
            SELECT 1
            FROM pg_indexes
            WHERE schemaname = current_schema()
              AND indexname = :index_name
        )
    """), {"index_name": index_name}).scalar()


def upgrade() -> None:
    bind = op.get_bind()

    has_full_name = _column_exists(bind, 'patients', 'full_name')
    has_first_name = _column_exists(bind, 'patients', 'first_name')
    has_last_name = _column_exists(bind, 'patients', 'last_name')
    has_date_of_birth = _column_exists(bind, 'patients', 'date_of_birth')
    has_dob = _column_exists(bind, 'patients', 'dob')

    if not has_first_name:
        op.add_column('patients', sa.Column('first_name', sa.String(length=100), nullable=True))
    if not has_last_name:
        op.add_column('patients', sa.Column('last_name', sa.String(length=100), nullable=True))
    if not has_dob and has_date_of_birth:
        op.add_column('patients', sa.Column('dob', sa.Date(), nullable=True))

    if has_full_name:
        bind.execute(sa.text("""
            UPDATE patients
            SET
              first_name = COALESCE(NULLIF(first_name, ''), NULLIF(split_part(trim(full_name), ' ', 1), ''), 'Unknown'),
              last_name = COALESCE(
                  NULLIF(last_name, ''),
                  NULLIF(trim(substr(trim(full_name), length(split_part(trim(full_name), ' ', 1)) + 1)), ''),
                  ''
              )
            WHERE COALESCE(NULLIF(first_name, ''), NULLIF(last_name, '')) IS NULL
               OR first_name IS NULL
               OR last_name IS NULL
        """))
    else:
        bind.execute(sa.text("""
            UPDATE patients
            SET
              first_name = COALESCE(NULLIF(first_name, ''), 'Unknown'),
              last_name = COALESCE(last_name, '')
            WHERE first_name IS NULL OR last_name IS NULL
        """))

    if has_date_of_birth and _column_exists(bind, 'patients', 'dob'):
        bind.execute(sa.text("""
            UPDATE patients
            SET dob = COALESCE(dob, date_of_birth)
            WHERE date_of_birth IS NOT NULL
        """))

    bind.execute(sa.text("""
        UPDATE patients
        SET medical_history = '{"allergies":[],"conditions":[],"medications":[],"surgical_history":[],"notes":""}'::jsonb
        WHERE medical_history IS NULL
    """))

    op.alter_column('patients', 'first_name', existing_type=sa.String(length=100), nullable=False)
    op.alter_column('patients', 'last_name', existing_type=sa.String(length=100), nullable=False)

    if not _index_exists(bind, 'ix_patients_branch_phone'):
        op.create_index('ix_patients_branch_phone', 'patients', ['branch_id', 'phone'])
    if not _index_exists(bind, 'ix_patients_branch_email'):
        op.create_index('ix_patients_branch_email', 'patients', ['branch_id', 'email'])


def downgrade() -> None:
    bind = op.get_bind()
    if _column_exists(bind, 'patients', 'first_name') and _column_exists(bind, 'patients', 'last_name'):
        if not _column_exists(bind, 'patients', 'full_name'):
            op.add_column('patients', sa.Column('full_name', sa.String(length=200), nullable=True))
        bind.execute(sa.text("""
            UPDATE patients
            SET full_name = trim(COALESCE(first_name, '') || ' ' || COALESCE(last_name, ''))
            WHERE full_name IS NULL OR full_name = ''
        """))
    if _column_exists(bind, 'patients', 'dob') and not _column_exists(bind, 'patients', 'date_of_birth'):
        op.add_column('patients', sa.Column('date_of_birth', sa.Date(), nullable=True))
        bind.execute(sa.text("UPDATE patients SET date_of_birth = dob WHERE dob IS NOT NULL"))
