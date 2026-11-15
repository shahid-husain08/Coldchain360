"""Phase 5B.4: Warehouse Condition & Temperature Monitoring

Revision ID: 017_temperature_monitoring_and_alerts
Revises: 016_payment_receipts_and_allocations
Create Date: 2026-03-03 23:30:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '017_temperature_monitoring_and_alerts'
down_revision: Union[str, None] = '016_payment_receipts_and_allocations'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Create temperature_monitoring_locations table
    op.create_table(
        'temperature_monitoring_locations',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('warehouse_id', sa.Uuid(), nullable=False),
        sa.Column('chamber_id', sa.Uuid(), nullable=True),
        sa.Column('name', sa.String(100), nullable=False),
        sa.Column('code', sa.String(50), nullable=False),
        sa.Column('min_temperature', sa.Numeric(5, 2), nullable=False),
        sa.Column('max_temperature', sa.Numeric(5, 2), nullable=False),
        sa.Column('unit', sa.String(20), server_default='CELSIUS', nullable=False),
        sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('last_reading_value', sa.Numeric(5, 2), nullable=True),
        sa.Column('last_reading_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_condition', sa.String(30), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['warehouse_id'], ['warehouses.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['chamber_id'], ['chambers.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(
            ['organization_id', 'warehouse_id'],
            ['warehouses.organization_id', 'warehouses.id'],
            ondelete='RESTRICT',
            name='fk_temp_loc_org_warehouse',
        ),
        sa.UniqueConstraint('organization_id', 'code', name='uq_temp_loc_org_code'),
        sa.CheckConstraint('min_temperature <= max_temperature', name='chk_temp_loc_min_le_max'),
    )
    op.create_index(
        'ix_temp_loc_org_wh',
        'temperature_monitoring_locations',
        ['organization_id', 'warehouse_id'],
    )

    # 2. Create temperature_readings table
    op.create_table(
        'temperature_readings',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('monitoring_location_id', sa.Uuid(), nullable=False),
        sa.Column('warehouse_id', sa.Uuid(), nullable=False),
        sa.Column('chamber_id', sa.Uuid(), nullable=True),
        sa.Column('temperature', sa.Numeric(5, 2), nullable=False),
        sa.Column('unit', sa.String(20), server_default='CELSIUS', nullable=False),
        sa.Column('condition', sa.String(30), nullable=False),
        sa.Column('min_threshold_snapshot', sa.Numeric(5, 2), nullable=False),
        sa.Column('max_threshold_snapshot', sa.Numeric(5, 2), nullable=False),
        sa.Column('recorded_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('recorded_by_user_id', sa.Uuid(), nullable=False),
        sa.Column('remarks', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(
            ['monitoring_location_id'],
            ['temperature_monitoring_locations.id'],
            ondelete='RESTRICT',
        ),
        sa.ForeignKeyConstraint(['recorded_by_user_id'], ['users.id'], ondelete='RESTRICT'),
    )
    op.create_index(
        'ix_temp_readings_org_loc_time',
        'temperature_readings',
        ['organization_id', 'monitoring_location_id', 'recorded_at'],
    )
    op.create_index(
        'ix_temp_readings_org_wh_time',
        'temperature_readings',
        ['organization_id', 'warehouse_id', 'recorded_at'],
    )

    # 3. Create temperature_alerts table
    op.create_table(
        'temperature_alerts',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('monitoring_location_id', sa.Uuid(), nullable=False),
        sa.Column('warehouse_id', sa.Uuid(), nullable=False),
        sa.Column('chamber_id', sa.Uuid(), nullable=True),
        sa.Column('condition', sa.String(30), nullable=False),
        sa.Column('severity', sa.String(20), server_default='WARNING', nullable=False),
        sa.Column('status', sa.String(30), server_default='OPEN', nullable=False),
        sa.Column('initial_reading_id', sa.Uuid(), nullable=False),
        sa.Column('latest_reading_id', sa.Uuid(), nullable=False),
        sa.Column('trigger_temperature', sa.Numeric(5, 2), nullable=False),
        sa.Column('latest_temperature', sa.Numeric(5, 2), nullable=False),
        sa.Column('min_threshold', sa.Numeric(5, 2), nullable=False),
        sa.Column('max_threshold', sa.Numeric(5, 2), nullable=False),
        sa.Column('unit', sa.String(20), server_default='CELSIUS', nullable=False),
        sa.Column('occurrences_count', sa.Integer(), server_default='1', nullable=False),
        sa.Column('triggered_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('last_observed_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('acknowledged_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('acknowledged_by_user_id', sa.Uuid(), nullable=True),
        sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('resolved_by_user_id', sa.Uuid(), nullable=True),
        sa.Column('resolution_notes', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(
            ['monitoring_location_id'],
            ['temperature_monitoring_locations.id'],
            ondelete='RESTRICT',
        ),
        sa.ForeignKeyConstraint(['initial_reading_id'], ['temperature_readings.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['latest_reading_id'], ['temperature_readings.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['acknowledged_by_user_id'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['resolved_by_user_id'], ['users.id'], ondelete='SET NULL'),
    )
    op.create_index(
        'ix_temp_alerts_org_status',
        'temperature_alerts',
        ['organization_id', 'status'],
    )
    op.create_index(
        'ix_temp_alerts_org_loc_status',
        'temperature_alerts',
        ['organization_id', 'monitoring_location_id', 'status'],
    )


def downgrade() -> None:
    op.drop_table('temperature_alerts')
    op.drop_table('temperature_readings')
    op.drop_table('temperature_monitoring_locations')

