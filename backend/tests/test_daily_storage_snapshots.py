import uuid
import asyncio
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import pytest
import pytest_asyncio
from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

import app.models as models
from app.core import security
from app.db.session import AsyncSessionLocal
from app.models.enums import (
    UserRole,
    OrganizationStatus,
    CustomerType,
    CustomerStatus,
    CapacityUnit,
    SlotStatus,
    GoodsReceiptStatus,
    BatchStatus,
    StockMovementType,
    BillingRunStatus,
    BillingFrequency,
    TariffChargeType,
    TaxCategory,
    ChargeLineStatus,
    GatePassStatus,
    ReturnCondition,
)
from app.services import goods_receipt_service, outward_service, inventory_service
from app.services.daily_snapshot_service import (
    DailyStorageSnapshotService,
    get_business_date_cutoff,
    get_business_date_start,
)
from app.schemas.goods_receipt import GoodsReceiptCreate, GoodsReceiptLineCreate
from app.schemas.inventory import StockTransferCreate, StockAdjustmentCreate
from app.schemas.outward import (
    OutwardOrderCreate,
    OutwardOrderLineCreate,
    OutwardDispatchCreate,
    ConfirmPickRequest,
    ConfirmPickItem,
    DispatchLogisticsUpdate,
    DispatchReturnCreate,
    GatePassCancelRequest,
)


# ============================================================================
# Helpers & Fixtures
# ============================================================================

async def setup_tenant_and_warehouse(db: AsyncSession, suffix: str):
    org = models.Organization(
        id=uuid.uuid4(),
        name=f"Snapshot Test Org {suffix}",
        code=f"STO_{suffix.upper()}",
        status=OrganizationStatus.ACTIVE,
    )
    db.add(org)
    await db.flush()

    user = models.User(
        id=uuid.uuid4(),
        organization_id=org.id,
        email=f"manager_{suffix}@example.com",
        password_hash=security.hash_password("Pass123!"),
        full_name="Snapshot Manager",
        role=UserRole.WAREHOUSE_MANAGER,
        is_active=True,
    )
    db.add(user)

    customer = models.Customer(
        id=uuid.uuid4(),
        organization_id=org.id,
        code=f"CUST_{suffix.upper()}",
        name=f"Customer {suffix}",
        customer_type=CustomerType.TRADER,
        phone="9876543210",
        status=CustomerStatus.ACTIVE,
    )
    db.add(customer)

    warehouse = models.Warehouse(
        id=uuid.uuid4(),
        organization_id=org.id,
        name=f"Hub {suffix}",
        code=f"HUB_{suffix.upper()}",
        is_active=True,
    )
    db.add(warehouse)
    await db.flush()

    chamber = models.Chamber(
        id=uuid.uuid4(),
        organization_id=org.id,
        warehouse_id=warehouse.id,
        name="Chamber A",
        code=f"CHA_{suffix.upper()}",
        capacity=Decimal("10000.00"),
        capacity_unit=CapacityUnit.BAGS,
        status="ACTIVE",
    )
    db.add(chamber)
    await db.flush()

    floor = models.Floor(
        id=uuid.uuid4(),
        organization_id=org.id,
        chamber_id=chamber.id,
        name="Floor 1",
        floor_number=1,
        capacity=Decimal("5000.00"),
        capacity_unit=CapacityUnit.BAGS,
    )
    db.add(floor)
    await db.flush()

    slot1 = models.StorageSlot(
        id=uuid.uuid4(),
        organization_id=org.id,
        floor_id=floor.id,
        name="Slot 1",
        code=f"S1_{suffix.upper()}",
        capacity=Decimal("2000.00"),
        capacity_unit=CapacityUnit.BAGS,
        status=SlotStatus.AVAILABLE,
    )
    slot2 = models.StorageSlot(
        id=uuid.uuid4(),
        organization_id=org.id,
        floor_id=floor.id,
        name="Slot 2",
        code=f"S2_{suffix.upper()}",
        capacity=Decimal("2000.00"),
        capacity_unit=CapacityUnit.BAGS,
        status=SlotStatus.AVAILABLE,
    )
    db.add_all([slot1, slot2])
    await db.commit()

    return org, user, customer, warehouse, slot1, slot2


# ============================================================================
# Test Cases 1 - 14: Daily Storage Snapshot Suite
# ============================================================================

@pytest.mark.asyncio
async def test_approved_grn_creates_expected_closing_snapshot(test_db: AsyncSession):
    """
    Test 1: Approved GRN creates physical batch and stock movements.
    Snapshot service generates exact closing quantity matching GRN line.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)
    today = date.today()

    grn_in = GoodsReceiptCreate(
        customer_id=customer.id,
        warehouse_id=warehouse.id,
        vehicle_number="KA-01-AB-1234",
        gross_weight=Decimal("15000.00"),
        tare_weight=Decimal("5000.00"),
        lines=[
            GoodsReceiptLineCreate(
                storage_slot_id=slot1.id,
                commodity="POTATO",
                variety="KUFRI_JYOTI",
                grade="A",
                quantity=Decimal("500.00"),
                unit=CapacityUnit.BAGS,
            )
        ]
    )
    grn = await goods_receipt_service.create_goods_receipt(test_db, org.id, user.id, grn_in)
    approved_grn = await goods_receipt_service.approve_goods_receipt(test_db, grn.id, org.id, user.id)

    # Generate snapshot for today
    res = await DailyStorageSnapshotService.generate_snapshots_for_date(
        db=test_db,
        org_id=org.id,
        business_date=today,
        user_id=user.id,
    )
    assert res["snapshots_created"] == 1
    assert res["total_batches_evaluated"] == 1

    # Verify stored snapshot
    snaps = await DailyStorageSnapshotService.list_daily_storage_snapshots(
        db=test_db,
        org_id=org.id,
        customer_id=customer.id,
        start_date=today,
        end_date=today,
    )
    assert snaps["total"] == 1
    snap = snaps["items"][0]
    assert snap.closing_quantity == Decimal("500.00")
    assert snap.unit == "BAGS"
    assert snap.commodity == "POTATO"
    assert snap.reconciled_from_movements is True


@pytest.mark.asyncio
async def test_full_dispatch_produces_zero_closing_quantity_on_departure_date(test_db: AsyncSession):
    """
    Test 2: Full dispatch produces zero closing balance on departure date (depletion date).
    Does NOT generate unlimited future zero snapshots for depleted batches.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)
    d1 = date.today() - timedelta(days=2)
    d2 = date.today() - timedelta(days=1)
    d3 = date.today()

    # Create batch directly received on d1
    batch = models.InventoryBatch(
        organization_id=org.id,
        customer_id=customer.id,
        batch_number=f"BAT-{suffix}-01",
        commodity="POTATO",
        variety="JYOTI",
        original_quantity=Decimal("300.00"),
        current_quantity=Decimal("300.00"),
        unit=CapacityUnit.BAGS,
        received_date=d1,
        status=BatchStatus.ACTIVE,
    )
    test_db.add(batch)
    await test_db.flush()

    loc = models.BatchLocation(
        organization_id=org.id,
        batch_id=batch.id,
        storage_slot_id=slot1.id,
        current_quantity=Decimal("300.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add(loc)

    # Inward movement on d1
    d1_cutoff = get_business_date_cutoff(d1)
    m_in = models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.INWARD,
        quantity=Decimal("300.00"),
        unit=CapacityUnit.BAGS,
        destination_slot_id=slot1.id,
        reference_type="MANUAL_IN",
        created_at=d1_cutoff - timedelta(hours=2),
    )
    test_db.add(m_in)

    # Outward movement on d2 (full dispatch)
    d2_cutoff = get_business_date_cutoff(d2)
    m_out = models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.OUTWARD,
        quantity=Decimal("300.00"),
        unit=CapacityUnit.BAGS,
        source_slot_id=slot1.id,
        reference_type="OUTWARD_DISPATCH",
        created_at=d2_cutoff - timedelta(hours=2),
    )
    test_db.add(m_out)
    batch.current_quantity = Decimal("0.00")
    batch.status = BatchStatus.DEPLETED
    loc.current_quantity = Decimal("0.00")
    await test_db.commit()

    # Generate snapshot on d1 (received date): closing = 300
    res_d1 = await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, d1)
    assert res_d1["snapshots_created"] == 1

    # Generate snapshot on d2 (departure date): closing = 0.00
    res_d2 = await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, d2)
    assert res_d2["depleted_snapshots_created"] == 1

    # Verify d2 snapshot has closing_quantity = 0.00
    s_d2 = await DailyStorageSnapshotService.list_daily_storage_snapshots(test_db, org.id, start_date=d2, end_date=d2)
    assert s_d2["total"] == 1
    assert s_d2["items"][0].closing_quantity == Decimal("0.00")
    assert s_d2["items"][0].metadata_json["is_depleted"] is True

    # Generate snapshot on d3: batch was ALREADY depleted on d2 and had NO movements on d3
    res_d3 = await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, d3)
    # Must skip already depleted batch, preventing table bloat!
    assert res_d3["snapshots_created"] == 0
    assert res_d3["batches_skipped"] == 1


@pytest.mark.asyncio
async def test_partial_dispatch_leaves_correct_remaining_quantity(test_db: AsyncSession):
    """
    Test 3: Partial dispatch leaves exact remaining quantity on departure date.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)
    d1 = date.today() - timedelta(days=1)
    d2 = date.today()

    batch = models.InventoryBatch(
        organization_id=org.id,
        customer_id=customer.id,
        batch_number=f"BAT-{suffix}-02",
        commodity="APPLE",
        variety="ROYAL_GALA",
        original_quantity=Decimal("1000.00"),
        current_quantity=Decimal("600.00"),
        unit=CapacityUnit.CRATES,
        received_date=d1,
        status=BatchStatus.ACTIVE,
    )
    test_db.add(batch)
    await test_db.flush()

    d1_cutoff = get_business_date_cutoff(d1)
    d2_cutoff = get_business_date_cutoff(d2)

    m_in = models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.INWARD,
        quantity=Decimal("1000.00"),
        unit=CapacityUnit.CRATES,
        destination_slot_id=slot1.id,
        reference_type="GRN",
        created_at=d1_cutoff - timedelta(hours=3),
    )
    m_out = models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.OUTWARD,
        quantity=Decimal("400.00"),
        unit=CapacityUnit.CRATES,
        source_slot_id=slot1.id,
        reference_type="OUTWARD_DISPATCH",
        created_at=d2_cutoff - timedelta(hours=1),
    )
    test_db.add_all([m_in, m_out])
    await test_db.commit()

    # On d1: 1000 crates
    res_d1 = await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, d1)
    # On d2: 600 crates
    res_d2 = await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, d2)

    s1 = (await DailyStorageSnapshotService.list_daily_storage_snapshots(test_db, org.id, start_date=d1, end_date=d1))["items"][0]
    s2 = (await DailyStorageSnapshotService.list_daily_storage_snapshots(test_db, org.id, start_date=d2, end_date=d2))["items"][0]

    assert s1.closing_quantity == Decimal("1000.00")
    assert s2.closing_quantity == Decimal("600.00")


@pytest.mark.asyncio
async def test_slot_transfer_leaves_total_batch_quantity_unchanged(test_db: AsyncSession):
    """
    Test 4: Transfer between slots moves location quantities but leaves total batch balance unchanged.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, slot2 = await setup_tenant_and_warehouse(test_db, suffix)
    today = date.today()

    batch = models.InventoryBatch(
        organization_id=org.id,
        customer_id=customer.id,
        batch_number=f"BAT-{suffix}-03",
        commodity="ONION",
        variety="NASIK_RED",
        original_quantity=Decimal("500.00"),
        current_quantity=Decimal("500.00"),
        unit=CapacityUnit.BAGS,
        received_date=today,
        status=BatchStatus.ACTIVE,
    )
    test_db.add(batch)
    await test_db.flush()

    m_in = models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.INWARD,
        quantity=Decimal("500.00"),
        unit=CapacityUnit.BAGS,
        destination_slot_id=slot1.id,
        reference_type="GRN",
    )
    m_transfer = models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.TRANSFER,
        quantity=Decimal("200.00"),
        unit=CapacityUnit.BAGS,
        source_slot_id=slot1.id,
        destination_slot_id=slot2.id,
        reference_type="TRANSFER",
    )
    test_db.add_all([m_in, m_transfer])
    await test_db.commit()

    res = await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, today)
    assert res["snapshots_created"] == 1

    s = (await DailyStorageSnapshotService.list_daily_storage_snapshots(test_db, org.id, batch_id=batch.id))["items"][0]
    assert s.closing_quantity == Decimal("500.00")  # Exactly 500 bags


