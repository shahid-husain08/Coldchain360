"""
Cleanup script for confirmed disposable test customer users.
Scope: Exclusively removes test fixture users created during concurrency test runs
matching the pattern 'cust_conc_%@test.com' prior to Migration 008 execution.

SAFETY INVARIANTS:
1. Never deletes users without the explicit test prefix 'cust_conc_'.
2. Never deletes users with production or non-test email domains.
3. Requires explicit confirmation unless --force flag is passed.
"""
import sys
import asyncio
import asyncpg
import os

DATABASE_URL = os.getenv(
    "DATABASE_URL_RAW",
    "postgresql://postgres:postgres_dev_password@localhost:5432/coldchain360_db"
)


async def cleanup_test_users(force: bool = False):
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        # Audit candidate test users
        query = """
            SELECT id, email, organization_id, role, created_at 
            FROM users 
            WHERE role = 'CUSTOMER' 
              AND email LIKE 'cust_conc_%@test.com'
        """
        rows = await conn.fetch(query)
        print(f"Found {len(rows)} confirmed disposable test customer user(s):")
        for r in rows:
            print(f"  - ID: {r['id']} | Email: {r['email']} | Org: {r['organization_id']}")

        if not rows:
            print("No disposable test customer users found. Database is clean.")
            return

        if not force:
            confirm = input(f"\nAre you sure you want to delete these {len(rows)} test fixture user(s)? [y/N]: ")
            if confirm.lower() != 'y':
                print("Aborted by user. Zero users deleted.")
                return

        delete_query = """
            DELETE FROM users 
            WHERE role = 'CUSTOMER' 
              AND email LIKE 'cust_conc_%@test.com'
        """
        result = await conn.execute(delete_query)
        print(f"Successfully cleaned up: {result}")
    finally:
        await conn.close()


if __name__ == "__main__":
    force_flag = "--force" in sys.argv
    asyncio.run(cleanup_test_users(force=force_flag))
