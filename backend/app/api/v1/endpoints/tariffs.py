import uuid
from typing import Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.db.session import get_db
from app.models.organization import User
from app.models.enums import UserRole
from app.schemas.commercial import (
    TariffPlanCreate,
    TariffPlanUpdate,
    TariffPlanRead,
    TariffPlanList,
    TariffRateItemCreate,
    TariffRateItemUpdate,
    TariffRateItemRead,
)
from app.services import commercial_service

router = APIRouter()

READ_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER, UserRole.STAFF)
WRITE_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER)


@router.post(
    "",
    response_model=TariffPlanRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create Tariff Plan",
)
async def create_tariff_plan_endpoint(
    payload: TariffPlanCreate,
    current_user: User = Depends(WRITE_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Create a new commercial tariff plan with optional initial rate items."""
    return await commercial_service.create_tariff_plan(
        db=db,
        org_id=current_user.organization_id,
        data=payload,
        user_id=current_user.id,
    )


@router.get(
    "",
    response_model=TariffPlanList,
    summary="List Tariff Plans",
)
async def list_tariff_plans_endpoint(
    is_active: Optional[bool] = Query(None, description="Filter by active status"),
    commodity: Optional[str] = Query(None, description="Filter by commodity scope"),
    warehouse_id: Optional[uuid.UUID] = Query(None, description="Filter by warehouse scope"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(READ_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """List paginated tariff plans for the organization."""
    items, total = await commercial_service.list_tariff_plans(
        db=db,
        org_id=current_user.organization_id,
        is_active=is_active,
        commodity=commodity,
        warehouse_id=warehouse_id,
        limit=limit,
        offset=offset,
    )
    return TariffPlanList(items=items, total=total, limit=limit, offset=offset)


@router.get(
    "/{tariff_id}",
    response_model=TariffPlanRead,
    summary="Get Tariff Plan by ID",
)
async def get_tariff_plan_endpoint(
    tariff_id: uuid.UUID,
    current_user: User = Depends(READ_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Retrieve tariff plan details and full rate items schedule."""
    return await commercial_service.get_tariff_plan(
        db=db,
        org_id=current_user.organization_id,
        tariff_id=tariff_id,
    )


@router.patch(
    "/{tariff_id}",
    response_model=TariffPlanRead,
    summary="Update Tariff Plan",
)
async def update_tariff_plan_endpoint(
    tariff_id: uuid.UUID,
    payload: TariffPlanUpdate,
    current_user: User = Depends(WRITE_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Update tariff plan header fields."""
    return await commercial_service.update_tariff_plan(
        db=db,
        org_id=current_user.organization_id,
        tariff_id=tariff_id,
        data=payload,
    )


@router.post(
    "/{tariff_id}/rate-items",
    response_model=TariffRateItemRead,
    status_code=status.HTTP_201_CREATED,
    summary="Add Rate Item to Tariff Plan",
)
async def create_tariff_rate_item_endpoint(
    tariff_id: uuid.UUID,
    payload: TariffRateItemCreate,
    current_user: User = Depends(WRITE_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Add a new rate item (Storage, Inward/Outward Handling, Weighbridge, etc.) to a tariff plan."""
    return await commercial_service.create_tariff_rate_item(
        db=db,
        org_id=current_user.organization_id,
        tariff_id=tariff_id,
        data=payload,
    )


@router.patch(
    "/{tariff_id}/rate-items/{item_id}",
    response_model=TariffRateItemRead,
    summary="Update Tariff Rate Item",
)
async def update_tariff_rate_item_endpoint(
    tariff_id: uuid.UUID,
    item_id: uuid.UUID,
    payload: TariffRateItemUpdate,
    current_user: User = Depends(WRITE_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Update an individual rate item in a tariff plan."""
    return await commercial_service.update_tariff_rate_item(
        db=db,
        org_id=current_user.organization_id,
        tariff_id=tariff_id,
        item_id=item_id,
        data=payload,
    )
