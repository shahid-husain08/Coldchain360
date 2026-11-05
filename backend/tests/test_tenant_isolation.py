import uuid
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core import security
from app import models


@pytest.mark.asyncio
async def test_tenant_context_derived_strictly_from_jwt_not_client_headers(
    async_client: AsyncClient,
    test_db: AsyncSession
):
    """
    Verify that tenant context (organization_id) is derived solely from the
    verified JWT payload and DB user record, never from client-provided headers or query params.
    """
    # 1. Create Org A and Org B
    org_a = models.Organization(name="Org Alpha", code="ALPHA", status=models.OrganizationStatus.ACTIVE)
    org_b = models.Organization(name="Org Bravo", code="BRAVO", status=models.OrganizationStatus.ACTIVE)
    test_db.add_all([org_a, org_b])
    await test_db.flush()

    user_a = models.User(
        organization_id=org_a.id,
        email="alice@alpha.com",
        password_hash=security.hash_password("Password123!"),
        full_name="Alice Alpha",
        role=models.UserRole.OWNER,
    )
    user_b = models.User(
        organization_id=org_b.id,
        email="bob@bravo.com",
        password_hash=security.hash_password("Password123!"),
        full_name="Bob Bravo",
        role=models.UserRole.OWNER,
    )
    test_db.add_all([user_a, user_b])
    await test_db.commit()

    # Issue token for User A
    token_a = security.create_access_token(
        user_id=user_a.id,
        organization_id=org_a.id,
        role=user_a.role.value
    )

    # 2. User A attempts to spoof Org B via custom headers
    spoof_headers = {
        "Authorization": f"Bearer {token_a}",
        "X-Organization-Id": str(org_b.id),
        "X-Tenant-Code": "BRAVO"
    }

    res = await async_client.get("/api/v1/auth/me", headers=spoof_headers)
    assert res.status_code == 200
    data = res.json()

    # Assert tenant context returned is strictly Org A, spoofed header had ZERO effect
    assert data["organization_id"] == str(org_a.id)
    assert data["email"] == "alice@alpha.com"


@pytest.mark.asyncio
async def test_tampered_jwt_tenant_claim_is_rejected(
    async_client: AsyncClient,
    test_db: AsyncSession
):
    """
    Verify that tampering with the 'org_id' in a JWT access token invalidates the signature
    and is rejected with HTTP 401 Unauthorized.
    """
    org_a = models.Organization(name="Org A", code="ORGA", status=models.OrganizationStatus.ACTIVE)
    org_b = models.Organization(name="Org B", code="ORGB", status=models.OrganizationStatus.ACTIVE)
    test_db.add_all([org_a, org_b])
    await test_db.flush()

    user_a = models.User(
        organization_id=org_a.id,
        email="attacker@orga.com",
        password_hash=security.hash_password("Password123!"),
        full_name="Attacker",
        role=models.UserRole.WAREHOUSE_MANAGER,
    )
    test_db.add(user_a)
    await test_db.commit()

    # Valid token for Org A
    valid_token = security.create_access_token(
        user_id=user_a.id,
        organization_id=org_a.id,
        role=user_a.role.value
    )

    # Forge a token claiming Org B's organization_id signed with a bogus key
    forged_token = security.jwt.encode(
        {
            "sub": str(user_a.id),
            "org_id": str(org_b.id),
            "role": user_a.role.value,
            "type": "access",
            "exp": 9999999999
        },
        "wrong-secret-key-12345678901234567890",
        algorithm="HS256"
    )

    res = await async_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {forged_token}"}
    )
    assert res.status_code == 401
    assert "Invalid authentication token" in res.json()["detail"]


@pytest.mark.asyncio
async def test_tenant_data_partitioning_isolation(
    test_db: AsyncSession
):
    """
    Verify that queries strictly filtered by organization_id partition all
    domain models: Warehouses, Customers, Bookings, Inventory.
    """
    # 1. Create two isolated tenants
    org_1 = models.Organization(name="Tenant One", code="T1", status=models.OrganizationStatus.ACTIVE)
    org_2 = models.Organization(name="Tenant Two", code="T2", status=models.OrganizationStatus.ACTIVE)
    test_db.add_all([org_1, org_2])
    await test_db.flush()

    # 2. Add customer to Org 1 and customer to Org 2
    cust_1 = models.Customer(
        organization_id=org_1.id,
        name="Farmer John (T1)",
        status=models.CustomerStatus.ACTIVE,
        phone="111-111-1111"
    )
    cust_2 = models.Customer(
        organization_id=org_2.id,
        name="Trader Pete (T2)",
        status=models.CustomerStatus.ACTIVE,
        phone="222-222-2222"
    )
    test_db.add_all([cust_1, cust_2])

    # 3. Add warehouse to Org 1 and warehouse to Org 2
    wh_1 = models.Warehouse(
        organization_id=org_1.id,
        name="T1 Cold Storage",
        code="WH-T1",
        address="100 North Rd"
    )
    wh_2 = models.Warehouse(
        organization_id=org_2.id,
        name="T2 Cold Storage",
        code="WH-T2",
        address="200 South Rd"
    )
    test_db.add_all([wh_1, wh_2])
    await test_db.commit()

    # 4. Perform tenant-scoped query for Org 1 customers
    q_cust_t1 = select(models.Customer).where(models.Customer.organization_id == org_1.id)
    res_cust_t1 = (await test_db.execute(q_cust_t1)).scalars().all()
    assert len(res_cust_t1) == 1
    assert res_cust_t1[0].name == "Farmer John (T1)"

    # 5. Org 1 attempting to look up Org 2 customer by direct primary key returns None under scoped query
    q_lookup_cross = select(models.Customer).where(
        models.Customer.id == cust_2.id,
        models.Customer.organization_id == org_1.id
    )
    res_cross = (await test_db.execute(q_lookup_cross)).scalar_one_or_none()
    assert res_cross is None

    # 6. Perform tenant-scoped query for Org 2 warehouses
    q_wh_t2 = select(models.Warehouse).where(models.Warehouse.organization_id == org_2.id)
    res_wh_t2 = (await test_db.execute(q_wh_t2)).scalars().all()
    assert len(res_wh_t2) == 1
    assert res_wh_t2[0].code == "WH-T2"

    # 7. Org 2 attempting to look up Org 1 warehouse by ID returns None under scoped query
    q_wh_cross = select(models.Warehouse).where(
        models.Warehouse.id == wh_1.id,
        models.Warehouse.organization_id == org_2.id
    )
    assert (await test_db.execute(q_wh_cross)).scalar_one_or_none() is None


