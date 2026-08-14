"""031 — customer profile enhancements

Adds JSONB columns to the customers table:
  medical_history  — conditions, medications, surgical history, notes
  allergies        — list of known allergies
  preferences      — notification prefs, communication prefs, language

Revision ID: 031_customer_profile
Revises: 030_create_services
Create Date: 2026-04-14 00:00:00
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "031_customer_profile"
down_revision = "030_create_services"
branch_labels = None
depends_on = None

_EMPTY_MEDICAL = sa.text(
    """'{"conditions":[],"medications":[],"surgical_history":[],"notes":""}'::jsonb"""
)
_EMPTY_ALLERGIES = sa.text("'[]'::jsonb")
_EMPTY_PREFS = sa.text(
    """'{"sms"\:true,"email"\:true,"whatsapp"\:true,"push"\:true,"language":"en"}'::jsonb"""
)


def upgrade() -> None:
    op.add_column("customers", sa.Column(
        "medical_history", JSONB, nullable=False, server_default=_EMPTY_MEDICAL
    ))
    op.add_column("customers", sa.Column(
        "allergies", JSONB, nullable=False, server_default=_EMPTY_ALLERGIES
    ))
    op.add_column("customers", sa.Column(
        "preferences", JSONB, nullable=False, server_default=_EMPTY_PREFS
    ))
    op.add_column("customers", sa.Column(
        "address", sa.Text, nullable=True
    ))
    op.add_column("customers", sa.Column(
        "emergency_contact_name", sa.String(200), nullable=True
    ))
    op.add_column("customers", sa.Column(
        "emergency_contact_phone", sa.String(15), nullable=True
    ))


def downgrade() -> None:
    for col in [
        "medical_history", "allergies", "preferences",
        "address", "emergency_contact_name", "emergency_contact_phone",
    ]:
        op.drop_column("customers", col)
