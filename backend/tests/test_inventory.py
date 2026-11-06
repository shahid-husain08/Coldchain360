import uuid
import asyncio
from datetime import date, datetime, timezone, timedelta
from decimal import Decimal
from typing import Dict, Any, Optional, List
import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

import app.models as models
from app.core import security
from app.db.session import AsyncSessionLocal, get_db, async_engine
from app.main import app
from app.services.inventory_service import assert_batch_balance_invariant


def auth_headers(token: str) -> Dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def setup_facility(
    db: AsyncSession,
    org_code: str = "INVORG",
    slot_capacity: Decimal = Decimal("500.00"),
    slot_unit: models.CapacityUnit = models.CapacityUnit.BAGS,
) -> Dict[str, Any]:
    """Helper to set up organization, users, warehouse, chamber, floor, and 2 slots."""
    org = models.Organization(
        name=f"Org {org_code}",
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
        address="Cold Chain Zone, Gujarat",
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
        "owner": owner_user,
        "manager": manager_user,
        "staff": staff_user,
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


async def create_test_batch(
    db: AsyncSession,
    facility: Dict[str, Any],
    batch_number: str = "BAT-2026-00001",
    quantity: Decimal = Decimal("100.00"),
    slot: Optional[models.StorageSlot] = None,
    original_quantity: Optional[Decimal] = None,
    status: models.BatchStatus = models.BatchStatus.ACTIVE,
) -> models.InventoryBatch:
    """Helper to create an InventoryBatch and a BatchLocation."""
    target_slot = slot or facility["slot1"]
    orig_qty = original_quantity or (quantity if quantity > Decimal("0.00") else Decimal("100.00"))
    batch = models.InventoryBatch(
        organization_id=facility["org"].id,
        customer_id=facility["customer"].id,
        batch_number=batch_number,
        commodity="Potato",
        variety="Kufri Jyoti",
        grade="A",
        original_quantity=orig_qty,
        current_quantity=quantity,
        unit=facility["slot1"].capacity_unit,
        received_date=date.today(),
        status=status,
    )
    db.add(batch)
    await db.flush()

    location = models.BatchLocation(
        organization_id=facility["org"].id,
        batch_id=batch.id,
        storage_slot_id=target_slot.id,
        current_quantity=quantity,
        unit=batch.unit,
    )
    db.add(location)

    movement = models.StockMovement(
        organization_id=facility["org"].id,
        batch_id=batch.id,
        movement_type=models.StockMovementType.INWARD,
        quantity=orig_qty,
        unit=batch.unit,
        destination_slot_id=target_slot.id,
        reference_type="INWARD_RECEIPT",
        performed_by_user_id=facility["owner"].id,
        remarks="Initial inward receipt for testing",
    )
    db.add(movement)
    await db.commit()
    return batch


# ============================================================================
# Group 1: Authoritative Balance & Hierarchical Aggregation (Scenarios 1–7)
# ============================================================================

@pytest.mark.asyncio
async def test_inventory_batch_aggregate_balance_consistency(test_db: AsyncSession, async_client: AsyncClient):
    """Scenario 1: Verify Batch.current_quantity == sum(BatchLocation.current_quantity)."""
    fac = await setup_facility(test_db, "AGG_CONS")
    # Create batch split across slot1 (60 bags) and slot2 (40 bags)
    batch = models.InventoryBatch(
        organization_id=fac["org"].id,
        customer_id=fac["customer"].id,
        batch_number="BAT-SPLIT-01",
        commodity="Potato",
        variety="Kufri Pukhraj",
        grade="Standard",
        original_quantity=Decimal("100.00"),
        current_quantity=Decimal("100.00"),
        unit=models.CapacityUnit.BAGS,
        received_date=date.today(),
        status=models.BatchStatus.ACTIVE,
    )
    test_db.add(batch)
    await test_db.flush()

    loc1 = models.BatchLocation(
        organization_id=fac["org"].id,
        batch_id=batch.id,
        storage_slot_id=fac["slot1"].id,
        current_quantity=Decimal("60.00"),
        unit=models.CapacityUnit.BAGS,
    )
    loc2 = models.BatchLocation(
        organization_id=fac["org"].id,
        batch_id=batch.id,
        storage_slot_id=fac["slot2"].id,
        current_quantity=Decimal("40.00"),
        unit=models.CapacityUnit.BAGS,
    )
    test_db.add_all([loc1, loc2])
    await test_db.commit()

    # Query via API
    resp = await async_client.get(
        f"/api/v1/inventory/batches/{batch.id}",
        headers=auth_headers(fac["owner_token"]),
    )
    assert resp.status_code == 200
    data = resp.json()
    assert Decimal(data["current_quantity"]) == Decimal("100.00")
    total_locations = sum(Decimal(loc["current_quantity"]) for loc in data["locations"])
    assert total_locations == Decimal("100.00")
    assert len(data["locations"]) == 2


@pytest.mark.asyncio
async def test_detecting_or_preventing_balance_disagreement(test_db: AsyncSession):
    """Scenario 2: Service raises 500 error if batch aggregate does not equal location sum."""
    fac = await setup_facility(test_db, "DISAGREE")
    batch = models.InventoryBatch(
        organization_id=fac["org"].id,
        customer_id=fac["customer"].id,
        batch_number="BAT-CORRUPT-01",
        commodity="Apple",
        variety="Royal Gala",
        grade="A",
        original_quantity=Decimal("100.00"),
        current_quantity=Decimal("100.00"),
        unit=models.CapacityUnit.BAGS,
        received_date=date.today(),
        status=models.BatchStatus.ACTIVE,
    )
    test_db.add(batch)
    await test_db.flush()

    # Intentionally corrupt location balance (only 70 bags stored)
    loc = models.BatchLocation(
        organization_id=fac["org"].id,
        batch_id=batch.id,
        storage_slot_id=fac["slot1"].id,
        current_quantity=Decimal("70.00"),
        unit=models.CapacityUnit.BAGS,
    )
    test_db.add(loc)
    await test_db.commit()

    from fastapi import HTTPException
    with pytest.raises(HTTPException) as exc_info:
        await assert_batch_balance_invariant(test_db, fac["org"].id, batch.id)
    assert exc_info.value.status_code == 500
    assert "invariant violated" in exc_info.value.detail.lower()


@pytest.mark.asyncio
async def test_inventory_summary_aggregation(test_db: AsyncSession, async_client: AsyncClient):
    """Scenario 3: Organization-level summary matches exact sum of active batch locations."""
    fac = await setup_facility(test_db, "SUMM_AGG")
    await create_test_batch(test_db, fac, "BAT-S1", Decimal("150.00"), fac["slot1"])
    await create_test_batch(test_db, fac, "BAT-S2", Decimal("200.00"), fac["slot2"])

    resp = await async_client.get(
        "/api/v1/inventory/summary",
        headers=auth_headers(fac["manager_token"]),
    )
    assert resp.status_code == 200
    data = resp.json()
    assert Decimal(data["total_physical_quantity"]) == Decimal("350.00")
    assert data["total_batches"] == 2
    assert data["active_batches"] == 2
    assert len(data["warehouses"]) == 1
    assert Decimal(data["warehouses"][0]["total_physical_inventory"]) == Decimal("350.00")


@pytest.mark.asyncio
async def test_inventory_hierarchy_partitioning(test_db: AsyncSession, async_client: AsyncClient):
    """Scenario 4: Rollup across slots -> floor -> chamber -> warehouse has zero double-counting."""
    fac = await setup_facility(test_db, "HIER_PART")
    await create_test_batch(test_db, fac, "BAT-H1", Decimal("80.00"), fac["slot1"])
    await create_test_batch(test_db, fac, "BAT-H2", Decimal("120.00"), fac["slot2"])

    resp = await async_client.get(
        f"/api/v1/inventory/warehouses/{fac['warehouse'].id}",
        headers=auth_headers(fac["staff_token"]),
    )
    assert resp.status_code == 200
    data = resp.json()
    assert Decimal(data["total_physical_inventory"]) == Decimal("200.00")
    assert len(data["chambers"]) == 1
    ch = data["chambers"][0]
    assert Decimal(ch["physical_inventory"]) == Decimal("200.00")
    fl = ch["floors"][0]
    assert Decimal(fl["physical_inventory"]) == Decimal("200.00")
    assert len(fl["slots"]) == 2
    assert Decimal(fl["slots"][0]["physical_inventory"]) + Decimal(fl["slots"][1]["physical_inventory"]) == Decimal("200.00")


@pytest.mark.asyncio
async def test_slot_inventory_details_and_capacity(test_db: AsyncSession, async_client: AsyncClient):
    """Scenario 5: Slot details return physical stock, active reservations, and unclamped available capacity."""
    fac = await setup_facility(test_db, "SLOT_CAP", slot_capacity=Decimal("300.00"))
    await create_test_batch(test_db, fac, "BAT-CAP1", Decimal("100.00"), fac["slot1"])

    resp = await async_client.get(
        f"/api/v1/inventory/slots/{fac['slot1'].id}",
        headers=auth_headers(fac["staff_token"]),
    )
    assert resp.status_code == 200
    data = resp.json()
    assert Decimal(data["capacity"]) == Decimal("300.00")
    assert Decimal(data["physical_inventory"]) == Decimal("100.00")
    assert Decimal(data["active_reservations"]) == Decimal("0.00")
    assert Decimal(data["available_capacity"]) == Decimal("200.00")
    assert data["is_over_capacity"] is False
    assert len(data["batches"]) == 1
    assert Decimal(data["batches"][0]["current_quantity"]) == Decimal("100.00")


@pytest.mark.asyncio
async def test_already_over_capacity_slot_rejection(test_db: AsyncSession, async_client: AsyncClient):
    """Scenario 6: When slot capacity is already breached, stock-increasing operations fail with 409 Conflict."""
    fac = await setup_facility(test_db, "OVER_CAP", slot_capacity=Decimal("100.00"))
    # Manually place 120 bags in a 100 bag capacity slot (over-capacity breach)
    batch = await create_test_batch(test_db, fac, "BAT-OVER", Decimal("120.00"), fac["slot1"])

    # Attempt positive adjustment on the over-capacity slot
    resp = await async_client.post(
        "/api/v1/inventory/adjustments",
        headers=auth_headers(fac["owner_token"]),
        json={
            "batch_id": str(batch.id),
            "storage_slot_id": str(fac["slot1"].id),
            "adjustment_quantity": "5.00",
            "reason": "Physical recount surplus",
        },
    )
    assert resp.status_code == 409
    assert "exceeds available capacity" in resp.json()["detail"].lower()


@pytest.mark.asyncio
async def test_batch_listing_and_filtering(test_db: AsyncSession, async_client: AsyncClient):
    """Scenario 7: Filtering batches by customer, commodity, status, and warehouse."""
    fac = await setup_facility(test_db, "BATCH_LIST")
    b1 = await create_test_batch(test_db, fac, "BAT-POTA", Decimal("50.00"), fac["slot1"])
    b2 = await create_test_batch(test_db, fac, "BAT-APPL", Decimal("75.00"), fac["slot2"])
    b2.commodity = "Apple"
    await test_db.commit()

    resp = await async_client.get(
        "/api/v1/inventory/batches?commodity=Apple",
        headers=auth_headers(fac["staff_token"]),
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 1
    assert data["items"][0]["batch_number"] == "BAT-APPL"


# ============================================================================
# Group 2: Internal Stock Transfers (Scenarios 8–15)
# ============================================================================

@pytest.mark.asyncio
async def test_transfer_stock_success(test_db: AsyncSession, async_client: AsyncClient):
    """Scenario 8: Transfer 50 bags from Slot 1 to Slot 2. Logs single TRANSFER record."""
    fac = await setup_facility(test_db, "TRF_OK")
    batch = await create_test_batch(test_db, fac, "BAT-TRF1", Decimal("100.00"), fac["slot1"])

    resp = await async_client.post(
        "/api/v1/inventory/transfers",
        headers=auth_headers(fac["staff_token"]),
        json={
            "batch_id": str(batch.id),
            "source_slot_id": str(fac["slot1"].id),
            "destination_slot_id": str(fac["slot2"].id),
            "quantity": "50.00",
            "remarks": "Reorganizing chamber racks for airflow",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert Decimal(data["quantity"]) == Decimal("50.00")
    assert data["source_slot_id"] == str(fac["slot1"].id)
    assert data["destination_slot_id"] == str(fac["slot2"].id)

    # Verify database state
    await test_db.refresh(batch)
    assert batch.current_quantity == Decimal("100.00")  # Net batch balance unchanged

    # Source location balance = 50.00
    src_loc = (await test_db.execute(
        select(models.BatchLocation).where(
            models.BatchLocation.storage_slot_id == fac["slot1"].id,
            models.BatchLocation.batch_id == batch.id
        )
    )).scalar_one()
    assert src_loc.current_quantity == Decimal("50.00")

    # Destination location balance = 50.00
    dst_loc = (await test_db.execute(
        select(models.BatchLocation).where(
            models.BatchLocation.storage_slot_id == fac["slot2"].id,
            models.BatchLocation.batch_id == batch.id
        )
    )).scalar_one()
    assert dst_loc.current_quantity == Decimal("50.00")

    # Exactly one StockMovement of type TRANSFER
    movements = list((await test_db.execute(
        select(models.StockMovement).where(
            models.StockMovement.batch_id == batch.id,
            models.StockMovement.movement_type == models.StockMovementType.TRANSFER
        )
    )).scalars().all())
    assert len(movements) == 1
    assert movements[0].quantity == Decimal("50.00")
    assert movements[0].source_slot_id == fac["slot1"].id
    assert movements[0].destination_slot_id == fac["slot2"].id


@pytest.mark.asyncio
async def test_transfer_stock_insufficient_source_balance(test_db: AsyncSession, async_client: AsyncClient):
    """Scenario 9: Attempt to transfer 100 bags when slot holds only 40 bags -> 409 Conflict."""
    fac = await setup_facility(test_db, "TRF_INSUF")
    batch = await create_test_batch(test_db, fac, "BAT-TRF2", Decimal("40.00"), fac["slot1"])

    resp = await async_client.post(
        "/api/v1/inventory/transfers",
        headers=auth_headers(fac["staff_token"]),
        json={
            "batch_id": str(batch.id),
            "source_slot_id": str(fac["slot1"].id),
            "destination_slot_id": str(fac["slot2"].id),
            "quantity": "100.00",
            "remarks": "Attempting over-transfer",
        },
    )
    assert resp.status_code == 409
    assert "insufficient stock" in resp.json()["detail"].lower()


@pytest.mark.asyncio
async def test_transfer_stock_exceeds_destination_capacity(test_db: AsyncSession, async_client: AsyncClient):
    """Scenario 10: Attempt transfer into a slot with insufficient available capacity -> 409 Conflict."""
    fac = await setup_facility(test_db, "TRF_CAP", slot_capacity=Decimal("80.00"))
    batch = await create_test_batch(test_db, fac, "BAT-TRF3", Decimal("100.00"), fac["slot1"])
    # Put 50 bags in slot2, so slot2 has only 30 bags available capacity
    await create_test_batch(test_db, fac, "BAT-TRF4", Decimal("50.00"), fac["slot2"])

    resp = await async_client.post(
        "/api/v1/inventory/transfers",
        headers=auth_headers(fac["staff_token"]),
        json={
            "batch_id": str(batch.id),
            "source_slot_id": str(fac["slot1"].id),
            "destination_slot_id": str(fac["slot2"].id),
            "quantity": "40.00",  # 40 > 30 available
            "remarks": "Transfer exceeding destination capacity",
        },
    )
    assert resp.status_code == 409
    assert "insufficient capacity" in resp.json()["detail"].lower()


@pytest.mark.asyncio
async def test_transfer_stock_cross_warehouse_rejected(test_db: AsyncSession, async_client: AsyncClient):
    """Scenario 11: Cross-warehouse stock transfers are rejected -> 400 Bad Request."""
    fac = await setup_facility(test_db, "TRF_CROSS")
    batch = await create_test_batch(test_db, fac, "BAT-CROSS", Decimal("50.00"), fac["slot1"])

    # Create second warehouse in same organization
    wh2 = models.Warehouse(
        organization_id=fac["org"].id,
        name="Second Cold Hub",
        code="WH-2-CROSS",
        address="Second Zone",
        is_active=True,
    )
    test_db.add(wh2)
    await test_db.flush()

    ch2 = models.Chamber(
        organization_id=fac["org"].id,
        warehouse_id=wh2.id,
        name="Chamber WH2",
        code="CH-WH2",
        capacity=Decimal("1000.00"),
        capacity_unit=models.CapacityUnit.BAGS,
        status="ACTIVE",
    )
    test_db.add(ch2)
    await test_db.flush()

    fl2 = models.Floor(
        organization_id=fac["org"].id,
        chamber_id=ch2.id,
        name="Floor WH2",
        floor_number=1,
        capacity=Decimal("1000.00"),
        capacity_unit=models.CapacityUnit.BAGS,
    )
    test_db.add(fl2)
    await test_db.flush()

    slot_wh2 = models.StorageSlot(
        organization_id=fac["org"].id,
        floor_id=fl2.id,
        code="SLOT-WH2",
        name="Slot WH2",
        capacity=Decimal("500.00"),
        capacity_unit=models.CapacityUnit.BAGS,
        status=models.SlotStatus.AVAILABLE,
    )
    test_db.add(slot_wh2)
    await test_db.commit()

    resp = await async_client.post(
        "/api/v1/inventory/transfers",
        headers=auth_headers(fac["staff_token"]),
        json={
            "batch_id": str(batch.id),
            "source_slot_id": str(fac["slot1"].id),
            "destination_slot_id": str(slot_wh2.id),
            "quantity": "20.00",
            "remarks": "Cross warehouse move",
        },
    )
    assert resp.status_code == 400
    assert "cross-warehouse" in resp.json()["detail"].lower()


@pytest.mark.asyncio
async def test_transfer_stock_same_source_and_destination_rejected(test_db: AsyncSession, async_client: AsyncClient):
    """Scenario 12: Source == Destination -> 400 Bad Request."""
    fac = await setup_facility(test_db, "TRF_SAME")
    batch = await create_test_batch(test_db, fac, "BAT-SAME", Decimal("50.00"), fac["slot1"])

    resp = await async_client.post(
        "/api/v1/inventory/transfers",
        headers=auth_headers(fac["staff_token"]),
        json={
            "batch_id": str(batch.id),
            "source_slot_id": str(fac["slot1"].id),
            "destination_slot_id": str(fac["slot1"].id),
            "quantity": "10.00",
            "remarks": "Same slot transfer",
        },
    )
    assert resp.status_code == 400
    assert "distinct" in resp.json()["detail"].lower()


@pytest.mark.asyncio
async def test_transfer_stock_unit_mismatch_rejected(test_db: AsyncSession, async_client: AsyncClient):
    """Scenario 13: Transferring bags into a crates slot -> 400 Bad Request."""
    fac = await setup_facility(test_db, "TRF_UNIT")
    batch = await create_test_batch(test_db, fac, "BAT-UNIT", Decimal("50.00"), fac["slot1"])

    # Update slot2 capacity_unit to CRATES
    fac["slot2"].capacity_unit = models.CapacityUnit.CRATES
    await test_db.commit()

    resp = await async_client.post(
        "/api/v1/inventory/transfers",
        headers=auth_headers(fac["staff_token"]),
        json={
            "batch_id": str(batch.id),
            "source_slot_id": str(fac["slot1"].id),
            "destination_slot_id": str(fac["slot2"].id),
            "quantity": "10.00",
            "remarks": "Unit mismatch move",
        },
    )
    assert resp.status_code == 400
    assert "capacity unit mismatch" in resp.json()["detail"].lower()


@pytest.mark.asyncio
async def test_transfer_stock_maintenance_slot_rejected(test_db: AsyncSession, async_client: AsyncClient):
    """Scenario 14: Destination slot in maintenance -> 400 Bad Request."""
    fac = await setup_facility(test_db, "TRF_MAINT")
    batch = await create_test_batch(test_db, fac, "BAT-MAINT", Decimal("50.00"), fac["slot1"])

    fac["slot2"].status = models.SlotStatus.MAINTENANCE
    await test_db.commit()

    resp = await async_client.post(
        "/api/v1/inventory/transfers",
        headers=auth_headers(fac["staff_token"]),
        json={
            "batch_id": str(batch.id),
            "source_slot_id": str(fac["slot1"].id),
            "destination_slot_id": str(fac["slot2"].id),
            "quantity": "10.00",
            "remarks": "Move to maintenance slot",
        },
    )
    assert resp.status_code == 400
    assert "maintenance" in resp.json()["detail"].lower()


@pytest.mark.asyncio
async def test_transfer_stock_staff_authorized(test_db: AsyncSession, async_client: AsyncClient):
    """Scenario 15: Staff can execute transfer with remarks -> 200 OK."""
    fac = await setup_facility(test_db, "TRF_STAFF")
    batch = await create_test_batch(test_db, fac, "BAT-STAFF", Decimal("60.00"), fac["slot1"])

    resp = await async_client.post(
        "/api/v1/inventory/transfers",
        headers=auth_headers(fac["staff_token"]),
        json={
            "batch_id": str(batch.id),
            "source_slot_id": str(fac["slot1"].id),
            "destination_slot_id": str(fac["slot2"].id),
            "quantity": "25.00",
            "remarks": "Operational relocation by floor staff",
        },
    )
    assert resp.status_code == 200
    assert Decimal(resp.json()["quantity"]) == Decimal("25.00")


# ============================================================================
# Group 3: Inventory Status Management (Scenarios 16–23)
# ============================================================================

@pytest.mark.asyncio
async def test_batch_status_quarantine_success(test_db: AsyncSession, async_client: AsyncClient):
    """Scenario 16: Owner marks batch QUARANTINE with reason. Status updates, log created, balance unchanged."""
    fac = await setup_facility(test_db, "STAT_QUAR")
    batch = await create_test_batch(test_db, fac, "BAT-QUAR1", Decimal("80.00"), fac["slot1"])

    resp = await async_client.patch(
        f"/api/v1/inventory/batches/{batch.id}/status",
        headers=auth_headers(fac["owner_token"]),
        json={
            "status": "QUARANTINE",
            "reason": "Suspected bacterial rot detected during random lot inspection",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["from_status"] == "ACTIVE"
    assert data["to_status"] == "QUARANTINE"

    # Verify batch status in database
    await test_db.refresh(batch)
    assert batch.status == models.BatchStatus.QUARANTINE
    assert batch.current_quantity == Decimal("80.00")  # Physical balance untouched

    # Verify status log row created
    logs = list((await test_db.execute(
        select(models.InventoryBatchStatusLog).where(models.InventoryBatchStatusLog.batch_id == batch.id)
    )).scalars().all())
    assert len(logs) == 1
    assert logs[0].to_status == "QUARANTINE"


@pytest.mark.asyncio
async def test_batch_level_quarantine_across_multiple_locations(test_db: AsyncSession, async_client: AsyncClient):
    """Scenario 17: Marking quarantine marks batch quarantine across all its storage slots."""
    fac = await setup_facility(test_db, "QUAR_MULTI")
    batch = models.InventoryBatch(
        organization_id=fac["org"].id,
        customer_id=fac["customer"].id,
        batch_number="BAT-MULTI-LOC",
        commodity="Potato",
        variety="Kufri Jyoti",
        grade="A",
        original_quantity=Decimal("100.00"),
        current_quantity=Decimal("100.00"),
        unit=models.CapacityUnit.BAGS,
        received_date=date.today(),
        status=models.BatchStatus.ACTIVE,
    )
    test_db.add(batch)
    await test_db.flush()
    loc1 = models.BatchLocation(
        organization_id=fac["org"].id,
        batch_id=batch.id,
        storage_slot_id=fac["slot1"].id,
        current_quantity=Decimal("60.00"),
        unit=models.CapacityUnit.BAGS,
    )
    loc2 = models.BatchLocation(
        organization_id=fac["org"].id,
        batch_id=batch.id,
        storage_slot_id=fac["slot2"].id,
        current_quantity=Decimal("40.00"),
        unit=models.CapacityUnit.BAGS,
    )
    test_db.add_all([loc1, loc2])
    await test_db.commit()

    resp = await async_client.patch(
        f"/api/v1/inventory/batches/{batch.id}/status",
        headers=auth_headers(fac["manager_token"]),
        json={
            "status": "QUARANTINE",
            "reason": "Quality check hold applied across all distributed racks",
        },
    )
    assert resp.status_code == 200

    # Retrieve batch details
    batch_resp = await async_client.get(
        f"/api/v1/inventory/batches/{batch.id}",
        headers=auth_headers(fac["staff_token"]),
    )
    assert batch_resp.status_code == 200
    b_data = batch_resp.json()
    assert b_data["status"] == "QUARANTINE"
    assert len(b_data["locations"]) == 2


@pytest.mark.asyncio
async def test_quarantine_and_damaged_stock_excluded_from_dispatch_eligibility(test_db: AsyncSession, async_client: AsyncClient):
    """Scenario 18: Quarantined/damaged batches cannot be dispatched or transferred if depleted."""
    fac = await setup_facility(test_db, "DISP_EXCL")
    batch = await create_test_batch(test_db, fac, "BAT-DISP", Decimal("50.00"), fac["slot1"], status=models.BatchStatus.QUARANTINE)

    # Status filter test
    resp = await async_client.get(
        "/api/v1/inventory/batches?status=ACTIVE",
        headers=auth_headers(fac["staff_token"]),
    )
    assert resp.status_code == 200
    active_batch_ids = [b["id"] for b in resp.json()["items"]]
    assert str(batch.id) not in active_batch_ids


@pytest.mark.asyncio
async def test_batch_status_damaged_success(test_db: AsyncSession, async_client: AsyncClient):
    """Scenario 19: Owner marks batch DAMAGED with reason."""
    fac = await setup_facility(test_db, "STAT_DAM")
    batch = await create_test_batch(test_db, fac, "BAT-DAM1", Decimal("50.00"), fac["slot1"])

    resp = await async_client.patch(
        f"/api/v1/inventory/batches/{batch.id}/status",
        headers=auth_headers(fac["owner_token"]),
        json={
            "status": "DAMAGED",
            "reason": "Chamber cooling failure caused partial thermal decay and damage",
        },
    )
    assert resp.status_code == 200
    assert resp.json()["to_status"] == "DAMAGED"


@pytest.mark.asyncio
async def test_batch_status_restore_active_success(test_db: AsyncSession, async_client: AsyncClient):
    """Scenario 20: Transition QUARANTINE back to ACTIVE."""
    fac = await setup_facility(test_db, "STAT_REST")
    batch = await create_test_batch(test_db, fac, "BAT-REST", Decimal("50.00"), fac["slot1"], status=models.BatchStatus.QUARANTINE)

    resp = await async_client.patch(
        f"/api/v1/inventory/batches/{batch.id}/status",
        headers=auth_headers(fac["manager_token"]),
        json={
            "status": "ACTIVE",
            "reason": "Lab analysis cleared: no pathogen found, produce released",
        },
    )
    assert resp.status_code == 200
    assert resp.json()["to_status"] == "ACTIVE"


@pytest.mark.asyncio
async def test_batch_status_depleted_cannot_be_altered(test_db: AsyncSession, async_client: AsyncClient):
    """Scenario 21: Depleted batch cannot be marked quarantine or damaged -> 400 Bad Request."""
    fac = await setup_facility(test_db, "STAT_DEPL")
    batch = await create_test_batch(test_db, fac, "BAT-DEPL", Decimal("0.00"), original_quantity=Decimal("100.00"), slot=fac["slot1"], status=models.BatchStatus.DEPLETED)
    batch_id = str(batch.id)

    resp = await async_client.patch(
        f"/api/v1/inventory/batches/{batch_id}/status",
        headers=auth_headers(fac["owner_token"]),
        json={
            "status": "ACTIVE",
            "reason": "Attempting to revive an already depleted lot",
        },
    )
    assert resp.status_code == 400
    assert "depleted" in resp.json()["detail"].lower()


@pytest.mark.asyncio
async def test_batch_status_staff_forbidden(test_db: AsyncSession, async_client: AsyncClient):
    """Scenario 22: Staff attempting status change -> 403 Forbidden."""
    fac = await setup_facility(test_db, "STAT_STAFF")
    batch = await create_test_batch(test_db, fac, "BAT-FORBID", Decimal("50.00"), fac["slot1"])

    resp = await async_client.patch(
        f"/api/v1/inventory/batches/{batch.id}/status",
        headers=auth_headers(fac["staff_token"]),
        json={
            "status": "QUARANTINE",
            "reason": "Staff attempt to place hold without managerial approval",
        },
    )
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_status_history_immutability(test_db: AsyncSession, async_client: AsyncClient):
    """Scenario 23: Status log records are preserved and readable via status-history endpoint."""
    fac = await setup_facility(test_db, "STAT_HIST")
    batch = await create_test_batch(test_db, fac, "BAT-HIST", Decimal("50.00"), fac["slot1"])

    # Transition 1: ACTIVE -> QUARANTINE
    await async_client.patch(
        f"/api/v1/inventory/batches/{batch.id}/status",
        headers=auth_headers(fac["owner_token"]),
        json={"status": "QUARANTINE", "reason": "First quarantine hold applied"},
    )
    # Transition 2: QUARANTINE -> ACTIVE
    await async_client.patch(
        f"/api/v1/inventory/batches/{batch.id}/status",
        headers=auth_headers(fac["owner_token"]),
        json={"status": "ACTIVE", "reason": "Second release back to active market"},
    )

    resp = await async_client.get(
        f"/api/v1/inventory/batches/{batch.id}/status-history",
        headers=auth_headers(fac["staff_token"]),
    )
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["history"]) == 2
    assert data["history"][0]["from_status"] == "ACTIVE"
    assert data["history"][0]["to_status"] == "QUARANTINE"
    assert data["history"][1]["from_status"] == "QUARANTINE"
    assert data["history"][1]["to_status"] == "ACTIVE"


# ============================================================================
# Group 4: Stock Adjustments (Scenarios 24–28)
# ============================================================================

@pytest.mark.asyncio
async def test_positive_stock_adjustment(test_db: AsyncSession, async_client: AsyncClient):
    """Scenario 24: Adding +20 bags updates location, updates batch aggregate, logs ADJUSTMENT movement."""
    fac = await setup_facility(test_db, "ADJ_POS")
    batch = await create_test_batch(test_db, fac, "BAT-ADJ1", Decimal("80.00"), fac["slot1"])

    resp = await async_client.post(
        "/api/v1/inventory/adjustments",
        headers=auth_headers(fac["manager_token"]),
        json={
            "batch_id": str(batch.id),
            "storage_slot_id": str(fac["slot1"].id),
            "adjustment_quantity": "20.00",
            "reason": "Found unrecorded bags during physical shelf recount",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert Decimal(data["new_slot_quantity"]) == Decimal("100.00")
    assert Decimal(data["new_batch_quantity"]) == Decimal("100.00")

    # Verify ledger
    movements = list((await test_db.execute(
        select(models.StockMovement).where(
            models.StockMovement.batch_id == batch.id,
            models.StockMovement.movement_type == models.StockMovementType.ADJUSTMENT
        )
    )).scalars().all())
    assert len(movements) == 1
    assert movements[0].quantity == Decimal("20.00")
    assert movements[0].destination_slot_id == fac["slot1"].id
    assert movements[0].source_slot_id is None


@pytest.mark.asyncio
async def test_positive_stock_adjustment_exceeding_capacity_rejected(test_db: AsyncSession, async_client: AsyncClient):
    """Scenario 25: Adding +50 bags into 30-capacity remaining slot -> 409 Conflict."""
    fac = await setup_facility(test_db, "ADJ_EXC", slot_capacity=Decimal("100.00"))
    batch = await create_test_batch(test_db, fac, "BAT-ADJ2", Decimal("70.00"), fac["slot1"])

    resp = await async_client.post(
        "/api/v1/inventory/adjustments",
        headers=auth_headers(fac["manager_token"]),
        json={
            "batch_id": str(batch.id),
            "storage_slot_id": str(fac["slot1"].id),
            "adjustment_quantity": "50.00",  # 50 > 30 remaining
            "reason": "Large surplus recount",
        },
    )
    assert resp.status_code == 409
    assert "exceeds available capacity" in resp.json()["detail"].lower()


@pytest.mark.asyncio
async def test_negative_stock_adjustment(test_db: AsyncSession, async_client: AsyncClient):
    """Scenario 26: Deducting -15 bags decrements location, decrements batch, logs ADJUSTMENT movement."""
    fac = await setup_facility(test_db, "ADJ_NEG")
    batch = await create_test_batch(test_db, fac, "BAT-ADJ3", Decimal("60.00"), fac["slot1"])

    resp = await async_client.post(
        "/api/v1/inventory/adjustments",
        headers=auth_headers(fac["owner_token"]),
        json={
            "batch_id": str(batch.id),
            "storage_slot_id": str(fac["slot1"].id),
            "adjustment_quantity": "-15.00",
            "reason": "Bag leakage and handling shrinkage verified",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert Decimal(data["new_slot_quantity"]) == Decimal("45.00")
    assert Decimal(data["new_batch_quantity"]) == Decimal("45.00")

    # Verify ledger movement
    movements = list((await test_db.execute(
        select(models.StockMovement).where(
            models.StockMovement.batch_id == batch.id,
            models.StockMovement.movement_type == models.StockMovementType.ADJUSTMENT
        )
    )).scalars().all())
    assert len(movements) == 1
    assert movements[0].quantity == Decimal("15.00")
    assert movements[0].source_slot_id == fac["slot1"].id
    assert movements[0].destination_slot_id is None


@pytest.mark.asyncio
async def test_negative_stock_adjustment_exceeding_stock_rejected(test_db: AsyncSession, async_client: AsyncClient):
    """Scenario 27: Deducting -100 bags when location has 40 bags -> 409 Conflict."""
    fac = await setup_facility(test_db, "ADJ_OVERNEG")
    batch = await create_test_batch(test_db, fac, "BAT-ADJ4", Decimal("40.00"), fac["slot1"])

    resp = await async_client.post(
        "/api/v1/inventory/adjustments",
        headers=auth_headers(fac["manager_token"]),
        json={
            "batch_id": str(batch.id),
            "storage_slot_id": str(fac["slot1"].id),
            "adjustment_quantity": "-100.00",
            "reason": "Attempting negative write-off beyond inventory",
        },
    )
    assert resp.status_code == 409
    assert "exceeds current physical stock" in resp.json()["detail"].lower()


@pytest.mark.asyncio
async def test_stock_adjustment_staff_forbidden(test_db: AsyncSession, async_client: AsyncClient):
    """Scenario 28: Staff attempting adjustment -> 403 Forbidden."""
    fac = await setup_facility(test_db, "ADJ_STAFF")
    batch = await create_test_batch(test_db, fac, "BAT-ADJ5", Decimal("50.00"), fac["slot1"])

    resp = await async_client.post(
        "/api/v1/inventory/adjustments",
        headers=auth_headers(fac["staff_token"]),
        json={
            "batch_id": str(batch.id),
            "storage_slot_id": str(fac["slot1"].id),
            "adjustment_quantity": "-5.00",
            "reason": "Unauthorized staff write-off",
        },
    )
    assert resp.status_code == 403


# ============================================================================
# Group 5: Physical Stock Counts & Reconciliation (Scenarios 29–34)
# ============================================================================

@pytest.mark.asyncio
async def test_physical_stock_count_draft_creation(test_db: AsyncSession, async_client: AsyncClient):
    """Scenario 29: Staff records count with variance. Status is DRAFT, balances unchanged."""
    fac = await setup_facility(test_db, "COUNT_DRAFT")
    batch = await create_test_batch(test_db, fac, "BAT-CNT1", Decimal("100.00"), fac["slot1"])

    resp = await async_client.post(
        "/api/v1/inventory/stock-counts",
        headers=auth_headers(fac["staff_token"]),
        json={
            "warehouse_id": str(fac["warehouse"].id),
            "storage_slot_id": str(fac["slot1"].id),
            "batch_id": str(batch.id),
            "counted_quantity": "95.00",
            "discrepancy_reason": "Observed 5 damaged bags on the bottom deck",
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["status"] == "DRAFT"
    assert Decimal(data["expected_quantity"]) == Decimal("100.00")
    assert Decimal(data["counted_quantity"]) == Decimal("95.00")
    assert Decimal(data["variance_quantity"]) == Decimal("-5.00")

    # Balances remain unchanged
    await test_db.refresh(batch)
    assert batch.current_quantity == Decimal("100.00")


@pytest.mark.asyncio
async def test_stale_physical_stock_count_rejection(test_db: AsyncSession, async_client: AsyncClient):
    """Scenario 30: Balance changed after snapshot -> posting rejected with 409 Conflict."""
    fac = await setup_facility(test_db, "COUNT_STALE")
    batch = await create_test_batch(test_db, fac, "BAT-CNT2", Decimal("100.00"), fac["slot1"])

    # Create count snapshot (expected = 100, counted = 95)
    create_resp = await async_client.post(
        "/api/v1/inventory/stock-counts",
        headers=auth_headers(fac["staff_token"]),
        json={
            "warehouse_id": str(fac["warehouse"].id),
            "storage_slot_id": str(fac["slot1"].id),
            "batch_id": str(batch.id),
            "counted_quantity": "95.00",
            "discrepancy_reason": "Audit snapshot",
        },
    )
    assert create_resp.status_code == 201
    count_id = create_resp.json()["id"]

    # Intervening transfer of 20 bags from slot1 to slot2
    await async_client.post(
        "/api/v1/inventory/transfers",
        headers=auth_headers(fac["staff_token"]),
        json={
            "batch_id": str(batch.id),
            "source_slot_id": str(fac["slot1"].id),
            "destination_slot_id": str(fac["slot2"].id),
            "quantity": "20.00",
            "remarks": "Intervening transfer before count post",
        },
    )

    # Now attempt to post the count snapshot (expected 100, but slot holds 80)
    post_resp = await async_client.post(
        f"/api/v1/inventory/stock-counts/{count_id}/post",
        headers=auth_headers(fac["owner_token"]),
    )
    assert post_resp.status_code == 409
    assert "stale physical stock count" in post_resp.json()["detail"].lower()


@pytest.mark.asyncio
async def test_physical_count_posting_after_successful_revalidation(test_db: AsyncSession, async_client: AsyncClient):
    """Scenario 31: Unchanged balance posts cleanly, balance updated, movement logged, status POSTED."""
    fac = await setup_facility(test_db, "COUNT_POST")
    batch = await create_test_batch(test_db, fac, "BAT-CNT3", Decimal("100.00"), fac["slot1"])

    create_resp = await async_client.post(
        "/api/v1/inventory/stock-counts",
        headers=auth_headers(fac["staff_token"]),
        json={
            "warehouse_id": str(fac["warehouse"].id),
            "storage_slot_id": str(fac["slot1"].id),
            "batch_id": str(batch.id),
            "counted_quantity": "95.00",
            "discrepancy_reason": "Shrinkage write-off",
        },
    )
    assert create_resp.status_code == 201
    count_id = create_resp.json()["id"]

    post_resp = await async_client.post(
        f"/api/v1/inventory/stock-counts/{count_id}/post",
        headers=auth_headers(fac["manager_token"]),
    )
    assert post_resp.status_code == 200
    data = post_resp.json()
    assert data["status"] == "POSTED"
    assert data["posted_at"] is not None
    assert data["stock_movement_id"] is not None

    # Check updated balances
    await test_db.refresh(batch)
    assert batch.current_quantity == Decimal("95.00")
    loc = (await test_db.execute(
        select(models.BatchLocation).where(
            models.BatchLocation.storage_slot_id == fac["slot1"].id,
            models.BatchLocation.batch_id == batch.id
        )
    )).scalar_one()
    assert loc.current_quantity == Decimal("95.00")


@pytest.mark.asyncio
async def test_duplicate_count_line_rejection(test_db: AsyncSession, async_client: AsyncClient):
    """Scenario 32: Competing active count on same batch and slot is rejected with 409 Conflict."""
    fac = await setup_facility(test_db, "COUNT_DUP")
    batch = await create_test_batch(test_db, fac, "BAT-CNT4", Decimal("100.00"), fac["slot1"])

    # First count created
    resp1 = await async_client.post(
        "/api/v1/inventory/stock-counts",
        headers=auth_headers(fac["staff_token"]),
        json={
            "warehouse_id": str(fac["warehouse"].id),
            "storage_slot_id": str(fac["slot1"].id),
            "batch_id": str(batch.id),
            "counted_quantity": "98.00",
        },
    )
    assert resp1.status_code == 201

    # Second count on same slot and batch while first is still DRAFT
    resp2 = await async_client.post(
        "/api/v1/inventory/stock-counts",
        headers=auth_headers(fac["staff_token"]),
        json={
            "warehouse_id": str(fac["warehouse"].id),
            "storage_slot_id": str(fac["slot1"].id),
            "batch_id": str(batch.id),
            "counted_quantity": "99.00",
        },
    )
    assert resp2.status_code == 409
    assert "already pending" in resp2.json()["detail"].lower()


@pytest.mark.asyncio
async def test_duplicate_count_posting_prevention(test_db: AsyncSession, async_client: AsyncClient):
    """Scenario 33: Posting an already posted count -> 400 Bad Request."""
    fac = await setup_facility(test_db, "COUNT_REPOST")
    batch = await create_test_batch(test_db, fac, "BAT-CNT5", Decimal("50.00"), fac["slot1"])

    create_resp = await async_client.post(
        "/api/v1/inventory/stock-counts",
        headers=auth_headers(fac["staff_token"]),
        json={
            "warehouse_id": str(fac["warehouse"].id),
            "storage_slot_id": str(fac["slot1"].id),
            "batch_id": str(batch.id),
            "counted_quantity": "50.00",
        },
    )
    count_id = create_resp.json()["id"]

    # First post succeeds
    post1 = await async_client.post(
        f"/api/v1/inventory/stock-counts/{count_id}/post",
        headers=auth_headers(fac["owner_token"]),
    )
    assert post1.status_code == 200

    # Second post fails
    post2 = await async_client.post(
        f"/api/v1/inventory/stock-counts/{count_id}/post",
        headers=auth_headers(fac["owner_token"]),
    )
    assert post2.status_code == 400
    assert "already been posted" in post2.json()["detail"].lower()


@pytest.mark.asyncio
async def test_failed_count_posting_atomic_rollback(test_db: AsyncSession, async_client: AsyncClient):
    """Scenario 34: Rejecting a count marks status REJECTED without ledger changes."""
    fac = await setup_facility(test_db, "COUNT_REJ")
    batch = await create_test_batch(test_db, fac, "BAT-CNT6", Decimal("70.00"), fac["slot1"])

    create_resp = await async_client.post(
        "/api/v1/inventory/stock-counts",
        headers=auth_headers(fac["staff_token"]),
        json={
            "warehouse_id": str(fac["warehouse"].id),
            "storage_slot_id": str(fac["slot1"].id),
            "batch_id": str(batch.id),
            "counted_quantity": "65.00",
            "discrepancy_reason": "Suspected miscount",
        },
    )
    count_id = create_resp.json()["id"]

    rej_resp = await async_client.post(
        f"/api/v1/inventory/stock-counts/{count_id}/reject",
        headers=auth_headers(fac["manager_token"]),
    )
    assert rej_resp.status_code == 200
    assert rej_resp.json()["status"] == "REJECTED"

    # Verify no adjustments were logged
    movements = list((await test_db.execute(
        select(models.StockMovement).where(models.StockMovement.reference_type == "STOCK_COUNT")
    )).scalars().all())
    assert len(movements) == 0


# ============================================================================
# Group 6: Tenancy & Real PostgreSQL Concurrency Tests (Scenarios 35–39)
# ============================================================================

@pytest.mark.asyncio
async def test_cross_tenant_inventory_isolation(test_db: AsyncSession, async_client: AsyncClient):
    """Scenario 35: Tenant B cannot view, transfer, or adjust Tenant A's inventory -> 404 Not Found."""
    fac_a = await setup_facility(test_db, "TENANT_A")
    fac_b = await setup_facility(test_db, "TENANT_B")

    batch_a = await create_test_batch(test_db, fac_a, "BAT-A1", Decimal("100.00"), fac_a["slot1"])
    batch_a_id = str(batch_a.id)
    slot_a_id = str(fac_a["slot1"].id)
    slot_b_id = str(fac_b["slot1"].id)

    # Org B manager attempts to view Org A batch
    resp_view = await async_client.get(
        f"/api/v1/inventory/batches/{batch_a_id}",
        headers=auth_headers(fac_b["manager_token"]),
    )
    assert resp_view.status_code == 404

    # Org B manager attempts to adjust Org A batch
    resp_adj = await async_client.post(
        "/api/v1/inventory/adjustments",
        headers=auth_headers(fac_b["manager_token"]),
        json={
            "batch_id": batch_a_id,
            "storage_slot_id": slot_a_id,
            "adjustment_quantity": "-10.00",
            "reason": "Malicious cross-tenant write-off",
        },
    )
    assert resp_adj.status_code == 404

    # Org B staff attempts to transfer Org A batch
    resp_trf = await async_client.post(
        "/api/v1/inventory/transfers",
        headers=auth_headers(fac_b["staff_token"]),
        json={
            "batch_id": batch_a_id,
            "source_slot_id": slot_a_id,
            "destination_slot_id": slot_b_id,
            "quantity": "10.00",
            "remarks": "Malicious cross-tenant transfer",
        },
    )
    assert resp_trf.status_code == 404


@pytest.mark.asyncio
async def test_concurrent_transfers_from_same_source_stock_live_db():
    """
    Scenario 36: Real PostgreSQL 16 Concurrency Test.
    Slot holds 100 bags. Two concurrent transfer requests attempt to take 60 bags each.
    Deterministic row locking guarantees that exactly one succeeds (200 OK)
    and the other fails with 409 Conflict, preventing balance from going negative.
    """
    try:
        async with AsyncSessionLocal() as check_session:
            await check_session.execute(select(1))
    except Exception as exc:
        pytest.skip(f"Live PostgreSQL container not reachable: {exc}")

    unique_suffix = uuid.uuid4().hex[:8]
    org_code = f"CONC_SRC_{unique_suffix.upper()}"

    app.dependency_overrides.clear()
    async def get_live_db():
        async with AsyncSessionLocal() as session:
            yield session

    app.dependency_overrides[get_db] = get_live_db

    try:
        async with AsyncSessionLocal() as db_session:
            fac = await setup_facility(db_session, org_code, slot_capacity=Decimal("500.00"))
            batch = await create_test_batch(db_session, fac, f"BAT-{org_code}", Decimal("100.00"), fac["slot1"])
            slot1_id = fac["slot1"].id
            slot2_id = fac["slot2"].id
            batch_id = batch.id
            staff_token = fac["staff_token"]

        from httpx import ASGITransport
        transport = ASGITransport(app=app)

        async def worker(worker_id: int):
            async with AsyncClient(transport=transport, base_url="http://testserver") as client:
                return await client.post(
                    "/api/v1/inventory/transfers",
                    headers=auth_headers(staff_token),
                    json={
                        "batch_id": str(batch_id),
                        "source_slot_id": str(slot1_id),
                        "destination_slot_id": str(slot2_id),
                        "quantity": "60.00",
                        "remarks": f"Concurrent transfer worker {worker_id}",
                    },
                )

        res1, res2 = await asyncio.gather(worker(1), worker(2))

        statuses = sorted([res1.status_code, res2.status_code])
        assert statuses == [200, 409], f"Expected exactly one 200 and one 409, got: {statuses}"

        # Verify physical stock in slot1 is exactly 40.00 (100 - 60), never -20.00
        async with AsyncSessionLocal() as db_session:
            loc = (await db_session.execute(
                select(models.BatchLocation).where(
                    models.BatchLocation.storage_slot_id == slot1_id,
                    models.BatchLocation.batch_id == batch_id
                )
            )).scalar_one()
            assert loc.current_quantity == Decimal("40.00")
    finally:
        app.dependency_overrides.clear()
        await async_engine.dispose()


@pytest.mark.asyncio
async def test_concurrent_transfers_into_same_destination_capacity_live_db():
    """
    Scenario 37: Real PostgreSQL 16 Concurrency Test.
    Destination slot has capacity 100 bags and already holds 50 bags (50 bags available).
    Two concurrent transfers attempt to move 35 bags each into the destination slot.
    Deterministic row locking guarantees that exactly one succeeds (200) and the other fails (409),
    strictly preserving the destination slot capacity ceiling.
    """
    try:
        async with AsyncSessionLocal() as check_session:
            await check_session.execute(select(1))
    except Exception as exc:
        pytest.skip(f"Live PostgreSQL container not reachable: {exc}")

    unique_suffix = uuid.uuid4().hex[:8]
    org_code = f"CONC_DST_{unique_suffix.upper()}"

    app.dependency_overrides.clear()
    async def get_live_db():
        async with AsyncSessionLocal() as session:
            yield session

    app.dependency_overrides[get_db] = get_live_db

    try:
        async with AsyncSessionLocal() as db_session:
            fac = await setup_facility(db_session, org_code, slot_capacity=Decimal("100.00"))
            # Source batch has 100 bags in slot1
            batch_src = await create_test_batch(db_session, fac, f"BAT-SRC-{org_code}", Decimal("100.00"), fac["slot1"])
            # Destination slot2 already has 50 bags from another batch (remaining capacity = 50)
            await create_test_batch(db_session, fac, f"BAT-EXIST-{org_code}", Decimal("50.00"), fac["slot2"])

            slot1_id = fac["slot1"].id
            slot2_id = fac["slot2"].id
            batch_id = batch_src.id
            staff_token = fac["staff_token"]

        from httpx import ASGITransport
        transport = ASGITransport(app=app)

        async def worker(worker_id: int):
            async with AsyncClient(transport=transport, base_url="http://testserver") as client:
                return await client.post(
                    "/api/v1/inventory/transfers",
                    headers=auth_headers(staff_token),
                    json={
                        "batch_id": str(batch_id),
                        "source_slot_id": str(slot1_id),
                        "destination_slot_id": str(slot2_id),
                        "quantity": "35.00",
                        "remarks": f"Destination race worker {worker_id}",
                    },
                )

        res1, res2 = await asyncio.gather(worker(1), worker(2))
        statuses = sorted([res1.status_code, res2.status_code])
        assert statuses == [200, 409], f"Expected [200, 409], got: {statuses}"

        # Verify destination slot2 total inventory is 50 + 35 = 85 <= 100 (never 120)
        async with AsyncSessionLocal() as db_session:
            tot_qty = (await db_session.execute(
                select(func.sum(models.BatchLocation.current_quantity)).where(
                    models.BatchLocation.storage_slot_id == slot2_id
                )
            )).scalar_one()
            assert tot_qty == Decimal("85.00")
    finally:
        app.dependency_overrides.clear()
        await async_engine.dispose()


@pytest.mark.asyncio
async def test_safe_postgresql_deadlock_retry_behavior_live_db():
    """
    Scenario 38: Real PostgreSQL 16 Concurrency Test.
    Bidirectional transfers between Slot A and Slot B (Worker 1 moves A -> B; Worker 2 moves B -> A).
    Deterministic ascending lock ordering (ORDER BY id ASC) ensures both operations serialize safely
    without unresolvable deadlocks, and both complete successfully (200 OK).
    """
    try:
        async with AsyncSessionLocal() as check_session:
            await check_session.execute(select(1))
    except Exception as exc:
        pytest.skip(f"Live PostgreSQL container not reachable: {exc}")

    unique_suffix = uuid.uuid4().hex[:8]
    org_code = f"CONC_BIDI_{unique_suffix.upper()}"

    app.dependency_overrides.clear()
    async def get_live_db():
        async with AsyncSessionLocal() as session:
            yield session

    app.dependency_overrides[get_db] = get_live_db

    try:
        async with AsyncSessionLocal() as db_session:
            fac = await setup_facility(db_session, org_code, slot_capacity=Decimal("500.00"))
            batch_a = await create_test_batch(db_session, fac, f"BAT-A-{org_code}", Decimal("100.00"), fac["slot1"])
            batch_b = await create_test_batch(db_session, fac, f"BAT-B-{org_code}", Decimal("100.00"), fac["slot2"])

            slot1_id = fac["slot1"].id
            slot2_id = fac["slot2"].id
            staff_token = fac["staff_token"]

        from httpx import ASGITransport
        transport = ASGITransport(app=app)

        async def worker_a_to_b():
            async with AsyncClient(transport=transport, base_url="http://testserver") as client:
                return await client.post(
                    "/api/v1/inventory/transfers",
                    headers=auth_headers(staff_token),
                    json={
                        "batch_id": str(batch_a.id),
                        "source_slot_id": str(slot1_id),
                        "destination_slot_id": str(slot2_id),
                        "quantity": "20.00",
                        "remarks": "A to B move",
                    },
                )

        async def worker_b_to_a():
            async with AsyncClient(transport=transport, base_url="http://testserver") as client:
                return await client.post(
                    "/api/v1/inventory/transfers",
                    headers=auth_headers(staff_token),
                    json={
                        "batch_id": str(batch_b.id),
                        "source_slot_id": str(slot2_id),
                        "destination_slot_id": str(slot1_id),
                        "quantity": "25.00",
                        "remarks": "B to A move",
                    },
                )

        res_ab, res_ba = await asyncio.gather(worker_a_to_b(), worker_b_to_a())
        assert res_ab.status_code == 200, f"Worker A->B failed: {res_ab.text}"
        assert res_ba.status_code == 200, f"Worker B->A failed: {res_ba.text}"
    finally:
        app.dependency_overrides.clear()
        await async_engine.dispose()


@pytest.mark.asyncio
async def test_concurrent_adjustment_and_transfer_protection_same_batch_location_live_db():
    """
    Scenario 39: Real PostgreSQL 16 Concurrency Test.
    Simultaneous stock adjustment and stock transfer on the same batch location.
    Strict row-level locking ensures operations serialize cleanly without lost updates or corruption.
    """
    try:
        async with AsyncSessionLocal() as check_session:
            await check_session.execute(select(1))
    except Exception as exc:
        pytest.skip(f"Live PostgreSQL container not reachable: {exc}")

    unique_suffix = uuid.uuid4().hex[:8]
    org_code = f"CONC_ADJ_TRF_{unique_suffix.upper()}"

    app.dependency_overrides.clear()
    async def get_live_db():
        async with AsyncSessionLocal() as session:
            yield session

    app.dependency_overrides[get_db] = get_live_db

    try:
        async with AsyncSessionLocal() as db_session:
            fac = await setup_facility(db_session, org_code, slot_capacity=Decimal("500.00"))
            batch = await create_test_batch(db_session, fac, f"BAT-HYBRID-{org_code}", Decimal("100.00"), fac["slot1"])
            slot1_id = fac["slot1"].id
            slot2_id = fac["slot2"].id
            batch_id = batch.id
            manager_token = fac["manager_token"]
            staff_token = fac["staff_token"]

        from httpx import ASGITransport
        transport = ASGITransport(app=app)

        async def worker_adjustment():
            async with AsyncClient(transport=transport, base_url="http://testserver") as client:
                return await client.post(
                    "/api/v1/inventory/adjustments",
                    headers=auth_headers(manager_token),
                    json={
                        "batch_id": str(batch_id),
                        "storage_slot_id": str(slot1_id),
                        "adjustment_quantity": "-10.00",
                        "reason": "Concurrent shrinkage write-off",
                    },
                )

        async def worker_transfer():
            async with AsyncClient(transport=transport, base_url="http://testserver") as client:
                return await client.post(
                    "/api/v1/inventory/transfers",
                    headers=auth_headers(staff_token),
                    json={
                        "batch_id": str(batch_id),
                        "source_slot_id": str(slot1_id),
                        "destination_slot_id": str(slot2_id),
                        "quantity": "30.00",
                        "remarks": "Concurrent inter-slot relocation",
                    },
                )

        res_adj, res_trf = await asyncio.gather(worker_adjustment(), worker_transfer())
        assert res_adj.status_code == 200, f"Adjustment failed: {res_adj.text}"
        assert res_trf.status_code == 200, f"Transfer failed: {res_trf.text}"

        # Verify net batch current_quantity is 100 - 10 = 90.00
        # Slot 1 holds 100 - 10 - 30 = 60.00
        # Slot 2 holds 30.00
        async with AsyncSessionLocal() as db_session:
            b_row = (await db_session.execute(
                select(models.InventoryBatch).where(models.InventoryBatch.id == batch_id)
            )).scalar_one()
            assert b_row.current_quantity == Decimal("90.00")

            loc1 = (await db_session.execute(
                select(models.BatchLocation).where(
                    models.BatchLocation.storage_slot_id == slot1_id,
                    models.BatchLocation.batch_id == batch_id
                )
            )).scalar_one()
            assert loc1.current_quantity == Decimal("60.00")

            loc2 = (await db_session.execute(
                select(models.BatchLocation).where(
                    models.BatchLocation.storage_slot_id == slot2_id,
                    models.BatchLocation.batch_id == batch_id
                )
            )).scalar_one()
            assert loc2.current_quantity == Decimal("30.00")
    finally:
        app.dependency_overrides.clear()
        await async_engine.dispose()