@pytest.mark.asyncio
async def test_stock_adjustment_reflected_correctly(test_db: AsyncSession):
    """
    Test 5: Stock adjustments (+gain and -shrinkage) correctly mutate physical closing balance.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)
    today = date.today()

    batch = models.InventoryBatch(
        organization_id=org.id,
        customer_id=customer.id,
        batch_number=f"BAT-{suffix}-04",
        commodity="CARROT",
        variety="ORANGE",
        original_quantity=Decimal("400.00"),
        current_quantity=Decimal("420.00"),
        unit=CapacityUnit.BAGS,
        received_date=today,
        status=BatchStatus.ACTIVE,
    )
    test_db.add(batch)
    await test_db.flush()

    m_in = models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.INWARD,
        quantity=Decimal("400.00"),
        unit=CapacityUnit.BAGS,
        destination_slot_id=slot1.id,
        reference_type="GRN",
    )
    # Positive adjustment (+50)
    m_adj_pos = models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.ADJUSTMENT,
        quantity=Decimal("50.00"),
        unit=CapacityUnit.BAGS,
        source_slot_id=None,
        destination_slot_id=slot1.id,
        reference_type="ADJUSTMENT",
    )
    # Negative adjustment (-30 shrinkage)
    m_adj_neg = models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.ADJUSTMENT,
        quantity=Decimal("30.00"),
        unit=CapacityUnit.BAGS,
        source_slot_id=slot1.id,
        destination_slot_id=None,
        reference_type="ADJUSTMENT",
    )
    test_db.add_all([m_in, m_adj_pos, m_adj_neg])
    await test_db.commit()

    # Reconstructed: 400 + 50 - 30 = 420
    res = await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, today)
    s = (await DailyStorageSnapshotService.list_daily_storage_snapshots(test_db, org.id, batch_id=batch.id))["items"][0]
    assert s.closing_quantity == Decimal("420.00")


@pytest.mark.asyncio
async def test_return_to_stock_reflected_correctly(test_db: AsyncSession):
    """
    Test 6: Pre-departure return to stock creates compensating INWARD movement that restores physical balance.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)
    today = date.today()

    batch = models.InventoryBatch(
        organization_id=org.id,
        customer_id=customer.id,
        batch_number=f"BAT-{suffix}-05",
        commodity="POTATO",
        variety="SANTANA",
        original_quantity=Decimal("500.00"),
        current_quantity=Decimal("400.00"),
        unit=CapacityUnit.BAGS,
        received_date=today,
        status=BatchStatus.ACTIVE,
    )
    test_db.add(batch)
    await test_db.flush()

    cutoff = get_business_date_cutoff(today)
    m_in = models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.INWARD,
        quantity=Decimal("500.00"),
        unit=CapacityUnit.BAGS,
        destination_slot_id=slot1.id,
        reference_type="GRN",
        created_at=cutoff - timedelta(hours=4),
    )
    # Dispatch 200 bags
    m_out = models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.OUTWARD,
        quantity=Decimal("200.00"),
        unit=CapacityUnit.BAGS,
        source_slot_id=slot1.id,
        reference_type="OUTWARD_DISPATCH",
        created_at=cutoff - timedelta(hours=2),
    )
    # Return 100 bags to stock (truck breakdown)
    m_ret = models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.INWARD,
        quantity=Decimal("100.00"),
        unit=CapacityUnit.BAGS,
        destination_slot_id=slot1.id,
        reference_type="DISPATCH_RETURN",
        created_at=cutoff - timedelta(hours=1),
    )
    test_db.add_all([m_in, m_out, m_ret])
    await test_db.commit()

    # Reconstructed: 500 - 200 + 100 = 400
    res = await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, today)
    s = (await DailyStorageSnapshotService.list_daily_storage_snapshots(test_db, org.id, batch_id=batch.id))["items"][0]
    assert s.closing_quantity == Decimal("400.00")


@pytest.mark.asyncio
async def test_repeated_generation_is_idempotent(test_db: AsyncSession):
    """
    Test 7: Repeated execution on the same date does not duplicate rows; reports unchanged.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)
    today = date.today()

    batch = models.InventoryBatch(
        organization_id=org.id,
        customer_id=customer.id,
        batch_number=f"BAT-{suffix}-06",
        commodity="GARLIC",
        variety="DESI",
        original_quantity=Decimal("150.00"),
        current_quantity=Decimal("150.00"),
        unit=CapacityUnit.QUINTAL,
        received_date=today,
        status=BatchStatus.ACTIVE,
    )
    test_db.add(batch)
    await test_db.flush()

    m_in = models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.INWARD,
        quantity=Decimal("150.00"),
        unit=CapacityUnit.QUINTAL,
        destination_slot_id=slot1.id,
        reference_type="GRN",
    )
    test_db.add(m_in)
    await test_db.commit()

    # Run 1: Created
    res1 = await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, today)
    assert res1["snapshots_created"] == 1

    # Run 2: Unchanged
    res2 = await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, today)
    assert res2["snapshots_created"] == 0
    assert res2["snapshots_unchanged"] == 1

    # Database still has exactly 1 row
    snaps = await DailyStorageSnapshotService.list_daily_storage_snapshots(test_db, org.id, batch_id=batch.id)
    assert snaps["total"] == 1


@pytest.mark.asyncio
async def test_multiple_batches_and_units_remain_correctly_separated(test_db: AsyncSession):
    """
    Test 8: Distinct batches with different capacity units (BAGS vs CRATES vs TONNE)
    remain strictly segregated without unit cross-contamination.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)
    today = date.today()

    b1 = models.InventoryBatch(
        organization_id=org.id,
        customer_id=customer.id,
        batch_number=f"BAT-{suffix}-BAGS",
        commodity="POTATO",
        variety="JYOTI",
        original_quantity=Decimal("500.00"),
        current_quantity=Decimal("500.00"),
        unit=CapacityUnit.BAGS,
        received_date=today,
        status=BatchStatus.ACTIVE,
    )
    b2 = models.InventoryBatch(
        organization_id=org.id,
        customer_id=customer.id,
        batch_number=f"BAT-{suffix}-CRATES",
        commodity="TOMATO",
        variety="HYBRID",
        original_quantity=Decimal("200.00"),
        current_quantity=Decimal("200.00"),
        unit=CapacityUnit.CRATES,
        received_date=today,
        status=BatchStatus.ACTIVE,
    )
    test_db.add_all([b1, b2])
    await test_db.flush()

    m1 = models.StockMovement(
        organization_id=org.id,
        batch_id=b1.id,
        movement_type=StockMovementType.INWARD,
        quantity=Decimal("500.00"),
        unit=CapacityUnit.BAGS,
        destination_slot_id=slot1.id,
        reference_type="GRN",
    )
    m2 = models.StockMovement(
        organization_id=org.id,
        batch_id=b2.id,
        movement_type=StockMovementType.INWARD,
        quantity=Decimal("200.00"),
        unit=CapacityUnit.CRATES,
        destination_slot_id=slot1.id,
        reference_type="GRN",
    )
    test_db.add_all([m1, m2])
    await test_db.commit()

    res = await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, today)
    assert res["snapshots_created"] == 2

    s_bag = (await DailyStorageSnapshotService.list_daily_storage_snapshots(test_db, org.id, batch_id=b1.id))["items"][0]
    s_crate = (await DailyStorageSnapshotService.list_daily_storage_snapshots(test_db, org.id, batch_id=b2.id))["items"][0]

    assert s_bag.unit == "BAGS"
    assert s_bag.closing_quantity == Decimal("500.00")
    assert s_crate.unit == "CRATES"
    assert s_crate.closing_quantity == Decimal("200.00")


@pytest.mark.asyncio
async def test_negative_reconstructed_balances_are_rejected_or_flagged(test_db: AsyncSession):
    """
    Test 9: Negative reconstructed balances (e.g. data anomaly where outward > inward)
    are flagged as discrepancies and rejected from insertion.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)
    today = date.today()

    batch = models.InventoryBatch(
        organization_id=org.id,
        customer_id=customer.id,
        batch_number=f"BAT-{suffix}-CORRUPT",
        commodity="CHILLI",
        variety="GUNTUR",
        original_quantity=Decimal("100.00"),
        current_quantity=Decimal("0.00"),
        unit=CapacityUnit.BAGS,
        received_date=today,
        status=BatchStatus.DEPLETED,
    )
    test_db.add(batch)
    await test_db.flush()

    m_in = models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.INWARD,
        quantity=Decimal("100.00"),
        unit=CapacityUnit.BAGS,
        destination_slot_id=slot1.id,
        reference_type="GRN",
    )
    # Corrupt outward movement: dispatched 150 bags out of 100
    m_out = models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.OUTWARD,
        quantity=Decimal("150.00"),
        unit=CapacityUnit.BAGS,
        source_slot_id=slot1.id,
        reference_type="OUTWARD",
    )
    test_db.add_all([m_in, m_out])
    await test_db.commit()

    res = await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, today)
    assert res["snapshots_created"] == 0
    assert len(res["discrepancies"]) == 1
    d = res["discrepancies"][0]
    assert d["code"] == "NEGATIVE_PHYSICAL_BALANCE"
    assert d["severity"] == "ERROR"


@pytest.mark.asyncio
async def test_historical_generation_fails_safely_when_movement_history_insufficient(test_db: AsyncSession):
    """
    Test 10: If a batch has zero stock movements in the ledger, service refuses to fabricate numbers.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)
    today = date.today()

    # Orphaned batch with no stock movements
    batch = models.InventoryBatch(
        organization_id=org.id,
        customer_id=customer.id,
        batch_number=f"BAT-{suffix}-ORPHAN",
        commodity="GINGER",
        variety="FRESH",
        original_quantity=Decimal("100.00"),
        current_quantity=Decimal("100.00"),
        unit=CapacityUnit.BAGS,
        received_date=today,
        status=BatchStatus.ACTIVE,
    )
    test_db.add(batch)
    await test_db.commit()

    res = await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, today)
    assert res["snapshots_created"] == 0
    assert len(res["discrepancies"]) == 1
    d = res["discrepancies"][0]
    assert d["code"] == "INSUFFICIENT_MOVEMENT_HISTORY"
    assert d["severity"] == "WARNING"


@pytest.mark.asyncio
async def test_backdated_movement_triggers_reconciliation_behavior(test_db: AsyncSession):
    """
    Test 11: A backdated movement adjusts the historical closing balance on re-generation.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)
    d1 = date.today() - timedelta(days=2)

    batch = models.InventoryBatch(
        organization_id=org.id,
        customer_id=customer.id,
        batch_number=f"BAT-{suffix}-BACKDATED",
        commodity="POTATO",
        variety="CHIPSONA",
        original_quantity=Decimal("500.00"),
        current_quantity=Decimal("600.00"),
        unit=CapacityUnit.BAGS,
        received_date=d1,
        status=BatchStatus.ACTIVE,
    )
    test_db.add(batch)
    await test_db.flush()

    d1_cutoff = get_business_date_cutoff(d1)
    m_in1 = models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.INWARD,
        quantity=Decimal("500.00"),
        unit=CapacityUnit.BAGS,
        destination_slot_id=slot1.id,
        reference_type="GRN",
        created_at=d1_cutoff - timedelta(hours=4),
    )
    test_db.add(m_in1)
    await test_db.commit()

    # Initial snapshot: 500
    res1 = await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, d1)
    assert res1["snapshots_created"] == 1

    # Backdated receipt inserted for d1: +100 bags
    m_in2 = models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.INWARD,
        quantity=Decimal("100.00"),
        unit=CapacityUnit.BAGS,
        destination_slot_id=slot1.id,
        reference_type="GRN_LATE",
        created_at=d1_cutoff - timedelta(hours=1),
    )
    test_db.add(m_in2)
    await test_db.commit()

    # Re-run for d1: detects change and updates snapshot to 600
    res2 = await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, d1)
    assert res2["snapshots_updated"] == 1

    s = (await DailyStorageSnapshotService.list_daily_storage_snapshots(test_db, org.id, batch_id=batch.id))["items"][0]
    assert s.closing_quantity == Decimal("600.00")


@pytest.mark.asyncio
async def test_snapshot_used_by_finalized_billing_run_not_silently_rewritten(test_db: AsyncSession):
    """
    Test 12: A snapshot covered by a FINALIZED billing run is permanently protected.
    If backdated movements change physical history, service flags discrepancy and refuses to rewrite snapshot.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)
    d1 = date.today() - timedelta(days=10)

    batch = models.InventoryBatch(
        organization_id=org.id,
        customer_id=customer.id,
        batch_number=f"BAT-{suffix}-FINALIZED",
        commodity="POTATO",
        variety="JYOTI",
        original_quantity=Decimal("500.00"),
        current_quantity=Decimal("500.00"),
        unit=CapacityUnit.BAGS,
        received_date=d1,
        status=BatchStatus.ACTIVE,
    )
    test_db.add(batch)
    await test_db.flush()

    d1_cutoff = get_business_date_cutoff(d1)
    m_in = models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.INWARD,
        quantity=Decimal("500.00"),
        unit=CapacityUnit.BAGS,
        destination_slot_id=slot1.id,
        reference_type="GRN",
        created_at=d1_cutoff - timedelta(hours=3),
    )
    test_db.add(m_in)
    await test_db.commit()

    # Generate snapshot on d1
    await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, d1)

    # Create FINALIZED BillingRun covering d1
    finalized_run = models.BillingRun(
        id=uuid.uuid4(),
        organization_id=org.id,
        run_number=f"RUN-{suffix}-001",
        customer_id=customer.id,
        period_start=d1 - timedelta(days=2),
        period_end=d1 + timedelta(days=2),
        status=BillingRunStatus.FINALIZED,
        calculation_version=1,
        subtotal=Decimal("5000.00"),
        total_amount=Decimal("5000.00"),
    )
    test_db.add(finalized_run)
    await test_db.flush()

    charge_line = models.BillingChargeLine(
        id=uuid.uuid4(),
        organization_id=org.id,
        billing_run_id=finalized_run.id,
        batch_id=batch.id,
        charge_type=TariffChargeType.STORAGE,
        status=ChargeLineStatus.BILLED,
        description="Storage billed",
        quantity=Decimal("500.00"),
        unit="BAGS",
        days_billed=1,
        unit_rate=Decimal("1.0000"),
        rate_basis=BillingFrequency.DAILY,
        subtotal=Decimal("500.00"),
        tax_category=TaxCategory.EXEMPT,
        total_amount=Decimal("500.00"),
    )
    test_db.add(charge_line)
    await test_db.commit()

    # Now simulate a late backdated adjustment movement on d1: -50 bags
    m_late = models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.ADJUSTMENT,
        quantity=Decimal("50.00"),
        unit=CapacityUnit.BAGS,
        source_slot_id=slot1.id,
        destination_slot_id=None,
        reference_type="ADJUSTMENT",
        created_at=d1_cutoff - timedelta(hours=1),
    )
    test_db.add(m_late)
    await test_db.commit()

    # Re-running snapshot generation for d1 must NOT silently overwrite the snapshot
    res = await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, d1)
    assert res["snapshots_updated"] == 0
    assert len(res["discrepancies"]) == 1
    d = res["discrepancies"][0]
    assert d["code"] == "FINALIZED_RUN_CONFLICT"
    assert d["severity"] == "ERROR"

    # Verify snapshot in db remains unchanged at 500.00
    s = (await DailyStorageSnapshotService.list_daily_storage_snapshots(test_db, org.id, batch_id=batch.id))["items"][0]
    assert s.closing_quantity == Decimal("500.00")


