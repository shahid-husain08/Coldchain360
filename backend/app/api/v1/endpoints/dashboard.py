import uuid
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.api.deps import get_current_user, require_roles
from app.models.organization import User
from app.models.enums import UserRole
from app.schemas.dashboard import (
    DashboardSummaryResponse,
    WarehouseOverviewResponse,
    CustomerDashboardResponse,
)
from app.services import dashboard_service

router = APIRouter()

STAFF_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER, UserRole.STAFF)


@router.get(
    "/summary",
    response_model=DashboardSummaryResponse,
    summary="Get organization dashboard summary",
    description="Retrieve high-level facility metrics, capacity accounting, today's throughput, and operational queues.",
)
async def get_dashboard_summary_endpoint(
    current_user: User = Depends(STAFF_ROLES),
    db: AsyncSession = Depends(get_db),
) -> DashboardSummaryResponse:
    """
    Organization-level KPIs and live operational feeds.
    Strictly restricted to OWNER, WAREHOUSE_MANAGER, and STAFF roles.
    """
    return await dashboard_service.get_dashboard_summary(
        db=db,
        org_id=current_user.organization_id,
    )


@router.get(
    "/warehouse-overview",
    response_model=WarehouseOverviewResponse,
    summary="Get warehouse-wise overview",
    description="Retrieve comparative warehouse rollups with hierarchy counts, slot-first capacity accounting, and activity.",
)
async def get_warehouse_overview_endpoint(
    current_user: User = Depends(STAFF_ROLES),
    db: AsyncSession = Depends(get_db),
) -> WarehouseOverviewResponse:
    """
    Warehouse-level rollup across all facility sites in the organization.
    Strictly restricted to OWNER, WAREHOUSE_MANAGER, and STAFF roles.
    """
    return await dashboard_service.get_warehouse_overview(
        db=db,
        org_id=current_user.organization_id,
    )


@router.get(
    "/customer-summary",
    response_model=CustomerDashboardResponse,
    summary="Get customer-specific dashboard summary",
    description="Retrieve customer-sandboxed physical inventory, active batches, booking counts, and activity.",
)
async def get_customer_summary_endpoint(
    customer_id: Optional[uuid.UUID] = Query(None, description="Customer ID (required for staff/owners; ignored for customer users)"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CustomerDashboardResponse:
    """
    Customer dashboard summary.
    - If authenticated as CUSTOMER: strictly sandboxed to current_user.customer_id.
    - If authenticated as internal staff/management: customer_id query parameter is required.
    """
    if current_user.role == UserRole.CUSTOMER:
        if not current_user.customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customer user account is not linked to a customer record.",
            )
        if customer_id and customer_id != current_user.customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customers are not permitted to access data for other customer accounts.",
            )
        target_customer_id = current_user.customer_id
    else:
        if not customer_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="customer_id query parameter is required for staff/management users.",
            )
        target_customer_id = customer_id

    return await dashboard_service.get_customer_summary(
        db=db,
        org_id=current_user.organization_id,
        customer_id=target_customer_id,
    )

