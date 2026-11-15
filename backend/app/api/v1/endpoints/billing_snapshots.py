import uuid
from datetime import date
from typing import Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.api.deps import get_current_user, require_roles
from app.models.organization import User
from app.models.enums import UserRole
from app.schemas.billing import (
    DailyStorageSnapshotList,
    DailyStorageSnapshotGenerateRequest,
    DailyStorageSnapshotRangeRequest,
    SnapshotGenerationResultSchema,
    SnapshotRangeResultSchema,
    InventoryReconciliationResultSchema,
)
from app.services.daily_snapshot_service import DailyStorageSnapshotService

router = APIRouter()

STAFF_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER, UserRole.STAFF)
MANAGER_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER)


@router.get(
    "",
    response_model=DailyStorageSnapshotList,
    summary="List Daily Storage Snapshots",
)
async def list_daily_storage_snapshots_endpoint(
    customer_id: Optional[uuid.UUID] = Query(None, description="Filter by customer ID"),
    warehouse_id: Optional[uuid.UUID] = Query(None, description="Filter by warehouse ID"),
    batch_id: Optional[uuid.UUID] = Query(None, description="Filter by batch ID"),
    start_date: Optional[date] = Query(None, description="Filter by start date (inclusive)"),
    end_date: Optional[date] = Query(None, description="Filter by end date (inclusive)"),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    List physical daily closing storage snapshots within the tenant organization.
    CUSTOMER role is strictly sandboxed to their own customer ID.
    Internal roles can view all customer snapshots.
    """
    target_customer_id = customer_id
    if current_user.role == UserRole.CUSTOMER:
        target_customer_id = current_user.customer_id

    result = await DailyStorageSnapshotService.list_daily_storage_snapshots(
        db=db,
        org_id=current_user.organization_id,
        customer_id=target_customer_id,
        warehouse_id=warehouse_id,
        batch_id=batch_id,
        start_date=start_date,
        end_date=end_date,
        skip=skip,
        limit=limit,
    )
    return DailyStorageSnapshotList(items=result["items"], total=result["total"])


@router.post(
    "/generate",
    response_model=SnapshotGenerationResultSchema,
    summary="Generate Daily Storage Snapshots for Business Date",
    dependencies=[Depends(STAFF_ROLES)],
)
async def generate_snapshots_endpoint(
    payload: DailyStorageSnapshotGenerateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Generate or update daily physical closing snapshots for all active batches on the given business date.
    Reconstructs balances from the append-only movement ledger.
    Protected against modifying snapshots that belong to FINALIZED billing runs.
    """
    result = await DailyStorageSnapshotService.generate_snapshots_for_date(
        db=db,
        org_id=current_user.organization_id,
        business_date=payload.business_date,
        user_id=current_user.id,
        warehouse_id=payload.warehouse_id,
        customer_id=payload.customer_id,
        batch_id=payload.batch_id,
        tz_name=payload.tz_name,
        force_recalculate=payload.force_recalculate,
    )
    await db.commit()
    return result


@router.post(
    "/generate-range",
    response_model=SnapshotRangeResultSchema,
    summary="Generate Daily Storage Snapshots over Date Range",
    dependencies=[Depends(MANAGER_ROLES)],
)
async def generate_snapshots_range_endpoint(
    payload: DailyStorageSnapshotRangeRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Generate daily storage snapshots across a bounded date range [start_date, end_date].
    Processes chronological day-by-day.
    """
    result = await DailyStorageSnapshotService.generate_snapshots_for_range(
        db=db,
        org_id=current_user.organization_id,
        start_date=payload.start_date,
        end_date=payload.end_date,
        user_id=current_user.id,
        warehouse_id=payload.warehouse_id,
        customer_id=payload.customer_id,
        tz_name=payload.tz_name,
        force_recalculate=payload.force_recalculate,
        commit_per_date=True,
    )
    return result


@router.post(
    "/reconcile",
    response_model=InventoryReconciliationResultSchema,
    summary="Reconcile Reconstructed Balances Against Physical Stock",
    dependencies=[Depends(MANAGER_ROLES)],
)
async def reconcile_inventory_endpoint(
    evaluation_date: Optional[date] = Query(None, description="Date to evaluate (defaults to today)"),
    warehouse_id: Optional[uuid.UUID] = Query(None, description="Filter by warehouse ID"),
    customer_id: Optional[uuid.UUID] = Query(None, description="Filter by customer ID"),
    tz_name: str = Query("Asia/Kolkata", description="Timezone name"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Reconcile reconstructed stock movement balances against current physical inventory (BatchLocation and InventoryBatch).
    Reports any variances.
    """
    result = await DailyStorageSnapshotService.reconcile_current_inventory(
        db=db,
        org_id=current_user.organization_id,
        business_date=evaluation_date,
        warehouse_id=warehouse_id,
        customer_id=customer_id,
        tz_name=tz_name,
    )
    return result

