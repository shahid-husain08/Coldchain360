"""
ColdChain360 — Dedicated Super Admin CLI Bootstrap Utility
==========================================================
Securely provisions or reactivates platform-level SUPER_ADMIN accounts in the SYSTEM organization.

Guarantees:
1. Concurrency safe: Serialized via PostgreSQL transaction-level advisory lock (3600002).
2. Identity safe: Rejects email conflicts with non-Super-Admin accounts without mutation.
3. Reactivation safe: Inactive Super Admin accounts require explicit --reactivate flag.
4. Single atomic transaction: Sequence allocation, hashing, and insertion occur in one transaction.
5. Zero credential leaks: Never prints or logs plaintext passwords.
"""
import sys
import os
import uuid
import asyncio
import getpass
import argparse
from datetime import datetime, timezone
from typing import Optional

# Ensure backend directory is in sys.path
BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from sqlalchemy import select, func, update, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker

from app.core.config import settings
from app.core import security
from app.models.organization import Organization, User
from app.models.enums import UserRole, OrganizationStatus

SYSTEM_ORG_ID = uuid.UUID('00000000-0000-0000-0000-000000000001')
SYSTEM_ORG_CODE = 'SYSTEM'
BOOTSTRAP_LOCK_ID = 3600002


async def bootstrap_super_admin(
    email: str,
    full_name: str,
    password_input: Optional[str] = None,
    reactivate: bool = False,
    allow_additional: bool = False,
    db_url: Optional[str] = None,
    engine=None
) -> int:
    own_engine = engine is None
    target_engine = engine or create_async_engine(db_url or settings.DATABASE_URL, echo=False)
    session_factory = async_sessionmaker(bind=target_engine, class_=AsyncSession, expire_on_commit=False)

    normalized_email = email.strip().lower()
    normalized_name = full_name.strip()

    is_postgres = False
    try:
        if target_engine.dialect.name == "postgresql":
            is_postgres = True
    except Exception:
        pass

    try:
        async with session_factory() as db:
            async with db.begin():
                # 1. Acquire transaction advisory lock on PostgreSQL
                if is_postgres:
                    await db.execute(select(func.pg_advisory_xact_lock(BOOTSTRAP_LOCK_ID)))

                # 2. Verify SYSTEM organization exists
                sys_org_res = await db.execute(
                    select(Organization).where(
                        Organization.id == SYSTEM_ORG_ID,
                        Organization.code == SYSTEM_ORG_CODE
                    )
                )
                sys_org = sys_org_res.scalar_one_or_none()
                if not sys_org:
                    print(
                        f"[ERROR] Platform SYSTEM organization ({SYSTEM_ORG_ID}) does not exist. "
                        "Please run migration 018 before bootstrapping Super Admin.",
                        file=sys.stderr
                    )
                    return 1

                if sys_org.status != OrganizationStatus.ACTIVE:
                    print("[ERROR] Platform SYSTEM organization is not in ACTIVE status.", file=sys.stderr)
                    return 1

                # 3. Email conflict check across ALL accounts in the database
                user_res = await db.execute(
                    select(User).where(User.email == normalized_email)
                )
                existing_user = user_res.scalar_one_or_none()

                if existing_user:
                    # Disallow altering any non-Super-Admin account or any account in another organization
                    if existing_user.organization_id != SYSTEM_ORG_ID or existing_user.role != UserRole.SUPER_ADMIN:
                        print(
                            f"[ERROR] Email '{normalized_email}' already belongs to an existing account "
                            f"(Role: {existing_user.role.value}, Organization: {existing_user.organization_id}). "
                            "Non-Super-Admin accounts cannot be converted to Super Admin. Aborting without changes.",
                            file=sys.stderr
                        )
                        return 1

                    # Account is an existing Super Admin in SYSTEM
                    if existing_user.is_active:
                        print(
                            f"[INFO] Active Super Admin account with email '{normalized_email}' already exists "
                            f"(Registration ID: {existing_user.registration_id}). No action taken."
                        )
                        return 0

                    # Account is inactive
                    if not reactivate:
                        print(
                            f"[WARNING] An INACTIVE Super Admin account with email '{normalized_email}' exists "
                            f"(Registration ID: {existing_user.registration_id}). "
                            "To reactivate this account, re-run with '--reactivate'. Aborting without changes.",
                            file=sys.stderr
                        )
                        return 1

                    # Operator explicitly passed --reactivate
                    raw_password = password_input
                    if not raw_password:
                        raw_password = getpass.getpass(f"Enter new password for reactivating '{normalized_email}': ")

                    try:
                        security.validate_password_complexity(raw_password)
                    except ValueError as err:
                        print(f"[ERROR] Password complexity validation failed: {err}", file=sys.stderr)
                        return 1

                    hashed = security.hash_password(raw_password)
                    existing_user.password_hash = hashed
                    existing_user.is_active = True
                    existing_user.full_name = normalized_name or existing_user.full_name

                    print(
                        f"[SUCCESS] Successfully reactivated Super Admin account '{normalized_email}' "
                        f"(Registration ID: {existing_user.registration_id})."
                    )
                    return 0

                # 4. If email does not exist anywhere, check if any active Super Admin exists
                count_res = await db.execute(
                    select(func.count()).select_from(User).where(
                        User.organization_id == SYSTEM_ORG_ID,
                        User.role == UserRole.SUPER_ADMIN,
                        User.is_active.is_(True)
                    )
                )
                active_super_admins = count_res.scalar() or 0

                if active_super_admins > 0 and not allow_additional:
                    print(
                        f"[INFO] Platform already has {active_super_admins} active Super Admin account(s). "
                        "To provision an additional Super Admin, re-run with '--allow-additional'. No action taken."
                    )
                    return 0

                # 5. Prompt for password if not provided via environment or parameter
                raw_password = password_input
                if not raw_password:
                    raw_password = getpass.getpass(f"Enter password for new Super Admin '{normalized_email}': ")
                    confirm_password = getpass.getpass("Confirm password: ")
                    if raw_password != confirm_password:
                        print("[ERROR] Passwords do not match. Aborting.", file=sys.stderr)
                        return 1

                try:
                    security.validate_password_complexity(raw_password)
                except ValueError as err:
                    print(f"[ERROR] Password complexity validation failed: {err}", file=sys.stderr)
                    return 1

                hashed = security.hash_password(raw_password)

                # 6. Allocate permanent Registration ID from sequence
                if is_postgres:
                    seq_val = await db.scalar(select(func.nextval('user_registration_id_seq')))
                else:
                    count = await db.scalar(select(func.count()).select_from(User)) or 0
                    seq_val = count + 1
                reg_id = f"CC360-USR-{seq_val:06d}"

                # 7. Create User record
                new_user = User(
                    id=uuid.uuid4(),
                    organization_id=SYSTEM_ORG_ID,
                    email=normalized_email,
                    password_hash=hashed,
                    full_name=normalized_name,
                    role=UserRole.SUPER_ADMIN,
                    is_active=True,
                    registration_id=reg_id,
                )
                db.add(new_user)

                print(
                    f"[SUCCESS] Successfully provisioned Super Admin account '{normalized_email}' "
                    f"(Registration ID: {reg_id})."
                )
                return 0
    finally:
        if own_engine:
            await target_engine.dispose()


