"""Phase 6: User Registration ID, Platform SYSTEM Organization, and RBAC Invariants

Revision ID: 018_user_registration_id_and_super_admin
Revises: 017_temperature_monitoring_and_alerts
Create Date: 2026-03-04 10:00:00.000000

"""
import uuid
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '018_user_registration_id_and_super_admin'
down_revision: Union[str, None] = '017_temperature_monitoring_and_alerts'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SYSTEM_ORG_ID = uuid.UUID('00000000-0000-0000-0000-000000000001')
SYSTEM_ORG_CODE = 'SYSTEM'
SYSTEM_ORG_NAME = 'ColdChain360 Platform Administration'


def upgrade() -> None:
    conn = op.get_bind()

    # 1. Atomic PostgreSQL Sequence for user registration IDs
    op.execute("CREATE SEQUENCE IF NOT EXISTS user_registration_id_seq START WITH 1 INCREMENT BY 1;")

    # 2. Add registration_id as NULLABLE initially to allow deterministic backfill
    op.add_column('users', sa.Column('registration_id', sa.String(length=32), nullable=True))

    # 3. Conflict-Safe SYSTEM Organization Provisioning
    by_id = conn.execute(
        sa.text("SELECT id, code FROM organizations WHERE id = :id"),
        {"id": SYSTEM_ORG_ID}
    ).fetchone()
    by_code = conn.execute(
        sa.text("SELECT id, code FROM organizations WHERE code = :code"),
        {"code": SYSTEM_ORG_CODE}
    ).fetchone()

    if by_id and by_id.code != SYSTEM_ORG_CODE:
        raise RuntimeError(
            f"Migration 018 halted: Reserved UUID {SYSTEM_ORG_ID} is already in use by organization code '{by_id.code}'."
        )
    if by_code and by_code.id != SYSTEM_ORG_ID:
        raise RuntimeError(
            f"Migration 018 halted: Organization code 'SYSTEM' is already in use by organization ID {by_code.id}."
        )

    if not by_id and not by_code:
        conn.execute(
            sa.text("""
                INSERT INTO organizations (id, name, code, status, created_at, updated_at)
                VALUES (:id, :name, :code, 'ACTIVE', NOW(), NOW())
            """),
            {"id": SYSTEM_ORG_ID, "name": SYSTEM_ORG_NAME, "code": SYSTEM_ORG_CODE}
        )

    # 4. Deterministic Dynamic Backfill for ALL existing users (created_at ASC, id ASC)
    op.execute("""
        DO $$
        DECLARE
            rec RECORD;
            seq_val BIGINT;
        BEGIN
            FOR rec IN 
                SELECT id FROM users 
                WHERE registration_id IS NULL 
                ORDER BY created_at ASC, id ASC 
                FOR UPDATE 
            LOOP
                seq_val := nextval('user_registration_id_seq');
                UPDATE users
                SET registration_id = 'CC360-USR-' || LPAD(seq_val::text, 6, '0')
                WHERE id = rec.id;
            END LOOP;
        END $$;
    """)

    # 5. Fail-Fast Verification: Guarantee zero unassigned records
    unassigned = conn.execute(
        sa.text("SELECT COUNT(*) FROM users WHERE registration_id IS NULL")
    ).scalar()
    if unassigned and unassigned > 0:
        raise RuntimeError(f"Migration 018 halted: {unassigned} user(s) have unassigned registration_id.")

    # 6. Single Unique Constraint (Backing B-tree index created automatically by Postgres)
    op.alter_column('users', 'registration_id', nullable=False)
    op.create_unique_constraint('uq_users_registration_id', 'users', ['registration_id'])

    # 7. Sequence Alignment: Extract max numeric suffix and synchronize safely
    op.execute("""
        DO $$
        DECLARE
            max_num BIGINT;
            cur_seq BIGINT;
            is_called_val BOOLEAN;
        BEGIN
            SELECT COALESCE(
                MAX(NULLIF(SUBSTRING(registration_id FROM 'CC360-USR-([0-9]+)'), '')::BIGINT),
                0
            ) INTO max_num FROM users;

            SELECT last_value, is_called INTO cur_seq, is_called_val FROM user_registration_id_seq;

            IF max_num = 0 THEN
                IF NOT is_called_val THEN
                    PERFORM setval('user_registration_id_seq', 1, false);
                END IF;
            ELSE
                IF cur_seq <= max_num OR NOT is_called_val THEN
                    PERFORM setval('user_registration_id_seq', GREATEST(max_num, cur_seq), true);
                END IF;
            END IF;
        END $$;
    """)

    # 8. PostgreSQL Role & Invariant Check Constraints
    op.create_check_constraint(
        'ck_users_role_valid',
        'users',
        "role IN ('SUPER_ADMIN', 'OWNER', 'WAREHOUSE_MANAGER', 'STAFF', 'CUSTOMER')"
    )
    op.create_check_constraint(
        'ck_users_super_admin_org',
        'users',
        "(role != 'SUPER_ADMIN') OR (organization_id = '00000000-0000-0000-0000-000000000001'::uuid)"
    )
    op.create_check_constraint(
        'ck_users_system_org_role',
        'users',
        "(organization_id != '00000000-0000-0000-0000-000000000001'::uuid) OR (role = 'SUPER_ADMIN')"
    )


