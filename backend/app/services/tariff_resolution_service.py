import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional, Union
from fastapi import HTTPException, status
from sqlalchemy import select, and_, or_, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.commercial import (
    CustomerContract,
    CustomerTariffAssignment,
    TariffPlan,
    TariffRateItem,
)
from app.models.customer import Customer
from app.models.enums import (
    BillingFrequency,
    CapacityUnit,
    ContractStatus,
    RateUnit,
    TariffChargeType,
    TaxCategory,
)


CAPACITY_TO_RATE_UNIT: Dict[CapacityUnit, RateUnit] = {
    CapacityUnit.BAGS: RateUnit.BAG,
    CapacityUnit.CRATES: RateUnit.CRATE,
    CapacityUnit.KG: RateUnit.KG,
    CapacityUnit.QUINTAL: RateUnit.QUINTAL,
    CapacityUnit.TONNE: RateUnit.TONNE,
}

STRING_UNIT_ALIASES: Dict[str, RateUnit] = {
    "BAGS": RateUnit.BAG,
    "BAG": RateUnit.BAG,
    "CRATES": RateUnit.CRATE,
    "CRATE": RateUnit.CRATE,
    "KGS": RateUnit.KG,
    "KG": RateUnit.KG,
    "QUINTALS": RateUnit.QUINTAL,
    "QUINTAL": RateUnit.QUINTAL,
    "TONNES": RateUnit.TONNE,
    "TONNE": RateUnit.TONNE,
    "TONS": RateUnit.TONNE,
    "TON": RateUnit.TONNE,
    "DAYS": RateUnit.DAY,
    "DAY": RateUnit.DAY,
    "MONTHS": RateUnit.MONTH,
    "MONTH": RateUnit.MONTH,
    "SEASONS": RateUnit.SEASON,
    "SEASON": RateUnit.SEASON,
    "VEHICLES": RateUnit.VEHICLE,
    "VEHICLE": RateUnit.VEHICLE,
    "SLOTS": RateUnit.SLOT,
    "SLOT": RateUnit.SLOT,
    "FIXED": RateUnit.FIXED,
    "OPERATION": RateUnit.FIXED,
    "FIXED_PER_OPERATION": RateUnit.FIXED,
}


def normalize_to_rate_unit(unit: Union[CapacityUnit, RateUnit, str]) -> RateUnit:
    """
    Safely map an operational CapacityUnit, RateUnit, or recognized string token
    to the canonical RateUnit enum.
    """
    if isinstance(unit, RateUnit):
        return unit
    if isinstance(unit, CapacityUnit):
        return CAPACITY_TO_RATE_UNIT[unit]
    if isinstance(unit, str):
        clean = unit.strip().upper()
        if clean in STRING_UNIT_ALIASES:
            return STRING_UNIT_ALIASES[clean]
        try:
            return RateUnit(clean)
        except ValueError:
            pass
        try:
            cap = CapacityUnit(clean)
            return CAPACITY_TO_RATE_UNIT[cap]
        except ValueError:
            pass
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unrecognized or unsupported rate unit '{unit}'."
        )
    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail=f"Invalid rate unit type: {type(unit).__name__}."
    )


