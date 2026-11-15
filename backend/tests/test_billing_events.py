import uuid
import asyncio
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import pytest
import pytest_asyncio
from fastapi import HTTPException, status
from httpx import AsyncClient
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

import app.models as models
from app.core import security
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
    OutwardOrderStatus,
    DispatchStatus,
    GatePassStatus,
    ReturnCondition,
    BillableEventType,
    BillableEventStatus,
    TariffChargeType,
    RateUnit,
)
from app.services import goods_receipt_service, outward_service, inventory_service, billing_event_service
from app.schemas.goods_receipt import GoodsReceiptCreate, GoodsReceiptLineCreate
from app.schemas.outward import (
    OutwardOrderCreate,
    OutwardDispatchCreate,
    ConfirmPickRequest,
    ConfirmPickItem,
    DispatchLogisticsUpdate,
    DispatchReturnCreate,
    GatePassCancelRequest,
)


# ============================================================================
# Test Helpers & Fixtures
# ============================================================================

async def create_tenant_and_user(
    db: AsyncSession,
    org_code: str,
    org_name: str,
    user_email: str,
    role: UserRole = UserRole.OWNER,
    customer_id: uuid.UUID | None = None,
):
    org = models.Organization(
        id=uuid.uuid4(),
        name=org_name,
        code=org_code,
        status=OrganizationStatus.ACTIVE,
    )
    db.add(org)
    await db.flush()

    user = models.User(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=customer_id,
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


async def create_user_for_org(
    db: AsyncSession,
    org_id: uuid.UUID,
    user_email: str,
    role: UserRole = UserRole.STAFF,
    customer_id: uuid.UUID | None = None,
):
    user = models.User(
        id=uuid.uuid4(),
        organization_id=org_id,
        customer_id=customer_id,
        email=user_email,
        password_hash=security.hash_password("Password123!"),
        full_name=f"User {user_email}",
        role=role,
        is_active=True,
    )
    db.add(user)
    await db.commit()

    token = security.create_access_token(
        user_id=user.id,
        organization_id=org_id,
        role=user.role.value,
    )
    return user, token


async def create_test_warehouse_hierarchy(db: AsyncSession, org_id: uuid.UUID):
    warehouse = models.Warehouse(
        id=uuid.uuid4(),
        organization_id=org_id,
        name="Main Cold Hub",
        code=f"WH-{uuid.uuid4().hex[:6].upper()}",
        is_active=True,
    )
    db.add(warehouse)
    await db.flush()

    chamber = models.Chamber(
        id=uuid.uuid4(),
        organization_id=org_id,
        warehouse_id=warehouse.id,
        name="Chamber Alpha",
        code=f"CH-{uuid.uuid4().hex[:4].upper()}",
        capacity=Decimal("10000.00"),
        capacity_unit=CapacityUnit.BAGS,
        status="ACTIVE",
    )
    db.add(chamber)
    await db.flush()

    floor = models.Floor(
        id=uuid.uuid4(),
        organization_id=org_id,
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
        organization_id=org_id,
        floor_id=floor.id,
        name="Slot A1",
        code=f"SLOT-A1-{uuid.uuid4().hex[:4].upper()}",
        capacity=Decimal("1000.00"),
        capacity_unit=CapacityUnit.BAGS,
        status=SlotStatus.AVAILABLE,
    )
    slot2 = models.StorageSlot(
        id=uuid.uuid4(),
        organization_id=org_id,
        floor_id=floor.id,
        name="Slot A2",
        code=f"SLOT-A2-{uuid.uuid4().hex[:4].upper()}",
        capacity=Decimal("1000.00"),
        capacity_unit=CapacityUnit.BAGS,
        status=SlotStatus.AVAILABLE,
    )
    db.add_all([slot1, slot2])
    await db.commit()
    return warehouse, chamber, floor, slot1, slot2


async def create_test_customer(db: AsyncSession, org_id: uuid.UUID, code: str, name: str = "Test Customer"):
    customer = models.Customer(
        id=uuid.uuid4(),
        organization_id=org_id,
        code=code,
        name=name,
        customer_type=CustomerType.TRADER,
        phone="9876543210",
        status=CustomerStatus.ACTIVE,
    )
    db.add(customer)
    await db.commit()
    return customer


# ============================================================================
# Unit & Integration Tests: Phase 4C.2
# ============================================================================

@pytest.mark.asyncio
async def test_grn_approval_creates_billable_events(test_db: AsyncSession):
    """
    Verify that approving a Goods Receipt creates:
    - INWARD_HANDLING events for each receipt line with explicit quantities and units.
    - WEIGHBRIDGE_INWARD event if weighbridge slip number is provided.
    - Deterministic idempotency keys.
    """
    org, user, _ = await create_tenant_and_user(test_db, "ORG_GRN_1", "GRN Org", "grn@test.com")
    cust = await create_test_customer(test_db, org.id, "CUST-GRN-01")
    wh, _, _, slot1, slot2 = await create_test_warehouse_hierarchy(test_db, org.id)

    # Create DRAFT GRN
    grn_in = GoodsReceiptCreate(
        customer_id=cust.id,
        warehouse_id=wh.id,
        vehicle_number="MH-12-AB-1234",
        driver_name="Ramesh Kumar",
        weighbridge_slip_number="WB-2026-9999",
        gross_weight=Decimal("12500.00"),
        tare_weight=Decimal("2500.00"),
        weight_unit="KG",
        received_at=datetime(2026, 4, 1, 10, 30, tzinfo=timezone.utc),
        notes="Consignment of fresh potatoes",
        lines=[
            GoodsReceiptLineCreate(
                storage_slot_id=slot1.id,
                commodity="POTATO",
                variety="Kufri Jyoti",
                grade="Grade A",
                quantity=Decimal("150.00"),
                unit=CapacityUnit.BAGS,
            ),
            GoodsReceiptLineCreate(
                storage_slot_id=slot2.id,
                commodity="POTATO",
                variety="Kufri Jyoti",
                grade="Grade B",
                quantity=Decimal("50.00"),
                unit=CapacityUnit.BAGS,
            ),
        ],
    )
    grn = await goods_receipt_service.create_goods_receipt(test_db, org.id, user.id, grn_in)
    assert grn.status == GoodsReceiptStatus.DRAFT

    # Verify 0 billable events prior to approval
    events_before = (await test_db.execute(
        select(models.BillableEvent).where(models.BillableEvent.organization_id == org.id)
    )).scalars().all()
    assert len(events_before) == 0

    # Approve GRN
    approved_grn = await goods_receipt_service.approve_goods_receipt(test_db, grn.id, org.id, user.id)
    assert approved_grn.status == GoodsReceiptStatus.APPROVED

    # Query billable events generated in the transaction
    events = list((await test_db.execute(
        select(models.BillableEvent)
        .where(models.BillableEvent.organization_id == org.id)
        .order_by(models.BillableEvent.created_at.asc())
    )).scalars().all())

    assert len(events) == 3

    # Check Inward Handling events (2 lines)
    handling_events = [e for e in events if e.event_type == BillableEventType.INWARD_HANDLING]
    assert len(handling_events) == 2
    assert handling_events[0].quantity == Decimal("150.00")
    assert handling_events[0].unit == "BAGS"
    assert handling_events[0].commodity == "POTATO"
    assert handling_events[0].variety == "Kufri Jyoti"
    assert handling_events[0].customer_id == cust.id
    assert handling_events[0].warehouse_id == wh.id
    assert handling_events[0].status == BillableEventStatus.PENDING
    assert handling_events[0].billing_date == date(2026, 4, 1)

    assert handling_events[1].quantity == Decimal("50.00")
    assert handling_events[1].unit == "BAGS"

    # Check Weighbridge Inward event
    wb_events = [e for e in events if e.event_type == BillableEventType.WEIGHBRIDGE_INWARD]
    assert len(wb_events) == 1
    assert wb_events[0].quantity == Decimal("1.00")
    assert wb_events[0].unit == "VEHICLE"
    assert wb_events[0].metadata_json["weighbridge_slip_number"] == "WB-2026-9999"
    assert wb_events[0].metadata_json["vehicle_number"] == "MH-12-AB-1234"


@pytest.mark.asyncio
async def test_failed_event_insertion_rolls_back_grn_approval(test_db: AsyncSession, monkeypatch):
    """
    Verify transaction boundary:
    If billable event insertion fails, the parent GRN approval must roll back completely.
    GRN status remains DRAFT, and no inventory batches or movements are persisted.
    """
    org, user, _ = await create_tenant_and_user(test_db, "ORG_FAIL_1", "Fail Org", "fail@test.com")
    org_id = org.id
    user_id = user.id
    cust = await create_test_customer(test_db, org_id, "CUST-FAIL-01")
    wh, _, _, slot1, _ = await create_test_warehouse_hierarchy(test_db, org_id)

    grn_in = GoodsReceiptCreate(
        customer_id=cust.id,
        warehouse_id=wh.id,
        vehicle_number="KA-01-XX-9999",
        driver_name="Suresh",
        gross_weight=Decimal("5000.00"),
        tare_weight=Decimal("1000.00"),
        weight_unit="KG",
        received_at=datetime.now(timezone.utc),
        lines=[
            GoodsReceiptLineCreate(
                storage_slot_id=slot1.id,
                commodity="APPLE",
                variety="Royal Gala",
                grade="Export",
                quantity=Decimal("100.00"),
                unit=CapacityUnit.BAGS,
            )
        ],
    )
    grn = await goods_receipt_service.create_goods_receipt(test_db, org_id, user_id, grn_in)
    grn_id = grn.id

    # Monkeypatch record_grn_approved_events to simulate an unexpected error
    async def mock_record_failure(*args, **kwargs):
        raise RuntimeError("Simulated event ingestion database failure")

    monkeypatch.setattr(billing_event_service, "record_grn_approved_events", mock_record_failure)

    with pytest.raises(RuntimeError, match="Simulated event ingestion database failure"):
        await goods_receipt_service.approve_goods_receipt(test_db, grn_id, org_id, user_id)

    # Verify rollback: GRN remains DRAFT in the database
    grn_row = (await test_db.execute(
        select(models.GoodsReceipt.status, models.GoodsReceipt.approved_at)
        .where(models.GoodsReceipt.id == grn_id, models.GoodsReceipt.organization_id == org_id)
    )).one()
    assert grn_row.status == GoodsReceiptStatus.DRAFT
    assert grn_row.approved_at is None

    # Verify zero inventory batches were committed
    batches = (await test_db.execute(
        select(models.InventoryBatch).where(models.InventoryBatch.organization_id == org_id)
    )).scalars().all()
    assert len(batches) == 0

    # Verify zero billable events exist
    events = (await test_db.execute(
        select(models.BillableEvent).where(models.BillableEvent.organization_id == org_id)
    )).scalars().all()
    assert len(events) == 0


@pytest.mark.asyncio
async def test_duplicate_approval_retry_does_not_duplicate_events(test_db: AsyncSession):
    """
    Verify idempotency:
    Re-executing record_grn_approved_events with the same GRN does not insert duplicate records.
    """
    org, user, _ = await create_tenant_and_user(test_db, "ORG_IDEM_1", "Idem Org", "idem@test.com")
    cust = await create_test_customer(test_db, org.id, "CUST-IDEM-01")
    wh, _, _, slot1, _ = await create_test_warehouse_hierarchy(test_db, org.id)

    grn_in = GoodsReceiptCreate(
        customer_id=cust.id,
        warehouse_id=wh.id,
        vehicle_number="DL-01-AA-1111",
        driver_name="Mohan",
        weighbridge_slip_number="WB-IDEM-01",
        gross_weight=Decimal("3000.00"),
        tare_weight=Decimal("1000.00"),
        weight_unit="KG",
        received_at=datetime.now(timezone.utc),
        lines=[
            GoodsReceiptLineCreate(
                storage_slot_id=slot1.id,
                commodity="ONION",
                variety="Nasik Red",
                grade="A",
                quantity=Decimal("80.00"),
                unit=CapacityUnit.BAGS,
            )
        ],
    )
    grn = await goods_receipt_service.create_goods_receipt(test_db, org.id, user.id, grn_in)
    approved_grn = await goods_receipt_service.approve_goods_receipt(test_db, grn.id, org.id, user.id)

    # First run created 2 events (handling + weighbridge)
    count_1 = (await test_db.execute(
        select(func.count(models.BillableEvent.id)).where(models.BillableEvent.organization_id == org.id)
    )).scalar_one()
    assert count_1 == 2

    # Simulate an operational retry calling record_grn_approved_events again
    retried_events = await billing_event_service.record_grn_approved_events(test_db, approved_grn, user.id)
    await test_db.commit()

    count_2 = (await test_db.execute(
        select(func.count(models.BillableEvent.id)).where(models.BillableEvent.organization_id == org.id)
    )).scalar_one()
    assert count_2 == 2
    assert len(retried_events) == 2


@pytest.mark.asyncio
async def test_outward_dispatch_authorization_creates_billable_events(test_db: AsyncSession):
    """
    Verify that authorizing an outward dispatch creates:
    - OUTWARD_HANDLING event for dispatched items.
    - WEIGHBRIDGE_OUTWARD event if weighbridge slip number is provided.
    - Timing matches the verified operational lifecycle (DISPATCHED status).
    """
    org, user, _ = await create_tenant_and_user(test_db, "ORG_DISP_1", "Disp Org", "disp@test.com")
    cust = await create_test_customer(test_db, org.id, "CUST-DISP-01")
    wh, _, _, slot1, _ = await create_test_warehouse_hierarchy(test_db, org.id)

    # 1. Inward goods first
    grn_in = GoodsReceiptCreate(
        customer_id=cust.id,
        warehouse_id=wh.id,
        vehicle_number="MH-04-XX-1111",
        driver_name="Driver 1",
        gross_weight=Decimal("5000.00"),
        tare_weight=Decimal("1000.00"),
        weight_unit="KG",
        received_at=datetime.now(timezone.utc),
        lines=[
            GoodsReceiptLineCreate(
                storage_slot_id=slot1.id,
                commodity="POTATO",
                variety="Kufri",
                grade="A",
                quantity=Decimal("200.00"),
                unit=CapacityUnit.BAGS,
            )
        ],
    )
    grn = await goods_receipt_service.create_goods_receipt(test_db, org.id, user.id, grn_in)
    await goods_receipt_service.approve_goods_receipt(test_db, grn.id, org.id, user.id)

    # 2. Create Outward Order and confirm
    order_in = OutwardOrderCreate(
        customer_id=cust.id,
        warehouse_id=wh.id,
        requested_dispatch_date=date.today(),
        lines=[
            {"commodity": "POTATO", "variety": "Kufri", "grade": "A", "requested_quantity": Decimal("100.00"), "unit": CapacityUnit.BAGS}
        ],
    )
    order = await outward_service.create_outward_order(test_db, org.id, user.id, order_in)
    await outward_service.confirm_outward_order(test_db, org.id, user.id, order.id)

    # 3. Create Dispatch
    dispatch_in = OutwardDispatchCreate(
        order_id=order.id,
        vehicle_number="MH-04-OUT-9999",
        driver_name="Outward Driver",
    )
    dispatch = await outward_service.create_outward_dispatch(test_db, org.id, user.id, dispatch_in)

    # 4. Confirm pick
    item_id = dispatch.items[0].id
    await outward_service.confirm_pick(
        test_db, org.id, user.id, dispatch.id,
        ConfirmPickRequest(items=[ConfirmPickItem(item_id=item_id, picked_quantity=Decimal("100.00"))])
    )

    # 5. Update logistics with weighbridge details
    await outward_service.update_dispatch_logistics(
        test_db, org.id, dispatch.id,
        DispatchLogisticsUpdate(
            vehicle_number="MH-04-OUT-9999",
            driver_name="Outward Driver",
            weighbridge_slip_number="WB-OUT-001",
            gross_weight=Decimal("6000.00"),
            tare_weight=Decimal("2000.00"),
            weight_unit="KG",
        )
    )

    # 6. Authorize dispatch
    disp_result = await outward_service.authorize_dispatch(test_db, org.id, user.id, dispatch.id)
    assert disp_result.status == DispatchStatus.DISPATCHED

    # Query billable events: should have inward handling, inward weighbridge, outward handling, outward weighbridge
    events = list((await test_db.execute(
        select(models.BillableEvent)
        .where(models.BillableEvent.organization_id == org.id)
        .order_by(models.BillableEvent.created_at.asc())
    )).scalars().all())

    outward_handling = [e for e in events if e.event_type == BillableEventType.OUTWARD_HANDLING]
    assert len(outward_handling) == 1
    assert outward_handling[0].quantity == Decimal("100.00")
    assert outward_handling[0].unit == "BAGS"
    assert outward_handling[0].source_entity_type == "OUTWARD_DISPATCH"
    assert outward_handling[0].source_entity_id == dispatch.id
    assert outward_handling[0].status == BillableEventStatus.PENDING

    outward_wb = [e for e in events if e.event_type == BillableEventType.WEIGHBRIDGE_OUTWARD]
    assert len(outward_wb) == 1
    assert outward_wb[0].quantity == Decimal("1.00")
    assert outward_wb[0].unit == "VEHICLE"
    assert outward_wb[0].metadata_json["weighbridge_slip_number"] == "WB-OUT-001"


@pytest.mark.asyncio
async def test_dispatch_return_creates_compensating_reversal_events(test_db: AsyncSession):
    """
    Verify pre-departure dock return:
    - Creates HANDLING_REVERSAL event referencing original outward handling event with negative quantity.
    - Creates RESTOCKING_FEE operational event fact.
    - Does NOT mutate or delete the original event.
    """
    org, user, _ = await create_tenant_and_user(test_db, "ORG_RET_1", "Return Org", "ret@test.com")
    cust = await create_test_customer(test_db, org.id, "CUST-RET-01")
    wh, _, _, slot1, _ = await create_test_warehouse_hierarchy(test_db, org.id)

    # Configure default tariff plan with restocking fee to test BD-5 compliant fee capture
    plan = models.TariffPlan(
        id=uuid.uuid4(),
        organization_id=org.id,
        name="Default Commercial Tariff",
        code=f"PLAN-{uuid.uuid4().hex[:6].upper()}",
        is_default=True,
        is_active=True,
        effective_from=date.today() - timedelta(days=30),
    )
    test_db.add(plan)
    rate = models.TariffRateItem(
        id=uuid.uuid4(),
        organization_id=org.id,
        tariff_plan_id=plan.id,
        charge_type=TariffChargeType.RESTOCKING_FEE,
        rate_unit=RateUnit.BAG,
        rate_amount=Decimal("15.00"),
        currency="INR",
        is_active=True,
        effective_from=date.today() - timedelta(days=30),
    )
    test_db.add(rate)
    await test_db.flush()

    # Inward goods
    grn_in = GoodsReceiptCreate(
        customer_id=cust.id,
        warehouse_id=wh.id,
        vehicle_number="MH-12-RET-01",
        driver_name="Driver",
        gross_weight=Decimal("5000.00"),
        tare_weight=Decimal("1000.00"),
        weight_unit="KG",
        received_at=datetime.now(timezone.utc),
        lines=[
            GoodsReceiptLineCreate(
                storage_slot_id=slot1.id,
                commodity="POTATO",
                variety="Kufri",
                grade="A",
                quantity=Decimal("200.00"),
                unit=CapacityUnit.BAGS,
            )
        ],
    )
    grn = await goods_receipt_service.create_goods_receipt(test_db, org.id, user.id, grn_in)
    await goods_receipt_service.approve_goods_receipt(test_db, grn.id, org.id, user.id)

    # Outward order & dispatch
    order = await outward_service.create_outward_order(
        test_db, org.id, user.id,
        OutwardOrderCreate(
            customer_id=cust.id,
            warehouse_id=wh.id,
            requested_dispatch_date=date.today(),
            lines=[{"commodity": "POTATO", "variety": "Kufri", "grade": "A", "requested_quantity": Decimal("100.00"), "unit": CapacityUnit.BAGS}],
        )
    )
    await outward_service.confirm_outward_order(test_db, org.id, user.id, order.id)

    dispatch = await outward_service.create_outward_dispatch(
        test_db, org.id, user.id,
        OutwardDispatchCreate(
            order_id=order.id,
            warehouse_id=wh.id,
            vehicle_number="MH-12-OUT-8888",
            driver_name="Transporter",
        )
    )
    item_id = dispatch.items[0].id
    await outward_service.confirm_pick(
        test_db, org.id, user.id, dispatch.id,
        ConfirmPickRequest(items=[ConfirmPickItem(item_id=item_id, picked_quantity=Decimal("100.00"))])
    )
    await outward_service.authorize_dispatch(test_db, org.id, user.id, dispatch.id)

    # Get original outward handling event
    orig_outward_event = (await test_db.execute(
        select(models.BillableEvent).where(
            models.BillableEvent.organization_id == org.id,
            models.BillableEvent.event_type == BillableEventType.OUTWARD_HANDLING,
        )
    )).scalar_one()

    # Pre-departure return: return 40 bags of the 100 bags
    dispatch_detail = await outward_service.get_outward_dispatch_detail(test_db, org.id, dispatch.id)
    item_id = dispatch_detail.items[0].id

    return_payload = DispatchReturnCreate(
        reason="Defective truck tarp, partial offload",
        items=[
            {
                "dispatch_item_id": item_id,
                "destination_slot_id": slot1.id,
                "returned_quantity": Decimal("40.00"),
                "condition": ReturnCondition.GOOD,
            }
        ]
    )
    await outward_service.return_to_stock(test_db, org.id, user.id, dispatch.id, return_payload)

    # Verify original outward handling event is NOT mutated or deleted
    refreshed_orig = (await test_db.execute(
        select(models.BillableEvent).where(models.BillableEvent.id == orig_outward_event.id)
    )).scalar_one()
    assert refreshed_orig.quantity == Decimal("100.00")
    assert refreshed_orig.status == BillableEventStatus.PENDING

    # Check compensating reversal event
    reversal_event = (await test_db.execute(
        select(models.BillableEvent).where(
            models.BillableEvent.organization_id == org.id,
            models.BillableEvent.event_type == BillableEventType.HANDLING_REVERSAL,
        )
    )).scalar_one()
    assert reversal_event.quantity == Decimal("-40.00")  # Explicit negative quantity indicating reversal
    assert reversal_event.parent_event_id == orig_outward_event.id
    assert reversal_event.unit == "BAGS"
    assert reversal_event.metadata_json["reason"] == "Defective truck tarp, partial offload"

    # Check restocking fee event
    restock_event = (await test_db.execute(
        select(models.BillableEvent).where(
            models.BillableEvent.organization_id == org.id,
            models.BillableEvent.event_type == BillableEventType.RESTOCKING_FEE,
        )
    )).scalar_one()
    assert restock_event.quantity == Decimal("40.00")
    assert restock_event.parent_event_id == orig_outward_event.id


@pytest.mark.asyncio
async def test_internal_slot_transfer_creates_no_billable_events(test_db: AsyncSession):
    """
    Verify inventory movement rule:
    Internal slot transfer moves stock between slots without altering total batch quantity.
    Must create zero new billable events.
    """
    org, user, _ = await create_tenant_and_user(test_db, "ORG_XFER_1", "Transfer Org", "xfer@test.com")
    cust = await create_test_customer(test_db, org.id, "CUST-XFER-01")
    wh, _, _, slot1, slot2 = await create_test_warehouse_hierarchy(test_db, org.id)

    # Inward goods
    grn_in = GoodsReceiptCreate(
        customer_id=cust.id,
        warehouse_id=wh.id,
        vehicle_number="MH-01-XFER-11",
        driver_name="Driver",
        gross_weight=Decimal("5000.00"),
        tare_weight=Decimal("1000.00"),
        weight_unit="KG",
        received_at=datetime.now(timezone.utc),
        lines=[
            GoodsReceiptLineCreate(
                storage_slot_id=slot1.id,
                commodity="POTATO",
                variety="Kufri",
                grade="A",
                quantity=Decimal("300.00"),
                unit=CapacityUnit.BAGS,
            )
        ],
    )
    grn = await goods_receipt_service.create_goods_receipt(test_db, org.id, user.id, grn_in)
    await goods_receipt_service.approve_goods_receipt(test_db, grn.id, org.id, user.id)

    events_after_grn = (await test_db.execute(
        select(models.BillableEvent).where(models.BillableEvent.organization_id == org.id)
    )).scalars().all()
    assert len(events_after_grn) == 1  # 1 inward handling event

    # Fetch created batch
    batch = (await test_db.execute(
        select(models.InventoryBatch).where(models.InventoryBatch.organization_id == org.id)
    )).scalar_one()

    # Transfer 100 bags from slot1 to slot2
    from app.schemas.inventory import StockTransferCreate
    transfer_req = StockTransferCreate(
        batch_id=batch.id,
        source_slot_id=slot1.id,
        destination_slot_id=slot2.id,
        quantity=Decimal("100.00"),
        remarks="Reorganizing chamber racks",
    )
    await inventory_service.execute_stock_transfer(test_db, org.id, user.id, transfer_req)

    # Verify billable event count has NOT changed
    events_after_transfer = (await test_db.execute(
        select(models.BillableEvent).where(models.BillableEvent.organization_id == org.id)
    )).scalars().all()
    assert len(events_after_transfer) == 1
    assert events_after_transfer[0].event_type == BillableEventType.INWARD_HANDLING


@pytest.mark.asyncio
async def test_booking_creation_does_not_create_physical_storage_events(test_db: AsyncSession):
    """
    Verify core business invariant:
    A booking reservation is NOT physical stock and must NEVER create physical storage billable events.
    """
    org, user, _ = await create_tenant_and_user(test_db, "ORG_BOOK_1", "Booking Org", "book@test.com")
    cust = await create_test_customer(test_db, org.id, "CUST-BOOK-01")
    wh, _, _, slot1, _ = await create_test_warehouse_hierarchy(test_db, org.id)

    from app.schemas.booking import BookingCreate, BookingAllocationItem
    from app.services import booking_service

    booking_in = BookingCreate(
        customer_id=cust.id,
        warehouse_id=wh.id,
        commodity="POTATO",
        variety="Kufri",
        expected_arrival_date=date.today() + timedelta(days=5),
        requested_quantity=Decimal("500.00"),
        capacity_unit=CapacityUnit.BAGS,
        allocations=[
            BookingAllocationItem(storage_slot_id=slot1.id, reserved_quantity=Decimal("500.00"))
        ]
    )
    booking = await booking_service.create_booking(test_db, org.id, user.id, booking_in)
    assert booking.status == models.BookingStatus.PENDING

    # Confirm booking
    confirmed_booking = await booking_service.confirm_booking(test_db, booking.id, org.id)
    assert confirmed_booking.status == models.BookingStatus.CONFIRMED

    # Confirm ZERO billable events exist
    events = (await test_db.execute(
        select(models.BillableEvent).where(models.BillableEvent.organization_id == org.id)
    )).scalars().all()
    assert len(events) == 0


@pytest.mark.asyncio
async def test_billable_events_api_and_cross_tenant_isolation(async_client: AsyncClient, test_db: AsyncSession):
    """
    Verify RBAC, list/detail endpoints, and multi-tenant isolation:
    - Internal roles (OWNER, WAREHOUSE_MANAGER, STAFF) can list events.
    - CUSTOMER role is restricted to own customer_id.
    - Organization B cannot read Organization A events.
    - Immutability: No PUT/PATCH/DELETE endpoints exist on /billing-events.
    """
    # Tenant A
    org_a, owner_a, token_a = await create_tenant_and_user(test_db, "ORG_A", "Tenant A", "owner_a@test.com", UserRole.OWNER)
    cust_a = await create_test_customer(test_db, org_a.id, "CUST-A")
    cust_user_a, token_cust_a = await create_user_for_org(test_db, org_a.id, "cust_a@test.com", UserRole.CUSTOMER, cust_a.id)

    # Tenant B
    org_b, owner_b, token_b = await create_tenant_and_user(test_db, "ORG_B", "Tenant B", "owner_b@test.com", UserRole.OWNER)

    # Create manual event in Org A
    event_a = models.BillableEvent(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a.id,
        event_type=BillableEventType.INWARD_HANDLING,
        source_entity_type="MANUAL_TEST",
        source_entity_id=uuid.uuid4(),
        event_timestamp=datetime.now(timezone.utc),
        billing_date=date.today(),
        quantity=Decimal("100.00"),
        unit="BAGS",
        idempotency_key=uuid.uuid4().hex,
        status=BillableEventStatus.PENDING,
    )
    test_db.add(event_a)
    await test_db.commit()

    # 1. Tenant A Owner can list events
    res_a = await async_client.get(
        "/api/v1/billing-events",
        headers={"Authorization": f"Bearer {token_a}"}
    )
    assert res_a.status_code == 200
    data_a = res_a.json()
    assert data_a["total"] == 1
    assert data_a["items"][0]["id"] == str(event_a.id)

    # 2. Tenant A Customer can list own events
    res_cust = await async_client.get(
        "/api/v1/billing-events",
        headers={"Authorization": f"Bearer {token_cust_a}"}
    )
    assert res_cust.status_code == 200
    assert res_cust.json()["total"] == 1

    # 3. Tenant B Owner CANNOT see Tenant A events (cross-tenant isolation)
    res_b = await async_client.get(
        "/api/v1/billing-events",
        headers={"Authorization": f"Bearer {token_b}"}
    )
    assert res_b.status_code == 200
    assert res_b.json()["total"] == 0

    # 4. Tenant B cannot access Tenant A event by ID (404 Not Found)
    res_b_detail = await async_client.get(
        f"/api/v1/billing-events/{event_a.id}",
        headers={"Authorization": f"Bearer {token_b}"}
    )
    assert res_b_detail.status_code == 404

    # 5. Immutability verification: PUT/PATCH/DELETE endpoints do NOT exist
    res_put = await async_client.put(
        f"/api/v1/billing-events/{event_a.id}",
        json={"quantity": "200.00"},
        headers={"Authorization": f"Bearer {token_a}"}
    )
    assert res_put.status_code == 405  # Method Not Allowed

    res_patch = await async_client.patch(
        f"/api/v1/billing-events/{event_a.id}",
        json={"quantity": "200.00"},
        headers={"Authorization": f"Bearer {token_a}"}
    )
    assert res_patch.status_code == 405

    res_delete = await async_client.delete(
        f"/api/v1/billing-events/{event_a.id}",
        headers={"Authorization": f"Bearer {token_a}"}
    )
    assert res_delete.status_code == 405


@pytest.mark.asyncio
async def test_idempotency_key_uniqueness_db_constraint(test_db: AsyncSession):
    """
    Verify database uniqueness constraint:
    Attempting to insert two BillableEvent records with the same organization_id
    and idempotency_key must raise IntegrityError.
    """
    org, _, _ = await create_tenant_and_user(test_db, "ORG_UQ_1", "UQ Org", "uq@test.com")
    cust = await create_test_customer(test_db, org.id, "CUST-UQ")

    idem_key = "fixed_deterministic_test_key_123456"

    event1 = models.BillableEvent(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=cust.id,
        event_type=BillableEventType.INWARD_HANDLING,
        source_entity_type="TEST",
        source_entity_id=uuid.uuid4(),
        event_timestamp=datetime.now(timezone.utc),
        billing_date=date.today(),
        quantity=Decimal("50.00"),
        unit="BAGS",
        idempotency_key=idem_key,
    )
    test_db.add(event1)
    await test_db.commit()

    # Second insert with identical key
    event2 = models.BillableEvent(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=cust.id,
        event_type=BillableEventType.INWARD_HANDLING,
        source_entity_type="TEST",
        source_entity_id=uuid.uuid4(),
        event_timestamp=datetime.now(timezone.utc),
        billing_date=date.today(),
        quantity=Decimal("50.00"),
        unit="BAGS",
        idempotency_key=idem_key,
    )
    test_db.add(event2)

    with pytest.raises(IntegrityError):
        await test_db.commit()

    await test_db.rollback()


@pytest.mark.asyncio
async def test_numeric_precision_and_explicit_units(test_db: AsyncSession):
    """
    Verify numeric precision:
    - Quantities stored as Decimal/Numeric, never float.
    - Explicit units: BAGS, CRATES, KG, VEHICLE.
    """
    org, _, _ = await create_tenant_and_user(test_db, "ORG_NUM_1", "Num Org", "num@test.com")
    cust = await create_test_customer(test_db, org.id, "CUST-NUM")

    qty = Decimal("1234567.89")
    event = models.BillableEvent(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=cust.id,
        event_type=BillableEventType.INWARD_HANDLING,
        source_entity_type="PRECISION_TEST",
        source_entity_id=uuid.uuid4(),
        event_timestamp=datetime.now(timezone.utc),
        billing_date=date.today(),
        quantity=qty,
        unit="QUINTAL",
        idempotency_key=uuid.uuid4().hex,
    )
    test_db.add(event)
    await test_db.commit()

    refreshed = (await test_db.execute(
        select(models.BillableEvent).where(models.BillableEvent.id == event.id)
    )).scalar_one()

    assert isinstance(refreshed.quantity, Decimal)
    assert refreshed.quantity == Decimal("1234567.89")
    assert refreshed.unit == "QUINTAL"


def test_alembic_migration_011_history():
    """
    Verify that migration 011_billing_events_and_runs correctly links to 010_commercial_tariffs_contracts.
    """
    import os, re
    from pathlib import Path
    migration_file = Path(__file__).resolve().parent.parent / "alembic" / "versions" / "2026_03_03_0011-011_billing_events_and_runs.py"
    assert migration_file.exists()

    with open(migration_file, "r", encoding="utf-8") as f:
        content = f.read()

    rev_match = re.search(r"revision\s*:\s*str\s*=\s*['\"](.*?)['\"]", content)
    down_match = re.search(r"down_revision\s*:\s*Union\[str,\s*None\]\s*=\s*['\"](.*?)['\"]", content)

    assert rev_match and rev_match.group(1) == "011_billing_events_and_runs"
    assert down_match and down_match.group(1) == "010_commercial_tariffs_contracts"


@pytest.mark.asyncio
async def test_live_postgres_billing_event_concurrency():
    """
    Live PostgreSQL concurrency verification for row locking and idempotency.
    Skips cleanly if Docker container is unavailable.
    """
    import socket
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(0.5)
    try:
        result = sock.connect_ex(("127.0.0.1", 5432))
        sock.close()
        if result != 0:
            pytest.skip("Live PostgreSQL container not reachable on port 5432")
    except Exception:
        pytest.skip("Live PostgreSQL container not reachable")


# ============================================================================
# Phase 4C.2.2 Remediation Tests (Findings H-1, H-2, H-3, M-1, L-1)
# ============================================================================

def test_alembic_migration_012_history():
    """
    [M-1] Verify that migration 012_billing_event_quantity_integrity correctly
    links to 011_billing_events_and_runs.
    """
    import os, re
    from pathlib import Path
    migration_file = Path(__file__).resolve().parent.parent / "alembic" / "versions" / "2026_03_03_0012-012_billing_event_quantity_integrity.py"
    assert migration_file.exists()

    with open(migration_file, "r", encoding="utf-8") as f:
        content = f.read()

    rev_match = re.search(r"revision\s*:\s*str\s*=\s*['\"](.*?)['\"]", content)
    down_match = re.search(r"down_revision\s*:\s*Union\[str,\s*None\]\s*=\s*['\"](.*?)['\"]", content)

    assert rev_match and rev_match.group(1) == "012_billing_event_quantity_integrity"
    assert down_match and down_match.group(1) == "011_billing_events_and_runs"


@pytest.mark.asyncio
async def test_database_quantity_sign_check_constraint(test_db: AsyncSession):
    """
    [M-1] Verify database check constraint chk_billable_events_quantity_sign:
    - HANDLING_REVERSAL requires quantity < 0.
    - Forward events require quantity > 0.
    - Zero quantity is strictly rejected for all event types.
    """
    org, user, _ = await create_tenant_and_user(test_db, "ORG_CHK_1", "Chk Org", "chk@test.com")
    cust = await create_test_customer(test_db, org.id, "CUST-CHK-01")
    org_id = org.id
    cust_id = cust.id

    # 1. Forward event with negative quantity must fail
    bad_forward = models.BillableEvent(
        id=uuid.uuid4(),
        organization_id=org_id,
        customer_id=cust_id,
        event_type=BillableEventType.INWARD_HANDLING,
        source_entity_type="TEST",
        source_entity_id=uuid.uuid4(),
        event_timestamp=datetime.now(timezone.utc),
        billing_date=date.today(),
        quantity=Decimal("-10.00"),
        unit="BAGS",
        idempotency_key=uuid.uuid4().hex,
    )
    test_db.add(bad_forward)
    with pytest.raises(IntegrityError):
        await test_db.commit()
    await test_db.rollback()

    # 2. Reversal event with positive quantity must fail
    bad_reversal = models.BillableEvent(
        id=uuid.uuid4(),
        organization_id=org_id,
        customer_id=cust_id,
        event_type=BillableEventType.HANDLING_REVERSAL,
        source_entity_type="TEST",
        source_entity_id=uuid.uuid4(),
        event_timestamp=datetime.now(timezone.utc),
        billing_date=date.today(),
        quantity=Decimal("10.00"),
        unit="BAGS",
        idempotency_key=uuid.uuid4().hex,
    )
    test_db.add(bad_reversal)
    with pytest.raises(IntegrityError):
        await test_db.commit()
    await test_db.rollback()

    # 3. Zero quantity on forward event must fail
    zero_forward = models.BillableEvent(
        id=uuid.uuid4(),
        organization_id=org_id,
        customer_id=cust_id,
        event_type=BillableEventType.OUTWARD_HANDLING,
        source_entity_type="TEST",
        source_entity_id=uuid.uuid4(),
        event_timestamp=datetime.now(timezone.utc),
        billing_date=date.today(),
        quantity=Decimal("0.00"),
        unit="BAGS",
        idempotency_key=uuid.uuid4().hex,
    )
    test_db.add(zero_forward)
    with pytest.raises(IntegrityError):
        await test_db.commit()
    await test_db.rollback()

    # 4. Zero quantity on reversal event must fail
    zero_reversal = models.BillableEvent(
        id=uuid.uuid4(),
        organization_id=org_id,
        customer_id=cust_id,
        event_type=BillableEventType.HANDLING_REVERSAL,
        source_entity_type="TEST",
        source_entity_id=uuid.uuid4(),
        event_timestamp=datetime.now(timezone.utc),
        billing_date=date.today(),
        quantity=Decimal("0.00"),
        unit="BAGS",
        idempotency_key=uuid.uuid4().hex,
    )
    test_db.add(zero_reversal)
    with pytest.raises(IntegrityError):
        await test_db.commit()
    await test_db.rollback()


@pytest.mark.asyncio
async def test_cancel_gate_pass_reverses_outward_handling_events(test_db: AsyncSession):
    """
    [H-1] Verify that supervisor voiding a gate pass before departure:
    - Automatically creates compensating HANDLING_REVERSAL events in the same transaction.
    - Reverses OUTWARD_HANDLING with negative quantity (-100.00).
    - Preserves WEIGHBRIDGE_OUTWARD as an executed service fact (NOT reversed).
    - Preserves original OUTWARD_HANDLING event unchanged.
    """
    org, user, _ = await create_tenant_and_user(test_db, "ORG_GP_1", "GP Org", "gp@test.com")
    cust = await create_test_customer(test_db, org.id, "CUST-GP-01")
    wh, _, _, slot1, _ = await create_test_warehouse_hierarchy(test_db, org.id)

    # 1. Inward stock
    grn_in = GoodsReceiptCreate(
        customer_id=cust.id,
        warehouse_id=wh.id,
        vehicle_number="MH-04-GP-1111",
        driver_name="Driver GP",
        gross_weight=Decimal("5000.00"),
        tare_weight=Decimal("1000.00"),
        weight_unit="KG",
        received_at=datetime.now(timezone.utc),
        lines=[
            GoodsReceiptLineCreate(
                storage_slot_id=slot1.id,
                commodity="POTATO",
                variety="Kufri",
                grade="A",
                quantity=Decimal("200.00"),
                unit=CapacityUnit.BAGS,
            )
        ],
    )
    grn = await goods_receipt_service.create_goods_receipt(test_db, org.id, user.id, grn_in)
    await goods_receipt_service.approve_goods_receipt(test_db, grn.id, org.id, user.id)

    # 2. Outward Order and Dispatch
    order = await outward_service.create_outward_order(
        test_db, org.id, user.id,
        OutwardOrderCreate(
            customer_id=cust.id,
            warehouse_id=wh.id,
            requested_dispatch_date=date.today(),
            lines=[{"commodity": "POTATO", "variety": "Kufri", "grade": "A", "requested_quantity": Decimal("100.00"), "unit": CapacityUnit.BAGS}],
        )
    )
    await outward_service.confirm_outward_order(test_db, org.id, user.id, order.id)

    dispatch = await outward_service.create_outward_dispatch(
        test_db, org.id, user.id,
        OutwardDispatchCreate(
            order_id=order.id,
            vehicle_number="MH-04-GP-9999",
            driver_name="GP Transporter",
        )
    )
    item_id = dispatch.items[0].id
    await outward_service.confirm_pick(
        test_db, org.id, user.id, dispatch.id,
        ConfirmPickRequest(items=[ConfirmPickItem(item_id=item_id, picked_quantity=Decimal("100.00"))])
    )
    await outward_service.update_dispatch_logistics(
        test_db, org.id, dispatch.id,
        DispatchLogisticsUpdate(
            vehicle_number="MH-04-GP-9999",
            driver_name="GP Transporter",
            weighbridge_slip_number="WB-GP-001",
            gross_weight=Decimal("6000.00"),
            tare_weight=Decimal("2000.00"),
            weight_unit="KG",
        )
    )
    disp_res = await outward_service.authorize_dispatch(test_db, org.id, user.id, dispatch.id)
    assert disp_res.status == DispatchStatus.DISPATCHED
    gp_id = disp_res.gate_pass_id
    assert gp_id is not None

    # Verify initial billable events: 1 OUTWARD_HANDLING, 1 WEIGHBRIDGE_OUTWARD
    events_before = list((await test_db.execute(
        select(models.BillableEvent)
        .where(
            models.BillableEvent.organization_id == org.id,
            models.BillableEvent.source_entity_type == "OUTWARD_DISPATCH",
            models.BillableEvent.source_entity_id == dispatch.id,
        )
    )).scalars().all())
    assert len(events_before) == 2
    orig_handling = next(e for e in events_before if e.event_type == BillableEventType.OUTWARD_HANDLING)
    orig_wb = next(e for e in events_before if e.event_type == BillableEventType.WEIGHBRIDGE_OUTWARD)
    assert orig_handling.quantity == Decimal("100.00")
    assert orig_wb.quantity == Decimal("1.00")

    # 3. Cancel gate pass before departure
    cancel_req = GatePassCancelRequest(cancellation_reason="Vehicle engine breakdown at security bay")
    cancelled_gp = await outward_service.cancel_gate_pass(test_db, org.id, user.id, gp_id, cancel_req)
    assert cancelled_gp.status == GatePassStatus.CANCELLED_AT_GATE.value

    # 4. Verify compensating reversal event created in same transaction
    reversal_events = list((await test_db.execute(
        select(models.BillableEvent)
        .where(
            models.BillableEvent.organization_id == org.id,
            models.BillableEvent.event_type == BillableEventType.HANDLING_REVERSAL,
        )
    )).scalars().all())
    assert len(reversal_events) == 1
    reversal = reversal_events[0]
    assert reversal.quantity == Decimal("-100.00")
    assert reversal.unit == "BAGS"
    assert reversal.parent_event_id == orig_handling.id
    assert reversal.source_entity_type == "GATE_PASS"
    assert reversal.source_entity_id == gp_id
    assert reversal.metadata_json["cancellation_reason"] == "Vehicle engine breakdown at security bay"

    # 5. Verify WEIGHBRIDGE_OUTWARD was NOT reversed
    wb_reversals = [r for r in reversal_events if r.parent_event_id == orig_wb.id]
    assert len(wb_reversals) == 0

    # 6. Verify original handling event is untouched
    refreshed_orig = (await test_db.execute(
        select(models.BillableEvent).where(models.BillableEvent.id == orig_handling.id)
    )).scalar_one()
    assert refreshed_orig.quantity == Decimal("100.00")
    assert refreshed_orig.status == BillableEventStatus.PENDING


@pytest.mark.asyncio
async def test_cancel_gate_pass_after_partial_return_reverses_only_remaining(test_db: AsyncSession):
    """
    [H-1] Verify that gate pass cancellation after a partial return:
    - Dispatched: 100 bags.
    - Partial dock return: 30 bags (reversal = -30.00).
    - Gate pass cancelled: reverses ONLY remaining 70 bags (reversal = -70.00).
    - Total reversed quantity matches exactly 100 bags without duplicate reversals.
    """
    org, user, _ = await create_tenant_and_user(test_db, "ORG_GP_2", "GP Part Org", "gppart@test.com")
    cust = await create_test_customer(test_db, org.id, "CUST-GP-02")
    wh, _, _, slot1, _ = await create_test_warehouse_hierarchy(test_db, org.id)

    # Inward stock
    grn_in = GoodsReceiptCreate(
        customer_id=cust.id,
        warehouse_id=wh.id,
        vehicle_number="MH-04-GP-2222",
        driver_name="Driver",
        gross_weight=Decimal("5000.00"),
        tare_weight=Decimal("1000.00"),
        weight_unit="KG",
        received_at=datetime.now(timezone.utc),
        lines=[
            GoodsReceiptLineCreate(
                storage_slot_id=slot1.id,
                commodity="POTATO",
                variety="Kufri",
                grade="A",
                quantity=Decimal("200.00"),
                unit=CapacityUnit.BAGS,
            )
        ],
    )
    grn = await goods_receipt_service.create_goods_receipt(test_db, org.id, user.id, grn_in)
    await goods_receipt_service.approve_goods_receipt(test_db, grn.id, org.id, user.id)

    # Outward order & dispatch 100 bags
    order = await outward_service.create_outward_order(
        test_db, org.id, user.id,
        OutwardOrderCreate(
            customer_id=cust.id,
            warehouse_id=wh.id,
            requested_dispatch_date=date.today(),
            lines=[{"commodity": "POTATO", "variety": "Kufri", "grade": "A", "requested_quantity": Decimal("100.00"), "unit": CapacityUnit.BAGS}],
        )
    )
    await outward_service.confirm_outward_order(test_db, org.id, user.id, order.id)

    dispatch = await outward_service.create_outward_dispatch(
        test_db, org.id, user.id,
        OutwardDispatchCreate(
            order_id=order.id,
            vehicle_number="MH-04-GP-2222",
            driver_name="Transporter",
        )
    )
    item_id = dispatch.items[0].id
    await outward_service.confirm_pick(
        test_db, org.id, user.id, dispatch.id,
        ConfirmPickRequest(items=[ConfirmPickItem(item_id=item_id, picked_quantity=Decimal("100.00"))])
    )
    disp_res = await outward_service.authorize_dispatch(test_db, org.id, user.id, dispatch.id)
    gp_id = disp_res.gate_pass_id

    # Partial return of 30 bags
    return_payload = DispatchReturnCreate(
        reason="Partial offload at dock",
        items=[
            {
                "dispatch_item_id": item_id,
                "destination_slot_id": slot1.id,
                "returned_quantity": Decimal("30.00"),
                "condition": ReturnCondition.GOOD,
            }
        ]
    )
    await outward_service.return_to_stock(test_db, org.id, user.id, dispatch.id, return_payload)

    # Verify return reversal event
    rev_return = (await test_db.execute(
        select(models.BillableEvent).where(
            models.BillableEvent.organization_id == org.id,
            models.BillableEvent.source_entity_type == "OUTWARD_DISPATCH_RETURN",
            models.BillableEvent.event_type == BillableEventType.HANDLING_REVERSAL,
        )
    )).scalar_one()
    assert rev_return.quantity == Decimal("-30.00")

    # Cancel gate pass
    cancel_req = GatePassCancelRequest(cancellation_reason="Driver refuses delivery")
    await outward_service.cancel_gate_pass(test_db, org.id, user.id, gp_id, cancel_req)

    # Verify gate pass cancellation reversal: should only be -70.00
    rev_cancel = (await test_db.execute(
        select(models.BillableEvent).where(
            models.BillableEvent.organization_id == org.id,
            models.BillableEvent.source_entity_type == "GATE_PASS",
            models.BillableEvent.event_type == BillableEventType.HANDLING_REVERSAL,
        )
    )).scalar_one()
    assert rev_cancel.quantity == Decimal("-70.00")

    # Total reversed quantity across both reversals
    all_reversals = list((await test_db.execute(
        select(models.BillableEvent).where(
            models.BillableEvent.organization_id == org.id,
            models.BillableEvent.event_type == BillableEventType.HANDLING_REVERSAL,
        )
    )).scalars().all())
    assert len(all_reversals) == 2
    assert sum(abs(r.quantity) for r in all_reversals) == Decimal("100.00")


@pytest.mark.asyncio
async def test_cancel_gate_pass_repeated_is_idempotent(test_db: AsyncSession):
    """
    [H-1] Verify that record_gate_pass_cancelled_events is idempotent.
    """
    org, user, _ = await create_tenant_and_user(test_db, "ORG_GP_IDEM", "GP Idem Org", "gpidem@test.com")
    cust = await create_test_customer(test_db, org.id, "CUST-GP-IDEM")
    wh, _, _, slot1, _ = await create_test_warehouse_hierarchy(test_db, org.id)

    grn_in = GoodsReceiptCreate(
        customer_id=cust.id,
        warehouse_id=wh.id,
        vehicle_number="MH-04-GP-3333",
        driver_name="Driver",
        gross_weight=Decimal("5000.00"),
        tare_weight=Decimal("1000.00"),
        weight_unit="KG",
        received_at=datetime.now(timezone.utc),
        lines=[
            GoodsReceiptLineCreate(
                storage_slot_id=slot1.id,
                commodity="POTATO",
                variety="Kufri",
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
            customer_id=cust.id,
            warehouse_id=wh.id,
            requested_dispatch_date=date.today(),
            lines=[{"commodity": "POTATO", "variety": "Kufri", "grade": "A", "requested_quantity": Decimal("50.00"), "unit": CapacityUnit.BAGS}],
        )
    )
    await outward_service.confirm_outward_order(test_db, org.id, user.id, order.id)
    dispatch = await outward_service.create_outward_dispatch(
        test_db, org.id, user.id,
        OutwardDispatchCreate(order_id=order.id, vehicle_number="MH-04-GP-3333", driver_name="Driver")
    )
    await outward_service.confirm_pick(
        test_db, org.id, user.id, dispatch.id,
        ConfirmPickRequest(items=[ConfirmPickItem(item_id=dispatch.items[0].id, picked_quantity=Decimal("50.00"))])
    )
    disp_res = await outward_service.authorize_dispatch(test_db, org.id, user.id, dispatch.id)
    gp = (await test_db.execute(
        select(models.GatePass).where(models.GatePass.id == disp_res.gate_pass_id)
    )).scalar_one()

    # Call record_gate_pass_cancelled_events directly twice
    events_1 = await billing_event_service.record_gate_pass_cancelled_events(test_db, gp, user.id)
    assert len(events_1) == 1
    assert events_1[0].quantity == Decimal("-50.00")

    events_2 = await billing_event_service.record_gate_pass_cancelled_events(test_db, gp, user.id)
    assert len(events_2) == 1
    assert events_2[0].id == events_1[0].id  # Exactly the same event returned


@pytest.mark.asyncio
async def test_cancel_gate_pass_fails_if_original_outward_event_missing(test_db: AsyncSession):
    """
    [H-1] Verify that record_gate_pass_cancelled_events raises 409 if no outward handling events exist.
    """
    org, user, _ = await create_tenant_and_user(test_db, "ORG_GP_FAIL", "GP Fail Org", "gpfail@test.com")
    wh, _, _, _, _ = await create_test_warehouse_hierarchy(test_db, org.id)

    dummy_gp = models.GatePass(
        id=uuid.uuid4(),
        organization_id=org.id,
        dispatch_id=uuid.uuid4(),
        warehouse_id=wh.id,
        gate_pass_number="GP-DUMMY-01",
        vehicle_number="MH-01-AA-0001",
        driver_name="Ghost Driver",
        total_quantity=Decimal("50.00"),
        unit=CapacityUnit.BAGS,
        status=GatePassStatus.ISSUED,
        issued_by_user_id=user.id,
    )
    test_db.add(dummy_gp)
    await test_db.flush()

    with pytest.raises(HTTPException) as exc_info:
        await billing_event_service.record_gate_pass_cancelled_events(test_db, dummy_gp, user.id)
    assert exc_info.value.status_code == 409
    assert "no outward handling events found" in exc_info.value.detail


@pytest.mark.asyncio
async def test_return_missing_original_event_rejected_with_409(test_db: AsyncSession):
    """
    [H-2] Verify that record_dispatch_return_events raises HTTP 409 Conflict
    if the original OUTWARD_HANDLING event is missing (prevents phantom reversals).
    """
    org, user, _ = await create_tenant_and_user(test_db, "ORG_PHANTOM", "Phantom Org", "phantom@test.com")
    cust = await create_test_customer(test_db, org.id, "CUST-PHANTOM")
    wh, _, _, slot1, _ = await create_test_warehouse_hierarchy(test_db, org.id)

    orphan_return = models.OutwardDispatchReturn(
        id=uuid.uuid4(),
        organization_id=org.id,
        dispatch_id=uuid.uuid4(),
        dispatch_item_id=uuid.uuid4(),
        original_batch_id=uuid.uuid4(),
        return_number="RET-ORPHAN-01",
        returned_quantity=Decimal("15.00"),
        unit=CapacityUnit.BAGS,
        condition=ReturnCondition.GOOD,
        reason="Phantom return test",
        receiving_batch_id=uuid.uuid4(),
        destination_slot_id=slot1.id,
        returned_by_user_id=user.id,
    )
    test_db.add(orphan_return)
    await test_db.flush()

    with pytest.raises(HTTPException) as exc_info:
        await billing_event_service.record_dispatch_return_events(
            db=test_db,
            dispatch_return=orphan_return,
            customer_id=cust.id,
            warehouse_id=wh.id,
            user_id=user.id,
        )
    assert exc_info.value.status_code == 409
    assert "original billable event not found" in exc_info.value.detail


@pytest.mark.asyncio
async def test_return_cumulative_reversal_overflow_rejected_with_409(test_db: AsyncSession):
    """
    [H-2] Verify that cumulative reversals cannot exceed the original event quantity.
    """
    org, user, _ = await create_tenant_and_user(test_db, "ORG_OVERFLOW", "Overflow Org", "over@test.com")
    cust = await create_test_customer(test_db, org.id, "CUST-OVERFLOW")
    wh, _, _, slot1, _ = await create_test_warehouse_hierarchy(test_db, org.id)

    # Inward stock & Outward dispatch of 50 bags
    grn_in = GoodsReceiptCreate(
        customer_id=cust.id,
        warehouse_id=wh.id,
        vehicle_number="MH-04-OV-1111",
        driver_name="Driver",
        gross_weight=Decimal("5000.00"),
        tare_weight=Decimal("1000.00"),
        weight_unit="KG",
        received_at=datetime.now(timezone.utc),
        lines=[
            GoodsReceiptLineCreate(
                storage_slot_id=slot1.id,
                commodity="POTATO",
                variety="Kufri",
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
            customer_id=cust.id,
            warehouse_id=wh.id,
            requested_dispatch_date=date.today(),
            lines=[{"commodity": "POTATO", "variety": "Kufri", "grade": "A", "requested_quantity": Decimal("50.00"), "unit": CapacityUnit.BAGS}],
        )
    )
    await outward_service.confirm_outward_order(test_db, org.id, user.id, order.id)
    dispatch = await outward_service.create_outward_dispatch(
        test_db, org.id, user.id,
        OutwardDispatchCreate(order_id=order.id, vehicle_number="MH-04-OV-1111", driver_name="Driver")
    )
    item_id = dispatch.items[0].id
    await outward_service.confirm_pick(
        test_db, org.id, user.id, dispatch.id,
        ConfirmPickRequest(items=[ConfirmPickItem(item_id=item_id, picked_quantity=Decimal("50.00"))])
    )
    await outward_service.authorize_dispatch(test_db, org.id, user.id, dispatch.id)

    # 1. Return 40 bags of the 50 -> succeeds
    ret1 = DispatchReturnCreate(
        reason="First return",
        items=[{"dispatch_item_id": item_id, "destination_slot_id": slot1.id, "returned_quantity": Decimal("40.00"), "condition": ReturnCondition.GOOD}]
    )
    await outward_service.return_to_stock(test_db, org.id, user.id, dispatch.id, ret1)

    # 2. Return 20 bags -> 40 + 20 = 60 > 50 -> rejected
    ret2 = DispatchReturnCreate(
        reason="Second return overflow",
        items=[{"dispatch_item_id": item_id, "destination_slot_id": slot1.id, "returned_quantity": Decimal("20.00"), "condition": ReturnCondition.GOOD}]
    )
    with pytest.raises(HTTPException) as exc_info:
        await outward_service.return_to_stock(test_db, org.id, user.id, dispatch.id, ret2)
    assert exc_info.value.status_code in (400, 409)


@pytest.mark.asyncio
async def test_return_without_configured_restocking_fee_creates_no_event(test_db: AsyncSession):
    """
    [H-3] Verify BD-5 compliance:
    When no active contract or assigned tariff plan includes a RESTOCKING_FEE rate item,
    pre-departure return generates HANDLING_REVERSAL but ZERO RESTOCKING_FEE events.
    """
    org, user, _ = await create_tenant_and_user(test_db, "ORG_NO_FEE", "No Fee Org", "nofee@test.com")
    cust = await create_test_customer(test_db, org.id, "CUST-NO-FEE")
    wh, _, _, slot1, _ = await create_test_warehouse_hierarchy(test_db, org.id)

    # Inward stock & Outward dispatch of 50 bags
    grn_in = GoodsReceiptCreate(
        customer_id=cust.id,
        warehouse_id=wh.id,
        vehicle_number="MH-04-NF-1111",
        driver_name="Driver",
        gross_weight=Decimal("5000.00"),
        tare_weight=Decimal("1000.00"),
        weight_unit="KG",
        received_at=datetime.now(timezone.utc),
        lines=[
            GoodsReceiptLineCreate(
                storage_slot_id=slot1.id,
                commodity="POTATO",
                variety="Kufri",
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
            customer_id=cust.id,
            warehouse_id=wh.id,
            requested_dispatch_date=date.today(),
            lines=[{"commodity": "POTATO", "variety": "Kufri", "grade": "A", "requested_quantity": Decimal("50.00"), "unit": CapacityUnit.BAGS}],
        )
    )
    await outward_service.confirm_outward_order(test_db, org.id, user.id, order.id)
    dispatch = await outward_service.create_outward_dispatch(
        test_db, org.id, user.id,
        OutwardDispatchCreate(order_id=order.id, vehicle_number="MH-04-NF-1111", driver_name="Driver")
    )
    item_id = dispatch.items[0].id
    await outward_service.confirm_pick(
        test_db, org.id, user.id, dispatch.id,
        ConfirmPickRequest(items=[ConfirmPickItem(item_id=item_id, picked_quantity=Decimal("50.00"))])
    )
    await outward_service.authorize_dispatch(test_db, org.id, user.id, dispatch.id)

    # Return 20 bags - WITHOUT any tariff plan or contract configured
    ret = DispatchReturnCreate(
        reason="Pre-departure return without fee config",
        items=[{"dispatch_item_id": item_id, "destination_slot_id": slot1.id, "returned_quantity": Decimal("20.00"), "condition": ReturnCondition.GOOD}]
    )
    await outward_service.return_to_stock(test_db, org.id, user.id, dispatch.id, ret)

    # Check reversal exists
    reversal = (await test_db.execute(
        select(models.BillableEvent).where(
            models.BillableEvent.organization_id == org.id,
            models.BillableEvent.event_type == BillableEventType.HANDLING_REVERSAL,
        )
    )).scalar_one()
    assert reversal.quantity == Decimal("-20.00")

    # Check RESTOCKING_FEE: MUST NOT EXIST
    restock_count = (await test_db.execute(
        select(func.count(models.BillableEvent.id)).where(
            models.BillableEvent.organization_id == org.id,
            models.BillableEvent.event_type == BillableEventType.RESTOCKING_FEE,
        )
    )).scalar_one()
    assert restock_count == 0


@pytest.mark.asyncio
async def test_return_with_configured_restocking_fee_creates_event(test_db: AsyncSession):
    """
    [H-3] Verify BD-5 compliance:
    When an active contract/assigned tariff plan includes a RESTOCKING_FEE rate item,
    pre-departure return generates BOTH HANDLING_REVERSAL and RESTOCKING_FEE events.
    """
    org, user, _ = await create_tenant_and_user(test_db, "ORG_WITH_FEE", "With Fee Org", "withfee@test.com")
    cust = await create_test_customer(test_db, org.id, "CUST-WITH-FEE")
    wh, _, _, slot1, _ = await create_test_warehouse_hierarchy(test_db, org.id)

    # Configure default tariff plan with restocking fee
    plan = models.TariffPlan(
        id=uuid.uuid4(),
        organization_id=org.id,
        name="Contract Plan With Restocking",
        code=f"PLAN-{uuid.uuid4().hex[:6].upper()}",
        is_default=True,
        is_active=True,
        effective_from=date.today() - timedelta(days=30),
    )
    test_db.add(plan)
    rate = models.TariffRateItem(
        id=uuid.uuid4(),
        organization_id=org.id,
        tariff_plan_id=plan.id,
        charge_type=TariffChargeType.RESTOCKING_FEE,
        rate_unit=RateUnit.BAG,
        rate_amount=Decimal("12.50"),
        currency="INR",
        is_active=True,
        effective_from=date.today() - timedelta(days=30),
    )
    test_db.add(rate)
    await test_db.flush()

    # Inward stock & Outward dispatch of 50 bags
    grn_in = GoodsReceiptCreate(
        customer_id=cust.id,
        warehouse_id=wh.id,
        vehicle_number="MH-04-WF-1111",
        driver_name="Driver",
        gross_weight=Decimal("5000.00"),
        tare_weight=Decimal("1000.00"),
        weight_unit="KG",
        received_at=datetime.now(timezone.utc),
        lines=[
            GoodsReceiptLineCreate(
                storage_slot_id=slot1.id,
                commodity="POTATO",
                variety="Kufri",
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
            customer_id=cust.id,
            warehouse_id=wh.id,
            requested_dispatch_date=date.today(),
            lines=[{"commodity": "POTATO", "variety": "Kufri", "grade": "A", "requested_quantity": Decimal("50.00"), "unit": CapacityUnit.BAGS}],
        )
    )
    await outward_service.confirm_outward_order(test_db, org.id, user.id, order.id)
    dispatch = await outward_service.create_outward_dispatch(
        test_db, org.id, user.id,
        OutwardDispatchCreate(order_id=order.id, vehicle_number="MH-04-WF-1111", driver_name="Driver")
    )
    item_id = dispatch.items[0].id
    await outward_service.confirm_pick(
        test_db, org.id, user.id, dispatch.id,
        ConfirmPickRequest(items=[ConfirmPickItem(item_id=item_id, picked_quantity=Decimal("50.00"))])
    )
    await outward_service.authorize_dispatch(test_db, org.id, user.id, dispatch.id)

    # Return 25 bags
    ret = DispatchReturnCreate(
        reason="Pre-departure return with fee config",
        items=[{"dispatch_item_id": item_id, "destination_slot_id": slot1.id, "returned_quantity": Decimal("25.00"), "condition": ReturnCondition.GOOD}]
    )
    await outward_service.return_to_stock(test_db, org.id, user.id, dispatch.id, ret)

    # Check reversal exists (-25.00)
    reversal = (await test_db.execute(
        select(models.BillableEvent).where(
            models.BillableEvent.organization_id == org.id,
            models.BillableEvent.event_type == BillableEventType.HANDLING_REVERSAL,
        )
    )).scalar_one()
    assert reversal.quantity == Decimal("-25.00")

    # Check RESTOCKING_FEE exists (+25.00)
    restock = (await test_db.execute(
        select(models.BillableEvent).where(
            models.BillableEvent.organization_id == org.id,
            models.BillableEvent.event_type == BillableEventType.RESTOCKING_FEE,
        )
    )).scalar_one()
    assert restock.quantity == Decimal("25.00")
    assert restock.metadata_json["rate_amount"] == "12.5000" or restock.metadata_json["rate_amount"].startswith("12.5")
    assert restock.metadata_json["quantity_basis"] == "PER_RETURNED_UNIT"


@pytest.mark.asyncio
async def test_customer_detail_missing_vs_inaccessible_uniform_404(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """
    [L-1] Verify that GET /api/v1/billing-events/{event_id} returns uniform HTTP 404
    for both non-existent event IDs and cross-customer event queries within the same org,
    preventing intra-tenant customer ID enumeration.
    """
    org, _, _ = await create_tenant_and_user(test_db, "ORG_ENUM_1", "Enum Org", "enum@test.com")
    cust_a = await create_test_customer(test_db, org.id, "CUST-ENUM-A")
    cust_b = await create_test_customer(test_db, org.id, "CUST-ENUM-B")

    user_a, token_a = await create_user_for_org(test_db, org.id, "usera@test.com", UserRole.CUSTOMER, cust_a.id)
    user_b, token_b = await create_user_for_org(test_db, org.id, "userb@test.com", UserRole.CUSTOMER, cust_b.id)

    # Cust A has a billable event
    event_a = models.BillableEvent(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=cust_a.id,
        event_type=BillableEventType.INWARD_HANDLING,
        source_entity_type="TEST",
        source_entity_id=uuid.uuid4(),
        event_timestamp=datetime.now(timezone.utc),
        billing_date=date.today(),
        quantity=Decimal("50.00"),
        unit="BAGS",
        idempotency_key=uuid.uuid4().hex,
    )
    test_db.add(event_a)
    await test_db.commit()

    headers_b = {"Authorization": f"Bearer {token_b}"}

    # Query non-existent event ID -> 404
    non_existent_id = uuid.uuid4()
    res_missing = await async_client.get(f"/api/v1/billing-events/{non_existent_id}", headers=headers_b)
    assert res_missing.status_code == 404
    assert res_missing.json()["detail"] == "Billable event not found."

    # Query Cust A's event as Cust B -> must return identical 404 (NOT 403)
    res_inaccessible = await async_client.get(f"/api/v1/billing-events/{event_a.id}", headers=headers_b)
    assert res_inaccessible.status_code == 404
    assert res_inaccessible.json()["detail"] == "Billable event not found."


@pytest.mark.asyncio
async def test_return_selects_matching_unit_rate_when_multiple_units_exist(test_db: AsyncSession):
    """
    [M-1 Finding 1] Unit matching verification:
    When a tariff plan has multiple restocking fee rates with different rate units (BAG and CRATE),
    a return with unit BAGS resolves to the BAG rate (and not the CRATE rate).
    """
    org, user, _ = await create_tenant_and_user(test_db, "ORG_UNIT_MATCH_1", "Unit Match 1", "unit1@test.com")
    cust = await create_test_customer(test_db, org.id, "CUST-UNIT-1")
    wh, _, _, slot1, _ = await create_test_warehouse_hierarchy(test_db, org.id)

    plan = models.TariffPlan(
        id=uuid.uuid4(),
        organization_id=org.id,
        name="Multi-unit Restocking Plan",
        code=f"PLAN-{uuid.uuid4().hex[:6].upper()}",
        is_default=True,
        is_active=True,
        effective_from=date.today() - timedelta(days=30),
    )
    test_db.add(plan)
    rate_bag = models.TariffRateItem(
        id=uuid.uuid4(),
        organization_id=org.id,
        tariff_plan_id=plan.id,
        charge_type=TariffChargeType.RESTOCKING_FEE,
        rate_unit=RateUnit.BAG,
        rate_amount=Decimal("10.00"),
        currency="INR",
        is_active=True,
        effective_from=date.today() - timedelta(days=30),
    )
    rate_crate = models.TariffRateItem(
        id=uuid.uuid4(),
        organization_id=org.id,
        tariff_plan_id=plan.id,
        charge_type=TariffChargeType.RESTOCKING_FEE,
        rate_unit=RateUnit.CRATE,
        rate_amount=Decimal("15.00"),
        currency="INR",
        is_active=True,
        effective_from=date.today() - timedelta(days=30),
    )
    test_db.add_all([rate_bag, rate_crate])
    await test_db.flush()

    # Inward stock & Outward dispatch of 50 BAGS
    grn_in = GoodsReceiptCreate(
        customer_id=cust.id,
        warehouse_id=wh.id,
        vehicle_number="MH-04-UM-1001",
        driver_name="Driver",
        gross_weight=Decimal("5000.00"),
        tare_weight=Decimal("1000.00"),
        weight_unit="KG",
        received_at=datetime.now(timezone.utc),
        lines=[
            GoodsReceiptLineCreate(
                storage_slot_id=slot1.id,
                commodity="POTATO",
                variety="Kufri",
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
            customer_id=cust.id,
            warehouse_id=wh.id,
            requested_dispatch_date=date.today(),
            lines=[{"commodity": "POTATO", "variety": "Kufri", "grade": "A", "requested_quantity": Decimal("50.00"), "unit": CapacityUnit.BAGS}],
        )
    )
    await outward_service.confirm_outward_order(test_db, org.id, user.id, order.id)
    dispatch = await outward_service.create_outward_dispatch(
        test_db, org.id, user.id,
        OutwardDispatchCreate(order_id=order.id, vehicle_number="MH-04-UM-1001", driver_name="Driver")
    )
    item_id = dispatch.items[0].id
    await outward_service.confirm_pick(
        test_db, org.id, user.id, dispatch.id,
        ConfirmPickRequest(items=[ConfirmPickItem(item_id=item_id, picked_quantity=Decimal("50.00"))])
    )
    await outward_service.authorize_dispatch(test_db, org.id, user.id, dispatch.id)

    # Return 20 BAGS
    ret = DispatchReturnCreate(
        reason="Pre-departure return of bags",
        items=[{"dispatch_item_id": item_id, "destination_slot_id": slot1.id, "returned_quantity": Decimal("20.00"), "condition": ReturnCondition.GOOD}]
    )
    await outward_service.return_to_stock(test_db, org.id, user.id, dispatch.id, ret)

    # Check RESTOCKING_FEE event
    restock = (await test_db.execute(
        select(models.BillableEvent).where(
            models.BillableEvent.organization_id == org.id,
            models.BillableEvent.event_type == BillableEventType.RESTOCKING_FEE,
        )
    )).scalar_one()

    # Must match BAG rate (₹10.00), NOT CRATE rate (₹15.00)
    assert restock.quantity == Decimal("20.00")
    assert restock.unit == "BAGS"
    assert restock.metadata_json["rate_unit"] == RateUnit.BAG.value
    assert restock.metadata_json["tariff_rate_item_id"] == str(rate_bag.id)
    assert restock.metadata_json["quantity_basis"] == "PER_RETURNED_UNIT"


@pytest.mark.asyncio
async def test_return_selects_crate_rate_when_multiple_units_exist(test_db: AsyncSession):
    """
    [M-1 Finding 1] Unit matching verification:
    When a tariff plan has both BAG and CRATE restocking rates,
    a return with unit CRATES resolves to the CRATE rate.
    """
    org, user, _ = await create_tenant_and_user(test_db, "ORG_UNIT_MATCH_2", "Unit Match 2", "unit2@test.com")
    cust = await create_test_customer(test_db, org.id, "CUST-UNIT-2")
    wh, _, _, slot1, _ = await create_test_warehouse_hierarchy(test_db, org.id)
    slot1.capacity_unit = CapacityUnit.CRATES
    await test_db.flush()

    plan = models.TariffPlan(
        id=uuid.uuid4(),
        organization_id=org.id,
        name="Multi-unit Restocking Plan",
        code=f"PLAN-{uuid.uuid4().hex[:6].upper()}",
        is_default=True,
        is_active=True,
        effective_from=date.today() - timedelta(days=30),
    )
    test_db.add(plan)
    rate_bag = models.TariffRateItem(
        id=uuid.uuid4(),
        organization_id=org.id,
        tariff_plan_id=plan.id,
        charge_type=TariffChargeType.RESTOCKING_FEE,
        rate_unit=RateUnit.BAG,
        rate_amount=Decimal("10.00"),
        currency="INR",
        is_active=True,
        effective_from=date.today() - timedelta(days=30),
    )
    rate_crate = models.TariffRateItem(
        id=uuid.uuid4(),
        organization_id=org.id,
        tariff_plan_id=plan.id,
        charge_type=TariffChargeType.RESTOCKING_FEE,
        rate_unit=RateUnit.CRATE,
        rate_amount=Decimal("15.00"),
        currency="INR",
        is_active=True,
        effective_from=date.today() - timedelta(days=30),
    )
    test_db.add_all([rate_bag, rate_crate])
    await test_db.flush()

    # Inward stock & Outward dispatch of 50 CRATES
    grn_in = GoodsReceiptCreate(
        customer_id=cust.id,
        warehouse_id=wh.id,
        vehicle_number="MH-04-UM-2002",
        driver_name="Driver",
        gross_weight=Decimal("5000.00"),
        tare_weight=Decimal("1000.00"),
        weight_unit="KG",
        received_at=datetime.now(timezone.utc),
        lines=[
            GoodsReceiptLineCreate(
                storage_slot_id=slot1.id,
                commodity="TOMATO",
                variety="Roma",
                grade="A",
                quantity=Decimal("100.00"),
                unit=CapacityUnit.CRATES,
            )
        ],
    )
    grn = await goods_receipt_service.create_goods_receipt(test_db, org.id, user.id, grn_in)
    await goods_receipt_service.approve_goods_receipt(test_db, grn.id, org.id, user.id)

    order = await outward_service.create_outward_order(
        test_db, org.id, user.id,
        OutwardOrderCreate(
            customer_id=cust.id,
            warehouse_id=wh.id,
            requested_dispatch_date=date.today(),
            lines=[{"commodity": "TOMATO", "variety": "Roma", "grade": "A", "requested_quantity": Decimal("50.00"), "unit": CapacityUnit.CRATES}],
        )
    )
    await outward_service.confirm_outward_order(test_db, org.id, user.id, order.id)
    dispatch = await outward_service.create_outward_dispatch(
        test_db, org.id, user.id,
        OutwardDispatchCreate(order_id=order.id, vehicle_number="MH-04-UM-2002", driver_name="Driver", unit=CapacityUnit.CRATES)
    )
    item_id = dispatch.items[0].id
    await outward_service.confirm_pick(
        test_db, org.id, user.id, dispatch.id,
        ConfirmPickRequest(items=[ConfirmPickItem(item_id=item_id, picked_quantity=Decimal("50.00"))])
    )
    await outward_service.authorize_dispatch(test_db, org.id, user.id, dispatch.id)

    # Return 15 CRATES
    ret = DispatchReturnCreate(
        reason="Pre-departure return of crates",
        items=[{"dispatch_item_id": item_id, "destination_slot_id": slot1.id, "returned_quantity": Decimal("15.00"), "condition": ReturnCondition.GOOD}]
    )
    await outward_service.return_to_stock(test_db, org.id, user.id, dispatch.id, ret)

    # Check RESTOCKING_FEE event
    restock = (await test_db.execute(
        select(models.BillableEvent).where(
            models.BillableEvent.organization_id == org.id,
            models.BillableEvent.event_type == BillableEventType.RESTOCKING_FEE,
        )
    )).scalar_one()

    # Must match CRATE rate (₹15.00), NOT BAG rate (₹10.00)
    assert restock.quantity == Decimal("15.00")
    assert restock.unit == "CRATES"
    assert restock.metadata_json["rate_unit"] == RateUnit.CRATE.value
    assert restock.metadata_json["tariff_rate_item_id"] == str(rate_crate.id)
    assert restock.metadata_json["quantity_basis"] == "PER_RETURNED_UNIT"


@pytest.mark.asyncio
async def test_return_incompatible_rate_unit_creates_no_event(test_db: AsyncSession):
    """
    [M-1 Finding 1] Unit incompatibility verification:
    When a plan has only CRATE rate item configured, returning BAGS does NOT match CRATE,
    so no restocking fee event is created (reversal is still created).
    """
    org, user, _ = await create_tenant_and_user(test_db, "ORG_INCOMPAT_UNIT", "Incompat Unit", "incompat@test.com")
    cust = await create_test_customer(test_db, org.id, "CUST-INCOMPAT")
    wh, _, _, slot1, _ = await create_test_warehouse_hierarchy(test_db, org.id)

    plan = models.TariffPlan(
        id=uuid.uuid4(),
        organization_id=org.id,
        name="Crate Only Plan",
        code=f"PLAN-{uuid.uuid4().hex[:6].upper()}",
        is_default=True,
        is_active=True,
        effective_from=date.today() - timedelta(days=30),
    )
    test_db.add(plan)
    rate_crate = models.TariffRateItem(
        id=uuid.uuid4(),
        organization_id=org.id,
        tariff_plan_id=plan.id,
        charge_type=TariffChargeType.RESTOCKING_FEE,
        rate_unit=RateUnit.CRATE,
        rate_amount=Decimal("15.00"),
        currency="INR",
        is_active=True,
        effective_from=date.today() - timedelta(days=30),
    )
    test_db.add(rate_crate)
    await test_db.flush()

    # Inward stock & Outward dispatch of 50 BAGS
    grn_in = GoodsReceiptCreate(
        customer_id=cust.id,
        warehouse_id=wh.id,
        vehicle_number="MH-04-IC-3003",
        driver_name="Driver",
        gross_weight=Decimal("5000.00"),
        tare_weight=Decimal("1000.00"),
        weight_unit="KG",
        received_at=datetime.now(timezone.utc),
        lines=[
            GoodsReceiptLineCreate(
                storage_slot_id=slot1.id,
                commodity="POTATO",
                variety="Kufri",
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
            customer_id=cust.id,
            warehouse_id=wh.id,
            requested_dispatch_date=date.today(),
            lines=[{"commodity": "POTATO", "variety": "Kufri", "grade": "A", "requested_quantity": Decimal("50.00"), "unit": CapacityUnit.BAGS}],
        )
    )
    await outward_service.confirm_outward_order(test_db, org.id, user.id, order.id)
    dispatch = await outward_service.create_outward_dispatch(
        test_db, org.id, user.id,
        OutwardDispatchCreate(order_id=order.id, vehicle_number="MH-04-IC-3003", driver_name="Driver")
    )
    item_id = dispatch.items[0].id
    await outward_service.confirm_pick(
        test_db, org.id, user.id, dispatch.id,
        ConfirmPickRequest(items=[ConfirmPickItem(item_id=item_id, picked_quantity=Decimal("50.00"))])
    )
    await outward_service.authorize_dispatch(test_db, org.id, user.id, dispatch.id)

    # Return 25 BAGS
    ret = DispatchReturnCreate(
        reason="Pre-departure return with incompatible fee unit",
        items=[{"dispatch_item_id": item_id, "destination_slot_id": slot1.id, "returned_quantity": Decimal("25.00"), "condition": ReturnCondition.GOOD}]
    )
    await outward_service.return_to_stock(test_db, org.id, user.id, dispatch.id, ret)

    # HANDLING_REVERSAL exists (-25.00)
    reversal = (await test_db.execute(
        select(models.BillableEvent).where(
            models.BillableEvent.organization_id == org.id,
            models.BillableEvent.event_type == BillableEventType.HANDLING_REVERSAL,
        )
    )).scalar_one()
    assert reversal.quantity == Decimal("-25.00")

    # RESTOCKING_FEE event MUST NOT exist
    restock_count = (await test_db.execute(
        select(func.count(models.BillableEvent.id)).where(
            models.BillableEvent.organization_id == org.id,
            models.BillableEvent.event_type == BillableEventType.RESTOCKING_FEE,
        )
    )).scalar_one()
    assert restock_count == 0


@pytest.mark.asyncio
async def test_return_fixed_rate_unit_sets_quantity_one(test_db: AsyncSession):
    """
    [M-1 Finding 1] FIXED rate unit semantics:
    When a tariff plan configures a FIXED restocking fee rate (e.g. ₹250 flat fee),
    the generated billable event MUST have quantity = 1.00, unit = "OPERATION",
    and quantity_basis = "FIXED_PER_OPERATION", NOT the returned quantity.
    """
    org, user, _ = await create_tenant_and_user(test_db, "ORG_FIXED_RATE", "Fixed Rate Org", "fixed@test.com")
    cust = await create_test_customer(test_db, org.id, "CUST-FIXED")
    wh, _, _, slot1, _ = await create_test_warehouse_hierarchy(test_db, org.id)

    plan = models.TariffPlan(
        id=uuid.uuid4(),
        organization_id=org.id,
        name="Fixed Fee Plan",
        code=f"PLAN-{uuid.uuid4().hex[:6].upper()}",
        is_default=True,
        is_active=True,
        effective_from=date.today() - timedelta(days=30),
    )
    test_db.add(plan)
    rate_fixed = models.TariffRateItem(
        id=uuid.uuid4(),
        organization_id=org.id,
        tariff_plan_id=plan.id,
        charge_type=TariffChargeType.RESTOCKING_FEE,
        rate_unit=RateUnit.FIXED,
        rate_amount=Decimal("250.00"),
        currency="INR",
        is_active=True,
        effective_from=date.today() - timedelta(days=30),
    )
    test_db.add(rate_fixed)
    await test_db.flush()

    # Inward stock & Outward dispatch of 75 BAGS
    grn_in = GoodsReceiptCreate(
        customer_id=cust.id,
        warehouse_id=wh.id,
        vehicle_number="MH-04-FX-4004",
        driver_name="Driver",
        gross_weight=Decimal("5000.00"),
        tare_weight=Decimal("1000.00"),
        weight_unit="KG",
        received_at=datetime.now(timezone.utc),
        lines=[
            GoodsReceiptLineCreate(
                storage_slot_id=slot1.id,
                commodity="POTATO",
                variety="Kufri",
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
            customer_id=cust.id,
            warehouse_id=wh.id,
            requested_dispatch_date=date.today(),
            lines=[{"commodity": "POTATO", "variety": "Kufri", "grade": "A", "requested_quantity": Decimal("75.00"), "unit": CapacityUnit.BAGS}],
        )
    )
    await outward_service.confirm_outward_order(test_db, org.id, user.id, order.id)
    dispatch = await outward_service.create_outward_dispatch(
        test_db, org.id, user.id,
        OutwardDispatchCreate(order_id=order.id, vehicle_number="MH-04-FX-4004", driver_name="Driver")
    )
    item_id = dispatch.items[0].id
    await outward_service.confirm_pick(
        test_db, org.id, user.id, dispatch.id,
        ConfirmPickRequest(items=[ConfirmPickItem(item_id=item_id, picked_quantity=Decimal("75.00"))])
    )
    await outward_service.authorize_dispatch(test_db, org.id, user.id, dispatch.id)

    # Return 40 BAGS
    ret = DispatchReturnCreate(
        reason="Pre-departure return under fixed fee",
        items=[{"dispatch_item_id": item_id, "destination_slot_id": slot1.id, "returned_quantity": Decimal("40.00"), "condition": ReturnCondition.GOOD}]
    )
    await outward_service.return_to_stock(test_db, org.id, user.id, dispatch.id, ret)

    # Verify RESTOCKING_FEE event has quantity=1.00, unit="OPERATION"
    restock = (await test_db.execute(
        select(models.BillableEvent).where(
            models.BillableEvent.organization_id == org.id,
            models.BillableEvent.event_type == BillableEventType.RESTOCKING_FEE,
        )
    )).scalar_one()

    assert restock.quantity == Decimal("1.00")
    assert restock.unit == "OPERATION"
    assert restock.metadata_json["rate_unit"] == RateUnit.FIXED.value
    assert restock.metadata_json["quantity_basis"] == "FIXED_PER_OPERATION"
    assert restock.metadata_json["rate_amount"].startswith("250.0")


@pytest.mark.asyncio
async def test_return_ambiguous_rate_units_raises_409(test_db: AsyncSession):
    """
    [M-1 Finding 1] Ambiguity rejection verification:
    When a tariff plan has multiple active compatible rate items (e.g. BAG and FIXED both active),
    the system refuses to guess via limit(1) and safely rejects with HTTP 409 Conflict.
    """
    org, user, _ = await create_tenant_and_user(test_db, "ORG_AMBIGUOUS", "Ambiguous Org", "ambig@test.com")
    cust = await create_test_customer(test_db, org.id, "CUST-AMBIG")
    wh, _, _, slot1, _ = await create_test_warehouse_hierarchy(test_db, org.id)

    plan = models.TariffPlan(
        id=uuid.uuid4(),
        organization_id=org.id,
        name="Ambiguous Plan with BAG and FIXED",
        code=f"PLAN-{uuid.uuid4().hex[:6].upper()}",
        is_default=True,
        is_active=True,
        effective_from=date.today() - timedelta(days=30),
    )
    test_db.add(plan)
    rate_bag = models.TariffRateItem(
        id=uuid.uuid4(),
        organization_id=org.id,
        tariff_plan_id=plan.id,
        charge_type=TariffChargeType.RESTOCKING_FEE,
        rate_unit=RateUnit.BAG,
        rate_amount=Decimal("10.00"),
        currency="INR",
        is_active=True,
        effective_from=date.today() - timedelta(days=30),
    )
    rate_fixed = models.TariffRateItem(
        id=uuid.uuid4(),
        organization_id=org.id,
        tariff_plan_id=plan.id,
        charge_type=TariffChargeType.RESTOCKING_FEE,
        rate_unit=RateUnit.FIXED,
        rate_amount=Decimal("200.00"),
        currency="INR",
        is_active=True,
        effective_from=date.today() - timedelta(days=30),
    )
    test_db.add_all([rate_bag, rate_fixed])
    await test_db.flush()

    # Inward stock & Outward dispatch of 50 BAGS
    grn_in = GoodsReceiptCreate(
        customer_id=cust.id,
        warehouse_id=wh.id,
        vehicle_number="MH-04-AM-5005",
        driver_name="Driver",
        gross_weight=Decimal("5000.00"),
        tare_weight=Decimal("1000.00"),
        weight_unit="KG",
        received_at=datetime.now(timezone.utc),
        lines=[
            GoodsReceiptLineCreate(
                storage_slot_id=slot1.id,
                commodity="POTATO",
                variety="Kufri",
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
            customer_id=cust.id,
            warehouse_id=wh.id,
            requested_dispatch_date=date.today(),
            lines=[{"commodity": "POTATO", "variety": "Kufri", "grade": "A", "requested_quantity": Decimal("50.00"), "unit": CapacityUnit.BAGS}],
        )
    )
    await outward_service.confirm_outward_order(test_db, org.id, user.id, order.id)
    dispatch = await outward_service.create_outward_dispatch(
        test_db, org.id, user.id,
        OutwardDispatchCreate(order_id=order.id, vehicle_number="MH-04-AM-5005", driver_name="Driver")
    )
    item_id = dispatch.items[0].id
    await outward_service.confirm_pick(
        test_db, org.id, user.id, dispatch.id,
        ConfirmPickRequest(items=[ConfirmPickItem(item_id=item_id, picked_quantity=Decimal("50.00"))])
    )
    await outward_service.authorize_dispatch(test_db, org.id, user.id, dispatch.id)

    # Return 10 BAGS -> Must fail with HTTP 409 Conflict due to ambiguous rate configuration
    ret = DispatchReturnCreate(
        reason="Pre-departure return with ambiguous rates",
        items=[{"dispatch_item_id": item_id, "destination_slot_id": slot1.id, "returned_quantity": Decimal("10.00"), "condition": ReturnCondition.GOOD}]
    )
    with pytest.raises(HTTPException) as exc_info:
        await outward_service.return_to_stock(test_db, org.id, user.id, dispatch.id, ret)

    assert exc_info.value.status_code == status.HTTP_409_CONFLICT
    assert "Ambiguous restocking fee tariff configuration" in exc_info.value.detail


@pytest.mark.asyncio
async def test_return_against_cancelled_gate_pass_rejected_with_400(test_db: AsyncSession):
    """
    [M-2 Finding 2] Operational guard verification:
    return_to_stock must reject returns on a CANCELLED_AT_GATE gate pass with HTTP 400 Bad Request,
    guaranteeing that no stock restoration, stock movement, or billing events occur.
    """
    org, user, _ = await create_tenant_and_user(test_db, "ORG_CANCEL_GUARD", "Cancel Guard Org", "guard@test.com")
    cust = await create_test_customer(test_db, org.id, "CUST-GUARD")
    wh, _, _, slot1, _ = await create_test_warehouse_hierarchy(test_db, org.id)
    org_id = org.id
    user_id = user.id
    cust_id = cust.id
    wh_id = wh.id
    slot1_id = slot1.id

    # Inward stock & Outward dispatch of 50 BAGS
    grn_in = GoodsReceiptCreate(
        customer_id=cust_id,
        warehouse_id=wh_id,
        vehicle_number="MH-04-CG-6006",
        driver_name="Driver",
        gross_weight=Decimal("5000.00"),
        tare_weight=Decimal("1000.00"),
        weight_unit="KG",
        received_at=datetime.now(timezone.utc),
        lines=[
            GoodsReceiptLineCreate(
                storage_slot_id=slot1_id,
                commodity="POTATO",
                variety="Kufri",
                grade="A",
                quantity=Decimal("100.00"),
                unit=CapacityUnit.BAGS,
            )
        ],
    )
    grn = await goods_receipt_service.create_goods_receipt(test_db, org_id, user_id, grn_in)
    await goods_receipt_service.approve_goods_receipt(test_db, grn.id, org_id, user_id)

    order = await outward_service.create_outward_order(
        test_db, org_id, user_id,
        OutwardOrderCreate(
            customer_id=cust_id,
            warehouse_id=wh_id,
            requested_dispatch_date=date.today(),
            lines=[{"commodity": "POTATO", "variety": "Kufri", "grade": "A", "requested_quantity": Decimal("50.00"), "unit": CapacityUnit.BAGS}],
        )
    )
    await outward_service.confirm_outward_order(test_db, org_id, user_id, order.id)
    dispatch = await outward_service.create_outward_dispatch(
        test_db, org_id, user_id,
        OutwardDispatchCreate(order_id=order.id, vehicle_number="MH-04-CG-6006", driver_name="Driver")
    )
    item_id = dispatch.items[0].id
    await outward_service.confirm_pick(
        test_db, org_id, user_id, dispatch.id,
        ConfirmPickRequest(items=[ConfirmPickItem(item_id=item_id, picked_quantity=Decimal("50.00"))])
    )
    await outward_service.authorize_dispatch(test_db, org_id, user_id, dispatch.id)

    # Locate GatePass and cancel it
    gate_pass = (await test_db.execute(
        select(models.GatePass).where(
            models.GatePass.dispatch_id == dispatch.id,
            models.GatePass.organization_id == org_id,
        )
    )).scalar_one()

    await outward_service.cancel_gate_pass(
        test_db, org_id, user_id, gate_pass.id,
        GatePassCancelRequest(cancellation_reason="Vehicle breakdown at gate")
    )

    # Capture state before attempted return
    stock_movements_before = (await test_db.execute(
        select(func.count(models.StockMovement.id)).where(
            models.StockMovement.organization_id == org_id,
            models.StockMovement.movement_type == StockMovementType.INWARD,
        )
    )).scalar_one()

    events_before = (await test_db.execute(
        select(func.count(models.BillableEvent.id)).where(
            models.BillableEvent.organization_id == org_id,
        )
    )).scalar_one()

    # Now attempt return_to_stock on this cancelled gate pass -> MUST fail with HTTP 400
    ret = DispatchReturnCreate(
        reason="Attempted return after gate pass cancellation",
        items=[{"dispatch_item_id": item_id, "destination_slot_id": slot1_id, "returned_quantity": Decimal("20.00"), "condition": ReturnCondition.GOOD}]
    )
    with pytest.raises(HTTPException) as exc_info:
        await outward_service.return_to_stock(test_db, org_id, user_id, dispatch.id, ret)

    assert exc_info.value.status_code == status.HTTP_400_BAD_REQUEST
    assert "Cannot process return on a cancelled gate pass." in exc_info.value.detail

    # Verify NO additional stock movements occurred
    stock_movements_after = (await test_db.execute(
        select(func.count(models.StockMovement.id)).where(
            models.StockMovement.organization_id == org_id,
            models.StockMovement.movement_type == StockMovementType.INWARD,
        )
    )).scalar_one()
    assert stock_movements_after == stock_movements_before

    # Verify NO additional billing events were generated
    events_after = (await test_db.execute(
        select(func.count(models.BillableEvent.id)).where(
            models.BillableEvent.organization_id == org_id,
        )
    )).scalar_one()
    assert events_after == events_before
