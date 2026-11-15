import json
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

import app.models as models
from app.core import security
from app.models.enums import (
    BillingFrequency,
    CapacityUnit,
    ContractStatus,
    CustomerStatus,
    CustomerType,
    OrganizationStatus,
    RateUnit,
    TariffChargeType,
    TaxCategory,
    UserRole,
)
from app.services.tariff_resolution_service import (
    resolve_customer_tariff,
    normalize_to_rate_unit,
    ResolvedTariffRate,
)


# ============================================================================
# Helpers & Fixtures
# ============================================================================

async def setup_commercial_fixture(db: AsyncSession, suffix: str):
    org = models.Organization(
        id=uuid.uuid4(),
        name=f"Tariff Org {suffix}",
        code=f"TRF_{suffix.upper()}",
        status=OrganizationStatus.ACTIVE,
    )
    db.add(org)
    await db.flush()

    user = models.User(
        id=uuid.uuid4(),
        organization_id=org.id,
        email=f"tariff_mgr_{suffix}@example.com",
        password_hash=security.hash_password("Pass123!"),
        full_name="Tariff Manager",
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
    effective_from: date = date.today() - timedelta(days=60),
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
    rate_basis: BillingFrequency = BillingFrequency.MONTHLY,
    commodity: str | None = None,
    sac_code: str | None = "996721",
    tax_category: TaxCategory = TaxCategory.TAXABLE,
    tax_rate: Decimal | None = Decimal("18.00"),
    min_charge_amount: Decimal | None = None,
    min_billable_units: Decimal | None = None,
    free_grace_units: Decimal | None = None,
    is_active: bool = True,
    effective_from: date = date.today() - timedelta(days=60),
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
        min_billable_units=min_billable_units,
        free_grace_units=free_grace_units,
        is_active=is_active,
        effective_from=effective_from,
        effective_to=effective_to,
    )
    db.add(item)
    return item


# ============================================================================
# Precedence Tests (Levels 1 to 6)
# ============================================================================

@pytest.mark.asyncio
async def test_level1_assignment_takes_precedence_over_contract_and_default(test_db: AsyncSession):
    """
    Tier 1: CustomerTariffAssignment beats CustomerContract and Org Default TariffPlan.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_commercial_fixture(test_db, suffix)
    today = date.today()

    # Tier 6: Default plan
    def_plan = create_tariff_plan(test_db, org.id, f"DEF-{suffix}", "Default Plan", is_default=True)
    create_rate_item(test_db, org.id, def_plan.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("10.0000"))

    # Tier 2: Contract plan
    c_plan = create_tariff_plan(test_db, org.id, f"CON-{suffix}", "Contract Plan")
    create_rate_item(test_db, org.id, c_plan.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("20.0000"))
    contract = models.CustomerContract(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer.id, contract_number=f"CN-{suffix}",
        tariff_plan_id=c_plan.id, warehouse_id=warehouse.id, start_date=today - timedelta(days=30),
        status=ContractStatus.ACTIVE, billing_frequency=BillingFrequency.MONTHLY,
    )
    test_db.add(contract)

    # Tier 1: Assignment plan
    a_plan = create_tariff_plan(test_db, org.id, f"ASN-{suffix}", "Assignment Plan")
    create_rate_item(test_db, org.id, a_plan.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("30.0000"))
    assignment = models.CustomerTariffAssignment(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer.id, tariff_plan_id=a_plan.id,
        warehouse_id=warehouse.id, effective_from=today - timedelta(days=30), is_active=True,
    )
    test_db.add(assignment)
    await test_db.commit()

    res = await resolve_customer_tariff(
        test_db, org.id, customer.id, today, TariffChargeType.STORAGE,
        requested_unit=CapacityUnit.BAGS, warehouse_id=warehouse.id,
    )
    assert res.resolution_tier == "CUSTOMER_TARIFF_ASSIGNMENT"
    assert res.tariff_plan_id == a_plan.id
    assert res.assignment_id == assignment.id
    assert res.rate_amount == Decimal("30.0000")


@pytest.mark.asyncio
async def test_level2_contract_takes_precedence_over_warehouse_commodity_and_default(test_db: AsyncSession):
    """
    Tier 2: CustomerContract beats Warehouse+Commodity Plan and Org Default.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_commercial_fixture(test_db, suffix)
    today = date.today()

    # Tier 6: Default plan
    def_plan = create_tariff_plan(test_db, org.id, f"DEF-{suffix}", "Default Plan", is_default=True)
    create_rate_item(test_db, org.id, def_plan.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("10.0000"))

    # Tier 3: Warehouse + Commodity Plan
    wh_comm_plan = create_tariff_plan(test_db, org.id, f"WHC-{suffix}", "WH+Comm Plan", warehouse_id=warehouse.id, commodity="POTATO")
    create_rate_item(test_db, org.id, wh_comm_plan.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("15.0000"))

    # Tier 2: Contract plan
    c_plan = create_tariff_plan(test_db, org.id, f"CON-{suffix}", "Contract Plan")
    create_rate_item(test_db, org.id, c_plan.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("25.0000"))
    contract = models.CustomerContract(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer.id, contract_number=f"CN-{suffix}",
        tariff_plan_id=c_plan.id, warehouse_id=warehouse.id, commodity="POTATO", start_date=today - timedelta(days=30),
        status=ContractStatus.ACTIVE, billing_frequency=BillingFrequency.MONTHLY,
    )
    test_db.add(contract)
    await test_db.commit()

    res = await resolve_customer_tariff(
        test_db, org.id, customer.id, today, TariffChargeType.STORAGE,
        requested_unit=CapacityUnit.BAGS, warehouse_id=warehouse.id, commodity="POTATO",
    )
    assert res.resolution_tier == "CUSTOMER_CONTRACT"
    assert res.tariff_plan_id == c_plan.id
    assert res.contract_id == contract.id
    assert res.rate_amount == Decimal("25.0000")


