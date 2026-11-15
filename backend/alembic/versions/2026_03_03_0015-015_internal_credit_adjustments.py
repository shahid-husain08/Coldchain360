"""Phase 4C.3.3 Step 3.1: Internal credit adjustments persistence (AUD-3-01)

Revision ID: 015_internal_credit_adjustments
Revises: 014_invoicing_and_ledger_finalization
Create Date: 2026-03-03 22:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '015_internal_credit_adjustments'
down_revision: Union[str, None] = '014_invoicing_and_ledger_finalization'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Create internal_credit_adjustments table
    op.create_table(
        'internal_credit_adjustments',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('customer_id', sa.Uuid(), nullable=False),
        sa.Column('billing_run_id', sa.Uuid(), nullable=False),
        sa.Column('ledger_entry_id', sa.Uuid(), nullable=True),
        sa.Column('adjustment_number', sa.String(50), nullable=False),
        sa.Column('status', sa.String(30), server_default='PENDING_CA_RECONCILIATION', nullable=False),
        sa.Column('amount', sa.Numeric(12, 2), nullable=False),
        sa.Column('currency', sa.String(3), server_default='INR', nullable=False),
        sa.Column('reason', sa.Text(), nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('created_by_user_id', sa.Uuid(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('reconciled_by_user_id', sa.Uuid(), nullable=True),
        sa.Column('reconciled_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('resolution_notes', sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(
            ['organization_id', 'customer_id'],
            ['customers.organization_id', 'customers.id'],
            ondelete='RESTRICT',
            name='fk_ica_org_customer'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'billing_run_id'],
            ['billing_runs.organization_id', 'billing_runs.id'],
            ondelete='RESTRICT',
            name='fk_ica_org_billing_run'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'ledger_entry_id'],
            ['customer_ledger_entries.organization_id', 'customer_ledger_entries.id'],
            ondelete='RESTRICT',
            name='fk_ica_org_ledger_entry'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'created_by_user_id'],
            ['users.organization_id', 'users.id'],
            ondelete='SET NULL',
            name='fk_ica_org_created_user'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'reconciled_by_user_id'],
            ['users.organization_id', 'users.id'],
            ondelete='SET NULL',
            name='fk_ica_org_reconciled_user'
        ),
        sa.UniqueConstraint('organization_id', 'id', name='uq_internal_credit_adjustments_org_id'),
        sa.UniqueConstraint('organization_id', 'billing_run_id', name='uq_internal_credit_adjustments_org_run'),
        sa.UniqueConstraint('organization_id', 'adjustment_number', name='uq_internal_credit_adjustments_org_number'),
        sa.CheckConstraint('amount > 0', name='chk_ica_amount_positive'),
    )
    op.create_index('ix_ica_org_id', 'internal_credit_adjustments', ['organization_id'])
    op.create_index('ix_ica_customer_id', 'internal_credit_adjustments', ['customer_id'])
    op.create_index('ix_ica_billing_run_id', 'internal_credit_adjustments', ['billing_run_id'])
    op.create_index('ix_ica_status', 'internal_credit_adjustments', ['status'])
    op.create_index('ix_ica_org_customer', 'internal_credit_adjustments', ['organization_id', 'customer_id'])


def downgrade() -> None:
    op.drop_table('internal_credit_adjustments')

