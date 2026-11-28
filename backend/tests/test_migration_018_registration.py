import uuid
import re
import pytest
from sqlalchemy import select, func, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError

from app.core import security
import app.models as models

SYSTEM_ORG_ID = uuid.UUID('00000000-0000-0000-0000-000000000001')


def test_registration_id_regex_and_scale():
    """Verify that Registration ID regex supports 6 digits minimum and expands above 999999."""
    pattern = r"^CC360-USR-\d{6,}$"

    # Standard 6-digit IDs
    assert re.match(pattern, "CC360-USR-000001")
    assert re.match(pattern, "CC360-USR-000042")
    assert re.match(pattern, "CC360-USR-999999")

    # Scale beyond 999,999 (7 digits, 8 digits, etc.)
    assert re.match(pattern, "CC360-USR-1000000")
    assert re.match(pattern, "CC360-USR-12345678")

    # Invalid formats
    assert not re.match(pattern, "CC360-USR-12345")  # Less than 6 digits
    assert not re.match(pattern, "USR-000001")
    assert not re.match(pattern, "CC360-000001")
    assert not re.match(pattern, "CC360-USR-000001-A")


@pytest.mark.asyncio
async def test_check_constraint_super_admin_must_belong_to_system_org(test_db: AsyncSession):
    """Enforce ck_users_super_admin_org: SUPER_ADMIN cannot be in tenant org."""
    tenant_org = models.Organization(
        name="Tenant One",
        code="TENANT1",
        status=models.OrganizationStatus.ACTIVE,
    )
    test_db.add(tenant_org)
    await test_db.flush()

    illegal_super_admin = models.User(
        organization_id=tenant_org.id,  # Illegal: not SYSTEM_ORG_ID
        email="illegal_sa@tenant1.com",
        password_hash=security.hash_password("Password#2026"),
        full_name="Illegal SA",
        role=models.UserRole.SUPER_ADMIN,
        registration_id="CC360-USR-999001",
    )
    test_db.add(illegal_super_admin)

    with pytest.raises(IntegrityError):
        await test_db.commit()

    await test_db.rollback()


@pytest.mark.asyncio
async def test_check_constraint_system_org_cannot_have_tenant_roles(test_db: AsyncSession):
    """Enforce ck_users_system_org_role: non-SUPER_ADMIN cannot be in SYSTEM org."""
    sys_org = models.Organization(
        id=SYSTEM_ORG_ID,
        name="ColdChain360 Platform Administration",
        code="SYSTEM",
        status=models.OrganizationStatus.ACTIVE,
    )
    test_db.add(sys_org)
    await test_db.flush()

    illegal_staff = models.User(
        organization_id=SYSTEM_ORG_ID,  # SYSTEM org
        email="staff_system@coldchain360.platform",
        password_hash=security.hash_password("Password#2026"),
        full_name="Illegal Staff",
        role=models.UserRole.STAFF,  # Illegal in SYSTEM org
        registration_id="CC360-USR-999002",
    )
    test_db.add(illegal_staff)

    with pytest.raises(IntegrityError):
        await test_db.commit()

    await test_db.rollback()


@pytest.mark.asyncio
async def test_unique_constraint_on_registration_id(test_db: AsyncSession):
    """Enforce uq_users_registration_id uniqueness constraint."""
    tenant_org = models.Organization(
        name="Tenant Two",
        code="TENANT2",
        status=models.OrganizationStatus.ACTIVE,
    )
    test_db.add(tenant_org)
    await test_db.flush()

    user1 = models.User(
        organization_id=tenant_org.id,
        email="user1@tenant2.com",
        password_hash=security.hash_password("Password#2026"),
        full_name="User One",
        role=models.UserRole.STAFF,
        registration_id="CC360-USR-000100",
    )
    user2 = models.User(
        organization_id=tenant_org.id,
        email="user2@tenant2.com",
        password_hash=security.hash_password("Password#2026"),
        full_name="User Two",
        role=models.UserRole.STAFF,
        registration_id="CC360-USR-000100",  # Duplicate registration_id
    )
    test_db.add_all([user1, user2])

    with pytest.raises(IntegrityError):
        await test_db.commit()

    await test_db.rollback()
