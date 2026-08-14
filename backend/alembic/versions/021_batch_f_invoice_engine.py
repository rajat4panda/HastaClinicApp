"""Batch F invoice engine hardening

Revision ID: 021_batch_f_invoice_engine
Revises: 020_batch_e_packages_module
Create Date: 2026-04-05
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '021_batch_f_invoice_engine'
down_revision = '020_batch_e_packages_module'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'invoice_sequences',
        sa.Column('branch_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('branches.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('last_value', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
    )
    op.add_column('invoices', sa.Column('pdf_url', sa.Text(), nullable=True))
    op.add_column('invoices', sa.Column('cancelled_reason', sa.Text(), nullable=True))
    op.add_column('invoices', sa.Column('cancelled_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column('invoices', 'cancelled_at')
    op.drop_column('invoices', 'cancelled_reason')
    op.drop_column('invoices', 'pdf_url')
    op.drop_table('invoice_sequences')
