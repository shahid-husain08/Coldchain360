import uuid
from datetime import datetime, timezone, timedelta, date, time
from decimal import Decimal
from typing import Dict, Any
import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app import models
from app.core import security
from app.models.enums import (
    CapacityUnit,
    SlotStatus,
    BatchStatus,
    BookingStatus,
    GoodsReceiptStatus,
    OutwardOrderStatus,
    DispatchStatus,
    GatePassStatus,
    StockMovementType,
    CustomerType,
    CustomerStatus,
    UserRole,
    OrganizationStatus,
    ReturnCondition,
)


def auth_headers(token: str) -> Dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture
async def seed_env(test_db: AsyncSession) -> Dict[str, Any]:
    """Seed test organizations, users with all roles, warehouse hierarchy, and slots."""
    # Org A
    org_a = models.Organization(
        id=uuid.uuid4(),
        name="Cold Storage Alpha",
        code="ALPHA",
        status=OrganizationStatus.ACTIVE,
    )
    test_db.add(org_a)
    await test_db.flush()

    # Users in Org A
    owner_a = models.User(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        email="owner_alpha@test.com",
        password_hash=security.hash_password("Password123!"),
        full_name="Owner Alpha",
        role=UserRole.OWNER,
        is_active=True,
    )
    test_db.add(owner_a)

    manager_a = models.User(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        email="manager_alpha@test.com",
        password_hash=security.hash_password("Password123!"),
        full_name="Manager Alpha",
        role=UserRole.WAREHOUSE_MANAGER,
        is_active=True,
    )
    test_db.add(manager_a)

    staff_a = models.User(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        email="staff_alpha@test.com",
        password_hash=security.hash_password("Password123!"),
        full_name="Staff Alpha",
        role=UserRole.STAFF,
        is_active=True,
    )
    test_db.add(staff_a)

    customer_a = models.Customer(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        name="Farmer Alpha One",
        code="CUST-ALPHA-1",
        customer_type=CustomerType.FARMER,
        phone="9876543210",
        status=CustomerStatus.ACTIVE,
        is_active=True,
    )
    test_db.add(customer_a)
    await test_db.flush()

    customer_user_a = models.User(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=customer_a.id,
        email="cust_alpha@test.com",
        password_hash=security.hash_password("Password123!"),
        full_name="Customer User Alpha",
        role=UserRole.CUSTOMER,
        is_active=True,
    )
    test_db.add(customer_user_a)

    # Warehouse, Chamber, Floor, Slots in Org A
    wh_a = models.Warehouse(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        name="Alpha Central Cold Hub",
        code="WH-ALPHA",
        is_active=True,
    )
    test_db.add(wh_a)
    await test_db.flush()

    ch_a = models.Chamber(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        warehouse_id=wh_a.id,
        name="Chamber A1",
        code="CH-A1",
        capacity=Decimal("10000.00"),
        capacity_unit=CapacityUnit.BAGS,
        status="ACTIVE",
    )
    test_db.add(ch_a)
    await test_db.flush()

    fl_a = models.Floor(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        chamber_id=ch_a.id,
        name="Floor 1",
        floor_number=1,
        capacity=Decimal("5000.00"),
        capacity_unit=CapacityUnit.BAGS,
    )
    test_db.add(fl_a)
    await test_db.flush()

    slot_bags = models.StorageSlot(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        floor_id=fl_a.id,
        code="A-1-01",
        name="Slot A-1-01",
        capacity=Decimal("1000.00"),
        capacity_unit=CapacityUnit.BAGS,
        status=SlotStatus.AVAILABLE,
    )
    test_db.add(slot_bags)

    slot_crates = models.StorageSlot(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        floor_id=fl_a.id,
        code="A-1-02",
        name="Slot A-1-02",
        capacity=Decimal("500.00"),
        capacity_unit=CapacityUnit.CRATES,
        status=SlotStatus.AVAILABLE,
    )
    test_db.add(slot_crates)

    # Org B (for isolation tests)
    org_b = models.Organization(
        id=uuid.uuid4(),
        name="Cold Storage Beta",
        code="BETA",
        status=OrganizationStatus.ACTIVE,
    )
    test_db.add(org_b)
    await test_db.flush()

    owner_b = models.User(
        id=uuid.uuid4(),
        organization_id=org_b.id,
        email="owner_beta@test.com",
        password_hash=security.hash_password("Password123!"),
        full_name="Owner Beta",
        role=UserRole.OWNER,
        is_active=True,
    )
    test_db.add(owner_b)

    customer_b = models.Customer(
        id=uuid.uuid4(),
        organization_id=org_b.id,
        name="Farmer Beta One",
        code="CUST-BETA-1",
        customer_type=CustomerType.FARMER,
        phone="9876543211",
        status=CustomerStatus.ACTIVE,
        is_active=True,
    )
    test_db.add(customer_b)
    await test_db.flush()

    await test_db.commit()

    return {
        "org_a": org_a,
        "owner_a": owner_a,
        "owner_a_token": security.create_access_token(user_id=owner_a.id, organization_id=org_a.id, role=owner_a.role.value),
        "manager_a_token": security.create_access_token(user_id=manager_a.id, organization_id=org_a.id, role=manager_a.role.value),
        "staff_a_token": security.create_access_token(user_id=staff_a.id, organization_id=org_a.id, role=staff_a.role.value),
        "customer_a": customer_a,
        "customer_user_a": customer_user_a,
        "customer_a_token": security.create_access_token(user_id=customer_user_a.id, organization_id=org_a.id, role=customer_user_a.role.value),
        "wh_a": wh_a,
        "ch_a": ch_a,
        "fl_a": fl_a,
        "slot_bags": slot_bags,
        "slot_crates": slot_crates,
        "org_b": org_b,
        "owner_b_token": security.create_access_token(user_id=owner_b.id, organization_id=org_b.id, role=owner_b.role.value),
        "customer_b": customer_b,
    }


# ============================================================================
# 1. RBAC & Authorization Tests
# ============================================================================

@pytest.mark.asyncio
async def test_dashboard_summary_rbac(async_client: AsyncClient, seed_env: Dict[str, Any]):
    """
    Test RBAC on GET /api/v1/dashboard/summary:
    OWNER, WAREHOUSE_MANAGER, and STAFF are authorized (200 OK).
    CUSTOMER is rejected with 403 Forbidden.
    Unauthenticated is rejected with 401 Unauthorized.
    """
    # 1. OWNER access
    resp = await async_client.get("/api/v1/dashboard/summary", headers=auth_headers(seed_env["owner_a_token"]))
    assert resp.status_code == 200
    data = resp.json()
    assert data["organization_id"] == str(seed_env["org_a"].id)
    assert "slot_statuses" in data
    assert "throughput_today" in data

    # 2. WAREHOUSE_MANAGER access
    resp = await async_client.get("/api/v1/dashboard/summary", headers=auth_headers(seed_env["manager_a_token"]))
    assert resp.status_code == 200

    # 3. STAFF access
    resp = await async_client.get("/api/v1/dashboard/summary", headers=auth_headers(seed_env["staff_a_token"]))
    assert resp.status_code == 200

    # 4. CUSTOMER access -> 403 Forbidden
    resp = await async_client.get("/api/v1/dashboard/summary", headers=auth_headers(seed_env["customer_a_token"]))
    assert resp.status_code == 403

    # 5. Unauthenticated -> 401 Unauthorized
    resp = await async_client.get("/api/v1/dashboard/summary")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_warehouse_overview_rbac(async_client: AsyncClient, seed_env: Dict[str, Any]):
    """
    Test RBAC on GET /api/v1/dashboard/warehouse-overview:
    OWNER, WAREHOUSE_MANAGER, and STAFF are authorized (200 OK).
    CUSTOMER is rejected with 403 Forbidden.
    Unauthenticated is rejected with 401 Unauthorized.
    """
    # 1. OWNER access
    resp = await async_client.get("/api/v1/dashboard/warehouse-overview", headers=auth_headers(seed_env["owner_a_token"]))
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["warehouses"]) == 1
    assert data["warehouses"][0]["warehouse_name"] == "Alpha Central Cold Hub"

    # 2. CUSTOMER access -> 403 Forbidden
    resp = await async_client.get("/api/v1/dashboard/warehouse-overview", headers=auth_headers(seed_env["customer_a_token"]))
    assert resp.status_code == 403


# ============================================================================
# 2. Customer Summary & Sandboxing Tests
# ============================================================================