@pytest.mark.asyncio
async def test_level3_warehouse_commodity_plan_takes_precedence_over_warehouse_only_and_default(test_db: AsyncSession):
    """
    Tier 3: Warehouse+Commodity Plan beats Warehouse-only Plan and Org Default.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_commercial_fixture(test_db, suffix)
    today = date.today()

    # Tier 6: Default plan
    def_plan = create_tariff_plan(test_db, org.id, f"DEF-{suffix}", "Default Plan", is_default=True)
    create_rate_item(test_db, org.id, def_plan.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("10.0000"))

    # Tier 4: Warehouse-only Plan
    wh_plan = create_tariff_plan(test_db, org.id, f"WH-{suffix}", "Warehouse Plan", warehouse_id=warehouse.id)
    create_rate_item(test_db, org.id, wh_plan.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("12.0000"))

    # Tier 3: Warehouse + Commodity Plan
    wh_comm_plan = create_tariff_plan(test_db, org.id, f"WHC-{suffix}", "WH+Comm Plan", warehouse_id=warehouse.id, commodity="POTATO")
    create_rate_item(test_db, org.id, wh_comm_plan.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("18.0000"))
    await test_db.commit()

    res = await resolve_customer_tariff(
        test_db, org.id, customer.id, today, TariffChargeType.STORAGE,
        requested_unit=CapacityUnit.BAGS, warehouse_id=warehouse.id, commodity="POTATO",
    )
    assert res.resolution_tier == "WAREHOUSE_COMMODITY_PLAN"
    assert res.tariff_plan_id == wh_comm_plan.id
    assert res.rate_amount == Decimal("18.0000")


@pytest.mark.asyncio
async def test_level4_warehouse_only_plan_takes_precedence_over_commodity_only_and_default(test_db: AsyncSession):
    """
    Tier 4: Warehouse-only Plan beats Commodity-only Plan and Org Default when warehouse is requested.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_commercial_fixture(test_db, suffix)
    today = date.today()

    # Tier 6: Default plan
    def_plan = create_tariff_plan(test_db, org.id, f"DEF-{suffix}", "Default Plan", is_default=True)
    create_rate_item(test_db, org.id, def_plan.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("10.0000"))

    # Tier 5: Commodity-only Plan (for ONION, requested is POTATO, or for POTATO)
    comm_plan = create_tariff_plan(test_db, org.id, f"COM-{suffix}", "Commodity Plan", commodity="POTATO")
    create_rate_item(test_db, org.id, comm_plan.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("14.0000"))

    # Tier 4: Warehouse-only Plan
    wh_plan = create_tariff_plan(test_db, org.id, f"WH-{suffix}", "Warehouse Plan", warehouse_id=warehouse.id)
    create_rate_item(test_db, org.id, wh_plan.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("16.0000"))
    await test_db.commit()

    res = await resolve_customer_tariff(
        test_db, org.id, customer.id, today, TariffChargeType.STORAGE,
        requested_unit=CapacityUnit.BAGS, warehouse_id=warehouse.id, commodity="POTATO",
    )
    assert res.resolution_tier == "WAREHOUSE_PLAN"
    assert res.tariff_plan_id == wh_plan.id
    assert res.rate_amount == Decimal("16.0000")


@pytest.mark.asyncio
async def test_level5_commodity_only_plan_takes_precedence_over_default(test_db: AsyncSession):
    """
    Tier 5: Commodity-only Plan beats Org Default when no warehouse plan matches.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, _ = await setup_commercial_fixture(test_db, suffix)
    today = date.today()

    # Tier 6: Default plan
    def_plan = create_tariff_plan(test_db, org.id, f"DEF-{suffix}", "Default Plan", is_default=True)
    create_rate_item(test_db, org.id, def_plan.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("10.0000"))

    # Tier 5: Commodity-only Plan
    comm_plan = create_tariff_plan(test_db, org.id, f"COM-{suffix}", "Commodity Plan", commodity="POTATO")
    create_rate_item(test_db, org.id, comm_plan.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("14.0000"))
    await test_db.commit()

    res = await resolve_customer_tariff(
        test_db, org.id, customer.id, today, TariffChargeType.STORAGE,
        requested_unit=CapacityUnit.BAGS, warehouse_id=None, commodity="POTATO",
    )
    assert res.resolution_tier == "COMMODITY_PLAN"
    assert res.tariff_plan_id == comm_plan.id
    assert res.rate_amount == Decimal("14.0000")


@pytest.mark.asyncio
async def test_level6_organization_default_plan_resolves_when_no_higher_tier_matches(test_db: AsyncSession):
    """
    Tier 6: Org Default Plan resolves when no higher tier applies.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_commercial_fixture(test_db, suffix)
    today = date.today()

    def_plan = create_tariff_plan(test_db, org.id, f"DEF-{suffix}", "Default Plan", is_default=True)
    create_rate_item(test_db, org.id, def_plan.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("11.5000"))
    await test_db.commit()

    res = await resolve_customer_tariff(
        test_db, org.id, customer.id, today, TariffChargeType.STORAGE,
        requested_unit=CapacityUnit.BAGS, warehouse_id=warehouse.id, commodity="APPLE",
    )
    assert res.resolution_tier == "ORG_DEFAULT_PLAN"
    assert res.tariff_plan_id == def_plan.id
    assert res.rate_amount == Decimal("11.5000")


# ============================================================================
# Assignment / Contract Relationship Semantics
# ============================================================================

