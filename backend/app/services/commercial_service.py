import uuid
from datetime import date, datetime, timezone
from typing import List, Optional, Tuple
from fastapi import HTTPException, status
from sqlalchemy import func, select, or_, and_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.organization import Organization, User
from app.models.customer import Customer
from app.models.warehouse import Warehouse
from app.models.enums import UserRole, ContractStatus
from app.models.commercial import (
    TariffPlan,
    TariffRateItem,
    CustomerContract,
    CustomerTariffAssignment,
)
from app.schemas.commercial import (
    OrganizationBillingProfileUpdate,
    CustomerBillingProfileUpdate,
    TariffPlanCreate,
    TariffPlanUpdate,
    TariffRateItemCreate,
    TariffRateItemUpdate,
    CustomerContractCreate,
    CustomerContractUpdate,
    CustomerTariffAssignmentCreate,
    CustomerTariffAssignmentUpdate,
)
from app.utils.tax import derive_and_validate_tax_profile, TaxValidationError

VALID_CONTRACT_TRANSITIONS = {
    ContractStatus.DRAFT: {ContractStatus.DRAFT, ContractStatus.ACTIVE},
    ContractStatus.ACTIVE: {ContractStatus.ACTIVE, ContractStatus.EXPIRED, ContractStatus.TERMINATED},
    ContractStatus.EXPIRED: set(),
    ContractStatus.TERMINATED: set(),
}

PROTECTED_RATE_FIELDS = {
    "rate_amount",
    "rate_unit",
    "rate_basis",
    "min_charge_amount",
    "min_billable_units",
    "free_grace_units",
    "sac_code",
    "tax_category",
    "tax_rate",
    "effective_from",
    "effective_to",
    "charge_type",
    "commodity",
    "currency",
}

PROTECTED_CONTRACT_FIELDS = {
    "customer_id",
    "tariff_plan_id",
    "warehouse_id",
    "commodity",
    "start_date",
    "billing_frequency",
    "pro_rata_basis",
    "credit_period_days",
    "min_storage_days",
    "free_grace_days",
    "take_or_pay_minimum_quantity",
    "take_or_pay_unit",
}


# ============================================================================
# Organization Billing Profile Service
# ============================================================================

async def get_organization_billing_profile(
    db: AsyncSession,
    org_id: uuid.UUID,
) -> Organization:
    """Fetch organization commercial and statutory tax profile."""
    stmt = select(Organization).where(Organization.id == org_id)
    org = (await db.execute(stmt)).scalar_one_or_none()
    if not org:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization not found.",
        )
    return org


async def update_organization_billing_profile(
    db: AsyncSession,
    org_id: uuid.UUID,
    data: OrganizationBillingProfileUpdate,
) -> Organization:
    """Update organization commercial and statutory tax profile (OWNER only)."""
    org = await get_organization_billing_profile(db, org_id)

    update_dict = data.model_dump(exclude_unset=True)

    # M-1: Merge existing tax fields with incoming PATCH values to validate complete tax profile
    tax_fields_touched = {"gstin", "pan", "state_code"}.intersection(update_dict.keys())
    if tax_fields_touched:
        merged_gstin = update_dict["gstin"] if "gstin" in update_dict else org.gstin
        merged_pan = update_dict["pan"] if "pan" in update_dict else org.pan
        merged_state = update_dict["state_code"] if "state_code" in update_dict else org.state_code

        try:
            norm_gstin, norm_pan, norm_state = derive_and_validate_tax_profile(
                merged_gstin, merged_pan, merged_state
            )
        except TaxValidationError as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(e),
            )

        # Apply normalized and derived tax fields
        if "gstin" in update_dict:
            update_dict["gstin"] = norm_gstin
            update_dict["pan"] = norm_pan
            update_dict["state_code"] = norm_state
        else:
            if "pan" in update_dict:
                update_dict["pan"] = norm_pan
            if "state_code" in update_dict:
                update_dict["state_code"] = norm_state

    for field, value in update_dict.items():
        setattr(org, field, value)

    await db.commit()
    await db.refresh(org)
    return org


# ============================================================================
# Customer Billing Profile Service
# ============================================================================

async def get_customer_billing_profile(
    db: AsyncSession,
    org_id: uuid.UUID,
    customer_id: uuid.UUID,
    current_user: User,
) -> Customer:
    """
    Fetch customer commercial billing profile.
    CUSTOMER role is strictly sandboxed to their own linked customer account.
    """
    if current_user.role == UserRole.CUSTOMER and current_user.customer_id != customer_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Customers are not permitted to access other customer billing profiles.",
        )

    stmt = select(Customer).where(
        Customer.organization_id == org_id,
        Customer.id == customer_id,
    )
    cust = (await db.execute(stmt)).scalar_one_or_none()
    if not cust:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Customer not found in this organization.",
        )
    return cust


