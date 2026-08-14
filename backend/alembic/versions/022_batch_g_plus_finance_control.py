"""Batch G+ enterprise finance control layer

Revision ID: 022_batch_g_plus_finance_control
Revises: 021_batch_f_invoice_engine
Create Date: 2026-04-06
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '022_batch_g_plus_finance_control'
down_revision = '021_batch_f_invoice_engine'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TYPE payment_status_enum ADD VALUE IF NOT EXISTS 'REVERSED'")
    op.execute("DO $$ BEGIN CREATE TYPE payment_reconciliation_status_enum AS ENUM ('OPEN','CLOSED','POST_CLOSE'); EXCEPTION WHEN duplicate_object THEN NULL; END $$;")
    op.execute("DO $$ BEGIN CREATE TYPE day_closure_status_enum AS ENUM ('OPEN','CLOSED'); EXCEPTION WHEN duplicate_object THEN NULL; END $$;")

    op.add_column('payments', sa.Column('posted_by_user_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True))
    op.add_column('payments', sa.Column('total_amount', sa.Numeric(14,2), nullable=False, server_default='0'))
    op.add_column('payments', sa.Column('business_date', sa.Date(), nullable=True))
    op.add_column('payments', sa.Column('receipt_number', sa.String(length=100), nullable=True))
    op.add_column('payments', sa.Column('payment_reference_summary', sa.String(length=300), nullable=True))
    op.add_column('payments', sa.Column('is_split_payment', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column('payments', sa.Column('reconciliation_status', postgresql.ENUM('OPEN','CLOSED','POST_CLOSE', name='payment_reconciliation_status_enum', create_type=False), nullable=False, server_default='OPEN'))
    op.add_column('payments', sa.Column('reversed_at', sa.String(length=50), nullable=True))
    op.add_column('payments', sa.Column('reversed_reason', sa.Text(), nullable=True))
    op.create_index('ix_payments_business_date', 'payments', ['business_date'], unique=False)
    op.create_index('ix_payments_receipt_number', 'payments', ['receipt_number'], unique=True)

    op.execute("UPDATE payments SET total_amount = amount WHERE total_amount = 0 OR total_amount IS NULL")
    op.execute("UPDATE payments SET business_date = CAST(payment_date AS date) WHERE business_date IS NULL AND payment_date ~ '^\\d{4}-\\d{2}-\\d{2}$'")

    op.create_table(
        'payment_splits',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('payment_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('payments.id', ondelete='CASCADE'), nullable=False),
        sa.Column('payment_mode', postgresql.ENUM('CASH','CARD','UPI','BANK_TRANSFER','PACKAGE','COMPLIMENTARY', name='payment_mode_enum', create_type=False), nullable=False),
        sa.Column('amount', sa.Numeric(14,2), nullable=False),
        sa.Column('reference_number', sa.String(length=200), nullable=True),
        sa.Column('gateway_txn_id', sa.String(length=200), nullable=True),
        sa.Column('remarks', sa.Text(), nullable=True),
        sa.Column('metadata_json', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    )
    op.create_index('ix_payment_splits_payment_id', 'payment_splits', ['payment_id'], unique=False)

    op.execute("""
        INSERT INTO payment_splits(payment_id, payment_mode, amount, reference_number, gateway_txn_id, remarks)
        SELECT id, payment_mode, amount, reference_number, gateway_txn_id, notes FROM payments
    """)

    op.add_column('day_end_reconciliations', sa.Column('closed_business_date', sa.Date(), nullable=True))
    op.add_column('day_end_reconciliations', sa.Column('payments_count', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('day_end_reconciliations', sa.Column('receipts_count', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('day_end_reconciliations', sa.Column('pending_payments_count', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('day_end_reconciliations', sa.Column('failed_payments_count', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('day_end_reconciliations', sa.Column('exceptions_count', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('day_end_reconciliations', sa.Column('variance_amount', sa.Numeric(14,2), nullable=False, server_default='0'))
    op.add_column('day_end_reconciliations', sa.Column('closure_status', postgresql.ENUM('OPEN','CLOSED', name='day_closure_status_enum', create_type=False), nullable=False, server_default='CLOSED'))
    op.add_column('day_end_reconciliations', sa.Column('closure_snapshot_json', postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.execute('UPDATE day_end_reconciliations SET closed_business_date = reconciliation_date WHERE closed_business_date IS NULL')


def downgrade() -> None:
    op.drop_column('day_end_reconciliations', 'closure_snapshot_json')
    op.drop_column('day_end_reconciliations', 'closure_status')
    op.drop_column('day_end_reconciliations', 'variance_amount')
    op.drop_column('day_end_reconciliations', 'exceptions_count')
    op.drop_column('day_end_reconciliations', 'failed_payments_count')
    op.drop_column('day_end_reconciliations', 'pending_payments_count')
    op.drop_column('day_end_reconciliations', 'receipts_count')
    op.drop_column('day_end_reconciliations', 'payments_count')
    op.drop_column('day_end_reconciliations', 'closed_business_date')

    op.drop_index('ix_payment_splits_payment_id', table_name='payment_splits')
    op.drop_table('payment_splits')

    op.drop_index('ix_payments_receipt_number', table_name='payments')
    op.drop_index('ix_payments_business_date', table_name='payments')
    op.drop_column('payments', 'reversed_reason')
    op.drop_column('payments', 'reversed_at')
    op.drop_column('payments', 'reconciliation_status')
    op.drop_column('payments', 'is_split_payment')
    op.drop_column('payments', 'payment_reference_summary')
    op.drop_column('payments', 'receipt_number')
    op.drop_column('payments', 'business_date')
    op.drop_column('payments', 'total_amount')
    op.drop_column('payments', 'posted_by_user_id')
    op.execute('DROP TYPE IF EXISTS day_closure_status_enum')
    op.execute('DROP TYPE IF EXISTS payment_reconciliation_status_enum')