@pytest.mark.asyncio
async def test_assignment_contract_relationship_semantics_links_contract_context(test_db: AsyncSession):
    """
    When CustomerTariffAssignment carries a contract_id, resolve_customer_tariff preserves contract_id.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_commercial_fixture(test_db, suffix)
    today = date.today()

    c_plan = create_tariff_plan(test_db, org.id, f"CON-{suffix}", "Contract Plan")
    create_rate_item(test_db, org.id, c_plan.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("20.0000"))
    contract = models.CustomerContract(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer.id, contract_number=f"CN-{suffix}",
        tariff_plan_id=c_plan.id, warehouse_id=warehouse.id, start_date=today - timedelta(days=30),
        status=ContractStatus.ACTIVE, billing_frequency=BillingFrequency.MONTHLY,
    )
    test_db.add(contract)

    # Assignment explicitly linking contract_id
    assignment = models.CustomerTariffAssignment(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer.id, tariff_plan_id=c_plan.id,
        contract_id=contract.id, warehouse_id=warehouse.id, effective_from=today - timedelta(days=30), is_active=True,
    )
    test_db.add(assignment)
    await test_db.commit()

    res = await resolve_customer_tariff(
        test_db, org.id, customer.id, today, TariffChargeType.STORAGE,
        requested_unit=CapacityUnit.BAGS, warehouse_id=warehouse.id,
    )
    assert res.resolution_tier == "CUSTOMER_TARIFF_ASSIGNMENT"
    assert res.assignment_id == assignment.id
    assert res.contract_id == contract.id


# ============================================================================
# Ambiguity Rejection (HTTP 409) Tests
# ============================================================================

@pytest.mark.asyncio
async def test_multiple_assignments_at_same_specificity_raises_409(test_db: AsyncSession):
    """
    Ambiguous multiple active assignments at identical specificity level raise HTTP 409 Conflict.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_commercial_fixture(test_db, suffix)
    today = date.today()

    plan1 = create_tariff_plan(test_db, org.id, f"P1-{suffix}", "Plan 1")
    create_rate_item(test_db, org.id, plan1.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("10.0000"))
    plan2 = create_tariff_plan(test_db, org.id, f"P2-{suffix}", "Plan 2")
    create_rate_item(test_db, org.id, plan2.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("15.0000"))

    # Two active assignments with identical scope: customer + warehouse
    a1 = models.CustomerTariffAssignment(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer.id, tariff_plan_id=plan1.id,
        warehouse_id=warehouse.id, effective_from=today - timedelta(days=20), is_active=True,
    )
    a2 = models.CustomerTariffAssignment(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer.id, tariff_plan_id=plan2.id,
        warehouse_id=warehouse.id, effective_from=today - timedelta(days=10), is_active=True,
    )
    test_db.add_all([a1, a2])
    await test_db.commit()

    with pytest.raises(HTTPException) as exc:
        await resolve_customer_tariff(
            test_db, org.id, customer.id, today, TariffChargeType.STORAGE,
            requested_unit=CapacityUnit.BAGS, warehouse_id=warehouse.id,
        )
    assert exc.value.status_code == 409
    assert "Ambiguous tariff assignments" in exc.value.detail


@pytest.mark.asyncio
async def test_multiple_matching_plans_at_same_tier_raises_409(test_db: AsyncSession):
    """
    Multiple active default plans raise HTTP 409 Conflict.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, _ = await setup_commercial_fixture(test_db, suffix)
    today = date.today()

    d1 = create_tariff_plan(test_db, org.id, f"D1-{suffix}", "Def 1", is_default=True)
    create_rate_item(test_db, org.id, d1.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("10.0000"))
    d2 = create_tariff_plan(test_db, org.id, f"D2-{suffix}", "Def 2", is_default=True)
    create_rate_item(test_db, org.id, d2.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("12.0000"))
    await test_db.commit()

    with pytest.raises(HTTPException) as exc:
        await resolve_customer_tariff(
            test_db, org.id, customer.id, today, TariffChargeType.STORAGE,
            requested_unit=CapacityUnit.BAGS,
        )
    assert exc.value.status_code == 409
    assert "Ambiguous default tariff plans" in exc.value.detail


@pytest.mark.asyncio
async def test_multiple_compatible_rate_items_raises_409(test_db: AsyncSession):
    """
    Multiple compatible active rate items on the resolved plan raise HTTP 409 Conflict.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, _ = await setup_commercial_fixture(test_db, suffix)
    today = date.today()

    plan = create_tariff_plan(test_db, org.id, f"P-{suffix}", "Plan", is_default=True)
    create_rate_item(test_db, org.id, plan.id, TariffChargeType.INWARD_HANDLING, RateUnit.BAG, Decimal("5.0000"))
    create_rate_item(test_db, org.id, plan.id, TariffChargeType.INWARD_HANDLING, RateUnit.FIXED, Decimal("50.0000"))
    await test_db.commit()

    with pytest.raises(HTTPException) as exc:
        await resolve_customer_tariff(
            test_db, org.id, customer.id, today, TariffChargeType.INWARD_HANDLING,
            requested_unit=CapacityUnit.BAGS,
        )
    assert exc.value.status_code == 409
    assert "Ambiguous tariff configuration: multiple compatible rate items" in exc.value.detail


# ============================================================================
# Commodity Specificity on Rate Items
# ============================================================================