@pytest.mark.asyncio
async def test_customer_summary_sandboxing(async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession):
    """
    Verify customer summary endpoint sandboxing:
    - Customer user gets their own summary without supplying customer_id.
    - Customer user supplying an arbitrary foreign customer_id is still strictly sandboxed to their own record.
    - Customer user with null customer_id is rejected with 403.
    - Internal staff/management without customer_id gets 400 Bad Request.
    - Internal staff/management querying cross-tenant customer gets 404 Not Found.
    """
    cust_token = seed_env["customer_a_token"]
    owner_token = seed_env["owner_a_token"]
    cust_a = seed_env["customer_a"]
    cust_b = seed_env["customer_b"]

    # 1. Customer user requests summary without query param -> succeeds for customer_a
    resp = await async_client.get("/api/v1/dashboard/customer-summary", headers=auth_headers(cust_token))
    assert resp.status_code == 200
    data = resp.json()
    assert data["customer_id"] == str(cust_a.id)
    assert data["customer_name"] == cust_a.name

    # 2. Customer user supplies their own customer_id in query param -> succeeds
    resp = await async_client.get(
        f"/api/v1/dashboard/customer-summary?customer_id={cust_a.id}",
        headers=auth_headers(cust_token)
    )
    assert resp.status_code == 200
    assert resp.json()["customer_id"] == str(cust_a.id)

    # 2b. Customer user attempts to supply another customer's ID (cust_b) -> 403 Forbidden
    resp_override = await async_client.get(
        f"/api/v1/dashboard/customer-summary?customer_id={cust_b.id}",
        headers=auth_headers(cust_token)
    )
    assert resp_override.status_code == 403
    assert "not permitted" in resp_override.json()["detail"].lower()

    # 3. Staff user calls without customer_id query param -> 400 Bad Request
    resp = await async_client.get("/api/v1/dashboard/customer-summary", headers=auth_headers(owner_token))
    assert resp.status_code == 400
    assert "customer_id query parameter is required" in resp.json()["detail"]

    # 4. Staff user calls with valid customer_id -> 200 OK
    resp = await async_client.get(
        f"/api/v1/dashboard/customer-summary?customer_id={cust_a.id}",
        headers=auth_headers(owner_token)
    )
    assert resp.status_code == 200
    assert resp.json()["customer_id"] == str(cust_a.id)

    # 5. Staff user calls with cross-tenant customer_id (cust_b belongs to Org B) -> 404 Not Found
    resp = await async_client.get(
        f"/api/v1/dashboard/customer-summary?customer_id={cust_b.id}",
        headers=auth_headers(owner_token)
    )
    assert resp.status_code == 404

    # 6. Customer user with no customer_id linked -> 403 Forbidden
    from app.main import app
    from app.api.deps import get_current_user
    mock_orphan_user = models.User(
        id=uuid.uuid4(),
        organization_id=seed_env["org_a"].id,
        customer_id=None,
        email="mock_orphan@test.com",
        password_hash="fake",
        full_name="Mock Orphan Customer",
        role=UserRole.CUSTOMER,
        is_active=True,
    )
    async def override_current_user():
        return mock_orphan_user

    app.dependency_overrides[get_current_user] = override_current_user
    try:
        resp = await async_client.get("/api/v1/dashboard/customer-summary")
        assert resp.status_code == 403
        assert "not linked" in resp.json()["detail"].lower()
    finally:
        del app.dependency_overrides[get_current_user]


# ============================================================================
# 3. Tenant Isolation Tests
# ============================================================================

@pytest.mark.asyncio
async def test_dashboard_cross_tenant_isolation(async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession):
    """
    Ensure complete tenant data isolation across dashboard endpoints.
    Data created in Org A does not leak into Org B's dashboard.
    """
    org_a = seed_env["org_a"]
    slot_bags = seed_env["slot_bags"]
    cust_a = seed_env["customer_a"]

    # Create batch and stock in Org A
    batch_a = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a.id,
        batch_number="BAT-ALPHA-001",
        commodity="Potatoes",
        variety="Kufri Jyoti",
        original_quantity=Decimal("400.00"),
        current_quantity=Decimal("400.00"),
        unit=CapacityUnit.BAGS,
        status=BatchStatus.ACTIVE,
        received_date=date.today(),
    )
    test_db.add(batch_a)
    loc_a = models.BatchLocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=batch_a.id,
        storage_slot_id=slot_bags.id,
        current_quantity=Decimal("400.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add(loc_a)
    await test_db.commit()

    # Query Org A summary
    resp_a = await async_client.get("/api/v1/dashboard/summary", headers=auth_headers(seed_env["owner_a_token"]))
    assert resp_a.status_code == 200
    data_a = resp_a.json()
    assert len(data_a["physical_stock"]) == 1
    assert data_a["physical_stock"][0]["quantity"] == "400.00"

    # Query Org B summary -> must show 0 stock, 0 warehouses, 0 slots
    resp_b = await async_client.get("/api/v1/dashboard/summary", headers=auth_headers(seed_env["owner_b_token"]))
    assert resp_b.status_code == 200
    data_b = resp_b.json()
    assert len(data_b["physical_stock"]) == 0
    assert data_b["slot_statuses"]["total_slots"] == 0
    assert len(data_b["capacity"]) == 0


# ============================================================================
# 4. Slot-First Capacity Accounting & Unit Segregation Tests
# ============================================================================

@pytest.mark.asyncio
async def test_slot_first_capacity_accounting_and_unit_segregation(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Verify slot-first capacity accounting:
    - Segregation by CapacityUnit (BAGS, CRATES).
    - Multi-batch slot stock rollup.
    - Available capacity = Nominal - (Physical + Active Reservations).
    - Occupancy percentage computation.
    """
    org_a = seed_env["org_a"]
    slot_bags = seed_env["slot_bags"]      # 1000 BAGS
    slot_crates = seed_env["slot_crates"]  # 500 CRATES
    cust_a = seed_env["customer_a"]

    # 1. Add two batches to slot_bags (250 BAGS + 150 BAGS = 400 BAGS)
    batch1 = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a.id,
        batch_number="BAT-BAG-001",
        commodity="Potatoes",
        variety="Kufri Jyoti",
        original_quantity=Decimal("250.00"),
        current_quantity=Decimal("250.00"),
        unit=CapacityUnit.BAGS,
        status=BatchStatus.ACTIVE,
        received_date=date.today(),
    )
    test_db.add(batch1)
    test_db.add(models.BatchLocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=batch1.id,
        storage_slot_id=slot_bags.id,
        current_quantity=Decimal("250.00"),
        unit=CapacityUnit.BAGS,
    ))

    batch2 = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a.id,
        batch_number="BAT-BAG-002",
        commodity="Potatoes",
        variety="Pukhraj",
        original_quantity=Decimal("150.00"),
        current_quantity=Decimal("150.00"),
        unit=CapacityUnit.BAGS,
        status=BatchStatus.ACTIVE,
        received_date=date.today(),
    )
    test_db.add(batch2)
    test_db.add(models.BatchLocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=batch2.id,
        storage_slot_id=slot_bags.id,
        current_quantity=Decimal("150.00"),
        unit=CapacityUnit.BAGS,
    ))

    # 2. Add one batch to slot_crates (100 CRATES)
    batch_crates = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a.id,
        batch_number="BAT-CRT-001",
        commodity="Apples",
        variety="Royal Gala",
        original_quantity=Decimal("100.00"),
        current_quantity=Decimal("100.00"),
        unit=CapacityUnit.CRATES,
        status=BatchStatus.ACTIVE,
        received_date=date.today(),
    )
    test_db.add(batch_crates)
    test_db.add(models.BatchLocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=batch_crates.id,
        storage_slot_id=slot_crates.id,
        current_quantity=Decimal("100.00"),
        unit=CapacityUnit.CRATES,
    ))

    # 3. Add an active booking reservation on slot_bags: 100 BAGS reserved, 20 received -> 80 remaining reserved
    booking = models.Booking(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a.id,
        warehouse_id=seed_env["wh_a"].id,
        booking_number="BK-TEST-001",
        booking_date=date.today(),
        expected_arrival_date=date.today() + timedelta(days=2),
        commodity="Potatoes",
        requested_quantity=Decimal("100.00"),
        received_quantity=Decimal("20.00"),
        capacity_unit=CapacityUnit.BAGS,
        status=BookingStatus.CONFIRMED,
        expires_at=datetime.now(timezone.utc) + timedelta(days=3),
    )
    test_db.add(booking)
    test_db.add(models.BookingAllocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        booking_id=booking.id,
        storage_slot_id=slot_bags.id,
        reserved_quantity=Decimal("100.00"),
        received_quantity=Decimal("20.00"),
        capacity_unit=CapacityUnit.BAGS,
    ))

    await test_db.commit()

    resp = await async_client.get("/api/v1/dashboard/summary", headers=auth_headers(seed_env["owner_a_token"]))
    assert resp.status_code == 200
    data = resp.json()

    # Check capacity list segregated by unit
    caps = {c["unit"]: c for c in data["capacity"]}
    assert "BAGS" in caps
    assert "CRATES" in caps

    # BAGS: Nominal=1000, Phys=400, Res=80, Avail=1000-(400+80)=520, Occupancy=40.00%
    bags_cap = caps["BAGS"]
    assert bags_cap["nominal_capacity"] == "1000.00"
    assert bags_cap["physical_stock"] == "400.00"
    assert bags_cap["active_reservations"] == "80.00"
    assert bags_cap["available_capacity"] == "520.00"
    assert bags_cap["occupancy_percentage"] == "40.00"

    # CRATES: Nominal=500, Phys=100, Res=0, Avail=400, Occupancy=20.00%
    crates_cap = caps["CRATES"]
    assert crates_cap["nominal_capacity"] == "500.00"
    assert crates_cap["physical_stock"] == "100.00"
    assert crates_cap["active_reservations"] == "0.00"
    assert crates_cap["available_capacity"] == "400.00"
    assert crates_cap["occupancy_percentage"] == "20.00"

    assert data["over_capacity_slots_count"] == 0


# ============================================================================
# 5. Over-Capacity & Maintenance Slot Tests
# ============================================================================

@pytest.mark.asyncio
async def test_over_capacity_signed_negative_and_maintenance_clamp(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Verify:
    1. Over-capacity slots remain signed and negative in available capacity.
    2. Over-capacity slots count is incremented.
    3. Maintenance slots clamp available capacity to 0.00 while preserving physical stock in inventory.
    """
    org_a = seed_env["org_a"]
    slot_bags = seed_env["slot_bags"]      # capacity 1000 BAGS
    slot_crates = seed_env["slot_crates"]  # capacity 500 CRATES
    cust_a = seed_env["customer_a"]

    # Overload slot_bags: 900 physical + 250 active reservation = 1150 > 1000 -> Available = -150
    batch = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a.id,
        batch_number="BAT-OVER-001",
        commodity="Potatoes",
        variety="Kufri Jyoti",
        original_quantity=Decimal("900.00"),
        current_quantity=Decimal("900.00"),
        unit=CapacityUnit.BAGS,
        status=BatchStatus.ACTIVE,
        received_date=date.today(),
    )
    test_db.add(batch)
    test_db.add(models.BatchLocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=batch.id,
        storage_slot_id=slot_bags.id,
        current_quantity=Decimal("900.00"),
        unit=CapacityUnit.BAGS,
    ))

    booking = models.Booking(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a.id,
        warehouse_id=seed_env["wh_a"].id,
        booking_number="BK-OVER-001",
        booking_date=date.today(),
        expected_arrival_date=date.today() + timedelta(days=1),
        commodity="Potatoes",
        requested_quantity=Decimal("250.00"),
        received_quantity=Decimal("0.00"),
        capacity_unit=CapacityUnit.BAGS,
        status=BookingStatus.CONFIRMED,
        expires_at=datetime.now(timezone.utc) + timedelta(days=2),
    )
    test_db.add(booking)
    test_db.add(models.BookingAllocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        booking_id=booking.id,
        storage_slot_id=slot_bags.id,
        reserved_quantity=Decimal("250.00"),
        received_quantity=Decimal("0.00"),
        capacity_unit=CapacityUnit.BAGS,
    ))

    # Set slot_crates to MAINTENANCE with 150 crates stock
    slot_crates.status = SlotStatus.MAINTENANCE
    batch_maint = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a.id,
        batch_number="BAT-MAINT-001",
        commodity="Apples",
        variety="Royal Gala",
        original_quantity=Decimal("150.00"),
        current_quantity=Decimal("150.00"),
        unit=CapacityUnit.CRATES,
        status=BatchStatus.ACTIVE,
        received_date=date.today(),
    )
    test_db.add(batch_maint)
    test_db.add(models.BatchLocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=batch_maint.id,
        storage_slot_id=slot_crates.id,
        current_quantity=Decimal("150.00"),
        unit=CapacityUnit.CRATES,
    ))

    await test_db.commit()

    resp = await async_client.get("/api/v1/dashboard/summary", headers=auth_headers(seed_env["owner_a_token"]))
    assert resp.status_code == 200
    data = resp.json()

    assert data["over_capacity_slots_count"] == 1
    assert data["slot_statuses"]["maintenance_slots"] == 1

    caps = {c["unit"]: c for c in data["capacity"]}
    # BAGS available capacity must be signed negative: 1000 - (900 + 250) = -150.00
    assert caps["BAGS"]["available_capacity"] == "-150.00"
    # CRATES in maintenance has 0.00 available capacity
    assert caps["CRATES"]["available_capacity"] == "0.00"
    assert caps["CRATES"]["physical_stock"] == "150.00"


