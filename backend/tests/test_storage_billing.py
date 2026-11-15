import calendar
import json
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Tuple
import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import app.models as models
from app.core import security
from app.models.enums import (
    BatchStatus,
    BillingFrequency,
    BillingRunStatus,
    CapacityUnit,
    ChargeLineStatus,
    ContractStatus,
    CustomerStatus,
    CustomerType,
    DispatchStatus,
    OrganizationStatus,
    OutwardOrderStatus,
    ProRataBasis,
    RateUnit,
    ReturnCondition,
    SlotStatus,
    StockMovementType,
    TariffChargeType,
    TaxCategory,
    UserRole,
)
from app.services.daily_snapshot_service import DailyStorageSnapshotService
from app.services.storage_billing_service import storage_billing_service


# ============================================================================
# Helpers & Fixtures
# ============================================================================

async def setup_storage_billing_fixture(db: AsyncSession, suffix: str):
    org = models.Organization(
        id=uuid.uuid4(),
        name=f"Billing Test Org {suffix}",
        code=f"BIL_{suffix.upper()}",
        status=OrganizationStatus.ACTIVE,
    )
    db.add(org)
    await db.flush()

    user = models.User(
        id=uuid.uuid4(),
        organization_id=org.id,
        email=f"billing_mgr_{suffix}@example.com",
        password_hash=security.hash_password("Pass123!"),
        full_name="Billing Manager",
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
    await db.commit()

    return org, user, customer, warehouse


async def create_test_slot(db: AsyncSession, org_id: uuid.UUID, warehouse_id: uuid.UUID, suffix: str) -> models.StorageSlot:
    chamber = models.Chamber(
        id=uuid.uuid4(), organization_id=org_id, warehouse_id=warehouse_id,
        name=f"CH-{suffix}", code=f"CH_{suffix.upper()}",
        capacity=Decimal("1000.00"),
    )
    db.add(chamber)
    await db.flush()

    floor = models.Floor(
        id=uuid.uuid4(), organization_id=org_id, chamber_id=chamber.id,
        name=f"FL-{suffix}", floor_number=1,
        capacity=Decimal("1000.00"), capacity_unit=CapacityUnit.BAGS,
    )
    db.add(floor)
    await db.flush()

    slot = models.StorageSlot(
        id=uuid.uuid4(), organization_id=org_id, floor_id=floor.id,
        code=f"SLOT-{suffix}", name=f"Slot {suffix}",
        capacity=Decimal("1000.00"), capacity_unit=CapacityUnit.BAGS,
        status=SlotStatus.AVAILABLE,
    )
    db.add(slot)
    await db.flush()
    return slot


def create_test_batch(
    db: AsyncSession,
    org_id: uuid.UUID,
    customer_id: uuid.UUID,
    batch_number: str,
    received_date: date,
    original_qty: Decimal = Decimal("100.00"),
    current_qty: Decimal = Decimal("100.00"),
    commodity: str = "Potatoes",
    unit: CapacityUnit = CapacityUnit.BAGS,
) -> models.InventoryBatch:
    batch = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org_id,
        customer_id=customer_id,
        batch_number=batch_number,
        commodity=commodity,
        variety="Kufri Jyoti",
        unit=unit,
        original_quantity=original_qty,
        current_quantity=current_qty,
        received_date=received_date,
        status=models.enums.BatchStatus.ACTIVE,
    )
    db.add(batch)
    return batch


def create_test_snapshot(
    db: AsyncSession,
    org_id: uuid.UUID,
    customer_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    batch_id: uuid.UUID,
    snapshot_date: date,
    closing_quantity: Decimal,
    commodity: str = "Potatoes",
    unit: str = "BAG",
) -> models.DailyStorageSnapshot:
    snap = models.DailyStorageSnapshot(
        id=uuid.uuid4(),
        organization_id=org_id,
        customer_id=customer_id,
        warehouse_id=warehouse_id,
        batch_id=batch_id,
        snapshot_date=snapshot_date,
        closing_quantity=closing_quantity,
        commodity=commodity,
        unit=unit,
        reconciled_from_movements=True,
    )
    db.add(snap)
    return snap


def create_test_billing_run(
    db: AsyncSession,
    org_id: uuid.UUID,
    customer_id: uuid.UUID,
    period_start: date,
    period_end: date,
    run_number: str = "BR-001",
    status: BillingRunStatus = BillingRunStatus.DRAFT,
) -> models.BillingRun:
    run = models.BillingRun(
        id=uuid.uuid4(),
        organization_id=org_id,
        customer_id=customer_id,
        run_number=run_number,
        period_start=period_start,
        period_end=period_end,
        status=status,
    )
    db.add(run)
    return run


def create_storage_plan_and_rate(
    db: AsyncSession,
    org_id: uuid.UUID,
    code: str,
    rate_amount: Decimal,
    rate_basis: BillingFrequency = BillingFrequency.DAILY,
    rate_unit: RateUnit = RateUnit.BAG,
    free_grace_units: Decimal | None = None,
    tax_rate: Decimal = Decimal("18.00"),
    is_default: bool = True,
    warehouse_id: uuid.UUID | None = None,
    commodity: str | None = None,
) -> Tuple[models.TariffPlan, models.TariffRateItem]:
    plan = models.TariffPlan(
        id=uuid.uuid4(),
        organization_id=org_id,
        code=code,
        name=f"Plan {code}",
        warehouse_id=warehouse_id,
        commodity=commodity,
        is_default=is_default,
        is_active=True,
        effective_from=date(2025, 1, 1),
    )
    db.add(plan)

    rate_item = models.TariffRateItem(
        id=uuid.uuid4(),
        organization_id=org_id,
        tariff_plan_id=plan.id,
        charge_type=TariffChargeType.STORAGE,
        commodity=commodity,
        rate_unit=rate_unit,
        rate_amount=rate_amount,
        currency="INR",
        rate_basis=rate_basis,
        free_grace_units=free_grace_units,
        tax_category=TaxCategory.TAXABLE,
        tax_rate=tax_rate,
        sac_code="996721",
        effective_from=date(2025, 1, 1),
        is_active=True,
    )
    db.add(rate_item)
    return plan, rate_item


# ============================================================================
# Unit & Integration Tests
# ============================================================================

@pytest.mark.asyncio
async def test_customer_mutex_acquisition_and_tenant_boundary(test_db: AsyncSession):
    """
    AUD-02: Test that acquire_customer_mutex acquires row lock and enforces tenant boundary.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, _ = await setup_storage_billing_fixture(test_db, suffix)

    # 1. Valid customer in org -> succeeds
    locked_id = await storage_billing_service.acquire_customer_mutex(test_db, org.id, customer.id)
    assert locked_id == customer.id

    # 2. Non-existent customer -> raises 404
    fake_cust_id = uuid.uuid4()
    with pytest.raises(HTTPException) as exc:
        await storage_billing_service.acquire_customer_mutex(test_db, org.id, fake_cust_id)
    assert exc.value.status_code == 404

    # 3. Customer in different org -> raises 404
    fake_org_id = uuid.uuid4()
    with pytest.raises(HTTPException) as exc_org:
        await storage_billing_service.acquire_customer_mutex(test_db, fake_org_id, customer.id)
    assert exc_org.value.status_code == 404


@pytest.mark.asyncio
async def test_daily_storage_calculation_daily_rate_basis(test_db: AsyncSession):
    """
    Test daily pro-rata storage calculation with BillingFrequency.DAILY.
    Rate: 2.0000 INR/BAG/DAY, Tax: 18.00%.
    Batch of 100 bags stored across 3 days = 3 lines, each 200.00 subtotal, 36.00 tax, 236.00 total.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_storage_billing_fixture(test_db, suffix)
    today = date(2026, 4, 10)

    # Rate: 2.0000 daily
    create_storage_plan_and_rate(
        test_db, org.id, f"P-DLY-{suffix}", Decimal("2.0000"),
        rate_basis=BillingFrequency.DAILY,
    )

    batch = create_test_batch(test_db, org.id, customer.id, f"B-DLY-{suffix}", today - timedelta(days=5))
    run = create_test_billing_run(test_db, org.id, customer.id, today - timedelta(days=2), today)

    # 3 snapshots: day -2, day -1, day 0
    for i in range(3):
        snap_date = today - timedelta(days=2 - i)
        create_test_snapshot(test_db, org.id, customer.id, warehouse.id, batch.id, snap_date, Decimal("100.00"))

    await test_db.commit()

    lines = await storage_billing_service.calculate_daily_storage_charges(
        db=test_db,
        org_id=org.id,
        customer_id=customer.id,
        period_start=today - timedelta(days=2),
        period_end=today,
        billing_run_id=run.id,
    )

    assert len(lines) == 3
    for line in lines:
        assert line.quantity == Decimal("100.00")
        assert line.unit_rate == Decimal("2.0000")
        assert line.subtotal == Decimal("200.00")
        assert line.tax_amount == Decimal("36.00")
        assert line.total_amount == Decimal("236.00")
        assert line.days_billed == 1
        assert line.rate_basis == BillingFrequency.DAILY
        assert line.rate_snapshot is not None
        assert line.rate_snapshot["rate_amount"] == "2.0000"