@dataclass(frozen=True)
class ResolvedTariffRate:
    """
    Immutable structured result of tariff resolution.
    Captures complete pricing parameters, statutory tax values, and resolution provenance.
    """
    tariff_plan_id: uuid.UUID
    tariff_plan_code: str
    tariff_plan_name: str
    tariff_rate_item_id: uuid.UUID

    resolution_tier: str  # CUSTOMER_TARIFF_ASSIGNMENT, CUSTOMER_CONTRACT, WAREHOUSE_COMMODITY_PLAN, WAREHOUSE_PLAN, COMMODITY_PLAN, ORG_DEFAULT_PLAN
    assignment_id: Optional[uuid.UUID]
    contract_id: Optional[uuid.UUID]

    charge_type: TariffChargeType
    commodity: Optional[str]
    rate_unit: RateUnit
    rate_amount: Decimal
    currency: str
    rate_basis: BillingFrequency

    min_charge_amount: Optional[Decimal]
    min_billable_units: Optional[Decimal]
    free_grace_units: Optional[Decimal]
    free_grace_days: Optional[int] = None

    sac_code: Optional[str] = None
    tax_category: TaxCategory = TaxCategory.PENDING_CLASSIFICATION
    tax_rate: Optional[Decimal] = None
    tax_evidence_reference: Optional[str] = None

    effective_from: date = date.today()
    effective_to: Optional[date] = None

    def to_rate_snapshot(self) -> Dict[str, Any]:
        """Convert to JSON-serializable dictionary for BillingChargeLine.rate_snapshot."""
        return {
            "tariff_plan_id": str(self.tariff_plan_id),
            "tariff_plan_code": self.tariff_plan_code,
            "tariff_plan_name": self.tariff_plan_name,
            "tariff_rate_item_id": str(self.tariff_rate_item_id),
            "resolution_tier": self.resolution_tier,
            "assignment_id": str(self.assignment_id) if self.assignment_id else None,
            "contract_id": str(self.contract_id) if self.contract_id else None,
            "charge_type": self.charge_type.value,
            "commodity": self.commodity,
            "rate_unit": self.rate_unit.value,
            "rate_amount": str(self.rate_amount),
            "currency": self.currency,
            "rate_basis": self.rate_basis.value,
            "min_charge_amount": str(self.min_charge_amount) if self.min_charge_amount is not None else None,
            "min_billable_units": str(self.min_billable_units) if self.min_billable_units is not None else None,
            "free_grace_units": str(self.free_grace_units) if self.free_grace_units is not None else None,
            "free_grace_days": self.free_grace_days,
            "sac_code": self.sac_code,
            "tax_category": self.tax_category.value,
            "tax_rate": str(self.tax_rate) if self.tax_rate is not None else None,
            "tax_evidence_reference": self.tax_evidence_reference,
            "effective_from": self.effective_from.isoformat(),
            "effective_to": self.effective_to.isoformat() if self.effective_to else None,
        }


