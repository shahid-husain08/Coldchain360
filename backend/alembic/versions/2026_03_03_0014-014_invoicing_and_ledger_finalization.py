"""Phase 4C.3.3: Invoicing engine, ledger posting and billing run finalization

Revision ID: 014_invoicing_and_ledger_finalization
Revises: 013_operational_billing_charge_line_uniqueness
Create Date: 2026-03-03 20:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '014_invoicing_and_ledger_finalization'
down_revision: Union[str, None] = '013_operational_billing_charge_line_uniqueness'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Extend billing_runs with structured approval, void, and zero-balance audit fields
    with op.batch_alter_table('billing_runs') as batch_op:
        batch_op.add_column(sa.Column('approved_by_user_id', sa.Uuid(), nullable=True))
        batch_op.add_column(sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column('voided_by_user_id', sa.Uuid(), nullable=True))
        batch_op.add_column(sa.Column('voided_at', sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column('void_reason', sa.Text(), nullable=True))
        batch_op.add_column(sa.Column('zero_balance_audit', sa.String(50), nullable=True))

        batch_op.create_foreign_key(
            'fk_billing_runs_org_appr_user',
            'users',
            ['organization_id', 'approved_by_user_id'],
            ['organization_id', 'id'],
            ondelete='SET NULL'
        )
        batch_op.create_foreign_key(
            'fk_billing_runs_org_void_user',
            'users',
            ['organization_id', 'voided_by_user_id'],
            ['organization_id', 'id'],
            ondelete='SET NULL'
        )
        batch_op.create_index('ix_billing_runs_approved_by', ['approved_by_user_id'])
        batch_op.create_index('ix_billing_runs_voided_by', ['voided_by_user_id'])

    # 2. Create invoice_sequences table (Atomic numbering counter)
    op.create_table(
        'invoice_sequences',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('fiscal_year', sa.String(10), nullable=False),
        sa.Column('invoice_type', sa.String(20), nullable=False),
        sa.Column('last_number', sa.Integer(), server_default='0', nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE', name='fk_invoice_sequences_organization'),
        sa.UniqueConstraint('organization_id', 'id', name='uq_invoice_sequences_org_id'),
        sa.UniqueConstraint('organization_id', 'fiscal_year', 'invoice_type', name='uq_invoice_sequences_org_fy_type'),
        sa.CheckConstraint('last_number >= 0', name='chk_invoice_seq_non_negative'),
    )
    op.create_index('ix_invoice_sequences_org_id', 'invoice_sequences', ['organization_id'])

    # 3. Create invoices table (Official commercial Tax Invoices & Credit Notes)
    op.create_table(
        'invoices',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('billing_run_id', sa.Uuid(), nullable=False),
        sa.Column('customer_id', sa.Uuid(), nullable=False),
        sa.Column('original_invoice_id', sa.Uuid(), nullable=True),
        sa.Column('invoice_number', sa.String(50), nullable=False),
        sa.Column('invoice_type', sa.String(20), nullable=False),
        sa.Column('status', sa.String(20), server_default='ISSUED', nullable=False),
        sa.Column('invoice_date', sa.Date(), nullable=False),
        sa.Column('due_date', sa.Date(), nullable=False),
        sa.Column('currency', sa.String(3), server_default='INR', nullable=False),
        sa.Column('period_start', sa.Date(), nullable=False),
        sa.Column('period_end', sa.Date(), nullable=False),
        sa.Column('subtotal', sa.Numeric(12, 2), nullable=False),
        sa.Column('cgst_amount', sa.Numeric(12, 2), server_default='0.00', nullable=False),
        sa.Column('sgst_amount', sa.Numeric(12, 2), server_default='0.00', nullable=False),
        sa.Column('igst_amount', sa.Numeric(12, 2), server_default='0.00', nullable=False),
        sa.Column('total_tax_amount', sa.Numeric(12, 2), server_default='0.00', nullable=False),
        sa.Column('total_amount', sa.Numeric(12, 2), nullable=False),
        sa.Column('paid_amount', sa.Numeric(12, 2), server_default='0.00', nullable=False),
        sa.Column('balance_due', sa.Numeric(12, 2), nullable=False),
        sa.Column('customer_legal_name', sa.String(255), nullable=False),
        sa.Column('customer_trade_name', sa.String(255), nullable=True),
        sa.Column('customer_gstin', sa.String(15), nullable=True),
        sa.Column('customer_pan', sa.String(10), nullable=True),
        sa.Column('customer_state_code', sa.String(2), nullable=False),
        sa.Column('customer_billing_address', sa.Text(), nullable=False),
        sa.Column('org_legal_name', sa.String(255), nullable=False),
        sa.Column('org_trade_name', sa.String(255), nullable=True),
        sa.Column('org_gstin', sa.String(15), nullable=False),
        sa.Column('org_pan', sa.String(10), nullable=True),
        sa.Column('org_state_code', sa.String(2), nullable=False),
        sa.Column('org_billing_address', sa.Text(), nullable=False),
        sa.Column('place_of_supply_state_code', sa.String(2), nullable=False),
        sa.Column('is_inter_state', sa.Boolean(), nullable=False),
        sa.Column('issued_by_user_id', sa.Uuid(), nullable=True),
        sa.Column('issued_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(
            ['organization_id', 'customer_id'],
            ['customers.organization_id', 'customers.id'],
            ondelete='RESTRICT',
            name='fk_invoices_org_customer'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'billing_run_id'],
            ['billing_runs.organization_id', 'billing_runs.id'],
            ondelete='RESTRICT',
            name='fk_invoices_org_billing_run'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'issued_by_user_id'],
            ['users.organization_id', 'users.id'],
            ondelete='SET NULL',
            name='fk_invoices_org_issued_user'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'customer_id', 'original_invoice_id'],
            ['invoices.organization_id', 'invoices.customer_id', 'invoices.id'],
            ondelete='RESTRICT',
            name='fk_invoices_org_cust_orig_invoice'
        ),
        sa.UniqueConstraint('organization_id', 'id', name='uq_invoices_org_id'),
        sa.UniqueConstraint('organization_id', 'customer_id', 'id', name='uq_invoices_org_customer_id'),
        sa.UniqueConstraint('organization_id', 'invoice_number', name='uq_invoices_org_number'),
        sa.UniqueConstraint('organization_id', 'billing_run_id', name='uq_invoices_org_run'),
        sa.CheckConstraint('balance_due = total_amount - paid_amount', name='chk_invoice_balance_due'),
    )
    op.create_index('ix_invoices_org_id', 'invoices', ['organization_id'])
    op.create_index('ix_invoices_billing_run_id', 'invoices', ['billing_run_id'])
    op.create_index('ix_invoices_customer_id', 'invoices', ['customer_id'])
    op.create_index('ix_invoices_invoice_number', 'invoices', ['invoice_number'])
    op.create_index('ix_invoices_invoice_type', 'invoices', ['invoice_type'])
    op.create_index('ix_invoices_status', 'invoices', ['status'])
    op.create_index('ix_invoices_invoice_date', 'invoices', ['invoice_date'])
    op.create_index('ix_invoices_due_date', 'invoices', ['due_date'])
    op.create_index('ix_invoices_original_invoice_id', 'invoices', ['original_invoice_id'])
    op.create_index('ix_invoices_issued_by_user_id', 'invoices', ['issued_by_user_id'])
    op.create_index('ix_invoices_lookup', 'invoices', ['organization_id', 'customer_id', 'invoice_date'])

    # 4. Create invoice_lines table (Line item snapshots)
    op.create_table(
        'invoice_lines',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('invoice_id', sa.Uuid(), nullable=False),
        sa.Column('charge_line_id', sa.Uuid(), nullable=False),
        sa.Column('line_number', sa.Integer(), nullable=False),
        sa.Column('charge_type', sa.String(50), nullable=False),
        sa.Column('sac_code', sa.String(10), server_default='996721', nullable=False),
        sa.Column('description', sa.String(255), nullable=False),
        sa.Column('commodity', sa.String(100), nullable=True),
        sa.Column('batch_number', sa.String(50), nullable=True),
        sa.Column('quantity', sa.Numeric(12, 2), nullable=False),
        sa.Column('unit', sa.String(20), nullable=False),
        sa.Column('days_billed', sa.Integer(), server_default='0', nullable=False),
        sa.Column('unit_rate', sa.Numeric(12, 4), nullable=False),
        sa.Column('rate_basis', sa.String(20), nullable=False),
        sa.Column('subtotal', sa.Numeric(12, 2), nullable=False),
        sa.Column('tax_category', sa.String(30), nullable=False),
        sa.Column('tax_rate', sa.Numeric(5, 2), nullable=True),
        sa.Column('cgst_rate', sa.Numeric(5, 2), server_default='0.00', nullable=False),
        sa.Column('cgst_amount', sa.Numeric(12, 2), server_default='0.00', nullable=False),
        sa.Column('sgst_rate', sa.Numeric(5, 2), server_default='0.00', nullable=False),
        sa.Column('sgst_amount', sa.Numeric(12, 2), server_default='0.00', nullable=False),
        sa.Column('igst_rate', sa.Numeric(5, 2), server_default='0.00', nullable=False),
        sa.Column('igst_amount', sa.Numeric(12, 2), server_default='0.00', nullable=False),
        sa.Column('tax_amount', sa.Numeric(12, 2), server_default='0.00', nullable=False),
        sa.Column('total_amount', sa.Numeric(12, 2), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(
            ['organization_id', 'invoice_id'],
            ['invoices.organization_id', 'invoices.id'],
            ondelete='RESTRICT',
            name='fk_invoice_lines_org_invoice'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'charge_line_id'],
            ['billing_charge_lines.organization_id', 'billing_charge_lines.id'],
            ondelete='RESTRICT',
            name='fk_invoice_lines_org_charge_line'
        ),
        sa.UniqueConstraint('organization_id', 'id', name='uq_invoice_lines_org_id'),
        sa.UniqueConstraint('organization_id', 'invoice_id', 'line_number', name='uq_invoice_lines_org_inv_line'),
        sa.UniqueConstraint('organization_id', 'charge_line_id', name='uq_invoice_lines_org_charge_line'),
    )
    op.create_index('ix_invoice_lines_org_id', 'invoice_lines', ['organization_id'])
    op.create_index('ix_invoice_lines_invoice_id', 'invoice_lines', ['invoice_id'])
    op.create_index('ix_invoice_lines_charge_line_id', 'invoice_lines', ['charge_line_id'])
    op.create_index('ix_invoice_lines_charge_type', 'invoice_lines', ['charge_type'])
    op.create_index('ix_invoice_lines_invoice', 'invoice_lines', ['organization_id', 'invoice_id'])


def downgrade() -> None:
    # 1. Drop invoice_lines table
    op.drop_table('invoice_lines')

    # 2. Drop invoices table
    op.drop_table('invoices')

    # 3. Drop invoice_sequences table
    op.drop_table('invoice_sequences')

    # 4. Remove added columns from billing_runs
    with op.batch_alter_table('billing_runs') as batch_op:
        batch_op.drop_index('ix_billing_runs_voided_by')
        batch_op.drop_index('ix_billing_runs_approved_by')
        batch_op.drop_constraint('fk_billing_runs_org_void_user', type_='foreignkey')
        batch_op.drop_constraint('fk_billing_runs_org_appr_user', type_='foreignkey')
        batch_op.drop_column('zero_balance_audit')
        batch_op.drop_column('void_reason')
        batch_op.drop_column('voided_at')
        batch_op.drop_column('voided_by_user_id')
        batch_op.drop_column('approved_at')
        batch_op.drop_column('approved_by_user_id')

