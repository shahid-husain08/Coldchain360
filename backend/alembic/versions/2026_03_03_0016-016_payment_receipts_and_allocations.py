"""Phase 4C.3.4: Payment receipts and invoice allocations

Revision ID: 016_payment_receipts_and_allocations
Revises: 015_internal_credit_adjustments
Create Date: 2026-03-03 23:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '016_payment_receipts_and_allocations'
down_revision: Union[str, None] = '015_internal_credit_adjustments'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Create payment_receipts table
    op.create_table(
        'payment_receipts',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('customer_id', sa.Uuid(), nullable=False),
        sa.Column('receipt_number', sa.String(50), nullable=False),
        sa.Column('payment_date', sa.Date(), nullable=False),
        sa.Column('payment_mode', sa.String(30), nullable=False),
        sa.Column('reference_number', sa.String(100), nullable=True),
        sa.Column('bank_name', sa.String(100), nullable=True),
        sa.Column('amount', sa.Numeric(12, 2), nullable=False),
        sa.Column('unallocated_amount', sa.Numeric(12, 2), nullable=False),
        sa.Column('currency', sa.String(3), server_default='INR', nullable=False),
        sa.Column('status', sa.String(30), server_default='RECORDED', nullable=False),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('ledger_entry_id', sa.Uuid(), nullable=True),
        sa.Column('recorded_by_user_id', sa.Uuid(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('cancelled_by_user_id', sa.Uuid(), nullable=True),
        sa.Column('cancelled_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('cancellation_reason', sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['customer_id'], ['customers.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(
            ['organization_id', 'customer_id'],
            ['customers.organization_id', 'customers.id'],
            ondelete='RESTRICT',
            name='fk_receipt_org_customer'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'ledger_entry_id'],
            ['customer_ledger_entries.organization_id', 'customer_ledger_entries.id'],
            ondelete='RESTRICT',
            name='fk_receipt_org_ledger_entry'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'recorded_by_user_id'],
            ['users.organization_id', 'users.id'],
            ondelete='SET NULL',
            name='fk_receipt_org_recorded_user'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'cancelled_by_user_id'],
            ['users.organization_id', 'users.id'],
            ondelete='SET NULL',
            name='fk_receipt_org_cancelled_user'
        ),
        sa.UniqueConstraint('organization_id', 'id', name='uq_payment_receipts_org_id'),
        sa.UniqueConstraint('organization_id', 'receipt_number', name='uq_payment_receipts_org_number'),
        sa.CheckConstraint('amount > 0', name='chk_payment_receipts_amount_positive'),
        sa.CheckConstraint('unallocated_amount >= 0', name='chk_payment_receipts_unallocated_non_negative'),
        sa.CheckConstraint('unallocated_amount <= amount', name='chk_payment_receipts_unallocated_le_amount'),
    )
    op.create_index('ix_payment_receipts_org_id', 'payment_receipts', ['organization_id'])
    op.create_index('ix_payment_receipts_customer_id', 'payment_receipts', ['customer_id'])
    op.create_index('ix_payment_receipts_payment_date', 'payment_receipts', ['payment_date'])
    op.create_index('ix_payment_receipts_status', 'payment_receipts', ['status'])
    op.create_index('ix_payment_receipts_org_customer_date', 'payment_receipts', ['organization_id', 'customer_id', 'payment_date'])

    # 2. Create payment_allocations table
    op.create_table(
        'payment_allocations',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('payment_receipt_id', sa.Uuid(), nullable=False),
        sa.Column('invoice_id', sa.Uuid(), nullable=False),
        sa.Column('allocated_amount', sa.Numeric(12, 2), nullable=False),
        sa.Column('allocated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('allocated_by_user_id', sa.Uuid(), nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['payment_receipt_id'], ['payment_receipts.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['invoice_id'], ['invoices.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(
            ['organization_id', 'payment_receipt_id'],
            ['payment_receipts.organization_id', 'payment_receipts.id'],
            ondelete='CASCADE',
            name='fk_alloc_org_receipt'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'invoice_id'],
            ['invoices.organization_id', 'invoices.id'],
            ondelete='RESTRICT',
            name='fk_alloc_org_invoice'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'allocated_by_user_id'],
            ['users.organization_id', 'users.id'],
            ondelete='SET NULL',
            name='fk_alloc_org_user'
        ),
        sa.CheckConstraint('allocated_amount > 0', name='chk_payment_allocations_amount_positive'),
    )
    op.create_index('ix_payment_allocations_org_id', 'payment_allocations', ['organization_id'])
    op.create_index('ix_payment_allocations_receipt_id', 'payment_allocations', ['payment_receipt_id'])
    op.create_index('ix_payment_allocations_invoice_id', 'payment_allocations', ['invoice_id'])
    op.create_index('ix_payment_allocations_org_receipt', 'payment_allocations', ['organization_id', 'payment_receipt_id'])
    op.create_index('ix_payment_allocations_org_invoice', 'payment_allocations', ['organization_id', 'invoice_id'])


def downgrade() -> None:
    op.drop_table('payment_allocations')
    op.drop_table('payment_receipts')