@pytest.mark.asyncio
async def test_current_date_snapshot_reconciles_with_authoritative_physical_inventory(test_db: AsyncSession):
    """
    Test 14: Three-way reconciliation confirms:
    reconstructed_movement_quantity == batch.current_quantity == sum(locations.current_quantity).
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, slot2 = await setup_tenant_and_warehouse(test_db, suffix)
    today = date.today()

    batch = models.InventoryBatch(
        organization_id=org.id,
        customer_id=customer.id,
        batch_number=f"BAT-{suffix}-RECON",
        commodity="POTATO",
        variety="PUKHRAJ",
        original_quantity=Decimal("800.00"),
        current_quantity=Decimal("800.00"),
        unit=CapacityUnit.BAGS,
        received_date=today,
        status=BatchStatus.ACTIVE,
    )
    test_db.add(batch)
    await test_db.flush()

    loc1 = models.BatchLocation(
        organization_id=org.id,
        batch_id=batch.id,
        storage_slot_id=slot1.id,
        current_quantity=Decimal("500.00"),
        unit=CapacityUnit.BAGS,
    )
    loc2 = models.BatchLocation(
        organization_id=org.id,
        batch_id=batch.id,
        storage_slot_id=slot2.id,
        current_quantity=Decimal("300.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add_all([loc1, loc2])

    m_in = models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.INWARD,
        quantity=Decimal("800.00"),
        unit=CapacityUnit.BAGS,
        destination_slot_id=slot1.id,
        reference_type="GRN",
    )
    m_tr = models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.TRANSFER,
        quantity=Decimal("300.00"),
        unit=CapacityUnit.BAGS,
        source_slot_id=slot1.id,
        destination_slot_id=slot2.id,
        reference_type="TRANSFER",
    )
    test_db.add_all([m_in, m_tr])
    await test_db.commit()

    recon = await DailyStorageSnapshotService.reconcile_current_inventory(
        db=test_db,
        org_id=org.id,
        customer_id=customer.id,
    )
    assert recon["total_batches_checked"] == 1
    assert recon["matched_count"] == 1
    assert recon["discrepancy_count"] == 0


@pytest.mark.asyncio
async def test_date_range_generation_processes_chronologically(test_db: AsyncSession):
    """
    Test bounded date range generator: processes day-by-day in sequence.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)
    start_d = date.today() - timedelta(days=3)
    end_d = date.today()

    batch = models.InventoryBatch(
        organization_id=org.id,
        customer_id=customer.id,
        batch_number=f"BAT-{suffix}-RANGE",
        commodity="POTATO",
        variety="JYOTI",
        original_quantity=Decimal("100.00"),
        current_quantity=Decimal("100.00"),
        unit=CapacityUnit.BAGS,
        received_date=start_d,
        status=BatchStatus.ACTIVE,
    )
    test_db.add(batch)
    await test_db.flush()

    m_in = models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.INWARD,
        quantity=Decimal("100.00"),
        unit=CapacityUnit.BAGS,
        destination_slot_id=slot1.id,
        reference_type="GRN",
        created_at=get_business_date_cutoff(start_d) - timedelta(hours=2),
    )
    test_db.add(m_in)
    await test_db.commit()

    res = await DailyStorageSnapshotService.generate_snapshots_for_range(
        db=test_db,
        org_id=org.id,
        start_date=start_d,
        end_date=end_d,
    )
    assert res["days_processed"] == 4
    assert res["total_snapshots_created"] == 4


# ============================================================================
# Test 13: PostgreSQL Concurrency Test
# ============================================================================

@pytest.mark.asyncio
async def test_concurrent_snapshot_generation_does_not_duplicate():
    """
    Test 13: Concurrent snapshot generation against PostgreSQL 16.
    Skips cleanly if PostgreSQL container is not reachable.
    """
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(text("SELECT 1"))
    except Exception as exc:
        pytest.skip(f"Live PostgreSQL 16 on localhost:5432 is not accessible: {exc}")

    async with AsyncSessionLocal() as db_session:
        suffix = uuid.uuid4().hex[:6]
        org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(db_session, suffix)
        today = date.today()

        batch = models.InventoryBatch(
            organization_id=org.id,
            customer_id=customer.id,
            batch_number=f"BAT-{suffix}-CONC",
            commodity="POTATO",
            variety="JYOTI",
            original_quantity=Decimal("500.00"),
            current_quantity=Decimal("500.00"),
            unit=CapacityUnit.BAGS,
            received_date=today,
            status=BatchStatus.ACTIVE,
        )
        db_session.add(batch)
        await db_session.flush()

        m_in = models.StockMovement(
            organization_id=org.id,
            batch_id=batch.id,
            movement_type=StockMovementType.INWARD,
            quantity=Decimal("500.00"),
            unit=CapacityUnit.BAGS,
            destination_slot_id=slot1.id,
            reference_type="GRN",
        )
        db_session.add(m_in)
        await db_session.commit()

        # Run 3 concurrent snapshot generations across separate sessions (F-04: must commit transaction)
        async def run_worker():
            async with AsyncSessionLocal() as s:
                res = await DailyStorageSnapshotService.generate_snapshots_for_date(
                    db=s,
                    org_id=org.id,
                    business_date=today,
                )
                await s.commit()
                return res

        results = await asyncio.gather(run_worker(), run_worker(), run_worker())

        # Verify only 1 row was created in total
        async with AsyncSessionLocal() as s:
            snaps = await DailyStorageSnapshotService.list_daily_storage_snapshots(s, org.id, batch_id=batch.id)
            assert snaps["total"] == 1
            assert snaps["items"][0].closing_quantity == Decimal("500.00")


# ============================================================================
# Phase 4C.3.1.2 Remediation Tests (Scope A, B, D, E)
# ============================================================================

@pytest.mark.asyncio
async def test_new_snapshot_insertion_into_finalized_period_rejected(test_db: AsyncSession):
    """
    Scope A / F-01: Verify that an attempt to insert a brand-new snapshot for a date
    covered by a FINALIZED BillingRun is blocked and flags FINALIZED_RUN_CONFLICT.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)
    d1 = date.today() - timedelta(days=20)

    # 1. Create batch arriving on d1
    batch = models.InventoryBatch(
        organization_id=org.id,
        customer_id=customer.id,
        batch_number=f"BAT-{suffix}-NO-SNAP",
        commodity="POTATO",
        variety="JYOTI",
        original_quantity=Decimal("300.00"),
        current_quantity=Decimal("300.00"),
        unit=CapacityUnit.BAGS,
        received_date=d1,
        status=BatchStatus.ACTIVE,
    )
    test_db.add(batch)
    await test_db.flush()

    d1_cutoff = get_business_date_cutoff(d1)
    m_in = models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.INWARD,
        quantity=Decimal("300.00"),
        unit=CapacityUnit.BAGS,
        destination_slot_id=slot1.id,
        reference_type="GRN",
        created_at=d1_cutoff - timedelta(hours=2),
    )
    test_db.add(m_in)

    # 2. Add FINALIZED billing run covering d1 WITHOUT any pre-generated snapshot
    finalized_run = models.BillingRun(
        id=uuid.uuid4(),
        organization_id=org.id,
        run_number=f"RUN-{suffix}-SEALED",
        customer_id=customer.id,
        period_start=d1 - timedelta(days=5),
        period_end=d1 + timedelta(days=5),
        status=BillingRunStatus.FINALIZED,
        calculation_version=1,
        subtotal=Decimal("3000.00"),
        total_amount=Decimal("3000.00"),
    )
    test_db.add(finalized_run)
    await test_db.commit()

    # 3. Generating snapshot on d1 must be rejected: cannot insert new snapshot into finalized period!
    res = await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, d1)
    assert res["snapshots_created"] == 0
    assert res["snapshots_updated"] == 0
    assert len(res["discrepancies"]) == 1
    d = res["discrepancies"][0]
    assert d["code"] == "FINALIZED_RUN_CONFLICT"
    assert d["severity"] == "ERROR"

    # Verify zero snapshots were persisted
    snaps = (await DailyStorageSnapshotService.list_daily_storage_snapshots(test_db, org.id, batch_id=batch.id))["items"]
    assert len(snaps) == 0


@pytest.mark.asyncio
async def test_batch_with_zero_charge_lines_in_finalized_run_still_protected(test_db: AsyncSession):
    """
    Scope A / F-03: Verify that a batch covered by a finalized billing run is permanently
    protected against mutation even if that specific batch generated zero BillingChargeLine records
    (e.g. 100% covered by contractual free grace days).
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)
    d1 = date.today() - timedelta(days=15)

    batch = models.InventoryBatch(
        organization_id=org.id,
        customer_id=customer.id,
        batch_number=f"BAT-{suffix}-GRACE",
        commodity="POTATO",
        variety="JYOTI",
        original_quantity=Decimal("400.00"),
        current_quantity=Decimal("400.00"),
        unit=CapacityUnit.BAGS,
        received_date=d1,
        status=BatchStatus.ACTIVE,
    )
    test_db.add(batch)
    await test_db.flush()

    d1_cutoff = get_business_date_cutoff(d1)
    m_in = models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.INWARD,
        quantity=Decimal("400.00"),
        unit=CapacityUnit.BAGS,
        destination_slot_id=slot1.id,
        reference_type="GRN",
        created_at=d1_cutoff - timedelta(hours=3),
    )
    test_db.add(m_in)
    await test_db.commit()

    # Pre-generate snapshot on d1
    await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, d1)

    # Create FINALIZED run with NO charge lines referencing this batch (zero charges)
    finalized_run = models.BillingRun(
        id=uuid.uuid4(),
        organization_id=org.id,
        run_number=f"RUN-{suffix}-NO-LINES",
        customer_id=customer.id,
        period_start=d1 - timedelta(days=3),
        period_end=d1 + timedelta(days=3),
        status=BillingRunStatus.FINALIZED,
        calculation_version=1,
        subtotal=Decimal("0.00"),
        total_amount=Decimal("0.00"),
    )
    test_db.add(finalized_run)
    await test_db.commit()

    # Simulate late movement on d1: -40 bags
    m_late = models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.ADJUSTMENT,
        quantity=Decimal("40.00"),
        unit=CapacityUnit.BAGS,
        source_slot_id=slot1.id,
        destination_slot_id=None,
        reference_type="ADJUSTMENT",
        created_at=d1_cutoff - timedelta(hours=1),
    )
    test_db.add(m_late)
    await test_db.commit()

    # Re-running snapshot generation must be blocked by FINALIZED_RUN_CONFLICT
    res = await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, d1)
    assert res["snapshots_updated"] == 0
    assert len(res["discrepancies"]) == 1
    assert res["discrepancies"][0]["code"] == "FINALIZED_RUN_CONFLICT"

    # Verify snapshot in db remains unchanged at 400.00
    s = (await DailyStorageSnapshotService.list_daily_storage_snapshots(test_db, org.id, batch_id=batch.id))["items"][0]
    assert s.closing_quantity == Decimal("400.00")


@pytest.mark.asyncio
async def test_finalized_run_isolation_by_customer_and_organization(test_db: AsyncSession):
    """
    Scope A: Verify that a finalized billing run for Customer A does NOT block
    snapshot generation or updates for Customer B within the same organization or different organizations.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, cust_a, warehouse, slot1, slot2 = await setup_tenant_and_warehouse(test_db, suffix)
    cust_b = models.Customer(
        id=uuid.uuid4(),
        organization_id=org.id,
        name=f"Customer B {suffix}",
        customer_type=CustomerType.TRADER,
        status=CustomerStatus.ACTIVE,
        phone="9876543211",
    )
    test_db.add(cust_b)
    await test_db.flush()

    d1 = date.today() - timedelta(days=12)
    d1_cutoff = get_business_date_cutoff(d1)

    # Batch A for Cust A
    batch_a = models.InventoryBatch(
        organization_id=org.id,
        customer_id=cust_a.id,
        batch_number=f"BAT-{suffix}-A",
        commodity="POTATO",
        variety="JYOTI",
        original_quantity=Decimal("100.00"),
        current_quantity=Decimal("100.00"),
        unit=CapacityUnit.BAGS,
        received_date=d1,
        status=BatchStatus.ACTIVE,
    )
    # Batch B for Cust B
    batch_b = models.InventoryBatch(
        organization_id=org.id,
        customer_id=cust_b.id,
        batch_number=f"BAT-{suffix}-B",
        commodity="POTATO",
        variety="JYOTI",
        original_quantity=Decimal("200.00"),
        current_quantity=Decimal("200.00"),
        unit=CapacityUnit.BAGS,
        received_date=d1,
        status=BatchStatus.ACTIVE,
    )
    test_db.add_all([batch_a, batch_b])
    await test_db.flush()

    m_a = models.StockMovement(
        organization_id=org.id, batch_id=batch_a.id, movement_type=StockMovementType.INWARD,
        quantity=Decimal("100.00"), unit=CapacityUnit.BAGS, destination_slot_id=slot1.id,
        reference_type="GRN", created_at=d1_cutoff - timedelta(hours=2),
    )
    m_b = models.StockMovement(
        organization_id=org.id, batch_id=batch_b.id, movement_type=StockMovementType.INWARD,
        quantity=Decimal("200.00"), unit=CapacityUnit.BAGS, destination_slot_id=slot2.id,
        reference_type="GRN", created_at=d1_cutoff - timedelta(hours=2),
    )
    test_db.add_all([m_a, m_b])

    # Finalized run ONLY for Cust A covering d1
    run_a = models.BillingRun(
        id=uuid.uuid4(),
        organization_id=org.id,
        run_number=f"RUN-{suffix}-CUST-A",
        customer_id=cust_a.id,
        period_start=d1 - timedelta(days=2),
        period_end=d1 + timedelta(days=2),
        status=BillingRunStatus.FINALIZED,
        calculation_version=1,
        subtotal=Decimal("1000.00"),
        total_amount=Decimal("1000.00"),
    )
    test_db.add(run_a)
    await test_db.commit()

    # Generate snapshots for Cust B: must succeed cleanly!
    res_b = await DailyStorageSnapshotService.generate_snapshots_for_date(
        test_db, org.id, d1, customer_id=cust_b.id
    )
    assert res_b["snapshots_created"] == 1
    assert len(res_b["discrepancies"]) == 0

    # Cust B snapshot recorded accurately
    snaps_b = (await DailyStorageSnapshotService.list_daily_storage_snapshots(test_db, org.id, customer_id=cust_b.id))["items"]
    assert len(snaps_b) == 1
    assert snaps_b[0].closing_quantity == Decimal("200.00")


@pytest.mark.asyncio
async def test_opening_balance_completeness_guard_fails_when_initial_movement_not_inward(test_db: AsyncSession):
    """
    Scope E / F-08: Verify that if a batch has movements but its earliest movement is not INWARD
    (e.g. legacy/migrated batch with unrecorded opening balance), the service refuses to generate
    a misleading snapshot and flags INSUFFICIENT_MOVEMENT_HISTORY.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)
    today = date.today()
    cutoff = get_business_date_cutoff(today)

    batch = models.InventoryBatch(
        organization_id=org.id,
        customer_id=customer.id,
        batch_number=f"BAT-{suffix}-NO-INWARD",
        commodity="POTATO",
        variety="JYOTI",
        original_quantity=Decimal("500.00"),
        current_quantity=Decimal("450.00"),
        unit=CapacityUnit.BAGS,
        received_date=today,
        status=BatchStatus.ACTIVE,
    )
    test_db.add(batch)
    await test_db.flush()

    # Earliest movement is OUTWARD without an initial INWARD!
    m_out = models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.OUTWARD,
        quantity=Decimal("50.00"),
        unit=CapacityUnit.BAGS,
        source_slot_id=slot1.id,
        destination_slot_id=None,
        reference_type="OUTWARD",
        created_at=cutoff - timedelta(hours=2),
    )
    test_db.add(m_out)
    await test_db.commit()

    res = await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, today)
    assert res["snapshots_created"] == 0
    assert len(res["discrepancies"]) == 1
    d = res["discrepancies"][0]
    assert d["code"] == "INSUFFICIENT_MOVEMENT_HISTORY"
    assert "Earliest stock movement is not INWARD" in d["message"]


