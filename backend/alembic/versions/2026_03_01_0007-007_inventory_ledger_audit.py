"""Inventory batch status audit logs and physical stock counts reconciliation

Revision ID: 007_inventory_ledger_audit
Revises: 006_goods_receipt_inward
Create Date: 2026-03-01 23:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '007_inventory_ledger_audit'
down_revision: Union[str, None] = '006_goods_receipt_inward'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 0. Ensure stock_movements has composite unique constraint (organization_id, id) for tenant isolation
    op.create_unique_constraint('uq_stock_movements_org_id', 'stock_movements', ['organization_id', 'id'])

    # 1. Create inventory_batch_status_logs table
    op.create_table(
        'inventory_batch_status_logs',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('batch_id', sa.Uuid(), nullable=False),
        sa.Column('from_status', sa.String(length=50), nullable=False),
        sa.Column('to_status', sa.String(length=50), nullable=False),
        sa.Column('reason', sa.Text(), nullable=False),
        sa.Column('changed_by_user_id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ['organization_id'],
            ['organizations.id'],
            name='fk_batch_status_logs_org_id_organizations',
            ondelete='CASCADE'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'batch_id'],
            ['inventory_batches.organization_id', 'inventory_batches.id'],
            name='fk_batch_status_logs_org_batch',
            ondelete='RESTRICT'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'changed_by_user_id'],
            ['users.organization_id', 'users.id'],
            name='fk_batch_status_logs_org_user',
            ondelete='RESTRICT'
        ),
        sa.UniqueConstraint('organization_id', 'id', name='uq_batch_status_logs_org_id')
    )
    op.create_index('ix_batch_status_logs_batch_id', 'inventory_batch_status_logs', ['batch_id'], unique=False)
    op.create_index('ix_batch_status_logs_org_id', 'inventory_batch_status_logs', ['organization_id'], unique=False)
    op.create_index('ix_batch_status_logs_created_at', 'inventory_batch_status_logs', ['created_at'], unique=False)

    # 2. Create physical_stock_counts table
    op.create_table(
        'physical_stock_counts',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('count_number', sa.String(length=50), nullable=False),
        sa.Column('warehouse_id', sa.Uuid(), nullable=False),
        sa.Column('storage_slot_id', sa.Uuid(), nullable=False),
        sa.Column('batch_id', sa.Uuid(), nullable=False),
        sa.Column('expected_quantity', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('counted_quantity', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('variance_quantity', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('unit', sa.String(length=50), nullable=False),
        sa.Column('status', sa.String(length=50), server_default='DRAFT', nullable=False),
        sa.Column('discrepancy_reason', sa.Text(), nullable=True),
        sa.Column('counted_by_user_id', sa.Uuid(), nullable=False),
        sa.Column('counted_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('approved_by_user_id', sa.Uuid(), nullable=True),
        sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('posted_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('stock_movement_id', sa.Uuid(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ['organization_id'],
            ['organizations.id'],
            name='fk_physical_counts_org_id_organizations',
            ondelete='CASCADE'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'warehouse_id'],
            ['warehouses.organization_id', 'warehouses.id'],
            name='fk_physical_counts_org_wh',
            ondelete='RESTRICT'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'storage_slot_id'],
            ['storage_slots.organization_id', 'storage_slots.id'],
            name='fk_physical_counts_org_slot',
            ondelete='RESTRICT'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'batch_id'],
            ['inventory_batches.organization_id', 'inventory_batches.id'],
            name='fk_physical_counts_org_batch',
            ondelete='RESTRICT'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'counted_by_user_id'],
            ['users.organization_id', 'users.id'],
            name='fk_physical_counts_org_counter',
            ondelete='RESTRICT'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'approved_by_user_id'],
            ['users.organization_id', 'users.id'],
            name='fk_physical_counts_org_approver',
            ondelete='RESTRICT'
        ),
        sa.ForeignKeyConstraint(
            ['stock_movement_id'],
            ['stock_movements.id'],
            name='fk_physical_counts_movement',
            ondelete='RESTRICT'
        ),
        sa.UniqueConstraint('organization_id', 'id', name='uq_physical_stock_counts_org_id'),
        sa.UniqueConstraint('organization_id', 'count_number', name='uq_physical_stock_counts_org_num')
    )
    op.create_index('ix_physical_counts_org_id', 'physical_stock_counts', ['organization_id'], unique=False)
    op.create_index('ix_physical_counts_warehouse_id', 'physical_stock_counts', ['warehouse_id'], unique=False)
    op.create_index('ix_physical_counts_storage_slot_id', 'physical_stock_counts', ['storage_slot_id'], unique=False)
    op.create_index('ix_physical_counts_batch_id', 'physical_stock_counts', ['batch_id'], unique=False)
    op.create_index('ix_physical_counts_status', 'physical_stock_counts', ['status'], unique=False)

    # Partial unique index to enforce only one active count per batch and slot within an organization
    op.create_index(
        'uq_active_count_slot_batch',
        'physical_stock_counts',
        ['organization_id', 'storage_slot_id', 'batch_id'],
        unique=True,
        postgresql_where=sa.text("status IN ('DRAFT', 'SUBMITTED')"),
        sqlite_where=sa.text("status IN ('DRAFT', 'SUBMITTED')")
    )


def downgrade() -> None:
    op.drop_index('uq_active_count_slot_batch', table_name='physical_stock_counts')
    op.drop_index('ix_physical_counts_status', table_name='physical_stock_counts')
    op.drop_index('ix_physical_counts_batch_id', table_name='physical_stock_counts')
    op.drop_index('ix_physical_counts_storage_slot_id', table_name='physical_stock_counts')
    op.drop_index('ix_physical_counts_warehouse_id', table_name='physical_stock_counts')
    op.drop_index('ix_physical_counts_org_id', table_name='physical_stock_counts')
    op.drop_table('physical_stock_counts')

    op.drop_index('ix_batch_status_logs_created_at', table_name='inventory_batch_status_logs')
    op.drop_index('ix_batch_status_logs_org_id', table_name='inventory_batch_status_logs')
    op.drop_index('ix_batch_status_logs_batch_id', table_name='inventory_batch_status_logs')
    op.drop_table('inventory_batch_status_logs')

    op.drop_constraint('uq_stock_movements_org_id', 'stock_movements', type_='unique')