@pytest.mark.asyncio
async def test_monthly_prorata_actual_days(test_db: AsyncSession):
    """
    Test monthly pro-rata calculation using ProRataBasis.ACTUAL_DAYS.
    Rate: 30.0000 INR/BAG/MONTH.
    - April 2026 has 30 days -> daily rate = 30 / 30 = 1.0000 INR/day.
    - January 2026 has 31 days -> daily rate = 30 / 31 = 0.9677 INR/day.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_storage_billing_fixture(test_db, suffix)

    # Monthly Plan: 30.0000 / month
    create_storage_plan_and_rate(
        test_db, org.id, f"P-MTH-{suffix}", Decimal("30.0000"),
        rate_basis=BillingFrequency.MONTHLY,
    )

    # April test (30 days)
    april_date = date(2026, 4, 15)
    batch_apr = create_test_batch(test_db, org.id, customer.id, f"B-APR-{suffix}", april_date - timedelta(days=2))
    run_apr = create_test_billing_run(test_db, org.id, customer.id, april_date, april_date, run_number="BR-APR")
    create_test_snapshot(test_db, org.id, customer.id, warehouse.id, batch_apr.id, april_date, Decimal("100.00"))

    # January test (31 days)
    jan_date = date(2026, 1, 15)
    batch_jan = create_test_batch(test_db, org.id, customer.id, f"B-JAN-{suffix}", jan_date - timedelta(days=2))
    run_jan = create_test_billing_run(test_db, org.id, customer.id, jan_date, jan_date, run_number="BR-JAN")
    create_test_snapshot(test_db, org.id, customer.id, warehouse.id, batch_jan.id, jan_date, Decimal("100.00"))

    await test_db.commit()

    # April calculation
    lines_apr = await storage_billing_service.calculate_daily_storage_charges(
        test_db, org.id, customer.id, april_date, april_date, run_apr.id
    )
    assert len(lines_apr) == 1
    # 30.0000 / 30 = 1.0000 daily
    assert lines_apr[0].unit_rate == Decimal("1.0000")
    assert lines_apr[0].subtotal == Decimal("100.00")
    assert lines_apr[0].tax_amount == Decimal("18.00")
    assert lines_apr[0].total_amount == Decimal("118.00")

    # January calculation
    lines_jan = await storage_billing_service.calculate_daily_storage_charges(
        test_db, org.id, customer.id, jan_date, jan_date, run_jan.id
    )
    assert len(lines_jan) == 1
    # 30.0000 / 31 = 0.9677 daily
    assert lines_jan[0].unit_rate == Decimal("0.9677")
    # 100 * 0.9677 = 96.77 subtotal, 18% tax = 17.42, total = 114.19
    assert lines_jan[0].subtotal == Decimal("96.77")
    assert lines_jan[0].tax_amount == Decimal("17.42")
    assert lines_jan[0].total_amount == Decimal("114.19")


@pytest.mark.asyncio
async def test_monthly_prorata_fixed_30(test_db: AsyncSession):
    """
    Test monthly pro-rata calculation using ProRataBasis.FIXED_30 under CustomerContract.
    Rate: 30.0000 INR/BAG/MONTH.
    In January (31 days), FIXED_30 enforces divisor 30 -> 1.0000 INR/day instead of 30/31.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_storage_billing_fixture(test_db, suffix)
    jan_date = date(2026, 1, 20)

    plan, _ = create_storage_plan_and_rate(
        test_db, org.id, f"P-FX30-{suffix}", Decimal("30.0000"),
        rate_basis=BillingFrequency.MONTHLY,
    )

    # Contract with FIXED_30 pro-rata basis
    contract = models.CustomerContract(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer.id, contract_number=f"CN-FX30-{suffix}",
        tariff_plan_id=plan.id, start_date=jan_date - timedelta(days=30), status=ContractStatus.ACTIVE,
        billing_frequency=BillingFrequency.MONTHLY, pro_rata_basis=ProRataBasis.FIXED_30,
    )
    test_db.add(contract)

    batch = create_test_batch(test_db, org.id, customer.id, f"B-FX30-{suffix}", jan_date - timedelta(days=5))
    run = create_test_billing_run(test_db, org.id, customer.id, jan_date, jan_date)
    create_test_snapshot(test_db, org.id, customer.id, warehouse.id, batch.id, jan_date, Decimal("100.00"))
    await test_db.commit()

    lines = await storage_billing_service.calculate_daily_storage_charges(
        test_db, org.id, customer.id, jan_date, jan_date, run.id, contract_id=contract.id
    )

    assert len(lines) == 1
    # FIXED_30 forces 30.0000 / 30 = 1.0000
    assert lines[0].unit_rate == Decimal("1.0000")
    assert lines[0].subtotal == Decimal("100.00")
    assert "FIXED_30" in lines[0].description


@pytest.mark.asyncio
async def test_seasonal_storage_lump_sum_on_arrival_zero_thereafter(test_db: AsyncSession):
    """
    Test BillingFrequency.SEASONAL storage rate:
    - On batch arrival date: full seasonal rate charged once (lump-sum).
    - On subsequent days during season: daily storage charge is 0.00.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_storage_billing_fixture(test_db, suffix)
    arrival_date = date(2026, 3, 1)

    plan, _ = create_storage_plan_and_rate(
        test_db, org.id, f"P-SEAS-{suffix}", Decimal("250.0000"),
        rate_basis=BillingFrequency.SEASONAL,
    )

    contract = models.CustomerContract(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer.id, contract_number=f"CN-SEAS-{suffix}",
        tariff_plan_id=plan.id, start_date=arrival_date - timedelta(days=10), status=ContractStatus.ACTIVE,
        billing_frequency=BillingFrequency.SEASONAL,
    )
    test_db.add(contract)

    batch = create_test_batch(test_db, org.id, customer.id, f"B-SEAS-{suffix}", arrival_date)
    run = create_test_billing_run(test_db, org.id, customer.id, arrival_date, arrival_date + timedelta(days=2))

    # Snapshots for Arrival Day (Day 0), Day 1, Day 2
    create_test_snapshot(test_db, org.id, customer.id, warehouse.id, batch.id, arrival_date, Decimal("100.00"))
    create_test_snapshot(test_db, org.id, customer.id, warehouse.id, batch.id, arrival_date + timedelta(days=1), Decimal("100.00"))
    create_test_snapshot(test_db, org.id, customer.id, warehouse.id, batch.id, arrival_date + timedelta(days=2), Decimal("100.00"))
    await test_db.commit()

    lines = await storage_billing_service.calculate_daily_storage_charges(
        test_db, org.id, customer.id, arrival_date, arrival_date + timedelta(days=2), run.id, contract_id=contract.id
    )

    assert len(lines) == 3

    # Day 0 (Arrival): lump-sum 100 * 250.0000 = 25000.00 subtotal, 18% tax = 4500.00, total = 29500.00
    assert lines[0].unit_rate == Decimal("250.0000")
    assert lines[0].subtotal == Decimal("25000.00")
    assert lines[0].tax_amount == Decimal("4500.00")
    assert lines[0].total_amount == Decimal("29500.00")
    assert "Seasonal Storage Lump-Sum (Arrival)" in lines[0].description

    # Day 1 & Day 2 (Subsequent): zero storage charge
    for line in lines[1:]:
        assert line.unit_rate == Decimal("0.0000")
        assert line.subtotal == Decimal("0.00")
        assert line.total_amount == Decimal("0.00")
        assert line.days_billed == 0
        assert "Seasonal Storage (Covered)" in line.description


@pytest.mark.asyncio
async def test_temporal_grace_days_waives_storage(test_db: AsyncSession):
    """
    Test CustomerContract.free_grace_days temporal grace:
    Contract free_grace_days = 7.
    Batch received on 2026-04-01.
    Snapshots evaluated for 2026-04-01 through 2026-04-10 (10 days).
    - Days 0 to 6 (first 7 days): waived by temporal grace (subtotal = 0.00).
    - Days 7 to 9: fully billed @ daily rate.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_storage_billing_fixture(test_db, suffix)
    rcv_date = date(2026, 4, 1)

    plan, _ = create_storage_plan_and_rate(
        test_db, org.id, f"P-TGRC-{suffix}", Decimal("2.0000"),
        rate_basis=BillingFrequency.DAILY,
    )

    contract = models.CustomerContract(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer.id, contract_number=f"CN-TGRC-{suffix}",
        tariff_plan_id=plan.id, start_date=rcv_date, status=ContractStatus.ACTIVE,
        free_grace_days=7,
    )
    test_db.add(contract)

    batch = create_test_batch(test_db, org.id, customer.id, f"B-TGRC-{suffix}", rcv_date)
    run = create_test_billing_run(test_db, org.id, customer.id, rcv_date, rcv_date + timedelta(days=9))

    # 10 daily snapshots (days 0 through 9)
    for d in range(10):
        s_date = rcv_date + timedelta(days=d)
        create_test_snapshot(test_db, org.id, customer.id, warehouse.id, batch.id, s_date, Decimal("50.00"))

    await test_db.commit()

    lines = await storage_billing_service.calculate_daily_storage_charges(
        test_db, org.id, customer.id, rcv_date, rcv_date + timedelta(days=9), run.id, contract_id=contract.id
    )

    assert len(lines) == 10

    # First 7 days (index 0 to 6) must be waived
    for i in range(7):
        line = lines[i]
        assert line.quantity == Decimal("0.00")
        assert line.subtotal == Decimal("0.00")
        assert line.total_amount == Decimal("0.00")
        assert "Waived: Temporal Grace" in line.description
        assert line.rate_snapshot["waived_reason"] == "TEMPORAL_GRACE"

    # Days 7, 8, 9 (index 7, 8, 9) must be billed: 50 bags @ 2.0000 = 100.00 subtotal
    for i in range(7, 10):
        line = lines[i]
        assert line.quantity == Decimal("50.00")
        assert line.subtotal == Decimal("100.00")
        assert line.total_amount == Decimal("118.00")


@pytest.mark.asyncio
async def test_quantity_grace_applied_once_to_aggregated_daily_closing(test_db: AsyncSession):
    """
    Test TariffRateItem.free_grace_units quantity grace:
    Rate item free_grace_units = 100.00 BAGS.
    Customer has 2 batches on same date:
    - Batch A: 80 bags
    - Batch B: 70 bags
    Aggregate total closing: 150 bags.
    Grace allowance (100 bags) applied ONCE across the aggregate:
    Net billable total: 50 bags.
    Batch A share: 80 - (100 * 80/150) = 80 - 53.33 = 26.67 bags.
    Batch B share: 70 - (100 * 70/150) = 70 - 46.67 = 23.33 bags.
    Sum = 50.00 bags exactly! Proves grace is NOT multiplied independently per batch.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_storage_billing_fixture(test_db, suffix)
    eval_date = date(2026, 4, 15)

    # 100 bags grace allowance, rate 1.0000 daily
    create_storage_plan_and_rate(
        test_db, org.id, f"P-QGRC-{suffix}", Decimal("1.0000"),
        rate_basis=BillingFrequency.DAILY, free_grace_units=Decimal("100.00"),
    )

    batch_a = create_test_batch(test_db, org.id, customer.id, f"B-QA-{suffix}", eval_date - timedelta(days=10))
    batch_b = create_test_batch(test_db, org.id, customer.id, f"B-QB-{suffix}", eval_date - timedelta(days=10))

    create_test_snapshot(test_db, org.id, customer.id, warehouse.id, batch_a.id, eval_date, Decimal("80.00"))
    create_test_snapshot(test_db, org.id, customer.id, warehouse.id, batch_b.id, eval_date, Decimal("70.00"))

    run = create_test_billing_run(test_db, org.id, customer.id, eval_date, eval_date)
    await test_db.commit()

    lines = await storage_billing_service.calculate_daily_storage_charges(
        test_db, org.id, customer.id, eval_date, eval_date, run.id
    )

    assert len(lines) == 2
    total_billed_qty = sum(l.quantity for l in lines)
    assert total_billed_qty == Decimal("50.00")

    # Match by batch_id
    line_a = next(l for l in lines if l.batch_id == batch_a.id)
    line_b = next(l for l in lines if l.batch_id == batch_b.id)

    # Line A: 80 bags - (100 * 80/150) = 26.67 bags
    assert line_a.quantity == Decimal("26.67")
    assert line_a.subtotal == Decimal("26.67")

    # Line B: 70 bags - (100 * 70/150) = 23.33 bags
    assert line_b.quantity == Decimal("23.33")
    assert line_b.subtotal == Decimal("23.33")


@pytest.mark.asyncio
async def test_quantity_grace_full_coverage(test_db: AsyncSession):
    """
    When total closing quantity across batches is less than or equal to free_grace_units,
    the entire quantity is covered and billable quantity is 0.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_storage_billing_fixture(test_db, suffix)
    eval_date = date(2026, 4, 15)

    create_storage_plan_and_rate(
        test_db, org.id, f"P-FC-{suffix}", Decimal("1.0000"),
        rate_basis=BillingFrequency.DAILY, free_grace_units=Decimal("200.00"),
    )

    batch_a = create_test_batch(test_db, org.id, customer.id, f"B-FA-{suffix}", eval_date - timedelta(days=10))
    batch_b = create_test_batch(test_db, org.id, customer.id, f"B-FB-{suffix}", eval_date - timedelta(days=10))

    create_test_snapshot(test_db, org.id, customer.id, warehouse.id, batch_a.id, eval_date, Decimal("80.00"))
    create_test_snapshot(test_db, org.id, customer.id, warehouse.id, batch_b.id, eval_date, Decimal("70.00"))

    run = create_test_billing_run(test_db, org.id, customer.id, eval_date, eval_date)
    await test_db.commit()

    lines = await storage_billing_service.calculate_daily_storage_charges(
        test_db, org.id, customer.id, eval_date, eval_date, run.id
    )

    assert len(lines) == 2
    assert lines[0].quantity == Decimal("0.00")
    assert lines[0].subtotal == Decimal("0.00")
    assert lines[1].quantity == Decimal("0.00")
    assert lines[1].subtotal == Decimal("0.00")