@pytest.mark.asyncio
async def test_commodity_specific_rate_item_overrides_generic_item_on_same_plan(test_db: AsyncSession):
    """
    A commodity-specific rate item on the resolved plan strictly overrides a generic rate item.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, _ = await setup_commercial_fixture(test_db, suffix)
    today = date.today()

    plan = create_tariff_plan(test_db, org.id, f"P-{suffix}", "Plan", is_default=True)
    create_rate_item(test_db, org.id, plan.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("10.0000"), commodity=None)
    create_rate_item(test_db, org.id, plan.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("15.0000"), commodity="POTATO")
    await test_db.commit()

    res = await resolve_customer_tariff(
        test_db, org.id, customer.id, today, TariffChargeType.STORAGE,
        requested_unit=CapacityUnit.BAGS, commodity="POTATO",
    )
    assert res.rate_amount == Decimal("15.0000")
    assert res.commodity == "POTATO"


@pytest.mark.asyncio
async def test_generic_rate_item_used_when_no_commodity_specific_item_exists(test_db: AsyncSession):
    """
    When no commodity-specific rate exists for the requested commodity, the generic rate item is used.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, _ = await setup_commercial_fixture(test_db, suffix)
    today = date.today()

    plan = create_tariff_plan(test_db, org.id, f"P-{suffix}", "Plan", is_default=True)
    create_rate_item(test_db, org.id, plan.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("10.0000"), commodity=None)
    create_rate_item(test_db, org.id, plan.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("25.0000"), commodity="APPLE")
    await test_db.commit()

    res = await resolve_customer_tariff(
        test_db, org.id, customer.id, today, TariffChargeType.STORAGE,
        requested_unit=CapacityUnit.BAGS, commodity="POTATO",
    )
    assert res.rate_amount == Decimal("10.0000")
    assert res.commodity is None


# ============================================================================
# Status, Dates, and Inactivity Tests (HTTP 422)
# ============================================================================

@pytest.mark.asyncio
async def test_inactive_plan_is_rejected_with_422(test_db: AsyncSession):
    """
    An assignment pointing to an inactive plan raises HTTP 422.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, _ = await setup_commercial_fixture(test_db, suffix)
    today = date.today()

    plan = create_tariff_plan(test_db, org.id, f"INACT-{suffix}", "Inactive Plan", is_active=False)
    create_rate_item(test_db, org.id, plan.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("10.0000"))
    assignment = models.CustomerTariffAssignment(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer.id, tariff_plan_id=plan.id,
        effective_from=today - timedelta(days=10), is_active=True,
    )
    test_db.add(assignment)
    await test_db.commit()

    with pytest.raises(HTTPException) as exc:
        await resolve_customer_tariff(
            test_db, org.id, customer.id, today, TariffChargeType.STORAGE,
            requested_unit=CapacityUnit.BAGS,
        )
    assert exc.value.status_code == 422
    assert "inactive or non-existent tariff plan" in exc.value.detail


@pytest.mark.asyncio
async def test_inactive_rate_item_is_rejected_with_422(test_db: AsyncSession):
    """
    If the rate item on the governing plan is inactive, HTTP 422 is raised.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, _ = await setup_commercial_fixture(test_db, suffix)
    today = date.today()

    plan = create_tariff_plan(test_db, org.id, f"P-{suffix}", "Plan", is_default=True)
    create_rate_item(test_db, org.id, plan.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("10.0000"), is_active=False)
    await test_db.commit()

    with pytest.raises(HTTPException) as exc:
        await resolve_customer_tariff(
            test_db, org.id, customer.id, today, TariffChargeType.STORAGE,
            requested_unit=CapacityUnit.BAGS,
        )
    assert exc.value.status_code == 422
    assert "does not define an active rate" in exc.value.detail


@pytest.mark.asyncio
async def test_expired_plan_and_rate_item_are_rejected_with_422(test_db: AsyncSession):
    """
    Expired plans or rate items (effective_to < service_date) are rejected with HTTP 422.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, _ = await setup_commercial_fixture(test_db, suffix)
    today = date.today()

    plan = create_tariff_plan(
        test_db, org.id, f"EXP-{suffix}", "Expired Plan", is_default=True,
        effective_from=today - timedelta(days=60), effective_to=today - timedelta(days=5),
    )
    create_rate_item(test_db, org.id, plan.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("10.0000"))
    await test_db.commit()

    with pytest.raises(HTTPException) as exc:
        await resolve_customer_tariff(
            test_db, org.id, customer.id, today, TariffChargeType.STORAGE,
            requested_unit=CapacityUnit.BAGS,
        )
    assert exc.value.status_code == 422
    assert "No applicable tariff plan found" in exc.value.detail


@pytest.mark.asyncio
async def test_future_effective_plan_is_rejected_with_422(test_db: AsyncSession):
    """
    Future effective plans (effective_from > service_date) are rejected with HTTP 422.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, _ = await setup_commercial_fixture(test_db, suffix)
    today = date.today()

    plan = create_tariff_plan(
        test_db, org.id, f"FUT-{suffix}", "Future Plan", is_default=True,
        effective_from=today + timedelta(days=5),
    )
    create_rate_item(test_db, org.id, plan.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("10.0000"))
    await test_db.commit()

    with pytest.raises(HTTPException) as exc:
        await resolve_customer_tariff(
            test_db, org.id, customer.id, today, TariffChargeType.STORAGE,
            requested_unit=CapacityUnit.BAGS,
        )
    assert exc.value.status_code == 422


# ============================================================================
# No Fallback Leakage Tests
# ============================================================================

