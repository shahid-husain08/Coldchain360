import uuid
from datetime import date
from decimal import Decimal
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.api.deps import get_current_user, require_roles
from app.models.organization import User
from app.models.customer import Customer
from app.models.commercial import CustomerContract
from app.models.enums import UserRole, BillingRunStatus
from app.models.billing import BillingRun, BillingChargeLine
from app.schemas.billing import (
    BillingRunCreate,
    BillingRunRead,
    BillingRunList,
    BillingChargeLineRead,
    BillingRunVoidRequest,
    BillingRunFinalizeRequest,
    BillingRunFinalizeResponse,
    CalculateOperationalChargesRequest,
    RecalculateAllRequest,
    RecalculateAllResponse,
)
from app.services.operational_billing_service import operational_billing_service
from app.services.storage_billing_service import storage_billing_service
from app.services.invoicing_service import invoicing_service

router = APIRouter()

STAFF_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER, UserRole.STAFF)
MANAGER_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER)


async def fetch_billing_run_with_lines(
    db: AsyncSession, org_id: uuid.UUID, run_id: uuid.UUID
) -> BillingRun:
    stmt = (
        select(BillingRun)
        .options(selectinload(BillingRun.charge_lines))
        .where(
            BillingRun.organization_id == org_id,
            BillingRun.id == run_id,
        )
    )
    return (await db.execute(stmt)).scalar_one()


@router.post(
    "/",
    response_model=BillingRunRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create Draft Billing Run",
    dependencies=[Depends(MANAGER_ROLES)],
)
async def create_billing_run_endpoint(
    payload: BillingRunCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Create a new DRAFT billing run for a specified customer and billing period.
    Restricted to OWNER and WAREHOUSE_MANAGER.
    """
    # 1. Verify Customer exists and belongs to current organization
    cust_stmt = select(Customer).where(
        Customer.organization_id == current_user.organization_id,
        Customer.id == payload.customer_id,
    )
    customer = (await db.execute(cust_stmt)).scalar_one_or_none()
    if not customer:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Customer {payload.customer_id} not found in this organization.",
        )

    # 2. Verify Contract belongs to organization and customer if provided
    if payload.contract_id:
        contract_stmt = select(CustomerContract).where(
            CustomerContract.organization_id == current_user.organization_id,
            CustomerContract.customer_id == payload.customer_id,
            CustomerContract.id == payload.contract_id,
        )
        contract = (await db.execute(contract_stmt)).scalar_one_or_none()
        if not contract:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Contract {payload.contract_id} not found for customer {payload.customer_id}.",
            )

    # 3. Generate unique run number
    run_prefix = f"BR-{payload.period_start.strftime('%Y%m')}"
    unique_suffix = uuid.uuid4().hex[:6].upper()
    run_number = f"{run_prefix}-{unique_suffix}"

    run = BillingRun(
        id=uuid.uuid4(),
        organization_id=current_user.organization_id,
        customer_id=payload.customer_id,
        contract_id=payload.contract_id,
        run_number=run_number,
        period_start=payload.period_start,
        period_end=payload.period_end,
        status=BillingRunStatus.DRAFT,
        subtotal=Decimal("0.00"),
        tax_amount=Decimal("0.00"),
        total_amount=Decimal("0.00"),
        notes=payload.notes,
    )
    db.add(run)
    await db.commit()
    return await fetch_billing_run_with_lines(db, current_user.organization_id, run.id)


@router.get(
    "/",
    response_model=BillingRunList,
    summary="List Billing Runs",
)
async def list_billing_runs_endpoint(
    customer_id: Optional[uuid.UUID] = Query(None, description="Filter by customer"),
    status_filter: Optional[BillingRunStatus] = Query(None, alias="status", description="Filter by run status"),
    from_date: Optional[date] = Query(None, description="Filter period_start >= from_date"),
    to_date: Optional[date] = Query(None, description="Filter period_end <= to_date"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    List billing runs with filtering and pagination.
    Tenant-scoped. Customers are strictly restricted to their own customer ID.
    """
    # Enforce customer isolation
    if current_user.role == UserRole.CUSTOMER:
        customer_id = current_user.customer_id
    elif current_user.role not in (UserRole.OWNER, UserRole.WAREHOUSE_MANAGER, UserRole.STAFF):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access forbidden: Insufficient permissions to view billing runs.",
        )

    base_conditions = [BillingRun.organization_id == current_user.organization_id]
    if customer_id:
        base_conditions.append(BillingRun.customer_id == customer_id)
    if status_filter:
        base_conditions.append(BillingRun.status == status_filter)
    if from_date:
        base_conditions.append(BillingRun.period_start >= from_date)
    if to_date:
        base_conditions.append(BillingRun.period_end <= to_date)

    # Count total
    count_stmt = select(func.count(BillingRun.id)).where(*base_conditions)
    total = (await db.execute(count_stmt)).scalar() or 0

    # Fetch items
    stmt = (
        select(BillingRun)
        .options(selectinload(BillingRun.charge_lines))
        .where(*base_conditions)
        .order_by(BillingRun.created_at.desc())
        .offset(skip)
        .limit(limit)
    )
    runs = (await db.execute(stmt)).scalars().all()
    return BillingRunList(items=runs, total=total)


