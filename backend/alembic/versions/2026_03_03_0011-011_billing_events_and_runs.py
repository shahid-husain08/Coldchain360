"""Phase 4C.2: Billing event foundation, daily storage snapshots, billing runs, charge lines, and customer ledgers

Revision ID: 011_billing_events_and_runs
Revises: 010_commercial_tariffs_contracts
Create Date: 2026-03-03 14:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '011_billing_events_and_runs'
down_revision: Union[str, None] = '010_commercial_tariffs_contracts'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Create table: billable_events
    op.create_table(
        'billable_events',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('customer_id', sa.Uuid(), nullable=False),
        sa.Column('warehouse_id', sa.Uuid(), nullable=True),
        sa.Column('event_type', sa.String(50), nullable=False),
        sa.Column('source_entity_type', sa.String(50), nullable=False),
        sa.Column('source_entity_id', sa.Uuid(), nullable=False),
        sa.Column('source_line_id', sa.Uuid(), nullable=True),
        sa.Column('event_timestamp', sa.DateTime(timezone=True), nullable=False),
        sa.Column('billing_date', sa.Date(), nullable=False),
        sa.Column('quantity', sa.Numeric(12, 2), nullable=False),
        sa.Column('unit', sa.String(20), nullable=False),
        sa.Column('commodity', sa.String(100), nullable=True),
        sa.Column('variety', sa.String(100), nullable=True),
        sa.Column('idempotency_key', sa.String(64), nullable=False),
        sa.Column('status', sa.String(20), server_default='PENDING', nullable=False),
        sa.Column('parent_event_id', sa.Uuid(), nullable=True),
        sa.Column('metadata_json', sa.JSON(), nullable=True),
        sa.Column('created_by_user_id', sa.Uuid(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(
            ['organization_id', 'customer_id'],
            ['customers.organization_id', 'customers.id'],
            ondelete='RESTRICT',
            name='fk_billable_events_org_customer'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'warehouse_id'],
            ['warehouses.organization_id', 'warehouses.id'],
            ondelete='SET NULL',
            name='fk_billable_events_org_warehouse'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'parent_event_id'],
            ['billable_events.organization_id', 'billable_events.id'],
            ondelete='RESTRICT',
            name='fk_billable_events_parent_event'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'created_by_user_id'],
            ['users.organization_id', 'users.id'],
            ondelete='SET NULL',
            name='fk_billable_events_org_user'
        ),
        sa.UniqueConstraint('organization_id', 'idempotency_key', name='uq_billable_events_org_idempotency'),
        sa.UniqueConstraint('organization_id', 'id', name='uq_billable_events_org_id'),
    )
    op.create_index('ix_billable_events_org_id', 'billable_events', ['organization_id'])
    op.create_index('ix_billable_events_customer_id', 'billable_events', ['customer_id'])
    op.create_index('ix_billable_events_warehouse_id', 'billable_events', ['warehouse_id'])
    op.create_index('ix_billable_events_event_type', 'billable_events', ['event_type'])
    op.create_index('ix_billable_events_source_entity_id', 'billable_events', ['source_entity_id'])
    op.create_index('ix_billable_events_billing_date', 'billable_events', ['billing_date'])
    op.create_index('ix_billable_events_status', 'billable_events', ['status'])
    op.create_index(
        'ix_billable_events_lookup',
        'billable_events',
        ['organization_id', 'customer_id', 'status', 'billing_date']
    )

    # 2. Create table: daily_storage_snapshots
    op.create_table(
        'daily_storage_snapshots',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('customer_id', sa.Uuid(), nullable=False),
        sa.Column('warehouse_id', sa.Uuid(), nullable=True),
        sa.Column('batch_id', sa.Uuid(), nullable=False),
        sa.Column('snapshot_date', sa.Date(), nullable=False),
        sa.Column('closing_quantity', sa.Numeric(12, 2), nullable=False),
        sa.Column('unit', sa.String(20), nullable=False),
        sa.Column('commodity', sa.String(100), nullable=False),
        sa.Column('reconciled_from_movements', sa.Boolean(), server_default=sa.text('true'), nullable=False),
        sa.Column('metadata_json', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(
            ['organization_id', 'customer_id'],
            ['customers.organization_id', 'customers.id'],
            ondelete='RESTRICT',
            name='fk_storage_snapshots_org_customer'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'warehouse_id'],
            ['warehouses.organization_id', 'warehouses.id'],
            ondelete='SET NULL',
            name='fk_storage_snapshots_org_warehouse'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'batch_id'],
            ['inventory_batches.organization_id', 'inventory_batches.id'],
            ondelete='RESTRICT',
            name='fk_storage_snapshots_org_batch'
        ),
        sa.UniqueConstraint('organization_id', 'batch_id', 'snapshot_date', name='uq_daily_storage_snapshots_org_batch_date'),
        sa.UniqueConstraint('organization_id', 'id', name='uq_daily_storage_snapshots_org_id'),
        sa.CheckConstraint('closing_quantity >= 0', name='chk_storage_snapshots_qty_non_negative'),
    )
    op.create_index('ix_daily_storage_snapshots_org_id', 'daily_storage_snapshots', ['organization_id'])
    op.create_index('ix_daily_storage_snapshots_customer_id', 'daily_storage_snapshots', ['customer_id'])
    op.create_index('ix_daily_storage_snapshots_batch_id', 'daily_storage_snapshots', ['batch_id'])
    op.create_index('ix_daily_storage_snapshots_date', 'daily_storage_snapshots', ['snapshot_date'])
    op.create_index(
        'ix_storage_snapshots_lookup',
        'daily_storage_snapshots',
        ['organization_id', 'customer_id', 'snapshot_date']
    )

    # 3. Create table: billing_runs
    op.create_table(
        'billing_runs',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('run_number', sa.String(50), nullable=False),
        sa.Column('customer_id', sa.Uuid(), nullable=False),
        sa.Column('contract_id', sa.Uuid(), nullable=True),
        sa.Column('period_start', sa.Date(), nullable=False),
        sa.Column('period_end', sa.Date(), nullable=False),
        sa.Column('status', sa.String(20), server_default='DRAFT', nullable=False),
        sa.Column('calculation_version', sa.Integer(), server_default='1', nullable=False),
        sa.Column('subtotal', sa.Numeric(12, 2), server_default='0.00', nullable=False),
        sa.Column('tax_amount', sa.Numeric(12, 2), server_default='0.00', nullable=False),
        sa.Column('total_amount', sa.Numeric(12, 2), server_default='0.00', nullable=False),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('calculated_by_user_id', sa.Uuid(), nullable=True),
        sa.Column('calculated_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('finalized_by_user_id', sa.Uuid(), nullable=True),
        sa.Column('finalized_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(
            ['organization_id', 'customer_id'],
            ['customers.organization_id', 'customers.id'],
            ondelete='RESTRICT',
            name='fk_billing_runs_org_customer'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'contract_id'],
            ['customer_contracts.organization_id', 'customer_contracts.id'],
            ondelete='SET NULL',
            name='fk_billing_runs_org_contract'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'calculated_by_user_id'],
            ['users.organization_id', 'users.id'],
            ondelete='SET NULL',
            name='fk_billing_runs_org_calc_user'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'finalized_by_user_id'],
            ['users.organization_id', 'users.id'],
            ondelete='SET NULL',
            name='fk_billing_runs_org_fin_user'
        ),
        sa.UniqueConstraint('organization_id', 'run_number', name='uq_billing_runs_org_run_number'),
        sa.UniqueConstraint('organization_id', 'id', name='uq_billing_runs_org_id'),
        sa.CheckConstraint('period_end >= period_start', name='chk_billing_runs_dates'),
        sa.CheckConstraint('calculation_version >= 1', name='chk_billing_runs_version_positive'),
    )
    op.create_index('ix_billing_runs_org_id', 'billing_runs', ['organization_id'])
    op.create_index('ix_billing_runs_customer_id', 'billing_runs', ['customer_id'])
    op.create_index('ix_billing_runs_run_number', 'billing_runs', ['run_number'])
    op.create_index('ix_billing_runs_status', 'billing_runs', ['status'])
    op.create_index(
        'ix_billing_runs_lookup',
        'billing_runs',
        ['organization_id', 'customer_id', 'status', 'period_start', 'period_end']
    )

    # 4. Create table: billing_charge_lines
    op.create_table(
        'billing_charge_lines',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('billing_run_id', sa.Uuid(), nullable=False),
        sa.Column('billable_event_id', sa.Uuid(), nullable=True),
        sa.Column('batch_id', sa.Uuid(), nullable=True),
        sa.Column('charge_type', sa.String(50), nullable=False),
        sa.Column('status', sa.String(20), server_default='DRAFT', nullable=False),
        sa.Column('description', sa.String(255), nullable=False),
        sa.Column('commodity', sa.String(100), nullable=True),
        sa.Column('batch_number', sa.String(50), nullable=True),
        sa.Column('quantity', sa.Numeric(12, 2), nullable=False),
        sa.Column('unit', sa.String(20), nullable=False),
        sa.Column('days_billed', sa.Integer(), server_default='0', nullable=False),
        sa.Column('unit_rate', sa.Numeric(12, 4), nullable=False),
        sa.Column('rate_basis', sa.String(20), nullable=False),
        sa.Column('subtotal', sa.Numeric(12, 2), nullable=False),
        sa.Column('tax_category', sa.String(30), server_default='PENDING_CLASSIFICATION', nullable=False),
        sa.Column('tax_rate', sa.Numeric(5, 2), nullable=True),
        sa.Column('tax_amount', sa.Numeric(12, 2), server_default='0.00', nullable=False),
        sa.Column('total_amount', sa.Numeric(12, 2), nullable=False),
        sa.Column('tariff_rate_item_id', sa.Uuid(), nullable=True),
        sa.Column('rate_snapshot', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(
            ['organization_id', 'billing_run_id'],
            ['billing_runs.organization_id', 'billing_runs.id'],
            ondelete='CASCADE',
            name='fk_charge_lines_org_run'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'billable_event_id'],
            ['billable_events.organization_id', 'billable_events.id'],
            ondelete='SET NULL',
            name='fk_charge_lines_org_event'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'batch_id'],
            ['inventory_batches.organization_id', 'inventory_batches.id'],
            ondelete='SET NULL',
            name='fk_charge_lines_org_batch'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'tariff_rate_item_id'],
            ['tariff_rate_items.organization_id', 'tariff_rate_items.id'],
            ondelete='SET NULL',
            name='fk_charge_lines_org_rate_item'
        ),
        sa.UniqueConstraint('organization_id', 'id', name='uq_billing_charge_lines_org_id'),
        sa.CheckConstraint('unit_rate >= 0', name='chk_charge_lines_rate_non_negative'),
        sa.CheckConstraint('days_billed >= 0', name='chk_charge_lines_days_non_negative'),
    )
    op.create_index('ix_billing_charge_lines_org_id', 'billing_charge_lines', ['organization_id'])
    op.create_index('ix_billing_charge_lines_billing_run_id', 'billing_charge_lines', ['billing_run_id'])
    op.create_index('ix_billing_charge_lines_charge_type', 'billing_charge_lines', ['charge_type'])
    op.create_index('ix_billing_charge_lines_status', 'billing_charge_lines', ['status'])
    op.create_index(
        'ix_charge_lines_run',
        'billing_charge_lines',
        ['organization_id', 'billing_run_id']
    )

    # 5. Create table: customer_ledger_entries
    op.create_table(
        'customer_ledger_entries',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('customer_id', sa.Uuid(), nullable=False),
        sa.Column('entry_date', sa.Date(), nullable=False),
        sa.Column('entry_type', sa.String(10), nullable=False),
        sa.Column('reference_type', sa.String(50), nullable=False),
        sa.Column('reference_id', sa.Uuid(), nullable=True),
        sa.Column('amount', sa.Numeric(12, 2), nullable=False),
        sa.Column('running_balance', sa.Numeric(12, 2), nullable=False),
        sa.Column('description', sa.String(255), nullable=False),
        sa.Column('created_by_user_id', sa.Uuid(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(
            ['organization_id', 'customer_id'],
            ['customers.organization_id', 'customers.id'],
            ondelete='RESTRICT',
            name='fk_ledger_entries_org_customer'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'created_by_user_id'],
            ['users.organization_id', 'users.id'],
            ondelete='SET NULL',
            name='fk_ledger_entries_org_user'
        ),
        sa.UniqueConstraint('organization_id', 'id', name='uq_customer_ledger_entries_org_id'),
        sa.CheckConstraint('amount > 0', name='chk_ledger_amount_positive'),
    )
    op.create_index('ix_customer_ledger_entries_org_id', 'customer_ledger_entries', ['organization_id'])
    op.create_index('ix_customer_ledger_entries_customer_id', 'customer_ledger_entries', ['customer_id'])
    op.create_index('ix_customer_ledger_entries_entry_date', 'customer_ledger_entries', ['entry_date'])
    op.create_index('ix_customer_ledger_entries_entry_type', 'customer_ledger_entries', ['entry_type'])
    op.create_index(
        'ix_customer_ledger_lookup',
        'customer_ledger_entries',
        ['organization_id', 'customer_id', 'entry_date', 'created_at']
    )


def downgrade() -> None:
    op.drop_table('customer_ledger_entries')
    op.drop_table('billing_charge_lines')
    op.drop_table('billing_runs')
    op.drop_table('daily_storage_snapshots')
    op.drop_table('billable_events')
