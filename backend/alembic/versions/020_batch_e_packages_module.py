"""020 batch e packages module

Revision ID: 020_batch_e_packages_module
Revises: 019_batch_d_dental_courses
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = '020_batch_e_packages_module'
down_revision = '019_batch_d_dental_courses'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'package_items',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('package_id', UUID(as_uuid=True), sa.ForeignKey('packages.id', ondelete='CASCADE'), nullable=False),
        sa.Column('service_name', sa.String(length=200), nullable=False),
        sa.Column('service_code', sa.String(length=50), nullable=True),
        sa.Column('sessions_included', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('sort_order', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    )
    op.create_index('ix_package_items_package_id', 'package_items', ['package_id'])

    op.create_table(
        'patient_package_sessions',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('patient_package_id', UUID(as_uuid=True), sa.ForeignKey('patient_packages.id', ondelete='CASCADE'), nullable=False),
        sa.Column('branch_id', UUID(as_uuid=True), sa.ForeignKey('branches.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('session_number', sa.Integer(), nullable=False),
        sa.Column('consumed_at', sa.Date(), nullable=False),
        sa.Column('consultation_id', UUID(as_uuid=True), sa.ForeignKey('appointments.id', ondelete='SET NULL'), nullable=True),
        sa.Column('service_name', sa.String(length=200), nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    )
    op.create_index('ix_patient_package_sessions_patient_package_id', 'patient_package_sessions', ['patient_package_id'])
    op.create_index('ix_patient_package_sessions_branch_id', 'patient_package_sessions', ['branch_id'])


def downgrade() -> None:
    op.drop_index('ix_patient_package_sessions_branch_id', table_name='patient_package_sessions')
    op.drop_index('ix_patient_package_sessions_patient_package_id', table_name='patient_package_sessions')
    op.drop_table('patient_package_sessions')
    op.drop_index('ix_package_items_package_id', table_name='package_items')
    op.drop_table('package_items')
