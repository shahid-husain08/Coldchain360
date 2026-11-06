"""Phase 3B: Evidence-based composite reporting and dashboard indexes

Revision ID: 009_reporting_indexes
Revises: 008_outward_dispatch_fulfillment
Create Date: 2026-03-02 14:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '009_reporting_indexes'
down_revision: Union[str, None] = '008_outward_dispatch_fulfillment'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. stock_movements composite indexes for throughput and ledger filtering
    op.create_index(
        'ix_stock_movements_org_type_created',
        'stock_movements',
        ['organization_id', 'movement_type', sa.text('created_at DESC')],
        unique=False
    )
    op.create_index(
        'ix_stock_movements_org_created',
        'stock_movements',
        ['organization_id', sa.text('created_at DESC')],
        unique=False
    )

    # 2. goods_receipts composite indexes for approved inward throughput and received date ranges
    op.create_index(
        'ix_goods_receipts_org_status_approved',
        'goods_receipts',
        ['organization_id', 'status', sa.text('approved_at DESC')],
        unique=False
    )
    op.create_index(
        'ix_goods_receipts_org_received_at',
        'goods_receipts',
        ['organization_id', sa.text('received_at DESC')],
        unique=False
    )

    # 3. outward_dispatches composite index for dispatched outward throughput and dispatch history
    op.create_index(
        'ix_outward_dispatches_org_status_dispatched',
        'outward_dispatches',
        ['organization_id', 'status', sa.text('dispatched_at DESC')],
        unique=False
    )

    # 4. inventory_batches composite indexes for batch ageing and customer stock scoping
    op.create_index(
        'ix_inventory_batches_org_status_received',
        'inventory_batches',
        ['organization_id', 'status', 'received_date'],
        unique=False
    )
    op.create_index(
        'ix_inventory_batches_org_customer_status',
        'inventory_batches',
        ['organization_id', 'customer_id', 'status'],
        unique=False
    )

    # 5. storage_slots composite index for slot health and unit capacity rollup
    op.create_index(
        'ix_storage_slots_org_status_unit',
        'storage_slots',
        ['organization_id', 'status', 'capacity_unit'],
        unique=False
    )


def downgrade() -> None:
    op.drop_index('ix_storage_slots_org_status_unit', table_name='storage_slots')
    op.drop_index('ix_inventory_batches_org_customer_status', table_name='inventory_batches')
    op.drop_index('ix_inventory_batches_org_status_received', table_name='inventory_batches')
    op.drop_index('ix_outward_dispatches_org_status_dispatched', table_name='outward_dispatches')
    op.drop_index('ix_goods_receipts_org_received_at', table_name='goods_receipts')
    op.drop_index('ix_goods_receipts_org_status_approved', table_name='goods_receipts')
    op.drop_index('ix_stock_movements_org_created', table_name='stock_movements')
    op.drop_index('ix_stock_movements_org_type_created', table_name='stock_movements')
