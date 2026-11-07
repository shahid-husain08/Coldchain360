import uuid
from datetime import date
from typing import Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.api.deps import get_current_user, require_roles
from app.models.organization import User
from app.models.enums import UserRole, BillableEventType, BillableEventStatus
from app.schemas.billing import BillableEventRead, BillableEventList
from app.services import billing_event_service

router = APIRouter()


@router.get(
    "",
    response_model=BillableEventList,
    summary="List Billable Events",
)
async def list_billable_events_endpoint(
    customer_id: Optional[uuid.UUID] = Query(None, description="Filter by customer ID"),
    event_type: Optional[BillableEventType] = Query(None, description="Filter by event type"),
    status: Optional[BillableEventStatus] = Query(None, description="Filter by status"),
    start_date: Optional[date] = Query(None, description="Filter by start date (inclusive)"),
    end_date: Optional[date] = Query(None, description="Filter by end date (inclusive)"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    List immutable billable events scoped to the organization.
    CUSTOMER role is strictly sandboxed to their own customer ID.
    Internal roles (OWNER, WAREHOUSE_MANAGER, STAFF) can view all customer events.
    """
    target_customer_id = customer_id
    if current_user.role == UserRole.CUSTOMER:
        target_customer_id = current_user.customer_id

    result = await billing_event_service.list_billable_events(
        db=db,
        org_id=current_user.organization_id,
        customer_id=target_customer_id,
        event_type=event_type,
        status=status,
        start_date=start_date,
        end_date=end_date,
        skip=skip,
        limit=limit,
    )
    return BillableEventList(items=result["items"], total=result["total"])


@router.get(
    "/{event_id}",
    response_model=BillableEventRead,
    summary="Get Billable Event Detail",
)
async def get_billable_event_endpoint(
    event_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Fetch a single billable event by ID.
    CUSTOMER role is verified to own the target event.
    """
    event = await billing_event_service.get_billable_event(
        db=db,
        org_id=current_user.organization_id,
        event_id=event_id,
    )
    if current_user.role == UserRole.CUSTOMER and event.customer_id != current_user.customer_id:
        from fastapi import HTTPException
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Billable event not found.",
        )
    return event