def main():
    parser = argparse.ArgumentParser(description="ColdChain360 Super Admin CLI Bootstrap Utility")
    parser.add_argument(
        "--email",
        default=os.getenv("BOOTSTRAP_SUPER_ADMIN_EMAIL") or os.getenv("SUPER_ADMIN_EMAIL") or "admin@coldchain360.platform",
        help="Super Admin email address (default: BOOTSTRAP_SUPER_ADMIN_EMAIL / SUPER_ADMIN_EMAIL or admin@coldchain360.platform)"
    )
    parser.add_argument(
        "--name", "--full-name",
        dest="name",
        default=os.getenv("BOOTSTRAP_SUPER_ADMIN_NAME") or os.getenv("SUPER_ADMIN_NAME") or "System Administrator",
        help="Super Admin full name (default: BOOTSTRAP_SUPER_ADMIN_NAME / SUPER_ADMIN_NAME or System Administrator)"
    )
    parser.add_argument(
        "--reactivate",
        action="store_true",
        help="Explicitly allow reactivating an existing inactive Super Admin account"
    )
    parser.add_argument(
        "--allow-additional",
        action="store_true",
        help="Explicitly permit creating an additional Super Admin when an active one already exists"
    )
    parser.add_argument(
        "--db-url",
        default=None,
        help="Database URL (defaults to settings.DATABASE_URL)"
    )

    args = parser.parse_args()
    env_password = os.getenv("BOOTSTRAP_SUPER_ADMIN_PASSWORD") or os.getenv("SUPER_ADMIN_PASSWORD")

    exit_code = asyncio.run(
        bootstrap_super_admin(
            email=args.email,
            full_name=args.name,
            password_input=env_password,
            reactivate=args.reactivate,
            allow_additional=args.allow_additional,
            db_url=args.db_url
        )
    )
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