@router.get(
    "/{run_id}",
    response_model=BillingRunRead,
    summary="Get Billing Run Details",
)
async def get_billing_run_endpoint(
    run_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Get detailed information for a billing run including all itemized charge lines.
    Tenant-scoped. Customers are restricted to viewing only their own billing runs.
    """
    stmt = (
        select(BillingRun)
        .options(selectinload(BillingRun.charge_lines))
        .where(
            BillingRun.organization_id == current_user.organization_id,
            BillingRun.id == run_id,
        )
    )
    run = (await db.execute(stmt)).scalar_one_or_none()
    if not run:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Billing run {run_id} not found in this organization.",
        )

    if current_user.role == UserRole.CUSTOMER and run.customer_id != current_user.customer_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access forbidden: You may only view billing runs for your customer account.",
        )

    return run


@router.post(
    "/{run_id}/calculate-operational-charges",
    response_model=List[BillingChargeLineRead],
    summary="Calculate Operational Charges for Billing Run",
    dependencies=[Depends(STAFF_ROLES)],
)
async def calculate_operational_charges_endpoint(
    run_id: uuid.UUID,
    payload: Optional[CalculateOperationalChargesRequest] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Calculate operational charge lines for eligible PENDING BillableEvents within the billing run.
    Guarantees:
    - Customer mutex row-level serialization
    - Exact rate & tax inheritance for reversals
    - Full reversal mathematical symmetry
    - Rejection of reversals where parent was never billed
    - Prohibits partial reversals of fixed-fee operations
    - Cross-run double-billing prevention
    - Only DRAFT runs can be calculated
    """
    stmt = select(BillingRun).where(
        BillingRun.organization_id == current_user.organization_id,
        BillingRun.id == run_id,
    )
    run = (await db.execute(stmt)).scalar_one_or_none()
    if not run:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Billing run {run_id} not found in this organization.",
        )

    warehouse_id = payload.warehouse_id if payload else None
    event_types = payload.event_types if payload else None

    lines = await operational_billing_service.calculate_operational_charges(
        db=db,
        org_id=current_user.organization_id,
        customer_id=run.customer_id,
        billing_run_id=run.id,
        warehouse_id=warehouse_id,
        event_types=event_types,
    )
    await db.commit()
    return lines