async def update_customer_billing_profile(
    db: AsyncSession,
    org_id: uuid.UUID,
    customer_id: uuid.UUID,
    data: CustomerBillingProfileUpdate,
    current_user: User,
) -> Customer:
    """
    Update customer commercial billing profile.
    CUSTOMER and STAFF roles cannot modify commercial profiles (OWNER & WAREHOUSE_MANAGER only).
    """
    if current_user.role in (UserRole.CUSTOMER, UserRole.STAFF):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to modify customer commercial billing profiles.",
        )

    cust = await get_customer_billing_profile(db, org_id, customer_id, current_user)

    update_dict = data.model_dump(exclude_unset=True)

    # M-1: Merge existing tax fields with incoming PATCH values to validate complete tax profile
    tax_fields_touched = {"gstin", "pan", "state_code"}.intersection(update_dict.keys())
    if tax_fields_touched:
        merged_gstin = update_dict["gstin"] if "gstin" in update_dict else cust.gstin
        merged_pan = update_dict["pan"] if "pan" in update_dict else cust.pan
        merged_state = update_dict["state_code"] if "state_code" in update_dict else cust.state_code

        try:
            norm_gstin, norm_pan, norm_state = derive_and_validate_tax_profile(
                merged_gstin, merged_pan, merged_state
            )
        except TaxValidationError as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(e),
            )

        if "gstin" in update_dict:
            update_dict["gstin"] = norm_gstin
            update_dict["pan"] = norm_pan
            update_dict["state_code"] = norm_state
        else:
            if "pan" in update_dict:
                update_dict["pan"] = norm_pan
            if "state_code" in update_dict:
                update_dict["state_code"] = norm_state

    for field, value in update_dict.items():
        setattr(cust, field, value)

    await db.commit()
    await db.refresh(cust)
    return cust


# ============================================================================
# Tariff Plans & Rate Items Service
# ============================================================================

async def create_tariff_plan(
    db: AsyncSession,
    org_id: uuid.UUID,
    data: TariffPlanCreate,
    user_id: uuid.UUID,
) -> TariffPlan:
    """Create a new commercial tariff plan with optional nested rate items."""
    # Check code uniqueness within org
    stmt_code = select(TariffPlan.id).where(
        TariffPlan.organization_id == org_id,
        TariffPlan.code == data.code,
    )
    if (await db.execute(stmt_code)).scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Tariff plan with code '{data.code}' already exists in this organization.",
        )

    # Validate warehouse if supplied
    if data.warehouse_id:
        stmt_wh = select(Warehouse.id).where(
            Warehouse.organization_id == org_id,
            Warehouse.id == data.warehouse_id,
        )
        if not (await db.execute(stmt_wh)).scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Warehouse {data.warehouse_id} not found in this organization.",
            )

    plan = TariffPlan(
        id=uuid.uuid4(),
        organization_id=org_id,
        name=data.name,
        code=data.code,
        description=data.description,
        commodity=data.commodity,
        warehouse_id=data.warehouse_id,
        is_default=data.is_default,
        is_active=data.is_active,
        effective_from=data.effective_from,
        effective_to=data.effective_to,
        version=data.version,
        created_by_user_id=user_id,
    )
    db.add(plan)
    await db.flush()

    # Nested rate items
    if data.rate_items:
        for item_data in data.rate_items:
            rate_item = TariffRateItem(
                id=uuid.uuid4(),
                organization_id=org_id,
                tariff_plan_id=plan.id,
                charge_type=item_data.charge_type,
                commodity=item_data.commodity,
                rate_unit=item_data.rate_unit,
                rate_amount=item_data.rate_amount,
                currency=item_data.currency,
                rate_basis=item_data.rate_basis,
                min_charge_amount=item_data.min_charge_amount,
                min_billable_units=item_data.min_billable_units,
                free_grace_units=item_data.free_grace_units,
                sac_code=item_data.sac_code,
                tax_category=item_data.tax_category,
                tax_rate=item_data.tax_rate,
                tax_evidence_reference=item_data.tax_evidence_reference,
                effective_from=item_data.effective_from,
                effective_to=item_data.effective_to,
                is_active=item_data.is_active,
            )
            db.add(rate_item)

    await db.commit()

    # Reload with rate items
    stmt_load = (
        select(TariffPlan)
        .options(selectinload(TariffPlan.rate_items))
        .where(TariffPlan.id == plan.id)
    )
    return (await db.execute(stmt_load)).scalar_one()


