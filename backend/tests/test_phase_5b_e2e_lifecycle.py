"""
Phase 5B.6: End-to-End Warehouse Operations Verification
Verifies the complete 12-step operational lifecycle:
1. Booking creation & confirmation
2. GRN goods receipt intake
3. Stock creation verification
4. Physical putaway and BatchLocation balance consistency
5. Inter-slot stock transfer (Slot 1 -> Slot 2)
6. Source/destination balance and immutable movement ledger verification
7. Physical stock count recording (variance snapshot)
8. Manager review, approval, and atomic reconciliation posting
9. Temperature monitoring location setup & normal reading
10. High-temperature excursion reading & open alert triggering
11. Alert staff acknowledgment and manager resolution audit trail
12. Dashboard summary live verification (KPIs, capacity, throughput, queues, feed)
"""
import pytest
import uuid
from decimal import Decimal
from datetime import datetime, timezone, timedelta, date
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import security
from app import models
from app.models.enums import (
    CapacityUnit,
    SlotStatus,
    BookingStatus,
    StockMovementType,
    BatchStatus,
    PhysicalCountStatus,
    TemperatureCondition,
    TemperatureAlertStatus,
)
from app.services.inventory_service import assert_batch_balance_invariant


async def setup_e2e_facility(db: AsyncSession, prefix: str):
    """Provisions an isolated multi-role facility for end-to-end verification."""
    org = models.Organization(
        name=f"E2E Cold Hub {prefix}",
        code=f"E2E-{prefix}",
    )
    db.add(org)
    await db.flush()

    owner = models.User(
        organization_id=org.id,
        email=f"owner_{prefix.lower()}@coldchain.test",
        password_hash=security.hash_password("Password123!"),
        full_name=f"Facility Owner {prefix}",
        role=models.UserRole.OWNER,
        is_active=True,
    )
    manager = models.User(
        organization_id=org.id,
        email=f"mgr_{prefix.lower()}@coldchain.test",
        password_hash=security.hash_password("Password123!"),
        full_name=f"Warehouse Manager {prefix}",
        role=models.UserRole.WAREHOUSE_MANAGER,
        is_active=True,
    )
    staff = models.User(
        organization_id=org.id,
        email=f"staff_{prefix.lower()}@coldchain.test",
        password_hash=security.hash_password("Password123!"),
        full_name=f"Floor Staff {prefix}",
        role=models.UserRole.STAFF,
        is_active=True,
    )
    customer = models.Customer(
        organization_id=org.id,
        name=f"Fresh Agri Producer {prefix}",
        code=f"CUST-{prefix}",
        customer_type=models.CustomerType.FARMER,
        phone="9876543210",
        is_active=True,
        status=models.CustomerStatus.ACTIVE,
    )
    db.add_all([owner, manager, staff, customer])
    await db.flush()

    warehouse = models.Warehouse(
        organization_id=org.id,
        name=f"Nashik Cold Center {prefix}",
        code=f"WH-{prefix}",
        address="MIDC Ambad, Nashik, Maharashtra",
        is_active=True,
    )
    db.add(warehouse)
    await db.flush()

    chamber = models.Chamber(
        organization_id=org.id,
        warehouse_id=warehouse.id,
        name="Chamber Alpha",
        code=f"CH-01-{prefix}",
        capacity=Decimal("1000.00"),
        capacity_unit=CapacityUnit.BAGS,
        status="ACTIVE",
    )
    db.add(chamber)
    await db.flush()

    floor = models.Floor(
        organization_id=org.id,
        chamber_id=chamber.id,
        name="Ground Floor",
        floor_number=1,
        capacity=Decimal("1000.00"),
        capacity_unit=CapacityUnit.BAGS,
    )
    db.add(floor)
    await db.flush()

    # Slot 1: Capacity 200 BAGS
    slot1 = models.StorageSlot(
        organization_id=org.id,
        floor_id=floor.id,
        code=f"SLOT-A1-{prefix}",
        name="Rack A Slot 1",
        capacity=Decimal("200.00"),
        capacity_unit=CapacityUnit.BAGS,
        status=SlotStatus.AVAILABLE,
    )
    # Slot 2: Capacity 200 BAGS
    slot2 = models.StorageSlot(
        organization_id=org.id,
        floor_id=floor.id,
        code=f"SLOT-A2-{prefix}",
        name="Rack A Slot 2",
        capacity=Decimal("200.00"),
        capacity_unit=CapacityUnit.BAGS,
        status=SlotStatus.AVAILABLE,
    )
    db.add_all([slot1, slot2])
    await db.commit()

    owner_token = security.create_access_token(
        user_id=owner.id,
        organization_id=org.id,
        role=owner.role.value,
    )
    manager_token = security.create_access_token(
        user_id=manager.id,
        organization_id=org.id,
        role=manager.role.value,
    )
    staff_token = security.create_access_token(
        user_id=staff.id,
        organization_id=org.id,
        role=staff.role.value,
    )

    return {
        "org": org,
        "owner": owner,
        "manager": manager,
        "staff": staff,
        "customer": customer,
        "warehouse": warehouse,
        "chamber": chamber,
        "floor": floor,
        "slot1": slot1,
        "slot2": slot2,
        "owner_token": owner_token,
        "manager_token": manager_token,
        "staff_token": staff_token,
    }


