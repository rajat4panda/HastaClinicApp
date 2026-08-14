"""012 seed default branch and super-admin user

Revision ID: 012_seed_defaults
Revises: 011_create_audit
"""
from alembic import op
import sqlalchemy as sa

revision = "012_seed_defaults"
down_revision = "011_create_audit"
branch_labels = None
depends_on = None

# bcrypt hash of "Admin@hasta123" (cost=12) — verified correct
ADMIN_HASH = "$2b$12$0GamuWt90uUCexwmsM2xu.9lcI.gHZ.iuZknfSydeVp0og06KACXa"


def upgrade() -> None:
    conn = op.get_bind()

    conn.execute(sa.text("""
        INSERT INTO branches (id, name, code, city, state, phone, email, is_active)
        VALUES (
            gen_random_uuid(),
            'HASTA Main Clinic',
            'MAIN01',
            'Pune',
            'Maharashtra',
            '+91-9999000001',
            'admin@hasta.in',
            true
        )
        ON CONFLICT (code) DO NOTHING
    """))

    branch_id = conn.execute(
        sa.text("SELECT id FROM branches WHERE code = 'MAIN01'")
    ).scalar()

    conn.execute(sa.text("""
        INSERT INTO users (id, branch_id, email, hashed_password, full_name, role, is_active)
        VALUES (
            gen_random_uuid(),
            :branch_id,
            'admin@hasta.in',
            :pwd,
            'System Administrator',
            'SUPER_ADMIN',
            true
        )
        ON CONFLICT (email) DO NOTHING
    """), {"branch_id": branch_id, "pwd": ADMIN_HASH})


def downgrade() -> None:
    op.execute("DELETE FROM users  WHERE email = 'admin@hasta.in'")
    op.execute("DELETE FROM branches WHERE code  = 'MAIN01'")