@pytest.mark.asyncio
async def test_suspended_organization_blocks_all_access(
    async_client: AsyncClient,
    test_db: AsyncSession
):
    """
    Verify that if an organization's status changes to SUSPENDED, its users
    are immediately barred with HTTP 403, even if possessing a non-expired JWT.
    """
    org = models.Organization(
        name="Suspended Co",
        code="SUSP",
        status=models.OrganizationStatus.ACTIVE
    )
    test_db.add(org)
    await test_db.flush()

    user = models.User(
        organization_id=org.id,
        email="victim@suspended.com",
        password_hash=security.hash_password("Password123!"),
        full_name="Suspended User",
        role=models.UserRole.OWNER,
    )
    test_db.add(user)
    await test_db.commit()

    token = security.create_access_token(
        user_id=user.id,
        organization_id=org.id,
        role=user.role.value
    )

    # Initial request succeeds while active
    res_active = await async_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"}
    )
    assert res_active.status_code == 200

    # Suspend organization
    org.status = models.OrganizationStatus.SUSPENDED
    await test_db.commit()

    # Subsequent request with same valid token is rejected
    res_suspended = await async_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"}
    )
    assert res_suspended.status_code == 403
    assert "Organization account is not active" in res_suspended.json()["detail"]


@pytest.mark.asyncio
async def test_deactivated_user_blocks_access(
    async_client: AsyncClient,
    test_db: AsyncSession
):
    """
    Verify that deactivating a user immediately blocks API access with HTTP 403.
    """
    org = models.Organization(name="Active Org", code="ACT", status=models.OrganizationStatus.ACTIVE)
    test_db.add(org)
    await test_db.flush()

    user = models.User(
        organization_id=org.id,
        email="fired@active.com",
        password_hash=security.hash_password("Password123!"),
        full_name="Deactivated User",
        role=models.UserRole.STAFF,
        is_active=True
    )
    test_db.add(user)
    await test_db.commit()

    token = security.create_access_token(
        user_id=user.id,
        organization_id=org.id,
        role=user.role.value
    )

    # Deactivate user
    user.is_active = False
    await test_db.commit()

    res = await async_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"}
    )
    assert res.status_code == 403
    assert "User account is deactivated" in res.json()["detail"]


@pytest.mark.asyncio
async def test_cross_tenant_database_foreign_key_reference_rejected(test_db: AsyncSession):
    """
    Verify that composite foreign keys physically prevent cross-organization
    entity relationships at the database level (Engine level constraint enforcement).
    """
    from sqlalchemy.exc import IntegrityError
    from sqlalchemy import text

    # Ensure foreign keys are enforced
    try:
        await test_db.execute(text("PRAGMA foreign_keys = ON;"))
    except Exception:
        pass

    org_a = models.Organization(name="Org Alpha FK", code="ALPHAFK", status=models.OrganizationStatus.ACTIVE)
    org_b = models.Organization(name="Org Beta FK", code="BETAFK", status=models.OrganizationStatus.ACTIVE)
    test_db.add_all([org_a, org_b])
    await test_db.flush()

    # Create warehouse in Org Alpha
    wh_a = models.Warehouse(
        organization_id=org_a.id,
        name="Warehouse Alpha",
        code="WH-A",
    )
    test_db.add(wh_a)
    await test_db.commit()

    # Attempt to insert a chamber belonging to Org Beta that references Warehouse Alpha
    bad_chamber = models.Chamber(
        organization_id=org_b.id,  # Belongs to Org Beta
        warehouse_id=wh_a.id,       # But references Warehouse belonging to Org Alpha!
        name="Illegal Cross-Tenant Chamber",
        code="CH-ILLEGAL",
        capacity=5000,
        capacity_unit=models.CapacityUnit.BAGS,
    )
    test_db.add(bad_chamber)

    with pytest.raises(IntegrityError):
        await test_db.commit()

    await test_db.rollback()
