"""Outward orders, dispatches, pick fulfillment, gate passes, item-level returns and customer user linkage

Revision ID: 008_outward_dispatch_fulfillment
Revises: 007_inventory_ledger_audit
Create Date: 2026-03-02 12:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '008_outward_dispatch_fulfillment'
down_revision: Union[str, None] = '007_inventory_ledger_audit'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()

    # =========================================================================
    # 1. Enhance users table with customer_id, safe backfill, composite FK & check
    # =========================================================================
    op.add_column('users', sa.Column('customer_id', sa.Uuid(), nullable=True))

    # Safe deterministic backfill: exact normalized email match where exactly one Customer exists in same org
    conn.execute(sa.text("""
        UPDATE users u
        SET customer_id = c.id
        FROM customers c
        WHERE u.role = 'CUSTOMER'
          AND u.customer_id IS NULL
          AND u.organization_id = c.organization_id
          AND LOWER(TRIM(u.email)) = LOWER(TRIM(c.email))
          AND (
              SELECT count(*)
              FROM customers c2
              WHERE c2.organization_id = u.organization_id
                AND LOWER(TRIM(c2.email)) = LOWER(TRIM(u.email))
          ) = 1
    """))

    # Ambiguity Check: abort if multiple customer records matched the same email
    ambiguous = conn.execute(sa.text("""
        SELECT u.id, u.email, u.organization_id
        FROM users u
        WHERE u.role = 'CUSTOMER'
          AND u.customer_id IS NULL
          AND (
              SELECT count(*)
              FROM customers c
              WHERE c.organization_id = u.organization_id
                AND LOWER(TRIM(c.email)) = LOWER(TRIM(u.email))
          ) > 1
    """)).fetchall()
    if ambiguous:
        ambiguous_list = [f"User(id={r[0]}, email={r[1]}, org={r[2]})" for r in ambiguous]
        raise RuntimeError(
            f"Migration 008 halted: Ambiguous customer email matches detected. "
            f"Multiple Customer records share the same normalized email within the organization for: {ambiguous_list}. "
            f"Automatic resolution is prohibited. Please map these users manually before migrating."
        )

    # Unmapped Account Guard: verify zero unmapped CUSTOMER accounts remain
    unmapped = conn.execute(sa.text("""
        SELECT id, email, organization_id
        FROM users
        WHERE role = 'CUSTOMER' AND customer_id IS NULL
    """)).fetchall()
    if unmapped:
        unmapped_list = [f"User(id={r[0]}, email={r[1]}, org={r[2]})" for r in unmapped]
        raise RuntimeError(
            f"Migration 008 halted: Found {len(unmapped)} user(s) with role='CUSTOMER' "
            f"that lack a verified Customer record mapping within their organization: {unmapped_list}. "
            f"Automatic guessing or LIMIT 1 tenant fallbacks are strictly prohibited. "
            f"Action Required: Execute scripts/cleanup_test_customer_users.py for test accounts "
            f"or link production accounts to valid customer records before running migration."
        )

    # Create composite foreign key, index and check constraint
    op.create_foreign_key(
        'fk_users_org_customer',
        'users', 'customers',
        ['organization_id', 'customer_id'],
        ['organization_id', 'id'],
        ondelete='RESTRICT'
    )
    op.create_index('ix_users_org_customer_id', 'users', ['organization_id', 'customer_id'], unique=False)
    op.create_check_constraint(
        'chk_users_customer_role_mapping',
        'users',
        "(role != 'CUSTOMER') OR (customer_id IS NOT NULL)"
    )

    # =========================================================================
    # 2. Enhance inventory_batches with parent_batch_id for return sub-batch lineage
    # =========================================================================
    op.add_column('inventory_batches', sa.Column('parent_batch_id', sa.Uuid(), nullable=True))
    op.create_foreign_key(
        'fk_batches_org_parent_batch',
        'inventory_batches', 'inventory_batches',
        ['organization_id', 'parent_batch_id'],
        ['organization_id', 'id'],
        ondelete='RESTRICT'
    )
    op.create_index('ix_inventory_batches_org_parent_id', 'inventory_batches', ['organization_id', 'parent_batch_id'], unique=False)

    # =========================================================================
    # 3. Create document_sequences table for concurrency-safe sequential numbers
    # =========================================================================
    op.create_table(
        'document_sequences',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('document_type', sa.String(length=50), nullable=False),
        sa.Column('year', sa.Integer(), nullable=False),
        sa.Column('last_number', sa.Integer(), server_default='0', nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ['organization_id'],
            ['organizations.id'],
            name='fk_doc_sequences_org_id_organizations',
            ondelete='CASCADE'
        ),
        sa.UniqueConstraint('organization_id', 'document_type', 'year', name='uq_doc_sequences_org_type_year'),
        sa.CheckConstraint('last_number >= 0', name='chk_doc_sequences_last_number_non_negative')
    )
    op.create_index('ix_doc_sequences_lookup', 'document_sequences', ['organization_id', 'document_type', 'year'], unique=False)

    # =========================================================================
    # 4. Create outward_orders table
    # =========================================================================
    op.create_table(
        'outward_orders',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('order_number', sa.String(length=50), nullable=False),
        sa.Column('customer_id', sa.Uuid(), nullable=False),
        sa.Column('warehouse_id', sa.Uuid(), nullable=False),
        sa.Column('order_date', sa.Date(), server_default=sa.text('CURRENT_DATE'), nullable=False),
        sa.Column('status', sa.String(length=50), server_default='DRAFT', nullable=False),
        sa.Column('requested_dispatch_date', sa.Date(), nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('created_by_user_id', sa.Uuid(), nullable=False),
        sa.Column('confirmed_by_user_id', sa.Uuid(), nullable=True),
        sa.Column('confirmed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ['organization_id'],
            ['organizations.id'],
            name='fk_outward_orders_org_id_organizations',
            ondelete='CASCADE'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'customer_id'],
            ['customers.organization_id', 'customers.id'],
            name='fk_outward_orders_org_customer',
            ondelete='RESTRICT'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'warehouse_id'],
            ['warehouses.organization_id', 'warehouses.id'],
            name='fk_outward_orders_org_warehouse',
            ondelete='RESTRICT'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'created_by_user_id'],
            ['users.organization_id', 'users.id'],
            name='fk_outward_orders_org_created_by',
            ondelete='RESTRICT'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'confirmed_by_user_id'],
            ['users.organization_id', 'users.id'],
            name='fk_outward_orders_org_confirmed_by',
            ondelete='RESTRICT'
        ),
        sa.UniqueConstraint('organization_id', 'order_number', name='uq_outward_orders_org_number'),
        sa.UniqueConstraint('organization_id', 'id', name='uq_outward_orders_org_id')
    )
    op.create_index('ix_outward_orders_org_id', 'outward_orders', ['organization_id'], unique=False)
    op.create_index('ix_outward_orders_order_number', 'outward_orders', ['order_number'], unique=False)
    op.create_index('ix_outward_orders_customer_id', 'outward_orders', ['customer_id'], unique=False)
    op.create_index('ix_outward_orders_warehouse_id', 'outward_orders', ['warehouse_id'], unique=False)
    op.create_index('ix_outward_orders_status', 'outward_orders', ['status'], unique=False)

    # =========================================================================
    # 5. Create outward_order_lines table
    # =========================================================================
    op.create_table(
        'outward_order_lines',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('order_id', sa.Uuid(), nullable=False),
        sa.Column('commodity', sa.String(length=100), nullable=False),
        sa.Column('variety', sa.String(length=100), nullable=False),
        sa.Column('grade', sa.String(length=100), nullable=True),
        sa.Column('batch_id', sa.Uuid(), nullable=True),
        sa.Column('requested_quantity', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('allocated_quantity', sa.Numeric(precision=12, scale=2), server_default='0.00', nullable=False),
        sa.Column('dispatched_quantity', sa.Numeric(precision=12, scale=2), server_default='0.00', nullable=False),
        sa.Column('unit', sa.String(length=20), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ['organization_id'],
            ['organizations.id'],
            name='fk_outward_order_lines_org_id_organizations',
            ondelete='CASCADE'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'order_id'],
            ['outward_orders.organization_id', 'outward_orders.id'],
            name='fk_outward_order_lines_org_order',
            ondelete='CASCADE'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'batch_id'],
            ['inventory_batches.organization_id', 'inventory_batches.id'],
            name='fk_outward_order_lines_org_batch',
            ondelete='RESTRICT'
        ),
        sa.UniqueConstraint('organization_id', 'id', name='uq_outward_order_lines_org_id'),
        sa.CheckConstraint('requested_quantity > 0', name='chk_order_lines_requested_positive'),
        sa.CheckConstraint('allocated_quantity >= 0', name='chk_order_lines_allocated_non_negative'),
        sa.CheckConstraint('dispatched_quantity >= 0', name='chk_order_lines_dispatched_non_negative'),
        sa.CheckConstraint('dispatched_quantity <= requested_quantity', name='chk_order_lines_dispatched_le_requested'),
        sa.CheckConstraint('allocated_quantity + dispatched_quantity <= requested_quantity', name='chk_order_lines_alloc_plus_disp_le_requested')
    )
    op.create_index('ix_outward_order_lines_order_id', 'outward_order_lines', ['order_id'], unique=False)
    op.create_index('ix_outward_order_lines_batch_id', 'outward_order_lines', ['batch_id'], unique=False)

    # =========================================================================
    # 6. Create outward_dispatches table
    # =========================================================================
    op.create_table(
        'outward_dispatches',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('dispatch_number', sa.String(length=50), nullable=False),
        sa.Column('order_id', sa.Uuid(), nullable=False),
        sa.Column('customer_id', sa.Uuid(), nullable=False),
        sa.Column('warehouse_id', sa.Uuid(), nullable=False),
        sa.Column('status', sa.String(length=50), server_default='DRAFT', nullable=False),
        sa.Column('unit', sa.String(length=20), nullable=False),
        sa.Column('vehicle_number', sa.String(length=50), nullable=True),
        sa.Column('driver_name', sa.String(length=100), nullable=True),
        sa.Column('driver_phone', sa.String(length=20), nullable=True),
        sa.Column('transporter_name', sa.String(length=100), nullable=True),
        sa.Column('weighbridge_slip_number', sa.String(length=50), nullable=True),
        sa.Column('gross_weight', sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column('tare_weight', sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column('net_weight', sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column('weight_unit', sa.String(length=20), server_default='KG', nullable=False),
        sa.Column('dispatched_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('dispatched_by_user_id', sa.Uuid(), nullable=True),
        sa.Column('created_by_user_id', sa.Uuid(), nullable=False),
        sa.Column('remarks', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ['organization_id'],
            ['organizations.id'],
            name='fk_outward_dispatches_org_id_organizations',
            ondelete='CASCADE'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'order_id'],
            ['outward_orders.organization_id', 'outward_orders.id'],
            name='fk_outward_dispatches_org_order',
            ondelete='RESTRICT'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'customer_id'],
            ['customers.organization_id', 'customers.id'],
            name='fk_outward_dispatches_org_customer',
            ondelete='RESTRICT'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'warehouse_id'],
            ['warehouses.organization_id', 'warehouses.id'],
            name='fk_outward_dispatches_org_warehouse',
            ondelete='RESTRICT'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'created_by_user_id'],
            ['users.organization_id', 'users.id'],
            name='fk_outward_dispatches_org_created_by',
            ondelete='RESTRICT'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'dispatched_by_user_id'],
            ['users.organization_id', 'users.id'],
            name='fk_outward_dispatches_org_dispatched_by',
            ondelete='RESTRICT'
        ),
        sa.UniqueConstraint('organization_id', 'dispatch_number', name='uq_outward_dispatches_org_number'),
        sa.UniqueConstraint('organization_id', 'id', name='uq_outward_dispatches_org_id'),
        sa.CheckConstraint('(gross_weight IS NULL OR tare_weight IS NULL) OR (gross_weight >= tare_weight)', name='chk_dispatches_weights'),
        sa.CheckConstraint('net_weight IS NULL OR net_weight >= 0', name='chk_dispatches_net_weight_non_negative')
    )
    op.create_index('ix_outward_dispatches_org_id', 'outward_dispatches', ['organization_id'], unique=False)
    op.create_index('ix_outward_dispatches_dispatch_number', 'outward_dispatches', ['dispatch_number'], unique=False)
    op.create_index('ix_outward_dispatches_order_id', 'outward_dispatches', ['order_id'], unique=False)
    op.create_index('ix_outward_dispatches_status', 'outward_dispatches', ['status'], unique=False)

    # =========================================================================
    # 7. Create outward_dispatch_items table
    # =========================================================================
    op.create_table(
        'outward_dispatch_items',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('dispatch_id', sa.Uuid(), nullable=False),
        sa.Column('order_line_id', sa.Uuid(), nullable=False),
        sa.Column('batch_id', sa.Uuid(), nullable=False),
        sa.Column('storage_slot_id', sa.Uuid(), nullable=False),
        sa.Column('allocated_quantity', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('picked_quantity', sa.Numeric(precision=12, scale=2), server_default='0.00', nullable=False),
        sa.Column('dispatched_quantity', sa.Numeric(precision=12, scale=2), server_default='0.00', nullable=False),
        sa.Column('returned_quantity', sa.Numeric(precision=12, scale=2), server_default='0.00', nullable=False),
        sa.Column('unit', sa.String(length=20), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ['organization_id'],
            ['organizations.id'],
            name='fk_outward_dispatch_items_org_id_organizations',
            ondelete='CASCADE'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'dispatch_id'],
            ['outward_dispatches.organization_id', 'outward_dispatches.id'],
            name='fk_outward_dispatch_items_org_dispatch',
            ondelete='CASCADE'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'order_line_id'],
            ['outward_order_lines.organization_id', 'outward_order_lines.id'],
            name='fk_outward_dispatch_items_org_order_line',
            ondelete='RESTRICT'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'batch_id'],
            ['inventory_batches.organization_id', 'inventory_batches.id'],
            name='fk_outward_dispatch_items_org_batch',
            ondelete='RESTRICT'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'storage_slot_id'],
            ['storage_slots.organization_id', 'storage_slots.id'],
            name='fk_outward_dispatch_items_org_slot',
            ondelete='RESTRICT'
        ),
        sa.UniqueConstraint('organization_id', 'id', name='uq_outward_dispatch_items_org_id'),
        sa.CheckConstraint('allocated_quantity > 0', name='chk_dispatch_items_allocated_positive'),
        sa.CheckConstraint('picked_quantity >= 0', name='chk_dispatch_items_picked_non_negative'),
        sa.CheckConstraint('dispatched_quantity >= 0', name='chk_dispatch_items_dispatched_non_negative'),
        sa.CheckConstraint('returned_quantity >= 0', name='chk_dispatch_items_returned_non_negative'),
        sa.CheckConstraint('dispatched_quantity <= picked_quantity OR picked_quantity = 0', name='chk_dispatch_items_dispatched_le_picked'),
        sa.CheckConstraint('returned_quantity <= dispatched_quantity', name='chk_dispatch_items_returned_le_dispatched')
    )
    op.create_index('ix_outward_dispatch_items_dispatch_id', 'outward_dispatch_items', ['dispatch_id'], unique=False)
    op.create_index('ix_outward_dispatch_items_order_line_id', 'outward_dispatch_items', ['order_line_id'], unique=False)
    op.create_index('ix_outward_dispatch_items_batch_id', 'outward_dispatch_items', ['batch_id'], unique=False)
    op.create_index('ix_outward_dispatch_items_slot_id', 'outward_dispatch_items', ['storage_slot_id'], unique=False)

    # =========================================================================
    # 8. Create outward_dispatch_returns table (item-level audit log with lineage)
    # =========================================================================
    op.create_table(
        'outward_dispatch_returns',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('return_number', sa.String(length=50), nullable=False),
        sa.Column('dispatch_id', sa.Uuid(), nullable=False),
        sa.Column('dispatch_item_id', sa.Uuid(), nullable=False),
        sa.Column('original_batch_id', sa.Uuid(), nullable=False),
        sa.Column('receiving_batch_id', sa.Uuid(), nullable=False),
        sa.Column('destination_slot_id', sa.Uuid(), nullable=False),
        sa.Column('returned_quantity', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('unit', sa.String(length=20), nullable=False),
        sa.Column('condition', sa.String(length=20), nullable=False),
        sa.Column('reason', sa.Text(), nullable=False),
        sa.Column('returned_by_user_id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ['organization_id'],
            ['organizations.id'],
            name='fk_dispatch_returns_org_id_organizations',
            ondelete='CASCADE'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'dispatch_id'],
            ['outward_dispatches.organization_id', 'outward_dispatches.id'],
            name='fk_dispatch_returns_org_dispatch',
            ondelete='RESTRICT'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'dispatch_item_id'],
            ['outward_dispatch_items.organization_id', 'outward_dispatch_items.id'],
            name='fk_dispatch_returns_org_dispatch_item',
            ondelete='RESTRICT'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'original_batch_id'],
            ['inventory_batches.organization_id', 'inventory_batches.id'],
            name='fk_dispatch_returns_org_orig_batch',
            ondelete='RESTRICT'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'receiving_batch_id'],
            ['inventory_batches.organization_id', 'inventory_batches.id'],
            name='fk_dispatch_returns_org_recv_batch',
            ondelete='RESTRICT'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'destination_slot_id'],
            ['storage_slots.organization_id', 'storage_slots.id'],
            name='fk_dispatch_returns_org_slot',
            ondelete='RESTRICT'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'returned_by_user_id'],
            ['users.organization_id', 'users.id'],
            name='fk_dispatch_returns_org_user',
            ondelete='RESTRICT'
        ),
        sa.UniqueConstraint('organization_id', 'return_number', name='uq_dispatch_returns_org_number'),
        sa.UniqueConstraint('organization_id', 'id', name='uq_dispatch_returns_org_id'),
        sa.CheckConstraint('returned_quantity > 0', name='chk_dispatch_returns_qty_positive'),
        sa.CheckConstraint("condition IN ('GOOD', 'QUARANTINE', 'DAMAGED')", name='chk_dispatch_returns_condition')
    )
    op.create_index('ix_dispatch_returns_dispatch_id', 'outward_dispatch_returns', ['dispatch_id'], unique=False)
    op.create_index('ix_dispatch_returns_item_id', 'outward_dispatch_returns', ['dispatch_item_id'], unique=False)
    op.create_index('ix_dispatch_returns_orig_batch_id', 'outward_dispatch_returns', ['original_batch_id'], unique=False)
    op.create_index('ix_dispatch_returns_recv_batch_id', 'outward_dispatch_returns', ['receiving_batch_id'], unique=False)

    # =========================================================================
    # 9. Create gate_passes table
    # =========================================================================
    op.create_table(
        'gate_passes',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('gate_pass_number', sa.String(length=50), nullable=False),
        sa.Column('dispatch_id', sa.Uuid(), nullable=False),
        sa.Column('warehouse_id', sa.Uuid(), nullable=False),
        sa.Column('vehicle_number', sa.String(length=50), nullable=False),
        sa.Column('driver_name', sa.String(length=100), nullable=False),
        sa.Column('driver_phone', sa.String(length=20), nullable=True),
        sa.Column('total_quantity', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('unit', sa.String(length=20), nullable=False),
        sa.Column('net_weight', sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column('status', sa.String(length=50), server_default='ISSUED', nullable=False),
        sa.Column('issued_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('issued_by_user_id', sa.Uuid(), nullable=False),
        sa.Column('departed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('verified_by_user_id', sa.Uuid(), nullable=True),
        sa.Column('gate_remarks', sa.Text(), nullable=True),
        sa.Column('cancellation_reason', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ['organization_id'],
            ['organizations.id'],
            name='fk_gate_passes_org_id_organizations',
            ondelete='CASCADE'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'dispatch_id'],
            ['outward_dispatches.organization_id', 'outward_dispatches.id'],
            name='fk_gate_passes_org_dispatch',
            ondelete='RESTRICT'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'warehouse_id'],
            ['warehouses.organization_id', 'warehouses.id'],
            name='fk_gate_passes_org_warehouse',
            ondelete='RESTRICT'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'issued_by_user_id'],
            ['users.organization_id', 'users.id'],
            name='fk_gate_passes_org_issued_by',
            ondelete='RESTRICT'
        ),
        sa.ForeignKeyConstraint(
            ['organization_id', 'verified_by_user_id'],
            ['users.organization_id', 'users.id'],
            name='fk_gate_passes_org_verified_by',
            ondelete='RESTRICT'
        ),
        sa.UniqueConstraint('organization_id', 'gate_pass_number', name='uq_gate_passes_org_number'),
        sa.UniqueConstraint('organization_id', 'dispatch_id', name='uq_gate_passes_org_dispatch'),
        sa.UniqueConstraint('organization_id', 'id', name='uq_gate_passes_org_id'),
        sa.CheckConstraint('total_quantity >= 0', name='chk_gate_passes_total_qty_non_negative')
    )
    op.create_index('ix_gate_passes_org_id', 'gate_passes', ['organization_id'], unique=False)
    op.create_index('ix_gate_passes_gate_pass_number', 'gate_passes', ['gate_pass_number'], unique=False)
    op.create_index('ix_gate_passes_dispatch_id', 'gate_passes', ['dispatch_id'], unique=False)
    op.create_index('ix_gate_passes_status', 'gate_passes', ['status'], unique=False)


def downgrade() -> None:
    # 9. Drop gate_passes table
    op.drop_table('gate_passes')

    # 8. Drop outward_dispatch_returns table
    op.drop_table('outward_dispatch_returns')

    # 7. Drop outward_dispatch_items table
    op.drop_table('outward_dispatch_items')

    # 6. Drop outward_dispatches table
    op.drop_table('outward_dispatches')

    # 5. Drop outward_order_lines table
    op.drop_table('outward_order_lines')

    # 4. Drop outward_orders table
    op.drop_table('outward_orders')

    # 3. Drop document_sequences table
    op.drop_table('document_sequences')

    # 2. Drop parent_batch_id from inventory_batches
    op.drop_constraint('fk_batches_org_parent_batch', 'inventory_batches', type_='foreignkey')
    op.drop_index('ix_inventory_batches_org_parent_id', table_name='inventory_batches')
    op.drop_column('inventory_batches', 'parent_batch_id')

    # 1. Drop customer_id, constraints and index from users
    op.drop_constraint('chk_users_customer_role_mapping', 'users', type_='check')
    op.drop_constraint('fk_users_org_customer', 'users', type_='foreignkey')
    op.drop_index('ix_users_org_customer_id', table_name='users')
    op.drop_column('users', 'customer_id')