def auth(token: str):
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_end_to_end_warehouse_operations_lifecycle(
    test_db: AsyncSession,
    async_client: AsyncClient,
):
    """
    Executes and validates the full 12-step operational warehouse lifecycle.
    """
    prefix = uuid.uuid4().hex[:6].upper()
    fac = await setup_e2e_facility(test_db, prefix)

    # -------------------------------------------------------------------------
    # STEP 1: Create an eligible confirmed booking with slot allocation
    # -------------------------------------------------------------------------
    booking = models.Booking(
        organization_id=fac["org"].id,
        customer_id=fac["customer"].id,
        warehouse_id=fac["warehouse"].id,
        booking_number=f"BK-E2E-{prefix}",
        commodity="Potatoes",
        variety="Kufri Jyoti",
        requested_quantity=Decimal("100.00"),
        received_quantity=Decimal("0.00"),
        capacity_unit=CapacityUnit.BAGS,
        status=BookingStatus.CONFIRMED,
        expected_arrival_date=date.today() + timedelta(days=1),
        expires_at=datetime.now(timezone.utc) + timedelta(days=3),
        created_by_user_id=fac["manager"].id,
    )
    test_db.add(booking)
    await test_db.flush()

    alloc = models.BookingAllocation(
        organization_id=fac["org"].id,
        booking_id=booking.id,
        storage_slot_id=fac["slot1"].id,
        reserved_quantity=Decimal("100.00"),
        received_quantity=Decimal("0.00"),
        capacity_unit=CapacityUnit.BAGS,
    )
    test_db.add(alloc)
    await test_db.commit()

    # Verify booking exists and is confirmed
    assert booking.status == BookingStatus.CONFIRMED

    # -------------------------------------------------------------------------
    # STEP 2: Receive goods through Goods Receipt Note (GRN) & approve it
    # -------------------------------------------------------------------------
    grn_payload = {
        "customer_id": str(fac["customer"].id),
        "warehouse_id": str(fac["warehouse"].id),
        "booking_id": str(booking.id),
        "vehicle_number": "MH-15-EG-8822",
        "driver_name": "Rajesh Shinde",
        "weighbridge_slip_number": f"WB-{prefix}",
        "gross_weight": 9500.00,
        "tare_weight": 4500.00,
        "weight_unit": "KG",
        "notes": "Premium grade Jyoti potatoes, verified cold temperature.",
        "lines": [
            {
                "commodity": "Potatoes",
                "variety": "Kufri Jyoti",
                "grade": "Grade A",
                "quantity": 100.00,
                "unit": "BAGS",
                "storage_slot_id": str(fac["slot1"].id),
            }
        ],
    }
    grn_create_resp = await async_client.post(
        "/api/v1/goods-receipts",
        headers=auth(fac["staff_token"]),
        json=grn_payload,
    )
    assert grn_create_resp.status_code == 201, grn_create_resp.text
    grn_data = grn_create_resp.json()
    grn_id = grn_data["id"]
    assert grn_data["status"] == "DRAFT"

    # Manager approves the GRN
    grn_app_resp = await async_client.post(
        f"/api/v1/goods-receipts/{grn_id}/approve",
        headers=auth(fac["manager_token"]),
    )
    assert grn_app_resp.status_code == 200, grn_app_resp.text
    grn_approved_data = grn_app_resp.json()
    assert grn_approved_data["status"] == "APPROVED"

    # -------------------------------------------------------------------------
    # STEP 3 & 4: Confirm approved receipt created stock & verify BatchLocation
    # -------------------------------------------------------------------------
    # Retrieve created batch
    batch_query = select(models.InventoryBatch).where(
        models.InventoryBatch.organization_id == fac["org"].id,
        models.InventoryBatch.goods_receipt_id == uuid.UUID(grn_id),
    )
    batch = (await test_db.execute(batch_query)).scalar_one_or_none()
    assert batch is not None
    assert batch.current_quantity == Decimal("100.00")
    assert batch.unit == CapacityUnit.BAGS
    assert batch.status == BatchStatus.ACTIVE

    # Verify BatchLocation
    loc_query = select(models.BatchLocation).where(
        models.BatchLocation.organization_id == fac["org"].id,
        models.BatchLocation.batch_id == batch.id,
        models.BatchLocation.storage_slot_id == fac["slot1"].id,
    )
    loc = (await test_db.execute(loc_query)).scalar_one_or_none()
    assert loc is not None
    assert loc.current_quantity == Decimal("100.00")

    # Invariant assertion
    await assert_batch_balance_invariant(test_db, fac["org"].id, batch.id)

    # -------------------------------------------------------------------------
    # STEP 5: Transfer stock between compatible slots (30 BAGS Slot 1 -> Slot 2)
    # -------------------------------------------------------------------------
    transfer_payload = {
        "batch_id": str(batch.id),
        "source_slot_id": str(fac["slot1"].id),
        "destination_slot_id": str(fac["slot2"].id),
        "quantity": "30.00",
        "remarks": "Reslotting to optimize chamber air circulation",
    }
    transfer_resp = await async_client.post(
        "/api/v1/inventory/transfers",
        headers=auth(fac["staff_token"]),
        json=transfer_payload,
    )
    assert transfer_resp.status_code == 200, transfer_resp.text
    transfer_data = transfer_resp.json()
    assert Decimal(transfer_data["quantity"]) == Decimal("30.00")

    # -------------------------------------------------------------------------
    # STEP 6: Verify source & destination quantities and immutable movement log
    # -------------------------------------------------------------------------
    await test_db.refresh(loc)
    assert loc.current_quantity == Decimal("70.00")

    loc2_query = select(models.BatchLocation).where(
        models.BatchLocation.organization_id == fac["org"].id,
        models.BatchLocation.batch_id == batch.id,
        models.BatchLocation.storage_slot_id == fac["slot2"].id,
    )
    loc2 = (await test_db.execute(loc2_query)).scalar_one_or_none()
    assert loc2 is not None
    assert loc2.current_quantity == Decimal("30.00")

    # Verify StockMovement ledger entries (INWARD + TRANSFER)
    movements_query = select(models.StockMovement).where(
        models.StockMovement.organization_id == fac["org"].id,
        models.StockMovement.batch_id == batch.id,
    ).order_by(models.StockMovement.created_at.asc())
    movements = (await test_db.execute(movements_query)).scalars().all()
    assert len(movements) == 2
    assert movements[0].movement_type == StockMovementType.INWARD
    assert movements[0].quantity == Decimal("100.00")
    assert movements[1].movement_type == StockMovementType.TRANSFER
    assert movements[1].quantity == Decimal("30.00")
    assert movements[1].source_slot_id == fac["slot1"].id
    assert movements[1].destination_slot_id == fac["slot2"].id

    # -------------------------------------------------------------------------
    # STEP 7: Record a physical stock count audit (observed 68 BAGS in Slot 1)
    # -------------------------------------------------------------------------
    count_payload = {
        "warehouse_id": str(fac["warehouse"].id),
        "storage_slot_id": str(fac["slot1"].id),
        "batch_id": str(batch.id),
        "counted_quantity": "68.00",
        "discrepancy_reason": "Observed 2 torn bags during daily inspection",
    }
    count_resp = await async_client.post(
        "/api/v1/inventory/stock-counts",
        headers=auth(fac["staff_token"]),
        json=count_payload,
    )
    assert count_resp.status_code == 201, count_resp.text
    count_data = count_resp.json()
    count_id = count_data["id"]
    assert count_data["status"] == "DRAFT"
    assert Decimal(count_data["expected_quantity"]) == Decimal("70.00")
    assert Decimal(count_data["counted_quantity"]) == Decimal("68.00")
    assert Decimal(count_data["variance_quantity"]) == Decimal("-2.00")

    # -------------------------------------------------------------------------
    # STEP 8: Manager review, approval, and atomic reconciliation posting
    # -------------------------------------------------------------------------
    post_count_resp = await async_client.post(
        f"/api/v1/inventory/stock-counts/{count_id}/post",
        headers=auth(fac["manager_token"]),
    )
    assert post_count_resp.status_code == 200, post_count_resp.text
    post_count_data = post_count_resp.json()
    assert post_count_data["status"] == "POSTED"

    # Verify updated balances
    await test_db.refresh(loc)
    assert loc.current_quantity == Decimal("68.00")
    await test_db.refresh(batch)
    assert batch.current_quantity == Decimal("98.00")  # 68 in slot1 + 30 in slot2

    # Invariant assertion
    await assert_batch_balance_invariant(test_db, fac["org"].id, batch.id)

    # -------------------------------------------------------------------------
    # STEP 9: Temperature monitoring setup & normal reading
    # -------------------------------------------------------------------------
    loc_payload = {
        "warehouse_id": str(fac["warehouse"].id),
        "chamber_id": str(fac["chamber"].id),
        "name": "Chamber Alpha Main Sensor",
        "code": f"TEMP-CH1-{prefix}",
        "min_temperature": 2.00,
        "max_temperature": 8.00,
        "unit": "CELSIUS",
        "description": "Primary temperature probe for potato storage",
    }
    temp_loc_resp = await async_client.post(
        "/api/v1/temperature/locations",
        headers=auth(fac["manager_token"]),
        json=loc_payload,
    )
    assert temp_loc_resp.status_code == 201, temp_loc_resp.text
    temp_loc = temp_loc_resp.json()
    temp_loc_id = temp_loc["id"]

    # Record normal reading 4.5°C
    reading_normal_resp = await async_client.post(
        "/api/v1/temperature/readings",
        headers=auth(fac["staff_token"]),
        json={
            "monitoring_location_id": temp_loc_id,
            "temperature": 4.50,
            "remarks": "Routine mid-day thermometer reading",
        },
    )
    assert reading_normal_resp.status_code == 201, reading_normal_resp.text
    assert reading_normal_resp.json()["condition"] == "NORMAL"

    # -------------------------------------------------------------------------
    # STEP 10: Trigger out-of-range alert (11.5°C breach)
    # -------------------------------------------------------------------------
    reading_high_resp = await async_client.post(
        "/api/v1/temperature/readings",
        headers=auth(fac["staff_token"]),
        json={
            "monitoring_location_id": temp_loc_id,
            "temperature": 11.50,
            "remarks": "Temperature spike observed on analog gauge",
        },
    )
    assert reading_high_resp.status_code == 201
    assert reading_high_resp.json()["condition"] == "ABOVE_MAXIMUM"

    # Verify OPEN alert
    alerts_resp = await async_client.get(
        f"/api/v1/temperature/alerts?monitoring_location_id={temp_loc_id}&status=OPEN",
        headers=auth(fac["staff_token"]),
    )
    assert alerts_resp.status_code == 200
    alerts_data = alerts_resp.json()
    assert alerts_data["total"] == 1
    alert_id = alerts_data["items"][0]["id"]
    assert alerts_data["items"][0]["status"] == "OPEN"

    # -------------------------------------------------------------------------
    # STEP 11: Alert staff acknowledgment and manager resolution
    # -------------------------------------------------------------------------
    # Staff acknowledges alert
    ack_resp = await async_client.post(
        f"/api/v1/temperature/alerts/{alert_id}/acknowledge",
        headers=auth(fac["staff_token"]),
    )
    assert ack_resp.status_code == 200
    assert ack_resp.json()["status"] == "ACKNOWLEDGED"

    # Manager resolves alert with corrective action note
    resolve_resp = await async_client.post(
        f"/api/v1/temperature/alerts/{alert_id}/resolve",
        headers=auth(fac["manager_token"]),
        json={
            "resolution_notes": "Defrost cycle completed and compressor restarted; chamber back at 4.2°C",
        },
    )
    assert resolve_resp.status_code == 200
    resolved_data = resolve_resp.json()
    assert resolved_data["status"] == "RESOLVED"
    assert resolved_data["resolution_notes"] == "Defrost cycle completed and compressor restarted; chamber back at 4.2°C"
    assert resolved_data["resolved_at"] is not None

    # -------------------------------------------------------------------------
    # STEP 12: Dashboard live verification
    # -------------------------------------------------------------------------
    dash_resp = await async_client.get(
        "/api/v1/dashboard/summary",
        headers=auth(fac["owner_token"]),
    )
    assert dash_resp.status_code == 200, dash_resp.text
    dash = dash_resp.json()

    # Slot operational statuses
    assert dash["slot_statuses"]["total_slots"] == 2
    assert dash["slot_statuses"]["available_slots"] == 2

    # Capacity accounting by unit (BAGS)
    bags_cap = next(c for c in dash["capacity"] if c["unit"] == "BAGS")
    assert Decimal(bags_cap["nominal_capacity"]) == Decimal("400.00")  # 2 slots * 200
    assert Decimal(bags_cap["physical_stock"]) == Decimal("98.00")    # 68 + 30
    assert Decimal(bags_cap["active_reservations"]) == Decimal("100.00") # Active booking allocation
    assert Decimal(bags_cap["available_capacity"]) == Decimal("202.00") # 400 - 98 - 100

    # Inward throughput today
    assert dash["throughput_today"]["inward"]["count"] == 1
    assert Decimal(dash["throughput_today"]["inward"]["total_weight_kg"]) == Decimal("5000.00") # 9500 gross - 4500 tare

    # Operational queues
    # Open alerts: 0 (resolved)
    assert dash["operational_queues"]["open_temperature_alerts_count"] == 0
    assert dash["operational_queues"]["acknowledged_temperature_alerts_count"] == 0
    # Pending stock counts: 0 (posted)
    assert dash["operational_queues"]["pending_stock_counts_count"] == 0

    # Recent movements feed: contains INWARD, TRANSFER, and ADJUSTMENT
    recent_types = [m["movement_type"] for m in dash["recent_movements"]]
    assert "INWARD" in recent_types
    assert "TRANSFER" in recent_types
    assert "ADJUSTMENT" in recent_types
    assert len(dash["recent_movements"]) >= 3