async def get_tariff_plan(
    db: AsyncSession,
    org_id: uuid.UUID,
    tariff_id: uuid.UUID,
) -> TariffPlan:
    """Fetch tariff plan by ID with nested rate items."""
    stmt = (
        select(TariffPlan)
        .options(selectinload(TariffPlan.rate_items))
        .where(
            TariffPlan.organization_id == org_id,
            TariffPlan.id == tariff_id,
        )
    )
    plan = (await db.execute(stmt)).scalar_one_or_none()
    if not plan:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tariff plan not found in this organization.",
        )
    return plan


async def list_tariff_plans(
    db: AsyncSession,
    org_id: uuid.UUID,
    is_active: Optional[bool] = None,
    commodity: Optional[str] = None,
    warehouse_id: Optional[uuid.UUID] = None,
    limit: int = 50,
    offset: int = 0,
) -> Tuple[List[TariffPlan], int]:
    """List paginated tariff plans for an organization."""
    where_clauses = [TariffPlan.organization_id == org_id]
    if is_active is not None:
        where_clauses.append(TariffPlan.is_active == is_active)
    if commodity:
        where_clauses.append(func.lower(TariffPlan.commodity) == commodity.strip().lower())
    if warehouse_id:
        where_clauses.append(TariffPlan.warehouse_id == warehouse_id)

    count_stmt = select(func.count(TariffPlan.id)).where(*where_clauses)
    total = (await db.execute(count_stmt)).scalar() or 0

    clean_limit = min(max(limit, 1), 100)
    clean_offset = max(offset, 0)

    stmt = (
        select(TariffPlan)
        .options(selectinload(TariffPlan.rate_items))
        .where(*where_clauses)
        .order_by(TariffPlan.is_default.desc(), TariffPlan.name.asc(), TariffPlan.created_at.desc())
        .limit(clean_limit)
        .offset(clean_offset)
    )
    items = (await db.execute(stmt)).scalars().all()
    return list(items), total


async def update_tariff_plan(
    db: AsyncSession,
    org_id: uuid.UUID,
    tariff_id: uuid.UUID,
    data: TariffPlanUpdate,
) -> TariffPlan:
    """Update tariff plan header."""
    plan = await get_tariff_plan(db, org_id, tariff_id)

    if data.code and data.code != plan.code:
        stmt_dup = select(TariffPlan.id).where(
            TariffPlan.organization_id == org_id,
            TariffPlan.code == data.code,
            TariffPlan.id != tariff_id,
        )
        if (await db.execute(stmt_dup)).scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Tariff plan with code '{data.code}' already exists.",
            )

    if data.warehouse_id and data.warehouse_id != plan.warehouse_id:
        stmt_wh = select(Warehouse.id).where(
            Warehouse.organization_id == org_id,
            Warehouse.id == data.warehouse_id,
        )
        if not (await db.execute(stmt_wh)).scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Warehouse {data.warehouse_id} not found.",
            )

    update_dict = data.model_dump(exclude_unset=True)
    for field, value in update_dict.items():
        setattr(plan, field, value)

    await db.commit()
    await db.refresh(plan)
    return plan


async def create_tariff_rate_item(
    db: AsyncSession,
    org_id: uuid.UUID,
    tariff_id: uuid.UUID,
    data: TariffRateItemCreate,
) -> TariffRateItem:
    """Add a new rate item to an existing tariff plan."""
    # Ensure tariff plan exists
    await get_tariff_plan(db, org_id, tariff_id)

    rate_item = TariffRateItem(
        id=uuid.uuid4(),
        organization_id=org_id,
        tariff_plan_id=tariff_id,
        charge_type=data.charge_type,
        commodity=data.commodity,
        rate_unit=data.rate_unit,
        rate_amount=data.rate_amount,
        currency=data.currency,
        rate_basis=data.rate_basis,
        min_charge_amount=data.min_charge_amount,
        min_billable_units=data.min_billable_units,
        free_grace_units=data.free_grace_units,
        sac_code=data.sac_code,
        tax_category=data.tax_category,
        tax_rate=data.tax_rate,
        tax_evidence_reference=data.tax_evidence_reference,
        effective_from=data.effective_from,
        effective_to=data.effective_to,
        is_active=data.is_active,
    )
    db.add(rate_item)
    await db.commit()
    await db.refresh(rate_item)
    return rate_item


