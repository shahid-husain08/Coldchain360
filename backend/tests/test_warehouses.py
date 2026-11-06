import uuid
from decimal import Decimal
import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app import models
from app.core import security


async def create_tenant_and_user(
    db: AsyncSession,
    org_code: str = "TEST_ORG",
    org_name: str = "Test Org",
    user_email: str = "user@test.com",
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

    user = models.User(
        organization_id=org.id,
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
# Warehouse CRUD & Tenant Isolation Tests
# ============================================================================

@pytest.mark.asyncio
async def test_warehouse_crud_and_validation(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """Verify Warehouse create, read, list, update, and deletion rules."""
    org, user, token = await create_tenant_and_user(test_db, "WH_ORG_1", "Warehouse Org 1", "mgr@wh1.com")
    auth_header = {"Authorization": f"Bearer {token}"}

    # 1. Create Warehouse
    create_payload = {
        "name": "Central Cold Facility",
        "code": "WH-CENTRAL",
        "address": "Plot 10, Industrial Sector 5",
        "is_active": True,
    }
    res = await async_client.post("/api/v1/warehouses", json=create_payload, headers=auth_header)
    assert res.status_code == 201
    wh_data = res.json()
    wh_id = wh_data["id"]
    assert wh_data["name"] == "Central Cold Facility"
    assert wh_data["code"] == "WH-CENTRAL"
    assert wh_data["organization_id"] == str(org.id)

    # 2. Duplicate code in same org should fail (409 Conflict)
    res_dup = await async_client.post("/api/v1/warehouses", json=create_payload, headers=auth_header)
    assert res_dup.status_code == 409
    assert "already exists" in res_dup.json()["detail"]

    # 3. Get Warehouse by ID
    res_get = await async_client.get(f"/api/v1/warehouses/{wh_id}", headers=auth_header)
    assert res_get.status_code == 200
    assert res_get.json()["id"] == wh_id

    # 4. List Warehouses
    res_list = await async_client.get("/api/v1/warehouses", headers=auth_header)
    assert res_list.status_code == 200
    assert len(res_list.json()) == 1

    # 5. Update Warehouse
    update_payload = {"name": "Central Cold Facility - North Wing", "is_active": True}
    res_patch = await async_client.patch(f"/api/v1/warehouses/{wh_id}", json=update_payload, headers=auth_header)
    assert res_patch.status_code == 200
    assert res_patch.json()["name"] == "Central Cold Facility - North Wing"

    # 6. Delete empty Warehouse
    res_del = await async_client.delete(f"/api/v1/warehouses/{wh_id}", headers=auth_header)
    assert res_del.status_code == 204

    # Verify deleted
    res_get_deleted = await async_client.get(f"/api/v1/warehouses/{wh_id}", headers=auth_header)
    assert res_get_deleted.status_code == 404


@pytest.mark.asyncio
async def test_warehouse_code_isolation_across_tenants(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """Verify that identical warehouse codes are permitted in different organizations."""
    org1, user1, token1 = await create_tenant_and_user(test_db, "ORG_A", "Org A", "userA@test.com")
    org2, user2, token2 = await create_tenant_and_user(test_db, "ORG_B", "Org B", "userB@test.com")

    payload = {"name": "Shared Name", "code": "MAIN-01"}

    # Create in Org A
    res1 = await async_client.post("/api/v1/warehouses", json=payload, headers={"Authorization": f"Bearer {token1}"})
    assert res1.status_code == 201

    # Create same code in Org B -> must succeed!
    res2 = await async_client.post("/api/v1/warehouses", json=payload, headers={"Authorization": f"Bearer {token2}"})
    assert res2.status_code == 201

    # Org B trying to view Org A's warehouse returns 404
    wh_a_id = res1.json()["id"]
    res_cross = await async_client.get(f"/api/v1/warehouses/{wh_a_id}", headers={"Authorization": f"Bearer {token2}"})
    assert res_cross.status_code == 404


# ============================================================================
# Chamber CRUD & Capacity Validation Tests
# ============================================================================

@pytest.mark.asyncio
async def test_chamber_crud_and_capacity_checks(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """Verify chamber creation, capacity constraints, and parent deletion rejection."""
    org, user, token = await create_tenant_and_user(test_db, "CHAMBER_ORG", "Chamber Org", "user@chamber.com")
    auth_header = {"Authorization": f"Bearer {token}"}

    # Setup Warehouse
    wh_res = await async_client.post(
        "/api/v1/warehouses",
        json={"name": "Facility A", "code": "FAC-A"},
        headers=auth_header
    )
    wh_id = wh_res.json()["id"]

    # 1. Create Chamber
    chamber_payload = {
        "name": "Chamber 1 (Potato Storage)",
        "code": "CH-01",
        "capacity": 10000.0,
        "capacity_unit": "BAGS",
        "status": "ACTIVE",
    }
    res_ch = await async_client.post(f"/api/v1/warehouses/{wh_id}/chambers", json=chamber_payload, headers=auth_header)
    assert res_ch.status_code == 201
    ch_data = res_ch.json()
    ch_id = ch_data["id"]
    assert ch_data["code"] == "CH-01"
    assert Decimal(str(ch_data["capacity"])) == Decimal("10000.00")

    # 2. Duplicate Chamber Code in same Warehouse fails (409)
    res_dup = await async_client.post(f"/api/v1/warehouses/{wh_id}/chambers", json=chamber_payload, headers=auth_header)
    assert res_dup.status_code == 409

    # 3. Invalid capacity <= 0 fails validation (422)
    bad_payload = {**chamber_payload, "code": "CH-02", "capacity": -50.0}
    res_bad = await async_client.post(f"/api/v1/warehouses/{wh_id}/chambers", json=bad_payload, headers=auth_header)
    assert res_bad.status_code == 422

    # 4. List Chambers
    res_list = await async_client.get(f"/api/v1/warehouses/{wh_id}/chambers", headers=auth_header)
    assert res_list.status_code == 200
    assert len(res_list.json()) == 1

    # 5. Prevent deleting warehouse while chamber exists (409 Conflict)
    res_del_wh = await async_client.delete(f"/api/v1/warehouses/{wh_id}", headers=auth_header)
    assert res_del_wh.status_code == 409
    assert "contains 1 chamber" in res_del_wh.json()["detail"]

    # 6. Delete Chamber
    res_del_ch = await async_client.delete(f"/api/v1/chambers/{ch_id}", headers=auth_header)
    assert res_del_ch.status_code == 204

    # 7. Now deleting warehouse succeeds
    res_del_wh_ok = await async_client.delete(f"/api/v1/warehouses/{wh_id}", headers=auth_header)
    assert res_del_wh_ok.status_code == 204


# ============================================================================
# Floor CRUD, Capacity Hierarchy & Concurrency-Safe Sum Checks
# ============================================================================

@pytest.mark.asyncio
async def test_floor_crud_and_capacity_allocation(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """
    Verify:
    - Floor capacity unit must match chamber.
    - Sum of floor capacities cannot exceed chamber capacity.
    - Floor number uniqueness per chamber.
    - Chamber capacity cannot be decreased below sum of floors.
    """
    org, user, token = await create_tenant_and_user(test_db, "FLOOR_ORG", "Floor Org", "user@floor.com")
    auth_header = {"Authorization": f"Bearer {token}"}

    # Setup Warehouse & Chamber (Capacity 5000 BAGS)
    wh = (await async_client.post("/api/v1/warehouses", json={"name": "W1", "code": "W1"}, headers=auth_header)).json()
    ch = (await async_client.post(
        f"/api/v1/warehouses/{wh['id']}/chambers",
        json={"name": "C1", "code": "C1", "capacity": 5000.0, "capacity_unit": "BAGS"},
        headers=auth_header
    )).json()

    # 1. Floor with unit mismatch (KG vs BAGS) rejected (400)
    res_mismatch = await async_client.post(
        f"/api/v1/chambers/{ch['id']}/floors",
        json={"name": "Floor 1", "floor_number": 1, "capacity": 2000.0, "capacity_unit": "KG"},
        headers=auth_header
    )
    assert res_mismatch.status_code == 400
    assert "must match chamber capacity unit" in res_mismatch.json()["detail"]

    # 2. Add Floor 1 (Capacity 3000 BAGS)
    res_f1 = await async_client.post(
        f"/api/v1/chambers/{ch['id']}/floors",
        json={"name": "Floor 1", "floor_number": 1, "capacity": 3000.0},
        headers=auth_header
    )
    assert res_f1.status_code == 201
    f1_id = res_f1.json()["id"]

    # 3. Add duplicate floor number 1 rejected (409)
    res_dup_f = await async_client.post(
        f"/api/v1/chambers/{ch['id']}/floors",
        json={"name": "Floor 1 Duplicate", "floor_number": 1, "capacity": 1000.0},
        headers=auth_header
    )
    assert res_dup_f.status_code == 409

    # 4. Add Floor 2 exceeding remaining capacity (3000 + 2500 = 5500 > 5000) rejected (400)
    res_overflow = await async_client.post(
        f"/api/v1/chambers/{ch['id']}/floors",
        json={"name": "Floor 2 Overflow", "floor_number": 2, "capacity": 2500.0},
        headers=auth_header
    )
    assert res_overflow.status_code == 400
    assert "exceeds chamber capacity" in res_overflow.json()["detail"]

    # 5. Add Floor 2 fitting exactly remaining capacity (2000 BAGS)
    res_f2 = await async_client.post(
        f"/api/v1/chambers/{ch['id']}/floors",
        json={"name": "Floor 2", "floor_number": 2, "capacity": 2000.0},
        headers=auth_header
    )
    assert res_f2.status_code == 201

    # 6. Attempt to reduce Chamber capacity below 5000 rejected (400)
    res_ch_reduce = await async_client.patch(
        f"/api/v1/chambers/{ch['id']}",
        json={"capacity": 4500.0},
        headers=auth_header
    )
    assert res_ch_reduce.status_code == 400
    assert "cannot be less than sum of existing floor capacities" in res_ch_reduce.json()["detail"]

    # 7. Attempt to delete Chamber while floors exist rejected (409)
    res_del_ch = await async_client.delete(f"/api/v1/chambers/{ch['id']}", headers=auth_header)
    assert res_del_ch.status_code == 409
    assert "contains 2 floor" in res_del_ch.json()["detail"]


# ============================================================================
# Storage Slot CRUD, Status Restrictions & Capacity Checks
# ============================================================================

@pytest.mark.asyncio
async def test_storage_slot_crud_and_status_restrictions(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """
    Verify:
    - Slot capacity unit matches floor.
    - Sum of slot capacities cannot exceed floor capacity.
    - Slot status: AVAILABLE, MAINTENANCE, INACTIVE allowed.
    - Manual OCCUPIED or PARTIAL rejected (400 or 422).
    - Deletion prevented if child records exist.
    """
    org, user, token = await create_tenant_and_user(test_db, "SLOT_ORG", "Slot Org", "user@slot.com")
    auth_header = {"Authorization": f"Bearer {token}"}

    # Setup Warehouse -> Chamber (3000) -> Floor (1000 BAGS)
    wh = (await async_client.post("/api/v1/warehouses", json={"name": "W", "code": "W"}, headers=auth_header)).json()
    ch = (await async_client.post(f"/api/v1/warehouses/{wh['id']}/chambers", json={"name": "C", "code": "C", "capacity": 3000.0}, headers=auth_header)).json()
    fl = (await async_client.post(f"/api/v1/chambers/{ch['id']}/floors", json={"name": "F1", "floor_number": 1, "capacity": 1000.0}, headers=auth_header)).json()

    # 1. Manual OCCUPIED status rejected (422 validation error)
    res_bad_status = await async_client.post(
        f"/api/v1/floors/{fl['id']}/slots",
        json={"name": "Slot A1", "code": "A-01", "capacity": 300.0, "status": "OCCUPIED"},
        headers=auth_header
    )
    assert res_bad_status.status_code in (400, 422)

    # 2. Valid create: Slot A1 (Capacity 600 BAGS, status AVAILABLE)
    res_s1 = await async_client.post(
        f"/api/v1/floors/{fl['id']}/slots",
        json={"name": "Slot A1", "code": "A-01", "capacity": 600.0, "status": "AVAILABLE"},
        headers=auth_header
    )
    assert res_s1.status_code == 201
    s1_id = res_s1.json()["id"]

    # 3. Duplicate slot code on same floor rejected (409)
    res_dup_slot = await async_client.post(
        f"/api/v1/floors/{fl['id']}/slots",
        json={"name": "Slot A1 Duplicate", "code": "A-01", "capacity": 200.0},
        headers=auth_header
    )
    assert res_dup_slot.status_code == 409

    # 4. Slot exceeding floor capacity (600 + 500 = 1100 > 1000) rejected (400)
    res_overflow = await async_client.post(
        f"/api/v1/floors/{fl['id']}/slots",
        json={"name": "Slot A2 Overflow", "code": "A-02", "capacity": 500.0},
        headers=auth_header
    )
    assert res_overflow.status_code == 400
    assert "exceeds floor capacity" in res_overflow.json()["detail"]

    # 5. Slot A2 with status MAINTENANCE (400 BAGS, total 1000) succeeds
    res_s2 = await async_client.post(
        f"/api/v1/floors/{fl['id']}/slots",
        json={"name": "Slot A2", "code": "A-02", "capacity": 400.0, "status": "MAINTENANCE"},
        headers=auth_header
    )
    assert res_s2.status_code == 201

    # 6. Attempt to delete floor while slots exist rejected (409)
    res_del_fl = await async_client.delete(f"/api/v1/floors/{fl['id']}", headers=auth_header)
    assert res_del_fl.status_code == 409
    assert "contains 2 slot" in res_del_fl.json()["detail"]

    # 7. Update slot status to INACTIVE succeeds
    res_patch = await async_client.patch(
        f"/api/v1/slots/{s1_id}",
        json={"status": "INACTIVE"},
        headers=auth_header
    )
    assert res_patch.status_code == 200
    assert res_patch.json()["status"] == "INACTIVE"

    # 8. Delete slot A2 succeeds
    res_del_s2 = await async_client.delete(f"/api/v1/slots/{res_s2.json()['id']}", headers=auth_header)
    assert res_del_s2.status_code == 204


# ============================================================================
# Complete Warehouse Tree Hierarchy Test
# ============================================================================

@pytest.mark.asyncio
async def test_complete_warehouse_tree_endpoint(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """Verify that GET /api/v1/warehouses/{id}/tree returns full nested hierarchy."""
    org, user, token = await create_tenant_and_user(test_db, "TREE_ORG", "Tree Org", "user@tree.com")
    auth_header = {"Authorization": f"Bearer {token}"}

    # Build Warehouse -> Chamber -> Floors -> Slots
    wh = (await async_client.post("/api/v1/warehouses", json={"name": "Mega Cold Complex", "code": "MCC"}, headers=auth_header)).json()
    ch1 = (await async_client.post(f"/api/v1/warehouses/{wh['id']}/chambers", json={"name": "Chamber B", "code": "CH-B", "capacity": 5000.0}, headers=auth_header)).json()
    ch2 = (await async_client.post(f"/api/v1/warehouses/{wh['id']}/chambers", json={"name": "Chamber A", "code": "CH-A", "capacity": 5000.0}, headers=auth_header)).json()

    fl1 = (await async_client.post(f"/api/v1/chambers/{ch2['id']}/floors", json={"name": "Ground Deck", "floor_number": 0, "capacity": 2500.0}, headers=auth_header)).json()
    fl2 = (await async_client.post(f"/api/v1/chambers/{ch2['id']}/floors", json={"name": "Upper Deck", "floor_number": 1, "capacity": 2500.0}, headers=auth_header)).json()

    await async_client.post(f"/api/v1/floors/{fl1['id']}/slots", json={"name": "Bay 1", "code": "B-01", "capacity": 1000.0}, headers=auth_header)
    await async_client.post(f"/api/v1/floors/{fl1['id']}/slots", json={"name": "Bay 2", "code": "B-02", "capacity": 1500.0}, headers=auth_header)

    # Fetch tree
    res_tree = await async_client.get(f"/api/v1/warehouses/{wh['id']}/tree", headers=auth_header)
    assert res_tree.status_code == 200
    tree = res_tree.json()

    assert tree["code"] == "MCC"
    assert len(tree["chambers"]) == 2
    # Chambers sorted by code: CH-A before CH-B
    assert tree["chambers"][0]["code"] == "CH-A"
    assert tree["chambers"][1]["code"] == "CH-B"

    # Verify floors in CH-A
    ch_a = tree["chambers"][0]
    assert len(ch_a["floors"]) == 2
    assert ch_a["floors"][0]["floor_number"] == 0
    assert ch_a["floors"][1]["floor_number"] == 1

    # Verify slots in Floor 0
    fl_0 = ch_a["floors"][0]
    assert len(fl_0["slots"]) == 2
    assert fl_0["slots"][0]["code"] == "B-01"
    assert fl_0["slots"][1]["code"] == "B-02"


# ============================================================================
# Role-Based Access Control (RBAC) Tests
# ============================================================================

@pytest.mark.asyncio
async def test_rbac_enforcement_for_warehouse_structure(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """
    Verify RBAC rules:
    - OWNER and WAREHOUSE_MANAGER can create/modify/delete.
    - STAFF has read-only access (GET allowed, POST/PATCH/DELETE forbidden with 403).
    - CUSTOMER has no access (403 on all operations).
    - Unauthenticated gets 401.
    """
    # 1. Create Organization with OWNER, MANAGER, STAFF, and CUSTOMER
    org = models.Organization(name="RBAC Org", code="RBAC_ORG", status=models.OrganizationStatus.ACTIVE)
    test_db.add(org)
    await test_db.flush()

    roles = [
        models.UserRole.OWNER,
        models.UserRole.WAREHOUSE_MANAGER,
        models.UserRole.STAFF,
        models.UserRole.CUSTOMER,
    ]
    cust_rec = models.Customer(
        organization_id=org.id,
        name="RBAC Customer",
        code="CUST-RBAC-WH",
        customer_type=models.CustomerType.FARMER,
        phone="9876543210",
        is_active=True,
        status=models.CustomerStatus.ACTIVE,
    )
    test_db.add(cust_rec)
    await test_db.flush()

    tokens = {}
    for r in roles:
        u = models.User(
            organization_id=org.id,
            customer_id=cust_rec.id if r == models.UserRole.CUSTOMER else None,
            email=f"{r.value.lower()}@rbac.com",
            password_hash=security.hash_password("Password123!"),
            full_name=f"User {r.value}",
            role=r,
            is_active=True,
        )
        test_db.add(u)
        await test_db.flush()
        tokens[r] = security.create_access_token(user_id=u.id, organization_id=org.id, role=r.value)

    await test_db.commit()

    # 1. Unauthenticated request -> 401
    res_unauth = await async_client.get("/api/v1/warehouses")
    assert res_unauth.status_code == 401

    # 2. CUSTOMER gets 403 on GET
    res_cust_get = await async_client.get(
        "/api/v1/warehouses",
        headers={"Authorization": f"Bearer {tokens[models.UserRole.CUSTOMER]}"}
    )
    assert res_cust_get.status_code == 403

    # 3. CUSTOMER gets 403 on POST
    res_cust_post = await async_client.post(
        "/api/v1/warehouses",
        json={"name": "Cust Wh", "code": "CUST-WH"},
        headers={"Authorization": f"Bearer {tokens[models.UserRole.CUSTOMER]}"}
    )
    assert res_cust_post.status_code == 403

    # 4. WAREHOUSE_MANAGER creates warehouse -> 201
    res_mgr_post = await async_client.post(
        "/api/v1/warehouses",
        json={"name": "Manager Wh", "code": "MGR-WH"},
        headers={"Authorization": f"Bearer {tokens[models.UserRole.WAREHOUSE_MANAGER]}"}
    )
    assert res_mgr_post.status_code == 201
    wh_id = res_mgr_post.json()["id"]

    # 5. STAFF can view warehouse -> 200
    res_staff_get = await async_client.get(
        f"/api/v1/warehouses/{wh_id}",
        headers={"Authorization": f"Bearer {tokens[models.UserRole.STAFF]}"}
    )
    assert res_staff_get.status_code == 200

    # 6. STAFF cannot update warehouse -> 403
    res_staff_patch = await async_client.patch(
        f"/api/v1/warehouses/{wh_id}",
        json={"name": "Illegal Staff Rename"},
        headers={"Authorization": f"Bearer {tokens[models.UserRole.STAFF]}"}
    )
    assert res_staff_patch.status_code == 403

    # 7. STAFF cannot delete warehouse -> 403
    res_staff_del = await async_client.delete(
        f"/api/v1/warehouses/{wh_id}",
        headers={"Authorization": f"Bearer {tokens[models.UserRole.STAFF]}"}
    )
    assert res_staff_del.status_code == 403

    # 8. OWNER can delete warehouse -> 204
    res_owner_del = await async_client.delete(
        f"/api/v1/warehouses/{wh_id}",
        headers={"Authorization": f"Bearer {tokens[models.UserRole.OWNER]}"}
    )
    assert res_owner_del.status_code == 204


# ============================================================================
# Concurrency & Row-Locking Capacity Safety Test
# ============================================================================

@pytest.mark.asyncio
async def test_concurrent_slot_allocation_cannot_exceed_floor_capacity():
    """
    Verify concurrency safety against live PostgreSQL:
    A floor has 1000 BAGS capacity.
    Two simultaneous requests each attempt to allocate a slot of 700 BAGS.
    Row-level locking on Floor guarantees that exactly one request succeeds (201)
    and the second request is rejected (400 Bad Request: capacity exceeded).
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
            # Check if database is accessible
            try:
                from sqlalchemy import text
                await db_session.execute(text("SELECT 1"))
            except Exception:
                pytest.skip("PostgreSQL not accessible for live concurrency test.")

            # Seed data
            unique_suffix = uuid.uuid4().hex[:6]
            org = models.Organization(
                name=f"Conc Org {unique_suffix}",
                code=f"CONC_{unique_suffix.upper()}",
                status=models.OrganizationStatus.ACTIVE
            )
            db_session.add(org)
            await db_session.flush()

            user = models.User(
                organization_id=org.id,
                email=f"conc_{unique_suffix}@test.com",
                password_hash=security.hash_password("Password123!"),
                full_name="Concurrency Tester",
                role=models.UserRole.OWNER,
                is_active=True
            )
            db_session.add(user)

            wh = models.Warehouse(organization_id=org.id, name="Conc Wh", code=f"WH_{unique_suffix}")
            db_session.add(wh)
            await db_session.flush()

            ch = models.Chamber(
                organization_id=org.id,
                warehouse_id=wh.id,
                name="Conc Ch",
                code=f"CH_{unique_suffix}",
                capacity=Decimal("2000.00"),
                capacity_unit=models.CapacityUnit.BAGS,
            )
            db_session.add(ch)
            await db_session.flush()

            # Floor with 1000 BAGS
            fl = models.Floor(
                organization_id=org.id,
                chamber_id=ch.id,
                name="Conc Fl",
                floor_number=1,
                capacity=Decimal("1000.00"),
                capacity_unit=models.CapacityUnit.BAGS,
            )
            db_session.add(fl)
            await db_session.commit()

            token = security.create_access_token(user_id=user.id, organization_id=org.id, role=user.role.value)
            floor_id = fl.id

        transport = ASGITransport(app=app)

        async def create_slot_task(slot_code: str):
            async with AsyncClient(transport=transport, base_url="http://testserver") as client:
                return await client.post(
                    f"/api/v1/floors/{floor_id}/slots",
                    json={
                        "name": f"Slot {slot_code}",
                        "code": slot_code,
                        "capacity": 700.0,
                        "capacity_unit": "BAGS",
                        "status": "AVAILABLE"
                    },
                    headers={"Authorization": f"Bearer {token}"}
                )

        # Launch two simultaneous requests
        res1, res2 = await asyncio.gather(
            create_slot_task("S-CONC-1"),
            create_slot_task("S-CONC-2"),
        )

        statuses = [res1.status_code, res2.status_code]
        # Exactly one must succeed (201) and one must be rejected (400)
        assert 201 in statuses, f"Expected one 201 success, got {statuses}"
        assert 400 in statuses, f"Expected one 400 rejection for capacity overflow, got {statuses}"

    finally:
        app.dependency_overrides.clear()
        await async_engine.dispose()