@pytest.mark.asyncio
async def test_no_fallback_leakage_when_governing_plan_lacks_charge_type(test_db: AsyncSession):
    """
    When a governing contract or assignment is matched, but its plan does NOT define the requested charge type,
    it raises HTTP 422 immediately rather than silently falling back to the organization default plan.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_commercial_fixture(test_db, suffix)
    today = date.today()

    # Org default plan defines INWARD_HANDLING
    def_plan = create_tariff_plan(test_db, org.id, f"DEF-{suffix}", "Default Plan", is_default=True)
    create_rate_item(test_db, org.id, def_plan.id, TariffChargeType.INWARD_HANDLING, RateUnit.BAG, Decimal("5.0000"))

    # Customer Contract defines STORAGE, but NOT INWARD_HANDLING
    con_plan = create_tariff_plan(test_db, org.id, f"CON-{suffix}", "Contract Plan")
    create_rate_item(test_db, org.id, con_plan.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("12.0000"))

    contract = models.CustomerContract(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer.id, contract_number=f"CN-{suffix}",
        tariff_plan_id=con_plan.id, warehouse_id=warehouse.id, start_date=today - timedelta(days=30),
        status=ContractStatus.ACTIVE, billing_frequency=BillingFrequency.MONTHLY,
    )
    test_db.add(contract)
    await test_db.commit()

    # Requesting INWARD_HANDLING for this customer: must raise 422, NOT fall back to def_plan!
    with pytest.raises(HTTPException) as exc:
        await resolve_customer_tariff(
            test_db, org.id, customer.id, today, TariffChargeType.INWARD_HANDLING,
            requested_unit=CapacityUnit.BAGS, warehouse_id=warehouse.id,
        )
    assert exc.value.status_code == 422
    assert "does not define an active rate for charge type 'INWARD_HANDLING'" in exc.value.detail
    assert con_plan.name in exc.value.detail


# ============================================================================
# Unit Compatibility Tests
# ============================================================================

@pytest.mark.asyncio
async def test_storage_prohibits_fixed_rate_unit(test_db: AsyncSession):
    """
    For STORAGE charges, RateUnit.FIXED is prohibited and rejected with HTTP 422.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, _ = await setup_commercial_fixture(test_db, suffix)
    today = date.today()

    plan = create_tariff_plan(test_db, org.id, f"P-{suffix}", "Plan", is_default=True)
    create_rate_item(test_db, org.id, plan.id, TariffChargeType.STORAGE, RateUnit.FIXED, Decimal("500.0000"))
    await test_db.commit()

    with pytest.raises(HTTPException) as exc:
        await resolve_customer_tariff(
            test_db, org.id, customer.id, today, TariffChargeType.STORAGE,
            requested_unit=CapacityUnit.BAGS,
        )
    assert exc.value.status_code == 422
    assert "none are compatible with requested unit 'BAG'" in exc.value.detail


@pytest.mark.asyncio
async def test_operational_charges_permit_fixed_rate_unit(test_db: AsyncSession):
    """
    For operational charges (e.g. WEIGHBRIDGE, RESTOCKING_FEE), RateUnit.FIXED is accepted.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, _ = await setup_commercial_fixture(test_db, suffix)
    today = date.today()

    plan = create_tariff_plan(test_db, org.id, f"P-{suffix}", "Plan", is_default=True)
    create_rate_item(test_db, org.id, plan.id, TariffChargeType.WEIGHBRIDGE, RateUnit.FIXED, Decimal("100.0000"))
    await test_db.commit()

    res = await resolve_customer_tariff(
        test_db, org.id, customer.id, today, TariffChargeType.WEIGHBRIDGE,
        requested_unit="OPERATION",
    )
    assert res.rate_unit == RateUnit.FIXED
    assert res.rate_amount == Decimal("100.0000")


@pytest.mark.asyncio
async def test_missing_compatible_unit_raises_422(test_db: AsyncSession):
    """
    If plan defines rate in KG but caller requests BAGS, raises HTTP 422.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, _ = await setup_commercial_fixture(test_db, suffix)
    today = date.today()

    plan = create_tariff_plan(test_db, org.id, f"P-{suffix}", "Plan", is_default=True)
    create_rate_item(test_db, org.id, plan.id, TariffChargeType.STORAGE, RateUnit.KG, Decimal("0.5000"))
    await test_db.commit()

    with pytest.raises(HTTPException) as exc:
        await resolve_customer_tariff(
            test_db, org.id, customer.id, today, TariffChargeType.STORAGE,
            requested_unit=CapacityUnit.BAGS,
        )
    assert exc.value.status_code == 422
    assert "none are compatible with requested unit 'BAG'" in exc.value.detail


# ============================================================================
# Tenant Isolation & Security Tests
# ============================================================================

@pytest.mark.asyncio
async def test_cross_organization_customer_access_rejected_with_404(test_db: AsyncSession):
    """
    Resolving tariff for a customer belonging to another organization raises HTTP 404.
    """
    suffix = uuid.uuid4().hex[:6]
    org1, _, customer1, _ = await setup_commercial_fixture(test_db, f"1_{suffix}")
    org2, _, _, _ = await setup_commercial_fixture(test_db, f"2_{suffix}")
    today = date.today()

    with pytest.raises(HTTPException) as exc:
        await resolve_customer_tariff(
            test_db, org2.id, customer1.id, today, TariffChargeType.STORAGE,
            requested_unit=CapacityUnit.BAGS,
        )
    assert exc.value.status_code == 404


# ============================================================================
# Statutory Tax and Snapshot Integrity Tests
# ============================================================================