async def update_tariff_rate_item(
    db: AsyncSession,
    org_id: uuid.UUID,
    tariff_id: uuid.UUID,
    item_id: uuid.UUID,
    data: TariffRateItemUpdate,
) -> TariffRateItem:
    """Update an individual tariff rate item with historical rate protection."""
    stmt = select(TariffRateItem).where(
        TariffRateItem.organization_id == org_id,
        TariffRateItem.tariff_plan_id == tariff_id,
        TariffRateItem.id == item_id,
    )
    item = (await db.execute(stmt)).scalar_one_or_none()
    if not item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tariff rate item not found.",
        )

    update_dict = data.model_dump(exclude_unset=True)

    # H-2: Historical rate immutability. Check whether the tariff plan is referenced by ANY contract or assignment
    stmt_contract = select(CustomerContract.id).where(
        CustomerContract.organization_id == org_id,
        CustomerContract.tariff_plan_id == tariff_id,
    ).limit(1)
    has_contract = (await db.execute(stmt_contract)).scalar_one_or_none() is not None

    stmt_assignment = select(CustomerTariffAssignment.id).where(
        CustomerTariffAssignment.organization_id == org_id,
        CustomerTariffAssignment.tariff_plan_id == tariff_id,
    ).limit(1)
    has_assignment = (await db.execute(stmt_assignment)).scalar_one_or_none() is not None

    if has_contract or has_assignment:
        changed_protected = []
        for field in PROTECTED_RATE_FIELDS:
            if field in update_dict:
                current_val = getattr(item, field)
                new_val = update_dict[field]
                if current_val != new_val:
                    changed_protected.append(field)

        if changed_protected:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Tariff plan is bound to existing customer contracts or tariff assignments. "
                    f"Commercial fields ({', '.join(sorted(changed_protected))}) cannot be mutated in-place. "
                    f"Create a new TariffPlan or versioned rate item."
                ),
            )

    for field, value in update_dict.items():
        setattr(item, field, value)

    await db.commit()
    await db.refresh(item)
    return item


# ============================================================================
# Customer Contract Service
# ============================================================================

async def create_customer_contract(
    db: AsyncSession,
    org_id: uuid.UUID,
    data: CustomerContractCreate,
    user_id: uuid.UUID,
) -> CustomerContract:
    """Create a new commercial contract between organization and customer."""
    # Validate customer
    stmt_cust = select(Customer.id).where(
        Customer.organization_id == org_id,
        Customer.id == data.customer_id,
    )
    if not (await db.execute(stmt_cust)).scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Customer {data.customer_id} not found in this organization.",
        )

    # M-3: Validate tariff plan eligibility
    stmt_plan = select(TariffPlan).where(
        TariffPlan.organization_id == org_id,
        TariffPlan.id == data.tariff_plan_id,
    )
    plan = (await db.execute(stmt_plan)).scalar_one_or_none()
    if not plan:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Tariff plan {data.tariff_plan_id} not found in this organization.",
        )
    if not plan.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot bind contract to inactive tariff plan '{plan.name}'.",
        )
    if data.start_date < plan.effective_from:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Contract start_date ({data.start_date}) cannot be earlier than tariff plan effective_from ({plan.effective_from}).",
        )
    if plan.effective_to:
        if data.end_date is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Contract must have an end_date <= {plan.effective_to} because tariff plan expires on {plan.effective_to}.",
            )
        if data.end_date > plan.effective_to:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Contract end_date ({data.end_date}) cannot exceed tariff plan effective_to ({plan.effective_to}).",
            )

    # Validate warehouse if supplied
    if data.warehouse_id:
        stmt_wh = select(Warehouse.id).where(
            Warehouse.organization_id == org_id,
            Warehouse.id == data.warehouse_id,
        )
        if not (await db.execute(stmt_wh)).scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Warehouse {data.warehouse_id} not found in this organization.",
            )

    # Validate contract number uniqueness
    stmt_num = select(CustomerContract.id).where(
        CustomerContract.organization_id == org_id,
        CustomerContract.contract_number == data.contract_number,
    )
    if (await db.execute(stmt_num)).scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Contract number '{data.contract_number}' already exists in this organization.",
        )

    # L-2: Validate take-or-pay quantity and unit coherence
    qty = data.take_or_pay_minimum_quantity
    unit = data.take_or_pay_unit
    if (qty is not None and unit is None) or (qty is None and unit is not None):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="take_or_pay_minimum_quantity and take_or_pay_unit must either both be provided or both be omitted.",
        )

    contract = CustomerContract(
        id=uuid.uuid4(),
        organization_id=org_id,
        customer_id=data.customer_id,
        contract_number=data.contract_number,
        tariff_plan_id=data.tariff_plan_id,
        warehouse_id=data.warehouse_id,
        commodity=data.commodity,
        start_date=data.start_date,
        end_date=data.end_date,
        billing_frequency=data.billing_frequency,
        pro_rata_basis=data.pro_rata_basis,
        credit_period_days=data.credit_period_days,
        min_storage_days=data.min_storage_days,
        free_grace_days=data.free_grace_days,
        take_or_pay_minimum_quantity=data.take_or_pay_minimum_quantity,
        take_or_pay_unit=data.take_or_pay_unit,
        status=data.status,
        notes=data.notes,
        created_by_user_id=user_id,
    )
    db.add(contract)
    await db.commit()
    await db.refresh(contract)
    return contract


