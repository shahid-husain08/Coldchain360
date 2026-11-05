import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.api.deps import require_roles
from app.models.organization import User
from app.models.enums import UserRole
from app.schemas.warehouse import (
    WarehouseCreate,
    WarehouseUpdate,
    WarehouseResponse,
    WarehouseTreeResponse,
    ChamberCreate,
    ChamberResponse,
)
from app.services import warehouse_service

router = APIRouter()

READ_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER, UserRole.STAFF)
WRITE_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER)


# ============================================================================
# Warehouse Endpoints
# ============================================================================

@router.post(
    "",
    response_model=WarehouseResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new warehouse",
)
async def create_warehouse_endpoint(
    payload: WarehouseCreate,
    current_user: User = Depends(WRITE_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Create a new physical warehouse for the organization."""
    return await warehouse_service.create_warehouse(db, current_user.organization_id, payload)


@router.get(
    "",
    response_model=List[WarehouseResponse],
    summary="List organization warehouses",
)
async def list_warehouses_endpoint(
    is_active: Optional[bool] = Query(None, description="Filter by active status"),
    current_user: User = Depends(READ_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Retrieve all warehouses belonging to the current organization."""
    return await warehouse_service.get_warehouses(db, current_user.organization_id, is_active=is_active)


@router.get(
    "/{id}",
    response_model=WarehouseResponse,
    summary="Get warehouse details",
)
async def get_warehouse_endpoint(
    id: uuid.UUID,
    current_user: User = Depends(READ_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Retrieve a single warehouse by ID."""
    return await warehouse_service.get_warehouse_by_id(db, id, current_user.organization_id)


@router.patch(
    "/{id}",
    response_model=WarehouseResponse,
    summary="Update warehouse details",
)
async def update_warehouse_endpoint(
    id: uuid.UUID,
    payload: WarehouseUpdate,
    current_user: User = Depends(WRITE_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Update warehouse attributes (name, code, address, active status)."""
    return await warehouse_service.update_warehouse(db, id, current_user.organization_id, payload)


@router.delete(
    "/{id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete warehouse",
)
async def delete_warehouse_endpoint(
    id: uuid.UUID,
    current_user: User = Depends(WRITE_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Safely delete warehouse if it contains no chambers."""
    await warehouse_service.delete_warehouse(db, id, current_user.organization_id)


@router.get(
    "/{warehouse_id}/tree",
    response_model=WarehouseTreeResponse,
    summary="Get complete nested warehouse tree",
)
async def get_warehouse_tree_endpoint(
    warehouse_id: uuid.UUID,
    current_user: User = Depends(READ_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """
    Retrieve the entire hierarchy of a warehouse:
    Warehouse -> Chambers -> Floors -> Storage Slots
    """
    return await warehouse_service.get_warehouse_tree(db, warehouse_id, current_user.organization_id)


# ============================================================================
# Nested Chamber Sub-endpoints
# ============================================================================

@router.post(
    "/{warehouse_id}/chambers",
    response_model=ChamberResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create chamber in warehouse",
)
async def create_chamber_in_warehouse_endpoint(
    warehouse_id: uuid.UUID,
    payload: ChamberCreate,
    current_user: User = Depends(WRITE_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Create a cold storage chamber under a warehouse."""
    return await warehouse_service.create_chamber(db, warehouse_id, current_user.organization_id, payload)


@router.get(
    "/{warehouse_id}/chambers",
    response_model=List[ChamberResponse],
    summary="List chambers in warehouse",
)
async def list_chambers_in_warehouse_endpoint(
    warehouse_id: uuid.UUID,
    current_user: User = Depends(READ_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """List all chambers under a warehouse."""
    return await warehouse_service.get_chambers_by_warehouse(db, warehouse_id, current_user.organization_id)

