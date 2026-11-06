import asyncio
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import pytest
from httpx import AsyncClient, ASGITransport
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app import models
from app.main import app
from app.core import security
from app.db.session import AsyncSessionLocal, async_engine, get_db


# ============================================================================
# Test Fixtures & Seeding Helpers
# ============================================================================

async def create_tenant_hierarchy(
    db: AsyncSession,
    org_code: str = "BK_ORG",
    org_name: str = "Booking Test Org",
    user_email: str = "admin@bktest.com",
    role: models.UserRole = models.UserRole.OWNER,
    slot_capacity: Decimal = Decimal("500.00"),
    slot_unit: models.CapacityUnit = models.CapacityUnit.BAGS,
    second_slot: bool = False,
) -> dict:
    """Helper to seed an entire warehouse hierarchy for booking tests."""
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

    customer = models.Customer(
        organization_id=org.id,
        name=f"Customer {org_code}",
        code=f"CUST-{org_code}",
        customer_type=models.CustomerType.FARMER,
        phone="9876543210",
        is_active=True,
        status=models.CustomerStatus.ACTIVE,
    )
    db.add(customer)

    warehouse = models.Warehouse(
        organization_id=org.id,
        name=f"Warehouse {org_code}",
        code=f"WH-{org_code}",
        address="Cold Storage Industrial Area, Ahmedabad, Gujarat",
        is_active=True,
    )
    db.add(warehouse)
    await db.flush()

    chamber = models.Chamber(
        organization_id=org.id,
        warehouse_id=warehouse.id,
        name="Chamber 1",
        code=f"CH-01-{org_code}",
        capacity=Decimal("10000.00"),
        capacity_unit=slot_unit,
        status="ACTIVE",
    )
    db.add(chamber)
    await db.flush()

    floor = models.Floor(
        organization_id=org.id,
        chamber_id=chamber.id,
        name="Floor 1",
        floor_number=1,
        capacity=Decimal("5000.00"),
        capacity_unit=slot_unit,
    )
    db.add(floor)
    await db.flush()

    slot1 = models.StorageSlot(
        organization_id=org.id,
        floor_id=floor.id,
        code=f"SLOT-A1-{org_code}",
        name="Slot A-1",
        capacity=slot_capacity,
        capacity_unit=slot_unit,
        status=models.SlotStatus.AVAILABLE,
    )
    db.add(slot1)

    slot2 = None
    if second_slot:
        slot2 = models.StorageSlot(
            organization_id=org.id,
            floor_id=floor.id,
            code=f"SLOT-A2-{org_code}",
            name="Slot A-2",
            capacity=slot_capacity,
            capacity_unit=slot_unit,
            status=models.SlotStatus.AVAILABLE,
        )
        db.add(slot2)

    await db.commit()

    token = security.create_access_token(
        user_id=user.id,
        organization_id=org.id,
        role=user.role.value,
    )

    return {
        "org": org,
        "user": user,
        "customer": customer,
        "warehouse": warehouse,
        "chamber": chamber,
        "floor": floor,
        "slot1": slot1,
        "slot2": slot2,
        "token": token,
    }


# ============================================================================
# Scenario 1: Create Booking with Single Slot Allocation
# ============================================================================