async def get_customer_contract(
    db: AsyncSession,
    org_id: uuid.UUID,
    contract_id: uuid.UUID,
    current_user: User,
) -> CustomerContract:
    """Fetch contract details by ID with RBAC check."""
    stmt = (
        select(CustomerContract)
        .options(
            selectinload(CustomerContract.customer),
            selectinload(CustomerContract.tariff_plan),
            selectinload(CustomerContract.warehouse),
        )
        .where(
            CustomerContract.organization_id == org_id,
            CustomerContract.id == contract_id,
        )
    )
    contract = (await db.execute(stmt)).scalar_one_or_none()
    if not contract:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Customer contract not found.",
        )

    # Customer sandboxing
    if current_user.role == UserRole.CUSTOMER and contract.customer_id != current_user.customer_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Customers are not permitted to view contracts of other customer accounts.",
        )

    return contract


async def list_customer_contracts(
    db: AsyncSession,
    org_id: uuid.UUID,
    current_user: User,
    customer_id: Optional[uuid.UUID] = None,
    status_filter: Optional[ContractStatus] = None,
    limit: int = 50,
    offset: int = 0,
) -> Tuple[List[CustomerContract], int]:
    """List customer contracts with customer sandboxing."""
    where_clauses = [CustomerContract.organization_id == org_id]

    # Enforce customer sandboxing
    if current_user.role == UserRole.CUSTOMER:
        where_clauses.append(CustomerContract.customer_id == current_user.customer_id)
    elif customer_id:
        where_clauses.append(CustomerContract.customer_id == customer_id)

    if status_filter:
        where_clauses.append(CustomerContract.status == status_filter)

    count_stmt = select(func.count(CustomerContract.id)).where(*where_clauses)
    total = (await db.execute(count_stmt)).scalar() or 0

    clean_limit = min(max(limit, 1), 100)
    clean_offset = max(offset, 0)

    stmt = (
        select(CustomerContract)
        .options(
            selectinload(CustomerContract.customer),
            selectinload(CustomerContract.tariff_plan),
            selectinload(CustomerContract.warehouse),
        )
        .where(*where_clauses)
        .order_by(CustomerContract.start_date.desc(), CustomerContract.contract_number.asc())
        .limit(clean_limit)
        .offset(clean_offset)
    )
    items = (await db.execute(stmt)).scalars().all()
    return list(items), total