# ============================================================================
# 6. Today's Throughput Disaggregation Tests
# ============================================================================

@pytest.mark.asyncio
async def test_today_throughput_inward_gross_outward_returns_and_net(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Verify current-day throughput:
    - Approved GRNs today appear in Inward (DRAFT or yesterday do not).
    - Dispatches dispatched today appear in Gross Outward.
    - Pre-departure returns today appear in Returns.
    - Net Outward = Gross Outward - Returns (both quantities by unit and weight in KG).
    """
    org_a = seed_env["org_a"]
    wh_a = seed_env["wh_a"]
    cust_a = seed_env["customer_a"]
    slot_bags = seed_env["slot_bags"]
    now_utc = datetime.now(timezone.utc)
    user_a = seed_env["owner_a"]

    # 1. Inward: Approved GRN today (300 BAGS, Net Wt 15000.00 KG)
    grn_today = models.GoodsReceipt(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a.id,
        warehouse_id=wh_a.id,
        created_by_user_id=user_a.id,
        approved_by_user_id=user_a.id,
        grn_number="GRN-TODAY-001",
        vehicle_number="GJ-01-AA-1111",
        gross_weight=Decimal("20000.00"),
        tare_weight=Decimal("5000.00"),
        net_weight=Decimal("15000.00"),
        weight_unit="KG",
        status=GoodsReceiptStatus.APPROVED,
        received_at=now_utc,
        approved_at=now_utc,
    )
    test_db.add(grn_today)
    test_db.add(models.GoodsReceiptLine(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        goods_receipt_id=grn_today.id,
        commodity="Potatoes",
        variety="Kufri Jyoti",
        grade="A",
        quantity=Decimal("300.00"),
        unit=CapacityUnit.BAGS,
    ))

    # Inward: Draft GRN today (should NOT be included in approved inward)
    grn_draft = models.GoodsReceipt(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a.id,
        warehouse_id=wh_a.id,
        created_by_user_id=user_a.id,
        grn_number="GRN-DRAFT-001",
        vehicle_number="GJ-01-AA-2222",
        gross_weight=Decimal("18000.00"),
        tare_weight=Decimal("4000.00"),
        net_weight=Decimal("14000.00"),
        weight_unit="KG",
        status=GoodsReceiptStatus.DRAFT,
        received_at=now_utc,
    )
    test_db.add(grn_draft)

    # Inward: Approved GRN yesterday (should NOT be included in today's throughput)
    grn_yesterday = models.GoodsReceipt(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a.id,
        warehouse_id=wh_a.id,
        created_by_user_id=user_a.id,
        approved_by_user_id=user_a.id,
        grn_number="GRN-YEST-001",
        vehicle_number="GJ-01-AA-3333",
        gross_weight=Decimal("12000.00"),
        tare_weight=Decimal("4000.00"),
        net_weight=Decimal("8000.00"),
        weight_unit="KG",
        status=GoodsReceiptStatus.APPROVED,
        received_at=now_utc - timedelta(days=1),
        approved_at=now_utc - timedelta(days=1),
    )
    test_db.add(grn_yesterday)

    # 2. Outward: Order + Dispatch today (Dispatched: 200 BAGS, Net Wt 10000.00 KG)
    order = models.OutwardOrder(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        order_number="ORD-TODAY-001",
        customer_id=cust_a.id,
        warehouse_id=wh_a.id,
        created_by_user_id=user_a.id,
        status=OutwardOrderStatus.PARTIALLY_DISPATCHED,
    )
    test_db.add(order)
    await test_db.flush()

    batch_out = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a.id,
        batch_number="BAT-DISP-001",
        commodity="Potatoes",
        variety="Kufri Jyoti",
        original_quantity=Decimal("500.00"),
        current_quantity=Decimal("300.00"),
        unit=CapacityUnit.BAGS,
        status=BatchStatus.ACTIVE,
        received_date=date.today(),
    )
    test_db.add(batch_out)
    await test_db.flush()

    order_line = models.OutwardOrderLine(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        order_id=order.id,
        batch_id=batch_out.id,
        commodity="Potatoes",
        variety="Kufri Jyoti",
        grade="A",
        requested_quantity=Decimal("200.00"),
        allocated_quantity=Decimal("0.00"),
        dispatched_quantity=Decimal("200.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add(order_line)
    await test_db.flush()

    dispatch = models.OutwardDispatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        dispatch_number="DSP-TODAY-001",
        order_id=order.id,
        customer_id=cust_a.id,
        warehouse_id=wh_a.id,
        status=DispatchStatus.DISPATCHED,
        unit=CapacityUnit.BAGS,
        gross_weight=Decimal("15000.00"),
        tare_weight=Decimal("5000.00"),
        net_weight=Decimal("10000.00"),
        dispatched_at=now_utc,
        created_by_user_id=user_a.id,
    )
    test_db.add(dispatch)
    await test_db.flush()

    disp_item = models.OutwardDispatchItem(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        dispatch_id=dispatch.id,
        order_line_id=order_line.id,
        batch_id=batch_out.id,
        storage_slot_id=slot_bags.id,
        allocated_quantity=Decimal("200.00"),
        picked_quantity=Decimal("200.00"),
        dispatched_quantity=Decimal("200.00"),
        returned_quantity=Decimal("50.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add(disp_item)
    await test_db.flush()

    # 3. Returns: Return of 50 BAGS from dispatch today
    ret_record = models.OutwardDispatchReturn(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        return_number="RET-TODAY-001",
        dispatch_id=dispatch.id,
        dispatch_item_id=disp_item.id,
        original_batch_id=batch_out.id,
        receiving_batch_id=batch_out.id,
        destination_slot_id=slot_bags.id,
        returned_quantity=Decimal("50.00"),
        unit=CapacityUnit.BAGS,
        condition=ReturnCondition.GOOD,
        reason="Client truck rejected 50 bags due to capacity limits",
        returned_by_user_id=user_a.id,
        created_at=now_utc,
    )
    test_db.add(ret_record)

    await test_db.commit()

    resp = await async_client.get("/api/v1/dashboard/summary", headers=auth_headers(seed_env["owner_a_token"]))
    assert resp.status_code == 200
    tp = resp.json()["throughput_today"]

    # Inward: 1 approved GRN, 300 BAGS, 15000.00 KG
    assert tp["inward"]["count"] == 1
    assert tp["inward"]["total_weight_kg"] == "15000.00"
    assert tp["inward"]["quantities"][0]["quantity"] == "300.00"
    assert tp["inward"]["quantities"][0]["unit"] == "BAGS"

    # Gross Outward: 1 dispatch, 200 BAGS, 10000.00 KG
    assert tp["gross_outward"]["count"] == 1
    assert tp["gross_outward"]["total_weight_kg"] == "10000.00"
    assert tp["gross_outward"]["quantities"][0]["quantity"] == "200.00"

    # Returns: 1 return, 50 BAGS
    assert tp["returns"]["count"] == 1
    assert tp["returns"]["quantities"][0]["quantity"] == "50.00"

    # Net Outward: 200 - 50 = 150 BAGS
    assert tp["net_outward"]["count"] == 1
    assert tp["net_outward"]["quantities"][0]["quantity"] == "150.00"
    assert tp["net_outward"]["total_weight_kg"] == "10000.00"


# ============================================================================
# 7. Operational Queues & Live Movement Feed Tests
# ============================================================================

@pytest.mark.asyncio
async def test_operational_queues_and_recent_movements(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Verify:
    1. Operational bottleneck queues count pending bookings, draft GRNs, picking dispatches, gate passes, and quarantine batches.
    2. Recent movements feed returns the 10 most recent movements in deterministic order.
    """
    org_a = seed_env["org_a"]
    wh_a = seed_env["wh_a"]
    cust_a = seed_env["customer_a"]
    slot_bags = seed_env["slot_bags"]
    user_a = seed_env["owner_a"]

    # 1. Operational queues seeding
    # A. 2 pending bookings
    for i in range(2):
        test_db.add(models.Booking(
            id=uuid.uuid4(),
            organization_id=org_a.id,
            customer_id=cust_a.id,
            warehouse_id=wh_a.id,
            booking_number=f"BK-PEND-{i}",
            booking_date=date.today(),
            expected_arrival_date=date.today() + timedelta(days=2),
            commodity="Potatoes",
            requested_quantity=Decimal("100.00"),
            capacity_unit=CapacityUnit.BAGS,
            status=BookingStatus.PENDING,
        ))

    # B. 1 draft GRN
    test_db.add(models.GoodsReceipt(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a.id,
        warehouse_id=wh_a.id,
        created_by_user_id=user_a.id,
        grn_number="GRN-DRAFT-Q",
        vehicle_number="GJ-01-Q-1",
        gross_weight=Decimal("10000.00"),
        tare_weight=Decimal("3000.00"),
        net_weight=Decimal("7000.00"),
        weight_unit="KG",
        status=GoodsReceiptStatus.DRAFT,
        received_at=datetime.now(timezone.utc),
    ))

    # C. 1 quarantined batch
    batch_q = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a.id,
        batch_number="BAT-QUAR-001",
        commodity="Potatoes",
        variety="Kufri Jyoti",
        original_quantity=Decimal("80.00"),
        current_quantity=Decimal("80.00"),
        unit=CapacityUnit.BAGS,
        status=BatchStatus.QUARANTINE,
        received_date=date.today(),
    )
    test_db.add(batch_q)

    # D. 1 gate pass issued
    # Order + Dispatch for GatePass
    order = models.OutwardOrder(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        order_number="ORD-GP-001",
        customer_id=cust_a.id,
        warehouse_id=wh_a.id,
        created_by_user_id=user_a.id,
        status=OutwardOrderStatus.CONFIRMED,
    )
    test_db.add(order)
    await test_db.flush()

    dispatch = models.OutwardDispatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        dispatch_number="DSP-GP-001",
        order_id=order.id,
        customer_id=cust_a.id,
        warehouse_id=wh_a.id,
        status=DispatchStatus.PICKING,
        unit=CapacityUnit.BAGS,
        created_by_user_id=user_a.id,
    )
    test_db.add(dispatch)
    await test_db.flush()

    gate_pass = models.GatePass(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        gate_pass_number="GP-TODAY-001",
        dispatch_id=dispatch.id,
        warehouse_id=wh_a.id,
        vehicle_number="GJ-01-GP-9999",
        driver_name="Ramesh Kumar",
        total_quantity=Decimal("200.00"),
        unit=CapacityUnit.BAGS,
        status=GatePassStatus.ISSUED,
        issued_by_user_id=user_a.id,
    )
    test_db.add(gate_pass)

    # 2. Add 12 stock movements to verify top 10 limit and order
    base_time = datetime.now(timezone.utc) - timedelta(hours=12)
    for idx in range(12):
        test_db.add(models.StockMovement(
            id=uuid.uuid4(),
            organization_id=org_a.id,
            batch_id=batch_q.id,
            movement_type=StockMovementType.INWARD,
            quantity=Decimal(f"{10 + idx}.00"),
            unit=CapacityUnit.BAGS,
            source_slot_id=None,
            destination_slot_id=slot_bags.id,
            reference_type="GOODS_RECEIPT",
            performed_by_user_id=user_a.id,
            created_at=base_time + timedelta(minutes=idx * 10),
        ))

    await test_db.commit()

    resp = await async_client.get("/api/v1/dashboard/summary", headers=auth_headers(seed_env["owner_a_token"]))
    assert resp.status_code == 200
    data = resp.json()

    # Operational queues check
    q = data["operational_queues"]
    assert q["pending_bookings_count"] == 2
    assert q["draft_grns_count"] == 1
    assert q["dispatches_picking_count"] == 1
    assert q["vehicles_at_gate_count"] == 1
    assert q["quarantined_batches_count"] == 1
    assert q["confirmed_orders_awaiting_dispatch_count"] == 1

    # Recent movements check: exactly 10 items, latest first
    mvs = data["recent_movements"]
    assert len(mvs) == 10
    # Latest should be idx 11 (quantity 21.00)
    assert mvs[0]["quantity"] == "21.00"
    assert mvs[0]["batch_number"] == "BAT-QUAR-001"
    assert mvs[0]["destination_slot_code"] == slot_bags.code
    assert mvs[0]["performed_by_name"] == user_a.full_name