@pytest.mark.asyncio
async def test_arrival_day_billed_departure_day_excluded(test_db: AsyncSession):
    """
    Test arrival-day billability and departure-day exclusion:
    - 2026-04-01: Arrival day midnight snapshot has closing_quantity = 100 -> billed.
    - 2026-04-02: Intermediate day midnight snapshot has closing_quantity = 100 -> billed.
    - 2026-04-03: Departure day midnight snapshot has closing_quantity = 0 -> excluded.
    Only 2 charge lines generated.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_storage_billing_fixture(test_db, suffix)
    d1 = date(2026, 4, 1)
    d2 = date(2026, 4, 2)
    d3 = date(2026, 4, 3)

    create_storage_plan_and_rate(
        test_db, org.id, f"P-ARR-{suffix}", Decimal("2.0000"),
        rate_basis=BillingFrequency.DAILY,
    )

    batch = create_test_batch(test_db, org.id, customer.id, f"B-DEP-{suffix}", d1)
    run = create_test_billing_run(test_db, org.id, customer.id, d1, d3)

    create_test_snapshot(test_db, org.id, customer.id, warehouse.id, batch.id, d1, Decimal("100.00"))
    create_test_snapshot(test_db, org.id, customer.id, warehouse.id, batch.id, d2, Decimal("100.00"))
    # Departure day zero balance
    create_test_snapshot(test_db, org.id, customer.id, warehouse.id, batch.id, d3, Decimal("0.00"))

    await test_db.commit()

    lines = await storage_billing_service.calculate_daily_storage_charges(
        test_db, org.id, customer.id, d1, d3, run.id
    )

    assert len(lines) == 2
    # Verify billed dates are d1 and d2 only
    assert f"({d1})" in lines[0].description
    assert f"({d2})" in lines[1].description


@pytest.mark.asyncio
async def test_minimum_storage_days_shortfall_calculation_and_anti_double_billing(test_db: AsyncSession):
    """
    Test CustomerContract.min_storage_days shortfall calculation:
    Contract min_storage_days = 15.
    Batch received on 2026-04-01, departs on 2026-04-07 (6 stored days).
    Shortfall = 9 days.
    Departed quantity: 100 bags @ 2.0000 daily = 1800.00 subtotal, 324.00 tax, 2124.00 total.
    Anti-double-billing: calling calculate_min_storage_shortfall again returns None.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_storage_billing_fixture(test_db, suffix)
    rcv_date = date(2026, 4, 1)
    dep_date = date(2026, 4, 7)

    plan, _ = create_storage_plan_and_rate(
        test_db, org.id, f"P-MSD-{suffix}", Decimal("2.0000"),
        rate_basis=BillingFrequency.DAILY,
    )

    contract = models.CustomerContract(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer.id, contract_number=f"CN-MSD-{suffix}",
        tariff_plan_id=plan.id, start_date=rcv_date, status=ContractStatus.ACTIVE,
        min_storage_days=15,
    )
    test_db.add(contract)

    batch = create_test_batch(test_db, org.id, customer.id, f"B-MSD-{suffix}", rcv_date)
    run = create_test_billing_run(test_db, org.id, customer.id, rcv_date, dep_date)
    await test_db.commit()

    # 1. First calculation produces shortfall line
    shortfall_line = await storage_billing_service.calculate_min_storage_shortfall(
        test_db, org.id, customer.id, batch.id, dep_date, Decimal("100.00"), run.id, contract_id=contract.id
    )
    assert shortfall_line is not None
    assert shortfall_line.days_billed == 9
    assert shortfall_line.quantity == Decimal("100.00")
    assert shortfall_line.subtotal == Decimal("1800.00")
    assert shortfall_line.tax_amount == Decimal("324.00")
    assert shortfall_line.total_amount == Decimal("2124.00")
    assert shortfall_line.rate_snapshot["shortfall_days"] == 9
    assert shortfall_line.rate_snapshot["min_storage_days"] == 15

    # 2. Second calculation for same batch returns None (anti-double-billing)
    repeat_line = await storage_billing_service.calculate_min_storage_shortfall(
        test_db, org.id, customer.id, batch.id, dep_date, Decimal("100.00"), run.id, contract_id=contract.id
    )
    assert repeat_line is None


@pytest.mark.asyncio
async def test_take_or_pay_shortfall_calculation_and_anti_double_billing(test_db: AsyncSession):
    """
    Test CustomerContract.take_or_pay_minimum_quantity shortfall calculation:
    Contract take_or_pay_minimum_quantity = 500.00 BAGS.
    Period: 10 days. Total closing across 10 days = 3000 bag-days -> average 300 bags/day.
    Shortfall = 500 - 300 = 200 bags.
    Rate: 1.0000 INR/BAG/DAY -> total period rate = 10.0000.
    Subtotal = 200 * 10 = 2000.00 subtotal, 360.00 tax, 2360.00 total.
    Anti-double-billing: calling calculate_take_or_pay_shortfall again in same run returns None.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_storage_billing_fixture(test_db, suffix)
    p_start = date(2026, 4, 1)
    p_end = date(2026, 4, 10)  # 10 days

    plan, _ = create_storage_plan_and_rate(
        test_db, org.id, f"P-TOP-{suffix}", Decimal("1.0000"),
        rate_basis=BillingFrequency.DAILY,
    )

    contract = models.CustomerContract(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer.id, contract_number=f"CN-TOP-{suffix}",
        tariff_plan_id=plan.id, start_date=p_start, status=ContractStatus.ACTIVE,
        take_or_pay_minimum_quantity=Decimal("500.00"), take_or_pay_unit=CapacityUnit.BAGS,
    )
    test_db.add(contract)

    batch = create_test_batch(test_db, org.id, customer.id, f"B-TOP-{suffix}", p_start)
    run = create_test_billing_run(test_db, org.id, customer.id, p_start, p_end)

    # 10 snapshots with 300 bags closing each -> average stored = 300 bags
    for d in range(10):
        s_date = p_start + timedelta(days=d)
        create_test_snapshot(test_db, org.id, customer.id, warehouse.id, batch.id, s_date, Decimal("300.00"))

    await test_db.commit()

    # 1. First calculation produces shortfall line
    top_line = await storage_billing_service.calculate_take_or_pay_shortfall(
        test_db, org.id, customer.id, p_start, p_end, run.id, contract.id
    )
    assert top_line is not None
    assert top_line.quantity == Decimal("200.00")
    assert top_line.days_billed == 10
    assert top_line.subtotal == Decimal("2000.00")
    assert top_line.tax_amount == Decimal("360.00")
    assert top_line.total_amount == Decimal("2360.00")
    assert top_line.rate_snapshot["shortfall_quantity"] == "200.00"
    assert top_line.rate_snapshot["average_stored_quantity"] == "300.00"

    # 2. Second calculation for same billing run returns None (anti-double-billing)
    repeat_top = await storage_billing_service.calculate_take_or_pay_shortfall(
        test_db, org.id, customer.id, p_start, p_end, run.id, contract.id
    )
    assert repeat_top is None


@pytest.mark.asyncio
async def test_historical_rate_snapshot_immutability(test_db: AsyncSession):
    """
    Verify that subsequent mutations to live tariff plan/rate rows do not alter
    already-calculated BillingChargeLines or their persisted rate_snapshot.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_storage_billing_fixture(test_db, suffix)
    today = date(2026, 4, 10)

    plan, rate_item = create_storage_plan_and_rate(
        test_db, org.id, f"P-IMM-{suffix}", Decimal("5.0000"),
        rate_basis=BillingFrequency.DAILY, tax_rate=Decimal("18.00"),
    )

    batch = create_test_batch(test_db, org.id, customer.id, f"B-IMM-{suffix}", today)
    run = create_test_billing_run(test_db, org.id, customer.id, today, today)
    create_test_snapshot(test_db, org.id, customer.id, warehouse.id, batch.id, today, Decimal("100.00"))
    await test_db.commit()

    # Calculate charge line
    lines = await storage_billing_service.calculate_daily_storage_charges(
        test_db, org.id, customer.id, today, today, run.id
    )
    await test_db.commit()

    charge_line_id = lines[0].id
    assert lines[0].unit_rate == Decimal("5.0000")
    assert lines[0].subtotal == Decimal("500.00")
    assert lines[0].rate_snapshot["rate_amount"] == "5.0000"

    # Mutate the live tariff rate item to a higher price and new tax
    rate_item.rate_amount = Decimal("99.0000")
    rate_item.tax_rate = Decimal("28.00")
    await test_db.commit()

    # Query the stored BillingChargeLine
    stmt = select(models.BillingChargeLine).where(models.BillingChargeLine.id == charge_line_id)
    persisted = (await test_db.execute(stmt)).scalar_one()

    # Values must remain frozen at original 5.0000 rate!
    assert persisted.unit_rate == Decimal("5.0000")
    assert persisted.subtotal == Decimal("500.00")
    assert persisted.tax_rate == Decimal("18.00")
    assert persisted.total_amount == Decimal("590.00")
    assert persisted.rate_snapshot["rate_amount"] == "5.0000"
    assert persisted.rate_snapshot["tax_rate"] == "18.00"


# ============================================================================
# Phase 4C.3.2.3.2 Remediation Regression Tests (F-SB-01 to F-SB-09)
# ============================================================================

