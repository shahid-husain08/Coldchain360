import uuid
from datetime import date
from typing import Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.api.deps import require_roles
from app.models.organization import User
from app.models.enums import UserRole, BookingStatus
from app.schemas.booking import (
    BookingCreate,
    BookingResponse,
    BookingListResponse,
)
from app.services import booking_service

router = APIRouter()

READ_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER, UserRole.STAFF)
WRITE_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER)


# ============================================================================
# Booking Management Endpoints
# ============================================================================

@router.post(
    "",
    response_model=BookingResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create advance booking and reserve capacity",
    description="Reserve capacity across one or more storage slots without creating physical inventory.",
)
async def create_booking_endpoint(
    payload: BookingCreate,
    current_user: User = Depends(WRITE_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Create a customer capacity reservation."""
    return await booking_service.create_booking(
        db,
        current_user.organization_id,
        current_user.id,
        payload
    )


@router.get(
    "",
    response_model=BookingListResponse,
    summary="List and filter bookings",
    description="Retrieve paginated list of bookings with multi-attribute filtering. Scoped to caller's organization.",
)
async def list_bookings_endpoint(
    customer_id: Optional[uuid.UUID] = Query(None, description="Filter by customer ID"),
    warehouse_id: Optional[uuid.UUID] = Query(None, description="Filter by warehouse ID"),
    status: Optional[BookingStatus] = Query(None, description="Filter by booking lifecycle status"),
    commodity: Optional[str] = Query(None, description="Filter by commodity substring"),
    booking_number: Optional[str] = Query(None, description="Filter by booking reference number"),
    arrival_date_from: Optional[date] = Query(None, description="Expected arrival date on or after"),
    arrival_date_to: Optional[date] = Query(None, description="Expected arrival date on or before"),
    limit: int = Query(20, ge=1, le=100, description="Items per page"),
    offset: int = Query(0, ge=0, description="Offset index for pagination"),
    current_user: User = Depends(READ_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """List bookings matching criteria."""
    items, total = await booking_service.get_bookings(
        db,
        current_user.organization_id,
        customer_id=customer_id,
        warehouse_id=warehouse_id,
        booking_status=status,
        commodity=commodity,
        booking_number=booking_number,
        arrival_date_from=arrival_date_from,
        arrival_date_to=arrival_date_to,
        limit=limit,
        offset=offset,
    )
    return BookingListResponse(items=items, total=total, limit=limit, offset=offset)


@router.get(
    "/{id}",
    response_model=BookingResponse,
    summary="Get booking details",
    description="Retrieve full details for a booking including slot allocations. Returns 404 if not found or cross-tenant.",
)
async def get_booking_endpoint(
    id: uuid.UUID,
    current_user: User = Depends(READ_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Fetch booking by ID."""
    return await booking_service.get_booking_by_id(db, id, current_user.organization_id)


@router.post(
    "/{id}/confirm",
    response_model=BookingResponse,
    summary="Confirm pending booking",
    description="Transition booking from PENDING to CONFIRMED. Verifies booking has not reached its expiration timestamp.",
)
async def confirm_booking_endpoint(
    id: uuid.UUID,
    current_user: User = Depends(WRITE_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Confirm a pending reservation."""
    return await booking_service.confirm_booking(db, id, current_user.organization_id)


@router.post(
    "/{id}/cancel",
    response_model=BookingResponse,
    summary="Cancel booking and release capacity",
    description="Transition PENDING or CONFIRMED booking to CANCELLED. Immediately releases reserved capacity while preserving allocation history.",
)
async def cancel_booking_endpoint(
    id: uuid.UUID,
    current_user: User = Depends(WRITE_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Cancel booking and release reserved slot capacity."""
    return await booking_service.cancel_booking(db, id, current_user.organization_id)


@router.post(
    "/{id}/expire",
    response_model=BookingResponse,
    summary="Expire eligible pending booking",
    description="Expire an eligible PENDING booking if its expires_at timestamp has passed in server-side UTC time.",
)
async def expire_booking_endpoint(
    id: uuid.UUID,
    current_user: User = Depends(WRITE_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Expire an eligible pending booking whose expires_at timestamp has passed."""
    return await booking_service.expire_booking(db, id, current_user.organization_id)