@pytest.mark.asyncio
async def test_create_booking_single_slot_success(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """Verify single-slot reservation, allocation record creation, and zero inventory side effects."""
    data = await create_tenant_hierarchy(test_db, "BK_S1", "Booking Org S1", "user1@s1.com")
    auth_header = {"Authorization": f"Bearer {data['token']}"}

    payload = {
        "customer_id": str(data["customer"].id),
        "warehouse_id": str(data["warehouse"].id),
        "commodity": "Potato",
        "variety": "Kufri Jyoti",
        "requested_quantity": 200.0,
        "capacity_unit": "BAGS",
        "expected_arrival_date": str(date.today() + timedelta(days=5)),
        "preferred_slot_id": str(data["slot1"].id),
        "notes": "Advance seed potato reservation",
    }

    res = await async_client.post("/api/v1/bookings", json=payload, headers=auth_header)
    assert res.status_code == 201, res.text
    resp_data = res.json()

    assert resp_data["booking_number"].startswith(f"BK-{date.today().year}-")
    assert resp_data["status"] == "PENDING"
    assert Decimal(str(resp_data["requested_quantity"])) == Decimal("200.00")
    assert resp_data["commodity"] == "Potato"
    assert resp_data["variety"] == "Kufri Jyoti"

    # Verify single allocation created matching preferred_slot_id
    assert len(resp_data["allocations"]) == 1
    alloc = resp_data["allocations"][0]
    assert alloc["storage_slot_id"] == str(data["slot1"].id)
    assert Decimal(str(alloc["reserved_quantity"])) == Decimal("200.00")
    assert alloc["capacity_unit"] == "BAGS"


# ============================================================================
# Scenario 2: Create Booking with Multi-Slot Allocation
# ============================================================================

@pytest.mark.asyncio
async def test_create_booking_multi_slot_allocation_success(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """Verify capacity reservation spread across multiple storage slots."""
    data = await create_tenant_hierarchy(
        test_db, "BK_S2", "Booking Org S2", "user2@s2.com",
        slot_capacity=Decimal("300.00"), second_slot=True
    )
    auth_header = {"Authorization": f"Bearer {data['token']}"}

    payload = {
        "customer_id": str(data["customer"].id),
        "warehouse_id": str(data["warehouse"].id),
        "commodity": "Potato",
        "requested_quantity": 400.0,
        "capacity_unit": "BAGS",
        "expected_arrival_date": str(date.today() + timedelta(days=3)),
        "allocations": [
            {"storage_slot_id": str(data["slot1"].id), "reserved_quantity": 250.0},
            {"storage_slot_id": str(data["slot2"].id), "reserved_quantity": 150.0},
        ],
    }

    res = await async_client.post("/api/v1/bookings", json=payload, headers=auth_header)
    assert res.status_code == 201, res.text
    resp_data = res.json()

    assert Decimal(str(resp_data["requested_quantity"])) == Decimal("400.00")
    assert len(resp_data["allocations"]) == 2
    allocated_sum = sum(Decimal(str(a["reserved_quantity"])) for a in resp_data["allocations"])
    assert allocated_sum == Decimal("400.00")


# ============================================================================
# Scenario 3: Allocation Sum Mismatch Rejected (Refinement 2)
# ============================================================================

@pytest.mark.asyncio
async def test_create_booking_allocation_sum_mismatch_rejected(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """Refinement 2: Reject booking if sum of allocations != requested_quantity."""
    data = await create_tenant_hierarchy(
        test_db, "BK_S3", "Booking Org S3", "user3@s3.com",
        slot_capacity=Decimal("300.00"), second_slot=True
    )
    auth_header = {"Authorization": f"Bearer {data['token']}"}

    payload = {
        "customer_id": str(data["customer"].id),
        "warehouse_id": str(data["warehouse"].id),
        "commodity": "Potato",
        "requested_quantity": 500.0,
        "capacity_unit": "BAGS",
        "expected_arrival_date": str(date.today() + timedelta(days=3)),
        "allocations": [
            {"storage_slot_id": str(data["slot1"].id), "reserved_quantity": 250.0},
            {"storage_slot_id": str(data["slot2"].id), "reserved_quantity": 200.0},  # Sum = 450 != 500
        ],
    }

    res = await async_client.post("/api/v1/bookings", json=payload, headers=auth_header)
    assert res.status_code == 400
    assert "Sum of allocated quantities" in res.json()["detail"]


# ============================================================================
# Scenario 4: Capacity Unit Mismatch Rejected
# ============================================================================

@pytest.mark.asyncio
async def test_create_booking_capacity_unit_mismatch_rejected(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """Reject booking when booking unit (KG) does not match slot unit (BAGS)."""
    data = await create_tenant_hierarchy(
        test_db, "BK_S4", "Booking Org S4", "user4@s4.com",
        slot_capacity=Decimal("500.00"), slot_unit=models.CapacityUnit.BAGS
    )
    auth_header = {"Authorization": f"Bearer {data['token']}"}

    payload = {
        "customer_id": str(data["customer"].id),
        "warehouse_id": str(data["warehouse"].id),
        "commodity": "Potato",
        "requested_quantity": 100.0,
        "capacity_unit": "KG",  # Mismatch with BAGS
        "expected_arrival_date": str(date.today() + timedelta(days=3)),
        "preferred_slot_id": str(data["slot1"].id),
    }

    res = await async_client.post("/api/v1/bookings", json=payload, headers=auth_header)
    assert res.status_code == 400
    assert "does not match booking capacity unit" in res.json()["detail"]


# ============================================================================
# Scenario 5: Insufficient Slot Capacity Rejected (409 Conflict)
# ============================================================================

@pytest.mark.asyncio
async def test_create_booking_insufficient_slot_capacity_rejected(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """Reject booking when requested quantity exceeds slot rated capacity."""
    data = await create_tenant_hierarchy(
        test_db, "BK_S5", "Booking Org S5", "user5@s5.com",
        slot_capacity=Decimal("100.00")
    )
    auth_header = {"Authorization": f"Bearer {data['token']}"}

    payload = {
        "customer_id": str(data["customer"].id),
        "warehouse_id": str(data["warehouse"].id),
        "commodity": "Potato",
        "requested_quantity": 150.0,  # Exceeds 100.00
        "capacity_unit": "BAGS",
        "expected_arrival_date": str(date.today() + timedelta(days=3)),
        "preferred_slot_id": str(data["slot1"].id),
    }

    res = await async_client.post("/api/v1/bookings", json=payload, headers=auth_header)
    assert res.status_code == 409
    assert "Insufficient capacity" in res.json()["detail"]


# ============================================================================
# Scenario 6: Insufficient Capacity with Cumulative Active Bookings
# ============================================================================

@pytest.mark.asyncio
async def test_create_booking_accounting_for_existing_reservations(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """Slot capacity 100. Booking 1 reserves 60. Booking 2 requests 50 -> 409 Conflict."""
    data = await create_tenant_hierarchy(
        test_db, "BK_S6", "Booking Org S6", "user6@s6.com",
        slot_capacity=Decimal("100.00")
    )
    auth_header = {"Authorization": f"Bearer {data['token']}"}

    # Booking 1: 60 BAGS (succeeds)
    payload1 = {
        "customer_id": str(data["customer"].id),
        "warehouse_id": str(data["warehouse"].id),
        "commodity": "Potato",
        "requested_quantity": 60.0,
        "capacity_unit": "BAGS",
        "expected_arrival_date": str(date.today() + timedelta(days=3)),
        "preferred_slot_id": str(data["slot1"].id),
    }
    res1 = await async_client.post("/api/v1/bookings", json=payload1, headers=auth_header)
    assert res1.status_code == 201

    # Booking 2: 50 BAGS (available is 40 -> rejected)
    payload2 = {
        "customer_id": str(data["customer"].id),
        "warehouse_id": str(data["warehouse"].id),
        "commodity": "Potato",
        "requested_quantity": 50.0,
        "capacity_unit": "BAGS",
        "expected_arrival_date": str(date.today() + timedelta(days=4)),
        "preferred_slot_id": str(data["slot1"].id),
    }
    res2 = await async_client.post("/api/v1/bookings", json=payload2, headers=auth_header)
    assert res2.status_code == 409
    assert "Available: 40.00" in res2.json()["detail"]


# ============================================================================
# Scenario 7: Maintenance Slot Reservation Rejected
# ============================================================================

@pytest.mark.asyncio
async def test_create_booking_maintenance_slot_rejected(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """Slots undergoing maintenance or inactive cannot be reserved."""
    data = await create_tenant_hierarchy(
        test_db, "BK_S7", "Booking Org S7", "user7@s7.com",
        slot_capacity=Decimal("200.00")
    )
    # Set slot to MAINTENANCE
    data["slot1"].status = models.SlotStatus.MAINTENANCE
    await test_db.commit()

    auth_header = {"Authorization": f"Bearer {data['token']}"}
    payload = {
        "customer_id": str(data["customer"].id),
        "warehouse_id": str(data["warehouse"].id),
        "commodity": "Potato",
        "requested_quantity": 50.0,
        "capacity_unit": "BAGS",
        "expected_arrival_date": str(date.today() + timedelta(days=2)),
        "preferred_slot_id": str(data["slot1"].id),
    }

    res = await async_client.post("/api/v1/bookings", json=payload, headers=auth_header)
    assert res.status_code == 400
    assert "MAINTENANCE" in res.json()["detail"]


# ============================================================================
# Scenario 8: Inactive Customer Rejected
# ============================================================================

@pytest.mark.asyncio
async def test_create_booking_inactive_customer_rejected(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """Deactivated customer cannot place advance bookings."""
    data = await create_tenant_hierarchy(test_db, "BK_S8", "Booking Org S8", "user8@s8.com")
    data["customer"].is_active = False
    data["customer"].status = models.CustomerStatus.INACTIVE
    await test_db.commit()

    auth_header = {"Authorization": f"Bearer {data['token']}"}
    payload = {
        "customer_id": str(data["customer"].id),
        "warehouse_id": str(data["warehouse"].id),
        "commodity": "Potato",
        "requested_quantity": 50.0,
        "capacity_unit": "BAGS",
        "expected_arrival_date": str(date.today() + timedelta(days=2)),
        "preferred_slot_id": str(data["slot1"].id),
    }

    res = await async_client.post("/api/v1/bookings", json=payload, headers=auth_header)
    assert res.status_code == 400
    assert "inactive customer" in res.json()["detail"].lower()


# ============================================================================
# Scenario 9: List Bookings with Filters & Pagination
# ============================================================================

@pytest.mark.asyncio
async def test_list_bookings_filters_and_pagination(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """Verify listing bookings with multi-parameter filtering and pagination."""
    data = await create_tenant_hierarchy(
        test_db, "BK_S9", "Booking Org S9", "user9@s9.com",
        slot_capacity=Decimal("1000.00")
    )
    auth_header = {"Authorization": f"Bearer {data['token']}"}

    # Create 3 bookings: 2 for Potato, 1 for Onion
    for i, cmd in enumerate(["Potato", "Potato", "Onion"]):
        p = {
            "customer_id": str(data["customer"].id),
            "warehouse_id": str(data["warehouse"].id),
            "commodity": cmd,
            "requested_quantity": 50.0,
            "capacity_unit": "BAGS",
            "expected_arrival_date": str(date.today() + timedelta(days=i + 1)),
            "preferred_slot_id": str(data["slot1"].id),
        }
        res = await async_client.post("/api/v1/bookings", json=p, headers=auth_header)
        assert res.status_code == 201

    # Filter by commodity "Potato"
    res_pot = await async_client.get("/api/v1/bookings?commodity=potato", headers=auth_header)
    assert res_pot.status_code == 200
    pot_data = res_pot.json()
    assert pot_data["total"] == 2
    assert all(b["commodity"] == "Potato" for b in pot_data["items"])

    # Filter by status "PENDING"
    res_status = await async_client.get("/api/v1/bookings?status=PENDING", headers=auth_header)
    assert res_status.status_code == 200
    assert res_status.json()["total"] == 3

    # Pagination: limit=2, offset=0
    res_page = await async_client.get("/api/v1/bookings?limit=2&offset=0", headers=auth_header)
    assert res_page.status_code == 200
    p_data = res_page.json()
    assert len(p_data["items"]) == 2
    assert p_data["total"] == 3


# ============================================================================
# Scenario 10: Get Booking by ID Loads Allocations
# ============================================================================

@pytest.mark.asyncio
async def test_get_booking_by_id_includes_allocations(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """Verify single booking retrieval eagerly loads allocation breakdowns."""
    data = await create_tenant_hierarchy(test_db, "BK_S10", "Booking Org S10", "user10@s10.com")
    auth_header = {"Authorization": f"Bearer {data['token']}"}

    create_res = await async_client.post(
        "/api/v1/bookings",
        json={
            "customer_id": str(data["customer"].id),
            "warehouse_id": str(data["warehouse"].id),
            "commodity": "Potato",
            "requested_quantity": 100.0,
            "capacity_unit": "BAGS",
            "expected_arrival_date": str(date.today() + timedelta(days=1)),
            "preferred_slot_id": str(data["slot1"].id),
        },
        headers=auth_header,
    )
    b_id = create_res.json()["id"]

    res = await async_client.get(f"/api/v1/bookings/{b_id}", headers=auth_header)
    assert res.status_code == 200
    b_data = res.json()
    assert b_data["id"] == b_id
    assert len(b_data["allocations"]) == 1
    assert b_data["allocations"][0]["storage_slot_id"] == str(data["slot1"].id)


# ============================================================================
# Scenario 11: Confirm Booking Lifecycle
# ============================================================================

@pytest.mark.asyncio
async def test_confirm_booking_success_and_restrictions(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """Verify confirming pending booking and rejecting invalid states."""
    data = await create_tenant_hierarchy(test_db, "BK_S11", "Booking Org S11", "user11@s11.com")
    auth_header = {"Authorization": f"Bearer {data['token']}"}

    create_res = await async_client.post(
        "/api/v1/bookings",
        json={
            "customer_id": str(data["customer"].id),
            "warehouse_id": str(data["warehouse"].id),
            "commodity": "Potato",
            "requested_quantity": 100.0,
            "capacity_unit": "BAGS",
            "expected_arrival_date": str(date.today() + timedelta(days=2)),
            "preferred_slot_id": str(data["slot1"].id),
        },
        headers=auth_header,
    )
    b_id = create_res.json()["id"]

    # Confirm PENDING -> CONFIRMED
    conf_res = await async_client.post(f"/api/v1/bookings/{b_id}/confirm", headers=auth_header)
    assert conf_res.status_code == 200
    assert conf_res.json()["status"] == "CONFIRMED"

    # Confirm already CONFIRMED -> 400 Bad Request
    re_conf = await async_client.post(f"/api/v1/bookings/{b_id}/confirm", headers=auth_header)
    assert re_conf.status_code == 400
    assert "Only PENDING bookings can be confirmed" in re_conf.json()["detail"]


# ============================================================================
# Scenario 12: Confirm Expired Booking Rejected
# ============================================================================

@pytest.mark.asyncio
async def test_confirm_expired_booking_rejected(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """Cannot confirm a booking whose expires_at timestamp has passed."""
    data = await create_tenant_hierarchy(test_db, "BK_S12", "Booking Org S12", "user12@s12.com")
    auth_header = {"Authorization": f"Bearer {data['token']}"}

    # Create booking with expiration in the past via direct model modification
    past_time = datetime.now(timezone.utc) - timedelta(hours=2)
    booking = models.Booking(
        organization_id=data["org"].id,
        customer_id=data["customer"].id,
        warehouse_id=data["warehouse"].id,
        booking_number="BK-EXP-TEST",
        booking_date=date.today(),
        expected_arrival_date=date.today() + timedelta(days=1),
        expires_at=past_time,
        commodity="Potato",
        requested_quantity=Decimal("50.00"),
        capacity_unit=models.CapacityUnit.BAGS,
        status=models.BookingStatus.PENDING,
    )
    test_db.add(booking)
    await test_db.flush()

    alloc = models.BookingAllocation(
        organization_id=data["org"].id,
        booking_id=booking.id,
        storage_slot_id=data["slot1"].id,
        reserved_quantity=Decimal("50.00"),
        capacity_unit=models.CapacityUnit.BAGS,
    )
    test_db.add(alloc)
    await test_db.commit()

    # Attempt to confirm expired booking
    res = await async_client.post(f"/api/v1/bookings/{booking.id}/confirm", headers=auth_header)
    assert res.status_code == 400
    assert "expired" in res.json()["detail"].lower()


# ============================================================================
# Scenario 13: Cancel Booking Releases Capacity While Preserving Audit Allocations
# ============================================================================

@pytest.mark.asyncio
async def test_cancel_booking_releases_capacity(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """Cancelling a booking frees slot capacity; allocations remain in database for audit history."""
    data = await create_tenant_hierarchy(
        test_db, "BK_S13", "Booking Org S13", "user13@s13.com",
        slot_capacity=Decimal("100.00")
    )
    auth_header = {"Authorization": f"Bearer {data['token']}"}

    # Booking 1 takes all 100 BAGS
    b1_res = await async_client.post(
        "/api/v1/bookings",
        json={
            "customer_id": str(data["customer"].id),
            "warehouse_id": str(data["warehouse"].id),
            "commodity": "Potato",
            "requested_quantity": 100.0,
            "capacity_unit": "BAGS",
            "expected_arrival_date": str(date.today() + timedelta(days=2)),
            "preferred_slot_id": str(data["slot1"].id),
        },
        headers=auth_header,
    )
    assert b1_res.status_code == 201
    b1_id = b1_res.json()["id"]

    # Slot is fully reserved (0 left). Attempting booking 2 fails with 409
    b2_payload = {
        "customer_id": str(data["customer"].id),
        "warehouse_id": str(data["warehouse"].id),
        "commodity": "Potato",
        "requested_quantity": 50.0,
        "capacity_unit": "BAGS",
        "expected_arrival_date": str(date.today() + timedelta(days=2)),
        "preferred_slot_id": str(data["slot1"].id),
    }
    b2_res = await async_client.post("/api/v1/bookings", json=b2_payload, headers=auth_header)
    assert b2_res.status_code == 409

    # Cancel Booking 1
    cancel_res = await async_client.post(f"/api/v1/bookings/{b1_id}/cancel", headers=auth_header)
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "CANCELLED"

    # Allocation record STILL exists in database (audit trail intact)
    alloc_query = select(models.BookingAllocation).where(models.BookingAllocation.booking_id == uuid.UUID(b1_id))
    allocs = (await test_db.execute(alloc_query)).scalars().all()
    assert len(allocs) == 1
    assert allocs[0].reserved_quantity == Decimal("100.00")

    # Now Booking 2 succeeds because capacity was released!
    b2_retry = await async_client.post("/api/v1/bookings", json=b2_payload, headers=auth_header)
    assert b2_retry.status_code == 201


# ============================================================================
# Scenario 14: Expire Booking Refinement 1 (Strict Validation)
# ============================================================================

@pytest.mark.asyncio
async def test_expire_booking_refinement_1_enforcement(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """
    Mandatory Refinement 1:
    - Expiration only allowed for PENDING bookings.
    - expires_at must be set.
    - Server-side UTC now >= expires_at.
    - Unexpired pending booking cannot be manually expired.
    """
    data = await create_tenant_hierarchy(test_db, "BK_S14", "Booking Org S14", "user14@s14.com")
    auth_header = {"Authorization": f"Bearer {data['token']}"}

    # Case A: Booking without expires_at (legacy record) cannot be expired
    no_exp_booking = models.Booking(
        organization_id=data["org"].id,
        customer_id=data["customer"].id,
        warehouse_id=data["warehouse"].id,
        booking_number="BK-NO-EXP",
        booking_date=date.today(),
        expected_arrival_date=date.today() + timedelta(days=1),
        expires_at=None,
        commodity="Potato",
        requested_quantity=Decimal("50.00"),
        capacity_unit=models.CapacityUnit.BAGS,
        status=models.BookingStatus.PENDING,
    )
    test_db.add(no_exp_booking)
    await test_db.flush()
    no_exp_alloc = models.BookingAllocation(
        organization_id=data["org"].id,
        booking_id=no_exp_booking.id,
        storage_slot_id=data["slot1"].id,
        reserved_quantity=Decimal("50.00"),
        capacity_unit=models.CapacityUnit.BAGS,
    )
    test_db.add(no_exp_alloc)
    await test_db.commit()

    fail_no_exp = await async_client.post(f"/api/v1/bookings/{no_exp_booking.id}/expire", headers=auth_header)
    assert fail_no_exp.status_code == 400
    assert "does not have an expiration timestamp set" in fail_no_exp.json()["detail"]

    # Case B: Unexpired booking (expires in +2 hours) CANNOT be expired
    future_time = datetime.now(timezone.utc) + timedelta(hours=2)
    res_future_exp = await async_client.post(
        "/api/v1/bookings",
        json={
            "customer_id": str(data["customer"].id),
            "warehouse_id": str(data["warehouse"].id),
            "commodity": "Potato",
            "requested_quantity": 50.0,
            "capacity_unit": "BAGS",
            "expected_arrival_date": str(date.today() + timedelta(days=2)),
            "expires_at": future_time.isoformat(),
            "preferred_slot_id": str(data["slot1"].id),
        },
        headers=auth_header,
    )
    b_future_id = res_future_exp.json()["id"]

    fail_future = await async_client.post(f"/api/v1/bookings/{b_future_id}/expire", headers=auth_header)
    assert fail_future.status_code == 400
    assert "Cannot expire an unexpired booking" in fail_future.json()["detail"]

    # Case C: Past expiration date CAN be expired
    past_time = datetime.now(timezone.utc) - timedelta(minutes=5)
    past_booking = models.Booking(
        organization_id=data["org"].id,
        customer_id=data["customer"].id,
        warehouse_id=data["warehouse"].id,
        booking_number="BK-PAST-001",
        booking_date=date.today(),
        expected_arrival_date=date.today() + timedelta(days=1),
        expires_at=past_time,
        commodity="Potato",
        requested_quantity=Decimal("50.00"),
        capacity_unit=models.CapacityUnit.BAGS,
        status=models.BookingStatus.PENDING,
    )
    test_db.add(past_booking)
    await test_db.flush()
    past_alloc = models.BookingAllocation(
        organization_id=data["org"].id,
        booking_id=past_booking.id,
        storage_slot_id=data["slot1"].id,
        reserved_quantity=Decimal("50.00"),
        capacity_unit=models.CapacityUnit.BAGS,
    )
    test_db.add(past_alloc)
    await test_db.commit()

    success_exp = await async_client.post(f"/api/v1/bookings/{past_booking.id}/expire", headers=auth_header)
    assert success_exp.status_code == 200
    assert success_exp.json()["status"] == "EXPIRED"


# ============================================================================
# Scenario 15: Cross-Tenant Isolation Returns 404
# ============================================================================

@pytest.mark.asyncio
async def test_cross_tenant_access_returns_404(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """User in Org A cannot view, mutate, or allocate slots belonging to Org B."""
    org_a = await create_tenant_hierarchy(test_db, "ORG_A", "Org A", "user_a@test.com")
    org_b = await create_tenant_hierarchy(test_db, "ORG_B", "Org B", "user_b@test.com")

    token_a = {"Authorization": f"Bearer {org_a['token']}"}

    # Org B creates a booking
    b_res = await async_client.post(
        "/api/v1/bookings",
        json={
            "customer_id": str(org_b["customer"].id),
            "warehouse_id": str(org_b["warehouse"].id),
            "commodity": "Potato",
            "requested_quantity": 50.0,
            "capacity_unit": "BAGS",
            "expected_arrival_date": str(date.today() + timedelta(days=2)),
            "preferred_slot_id": str(org_b["slot1"].id),
        },
        headers={"Authorization": f"Bearer {org_b['token']}"},
    )
    b_id = b_res.json()["id"]

    # Org A tries to GET Org B's booking -> 404
    res_get = await async_client.get(f"/api/v1/bookings/{b_id}", headers=token_a)
    assert res_get.status_code == 404

    # Org A tries to confirm Org B's booking -> 404
    res_conf = await async_client.post(f"/api/v1/bookings/{b_id}/confirm", headers=token_a)
    assert res_conf.status_code == 404

    # Org A tries to create a booking allocating Org B's slot -> 404
    res_cross_slot = await async_client.post(
        "/api/v1/bookings",
        json={
            "customer_id": str(org_a["customer"].id),
            "warehouse_id": str(org_a["warehouse"].id),
            "commodity": "Potato",
            "requested_quantity": 50.0,
            "capacity_unit": "BAGS",
            "expected_arrival_date": str(date.today() + timedelta(days=2)),
            "preferred_slot_id": str(org_b["slot1"].id),  # Org B's slot!
        },
        headers=token_a,
    )
    assert res_cross_slot.status_code == 404
    assert "Storage slot(s) not found" in res_cross_slot.json()["detail"]


# ============================================================================
# Scenario 16: Role-Based Access Control (RBAC)
# ============================================================================

@pytest.mark.asyncio
async def test_staff_and_customer_role_permissions(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """STAFF can read bookings but cannot create/mutate; CUSTOMER cannot access staff booking APIs."""
    data = await create_tenant_hierarchy(test_db, "BK_RBAC", "RBAC Org", "owner@rbac.com")

    # Seed STAFF user in same org
    staff_user = models.User(
        organization_id=data["org"].id,
        email="staff@rbac.com",
        password_hash=security.hash_password("Password123!"),
        full_name="Staff Member",
        role=models.UserRole.STAFF,
        is_active=True,
    )
    test_db.add(staff_user)

    # Seed CUSTOMER user
    cust_user = models.User(
        organization_id=data["org"].id,
        customer_id=data["customer"].id,
        email="portal_cust@rbac.com",
        password_hash=security.hash_password("Password123!"),
        full_name="Customer User",
        role=models.UserRole.CUSTOMER,
        is_active=True,
    )
    test_db.add(cust_user)
    await test_db.commit()

    staff_token = security.create_access_token(
        user_id=staff_user.id, organization_id=data["org"].id, role=staff_user.role.value
    )
    cust_token = security.create_access_token(
        user_id=cust_user.id, organization_id=data["org"].id, role=cust_user.role.value
    )

    # STAFF can list bookings
    staff_get = await async_client.get(
        "/api/v1/bookings", headers={"Authorization": f"Bearer {staff_token}"}
    )
    assert staff_get.status_code == 200

    # STAFF cannot create bookings -> 403 Forbidden
    staff_post = await async_client.post(
        "/api/v1/bookings",
        json={
            "customer_id": str(data["customer"].id),
            "warehouse_id": str(data["warehouse"].id),
            "commodity": "Potato",
            "requested_quantity": 50.0,
            "capacity_unit": "BAGS",
            "expected_arrival_date": str(date.today() + timedelta(days=2)),
            "preferred_slot_id": str(data["slot1"].id),
        },
        headers={"Authorization": f"Bearer {staff_token}"},
    )
    assert staff_post.status_code == 403

    # CUSTOMER role cannot access booking management endpoints -> 403
    cust_get = await async_client.get(
        "/api/v1/bookings", headers={"Authorization": f"Bearer {cust_token}"}
    )
    assert cust_get.status_code == 403


# ============================================================================
# Scenario 17: Booking Creation NEVER Creates Inventory or Stock Movements
# ============================================================================

@pytest.mark.asyncio
async def test_booking_creation_does_not_create_inventory(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """Strict business rule: Advance booking only reserves capacity; it NEVER creates physical stock."""
    data = await create_tenant_hierarchy(test_db, "BK_NOINV", "No Inv Org", "admin@noinv.com")
    auth_header = {"Authorization": f"Bearer {data['token']}"}

    # Verify 0 inventory batches and 0 stock movements initially
    batches_before = (await test_db.execute(select(func.count()).select_from(models.InventoryBatch))).scalar_one()
    movements_before = (await test_db.execute(select(func.count()).select_from(models.StockMovement))).scalar_one()
    assert batches_before == 0
    assert movements_before == 0

    # Create Booking
    res = await async_client.post(
        "/api/v1/bookings",
        json={
            "customer_id": str(data["customer"].id),
            "warehouse_id": str(data["warehouse"].id),
            "commodity": "Potato",
            "requested_quantity": 250.0,
            "capacity_unit": "BAGS",
            "expected_arrival_date": str(date.today() + timedelta(days=5)),
            "preferred_slot_id": str(data["slot1"].id),
        },
        headers=auth_header,
    )
    assert res.status_code == 201

    # Verify still exactly 0 inventory batches and 0 stock movements
    batches_after = (await test_db.execute(select(func.count()).select_from(models.InventoryBatch))).scalar_one()
    movements_after = (await test_db.execute(select(func.count()).select_from(models.StockMovement))).scalar_one()
    assert batches_after == 0
    assert movements_after == 0


# ============================================================================
# Scenario 18: Customer Deactivation Blocked by Active Booking
# ============================================================================

@pytest.mark.asyncio
async def test_customer_deactivation_blocked_by_active_booking(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """Customer deactivation is blocked when customer has an active booking."""
    data = await create_tenant_hierarchy(test_db, "BK_DEACT", "Deact Org", "admin@deact.com")
    auth_header = {"Authorization": f"Bearer {data['token']}"}

    # Create booking for customer
    bk_res = await async_client.post(
        "/api/v1/bookings",
        json={
            "customer_id": str(data["customer"].id),
            "warehouse_id": str(data["warehouse"].id),
            "commodity": "Potato",
            "requested_quantity": 100.0,
            "capacity_unit": "BAGS",
            "expected_arrival_date": str(date.today() + timedelta(days=3)),
            "preferred_slot_id": str(data["slot1"].id),
        },
        headers=auth_header,
    )
    assert bk_res.status_code == 201
    booking_id = bk_res.json()["id"]

    # Attempt to deactivate customer -> 409 Conflict
    deact_res = await async_client.patch(
        f"/api/v1/customers/{data['customer'].id}",
        json={"is_active": False},
        headers=auth_header,
    )
    assert deact_res.status_code == 409
    assert "active booking(s) exist" in deact_res.json()["detail"]

    # Cancel the booking
    cancel_res = await async_client.post(f"/api/v1/bookings/{booking_id}/cancel", headers=auth_header)
    assert cancel_res.status_code == 200

    # Deactivating customer now succeeds!
    deact_res2 = await async_client.patch(
        f"/api/v1/customers/{data['customer'].id}",
        json={"is_active": False},
        headers=auth_header,
    )
    assert deact_res2.status_code == 200
    assert deact_res2.json()["is_active"] is False


# ============================================================================
# Scenario 19: Live PostgreSQL Concurrency — Slot Over-Allocation Prevention
# ============================================================================

@pytest.mark.asyncio
async def test_concurrent_booking_allocation_cannot_overallocate_live_db():
    """
    Live PostgreSQL Concurrency Test:
    Two concurrent requests try to reserve 60 BAGS on a slot with rated capacity of 100 BAGS.
    Row-level slot locking (ORDER BY id ASC FOR UPDATE) guarantees that exactly one succeeds (201)
    and the second fails (409 Conflict), completely preventing slot over-allocation.
    """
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
            from sqlalchemy import text
            try:
                await db_session.execute(text("SELECT 1"))
            except Exception as exc:
                pytest.skip(f"Live PostgreSQL container not reachable: {exc}")

            unique_suffix = uuid.uuid4().hex[:6]
            org = models.Organization(
                name=f"Conc Booking Org {unique_suffix}",
                code=f"CB_{unique_suffix.upper()}",
                status=models.OrganizationStatus.ACTIVE,
            )
            db_session.add(org)
            await db_session.flush()

            user = models.User(
                organization_id=org.id,
                email=f"conc_bk_{unique_suffix}@test.com",
                password_hash=security.hash_password("Password123!"),
                full_name="Concurrency Tester",
                role=models.UserRole.OWNER,
                is_active=True,
            )
            db_session.add(user)

            customer = models.Customer(
                organization_id=org.id,
                name="Conc Customer",
                code=f"CUST-{unique_suffix.upper()}",
                customer_type=models.CustomerType.FARMER,
                phone="9988776655",
                is_active=True,
                status=models.CustomerStatus.ACTIVE,
            )
            db_session.add(customer)

            warehouse = models.Warehouse(
                organization_id=org.id,
                name=f"Conc WH {unique_suffix}",
                code=f"CWH-{unique_suffix.upper()}",
                address="Industrial Zone, Ahmedabad",
                is_active=True,
            )
            db_session.add(warehouse)
            await db_session.flush()

            chamber = models.Chamber(
                organization_id=org.id,
                warehouse_id=warehouse.id,
                name="Conc Chamber",
                code=f"CCH-{unique_suffix.upper()}",
                capacity=Decimal("1000.00"),
                capacity_unit=models.CapacityUnit.BAGS,
                status="ACTIVE",
            )
            db_session.add(chamber)
            await db_session.flush()

            floor = models.Floor(
                organization_id=org.id,
                chamber_id=chamber.id,
                name="Conc Floor",
                floor_number=1,
                capacity=Decimal("1000.00"),
                capacity_unit=models.CapacityUnit.BAGS,
            )
            db_session.add(floor)
            await db_session.flush()

            # Slot with strictly 100 BAGS capacity
            slot = models.StorageSlot(
                organization_id=org.id,
                floor_id=floor.id,
                code=f"CSL-{unique_suffix.upper()}",
                name="Conc Slot",
                capacity=Decimal("100.00"),
                capacity_unit=models.CapacityUnit.BAGS,
                status=models.SlotStatus.AVAILABLE,
            )
            db_session.add(slot)
            await db_session.commit()

            token = security.create_access_token(
                user_id=user.id, organization_id=org.id, role=user.role.value
            )

        transport = ASGITransport(app=app)

        async def book_task(qty: float):
            async with AsyncClient(transport=transport, base_url="http://testserver") as client:
                return await client.post(
                    "/api/v1/bookings",
                    json={
                        "customer_id": str(customer.id),
                        "warehouse_id": str(warehouse.id),
                        "commodity": "Potato",
                        "requested_quantity": qty,
                        "capacity_unit": "BAGS",
                        "expected_arrival_date": str(date.today() + timedelta(days=2)),
                        "preferred_slot_id": str(slot.id),
                    },
                    headers={"Authorization": f"Bearer {token}"},
                )

        # Launch two competing reservations for 60 BAGS on the 100-bag slot
        res1, res2 = await asyncio.gather(book_task(60.0), book_task(60.0))

        statuses = sorted([res1.status_code, res2.status_code])
        # Exactly one must succeed (201) and one must be rejected (409)
        assert statuses == [201, 409], f"Unexpected responses: {[r.text for r in (res1, res2)]}"

        # Verify database state in live PostgreSQL
        async with AsyncSessionLocal() as verify_session:
            total_reserved = (await verify_session.execute(
                select(func.sum(models.BookingAllocation.reserved_quantity))
                .where(models.BookingAllocation.storage_slot_id == slot.id)
            )).scalar_one()

            # Reserved quantity is strictly 60.00, never 120.00
            assert total_reserved == Decimal("60.00")

    finally:
        app.dependency_overrides.clear()
        await async_engine.dispose()
