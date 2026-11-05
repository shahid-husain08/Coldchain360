import uuid
from typing import List
from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.api.deps import require_roles
from app.models.organization import User
from app.models.enums import UserRole
from app.schemas.warehouse import (
    FloorUpdate,
    FloorResponse,
    StorageSlotCreate,
    StorageSlotResponse,
)
from app.services import warehouse_service

router = APIRouter()

READ_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER, UserRole.STAFF)
WRITE_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER)


# ============================================================================
# Floor Detail / Update / Delete Endpoints
# ============================================================================

@router.get(
    "/{id}",
    response_model=FloorResponse,
    summary="Get floor details",
)
async def get_floor_endpoint(
    id: uuid.UUID,
    current_user: User = Depends(READ_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Retrieve single floor details."""
    return await warehouse_service.get_floor_by_id(db, id, current_user.organization_id)


@router.patch(
    "/{id}",
    response_model=FloorResponse,
    summary="Update floor details",
)
async def update_floor_endpoint(
    id: uuid.UUID,
    payload: FloorUpdate,
    current_user: User = Depends(WRITE_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Update floor attributes (name, floor_number, capacity, unit) with capacity validation."""
    return await warehouse_service.update_floor(db, id, current_user.organization_id, payload)


@router.delete(
    "/{id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete floor",
)
async def delete_floor_endpoint(
    id: uuid.UUID,
    current_user: User = Depends(WRITE_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Safely delete floor if it contains no slots."""
    await warehouse_service.delete_floor(db, id, current_user.organization_id)


# ============================================================================
# Nested Slot Sub-endpoints
# ============================================================================

@router.post(
    "/{floor_id}/slots",
    response_model=StorageSlotResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create storage slot on floor",
)
async def create_slot_on_floor_endpoint(
    floor_id: uuid.UUID,
    payload: StorageSlotCreate,
    current_user: User = Depends(WRITE_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Create a storage slot on a floor with concurrency-safe capacity validation."""
    return await warehouse_service.create_slot(db, floor_id, current_user.organization_id, payload)


@router.get(
    "/{floor_id}/slots",
    response_model=List[StorageSlotResponse],
    summary="List storage slots on floor",
)
async def list_slots_on_floor_endpoint(
    floor_id: uuid.UUID,
    current_user: User = Depends(READ_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """List all storage slots on a floor."""
    return await warehouse_service.get_slots_by_floor(db, floor_id, current_user.organization_id)

