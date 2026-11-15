import calendar
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import pytest
from fastapi import HTTPException
from httpx import AsyncClient
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

import app.models as models
from app.core import security
from app.models.enums import (
    BatchStatus,
    BillableEventStatus,
    BillableEventType,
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
    RateUnit,
    ReturnCondition,
    SlotStatus,
    StockMovementType,
    TariffChargeType,
    TaxCategory,
    UserRole,
)
from app.services.billing_event_service import (
    compute_event_idempotency_key,
    resolve_applicable_restocking_fee_rate,
)
from app.services.operational_billing_service import operational_billing_service
from app.services.storage_billing_service import storage_billing_service


# ============================================================================
# Helpers & Fixtures
# ============================================================================

async def setup_test_tenant(db: AsyncSession, suffix: str):
    org = models.Organization(
        id=uuid.uuid4(),
        name=f"Op Billing Org {suffix}",
        code=f"OPB_{suffix.upper()}",
        status=OrganizationStatus.ACTIVE,
    )
    db.add(org)
    await db.flush()

    user = models.User(
        id=uuid.uuid4(),
        organization_id=org.id,
        email=f"op_mgr_{suffix}@example.com",
        password_hash=security.hash_password("Pass123!"),
        full_name=f"Op Manager {suffix}",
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


def create_tariff_plan(
    db: AsyncSession,
    org_id: uuid.UUID,
    code: str,
    name: str,
    warehouse_id: uuid.UUID | None = None,
    commodity: str | None = None,
    is_default: bool = False,
    is_active: bool = True,
    effective_from: date = date(2026, 1, 1),
    effective_to: date | None = None,
) -> models.TariffPlan:
    plan = models.TariffPlan(
        id=uuid.uuid4(),
        organization_id=org_id,
        code=code,
        name=name,
        warehouse_id=warehouse_id,
        commodity=commodity,
        is_default=is_default,
        is_active=is_active,
        effective_from=effective_from,
        effective_to=effective_to,
        version=1,
    )
    db.add(plan)
    return plan


def create_rate_item(
    db: AsyncSession,
    org_id: uuid.UUID,
    plan_id: uuid.UUID,
    charge_type: TariffChargeType,
    rate_unit: RateUnit,
    rate_amount: Decimal,
    rate_basis: BillingFrequency = BillingFrequency.DAILY,
    commodity: str | None = None,
    sac_code: str | None = "996721",
    tax_category: TaxCategory = TaxCategory.TAXABLE,
    tax_rate: Decimal | None = Decimal("18.00"),
    min_charge_amount: Decimal | None = None,
    is_active: bool = True,
    effective_from: date = date(2026, 1, 1),
    effective_to: date | None = None,
) -> models.TariffRateItem:
    item = models.TariffRateItem(
        id=uuid.uuid4(),
        organization_id=org_id,
        tariff_plan_id=plan_id,
        charge_type=charge_type,
        rate_unit=rate_unit,
        rate_amount=rate_amount,
        currency="INR",
        rate_basis=rate_basis,
        commodity=commodity,
        sac_code=sac_code,
        tax_category=tax_category,
        tax_rate=tax_rate,
        min_charge_amount=min_charge_amount,
        is_active=is_active,
        effective_from=effective_from,
        effective_to=effective_to,
    )
    db.add(item)
    return item


def create_billing_run(
    db: AsyncSession,
    org_id: uuid.UUID,
    customer_id: uuid.UUID,
    user_id: uuid.UUID,
    period_start: date = date(2026, 2, 1),
    period_end: date = date(2026, 2, 28),
    contract_id: uuid.UUID | None = None,
    status: BillingRunStatus = BillingRunStatus.DRAFT,
) -> models.BillingRun:
    run = models.BillingRun(
        id=uuid.uuid4(),
        organization_id=org_id,
        customer_id=customer_id,
        contract_id=contract_id,
        run_number=f"BR-{uuid.uuid4().hex[:8].upper()}",
        status=status,
        period_start=period_start,
        period_end=period_end,
        calculation_version=1,
        subtotal=Decimal("0.00"),
        tax_amount=Decimal("0.00"),
        total_amount=Decimal("0.00"),
        calculated_by_user_id=user_id,
    )
    db.add(run)
    return run


def create_billable_event(
    db: AsyncSession,
    org_id: uuid.UUID,
    customer_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    user_id: uuid.UUID,
    event_type: BillableEventType,
    billing_date: date,
    quantity: Decimal,
    unit: str = "BAGS",
    commodity: str = "Potatoes",
    parent_event_id: uuid.UUID | None = None,
    metadata_json: dict | None = None,
    status: BillableEventStatus = BillableEventStatus.PENDING,
) -> models.BillableEvent:
    event = models.BillableEvent(
        id=uuid.uuid4(),
        organization_id=org_id,
        customer_id=customer_id,
        warehouse_id=warehouse_id,
        event_type=event_type,
        source_entity_type="TEST_ORDER",
        source_entity_id=uuid.uuid4(),
        source_line_id=uuid.uuid4(),
        event_timestamp=datetime(billing_date.year, billing_date.month, billing_date.day, 10, 0, tzinfo=timezone.utc),
        billing_date=billing_date,
        quantity=quantity,
        unit=unit,
        commodity=commodity,
        idempotency_key=str(uuid.uuid4()),
        status=status,
        parent_event_id=parent_event_id,
        metadata_json=metadata_json or {},
        created_by_user_id=user_id,
    )
    db.add(event)
    return event


# ============================================================================
# Test Cases (23 Scenarios)
# ============================================================================

@pytest.mark.asyncio
async def test_01_inward_handling_calculation(test_db: AsyncSession):
    db = test_db
    org, user, customer, warehouse = await setup_test_tenant(db, "t01")
    plan = create_tariff_plan(db, org.id, "TP-01", "Plan 01", is_default=True)
    create_rate_item(
        db, org.id, plan.id, TariffChargeType.INWARD_HANDLING,
        RateUnit.BAG, Decimal("5.00"), tax_rate=Decimal("18.00"),
    )
    await db.commit()

    run = create_billing_run(db, org.id, customer.id, user.id, date(2026, 2, 1), date(2026, 2, 28))
    evt = create_billable_event(
        db, org.id, customer.id, warehouse.id, user.id,
        BillableEventType.INWARD_HANDLING, date(2026, 2, 10), Decimal("100.00"), "BAGS",
    )
    await db.commit()

    lines = await operational_billing_service.calculate_operational_charges(
        db, org.id, customer.id, run.id,
    )
    assert len(lines) == 1
    line = lines[0]
    assert line.charge_type == TariffChargeType.INWARD_HANDLING
    assert line.quantity == Decimal("100.00")
    assert line.unit_rate == Decimal("5.00")
    assert line.subtotal == Decimal("500.00")
    assert line.tax_amount == Decimal("90.00")
    assert line.total_amount == Decimal("590.00")
    assert line.status == ChargeLineStatus.DRAFT

    # Verify event transitioned to CALCULATED
    await db.refresh(evt)
    assert evt.status == BillableEventStatus.CALCULATED

    # Verify run totals updated
    await db.refresh(run)
    assert run.subtotal == Decimal("500.00")
    assert run.tax_amount == Decimal("90.00")
    assert run.total_amount == Decimal("590.00")


@pytest.mark.asyncio
async def test_02_outward_handling_calculation(test_db: AsyncSession):
    db = test_db
    org, user, customer, warehouse = await setup_test_tenant(db, "t02")
    plan = create_tariff_plan(db, org.id, "TP-02", "Plan 02", is_default=True)
    create_rate_item(
        db, org.id, plan.id, TariffChargeType.OUTWARD_HANDLING,
        RateUnit.BAG, Decimal("6.00"), tax_rate=Decimal("18.00"),
    )
    await db.commit()

    run = create_billing_run(db, org.id, customer.id, user.id, date(2026, 2, 1), date(2026, 2, 28))
    evt = create_billable_event(
        db, org.id, customer.id, warehouse.id, user.id,
        BillableEventType.OUTWARD_HANDLING, date(2026, 2, 15), Decimal("50.00"), "BAGS",
    )
    await db.commit()

    lines = await operational_billing_service.calculate_operational_charges(
        db, org.id, customer.id, run.id,
    )
    assert len(lines) == 1
    line = lines[0]
    assert line.charge_type == TariffChargeType.OUTWARD_HANDLING
    assert line.quantity == Decimal("50.00")
    assert line.subtotal == Decimal("300.00")
    assert line.tax_amount == Decimal("54.00")
    assert line.total_amount == Decimal("354.00")

    await db.refresh(evt)
    assert evt.status == BillableEventStatus.CALCULATED


@pytest.mark.asyncio
async def test_03_weighbridge_inward_and_outward_calculation(test_db: AsyncSession):
    db = test_db
    org, user, customer, warehouse = await setup_test_tenant(db, "t03")
    plan = create_tariff_plan(db, org.id, "TP-03", "Plan 03", is_default=True)
    create_rate_item(
        db, org.id, plan.id, TariffChargeType.WEIGHBRIDGE,
        RateUnit.FIXED, Decimal("100.00"), tax_rate=Decimal("18.00"),
    )
    await db.commit()

    run = create_billing_run(db, org.id, customer.id, user.id, date(2026, 2, 1), date(2026, 2, 28))
    evt_in = create_billable_event(
        db, org.id, customer.id, warehouse.id, user.id,
        BillableEventType.WEIGHBRIDGE_INWARD, date(2026, 2, 5), Decimal("1.00"), "VEHICLE",
    )
    evt_out = create_billable_event(
        db, org.id, customer.id, warehouse.id, user.id,
        BillableEventType.WEIGHBRIDGE_OUTWARD, date(2026, 2, 5), Decimal("1.00"), "VEHICLE",
    )
    await db.commit()

    lines = await operational_billing_service.calculate_operational_charges(
        db, org.id, customer.id, run.id,
    )
    assert len(lines) == 2
    for line in lines:
        assert line.charge_type == TariffChargeType.WEIGHBRIDGE
        assert line.subtotal == Decimal("100.00")
        assert line.tax_amount == Decimal("18.00")
        assert line.total_amount == Decimal("118.00")

    await db.refresh(run)
    assert run.subtotal == Decimal("200.00")
    assert run.tax_amount == Decimal("36.00")
    assert run.total_amount == Decimal("236.00")


@pytest.mark.asyncio
async def test_04_fixed_rate_per_operation(test_db: AsyncSession):
    db = test_db
    org, user, customer, warehouse = await setup_test_tenant(db, "t04")
    plan = create_tariff_plan(db, org.id, "TP-04", "Plan 04", is_default=True)
    # RateUnit.FIXED flat ₹250 per dispatch, regardless of quantity
    create_rate_item(
        db, org.id, plan.id, TariffChargeType.OUTWARD_HANDLING,
        RateUnit.FIXED, Decimal("250.00"), tax_rate=Decimal("18.00"),
    )
    await db.commit()

    run = create_billing_run(db, org.id, customer.id, user.id, date(2026, 2, 1), date(2026, 2, 28))
    # Event has physical quantity of 500 BAGS
    evt = create_billable_event(
        db, org.id, customer.id, warehouse.id, user.id,
        BillableEventType.OUTWARD_HANDLING, date(2026, 2, 12), Decimal("500.00"), "BAGS",
    )
    await db.commit()

    lines = await operational_billing_service.calculate_operational_charges(
        db, org.id, customer.id, run.id,
    )
    assert len(lines) == 1
    line = lines[0]
    # Fixed rate must not multiply by 500
    assert line.quantity == Decimal("1.00")
    assert line.subtotal == Decimal("250.00")
    assert line.tax_amount == Decimal("45.00")
    assert line.total_amount == Decimal("295.00")


@pytest.mark.asyncio
async def test_05_rate_unit_mismatch_rejection(test_db: AsyncSession):
    db = test_db
    org, user, customer, warehouse = await setup_test_tenant(db, "t05")
    plan = create_tariff_plan(db, org.id, "TP-05", "Plan 05", is_default=True)
    # Rate item is configured in PER_BAG
    create_rate_item(
        db, org.id, plan.id, TariffChargeType.INWARD_HANDLING,
        RateUnit.BAG, Decimal("5.00"),
    )
    await db.commit()

    run = create_billing_run(db, org.id, customer.id, user.id, date(2026, 2, 1), date(2026, 2, 28))
    # Event has unit CRATE (incompatible with BAG)
    create_billable_event(
        db, org.id, customer.id, warehouse.id, user.id,
        BillableEventType.INWARD_HANDLING, date(2026, 2, 10), Decimal("100.00"), "CRATE",
    )
    await db.commit()

    with pytest.raises(HTTPException) as exc_info:
        await operational_billing_service.calculate_operational_charges(
            db, org.id, customer.id, run.id,
        )
    assert exc_info.value.status_code == 422
    assert "none are compatible with requested unit" in exc_info.value.detail


@pytest.mark.asyncio
async def test_06_strict_anti_fallback(test_db: AsyncSession):
    db = test_db
    org, user, customer, warehouse = await setup_test_tenant(db, "t06")
    # Org default has OUTWARD_HANDLING
    default_plan = create_tariff_plan(db, org.id, "TP-DEF", "Default Plan", is_default=True)
    create_rate_item(
        db, org.id, default_plan.id, TariffChargeType.OUTWARD_HANDLING,
        RateUnit.BAG, Decimal("8.00"),
    )

    # Customer assigned custom plan that ONLY defines INWARD_HANDLING
    cust_plan = create_tariff_plan(db, org.id, "TP-CUST", "Customer Plan", is_default=False)
    create_rate_item(
        db, org.id, cust_plan.id, TariffChargeType.INWARD_HANDLING,
        RateUnit.BAG, Decimal("5.00"),
    )
    assignment = models.CustomerTariffAssignment(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=customer.id,
        tariff_plan_id=cust_plan.id,
        is_active=True,
        effective_from=date(2026, 1, 1),
    )
    db.add(assignment)
    await db.commit()

    run = create_billing_run(db, org.id, customer.id, user.id, date(2026, 2, 1), date(2026, 2, 28))
    # Event is OUTWARD_HANDLING; must NOT fall back to TP-DEF
    create_billable_event(
        db, org.id, customer.id, warehouse.id, user.id,
        BillableEventType.OUTWARD_HANDLING, date(2026, 2, 10), Decimal("50.00"), "BAGS",
    )
    await db.commit()

    with pytest.raises(HTTPException) as exc_info:
        await operational_billing_service.calculate_operational_charges(
            db, org.id, customer.id, run.id,
        )
    assert exc_info.value.status_code == 422
    assert "does not define an active rate for charge type 'OUTWARD_HANDLING'" in exc_info.value.detail


@pytest.mark.asyncio
async def test_07_expired_customer_agreement_halt(test_db: AsyncSession):
    db = test_db
    org, user, customer, warehouse = await setup_test_tenant(db, "t07")
    plan = create_tariff_plan(db, org.id, "TP-EXP", "Plan Expired", is_default=True)
    create_rate_item(
        db, org.id, plan.id, TariffChargeType.INWARD_HANDLING,
        RateUnit.BAG, Decimal("5.00"),
    )

    # Customer assignment expired on Jan 31
    assignment = models.CustomerTariffAssignment(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=customer.id,
        tariff_plan_id=plan.id,
        is_active=True,
        effective_from=date(2026, 1, 1),
        effective_to=date(2026, 1, 31),
    )
    db.add(assignment)
    await db.commit()

    run = create_billing_run(db, org.id, customer.id, user.id, date(2026, 2, 1), date(2026, 2, 28))
    # Event is in February (after agreement expired)
    create_billable_event(
        db, org.id, customer.id, warehouse.id, user.id,
        BillableEventType.INWARD_HANDLING, date(2026, 2, 5), Decimal("100.00"), "BAGS",
    )
    await db.commit()

    with pytest.raises(HTTPException) as exc_info:
        await operational_billing_service.calculate_operational_charges(
            db, org.id, customer.id, run.id,
        )
    assert exc_info.value.status_code == 422
    assert "EXPIRED_CUSTOMER_AGREEMENT" in exc_info.value.detail


@pytest.mark.asyncio
async def test_08_full_reversal_exact_monetary_symmetry(test_db: AsyncSession):
    db = test_db
    org, user, customer, warehouse = await setup_test_tenant(db, "t08")
    plan = create_tariff_plan(db, org.id, "TP-08", "Plan 08", is_default=True)
    # Rate with potential fractional tax: ₹4.50 @ 18% GST on 75 bags
    create_rate_item(
        db, org.id, plan.id, TariffChargeType.OUTWARD_HANDLING,
        RateUnit.BAG, Decimal("4.50"), tax_rate=Decimal("18.00"),
    )
    await db.commit()

    run = create_billing_run(db, org.id, customer.id, user.id, date(2026, 2, 1), date(2026, 2, 28))
    orig_evt = create_billable_event(
        db, org.id, customer.id, warehouse.id, user.id,
        BillableEventType.OUTWARD_HANDLING, date(2026, 2, 10), Decimal("75.00"), "BAGS",
    )
    await db.commit()

    # 1. Bill the original event
    lines = await operational_billing_service.calculate_operational_charges(
        db, org.id, customer.id, run.id,
    )
    assert len(lines) == 1
    orig_line = lines[0]
    expected_subtotal = Decimal("337.50")  # 75 * 4.50
    expected_tax = Decimal("60.75")       # 337.50 * 0.18
    expected_total = Decimal("398.25")
    assert orig_line.subtotal == expected_subtotal
    assert orig_line.tax_amount == expected_tax
    assert orig_line.total_amount == expected_total

    # 2. Add full reversal event
    rev_evt = create_billable_event(
        db, org.id, customer.id, warehouse.id, user.id,
        BillableEventType.HANDLING_REVERSAL, date(2026, 2, 12), Decimal("-75.00"), "BAGS",
        parent_event_id=orig_evt.id,
    )
    await db.commit()

    # Recalculate charges in the same run
    lines_after = await operational_billing_service.calculate_operational_charges(
        db, org.id, customer.id, run.id,
    )
    assert len(lines_after) == 2
    orig_l = next(l for l in lines_after if l.billable_event_id == orig_evt.id)
    rev_l = next(l for l in lines_after if l.billable_event_id == rev_evt.id)

    # Reversal line must exactly negate parent line
    assert rev_l.subtotal == -orig_l.subtotal
    assert rev_l.tax_amount == -orig_l.tax_amount
    assert rev_l.total_amount == -orig_l.total_amount

    # Net balance of parent + reversal must be EXACT zero
    assert (orig_l.subtotal + rev_l.subtotal) == Decimal("0.00")
    assert (orig_l.tax_amount + rev_l.tax_amount) == Decimal("0.00")
    assert (orig_l.total_amount + rev_l.total_amount) == Decimal("0.00")

    await db.refresh(run)
    assert run.subtotal == Decimal("0.00")
    assert run.tax_amount == Decimal("0.00")
    assert run.total_amount == Decimal("0.00")


@pytest.mark.asyncio
async def test_09_partial_reversal_and_cumulative_bounds(test_db: AsyncSession):
    db = test_db
    org, user, customer, warehouse = await setup_test_tenant(db, "t09")
    plan = create_tariff_plan(db, org.id, "TP-09", "Plan 09", is_default=True)
    create_rate_item(
        db, org.id, plan.id, TariffChargeType.OUTWARD_HANDLING,
        RateUnit.BAG, Decimal("10.00"), tax_rate=Decimal("18.00"),
    )
    await db.commit()

    run = create_billing_run(db, org.id, customer.id, user.id, date(2026, 2, 1), date(2026, 2, 28))
    orig_evt = create_billable_event(
        db, org.id, customer.id, warehouse.id, user.id,
        BillableEventType.OUTWARD_HANDLING, date(2026, 2, 5), Decimal("100.00"), "BAGS",
    )
    await db.commit()

    # Step 1: Bill original event
    await operational_billing_service.calculate_operational_charges(db, org.id, customer.id, run.id)

    # Step 2: Partial reversal of 40 bags
    rev1 = create_billable_event(
        db, org.id, customer.id, warehouse.id, user.id,
        BillableEventType.HANDLING_REVERSAL, date(2026, 2, 10), Decimal("-40.00"), "BAGS",
        parent_event_id=orig_evt.id,
    )
    await db.commit()

    lines = await operational_billing_service.calculate_operational_charges(db, org.id, customer.id, run.id)
    assert len(lines) == 2
    rev1_line = next(l for l in lines if l.billable_event_id == rev1.id)
    assert rev1_line.quantity == Decimal("-40.00")
    assert rev1_line.subtotal == Decimal("-400.00")
    assert rev1_line.tax_amount == Decimal("-72.00")
    assert rev1_line.total_amount == Decimal("-472.00")

    # Step 3: Second reversal of 70 bags (40 + 70 = 110 > 100) -> must reject with 422
    create_billable_event(
        db, org.id, customer.id, warehouse.id, user.id,
        BillableEventType.HANDLING_REVERSAL, date(2026, 2, 12), Decimal("-70.00"), "BAGS",
        parent_event_id=orig_evt.id,
    )
    await db.commit()

    with pytest.raises(HTTPException) as exc_info:
        await operational_billing_service.calculate_operational_charges(db, org.id, customer.id, run.id)
    assert exc_info.value.status_code == 422
    assert "CUMULATIVE_REVERSAL_EXCEEDED" in exc_info.value.detail


@pytest.mark.asyncio
async def test_10_historical_tariff_inheritance(test_db: AsyncSession):
    db = test_db
    org, user, customer, warehouse = await setup_test_tenant(db, "t10")
    plan = create_tariff_plan(db, org.id, "TP-10", "Plan 10", is_default=True)
    rate_item = create_rate_item(
        db, org.id, plan.id, TariffChargeType.OUTWARD_HANDLING,
        RateUnit.BAG, Decimal("5.00"), tax_rate=Decimal("12.00"),
    )
    await db.commit()

    # Run 1: January (Parent event billed at initial rate of ₹5.00 and 12% GST)
    run1 = create_billing_run(db, org.id, customer.id, user.id, date(2026, 1, 1), date(2026, 1, 31))
    orig_evt = create_billable_event(
        db, org.id, customer.id, warehouse.id, user.id,
        BillableEventType.OUTWARD_HANDLING, date(2026, 1, 15), Decimal("50.00"), "BAGS",
    )
    await db.commit()

    # Bill parent line in Run 1 and close/approve it
    await operational_billing_service.calculate_operational_charges(db, org.id, customer.id, run1.id)
    run1.status = BillingRunStatus.APPROVED
    await db.commit()

    # Now change tariff plan rate to ₹10.00 and 18% GST for subsequent periods
    rate_item.rate_amount = Decimal("10.00")
    rate_item.tax_rate = Decimal("18.00")
    await db.commit()

    # Run 2: February (Reversal event occurs in Feb)
    run2 = create_billing_run(db, org.id, customer.id, user.id, date(2026, 2, 1), date(2026, 2, 28))
    rev_evt = create_billable_event(
        db, org.id, customer.id, warehouse.id, user.id,
        BillableEventType.HANDLING_REVERSAL, date(2026, 2, 20), Decimal("-50.00"), "BAGS",
        parent_event_id=orig_evt.id,
    )
    await db.commit()

    lines = await operational_billing_service.calculate_operational_charges(db, org.id, customer.id, run2.id)
    rev_line = next(l for l in lines if l.billable_event_id == rev_evt.id)

    # Reversal MUST inherit parent's historical rate of 5.00 and 12%, NOT new 10.00 and 18%
    assert rev_line.unit_rate == Decimal("5.00")
    assert rev_line.tax_rate == Decimal("12.00")
    assert rev_line.subtotal == Decimal("-250.00")
    assert rev_line.tax_amount == Decimal("-30.00")
    assert rev_line.total_amount == Decimal("-280.00")


@pytest.mark.asyncio
async def test_11_parent_event_not_billed_rejection(test_db: AsyncSession):
    db = test_db
    org, user, customer, warehouse = await setup_test_tenant(db, "t11")
    plan = create_tariff_plan(db, org.id, "TP-11", "Plan 11", is_default=True)
    create_rate_item(
        db, org.id, plan.id, TariffChargeType.OUTWARD_HANDLING,
        RateUnit.BAG, Decimal("5.00"),
    )
    await db.commit()

    run = create_billing_run(db, org.id, customer.id, user.id, date(2026, 2, 1), date(2026, 2, 28))
    # Unbilled parent event
    orig_evt = create_billable_event(
        db, org.id, customer.id, warehouse.id, user.id,
        BillableEventType.OUTWARD_HANDLING, date(2026, 2, 5), Decimal("50.00"), "BAGS",
        status=BillableEventStatus.PENDING,
    )
    # Reversal event created, but parent event was filtered or from an excluded period
    rev_evt = create_billable_event(
        db, org.id, customer.id, warehouse.id, user.id,
        BillableEventType.HANDLING_REVERSAL, date(2026, 2, 10), Decimal("-50.00"), "BAGS",
        parent_event_id=orig_evt.id,
    )
    # Filter event_types so ONLY HANDLING_REVERSAL is processed in this run
    await db.commit()

    with pytest.raises(HTTPException) as exc_info:
        await operational_billing_service.calculate_operational_charges(
            db, org.id, customer.id, run.id,
            event_types=[BillableEventType.HANDLING_REVERSAL],
        )
    assert exc_info.value.status_code == 422
    assert "REVERSAL_PARENT_NOT_BILLED" in exc_info.value.detail


@pytest.mark.asyncio
async def test_12_cross_period_reversal(test_db: AsyncSession):
    db = test_db
    org, user, customer, warehouse = await setup_test_tenant(db, "t12")
    plan = create_tariff_plan(db, org.id, "TP-12", "Plan 12", is_default=True)
    create_rate_item(
        db, org.id, plan.id, TariffChargeType.OUTWARD_HANDLING,
        RateUnit.BAG, Decimal("6.00"), tax_rate=Decimal("18.00"),
    )
    await db.commit()

    # Run 1: January (Jan 1 - Jan 31)
    run_jan = create_billing_run(db, org.id, customer.id, user.id, date(2026, 1, 1), date(2026, 1, 31))
    orig_evt = create_billable_event(
        db, org.id, customer.id, warehouse.id, user.id,
        BillableEventType.OUTWARD_HANDLING, date(2026, 1, 15), Decimal("80.00"), "BAGS",
    )
    await db.commit()

    # Calculate Jan run
    jan_lines = await operational_billing_service.calculate_operational_charges(
        db, org.id, customer.id, run_jan.id,
    )
    assert len(jan_lines) == 1
    assert run_jan.subtotal == Decimal("480.00")
    assert run_jan.tax_amount == Decimal("86.40")
    assert run_jan.total_amount == Decimal("566.40")

    # Finalize or simulate closing Jan run
    run_jan.status = BillingRunStatus.APPROVED
    await db.commit()

    # Run 2: February (Feb 1 - Feb 28)
    run_feb = create_billing_run(db, org.id, customer.id, user.id, date(2026, 2, 1), date(2026, 2, 28))
    rev_evt = create_billable_event(
        db, org.id, customer.id, warehouse.id, user.id,
        BillableEventType.HANDLING_REVERSAL, date(2026, 2, 10), Decimal("-80.00"), "BAGS",
        parent_event_id=orig_evt.id,
    )
    await db.commit()

    # Calculate Feb run
    feb_lines = await operational_billing_service.calculate_operational_charges(
        db, org.id, customer.id, run_feb.id,
    )
    assert len(feb_lines) == 1
    rev_l = feb_lines[0]
    assert rev_l.billing_run_id == run_feb.id
    assert rev_l.subtotal == Decimal("-480.00")
    assert rev_l.tax_amount == Decimal("-86.40")
    assert rev_l.total_amount == Decimal("-566.40")

    # Verify Jan run was completely untouched
    await db.refresh(run_jan)
    assert run_jan.subtotal == Decimal("480.00")
    assert run_jan.total_amount == Decimal("566.40")
    assert run_jan.status == BillingRunStatus.APPROVED


@pytest.mark.asyncio
async def test_13_configured_restocking_fee_calculation(test_db: AsyncSession):
    db = test_db
    org, user, customer, warehouse = await setup_test_tenant(db, "t13")
    plan = create_tariff_plan(db, org.id, "TP-13", "Plan 13", is_default=True)
    create_rate_item(
        db, org.id, plan.id, TariffChargeType.RESTOCKING_FEE,
        RateUnit.BAG, Decimal("3.00"), tax_rate=Decimal("18.00"),
    )
    await db.commit()

    run = create_billing_run(db, org.id, customer.id, user.id, date(2026, 2, 1), date(2026, 2, 28))
    evt = create_billable_event(
        db, org.id, customer.id, warehouse.id, user.id,
        BillableEventType.RESTOCKING_FEE, date(2026, 2, 12), Decimal("40.00"), "BAGS",
    )
    await db.commit()

    lines = await operational_billing_service.calculate_operational_charges(
        db, org.id, customer.id, run.id,
    )
    assert len(lines) == 1
    line = lines[0]
    assert line.charge_type == TariffChargeType.RESTOCKING_FEE
    assert line.subtotal == Decimal("120.00")
    assert line.tax_amount == Decimal("21.60")
    assert line.total_amount == Decimal("141.60")


@pytest.mark.asyncio
async def test_14_missing_restocking_fee_behavior(test_db: AsyncSession):
    db = test_db
    org, user, customer, warehouse = await setup_test_tenant(db, "t14")
    # Tariff plan only has OUTWARD_HANDLING, NO restocking fee rate
    plan = create_tariff_plan(db, org.id, "TP-14", "Plan 14", is_default=True)
    create_rate_item(
        db, org.id, plan.id, TariffChargeType.OUTWARD_HANDLING,
        RateUnit.BAG, Decimal("6.00"),
    )
    await db.commit()

    # 1. Verify resolution returns None when not configured
    resolved_rate = await resolve_applicable_restocking_fee_rate(
        db=db,
        org_id=org.id,
        customer_id=customer.id,
        warehouse_id=warehouse.id,
        commodity="Potatoes",
        as_of_date=date(2026, 2, 12),
        return_unit=CapacityUnit.BAGS,
    )
    assert resolved_rate is None

    # 2. Verify that if a RESTOCKING_FEE event were presented to the plan, anti-fallback raises 422
    run = create_billing_run(db, org.id, customer.id, user.id, date(2026, 2, 1), date(2026, 2, 28))
    create_billable_event(
        db, org.id, customer.id, warehouse.id, user.id,
        BillableEventType.RESTOCKING_FEE, date(2026, 2, 12), Decimal("30.00"), "BAGS",
    )
    await db.commit()

    with pytest.raises(HTTPException) as exc_info:
        await operational_billing_service.calculate_operational_charges(db, org.id, customer.id, run.id)
    assert exc_info.value.status_code == 422
    assert "does not define an active rate for charge type 'RESTOCKING_FEE'" in exc_info.value.detail


@pytest.mark.asyncio
async def test_15_duplicate_calculation_idempotency(test_db: AsyncSession):
    db = test_db
    org, user, customer, warehouse = await setup_test_tenant(db, "t15")
    plan = create_tariff_plan(db, org.id, "TP-15", "Plan 15", is_default=True)
    create_rate_item(
        db, org.id, plan.id, TariffChargeType.INWARD_HANDLING,
        RateUnit.BAG, Decimal("5.00"), tax_rate=Decimal("18.00"),
    )
    await db.commit()

    run = create_billing_run(db, org.id, customer.id, user.id, date(2026, 2, 1), date(2026, 2, 28))
    evt = create_billable_event(
        db, org.id, customer.id, warehouse.id, user.id,
        BillableEventType.INWARD_HANDLING, date(2026, 2, 10), Decimal("100.00"), "BAGS",
    )
    await db.commit()

    # First calculation
    lines1 = await operational_billing_service.calculate_operational_charges(db, org.id, customer.id, run.id)
    assert len(lines1) == 1
    total1 = run.total_amount

    # Second calculation on same DRAFT run
    lines2 = await operational_billing_service.calculate_operational_charges(db, org.id, customer.id, run.id)
    assert len(lines2) == 1
    assert run.total_amount == total1


@pytest.mark.asyncio
async def test_16_draft_recalculation_preserves_daily_storage_lines(test_db: AsyncSession):
    db = test_db
    org, user, customer, warehouse = await setup_test_tenant(db, "t16")
    plan = create_tariff_plan(db, org.id, "TP-16", "Plan 16", is_default=True)
    create_rate_item(
        db, org.id, plan.id, TariffChargeType.INWARD_HANDLING,
        RateUnit.BAG, Decimal("5.00"), tax_rate=Decimal("18.00"),
    )
    create_rate_item(
        db, org.id, plan.id, TariffChargeType.STORAGE,
        RateUnit.BAG, Decimal("2.00"), rate_basis=BillingFrequency.MONTHLY,
    )
    await db.commit()

    run = create_billing_run(db, org.id, customer.id, user.id, date(2026, 2, 1), date(2026, 2, 28))

    # Manually add a daily storage charge line (billable_event_id is NULL)
    storage_line = models.BillingChargeLine(
        id=uuid.uuid4(),
        organization_id=org.id,
        billing_run_id=run.id,
        billable_event_id=None,
        charge_type=TariffChargeType.STORAGE,
        status=ChargeLineStatus.DRAFT,
        description="Daily Storage Potatoes",
        quantity=Decimal("100.00"),
        unit="BAGS",
        days_billed=28,
        unit_rate=Decimal("2.00"),
        rate_basis=BillingFrequency.MONTHLY,
        subtotal=Decimal("200.00"),
        tax_amount=Decimal("0.00"),
        total_amount=Decimal("200.00"),
    )
    db.add(storage_line)

    # Add an inward handling event
    evt = create_billable_event(
        db, org.id, customer.id, warehouse.id, user.id,
        BillableEventType.INWARD_HANDLING, date(2026, 2, 10), Decimal("50.00"), "BAGS",
    )
    await db.commit()

    # Calculate operational charges
    op_lines = await operational_billing_service.calculate_operational_charges(db, org.id, customer.id, run.id)
    assert len(op_lines) == 1

    # Verify storage line was NOT purged
    stmt_all = select(models.BillingChargeLine).where(
        models.BillingChargeLine.organization_id == org.id,
        models.BillingChargeLine.billing_run_id == run.id,
    )
    all_lines = list((await db.execute(stmt_all)).scalars().all())
    assert len(all_lines) == 2
    assert any(l.billable_event_id is None for l in all_lines)
    assert any(l.billable_event_id == evt.id for l in all_lines)

    # Recalculate operational charges again
    op_lines2 = await operational_billing_service.calculate_operational_charges(db, org.id, customer.id, run.id)
    assert len(op_lines2) == 1

    # Storage line is still preserved intact
    all_lines2 = list((await db.execute(stmt_all)).scalars().all())
    assert len(all_lines2) == 2


@pytest.mark.asyncio
async def test_17_approved_and_finalized_run_immutability(test_db: AsyncSession):
    db = test_db
    org, user, customer, warehouse = await setup_test_tenant(db, "t17")
    plan = create_tariff_plan(db, org.id, "TP-17", "Plan 17", is_default=True)
    create_rate_item(
        db, org.id, plan.id, TariffChargeType.INWARD_HANDLING,
        RateUnit.BAG, Decimal("5.00"),
    )
    await db.commit()

    for status_val in (BillingRunStatus.APPROVED, BillingRunStatus.FINALIZED):
        run = create_billing_run(
            db, org.id, customer.id, user.id,
            date(2026, 2, 1), date(2026, 2, 28), status=status_val,
        )
        create_billable_event(
            db, org.id, customer.id, warehouse.id, user.id,
            BillableEventType.INWARD_HANDLING, date(2026, 2, 10), Decimal("100.00"), "BAGS",
        )
        await db.commit()

        with pytest.raises(HTTPException) as exc_info:
            await operational_billing_service.calculate_operational_charges(
                db, org.id, customer.id, run.id,
            )
        assert exc_info.value.status_code == 422
        assert f"only DRAFT runs may be calculated" in exc_info.value.detail


@pytest.mark.asyncio
async def test_18_voided_run_behavior(test_db: AsyncSession):
    db = test_db
    org, user, customer, warehouse = await setup_test_tenant(db, "t18")
    run = create_billing_run(
        db, org.id, customer.id, user.id,
        date(2026, 2, 1), date(2026, 2, 28), status=BillingRunStatus.VOIDED,
    )
    await db.commit()

    with pytest.raises(HTTPException) as exc_info:
        await operational_billing_service.calculate_operational_charges(
            db, org.id, customer.id, run.id,
        )
    assert exc_info.value.status_code == 422
    assert "only DRAFT runs may be calculated" in exc_info.value.detail


@pytest.mark.asyncio
async def test_19_cross_tenant_isolation(test_db: AsyncSession):
    db = test_db
    org_a, user_a, cust_a, wh_a = await setup_test_tenant(db, "t19a")
    org_b, user_b, cust_b, wh_b = await setup_test_tenant(db, "t19b")

    run_b = create_billing_run(db, org_b.id, cust_b.id, user_b.id)
    await db.commit()

    # Tenant A attempts to calculate Tenant B's run
    with pytest.raises(HTTPException) as exc_info:
        await operational_billing_service.calculate_operational_charges(
            db, org_a.id, cust_a.id, run_b.id,
        )
    assert exc_info.value.status_code == 404


@pytest.mark.asyncio
async def test_20_customer_mutex_row_lock(test_db: AsyncSession):
    db = test_db
    org, user, customer, warehouse = await setup_test_tenant(db, "t20")

    # Valid customer lock acquisition
    locked_id = await operational_billing_service.acquire_customer_mutex(db, org.id, customer.id)
    assert locked_id == customer.id

    # Nonexistent customer in organization raises 404
    with pytest.raises(HTTPException) as exc_info:
        await operational_billing_service.acquire_customer_mutex(db, org.id, uuid.uuid4())
    assert exc_info.value.status_code == 404


@pytest.mark.asyncio
async def test_21_cross_run_double_billing_blocked(test_db: AsyncSession):
    db = test_db
    org, user, customer, warehouse = await setup_test_tenant(db, "t21")
    plan = create_tariff_plan(db, org.id, "TP-21", "Plan 21", is_default=True)
    create_rate_item(
        db, org.id, plan.id, TariffChargeType.INWARD_HANDLING,
        RateUnit.BAG, Decimal("5.00"), tax_rate=Decimal("18.00"),
    )
    await db.commit()

    run1 = create_billing_run(db, org.id, customer.id, user.id, date(2026, 2, 1), date(2026, 2, 14))
    evt = create_billable_event(
        db, org.id, customer.id, warehouse.id, user.id,
        BillableEventType.INWARD_HANDLING, date(2026, 2, 5), Decimal("100.00"), "BAGS",
    )
    await db.commit()

    # Billed into Run 1
    lines1 = await operational_billing_service.calculate_operational_charges(db, org.id, customer.id, run1.id)
    assert len(lines1) == 1
    await db.refresh(evt)
    assert evt.status == BillableEventStatus.CALCULATED

    # Attempt to calculate Run 2 for overlapping/same period
    run2 = create_billing_run(db, org.id, customer.id, user.id, date(2026, 2, 1), date(2026, 2, 28))
    await db.commit()

    lines2 = await operational_billing_service.calculate_operational_charges(db, org.id, customer.id, run2.id)
    # Event is already CALCULATED, so it is ignored and not billed twice
    assert len(lines2) == 0


@pytest.mark.asyncio
async def test_22_partial_unique_index_enforcement(test_db: AsyncSession):
    db = test_db
    org, user, customer, warehouse = await setup_test_tenant(db, "t22")
    run = create_billing_run(db, org.id, customer.id, user.id)
    evt = create_billable_event(
        db, org.id, customer.id, warehouse.id, user.id,
        BillableEventType.INWARD_HANDLING, date(2026, 2, 5), Decimal("50.00"), "BAGS",
    )
    await db.commit()

    line1 = models.BillingChargeLine(
        id=uuid.uuid4(),
        organization_id=org.id,
        billing_run_id=run.id,
        billable_event_id=evt.id,
        charge_type=TariffChargeType.INWARD_HANDLING,
        status=ChargeLineStatus.DRAFT,
        description="Inward Line 1",
        quantity=Decimal("50.00"),
        unit="BAGS",
        days_billed=0,
        unit_rate=Decimal("5.00"),
        rate_basis=BillingFrequency.DAILY,
        subtotal=Decimal("250.00"),
        tax_amount=Decimal("0.00"),
        total_amount=Decimal("250.00"),
    )
    db.add(line1)
    await db.commit()

    # Second active line for the SAME event in this org must violate partial unique index
    line2 = models.BillingChargeLine(
        id=uuid.uuid4(),
        organization_id=org.id,
        billing_run_id=run.id,
        billable_event_id=evt.id,
        charge_type=TariffChargeType.INWARD_HANDLING,
        status=ChargeLineStatus.DRAFT,
        description="Duplicate Inward Line 2",
        quantity=Decimal("50.00"),
        unit="BAGS",
        days_billed=0,
        unit_rate=Decimal("5.00"),
        rate_basis=BillingFrequency.DAILY,
        subtotal=Decimal("250.00"),
        tax_amount=Decimal("0.00"),
        total_amount=Decimal("250.00"),
    )
    db.add(line2)
    with pytest.raises(IntegrityError):
        await db.commit()
    await db.rollback()


@pytest.mark.asyncio
async def test_23_fixed_rate_partial_reversal_prohibited(test_db: AsyncSession):
    db = test_db
    org, user, customer, warehouse = await setup_test_tenant(db, "t23")
    plan = create_tariff_plan(db, org.id, "TP-23", "Plan 23", is_default=True)
    # RateUnit.FIXED flat ₹300 per dispatch operation
    create_rate_item(
        db, org.id, plan.id, TariffChargeType.OUTWARD_HANDLING,
        RateUnit.FIXED, Decimal("300.00"), tax_rate=Decimal("18.00"),
    )
    await db.commit()

    run = create_billing_run(db, org.id, customer.id, user.id, date(2026, 2, 1), date(2026, 2, 28))
    orig_evt = create_billable_event(
        db, org.id, customer.id, warehouse.id, user.id,
        BillableEventType.OUTWARD_HANDLING, date(2026, 2, 10), Decimal("100.00"), "BAGS",
    )
    await db.commit()

    # Bill the fixed parent line
    await operational_billing_service.calculate_operational_charges(db, org.id, customer.id, run.id)

    # 1. Partial reversal (25 bags of 100) on fixed-rate charge must be REJECTED
    create_billable_event(
        db, org.id, customer.id, warehouse.id, user.id,
        BillableEventType.HANDLING_REVERSAL, date(2026, 2, 15), Decimal("-25.00"), "BAGS",
        parent_event_id=orig_evt.id,
    )
    await db.commit()

    with pytest.raises(HTTPException) as exc_info:
        await operational_billing_service.calculate_operational_charges(db, org.id, customer.id, run.id)
    assert exc_info.value.status_code == 422
    assert "FIXED_RATE_PARTIAL_REVERSAL_PROHIBITED" in exc_info.value.detail


@pytest.mark.asyncio
async def test_24_recalculate_all_charges_composite(test_db: AsyncSession):
    db = test_db
    org, user, customer, warehouse = await setup_test_tenant(db, "t24")
    plan = create_tariff_plan(db, org.id, "TP-24", "Plan 24", is_default=True)
    create_rate_item(
        db, org.id, plan.id, TariffChargeType.INWARD_HANDLING,
        RateUnit.BAG, Decimal("5.00"), tax_rate=Decimal("18.00"),
    )
    create_rate_item(
        db, org.id, plan.id, TariffChargeType.STORAGE,
        RateUnit.BAG, Decimal("2.00"), rate_basis=BillingFrequency.MONTHLY,
    )
    await db.commit()

    run = create_billing_run(db, org.id, customer.id, user.id, date(2026, 2, 1), date(2026, 2, 28))
    create_billable_event(
        db, org.id, customer.id, warehouse.id, user.id,
        BillableEventType.INWARD_HANDLING, date(2026, 2, 10), Decimal("100.00"), "BAGS",
    )
    await db.commit()

    # Composite recalculation runs both storage and operational calculations under single mutex
    result = await operational_billing_service.recalculate_all_charges(
        db=db,
        org_id=org.id,
        customer_id=customer.id,
        billing_run_id=run.id,
    )
    assert result["billing_run_id"] == run.id
    assert result["status"] == "DRAFT"
    assert result["operational_lines_count"] == 1
    assert result["subtotal"] >= Decimal("500.00")
    assert result["total_amount"] >= Decimal("590.00")


@pytest.mark.asyncio
async def test_25_api_endpoint_calculate_operational_charges(
    async_client: AsyncClient, test_db: AsyncSession,
):
    db = test_db
    org, user, customer, warehouse = await setup_test_tenant(db, "t25")
    token = security.create_access_token(user_id=user.id, organization_id=org.id, role=user.role.value)

    plan = create_tariff_plan(db, org.id, "TP-25", "Plan 25", is_default=True)
    create_rate_item(
        db, org.id, plan.id, TariffChargeType.INWARD_HANDLING,
        RateUnit.BAG, Decimal("5.00"), tax_rate=Decimal("18.00"),
    )
    await db.commit()

    run = create_billing_run(db, org.id, customer.id, user.id, date(2026, 2, 1), date(2026, 2, 28))
    evt = create_billable_event(
        db, org.id, customer.id, warehouse.id, user.id,
        BillableEventType.INWARD_HANDLING, date(2026, 2, 10), Decimal("100.00"), "BAGS",
    )
    await db.commit()

    res = await async_client.post(
        f"/api/v1/billing-runs/{run.id}/calculate-operational-charges",
        headers={"Authorization": f"Bearer {token}"},
        json={},
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert len(data) == 1
    assert data[0]["subtotal"] == "500.00"
    assert data[0]["tax_amount"] == "90.00"
    assert data[0]["total_amount"] == "590.00"


@pytest.mark.asyncio
async def test_26_api_endpoint_recalculate_all(
    async_client: AsyncClient, test_db: AsyncSession,
):
    db = test_db
    org, user, customer, warehouse = await setup_test_tenant(db, "t26")
    token = security.create_access_token(user_id=user.id, organization_id=org.id, role=user.role.value)

    plan = create_tariff_plan(db, org.id, "TP-26", "Plan 26", is_default=True)
    create_rate_item(
        db, org.id, plan.id, TariffChargeType.INWARD_HANDLING,
        RateUnit.BAG, Decimal("6.00"), tax_rate=Decimal("18.00"),
    )
    await db.commit()

    run = create_billing_run(db, org.id, customer.id, user.id, date(2026, 2, 1), date(2026, 2, 28))
    create_billable_event(
        db, org.id, customer.id, warehouse.id, user.id,
        BillableEventType.INWARD_HANDLING, date(2026, 2, 10), Decimal("50.00"), "BAGS",
    )
    await db.commit()

    res = await async_client.post(
        f"/api/v1/billing-runs/{run.id}/recalculate-all",
        headers={"Authorization": f"Bearer {token}"},
        json={},
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["billing_run_id"] == str(run.id)
    assert data["operational_lines_count"] == 1
    assert data["subtotal"] == "300.00"
    assert data["total_amount"] == "354.00"


@pytest.mark.asyncio
async def test_27_api_endpoint_get_and_role_isolation(
    async_client: AsyncClient, test_db: AsyncSession,
):
    db = test_db
    org, user, customer, warehouse = await setup_test_tenant(db, "t27")
    token = security.create_access_token(user_id=user.id, organization_id=org.id, role=user.role.value)

    run = create_billing_run(db, org.id, customer.id, user.id)
    await db.commit()

    # 1. Internal manager can fetch billing run details
    res = await async_client.get(
        f"/api/v1/billing-runs/{run.id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["id"] == str(run.id)
    assert data["run_number"] == run.run_number

    # 2. Customer user from another customer cannot access run
    other_cust_user = models.User(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=uuid.uuid4(),
        email="other_cust@example.com",
        password_hash=security.hash_password("Pass123!"),
        full_name="Other Customer",
        role=UserRole.CUSTOMER,
        is_active=True,
    )
    db.add(other_cust_user)
    await db.commit()
    token_other = security.create_access_token(
        user_id=other_cust_user.id,
        organization_id=org.id,
        role=UserRole.CUSTOMER.value,
    )

    res_forbidden = await async_client.get(
        f"/api/v1/billing-runs/{run.id}",
        headers={"Authorization": f"Bearer {token_other}"},
    )
    assert res_forbidden.status_code == 403
