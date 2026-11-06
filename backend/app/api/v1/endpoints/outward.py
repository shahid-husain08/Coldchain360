import uuid
from typing import Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.api.deps import require_roles
from app.models.organization import User
from app.models.enums import (
    UserRole,
    OutwardOrderStatus,
    DispatchStatus,
    GatePassStatus,
)
from app.schemas.outward import (
    OutwardOrderCreate,
    OutwardOrderResponse,
    OutwardOrderListResponse,
    OutwardDispatchCreate,
    OutwardDispatchResponse,
    OutwardDispatchListResponse,
    ConfirmPickRequest,
    DispatchLogisticsUpdate,
    PickSheetResponse,
    DispatchReturnCreate,
    GatePassResponse,
    GatePassListResponse,
    GatePassExitRequest,
    GatePassCancelRequest,
)
from app.services import outward_service

# Routers
orders_router = APIRouter()
dispatches_router = APIRouter()
gate_passes_router = APIRouter()

# Role dependencies
ALL_ORDER_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER, UserRole.STAFF, UserRole.CUSTOMER)
MANAGER_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER)
STAFF_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER, UserRole.STAFF)


# ============================================================================
# Outward Order Endpoints (/api/v1/outward-orders)
# ============================================================================

@orders_router.post(
    "",
    response_model=OutwardOrderResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create draft Outward Order",
    description=(
        "Create a commercial request to withdraw produce. "
        "If called by a CUSTOMER user, customer_id is strictly auto-bound to their linked customer record."
    ),
)
async def create_outward_order_endpoint(
    payload: OutwardOrderCreate,
    current_user: User = Depends(ALL_ORDER_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Create a new draft outward withdrawal order."""
    return await outward_service.create_outward_order(
        db,
        current_user.organization_id,
        current_user.id,
        payload,
        caller_role=current_user.role,
        caller_customer_id=current_user.customer_id,
    )


@orders_router.get(
    "",
    response_model=OutwardOrderListResponse,
    summary="List Outward Orders",
    description="Retrieve paginated list of outward orders. CUSTOMER users can only view their own orders.",
)
async def list_outward_orders_endpoint(
    status: Optional[OutwardOrderStatus] = Query(None, description="Filter by order lifecycle status"),
    customer_id: Optional[uuid.UUID] = Query(None, description="Filter by customer ID (ignored for CUSTOMER role)"),
    warehouse_id: Optional[uuid.UUID] = Query(None, description="Filter by warehouse ID"),
    order_number: Optional[str] = Query(None, description="Filter by order sequence number"),
    limit: int = Query(50, ge=1, le=100, description="Items per page"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
    current_user: User = Depends(ALL_ORDER_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """List outward orders scoped to organization and customer."""
    items, total = await outward_service.list_outward_orders(
        db,
        current_user.organization_id,
        status_filter=status,
        customer_id=customer_id,
        warehouse_id=warehouse_id,
        order_number=order_number,
        limit=limit,
        offset=offset,
        caller_role=current_user.role,
        caller_customer_id=current_user.customer_id,
    )
    return OutwardOrderListResponse(items=items, total=total, limit=limit, offset=offset)


@orders_router.get(
    "/{order_id}",
    response_model=OutwardOrderResponse,
    summary="Get Outward Order Details",
    description="Retrieve detailed outward order with produce lines and fulfillment status. Returns 404 for unauthorized customer access.",
)
async def get_outward_order_detail_endpoint(
    order_id: uuid.UUID,
    current_user: User = Depends(ALL_ORDER_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Get single outward order details."""
    return await outward_service.get_outward_order_detail(
        db,
        current_user.organization_id,
        order_id,
        caller_role=current_user.role,
        caller_customer_id=current_user.customer_id,
    )


@orders_router.post(
    "/{order_id}/confirm",
    response_model=OutwardOrderResponse,
    summary="Confirm Outward Order",
    description="Manager action: locks requested quantities and enables warehouse dispatch fulfillment.",
)
async def confirm_outward_order_endpoint(
    order_id: uuid.UUID,
    current_user: User = Depends(MANAGER_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Confirm an outward order."""
    return await outward_service.confirm_outward_order(
        db,
        current_user.organization_id,
        current_user.id,
        order_id,
    )


@orders_router.post(
    "/{order_id}/cancel",
    response_model=OutwardOrderResponse,
    summary="Cancel Outward Order",
    description="Manager action: cancels an outward order. Prohibited if any active dispatches exist.",
)
async def cancel_outward_order_endpoint(
    order_id: uuid.UUID,
    current_user: User = Depends(MANAGER_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Cancel an outward order."""
    return await outward_service.cancel_outward_order(
        db,
        current_user.organization_id,
        current_user.id,
        order_id,
    )


# ============================================================================
# Outward Dispatch Endpoints (/api/v1/dispatches)
# ============================================================================

@dispatches_router.post(
    "",
    response_model=OutwardDispatchResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Outward Dispatch (Allocate Stock)",
    description=(
        "Create a dispatch shipment fulfilling confirmed order lines. "
        "Allocates stock using FIFO or explicit manual items under strict 3-level locks. "
        "Decrements Available-to-Pick without altering physical inventory."
    ),
)
async def create_outward_dispatch_endpoint(
    payload: OutwardDispatchCreate,
    current_user: User = Depends(STAFF_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Create dispatch and soft-allocate stock."""
    return await outward_service.create_outward_dispatch(
        db,
        current_user.organization_id,
        current_user.id,
        payload,
    )


@dispatches_router.get(
    "",
    response_model=OutwardDispatchListResponse,
    summary="List Outward Dispatches",
    description="Retrieve paginated dispatches with optional filtering by order, customer, warehouse, status, vehicle.",
)
async def list_outward_dispatches_endpoint(
    order_id: Optional[uuid.UUID] = Query(None, description="Filter by outward order ID"),
    customer_id: Optional[uuid.UUID] = Query(None, description="Filter by customer ID"),
    warehouse_id: Optional[uuid.UUID] = Query(None, description="Filter by warehouse ID"),
    status: Optional[DispatchStatus] = Query(None, description="Filter by dispatch status"),
    dispatch_number: Optional[str] = Query(None, description="Filter by dispatch number"),
    vehicle_number: Optional[str] = Query(None, description="Filter by vehicle registration"),
    limit: int = Query(50, ge=1, le=100, description="Items per page"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
    current_user: User = Depends(STAFF_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """List outward dispatches."""
    items, total = await outward_service.list_outward_dispatches(
        db,
        current_user.organization_id,
        order_id=order_id,
        customer_id=customer_id,
        warehouse_id=warehouse_id,
        status_filter=status,
        dispatch_number=dispatch_number,
        vehicle_number=vehicle_number,
        limit=limit,
        offset=offset,
    )
    return OutwardDispatchListResponse(items=items, total=total, limit=limit, offset=offset)


@dispatches_router.get(
    "/{dispatch_id}",
    response_model=OutwardDispatchResponse,
    summary="Get Outward Dispatch Detail",
    description="Retrieve complete dispatch details including pick tallies, logistics, weights, gate pass, and return history.",
)
async def get_outward_dispatch_detail_endpoint(
    dispatch_id: uuid.UUID,
    current_user: User = Depends(STAFF_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Get single outward dispatch details."""
    return await outward_service.get_outward_dispatch_detail(
        db,
        current_user.organization_id,
        dispatch_id,
    )


@dispatches_router.get(
    "/{dispatch_id}/pick-sheet",
    response_model=PickSheetResponse,
    summary="Get Printable Pick Sheet",
    description="Retrieve structured picking instructions ordered by chamber, floor, and storage slot. Transitions status from DRAFT to PICKING.",
)
async def get_dispatch_pick_sheet_endpoint(
    dispatch_id: uuid.UUID,
    current_user: User = Depends(STAFF_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Generate pick sheet tasks."""
    return await outward_service.generate_pick_sheet(
        db,
        current_user.organization_id,
        dispatch_id,
    )


@dispatches_router.post(
    "/{dispatch_id}/confirm-pick",
    response_model=OutwardDispatchResponse,
    summary="Confirm Pick Tallies & Release Short-Picks",
    description=(
        "Record verified physical pick tallies. "
        "Strict Rule: Any unpicked quantity (allocated - picked) is immediately released back to Available-to-Pick and order line remaining demand."
    ),
)
async def confirm_pick_endpoint(
    dispatch_id: uuid.UUID,
    payload: ConfirmPickRequest,
    current_user: User = Depends(STAFF_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Confirm pick list quantities."""
    return await outward_service.confirm_pick(
        db,
        current_user.organization_id,
        current_user.id,
        dispatch_id,
        payload,
    )


@dispatches_router.patch(
    "/{dispatch_id}/logistics",
    response_model=OutwardDispatchResponse,
    summary="Update Dispatch Logistics & Weighbridge",
    description="Record vehicle registration, driver information, dock weighbridge scale weights (gross, tare, net).",
)
async def update_dispatch_logistics_endpoint(
    dispatch_id: uuid.UUID,
    payload: DispatchLogisticsUpdate,
    current_user: User = Depends(STAFF_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Update logistics and weights."""
    return await outward_service.update_dispatch_logistics(
        db,
        current_user.organization_id,
        dispatch_id,
        payload,
    )


@dispatches_router.post(
    "/{dispatch_id}/authorize",
    response_model=OutwardDispatchResponse,
    summary="Authorize Dispatch & Issue Gate Pass",
    description=(
        "Manager authorization: atomically drops physical inventory, asserts authoritative batch balance, "
        "writes immutable OUTWARD stock movements, issues Gate Pass, and updates order fulfillment."
    ),
)
async def authorize_dispatch_endpoint(
    dispatch_id: uuid.UUID,
    current_user: User = Depends(MANAGER_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Authorize dispatch execution."""
    return await outward_service.authorize_dispatch(
        db,
        current_user.organization_id,
        current_user.id,
        dispatch_id,
    )


@dispatches_router.post(
    "/{dispatch_id}/cancel",
    response_model=OutwardDispatchResponse,
    summary="Cancel Outward Dispatch",
    description="Cancel unfinalized dispatch (DRAFT, PICKING, PICKED). Releases active reservations under row locks with zero physical movement.",
)
async def cancel_dispatch_endpoint(
    dispatch_id: uuid.UUID,
    current_user: User = Depends(MANAGER_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Cancel dispatch and release stock reservations."""
    return await outward_service.cancel_outward_dispatch(
        db,
        current_user.organization_id,
        current_user.id,
        dispatch_id,
    )


@dispatches_router.post(
    "/{dispatch_id}/return-to-stock",
    response_model=OutwardDispatchResponse,
    summary="Pre-Departure Return to Stock",
    description=(
        "Manager action: item-level return before truck departure. "
        "Enforces slot warehouse match and unit compatibility. "
        "GOOD condition restores batch; QUARANTINE/DAMAGED creates child sub-batch with lineage. "
        "Writes compensating INWARD movements and adjusts Gate Pass."
    ),
)
async def return_to_stock_endpoint(
    dispatch_id: uuid.UUID,
    payload: DispatchReturnCreate,
    current_user: User = Depends(MANAGER_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Execute item-level return-to-stock."""
    return await outward_service.return_to_stock(
        db,
        current_user.organization_id,
        current_user.id,
        dispatch_id,
        payload,
    )


# ============================================================================
# Gate Pass Endpoints (/api/v1/gate-passes)
# ============================================================================

@gate_passes_router.get(
    "",
    response_model=GatePassListResponse,
    summary="List Security Gate Passes",
    description="Retrieve paginated list of security gate passes with filters by status, warehouse, vehicle.",
)
async def list_gate_passes_endpoint(
    status: Optional[GatePassStatus] = Query(None, description="Filter by gate pass status"),
    warehouse_id: Optional[uuid.UUID] = Query(None, description="Filter by warehouse ID"),
    vehicle_number: Optional[str] = Query(None, description="Filter by vehicle registration"),
    limit: int = Query(50, ge=1, le=100, description="Items per page"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
    current_user: User = Depends(STAFF_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """List gate passes."""
    items, total = await outward_service.list_gate_passes(
        db,
        current_user.organization_id,
        status_filter=status,
        warehouse_id=warehouse_id,
        vehicle_number=vehicle_number,
        limit=limit,
        offset=offset,
    )
    return GatePassListResponse(items=items, total=total, limit=limit, offset=offset)


@gate_passes_router.get(
    "/{gate_pass_id}",
    response_model=GatePassResponse,
    summary="Get Gate Pass Details",
    description="Retrieve complete gate pass printable slip with itemized produce tallies.",
)
async def get_gate_pass_detail_endpoint(
    gate_pass_id: uuid.UUID,
    current_user: User = Depends(STAFF_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Get single gate pass printable details."""
    return await outward_service.get_gate_pass_detail(
        db,
        current_user.organization_id,
        gate_pass_id,
    )


@gate_passes_router.post(
    "/{gate_pass_id}/record-exit",
    response_model=GatePassResponse,
    summary="Record Vehicle Departure",
    description=(
        "Security guard / staff action: records departure timestamp at perimeter gate. "
        "Permanently seals gate pass (DEPARTED). Return-to-stock is permanently blocked once departed."
    ),
)
async def record_gate_pass_exit_endpoint(
    gate_pass_id: uuid.UUID,
    payload: GatePassExitRequest,
    current_user: User = Depends(STAFF_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Record physical vehicle exit at gate."""
    return await outward_service.record_gate_pass_exit(
        db,
        current_user.organization_id,
        current_user.id,
        gate_pass_id,
        payload,
    )


@gate_passes_router.post(
    "/{gate_pass_id}/cancel",
    response_model=GatePassResponse,
    summary="Cancel Gate Pass",
    description="Supervisor action: void gate pass before departure (CANCELLED_AT_GATE). Prohibited if vehicle already departed.",
)
async def cancel_gate_pass_endpoint(
    gate_pass_id: uuid.UUID,
    payload: GatePassCancelRequest,
    current_user: User = Depends(MANAGER_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Cancel gate pass."""
    return await outward_service.cancel_gate_pass(
        db,
        current_user.organization_id,
        current_user.id,
        gate_pass_id,
        payload,
    )
