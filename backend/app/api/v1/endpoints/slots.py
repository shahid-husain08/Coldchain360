import uuid
from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.api.deps import require_roles
from app.models.organization import User
from app.models.enums import UserRole
from app.schemas.warehouse import (
    StorageSlotUpdate,
    StorageSlotResponse,
)
from app.services import warehouse_service

router = APIRouter()

READ_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER, UserRole.STAFF)
WRITE_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER)


# ============================================================================
# Storage Slot Detail / Update / Delete Endpoints
# ============================================================================

@router.get(
    "/{id}",
    response_model=StorageSlotResponse,
    summary="Get storage slot details",
)
async def get_slot_endpoint(
    id: uuid.UUID,
    current_user: User = Depends(READ_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Retrieve single storage slot details."""
    return await warehouse_service.get_slot_by_id(db, id, current_user.organization_id)


@router.patch(
    "/{id}",
    response_model=StorageSlotResponse,
    summary="Update storage slot details",
)
async def update_slot_endpoint(
    id: uuid.UUID,
    payload: StorageSlotUpdate,
    current_user: User = Depends(WRITE_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Update storage slot attributes (name, code, capacity, status) with capacity validation."""
    return await warehouse_service.update_slot(db, id, current_user.organization_id, payload)


@router.delete(
    "/{id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete storage slot",
)
async def delete_slot_endpoint(
    id: uuid.UUID,
    current_user: User = Depends(WRITE_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Safely delete storage slot if it has no associated inventory batches, bookings, or movements."""
    await warehouse_service.delete_slot(db, id, current_user.organization_id)

