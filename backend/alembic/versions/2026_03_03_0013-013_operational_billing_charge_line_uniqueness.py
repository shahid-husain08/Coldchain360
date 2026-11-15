"""Phase 4C.3.2.4: Add partial unique index on billing_charge_lines for active events

Revision ID: 013_operational_billing_charge_line_uniqueness
Revises: 012_billing_event_quantity_integrity
Create Date: 2026-03-03 18:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '013_operational_billing_charge_line_uniqueness'
down_revision: Union[str, None] = '012_billing_event_quantity_integrity'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Pre-validation: Verify no pre-existing rows violate the partial unique index
    bind = op.get_bind()
    try:
        duplicate_rows = bind.execute(
            sa.text(
                "SELECT organization_id, billable_event_id, COUNT(*) as cnt "
                "FROM billing_charge_lines "
                "WHERE billable_event_id IS NOT NULL AND status != 'CANCELLED' "
                "GROUP BY organization_id, billable_event_id "
                "HAVING COUNT(*) > 1"
            )
        ).fetchall()
        if duplicate_rows:
            raise RuntimeError(
                f"Migration 013 aborted: Found {len(duplicate_rows)} duplicate active charge line(s) "
                f"for the same billable event. Manual reconciliation required before applying unique index."
            )
    except Exception as exc:
        # If running in offline mode or table does not exist yet, allow fallback
        if "duplicate active charge line" in str(exc):
            raise

    # 2. Create partial unique index
    op.create_index(
        "uq_charge_lines_active_event",
        "billing_charge_lines",
        ["organization_id", "billable_event_id"],
        unique=True,
        postgresql_where=sa.text("billable_event_id IS NOT NULL AND status != 'CANCELLED'"),
        sqlite_where=sa.text("billable_event_id IS NOT NULL AND status != 'CANCELLED'"),
    )


def downgrade() -> None:
    op.drop_index("uq_charge_lines_active_event", table_name="billing_charge_lines")

