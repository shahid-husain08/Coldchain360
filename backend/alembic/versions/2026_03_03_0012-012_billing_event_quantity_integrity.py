"""Phase 4C.2.2: Add quantity sign check constraint to billable_events

Revision ID: 012_billing_event_quantity_integrity
Revises: 011_billing_events_and_runs
Create Date: 2026-03-03 16:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '012_billing_event_quantity_integrity'
down_revision: Union[str, None] = '011_billing_events_and_runs'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Pre-validation: Verify no pre-existing rows violate the constraint
    bind = op.get_bind()
    # Check if table exists (in fresh setups table will exist because 011 runs first)
    try:
        invalid_rows_count = bind.execute(
            sa.text(
                "SELECT COUNT(*) FROM billable_events "
                "WHERE NOT ("
                "(event_type = 'HANDLING_REVERSAL' AND quantity < 0) OR "
                "(event_type != 'HANDLING_REVERSAL' AND quantity > 0)"
                ")"
            )
        ).scalar()
        if invalid_rows_count and invalid_rows_count > 0:
            raise RuntimeError(
                f"Migration 012 aborted: Found {invalid_rows_count} pre-existing billable_events row(s) "
                f"violating the quantity sign constraint. Manual audit required before applying constraint."
            )
    except Exception as exc:
        # If running in an offline mode or table does not exist yet, allow fallback
        if "no such table" not in str(exc).lower() and "does not exist" not in str(exc).lower():
            if isinstance(exc, RuntimeError):
                raise
            pass

    # 2. Add check constraint
    op.create_check_constraint(
        'chk_billable_events_quantity_sign',
        'billable_events',
        "((event_type = 'HANDLING_REVERSAL' AND quantity < 0) OR (event_type != 'HANDLING_REVERSAL' AND quantity > 0))"
    )


def downgrade() -> None:
    op.drop_constraint('chk_billable_events_quantity_sign', 'billable_events', type_='check')