@router.post(
    "/{run_id}/calculate-storage-charges",
    response_model=List[BillingChargeLineRead],
    summary="Calculate Daily Storage Charges for Billing Run",
    dependencies=[Depends(STAFF_ROLES)],
)
async def calculate_storage_charges_endpoint(
    run_id: uuid.UUID,
    warehouse_id: Optional[uuid.UUID] = Query(None, description="Optional warehouse filter"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Calculate daily storage charge lines for physical snapshots within the billing period.
    Only DRAFT runs can be calculated.
    """
    stmt = select(BillingRun).where(
        BillingRun.organization_id == current_user.organization_id,
        BillingRun.id == run_id,
    )
    run = (await db.execute(stmt)).scalar_one_or_none()
    if not run:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Billing run {run_id} not found in this organization.",
        )

    lines = await storage_billing_service.calculate_daily_storage_charges(
        db=db,
        org_id=current_user.organization_id,
        customer_id=run.customer_id,
        period_start=run.period_start,
        period_end=run.period_end,
        billing_run_id=run.id,
        warehouse_id=warehouse_id,
        contract_id=run.contract_id,
    )
    await storage_billing_service.update_billing_run_totals(db, current_user.organization_id, run)
    await db.commit()
    return lines


@router.post(
    "/{run_id}/recalculate-all",
    response_model=RecalculateAllResponse,
    summary="Recalculate All Charges (Storage & Operational) for Billing Run",
    dependencies=[Depends(STAFF_ROLES)],
)
async def recalculate_all_charges_endpoint(
    run_id: uuid.UUID,
    payload: Optional[RecalculateAllRequest] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Single-transaction composite recalculation of both daily storage charges and
    operational event charges under a single shared customer mutex.
    """
    stmt = select(BillingRun).where(
        BillingRun.organization_id == current_user.organization_id,
        BillingRun.id == run_id,
    )
    run = (await db.execute(stmt)).scalar_one_or_none()
    if not run:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Billing run {run_id} not found in this organization.",
        )

    warehouse_id = payload.warehouse_id if payload else None

    result = await operational_billing_service.recalculate_all_charges(
        db=db,
        org_id=current_user.organization_id,
        customer_id=run.customer_id,
        billing_run_id=run.id,
        warehouse_id=warehouse_id,
    )
    await db.commit()
    return RecalculateAllResponse(**result)


@router.post(
    "/{run_id}/approve",
    response_model=BillingRunRead,
    summary="Approve Billing Run",
    dependencies=[Depends(MANAGER_ROLES)],
)
async def approve_billing_run_endpoint(
    run_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Approve a CALCULATED billing run under canonical lock hierarchy.
    Transitions status to APPROVED. Restricted to OWNER and WAREHOUSE_MANAGER.
    """
    await invoicing_service.approve_billing_run(
        db=db,
        org_id=current_user.organization_id,
        run_id=run_id,
        user_id=current_user.id,
        user_role=current_user.role,
    )
    await db.commit()
    return await fetch_billing_run_with_lines(db, current_user.organization_id, run_id)


@router.post(
    "/{run_id}/void",
    response_model=BillingRunRead,
    summary="Void Billing Run",
    dependencies=[Depends(MANAGER_ROLES)],
)
async def void_billing_run_endpoint(
    run_id: uuid.UUID,
    payload: BillingRunVoidRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Void a CALCULATED or APPROVED billing run.
    Atomically cancels all charge lines, resets linked billable events to PENDING,
    and records structured audit trail. Restricted to OWNER and WAREHOUSE_MANAGER.
    """
    await invoicing_service.void_billing_run(
        db=db,
        org_id=current_user.organization_id,
        run_id=run_id,
        user_id=current_user.id,
        reason=payload.reason,
        user_role=current_user.role,
    )
    await db.commit()
    return await fetch_billing_run_with_lines(db, current_user.organization_id, run_id)


@router.post(
    "/{run_id}/finalize",
    response_model=BillingRunFinalizeResponse,
    summary="Finalize Billing Run & Issue Invoices/Ledger",
    dependencies=[Depends(MANAGER_ROLES)],
)
async def finalize_billing_run_endpoint(
    run_id: uuid.UUID,
    payload: Optional[BillingRunFinalizeRequest] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Finalize an APPROVED billing run and issue tax documents and ledger postings:
    - Positive balance: Issues TAX_INVOICE with frozen tax snapshot and posts Customer Ledger DEBIT.
    - Zero balance: Finalizes run without document or ledger entry.
    - Negative balance (Single Invoice): Issues statutory CREDIT_NOTE and posts Customer Ledger CREDIT.
    - Negative balance (Mixed/Multi/Unlinked): Issues durable InternalCreditAdjustment with PENDING_CA_RECONCILIATION and posts Customer Ledger CREDIT.
    Restricted to OWNER and WAREHOUSE_MANAGER.
    """
    warehouse_state_code = payload.warehouse_state_code if payload else None
    result = await invoicing_service.finalize_billing_run(
        db=db,
        org_id=current_user.organization_id,
        run_id=run_id,
        user_id=current_user.id,
        warehouse_state_code=warehouse_state_code,
        user_role=current_user.role,
    )
    await db.commit()
    run_with_lines = await fetch_billing_run_with_lines(db, current_user.organization_id, run_id)
    return BillingRunFinalizeResponse(
        billing_run=run_with_lines,
        invoice=result.get("invoice"),
        internal_credit_adjustment=result.get("internal_credit_adjustment"),
        ledger_entry=result.get("ledger_entry"),
        zero_balance=result.get("zero_balance", False),
        pending_ca_reconciliation=result.get("pending_ca_reconciliation", False),
    )
