"""002 create users

Revision ID: 002_create_users
Revises: 001_create_branches
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.dialects.postgresql import ENUM as PgEnum

revision = "002_create_users"
down_revision = "001_create_branches"
branch_labels = None
depends_on = None

# Pre-declare enum — referenced by name only, create_type=False prevents auto-DDL
user_role = PgEnum(
    "SUPER_ADMIN", "BRANCH_MGR", "DOCTOR", "FRONT_DESK", "CASHIER", "INVENTORY_MGR",
    name="user_role_enum",
    create_type=False,   # We manage the type lifecycle via raw SQL below
)


def upgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            CREATE TYPE user_role_enum AS ENUM (
                'SUPER_ADMIN', 'BRANCH_MGR', 'DOCTOR',
                'FRONT_DESK', 'CASHIER', 'INVENTORY_MGR'
            );
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
    """)

    op.create_table(
        "users",
        sa.Column("id",              UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("branch_id",       UUID(as_uuid=True), sa.ForeignKey("branches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("email",           sa.String(200), nullable=False),
        sa.Column("hashed_password", sa.String(255), nullable=False),
        sa.Column("full_name",       sa.String(200), nullable=False),
        sa.Column("phone",           sa.String(20)),
        sa.Column("role",            user_role,           nullable=False),
        sa.Column("is_active",       sa.Boolean,          nullable=False, server_default="true"),
        sa.Column("last_login_at",   sa.String(50)),
        sa.Column("created_at",      sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at",      sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_unique_constraint("uq_users_email",    "users", ["email"])
    op.create_index("ix_users_email",     "users", ["email"])
    op.create_index("ix_users_branch_id", "users", ["branch_id"])
    op.create_index("ix_users_role",      "users", ["role"])


def downgrade() -> None:
    op.drop_table("users")
    op.execute("DROP TYPE IF EXISTS user_role_enum")
