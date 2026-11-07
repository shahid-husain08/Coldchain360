import uuid
from typing import Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models.organization import User
from app.models.enums import UserRole
from app.schemas.commercial import (
    CustomerTariffAssignmentCreate,
    CustomerTariffAssignmentUpdate,
    CustomerTariffAssignmentRead,
    CustomerTariffAssignmentList,
)
from app.services import commercial_service

router = APIRouter()

WRITE_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER)


@router.post(
    "",
    response_model=CustomerTariffAssignmentRead,
    status_code=status.HTTP_201_CREATED,
    summary="Assign Tariff Plan to Customer",
)
async def create_assignment_endpoint(
    payload: CustomerTariffAssignmentCreate,
    current_user: User = Depends(WRITE_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """
    Create an effective-dated tariff plan assignment for a customer.
    Enforces non-overlapping active date intervals for the same scope.
    Restricted to OWNER and WAREHOUSE_MANAGER.
    """
    assignment = await commercial_service.create_customer_tariff_assignment(
        db=db,
        org_id=current_user.organization_id,
        data=payload,
        user_id=current_user.id,
    )
    return await commercial_service.get_customer_tariff_assignment(
        db=db,
        org_id=current_user.organization_id,
        assignment_id=assignment.id,
        current_user=current_user,
    )


@router.get(
    "",
    response_model=CustomerTariffAssignmentList,
    summary="List Customer Tariff Assignments",
)
async def list_assignments_endpoint(
    customer_id: Optional[uuid.UUID] = Query(None, description="Filter by customer ID (ignored for Customer role)"),
    is_active: Optional[bool] = Query(None, description="Filter by active status"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    List effective-dated customer tariff assignments.
    CUSTOMER role is strictly sandboxed to their own linked customer account.
    """
    items, total = await commercial_service.list_customer_tariff_assignments(
        db=db,
        org_id=current_user.organization_id,
        current_user=current_user,
        customer_id=customer_id,
        is_active=is_active,
        limit=limit,
        offset=offset,
    )
    read_items = []
    for a in items:
        read_a = CustomerTariffAssignmentRead.model_validate(a)
        if current_user.role == UserRole.CUSTOMER:
            read_a.notes = None
        if a.customer:
            read_a.customer_name = a.customer.name
            read_a.customer_code = a.customer.code
        if a.tariff_plan:
            read_a.tariff_plan_name = a.tariff_plan.name
            read_a.tariff_plan_code = a.tariff_plan.code
        read_items.append(read_a)

    return CustomerTariffAssignmentList(items=read_items, total=total, limit=limit, offset=offset)


@router.get(
    "/{assignment_id}",
    response_model=CustomerTariffAssignmentRead,
    summary="Get Tariff Assignment by ID",
)
async def get_assignment_endpoint(
    assignment_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Retrieve customer tariff assignment details.
    CUSTOMER role is strictly sandboxed to their own assignments.
    """
    a = await commercial_service.get_customer_tariff_assignment(
        db=db,
        org_id=current_user.organization_id,
        assignment_id=assignment_id,
        current_user=current_user,
    )
    read_a = CustomerTariffAssignmentRead.model_validate(a)
    if current_user.role == UserRole.CUSTOMER:
        read_a.notes = None
    if a.customer:
        read_a.customer_name = a.customer.name
        read_a.customer_code = a.customer.code
    if a.tariff_plan:
        read_a.tariff_plan_name = a.tariff_plan.name
        read_a.tariff_plan_code = a.tariff_plan.code
    return read_a


@router.patch(
    "/{assignment_id}",
    response_model=CustomerTariffAssignmentRead,
    summary="Update Tariff Assignment",
)
async def update_assignment_endpoint(
    assignment_id: uuid.UUID,
    payload: CustomerTariffAssignmentUpdate,
    current_user: User = Depends(WRITE_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """
    Update tariff assignment (e.g. set effective_to or toggle active).
    Enforces non-overlapping active intervals on date changes.
    Restricted to OWNER and WAREHOUSE_MANAGER.
    """
    await commercial_service.update_customer_tariff_assignment(
        db=db,
        org_id=current_user.organization_id,
        assignment_id=assignment_id,
        data=payload,
    )
    return await get_assignment_endpoint(assignment_id=assignment_id, current_user=current_user, db=db)
