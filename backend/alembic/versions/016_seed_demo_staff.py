"""016 seed demo staff users

Revision ID: 016_seed_demo_staff
Revises: 015_batch_a_flow
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "016_seed_demo_staff"
down_revision = "015_batch_a_flow"
branch_labels = None
depends_on = None

DOCTOR_HASH = "$2b$12$0GamuWt90uUCexwmsM2xu.9lcI.gHZ.iuZknfSydeVp0og06KACXa"

def upgrade() -> None:
    conn = op.get_bind()
    branch_id = conn.execute(sa.text("SELECT id FROM branches WHERE code = 'MAIN01' LIMIT 1")).scalar()
    if branch_id is None:
        branch_id = conn.execute(sa.text("SELECT id FROM branches ORDER BY created_at NULLS LAST, id LIMIT 1")).scalar()
    if branch_id is None:
        return

    users = [
        {"email": "doctor.dental@hasta.in", "name": "Dr. Aditi Mehra", "role": "DOCTOR", "phone": "+91-9999000010"},
        {"email": "doctor.skin@hasta.in", "name": "Dr. Rohan Kulkarni", "role": "DOCTOR", "phone": "+91-9999000011"},
        {"email": "frontdesk@hasta.in", "name": "Front Desk User", "role": "FRONT_DESK", "phone": "+91-9999000012"},
        {"email": "cashier@hasta.in", "name": "Cashier User", "role": "CASHIER", "phone": "+91-9999000013"},
    ]

    for item in users:
        conn.execute(sa.text("""
            INSERT INTO users (id, branch_id, email, hashed_password, full_name, phone, role, is_active)
            VALUES (gen_random_uuid(), :branch_id, :email, :pwd, :name, :phone, :role, true)
            ON CONFLICT (email) DO NOTHING
        """), {"branch_id": branch_id, "pwd": DOCTOR_HASH, **item})

def downgrade() -> None:
    op.execute("DELETE FROM users WHERE email IN ('doctor.dental@hasta.in','doctor.skin@hasta.in','frontdesk@hasta.in','cashier@hasta.in')")