def downgrade() -> None:
    conn = op.get_bind()

    # 1. PRE-CHECK: Dynamic Catalog Foreign-Key Dependency Inspection
    # Must inspect BEFORE executing any destructive operations
    catalog_fk_query = sa.text("""
        SELECT DISTINCT
            quote_ident(n.nspname) || '.' || quote_ident(cl.relname) AS qualified_table,
            quote_ident(att.attname) AS quoted_column
        FROM pg_constraint con
        JOIN pg_class cl ON con.conrelid = cl.oid
        JOIN pg_namespace n ON cl.relnamespace = n.oid
        JOIN pg_class conf ON con.confrelid = conf.oid
        JOIN pg_namespace conf_n ON conf.relnamespace = conf_n.oid
        CROSS JOIN LATERAL generate_subscripts(con.conkey, 1) AS idx
        JOIN pg_attribute att ON att.attrelid = con.conrelid AND att.attnum = con.conkey[idx]
        JOIN pg_attribute conf_att ON conf_att.attrelid = con.confrelid AND conf_att.attnum = con.confkey[idx]
        WHERE conf_n.nspname = current_schema()
          AND conf.relname = 'organizations'
          AND conf_att.attname = 'id'
          AND con.contype = 'f';
    """)
    fk_deps = conn.execute(catalog_fk_query).fetchall()

    for row in fk_deps:
        qualified_table = row.qualified_table
        quoted_column = row.quoted_column
        check_query = sa.text(f"SELECT COUNT(*) FROM {qualified_table} WHERE {quoted_column} = :org_id")
        dep_count = conn.execute(check_query, {"org_id": SYSTEM_ORG_ID}).scalar()
        if dep_count and dep_count > 0:
            raise RuntimeError(
                f"Downgrade halted: Dependent table {qualified_table} has {dep_count} record(s) referencing the SYSTEM organization ({SYSTEM_ORG_ID}). "
                "Deliberate manual cleanup of dependent records is required before SYSTEM organization can be removed. No changes were made."
            )

    # 2. Drop check constraints
    op.drop_constraint('ck_users_system_org_role', 'users', type_='check')
    op.drop_constraint('ck_users_super_admin_org', 'users', type_='check')
    op.drop_constraint('ck_users_role_valid', 'users', type_='check')

    # 3. Drop single unique constraint
    op.drop_constraint('uq_users_registration_id', 'users', type_='unique')

    # 4. Drop column registration_id
    op.drop_column('users', 'registration_id')

    # 5. Drop sequence
    op.execute("DROP SEQUENCE IF EXISTS user_registration_id_seq;")

    # 6. Delete empty SYSTEM organization
    op.execute(
        sa.text("DELETE FROM organizations WHERE id = :org_id AND code = 'SYSTEM'"),
        {"org_id": SYSTEM_ORG_ID}
    )
