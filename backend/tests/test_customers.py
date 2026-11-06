import uuid
from decimal import Decimal
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app import models
from app.core import security


async def create_tenant_and_user(
    db: AsyncSession,
    org_code: str = "CUST_ORG",
    org_name: str = "Customer Test Org",
    user_email: str = "cust_admin@test.com",
    role: models.UserRole = models.UserRole.OWNER,
) -> tuple[models.Organization, models.User, str]:
    """Helper to seed an organization, a user with the requested role, and return an access token."""
    org = models.Organization(
        name=org_name,
        code=org_code,
        status=models.OrganizationStatus.ACTIVE,
    )
    db.add(org)
    await db.flush()

    cust_id = None
    if role == models.UserRole.CUSTOMER:
        cust_rec = models.Customer(
            organization_id=org.id,
            name=f"Customer {org_code}",
            code=f"CUST-{org_code}",
            customer_type=models.CustomerType.FARMER,
            phone="9876543210",
            is_active=True,
            status=models.CustomerStatus.ACTIVE,
        )
        db.add(cust_rec)
        await db.flush()
        cust_id = cust_rec.id

    user = models.User(
        organization_id=org.id,
        customer_id=cust_id,
        email=user_email,
        password_hash=security.hash_password("Password123!"),
        full_name=f"User {org_code}",
        role=role,
        is_active=True,
    )
    db.add(user)
    await db.commit()

    token = security.create_access_token(
        user_id=user.id,
        organization_id=org.id,
        role=user.role.value,
    )
    return org, user, token


# ============================================================================
# Scenario 1: Create Customer Successfully
# ============================================================================