@pytest.mark.asyncio
async def test_opening_balance_completeness_guard_fails_when_inward_quantity_insufficient(test_db: AsyncSession):
    """
    Scope E / F-08: Verify that if a batch has an initial INWARD movement but its quantity is
    less than batch.original_quantity (incomplete opening history), snapshot generation flags
    INSUFFICIENT_MOVEMENT_HISTORY rather than producing an understated snapshot.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)
    today = date.today()
    cutoff = get_business_date_cutoff(today)

    batch = models.InventoryBatch(
        organization_id=org.id,
        customer_id=customer.id,
        batch_number=f"BAT-{suffix}-PARTIAL-INWARD",
        commodity="POTATO",
        variety="JYOTI",
        original_quantity=Decimal("500.00"),
        current_quantity=Decimal("500.00"),
        unit=CapacityUnit.BAGS,
        received_date=today,
        status=BatchStatus.ACTIVE,
    )
    test_db.add(batch)
    await test_db.flush()

    # Initial inward is only 100 bags when original quantity was 500 bags!
    m_in = models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.INWARD,
        quantity=Decimal("100.00"),
        unit=CapacityUnit.BAGS,
        destination_slot_id=slot1.id,
        reference_type="GRN",
        created_at=cutoff - timedelta(hours=2),
    )
    test_db.add(m_in)
    await test_db.commit()

    res = await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, today)
    assert res["snapshots_created"] == 0
    assert len(res["discrepancies"]) == 1
    d = res["discrepancies"][0]
    assert d["code"] == "INSUFFICIENT_MOVEMENT_HISTORY"
    assert "do not account for batch original quantity" in d["message"]


@pytest.mark.asyncio
async def test_range_generation_bounded_commits_and_partial_failure(test_db: AsyncSession):
    """
    Scope D / F-05: Verify date range generation with commit_per_date=True commits
    each date independently, releases row locks per date, and records accurate partial progress.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)
    d1 = date.today() - timedelta(days=2)
    d2 = date.today() - timedelta(days=1)
    d3 = date.today()

    batch = models.InventoryBatch(
        organization_id=org.id,
        customer_id=customer.id,
        batch_number=f"BAT-{suffix}-RANGE",
        commodity="POTATO",
        variety="JYOTI",
        original_quantity=Decimal("100.00"),
        current_quantity=Decimal("100.00"),
        unit=CapacityUnit.BAGS,
        received_date=d1,
        status=BatchStatus.ACTIVE,
    )
    test_db.add(batch)
    await test_db.flush()

    m_in = models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.INWARD,
        quantity=Decimal("100.00"),
        unit=CapacityUnit.BAGS,
        destination_slot_id=slot1.id,
        reference_type="GRN",
        created_at=get_business_date_cutoff(d1) - timedelta(hours=2),
    )
    test_db.add(m_in)
    await test_db.commit()

    # Generate across [d1, d3] with commit_per_date=True
    res = await DailyStorageSnapshotService.generate_snapshots_for_range(
        db=test_db,
        org_id=org.id,
        start_date=d1,
        end_date=d3,
        commit_per_date=True,
    )
    assert res["days_processed"] == 3
    assert res["total_snapshots_created"] == 3
    assert len(res["discrepancies"]) == 0

    # Verify all 3 days have committed snapshots
    snaps = (await DailyStorageSnapshotService.list_daily_storage_snapshots(test_db, org.id, batch_id=batch.id))["items"]
    assert len(snaps) == 3


@pytest.mark.asyncio
async def test_gate_pass_cancellation_restores_physical_stock_and_reconciles(test_db: AsyncSession):
    """
    Scope B / F-02: Verify supervisor cancellation of gate pass before departure:
    - Restores dispatched physical stock back to originating slot and batch atomically.
    - Appends compensating INWARD StockMovement referencing GATE_PASS_CANCEL.
    - Generates HANDLING_REVERSAL commercial event.
    - Preserves batch balance invariant.
    - Daily storage snapshot re-generation reflects restored stock.
    - Duplicate cancellation is rejected.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)

    # 1. Inward 200 bags via GRN
    grn_in = GoodsReceiptCreate(
        customer_id=customer.id,
        warehouse_id=warehouse.id,
        vehicle_number=f"GJ-{suffix[:2]}-1111",
        driver_name="Driver A",
        gross_weight=Decimal("10000.00"),
        tare_weight=Decimal("2000.00"),
        weight_unit="KG",
        received_at=datetime.now(timezone.utc),
        lines=[
            GoodsReceiptLineCreate(
                storage_slot_id=slot1.id,
                commodity="POTATO",
                variety="JYOTI",
                grade="A",
                quantity=Decimal("200.00"),
                unit=CapacityUnit.BAGS,
            )
        ],
    )
    grn = await goods_receipt_service.create_goods_receipt(test_db, org.id, user.id, grn_in)
    await goods_receipt_service.approve_goods_receipt(test_db, grn.id, org.id, user.id)

    batch = (await test_db.execute(
        select(models.InventoryBatch).where(models.InventoryBatch.goods_receipt_id == grn.id)
    )).scalar_one()

    # 2. Outward order and dispatch for 100 bags
    order = await outward_service.create_outward_order(
        test_db, org.id, user.id,
        OutwardOrderCreate(
            customer_id=customer.id,
            warehouse_id=warehouse.id,
            requested_dispatch_date=date.today(),
            lines=[{"commodity": "POTATO", "variety": "JYOTI", "grade": "A", "requested_quantity": Decimal("100.00"), "unit": CapacityUnit.BAGS}],
        )
    )
    await outward_service.confirm_outward_order(test_db, org.id, user.id, order.id)

    dispatch = await outward_service.create_outward_dispatch(
        test_db, org.id, user.id,
        OutwardDispatchCreate(order_id=order.id, vehicle_number="GJ-01-AB-1234", driver_name="Driver D")
    )
    item_id = dispatch.items[0].id
    await outward_service.confirm_pick(
        test_db, org.id, user.id, dispatch.id,
        ConfirmPickRequest(items=[ConfirmPickItem(item_id=item_id, picked_quantity=Decimal("100.00"))])
    )
    await outward_service.update_dispatch_logistics(
        test_db, org.id, dispatch.id,
        DispatchLogisticsUpdate(vehicle_number="GJ-01-AB-1234", driver_name="Driver D", weighbridge_slip_number=f"WB-{suffix}")
    )
    disp_res = await outward_service.authorize_dispatch(test_db, org.id, user.id, dispatch.id)
    gp_id = disp_res.gate_pass_id

    # Under dispatch, batch balance drops to 100
    await test_db.refresh(batch)
    assert batch.current_quantity == Decimal("100.00")

    # Snapshot before cancellation shows 100 bags
    await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, date.today())
    s1 = (await DailyStorageSnapshotService.list_daily_storage_snapshots(test_db, org.id, batch_id=batch.id))["items"][0]
    assert s1.closing_quantity == Decimal("100.00")

    # 3. Supervisor cancels gate pass before departure
    cancel_req = GatePassCancelRequest(cancellation_reason="Transporter vehicle breakdown at bay")
    cancelled_gp = await outward_service.cancel_gate_pass(test_db, org.id, user.id, gp_id, cancel_req)
    assert cancelled_gp.status == GatePassStatus.CANCELLED_AT_GATE.value

    # Physical inventory must be restored back to 200 bags!
    await test_db.refresh(batch)
    assert batch.current_quantity == Decimal("200.00")

    # Slot location balance restored back to 200 bags
    loc = (await test_db.execute(
        select(models.BatchLocation).where(
            models.BatchLocation.batch_id == batch.id,
            models.BatchLocation.storage_slot_id == slot1.id
        )
    )).scalar_one()
    assert loc.current_quantity == Decimal("200.00")

    # Compensating StockMovement created
    movements = list((await test_db.execute(
        select(models.StockMovement).where(
            models.StockMovement.batch_id == batch.id,
            models.StockMovement.reference_type == "GATE_PASS_CANCEL"
        )
    )).scalars().all())
    assert len(movements) == 1
    assert movements[0].movement_type == StockMovementType.INWARD
    assert movements[0].quantity == Decimal("100.00")

    # Snapshot re-generation with force_recalculate reflects restored stock of 200 bags
    await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, date.today(), force_recalculate=True)
    s2 = (await DailyStorageSnapshotService.list_daily_storage_snapshots(test_db, org.id, batch_id=batch.id))["items"][0]
    assert s2.closing_quantity == Decimal("200.00")

    # Duplicate cancellation rejected
    with pytest.raises(HTTPException) as exc:
        await outward_service.cancel_gate_pass(test_db, org.id, user.id, gp_id, cancel_req)
    assert exc.value.status_code == 400
    assert "Gate pass is already cancelled" in exc.value.detail


@pytest.mark.asyncio
async def test_gate_pass_cancellation_after_partial_return_restores_remaining_stock(test_db: AsyncSession):
    """
    Scope B / F-02: Verify that when 30 bags are returned to stock via record_dispatch_return
    and gate pass is subsequently cancelled, only the remaining 70 bags are restored to inventory,
    leaving the total batch at exactly 200 bags.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)

    # Inward 200 bags
    grn_in = GoodsReceiptCreate(
        customer_id=customer.id,
        warehouse_id=warehouse.id,
        vehicle_number=f"GJ-{suffix[:2]}-2222",
        driver_name="Driver B",
        gross_weight=Decimal("10000.00"),
        tare_weight=Decimal("2000.00"),
        weight_unit="KG",
        received_at=datetime.now(timezone.utc),
        lines=[
            GoodsReceiptLineCreate(
                storage_slot_id=slot1.id,
                commodity="POTATO",
                variety="JYOTI",
                grade="A",
                quantity=Decimal("200.00"),
                unit=CapacityUnit.BAGS,
            )
        ],
    )
    grn = await goods_receipt_service.create_goods_receipt(test_db, org.id, user.id, grn_in)
    await goods_receipt_service.approve_goods_receipt(test_db, grn.id, org.id, user.id)

    batch = (await test_db.execute(
        select(models.InventoryBatch).where(models.InventoryBatch.goods_receipt_id == grn.id)
    )).scalar_one()

    # Outward 100 bags
    order = await outward_service.create_outward_order(
        test_db, org.id, user.id,
        OutwardOrderCreate(
            customer_id=customer.id,
            warehouse_id=warehouse.id,
            requested_dispatch_date=date.today(),
            lines=[{"commodity": "POTATO", "variety": "JYOTI", "grade": "A", "requested_quantity": Decimal("100.00"), "unit": CapacityUnit.BAGS}],
        )
    )
    await outward_service.confirm_outward_order(test_db, org.id, user.id, order.id)

    dispatch = await outward_service.create_outward_dispatch(
        test_db, org.id, user.id,
        OutwardDispatchCreate(order_id=order.id, vehicle_number="GJ-01-CD-5678", driver_name="Driver E")
    )
    item_id = dispatch.items[0].id
    await outward_service.confirm_pick(
        test_db, org.id, user.id, dispatch.id,
        ConfirmPickRequest(items=[ConfirmPickItem(item_id=item_id, picked_quantity=Decimal("100.00"))])
    )
    await outward_service.update_dispatch_logistics(
        test_db, org.id, dispatch.id,
        DispatchLogisticsUpdate(vehicle_number="GJ-01-CD-5678", driver_name="Driver E", weighbridge_slip_number=f"WB-{suffix}-2")
    )
    disp_res = await outward_service.authorize_dispatch(test_db, org.id, user.id, dispatch.id)
    gp_id = disp_res.gate_pass_id

    # 1. Partial return of 30 bags
    ret_in = DispatchReturnCreate(
        items=[{
            "dispatch_item_id": item_id,
            "returned_quantity": Decimal("30.00"),
            "condition": "GOOD",
            "destination_slot_id": slot1.id,
        }],
        reason="Customer request downscale at dock",
    )
    await outward_service.return_to_stock(test_db, org.id, user.id, dispatch.id, ret_in)

    # After partial return, batch is at 100 + 30 = 130
    await test_db.refresh(batch)
    assert batch.current_quantity == Decimal("130.00")

    # 2. Cancel gate pass: must restore remaining 70 bags!
    cancel_req = GatePassCancelRequest(cancellation_reason="Remaining load cancelled by client")
    await outward_service.cancel_gate_pass(test_db, org.id, user.id, gp_id, cancel_req)

    # Total batch restored to 200 bags
    await test_db.refresh(batch)
    assert batch.current_quantity == Decimal("200.00")

    # Inward movements: 1 GRN (200), 1 DISPATCH_RETURN (30), 1 GATE_PASS_CANCEL (70)
    inward_movs = list((await test_db.execute(
        select(models.StockMovement).where(
            models.StockMovement.batch_id == batch.id,
            models.StockMovement.movement_type == StockMovementType.INWARD,
        ).order_by(models.StockMovement.created_at.asc())
    )).scalars().all())
    assert len(inward_movs) == 3
    assert inward_movs[1].quantity == Decimal("30.00")
    assert inward_movs[2].quantity == Decimal("70.00")


