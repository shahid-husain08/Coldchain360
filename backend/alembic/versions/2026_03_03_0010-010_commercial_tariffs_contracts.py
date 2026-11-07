"""Phase 4B: Commercial foundations - Organization/Customer tax profiles, Tariff plans, Rate items, Contracts, and Tariff assignments

Revision ID: 010_commercial_tariffs_contracts
Revises: 009_reporting_indexes
Create Date: 2026-03-03 10:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '010_commercial_tariffs_contracts'
down_revision: Union[str, None] = '009_reporting_indexes'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Organization Commercial & GST Profile columns
    op.add_column('organizations', sa.Column('legal_name', sa.String(255), nullable=True))
    op.add_column('organizations', sa.Column('trade_name', sa.String(255), nullable=True))
    op.add_column('organizations', sa.Column('gstin', sa.String(15), nullable=True))
    op.add_column('organizations', sa.Column('pan', sa.String(10), nullable=True))
    op.add_column('organizations', sa.Column('state_code', sa.String(2), nullable=True))
    op.add_column('organizations', sa.Column('registered_address', sa.Text(), nullable=True))
    op.add_column('organizations', sa.Column('billing_address', sa.Text(), nullable=True))
    op.add_column('organizations', sa.Column('bank_name', sa.String(100), nullable=True))
    op.add_column('organizations', sa.Column('bank_account_number', sa.String(50), nullable=True))
    op.add_column('organizations', sa.Column('bank_ifsc', sa.String(11), nullable=True))
    op.add_column('organizations', sa.Column('bank_branch', sa.String(100), nullable=True))
    op.add_column('organizations', sa.Column('billing_contact_email', sa.String(255), nullable=True))
    op.add_column('organizations', sa.Column('billing_contact_phone', sa.String(50), nullable=True))
    op.create_index('ix_organizations_gstin', 'organizations', ['gstin'], unique=False)
    op.create_index('ix_organizations_pan', 'organizations', ['pan'], unique=False)

    # 2. Customer Commercial & GST Profile columns
    op.add_column('customers', sa.Column('legal_name', sa.String(255), nullable=True))
    op.add_column('customers', sa.Column('trade_name', sa.String(255), nullable=True))
    op.add_column('customers', sa.Column('gstin', sa.String(15), nullable=True))
    op.add_column('customers', sa.Column('pan', sa.String(10), nullable=True))
    op.add_column('customers', sa.Column('state_code', sa.String(2), nullable=True))
    op.add_column('customers', sa.Column('billing_address', sa.Text(), nullable=True))
    op.add_column('customers', sa.Column('billing_contact_name', sa.String(255), nullable=True))
    op.add_column('customers', sa.Column('billing_contact_phone', sa.String(50), nullable=True))
    op.add_column('customers', sa.Column('billing_contact_email', sa.String(255), nullable=True))
    op.add_column('customers', sa.Column('credit_period_days', sa.Integer(), server_default='15', nullable=False))
    op.create_index('ix_customers_gstin', 'customers', ['gstin'], unique=False)
    op.create_index('ix_customers_pan', 'customers', ['pan'], unique=False)

    # 3. Create table: tariff_plans
    op.create_table(
        'tariff_plans',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('name', sa.String(150), nullable=False),
        sa.Column('code', sa.String(50), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('commodity', sa.String(100), nullable=True),
        sa.Column('warehouse_id', sa.Uuid(), nullable=True),
        sa.Column('is_default', sa.Boolean(), server_default=sa.text('false'), nullable=False),
        sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
        sa.Column('effective_from', sa.Date(), server_default=sa.func.current_date(), nullable=False),
        sa.Column('effective_to', sa.Date(), nullable=True),
        sa.Column('version', sa.Integer(), server_default='1', nullable=False),
        sa.Column('created_by_user_id', sa.Uuid(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(
            ['organization_id', 'warehouse_id'],
            ['warehouses.organization_id', 'warehouses.id'],
            ondelete='SET NULL',
            name='fk_tariff_plans_org_warehouse'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'created_by_user_id'],
            ['users.organization_id', 'users.id'],
            ondelete='SET NULL',
            name='fk_tariff_plans_org_created_by'
        ),
        sa.UniqueConstraint('organization_id', 'code', name='uq_tariff_plans_org_code'),
        sa.UniqueConstraint('organization_id', 'id', name='uq_tariff_plans_org_id'),
        sa.CheckConstraint('effective_to IS NULL OR effective_to >= effective_from', name='chk_tariff_plans_effective_dates'),
        sa.CheckConstraint('version >= 1', name='chk_tariff_plans_version_positive'),
    )
    op.create_index('ix_tariff_plans_organization_id', 'tariff_plans', ['organization_id'])
    op.create_index('ix_tariff_plans_code', 'tariff_plans', ['code'])
    op.create_index('ix_tariff_plans_commodity', 'tariff_plans', ['commodity'])
    op.create_index('ix_tariff_plans_warehouse_id', 'tariff_plans', ['warehouse_id'])
    op.create_index('ix_tariff_plans_org_default', 'tariff_plans', ['organization_id', 'is_default'])
    op.create_index('ix_tariff_plans_org_active', 'tariff_plans', ['organization_id', 'is_active'])

    # 4. Create table: tariff_rate_items
    op.create_table(
        'tariff_rate_items',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('tariff_plan_id', sa.Uuid(), nullable=False),
        sa.Column('charge_type', sa.String(50), nullable=False),
        sa.Column('commodity', sa.String(100), nullable=True),
        sa.Column('rate_unit', sa.String(20), nullable=False),
        sa.Column('rate_amount', sa.Numeric(12, 4), nullable=False),
        sa.Column('currency', sa.String(3), server_default='INR', nullable=False),
        sa.Column('rate_basis', sa.String(20), server_default='MONTHLY', nullable=False),
        sa.Column('min_charge_amount', sa.Numeric(12, 2), nullable=True),
        sa.Column('min_billable_units', sa.Numeric(12, 2), nullable=True),
        sa.Column('free_grace_units', sa.Numeric(12, 2), nullable=True),
        sa.Column('sac_code', sa.String(10), nullable=True),
        sa.Column('tax_category', sa.String(50), server_default='PENDING_CLASSIFICATION', nullable=False),
        sa.Column('tax_rate', sa.Numeric(5, 2), nullable=True),
        sa.Column('tax_evidence_reference', sa.String(255), nullable=True),
        sa.Column('effective_from', sa.Date(), server_default=sa.func.current_date(), nullable=False),
        sa.Column('effective_to', sa.Date(), nullable=True),
        sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(
            ['organization_id', 'tariff_plan_id'],
            ['tariff_plans.organization_id', 'tariff_plans.id'],
            ondelete='CASCADE',
            name='fk_tariff_rate_items_org_plan'
        ),
        sa.UniqueConstraint('organization_id', 'id', name='uq_tariff_rate_items_org_id'),
        sa.CheckConstraint('rate_amount >= 0', name='chk_tariff_rates_rate_amount_non_negative'),
        sa.CheckConstraint('min_charge_amount IS NULL OR min_charge_amount >= 0', name='chk_tariff_rates_min_charge_non_negative'),
        sa.CheckConstraint('min_billable_units IS NULL OR min_billable_units >= 0', name='chk_tariff_rates_min_units_non_negative'),
        sa.CheckConstraint('free_grace_units IS NULL OR free_grace_units >= 0', name='chk_tariff_rates_grace_units_non_negative'),
        sa.CheckConstraint('tax_rate IS NULL OR (tax_rate >= 0 AND tax_rate <= 100)', name='chk_tariff_rates_tax_rate_range'),
        sa.CheckConstraint('effective_to IS NULL OR effective_to >= effective_from', name='chk_tariff_rates_effective_dates'),
    )
    op.create_index('ix_tariff_rate_items_organization_id', 'tariff_rate_items', ['organization_id'])
    op.create_index('ix_tariff_rate_items_tariff_plan_id', 'tariff_rate_items', ['tariff_plan_id'])
    op.create_index('ix_tariff_rate_items_charge_type', 'tariff_rate_items', ['charge_type'])

    # 5. Create table: customer_contracts
    op.create_table(
        'customer_contracts',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('customer_id', sa.Uuid(), nullable=False),
        sa.Column('contract_number', sa.String(50), nullable=False),
        sa.Column('tariff_plan_id', sa.Uuid(), nullable=False),
        sa.Column('warehouse_id', sa.Uuid(), nullable=True),
        sa.Column('commodity', sa.String(100), nullable=True),
        sa.Column('start_date', sa.Date(), nullable=False),
        sa.Column('end_date', sa.Date(), nullable=True),
        sa.Column('billing_frequency', sa.String(20), server_default='MONTHLY', nullable=False),
        sa.Column('pro_rata_basis', sa.String(20), server_default='ACTUAL_DAYS', nullable=False),
        sa.Column('credit_period_days', sa.Integer(), server_default='15', nullable=False),
        sa.Column('min_storage_days', sa.Integer(), nullable=True),
        sa.Column('free_grace_days', sa.Integer(), nullable=True),
        sa.Column('take_or_pay_minimum_quantity', sa.Numeric(12, 2), nullable=True),
        sa.Column('take_or_pay_unit', sa.String(20), nullable=True),
        sa.Column('status', sa.String(20), server_default='DRAFT', nullable=False),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('created_by_user_id', sa.Uuid(), nullable=True),
        sa.Column('approved_by_user_id', sa.Uuid(), nullable=True),
        sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(
            ['organization_id', 'customer_id'],
            ['customers.organization_id', 'customers.id'],
            ondelete='RESTRICT',
            name='fk_customer_contracts_org_customer'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'tariff_plan_id'],
            ['tariff_plans.organization_id', 'tariff_plans.id'],
            ondelete='RESTRICT',
            name='fk_customer_contracts_org_tariff'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'warehouse_id'],
            ['warehouses.organization_id', 'warehouses.id'],
            ondelete='SET NULL',
            name='fk_customer_contracts_org_warehouse'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'created_by_user_id'],
            ['users.organization_id', 'users.id'],
            ondelete='SET NULL',
            name='fk_customer_contracts_org_created_by'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'approved_by_user_id'],
            ['users.organization_id', 'users.id'],
            ondelete='SET NULL',
            name='fk_customer_contracts_org_approved_by'
        ),
        sa.UniqueConstraint('organization_id', 'contract_number', name='uq_customer_contracts_org_number'),
        sa.UniqueConstraint('organization_id', 'id', name='uq_customer_contracts_org_id'),
        sa.CheckConstraint('end_date IS NULL OR end_date >= start_date', name='chk_contracts_dates'),
        sa.CheckConstraint('credit_period_days >= 0', name='chk_contracts_credit_days_non_negative'),
        sa.CheckConstraint('min_storage_days IS NULL OR min_storage_days >= 0', name='chk_contracts_min_storage_days_non_negative'),
        sa.CheckConstraint('free_grace_days IS NULL OR free_grace_days >= 0', name='chk_contracts_grace_days_non_negative'),
        sa.CheckConstraint('take_or_pay_minimum_quantity IS NULL OR take_or_pay_minimum_quantity >= 0', name='chk_contracts_take_or_pay_qty_non_negative'),
    )
    op.create_index('ix_customer_contracts_organization_id', 'customer_contracts', ['organization_id'])
    op.create_index('ix_customer_contracts_customer_id', 'customer_contracts', ['customer_id'])
    op.create_index('ix_customer_contracts_contract_number', 'customer_contracts', ['contract_number'])
    op.create_index('ix_customer_contracts_tariff_plan_id', 'customer_contracts', ['tariff_plan_id'])
    op.create_index('ix_customer_contracts_warehouse_id', 'customer_contracts', ['warehouse_id'])
    op.create_index('ix_customer_contracts_status', 'customer_contracts', ['status'])

    # 6. Create table: customer_tariff_assignments
    op.create_table(
        'customer_tariff_assignments',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('customer_id', sa.Uuid(), nullable=False),
        sa.Column('tariff_plan_id', sa.Uuid(), nullable=False),
        sa.Column('contract_id', sa.Uuid(), nullable=True),
        sa.Column('warehouse_id', sa.Uuid(), nullable=True),
        sa.Column('commodity', sa.String(100), nullable=True),
        sa.Column('effective_from', sa.Date(), nullable=False),
        sa.Column('effective_to', sa.Date(), nullable=True),
        sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('created_by_user_id', sa.Uuid(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(
            ['organization_id', 'customer_id'],
            ['customers.organization_id', 'customers.id'],
            ondelete='RESTRICT',
            name='fk_tariff_assignments_org_customer'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'tariff_plan_id'],
            ['tariff_plans.organization_id', 'tariff_plans.id'],
            ondelete='RESTRICT',
            name='fk_tariff_assignments_org_tariff'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'contract_id'],
            ['customer_contracts.organization_id', 'customer_contracts.id'],
            ondelete='SET NULL',
            name='fk_tariff_assignments_org_contract'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'warehouse_id'],
            ['warehouses.organization_id', 'warehouses.id'],
            ondelete='SET NULL',
            name='fk_tariff_assignments_org_warehouse'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'created_by_user_id'],
            ['users.organization_id', 'users.id'],
            ondelete='SET NULL',
            name='fk_tariff_assignments_org_created_by'
        ),
        sa.UniqueConstraint('organization_id', 'id', name='uq_customer_tariff_assignments_org_id'),
        sa.CheckConstraint('effective_to IS NULL OR effective_to >= effective_from', name='chk_tariff_assignments_effective_dates'),
    )
    op.create_index('ix_customer_tariff_assignments_organization_id', 'customer_tariff_assignments', ['organization_id'])
    op.create_index('ix_customer_tariff_assignments_customer_id', 'customer_tariff_assignments', ['customer_id'])
    op.create_index('ix_customer_tariff_assignments_tariff_plan_id', 'customer_tariff_assignments', ['tariff_plan_id'])
    op.create_index('ix_customer_tariff_assignments_contract_id', 'customer_tariff_assignments', ['contract_id'])
    op.create_index(
        'ix_tariff_assignments_lookup',
        'customer_tariff_assignments',
        ['organization_id', 'customer_id', 'is_active', 'effective_from'],
        unique=False
    )


def downgrade() -> None:
    # 6. Drop customer_tariff_assignments
    op.drop_index('ix_tariff_assignments_lookup', table_name='customer_tariff_assignments')
    op.drop_index('ix_customer_tariff_assignments_contract_id', table_name='customer_tariff_assignments')
    op.drop_index('ix_customer_tariff_assignments_tariff_plan_id', table_name='customer_tariff_assignments')
    op.drop_index('ix_customer_tariff_assignments_customer_id', table_name='customer_tariff_assignments')
    op.drop_index('ix_customer_tariff_assignments_organization_id', table_name='customer_tariff_assignments')
    op.drop_table('customer_tariff_assignments')

    # 5. Drop customer_contracts
    op.drop_index('ix_customer_contracts_status', table_name='customer_contracts')
    op.drop_index('ix_customer_contracts_warehouse_id', table_name='customer_contracts')
    op.drop_index('ix_customer_contracts_tariff_plan_id', table_name='customer_contracts')
    op.drop_index('ix_customer_contracts_contract_number', table_name='customer_contracts')
    op.drop_index('ix_customer_contracts_customer_id', table_name='customer_contracts')
    op.drop_index('ix_customer_contracts_organization_id', table_name='customer_contracts')
    op.drop_table('customer_contracts')

    # 4. Drop tariff_rate_items
    op.drop_index('ix_tariff_rate_items_charge_type', table_name='tariff_rate_items')
    op.drop_index('ix_tariff_rate_items_tariff_plan_id', table_name='tariff_rate_items')
    op.drop_index('ix_tariff_rate_items_organization_id', table_name='tariff_rate_items')
    op.drop_table('tariff_rate_items')

    # 3. Drop tariff_plans
    op.drop_index('ix_tariff_plans_org_active', table_name='tariff_plans')
    op.drop_index('ix_tariff_plans_org_default', table_name='tariff_plans')
    op.drop_index('ix_tariff_plans_warehouse_id', table_name='tariff_plans')
    op.drop_index('ix_tariff_plans_commodity', table_name='tariff_plans')
    op.drop_index('ix_tariff_plans_code', table_name='tariff_plans')
    op.drop_index('ix_tariff_plans_organization_id', table_name='tariff_plans')
    op.drop_table('tariff_plans')

    # 2. Drop customer columns
    op.drop_index('ix_customers_pan', table_name='customers')
    op.drop_index('ix_customers_gstin', table_name='customers')
    op.drop_column('customers', 'credit_period_days')
    op.drop_column('customers', 'billing_contact_email')
    op.drop_column('customers', 'billing_contact_phone')
    op.drop_column('customers', 'billing_contact_name')
    op.drop_column('customers', 'billing_address')
    op.drop_column('customers', 'state_code')
    op.drop_column('customers', 'pan')
    op.drop_column('customers', 'gstin')
    op.drop_column('customers', 'trade_name')
    op.drop_column('customers', 'legal_name')

    # 1. Drop organization columns
    op.drop_index('ix_organizations_pan', table_name='organizations')
    op.drop_index('ix_organizations_gstin', table_name='organizations')
    op.drop_column('organizations', 'billing_contact_phone')
    op.drop_column('organizations', 'billing_contact_email')
    op.drop_column('organizations', 'bank_branch')
    op.drop_column('organizations', 'bank_ifsc')
    op.drop_column('organizations', 'bank_account_number')
    op.drop_column('organizations', 'bank_name')
    op.drop_column('organizations', 'billing_address')
    op.drop_column('organizations', 'registered_address')
    op.drop_column('organizations', 'state_code')
    op.drop_column('organizations', 'pan')
    op.drop_column('organizations', 'gstin')
    op.drop_column('organizations', 'trade_name')
    op.drop_column('organizations', 'legal_name')
