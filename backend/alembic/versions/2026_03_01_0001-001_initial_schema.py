"""Initial database schema for ColdChain360

Revision ID: 001_initial_schema
Revises: 
Create Date: 2026-03-01 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '001_initial_schema'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Organizations
    op.create_table(
        'organizations',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('code', sa.String(length=50), nullable=False),
        sa.Column('status', sa.String(length=50), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_organizations'))
    )
    op.create_index(op.f('ix_organizations_code'), 'organizations', ['code'], unique=True)

    # 2. Users
    op.create_table(
        'users',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('email', sa.String(length=255), nullable=False),
        sa.Column('password_hash', sa.String(length=255), nullable=False),
        sa.Column('full_name', sa.String(length=255), nullable=False),
        sa.Column('role', sa.String(length=50), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_users_organization_id_organizations'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_users')),
        sa.UniqueConstraint('organization_id', 'email', name='uq_users_organization_email')
    )
    op.create_index(op.f('ix_users_email'), 'users', ['email'], unique=False)
    op.create_index(op.f('ix_users_organization_id'), 'users', ['organization_id'], unique=False)

    # 3. Warehouses
    op.create_table(
        'warehouses',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('code', sa.String(length=50), nullable=False),
        sa.Column('address', sa.Text(), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_warehouses_organization_id_organizations'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_warehouses')),
        sa.UniqueConstraint('organization_id', 'code', name='uq_warehouses_org_code')
    )
    op.create_index(op.f('ix_warehouses_organization_id'), 'warehouses', ['organization_id'], unique=False)

    # 4. Chambers
    op.create_table(
        'chambers',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('warehouse_id', sa.Uuid(), nullable=False),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('code', sa.String(length=50), nullable=False),
        sa.Column('capacity', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('capacity_unit', sa.String(length=50), nullable=False),
        sa.Column('status', sa.String(length=50), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint('capacity >= 0', name='ck_chambers_capacity_positive'),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_chambers_organization_id_organizations'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['warehouse_id'], ['warehouses.id'], name=op.f('fk_chambers_warehouse_id_warehouses'), ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_chambers')),
        sa.UniqueConstraint('warehouse_id', 'code', name='uq_chambers_warehouse_code')
    )
    op.create_index(op.f('ix_chambers_organization_id'), 'chambers', ['organization_id'], unique=False)
    op.create_index(op.f('ix_chambers_warehouse_id'), 'chambers', ['warehouse_id'], unique=False)

    # 5. Floors
    op.create_table(
        'floors',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('chamber_id', sa.Uuid(), nullable=False),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('floor_number', sa.Integer(), nullable=False),
        sa.Column('capacity', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('capacity_unit', sa.String(length=50), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint('capacity >= 0', name='ck_floors_capacity_positive'),
        sa.ForeignKeyConstraint(['chamber_id'], ['chambers.id'], name=op.f('fk_floors_chamber_id_chambers'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_floors_organization_id_organizations'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_floors')),
        sa.UniqueConstraint('chamber_id', 'floor_number', name='uq_floors_chamber_floor_num')
    )
    op.create_index(op.f('ix_floors_chamber_id'), 'floors', ['chamber_id'], unique=False)
    op.create_index(op.f('ix_floors_organization_id'), 'floors', ['organization_id'], unique=False)

    # 6. Storage Slots
    op.create_table(
        'storage_slots',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('floor_id', sa.Uuid(), nullable=False),
        sa.Column('code', sa.String(length=50), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('capacity', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('capacity_unit', sa.String(length=50), nullable=False),
        sa.Column('status', sa.String(length=50), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint('capacity >= 0', name='ck_storage_slots_capacity_positive'),
        sa.ForeignKeyConstraint(['floor_id'], ['floors.id'], name=op.f('fk_storage_slots_floor_id_floors'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_storage_slots_organization_id_organizations'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_storage_slots')),
        sa.UniqueConstraint('floor_id', 'code', name='uq_storage_slots_floor_code')
    )
    op.create_index(op.f('ix_storage_slots_code'), 'storage_slots', ['code'], unique=False)
    op.create_index(op.f('ix_storage_slots_floor_id'), 'storage_slots', ['floor_id'], unique=False)
    op.create_index(op.f('ix_storage_slots_organization_id'), 'storage_slots', ['organization_id'], unique=False)
    op.create_index(op.f('ix_storage_slots_status'), 'storage_slots', ['status'], unique=False)

    # 7. Customers
    op.create_table(
        'customers',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('phone', sa.String(length=50), nullable=False),
        sa.Column('email', sa.String(length=255), nullable=True),
        sa.Column('address', sa.Text(), nullable=True),
        sa.Column('tax_id', sa.String(length=100), nullable=True),
        sa.Column('status', sa.String(length=50), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_customers_organization_id_organizations'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_customers'))
    )
    op.create_index('ix_customers_org_name', 'customers', ['organization_id', 'name'], unique=False)
    op.create_index('ix_customers_org_phone', 'customers', ['organization_id', 'phone'], unique=False)
    op.create_index(op.f('ix_customers_organization_id'), 'customers', ['organization_id'], unique=False)

    # 8. Bookings
    op.create_table(
        'bookings',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('customer_id', sa.Uuid(), nullable=False),
        sa.Column('preferred_slot_id', sa.Uuid(), nullable=True),
        sa.Column('booking_number', sa.String(length=50), nullable=False),
        sa.Column('booking_date', sa.Date(), nullable=False),
        sa.Column('expected_arrival_date', sa.Date(), nullable=False),
        sa.Column('commodity', sa.String(length=100), nullable=False),
        sa.Column('variety', sa.String(length=100), nullable=True),
        sa.Column('requested_quantity', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('capacity_unit', sa.String(length=50), nullable=False),
        sa.Column('status', sa.String(length=50), nullable=False),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint('requested_quantity > 0', name='ck_bookings_quantity_positive'),
        sa.ForeignKeyConstraint(['customer_id'], ['customers.id'], name=op.f('fk_bookings_customer_id_customers'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_bookings_organization_id_organizations'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['preferred_slot_id'], ['storage_slots.id'], name=op.f('fk_bookings_preferred_slot_id_storage_slots'), ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_bookings')),
        sa.UniqueConstraint('organization_id', 'booking_number', name='uq_bookings_org_number')
    )
    op.create_index(op.f('ix_bookings_booking_number'), 'bookings', ['booking_number'], unique=False)
    op.create_index(op.f('ix_bookings_customer_id'), 'bookings', ['customer_id'], unique=False)
    op.create_index(op.f('ix_bookings_organization_id'), 'bookings', ['organization_id'], unique=False)
    op.create_index(op.f('ix_bookings_preferred_slot_id'), 'bookings', ['preferred_slot_id'], unique=False)
    op.create_index(op.f('ix_bookings_status'), 'bookings', ['status'], unique=False)

    # 9. Goods Receipts
    op.create_table(
        'goods_receipts',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('customer_id', sa.Uuid(), nullable=False),
        sa.Column('booking_id', sa.Uuid(), nullable=True),
        sa.Column('created_by_user_id', sa.Uuid(), nullable=False),
        sa.Column('grn_number', sa.String(length=50), nullable=False),
        sa.Column('vehicle_number', sa.String(length=50), nullable=False),
        sa.Column('weighbridge_slip_number', sa.String(length=50), nullable=True),
        sa.Column('gross_weight', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('tare_weight', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('net_weight', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('status', sa.String(length=50), nullable=False),
        sa.Column('received_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint('gross_weight >= tare_weight', name='ck_goods_receipts_gross_tare'),
        sa.CheckConstraint('net_weight >= 0', name='ck_goods_receipts_net_weight'),
        sa.ForeignKeyConstraint(['booking_id'], ['bookings.id'], name=op.f('fk_goods_receipts_booking_id_bookings'), ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['created_by_user_id'], ['users.id'], name=op.f('fk_goods_receipts_created_by_user_id_users'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['customer_id'], ['customers.id'], name=op.f('fk_goods_receipts_customer_id_customers'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_goods_receipts_organization_id_organizations'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_goods_receipts')),
        sa.UniqueConstraint('organization_id', 'grn_number', name='uq_goods_receipts_org_grn')
    )
    op.create_index(op.f('ix_goods_receipts_booking_id'), 'goods_receipts', ['booking_id'], unique=False)
    op.create_index(op.f('ix_goods_receipts_created_by_user_id'), 'goods_receipts', ['created_by_user_id'], unique=False)
    op.create_index(op.f('ix_goods_receipts_customer_id'), 'goods_receipts', ['customer_id'], unique=False)
    op.create_index(op.f('ix_goods_receipts_grn_number'), 'goods_receipts', ['grn_number'], unique=False)
    op.create_index(op.f('ix_goods_receipts_organization_id'), 'goods_receipts', ['organization_id'], unique=False)
    op.create_index(op.f('ix_goods_receipts_status'), 'goods_receipts', ['status'], unique=False)

    # 10. Goods Receipt Lines
    op.create_table(
        'goods_receipt_lines',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('goods_receipt_id', sa.Uuid(), nullable=False),
        sa.Column('commodity', sa.String(length=100), nullable=False),
        sa.Column('variety', sa.String(length=100), nullable=False),
        sa.Column('grade', sa.String(length=100), nullable=False),
        sa.Column('quantity', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('unit', sa.String(length=50), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint('quantity > 0', name='ck_goods_receipt_lines_quantity_positive'),
        sa.ForeignKeyConstraint(['goods_receipt_id'], ['goods_receipts.id'], name=op.f('fk_goods_receipt_lines_goods_receipt_id_goods_receipts'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_goods_receipt_lines'))
    )
    op.create_index(op.f('ix_goods_receipt_lines_goods_receipt_id'), 'goods_receipt_lines', ['goods_receipt_id'], unique=False)

    # 11. Inventory Batches
    op.create_table(
        'inventory_batches',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('customer_id', sa.Uuid(), nullable=False),
        sa.Column('goods_receipt_id', sa.Uuid(), nullable=True),
        sa.Column('batch_number', sa.String(length=50), nullable=False),
        sa.Column('commodity', sa.String(length=100), nullable=False),
        sa.Column('variety', sa.String(length=100), nullable=False),
        sa.Column('grade', sa.String(length=100), nullable=True),
        sa.Column('original_quantity', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('current_quantity', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('unit', sa.String(length=50), nullable=False),
        sa.Column('received_date', sa.Date(), nullable=False),
        sa.Column('status', sa.String(length=50), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint('current_quantity >= 0', name='ck_batches_current_quantity_positive'),
        sa.CheckConstraint('original_quantity > 0', name='ck_batches_original_quantity_positive'),
        sa.ForeignKeyConstraint(['customer_id'], ['customers.id'], name=op.f('fk_inventory_batches_customer_id_customers'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['goods_receipt_id'], ['goods_receipts.id'], name=op.f('fk_inventory_batches_goods_receipt_id_goods_receipts'), ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_inventory_batches_organization_id_organizations'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_inventory_batches')),
        sa.UniqueConstraint('organization_id', 'batch_number', name='uq_batches_org_batch_number')
    )
    op.create_index(op.f('ix_inventory_batches_batch_number'), 'inventory_batches', ['batch_number'], unique=False)
    op.create_index(op.f('ix_inventory_batches_customer_id'), 'inventory_batches', ['customer_id'], unique=False)
    op.create_index(op.f('ix_inventory_batches_goods_receipt_id'), 'inventory_batches', ['goods_receipt_id'], unique=False)
    op.create_index(op.f('ix_inventory_batches_organization_id'), 'inventory_batches', ['organization_id'], unique=False)
    op.create_index(op.f('ix_inventory_batches_status'), 'inventory_batches', ['status'], unique=False)

    # 12. Batch Locations (M:N mapping between Batches and Storage Slots)
    op.create_table(
        'batch_locations',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('batch_id', sa.Uuid(), nullable=False),
        sa.Column('storage_slot_id', sa.Uuid(), nullable=False),
        sa.Column('current_quantity', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('unit', sa.String(length=50), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint('current_quantity >= 0', name='ck_batch_locations_quantity_positive'),
        sa.ForeignKeyConstraint(['batch_id'], ['inventory_batches.id'], name=op.f('fk_batch_locations_batch_id_inventory_batches'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_batch_locations_organization_id_organizations'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['storage_slot_id'], ['storage_slots.id'], name=op.f('fk_batch_locations_storage_slot_id_storage_slots'), ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_batch_locations')),
        sa.UniqueConstraint('batch_id', 'storage_slot_id', name='uq_batch_locations_batch_slot')
    )
    op.create_index(op.f('ix_batch_locations_batch_id'), 'batch_locations', ['batch_id'], unique=False)
    op.create_index(op.f('ix_batch_locations_organization_id'), 'batch_locations', ['organization_id'], unique=False)
    op.create_index(op.f('ix_batch_locations_storage_slot_id'), 'batch_locations', ['storage_slot_id'], unique=False)

    # 13. Stock Movements (Append-only ledger)
    op.create_table(
        'stock_movements',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('batch_id', sa.Uuid(), nullable=False),
        sa.Column('movement_type', sa.String(length=50), nullable=False),
        sa.Column('quantity', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('unit', sa.String(length=50), nullable=False),
        sa.Column('source_slot_id', sa.Uuid(), nullable=True),
        sa.Column('destination_slot_id', sa.Uuid(), nullable=True),
        sa.Column('reference_type', sa.String(length=50), nullable=False),
        sa.Column('reference_id', sa.Uuid(), nullable=True),
        sa.Column('performed_by_user_id', sa.Uuid(), nullable=True),
        sa.Column('remarks', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint('quantity > 0', name='ck_stock_movements_quantity_positive'),
        sa.CheckConstraint("(movement_type != 'TRANSFER') OR (source_slot_id IS NOT NULL AND destination_slot_id IS NOT NULL)", name='ck_stock_movements_transfer_slots'),
        sa.ForeignKeyConstraint(['batch_id'], ['inventory_batches.id'], name=op.f('fk_stock_movements_batch_id_inventory_batches'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['destination_slot_id'], ['storage_slots.id'], name=op.f('fk_stock_movements_destination_slot_id_storage_slots'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_stock_movements_organization_id_organizations'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['performed_by_user_id'], ['users.id'], name=op.f('fk_stock_movements_performed_by_user_id_users'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['source_slot_id'], ['storage_slots.id'], name=op.f('fk_stock_movements_source_slot_id_storage_slots'), ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_stock_movements'))
    )
    op.create_index(op.f('ix_stock_movements_batch_id'), 'stock_movements', ['batch_id'], unique=False)
    op.create_index(op.f('ix_stock_movements_created_at'), 'stock_movements', ['created_at'], unique=False)
    op.create_index(op.f('ix_stock_movements_destination_slot_id'), 'stock_movements', ['destination_slot_id'], unique=False)
    op.create_index(op.f('ix_stock_movements_movement_type'), 'stock_movements', ['movement_type'], unique=False)
    op.create_index(op.f('ix_stock_movements_organization_id'), 'stock_movements', ['organization_id'], unique=False)
    op.create_index(op.f('ix_stock_movements_performed_by_user_id'), 'stock_movements', ['performed_by_user_id'], unique=False)
    op.create_index(op.f('ix_stock_movements_source_slot_id'), 'stock_movements', ['source_slot_id'], unique=False)


def downgrade() -> None:
    op.drop_table('stock_movements')
    op.drop_table('batch_locations')
    op.drop_table('inventory_batches')
    op.drop_table('goods_receipt_lines')
    op.drop_table('goods_receipts')
    op.drop_table('bookings')
    op.drop_table('customers')
    op.drop_table('storage_slots')
    op.drop_table('floors')
    op.drop_table('chambers')
    op.drop_table('warehouses')
    op.drop_table('users')
    op.drop_table('organizations')