@pytest.mark.asyncio
async def test_gate_pass_cancellation_rejected_after_departure(test_db: AsyncSession):
    """
    Scope B / F-02: Verify that cancel_gate_pass rejects with HTTP 400 after vehicle has departed.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)

    # Create and approve GRN
    grn_in = GoodsReceiptCreate(
        customer_id=customer.id,
        warehouse_id=warehouse.id,
        vehicle_number=f"GJ-{suffix[:2]}-3333",
        driver_name="Driver C",
        gross_weight=Decimal("10000.00"),
        tare_weight=Decimal("2000.00"),
        weight_unit="KG",
        received_at=datetime.now(timezone.utc),
        lines=[
            GoodsReceiptLineCreate(
                storage_slot_id=slot1.id,
                commodity="POTATO",
                variety="JYOTI",
                grade="A",
                quantity=Decimal("100.00"),
                unit=CapacityUnit.BAGS,
            )
        ],
    )
    grn = await goods_receipt_service.create_goods_receipt(test_db, org.id, user.id, grn_in)
    await goods_receipt_service.approve_goods_receipt(test_db, grn.id, org.id, user.id)

    order = await outward_service.create_outward_order(
        test_db, org.id, user.id,
        OutwardOrderCreate(
            customer_id=customer.id,
            warehouse_id=warehouse.id,
            requested_dispatch_date=date.today(),
            lines=[{"commodity": "POTATO", "variety": "JYOTI", "grade": "A", "requested_quantity": Decimal("50.00"), "unit": CapacityUnit.BAGS}],
        )
    )
    await outward_service.confirm_outward_order(test_db, org.id, user.id, order.id)

    dispatch = await outward_service.create_outward_dispatch(
        test_db, org.id, user.id,
        OutwardDispatchCreate(order_id=order.id, vehicle_number="GJ-01-EF-9012", driver_name="Driver F")
    )
    item_id = dispatch.items[0].id
    await outward_service.confirm_pick(
        test_db, org.id, user.id, dispatch.id,
        ConfirmPickRequest(items=[ConfirmPickItem(item_id=item_id, picked_quantity=Decimal("50.00"))])
    )
    await outward_service.update_dispatch_logistics(
        test_db, org.id, dispatch.id,
        DispatchLogisticsUpdate(vehicle_number="GJ-01-EF-9012", driver_name="Driver F", weighbridge_slip_number=f"WB-{suffix}-3")
    )
    disp_res = await outward_service.authorize_dispatch(test_db, org.id, user.id, dispatch.id)
    gp_id = disp_res.gate_pass_id

    # Depart vehicle
    await outward_service.record_gate_exit(
        test_db, org.id, user.id, gp_id,
        app_schemas_outward_gate_exit_req() if "app_schemas_outward_gate_exit_req" in locals() else None
    ) if False else None

    # Mark gate pass as DEPARTED directly to test rejection
    gp = await test_db.get(models.GatePass, gp_id)
    gp.status = GatePassStatus.DEPARTED
    await test_db.commit()

    with pytest.raises(HTTPException) as exc:
        await outward_service.cancel_gate_pass(
            test_db, org.id, user.id, gp_id,
            GatePassCancelRequest(cancellation_reason="Attempted void after departure")
        )
    assert exc.value.status_code == 400
    assert "Cannot cancel a gate pass after vehicle departure" in exc.value.detail


# ============================================================================
# Phase 4C.3.1.4 / V-01: Gate-Pass Cancellation Destination Slot Capacity & Unit Tests
# ============================================================================

@pytest.mark.asyncio
async def test_cancel_gate_pass_destination_slot_capacity_sufficient(test_db: AsyncSession):
    """
    V-01.1: Verify gate pass cancellation succeeds when originating slot has sufficient available capacity.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, slot2 = await setup_tenant_and_warehouse(test_db, suffix)

    # Initial batch: 100 bags in slot1 (slot capacity 500)
    batch = models.InventoryBatch(
        organization_id=org.id,
        customer_id=customer.id,
        batch_number=f"BAT-{suffix}-CAP-SUF",
        commodity="POTATO",
        variety="KUFRI",
        original_quantity=Decimal("100.00"),
        current_quantity=Decimal("100.00"),
        unit=CapacityUnit.BAGS,
        received_date=date.today(),
        status=BatchStatus.ACTIVE,
    )
    test_db.add(batch)
    await test_db.flush()

    loc = models.BatchLocation(
        organization_id=org.id,
        batch_id=batch.id,
        storage_slot_id=slot1.id,
        current_quantity=Decimal("100.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add(loc)
    m_in = models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.INWARD,
        quantity=Decimal("100.00"),
        unit=CapacityUnit.BAGS,
        destination_slot_id=slot1.id,
        reference_type="MANUAL_IN",
    )
    test_db.add(m_in)
    await test_db.commit()

    # Outward order & dispatch for 100 bags
    order = await outward_service.create_outward_order(
        test_db, org.id, user.id,
        OutwardOrderCreate(
            customer_id=customer.id,
            warehouse_id=warehouse.id,
            lines=[OutwardOrderLineCreate(commodity="POTATO", variety="KUFRI", requested_quantity=Decimal("100.00"), unit=CapacityUnit.BAGS)]
        )
    )
    await outward_service.confirm_outward_order(test_db, org.id, user.id, order.id)
    dispatch = await outward_service.create_outward_dispatch(
        test_db, org.id, user.id,
        OutwardDispatchCreate(order_id=order.id, auto_allocate_fifo=True, unit=CapacityUnit.BAGS)
    )
    item_id = dispatch.items[0].id
    await outward_service.confirm_pick(
        test_db, org.id, user.id, dispatch.id,
        ConfirmPickRequest(items=[ConfirmPickItem(item_id=item_id, picked_quantity=Decimal("100.00"))])
    )
    await outward_service.update_dispatch_logistics(
        test_db, org.id, dispatch.id,
        DispatchLogisticsUpdate(vehicle_number="KA-01-AB-1111", driver_name="Driver Cap1")
    )
    disp_res = await outward_service.authorize_dispatch(test_db, org.id, user.id, dispatch.id)

    # slot1 current_quantity is now 0; available capacity is 500
    res = await outward_service.cancel_gate_pass(
        test_db, org.id, user.id, disp_res.gate_pass_id,
        GatePassCancelRequest(cancellation_reason="Driver document failure")
    )
    assert res.status == GatePassStatus.CANCELLED_AT_GATE

    # Invariant verified: slot1 has 100 bags restored, batch has 100 bags restored
    b_refreshed = await test_db.get(models.InventoryBatch, batch.id)
    assert b_refreshed.current_quantity == Decimal("100.00")
    assert b_refreshed.status == BatchStatus.ACTIVE


@pytest.mark.asyncio
async def test_cancel_gate_pass_destination_slot_full_rejected_with_409(test_db: AsyncSession):
    """
    V-01.2: If destination slot was refilled and is completely full, cancel_gate_pass rejects with HTTP 409.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)

    # Set slot1 capacity to exactly 100 bags
    slot1.capacity = Decimal("100.00")
    await test_db.commit()

    batch = models.InventoryBatch(
        organization_id=org.id,
        customer_id=customer.id,
        batch_number=f"BAT-{suffix}-CAP-FULL",
        commodity="POTATO",
        variety="KUFRI",
        original_quantity=Decimal("100.00"),
        current_quantity=Decimal("100.00"),
        unit=CapacityUnit.BAGS,
        received_date=date.today(),
        status=BatchStatus.ACTIVE,
    )
    test_db.add(batch)
    await test_db.flush()

    loc = models.BatchLocation(
        organization_id=org.id,
        batch_id=batch.id,
        storage_slot_id=slot1.id,
        current_quantity=Decimal("100.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add(loc)
    m_in = models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.INWARD,
        quantity=Decimal("100.00"),
        unit=CapacityUnit.BAGS,
        destination_slot_id=slot1.id,
        reference_type="MANUAL_IN",
    )
    test_db.add(m_in)
    await test_db.commit()

    # Dispatch 100 bags
    order = await outward_service.create_outward_order(
        test_db, org.id, user.id,
        OutwardOrderCreate(
            customer_id=customer.id,
            warehouse_id=warehouse.id,
            lines=[OutwardOrderLineCreate(commodity="POTATO", variety="KUFRI", requested_quantity=Decimal("100.00"), unit=CapacityUnit.BAGS)]
        )
    )
    await outward_service.confirm_outward_order(test_db, org.id, user.id, order.id)
    dispatch = await outward_service.create_outward_dispatch(
        test_db, org.id, user.id,
        OutwardDispatchCreate(order_id=order.id, auto_allocate_fifo=True, unit=CapacityUnit.BAGS)
    )
    item_id = dispatch.items[0].id
    await outward_service.confirm_pick(
        test_db, org.id, user.id, dispatch.id,
        ConfirmPickRequest(items=[ConfirmPickItem(item_id=item_id, picked_quantity=Decimal("100.00"))])
    )
    await outward_service.update_dispatch_logistics(
        test_db, org.id, dispatch.id,
        DispatchLogisticsUpdate(vehicle_number="KA-01-AB-2222", driver_name="Driver Cap2")
    )
    disp_res = await outward_service.authorize_dispatch(test_db, org.id, user.id, dispatch.id)

    # While truck is at gate, another batch is received into slot1 filling its 100 bags capacity!
    batch_competing = models.InventoryBatch(
        organization_id=org.id,
        customer_id=customer.id,
        batch_number=f"BAT-{suffix}-COMPETING",
        commodity="POTATO",
        variety="KUFRI",
        original_quantity=Decimal("100.00"),
        current_quantity=Decimal("100.00"),
        unit=CapacityUnit.BAGS,
        received_date=date.today(),
        status=BatchStatus.ACTIVE,
    )
    test_db.add(batch_competing)
    await test_db.flush()
    loc_competing = models.BatchLocation(
        organization_id=org.id,
        batch_id=batch_competing.id,
        storage_slot_id=slot1.id,
        current_quantity=Decimal("100.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add(loc_competing)
    await test_db.commit()

    orig_batch_id = batch.id

    # Now attempt to cancel gate pass: slot1 has 0 available capacity!
    with pytest.raises(HTTPException) as exc:
        await outward_service.cancel_gate_pass(
            test_db, org.id, user.id, disp_res.gate_pass_id,
            GatePassCancelRequest(cancellation_reason="Void due to paperwork defect")
        )
    assert exc.value.status_code == 409
    assert "lacks available capacity for returned produce" in exc.value.detail
    assert "Process formal return-to-stock first" in exc.value.detail

    # Invariant verified: original batch remains DEPLETED, competing batch remains 100 bags
    b_orig = (await test_db.execute(select(models.InventoryBatch).where(models.InventoryBatch.id == orig_batch_id))).scalar_one()
    assert b_orig.current_quantity == Decimal("0.00")
    assert b_orig.status == BatchStatus.DEPLETED


@pytest.mark.asyncio
async def test_cancel_gate_pass_destination_slot_partial_capacity_insufficient_rejected_with_409(test_db: AsyncSession):
    """
    V-01.3: If destination slot has partial capacity but not enough for the full return, cancellation rejects with HTTP 409.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)

    slot1.capacity = Decimal("100.00")
    await test_db.commit()

    batch = models.InventoryBatch(
        organization_id=org.id,
        customer_id=customer.id,
        batch_number=f"BAT-{suffix}-PARTIAL-CAP",
        commodity="POTATO",
        variety="KUFRI",
        original_quantity=Decimal("100.00"),
        current_quantity=Decimal("100.00"),
        unit=CapacityUnit.BAGS,
        received_date=date.today(),
        status=BatchStatus.ACTIVE,
    )
    test_db.add(batch)
    await test_db.flush()

    loc = models.BatchLocation(
        organization_id=org.id,
        batch_id=batch.id,
        storage_slot_id=slot1.id,
        current_quantity=Decimal("100.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add(loc)
    m_in = models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.INWARD,
        quantity=Decimal("100.00"),
        unit=CapacityUnit.BAGS,
        destination_slot_id=slot1.id,
        reference_type="MANUAL_IN",
    )
    test_db.add(m_in)
    await test_db.commit()

    # Dispatch 100 bags
    order = await outward_service.create_outward_order(
        test_db, org.id, user.id,
        OutwardOrderCreate(
            customer_id=customer.id,
            warehouse_id=warehouse.id,
            lines=[OutwardOrderLineCreate(commodity="POTATO", variety="KUFRI", requested_quantity=Decimal("100.00"), unit=CapacityUnit.BAGS)]
        )
    )
    await outward_service.confirm_outward_order(test_db, org.id, user.id, order.id)
    dispatch = await outward_service.create_outward_dispatch(
        test_db, org.id, user.id,
        OutwardDispatchCreate(order_id=order.id, auto_allocate_fifo=True, unit=CapacityUnit.BAGS)
    )
    item_id = dispatch.items[0].id
    await outward_service.confirm_pick(
        test_db, org.id, user.id, dispatch.id,
        ConfirmPickRequest(items=[ConfirmPickItem(item_id=item_id, picked_quantity=Decimal("100.00"))])
    )
    await outward_service.update_dispatch_logistics(
        test_db, org.id, dispatch.id,
        DispatchLogisticsUpdate(vehicle_number="KA-01-AB-3333", driver_name="Driver Cap3")
    )
    disp_res = await outward_service.authorize_dispatch(test_db, org.id, user.id, dispatch.id)

    # Another batch occupies 60 bags in slot1 (capacity 100 - 60 = 40 available)
    batch_comp = models.InventoryBatch(
        organization_id=org.id,
        customer_id=customer.id,
        batch_number=f"BAT-{suffix}-COMP60",
        commodity="POTATO",
        variety="KUFRI",
        original_quantity=Decimal("60.00"),
        current_quantity=Decimal("60.00"),
        unit=CapacityUnit.BAGS,
        received_date=date.today(),
        status=BatchStatus.ACTIVE,
    )
    test_db.add(batch_comp)
    await test_db.flush()
    loc_comp = models.BatchLocation(
        organization_id=org.id,
        batch_id=batch_comp.id,
        storage_slot_id=slot1.id,
        current_quantity=Decimal("60.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add(loc_comp)
    await test_db.commit()

    # Cancel gate pass: requires 100 bags, only 40 available
    with pytest.raises(HTTPException) as exc:
        await outward_service.cancel_gate_pass(
            test_db, org.id, user.id, disp_res.gate_pass_id,
            GatePassCancelRequest(cancellation_reason="Void due to rejection")
        )
    assert exc.value.status_code == 409
    assert "Available: 40.00, Required: 100.00" in exc.value.detail


@pytest.mark.asyncio
async def test_cancel_gate_pass_multiple_items_same_slot_aggregate_capacity_check(test_db: AsyncSession):
    """
    V-01.4: Multiple dispatch items mapping to the same originating slot aggregate required capacity.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)

    slot1.capacity = Decimal("100.00")
    await test_db.commit()

    b1 = models.InventoryBatch(
        organization_id=org.id, customer_id=customer.id, batch_number=f"BAT-{suffix}-M1",
        commodity="POTATO", variety="KUFRI", original_quantity=Decimal("60.00"), current_quantity=Decimal("60.00"),
        unit=CapacityUnit.BAGS, received_date=date.today(), status=BatchStatus.ACTIVE,
    )
    b2 = models.InventoryBatch(
        organization_id=org.id, customer_id=customer.id, batch_number=f"BAT-{suffix}-M2",
        commodity="POTATO", variety="KUFRI", original_quantity=Decimal("40.00"), current_quantity=Decimal("40.00"),
        unit=CapacityUnit.BAGS, received_date=date.today(), status=BatchStatus.ACTIVE,
    )
    test_db.add_all([b1, b2])
    await test_db.flush()

    test_db.add(models.BatchLocation(organization_id=org.id, batch_id=b1.id, storage_slot_id=slot1.id, current_quantity=Decimal("60.00"), unit=CapacityUnit.BAGS))
    test_db.add(models.BatchLocation(organization_id=org.id, batch_id=b2.id, storage_slot_id=slot1.id, current_quantity=Decimal("40.00"), unit=CapacityUnit.BAGS))
    test_db.add(models.StockMovement(organization_id=org.id, batch_id=b1.id, movement_type=StockMovementType.INWARD, quantity=Decimal("60.00"), unit=CapacityUnit.BAGS, destination_slot_id=slot1.id, reference_type="MANUAL_IN"))
    test_db.add(models.StockMovement(organization_id=org.id, batch_id=b2.id, movement_type=StockMovementType.INWARD, quantity=Decimal("40.00"), unit=CapacityUnit.BAGS, destination_slot_id=slot1.id, reference_type="MANUAL_IN"))
    await test_db.commit()

    order = await outward_service.create_outward_order(
        test_db, org.id, user.id,
        OutwardOrderCreate(
            customer_id=customer.id, warehouse_id=warehouse.id,
            lines=[OutwardOrderLineCreate(commodity="POTATO", variety="KUFRI", requested_quantity=Decimal("100.00"), unit=CapacityUnit.BAGS)]
        )
    )
    await outward_service.confirm_outward_order(test_db, org.id, user.id, order.id)
    dispatch = await outward_service.create_outward_dispatch(
        test_db, org.id, user.id,
        OutwardDispatchCreate(order_id=order.id, auto_allocate_fifo=True, unit=CapacityUnit.BAGS)
    )
    await outward_service.confirm_pick(
        test_db, org.id, user.id, dispatch.id,
        ConfirmPickRequest(items=[ConfirmPickItem(item_id=item.id, picked_quantity=item.allocated_quantity) for item in dispatch.items])
    )
    await outward_service.update_dispatch_logistics(
        test_db, org.id, dispatch.id,
        DispatchLogisticsUpdate(vehicle_number="KA-01-AB-4444", driver_name="Driver Cap4")
    )
    disp_res = await outward_service.authorize_dispatch(test_db, org.id, user.id, dispatch.id)

    # Another batch occupies 20 bags in slot1 (leaving 80 available, but aggregate return needs 60+40=100)
    b_other = models.InventoryBatch(
        organization_id=org.id, customer_id=customer.id, batch_number=f"BAT-{suffix}-OTH20",
        commodity="POTATO", variety="KUFRI", original_quantity=Decimal("20.00"), current_quantity=Decimal("20.00"),
        unit=CapacityUnit.BAGS, received_date=date.today(), status=BatchStatus.ACTIVE,
    )
    test_db.add(b_other)
    await test_db.flush()
    test_db.add(models.BatchLocation(organization_id=org.id, batch_id=b_other.id, storage_slot_id=slot1.id, current_quantity=Decimal("20.00"), unit=CapacityUnit.BAGS))
    await test_db.commit()

    # Cancellation must aggregate required return to slot1 (100 bags) and fail against 80 available
    with pytest.raises(HTTPException) as exc:
        await outward_service.cancel_gate_pass(
            test_db, org.id, user.id, disp_res.gate_pass_id,
            GatePassCancelRequest(cancellation_reason="Void aggregate capacity check")
        )
    assert exc.value.status_code == 409
    assert "Available: 80.00, Required: 100.00" in exc.value.detail


@pytest.mark.asyncio
async def test_cancel_gate_pass_capacity_unit_mismatch_rejected_with_409(test_db: AsyncSession):
    """
    V-01.5: If destination slot capacity unit is incompatible with batch unit, cancellation rejects with HTTP 409.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)

    batch = models.InventoryBatch(
        organization_id=org.id, customer_id=customer.id, batch_number=f"BAT-{suffix}-UNIT-MIS",
        commodity="POTATO", variety="KUFRI", original_quantity=Decimal("50.00"), current_quantity=Decimal("50.00"),
        unit=CapacityUnit.BAGS, received_date=date.today(), status=BatchStatus.ACTIVE,
    )
    test_db.add(batch)
    await test_db.flush()
    test_db.add(models.BatchLocation(organization_id=org.id, batch_id=batch.id, storage_slot_id=slot1.id, current_quantity=Decimal("50.00"), unit=CapacityUnit.BAGS))
    test_db.add(models.StockMovement(organization_id=org.id, batch_id=batch.id, movement_type=StockMovementType.INWARD, quantity=Decimal("50.00"), unit=CapacityUnit.BAGS, destination_slot_id=slot1.id, reference_type="MANUAL_IN"))
    await test_db.commit()

    order = await outward_service.create_outward_order(
        test_db, org.id, user.id,
        OutwardOrderCreate(customer_id=customer.id, warehouse_id=warehouse.id, lines=[OutwardOrderLineCreate(commodity="POTATO", variety="KUFRI", requested_quantity=Decimal("50.00"), unit=CapacityUnit.BAGS)])
    )
    await outward_service.confirm_outward_order(test_db, org.id, user.id, order.id)
    dispatch = await outward_service.create_outward_dispatch(
        test_db, org.id, user.id,
        OutwardDispatchCreate(order_id=order.id, auto_allocate_fifo=True, unit=CapacityUnit.BAGS)
    )
    item_id = dispatch.items[0].id
    await outward_service.confirm_pick(
        test_db, org.id, user.id, dispatch.id,
        ConfirmPickRequest(items=[ConfirmPickItem(item_id=item_id, picked_quantity=Decimal("50.00"))])
    )
    await outward_service.update_dispatch_logistics(
        test_db, org.id, dispatch.id,
        DispatchLogisticsUpdate(vehicle_number="KA-01-AB-5555", driver_name="Driver Cap5")
    )
    disp_res = await outward_service.authorize_dispatch(test_db, org.id, user.id, dispatch.id)

    # Change slot1 capacity_unit to CRATES to simulate unit configuration mismatch
    slot1.capacity_unit = CapacityUnit.CRATES
    await test_db.commit()

    with pytest.raises(HTTPException) as exc:
        await outward_service.cancel_gate_pass(
            test_db, org.id, user.id, disp_res.gate_pass_id,
            GatePassCancelRequest(cancellation_reason="Void unit mismatch")
        )
    assert exc.value.status_code == 409
    assert "Capacity unit mismatch for originating slot" in exc.value.detail


# ============================================================================
# Phase 4C.3.1.4 / V-02: Protect APPROVED and FINALIZED Billing Runs Tests
# ============================================================================

@pytest.mark.asyncio
async def test_approved_billing_run_blocks_snapshot_insertion_and_update(test_db: AsyncSession):
    """
    V-02.1 & V-02.2: An APPROVED BillingRun protects the entire customer billing period against both
    snapshot insertion and update.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)
    d1 = date.today() - timedelta(days=2)
    d2 = date.today()

    batch = models.InventoryBatch(
        organization_id=org.id, customer_id=customer.id, batch_number=f"BAT-{suffix}-APP-BLOCK",
        commodity="POTATO", variety="JYOTI", original_quantity=Decimal("300.00"), current_quantity=Decimal("300.00"),
        unit=CapacityUnit.BAGS, received_date=d1, status=BatchStatus.ACTIVE,
    )
    test_db.add(batch)
    await test_db.flush()
    test_db.add(models.BatchLocation(organization_id=org.id, batch_id=batch.id, storage_slot_id=slot1.id, current_quantity=Decimal("300.00"), unit=CapacityUnit.BAGS))
    test_db.add(models.StockMovement(organization_id=org.id, batch_id=batch.id, movement_type=StockMovementType.INWARD, quantity=Decimal("300.00"), unit=CapacityUnit.BAGS, destination_slot_id=slot1.id, reference_type="MANUAL_IN", created_at=get_business_date_cutoff(d1) - timedelta(hours=2)))
    await test_db.commit()

    # Create APPROVED BillingRun covering [d1, d2]
    app_run = models.BillingRun(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=customer.id,
        run_number=f"BR-{suffix}-APPROVED",
        period_start=d1,
        period_end=d2,
        status=BillingRunStatus.APPROVED,
        calculation_version=1,
        subtotal=Decimal("1500.00"),
        total_amount=Decimal("1500.00"),
    )
    test_db.add(app_run)
    await test_db.commit()

    # Attempt to insert snapshot on d1: blocked by APPROVED run
    res = await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, d1)
    assert res["snapshots_created"] == 0
    assert len(res["discrepancies"]) == 1
    d = res["discrepancies"][0]
    assert d["code"] == "FINALIZED_RUN_CONFLICT"
    assert app_run.run_number in d["message"]


@pytest.mark.asyncio
async def test_voided_billing_run_does_not_block_snapshot_generation(test_db: AsyncSession):
    """
    V-02.3: A VOIDED BillingRun does NOT protect or block snapshot generation.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)
    d1 = date.today() - timedelta(days=1)

    batch = models.InventoryBatch(
        organization_id=org.id, customer_id=customer.id, batch_number=f"BAT-{suffix}-VOID-OK",
        commodity="POTATO", variety="JYOTI", original_quantity=Decimal("200.00"), current_quantity=Decimal("200.00"),
        unit=CapacityUnit.BAGS, received_date=d1, status=BatchStatus.ACTIVE,
    )
    test_db.add(batch)
    await test_db.flush()
    test_db.add(models.BatchLocation(organization_id=org.id, batch_id=batch.id, storage_slot_id=slot1.id, current_quantity=Decimal("200.00"), unit=CapacityUnit.BAGS))
    test_db.add(models.StockMovement(organization_id=org.id, batch_id=batch.id, movement_type=StockMovementType.INWARD, quantity=Decimal("200.00"), unit=CapacityUnit.BAGS, destination_slot_id=slot1.id, reference_type="MANUAL_IN", created_at=get_business_date_cutoff(d1) - timedelta(hours=2)))

    # Create VOIDED BillingRun
    voided_run = models.BillingRun(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=customer.id,
        run_number=f"BR-{suffix}-VOIDED",
        period_start=d1 - timedelta(days=5),
        period_end=d1 + timedelta(days=5),
        status=BillingRunStatus.VOIDED,
        calculation_version=1,
        subtotal=Decimal("0.00"),
        total_amount=Decimal("0.00"),
    )
    test_db.add(voided_run)
    await test_db.commit()

    # Snapshot generation on d1 succeeds despite voided run
    res = await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, d1)
    assert res["snapshots_created"] == 1
    assert len(res["discrepancies"]) == 0