@pytest.mark.asyncio
async def test_statutory_tax_fields_preserved_exactly_without_gst_assumptions(test_db: AsyncSession):
    """
    Verified that tax_category, tax_rate, and sac_code are preserved exactly from the rate item.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, _ = await setup_commercial_fixture(test_db, suffix)
    today = date.today()

    plan = create_tariff_plan(test_db, org.id, f"P-{suffix}", "Plan", is_default=True)
    create_rate_item(
        test_db, org.id, plan.id, TariffChargeType.INWARD_HANDLING, RateUnit.BAG, Decimal("8.5000"),
        sac_code="996719", tax_category=TaxCategory.TAXABLE, tax_rate=Decimal("18.00"),
    )
    await test_db.commit()

    res = await resolve_customer_tariff(
        test_db, org.id, customer.id, today, TariffChargeType.INWARD_HANDLING,
        requested_unit=CapacityUnit.BAGS,
    )
    assert res.sac_code == "996719"
    assert res.tax_category == TaxCategory.TAXABLE
    assert res.tax_rate == Decimal("18.00")

    snapshot = res.to_rate_snapshot()
    assert snapshot["sac_code"] == "996719"
    assert snapshot["tax_category"] == "TAXABLE"
    assert snapshot["tax_rate"] == "18.00"
    assert snapshot["rate_amount"] == "8.5000"


@pytest.mark.asyncio
async def test_contract_seasonal_frequency_requires_seasonal_rate_basis(test_db: AsyncSession):
    """
    If a contract specifies SEASONAL billing frequency, storage rate item must have rate_basis=SEASONAL.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_commercial_fixture(test_db, suffix)
    today = date.today()

    plan = create_tariff_plan(test_db, org.id, f"P-{suffix}", "Plan")
    # Rate item has MONTHLY basis
    create_rate_item(
        test_db, org.id, plan.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("100.0000"),
        rate_basis=BillingFrequency.MONTHLY,
    )

    contract = models.CustomerContract(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer.id, contract_number=f"CN-SEAS-{suffix}",
        tariff_plan_id=plan.id, warehouse_id=warehouse.id, start_date=today - timedelta(days=30),
        status=ContractStatus.ACTIVE, billing_frequency=BillingFrequency.SEASONAL,
    )
    test_db.add(contract)
    await test_db.commit()

    with pytest.raises(HTTPException) as exc:
        await resolve_customer_tariff(
            test_db, org.id, customer.id, today, TariffChargeType.STORAGE,
            requested_unit=CapacityUnit.BAGS, warehouse_id=warehouse.id,
        )
    assert exc.value.status_code == 422
    assert "Contract requires SEASONAL billing frequency" in exc.value.detail


@pytest.mark.asyncio
async def test_grace_period_configuration_does_not_alter_handling_rate(test_db: AsyncSession):
    """
    Confirm grace units/days configuration on storage does not alter handling charge resolution.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, _ = await setup_commercial_fixture(test_db, suffix)
    today = date.today()

    plan = create_tariff_plan(test_db, org.id, f"P-{suffix}", "Plan", is_default=True)
    create_rate_item(
        test_db, org.id, plan.id, TariffChargeType.INWARD_HANDLING, RateUnit.BAG, Decimal("5.0000"),
        free_grace_units=Decimal("100.00"),
    )
    await test_db.commit()

    res = await resolve_customer_tariff(
        test_db, org.id, customer.id, today, TariffChargeType.INWARD_HANDLING,
        requested_unit=CapacityUnit.BAGS,
    )
    assert res.rate_amount == Decimal("5.0000")
    assert res.free_grace_units == Decimal("100.00")


@pytest.mark.asyncio
async def test_assignment_linked_to_inactive_or_expired_contract_raises_422(test_db: AsyncSession):
    """
    F-TR-01: An assignment linking to an inactive or expired contract must fail with 422.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_commercial_fixture(test_db, suffix)
    today = date.today()

    plan = create_tariff_plan(test_db, org.id, f"P-ASN-{suffix}", "Plan Assign")
    create_rate_item(test_db, org.id, plan.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("30.0000"))

    # Contract is in DRAFT status
    contract_draft = models.CustomerContract(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer.id, contract_number=f"CN-DRF-{suffix}",
        tariff_plan_id=plan.id, start_date=today - timedelta(days=30), status=ContractStatus.DRAFT,
    )
    test_db.add(contract_draft)

    assign = models.CustomerTariffAssignment(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer.id, tariff_plan_id=plan.id,
        contract_id=contract_draft.id, effective_from=today - timedelta(days=10), is_active=True,
    )
    test_db.add(assign)
    await test_db.commit()

    with pytest.raises(HTTPException) as exc:
        await resolve_customer_tariff(
            test_db, org.id, customer.id, today, TariffChargeType.STORAGE,
            requested_unit=CapacityUnit.BAGS,
        )
    assert exc.value.status_code == 422
    assert "which is not active" in exc.value.detail


@pytest.mark.asyncio
async def test_assignment_plan_a_governs_over_linked_contract_plan_b(test_db: AsyncSession):
    """
    Confirm that when CustomerTariffAssignment designates Plan A and links to Contract
    having Plan B, Plan A rates strictly govern, but contract grace days are attached.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_commercial_fixture(test_db, suffix)
    today = date.today()

    plan_a = create_tariff_plan(test_db, org.id, f"P-A-{suffix}", "Plan A")
    create_rate_item(test_db, org.id, plan_a.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("42.0000"))

    plan_b = create_tariff_plan(test_db, org.id, f"P-B-{suffix}", "Plan B")
    create_rate_item(test_db, org.id, plan_b.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("99.0000"))

    contract = models.CustomerContract(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer.id, contract_number=f"CN-AB-{suffix}",
        tariff_plan_id=plan_b.id, start_date=today - timedelta(days=30), status=ContractStatus.ACTIVE,
        free_grace_days=7,
    )
    test_db.add(contract)

    assign = models.CustomerTariffAssignment(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer.id, tariff_plan_id=plan_a.id,
        contract_id=contract.id, effective_from=today - timedelta(days=10), is_active=True,
    )
    test_db.add(assign)
    await test_db.commit()

    res = await resolve_customer_tariff(
        test_db, org.id, customer.id, today, TariffChargeType.STORAGE,
        requested_unit=CapacityUnit.BAGS,
    )
    assert res.tariff_plan_id == plan_a.id
    assert res.rate_amount == Decimal("42.0000")
    assert res.contract_id == contract.id
    assert res.free_grace_days == 7


@pytest.mark.asyncio
async def test_competing_active_assignments_specificity_precedence(test_db: AsyncSession):
    """
    Verify specificity hierarchy among active assignments:
    Warehouse+Commodity (Tier A) beats Warehouse-only (Tier B) and Generic (Tier D).
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_commercial_fixture(test_db, suffix)
    today = date.today()

    plan_wh_comm = create_tariff_plan(test_db, org.id, f"P-WC-{suffix}", "WH Comm")
    create_rate_item(test_db, org.id, plan_wh_comm.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("50.0000"))

    plan_generic = create_tariff_plan(test_db, org.id, f"P-GEN-{suffix}", "Generic")
    create_rate_item(test_db, org.id, plan_generic.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("10.0000"))

    # Generic assignment
    assign_gen = models.CustomerTariffAssignment(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer.id, tariff_plan_id=plan_generic.id,
        effective_from=today - timedelta(days=30), is_active=True,
    )
    # Specific assignment (warehouse + commodity)
    assign_spec = models.CustomerTariffAssignment(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer.id, tariff_plan_id=plan_wh_comm.id,
        warehouse_id=warehouse.id, commodity="Potatoes",
        effective_from=today - timedelta(days=30), is_active=True,
    )
    test_db.add_all([assign_gen, assign_spec])
    await test_db.commit()

    res = await resolve_customer_tariff(
        test_db, org.id, customer.id, today, TariffChargeType.STORAGE,
        requested_unit=CapacityUnit.BAGS, warehouse_id=warehouse.id, commodity="Potatoes",
    )
    assert res.tariff_plan_id == plan_wh_comm.id
    assert res.rate_amount == Decimal("50.0000")
    assert res.assignment_id == assign_spec.id


