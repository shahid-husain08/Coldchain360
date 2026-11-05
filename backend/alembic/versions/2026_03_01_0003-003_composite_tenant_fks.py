"""Enforce composite tenant foreign keys to prevent cross-tenant data corruption

Revision ID: 003_composite_tenant_fks
Revises: 002_add_refresh_sessions
Create Date: 2026-03-01 18:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '003_composite_tenant_fks'
down_revision: Union[str, None] = '002_add_refresh_sessions'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Add composite UNIQUE (organization_id, id) constraints on all parent tables
    op.create_unique_constraint('uq_users_org_id', 'users', ['organization_id', 'id'])
    op.create_unique_constraint('uq_warehouses_org_id', 'warehouses', ['organization_id', 'id'])
    op.create_unique_constraint('uq_chambers_org_id', 'chambers', ['organization_id', 'id'])
    op.create_unique_constraint('uq_floors_org_id', 'floors', ['organization_id', 'id'])
    op.create_unique_constraint('uq_storage_slots_org_id', 'storage_slots', ['organization_id', 'id'])
    op.create_unique_constraint('uq_customers_org_id', 'customers', ['organization_id', 'id'])
    op.create_unique_constraint('uq_bookings_org_id', 'bookings', ['organization_id', 'id'])
    op.create_unique_constraint('uq_goods_receipts_org_id', 'goods_receipts', ['organization_id', 'id'])
    op.create_unique_constraint('uq_inventory_batches_org_id', 'inventory_batches', ['organization_id', 'id'])

    # 2. Drop single-column foreign key constraints that permitted cross-tenant references
    op.drop_constraint('fk_chambers_warehouse_id_warehouses', 'chambers', type_='foreignkey')
    op.drop_constraint('fk_floors_chamber_id_chambers', 'floors', type_='foreignkey')
    op.drop_constraint('fk_storage_slots_floor_id_floors', 'storage_slots', type_='foreignkey')
    op.drop_constraint('fk_bookings_customer_id_customers', 'bookings', type_='foreignkey')
    op.drop_constraint('fk_bookings_preferred_slot_id_storage_slots', 'bookings', type_='foreignkey')
    op.drop_constraint('fk_goods_receipts_customer_id_customers', 'goods_receipts', type_='foreignkey')
    op.drop_constraint('fk_goods_receipts_booking_id_bookings', 'goods_receipts', type_='foreignkey')
    op.drop_constraint('fk_goods_receipts_created_by_user_id_users', 'goods_receipts', type_='foreignkey')
    op.drop_constraint('fk_inventory_batches_customer_id_customers', 'inventory_batches', type_='foreignkey')
    op.drop_constraint('fk_inventory_batches_goods_receipt_id_goods_receipts', 'inventory_batches', type_='foreignkey')
    op.drop_constraint('fk_batch_locations_batch_id_inventory_batches', 'batch_locations', type_='foreignkey')
    op.drop_constraint('fk_batch_locations_storage_slot_id_storage_slots', 'batch_locations', type_='foreignkey')
    op.drop_constraint('fk_stock_movements_batch_id_inventory_batches', 'stock_movements', type_='foreignkey')
    op.drop_constraint('fk_stock_movements_source_slot_id_storage_slots', 'stock_movements', type_='foreignkey')
    op.drop_constraint('fk_stock_movements_destination_slot_id_storage_slots', 'stock_movements', type_='foreignkey')
    op.drop_constraint('fk_stock_movements_performed_by_user_id_users', 'stock_movements', type_='foreignkey')
    op.drop_constraint('fk_refresh_sessions_user_id_users', 'refresh_sessions', type_='foreignkey')

    # 3. Add composite foreign key constraints linking (organization_id, parent_id) -> parent(organization_id, id)
    op.create_foreign_key(
        'fk_chambers_org_warehouse', 'chambers', 'warehouses',
        ['organization_id', 'warehouse_id'], ['organization_id', 'id'],
        ondelete='RESTRICT'
    )
    op.create_foreign_key(
        'fk_floors_org_chamber', 'floors', 'chambers',
        ['organization_id', 'chamber_id'], ['organization_id', 'id'],
        ondelete='RESTRICT'
    )
    op.create_foreign_key(
        'fk_storage_slots_org_floor', 'storage_slots', 'floors',
        ['organization_id', 'floor_id'], ['organization_id', 'id'],
        ondelete='RESTRICT'
    )
    op.create_foreign_key(
        'fk_bookings_org_customer', 'bookings', 'customers',
        ['organization_id', 'customer_id'], ['organization_id', 'id'],
        ondelete='RESTRICT'
    )
    op.create_foreign_key(
        'fk_bookings_org_slot', 'bookings', 'storage_slots',
        ['organization_id', 'preferred_slot_id'], ['organization_id', 'id'],
        ondelete='SET NULL'
    )
    op.create_foreign_key(
        'fk_goods_receipts_org_customer', 'goods_receipts', 'customers',
        ['organization_id', 'customer_id'], ['organization_id', 'id'],
        ondelete='RESTRICT'
    )
    op.create_foreign_key(
        'fk_goods_receipts_org_booking', 'goods_receipts', 'bookings',
        ['organization_id', 'booking_id'], ['organization_id', 'id'],
        ondelete='SET NULL'
    )
    op.create_foreign_key(
        'fk_goods_receipts_org_user', 'goods_receipts', 'users',
        ['organization_id', 'created_by_user_id'], ['organization_id', 'id'],
        ondelete='RESTRICT'
    )
    op.create_foreign_key(
        'fk_inventory_batches_org_customer', 'inventory_batches', 'customers',
        ['organization_id', 'customer_id'], ['organization_id', 'id'],
        ondelete='RESTRICT'
    )
    op.create_foreign_key(
        'fk_inventory_batches_org_receipt', 'inventory_batches', 'goods_receipts',
        ['organization_id', 'goods_receipt_id'], ['organization_id', 'id'],
        ondelete='RESTRICT'
    )
    op.create_foreign_key(
        'fk_batch_locations_org_batch', 'batch_locations', 'inventory_batches',
        ['organization_id', 'batch_id'], ['organization_id', 'id'],
        ondelete='RESTRICT'
    )
    op.create_foreign_key(
        'fk_batch_locations_org_slot', 'batch_locations', 'storage_slots',
        ['organization_id', 'storage_slot_id'], ['organization_id', 'id'],
        ondelete='RESTRICT'
    )
    op.create_foreign_key(
        'fk_stock_movements_org_batch', 'stock_movements', 'inventory_batches',
        ['organization_id', 'batch_id'], ['organization_id', 'id'],
        ondelete='RESTRICT'
    )
    op.create_foreign_key(
        'fk_stock_movements_org_source_slot', 'stock_movements', 'storage_slots',
        ['organization_id', 'source_slot_id'], ['organization_id', 'id'],
        ondelete='RESTRICT'
    )
    op.create_foreign_key(
        'fk_stock_movements_org_dest_slot', 'stock_movements', 'storage_slots',
        ['organization_id', 'destination_slot_id'], ['organization_id', 'id'],
        ondelete='RESTRICT'
    )
    op.create_foreign_key(
        'fk_stock_movements_org_user', 'stock_movements', 'users',
        ['organization_id', 'performed_by_user_id'], ['organization_id', 'id'],
        ondelete='RESTRICT'
    )
    op.create_foreign_key(
        'fk_refresh_sessions_org_user', 'refresh_sessions', 'users',
        ['organization_id', 'user_id'], ['organization_id', 'id'],
        ondelete='CASCADE'
    )


def downgrade() -> None:
    # 1. Drop composite foreign keys
    op.drop_constraint('fk_refresh_sessions_org_user', 'refresh_sessions', type_='foreignkey')
    op.drop_constraint('fk_stock_movements_org_user', 'stock_movements', type_='foreignkey')
    op.drop_constraint('fk_stock_movements_org_dest_slot', 'stock_movements', type_='foreignkey')
    op.drop_constraint('fk_stock_movements_org_source_slot', 'stock_movements', type_='foreignkey')
    op.drop_constraint('fk_stock_movements_org_batch', 'stock_movements', type_='foreignkey')
    op.drop_constraint('fk_batch_locations_org_slot', 'batch_locations', type_='foreignkey')
    op.drop_constraint('fk_batch_locations_org_batch', 'batch_locations', type_='foreignkey')
    op.drop_constraint('fk_inventory_batches_org_receipt', 'inventory_batches', type_='foreignkey')
    op.drop_constraint('fk_inventory_batches_org_customer', 'inventory_batches', type_='foreignkey')
    op.drop_constraint('fk_goods_receipts_org_user', 'goods_receipts', type_='foreignkey')
    op.drop_constraint('fk_goods_receipts_org_booking', 'goods_receipts', type_='foreignkey')
    op.drop_constraint('fk_goods_receipts_org_customer', 'goods_receipts', type_='foreignkey')
    op.drop_constraint('fk_bookings_org_slot', 'bookings', type_='foreignkey')
    op.drop_constraint('fk_bookings_org_customer', 'bookings', type_='foreignkey')
    op.drop_constraint('fk_storage_slots_org_floor', 'storage_slots', type_='foreignkey')
    op.drop_constraint('fk_floors_org_chamber', 'floors', type_='foreignkey')
    op.drop_constraint('fk_chambers_org_warehouse', 'chambers', type_='foreignkey')

    # 2. Re-create single-column foreign keys
    op.create_foreign_key('fk_refresh_sessions_user_id_users', 'refresh_sessions', 'users', ['user_id'], ['id'], ondelete='CASCADE')
    op.create_foreign_key('fk_stock_movements_performed_by_user_id_users', 'stock_movements', 'users', ['performed_by_user_id'], ['id'], ondelete='RESTRICT')
    op.create_foreign_key('fk_stock_movements_destination_slot_id_storage_slots', 'stock_movements', 'storage_slots', ['destination_slot_id'], ['id'], ondelete='RESTRICT')
    op.create_foreign_key('fk_stock_movements_source_slot_id_storage_slots', 'stock_movements', 'storage_slots', ['source_slot_id'], ['id'], ondelete='RESTRICT')
    op.create_foreign_key('fk_stock_movements_batch_id_inventory_batches', 'stock_movements', 'inventory_batches', ['batch_id'], ['id'], ondelete='RESTRICT')
    op.create_foreign_key('fk_batch_locations_storage_slot_id_storage_slots', 'batch_locations', 'storage_slots', ['storage_slot_id'], ['id'], ondelete='RESTRICT')
    op.create_foreign_key('fk_batch_locations_batch_id_inventory_batches', 'batch_locations', 'inventory_batches', ['batch_id'], ['id'], ondelete='RESTRICT')
    op.create_foreign_key('fk_inventory_batches_goods_receipt_id_goods_receipts', 'inventory_batches', 'goods_receipts', ['goods_receipt_id'], ['id'], ondelete='RESTRICT')
    op.create_foreign_key('fk_inventory_batches_customer_id_customers', 'inventory_batches', 'customers', ['customer_id'], ['id'], ondelete='RESTRICT')
    op.create_foreign_key('fk_goods_receipts_created_by_user_id_users', 'goods_receipts', 'users', ['created_by_user_id'], ['id'], ondelete='RESTRICT')
    op.create_foreign_key('fk_goods_receipts_booking_id_bookings', 'goods_receipts', 'bookings', ['booking_id'], ['id'], ondelete='SET NULL')
    op.create_foreign_key('fk_goods_receipts_customer_id_customers', 'goods_receipts', 'customers', ['customer_id'], ['id'], ondelete='RESTRICT')
    op.create_foreign_key('fk_bookings_preferred_slot_id_storage_slots', 'bookings', 'storage_slots', ['preferred_slot_id'], ['id'], ondelete='SET NULL')
    op.create_foreign_key('fk_bookings_customer_id_customers', 'bookings', 'customers', ['customer_id'], ['id'], ondelete='RESTRICT')
    op.create_foreign_key('fk_storage_slots_floor_id_floors', 'storage_slots', 'floors', ['floor_id'], ['id'], ondelete='RESTRICT')
    op.create_foreign_key('fk_floors_chamber_id_chambers', 'floors', 'chambers', ['chamber_id'], ['id'], ondelete='RESTRICT')
    op.create_foreign_key('fk_chambers_warehouse_id_warehouses', 'chambers', 'warehouses', ['warehouse_id'], ['id'], ondelete='RESTRICT')

    # 3. Drop composite unique constraints
    op.drop_constraint('uq_inventory_batches_org_id', 'inventory_batches', type_='unique')
    op.drop_constraint('uq_goods_receipts_org_id', 'goods_receipts', type_='unique')
    op.drop_constraint('uq_bookings_org_id', 'bookings', type_='unique')
    op.drop_constraint('uq_customers_org_id', 'customers', type_='unique')
    op.drop_constraint('uq_storage_slots_org_id', 'storage_slots', type_='unique')
    op.drop_constraint('uq_floors_org_id', 'floors', type_='unique')
    op.drop_constraint('uq_chambers_org_id', 'chambers', type_='unique')
    op.drop_constraint('uq_warehouses_org_id', 'warehouses', type_='unique')
    op.drop_constraint('uq_users_org_id', 'users', type_='unique')