async def update_customer_contract(
    db: AsyncSession,
    org_id: uuid.UUID,
    contract_id: uuid.UUID,
    data: CustomerContractUpdate,
    user_id: uuid.UUID,
) -> CustomerContract:
    """Update contract parameters or transition status (e.g. approve to ACTIVE)."""
    stmt = select(CustomerContract).where(
        CustomerContract.organization_id == org_id,
        CustomerContract.id == contract_id,
    )
    contract = (await db.execute(stmt)).scalar_one_or_none()
    if not contract:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Customer contract not found.",
        )

    update_dict = data.model_dump(exclude_unset=True)

    # H-3: Enforce state-machine transitions and commercial terms immutability
    if contract.status in (ContractStatus.TERMINATED, ContractStatus.EXPIRED):
        if "status" in update_dict and update_dict["status"] != contract.status:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Contract is in terminal status '{contract.status.value}' and cannot be transitioned or reactivated.",
            )
        if update_dict:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Contract is in terminal status '{contract.status.value}' and cannot be modified.",
            )

    elif contract.status == ContractStatus.ACTIVE:
        if "status" in update_dict:
            target_status = update_dict["status"]
            if target_status not in VALID_CONTRACT_TRANSITIONS[ContractStatus.ACTIVE]:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Invalid contract transition from ACTIVE to '{target_status.value}'. Allowed: EXPIRED, TERMINATED.",
                )
        changed_commercial = []
        for field in PROTECTED_CONTRACT_FIELDS:
            if field in update_dict:
                current_val = getattr(contract, field)
                new_val = update_dict[field]
                if current_val != new_val:
                    changed_commercial.append(field)

        if changed_commercial:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Commercial terms of an ACTIVE contract ({', '.join(sorted(changed_commercial))}) cannot be modified in-place. "
                    f"Create a contract amendment or new contract."
                ),
            )

        if "end_date" in update_dict and update_dict["end_date"] is not None:
            new_end = update_dict["end_date"]
            if new_end < contract.start_date:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"end_date ({new_end}) cannot precede start_date ({contract.start_date}).",
                )

    elif contract.status == ContractStatus.DRAFT:
        if "status" in update_dict:
            target_status = update_dict["status"]
            if target_status not in VALID_CONTRACT_TRANSITIONS[ContractStatus.DRAFT]:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Invalid contract transition from DRAFT to '{target_status.value}'. Allowed: ACTIVE.",
                )
            if target_status == ContractStatus.ACTIVE:
                contract.approved_by_user_id = user_id
                contract.approved_at = datetime.now(timezone.utc)

    # L-2: Merged take-or-pay validation
    merged_qty = update_dict.get("take_or_pay_minimum_quantity", contract.take_or_pay_minimum_quantity)
    merged_unit = update_dict.get("take_or_pay_unit", contract.take_or_pay_unit)
    if (merged_qty is not None and merged_unit is None) or (merged_qty is None and merged_unit is not None):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="take_or_pay_minimum_quantity and take_or_pay_unit must either both be provided or both be omitted.",
        )

    for field, value in update_dict.items():
        setattr(contract, field, value)

    await db.commit()
    await db.refresh(contract)
    return contract


# ============================================================================
# Customer Tariff Assignment & Overlap Prevention Service
# ============================================================================

async def check_tariff_assignment_overlap(
    db: AsyncSession,
    org_id: uuid.UUID,
    customer_id: uuid.UUID,
    effective_from: date,
    effective_to: Optional[date],
    warehouse_id: Optional[uuid.UUID] = None,
    commodity: Optional[str] = None,
    exclude_id: Optional[uuid.UUID] = None,
) -> None:
    """
    Enforce overlap prevention for customer tariff assignments.
    Within the same (customer, warehouse, commodity) scope, active assignments cannot overlap.
    """
    where_clauses = [
        CustomerTariffAssignment.organization_id == org_id,
        CustomerTariffAssignment.customer_id == customer_id,
        CustomerTariffAssignment.is_active.is_(True),
    ]
    if exclude_id:
        where_clauses.append(CustomerTariffAssignment.id != exclude_id)

    # Match warehouse scope
    if warehouse_id is not None:
        where_clauses.append(CustomerTariffAssignment.warehouse_id == warehouse_id)
    else:
        where_clauses.append(CustomerTariffAssignment.warehouse_id.is_(None))

    # Match commodity scope
    if commodity:
        where_clauses.append(func.lower(CustomerTariffAssignment.commodity) == commodity.strip().lower())
    else:
        where_clauses.append(CustomerTariffAssignment.commodity.is_(None))

    # Interval overlap logic:
    # Two intervals [S1, E1] and [S2, E2] overlap iff S1 <= E2 (or E2 is null) AND (E1 is null or E1 >= S2)
    overlap_conditions = []
    if effective_to is not None:
        overlap_conditions.append(CustomerTariffAssignment.effective_from <= effective_to)
    # If effective_to is None, new assignment extends to infinity, so any existing assignment ending >= effective_from (or open) overlaps
    overlap_conditions.append(
        or_(
            CustomerTariffAssignment.effective_to.is_(None),
            CustomerTariffAssignment.effective_to >= effective_from,
        )
    )

    where_clauses.append(and_(*overlap_conditions))

    stmt = select(CustomerTariffAssignment).where(*where_clauses)
    conflicting = (await db.execute(stmt)).scalars().first()
    if conflicting:
        conflict_range = f"{conflicting.effective_from} to {conflicting.effective_to or 'ongoing'}"
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Active tariff assignment already exists for this scope with overlapping dates "
                f"({conflict_range}). Adjust dates or terminate the conflicting assignment first."
            ),
        )