@pytest.mark.asyncio
async def test_competing_active_contracts_specificity_precedence(test_db: AsyncSession):
    """
    Verify specificity hierarchy among active customer contracts:
    Warehouse+Commodity beats Generic.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_commercial_fixture(test_db, suffix)
    today = date.today()

    plan_spec = create_tariff_plan(test_db, org.id, f"P-CSPEC-{suffix}", "Contract Spec")
    create_rate_item(test_db, org.id, plan_spec.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("55.0000"))

    plan_gen = create_tariff_plan(test_db, org.id, f"P-CGEN-{suffix}", "Contract Gen")
    create_rate_item(test_db, org.id, plan_gen.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("22.0000"))

    c_gen = models.CustomerContract(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer.id, contract_number=f"CN-GEN-{suffix}",
        tariff_plan_id=plan_gen.id, start_date=today - timedelta(days=30), status=ContractStatus.ACTIVE,
    )
    c_spec = models.CustomerContract(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer.id, contract_number=f"CN-SPC-{suffix}",
        tariff_plan_id=plan_spec.id, warehouse_id=warehouse.id, commodity="Apples",
        start_date=today - timedelta(days=30), status=ContractStatus.ACTIVE,
    )
    test_db.add_all([c_gen, c_spec])
    await test_db.commit()

    res = await resolve_customer_tariff(
        test_db, org.id, customer.id, today, TariffChargeType.STORAGE,
        requested_unit=CapacityUnit.BAGS, warehouse_id=warehouse.id, commodity="Apples",
    )
    assert res.tariff_plan_id == plan_spec.id
    assert res.contract_id == c_spec.id
    assert res.rate_amount == Decimal("55.0000")


@pytest.mark.asyncio
async def test_symmetric_seasonal_storage_validation(test_db: AsyncSession):
    """
    F-TR-03:
    Case A: Non-seasonal contract resolving seasonal storage rate raises 422.
    Case B: Contractless customer resolving seasonal storage rate raises 422.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_commercial_fixture(test_db, suffix)
    today = date.today()

    # Plan with SEASONAL rate
    plan_seas = create_tariff_plan(test_db, org.id, f"P-SEAS-{suffix}", "Seasonal Plan")
    create_rate_item(
        test_db, org.id, plan_seas.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("300.0000"),
        rate_basis=BillingFrequency.SEASONAL,
    )

    # Case A: Contract with MONTHLY frequency
    contract_monthly = models.CustomerContract(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer.id, contract_number=f"CN-MTH-{suffix}",
        tariff_plan_id=plan_seas.id, start_date=today - timedelta(days=30), status=ContractStatus.ACTIVE,
        billing_frequency=BillingFrequency.MONTHLY,
    )
    test_db.add(contract_monthly)
    await test_db.commit()

    with pytest.raises(HTTPException) as exc_a:
        await resolve_customer_tariff(
            test_db, org.id, customer.id, today, TariffChargeType.STORAGE,
            requested_unit=CapacityUnit.BAGS,
        )
    assert exc_a.value.status_code == 422
    assert "Seasonal rate items require an active seasonal contract" in exc_a.value.detail

    # Case B: Remove contract so customer is contractless, but plan is warehouse-level seasonal
    await test_db.delete(contract_monthly)
    plan_seas.warehouse_id = warehouse.id
    await test_db.commit()

    # Customer 2 (never had contract)
    cust2 = models.Customer(
        id=uuid.uuid4(), organization_id=org.id, code=f"C2_{suffix.upper()}",
        name=f"Customer 2 {suffix}", customer_type=CustomerType.TRADER, phone="9876543211", status=CustomerStatus.ACTIVE,
    )
    test_db.add(cust2)
    await test_db.commit()

    with pytest.raises(HTTPException) as exc_b:
        await resolve_customer_tariff(
            test_db, org.id, cust2.id, today, TariffChargeType.STORAGE,
            requested_unit=CapacityUnit.BAGS, warehouse_id=warehouse.id,
        )
    assert exc_b.value.status_code == 422
    assert "permitted only under an active seasonal customer contract" in exc_b.value.detail


