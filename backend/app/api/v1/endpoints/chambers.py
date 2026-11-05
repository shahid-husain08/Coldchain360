import uuid
from typing import List
from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.api.deps import require_roles
from app.models.organization import User
from app.models.enums import UserRole
from app.schemas.warehouse import (
    ChamberUpdate,
    ChamberResponse,
    FloorCreate,
    FloorResponse,
)
from app.services import warehouse_service

router = APIRouter()

READ_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER, UserRole.STAFF)
WRITE_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER)


# ============================================================================
# Chamber Detail / Update / Delete Endpoints
# ============================================================================

@router.get(
    "/{id}",
    response_model=ChamberResponse,
    summary="Get chamber details",
)
async def get_chamber_endpoint(
    id: uuid.UUID,
    current_user: User = Depends(READ_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Retrieve single chamber details."""
    return await warehouse_service.get_chamber_by_id(db, id, current_user.organization_id)


@router.patch(
    "/{id}",
    response_model=ChamberResponse,
    summary="Update chamber details",
)
async def update_chamber_endpoint(
    id: uuid.UUID,
    payload: ChamberUpdate,
    current_user: User = Depends(WRITE_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Update chamber attributes (name, code, capacity, unit, status)."""
    return await warehouse_service.update_chamber(db, id, current_user.organization_id, payload)


@router.delete(
    "/{id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete chamber",
)
async def delete_chamber_endpoint(
    id: uuid.UUID,
    current_user: User = Depends(WRITE_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Safely delete chamber if it contains no floors."""
    await warehouse_service.delete_chamber(db, id, current_user.organization_id)


# ============================================================================
# Nested Floor Sub-endpoints
# ============================================================================

@router.post(
    "/{chamber_id}/floors",
    response_model=FloorResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create floor in chamber",
)
async def create_floor_in_chamber_endpoint(
    chamber_id: uuid.UUID,
    payload: FloorCreate,
    current_user: User = Depends(WRITE_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Create a floor under a chamber with concurrency-safe capacity validation."""
    return await warehouse_service.create_floor(db, chamber_id, current_user.organization_id, payload)


@router.get(
    "/{chamber_id}/floors",
    response_model=List[FloorResponse],
    summary="List floors in chamber",
)
async def list_floors_in_chamber_endpoint(
    chamber_id: uuid.UUID,
    current_user: User = Depends(READ_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """List all floors in a chamber."""
    return await warehouse_service.get_floors_by_chamber(db, chamber_id, current_user.organization_id)

