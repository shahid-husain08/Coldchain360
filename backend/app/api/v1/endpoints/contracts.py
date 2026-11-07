import uuid
from typing import Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models.organization import User
from app.models.enums import UserRole, ContractStatus
from app.schemas.commercial import (
    CustomerContractCreate,
    CustomerContractUpdate,
    CustomerContractRead,
    CustomerContractList,
)
from app.services import commercial_service

router = APIRouter()

WRITE_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER)


@router.post(
    "",
    response_model=CustomerContractRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create Customer Commercial Contract",
)
async def create_contract_endpoint(
    payload: CustomerContractCreate,
    current_user: User = Depends(WRITE_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """
    Create a new commercial contract binding a customer to a tariff plan.
    Restricted to OWNER and WAREHOUSE_MANAGER.
    """
    contract = await commercial_service.create_customer_contract(
        db=db,
        org_id=current_user.organization_id,
        data=payload,
        user_id=current_user.id,
    )
    # Re-fetch with loaded relationships for response representation
    return await commercial_service.get_customer_contract(
        db=db,
        org_id=current_user.organization_id,
        contract_id=contract.id,
        current_user=current_user,
    )


@router.get(
    "",
    response_model=CustomerContractList,
    summary="List Customer Contracts",
)
async def list_contracts_endpoint(
    customer_id: Optional[uuid.UUID] = Query(None, description="Filter by customer ID (ignored for Customer role)"),
    status: Optional[ContractStatus] = Query(None, description="Filter by contract status"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    List commercial contracts.
    CUSTOMER role is strictly sandboxed to their own linked customer account.
    """
    items, total = await commercial_service.list_customer_contracts(
        db=db,
        org_id=current_user.organization_id,
        current_user=current_user,
        customer_id=customer_id,
        status_filter=status,
        limit=limit,
        offset=offset,
    )
    # Format readable fields from relationships
    read_items = []
    for c in items:
        read_c = CustomerContractRead.model_validate(c)
        if current_user.role == UserRole.CUSTOMER:
            read_c.notes = None
        if c.customer:
            read_c.customer_name = c.customer.name
            read_c.customer_code = c.customer.code
        if c.tariff_plan:
            read_c.tariff_plan_name = c.tariff_plan.name
        if c.warehouse:
            read_c.warehouse_name = c.warehouse.name
        read_items.append(read_c)

    return CustomerContractList(items=read_items, total=total, limit=limit, offset=offset)


@router.get(
    "/{contract_id}",
    response_model=CustomerContractRead,
    summary="Get Customer Contract by ID",
)
async def get_contract_endpoint(
    contract_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Retrieve contract details.
    CUSTOMER role is strictly sandboxed to their own contracts.
    """
    c = await commercial_service.get_customer_contract(
        db=db,
        org_id=current_user.organization_id,
        contract_id=contract_id,
        current_user=current_user,
    )
    read_c = CustomerContractRead.model_validate(c)
    if current_user.role == UserRole.CUSTOMER:
        read_c.notes = None
    if c.customer:
        read_c.customer_name = c.customer.name
        read_c.customer_code = c.customer.code
    if c.tariff_plan:
        read_c.tariff_plan_name = c.tariff_plan.name
    if c.warehouse:
        read_c.warehouse_name = c.warehouse.name
    return read_c


@router.patch(
    "/{contract_id}",
    response_model=CustomerContractRead,
    summary="Update Customer Contract",
)
async def update_contract_endpoint(
    contract_id: uuid.UUID,
    payload: CustomerContractUpdate,
    current_user: User = Depends(WRITE_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """
    Update contract parameters or transition status (e.g. approve DRAFT -> ACTIVE).
    Restricted to OWNER and WAREHOUSE_MANAGER.
    """
    await commercial_service.update_customer_contract(
        db=db,
        org_id=current_user.organization_id,
        contract_id=contract_id,
        data=payload,
        user_id=current_user.id,
    )
    return await get_contract_endpoint(contract_id=contract_id, current_user=current_user, db=db)
