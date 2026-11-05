import uuid
from typing import Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.api.deps import require_roles
from app.models.organization import User
from app.models.enums import UserRole, BatchStatus, PhysicalCountStatus, StockMovementType
from app.schemas.inventory import (
    StockTransferCreate,
    StockTransferResponse,
    StockAdjustmentCreate,
    StockAdjustmentResponse,
    BatchStatusUpdate,
    BatchStatusLogResponse,
    BatchStatusHistoryResponse,
    PhysicalStockCountCreate,
    PhysicalStockCountResponse,
    PhysicalStockCountListResponse,
    SlotInventoryResponse,
    WarehouseInventorySummaryResponse,
    InventorySummaryResponse,
    BatchResponse,
    BatchListResponse,
    StockMovementListResponse,
)
from app.services import inventory_service

router = APIRouter()

READ_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER, UserRole.STAFF)
STAFF_OP_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER, UserRole.STAFF)
MANAGER_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER)


# ============================================================================
# Inventory Visibility & Hierarchical Summary
# ============================================================================

@router.get(
    "/summary",
    response_model=InventorySummaryResponse,
    summary="Get hierarchical inventory summary",
    description="Retrieve organization-level and warehouse-level inventory aggregations with capacity accounting.",
)
async def get_inventory_summary_endpoint(
    warehouse_id: Optional[uuid.UUID] = Query(None, description="Optional warehouse ID filter"),
    current_user: User = Depends(READ_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Retrieve top-level inventory summary for the tenant."""
    return await inventory_service.get_inventory_summary(
        db,
        current_user.organization_id,
        warehouse_id=warehouse_id,
    )


@router.get(
    "/warehouses/{warehouse_id}",
    response_model=WarehouseInventorySummaryResponse,
    summary="Get warehouse inventory tree",
    description="Rollup inventory across an entire warehouse: Chamber -> Floor -> Slot -> Batch.",
)
async def get_warehouse_inventory_endpoint(
    warehouse_id: uuid.UUID,
    current_user: User = Depends(READ_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Retrieve full warehouse inventory tree and capacity rollup."""
    return await inventory_service.get_warehouse_inventory(
        db,
        current_user.organization_id,
        warehouse_id=warehouse_id,
    )


@router.get(
    "/slots/{slot_id}",
    response_model=SlotInventoryResponse,
    summary="Get storage slot inventory details",
    description="Retrieve fine-grained inventory balance, unclamped capacity accounting, and batches inside a slot.",
)
async def get_slot_inventory_endpoint(
    slot_id: uuid.UUID,
    current_user: User = Depends(READ_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Retrieve slot-level inventory balance and capacity accounting."""
    return await inventory_service.get_slot_inventory(
        db,
        current_user.organization_id,
        slot_id=slot_id,
    )


# ============================================================================
# Produce Batches
# ============================================================================

@router.get(
    "/batches",
    response_model=BatchListResponse,
    summary="List and filter inventory batches",
    description="Search produce batches with multi-attribute filtering (customer, commodity, status, warehouse).",
)
async def list_batches_endpoint(
    customer_id: Optional[uuid.UUID] = Query(None, description="Filter by customer ID"),
    commodity: Optional[str] = Query(None, description="Filter by commodity name"),
    status: Optional[BatchStatus] = Query(None, description="Filter by batch status"),
    warehouse_id: Optional[uuid.UUID] = Query(None, description="Filter by warehouse ID"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(READ_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """List inventory batches with pagination."""
    return await inventory_service.get_batches(
        db,
        current_user.organization_id,
        customer_id=customer_id,
        commodity=commodity,
        status_filter=status,
        warehouse_id=warehouse_id,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/batches/{batch_id}",
    response_model=BatchResponse,
    summary="Get inventory batch details",
    description="Retrieve full batch metadata and physical slot distribution.",
)
async def get_batch_endpoint(
    batch_id: uuid.UUID,
    current_user: User = Depends(READ_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Get single batch details."""
    return await inventory_service.get_batch_by_id(
        db,
        current_user.organization_id,
        batch_id=batch_id,
    )


@router.patch(
    "/batches/{batch_id}/status",
    response_model=BatchStatusLogResponse,
    summary="Update batch status",
    description="Transition produce lot status (ACTIVE, QUARANTINE, DAMAGED) with mandatory audit reason.",
)
async def update_batch_status_endpoint(
    batch_id: uuid.UUID,
    payload: BatchStatusUpdate,
    current_user: User = Depends(MANAGER_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Transition batch status (Manager/Owner only)."""
    return await inventory_service.update_batch_status(
        db,
        current_user.organization_id,
        current_user.id,
        batch_id,
        payload,
    )


@router.get(
    "/batches/{batch_id}/status-history",
    response_model=BatchStatusHistoryResponse,
    summary="Get batch status history",
    description="Retrieve append-only audit trail of batch status transitions.",
)
async def get_batch_status_history_endpoint(
    batch_id: uuid.UUID,
    current_user: User = Depends(READ_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Get batch status history."""
    return await inventory_service.get_batch_status_history(
        db,
        current_user.organization_id,
        batch_id,
    )


# ============================================================================
# Inter-Slot Stock Transfers
# ============================================================================

@router.post(
    "/transfers",
    response_model=StockTransferResponse,
    status_code=status.HTTP_200_OK,
    summary="Execute internal stock transfer",
    description="Move physical stock between slots within the same warehouse. Logs a single TRANSFER movement.",
)
async def transfer_stock_endpoint(
    payload: StockTransferCreate,
    current_user: User = Depends(STAFF_OP_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Execute inter-slot stock transfer."""
    return await inventory_service.execute_stock_transfer(
        db,
        current_user.organization_id,
        current_user.id,
        payload,
    )


# ============================================================================
# Stock Adjustments
# ============================================================================

@router.post(
    "/adjustments",
    response_model=StockAdjustmentResponse,
    status_code=status.HTTP_200_OK,
    summary="Execute stock adjustment",
    description="Execute authorized positive or negative stock adjustment on a slot with mandatory reason.",
)
async def adjust_stock_endpoint(
    payload: StockAdjustmentCreate,
    current_user: User = Depends(MANAGER_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Execute authorized stock adjustment (Manager/Owner only)."""
    return await inventory_service.execute_stock_adjustment(
        db,
        current_user.organization_id,
        current_user.id,
        payload,
    )


# ============================================================================
# Physical Stock Counts & Reconciliation
# ============================================================================

@router.post(
    "/stock-counts",
    response_model=PhysicalStockCountResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record physical stock count audit",
    description="Create a new physical count record with snapshot expected quantity and observed variance.",
)
async def create_stock_count_endpoint(
    payload: PhysicalStockCountCreate,
    current_user: User = Depends(STAFF_OP_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Record physical stock count audit."""
    return await inventory_service.create_physical_stock_count(
        db,
        current_user.organization_id,
        current_user.id,
        payload,
    )


@router.get(
    "/stock-counts",
    response_model=PhysicalStockCountListResponse,
    summary="List physical stock counts",
    description="Retrieve paginated physical stock count audits with status and warehouse filters.",
)
async def list_stock_counts_endpoint(
    warehouse_id: Optional[uuid.UUID] = Query(None, description="Filter by warehouse ID"),
    status: Optional[PhysicalCountStatus] = Query(None, description="Filter by count status"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(READ_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """List physical stock count records."""
    return await inventory_service.get_physical_stock_counts(
        db,
        current_user.organization_id,
        warehouse_id=warehouse_id,
        status_filter=status,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/stock-counts/{count_id}/post",
    response_model=PhysicalStockCountResponse,
    summary="Post physical stock count reconciliation",
    description=(
        "Approve and reconcile physical count variance into the stock ledger. "
        "Strictly verifies that physical balance has not moved since snapshot (rejects stale counts with 409 Conflict)."
    ),
)
async def post_stock_count_endpoint(
    count_id: uuid.UUID,
    current_user: User = Depends(MANAGER_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Approve and post stock count reconciliation (Manager/Owner only)."""
    return await inventory_service.post_physical_stock_count(
        db,
        current_user.organization_id,
        current_user.id,
        count_id,
    )


@router.post(
    "/stock-counts/{count_id}/reject",
    response_model=PhysicalStockCountResponse,
    summary="Reject physical stock count",
    description="Reject a physical stock count audit without altering inventory balances.",
)
async def reject_stock_count_endpoint(
    count_id: uuid.UUID,
    current_user: User = Depends(MANAGER_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Reject physical stock count audit (Manager/Owner only)."""
    return await inventory_service.reject_physical_stock_count(
        db,
        current_user.organization_id,
        current_user.id,
        count_id,
    )


# ============================================================================
# Stock Movement Ledger
# ============================================================================

@router.get(
    "/movements",
    response_model=StockMovementListResponse,
    summary="List stock movement ledger entries",
    description="Query immutable audit log of all physical inventory movements (INWARD, TRANSFER, ADJUSTMENT).",
)
async def list_stock_movements_endpoint(
    batch_id: Optional[uuid.UUID] = Query(None, description="Filter by batch ID"),
    movement_type: Optional[StockMovementType] = Query(None, description="Filter by movement type"),
    slot_id: Optional[uuid.UUID] = Query(None, description="Filter by storage slot ID"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(READ_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """List physical stock movements ledger entries."""
    return await inventory_service.get_stock_movements(
        db,
        current_user.organization_id,
        batch_id=batch_id,
        movement_type=movement_type,
        slot_id=slot_id,
        limit=limit,
        offset=offset,
    )