@pytest.mark.asyncio
async def test_create_customer_success(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """Verify customer creation with explicit and auto-generated codes, phone and email normalization."""
    org, user, token = await create_tenant_and_user(test_db, "ORG_C1", "Org C1", "user1@c1.com")
    auth_header = {"Authorization": f"Bearer {token}"}

    # 1. Create with explicit code and address attributes
    payload1 = {
        "name": "Ramesh Patel",
        "code": "CUST-RP01",
        "customer_type": "FARMER",
        "phone": "+91 98765-43210",
        "alternate_phone": "02712 234567",
        "email": "  Ramesh.Patel@AgroMail.Com  ",
        "address": "Survey No 42, Farm Road",
        "village": "Unjha",
        "taluka": "Unjha",
        "district": "Mehsana",
        "state": "Gujarat",
        "pincode": "384170",
        "tax_id": "ABCDE1234F",
        "notes": "Potato farmer with seed grade variety preference.",
    }
    res1 = await async_client.post("/api/v1/customers", json=payload1, headers=auth_header)
    assert res1.status_code == 201
    data1 = res1.json()

    assert data1["code"] == "CUST-RP01"
    assert data1["name"] == "Ramesh Patel"
    assert data1["customer_type"] == "FARMER"
    # Verify phone normalization
    assert data1["phone"] == "+919876543210"
    assert data1["alternate_phone"] == "02712234567"
    # Verify email normalization
    assert data1["email"] == "ramesh.patel@agromail.com"
    assert data1["village"] == "Unjha"
    assert data1["is_active"] is True
    assert data1["organization_id"] == str(org.id)

    # 2. Create customer without code -> auto-generated code
    payload2 = {
        "name": "Kisan Cold Storage Traders",
        "customer_type": "TRADER",
        "phone": "9988776655",
    }
    res2 = await async_client.post("/api/v1/customers", json=payload2, headers=auth_header)
    assert res2.status_code == 201
    data2 = res2.json()
    assert data2["code"].startswith("CUST-")
    assert data2["customer_type"] == "TRADER"
    assert data2["phone"] == "9988776655"


# ============================================================================
# Scenario 2: List Customers with Pagination
# ============================================================================

@pytest.mark.asyncio
async def test_list_customers_pagination(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """Verify customer listing returns total count, limit, offset, and correct items."""
    org, user, token = await create_tenant_and_user(test_db, "ORG_LIST", "Org List", "mgr@list.com")
    auth_header = {"Authorization": f"Bearer {token}"}

    # Seed 5 customers
    for i in range(1, 6):
        await async_client.post(
            "/api/v1/customers",
            json={
                "name": f"Farmer {i:02d}",
                "code": f"CUST-L{i:02d}",
                "customer_type": "FARMER",
                "phone": f"900000000{i}",
            },
            headers=auth_header
        )

    # Request page with limit=2, offset=0
    res_page1 = await async_client.get("/api/v1/customers?limit=2&offset=0", headers=auth_header)
    assert res_page1.status_code == 200
    p1 = res_page1.json()
    assert p1["total"] == 5
    assert len(p1["items"]) == 2
    assert p1["limit"] == 2
    assert p1["offset"] == 0

    # Request page with limit=2, offset=2
    res_page2 = await async_client.get("/api/v1/customers?limit=2&offset=2", headers=auth_header)
    assert res_page2.status_code == 200
    p2 = res_page2.json()
    assert len(p2["items"]) == 2
    assert p2["offset"] == 2

    # Disjoint IDs across pages
    page1_ids = {item["id"] for item in p1["items"]}
    page2_ids = {item["id"] for item in p2["items"]}
    assert page1_ids.isdisjoint(page2_ids)


# ============================================================================
# Scenario 3: Retrieve Customer by ID
# ============================================================================

@pytest.mark.asyncio
async def test_get_customer_by_id(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """Verify retrieving a single customer returns full sanitized profile."""
    org, user, token = await create_tenant_and_user(test_db, "ORG_GET", "Org Get", "mgr@get.com")
    auth_header = {"Authorization": f"Bearer {token}"}

    created = (await async_client.post(
        "/api/v1/customers",
        json={"name": "Suresh Raina", "code": "CUST-SR", "phone": "9812345678", "village": "Anand"},
        headers=auth_header
    )).json()
    cust_id = created["id"]

    res = await async_client.get(f"/api/v1/customers/{cust_id}", headers=auth_header)
    assert res.status_code == 200
    data = res.json()
    assert data["id"] == cust_id
    assert data["name"] == "Suresh Raina"
    assert data["code"] == "CUST-SR"
    assert data["village"] == "Anand"


# ============================================================================
# Scenario 4: Update Customer Attributes
# ============================================================================

@pytest.mark.asyncio
async def test_update_customer(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """Verify partial updates to customer attributes."""
    org, user, token = await create_tenant_and_user(test_db, "ORG_UPD", "Org Update", "mgr@upd.com")
    auth_header = {"Authorization": f"Bearer {token}"}

    created = (await async_client.post(
        "/api/v1/customers",
        json={"name": "Old Name", "code": "CUST-ORIG", "phone": "9876500000"},
        headers=auth_header
    )).json()
    cust_id = created["id"]

    update_payload = {
        "name": "New Business Name",
        "phone": "+91 (98765) 11111",
        "customer_type": "BUSINESS",
        "village": "Deesa",
        "notes": "Updated contact details",
    }
    res_patch = await async_client.patch(f"/api/v1/customers/{cust_id}", json=update_payload, headers=auth_header)
    assert res_patch.status_code == 200
    updated = res_patch.json()
    assert updated["name"] == "New Business Name"
    assert updated["phone"] == "+919876511111"
    assert updated["customer_type"] == "BUSINESS"
    assert updated["village"] == "Deesa"
    assert updated["notes"] == "Updated contact details"


# ============================================================================
# Scenario 5: Safely Deactivate Customer
# ============================================================================

@pytest.mark.asyncio
async def test_deactivate_customer(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """Verify that DELETE /customers/{id} soft-deactivates the customer."""
    org, user, token = await create_tenant_and_user(test_db, "ORG_DEACT", "Org Deact", "mgr@deact.com")
    auth_header = {"Authorization": f"Bearer {token}"}

    created = (await async_client.post(
        "/api/v1/customers",
        json={"name": "Retiring Farmer", "code": "CUST-RETIRE", "phone": "9800000001"},
        headers=auth_header
    )).json()
    cust_id = created["id"]

    # Execute DELETE endpoint
    res_deact = await async_client.delete(f"/api/v1/customers/{cust_id}", headers=auth_header)
    assert res_deact.status_code == 200
    deact_data = res_deact.json()
    assert deact_data["is_active"] is False

    # Fetch customer to verify persisted deactivation
    res_fetch = await async_client.get(f"/api/v1/customers/{cust_id}", headers=auth_header)
    assert res_fetch.status_code == 200
    assert res_fetch.json()["is_active"] is False


# ============================================================================
# Scenario 6: Duplicate Customer Code in Same Org Rejected
# ============================================================================

@pytest.mark.asyncio
async def test_duplicate_customer_code_in_same_org_rejected(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """Verify that duplicate customer codes within the same organization return 409 Conflict."""
    org, user, token = await create_tenant_and_user(test_db, "ORG_DUP", "Org Dup", "mgr@dup.com")
    auth_header = {"Authorization": f"Bearer {token}"}

    payload = {"name": "First Entry", "code": "CODE-DUPLICATE", "phone": "9111111111"}
    res1 = await async_client.post("/api/v1/customers", json=payload, headers=auth_header)
    assert res1.status_code == 201

    payload2 = {"name": "Second Entry", "code": "CODE-DUPLICATE", "phone": "9222222222"}
    res2 = await async_client.post("/api/v1/customers", json=payload2, headers=auth_header)
    assert res2.status_code == 409
    assert "already exists in your organization" in res2.json()["detail"]


# ============================================================================
# Scenario 7: Same Customer Code Across Different Orgs Permitted
# ============================================================================

@pytest.mark.asyncio
async def test_same_customer_code_across_different_orgs_permitted(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """Verify that different organizations may use the exact same customer code without conflict."""
    org1, user1, token1 = await create_tenant_and_user(test_db, "ORG_ALPHA", "Alpha Org", "mgr@alpha.com")
    org2, user2, token2 = await create_tenant_and_user(test_db, "ORG_BETA", "Beta Org", "mgr@beta.com")

    payload = {"name": "Local Merchant", "code": "CUST-SHARED-01", "phone": "9333333333"}

    # Create in Org Alpha
    res1 = await async_client.post("/api/v1/customers", json=payload, headers={"Authorization": f"Bearer {token1}"})
    assert res1.status_code == 201
    assert res1.json()["organization_id"] == str(org1.id)

    # Create in Org Beta with identical code -> must succeed!
    res2 = await async_client.post("/api/v1/customers", json=payload, headers={"Authorization": f"Bearer {token2}"})
    assert res2.status_code == 201
    assert res2.json()["organization_id"] == str(org2.id)


# ============================================================================
# Scenario 8: Cross-Tenant Access Returns 404
# ============================================================================

@pytest.mark.asyncio
async def test_cross_tenant_access_returns_404(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """Verify that attempting to view, update, or deactivate another tenant's customer returns 404."""
    org1, user1, token1 = await create_tenant_and_user(test_db, "TENANT_ONE", "Tenant One", "t1@test.com")
    org2, user2, token2 = await create_tenant_and_user(test_db, "TENANT_TWO", "Tenant Two", "t2@test.com")

    # Org 1 creates customer
    cust_t1 = (await async_client.post(
        "/api/v1/customers",
        json={"name": "Tenant 1 Farmer", "code": "T1-01", "phone": "9444444444"},
        headers={"Authorization": f"Bearer {token1}"}
    )).json()
    t1_cust_id = cust_t1["id"]

    t2_auth = {"Authorization": f"Bearer {token2}"}

    # Org 2 attempts GET -> 404
    res_get = await async_client.get(f"/api/v1/customers/{t1_cust_id}", headers=t2_auth)
    assert res_get.status_code == 404

    # Org 2 attempts PATCH -> 404
    res_patch = await async_client.patch(f"/api/v1/customers/{t1_cust_id}", json={"name": "Hacked"}, headers=t2_auth)
    assert res_patch.status_code == 404

    # Org 2 attempts DELETE -> 404
    res_del = await async_client.delete(f"/api/v1/customers/{t1_cust_id}", headers=t2_auth)
    assert res_del.status_code == 404


# ============================================================================
# Scenario 9: STAFF Cannot Create, Update, or Deactivate
# ============================================================================

@pytest.mark.asyncio
async def test_staff_role_permissions(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """Verify that STAFF users can read customers but cannot create, update, or deactivate."""
    org = models.Organization(name="Staff Org", code="STAFF_ORG", status=models.OrganizationStatus.ACTIVE)
    test_db.add(org)
    await test_db.flush()

    manager = models.User(
        organization_id=org.id,
        email="mgr@stafforg.com",
        password_hash=security.hash_password("Pass123!"),
        full_name="Manager",
        role=models.UserRole.WAREHOUSE_MANAGER,
        is_active=True
    )
    staff = models.User(
        organization_id=org.id,
        email="staff@stafforg.com",
        password_hash=security.hash_password("Pass123!"),
        full_name="Staff Clerk",
        role=models.UserRole.STAFF,
        is_active=True
    )
    test_db.add_all([manager, staff])
    await test_db.commit()

    token_mgr = security.create_access_token(user_id=manager.id, organization_id=org.id, role=manager.role.value)
    token_staff = security.create_access_token(user_id=staff.id, organization_id=org.id, role=staff.role.value)

    # Manager creates customer
    cust = (await async_client.post(
        "/api/v1/customers",
        json={"name": "Existing Customer", "code": "STAFF-01", "phone": "9555555555"},
        headers={"Authorization": f"Bearer {token_mgr}"}
    )).json()
    cust_id = cust["id"]

    staff_auth = {"Authorization": f"Bearer {token_staff}"}

    # 1. Staff GET -> 200 OK
    res_read = await async_client.get(f"/api/v1/customers/{cust_id}", headers=staff_auth)
    assert res_read.status_code == 200

    # 2. Staff POST -> 403 Forbidden
    res_create = await async_client.post(
        "/api/v1/customers",
        json={"name": "Illegal Staff Add", "code": "STAFF-02", "phone": "9555555556"},
        headers=staff_auth
    )
    assert res_create.status_code == 403

    # 3. Staff PATCH -> 403 Forbidden
    res_update = await async_client.patch(
        f"/api/v1/customers/{cust_id}",
        json={"name": "Illegal Staff Rename"},
        headers=staff_auth
    )
    assert res_update.status_code == 403

    # 4. Staff DELETE -> 403 Forbidden
    res_delete = await async_client.delete(f"/api/v1/customers/{cust_id}", headers=staff_auth)
    assert res_delete.status_code == 403


# ============================================================================
# Scenario 10: CUSTOMER Role Denied Internal Management
# ============================================================================

@pytest.mark.asyncio
async def test_customer_role_denied_access(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """Verify that users with role CUSTOMER are denied access to internal customer management."""
    org, user, token = await create_tenant_and_user(
        test_db, "CUST_ROLE_ORG", "Cust Role Org", "client@farmer.com", role=models.UserRole.CUSTOMER
    )
    auth_header = {"Authorization": f"Bearer {token}"}

    res_list = await async_client.get("/api/v1/customers", headers=auth_header)
    assert res_list.status_code == 403

    res_post = await async_client.post(
        "/api/v1/customers",
        json={"name": "Illegal", "phone": "9666666666"},
        headers=auth_header
    )
    assert res_post.status_code == 403


# ============================================================================
# Scenario 11: Invalid Customer Data Rejected
# ============================================================================

@pytest.mark.asyncio
async def test_invalid_customer_data_rejected(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """Verify validation errors for malformed phone, invalid email, and missing required fields."""
    org, user, token = await create_tenant_and_user(test_db, "ORG_VAL", "Org Val", "mgr@val.com")
    auth_header = {"Authorization": f"Bearer {token}"}

    # 1. Invalid phone (< 7 digits)
    res_bad_phone = await async_client.post(
        "/api/v1/customers",
        json={"name": "Bad Phone", "phone": "123"},
        headers=auth_header
    )
    assert res_bad_phone.status_code == 422

    # 2. Invalid email format
    res_bad_email = await async_client.post(
        "/api/v1/customers",
        json={"name": "Bad Email", "phone": "9777777777", "email": "not-an-email"},
        headers=auth_header
    )
    assert res_bad_email.status_code == 422

    # 3. Missing required name
    res_missing_name = await async_client.post(
        "/api/v1/customers",
        json={"phone": "9777777777"},
        headers=auth_header
    )
    assert res_missing_name.status_code == 422


# ============================================================================
# Scenario 12: Search, Filtering, and Active Status Filter
# ============================================================================

@pytest.mark.asyncio
async def test_search_and_filtering(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """Verify search across name, code, phone, and filters for customer_type and is_active."""
    org, user, token = await create_tenant_and_user(test_db, "ORG_SRCH", "Org Search", "mgr@srch.com")
    auth_header = {"Authorization": f"Bearer {token}"}

    # Seed 3 distinct customers
    await async_client.post(
        "/api/v1/customers",
        json={"name": "Bhavik Mehta", "code": "BM-001", "customer_type": "FARMER", "phone": "9825000001", "village": "Mehsana"},
        headers=auth_header
    )
    c2 = (await async_client.post(
        "/api/v1/customers",
        json={"name": "Gujarat Agro Exporters", "code": "GAE-002", "customer_type": "BUSINESS", "phone": "9825000002"},
        headers=auth_header
    )).json()
    await async_client.post(
        "/api/v1/customers",
        json={"name": "Jayesh Trader", "code": "JT-003", "customer_type": "TRADER", "phone": "9825000003"},
        headers=auth_header
    )

    # Deactivate c2 (GAE-002)
    await async_client.delete(f"/api/v1/customers/{c2['id']}", headers=auth_header)

    # 1. Search by name substring "Bhavik"
    res_s1 = await async_client.get("/api/v1/customers?search=Bhavik", headers=auth_header)
    assert res_s1.status_code == 200
    assert res_s1.json()["total"] == 1
    assert res_s1.json()["items"][0]["code"] == "BM-001"

    # 2. Search by code substring "GAE"
    res_s2 = await async_client.get("/api/v1/customers?search=GAE", headers=auth_header)
    assert res_s2.status_code == 200
    assert res_s2.json()["total"] == 1
    assert res_s2.json()["items"][0]["name"] == "Gujarat Agro Exporters"

    # 3. Filter by customer_type=TRADER
    res_f1 = await async_client.get("/api/v1/customers?customer_type=TRADER", headers=auth_header)
    assert res_f1.status_code == 200
    assert res_f1.json()["total"] == 1
    assert res_f1.json()["items"][0]["name"] == "Jayesh Trader"

    # 4. Filter by is_active=False
    res_f2 = await async_client.get("/api/v1/customers?is_active=false", headers=auth_header)
    assert res_f2.status_code == 200
    assert res_f2.json()["total"] == 1
    assert res_f2.json()["items"][0]["code"] == "GAE-002"


# ============================================================================
# Scenario 13: Referential Protection During Deactivation
# ============================================================================

@pytest.mark.asyncio
async def test_referential_protection_during_deactivation(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """
    Verify that a customer cannot be deactivated if active commitments exist:
    - Active booking (PENDING / CONFIRMED / PARTIALLY_RECEIVED)
    - Active stored inventory batch (current_quantity > 0)
    """
    from datetime import date
    org, user, token = await create_tenant_and_user(test_db, "ORG_GUARD", "Org Guard", "mgr@guard.com")
    auth_header = {"Authorization": f"Bearer {token}"}

    # Create customer
    cust = (await async_client.post(
        "/api/v1/customers",
        json={"name": "Active Farmer", "code": "ACT-01", "phone": "9899999999"},
        headers=auth_header
    )).json()
    cust_id = uuid.UUID(cust["id"])

    # Attach an active booking directly to the customer in DB
    booking = models.Booking(
        organization_id=org.id,
        customer_id=cust_id,
        booking_number=f"BK-{uuid.uuid4().hex[:6].upper()}",
        booking_date=date.today(),
        expected_arrival_date=date.today(),
        commodity="Potatoes",
        requested_quantity=Decimal("500.00"),
        capacity_unit=models.CapacityUnit.BAGS,
        status=models.BookingStatus.CONFIRMED,
    )
    test_db.add(booking)
    await test_db.commit()

    # Attempt to deactivate -> must be rejected with 409 Conflict
    res_deact_blocked = await async_client.delete(f"/api/v1/customers/{cust_id}", headers=auth_header)
    assert res_deact_blocked.status_code == 409
    assert "active booking(s) exist" in res_deact_blocked.json()["detail"]

    # Cancel the booking
    booking.status = models.BookingStatus.CANCELLED
    await test_db.commit()

    # Now add an active inventory batch
    batch = models.InventoryBatch(
        organization_id=org.id,
        customer_id=cust_id,
        batch_number=f"BAT-{uuid.uuid4().hex[:6].upper()}",
        commodity="Potatoes",
        variety="Kufri Jyoti",
        original_quantity=Decimal("200.00"),
        current_quantity=Decimal("200.00"),
        unit=models.CapacityUnit.BAGS,
        received_date=date.today(),
        status=models.BatchStatus.ACTIVE,
    )
    test_db.add(batch)
    await test_db.commit()

    # Attempt to deactivate -> must be rejected with 409 Conflict (active stock)
    res_stock_blocked = await async_client.delete(f"/api/v1/customers/{cust_id}", headers=auth_header)
    assert res_stock_blocked.status_code == 409
    assert "active inventory" in res_stock_blocked.json()["detail"]

    # Deplete the batch
    batch.current_quantity = Decimal("0.00")
    batch.status = models.BatchStatus.DEPLETED
    await test_db.commit()

    # Now deactivation succeeds!
    res_deact_ok = await async_client.delete(f"/api/v1/customers/{cust_id}", headers=auth_header)
    assert res_deact_ok.status_code == 200
    assert res_deact_ok.json()["is_active"] is False


# ============================================================================
# Scenario 14: Concurrent Auto-Generated Customer Codes Against Live PostgreSQL
# ============================================================================

@pytest.mark.asyncio
async def test_concurrent_customer_code_generation_live_db():
    """
    Verify concurrency safety against live PostgreSQL:
    Multiple simultaneous requests creating customers without specifying a code
    each receive unique, non-colliding customer codes.
    """
    import asyncio
    from app.main import app
    from app.db.session import get_db, AsyncSessionLocal, async_engine
    from httpx import ASGITransport

    async def override_get_db():
        async with AsyncSessionLocal() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_db] = override_get_db

    try:
        async with AsyncSessionLocal() as db_session:
            # Check if PostgreSQL is accessible
            try:
                from sqlalchemy import text
                await db_session.execute(text("SELECT 1"))
            except Exception:
                pytest.skip("PostgreSQL not accessible for live concurrency test.")

            unique_suffix = uuid.uuid4().hex[:6]
            org = models.Organization(
                name=f"Conc Cust Org {unique_suffix}",
                code=f"CC_{unique_suffix.upper()}",
                status=models.OrganizationStatus.ACTIVE
            )
            db_session.add(org)
            await db_session.flush()

            user = models.User(
                organization_id=org.id,
                email=f"conc_cust_{unique_suffix}@test.com",
                password_hash=security.hash_password("Password123!"),
                full_name="Concurrency Customer Tester",
                role=models.UserRole.OWNER,
                is_active=True
            )
            db_session.add(user)
            await db_session.commit()

            token = security.create_access_token(user_id=user.id, organization_id=org.id, role=user.role.value)

        transport = ASGITransport(app=app)

        async def create_cust_task(idx: int):
            async with AsyncClient(transport=transport, base_url="http://testserver") as client:
                return await client.post(
                    "/api/v1/customers",
                    json={
                        "name": f"Farmer Conc {idx}",
                        "customer_type": "FARMER",
                        "phone": f"99000000{idx:02d}",
                    },
                    headers={"Authorization": f"Bearer {token}"}
                )

        # Launch 4 concurrent customer creations without explicit codes
        responses = await asyncio.gather(*(create_cust_task(i) for i in range(1, 5)))

        for r in responses:
            assert r.status_code == 201, f"Expected 201, got {r.status_code}: {r.text}"

        generated_codes = [r.json()["code"] for r in responses]
        # Verify all generated codes are distinct
        assert len(generated_codes) == len(set(generated_codes)), f"Collisions detected: {generated_codes}"

    finally:
        app.dependency_overrides.clear()
        await async_engine.dispose()
