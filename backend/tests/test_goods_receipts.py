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

async def create_grn_hierarchy(
    db: AsyncSession,
    org_code: str = "GRN_ORG",
    org_name: str = "GRN Test Org",
    slot_capacity: Decimal = Decimal("500.00"),
    slot_unit: models.CapacityUnit = models.CapacityUnit.BAGS,
    second_slot: bool = True,
) -> dict:
    """Helper to seed warehouse hierarchy with multiple users (Owner, Staff, Customer) for GRN tests."""
    org = models.Organization(
        name=org_name,
        code=org_code,
        status=models.OrganizationStatus.ACTIVE,
    )
    db.add(org)
    await db.flush()

    owner_user = models.User(
        organization_id=org.id,
        email=f"owner_{org_code.lower()}@test.com",
        password_hash=security.hash_password("Password123!"),
        full_name=f"Owner {org_code}",
        role=models.UserRole.OWNER,
        is_active=True,
    )
    db.add(owner_user)

    manager_user = models.User(
        organization_id=org.id,
        email=f"manager_{org_code.lower()}@test.com",
        password_hash=security.hash_password("Password123!"),
        full_name=f"Manager {org_code}",
        role=models.UserRole.WAREHOUSE_MANAGER,
        is_active=True,
    )
    db.add(manager_user)

    staff_user = models.User(
        organization_id=org.id,
        email=f"staff_{org_code.lower()}@test.com",
        password_hash=security.hash_password("Password123!"),
        full_name=f"Staff {org_code}",
        role=models.UserRole.STAFF,
        is_active=True,
    )
    db.add(staff_user)

    customer = models.Customer(
        organization_id=org.id,
        name=f"Farmer {org_code}",
        code=f"CUST-{org_code}",
        customer_type=models.CustomerType.FARMER,
        phone="9876543210",
        is_active=True,
        status=models.CustomerStatus.ACTIVE,
    )
    db.add(customer)
    await db.flush()

    customer_user = models.User(
        organization_id=org.id,
        customer_id=customer.id,
        email=f"cust_{org_code.lower()}@test.com",
        password_hash=security.hash_password("Password123!"),
        full_name=f"Customer User {org_code}",
        role=models.UserRole.CUSTOMER,
        is_active=True,
    )
    db.add(customer_user)

    warehouse = models.Warehouse(
        organization_id=org.id,
        name=f"Cold Hub {org_code}",
        code=f"WH-{org_code}",
        address="Cold Chain Zone, Vadodara, Gujarat",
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

    owner_token = security.create_access_token(
        user_id=owner_user.id,
        organization_id=org.id,
        role=owner_user.role.value,
    )
    manager_token = security.create_access_token(
        user_id=manager_user.id,
        organization_id=org.id,
        role=manager_user.role.value,
    )
    staff_token = security.create_access_token(
        user_id=staff_user.id,
        organization_id=org.id,
        role=staff_user.role.value,
    )
    customer_token = security.create_access_token(
        user_id=customer_user.id,
        organization_id=org.id,
        role=customer_user.role.value,
    )

    return {
        "org": org,
        "owner_user": owner_user,
        "manager_user": manager_user,
        "staff_user": staff_user,
        "customer_user": customer_user,
        "customer": customer,
        "warehouse": warehouse,
        "chamber": chamber,
        "floor": floor,
        "slot1": slot1,
        "slot2": slot2,
        "owner_token": owner_token,
        "manager_token": manager_token,
        "staff_token": staff_token,
        "customer_token": customer_token,
    }


async def seed_confirmed_booking(
    db: AsyncSession,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    customer_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    slot_id: uuid.UUID,
    quantity: Decimal = Decimal("200.00"),
    unit: models.CapacityUnit = models.CapacityUnit.BAGS,
    expires_at: datetime = None,
) -> tuple[models.Booking, models.BookingAllocation]:
    """Seed a confirmed booking with an allocation for testing receipt against booking."""
    if expires_at is None:
        expires_at = datetime.now(timezone.utc) + timedelta(days=3)

    booking = models.Booking(
        organization_id=org_id,
        customer_id=customer_id,
        warehouse_id=warehouse_id,
        booking_number=f"BK-{uuid.uuid4().hex[:6].upper()}",
        commodity="Potato",
        variety="Kufri Jyoti",
        requested_quantity=quantity,
        received_quantity=Decimal("0.00"),
        capacity_unit=unit,
        status=models.BookingStatus.CONFIRMED,
        expected_arrival_date=date.today() + timedelta(days=1),
        expires_at=expires_at,
        created_by_user_id=user_id,
    )
    db.add(booking)
    await db.flush()

    alloc = models.BookingAllocation(
        organization_id=org_id,
        booking_id=booking.id,
        storage_slot_id=slot_id,
        reserved_quantity=quantity,
        received_quantity=Decimal("0.00"),
        capacity_unit=unit,
    )
    db.add(alloc)
    await db.commit()
    await db.refresh(booking)
    await db.refresh(alloc)
    return booking, alloc


# ============================================================================
# 1. Draft Creation & Validation Tests
# ============================================================================

@pytest.mark.asyncio
async def test_create_draft_grn_booked_success(async_client: AsyncClient, test_db: AsyncSession):
    """Creating a draft GRN for a booking must succeed and create zero batches or stock movements."""
    seed = await create_grn_hierarchy(test_db, "GRN_DRAFT1")
    booking, alloc = await seed_confirmed_booking(
        test_db,
        seed["org"].id,
        seed["owner_user"].id,
        seed["customer"].id,
        seed["warehouse"].id,
        seed["slot1"].id,
        Decimal("200.00"),
    )

    payload = {
        "customer_id": str(seed["customer"].id),
        "warehouse_id": str(seed["warehouse"].id),
        "booking_id": str(booking.id),
        "vehicle_number": "GJ-01-AB-1234",
        "driver_name": "Ramesh Kumar",
        "weighbridge_slip_number": "WB-2026-9901",
        "gross_weight": 14500.00,
        "tare_weight": 4500.00,
        "weight_unit": "KG",
        "notes": "Arrived on schedule, healthy produce.",
        "lines": [
            {
                "commodity": "Potato",
                "variety": "Kufri Jyoti",
                "grade": "Grade A",
                "quantity": 200.00,
                "unit": "BAGS",
                "storage_slot_id": str(seed["slot1"].id),
                "booking_allocation_id": str(alloc.id),
                "remarks": "50kg jute bags",
            }
        ],
    }

    res = await async_client.post(
        "/api/v1/goods-receipts",
        json=payload,
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    assert res.status_code == 201
    data = res.json()
    assert data["status"] == "DRAFT"
    assert data["grn_number"].startswith("GRN-")
    assert float(data["net_weight"]) == 10000.00
    assert len(data["lines"]) == 1
    assert float(data["lines"][0]["quantity"]) == 200.00
    assert data["lines"][0]["booking_allocation_id"] == str(alloc.id)

    # Invariant: Zero inventory batches, zero batch locations, and zero movements exist at draft stage
    batches_count = (await test_db.execute(select(func.count()).select_from(models.InventoryBatch))).scalar_one()
    locations_count = (await test_db.execute(select(func.count()).select_from(models.BatchLocation))).scalar_one()
    movements_count = (await test_db.execute(select(func.count()).select_from(models.StockMovement))).scalar_one()
    assert batches_count == 0
    assert locations_count == 0
    assert movements_count == 0


@pytest.mark.asyncio
async def test_create_draft_grn_walk_in_success(async_client: AsyncClient, test_db: AsyncSession):
    """Walk-in draft GRN (no booking) succeeds with empty booking_id and empty booking_allocation_ids."""
    seed = await create_grn_hierarchy(test_db, "GRN_WALKIN1")

    payload = {
        "customer_id": str(seed["customer"].id),
        "warehouse_id": str(seed["warehouse"].id),
        "booking_id": None,
        "vehicle_number": "GJ-06-CD-5678",
        "gross_weight": 8000.00,
        "tare_weight": 3000.00,
        "weight_unit": "KG",
        "lines": [
            {
                "commodity": "Carrot",
                "variety": "Red",
                "grade": "Standard",
                "quantity": 100.00,
                "unit": "BAGS",
                "storage_slot_id": str(seed["slot1"].id),
                "booking_allocation_id": None,
            }
        ],
    }

    res = await async_client.post(
        "/api/v1/goods-receipts",
        json=payload,
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    assert res.status_code == 201
    data = res.json()
    assert data["status"] == "DRAFT"
    assert data["booking_id"] is None
    assert float(data["net_weight"]) == 5000.00
    assert data["lines"][0]["booking_allocation_id"] is None


@pytest.mark.asyncio
async def test_gross_tare_net_weight_validation(async_client: AsyncClient, test_db: AsyncSession):
    """Backend calculates net_weight = gross - tare and strictly rejects gross < tare."""
    seed = await create_grn_hierarchy(test_db, "GRN_WEIGHTS")

    # Gross < tare at creation -> 422 Unprocessable Entity
    invalid_payload = {
        "customer_id": str(seed["customer"].id),
        "warehouse_id": str(seed["warehouse"].id),
        "vehicle_number": "GJ-01-XX-0001",
        "gross_weight": 3000.00,
        "tare_weight": 5000.00,  # Invalid: tare > gross
        "lines": [
            {
                "commodity": "Potato",
                "variety": "Jyoti",
                "grade": "Grade A",
                "quantity": 50.00,
                "unit": "BAGS",
                "storage_slot_id": str(seed["slot1"].id),
            }
        ],
    }
    res = await async_client.post(
        "/api/v1/goods-receipts",
        json=invalid_payload,
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_update_draft_grn(async_client: AsyncClient, test_db: AsyncSession):
    """Updating a draft GRN allows modifying weights, vehicle, and line items."""
    seed = await create_grn_hierarchy(test_db, "GRN_UPDATE")

    create_payload = {
        "customer_id": str(seed["customer"].id),
        "warehouse_id": str(seed["warehouse"].id),
        "vehicle_number": "GJ-01-AA-1111",
        "gross_weight": 10000.00,
        "tare_weight": 4000.00,
        "lines": [
            {
                "commodity": "Potato",
                "variety": "Jyoti",
                "grade": "Grade A",
                "quantity": 50.00,
                "unit": "BAGS",
                "storage_slot_id": str(seed["slot1"].id),
            }
        ],
    }
    res = await async_client.post(
        "/api/v1/goods-receipts",
        json=create_payload,
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    assert res.status_code == 201
    grn_id = res.json()["id"]

    # Patch GRN
    update_payload = {
        "vehicle_number": "GJ-01-AA-9999",
        "gross_weight": 12000.00,
        "notes": "Updated tare at final weighbridge tare out",
        "lines": [
            {
                "commodity": "Potato",
                "variety": "Jyoti",
                "grade": "Grade A",
                "quantity": 80.00,
                "unit": "BAGS",
                "storage_slot_id": str(seed["slot1"].id),
            }
        ],
    }
    patch_res = await async_client.patch(
        f"/api/v1/goods-receipts/{grn_id}",
        json=update_payload,
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    assert patch_res.status_code == 200
    updated_data = patch_res.json()
    assert updated_data["vehicle_number"] == "GJ-01-AA-9999"
    assert float(updated_data["gross_weight"]) == 12000.00
    assert float(updated_data["net_weight"]) == 8000.00  # 12000 - 4000
    assert float(updated_data["lines"][0]["quantity"]) == 80.00


@pytest.mark.asyncio
async def test_reject_draft_grn(async_client: AsyncClient, test_db: AsyncSession):
    """Transitioning DRAFT GRN to REJECTED sets status and prevents approval."""
    seed = await create_grn_hierarchy(test_db, "GRN_REJECT")

    create_res = await async_client.post(
        "/api/v1/goods-receipts",
        json={
            "customer_id": str(seed["customer"].id),
            "warehouse_id": str(seed["warehouse"].id),
            "vehicle_number": "GJ-01-RR-0001",
            "gross_weight": 5000.00,
            "tare_weight": 2000.00,
            "lines": [
                {
                    "commodity": "Potato",
                    "variety": "Jyoti",
                    "grade": "Grade A",
                    "quantity": 50.00,
                    "unit": "BAGS",
                    "storage_slot_id": str(seed["slot1"].id),
                }
            ],
        },
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    grn_id = create_res.json()["id"]

    reject_res = await async_client.post(
        f"/api/v1/goods-receipts/{grn_id}/reject",
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    assert reject_res.status_code == 200
    assert reject_res.json()["status"] == "REJECTED"


@pytest.mark.asyncio
async def test_cancel_draft_grn(async_client: AsyncClient, test_db: AsyncSession):
    """Transitioning DRAFT GRN to CANCELLED sets status."""
    seed = await create_grn_hierarchy(test_db, "GRN_CANCEL")

    create_res = await async_client.post(
        "/api/v1/goods-receipts",
        json={
            "customer_id": str(seed["customer"].id),
            "warehouse_id": str(seed["warehouse"].id),
            "vehicle_number": "GJ-01-CC-0001",
            "gross_weight": 5000.00,
            "tare_weight": 2000.00,
            "lines": [
                {
                    "commodity": "Potato",
                    "variety": "Jyoti",
                    "grade": "Grade A",
                    "quantity": 50.00,
                    "unit": "BAGS",
                    "storage_slot_id": str(seed["slot1"].id),
                }
            ],
        },
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    grn_id = create_res.json()["id"]

    cancel_res = await async_client.post(
        f"/api/v1/goods-receipts/{grn_id}/cancel",
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "CANCELLED"


@pytest.mark.asyncio
async def test_cannot_edit_approved_or_rejected_grn(async_client: AsyncClient, test_db: AsyncSession):
    """Modifying an approved or rejected GRN returns 400 Bad Request."""
    seed = await create_grn_hierarchy(test_db, "GRN_LOCK")

    create_res = await async_client.post(
        "/api/v1/goods-receipts",
        json={
            "customer_id": str(seed["customer"].id),
            "warehouse_id": str(seed["warehouse"].id),
            "vehicle_number": "GJ-01-LK-0001",
            "gross_weight": 5000.00,
            "tare_weight": 2000.00,
            "lines": [
                {
                    "commodity": "Potato",
                    "variety": "Jyoti",
                    "grade": "Grade A",
                    "quantity": 50.00,
                    "unit": "BAGS",
                    "storage_slot_id": str(seed["slot1"].id),
                }
            ],
        },
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    grn_id = create_res.json()["id"]

    # Reject GRN
    await async_client.post(
        f"/api/v1/goods-receipts/{grn_id}/reject",
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )

    # Attempt to PATCH rejected GRN
    patch_res = await async_client.patch(
        f"/api/v1/goods-receipts/{grn_id}",
        json={"vehicle_number": "GJ-01-LK-9999"},
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    assert patch_res.status_code == 400
    assert "Only DRAFT receipts can be modified" in patch_res.json()["detail"]


@pytest.mark.asyncio
async def test_duplicate_approval_prevention(async_client: AsyncClient, test_db: AsyncSession):
    """Attempting to approve an already approved GRN returns 400 Bad Request."""
    seed = await create_grn_hierarchy(test_db, "GRN_DUP_APP")

    create_res = await async_client.post(
        "/api/v1/goods-receipts",
        json={
            "customer_id": str(seed["customer"].id),
            "warehouse_id": str(seed["warehouse"].id),
            "vehicle_number": "GJ-01-DA-0001",
            "gross_weight": 5000.00,
            "tare_weight": 2000.00,
            "lines": [
                {
                    "commodity": "Potato",
                    "variety": "Jyoti",
                    "grade": "Grade A",
                    "quantity": 50.00,
                    "unit": "BAGS",
                    "storage_slot_id": str(seed["slot1"].id),
                }
            ],
        },
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    grn_id = create_res.json()["id"]

    # First approval succeeds
    app1 = await async_client.post(
        f"/api/v1/goods-receipts/{grn_id}/approve",
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    assert app1.status_code == 200
    assert app1.json()["status"] == "APPROVED"

    # Second approval fails
    app2 = await async_client.post(
        f"/api/v1/goods-receipts/{grn_id}/approve",
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    assert app2.status_code == 400
    assert "already approved" in app2.json()["detail"]


# ============================================================================
# 2. Inward Physical Stock Receipt & Booking Fulfillment Tests
# ============================================================================

@pytest.mark.asyncio
async def test_approve_booked_grn_single_slot_complete(async_client: AsyncClient, test_db: AsyncSession):
    """
    Approval of booked GRN fulfilling the full 200 bags:
    - Booking status becomes COMPLETED.
    - Allocation received_quantity becomes 200.00.
    - InventoryBatch is created with BAT-YYYY-XXXXX and correct customer/commodity.
    - BatchLocation is created with 200.00 bags in slot1.
    - StockMovement is created with type INWARD.
    - Net capacity consumption delta is zero (200 reserved converted to 200 physical).
    """
    seed = await create_grn_hierarchy(test_db, "GRN_BOOK_COMP", slot_capacity=Decimal("500.00"))
    booking, alloc = await seed_confirmed_booking(
        test_db,
        seed["org"].id,
        seed["owner_user"].id,
        seed["customer"].id,
        seed["warehouse"].id,
        seed["slot1"].id,
        Decimal("200.00"),
    )

    create_res = await async_client.post(
        "/api/v1/goods-receipts",
        json={
            "customer_id": str(seed["customer"].id),
            "warehouse_id": str(seed["warehouse"].id),
            "booking_id": str(booking.id),
            "vehicle_number": "GJ-01-BC-1111",
            "gross_weight": 14000.00,
            "tare_weight": 4000.00,
            "lines": [
                {
                    "commodity": "Potato",
                    "variety": "Kufri Jyoti",
                    "grade": "Grade A",
                    "quantity": 200.00,
                    "unit": "BAGS",
                    "storage_slot_id": str(seed["slot1"].id),
                    "booking_allocation_id": str(alloc.id),
                }
            ],
        },
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    assert create_res.status_code == 201
    grn_id = create_res.json()["id"]

    # Approve GRN
    app_res = await async_client.post(
        f"/api/v1/goods-receipts/{grn_id}/approve",
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    assert app_res.status_code == 200
    assert app_res.json()["status"] == "APPROVED"

    # Verify Booking state
    await test_db.refresh(booking)
    await test_db.refresh(alloc)
    assert booking.status == models.BookingStatus.COMPLETED
    assert booking.received_quantity == Decimal("200.00")
    assert alloc.received_quantity == Decimal("200.00")

    # Verify InventoryBatch
    batch = (await test_db.execute(
        select(models.InventoryBatch).where(models.InventoryBatch.organization_id == seed["org"].id)
    )).scalar_one()
    assert batch.customer_id == seed["customer"].id
    assert batch.commodity == "Potato"
    assert batch.variety == "Kufri Jyoti"
    assert batch.grade == "Grade A"
    assert batch.original_quantity == Decimal("200.00")
    assert batch.current_quantity == Decimal("200.00")
    assert batch.batch_number.startswith("BAT-")

    # Verify BatchLocation
    location = (await test_db.execute(
        select(models.BatchLocation).where(models.BatchLocation.batch_id == batch.id)
    )).scalar_one()
    assert location.storage_slot_id == seed["slot1"].id
    assert location.current_quantity == Decimal("200.00")

    # Verify StockMovement
    movement = (await test_db.execute(
        select(models.StockMovement).where(models.StockMovement.batch_id == batch.id)
    )).scalar_one()
    assert movement.movement_type == models.StockMovementType.INWARD
    assert movement.destination_slot_id == seed["slot1"].id
    assert movement.source_slot_id is None
    assert movement.quantity == Decimal("200.00")
    assert movement.performed_by_user_id == seed["owner_user"].id


@pytest.mark.asyncio
async def test_approve_booked_grn_partial_receiving(async_client: AsyncClient, test_db: AsyncSession):
    """
    Partial receipt: Booking booked 200 bags, receipt delivers 80 bags:
    - Booking status transitions to PARTIALLY_RECEIVED.
    - Allocation received_quantity becomes 80.00.
    - Remaining reservation is 120.00.
    - Physical inventory is 80.00.
    - Total committed capacity is 80 + 120 = 200 (invariable).
    """
    seed = await create_grn_hierarchy(test_db, "GRN_PARTIAL")
    booking, alloc = await seed_confirmed_booking(
        test_db,
        seed["org"].id,
        seed["owner_user"].id,
        seed["customer"].id,
        seed["warehouse"].id,
        seed["slot1"].id,
        Decimal("200.00"),
    )

    create_res = await async_client.post(
        "/api/v1/goods-receipts",
        json={
            "customer_id": str(seed["customer"].id),
            "warehouse_id": str(seed["warehouse"].id),
            "booking_id": str(booking.id),
            "vehicle_number": "GJ-01-PR-1111",
            "gross_weight": 8000.00,
            "tare_weight": 4000.00,
            "lines": [
                {
                    "commodity": "Potato",
                    "variety": "Kufri Jyoti",
                    "grade": "Grade A",
                    "quantity": 80.00,
                    "unit": "BAGS",
                    "storage_slot_id": str(seed["slot1"].id),
                    "booking_allocation_id": str(alloc.id),
                }
            ],
        },
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    grn_id = create_res.json()["id"]

    app_res = await async_client.post(
        f"/api/v1/goods-receipts/{grn_id}/approve",
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    assert app_res.status_code == 200

    await test_db.refresh(booking)
    await test_db.refresh(alloc)
    assert booking.status == models.BookingStatus.PARTIALLY_RECEIVED
    assert booking.received_quantity == Decimal("80.00")
    assert alloc.received_quantity == Decimal("80.00")

    # Second partial receipt delivering remaining 120 bags
    create_res2 = await async_client.post(
        "/api/v1/goods-receipts",
        json={
            "customer_id": str(seed["customer"].id),
            "warehouse_id": str(seed["warehouse"].id),
            "booking_id": str(booking.id),
            "vehicle_number": "GJ-01-PR-2222",
            "gross_weight": 10000.00,
            "tare_weight": 4000.00,
            "lines": [
                {
                    "commodity": "Potato",
                    "variety": "Kufri Jyoti",
                    "grade": "Grade A",
                    "quantity": 120.00,
                    "unit": "BAGS",
                    "storage_slot_id": str(seed["slot1"].id),
                    "booking_allocation_id": str(alloc.id),
                }
            ],
        },
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    grn_id2 = create_res2.json()["id"]
    app_res2 = await async_client.post(
        f"/api/v1/goods-receipts/{grn_id2}/approve",
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    assert app_res2.status_code == 200

    await test_db.refresh(booking)
    await test_db.refresh(alloc)
    assert booking.status == models.BookingStatus.COMPLETED
    assert booking.received_quantity == Decimal("200.00")
    assert alloc.received_quantity == Decimal("200.00")


@pytest.mark.asyncio
async def test_approve_booked_grn_multi_slot_allocation(async_client: AsyncClient, test_db: AsyncSession):
    """GRN lines allocated across multiple reserved slots under same booking."""
    seed = await create_grn_hierarchy(test_db, "GRN_MULTI", second_slot=True)

    # Booking across slot1 (100) and slot2 (150)
    booking = models.Booking(
        organization_id=seed["org"].id,
        customer_id=seed["customer"].id,
        warehouse_id=seed["warehouse"].id,
        booking_number="BK-MULTI-01",
        commodity="Potato",
        variety="Kufri Jyoti",
        requested_quantity=Decimal("250.00"),
        received_quantity=Decimal("0.00"),
        capacity_unit=models.CapacityUnit.BAGS,
        status=models.BookingStatus.CONFIRMED,
        expected_arrival_date=date.today() + timedelta(days=1),
        expires_at=datetime.now(timezone.utc) + timedelta(days=2),
        created_by_user_id=seed["owner_user"].id,
    )
    test_db.add(booking)
    await test_db.flush()

    alloc1 = models.BookingAllocation(
        organization_id=seed["org"].id,
        booking_id=booking.id,
        storage_slot_id=seed["slot1"].id,
        reserved_quantity=Decimal("100.00"),
        received_quantity=Decimal("0.00"),
        capacity_unit=models.CapacityUnit.BAGS,
    )
    alloc2 = models.BookingAllocation(
        organization_id=seed["org"].id,
        booking_id=booking.id,
        storage_slot_id=seed["slot2"].id,
        reserved_quantity=Decimal("150.00"),
        received_quantity=Decimal("0.00"),
        capacity_unit=models.CapacityUnit.BAGS,
    )
    test_db.add_all([alloc1, alloc2])
    await test_db.commit()

    create_res = await async_client.post(
        "/api/v1/goods-receipts",
        json={
            "customer_id": str(seed["customer"].id),
            "warehouse_id": str(seed["warehouse"].id),
            "booking_id": str(booking.id),
            "vehicle_number": "GJ-01-MS-9999",
            "gross_weight": 18000.00,
            "tare_weight": 5500.00,
            "lines": [
                {
                    "commodity": "Potato",
                    "variety": "Kufri Jyoti",
                    "grade": "Grade A",
                    "quantity": 100.00,
                    "unit": "BAGS",
                    "storage_slot_id": str(seed["slot1"].id),
                    "booking_allocation_id": str(alloc1.id),
                },
                {
                    "commodity": "Potato",
                    "variety": "Kufri Jyoti",
                    "grade": "Grade A",
                    "quantity": 150.00,
                    "unit": "BAGS",
                    "storage_slot_id": str(seed["slot2"].id),
                    "booking_allocation_id": str(alloc2.id),
                },
            ],
        },
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    grn_id = create_res.json()["id"]

    app_res = await async_client.post(
        f"/api/v1/goods-receipts/{grn_id}/approve",
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    assert app_res.status_code == 200

    await test_db.refresh(booking)
    await test_db.refresh(alloc1)
    await test_db.refresh(alloc2)
    assert booking.status == models.BookingStatus.COMPLETED
    assert alloc1.received_quantity == Decimal("100.00")
    assert alloc2.received_quantity == Decimal("150.00")


@pytest.mark.asyncio
async def test_reject_over_receiving_against_allocation(async_client: AsyncClient, test_db: AsyncSession):
    """Attempting to receive more than remaining unreceived allocation quantity returns 409 Conflict."""
    seed = await create_grn_hierarchy(test_db, "GRN_OVER")
    booking, alloc = await seed_confirmed_booking(
        test_db,
        seed["org"].id,
        seed["owner_user"].id,
        seed["customer"].id,
        seed["warehouse"].id,
        seed["slot1"].id,
        Decimal("100.00"),
    )

    create_res = await async_client.post(
        "/api/v1/goods-receipts",
        json={
            "customer_id": str(seed["customer"].id),
            "warehouse_id": str(seed["warehouse"].id),
            "booking_id": str(booking.id),
            "vehicle_number": "GJ-01-OV-0001",
            "gross_weight": 10000.00,
            "tare_weight": 4000.00,
            "lines": [
                {
                    "commodity": "Potato",
                    "variety": "Kufri Jyoti",
                    "grade": "Grade A",
                    "quantity": 150.00,  # Reserved is only 100.00!
                    "unit": "BAGS",
                    "storage_slot_id": str(seed["slot1"].id),
                    "booking_allocation_id": str(alloc.id),
                }
            ],
        },
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    grn_id = create_res.json()["id"]

    app_res = await async_client.post(
        f"/api/v1/goods-receipts/{grn_id}/approve",
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    assert app_res.status_code == 409
    assert "exceeds remaining unfulfilled allocation" in app_res.json()["detail"]


@pytest.mark.asyncio
async def test_reject_booked_receipt_wrong_slot(async_client: AsyncClient, test_db: AsyncSession):
    """Line has booking_allocation_id for Slot 1, but specifies storage_slot_id as Slot 2 -> returns 400."""
    seed = await create_grn_hierarchy(test_db, "GRN_WRONG_SLOT", second_slot=True)
    booking, alloc = await seed_confirmed_booking(
        test_db,
        seed["org"].id,
        seed["owner_user"].id,
        seed["customer"].id,
        seed["warehouse"].id,
        seed["slot1"].id,
        Decimal("100.00"),
    )

    res = await async_client.post(
        "/api/v1/goods-receipts",
        json={
            "customer_id": str(seed["customer"].id),
            "warehouse_id": str(seed["warehouse"].id),
            "booking_id": str(booking.id),
            "vehicle_number": "GJ-01-WS-0001",
            "gross_weight": 8000.00,
            "tare_weight": 3000.00,
            "lines": [
                {
                    "commodity": "Potato",
                    "variety": "Kufri Jyoti",
                    "grade": "Grade A",
                    "quantity": 100.00,
                    "unit": "BAGS",
                    "storage_slot_id": str(seed["slot2"].id),  # Allocation is for slot1!
                    "booking_allocation_id": str(alloc.id),
                }
            ],
        },
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    assert res.status_code == 400
    assert "does not match reserved allocation slot" in res.json()["detail"]


@pytest.mark.asyncio
async def test_reject_booked_receipt_wrong_customer_or_warehouse(async_client: AsyncClient, test_db: AsyncSession):
    """Receipt customer or warehouse mismatching booking customer/warehouse returns 400."""
    seed = await create_grn_hierarchy(test_db, "GRN_MISMATCH")
    booking, alloc = await seed_confirmed_booking(
        test_db,
        seed["org"].id,
        seed["owner_user"].id,
        seed["customer"].id,
        seed["warehouse"].id,
        seed["slot1"].id,
        Decimal("100.00"),
    )

    # Create second customer in same tenant
    cust2 = models.Customer(
        organization_id=seed["org"].id,
        name="Second Customer",
        code="CUST-SEC",
        customer_type=models.CustomerType.TRADER,
        phone="9876543211",
        is_active=True,
        status=models.CustomerStatus.ACTIVE,
    )
    test_db.add(cust2)
    await test_db.commit()

    # Post GRN with customer cust2 but booking for cust1
    res = await async_client.post(
        "/api/v1/goods-receipts",
        json={
            "customer_id": str(cust2.id),
            "warehouse_id": str(seed["warehouse"].id),
            "booking_id": str(booking.id),
            "vehicle_number": "GJ-01-MM-0001",
            "gross_weight": 8000.00,
            "tare_weight": 3000.00,
            "lines": [
                {
                    "commodity": "Potato",
                    "variety": "Kufri Jyoti",
                    "grade": "Grade A",
                    "quantity": 100.00,
                    "unit": "BAGS",
                    "storage_slot_id": str(seed["slot1"].id),
                    "booking_allocation_id": str(alloc.id),
                }
            ],
        },
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    assert res.status_code == 400
    assert "does not match the linked booking customer" in res.json()["detail"]


@pytest.mark.asyncio
async def test_reject_receipt_against_expired_booking(async_client: AsyncClient, test_db: AsyncSession):
    """Cannot receive goods against booking whose expires_at timestamp has passed in UTC."""
    seed = await create_grn_hierarchy(test_db, "GRN_EXP_BK")
    # Expired 2 hours ago
    past_expiration = datetime.now(timezone.utc) - timedelta(hours=2)
    booking, alloc = await seed_confirmed_booking(
        test_db,
        seed["org"].id,
        seed["owner_user"].id,
        seed["customer"].id,
        seed["warehouse"].id,
        seed["slot1"].id,
        Decimal("100.00"),
        expires_at=past_expiration,
    )

    res = await async_client.post(
        "/api/v1/goods-receipts",
        json={
            "customer_id": str(seed["customer"].id),
            "warehouse_id": str(seed["warehouse"].id),
            "booking_id": str(booking.id),
            "vehicle_number": "GJ-01-EB-0001",
            "gross_weight": 8000.00,
            "tare_weight": 3000.00,
            "lines": [
                {
                    "commodity": "Potato",
                    "variety": "Kufri Jyoti",
                    "grade": "Grade A",
                    "quantity": 100.00,
                    "unit": "BAGS",
                    "storage_slot_id": str(seed["slot1"].id),
                    "booking_allocation_id": str(alloc.id),
                }
            ],
        },
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    assert res.status_code == 400
    assert "expired booking" in res.json()["detail"].lower()


@pytest.mark.asyncio
async def test_reject_booked_receipt_wrong_allocation(async_client: AsyncClient, test_db: AsyncSession):
    """Receipt line booking_allocation_id belonging to a different booking is rejected."""
    seed = await create_grn_hierarchy(test_db, "GRN_WRONG_ALLOC", second_slot=True)
    booking1, alloc1 = await seed_confirmed_booking(
        test_db,
        seed["org"].id,
        seed["owner_user"].id,
        seed["customer"].id,
        seed["warehouse"].id,
        seed["slot1"].id,
        Decimal("100.00"),
    )
    booking2, alloc2 = await seed_confirmed_booking(
        test_db,
        seed["org"].id,
        seed["owner_user"].id,
        seed["customer"].id,
        seed["warehouse"].id,
        seed["slot2"].id,
        Decimal("100.00"),
    )

    # Create GRN for booking1, but reference alloc2 in the lines
    res = await async_client.post(
        "/api/v1/goods-receipts",
        json={
            "customer_id": str(seed["customer"].id),
            "warehouse_id": str(seed["warehouse"].id),
            "booking_id": str(booking1.id),
            "vehicle_number": "GJ-01-WA-0001",
            "gross_weight": 8000.00,
            "tare_weight": 3000.00,
            "lines": [
                {
                    "commodity": "Potato",
                    "variety": "Kufri Jyoti",
                    "grade": "Grade A",
                    "quantity": 100.00,
                    "unit": "BAGS",
                    "storage_slot_id": str(seed["slot1"].id),
                    "booking_allocation_id": str(alloc2.id),  # Belongs to booking2!
                }
            ],
        },
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    assert res.status_code == 400
    assert "does not belong to the linked booking" in res.json()["detail"]


@pytest.mark.asyncio
async def test_reject_booked_receipt_unit_mismatch(async_client: AsyncClient, test_db: AsyncSession):
    """Line capacity unit different from allocation capacity unit is rejected."""
    seed = await create_grn_hierarchy(test_db, "GRN_UNIT_MIS")
    booking, alloc = await seed_confirmed_booking(
        test_db,
        seed["org"].id,
        seed["owner_user"].id,
        seed["customer"].id,
        seed["warehouse"].id,
        seed["slot1"].id,
        Decimal("100.00"),
        unit=models.CapacityUnit.BAGS,
    )

    res = await async_client.post(
        "/api/v1/goods-receipts",
        json={
            "customer_id": str(seed["customer"].id),
            "warehouse_id": str(seed["warehouse"].id),
            "booking_id": str(booking.id),
            "vehicle_number": "GJ-01-UM-0001",
            "gross_weight": 8000.00,
            "tare_weight": 3000.00,
            "lines": [
                {
                    "commodity": "Potato",
                    "variety": "Kufri Jyoti",
                    "grade": "Grade A",
                    "quantity": 100.00,
                    "unit": "CRATES",  # Allocation is in BAGS!
                    "storage_slot_id": str(seed["slot1"].id),
                    "booking_allocation_id": str(alloc.id),
                }
            ],
        },
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    assert res.status_code == 400
    assert "does not match allocation capacity unit" in res.json()["detail"]


# ============================================================================
# 3. Walk-In Receiving & Unreserved Capacity Tests
# ============================================================================

@pytest.mark.asyncio
async def test_approve_walk_in_grn_success(async_client: AsyncClient, test_db: AsyncSession):
    """Walk-in receipt successfully approved, consumes unreserved available capacity."""
    seed = await create_grn_hierarchy(test_db, "GRN_WALK_OK", slot_capacity=Decimal("300.00"))

    create_res = await async_client.post(
        "/api/v1/goods-receipts",
        json={
            "customer_id": str(seed["customer"].id),
            "warehouse_id": str(seed["warehouse"].id),
            "vehicle_number": "GJ-01-WK-1234",
            "gross_weight": 12000.00,
            "tare_weight": 4000.00,
            "lines": [
                {
                    "commodity": "Onion",
                    "variety": "Nasik Red",
                    "grade": "Medium",
                    "quantity": 150.00,
                    "unit": "BAGS",
                    "storage_slot_id": str(seed["slot1"].id),
                }
            ],
        },
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    assert create_res.status_code == 201
    grn_id = create_res.json()["id"]

    app_res = await async_client.post(
        f"/api/v1/goods-receipts/{grn_id}/approve",
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    assert app_res.status_code == 200
    assert app_res.json()["status"] == "APPROVED"

    # Batch created
    batch = (await test_db.execute(
        select(models.InventoryBatch).where(models.InventoryBatch.organization_id == seed["org"].id)
    )).scalar_one()
    assert batch.commodity == "Onion"
    assert batch.current_quantity == Decimal("150.00")


@pytest.mark.asyncio
async def test_reject_walk_in_insufficient_slot_capacity(async_client: AsyncClient, test_db: AsyncSession):
    """Walk-in receipt exceeding available unreserved slot capacity returns 409 Conflict."""
    seed = await create_grn_hierarchy(test_db, "GRN_INSUF", slot_capacity=Decimal("100.00"))

    # Reserve 60 bags on slot1
    await seed_confirmed_booking(
        test_db,
        seed["org"].id,
        seed["owner_user"].id,
        seed["customer"].id,
        seed["warehouse"].id,
        seed["slot1"].id,
        Decimal("60.00"),
    )

    # Available unreserved capacity is 100 - 60 = 40. Walk-in attempts 50 bags!
    create_res = await async_client.post(
        "/api/v1/goods-receipts",
        json={
            "customer_id": str(seed["customer"].id),
            "warehouse_id": str(seed["warehouse"].id),
            "vehicle_number": "GJ-01-IN-0001",
            "gross_weight": 6000.00,
            "tare_weight": 2000.00,
            "lines": [
                {
                    "commodity": "Onion",
                    "variety": "Nasik Red",
                    "grade": "Medium",
                    "quantity": 50.00,  # 50 > 40!
                    "unit": "BAGS",
                    "storage_slot_id": str(seed["slot1"].id),
                }
            ],
        },
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    grn_id = create_res.json()["id"]

    app_res = await async_client.post(
        f"/api/v1/goods-receipts/{grn_id}/approve",
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    assert app_res.status_code == 409
    assert "Insufficient unreserved capacity" in app_res.json()["detail"]


@pytest.mark.asyncio
async def test_reject_walk_in_maintenance_slot(async_client: AsyncClient, test_db: AsyncSession):
    """Cannot put away goods into a slot in MAINTENANCE status."""
    seed = await create_grn_hierarchy(test_db, "GRN_MAINT")

    # Put slot1 into MAINTENANCE
    seed["slot1"].status = models.SlotStatus.MAINTENANCE
    await test_db.commit()

    res = await async_client.post(
        "/api/v1/goods-receipts",
        json={
            "customer_id": str(seed["customer"].id),
            "warehouse_id": str(seed["warehouse"].id),
            "vehicle_number": "GJ-01-MT-0001",
            "gross_weight": 6000.00,
            "tare_weight": 2000.00,
            "lines": [
                {
                    "commodity": "Potato",
                    "variety": "Jyoti",
                    "grade": "Grade A",
                    "quantity": 50.00,
                    "unit": "BAGS",
                    "storage_slot_id": str(seed["slot1"].id),
                }
            ],
        },
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    assert res.status_code == 400
    assert "MAINTENANCE" in res.json()["detail"]


@pytest.mark.asyncio
async def test_reject_walk_in_capacity_unit_mismatch(async_client: AsyncClient, test_db: AsyncSession):
    """Walk-in line unit mismatching slot capacity unit is rejected."""
    seed = await create_grn_hierarchy(test_db, "GRN_UNIT_DIFF", slot_unit=models.CapacityUnit.BAGS)

    create_res = await async_client.post(
        "/api/v1/goods-receipts",
        json={
            "customer_id": str(seed["customer"].id),
            "warehouse_id": str(seed["warehouse"].id),
            "vehicle_number": "GJ-01-UD-0001",
            "gross_weight": 6000.00,
            "tare_weight": 2000.00,
            "lines": [
                {
                    "commodity": "Apples",
                    "variety": "Shimla",
                    "grade": "Royal",
                    "quantity": 50.00,
                    "unit": "CRATES",  # Slot is BAGS!
                    "storage_slot_id": str(seed["slot1"].id),
                }
            ],
        },
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    assert create_res.status_code == 400
    assert "does not match" in create_res.json()["detail"].lower()


# ============================================================================
# 4. Inventory Batches & Ledger Integrity Tests
# ============================================================================

@pytest.mark.asyncio
async def test_inventory_batch_per_line_generation(async_client: AsyncClient, test_db: AsyncSession):
    """Each receipt line generates a distinct InventoryBatch, preventing mixing of grades."""
    seed = await create_grn_hierarchy(test_db, "GRN_BATCH_SEP")

    create_res = await async_client.post(
        "/api/v1/goods-receipts",
        json={
            "customer_id": str(seed["customer"].id),
            "warehouse_id": str(seed["warehouse"].id),
            "vehicle_number": "GJ-01-BS-1111",
            "gross_weight": 12000.00,
            "tare_weight": 4000.00,
            "lines": [
                {
                    "commodity": "Potato",
                    "variety": "Kufri Jyoti",
                    "grade": "Grade A",
                    "quantity": 60.00,
                    "unit": "BAGS",
                    "storage_slot_id": str(seed["slot1"].id),
                },
                {
                    "commodity": "Potato",
                    "variety": "Kufri Jyoti",
                    "grade": "Grade B",
                    "quantity": 40.00,
                    "unit": "BAGS",
                    "storage_slot_id": str(seed["slot1"].id),
                },
            ],
        },
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    grn_id = create_res.json()["id"]

    app_res = await async_client.post(
        f"/api/v1/goods-receipts/{grn_id}/approve",
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    assert app_res.status_code == 200

    batches = (await test_db.execute(
        select(models.InventoryBatch)
        .where(models.InventoryBatch.organization_id == seed["org"].id)
        .order_by(models.InventoryBatch.grade.asc())
    )).scalars().all()

    assert len(batches) == 2
    assert batches[0].grade == "Grade A"
    assert batches[0].current_quantity == Decimal("60.00")
    assert batches[1].grade == "Grade B"
    assert batches[1].current_quantity == Decimal("40.00")
    # Batch numbers must be distinct
    assert batches[0].batch_number != batches[1].batch_number


@pytest.mark.asyncio
async def test_stock_movement_ledger_immutable_audit(async_client: AsyncClient, test_db: AsyncSession):
    """Inward movements have correct movement_type, slots, actor, and quantity."""
    seed = await create_grn_hierarchy(test_db, "GRN_LEDGER")

    create_res = await async_client.post(
        "/api/v1/goods-receipts",
        json={
            "customer_id": str(seed["customer"].id),
            "warehouse_id": str(seed["warehouse"].id),
            "vehicle_number": "GJ-01-LG-1111",
            "gross_weight": 10000.00,
            "tare_weight": 4000.00,
            "lines": [
                {
                    "commodity": "Potato",
                    "variety": "Kufri Jyoti",
                    "grade": "Grade A",
                    "quantity": 100.00,
                    "unit": "BAGS",
                    "storage_slot_id": str(seed["slot1"].id),
                }
            ],
        },
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    grn_id = create_res.json()["id"]

    # Manager approves
    app_res = await async_client.post(
        f"/api/v1/goods-receipts/{grn_id}/approve",
        headers={"Authorization": f"Bearer {seed['manager_token']}"},
    )
    assert app_res.status_code == 200

    movement = (await test_db.execute(
        select(models.StockMovement).where(models.StockMovement.organization_id == seed["org"].id)
    )).scalar_one()

    assert movement.movement_type == models.StockMovementType.INWARD
    assert movement.source_slot_id is None
    assert movement.destination_slot_id == seed["slot1"].id
    assert movement.quantity == Decimal("100.00")
    assert movement.unit == models.CapacityUnit.BAGS
    assert movement.performed_by_user_id == seed["manager_user"].id


@pytest.mark.asyncio
async def test_atomic_rollback_on_putaway_failure(async_client: AsyncClient, test_db: AsyncSession):
    """If a multi-line GRN has a second line that exceeds slot capacity, transaction completely rolls back."""
    seed = await create_grn_hierarchy(test_db, "GRN_ATOMIC", slot_capacity=Decimal("100.00"))

    create_res = await async_client.post(
        "/api/v1/goods-receipts",
        json={
            "customer_id": str(seed["customer"].id),
            "warehouse_id": str(seed["warehouse"].id),
            "vehicle_number": "GJ-01-AT-0001",
            "gross_weight": 14000.00,
            "tare_weight": 4000.00,
            "lines": [
                {
                    "commodity": "Potato",
                    "variety": "Jyoti",
                    "grade": "Grade A",
                    "quantity": 60.00,  # Line 1 fits in 100-bag slot
                    "unit": "BAGS",
                    "storage_slot_id": str(seed["slot1"].id),
                },
                {
                    "commodity": "Potato",
                    "variety": "Jyoti",
                    "grade": "Grade B",
                    "quantity": 60.00,  # Line 2 causes 120 > 100 on slot1 -> fails!
                    "unit": "BAGS",
                    "storage_slot_id": str(seed["slot1"].id),
                },
            ],
        },
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    grn_id = create_res.json()["id"]

    app_res = await async_client.post(
        f"/api/v1/goods-receipts/{grn_id}/approve",
        headers={"Authorization": f"Bearer {seed['owner_token']}"},
    )
    assert app_res.status_code == 409

    # Verify atomic rollback: ZERO batches, zero locations, zero stock movements
    batches_count = (await test_db.execute(select(func.count()).select_from(models.InventoryBatch))).scalar_one()
    movements_count = (await test_db.execute(select(func.count()).select_from(models.StockMovement))).scalar_one()
    assert batches_count == 0
    assert movements_count == 0


# ============================================================================
# 5. Tenant Isolation & RBAC Tests
# ============================================================================

@pytest.mark.asyncio
async def test_cross_tenant_grn_isolation(async_client: AsyncClient, test_db: AsyncSession):
    """Org B user cannot view, edit, or approve Org A's GRN (returns 404 Not Found)."""
    seed_a = await create_grn_hierarchy(test_db, "GRN_TEN_A")
    seed_b = await create_grn_hierarchy(test_db, "GRN_TEN_B")

    # Create GRN in Org A
    create_res = await async_client.post(
        "/api/v1/goods-receipts",
        json={
            "customer_id": str(seed_a["customer"].id),
            "warehouse_id": str(seed_a["warehouse"].id),
            "vehicle_number": "GJ-01-TA-0001",
            "gross_weight": 5000.00,
            "tare_weight": 2000.00,
            "lines": [
                {
                    "commodity": "Potato",
                    "variety": "Jyoti",
                    "grade": "Grade A",
                    "quantity": 50.00,
                    "unit": "BAGS",
                    "storage_slot_id": str(seed_a["slot1"].id),
                }
            ],
        },
        headers={"Authorization": f"Bearer {seed_a['owner_token']}"},
    )
    grn_id = create_res.json()["id"]

    # Org B attempts to GET Org A GRN -> 404
    get_res = await async_client.get(
        f"/api/v1/goods-receipts/{grn_id}",
        headers={"Authorization": f"Bearer {seed_b['owner_token']}"},
    )
    assert get_res.status_code == 404

    # Org B attempts to PATCH Org A GRN -> 404
    patch_res = await async_client.patch(
        f"/api/v1/goods-receipts/{grn_id}",
        json={"vehicle_number": "GJ-01-HA-9999"},
        headers={"Authorization": f"Bearer {seed_b['owner_token']}"},
    )
    assert patch_res.status_code == 404

    # Org B attempts to APPROVE Org A GRN -> 404
    app_res = await async_client.post(
        f"/api/v1/goods-receipts/{grn_id}/approve",
        headers={"Authorization": f"Bearer {seed_b['owner_token']}"},
    )
    assert app_res.status_code == 404


@pytest.mark.asyncio
async def test_rbac_grn_permissions(async_client: AsyncClient, test_db: AsyncSession):
    """
    RBAC verification:
    - STAFF can create draft and update draft.
    - STAFF gets 403 Forbidden on approve, reject, cancel.
    - CUSTOMER gets 403 Forbidden on all GRN endpoints.
    """
    seed = await create_grn_hierarchy(test_db, "GRN_RBAC")

    # 1. STAFF creates draft -> 201 Created
    create_res = await async_client.post(
        "/api/v1/goods-receipts",
        json={
            "customer_id": str(seed["customer"].id),
            "warehouse_id": str(seed["warehouse"].id),
            "vehicle_number": "GJ-01-ST-0001",
            "gross_weight": 6000.00,
            "tare_weight": 2000.00,
            "lines": [
                {
                    "commodity": "Potato",
                    "variety": "Jyoti",
                    "grade": "Grade A",
                    "quantity": 50.00,
                    "unit": "BAGS",
                    "storage_slot_id": str(seed["slot1"].id),
                }
            ],
        },
        headers={"Authorization": f"Bearer {seed['staff_token']}"},
    )
    assert create_res.status_code == 201
    grn_id = create_res.json()["id"]

    # 2. STAFF updates draft -> 200 OK
    patch_res = await async_client.patch(
        f"/api/v1/goods-receipts/{grn_id}",
        json={"vehicle_number": "GJ-01-ST-9999"},
        headers={"Authorization": f"Bearer {seed['staff_token']}"},
    )
    assert patch_res.status_code == 200

    # 3. STAFF attempts to approve -> 403 Forbidden
    app_res = await async_client.post(
        f"/api/v1/goods-receipts/{grn_id}/approve",
        headers={"Authorization": f"Bearer {seed['staff_token']}"},
    )
    assert app_res.status_code == 403

    # 4. STAFF attempts to reject -> 403 Forbidden
    rej_res = await async_client.post(
        f"/api/v1/goods-receipts/{grn_id}/reject",
        headers={"Authorization": f"Bearer {seed['staff_token']}"},
    )
    assert rej_res.status_code == 403

    # 5. STAFF attempts to cancel -> 403 Forbidden
    can_res = await async_client.post(
        f"/api/v1/goods-receipts/{grn_id}/cancel",
        headers={"Authorization": f"Bearer {seed['staff_token']}"},
    )
    assert can_res.status_code == 403

    # 6. CUSTOMER attempts to list -> 403 Forbidden
    list_res = await async_client.get(
        "/api/v1/goods-receipts",
        headers={"Authorization": f"Bearer {seed['customer_token']}"},
    )
    assert list_res.status_code == 403

    # 7. CUSTOMER attempts to create -> 403 Forbidden
    cust_create_res = await async_client.post(
        "/api/v1/goods-receipts",
        json={
            "customer_id": str(seed["customer"].id),
            "warehouse_id": str(seed["warehouse"].id),
            "vehicle_number": "GJ-01-CU-0001",
            "gross_weight": 6000.00,
            "tare_weight": 2000.00,
            "lines": [
                {
                    "commodity": "Potato",
                    "variety": "Jyoti",
                    "grade": "Grade A",
                    "quantity": 50.00,
                    "unit": "BAGS",
                    "storage_slot_id": str(seed["slot1"].id),
                }
            ],
        },
        headers={"Authorization": f"Bearer {seed['customer_token']}"},
    )
    assert cust_create_res.status_code == 403


# ============================================================================
# 6. Concurrency & Race Condition Tests against Real PostgreSQL Container
# ============================================================================

@pytest.mark.asyncio
async def test_concurrent_grn_approval_duplicate_prevention_live_db():
    """
    Real PostgreSQL 16 test: Two concurrent approval calls on the same draft GRN.
    Row-level locking (SELECT FOR UPDATE) guarantees that exactly one request
    succeeds (200), and the second request is rejected (400 Bad Request: already approved),
    preventing duplicate batch or inventory creation.
    """
    try:
        async with AsyncSessionLocal() as check_session:
            await check_session.execute(select(1))
    except Exception as exc:
        pytest.skip(f"Live PostgreSQL container not reachable: {exc}")

    unique_suffix = uuid.uuid4().hex[:8]
    org_code = f"CONC_APP_{unique_suffix.upper()}"

    app.dependency_overrides.clear()
    async def get_live_db():
        async with AsyncSessionLocal() as session:
            yield session

    app.dependency_overrides[get_db] = get_live_db

    try:
        async with AsyncSessionLocal() as db_session:
            org = models.Organization(
                name=f"Conc App Org {unique_suffix}",
                code=org_code,
                status=models.OrganizationStatus.ACTIVE,
            )
            db_session.add(org)
            await db_session.flush()

            user = models.User(
                organization_id=org.id,
                email=f"owner_{unique_suffix}@liveapp.com",
                password_hash=security.hash_password("Password123!"),
                full_name="Live Conc Owner",
                role=models.UserRole.OWNER,
                is_active=True,
            )
            db_session.add(user)

            customer = models.Customer(
                organization_id=org.id,
                name=f"Customer {unique_suffix}",
                code=f"CUST-{unique_suffix.upper()}",
                customer_type=models.CustomerType.FARMER,
                phone="9876543210",
                is_active=True,
                status=models.CustomerStatus.ACTIVE,
            )
            db_session.add(customer)

            warehouse = models.Warehouse(
                organization_id=org.id,
                name=f"Warehouse {unique_suffix}",
                code=f"WH-{unique_suffix.upper()}",
                address="Live Conc Street, Anand",
                is_active=True,
            )
            db_session.add(warehouse)
            await db_session.flush()

            chamber = models.Chamber(
                organization_id=org.id,
                warehouse_id=warehouse.id,
                name="Chamber",
                code=f"CH-{unique_suffix.upper()}",
                capacity=Decimal("1000.00"),
                capacity_unit=models.CapacityUnit.BAGS,
                status="ACTIVE",
            )
            db_session.add(chamber)
            await db_session.flush()

            floor = models.Floor(
                organization_id=org.id,
                chamber_id=chamber.id,
                name="Floor",
                floor_number=1,
                capacity=Decimal("1000.00"),
                capacity_unit=models.CapacityUnit.BAGS,
            )
            db_session.add(floor)
            await db_session.flush()

            slot = models.StorageSlot(
                organization_id=org.id,
                floor_id=floor.id,
                code=f"SLOT-{unique_suffix.upper()}",
                name="Conc Slot",
                capacity=Decimal("500.00"),
                capacity_unit=models.CapacityUnit.BAGS,
                status=models.SlotStatus.AVAILABLE,
            )
            db_session.add(slot)
            await db_session.commit()

            token = security.create_access_token(
                user_id=user.id, organization_id=org.id, role=user.role.value
            )

        transport = ASGITransport(app=app)

        # Create DRAFT GRN
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            create_res = await client.post(
                "/api/v1/goods-receipts",
                json={
                    "customer_id": str(customer.id),
                    "warehouse_id": str(warehouse.id),
                    "vehicle_number": "GJ-01-LIVE-01",
                    "gross_weight": 8000.00,
                    "tare_weight": 3000.00,
                    "lines": [
                        {
                            "commodity": "Potato",
                            "variety": "Jyoti",
                            "grade": "Grade A",
                            "quantity": 100.00,
                            "unit": "BAGS",
                            "storage_slot_id": str(slot.id),
                        }
                    ],
                },
                headers={"Authorization": f"Bearer {token}"},
            )
            assert create_res.status_code == 201
            grn_id = create_res.json()["id"]

            async def approve_task():
                async with AsyncClient(transport=transport, base_url="http://testserver") as c:
                    return await c.post(
                        f"/api/v1/goods-receipts/{grn_id}/approve",
                        headers={"Authorization": f"Bearer {token}"},
                    )

            # Fire two concurrent approvals on the same GRN
            res1, res2 = await asyncio.gather(approve_task(), approve_task())

        statuses = sorted([res1.status_code, res2.status_code])
        # Exactly one succeeds (200), one is rejected (400)
        assert statuses == [200, 400], f"Unexpected responses: {[r.text for r in (res1, res2)]}"

        # Verify database state in live PostgreSQL: strictly 1 batch and 1 movement created
        async with AsyncSessionLocal() as verify_session:
            batch_count = (await verify_session.execute(
                select(func.count())
                .select_from(models.InventoryBatch)
                .where(models.InventoryBatch.organization_id == org.id)
            )).scalar_one()
            assert batch_count == 1

            movement_count = (await verify_session.execute(
                select(func.count())
                .select_from(models.StockMovement)
                .where(models.StockMovement.organization_id == org.id)
            )).scalar_one()
            assert movement_count == 1

    finally:
        app.dependency_overrides.clear()
        await async_engine.dispose()


@pytest.mark.asyncio
async def test_concurrent_walk_in_vs_booking_capacity_race_live_db():
    """
    Real PostgreSQL 16 test: Slot has 100 bags capacity.
    Two concurrent walk-in GRN approval requests compete for 60 bags each on the same slot.
    Deterministic slot locking guarantees that exactly one succeeds (200) and the second
    fails with 409 Conflict, strictly preserving the slot capacity boundary (never 120 bags).
    """
    try:
        async with AsyncSessionLocal() as check_session:
            await check_session.execute(select(1))
    except Exception as exc:
        pytest.skip(f"Live PostgreSQL container not reachable: {exc}")

    unique_suffix = uuid.uuid4().hex[:8]
    org_code = f"CONC_CAP_{unique_suffix.upper()}"

    app.dependency_overrides.clear()
    async def get_live_db():
        async with AsyncSessionLocal() as session:
            yield session

    app.dependency_overrides[get_db] = get_live_db

    try:
        async with AsyncSessionLocal() as db_session:
            org = models.Organization(
                name=f"Conc Cap Org {unique_suffix}",
                code=org_code,
                status=models.OrganizationStatus.ACTIVE,
            )
            db_session.add(org)
            await db_session.flush()

            user = models.User(
                organization_id=org.id,
                email=f"owner_{unique_suffix}@livecap.com",
                password_hash=security.hash_password("Password123!"),
                full_name="Live Conc Owner",
                role=models.UserRole.OWNER,
                is_active=True,
            )
            db_session.add(user)

            customer = models.Customer(
                organization_id=org.id,
                name=f"Customer {unique_suffix}",
                code=f"CUST-{unique_suffix.upper()}",
                customer_type=models.CustomerType.FARMER,
                phone="9876543210",
                is_active=True,
                status=models.CustomerStatus.ACTIVE,
            )
            db_session.add(customer)

            warehouse = models.Warehouse(
                organization_id=org.id,
                name=f"Warehouse {unique_suffix}",
                code=f"WH-{unique_suffix.upper()}",
                address="Live Conc Street, Anand",
                is_active=True,
            )
            db_session.add(warehouse)
            await db_session.flush()

            chamber = models.Chamber(
                organization_id=org.id,
                warehouse_id=warehouse.id,
                name="Chamber",
                code=f"CH-{unique_suffix.upper()}",
                capacity=Decimal("1000.00"),
                capacity_unit=models.CapacityUnit.BAGS,
                status="ACTIVE",
            )
            db_session.add(chamber)
            await db_session.flush()

            floor = models.Floor(
                organization_id=org.id,
                chamber_id=chamber.id,
                name="Floor",
                floor_number=1,
                capacity=Decimal("1000.00"),
                capacity_unit=models.CapacityUnit.BAGS,
            )
            db_session.add(floor)
            await db_session.flush()

            # Strictly 100 BAGS capacity
            slot = models.StorageSlot(
                organization_id=org.id,
                floor_id=floor.id,
                code=f"CSL-{unique_suffix.upper()}",
                name="Conc Cap Slot",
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

        # Create two draft walk-in GRNs, each requesting 60 bags for the 100-bag slot
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            grn1_res = await client.post(
                "/api/v1/goods-receipts",
                json={
                    "customer_id": str(customer.id),
                    "warehouse_id": str(warehouse.id),
                    "vehicle_number": "GJ-01-RACE-01",
                    "gross_weight": 6000.00,
                    "tare_weight": 2000.00,
                    "lines": [
                        {
                            "commodity": "Potato",
                            "variety": "Jyoti",
                            "grade": "Grade A",
                            "quantity": 60.00,
                            "unit": "BAGS",
                            "storage_slot_id": str(slot.id),
                        }
                    ],
                },
                headers={"Authorization": f"Bearer {token}"},
            )
            assert grn1_res.status_code == 201
            grn1_id = grn1_res.json()["id"]

            grn2_res = await client.post(
                "/api/v1/goods-receipts",
                json={
                    "customer_id": str(customer.id),
                    "warehouse_id": str(warehouse.id),
                    "vehicle_number": "GJ-01-RACE-02",
                    "gross_weight": 6000.00,
                    "tare_weight": 2000.00,
                    "lines": [
                        {
                            "commodity": "Potato",
                            "variety": "Jyoti",
                            "grade": "Grade A",
                            "quantity": 60.00,
                            "unit": "BAGS",
                            "storage_slot_id": str(slot.id),
                        }
                    ],
                },
                headers={"Authorization": f"Bearer {token}"},
            )
            assert grn2_res.status_code == 201
            grn2_id = grn2_res.json()["id"]

            async def approve_grn(grn_id: str):
                async with AsyncClient(transport=transport, base_url="http://testserver") as c:
                    return await c.post(
                        f"/api/v1/goods-receipts/{grn_id}/approve",
                        headers={"Authorization": f"Bearer {token}"},
                    )

            # Fire concurrent approvals
            res1, res2 = await asyncio.gather(approve_grn(grn1_id), approve_grn(grn2_id))

        statuses = sorted([res1.status_code, res2.status_code])
        # Exactly one succeeds (200) and one fails (409 Conflict)
        assert statuses == [200, 409], f"Unexpected responses: {[r.text for r in (res1, res2)]}"

        # Verify database state in live PostgreSQL
        async with AsyncSessionLocal() as verify_session:
            total_qty = (await verify_session.execute(
                select(func.sum(models.BatchLocation.current_quantity))
                .where(models.BatchLocation.storage_slot_id == slot.id)
            )).scalar_one()
            # Physical inventory is strictly 60.00, never 120.00
            assert total_qty == Decimal("60.00")

    finally:
        app.dependency_overrides.clear()
        await async_engine.dispose()


@pytest.mark.asyncio
async def test_concurrent_grns_different_allocations_same_booking_live_db():
    """
    Real PostgreSQL 16 test: Two concurrent GRN approvals against different allocations
    of the same booking.
    Row locking on the booking parent and deterministic slot ordering ensures both
    requests proceed without deadlock (or cleanly retry if deadlock detected), and the
    booking is marked COMPLETED with full received_quantity.
    """
    try:
        async with AsyncSessionLocal() as check_session:
            await check_session.execute(select(1))
    except Exception as exc:
        pytest.skip(f"Live PostgreSQL container not reachable: {exc}")

    unique_suffix = uuid.uuid4().hex[:8]
    org_code = f"CONC_BK_{unique_suffix.upper()}"

    app.dependency_overrides.clear()
    async def get_live_db():
        async with AsyncSessionLocal() as session:
            yield session

    app.dependency_overrides[get_db] = get_live_db

    try:
        async with AsyncSessionLocal() as db_session:
            org = models.Organization(
                name=f"Conc Booking Org {unique_suffix}",
                code=org_code,
                status=models.OrganizationStatus.ACTIVE,
            )
            db_session.add(org)
            await db_session.flush()

            user = models.User(
                organization_id=org.id,
                email=f"owner_{unique_suffix}@livebk.com",
                password_hash=security.hash_password("Password123!"),
                full_name="Live Conc Owner",
                role=models.UserRole.OWNER,
                is_active=True,
            )
            db_session.add(user)

            customer = models.Customer(
                organization_id=org.id,
                name=f"Customer {unique_suffix}",
                code=f"CUST-{unique_suffix.upper()}",
                customer_type=models.CustomerType.FARMER,
                phone="9876543210",
                is_active=True,
                status=models.CustomerStatus.ACTIVE,
            )
            db_session.add(customer)

            warehouse = models.Warehouse(
                organization_id=org.id,
                name=f"Warehouse {unique_suffix}",
                code=f"WH-{unique_suffix.upper()}",
                address="Live Conc Street, Anand",
                is_active=True,
            )
            db_session.add(warehouse)
            await db_session.flush()

            chamber = models.Chamber(
                organization_id=org.id,
                warehouse_id=warehouse.id,
                name="Chamber",
                code=f"CH-{unique_suffix.upper()}",
                capacity=Decimal("1000.00"),
                capacity_unit=models.CapacityUnit.BAGS,
                status="ACTIVE",
            )
            db_session.add(chamber)
            await db_session.flush()

            floor = models.Floor(
                organization_id=org.id,
                chamber_id=chamber.id,
                name="Floor",
                floor_number=1,
                capacity=Decimal("1000.00"),
                capacity_unit=models.CapacityUnit.BAGS,
            )
            db_session.add(floor)
            await db_session.flush()

            slot1 = models.StorageSlot(
                organization_id=org.id,
                floor_id=floor.id,
                code=f"SL1-{unique_suffix.upper()}",
                name="Conc Slot 1",
                capacity=Decimal("200.00"),
                capacity_unit=models.CapacityUnit.BAGS,
                status=models.SlotStatus.AVAILABLE,
            )
            slot2 = models.StorageSlot(
                organization_id=org.id,
                floor_id=floor.id,
                code=f"SL2-{unique_suffix.upper()}",
                name="Conc Slot 2",
                capacity=Decimal("200.00"),
                capacity_unit=models.CapacityUnit.BAGS,
                status=models.SlotStatus.AVAILABLE,
            )
            db_session.add_all([slot1, slot2])
            await db_session.flush()

            # Seed confirmed booking with 2 allocations: 50 on slot1, 50 on slot2
            booking = models.Booking(
                organization_id=org.id,
                customer_id=customer.id,
                warehouse_id=warehouse.id,
                booking_number=f"BK-LIVE-{unique_suffix.upper()}",
                commodity="Potato",
                variety="Jyoti",
                requested_quantity=Decimal("100.00"),
                received_quantity=Decimal("0.00"),
                capacity_unit=models.CapacityUnit.BAGS,
                status=models.BookingStatus.CONFIRMED,
                expected_arrival_date=date.today() + timedelta(days=1),
                expires_at=datetime.now(timezone.utc) + timedelta(days=2),
                created_by_user_id=user.id,
            )
            db_session.add(booking)
            await db_session.flush()

            alloc1 = models.BookingAllocation(
                organization_id=org.id,
                booking_id=booking.id,
                storage_slot_id=slot1.id,
                reserved_quantity=Decimal("50.00"),
                received_quantity=Decimal("0.00"),
                capacity_unit=models.CapacityUnit.BAGS,
            )
            alloc2 = models.BookingAllocation(
                organization_id=org.id,
                booking_id=booking.id,
                storage_slot_id=slot2.id,
                reserved_quantity=Decimal("50.00"),
                received_quantity=Decimal("0.00"),
                capacity_unit=models.CapacityUnit.BAGS,
            )
            db_session.add_all([alloc1, alloc2])
            await db_session.commit()

            token = security.create_access_token(
                user_id=user.id, organization_id=org.id, role=user.role.value
            )

        transport = ASGITransport(app=app)

        # Create two draft GRNs: GRN 1 receives against alloc1, GRN 2 receives against alloc2
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            grn1_res = await client.post(
                "/api/v1/goods-receipts",
                json={
                    "customer_id": str(customer.id),
                    "warehouse_id": str(warehouse.id),
                    "booking_id": str(booking.id),
                    "vehicle_number": "GJ-01-BK-01",
                    "gross_weight": 6000.00,
                    "tare_weight": 2000.00,
                    "lines": [
                        {
                            "commodity": "Potato",
                            "variety": "Jyoti",
                            "grade": "Grade A",
                            "quantity": 50.00,
                            "unit": "BAGS",
                            "storage_slot_id": str(slot1.id),
                            "booking_allocation_id": str(alloc1.id),
                        }
                    ],
                },
                headers={"Authorization": f"Bearer {token}"},
            )
            assert grn1_res.status_code == 201
            grn1_id = grn1_res.json()["id"]

            grn2_res = await client.post(
                "/api/v1/goods-receipts",
                json={
                    "customer_id": str(customer.id),
                    "warehouse_id": str(warehouse.id),
                    "booking_id": str(booking.id),
                    "vehicle_number": "GJ-01-BK-02",
                    "gross_weight": 6000.00,
                    "tare_weight": 2000.00,
                    "lines": [
                        {
                            "commodity": "Potato",
                            "variety": "Jyoti",
                            "grade": "Grade A",
                            "quantity": 50.00,
                            "unit": "BAGS",
                            "storage_slot_id": str(slot2.id),
                            "booking_allocation_id": str(alloc2.id),
                        }
                    ],
                },
                headers={"Authorization": f"Bearer {token}"},
            )
            assert grn2_res.status_code == 201
            grn2_id = grn2_res.json()["id"]

            async def approve_grn(grn_id: str):
                async with AsyncClient(transport=transport, base_url="http://testserver") as c:
                    return await c.post(
                        f"/api/v1/goods-receipts/{grn_id}/approve",
                        headers={"Authorization": f"Bearer {token}"},
                    )

            # Fire both approvals concurrently
            res1, res2 = await asyncio.gather(approve_grn(grn1_id), approve_grn(grn2_id))

        # Both must succeed!
        assert res1.status_code == 200, f"GRN 1 failed: {res1.text}"
        assert res2.status_code == 200, f"GRN 2 failed: {res2.text}"

        # Verify database state in live PostgreSQL: booking must be COMPLETED with received_quantity 100.00
        async with AsyncSessionLocal() as verify_session:
            bk_record = (await verify_session.execute(
                select(models.Booking).where(models.Booking.id == booking.id)
            )).scalar_one()

            assert bk_record.status == models.BookingStatus.COMPLETED
            assert bk_record.received_quantity == Decimal("100.00")

    finally:
        app.dependency_overrides.clear()
        await async_engine.dispose()