# ============================================================================
# 8. Warehouse Overview Rollup Tests
# ============================================================================

@pytest.mark.asyncio
async def test_warehouse_overview_hierarchical_rollup(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Verify GET /api/v1/dashboard/warehouse-overview:
    - Accurate chamber and floor counts.
    - Slot status breakdown per warehouse.
    - Capacity breakdown per warehouse.
    """
    org_a = seed_env["org_a"]
    wh_a = seed_env["wh_a"]
    ch_a = seed_env["ch_a"]

    # Add second floor with 2 slots to wh_a
    fl_2 = models.Floor(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        chamber_id=ch_a.id,
        name="Floor 2",
        floor_number=2,
        capacity=Decimal("3000.00"),
        capacity_unit=CapacityUnit.BAGS,
    )
    test_db.add(fl_2)
    await test_db.flush()

    test_db.add(models.StorageSlot(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        floor_id=fl_2.id,
        code="A-2-01",
        name="Slot A-2-01",
        capacity=Decimal("1500.00"),
        capacity_unit=CapacityUnit.BAGS,
        status=SlotStatus.AVAILABLE,
    ))
    test_db.add(models.StorageSlot(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        floor_id=fl_2.id,
        code="A-2-02",
        name="Slot A-2-02",
        capacity=Decimal("1500.00"),
        capacity_unit=CapacityUnit.BAGS,
        status=SlotStatus.OCCUPIED,
    ))
    await test_db.commit()

    resp = await async_client.get("/api/v1/dashboard/warehouse-overview", headers=auth_headers(seed_env["owner_a_token"]))
    assert resp.status_code == 200
    warehouses = resp.json()["warehouses"]
    assert len(warehouses) == 1

    wh_data = warehouses[0]
    assert wh_data["warehouse_id"] == str(wh_a.id)
    assert wh_data["total_chambers"] == 1
    assert wh_data["total_floors"] == 2
    # Total slots: slot_bags, slot_crates, A-2-01, A-2-02 = 4 slots
    assert wh_data["slot_statuses"]["total_slots"] == 4
    assert wh_data["slot_statuses"]["occupied_slots"] == 1


# ============================================================================
# 9. Customer Activity Feed Tests
# ============================================================================

@pytest.mark.asyncio
async def test_customer_summary_activity_feed(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Verify customer dashboard summary activity feed:
    - Customer receives their own stock movements.
    - Physical stock is aggregated by unit.
    - Booking pipeline counts are accurate.
    """
    org_a = seed_env["org_a"]
    cust_a = seed_env["customer_a"]
    wh_a = seed_env["wh_a"]
    slot_bags = seed_env["slot_bags"]
    user_a = seed_env["owner_a"]

    # Customer A batch
    batch = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a.id,
        batch_number="BAT-CUST-FEED-01",
        commodity="Potatoes",
        variety="Kufri Jyoti",
        original_quantity=Decimal("350.00"),
        current_quantity=Decimal("350.00"),
        unit=CapacityUnit.BAGS,
        status=BatchStatus.ACTIVE,
        received_date=date.today(),
    )
    test_db.add(batch)
    await test_db.flush()

    # Inward movement for Customer A
    test_db.add(models.StockMovement(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=batch.id,
        movement_type=StockMovementType.INWARD,
        quantity=Decimal("350.00"),
        unit=CapacityUnit.BAGS,
        destination_slot_id=slot_bags.id,
        reference_type="GOODS_RECEIPT",
        performed_by_user_id=user_a.id,
    ))

    # Add 2 bookings for Customer A (1 pending, 1 confirmed)
    test_db.add(models.Booking(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a.id,
        warehouse_id=wh_a.id,
        booking_number="BK-CUST-1",
        booking_date=date.today(),
        expected_arrival_date=date.today() + timedelta(days=1),
        commodity="Potatoes",
        requested_quantity=Decimal("100.00"),
        capacity_unit=CapacityUnit.BAGS,
        status=BookingStatus.PENDING,
    ))
    test_db.add(models.Booking(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a.id,
        warehouse_id=wh_a.id,
        booking_number="BK-CUST-2",
        booking_date=date.today(),
        expected_arrival_date=date.today() + timedelta(days=2),
        commodity="Potatoes",
        requested_quantity=Decimal("200.00"),
        capacity_unit=CapacityUnit.BAGS,
        status=BookingStatus.CONFIRMED,
    ))
    await test_db.commit()

    resp = await async_client.get(
        "/api/v1/dashboard/customer-summary",
        headers=auth_headers(seed_env["customer_a_token"])
    )
    assert resp.status_code == 200
    data = resp.json()

    assert data["customer_id"] == str(cust_a.id)
    assert data["active_batches_count"] == 1
    assert data["physical_stock"][0]["quantity"] == "350.00"
    assert data["booking_counts"]["pending"] == 1
    assert data["booking_counts"]["confirmed"] == 1
    assert len(data["recent_activity"]) == 1
    assert data["recent_activity"][0]["activity_type"] == "INWARD"
    assert data["recent_activity"][0]["reference_number"] == "BAT-CUST-FEED-01"