async def create_customer_tariff_assignment(
    db: AsyncSession,
    org_id: uuid.UUID,
    data: CustomerTariffAssignmentCreate,
    user_id: uuid.UUID,
) -> CustomerTariffAssignment:
    """Create a new effective-dated tariff assignment with overlap validation and parent locking."""
    # H-1: Acquire pessimistic lock on parent Customer row
    stmt_cust = (
        select(Customer)
        .where(
            Customer.organization_id == org_id,
            Customer.id == data.customer_id,
        )
        .with_for_update()
    )
    cust = (await db.execute(stmt_cust)).scalar_one_or_none()
    if not cust:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Customer {data.customer_id} not found in this organization.",
        )

    # M-3: Validate tariff plan eligibility
    stmt_plan = select(TariffPlan).where(
        TariffPlan.organization_id == org_id,
        TariffPlan.id == data.tariff_plan_id,
    )
    plan = (await db.execute(stmt_plan)).scalar_one_or_none()
    if not plan:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Tariff plan {data.tariff_plan_id} not found in this organization.",
        )
    if not plan.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot assign inactive tariff plan '{plan.name}'.",
        )
    if data.effective_from < plan.effective_from:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Assignment effective_from ({data.effective_from}) cannot be earlier than tariff plan effective_from ({plan.effective_from}).",
        )
    if plan.effective_to:
        if data.effective_to is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Assignment must have an effective_to <= {plan.effective_to} because tariff plan expires on {plan.effective_to}.",
            )
        if data.effective_to > plan.effective_to:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Assignment effective_to ({data.effective_to}) cannot exceed tariff plan effective_to ({plan.effective_to}).",
            )

    # M-3: Validate contract if supplied
    if data.contract_id:
        stmt_contract = select(CustomerContract).where(
            CustomerContract.organization_id == org_id,
            CustomerContract.id == data.contract_id,
        )
        contract = (await db.execute(stmt_contract)).scalar_one_or_none()
        if not contract:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Customer contract {data.contract_id} not found in this organization.",
            )
        if contract.customer_id != data.customer_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Contract {data.contract_id} does not belong to customer {data.customer_id}.",
            )
        if contract.status != ContractStatus.ACTIVE:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot bind assignment to contract with status '{contract.status.value}'. Must be ACTIVE.",
            )
        if data.effective_from < contract.start_date:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Assignment effective_from ({data.effective_from}) cannot precede contract start_date ({contract.start_date}).",
            )
        if contract.end_date:
            if data.effective_to is None or data.effective_to > contract.end_date:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Assignment effective_to cannot exceed contract end_date ({contract.end_date}).",
                )

    # Validate warehouse if supplied
    if data.warehouse_id:
        stmt_wh = select(Warehouse.id).where(
            Warehouse.organization_id == org_id,
            Warehouse.id == data.warehouse_id,
        )
        if not (await db.execute(stmt_wh)).scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Warehouse {data.warehouse_id} not found in this organization.",
            )

    # Check interval overlap (with customer locked)
    if data.is_active:
        await check_tariff_assignment_overlap(
            db,
            org_id,
            data.customer_id,
            data.effective_from,
            data.effective_to,
            warehouse_id=data.warehouse_id,
            commodity=data.commodity,
        )

    assignment = CustomerTariffAssignment(
        id=uuid.uuid4(),
        organization_id=org_id,
        customer_id=data.customer_id,
        tariff_plan_id=data.tariff_plan_id,
        contract_id=data.contract_id,
        warehouse_id=data.warehouse_id,
        commodity=data.commodity,
        effective_from=data.effective_from,
        effective_to=data.effective_to,
        is_active=data.is_active,
        notes=data.notes,
        created_by_user_id=user_id,
    )
    db.add(assignment)
    await db.commit()
    await db.refresh(assignment)
    return assignment


async def get_customer_tariff_assignment(
    db: AsyncSession,
    org_id: uuid.UUID,
    assignment_id: uuid.UUID,
    current_user: User,
) -> CustomerTariffAssignment:
    """Fetch tariff assignment by ID with customer sandboxing."""
    stmt = (
        select(CustomerTariffAssignment)
        .options(
            selectinload(CustomerTariffAssignment.customer),
            selectinload(CustomerTariffAssignment.tariff_plan),
            selectinload(CustomerTariffAssignment.warehouse),
        )
        .where(
            CustomerTariffAssignment.organization_id == org_id,
            CustomerTariffAssignment.id == assignment_id,
        )
    )
    assignment = (await db.execute(stmt)).scalar_one_or_none()
    if not assignment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tariff assignment not found.",
        )

    # Customer sandboxing
    if current_user.role == UserRole.CUSTOMER and assignment.customer_id != current_user.customer_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Customers are not permitted to view tariff assignments of other customer accounts.",
        )

    return assignment