async def resolve_customer_tariff(
    db: AsyncSession,
    org_id: uuid.UUID,
    customer_id: uuid.UUID,
    service_date: date,
    charge_type: TariffChargeType,
    requested_unit: Optional[Union[CapacityUnit, RateUnit, str]] = None,
    warehouse_id: Optional[uuid.UUID] = None,
    commodity: Optional[str] = None,
    contract_id: Optional[uuid.UUID] = None,
) -> ResolvedTariffRate:
    """
    Resolve the governing TariffRateItem for a customer service following a strict,
    deterministic 6-level precedence hierarchy:
      1. CustomerTariffAssignment (active, date valid, customer/warehouse/commodity scoped)
      2. CustomerContract (active, date valid, customer/warehouse/commodity scoped)
      3. Warehouse + Commodity TariffPlan (active, date valid, non-default)
      4. Warehouse TariffPlan (active, date valid, non-default, generic commodity)
      5. Commodity TariffPlan (active, date valid, non-default, generic warehouse)
      6. Organization Default TariffPlan (active, date valid, is_default=True)

    Strict Non-Negotiable Rules:
    - Zero arbitrary selection: if multiple candidates match at the same precedence tier or specificity,
      raises HTTP 409 Conflict.
    - No fallback leakage: if an applicable assignment, contract, or warehouse/commodity plan is matched,
      the resolved plan MUST contain an active, date-valid, unit-compatible rate item for the requested
      charge type; otherwise raises HTTP 422 (never silently falling back to a lower tier).
    - Preserves exact configured tax values (tax_category, tax_rate, sac_code) without automatic assumptions.
    - Rate unit matching enforces compatibility and prohibits FIXED units for STORAGE charges.
    """
    # 0. Validate Customer existence within Organization (Tenant Isolation)
    stmt_cust = select(Customer.id).where(
        Customer.organization_id == org_id,
        Customer.id == customer_id,
    )
    if not (await db.execute(stmt_cust)).scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Customer {customer_id} not found in this organization."
        )

    resolved_plan: Optional[TariffPlan] = None
    resolution_tier: Optional[str] = None
    resolved_assignment_id: Optional[uuid.UUID] = None
    resolved_contract_id: Optional[uuid.UUID] = None
    resolved_free_grace_days: Optional[int] = None

    # =========================================================================
    # Level 1: CustomerTariffAssignment
    # =========================================================================
    stmt_assign = (
        select(CustomerTariffAssignment)
        .where(
            CustomerTariffAssignment.organization_id == org_id,
            CustomerTariffAssignment.customer_id == customer_id,
            CustomerTariffAssignment.is_active.is_(True),
            CustomerTariffAssignment.effective_from <= service_date,
            or_(
                CustomerTariffAssignment.effective_to.is_(None),
                CustomerTariffAssignment.effective_to >= service_date,
            ),
        )
    )
    if warehouse_id is not None:
        stmt_assign = stmt_assign.where(
            or_(
                CustomerTariffAssignment.warehouse_id == warehouse_id,
                CustomerTariffAssignment.warehouse_id.is_(None),
            )
        )
    else:
        stmt_assign = stmt_assign.where(CustomerTariffAssignment.warehouse_id.is_(None))

    if commodity:
        norm_comm = commodity.strip().lower()
        stmt_assign = stmt_assign.where(
            or_(
                func.lower(CustomerTariffAssignment.commodity) == norm_comm,
                CustomerTariffAssignment.commodity.is_(None),
            )
        )
    else:
        stmt_assign = stmt_assign.where(CustomerTariffAssignment.commodity.is_(None))

    if contract_id is not None:
        stmt_assign = stmt_assign.where(
            or_(
                CustomerTariffAssignment.contract_id == contract_id,
                CustomerTariffAssignment.contract_id.is_(None),
            )
        )

    assignments = list((await db.execute(stmt_assign)).scalars().all())

    if assignments:
        # Categorize by specificity:
        # Tier A: warehouse_id is not None and commodity is not None
        # Tier B: warehouse_id is not None and commodity is None
        # Tier C: warehouse_id is None and commodity is not None
        # Tier D: warehouse_id is None and commodity is None
        bucket_a = [a for a in assignments if a.warehouse_id is not None and a.commodity is not None]
        bucket_b = [a for a in assignments if a.warehouse_id is not None and a.commodity is None]
        bucket_c = [a for a in assignments if a.warehouse_id is None and a.commodity is not None]
        bucket_d = [a for a in assignments if a.warehouse_id is None and a.commodity is None]

        selected_bucket: List[CustomerTariffAssignment] = []
        spec_label = ""
        if bucket_a:
            selected_bucket, spec_label = bucket_a, "warehouse+commodity"
        elif bucket_b:
            selected_bucket, spec_label = bucket_b, "warehouse-specific"
        elif bucket_c:
            selected_bucket, spec_label = bucket_c, "commodity-specific"
        elif bucket_d:
            selected_bucket, spec_label = bucket_d, "customer-generic"

        if len(selected_bucket) > 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Ambiguous tariff assignments: multiple active assignments ({len(selected_bucket)}) "
                    f"found for customer {customer_id} on {service_date} at specificity '{spec_label}'."
                ),
            )

        selected_assign = selected_bucket[0]
        # Fetch governing tariff plan
        stmt_plan = select(TariffPlan).where(
            TariffPlan.organization_id == org_id,
            TariffPlan.id == selected_assign.tariff_plan_id,
        )
        plan = (await db.execute(stmt_plan)).scalar_one_or_none()
        if not plan or not plan.is_active:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Customer tariff assignment references inactive or non-existent tariff plan '{selected_assign.tariff_plan_id}'.",
            )
        if service_date < plan.effective_from or (plan.effective_to and service_date > plan.effective_to):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"Customer tariff assignment references tariff plan '{plan.code}' which is not effective on {service_date} "
                    f"({plan.effective_from} to {plan.effective_to or 'ongoing'})."
                ),
            )

        resolved_plan = plan
        resolution_tier = "CUSTOMER_TARIFF_ASSIGNMENT"
        resolved_assignment_id = selected_assign.id
        resolved_contract_id = selected_assign.contract_id

        # Validate linked CustomerContract if assignment references one (F-TR-01)
        if selected_assign.contract_id is not None:
            stmt_linked_c = select(CustomerContract).where(
                CustomerContract.organization_id == org_id,
                CustomerContract.id == selected_assign.contract_id,
            )
            linked_contract = (await db.execute(stmt_linked_c)).scalar_one_or_none()
            if not linked_contract:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"Customer tariff assignment references non-existent contract '{selected_assign.contract_id}'.",
                )
            if linked_contract.status != ContractStatus.ACTIVE:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        f"Customer tariff assignment references contract '{linked_contract.contract_number}' "
                        f"which is not active (status: {linked_contract.status.value})."
                    ),
                )
            if service_date < linked_contract.start_date or (
                linked_contract.end_date and service_date > linked_contract.end_date
            ):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        f"Customer tariff assignment references contract '{linked_contract.contract_number}' "
                        f"which is not effective on {service_date} ({linked_contract.start_date} to {linked_contract.end_date or 'ongoing'})."
                    ),
                )
            resolved_free_grace_days = linked_contract.free_grace_days

    # =========================================================================
    # Level 2: CustomerContract
    # =========================================================================
    if resolved_plan is None:
        stmt_contract = (
            select(CustomerContract)
            .where(
                CustomerContract.organization_id == org_id,
                CustomerContract.customer_id == customer_id,
                CustomerContract.status == ContractStatus.ACTIVE,
                CustomerContract.start_date <= service_date,
                or_(
                    CustomerContract.end_date.is_(None),
                    CustomerContract.end_date >= service_date,
                ),
            )
        )
        if warehouse_id is not None:
            stmt_contract = stmt_contract.where(
                or_(
                    CustomerContract.warehouse_id == warehouse_id,
                    CustomerContract.warehouse_id.is_(None),
                )
            )
        else:
            stmt_contract = stmt_contract.where(CustomerContract.warehouse_id.is_(None))

        if commodity:
            norm_comm = commodity.strip().lower()
            stmt_contract = stmt_contract.where(
                or_(
                    func.lower(CustomerContract.commodity) == norm_comm,
                    CustomerContract.commodity.is_(None),
                )
            )
        else:
            stmt_contract = stmt_contract.where(CustomerContract.commodity.is_(None))

        if contract_id is not None:
            stmt_contract = stmt_contract.where(CustomerContract.id == contract_id)

        contracts = list((await db.execute(stmt_contract)).scalars().all())

        if contracts:
            c_bucket_a = [c for c in contracts if c.warehouse_id is not None and c.commodity is not None]
            c_bucket_b = [c for c in contracts if c.warehouse_id is not None and c.commodity is None]
            c_bucket_c = [c for c in contracts if c.warehouse_id is None and c.commodity is not None]
            c_bucket_d = [c for c in contracts if c.warehouse_id is None and c.commodity is None]

            c_selected: List[CustomerContract] = []
            c_label = ""
            if c_bucket_a:
                c_selected, c_label = c_bucket_a, "warehouse+commodity"
            elif c_bucket_b:
                c_selected, c_label = c_bucket_b, "warehouse-specific"
            elif c_bucket_c:
                c_selected, c_label = c_bucket_c, "commodity-specific"
            elif c_bucket_d:
                c_selected, c_label = c_bucket_d, "customer-generic"

            if len(c_selected) > 1:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"Ambiguous customer contracts: multiple active contracts ({len(c_selected)}) "
                        f"found for customer {customer_id} on {service_date} at specificity '{c_label}'."
                    ),
                )

            selected_contract = c_selected[0]
            stmt_c_plan = select(TariffPlan).where(
                TariffPlan.organization_id == org_id,
                TariffPlan.id == selected_contract.tariff_plan_id,
            )
            c_plan = (await db.execute(stmt_c_plan)).scalar_one_or_none()
            if not c_plan or not c_plan.is_active:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"Active customer contract '{selected_contract.contract_number}' references inactive or non-existent tariff plan '{selected_contract.tariff_plan_id}'.",
                )
            if service_date < c_plan.effective_from or (c_plan.effective_to and service_date > c_plan.effective_to):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        f"Active customer contract '{selected_contract.contract_number}' references tariff plan '{c_plan.code}' "
                        f"which is not effective on {service_date} ({c_plan.effective_from} to {c_plan.effective_to or 'ongoing'})."
                    ),
                )

            resolved_plan = c_plan
            resolution_tier = "CUSTOMER_CONTRACT"
            resolved_assignment_id = None
            resolved_contract_id = selected_contract.id
            resolved_free_grace_days = selected_contract.free_grace_days

    # =========================================================================
    # Option A: Expired Agreement Guard (F-TR-02)
    # If customer had a dedicated agreement (assignment or contract) for this scope
    # that is inactive, terminated, or expired, reject with HTTP 422 (EXPIRED_CUSTOMER_AGREEMENT).
    # Customers who have NEVER had a dedicated agreement may proceed to default tariffs.
    # =========================================================================
    if resolved_plan is None:
        stmt_prior_assign = select(CustomerTariffAssignment.id).where(
            CustomerTariffAssignment.organization_id == org_id,
            CustomerTariffAssignment.customer_id == customer_id,
        )
        if warehouse_id is not None:
            stmt_prior_assign = stmt_prior_assign.where(
                or_(
                    CustomerTariffAssignment.warehouse_id == warehouse_id,
                    CustomerTariffAssignment.warehouse_id.is_(None),
                )
            )
        if commodity:
            stmt_prior_assign = stmt_prior_assign.where(
                or_(
                    func.lower(CustomerTariffAssignment.commodity) == commodity.strip().lower(),
                    CustomerTariffAssignment.commodity.is_(None),
                )
            )
        if contract_id is not None:
            stmt_prior_assign = stmt_prior_assign.where(
                or_(
                    CustomerTariffAssignment.contract_id == contract_id,
                    CustomerTariffAssignment.contract_id.is_(None),
                )
            )
        prior_assign_id = (await db.execute(stmt_prior_assign)).scalars().first()

        stmt_prior_contract = select(CustomerContract.id).where(
            CustomerContract.organization_id == org_id,
            CustomerContract.customer_id == customer_id,
        )
        if warehouse_id is not None:
            stmt_prior_contract = stmt_prior_contract.where(
                or_(
                    CustomerContract.warehouse_id == warehouse_id,
                    CustomerContract.warehouse_id.is_(None),
                )
            )
        if commodity:
            stmt_prior_contract = stmt_prior_contract.where(
                or_(
                    func.lower(CustomerContract.commodity) == commodity.strip().lower(),
                    CustomerContract.commodity.is_(None),
                )
            )
        if contract_id is not None:
            stmt_prior_contract = stmt_prior_contract.where(CustomerContract.id == contract_id)

        prior_contract_id = (await db.execute(stmt_prior_contract)).scalars().first()

        if prior_assign_id is not None or prior_contract_id is not None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"EXPIRED_CUSTOMER_AGREEMENT: Customer {customer_id} has a previously configured agreement "
                    f"(contract or assignment) matching this scope, but no active agreement is effective on {service_date}. "
                    f"Commercial terms must be renewed before billing can proceed."
                ),
            )

    # =========================================================================
    # Level 3: Warehouse + Commodity TariffPlan
    # =========================================================================
    if resolved_plan is None and warehouse_id is not None and commodity:
        stmt_wh_comm = (
            select(TariffPlan)
            .where(
                TariffPlan.organization_id == org_id,
                TariffPlan.warehouse_id == warehouse_id,
                func.lower(TariffPlan.commodity) == commodity.strip().lower(),
                TariffPlan.is_default.is_(False),
                TariffPlan.is_active.is_(True),
                TariffPlan.effective_from <= service_date,
                or_(
                    TariffPlan.effective_to.is_(None),
                    TariffPlan.effective_to >= service_date,
                ),
            )
        )
        wh_comm_plans = list((await db.execute(stmt_wh_comm)).scalars().all())
        if len(wh_comm_plans) > 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Ambiguous tariff plans: multiple active warehouse+commodity plans ({len(wh_comm_plans)}) found for warehouse {warehouse_id} and commodity '{commodity}'.",
            )
        if len(wh_comm_plans) == 1:
            resolved_plan = wh_comm_plans[0]
            resolution_tier = "WAREHOUSE_COMMODITY_PLAN"

    # =========================================================================
    # Level 4: Warehouse TariffPlan (commodity IS NULL)
    # =========================================================================
    if resolved_plan is None and warehouse_id is not None:
        stmt_wh = (
            select(TariffPlan)
            .where(
                TariffPlan.organization_id == org_id,
                TariffPlan.warehouse_id == warehouse_id,
                TariffPlan.commodity.is_(None),
                TariffPlan.is_default.is_(False),
                TariffPlan.is_active.is_(True),
                TariffPlan.effective_from <= service_date,
                or_(
                    TariffPlan.effective_to.is_(None),
                    TariffPlan.effective_to >= service_date,
                ),
            )
        )
        wh_plans = list((await db.execute(stmt_wh)).scalars().all())
        if len(wh_plans) > 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Ambiguous tariff plans: multiple active warehouse plans ({len(wh_plans)}) found for warehouse {warehouse_id}.",
            )
        if len(wh_plans) == 1:
            resolved_plan = wh_plans[0]
            resolution_tier = "WAREHOUSE_PLAN"

    # =========================================================================
    # Level 5: Commodity TariffPlan (warehouse IS NULL)
    # =========================================================================
    if resolved_plan is None and commodity:
        stmt_comm = (
            select(TariffPlan)
            .where(
                TariffPlan.organization_id == org_id,
                TariffPlan.warehouse_id.is_(None),
                func.lower(TariffPlan.commodity) == commodity.strip().lower(),
                TariffPlan.is_default.is_(False),
                TariffPlan.is_active.is_(True),
                TariffPlan.effective_from <= service_date,
                or_(
                    TariffPlan.effective_to.is_(None),
                    TariffPlan.effective_to >= service_date,
                ),
            )
        )
        comm_plans = list((await db.execute(stmt_comm)).scalars().all())
        if len(comm_plans) > 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Ambiguous tariff plans: multiple active commodity plans ({len(comm_plans)}) found for commodity '{commodity}'.",
            )
        if len(comm_plans) == 1:
            resolved_plan = comm_plans[0]
            resolution_tier = "COMMODITY_PLAN"

    # =========================================================================
    # Level 6: Organization Default TariffPlan
    # =========================================================================
    if resolved_plan is None:
        stmt_def = (
            select(TariffPlan)
            .where(
                TariffPlan.organization_id == org_id,
                TariffPlan.is_default.is_(True),
                TariffPlan.is_active.is_(True),
                TariffPlan.effective_from <= service_date,
                or_(
                    TariffPlan.effective_to.is_(None),
                    TariffPlan.effective_to >= service_date,
                ),
            )
        )
        def_plans = list((await db.execute(stmt_def)).scalars().all())
        if len(def_plans) > 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Ambiguous default tariff plans: multiple active organization default plans ({len(def_plans)}) found.",
            )
        if len(def_plans) == 1:
            resolved_plan = def_plans[0]
            resolution_tier = "ORG_DEFAULT_PLAN"
        else:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"No applicable tariff plan found for customer {customer_id} on {service_date}: "
                    f"no active customer assignment, contract, warehouse/commodity plan, or organization default plan exists."
                ),
            )

    # =========================================================================
    # Rate Item Filtering & Anti-Leakage Enforcement
    # =========================================================================
    stmt_rates = (
        select(TariffRateItem)
        .where(
            TariffRateItem.organization_id == org_id,
            TariffRateItem.tariff_plan_id == resolved_plan.id,
            TariffRateItem.charge_type == charge_type,
            TariffRateItem.is_active.is_(True),
            TariffRateItem.effective_from <= service_date,
            or_(
                TariffRateItem.effective_to.is_(None),
                TariffRateItem.effective_to >= service_date,
            ),
        )
    )
    all_rates = list((await db.execute(stmt_rates)).scalars().all())

    # Anti-leakage: if plan was chosen, it must have a rate for this charge type. Do not fall back!
    if not all_rates:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"Governing tariff plan '{resolved_plan.name}' [{resolved_plan.code}] (tier: {resolution_tier}) "
                f"does not define an active rate for charge type '{charge_type.value}' on {service_date}."
            ),
        )

    # Unit Compatibility Filtering
    candidate_rates: List[TariffRateItem] = all_rates
    if requested_unit is not None:
        target_rate_unit = normalize_to_rate_unit(requested_unit)
        compatible_units = [target_rate_unit]

        # For non-storage operational charges, FIXED is also a permitted rate unit
        if charge_type != TariffChargeType.STORAGE:
            compatible_units.append(RateUnit.FIXED)

        unit_filtered = [r for r in candidate_rates if r.rate_unit in compatible_units]
        if not unit_filtered:
            available_units = ", ".join(sorted(list({r.rate_unit.value for r in candidate_rates})))
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"Governing tariff plan '{resolved_plan.name}' [{resolved_plan.code}] defines rate(s) for '{charge_type.value}', "
                    f"but none are compatible with requested unit '{target_rate_unit.value}' (available units: {available_units})."
                ),
            )
        candidate_rates = unit_filtered

    # Commodity Specificity Filtering on Rate Items
    if commodity:
        norm_comm = commodity.strip().lower()
        comm_specific = [
            r for r in candidate_rates
            if r.commodity and r.commodity.strip().lower() == norm_comm
        ]
        if comm_specific:
            candidate_rates = comm_specific
        else:
            generic_rates = [r for r in candidate_rates if not r.commodity]
            if generic_rates:
                candidate_rates = generic_rates
            else:
                available_comms = ", ".join(sorted(list({r.commodity for r in candidate_rates if r.commodity})))
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        f"Governing tariff plan '{resolved_plan.name}' [{resolved_plan.code}] defines rate(s) for '{charge_type.value}', "
                        f"but none match requested commodity '{commodity}' or generic produce (available commodities: {available_comms})."
                    ),
                )
    else:
        # Caller requested no specific commodity: prefer generic items
        generic_rates = [r for r in candidate_rates if not r.commodity]
        if generic_rates:
            candidate_rates = generic_rates

    # Ambiguity check: exactly 1 rate item must remain
    if len(candidate_rates) > 1:
        rate_summaries = ", ".join(
            f"[{r.id}: {r.rate_amount} {r.currency}/{r.rate_unit.value} ({r.rate_basis.value})]"
            for r in candidate_rates
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Ambiguous tariff configuration: multiple compatible rate items ({rate_summaries}) "
                f"found on plan '{resolved_plan.name}' for charge type '{charge_type.value}'."
            ),
        )

    selected_rate = candidate_rates[0]

    # Contract Billing Frequency & Symmetric Seasonal Basis Validation (F-TR-03)
    contract_freq: Optional[BillingFrequency] = None
    if resolved_contract_id is not None:
        stmt_c_meta = select(CustomerContract.billing_frequency).where(
            CustomerContract.id == resolved_contract_id,
            CustomerContract.organization_id == org_id,
        )
        contract_freq = (await db.execute(stmt_c_meta)).scalar_one_or_none()

    if charge_type == TariffChargeType.STORAGE:
        if selected_rate.rate_basis == BillingFrequency.SEASONAL:
            if resolved_contract_id is None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        f"Resolved tariff rate item '{selected_rate.id}' has rate_basis 'SEASONAL' for storage, "
                        f"which is permitted only under an active seasonal customer contract, but no contract was resolved."
                    ),
                )
            if contract_freq != BillingFrequency.SEASONAL:
                freq_val = contract_freq.value if hasattr(contract_freq, "value") else str(contract_freq)
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        f"Resolved tariff rate item '{selected_rate.id}' has rate_basis 'SEASONAL' for storage, "
                        f"but customer contract '{resolved_contract_id}' has billing frequency '{freq_val}'. "
                        f"Seasonal rate items require an active seasonal contract."
                    ),
                )
        elif contract_freq == BillingFrequency.SEASONAL:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"Contract requires SEASONAL billing frequency for storage, but resolved tariff rate item "
                    f"'{selected_rate.id}' has rate_basis '{selected_rate.rate_basis.value}'."
                ),
            )

    return ResolvedTariffRate(
        tariff_plan_id=resolved_plan.id,
        tariff_plan_code=resolved_plan.code,
        tariff_plan_name=resolved_plan.name,
        tariff_rate_item_id=selected_rate.id,
        resolution_tier=resolution_tier,
        assignment_id=resolved_assignment_id,
        contract_id=resolved_contract_id,
        charge_type=selected_rate.charge_type,
        commodity=selected_rate.commodity,
        rate_unit=selected_rate.rate_unit,
        rate_amount=selected_rate.rate_amount,
        currency=selected_rate.currency,
        rate_basis=selected_rate.rate_basis,
        min_charge_amount=selected_rate.min_charge_amount,
        min_billable_units=selected_rate.min_billable_units,
        free_grace_units=selected_rate.free_grace_units,
        free_grace_days=resolved_free_grace_days,
        sac_code=selected_rate.sac_code,
        tax_category=selected_rate.tax_category,
        tax_rate=selected_rate.tax_rate,
        tax_evidence_reference=selected_rate.tax_evidence_reference,
        effective_from=selected_rate.effective_from,
        effective_to=selected_rate.effective_to,
    )