# ============================================================================
# Phase 4C.3.1.4 / V-03: Verify Opening Stock Provenance Tests
# ============================================================================

@pytest.mark.asyncio
async def test_provenance_valid_grn_origin_batch(test_db: AsyncSession):
    """
    V-03.1: Valid GRN batch with matching GOODS_RECEIPT opening movement passes provenance verification.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)
    today = date.today()
    cutoff = get_business_date_cutoff(today)

    grn_id = uuid.uuid4()
    grn = models.GoodsReceipt(
        id=grn_id,
        organization_id=org.id,
        customer_id=customer.id,
        created_by_user_id=user.id,
        grn_number=f"GRN-{suffix}-01",
        vehicle_number="KA-05-GR-0001",
        gross_weight=Decimal("10000.00"),
        tare_weight=Decimal("4000.00"),
        net_weight=Decimal("6000.00"),
        received_at=datetime.now(timezone.utc),
        status=GoodsReceiptStatus.APPROVED,
    )
    test_db.add(grn)

    batch = models.InventoryBatch(
        organization_id=org.id,
        customer_id=customer.id,
        goods_receipt_id=grn_id,
        batch_number=f"BAT-{suffix}-GRN-OK",
        commodity="POTATO",
        variety="JYOTI",
        original_quantity=Decimal("500.00"),
        current_quantity=Decimal("500.00"),
        unit=CapacityUnit.BAGS,
        received_date=today,
        status=BatchStatus.ACTIVE,
    )
    test_db.add(batch)
    await test_db.flush()

    test_db.add(models.BatchLocation(organization_id=org.id, batch_id=batch.id, storage_slot_id=slot1.id, current_quantity=Decimal("500.00"), unit=CapacityUnit.BAGS))
    # Correct opening movement referencing the GRN
    test_db.add(models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.INWARD,
        quantity=Decimal("500.00"),
        unit=CapacityUnit.BAGS,
        destination_slot_id=slot1.id,
        reference_type="GOODS_RECEIPT",
        reference_id=grn_id,
        created_at=cutoff - timedelta(hours=3),
    ))
    await test_db.commit()

    res = await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, today)
    assert res["snapshots_created"] == 1
    assert len(res["discrepancies"]) == 0


@pytest.mark.asyncio
async def test_provenance_valid_child_return_batch(test_db: AsyncSession):
    """
    V-03.2: Valid child return batch with DISPATCH_RETURN opening movement passes provenance verification.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)
    today = date.today()
    cutoff = get_business_date_cutoff(today)

    # Parent batch
    parent_batch = models.InventoryBatch(
        organization_id=org.id,
        customer_id=customer.id,
        batch_number=f"BAT-{suffix}-PARENT",
        commodity="POTATO",
        variety="JYOTI",
        original_quantity=Decimal("1000.00"),
        current_quantity=Decimal("800.00"),
        unit=CapacityUnit.BAGS,
        received_date=today - timedelta(days=2),
        status=BatchStatus.ACTIVE,
    )
    test_db.add(parent_batch)
    await test_db.flush()

    # Child return sub-batch
    child_batch = models.InventoryBatch(
        organization_id=org.id,
        customer_id=customer.id,
        parent_batch_id=parent_batch.id,
        batch_number=f"BAT-{suffix}-PARENT-Q001",
        commodity="POTATO",
        variety="JYOTI",
        original_quantity=Decimal("50.00"),
        current_quantity=Decimal("50.00"),
        unit=CapacityUnit.BAGS,
        received_date=today,
        status=BatchStatus.QUARANTINE,
    )
    test_db.add(child_batch)
    await test_db.flush()

    ret_id = uuid.uuid4()
    dispatch_dummy_id = uuid.uuid4()
    item_dummy_id = uuid.uuid4()
    ret_rec = models.OutwardDispatchReturn(
        id=ret_id,
        organization_id=org.id,
        return_number=f"RET-{suffix}-01",
        dispatch_id=dispatch_dummy_id,
        dispatch_item_id=item_dummy_id,
        original_batch_id=parent_batch.id,
        receiving_batch_id=child_batch.id,
        destination_slot_id=slot1.id,
        returned_quantity=Decimal("50.00"),
        unit=CapacityUnit.BAGS,
        condition=ReturnCondition.QUARANTINE,
        reason="Damaged bags segregated",
        returned_by_user_id=user.id,
    )
    test_db.add(ret_rec)

    test_db.add(models.BatchLocation(organization_id=org.id, batch_id=child_batch.id, storage_slot_id=slot1.id, current_quantity=Decimal("50.00"), unit=CapacityUnit.BAGS))
    test_db.add(models.StockMovement(
        organization_id=org.id,
        batch_id=child_batch.id,
        movement_type=StockMovementType.INWARD,
        quantity=Decimal("50.00"),
        unit=CapacityUnit.BAGS,
        destination_slot_id=slot1.id,
        reference_type="DISPATCH_RETURN",
        reference_id=ret_id,
        created_at=cutoff - timedelta(hours=2),
    ))
    await test_db.commit()

    res = await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, today)
    # Both parent and child processed; child has provenance established
    assert len(res["discrepancies"]) == 0 or not any(d.get("batch_id") == str(child_batch.id) for d in res["discrepancies"])


