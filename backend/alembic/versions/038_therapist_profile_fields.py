"""038 therapist profile fields (P2-06)

Adds optional practitioner-facing profile fields to the users table so
doctors can present richer information to customers during the booking flow.

All fields are nullable — existing rows are unaffected and the booking flow
degrades gracefully (initials avatar, role-derived specialization label).

Fields added:
  bio              — free-text biography shown on the doctor card (max 500 chars)
  specialization   — human-readable specialization string, e.g. "Laser & Skin"
                     (previously derived from role label; now a real settable field)
  years_experience — integer, e.g. 8 (shown as "8 years experience")
  photo_url        — URL of the practitioner photo (CDN / object storage)
  languages        — comma-separated language codes, e.g. "en,ml,hi"
                     (ARRAY(Text) was considered but a simple string is simpler
                      for the current admin UI and can be migrated later)

Revision ID: 038_therapist_profile_fields
Revises:     037_razorpay_webhook_events
"""
from alembic import op
import sqlalchemy as sa


revision      = "038_therapist_profile_fields"
down_revision = "037_razorpay_webhook_events"
branch_labels = None
depends_on    = None


def upgrade() -> None:
    op.add_column("users", sa.Column("bio",              sa.String(500), nullable=True))
    op.add_column("users", sa.Column("specialization",   sa.String(200), nullable=True))
    op.add_column("users", sa.Column("years_experience", sa.Integer,     nullable=True))
    op.add_column("users", sa.Column("photo_url",        sa.Text,        nullable=True))
    op.add_column("users", sa.Column("languages",        sa.String(200), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "languages")
    op.drop_column("users", "photo_url")
    op.drop_column("users", "years_experience")
    op.drop_column("users", "specialization")
    op.drop_column("users", "bio")