async def list_customer_tariff_assignments(
    db: AsyncSession,
    org_id: uuid.UUID,
    current_user: User,
    customer_id: Optional[uuid.UUID] = None,
    is_active: Optional[bool] = None,
    limit: int = 50,
    offset: int = 0,
) -> Tuple[List[CustomerTariffAssignment], int]:
    """List customer tariff assignments with customer sandboxing."""
    where_clauses = [CustomerTariffAssignment.organization_id == org_id]

    if current_user.role == UserRole.CUSTOMER:
        where_clauses.append(CustomerTariffAssignment.customer_id == current_user.customer_id)
    elif customer_id:
        where_clauses.append(CustomerTariffAssignment.customer_id == customer_id)

    if is_active is not None:
        where_clauses.append(CustomerTariffAssignment.is_active == is_active)

    count_stmt = select(func.count(CustomerTariffAssignment.id)).where(*where_clauses)
    total = (await db.execute(count_stmt)).scalar() or 0

    clean_limit = min(max(limit, 1), 100)
    clean_offset = max(offset, 0)

    stmt = (
        select(CustomerTariffAssignment)
        .options(
            selectinload(CustomerTariffAssignment.customer),
            selectinload(CustomerTariffAssignment.tariff_plan),
            selectinload(CustomerTariffAssignment.warehouse),
        )
        .where(*where_clauses)
        .order_by(CustomerTariffAssignment.effective_from.desc(), CustomerTariffAssignment.created_at.desc())
        .limit(clean_limit)
        .offset(clean_offset)
    )
    items = (await db.execute(stmt)).scalars().all()
    return list(items), total


async def update_customer_tariff_assignment(
    db: AsyncSession,
    org_id: uuid.UUID,
    assignment_id: uuid.UUID,
    data: CustomerTariffAssignmentUpdate,
) -> CustomerTariffAssignment:
    """Update tariff assignment (e.g. set effective_to or toggle active) with parent customer locking."""
    stmt = select(CustomerTariffAssignment).where(
        CustomerTariffAssignment.organization_id == org_id,
        CustomerTariffAssignment.id == assignment_id,
    )
    assignment = (await db.execute(stmt)).scalar_one_or_none()
    if not assignment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tariff assignment not found.",
        )

    # H-1: Acquire pessimistic lock on parent Customer row
    target_cust_id = getattr(data, "customer_id", None) or assignment.customer_id
    cust_ids = sorted(list({assignment.customer_id, target_cust_id}))
    for cid in cust_ids:
        stmt_c = (
            select(Customer)
            .where(Customer.organization_id == org_id, Customer.id == cid)
            .with_for_update()
        )
        if not (await db.execute(stmt_c)).scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Customer {cid} not found in this organization.",
            )

    # Check overlap if dates or active status are updated
    new_effective_from = data.effective_from or assignment.effective_from
    new_effective_to = data.effective_to if data.effective_to is not None else assignment.effective_to
    new_active = data.is_active if data.is_active is not None else assignment.is_active
    new_wh = data.warehouse_id if data.warehouse_id is not None else assignment.warehouse_id
    new_comm = data.commodity if data.commodity is not None else assignment.commodity

    # Check tariff plan date bounds
    stmt_plan = select(TariffPlan).where(
        TariffPlan.organization_id == org_id,
        TariffPlan.id == assignment.tariff_plan_id,
    )
    plan = (await db.execute(stmt_plan)).scalar_one_or_none()
    if plan:
        if new_effective_from < plan.effective_from:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Assignment effective_from ({new_effective_from}) cannot precede tariff plan effective_from ({plan.effective_from}).",
            )
        if plan.effective_to and new_effective_to and new_effective_to > plan.effective_to:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Assignment effective_to ({new_effective_to}) cannot exceed tariff plan effective_to ({plan.effective_to}).",
            )

    if new_active:
        await check_tariff_assignment_overlap(
            db,
            org_id,
            target_cust_id,
            new_effective_from,
            new_effective_to,
            warehouse_id=new_wh,
            commodity=new_comm,
            exclude_id=assignment.id,
        )

    update_dict = data.model_dump(exclude_unset=True)
    for field, value in update_dict.items():
        setattr(assignment, field, value)

    await db.commit()
    await db.refresh(assignment)
    return assignment