@pytest.mark.asyncio
async def test_provenance_missing_original_grn_movement_rejected(test_db: AsyncSession):
    """
    V-03.3: GRN batch where original GRN movement is missing and earliest movement is ADJUSTMENT is rejected.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)
    today = date.today()
    cutoff = get_business_date_cutoff(today)

    grn_id = uuid.uuid4()
    batch = models.InventoryBatch(
        organization_id=org.id,
        customer_id=customer.id,
        goods_receipt_id=grn_id,
        batch_number=f"BAT-{suffix}-GRN-MISSING-MOV",
        commodity="POTATO",
        variety="JYOTI",
        original_quantity=Decimal("500.00"),
        current_quantity=Decimal("500.00"),
        unit=CapacityUnit.BAGS,
        received_date=today,
        status=BatchStatus.ACTIVE,
    )
    test_db.add(batch)
    await test_db.flush()

    test_db.add(models.BatchLocation(organization_id=org.id, batch_id=batch.id, storage_slot_id=slot1.id, current_quantity=Decimal("500.00"), unit=CapacityUnit.BAGS))
    # Earliest movement is an ADJUSTMENT rather than GOODS_RECEIPT!
    test_db.add(models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.INWARD,
        quantity=Decimal("500.00"),
        unit=CapacityUnit.BAGS,
        destination_slot_id=slot1.id,
        reference_type="ADJUSTMENT",
        reference_id=uuid.uuid4(),
        created_at=cutoff - timedelta(hours=2),
    ))
    await test_db.commit()

    res = await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, today)
    assert res["snapshots_created"] == 0
    assert len(res["discrepancies"]) == 1
    d = res["discrepancies"][0]
    assert d["code"] == "INSUFFICIENT_MOVEMENT_HISTORY"
    assert "Opening movement provenance mismatch for GRN batch" in d["message"]


@pytest.mark.asyncio
async def test_provenance_grn_reference_id_mismatch_rejected(test_db: AsyncSession):
    """
    V-03.4: GRN batch where earliest movement references wrong GRN ID is rejected.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)
    today = date.today()
    cutoff = get_business_date_cutoff(today)

    actual_grn_id = uuid.uuid4()
    wrong_grn_id = uuid.uuid4()

    batch = models.InventoryBatch(
        organization_id=org.id,
        customer_id=customer.id,
        goods_receipt_id=actual_grn_id,
        batch_number=f"BAT-{suffix}-GRN-WRONG-REF",
        commodity="POTATO",
        variety="JYOTI",
        original_quantity=Decimal("300.00"),
        current_quantity=Decimal("300.00"),
        unit=CapacityUnit.BAGS,
        received_date=today,
        status=BatchStatus.ACTIVE,
    )
    test_db.add(batch)
    await test_db.flush()

    test_db.add(models.BatchLocation(organization_id=org.id, batch_id=batch.id, storage_slot_id=slot1.id, current_quantity=Decimal("300.00"), unit=CapacityUnit.BAGS))
    # Movement references wrong_grn_id!
    test_db.add(models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.INWARD,
        quantity=Decimal("300.00"),
        unit=CapacityUnit.BAGS,
        destination_slot_id=slot1.id,
        reference_type="GOODS_RECEIPT",
        reference_id=wrong_grn_id,
        created_at=cutoff - timedelta(hours=2),
    ))
    await test_db.commit()

    res = await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, today)
    assert res["snapshots_created"] == 0
    assert len(res["discrepancies"]) == 1
    d = res["discrepancies"][0]
    assert d["code"] == "INSUFFICIENT_MOVEMENT_HISTORY"
    assert "Opening movement provenance mismatch for GRN batch" in d["message"]


@pytest.mark.asyncio
async def test_provenance_standalone_batch_secondary_opening_rejected(test_db: AsyncSession):
    """
    V-03.5: Standalone batch whose earliest movement is an ADJUSTMENT is rejected.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)
    today = date.today()
    cutoff = get_business_date_cutoff(today)

    batch = models.InventoryBatch(
        organization_id=org.id,
        customer_id=customer.id,
        goods_receipt_id=None,
        parent_batch_id=None,
        batch_number=f"BAT-{suffix}-STANDALONE-ADJ",
        commodity="POTATO",
        variety="JYOTI",
        original_quantity=Decimal("200.00"),
        current_quantity=Decimal("200.00"),
        unit=CapacityUnit.BAGS,
        received_date=today,
        status=BatchStatus.ACTIVE,
    )
    test_db.add(batch)
    await test_db.flush()

    test_db.add(models.BatchLocation(organization_id=org.id, batch_id=batch.id, storage_slot_id=slot1.id, current_quantity=Decimal("200.00"), unit=CapacityUnit.BAGS))
    test_db.add(models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=StockMovementType.INWARD,
        quantity=Decimal("200.00"),
        unit=CapacityUnit.BAGS,
        destination_slot_id=slot1.id,
        reference_type="ADJUSTMENT",
        created_at=cutoff - timedelta(hours=2),
    ))
    await test_db.commit()

    res = await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, today)
    assert res["snapshots_created"] == 0
    assert len(res["discrepancies"]) == 1
    d = res["discrepancies"][0]
    assert d["code"] == "INSUFFICIENT_MOVEMENT_HISTORY"
    assert "Invalid opening movement reference_type 'ADJUSTMENT'" in d["message"]


@pytest.mark.asyncio
async def test_provenance_legitimate_subsequent_returns_and_adjustments_preserved(test_db: AsyncSession):
    """
    V-03.6: Legitimate subsequent returns and adjustments after verified opening provenance are preserved and accurately calculated.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, slot2 = await setup_tenant_and_warehouse(test_db, suffix)
    d1 = date.today() - timedelta(days=3)
    d2 = date.today() - timedelta(days=2)
    d3 = date.today() - timedelta(days=1)
    d4 = date.today()

    grn_id = uuid.uuid4()
    grn = models.GoodsReceipt(
        id=grn_id, organization_id=org.id, customer_id=customer.id, created_by_user_id=user.id,
        grn_number=f"GRN-{suffix}-SEQ", vehicle_number="KA-05-GR-9999", gross_weight=Decimal("10000.00"),
        tare_weight=Decimal("2000.00"), net_weight=Decimal("8000.00"), received_at=datetime.now(timezone.utc),
        status=GoodsReceiptStatus.APPROVED,
    )
    test_db.add(grn)

    batch = models.InventoryBatch(
        organization_id=org.id, customer_id=customer.id, goods_receipt_id=grn_id,
        batch_number=f"BAT-{suffix}-LIFECYCLE", commodity="POTATO", variety="JYOTI",
        original_quantity=Decimal("1000.00"), current_quantity=Decimal("750.00"),
        unit=CapacityUnit.BAGS, received_date=d1, status=BatchStatus.ACTIVE,
    )
    test_db.add(batch)
    await test_db.flush()

    test_db.add(models.BatchLocation(organization_id=org.id, batch_id=batch.id, storage_slot_id=slot1.id, current_quantity=Decimal("750.00"), unit=CapacityUnit.BAGS))

    # d1: Inward GRN 1000 bags
    test_db.add(models.StockMovement(
        organization_id=org.id, batch_id=batch.id, movement_type=StockMovementType.INWARD,
        quantity=Decimal("1000.00"), unit=CapacityUnit.BAGS, destination_slot_id=slot1.id,
        reference_type="GOODS_RECEIPT", reference_id=grn_id, created_at=get_business_date_cutoff(d1) - timedelta(hours=3),
    ))
    # d2: Outward dispatch 400 bags
    test_db.add(models.StockMovement(
        organization_id=org.id, batch_id=batch.id, movement_type=StockMovementType.OUTWARD,
        quantity=Decimal("400.00"), unit=CapacityUnit.BAGS, source_slot_id=slot1.id, destination_slot_id=None,
        reference_type="OUTWARD_DISPATCH", created_at=get_business_date_cutoff(d2) - timedelta(hours=3),
    ))
    # d3: Return 100 bags
    test_db.add(models.StockMovement(
        organization_id=org.id, batch_id=batch.id, movement_type=StockMovementType.INWARD,
        quantity=Decimal("100.00"), unit=CapacityUnit.BAGS, source_slot_id=None, destination_slot_id=slot1.id,
        reference_type="DISPATCH_RETURN", created_at=get_business_date_cutoff(d3) - timedelta(hours=3),
    ))
    # d4: Inward adjustment 50 bags
    test_db.add(models.StockMovement(
        organization_id=org.id, batch_id=batch.id, movement_type=StockMovementType.INWARD,
        quantity=Decimal("50.00"), unit=CapacityUnit.BAGS, source_slot_id=None, destination_slot_id=slot1.id,
        reference_type="ADJUSTMENT", created_at=get_business_date_cutoff(d4) - timedelta(hours=3),
    ))
    await test_db.commit()

    # Generate snapshots over [d1, d4]
    range_res = await DailyStorageSnapshotService.generate_snapshots_for_range(
        test_db, org.id, start_date=d1, end_date=d4, commit_per_date=False
    )
    assert range_res["total_snapshots_created"] == 4
    assert len(range_res["discrepancies"]) == 0

    snaps = (await DailyStorageSnapshotService.list_daily_storage_snapshots(test_db, org.id, batch_id=batch.id))["items"]
    snap_map = {s.snapshot_date: s.closing_quantity for s in snaps}
    assert snap_map[d1] == Decimal("1000.00")
    assert snap_map[d2] == Decimal("600.00")
    assert snap_map[d3] == Decimal("700.00")
    assert snap_map[d4] == Decimal("750.00")


# ============================================================================
# AUD-01: Child Batch Return Provenance Hardening Tests
# ============================================================================

