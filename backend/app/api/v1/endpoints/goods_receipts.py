import uuid
from datetime import date
from typing import Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.api.deps import require_roles
from app.models.organization import User
from app.models.enums import UserRole, GoodsReceiptStatus
from app.schemas.goods_receipt import (
    GoodsReceiptCreate,
    GoodsReceiptUpdate,
    GoodsReceiptResponse,
    GoodsReceiptListResponse,
)
from app.services import goods_receipt_service

router = APIRouter()

READ_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER, UserRole.STAFF)
WRITE_DRAFT_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER, UserRole.STAFF)
APPROVE_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER)


# ============================================================================
# Goods Receipt Endpoints
# ============================================================================

@router.post(
    "",
    response_model=GoodsReceiptResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create draft Goods Receipt Note (GRN)",
    description=(
        "Create a new draft GRN recording physical vehicle weighbridge scale and tally lines. "
        "Does NOT create physical inventory batches or stock movements until approved."
    ),
)
async def create_goods_receipt_endpoint(
    payload: GoodsReceiptCreate,
    current_user: User = Depends(WRITE_DRAFT_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Create a draft Goods Receipt Note."""
    return await goods_receipt_service.create_goods_receipt(
        db,
        current_user.organization_id,
        current_user.id,
        payload,
    )


@router.get(
    "",
    response_model=GoodsReceiptListResponse,
    summary="List and filter Goods Receipts",
    description="Retrieve paginated list of Goods Receipts with multi-attribute filtering scoped to tenant.",
)
async def list_goods_receipts_endpoint(
    customer_id: Optional[uuid.UUID] = Query(None, description="Filter by delivering customer ID"),
    warehouse_id: Optional[uuid.UUID] = Query(None, description="Filter by warehouse ID"),
    booking_id: Optional[uuid.UUID] = Query(None, description="Filter by linked booking ID"),
    status: Optional[GoodsReceiptStatus] = Query(None, description="Filter by GRN lifecycle status"),
    grn_number: Optional[str] = Query(None, description="Filter by GRN sequence number"),
    vehicle_number: Optional[str] = Query(None, description="Filter by transport vehicle registration"),
    date_from: Optional[date] = Query(None, description="Receipt date on or after"),
    date_to: Optional[date] = Query(None, description="Receipt date on or before"),
    limit: int = Query(20, ge=1, le=100, description="Items per page"),
    offset: int = Query(0, ge=0, description="Offset index for pagination"),
    current_user: User = Depends(READ_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """List Goods Receipts matching search criteria."""
    items, total = await goods_receipt_service.get_goods_receipts(
        db,
        current_user.organization_id,
        customer_id=customer_id,
        warehouse_id=warehouse_id,
        booking_id=booking_id,
        receipt_status=status,
        grn_number=grn_number,
        vehicle_number=vehicle_number,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )
    return GoodsReceiptListResponse(items=items, total=total, limit=limit, offset=offset)


@router.get(
    "/{id}",
    response_model=GoodsReceiptResponse,
    summary="Get Goods Receipt details",
    description="Retrieve full details for a Goods Receipt including tally lines. Returns 404 if not found or cross-tenant.",
)
async def get_goods_receipt_endpoint(
    id: uuid.UUID,
    current_user: User = Depends(READ_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Fetch Goods Receipt by ID."""
    return await goods_receipt_service.get_goods_receipt_by_id(db, id, current_user.organization_id)


@router.patch(
    "/{id}",
    response_model=GoodsReceiptResponse,
    summary="Update draft Goods Receipt",
    description="Update mutable details or tally lines on a DRAFT Goods Receipt. Forbidden once approved/rejected/cancelled.",
)
async def update_goods_receipt_endpoint(
    id: uuid.UUID,
    payload: GoodsReceiptUpdate,
    current_user: User = Depends(WRITE_DRAFT_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Update eligible draft Goods Receipt."""
    return await goods_receipt_service.update_goods_receipt(
        db,
        id,
        current_user.organization_id,
        payload,
    )


@router.post(
    "/{id}/approve",
    response_model=GoodsReceiptResponse,
    summary="Approve Goods Receipt and record physical inward inventory",
    description=(
        "Execute atomic ten-step inward approval sequence. Converts reservations to physical stock, "
        "generates inventory batches and batch locations, appends immutable INWARD stock movements, "
        "and updates booking progress. Restricted to OWNER and WAREHOUSE_MANAGER."
    ),
)
async def approve_goods_receipt_endpoint(
    id: uuid.UUID,
    current_user: User = Depends(APPROVE_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Approve GRN and record physical inward stock."""
    return await goods_receipt_service.approve_goods_receipt(
        db,
        id,
        current_user.organization_id,
        current_user.id,
    )


@router.post(
    "/{id}/reject",
    response_model=GoodsReceiptResponse,
    summary="Reject draft Goods Receipt",
    description="Transition DRAFT Goods Receipt to REJECTED. Restricted to OWNER and WAREHOUSE_MANAGER.",
)
async def reject_goods_receipt_endpoint(
    id: uuid.UUID,
    current_user: User = Depends(APPROVE_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Reject a draft Goods Receipt."""
    return await goods_receipt_service.reject_goods_receipt(
        db,
        id,
        current_user.organization_id,
        current_user.id,
    )


@router.post(
    "/{id}/cancel",
    response_model=GoodsReceiptResponse,
    summary="Cancel draft Goods Receipt",
    description="Transition DRAFT Goods Receipt to CANCELLED. Restricted to OWNER and WAREHOUSE_MANAGER.",
)
async def cancel_goods_receipt_endpoint(
    id: uuid.UUID,
    current_user: User = Depends(APPROVE_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Cancel a draft Goods Receipt."""
    return await goods_receipt_service.cancel_goods_receipt(
        db,
        id,
        current_user.organization_id,
        current_user.id,
    )
