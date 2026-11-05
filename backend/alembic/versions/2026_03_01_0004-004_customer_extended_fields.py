"""Add extended fields to customers table: code, customer_type, address details, notes, is_active

Revision ID: 004_customer_extended_fields
Revises: 003_composite_tenant_fks
Create Date: 2026-03-01 20:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '004_customer_extended_fields'
down_revision: Union[str, None] = '003_composite_tenant_fks'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Add columns to customers
    op.add_column('customers', sa.Column('code', sa.String(length=50), nullable=True))
    
    # Backfill any existing customer rows with unique code
    op.execute("UPDATE customers SET code = 'CUST-' || SUBSTRING(id::text, 1, 8) WHERE code IS NULL")
    
    op.alter_column('customers', 'code', nullable=False)
    op.add_column('customers', sa.Column('customer_type', sa.String(length=50), server_default='FARMER', nullable=False))
    op.add_column('customers', sa.Column('alternate_phone', sa.String(length=50), nullable=True))
    op.add_column('customers', sa.Column('village', sa.String(length=100), nullable=True))
    op.add_column('customers', sa.Column('taluka', sa.String(length=100), nullable=True))
    op.add_column('customers', sa.Column('district', sa.String(length=100), nullable=True))
    op.add_column('customers', sa.Column('state', sa.String(length=100), nullable=True))
    op.add_column('customers', sa.Column('pincode', sa.String(length=20), nullable=True))
    op.add_column('customers', sa.Column('notes', sa.Text(), nullable=True))
    op.add_column('customers', sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False))

    # 2. Add Unique constraint and indexes
    op.create_unique_constraint('uq_customers_org_code', 'customers', ['organization_id', 'code'])
    op.create_index('ix_customers_org_code', 'customers', ['organization_id', 'code'])
    op.create_index('ix_customers_org_type', 'customers', ['organization_id', 'customer_type'])


def downgrade() -> None:
    op.drop_index('ix_customers_org_type', table_name='customers')
    op.drop_index('ix_customers_org_code', table_name='customers')
    op.drop_constraint('uq_customers_org_code', 'customers', type_='unique')
    op.drop_column('customers', 'is_active')
    op.drop_column('customers', 'notes')
    op.drop_column('customers', 'pincode')
    op.drop_column('customers', 'state')
    op.drop_column('customers', 'district')
    op.drop_column('customers', 'taluka')
    op.drop_column('customers', 'village')
    op.drop_column('customers', 'alternate_phone')
    op.drop_column('customers', 'customer_type')
    op.drop_column('customers', 'code')