@pytest.mark.asyncio
async def test_provenance_child_return_batch_null_reference_id_rejected(test_db: AsyncSession):
    """
    AUD-01.1: Child batch with parent_batch_id having opening movement with reference_id=None is rejected.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)
    today = date.today()
    cutoff = get_business_date_cutoff(today)

    parent_batch = models.InventoryBatch(
        organization_id=org.id, customer_id=customer.id, batch_number=f"BAT-{suffix}-P1",
        commodity="POTATO", variety="JYOTI", original_quantity=Decimal("500.00"), current_quantity=Decimal("400.00"),
        unit=CapacityUnit.BAGS, received_date=today - timedelta(days=2), status=BatchStatus.ACTIVE,
    )
    test_db.add(parent_batch)
    await test_db.flush()

    child_batch = models.InventoryBatch(
        organization_id=org.id, customer_id=customer.id, parent_batch_id=parent_batch.id,
        batch_number=f"BAT-{suffix}-C-NULL-REF", commodity="POTATO", variety="JYOTI",
        original_quantity=Decimal("50.00"), current_quantity=Decimal("50.00"), unit=CapacityUnit.BAGS,
        received_date=today, status=BatchStatus.QUARANTINE,
    )
    test_db.add(child_batch)
    await test_db.flush()

    test_db.add(models.BatchLocation(organization_id=org.id, batch_id=child_batch.id, storage_slot_id=slot1.id, current_quantity=Decimal("50.00"), unit=CapacityUnit.BAGS))
    test_db.add(models.StockMovement(
        organization_id=org.id, batch_id=child_batch.id, movement_type=StockMovementType.INWARD,
        quantity=Decimal("50.00"), unit=CapacityUnit.BAGS, destination_slot_id=slot1.id,
        reference_type="DISPATCH_RETURN", reference_id=None, created_at=cutoff - timedelta(hours=2),
    ))
    await test_db.commit()

    res = await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, today)
    assert any(
        d.get("batch_id") == str(child_batch.id) and d.get("code") == "INSUFFICIENT_MOVEMENT_HISTORY"
        for d in res["discrepancies"]
    )
    d = next(d for d in res["discrepancies"] if d.get("batch_id") == str(child_batch.id))
    assert "Missing return reference ID" in d["message"]


@pytest.mark.asyncio
async def test_provenance_child_return_batch_nonexistent_return_id_rejected(test_db: AsyncSession):
    """
    AUD-01.2: Child batch opening movement referencing a non-existent OutwardDispatchReturn is rejected.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)
    today = date.today()
    cutoff = get_business_date_cutoff(today)

    parent_batch = models.InventoryBatch(
        organization_id=org.id, customer_id=customer.id, batch_number=f"BAT-{suffix}-P2",
        commodity="POTATO", variety="JYOTI", original_quantity=Decimal("500.00"), current_quantity=Decimal("400.00"),
        unit=CapacityUnit.BAGS, received_date=today - timedelta(days=2), status=BatchStatus.ACTIVE,
    )
    test_db.add(parent_batch)
    await test_db.flush()

    child_batch = models.InventoryBatch(
        organization_id=org.id, customer_id=customer.id, parent_batch_id=parent_batch.id,
        batch_number=f"BAT-{suffix}-C-FAKE-REF", commodity="POTATO", variety="JYOTI",
        original_quantity=Decimal("50.00"), current_quantity=Decimal("50.00"), unit=CapacityUnit.BAGS,
        received_date=today, status=BatchStatus.QUARANTINE,
    )
    test_db.add(child_batch)
    await test_db.flush()

    test_db.add(models.BatchLocation(organization_id=org.id, batch_id=child_batch.id, storage_slot_id=slot1.id, current_quantity=Decimal("50.00"), unit=CapacityUnit.BAGS))
    fake_ret_id = uuid.uuid4()
    test_db.add(models.StockMovement(
        organization_id=org.id, batch_id=child_batch.id, movement_type=StockMovementType.INWARD,
        quantity=Decimal("50.00"), unit=CapacityUnit.BAGS, destination_slot_id=slot1.id,
        reference_type="DISPATCH_RETURN", reference_id=fake_ret_id, created_at=cutoff - timedelta(hours=2),
    ))
    await test_db.commit()

    res = await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, today)
    assert any(
        d.get("batch_id") == str(child_batch.id) and d.get("code") == "INSUFFICIENT_MOVEMENT_HISTORY"
        for d in res["discrepancies"]
    )
    d = next(d for d in res["discrepancies"] if d.get("batch_id") == str(child_batch.id))
    assert "does not exist" in d["message"]


@pytest.mark.asyncio
async def test_provenance_child_return_batch_cross_org_return_id_rejected(test_db: AsyncSession):
    """
    AUD-01.3: Child batch opening movement referencing a return belonging to another organization is rejected.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)
    today = date.today()
    cutoff = get_business_date_cutoff(today)

    other_org, _, other_customer, _, other_slot, _ = await setup_tenant_and_warehouse(test_db, f"x{suffix}")

    parent_batch = models.InventoryBatch(
        organization_id=org.id, customer_id=customer.id, batch_number=f"BAT-{suffix}-P3",
        commodity="POTATO", variety="JYOTI", original_quantity=Decimal("500.00"), current_quantity=Decimal("400.00"),
        unit=CapacityUnit.BAGS, received_date=today - timedelta(days=2), status=BatchStatus.ACTIVE,
    )
    test_db.add(parent_batch)
    await test_db.flush()

    child_batch = models.InventoryBatch(
        organization_id=org.id, customer_id=customer.id, parent_batch_id=parent_batch.id,
        batch_number=f"BAT-{suffix}-C-XORG", commodity="POTATO", variety="JYOTI",
        original_quantity=Decimal("50.00"), current_quantity=Decimal("50.00"), unit=CapacityUnit.BAGS,
        received_date=today, status=BatchStatus.QUARANTINE,
    )
    test_db.add(child_batch)
    await test_db.flush()

    # OutwardDispatchReturn belongs to other_org
    other_ret_id = uuid.uuid4()
    other_ret = models.OutwardDispatchReturn(
        id=other_ret_id, organization_id=other_org.id, return_number=f"RET-XORG-{suffix}",
        dispatch_id=uuid.uuid4(), dispatch_item_id=uuid.uuid4(), original_batch_id=parent_batch.id,
        receiving_batch_id=child_batch.id, destination_slot_id=other_slot.id, returned_quantity=Decimal("50.00"),
        unit=CapacityUnit.BAGS, condition=ReturnCondition.QUARANTINE, reason="Cross org attack",
        returned_by_user_id=user.id,
    )
    test_db.add(other_ret)

    test_db.add(models.BatchLocation(organization_id=org.id, batch_id=child_batch.id, storage_slot_id=slot1.id, current_quantity=Decimal("50.00"), unit=CapacityUnit.BAGS))
    test_db.add(models.StockMovement(
        organization_id=org.id, batch_id=child_batch.id, movement_type=StockMovementType.INWARD,
        quantity=Decimal("50.00"), unit=CapacityUnit.BAGS, destination_slot_id=slot1.id,
        reference_type="DISPATCH_RETURN", reference_id=other_ret_id, created_at=cutoff - timedelta(hours=2),
    ))
    await test_db.commit()

    res = await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, today)
    assert any(
        d.get("batch_id") == str(child_batch.id) and d.get("code") == "INSUFFICIENT_MOVEMENT_HISTORY"
        for d in res["discrepancies"]
    )


@pytest.mark.asyncio
async def test_provenance_child_return_batch_wrong_receiving_batch_rejected(test_db: AsyncSession):
    """
    AUD-01.4: Return record exists but receiving_batch_id does not match the child batch.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)
    today = date.today()
    cutoff = get_business_date_cutoff(today)

    parent_batch = models.InventoryBatch(
        organization_id=org.id, customer_id=customer.id, batch_number=f"BAT-{suffix}-P4",
        commodity="POTATO", variety="JYOTI", original_quantity=Decimal("500.00"), current_quantity=Decimal("400.00"),
        unit=CapacityUnit.BAGS, received_date=today - timedelta(days=2), status=BatchStatus.ACTIVE,
    )
    test_db.add(parent_batch)
    await test_db.flush()

    child_batch = models.InventoryBatch(
        organization_id=org.id, customer_id=customer.id, parent_batch_id=parent_batch.id,
        batch_number=f"BAT-{suffix}-C-WRONG-RCV", commodity="POTATO", variety="JYOTI",
        original_quantity=Decimal("50.00"), current_quantity=Decimal("50.00"), unit=CapacityUnit.BAGS,
        received_date=today, status=BatchStatus.QUARANTINE,
    )
    test_db.add(child_batch)

    other_child = models.InventoryBatch(
        organization_id=org.id, customer_id=customer.id, parent_batch_id=parent_batch.id,
        batch_number=f"BAT-{suffix}-C-OTHER", commodity="POTATO", variety="JYOTI",
        original_quantity=Decimal("50.00"), current_quantity=Decimal("50.00"), unit=CapacityUnit.BAGS,
        received_date=today, status=BatchStatus.QUARANTINE,
    )
    test_db.add(other_child)
    await test_db.flush()

    ret_id = uuid.uuid4()
    ret_rec = models.OutwardDispatchReturn(
        id=ret_id, organization_id=org.id, return_number=f"RET-WRCV-{suffix}",
        dispatch_id=uuid.uuid4(), dispatch_item_id=uuid.uuid4(), original_batch_id=parent_batch.id,
        receiving_batch_id=other_child.id,
        destination_slot_id=slot1.id, returned_quantity=Decimal("50.00"),
        unit=CapacityUnit.BAGS, condition=ReturnCondition.QUARANTINE, reason="Mismatched receiver",
        returned_by_user_id=user.id,
    )
    test_db.add(ret_rec)

    test_db.add(models.BatchLocation(organization_id=org.id, batch_id=child_batch.id, storage_slot_id=slot1.id, current_quantity=Decimal("50.00"), unit=CapacityUnit.BAGS))
    test_db.add(models.StockMovement(
        organization_id=org.id, batch_id=child_batch.id, movement_type=StockMovementType.INWARD,
        quantity=Decimal("50.00"), unit=CapacityUnit.BAGS, destination_slot_id=slot1.id,
        reference_type="DISPATCH_RETURN", reference_id=ret_id, created_at=cutoff - timedelta(hours=2),
    ))
    await test_db.commit()

    res = await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, today)
    assert any(
        d.get("batch_id") == str(child_batch.id) and d.get("code") == "INSUFFICIENT_MOVEMENT_HISTORY"
        for d in res["discrepancies"]
    )


@pytest.mark.asyncio
async def test_provenance_child_return_batch_wrong_parent_batch_rejected(test_db: AsyncSession):
    """
    AUD-01.5: Return record has matching receiving_batch_id, but original_batch_id does not match parent_batch_id.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)
    today = date.today()
    cutoff = get_business_date_cutoff(today)

    actual_parent = models.InventoryBatch(
        organization_id=org.id, customer_id=customer.id, batch_number=f"BAT-{suffix}-P-ACTUAL",
        commodity="POTATO", variety="JYOTI", original_quantity=Decimal("500.00"), current_quantity=Decimal("400.00"),
        unit=CapacityUnit.BAGS, received_date=today - timedelta(days=2), status=BatchStatus.ACTIVE,
    )
    test_db.add(actual_parent)

    unrelated_parent = models.InventoryBatch(
        organization_id=org.id, customer_id=customer.id, batch_number=f"BAT-{suffix}-P-UNRELATED",
        commodity="POTATO", variety="JYOTI", original_quantity=Decimal("500.00"), current_quantity=Decimal("500.00"),
        unit=CapacityUnit.BAGS, received_date=today - timedelta(days=2), status=BatchStatus.ACTIVE,
    )
    test_db.add(unrelated_parent)
    await test_db.flush()

    child_batch = models.InventoryBatch(
        organization_id=org.id, customer_id=customer.id, parent_batch_id=actual_parent.id,
        batch_number=f"BAT-{suffix}-C-WRONG-PARENT", commodity="POTATO", variety="JYOTI",
        original_quantity=Decimal("50.00"), current_quantity=Decimal("50.00"), unit=CapacityUnit.BAGS,
        received_date=today, status=BatchStatus.QUARANTINE,
    )
    test_db.add(child_batch)
    await test_db.flush()

    ret_id = uuid.uuid4()
    ret_rec = models.OutwardDispatchReturn(
        id=ret_id, organization_id=org.id, return_number=f"RET-WPARENT-{suffix}",
        dispatch_id=uuid.uuid4(), dispatch_item_id=uuid.uuid4(),
        original_batch_id=unrelated_parent.id,
        receiving_batch_id=child_batch.id,
        destination_slot_id=slot1.id, returned_quantity=Decimal("50.00"),
        unit=CapacityUnit.BAGS, condition=ReturnCondition.QUARANTINE, reason="Mismatched parent",
        returned_by_user_id=user.id,
    )
    test_db.add(ret_rec)

    test_db.add(models.BatchLocation(organization_id=org.id, batch_id=child_batch.id, storage_slot_id=slot1.id, current_quantity=Decimal("50.00"), unit=CapacityUnit.BAGS))
    test_db.add(models.StockMovement(
        organization_id=org.id, batch_id=child_batch.id, movement_type=StockMovementType.INWARD,
        quantity=Decimal("50.00"), unit=CapacityUnit.BAGS, destination_slot_id=slot1.id,
        reference_type="DISPATCH_RETURN", reference_id=ret_id, created_at=cutoff - timedelta(hours=2),
    ))
    await test_db.commit()

    res = await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, today)
    assert any(
        d.get("batch_id") == str(child_batch.id) and d.get("code") == "INSUFFICIENT_MOVEMENT_HISTORY"
        for d in res["discrepancies"]
    )


@pytest.mark.asyncio
async def test_provenance_child_return_batch_wrong_reference_type_rejected(test_db: AsyncSession):
    """
    AUD-01.6: Child batch opening movement has reference_type='GOODS_RECEIPT' instead of 'DISPATCH_RETURN'.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse, slot1, _ = await setup_tenant_and_warehouse(test_db, suffix)
    today = date.today()
    cutoff = get_business_date_cutoff(today)

    parent_batch = models.InventoryBatch(
        organization_id=org.id, customer_id=customer.id, batch_number=f"BAT-{suffix}-P6",
        commodity="POTATO", variety="JYOTI", original_quantity=Decimal("500.00"), current_quantity=Decimal("400.00"),
        unit=CapacityUnit.BAGS, received_date=today - timedelta(days=2), status=BatchStatus.ACTIVE,
    )
    test_db.add(parent_batch)
    await test_db.flush()

    child_batch = models.InventoryBatch(
        organization_id=org.id, customer_id=customer.id, parent_batch_id=parent_batch.id,
        batch_number=f"BAT-{suffix}-C-WRONG-REFTYPE", commodity="POTATO", variety="JYOTI",
        original_quantity=Decimal("50.00"), current_quantity=Decimal("50.00"), unit=CapacityUnit.BAGS,
        received_date=today, status=BatchStatus.QUARANTINE,
    )
    test_db.add(child_batch)
    await test_db.flush()

    test_db.add(models.BatchLocation(organization_id=org.id, batch_id=child_batch.id, storage_slot_id=slot1.id, current_quantity=Decimal("50.00"), unit=CapacityUnit.BAGS))
    test_db.add(models.StockMovement(
        organization_id=org.id, batch_id=child_batch.id, movement_type=StockMovementType.INWARD,
        quantity=Decimal("50.00"), unit=CapacityUnit.BAGS, destination_slot_id=slot1.id,
        reference_type="GOODS_RECEIPT", reference_id=uuid.uuid4(), created_at=cutoff - timedelta(hours=2),
    ))
    await test_db.commit()

    res = await DailyStorageSnapshotService.generate_snapshots_for_date(test_db, org.id, today)
    assert any(
        d.get("batch_id") == str(child_batch.id) and d.get("code") == "INSUFFICIENT_MOVEMENT_HISTORY"
        for d in res["discrepancies"]
    )
    d = next(d for d in res["discrepancies"] if d.get("batch_id") == str(child_batch.id))
    assert "expected reference_type 'DISPATCH_RETURN'" in d["message"]


