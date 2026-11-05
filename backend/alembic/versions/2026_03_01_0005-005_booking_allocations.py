"""Add warehouse_id, expires_at, created_by_user_id to bookings and create booking_allocations table

Revision ID: 005_booking_allocations
Revises: 004_customer_extended_fields
Create Date: 2026-03-01 22:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '005_booking_allocations'
down_revision: Union[str, None] = '004_customer_extended_fields'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Add new columns to bookings table
    op.add_column('bookings', sa.Column('warehouse_id', sa.Uuid(), nullable=True))
    op.add_column('bookings', sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('bookings', sa.Column('created_by_user_id', sa.Uuid(), nullable=True))

    # 2. Backfill warehouse_id for any existing bookings from preferred_slot_id hierarchy
    op.execute("""
        UPDATE bookings b
        SET warehouse_id = c.warehouse_id
        FROM storage_slots s
        JOIN floors f ON s.floor_id = f.id
        JOIN chambers c ON f.chamber_id = c.id
        WHERE b.preferred_slot_id = s.id AND b.warehouse_id IS NULL;
    """)

    # 3. Fallback backfill for bookings without preferred_slot_id from tenant's first warehouse
    op.execute("""
        UPDATE bookings b
        SET warehouse_id = w.id
        FROM (
            SELECT DISTINCT ON (organization_id) id, organization_id 
            FROM warehouses 
            ORDER BY organization_id, created_at ASC
        ) w
        WHERE b.organization_id = w.organization_id AND b.warehouse_id IS NULL;
    """)

    # 4. Create indexes and composite foreign keys on bookings table
    op.create_index('ix_bookings_warehouse_id', 'bookings', ['warehouse_id'])
    op.create_index('ix_bookings_expires_at', 'bookings', ['expires_at'])
    op.create_index('ix_bookings_created_by', 'bookings', ['created_by_user_id'])

    op.create_foreign_key(
        'fk_bookings_org_warehouse',
        'bookings', 'warehouses',
        ['organization_id', 'warehouse_id'],
        ['organization_id', 'id'],
        ondelete='RESTRICT'
    )
    op.create_foreign_key(
        'fk_bookings_org_user',
        'bookings', 'users',
        ['organization_id', 'created_by_user_id'],
        ['organization_id', 'id'],
        ondelete='SET NULL'
    )

    # 5. Create booking_allocations table
    op.create_table(
        'booking_allocations',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('booking_id', sa.Uuid(), nullable=False),
        sa.Column('storage_slot_id', sa.Uuid(), nullable=False),
        sa.Column('reserved_quantity', sa.Numeric(12, 2), nullable=False),
        sa.Column('capacity_unit', sa.String(50), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE', name='fk_booking_alloc_org'),
        sa.ForeignKeyConstraint(
            ['organization_id', 'booking_id'],
            ['bookings.organization_id', 'bookings.id'],
            ondelete='CASCADE',
            name='fk_booking_allocations_org_booking'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'storage_slot_id'],
            ['storage_slots.organization_id', 'storage_slots.id'],
            ondelete='RESTRICT',
            name='fk_booking_allocations_org_slot'
        ),
        sa.UniqueConstraint('booking_id', 'storage_slot_id', name='uq_booking_allocations_booking_slot'),
        sa.CheckConstraint('reserved_quantity > 0', name='booking_alloc_quantity_positive')
    )
    op.create_index('ix_booking_allocations_org_id', 'booking_allocations', ['organization_id'])
    op.create_index('ix_booking_allocations_booking_id', 'booking_allocations', ['booking_id'])
    op.create_index('ix_booking_allocations_slot_id', 'booking_allocations', ['storage_slot_id'])

    # 6. Backfill booking_allocations from existing bookings with preferred_slot_id
    op.execute("""
        INSERT INTO booking_allocations (id, organization_id, booking_id, storage_slot_id, reserved_quantity, capacity_unit, created_at)
        SELECT gen_random_uuid(), b.organization_id, b.id, b.preferred_slot_id, b.requested_quantity, b.capacity_unit::text, now()
        FROM bookings b
        WHERE b.preferred_slot_id IS NOT NULL;
    """)


def downgrade() -> None:
    op.drop_table('booking_allocations')
    op.drop_constraint('fk_bookings_org_user', 'bookings', type_='foreignkey')
    op.drop_constraint('fk_bookings_org_warehouse', 'bookings', type_='foreignkey')
    op.drop_index('ix_bookings_created_by', table_name='bookings')
    op.drop_index('ix_bookings_expires_at', table_name='bookings')
    op.drop_index('ix_bookings_warehouse_id', table_name='bookings')
    op.drop_column('bookings', 'created_by_user_id')
    op.drop_column('bookings', 'expires_at')
    op.drop_column('bookings', 'warehouse_id')
