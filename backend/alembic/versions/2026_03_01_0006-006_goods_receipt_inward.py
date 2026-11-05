"""Goods Receiving Note (GRN), inward physical stock receipt, and booking fulfillment

Revision ID: 006_goods_receipt_inward
Revises: 005_booking_allocations
Create Date: 2026-03-01 22:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '006_goods_receipt_inward'
down_revision: Union[str, None] = '005_booking_allocations'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Booking allocations: unique (org_id, id) for composite FKs, and received_quantity tracking
    op.create_unique_constraint('uq_booking_allocations_org_id', 'booking_allocations', ['organization_id', 'id'])
    op.add_column(
        'booking_allocations',
        sa.Column('received_quantity', sa.Numeric(precision=12, scale=2), server_default='0.00', nullable=False)
    )
    op.create_check_constraint(
        'ck_booking_allocations_received_quantity_positive',
        'booking_allocations',
        'received_quantity >= 0'
    )

    # 2. Bookings: received_quantity tracking
    op.add_column(
        'bookings',
        sa.Column('received_quantity', sa.Numeric(precision=12, scale=2), server_default='0.00', nullable=False)
    )
    op.create_check_constraint(
        'ck_bookings_received_quantity_positive',
        'bookings',
        'received_quantity >= 0'
    )

    # 3. Goods receipts: warehouse_id, driver_name, weight_unit, notes, approval metadata
    op.add_column('goods_receipts', sa.Column('warehouse_id', sa.Uuid(), nullable=True))
    op.add_column('goods_receipts', sa.Column('driver_name', sa.String(length=100), nullable=True))
    op.add_column('goods_receipts', sa.Column('weight_unit', sa.String(length=20), server_default='KG', nullable=False))
    op.add_column('goods_receipts', sa.Column('notes', sa.Text(), nullable=True))
    op.add_column('goods_receipts', sa.Column('approved_by_user_id', sa.Uuid(), nullable=True))
    op.add_column('goods_receipts', sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True))

    # Safe backfill of warehouse_id from linked bookings
    op.execute("""
        UPDATE goods_receipts gr
        SET warehouse_id = b.warehouse_id
        FROM bookings b
        WHERE gr.booking_id = b.id AND gr.warehouse_id IS NULL AND b.warehouse_id IS NOT NULL;
    """)

    # Composite foreign keys on goods_receipts
    op.create_foreign_key(
        'fk_goods_receipts_org_warehouse', 'goods_receipts', 'warehouses',
        ['organization_id', 'warehouse_id'], ['organization_id', 'id'],
        ondelete='RESTRICT'
    )
    op.create_foreign_key(
        'fk_goods_receipts_org_approver', 'goods_receipts', 'users',
        ['organization_id', 'approved_by_user_id'], ['organization_id', 'id'],
        ondelete='RESTRICT'
    )
    op.create_index('ix_goods_receipts_warehouse_id', 'goods_receipts', ['warehouse_id'], unique=False)
    op.create_index('ix_goods_receipts_approved_by_user_id', 'goods_receipts', ['approved_by_user_id'], unique=False)

    # 4. Goods receipt lines: organization_id, storage_slot_id, booking_allocation_id, remarks
    op.add_column('goods_receipt_lines', sa.Column('organization_id', sa.Uuid(), nullable=True))
    op.add_column('goods_receipt_lines', sa.Column('storage_slot_id', sa.Uuid(), nullable=True))
    op.add_column('goods_receipt_lines', sa.Column('booking_allocation_id', sa.Uuid(), nullable=True))
    op.add_column('goods_receipt_lines', sa.Column('remarks', sa.Text(), nullable=True))

    # Safe backfill of organization_id from parent goods_receipts
    op.execute("""
        UPDATE goods_receipt_lines grl
        SET organization_id = gr.organization_id
        FROM goods_receipts gr
        WHERE grl.goods_receipt_id = gr.id AND grl.organization_id IS NULL;
    """)
    op.alter_column('goods_receipt_lines', 'organization_id', nullable=False)

    # Drop old single-column FK and apply composite tenant FKs
    op.drop_constraint('fk_goods_receipt_lines_goods_receipt_id_goods_receipts', 'goods_receipt_lines', type_='foreignkey')
    op.create_foreign_key(
        'fk_goods_receipt_lines_org_receipt', 'goods_receipt_lines', 'goods_receipts',
        ['organization_id', 'goods_receipt_id'], ['organization_id', 'id'],
        ondelete='CASCADE'
    )
    op.create_foreign_key(
        'fk_goods_receipt_lines_org_slot', 'goods_receipt_lines', 'storage_slots',
        ['organization_id', 'storage_slot_id'], ['organization_id', 'id'],
        ondelete='RESTRICT'
    )
    op.create_foreign_key(
        'fk_goods_receipt_lines_org_allocation', 'goods_receipt_lines', 'booking_allocations',
        ['organization_id', 'booking_allocation_id'], ['organization_id', 'id'],
        ondelete='RESTRICT'
    )
    op.create_unique_constraint('uq_goods_receipt_lines_org_id', 'goods_receipt_lines', ['organization_id', 'id'])
    op.create_index('ix_goods_receipt_lines_organization_id', 'goods_receipt_lines', ['organization_id'], unique=False)
    op.create_index('ix_goods_receipt_lines_storage_slot_id', 'goods_receipt_lines', ['storage_slot_id'], unique=False)
    op.create_index('ix_goods_receipt_lines_booking_allocation_id', 'goods_receipt_lines', ['booking_allocation_id'], unique=False)


def downgrade() -> None:
    # 4. Revert goods_receipt_lines changes
    op.drop_index('ix_goods_receipt_lines_booking_allocation_id', table_name='goods_receipt_lines')
    op.drop_index('ix_goods_receipt_lines_storage_slot_id', table_name='goods_receipt_lines')
    op.drop_index('ix_goods_receipt_lines_organization_id', table_name='goods_receipt_lines')
    op.drop_constraint('uq_goods_receipt_lines_org_id', 'goods_receipt_lines', type_='unique')
    op.drop_constraint('fk_goods_receipt_lines_org_allocation', 'goods_receipt_lines', type_='foreignkey')
    op.drop_constraint('fk_goods_receipt_lines_org_slot', 'goods_receipt_lines', type_='foreignkey')
    op.drop_constraint('fk_goods_receipt_lines_org_receipt', 'goods_receipt_lines', type_='foreignkey')
    op.create_foreign_key(
        'fk_goods_receipt_lines_goods_receipt_id_goods_receipts', 'goods_receipt_lines', 'goods_receipts',
        ['goods_receipt_id'], ['id'],
        ondelete='CASCADE'
    )
    op.drop_column('goods_receipt_lines', 'remarks')
    op.drop_column('goods_receipt_lines', 'booking_allocation_id')
    op.drop_column('goods_receipt_lines', 'storage_slot_id')
    op.drop_column('goods_receipt_lines', 'organization_id')

    # 3. Revert goods_receipts changes
    op.drop_index('ix_goods_receipts_approved_by_user_id', table_name='goods_receipts')
    op.drop_index('ix_goods_receipts_warehouse_id', table_name='goods_receipts')
    op.drop_constraint('fk_goods_receipts_org_approver', 'goods_receipts', type_='foreignkey')
    op.drop_constraint('fk_goods_receipts_org_warehouse', 'goods_receipts', type_='foreignkey')
    op.drop_column('goods_receipts', 'approved_at')
    op.drop_column('goods_receipts', 'approved_by_user_id')
    op.drop_column('goods_receipts', 'notes')
    op.drop_column('goods_receipts', 'weight_unit')
    op.drop_column('goods_receipts', 'driver_name')
    op.drop_column('goods_receipts', 'warehouse_id')

    # 2. Revert bookings changes
    op.drop_constraint('ck_bookings_received_quantity_positive', 'bookings', type_='check')
    op.drop_column('bookings', 'received_quantity')

    # 1. Revert booking_allocations changes
    op.drop_constraint('ck_booking_allocations_received_quantity_positive', 'booking_allocations', type_='check')
    op.drop_column('booking_allocations', 'received_quantity')
    op.drop_constraint('uq_booking_allocations_org_id', 'booking_allocations', type_='unique')