@pytest.mark.asyncio
async def test_cross_tenant_tariff_plan_reference_rejected(test_db: AsyncSession):
    """
    Security / Tenant Isolation: An assignment in Org A referencing a plan in Org B must be rejected.
    """
    suffix = uuid.uuid4().hex[:6]
    org_a, _, cust_a, _ = await setup_commercial_fixture(test_db, f"a_{suffix}")
    org_b, _, _, _ = await setup_commercial_fixture(test_db, f"b_{suffix}")
    today = date.today()

    plan_b = create_tariff_plan(test_db, org_b.id, f"P-B-{suffix}", "Plan Org B")
    create_rate_item(test_db, org_b.id, plan_b.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("50.0000"))

    # Malicious assignment in Org A pointing to Plan B in Org B
    assign = models.CustomerTariffAssignment(
        id=uuid.uuid4(), organization_id=org_a.id, customer_id=cust_a.id, tariff_plan_id=plan_b.id,
        effective_from=today - timedelta(days=10), is_active=True,
    )
    test_db.add(assign)
    await test_db.commit()

    with pytest.raises(HTTPException) as exc:
        await resolve_customer_tariff(
            test_db, org_a.id, cust_a.id, today, TariffChargeType.STORAGE,
            requested_unit=CapacityUnit.BAGS,
        )
    assert exc.value.status_code == 422
    assert "references inactive or non-existent tariff plan" in exc.value.detail


@pytest.mark.asyncio
async def test_rate_snapshot_json_roundtrip_serialization(test_db: AsyncSession):
    """
    Ensure to_rate_snapshot() produces a valid JSON-serializable dictionary that
    round-trips losslessly through json.dumps/loads and includes free_grace_days.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer, warehouse = await setup_commercial_fixture(test_db, suffix)
    today = date.today()

    plan = create_tariff_plan(test_db, org.id, f"P-SNAP-{suffix}", "Plan Snapshot")
    create_rate_item(
        test_db, org.id, plan.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("45.5000"),
        free_grace_units=Decimal("150.00"), sac_code="996721",
        tax_category=TaxCategory.TAXABLE, tax_rate=Decimal("18.00"),
    )

    contract = models.CustomerContract(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer.id, contract_number=f"CN-SNP-{suffix}",
        tariff_plan_id=plan.id, start_date=today - timedelta(days=30), status=ContractStatus.ACTIVE,
        free_grace_days=10,
    )
    test_db.add(contract)
    await test_db.commit()

    res = await resolve_customer_tariff(
        test_db, org.id, customer.id, today, TariffChargeType.STORAGE,
        requested_unit=CapacityUnit.BAGS,
    )
    snapshot = res.to_rate_snapshot()
    raw_json = json.dumps(snapshot)
    loaded = json.loads(raw_json)

    assert loaded["tariff_plan_code"] == f"P-SNAP-{suffix}"
    assert loaded["rate_amount"] == "45.5000"
    assert loaded["free_grace_days"] == 10
    assert loaded["free_grace_units"] == "150.00"
    assert loaded["tax_rate"] == "18.00"
    assert loaded["charge_type"] == "STORAGE"


@pytest.mark.asyncio
async def test_expired_agreement_guard_rejects_with_422_expired_customer_agreement(test_db: AsyncSession):
    """
    F-TR-02 (Option A):
    A customer who previously configured an agreement that has expired or deactivated
    must receive HTTP 422 with EXPIRED_CUSTOMER_AGREEMENT rather than silently falling
    back to organization default rack rates.
    In contrast, a customer with NO prior agreement can resolve the default plan.
    """
    suffix = uuid.uuid4().hex[:6]
    org, _, customer_exp, _ = await setup_commercial_fixture(test_db, f"exp_{suffix}")
    today = date.today()

    customer_new = models.Customer(
        id=uuid.uuid4(),
        organization_id=org.id,
        code=f"CNEW_{suffix.upper()}",
        name=f"Customer New {suffix}",
        customer_type=CustomerType.TRADER,
        phone="9876543212",
        status=CustomerStatus.ACTIVE,
    )
    test_db.add(customer_new)

    # Organization Default Plan
    default_plan = create_tariff_plan(test_db, org.id, f"P-DEF-{suffix}", "Org Default", is_default=True)
    create_rate_item(test_db, org.id, default_plan.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("25.0000"))

    # Specific Plan for expired contract
    custom_plan = create_tariff_plan(test_db, org.id, f"P-CST-{suffix}", "Custom Plan")
    create_rate_item(test_db, org.id, custom_plan.id, TariffChargeType.STORAGE, RateUnit.BAG, Decimal("20.0000"))

    # Customer Exp has an expired contract
    expired_contract = models.CustomerContract(
        id=uuid.uuid4(), organization_id=org.id, customer_id=customer_exp.id, contract_number=f"CN-EXP-{suffix}",
        tariff_plan_id=custom_plan.id, start_date=today - timedelta(days=60), end_date=today - timedelta(days=1),
        status=ContractStatus.ACTIVE,
    )
    test_db.add(expired_contract)
    await test_db.commit()

    # 1. Expired agreement customer MUST be halted with EXPIRED_CUSTOMER_AGREEMENT
    with pytest.raises(HTTPException) as exc:
        await resolve_customer_tariff(
            test_db, org.id, customer_exp.id, today, TariffChargeType.STORAGE,
            requested_unit=CapacityUnit.BAGS,
        )
    assert exc.value.status_code == 422
    assert "EXPIRED_CUSTOMER_AGREEMENT" in exc.value.detail

    # 2. Brand new customer who has never had a contract can use the default plan
    res_new = await resolve_customer_tariff(
        test_db, org.id, customer_new.id, today, TariffChargeType.STORAGE,
        requested_unit=CapacityUnit.BAGS,
    )
    assert res_new.tariff_plan_id == default_plan.id
    assert res_new.rate_amount == Decimal("25.0000")
    assert res_new.resolution_tier == "ORG_DEFAULT_PLAN"