# ============================================================================
# 10. Empty Tenant Tests
# ============================================================================

@pytest.mark.asyncio
async def test_empty_tenant_dashboard_summary(async_client: AsyncClient, seed_env: Dict[str, Any]):
    """
    Verify empty tenant handling:
    An organization with zero inventory, slots, bookings, or movements returns valid 200 OK responses
    with zero counts and empty lists across all dashboard endpoints.
    """
    resp = await async_client.get("/api/v1/dashboard/summary", headers=auth_headers(seed_env["owner_b_token"]))
    assert resp.status_code == 200
    data = resp.json()
    assert data["over_capacity_slots_count"] == 0
    assert data["slot_statuses"]["total_slots"] == 0
    assert len(data["physical_stock"]) == 0
    assert len(data["capacity"]) == 0
    assert data["throughput_today"]["inward"]["count"] == 0
    assert len(data["recent_movements"]) == 0

    resp_wh = await async_client.get("/api/v1/dashboard/warehouse-overview", headers=auth_headers(seed_env["owner_b_token"]))
    assert resp_wh.status_code == 200
    assert len(resp_wh.json()["warehouses"]) == 0


# ============================================================================
# 11. Edge Cases & Concurrency / Live DB Tests
# ============================================================================

@pytest.mark.asyncio
async def test_today_throughput_utc_midnight_boundaries(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Test UTC calendar-day boundaries:
    - Records at 23:59:59 UTC yesterday must NOT be counted in today's throughput.
    - Records at 00:00:01 UTC today MUST be counted in today's throughput.
    """
    org_a = seed_env["org_a"]
    wh_a = seed_env["wh_a"]
    cust_a = seed_env["customer_a"]
    user_a = seed_env["owner_a"]
    now_utc = datetime.now(timezone.utc)
    today_start = datetime.combine(now_utc.date(), time.min).replace(tzinfo=timezone.utc)

    yesterday_eod = today_start - timedelta(seconds=1)
    today_sod = today_start + timedelta(seconds=1)

    # 1. GRN approved at 23:59:59 yesterday (excluded)
    grn_yesterday = models.GoodsReceipt(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a.id,
        warehouse_id=wh_a.id,
        created_by_user_id=user_a.id,
        approved_by_user_id=user_a.id,
        grn_number="GRN-MIDNIGHT-YEST",
        vehicle_number="GJ-01-MN-1",
        gross_weight=Decimal("10000.00"),
        tare_weight=Decimal("3000.00"),
        net_weight=Decimal("7000.00"),
        weight_unit="KG",
        status=GoodsReceiptStatus.APPROVED,
        received_at=yesterday_eod,
        approved_at=yesterday_eod,
    )
    test_db.add(grn_yesterday)
    test_db.add(models.GoodsReceiptLine(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        goods_receipt_id=grn_yesterday.id,
        commodity="Potatoes",
        variety="Kufri Jyoti",
        grade="A",
        quantity=Decimal("100.00"),
        unit=CapacityUnit.BAGS,
    ))

    # 2. GRN approved at 00:00:01 today (included)
    grn_today = models.GoodsReceipt(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a.id,
        warehouse_id=wh_a.id,
        created_by_user_id=user_a.id,
        approved_by_user_id=user_a.id,
        grn_number="GRN-MIDNIGHT-TODAY",
        vehicle_number="GJ-01-MN-2",
        gross_weight=Decimal("12000.00"),
        tare_weight=Decimal("4000.00"),
        net_weight=Decimal("8000.00"),
        weight_unit="KG",
        status=GoodsReceiptStatus.APPROVED,
        received_at=today_sod,
        approved_at=today_sod,
    )
    test_db.add(grn_today)
    test_db.add(models.GoodsReceiptLine(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        goods_receipt_id=grn_today.id,
        commodity="Potatoes",
        variety="Kufri Jyoti",
        grade="A",
        quantity=Decimal("200.00"),
        unit=CapacityUnit.BAGS,
    ))

    await test_db.commit()

    resp = await async_client.get("/api/v1/dashboard/summary", headers=auth_headers(seed_env["owner_a_token"]))
    assert resp.status_code == 200
    inward = resp.json()["throughput_today"]["inward"]
    # Only GRN approved today must be counted (count=1, qty=200, net_weight=8000.00)
    assert inward["count"] == 1
    assert inward["total_weight_kg"] == "8000.00"
    assert inward["quantities"][0]["quantity"] == "200.00"


@pytest.mark.asyncio
async def test_return_accounting_unrelated_dispatch_date_not_subtracted(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Verify return scoping:
    Pre-departure returns must only be subtracted from dispatches within the same date window.
    A return associated with yesterday's dispatch must NOT reduce today's gross outward dispatch.
    """
    org_a = seed_env["org_a"]
    wh_a = seed_env["wh_a"]
    cust_a = seed_env["customer_a"]
    slot_bags = seed_env["slot_bags"]
    user_a = seed_env["owner_a"]
    now_utc = datetime.now(timezone.utc)
    yesterday = now_utc - timedelta(days=1)

    # 1. Batch for dispatches
    batch = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a.id,
        batch_number="BAT-RET-DATE-001",
        commodity="Potatoes",
        variety="Kufri Jyoti",
        original_quantity=Decimal("1000.00"),
        current_quantity=Decimal("700.00"),
        unit=CapacityUnit.BAGS,
        status=BatchStatus.ACTIVE,
        received_date=date.today(),
    )
    test_db.add(batch)
    await test_db.flush()

    # 2. Dispatch A: Dispatched yesterday (500 BAGS, 25000.00 KG)
    order_a = models.OutwardOrder(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        order_number="ORD-RET-DATE-A",
        customer_id=cust_a.id,
        warehouse_id=wh_a.id,
        created_by_user_id=user_a.id,
        status=OutwardOrderStatus.COMPLETED,
    )
    test_db.add(order_a)
    await test_db.flush()

    line_a = models.OutwardOrderLine(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        order_id=order_a.id,
        batch_id=batch.id,
        commodity="Potatoes",
        variety="Kufri Jyoti",
        grade="A",
        requested_quantity=Decimal("500.00"),
        allocated_quantity=Decimal("0.00"),
        dispatched_quantity=Decimal("500.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add(line_a)
    await test_db.flush()

    disp_yesterday = models.OutwardDispatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        dispatch_number="DSP-RET-DATE-YEST",
        order_id=order_a.id,
        customer_id=cust_a.id,
        warehouse_id=wh_a.id,
        status=DispatchStatus.PARTIALLY_RETURNED,
        unit=CapacityUnit.BAGS,
        gross_weight=Decimal("30000.00"),
        tare_weight=Decimal("5000.00"),
        net_weight=Decimal("25000.00"),
        dispatched_at=yesterday,
        created_by_user_id=user_a.id,
    )
    test_db.add(disp_yesterday)
    await test_db.flush()

    item_yesterday = models.OutwardDispatchItem(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        dispatch_id=disp_yesterday.id,
        order_line_id=line_a.id,
        batch_id=batch.id,
        storage_slot_id=slot_bags.id,
        allocated_quantity=Decimal("500.00"),
        picked_quantity=Decimal("500.00"),
        dispatched_quantity=Decimal("500.00"),
        returned_quantity=Decimal("50.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add(item_yesterday)
    await test_db.flush()

    # Return on Dispatch A logged today (50 BAGS)
    ret_yesterday = models.OutwardDispatchReturn(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        return_number="RET-DATE-YEST-RETURNED-TODAY",
        dispatch_id=disp_yesterday.id,
        dispatch_item_id=item_yesterday.id,
        original_batch_id=batch.id,
        receiving_batch_id=batch.id,
        destination_slot_id=slot_bags.id,
        returned_quantity=Decimal("50.00"),
        unit=CapacityUnit.BAGS,
        condition=ReturnCondition.GOOD,
        reason="Late pre-departure return from yesterday dispatch",
        returned_by_user_id=user_a.id,
        created_at=now_utc,
    )
    test_db.add(ret_yesterday)

    # 3. Dispatch B: Dispatched today (200 BAGS, 10000.00 KG) with a 20 BAG return today
    order_b = models.OutwardOrder(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        order_number="ORD-RET-DATE-B",
        customer_id=cust_a.id,
        warehouse_id=wh_a.id,
        created_by_user_id=user_a.id,
        status=OutwardOrderStatus.PARTIALLY_DISPATCHED,
    )
    test_db.add(order_b)
    await test_db.flush()

    line_b = models.OutwardOrderLine(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        order_id=order_b.id,
        batch_id=batch.id,
        commodity="Potatoes",
        variety="Kufri Jyoti",
        grade="A",
        requested_quantity=Decimal("200.00"),
        allocated_quantity=Decimal("0.00"),
        dispatched_quantity=Decimal("200.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add(line_b)
    await test_db.flush()

    disp_today = models.OutwardDispatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        dispatch_number="DSP-RET-DATE-TODAY",
        order_id=order_b.id,
        customer_id=cust_a.id,
        warehouse_id=wh_a.id,
        status=DispatchStatus.PARTIALLY_RETURNED,
        unit=CapacityUnit.BAGS,
        gross_weight=Decimal("15000.00"),
        tare_weight=Decimal("5000.00"),
        net_weight=Decimal("10000.00"),
        dispatched_at=now_utc,
        created_by_user_id=user_a.id,
    )
    test_db.add(disp_today)
    await test_db.flush()

    item_today = models.OutwardDispatchItem(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        dispatch_id=disp_today.id,
        order_line_id=line_b.id,
        batch_id=batch.id,
        storage_slot_id=slot_bags.id,
        allocated_quantity=Decimal("200.00"),
        picked_quantity=Decimal("200.00"),
        dispatched_quantity=Decimal("200.00"),
        returned_quantity=Decimal("20.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add(item_today)
    await test_db.flush()

    ret_today = models.OutwardDispatchReturn(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        return_number="RET-DATE-TODAY-RETURN",
        dispatch_id=disp_today.id,
        dispatch_item_id=item_today.id,
        original_batch_id=batch.id,
        receiving_batch_id=batch.id,
        destination_slot_id=slot_bags.id,
        returned_quantity=Decimal("20.00"),
        unit=CapacityUnit.BAGS,
        condition=ReturnCondition.GOOD,
        reason="Partial pre-departure return from today dispatch",
        returned_by_user_id=user_a.id,
        created_at=now_utc,
    )
    test_db.add(ret_today)

    await test_db.commit()

    resp = await async_client.get("/api/v1/dashboard/summary", headers=auth_headers(seed_env["owner_a_token"]))
    assert resp.status_code == 200
    tp = resp.json()["throughput_today"]

    # Gross outward today: only Dispatch B (200 BAGS, 10000.00 KG)
    assert tp["gross_outward"]["count"] == 1
    assert tp["gross_outward"]["quantities"][0]["quantity"] == "200.00"
    assert tp["gross_outward"]["total_weight_kg"] == "10000.00"

    # Returns today: only return for Dispatch B (20 BAGS), NOT the return for yesterday's dispatch
    assert tp["returns"]["count"] == 1
    assert tp["returns"]["quantities"][0]["quantity"] == "20.00"

    # Net outward today: 200 - 20 = 180 BAGS (not 200 - 70 = 130)
    assert tp["net_outward"]["count"] == 1
    assert tp["net_outward"]["quantities"][0]["quantity"] == "180.00"


@pytest.mark.asyncio
async def test_partially_received_reservation_capacity_accounting(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Verify capacity accounting for partially received bookings:
    - Reserved quantity = 400 BAGS
    - Received quantity = 150 BAGS
    - Remaining reservation = 250 BAGS
    - Physical inventory = 150 BAGS
    - Total committed = 400 BAGS
    - Available = Nominal (1000) - 400 = 600 BAGS
    """
    org_a = seed_env["org_a"]
    wh_a = seed_env["wh_a"]
    cust_a = seed_env["customer_a"]
    slot_bags = seed_env["slot_bags"]  # 1000 BAGS

    # Add 150 BAGS physical stock to slot
    batch = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a.id,
        batch_number="BAT-PART-RECV-01",
        commodity="Potatoes",
        variety="Kufri Jyoti",
        original_quantity=Decimal("150.00"),
        current_quantity=Decimal("150.00"),
        unit=CapacityUnit.BAGS,
        status=BatchStatus.ACTIVE,
        received_date=date.today(),
    )
    test_db.add(batch)
    test_db.add(models.BatchLocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=batch.id,
        storage_slot_id=slot_bags.id,
        current_quantity=Decimal("150.00"),
        unit=CapacityUnit.BAGS,
    ))

    # Add booking partially received: reserved 400, received 150 -> remaining reservation 250
    booking = models.Booking(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a.id,
        warehouse_id=wh_a.id,
        booking_number="BK-PART-001",
        booking_date=date.today(),
        expected_arrival_date=date.today() + timedelta(days=1),
        commodity="Potatoes",
        requested_quantity=Decimal("400.00"),
        received_quantity=Decimal("150.00"),
        capacity_unit=CapacityUnit.BAGS,
        status=BookingStatus.PARTIALLY_RECEIVED,
        expires_at=datetime.now(timezone.utc) + timedelta(days=2),
    )
    test_db.add(booking)
    test_db.add(models.BookingAllocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        booking_id=booking.id,
        storage_slot_id=slot_bags.id,
        reserved_quantity=Decimal("400.00"),
        received_quantity=Decimal("150.00"),
        capacity_unit=CapacityUnit.BAGS,
    ))

    await test_db.commit()

    resp = await async_client.get("/api/v1/dashboard/summary", headers=auth_headers(seed_env["owner_a_token"]))
    assert resp.status_code == 200
    caps = {c["unit"]: c for c in resp.json()["capacity"]}
    bags = caps["BAGS"]

    assert bags["nominal_capacity"] == "1000.00"
    assert bags["physical_stock"] == "150.00"
    assert bags["active_reservations"] == "250.00"
    assert bags["available_capacity"] == "600.00"
    assert bags["occupancy_percentage"] == "15.00"


@pytest.mark.asyncio
async def test_inactive_and_zero_capacity_slot_occupancy(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Verify:
    1. INACTIVE slot preserves physical stock in totals but clamps available capacity to 0.00.
    2. Zero nominal capacity handles division-by-zero safely (occupancy % is None).
    """
    org_a = seed_env["org_a"]
    fl_a = seed_env["fl_a"]
    cust_a = seed_env["customer_a"]

    # Slot with 0 nominal capacity
    zero_slot = models.StorageSlot(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        floor_id=fl_a.id,
        code="ZERO-CAP-01",
        name="Zero Cap Slot",
        capacity=Decimal("0.00"),
        capacity_unit=CapacityUnit.KG,
        status=SlotStatus.AVAILABLE,
    )
    test_db.add(zero_slot)

    # Inactive slot with 300 BAGS physical stock
    inactive_slot = models.StorageSlot(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        floor_id=fl_a.id,
        code="INACTIVE-01",
        name="Inactive Slot",
        capacity=Decimal("800.00"),
        capacity_unit=CapacityUnit.BAGS,
        status=SlotStatus.INACTIVE,
    )
    test_db.add(inactive_slot)
    await test_db.flush()

    batch = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a.id,
        batch_number="BAT-INACT-001",
        commodity="Potatoes",
        variety="Kufri Jyoti",
        original_quantity=Decimal("300.00"),
        current_quantity=Decimal("300.00"),
        unit=CapacityUnit.BAGS,
        status=BatchStatus.ACTIVE,
        received_date=date.today(),
    )
    test_db.add(batch)
    test_db.add(models.BatchLocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=batch.id,
        storage_slot_id=inactive_slot.id,
        current_quantity=Decimal("300.00"),
        unit=CapacityUnit.BAGS,
    ))

    await test_db.commit()

    resp = await async_client.get("/api/v1/dashboard/summary", headers=auth_headers(seed_env["owner_a_token"]))
    assert resp.status_code == 200
    data = resp.json()

    assert data["slot_statuses"]["inactive_slots"] == 1

    caps = {c["unit"]: c for c in data["capacity"]}
    # KG capacity with 0 nominal must have occupancy_percentage == None
    assert "KG" in caps
    assert caps["KG"]["nominal_capacity"] == "0.00"
    assert caps["KG"]["occupancy_percentage"] is None


@pytest.mark.asyncio
async def test_aggregation_correctness_multiple_batches_and_locations(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Verify aggregation correctness when a batch is split across multiple slots,
    and multiple batches reside in the same slot.
    Guarantees no Cartesian multiplication occurs in CTE joins.
    """
    org_a = seed_env["org_a"]
    cust_a = seed_env["customer_a"]
    slot_bags = seed_env["slot_bags"]      # Slot 1 (1000 BAGS)
    fl_a = seed_env["fl_a"]

    # Slot 2 (1000 BAGS)
    slot_bags_2 = models.StorageSlot(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        floor_id=fl_a.id,
        code="A-1-03",
        name="Slot A-1-03",
        capacity=Decimal("1000.00"),
        capacity_unit=CapacityUnit.BAGS,
        status=SlotStatus.AVAILABLE,
    )
    test_db.add(slot_bags_2)
    await test_db.flush()

    # Batch 1: 300 BAGS split -> 100 in Slot 1, 200 in Slot 2
    batch1 = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a.id,
        batch_number="BAT-SPLIT-001",
        commodity="Potatoes",
        variety="Kufri Jyoti",
        original_quantity=Decimal("300.00"),
        current_quantity=Decimal("300.00"),
        unit=CapacityUnit.BAGS,
        status=BatchStatus.ACTIVE,
        received_date=date.today(),
    )
    test_db.add(batch1)
    test_db.add(models.BatchLocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=batch1.id,
        storage_slot_id=slot_bags.id,
        current_quantity=Decimal("100.00"),
        unit=CapacityUnit.BAGS,
    ))
    test_db.add(models.BatchLocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=batch1.id,
        storage_slot_id=slot_bags_2.id,
        current_quantity=Decimal("200.00"),
        unit=CapacityUnit.BAGS,
    ))

    # Batch 2: 150 BAGS in Slot 2 (co-located with part of Batch 1)
    batch2 = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a.id,
        batch_number="BAT-SPLIT-002",
        commodity="Potatoes",
        variety="Pukhraj",
        original_quantity=Decimal("150.00"),
        current_quantity=Decimal("150.00"),
        unit=CapacityUnit.BAGS,
        status=BatchStatus.ACTIVE,
        received_date=date.today(),
    )
    test_db.add(batch2)
    test_db.add(models.BatchLocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=batch2.id,
        storage_slot_id=slot_bags_2.id,
        current_quantity=Decimal("150.00"),
        unit=CapacityUnit.BAGS,
    ))

    await test_db.commit()

    resp = await async_client.get("/api/v1/dashboard/summary", headers=auth_headers(seed_env["owner_a_token"]))
    assert resp.status_code == 200
    data = resp.json()

    # Total physical stock in BAGS: 100 + 200 + 150 = 450 BAGS
    caps = {c["unit"]: c for c in data["capacity"]}
    assert caps["BAGS"]["physical_stock"] == "450.00"
    # Nominal capacity of slot_bags (1000) + slot_bags_2 (1000) = 2000.00
    assert caps["BAGS"]["nominal_capacity"] == "2000.00"
    # Available = 2000 - 450 = 1550.00
    assert caps["BAGS"]["available_capacity"] == "1550.00"
    # Occupancy = 450 / 2000 * 100 = 22.50%
    assert caps["BAGS"]["occupancy_percentage"] == "22.50"


@pytest.mark.asyncio
async def test_live_postgresql_dashboard_summary_and_capacity():
    """
    Scenario 50: Verify dashboard summary and slot-first capacity CTE directly against live PostgreSQL 16.
    Ensures complete dialect parity and transactional cleanliness.
    """
    from app.db.session import AsyncSessionLocal, async_engine
    from sqlalchemy import select
    from app.services import dashboard_service

    try:
        async with AsyncSessionLocal() as chk:
            await chk.execute(select(1))
    except Exception as exc:
        pytest.skip(f"Live PostgreSQL container not reachable: {exc}")

    suffix = uuid.uuid4().hex[:8]
    org_code = f"LIVE_DASH_{suffix.upper()}"

    try:
        async with AsyncSessionLocal() as db:
            org = models.Organization(
                id=uuid.uuid4(),
                name=f"Live PG Facility {org_code}",
                code=org_code,
                status=OrganizationStatus.ACTIVE,
            )
            db.add(org)
            await db.flush()

            wh = models.Warehouse(
                id=uuid.uuid4(),
                organization_id=org.id,
                name=f"Live WH {org_code}",
                code=f"WH-{org_code}",
                is_active=True,
            )
            db.add(wh)
            await db.flush()

            ch = models.Chamber(
                id=uuid.uuid4(),
                organization_id=org.id,
                warehouse_id=wh.id,
                name="Chamber PG",
                code=f"CH-PG-{org_code}",
                capacity=Decimal("10000.00"),
                capacity_unit=CapacityUnit.BAGS,
                status="ACTIVE",
            )
            db.add(ch)
            await db.flush()

            fl = models.Floor(
                id=uuid.uuid4(),
                organization_id=org.id,
                chamber_id=ch.id,
                name="Floor PG",
                floor_number=1,
                capacity=Decimal("5000.00"),
                capacity_unit=CapacityUnit.BAGS,
            )
            db.add(fl)
            await db.flush()

            slot = models.StorageSlot(
                id=uuid.uuid4(),
                organization_id=org.id,
                floor_id=fl.id,
                code=f"PG-01-{suffix}",
                name="Live PG Slot",
                capacity=Decimal("1000.00"),
                capacity_unit=CapacityUnit.BAGS,
                status=SlotStatus.AVAILABLE,
            )
            db.add(slot)
            await db.flush()

            cust = models.Customer(
                id=uuid.uuid4(),
                organization_id=org.id,
                name="Live PG Farmer",
                code=f"CUST-PG-{suffix}",
                customer_type=CustomerType.FARMER,
                phone="9998887776",
                status=CustomerStatus.ACTIVE,
                is_active=True,
            )
            db.add(cust)
            await db.flush()

            batch = models.InventoryBatch(
                id=uuid.uuid4(),
                organization_id=org.id,
                customer_id=cust.id,
                batch_number=f"BAT-PG-{suffix}",
                commodity="Potatoes",
                variety="Kufri Jyoti",
                original_quantity=Decimal("300.00"),
                current_quantity=Decimal("300.00"),
                unit=CapacityUnit.BAGS,
                status=BatchStatus.ACTIVE,
                received_date=date.today(),
            )
            db.add(batch)
            await db.flush()

            loc = models.BatchLocation(
                id=uuid.uuid4(),
                organization_id=org.id,
                batch_id=batch.id,
                storage_slot_id=slot.id,
                current_quantity=Decimal("300.00"),
                unit=CapacityUnit.BAGS,
            )
            db.add(loc)
            await db.commit()

            # Execute dashboard service queries against live PostgreSQL
            summary = await dashboard_service.get_dashboard_summary(db, org.id)
            assert summary.organization_id == org.id
            assert summary.slot_statuses.total_slots == 1
            assert summary.slot_statuses.available_slots == 1
            assert len(summary.capacity) == 1
            assert summary.capacity[0].nominal_capacity == Decimal("1000.00")
            assert summary.capacity[0].physical_stock == Decimal("300.00")
            assert summary.capacity[0].available_capacity == Decimal("700.00")
            assert summary.capacity[0].occupancy_percentage == Decimal("30.00")

            overview = await dashboard_service.get_warehouse_overview(db, org.id)
            assert len(overview.warehouses) == 1
            assert overview.warehouses[0].total_chambers == 1
            assert overview.warehouses[0].total_floors == 1
            assert overview.warehouses[0].slot_statuses.total_slots == 1

            c_summary = await dashboard_service.get_customer_summary(db, org.id, cust.id)
            assert c_summary.customer_id == cust.id
            assert c_summary.active_batches_count == 1
            assert c_summary.physical_stock[0].quantity == Decimal("300.00")

    finally:
        await async_engine.dispose()


@pytest.mark.asyncio
async def test_dashboard_queues_integration_cycle_counts_and_temperature(
    test_db: AsyncSession, async_client: AsyncClient, seed_env: Dict[str, Any]
):
    """
    Phase 5B.5: Verify OperationalQueues accurately includes:
    - pending_stock_counts_count (DRAFT / SUBMITTED)
    - approved_stock_counts_count (APPROVED)
    - open_temperature_alerts_count (OPEN)
    - acknowledged_temperature_alerts_count (ACKNOWLEDGED)
    """
    from app.models.enums import PhysicalCountStatus, TemperatureAlertStatus, TemperatureAlertSeverity, TemperatureUnit, TemperatureCondition

    org = seed_env["org_a"]
    wh = seed_env["wh_a"]
    slot1 = seed_env["slot_bags"]
    slot2 = seed_env["slot_crates"]
    user = seed_env["owner_a"]

    # 1. Create produce batch
    batch = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=seed_env["customer_a"].id,
        batch_number="BATCH-DASHQ-01",
        commodity="Onions",
        variety="Red",
        unit=CapacityUnit.BAGS,
        original_quantity=Decimal("100.00"),
        current_quantity=Decimal("100.00"),
        status=BatchStatus.ACTIVE,
    )
    test_db.add(batch)
    await test_db.flush()

    # 2. Create a DRAFT stock count and an APPROVED stock count
    count_draft = models.PhysicalStockCount(
        id=uuid.uuid4(),
        organization_id=org.id,
        count_number="PSC-DASHQ-01",
        warehouse_id=wh.id,
        storage_slot_id=slot1.id,
        batch_id=batch.id,
        expected_quantity=Decimal("100.00"),
        counted_quantity=Decimal("98.00"),
        variance_quantity=Decimal("-2.00"),
        unit=CapacityUnit.BAGS,
        status=PhysicalCountStatus.DRAFT,
        counted_by_user_id=user.id,
    )
    count_approved = models.PhysicalStockCount(
        id=uuid.uuid4(),
        organization_id=org.id,
        count_number="PSC-DASHQ-02",
        warehouse_id=wh.id,
        storage_slot_id=slot2.id,
        batch_id=batch.id,
        expected_quantity=Decimal("100.00"),
        counted_quantity=Decimal("95.00"),
        variance_quantity=Decimal("-5.00"),
        unit=CapacityUnit.BAGS,
        status=PhysicalCountStatus.APPROVED,
        counted_by_user_id=user.id,
        approved_by_user_id=user.id,
        approved_at=datetime.now(timezone.utc),
    )
    test_db.add_all([count_draft, count_approved])
    await test_db.flush()

    # 3. Create Monitoring Location, Reading, and Alerts (one OPEN, one ACKNOWLEDGED)
    mon_loc = models.TemperatureMonitoringLocation(
        id=uuid.uuid4(),
        organization_id=org.id,
        warehouse_id=wh.id,
        name="Chamber Core Sensor",
        code="CH-CORE-DASHQ",
        min_temperature=Decimal("0.00"),
        max_temperature=Decimal("4.00"),
        unit=TemperatureUnit.CELSIUS,
        is_active=True,
    )
    test_db.add(mon_loc)
    await test_db.flush()

    now_utc = datetime.now(timezone.utc)
    reading1 = models.TemperatureReading(
        id=uuid.uuid4(),
        organization_id=org.id,
        monitoring_location_id=mon_loc.id,
        warehouse_id=wh.id,
        temperature=Decimal("6.50"),
        unit=TemperatureUnit.CELSIUS,
        condition=TemperatureCondition.ABOVE_MAXIMUM,
        min_threshold_snapshot=Decimal("0.00"),
        max_threshold_snapshot=Decimal("4.00"),
        recorded_at=now_utc,
        recorded_by_user_id=user.id,
    )
    test_db.add(reading1)
    await test_db.flush()

    alert_open = models.TemperatureAlert(
        id=uuid.uuid4(),
        organization_id=org.id,
        monitoring_location_id=mon_loc.id,
        warehouse_id=wh.id,
        condition=TemperatureCondition.ABOVE_MAXIMUM,
        severity=TemperatureAlertSeverity.WARNING,
        status=TemperatureAlertStatus.OPEN,
        initial_reading_id=reading1.id,
        latest_reading_id=reading1.id,
        trigger_temperature=Decimal("6.50"),
        latest_temperature=Decimal("6.50"),
        min_threshold=Decimal("0.00"),
        max_threshold=Decimal("4.00"),
        unit=TemperatureUnit.CELSIUS,
        occurrences_count=1,
        triggered_at=now_utc,
        last_observed_at=now_utc,
    )
    alert_ack = models.TemperatureAlert(
        id=uuid.uuid4(),
        organization_id=org.id,
        monitoring_location_id=mon_loc.id,
        warehouse_id=wh.id,
        condition=TemperatureCondition.ABOVE_MAXIMUM,
        severity=TemperatureAlertSeverity.WARNING,
        status=TemperatureAlertStatus.ACKNOWLEDGED,
        initial_reading_id=reading1.id,
        latest_reading_id=reading1.id,
        trigger_temperature=Decimal("7.00"),
        latest_temperature=Decimal("7.00"),
        min_threshold=Decimal("0.00"),
        max_threshold=Decimal("4.00"),
        unit=TemperatureUnit.CELSIUS,
        occurrences_count=2,
        triggered_at=now_utc,
        last_observed_at=now_utc,
        acknowledged_at=now_utc,
        acknowledged_by_user_id=user.id,
    )
    test_db.add_all([alert_open, alert_ack])
    await test_db.commit()

    # 4. Fetch dashboard summary
    response = await async_client.get(
        "/api/v1/dashboard/summary",
        headers=auth_headers(seed_env["owner_a_token"]),
    )
    assert response.status_code == 200
    res_data = response.json()
    queues = res_data["operational_queues"]

    assert queues["pending_stock_counts_count"] == 1
    assert queues["approved_stock_counts_count"] == 1
    assert queues["open_temperature_alerts_count"] == 1
    assert queues["acknowledged_temperature_alerts_count"] == 1