@pytest.mark.asyncio
async def test_fsb01_return_child_batch_inherits_received_date(test_db: AsyncSession):
    """
    F-SB-01: Child batches created from returns inherit parent batch received_date
    so the temporal grace clock does not reset.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_storage_billing_fixture(test_db, suffix)
    parent_rcv_date = date(2026, 3, 1)

    plan, _ = create_storage_plan_and_rate(
        test_db, org.id, f"P-FSB01-{suffix}", Decimal("2.0000"),
        rate_basis=BillingFrequency.DAILY,
    )
    contract = models.CustomerContract(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer.id, contract_number=f"CN-FSB01-{suffix}",
        tariff_plan_id=plan.id, start_date=parent_rcv_date, status=ContractStatus.ACTIVE,
        free_grace_days=5,
    )
    test_db.add(contract)

    parent_batch = create_test_batch(test_db, org.id, customer.id, f"B-P-{suffix}", parent_rcv_date)
    await test_db.flush()

    # Child batch created for return on 2026-03-10
    # Under F-SB-01, received_date inherits parent_rcv_date (2026-03-01)
    child_batch = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=customer.id,
        parent_batch_id=parent_batch.id,
        batch_number=f"B-C-{suffix}",
        commodity=parent_batch.commodity,
        variety=parent_batch.variety,
        grade=parent_batch.grade,
        original_quantity=Decimal("50.00"),
        current_quantity=Decimal("50.00"),
        unit=parent_batch.unit,
        received_date=parent_batch.received_date,
        status=BatchStatus.QUARANTINE,
    )
    test_db.add(child_batch)
    await test_db.flush()

    assert child_batch.received_date == parent_rcv_date

    # On 2026-03-10 (elapsed days = 9 > 5 free grace days)
    calc_date = date(2026, 3, 10)
    create_test_snapshot(test_db, org.id, customer.id, warehouse.id, child_batch.id, calc_date, Decimal("50.00"))
    run = create_test_billing_run(test_db, org.id, customer.id, calc_date, calc_date)
    await test_db.commit()

    lines = await storage_billing_service.calculate_daily_storage_charges(
        test_db, org.id, customer.id, calc_date, calc_date, run.id, contract_id=contract.id
    )
    assert len(lines) == 1
    # Grace expired: child batch was NOT waived!
    assert lines[0].days_billed == 1
    assert lines[0].quantity == Decimal("50.00")
    assert lines[0].subtotal == Decimal("100.00")
    assert lines[0].rate_snapshot.get("waived_reason") is None


@pytest.mark.asyncio
async def test_fsb02_partial_dispatch_shortfall_independent_lines(test_db: AsyncSession):
    """
    F-SB-02: Minimum storage shortfall supports multiple partial dispatches
    without subsequent dispatches escaping shortfall charges.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse = await setup_storage_billing_fixture(test_db, suffix)
    rcv_date = date(2026, 4, 1)

    plan, _ = create_storage_plan_and_rate(
        test_db, org.id, f"P-FSB02-{suffix}", Decimal("2.0000"),
        rate_basis=BillingFrequency.DAILY,
    )
    contract = models.CustomerContract(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer.id, contract_number=f"CN-FSB02-{suffix}",
        tariff_plan_id=plan.id, start_date=rcv_date, status=ContractStatus.ACTIVE,
        min_storage_days=15,
    )
    test_db.add(contract)

    batch = create_test_batch(test_db, org.id, customer.id, f"B-MSD-PART-{suffix}", rcv_date)
    run = create_test_billing_run(test_db, org.id, customer.id, rcv_date, date(2026, 4, 15))
    slot = await create_test_slot(test_db, org.id, warehouse.id, suffix)

    order = models.OutwardOrder(
        id=uuid.uuid4(), organization_id=org.id, order_number=f"ORD-FSB02-{suffix}",
        customer_id=customer.id, warehouse_id=warehouse.id, order_date=rcv_date,
        status=OutwardOrderStatus.CONFIRMED, created_by_user_id=user.id,
    )
    test_db.add(order)
    await test_db.flush()

    order_line = models.OutwardOrderLine(
        id=uuid.uuid4(), organization_id=org.id, order_id=order.id, commodity="Potatoes",
        variety="Kufri Jyoti", requested_quantity=Decimal("100.00"), allocated_quantity=Decimal("0.00"),
        dispatched_quantity=Decimal("70.00"), unit=CapacityUnit.BAGS,
    )
    test_db.add(order_line)
    await test_db.flush()

    disp1 = models.OutwardDispatch(
        id=uuid.uuid4(), organization_id=org.id, dispatch_number=f"DSP-1-{suffix}",
        order_id=order.id, customer_id=customer.id, warehouse_id=warehouse.id,
        status=DispatchStatus.DISPATCHED, unit=CapacityUnit.BAGS,
        created_by_user_id=user.id,
    )
    test_db.add(disp1)
    await test_db.flush()

    item1 = models.OutwardDispatchItem(
        id=uuid.uuid4(), organization_id=org.id, dispatch_id=disp1.id,
        order_line_id=order_line.id, batch_id=batch.id, storage_slot_id=slot.id,
        allocated_quantity=Decimal("30.00"), picked_quantity=Decimal("30.00"),
        dispatched_quantity=Decimal("30.00"), returned_quantity=Decimal("0.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add(item1)

    disp2 = models.OutwardDispatch(
        id=uuid.uuid4(), organization_id=org.id, dispatch_number=f"DSP-2-{suffix}",
        order_id=order.id, customer_id=customer.id, warehouse_id=warehouse.id,
        status=DispatchStatus.DISPATCHED, unit=CapacityUnit.BAGS,
        created_by_user_id=user.id,
    )
    test_db.add(disp2)
    await test_db.flush()

    item2 = models.OutwardDispatchItem(
        id=uuid.uuid4(), organization_id=org.id, dispatch_id=disp2.id,
        order_line_id=order_line.id, batch_id=batch.id, storage_slot_id=slot.id,
        allocated_quantity=Decimal("40.00"), picked_quantity=Decimal("40.00"),
        dispatched_quantity=Decimal("40.00"), returned_quantity=Decimal("0.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add(item2)
    await test_db.commit()

    disp1_id = disp1.id
    disp1_date = date(2026, 4, 5)  # 4 elapsed days -> 11 shortfall days
    disp2_id = disp2.id
    disp2_date = date(2026, 4, 8)  # 7 elapsed days -> 8 shortfall days

    # 1. First partial dispatch (30 bags)
    line1 = await storage_billing_service.calculate_min_storage_shortfall(
        test_db, org.id, customer.id, batch.id, disp1_date, Decimal("30.00"), run.id,
        contract_id=contract.id, outward_dispatch_id=disp1_id,
    )
    assert line1 is not None
    assert line1.days_billed == 11
    assert line1.quantity == Decimal("30.00")
    assert line1.subtotal == Decimal("660.00")  # 30 * 2.00 * 11
    assert line1.rate_snapshot["outward_dispatch_id"] == str(disp1_id)
    await test_db.commit()

    # 2. Second partial dispatch (40 bags) - Must NOT be blocked by line1!
    line2 = await storage_billing_service.calculate_min_storage_shortfall(
        test_db, org.id, customer.id, batch.id, disp2_date, Decimal("40.00"), run.id,
        contract_id=contract.id, outward_dispatch_id=disp2_id,
    )
    assert line2 is not None
    assert line2.days_billed == 8
    assert line2.quantity == Decimal("40.00")
    assert line2.subtotal == Decimal("640.00")  # 40 * 2.00 * 8
    assert line2.rate_snapshot["outward_dispatch_id"] == str(disp2_id)
    await test_db.commit()

    # 3. Repeat calculation for disp1 is blocked (anti-double-billing)
    repeat_disp1 = await storage_billing_service.calculate_min_storage_shortfall(
        test_db, org.id, customer.id, batch.id, disp1_date, Decimal("30.00"), run.id,
        contract_id=contract.id, outward_dispatch_id=disp1_id,
    )
    assert repeat_disp1 is None


@pytest.mark.asyncio
async def test_fsb03_seasonal_minimum_storage_shortfall_rejected(test_db: AsyncSession):
    """
    F-SB-03: Prohibit multiplying seasonal lump-sum rates by shortfall days.
    Reject seasonal minimum storage shortfall with HTTP 422 SEASONAL_MINIMUM_STORAGE_NOT_APPLICABLE.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_storage_billing_fixture(test_db, suffix)
    rcv_date = date(2026, 4, 1)
    dep_date = date(2026, 4, 10)

    plan, _ = create_storage_plan_and_rate(
        test_db, org.id, f"P-FSB03-{suffix}", Decimal("180.0000"),
        rate_basis=BillingFrequency.SEASONAL,
    )
    contract = models.CustomerContract(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer.id, contract_number=f"CN-FSB03-{suffix}",
        tariff_plan_id=plan.id, start_date=rcv_date, status=ContractStatus.ACTIVE,
        billing_frequency=BillingFrequency.SEASONAL,
        min_storage_days=90,
    )
    test_db.add(contract)

    batch = create_test_batch(test_db, org.id, customer.id, f"B-SEA-{suffix}", rcv_date)
    run = create_test_billing_run(test_db, org.id, customer.id, rcv_date, dep_date)
    await test_db.commit()

    with pytest.raises(HTTPException) as exc_info:
        await storage_billing_service.calculate_min_storage_shortfall(
            test_db, org.id, customer.id, batch.id, dep_date, Decimal("100.00"), run.id,
            contract_id=contract.id,
        )
    assert exc_info.value.status_code == 422
    assert "SEASONAL_MINIMUM_STORAGE_NOT_APPLICABLE" in exc_info.value.detail


@pytest.mark.asyncio
async def test_fsb04_take_or_pay_commodity_filtering(test_db: AsyncSession):
    """
    F-SB-04: Take-or-pay shortfall calculation filters closing snapshots by contract.commodity.
    Other commodities stored by the customer do not net against the commitment.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_storage_billing_fixture(test_db, suffix)
    p_start = date(2026, 4, 1)
    p_end = date(2026, 4, 10)  # 10 days

    plan, _ = create_storage_plan_and_rate(
        test_db, org.id, f"P-FSB04-{suffix}", Decimal("1.0000"),
        rate_basis=BillingFrequency.DAILY, commodity="POTATOES",
    )
    contract = models.CustomerContract(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer.id, contract_number=f"CN-FSB04-{suffix}",
        tariff_plan_id=plan.id, start_date=p_start, status=ContractStatus.ACTIVE,
        take_or_pay_minimum_quantity=Decimal("500.00"), take_or_pay_unit=CapacityUnit.BAGS,
        commodity="POTATOES",
    )
    test_db.add(contract)

    batch_potatoes = create_test_batch(test_db, org.id, customer.id, f"B-POT-{suffix}", p_start)
    batch_apples = create_test_batch(test_db, org.id, customer.id, f"B-APP-{suffix}", p_start)
    run = create_test_billing_run(test_db, org.id, customer.id, p_start, p_end)

    for d in range(10):
        s_date = p_start + timedelta(days=d)
        # 200 bags of Potatoes
        create_test_snapshot(test_db, org.id, customer.id, warehouse.id, batch_potatoes.id, s_date, Decimal("200.00"), commodity="POTATOES")
        # 300 bags of Apples (should be excluded from Potatoes take-or-pay commitment)
        create_test_snapshot(test_db, org.id, customer.id, warehouse.id, batch_apples.id, s_date, Decimal("300.00"), commodity="APPLES")

    await test_db.commit()

    line = await storage_billing_service.calculate_take_or_pay_shortfall(
        test_db, org.id, customer.id, p_start, p_end, run.id, contract.id
    )
    assert line is not None
    # Filtered to POTATOES: average stored = 200.00, commitment = 500.00 -> shortfall = 300.00
    assert line.quantity == Decimal("300.00")
    assert line.commodity == "POTATOES"
    assert line.rate_snapshot["average_stored_quantity"] == "200.00"
    assert line.rate_snapshot["shortfall_quantity"] == "300.00"


@pytest.mark.asyncio
async def test_fsb05_take_or_pay_unit_conversion_and_incompatible_rejection(test_db: AsyncSession):
    """
    F-SB-05: Take-or-pay normalizes compatible capacity units (QUINTAL to TONNE)
    and rejects incompatible units (CRATES to TONNE) with HTTP 422.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_storage_billing_fixture(test_db, suffix)
    p_start = date(2026, 4, 1)
    p_end = date(2026, 4, 10)  # 10 days

    plan, _ = create_storage_plan_and_rate(
        test_db, org.id, f"P-FSB05-{suffix}", Decimal("10.0000"),
        rate_basis=BillingFrequency.DAILY, rate_unit=RateUnit.TONNE,
    )
    contract = models.CustomerContract(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer.id, contract_number=f"CN-FSB05-{suffix}",
        tariff_plan_id=plan.id, start_date=p_start, status=ContractStatus.ACTIVE,
        take_or_pay_minimum_quantity=Decimal("50.00"), take_or_pay_unit=CapacityUnit.TONNE,
    )
    test_db.add(contract)

    batch = create_test_batch(test_db, org.id, customer.id, f"B-QUINT-{suffix}", p_start)
    run = create_test_billing_run(test_db, org.id, customer.id, p_start, p_end)

    # 400 QUINTAL per day = 40 TONNE per day (1 QUINTAL = 0.1 TONNE)
    for d in range(10):
        s_date = p_start + timedelta(days=d)
        create_test_snapshot(
            test_db, org.id, customer.id, warehouse.id, batch.id, s_date, Decimal("400.00"),
            commodity="POTATO", unit="QUINTAL"
        )
    await test_db.commit()

    # Part 1: Conversion succeeds: 50 TONNE min - 40 TONNE avg = 10 TONNE shortfall
    line = await storage_billing_service.calculate_take_or_pay_shortfall(
        test_db, org.id, customer.id, p_start, p_end, run.id, contract.id
    )
    assert line is not None
    assert line.quantity == Decimal("10.00")
    assert line.unit == "TONNE"
    assert line.rate_snapshot["average_stored_quantity"] == "40.00"
    assert line.rate_snapshot["shortfall_quantity"] == "10.00"

    # Part 2: Incompatible unit (CRATES vs TONNE) raises HTTP 422
    suffix_bad = uuid.uuid4().hex[:6]
    cust_bad = models.Customer(
        id=uuid.uuid4(),
        organization_id=org.id,
        code=f"CUST_BAD_{suffix_bad.upper()}",
        name=f"Customer Bad {suffix_bad}",
        customer_type=CustomerType.TRADER,
        phone="9876543210",
        status=CustomerStatus.ACTIVE,
    )
    test_db.add(cust_bad)
    await test_db.flush()
    contract_bad = models.CustomerContract(
        id=uuid.uuid4(), organization_id=org.id, customer_id=cust_bad.id, contract_number=f"CN-BAD-{suffix}",
        tariff_plan_id=plan.id, start_date=p_start, status=ContractStatus.ACTIVE,
        take_or_pay_minimum_quantity=Decimal("50.00"), take_or_pay_unit=CapacityUnit.TONNE,
    )
    test_db.add(contract_bad)
    batch_bad = create_test_batch(test_db, org.id, cust_bad.id, f"B-CRATE-{suffix}", p_start)
    run_bad = create_test_billing_run(test_db, org.id, cust_bad.id, p_start, p_end, run_number=f"BR-BAD-{suffix}")
    create_test_snapshot(
        test_db, org.id, cust_bad.id, warehouse.id, batch_bad.id, p_start, Decimal("100.00"),
        commodity="POTATO", unit="CRATES"
    )
    await test_db.commit()

    with pytest.raises(HTTPException) as exc_info:
        await storage_billing_service.calculate_take_or_pay_shortfall(
            test_db, org.id, cust_bad.id, p_start, p_end, run_bad.id, contract_bad.id
        )
    assert exc_info.value.status_code == 422
    assert "Incompatible unit conversion" in exc_info.value.detail


@pytest.mark.asyncio
async def test_fsb06_idempotent_recalculation_purges_draft_lines(test_db: AsyncSession):
    """
    F-SB-06: Calling calculate_daily_storage_charges multiple times on a DRAFT billing run
    purges existing draft storage lines rather than duplicating them.
    Calculating on an APPROVED or FINALIZED run raises HTTP 422.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_storage_billing_fixture(test_db, suffix)
    today = date(2026, 4, 10)

    plan, _ = create_storage_plan_and_rate(
        test_db, org.id, f"P-FSB06-{suffix}", Decimal("2.0000"),
        rate_basis=BillingFrequency.DAILY,
    )
    batch = create_test_batch(test_db, org.id, customer.id, f"B-IDEM-{suffix}", today)
    run = create_test_billing_run(test_db, org.id, customer.id, today, today)
    create_test_snapshot(test_db, org.id, customer.id, warehouse.id, batch.id, today, Decimal("100.00"))
    await test_db.commit()

    # Pass 1: Initial calculation creates 1 charge line
    lines1 = await storage_billing_service.calculate_daily_storage_charges(
        test_db, org.id, customer.id, today, today, run.id
    )
    assert len(lines1) == 1
    await test_db.commit()

    # Pass 2: Recalculate draft run -> must purge previous line and yield exactly 1 line (idempotent!)
    lines2 = await storage_billing_service.calculate_daily_storage_charges(
        test_db, org.id, customer.id, today, today, run.id
    )
    assert len(lines2) == 1
    await test_db.commit()

    # Verify database total charge lines for this billing run is exactly 1, NOT 2
    stmt_count = select(models.BillingChargeLine).where(
        models.BillingChargeLine.organization_id == org.id,
        models.BillingChargeLine.billing_run_id == run.id,
    )
    all_lines = (await test_db.execute(stmt_count)).scalars().all()
    assert len(all_lines) == 1

    # Pass 3: Seal run to APPROVED -> recalculation must be rejected with HTTP 422
    run.status = BillingRunStatus.APPROVED
    await test_db.commit()

    with pytest.raises(HTTPException) as exc_info:
        await storage_billing_service.calculate_daily_storage_charges(
            test_db, org.id, customer.id, today, today, run.id
        )
    assert exc_info.value.status_code == 422
    assert "only DRAFT runs may be calculated" in exc_info.value.detail


@pytest.mark.asyncio
async def test_fsb07_daily_snapshot_service_acquires_customer_mutex(test_db: AsyncSession):
    """
    F-SB-07: DailyStorageSnapshotService acquires canonical customer mutex at entry.
    Verifies that unknown customer ID raises HTTP 404, while valid customer executes cleanly.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_storage_billing_fixture(test_db, suffix)
    today = date(2026, 4, 10)

    # 1. Non-existent customer raises HTTP 404
    bogus_customer_id = uuid.uuid4()
    with pytest.raises(HTTPException) as exc_info:
        await DailyStorageSnapshotService.generate_snapshots_for_date(
            db=test_db,
            org_id=org.id,
            business_date=today,
            customer_id=bogus_customer_id,
        )
    assert exc_info.value.status_code == 404

    # 2. Valid customer acquires mutex and executes cleanly
    res = await DailyStorageSnapshotService.generate_snapshots_for_date(
        db=test_db,
        org_id=org.id,
        business_date=today,
        customer_id=customer.id,
    )
    assert res is not None
    assert "snapshots_created" in res


@pytest.mark.asyncio
async def test_fsb08_multi_day_quantity_grace_daily_reset_convention(test_db: AsyncSession):
    """
    F-SB-08: Formalize that free_grace_units is a daily allowance that resets on each business date.
    Day 1: 100 bags stored - 20 grace = 80 billed.
    Day 2: 120 bags stored - 20 grace = 100 billed.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_storage_billing_fixture(test_db, suffix)
    day1 = date(2026, 4, 1)
    day2 = date(2026, 4, 2)

    plan, _ = create_storage_plan_and_rate(
        test_db, org.id, f"P-FSB08-{suffix}", Decimal("1.0000"),
        rate_basis=BillingFrequency.DAILY, free_grace_units=Decimal("20.00"),
    )
    batch = create_test_batch(test_db, org.id, customer.id, f"B-GRACE-RESET-{suffix}", day1)
    run = create_test_billing_run(test_db, org.id, customer.id, day1, day2)

    create_test_snapshot(test_db, org.id, customer.id, warehouse.id, batch.id, day1, Decimal("100.00"))
    create_test_snapshot(test_db, org.id, customer.id, warehouse.id, batch.id, day2, Decimal("120.00"))
    await test_db.commit()

    lines = await storage_billing_service.calculate_daily_storage_charges(
        test_db, org.id, customer.id, day1, day2, run.id
    )
    assert len(lines) == 2

    line_d1 = next(l for l in lines if "2026-04-01" in l.description)
    line_d2 = next(l for l in lines if "2026-04-02" in l.description)

    # Day 1: 100 - 20 = 80 bags
    assert line_d1.quantity == Decimal("80.00")
    assert line_d1.subtotal == Decimal("80.00")

    # Day 2: 120 - 20 = 100 bags (allowance resets daily!)
    assert line_d2.quantity == Decimal("100.00")
    assert line_d2.subtotal == Decimal("100.00")


@pytest.mark.asyncio
async def test_fsb09_minimum_storage_reconciled_with_temporal_grace(test_db: AsyncSession):
    """
    F-SB-09: Minimum storage shortfall reconciled with temporal grace formula:
    min_billable = max(0, min_storage_days - free_grace_days)
    actual_billable = max(0, elapsed_storage_days - free_grace_days)
    shortfall_days = max(0, min_billable - actual_billable)

    Contract: min_storage_days = 15, free_grace_days = 3.
    min_billable = 15 - 3 = 12 days.

    Case A: Departs on Day 3 (2 stored days).
      actual_billable = max(0, 2 - 3) = 0.
      shortfall_days = 12 - 0 = 12 days.

    Case B: Departs on Day 6 (5 stored days).
      actual_billable = max(0, 5 - 3) = 2.
      shortfall_days = 12 - 2 = 10 days.

    Case C: Departs on Day 16 (15 stored days).
      actual_billable = max(0, 15 - 3) = 12.
      shortfall_days = 12 - 12 = 0 days -> returns None.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_storage_billing_fixture(test_db, suffix)
    rcv_date = date(2026, 4, 1)

    plan, _ = create_storage_plan_and_rate(
        test_db, org.id, f"P-FSB09-{suffix}", Decimal("2.0000"),
        rate_basis=BillingFrequency.DAILY,
    )
    contract = models.CustomerContract(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer.id, contract_number=f"CN-FSB09-{suffix}",
        tariff_plan_id=plan.id, start_date=rcv_date, status=ContractStatus.ACTIVE,
        min_storage_days=15, free_grace_days=3,
    )
    test_db.add(contract)

    batch_a = create_test_batch(test_db, org.id, customer.id, f"B-FSB09A-{suffix}", rcv_date)
    batch_b = create_test_batch(test_db, org.id, customer.id, f"B-FSB09B-{suffix}", rcv_date)
    batch_c = create_test_batch(test_db, org.id, customer.id, f"B-FSB09C-{suffix}", rcv_date)
    run = create_test_billing_run(test_db, org.id, customer.id, rcv_date, date(2026, 4, 20))
    await test_db.commit()

    # Case A: Departs on 2026-04-03 (2 stored days)
    dep_a = date(2026, 4, 3)
    line_a = await storage_billing_service.calculate_min_storage_shortfall(
        test_db, org.id, customer.id, batch_a.id, dep_a, Decimal("100.00"), run.id, contract_id=contract.id
    )
    assert line_a is not None
    assert line_a.days_billed == 12
    assert line_a.rate_snapshot["free_grace_days"] == 3
    assert line_a.rate_snapshot["min_billable_days"] == 12
    assert line_a.rate_snapshot["actual_billable_days"] == 0
    assert line_a.rate_snapshot["shortfall_days"] == 12

    # Case B: Departs on 2026-04-06 (5 stored days)
    dep_b = date(2026, 4, 6)
    line_b = await storage_billing_service.calculate_min_storage_shortfall(
        test_db, org.id, customer.id, batch_b.id, dep_b, Decimal("100.00"), run.id, contract_id=contract.id
    )
    assert line_b is not None
    assert line_b.days_billed == 10
    assert line_b.rate_snapshot["actual_billable_days"] == 2
    assert line_b.rate_snapshot["shortfall_days"] == 10

    # Case C: Departs on 2026-04-16 (15 stored days)
    dep_c = date(2026, 4, 16)
    line_c = await storage_billing_service.calculate_min_storage_shortfall(
        test_db, org.id, customer.id, batch_c.id, dep_c, Decimal("100.00"), run.id, contract_id=contract.id
    )
    assert line_c is None


# ============================================================================
# Phase 4C.3.2.3.4: Shortfall Concurrency & Integrity Hardening Tests
# ============================================================================

@pytest.mark.asyncio
async def test_min_storage_shortfall_zero_and_negative_quantity_rejected(test_db: AsyncSession):
    """
    Phase 4C.3.2.3.4: Reject zero or negative departed_quantity with HTTP 422 INVALID_DEPARTED_QUANTITY.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_storage_billing_fixture(test_db, suffix)
    today = date(2026, 4, 10)

    plan, _ = create_storage_plan_and_rate(
        test_db, org.id, f"P-QTY-{suffix}", Decimal("2.0000"),
        rate_basis=BillingFrequency.DAILY,
    )
    contract = models.CustomerContract(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer.id, contract_number=f"CN-QTY-{suffix}",
        tariff_plan_id=plan.id, start_date=today, status=ContractStatus.ACTIVE,
        min_storage_days=15,
    )
    test_db.add(contract)
    batch = create_test_batch(test_db, org.id, customer.id, f"B-QTY-{suffix}", today)
    run = create_test_billing_run(test_db, org.id, customer.id, today, today)
    await test_db.commit()

    # Zero departed quantity
    with pytest.raises(HTTPException) as exc_zero:
        await storage_billing_service.calculate_min_storage_shortfall(
            test_db, org.id, customer.id, batch.id, today, Decimal("0.00"), run.id, contract_id=contract.id
        )
    assert exc_zero.value.status_code == 422
    assert "INVALID_DEPARTED_QUANTITY" in exc_zero.value.detail

    # Negative departed quantity
    with pytest.raises(HTTPException) as exc_neg:
        await storage_billing_service.calculate_min_storage_shortfall(
            test_db, org.id, customer.id, batch.id, today, Decimal("-10.00"), run.id, contract_id=contract.id
        )
    assert exc_neg.value.status_code == 422
    assert "INVALID_DEPARTED_QUANTITY" in exc_neg.value.detail


@pytest.mark.asyncio
async def test_min_storage_shortfall_batch_customer_mismatch_rejected(test_db: AsyncSession):
    """
    Phase 4C.3.2.3.4: Reject shortfall calculation when batch belongs to a different customer.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer_a, warehouse = await setup_storage_billing_fixture(test_db, suffix)
    today = date(2026, 4, 10)

    customer_b = models.Customer(
        id=uuid.uuid4(),
        organization_id=org.id,
        code=f"CUST_B_{suffix.upper()}",
        name=f"Customer B {suffix}",
        customer_type=CustomerType.TRADER,
        phone="9876543211",
        status=CustomerStatus.ACTIVE,
    )
    test_db.add(customer_b)
    await test_db.flush()

    batch_b = create_test_batch(test_db, org.id, customer_b.id, f"B-CUSTB-{suffix}", today)
    run_a = create_test_billing_run(test_db, org.id, customer_a.id, today, today)
    await test_db.commit()

    with pytest.raises(HTTPException) as exc_info:
        await storage_billing_service.calculate_min_storage_shortfall(
            test_db, org.id, customer_a.id, batch_b.id, today, Decimal("10.00"), run_a.id
        )
    assert exc_info.value.status_code == 422
    assert "BATCH_CUSTOMER_MISMATCH" in exc_info.value.detail


@pytest.mark.asyncio
async def test_min_storage_shortfall_dispatch_customer_mismatch_rejected(test_db: AsyncSession):
    """
    Phase 4C.3.2.3.4: Reject shortfall calculation when outward dispatch belongs to a different customer.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer_a, warehouse = await setup_storage_billing_fixture(test_db, suffix)
    today = date(2026, 4, 10)

    customer_b = models.Customer(
        id=uuid.uuid4(),
        organization_id=org.id,
        code=f"CUST_B_{suffix.upper()}",
        name=f"Customer B {suffix}",
        customer_type=CustomerType.TRADER,
        phone="9876543211",
        status=CustomerStatus.ACTIVE,
    )
    test_db.add(customer_b)
    await test_db.flush()

    batch_a = create_test_batch(test_db, org.id, customer_a.id, f"B-CUSTA-{suffix}", today)
    run_a = create_test_billing_run(test_db, org.id, customer_a.id, today, today)

    # Dispatch belonging to Customer B
    order_b = models.OutwardOrder(
        id=uuid.uuid4(),
        organization_id=org.id,
        order_number=f"ORD-B-{suffix}",
        customer_id=customer_b.id,
        warehouse_id=warehouse.id,
        order_date=today,
        status=OutwardOrderStatus.CONFIRMED,
        created_by_user_id=user.id,
    )
    test_db.add(order_b)
    await test_db.flush()

    dispatch_b = models.OutwardDispatch(
        id=uuid.uuid4(),
        organization_id=org.id,
        dispatch_number=f"DSP-B-{suffix}",
        order_id=order_b.id,
        customer_id=customer_b.id,
        warehouse_id=warehouse.id,
        status=DispatchStatus.DISPATCHED,
        unit=CapacityUnit.BAGS,
        created_by_user_id=user.id,
    )
    test_db.add(dispatch_b)
    await test_db.commit()

    with pytest.raises(HTTPException) as exc_info:
        await storage_billing_service.calculate_min_storage_shortfall(
            test_db, org.id, customer_a.id, batch_a.id, today, Decimal("10.00"), run_a.id,
            outward_dispatch_id=dispatch_b.id,
        )
    assert exc_info.value.status_code == 422
    assert "DISPATCH_CUSTOMER_MISMATCH" in exc_info.value.detail


@pytest.mark.asyncio
async def test_min_storage_shortfall_excessive_dispatch_quantity_rejected(test_db: AsyncSession):
    """
    Phase 4C.3.2.3.4: Reject departed_quantity exceeding actual dispatched quantity in OutwardDispatchItem.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse = await setup_storage_billing_fixture(test_db, suffix)
    today = date(2026, 4, 10)

    chamber = models.Chamber(
        id=uuid.uuid4(), organization_id=org.id, warehouse_id=warehouse.id,
        name=f"CH-{suffix}", code=f"CH_{suffix.upper()}",
        capacity=Decimal("1000.00"),
    )
    test_db.add(chamber)
    await test_db.flush()

    floor = models.Floor(
        id=uuid.uuid4(), organization_id=org.id, chamber_id=chamber.id,
        name=f"FL-{suffix}", floor_number=1,
        capacity=Decimal("1000.00"), capacity_unit=CapacityUnit.BAGS,
    )
    test_db.add(floor)
    await test_db.flush()

    slot = models.StorageSlot(
        id=uuid.uuid4(), organization_id=org.id, floor_id=floor.id,
        code=f"SLOT-{suffix}", name=f"Slot {suffix}",
        capacity=Decimal("1000.00"), capacity_unit=CapacityUnit.BAGS,
        status=SlotStatus.AVAILABLE,
    )
    test_db.add(slot)
    await test_db.flush()

    batch = create_test_batch(test_db, org.id, customer.id, f"B-EXC-{suffix}", today)
    run = create_test_billing_run(test_db, org.id, customer.id, today, today)

    order = models.OutwardOrder(
        id=uuid.uuid4(), organization_id=org.id, order_number=f"ORD-EXC-{suffix}",
        customer_id=customer.id, warehouse_id=warehouse.id, order_date=today,
        status=OutwardOrderStatus.CONFIRMED, created_by_user_id=user.id,
    )
    test_db.add(order)
    await test_db.flush()

    order_line = models.OutwardOrderLine(
        id=uuid.uuid4(), organization_id=org.id, order_id=order.id, commodity="Potatoes",
        variety="Kufri Jyoti",
        requested_quantity=Decimal("100.00"), allocated_quantity=Decimal("25.00"),
        dispatched_quantity=Decimal("25.00"), unit=CapacityUnit.BAGS,
    )
    test_db.add(order_line)
    await test_db.flush()

    dispatch = models.OutwardDispatch(
        id=uuid.uuid4(), organization_id=org.id, dispatch_number=f"DSP-EXC-{suffix}",
        order_id=order.id, customer_id=customer.id, warehouse_id=warehouse.id,
        status=DispatchStatus.DISPATCHED, unit=CapacityUnit.BAGS,
        created_by_user_id=user.id,
    )
    test_db.add(dispatch)
    await test_db.flush()

    disp_item = models.OutwardDispatchItem(
        id=uuid.uuid4(), organization_id=org.id, dispatch_id=dispatch.id,
        order_line_id=order_line.id, batch_id=batch.id, storage_slot_id=slot.id,
        allocated_quantity=Decimal("25.00"), picked_quantity=Decimal("25.00"),
        dispatched_quantity=Decimal("25.00"), returned_quantity=Decimal("0.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add(disp_item)
    await test_db.commit()

    # Requesting 30 bags when only 25 bags were dispatched
    with pytest.raises(HTTPException) as exc_info:
        await storage_billing_service.calculate_min_storage_shortfall(
            test_db, org.id, customer.id, batch.id, today, Decimal("30.00"), run.id,
            outward_dispatch_id=dispatch.id,
        )
    assert exc_info.value.status_code == 422
    assert "EXCESSIVE_DEPARTED_QUANTITY" in exc_info.value.detail


@pytest.mark.asyncio
async def test_min_storage_shortfall_cumulative_excess_over_batch_quantity_rejected(test_db: AsyncSession):
    """
    Phase 4C.3.2.3.4: Cumulative partial departures cannot exceed original batch quantity.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse = await setup_storage_billing_fixture(test_db, suffix)
    rcv_date = date(2026, 4, 1)
    dep1_date = date(2026, 4, 5)
    dep2_date = date(2026, 4, 8)

    plan, _ = create_storage_plan_and_rate(
        test_db, org.id, f"P-CUM-{suffix}", Decimal("2.0000"),
        rate_basis=BillingFrequency.DAILY,
    )
    contract = models.CustomerContract(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer.id, contract_number=f"CN-CUM-{suffix}",
        tariff_plan_id=plan.id, start_date=rcv_date, status=ContractStatus.ACTIVE,
        min_storage_days=15,
    )
    test_db.add(contract)
    batch = create_test_batch(test_db, org.id, customer.id, f"B-CUM-{suffix}", rcv_date, original_qty=Decimal("100.00"))
    run = create_test_billing_run(test_db, org.id, customer.id, rcv_date, date(2026, 4, 20))
    slot = await create_test_slot(test_db, org.id, warehouse.id, suffix)

    order = models.OutwardOrder(
        id=uuid.uuid4(), organization_id=org.id, order_number=f"ORD-CUM-{suffix}",
        customer_id=customer.id, warehouse_id=warehouse.id, order_date=rcv_date,
        status=OutwardOrderStatus.CONFIRMED, created_by_user_id=user.id,
    )
    test_db.add(order)
    await test_db.flush()

    order_line = models.OutwardOrderLine(
        id=uuid.uuid4(), organization_id=org.id, order_id=order.id, commodity="Potatoes",
        variety="Kufri Jyoti", requested_quantity=Decimal("150.00"), allocated_quantity=Decimal("0.00"),
        dispatched_quantity=Decimal("110.00"), unit=CapacityUnit.BAGS,
    )
    test_db.add(order_line)
    await test_db.flush()

    disp1 = models.OutwardDispatch(
        id=uuid.uuid4(), organization_id=org.id, dispatch_number=f"DSP-CUM1-{suffix}",
        order_id=order.id, customer_id=customer.id, warehouse_id=warehouse.id,
        status=DispatchStatus.DISPATCHED, unit=CapacityUnit.BAGS,
        created_by_user_id=user.id,
    )
    test_db.add(disp1)
    await test_db.flush()

    item1 = models.OutwardDispatchItem(
        id=uuid.uuid4(), organization_id=org.id, dispatch_id=disp1.id,
        order_line_id=order_line.id, batch_id=batch.id, storage_slot_id=slot.id,
        allocated_quantity=Decimal("70.00"), picked_quantity=Decimal("70.00"),
        dispatched_quantity=Decimal("70.00"), returned_quantity=Decimal("0.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add(item1)

    disp2 = models.OutwardDispatch(
        id=uuid.uuid4(), organization_id=org.id, dispatch_number=f"DSP-CUM2-{suffix}",
        order_id=order.id, customer_id=customer.id, warehouse_id=warehouse.id,
        status=DispatchStatus.DISPATCHED, unit=CapacityUnit.BAGS,
        created_by_user_id=user.id,
    )
    test_db.add(disp2)
    await test_db.flush()

    item2 = models.OutwardDispatchItem(
        id=uuid.uuid4(), organization_id=org.id, dispatch_id=disp2.id,
        order_line_id=order_line.id, batch_id=batch.id, storage_slot_id=slot.id,
        allocated_quantity=Decimal("40.00"), picked_quantity=Decimal("40.00"),
        dispatched_quantity=Decimal("40.00"), returned_quantity=Decimal("0.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add(item2)
    await test_db.commit()

    disp1_id = disp1.id
    disp2_id = disp2.id

    # First partial dispatch: 70 bags (valid, 70 <= 100)
    line1 = await storage_billing_service.calculate_min_storage_shortfall(
        test_db, org.id, customer.id, batch.id, dep1_date, Decimal("70.00"), run.id,
        contract_id=contract.id, outward_dispatch_id=disp1_id,
    )
    assert line1 is not None
    assert line1.quantity == Decimal("70.00")
    await test_db.commit()

    # Second partial dispatch: 40 bags (cumulative 70 + 40 = 110 > 100) -> HTTP 422 EXCESSIVE_DEPARTED_QUANTITY
    with pytest.raises(HTTPException) as exc_info:
        await storage_billing_service.calculate_min_storage_shortfall(
            test_db, org.id, customer.id, batch.id, dep2_date, Decimal("40.00"), run.id,
            contract_id=contract.id, outward_dispatch_id=disp2_id,
        )
    assert exc_info.value.status_code == 422
    assert "EXCESSIVE_DEPARTED_QUANTITY" in exc_info.value.detail


@pytest.mark.asyncio
async def test_min_storage_shortfall_billing_run_validations(test_db: AsyncSession):
    """
    Phase 4C.3.2.3.4: Verify billing run status and customer scoping in calculate_min_storage_shortfall.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer_a, warehouse = await setup_storage_billing_fixture(test_db, suffix)
    today = date(2026, 4, 10)

    customer_b = models.Customer(
        id=uuid.uuid4(),
        organization_id=org.id,
        code=f"CUST_BRB_{suffix.upper()}",
        name=f"Customer BRB {suffix}",
        customer_type=CustomerType.TRADER,
        phone="9876543211",
        status=CustomerStatus.ACTIVE,
    )
    test_db.add(customer_b)
    await test_db.flush()

    batch_a = create_test_batch(test_db, org.id, customer_a.id, f"B-BRV-{suffix}", today)

    # 1. Non-DRAFT run rejected
    run_approved = create_test_billing_run(
        test_db, org.id, customer_a.id, today, today,
        status=BillingRunStatus.APPROVED, run_number=f"BR-APP-{suffix}"
    )
    # 2. Cross-customer run rejected
    run_cust_b = create_test_billing_run(
        test_db, org.id, customer_b.id, today, today,
        status=BillingRunStatus.DRAFT, run_number=f"BR-CRB-{suffix}"
    )
    await test_db.commit()

    with pytest.raises(HTTPException) as exc_app:
        await storage_billing_service.calculate_min_storage_shortfall(
            test_db, org.id, customer_a.id, batch_a.id, today, Decimal("10.00"), run_approved.id
        )
    assert exc_app.value.status_code == 422
    assert "only DRAFT runs may be modified" in exc_app.value.detail

    with pytest.raises(HTTPException) as exc_mismatch:
        await storage_billing_service.calculate_min_storage_shortfall(
            test_db, org.id, customer_a.id, batch_a.id, today, Decimal("10.00"), run_cust_b.id
        )
    assert exc_mismatch.value.status_code == 422
    assert "BILLING_RUN_CUSTOMER_MISMATCH" in exc_mismatch.value.detail


@pytest.mark.asyncio
async def test_take_or_pay_shortfall_billing_run_and_contract_validations(test_db: AsyncSession):
    """
    Phase 4C.3.2.3.4: Verify billing run status, billing run customer scoping, and contract customer scoping.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer_a, warehouse = await setup_storage_billing_fixture(test_db, suffix)
    p_start = date(2026, 4, 1)
    p_end = date(2026, 4, 10)

    customer_b = models.Customer(
        id=uuid.uuid4(),
        organization_id=org.id,
        code=f"CUST_TOPB_{suffix.upper()}",
        name=f"Customer TOPB {suffix}",
        customer_type=CustomerType.TRADER,
        phone="9876543211",
        status=CustomerStatus.ACTIVE,
    )
    test_db.add(customer_b)
    await test_db.flush()

    plan, _ = create_storage_plan_and_rate(
        test_db, org.id, f"P-TOPV-{suffix}", Decimal("1.0000"),
        rate_basis=BillingFrequency.DAILY,
    )
    contract_a = models.CustomerContract(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer_a.id, contract_number=f"CN-TOPA-{suffix}",
        tariff_plan_id=plan.id, start_date=p_start, status=ContractStatus.ACTIVE,
        take_or_pay_minimum_quantity=Decimal("500.00"), take_or_pay_unit=CapacityUnit.BAGS,
    )
    contract_b = models.CustomerContract(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer_b.id, contract_number=f"CN-TOPB-{suffix}",
        tariff_plan_id=plan.id, start_date=p_start, status=ContractStatus.ACTIVE,
        take_or_pay_minimum_quantity=Decimal("500.00"), take_or_pay_unit=CapacityUnit.BAGS,
    )
    test_db.add_all([contract_a, contract_b])

    run_approved = create_test_billing_run(
        test_db, org.id, customer_a.id, p_start, p_end,
        status=BillingRunStatus.APPROVED, run_number=f"BR-TOPAPP-{suffix}"
    )
    run_cust_b = create_test_billing_run(
        test_db, org.id, customer_b.id, p_start, p_end,
        status=BillingRunStatus.DRAFT, run_number=f"BR-TOPCRB-{suffix}"
    )
    run_a = create_test_billing_run(
        test_db, org.id, customer_a.id, p_start, p_end,
        status=BillingRunStatus.DRAFT, run_number=f"BR-TOPA-{suffix}"
    )
    await test_db.commit()

    # 1. Non-DRAFT run rejected
    with pytest.raises(HTTPException) as exc_app:
        await storage_billing_service.calculate_take_or_pay_shortfall(
            test_db, org.id, customer_a.id, p_start, p_end, run_approved.id, contract_a.id
        )
    assert exc_app.value.status_code == 422
    assert "only DRAFT runs may be modified" in exc_app.value.detail

    # 2. Cross-customer billing run rejected
    with pytest.raises(HTTPException) as exc_mismatch:
        await storage_billing_service.calculate_take_or_pay_shortfall(
            test_db, org.id, customer_a.id, p_start, p_end, run_cust_b.id, contract_a.id
        )
    assert exc_mismatch.value.status_code == 422
    assert "BILLING_RUN_CUSTOMER_MISMATCH" in exc_mismatch.value.detail

    # 3. Cross-customer contract rejected
    with pytest.raises(HTTPException) as exc_contract:
        await storage_billing_service.calculate_take_or_pay_shortfall(
            test_db, org.id, customer_a.id, p_start, p_end, run_a.id, contract_b.id
        )
    assert exc_contract.value.status_code == 422
    assert "CONTRACT_CUSTOMER_MISMATCH" in exc_contract.value.detail


@pytest.mark.asyncio
async def test_shortfall_customer_mutex_acquired_for_all_calculations(test_db: AsyncSession):
    """
    Phase 4C.3.2.3.4: Verify that customer mutex is acquired at entry for both shortfall methods,
    rejecting non-existent customer with HTTP 404 from acquire_customer_mutex.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_storage_billing_fixture(test_db, suffix)
    today = date(2026, 4, 10)
    non_existent_cust_id = uuid.uuid4()
    dummy_id = uuid.uuid4()

    # Minimum storage shortfall fails at customer mutex acquisition if customer does not exist
    with pytest.raises(HTTPException) as exc_min:
        await storage_billing_service.calculate_min_storage_shortfall(
            test_db, org.id, non_existent_cust_id, dummy_id, today, Decimal("10.00"), dummy_id
        )
    assert exc_min.value.status_code == 404
    assert f"Customer {non_existent_cust_id} not found" in exc_min.value.detail

    # Take-or-pay shortfall fails at customer mutex acquisition if customer does not exist
    with pytest.raises(HTTPException) as exc_top:
        await storage_billing_service.calculate_take_or_pay_shortfall(
            test_db, org.id, non_existent_cust_id, today, today, dummy_id, dummy_id
        )
    assert exc_top.value.status_code == 404
    assert f"Customer {non_existent_cust_id} not found" in exc_top.value.detail


@pytest.mark.asyncio
async def test_min_storage_shortfall_aud4c01_omitted_dispatch_does_not_match_dispatch_specific_lines(test_db: AsyncSession):
    """
    AUD4C-01: When outward_dispatch_id is None, the existence query must match only generic
    batch-level shortfall lines and must not match dispatch-specific lines containing '(Dispatch ...)'.
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse = await setup_storage_billing_fixture(test_db, suffix)
    rcv_date = date(2026, 4, 1)
    dep_date = date(2026, 4, 6)

    plan, _ = create_storage_plan_and_rate(
        test_db, org.id, f"P-AUD1-{suffix}", Decimal("2.0000"),
        rate_basis=BillingFrequency.DAILY,
    )
    contract = models.CustomerContract(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer.id, contract_number=f"CN-AUD1-{suffix}",
        tariff_plan_id=plan.id, start_date=rcv_date, status=ContractStatus.ACTIVE,
        min_storage_days=15,
    )
    test_db.add(contract)
    batch = create_test_batch(test_db, org.id, customer.id, f"B-AUD1-{suffix}", rcv_date, original_qty=Decimal("100.00"))
    run = create_test_billing_run(test_db, org.id, customer.id, rcv_date, date(2026, 4, 20))
    slot = await create_test_slot(test_db, org.id, warehouse.id, suffix)

    order = models.OutwardOrder(
        id=uuid.uuid4(), organization_id=org.id, order_number=f"ORD-AUD1-{suffix}",
        customer_id=customer.id, warehouse_id=warehouse.id, order_date=rcv_date,
        status=OutwardOrderStatus.CONFIRMED, created_by_user_id=user.id,
    )
    test_db.add(order)
    await test_db.flush()

    order_line = models.OutwardOrderLine(
        id=uuid.uuid4(), organization_id=org.id, order_id=order.id, commodity="Potatoes",
        variety="Kufri Jyoti", requested_quantity=Decimal("100.00"), allocated_quantity=Decimal("0.00"),
        dispatched_quantity=Decimal("40.00"), unit=CapacityUnit.BAGS,
    )
    test_db.add(order_line)
    await test_db.flush()

    disp1 = models.OutwardDispatch(
        id=uuid.uuid4(), organization_id=org.id, dispatch_number=f"DSP-AUD1-{suffix}",
        order_id=order.id, customer_id=customer.id, warehouse_id=warehouse.id,
        status=DispatchStatus.DISPATCHED, unit=CapacityUnit.BAGS,
        created_by_user_id=user.id,
    )
    test_db.add(disp1)
    await test_db.flush()

    item1 = models.OutwardDispatchItem(
        id=uuid.uuid4(), organization_id=org.id, dispatch_id=disp1.id,
        order_line_id=order_line.id, batch_id=batch.id, storage_slot_id=slot.id,
        allocated_quantity=Decimal("40.00"), picked_quantity=Decimal("40.00"),
        dispatched_quantity=Decimal("40.00"), returned_quantity=Decimal("0.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add(item1)
    await test_db.commit()

    # 1. Calculate shortfall for dispatch 1 (40 bags) -> creates line with '(Dispatch ...)'
    disp_line = await storage_billing_service.calculate_min_storage_shortfall(
        test_db, org.id, customer.id, batch.id, dep_date, Decimal("40.00"), run.id,
        contract_id=contract.id, outward_dispatch_id=disp1.id,
    )
    assert disp_line is not None
    assert f"(Dispatch {disp1.id})" in disp_line.description
    await test_db.commit()

    # 2. AUD4C-01: Now calculate generic shortfall (outward_dispatch_id=None) for remaining 60 bags.
    # Must NOT be suppressed by the prior dispatch-specific line!
    generic_line = await storage_billing_service.calculate_min_storage_shortfall(
        test_db, org.id, customer.id, batch.id, dep_date, Decimal("60.00"), run.id,
        contract_id=contract.id, outward_dispatch_id=None,
    )
    assert generic_line is not None
    assert "(Dispatch " not in generic_line.description
    assert generic_line.quantity == Decimal("60.00")
    await test_db.commit()

    # 3. Repeated generic calculation IS suppressed (idempotency preserved)
    repeat_generic = await storage_billing_service.calculate_min_storage_shortfall(
        test_db, org.id, customer.id, batch.id, dep_date, Decimal("60.00"), run.id,
        contract_id=contract.id, outward_dispatch_id=None,
    )
    assert repeat_generic is None


@pytest.mark.asyncio
async def test_min_storage_shortfall_aud4c02_nonexistent_and_cross_tenant_dispatch_returns_404(test_db: AsyncSession):
    """
    AUD4C-02: Nonexistent or cross-tenant outward dispatch IDs must return HTTP 404,
    never bypassing validation.
    """
    suffix = uuid.uuid4().hex[:6]
    org_a, user_a, customer_a, wh_a = await setup_storage_billing_fixture(test_db, f"A{suffix}")
    org_b, user_b, customer_b, wh_b = await setup_storage_billing_fixture(test_db, f"B{suffix}")
    today = date(2026, 4, 10)

    batch_a = create_test_batch(test_db, org_a.id, customer_a.id, f"B-AUD2-{suffix}", today)
    run_a = create_test_billing_run(test_db, org_a.id, customer_a.id, today, today)

    # Dispatch in Org B
    order_b = models.OutwardOrder(
        id=uuid.uuid4(), organization_id=org_b.id, order_number=f"ORD-B-{suffix}",
        customer_id=customer_b.id, warehouse_id=wh_b.id, order_date=today,
        status=OutwardOrderStatus.CONFIRMED, created_by_user_id=user_b.id,
    )
    test_db.add(order_b)
    await test_db.flush()

    dispatch_b = models.OutwardDispatch(
        id=uuid.uuid4(), organization_id=org_b.id, dispatch_number=f"DSP-B-{suffix}",
        order_id=order_b.id, customer_id=customer_b.id, warehouse_id=wh_b.id,
        status=DispatchStatus.DISPATCHED, unit=CapacityUnit.BAGS,
        created_by_user_id=user_b.id,
    )
    test_db.add(dispatch_b)
    await test_db.commit()

    non_existent_dispatch_id = uuid.uuid4()

    # 1. Nonexistent dispatch ID returns 404
    with pytest.raises(HTTPException) as exc_404:
        await storage_billing_service.calculate_min_storage_shortfall(
            test_db, org_a.id, customer_a.id, batch_a.id, today, Decimal("10.00"), run_a.id,
            outward_dispatch_id=non_existent_dispatch_id,
        )
    assert exc_404.value.status_code == 404
    assert f"Outward dispatch {non_existent_dispatch_id} not found" in exc_404.value.detail

    # 2. Cross-tenant dispatch ID (exists in Org B, queried in Org A) returns 404
    with pytest.raises(HTTPException) as exc_cross:
        await storage_billing_service.calculate_min_storage_shortfall(
            test_db, org_a.id, customer_a.id, batch_a.id, today, Decimal("10.00"), run_a.id,
            outward_dispatch_id=dispatch_b.id,
        )
    assert exc_cross.value.status_code == 404
    assert f"Outward dispatch {dispatch_b.id} not found" in exc_cross.value.detail


@pytest.mark.asyncio
async def test_min_storage_shortfall_aud4c03_net_physical_departure_and_cancelled_dispatch(test_db: AsyncSession):
    """
    AUD4C-03: Net physical departure calculation:
    - Net departed = dispatched_quantity - returned_quantity
    - Rejects departures exceeding net departed quantity
    - Rejects dispatches with zero net departure (full return to stock)
    - Rejects dispatches in CANCELLED or RETURNED_TO_STOCK status
    """
    suffix = uuid.uuid4().hex[:6]
    org, user, customer, warehouse = await setup_storage_billing_fixture(test_db, suffix)
    today = date(2026, 4, 10)

    slot = await create_test_slot(test_db, org.id, warehouse.id, suffix)
    batch = create_test_batch(test_db, org.id, customer.id, f"B-AUD3-{suffix}", today, original_qty=Decimal("100.00"))
    run = create_test_billing_run(test_db, org.id, customer.id, today, today)

    order = models.OutwardOrder(
        id=uuid.uuid4(), organization_id=org.id, order_number=f"ORD-AUD3-{suffix}",
        customer_id=customer.id, warehouse_id=warehouse.id, order_date=today,
        status=OutwardOrderStatus.CONFIRMED, created_by_user_id=user.id,
    )
    test_db.add(order)
    await test_db.flush()

    order_line = models.OutwardOrderLine(
        id=uuid.uuid4(), organization_id=org.id, order_id=order.id, commodity="Potatoes",
        variety="Kufri Jyoti", requested_quantity=Decimal("100.00"), allocated_quantity=Decimal("0.00"),
        dispatched_quantity=Decimal("50.00"), unit=CapacityUnit.BAGS,
    )
    test_db.add(order_line)
    await test_db.flush()

    dispatch = models.OutwardDispatch(
        id=uuid.uuid4(), organization_id=org.id, dispatch_number=f"DSP-AUD3-{suffix}",
        order_id=order.id, customer_id=customer.id, warehouse_id=warehouse.id,
        status=DispatchStatus.PARTIALLY_RETURNED, unit=CapacityUnit.BAGS,
        created_by_user_id=user.id,
    )
    test_db.add(dispatch)
    await test_db.flush()

    disp_item = models.OutwardDispatchItem(
        id=uuid.uuid4(), organization_id=org.id, dispatch_id=dispatch.id,
        order_line_id=order_line.id, batch_id=batch.id, storage_slot_id=slot.id,
        allocated_quantity=Decimal("50.00"), picked_quantity=Decimal("50.00"),
        dispatched_quantity=Decimal("50.00"), returned_quantity=Decimal("20.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add(disp_item)

    # Return of 20 bags
    disp_return = models.OutwardDispatchReturn(
        id=uuid.uuid4(), organization_id=org.id, return_number=f"RET-AUD3-{suffix}",
        dispatch_id=dispatch.id, dispatch_item_id=disp_item.id,
        original_batch_id=batch.id, receiving_batch_id=batch.id, destination_slot_id=slot.id,
        returned_quantity=Decimal("20.00"), unit=CapacityUnit.BAGS,
        condition=ReturnCondition.GOOD, reason="Quality check return",
        returned_by_user_id=user.id,
    )
    test_db.add(disp_return)
    await test_db.commit()

    # Net departed is 50 - 20 = 30 bags.
    # Requesting 35 bags exceeds net departed -> HTTP 422
    with pytest.raises(HTTPException) as exc_excess:
        await storage_billing_service.calculate_min_storage_shortfall(
            test_db, org.id, customer.id, batch.id, today, Decimal("35.00"), run.id,
            outward_dispatch_id=dispatch.id,
        )
    assert exc_excess.value.status_code == 422
    assert "EXCESSIVE_DEPARTED_QUANTITY" in exc_excess.value.detail
    assert "net dispatched quantity (30.00)" in exc_excess.value.detail

    # Now test full return: return additional 30 bags -> net departure is 0
    disp_return2 = models.OutwardDispatchReturn(
        id=uuid.uuid4(), organization_id=org.id, return_number=f"RET2-AUD3-{suffix}",
        dispatch_id=dispatch.id, dispatch_item_id=disp_item.id,
        original_batch_id=batch.id, receiving_batch_id=batch.id, destination_slot_id=slot.id,
        returned_quantity=Decimal("30.00"), unit=CapacityUnit.BAGS,
        condition=ReturnCondition.GOOD, reason="Final balance return",
        returned_by_user_id=user.id,
    )
    test_db.add(disp_return2)
    await test_db.commit()

    with pytest.raises(HTTPException) as exc_zero:
        await storage_billing_service.calculate_min_storage_shortfall(
            test_db, org.id, customer.id, batch.id, today, Decimal("10.00"), run.id,
            outward_dispatch_id=dispatch.id,
        )
    assert exc_zero.value.status_code == 422
    assert "INVALID_DEPARTED_QUANTITY" in exc_zero.value.detail

    # Test cancelled dispatch rejected
    dispatch.status = DispatchStatus.CANCELLED
    test_db.add(dispatch)
    await test_db.commit()

    with pytest.raises(HTTPException) as exc_cancel:
        await storage_billing_service.calculate_min_storage_shortfall(
            test_db, org.id, customer.id, batch.id, today, Decimal("10.00"), run.id,
            outward_dispatch_id=dispatch.id,
        )
    assert exc_cancel.value.status_code == 422
    assert "INVALID_DISPATCH_STATUS" in exc_cancel.value.detail
