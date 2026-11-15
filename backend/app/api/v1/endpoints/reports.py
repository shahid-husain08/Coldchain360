"""Reporting API endpoints for ColdChain360 Phase 3D."""
import uuid
from datetime import date
from decimal import Decimal
from typing import Optional
from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models.enums import (
    BatchStatus,
    BookingStatus,
    CapacityUnit,
    DispatchStatus,
    GoodsReceiptStatus,
    SlotStatus,
    StockMovementType,
    UserRole,
)
from app.models.organization import User
from app.schemas.reports import (
    BatchAgeingItem,
    BookingReportItem,
    CapacityReportItem,
    CurrentStockItem,
    CustomerStockItem,
    InwardHistoryItem,
    OutwardHistoryItem,
    ReportPageResponse,
    StockLedgerItem,
)
from app.services import report_service
from app.core.rate_limiter import check_export_rate_limit

router = APIRouter()

STAFF_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER, UserRole.STAFF)


@router.get(
    "/current-stock",
    response_model=ReportPageResponse[CurrentStockItem],
    summary="Current physical stock report",
    description="Paginated itemized physical stock report with unit segregation and customer topology masking.",
)
async def get_current_stock_endpoint(
    warehouse_id: Optional[uuid.UUID] = Query(None, description="Filter by warehouse facility"),
    chamber_id: Optional[uuid.UUID] = Query(None, description="Filter by cold storage chamber"),
    storage_slot_id: Optional[uuid.UUID] = Query(None, description="Filter by storage slot (internal only)"),
    customer_id: Optional[uuid.UUID] = Query(None, description="Filter by owner customer"),
    commodity: Optional[str] = Query(None, description="Filter by produce commodity name"),
    variety: Optional[str] = Query(None, description="Filter by produce variety name"),
    status: Optional[BatchStatus] = Query(None, description="Filter by batch quality status"),
    min_quantity: Optional[Decimal] = Query(None, ge=0, description="Minimum slot quantity threshold"),
    limit: int = Query(50, ge=1, le=100, description="Page size limit (1-100)"),
    offset: int = Query(0, ge=0, description="Page offset index"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Retrieve current physical produce inventory."""
    return await report_service.get_current_stock_report(
        db,
        current_user.organization_id,
        current_user,
        warehouse_id=warehouse_id,
        chamber_id=chamber_id,
        storage_slot_id=storage_slot_id,
        customer_id=customer_id,
        commodity=commodity,
        variety=variety,
        status_filter=status,
        min_quantity=min_quantity,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/warehouse-capacity",
    response_model=ReportPageResponse[CapacityReportItem],
    summary="Warehouse capacity and utilization report",
    description="Slot-level nominal, physical, reserved, and available capacity audit (internal staff only).",
)
async def get_warehouse_capacity_endpoint(
    warehouse_id: Optional[uuid.UUID] = Query(None, description="Filter by warehouse facility"),
    chamber_id: Optional[uuid.UUID] = Query(None, description="Filter by cold storage chamber"),
    floor_id: Optional[uuid.UUID] = Query(None, description="Filter by floor level"),
    slot_status: Optional[SlotStatus] = Query(None, description="Filter by slot operational status"),
    capacity_unit: Optional[CapacityUnit] = Query(None, description="Filter by capacity measurement unit"),
    only_over_capacity: bool = Query(False, description="Filter slots exceeding nominal capacity"),
    only_available: bool = Query(False, description="Filter slots with positive available capacity"),
    limit: int = Query(50, ge=1, le=100, description="Page size limit (1-100)"),
    offset: int = Query(0, ge=0, description="Page offset index"),
    current_user: User = Depends(STAFF_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Retrieve warehouse capacity and reservation utilization audit."""
    return await report_service.get_warehouse_capacity_report(
        db,
        current_user.organization_id,
        current_user,
        warehouse_id=warehouse_id,
        chamber_id=chamber_id,
        floor_id=floor_id,
        slot_status=slot_status,
        capacity_unit=capacity_unit,
        only_over_capacity=only_over_capacity,
        only_available=only_available,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/customer-stock",
    response_model=ReportPageResponse[CustomerStockItem],
    summary="Customer stock statement report",
    description="Customer-wise produce inventory statement with customer sandboxing and slot masking.",
)
async def get_customer_stock_endpoint(
    customer_id: Optional[uuid.UUID] = Query(None, description="Customer identifier (optional for staff, enforced for customer)"),
    commodity: Optional[str] = Query(None, description="Filter by produce commodity name"),
    variety: Optional[str] = Query(None, description="Filter by produce variety name"),
    status: Optional[BatchStatus] = Query(None, description="Filter by batch quality status"),
    warehouse_id: Optional[uuid.UUID] = Query(None, description="Filter by warehouse facility"),
    limit: int = Query(50, ge=1, le=100, description="Page size limit (1-100)"),
    offset: int = Query(0, ge=0, description="Page offset index"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Retrieve customer produce stock statement."""
    return await report_service.get_customer_stock_report(
        db,
        current_user.organization_id,
        current_user,
        customer_id=customer_id,
        commodity=commodity,
        variety=variety,
        status_filter=status,
        warehouse_id=warehouse_id,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/inward-history",
    response_model=ReportPageResponse[InwardHistoryItem],
    summary="Inward and Goods Receipt Note history report",
    description="Paginated historical produce receipts, vehicle arrivals, weighbridge weights, and tally lines.",
)
async def get_inward_history_endpoint(
    from_date: Optional[date] = Query(None, description="Start date filter (UTC)"),
    to_date: Optional[date] = Query(None, description="End date filter (UTC)"),
    customer_id: Optional[uuid.UUID] = Query(None, description="Customer identifier"),
    warehouse_id: Optional[uuid.UUID] = Query(None, description="Warehouse facility identifier"),
    status: Optional[GoodsReceiptStatus] = Query(None, description="Filter by GRN status"),
    commodity: Optional[str] = Query(None, description="Filter by produce commodity name"),
    vehicle_number: Optional[str] = Query(None, description="Filter by vehicle registration number"),
    limit: int = Query(50, ge=1, le=100, description="Page size limit (1-100)"),
    offset: int = Query(0, ge=0, description="Page offset index"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Retrieve inward goods receipt history."""
    return await report_service.get_inward_history_report(
        db,
        current_user.organization_id,
        current_user,
        from_date=from_date,
        to_date=to_date,
        customer_id=customer_id,
        warehouse_id=warehouse_id,
        status_filter=status,
        commodity=commodity,
        vehicle_number=vehicle_number,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/outward-history",
    response_model=ReportPageResponse[OutwardHistoryItem],
    summary="Outward and dispatch history report",
    description="Paginated historical sales dispatches, gate passes, vehicle weights, and return deductions.",
)
async def get_outward_history_endpoint(
    from_date: Optional[date] = Query(None, description="Start date filter (UTC)"),
    to_date: Optional[date] = Query(None, description="End date filter (UTC)"),
    customer_id: Optional[uuid.UUID] = Query(None, description="Customer identifier"),
    warehouse_id: Optional[uuid.UUID] = Query(None, description="Warehouse facility identifier"),
    status: Optional[DispatchStatus] = Query(None, description="Filter by dispatch status"),
    order_id: Optional[uuid.UUID] = Query(None, description="Filter by outward sales order identifier"),
    vehicle_number: Optional[str] = Query(None, description="Filter by vehicle registration number"),
    limit: int = Query(50, ge=1, le=100, description="Page size limit (1-100)"),
    offset: int = Query(0, ge=0, description="Page offset index"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Retrieve outward sales dispatch history."""
    return await report_service.get_outward_history_report(
        db,
        current_user.organization_id,
        current_user,
        from_date=from_date,
        to_date=to_date,
        customer_id=customer_id,
        warehouse_id=warehouse_id,
        status_filter=status,
        order_id=order_id,
        vehicle_number=vehicle_number,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/booking-history",
    response_model=ReportPageResponse[BookingReportItem],
    summary="Booking and reservation history report",
    description="Paginated advance capacity bookings, allocation status, and remaining reservation holds.",
)
async def get_booking_history_endpoint(
    from_date: Optional[date] = Query(None, description="Start date filter"),
    to_date: Optional[date] = Query(None, description="End date filter"),
    customer_id: Optional[uuid.UUID] = Query(None, description="Customer identifier"),
    warehouse_id: Optional[uuid.UUID] = Query(None, description="Target warehouse identifier"),
    status: Optional[BookingStatus] = Query(None, description="Filter by booking lifecycle status"),
    commodity: Optional[str] = Query(None, description="Filter by produce commodity name"),
    only_active_reservations: bool = Query(False, description="Filter only active unexpired reservation holds"),
    limit: int = Query(50, ge=1, le=100, description="Page size limit (1-100)"),
    offset: int = Query(0, ge=0, description="Page offset index"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Retrieve booking and advance capacity reservation history."""
    return await report_service.get_booking_history_report(
        db,
        current_user.organization_id,
        current_user,
        from_date=from_date,
        to_date=to_date,
        customer_id=customer_id,
        warehouse_id=warehouse_id,
        status_filter=status,
        commodity=commodity,
        only_active_reservations=only_active_reservations,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/stock-ledger",
    response_model=ReportPageResponse[StockLedgerItem],
    summary="Stock movement compliance ledger report",
    description="Paginated append-only compliance audit trail for physical inventory displacements (internal staff only).",
)
async def get_stock_ledger_endpoint(
    from_date: Optional[date] = Query(None, description="Start date filter (UTC)"),
    to_date: Optional[date] = Query(None, description="End date filter (UTC)"),
    movement_type: Optional[StockMovementType] = Query(None, description="Filter by movement type"),
    batch_id: Optional[uuid.UUID] = Query(None, description="Filter by inventory batch identifier"),
    batch_number: Optional[str] = Query(None, description="Filter by batch tracking number"),
    customer_id: Optional[uuid.UUID] = Query(None, description="Filter by batch customer owner"),
    warehouse_id: Optional[uuid.UUID] = Query(None, description="Filter by warehouse facility"),
    commodity: Optional[str] = Query(None, description="Filter by produce commodity name"),
    reference_type: Optional[str] = Query(None, description="Filter by source transaction reference type"),
    limit: int = Query(50, ge=1, le=100, description="Page size limit (1-100)"),
    offset: int = Query(0, ge=0, description="Page offset index"),
    current_user: User = Depends(STAFF_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Retrieve compliance stock movement ledger audit trail."""
    return await report_service.get_stock_ledger_report(
        db,
        current_user.organization_id,
        current_user,
        from_date=from_date,
        to_date=to_date,
        movement_type=movement_type,
        batch_id=batch_id,
        batch_number=batch_number,
        customer_id=customer_id,
        warehouse_id=warehouse_id,
        commodity=commodity,
        reference_type=reference_type,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/batch-ageing",
    response_model=ReportPageResponse[BatchAgeingItem],
    summary="Batch storage ageing report",
    description="Paginated produce inventory storage ageing analysis categorized by elapsed days in storage.",
)
async def get_batch_ageing_endpoint(
    customer_id: Optional[uuid.UUID] = Query(None, description="Filter by customer identifier"),
    warehouse_id: Optional[uuid.UUID] = Query(None, description="Filter by warehouse facility"),
    commodity: Optional[str] = Query(None, description="Filter by produce commodity name"),
    variety: Optional[str] = Query(None, description="Filter by produce variety name"),
    status: Optional[BatchStatus] = Query(None, description="Filter by batch status"),
    ageing_bracket: Optional[str] = Query(None, description="Filter by ageing bucket ('0-30', '31-60', '61-90', '91-180', '>180')"),
    min_quantity: Optional[Decimal] = Query(None, ge=0, description="Minimum batch quantity threshold"),
    limit: int = Query(50, ge=1, le=100, description="Page size limit (1-100)"),
    offset: int = Query(0, ge=0, description="Page offset index"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Retrieve batch storage ageing audit report."""
    return await report_service.get_batch_ageing_report(
        db,
        current_user.organization_id,
        current_user,
        customer_id=customer_id,
        warehouse_id=warehouse_id,
        commodity=commodity,
        variety=variety,
        status_filter=status,
        ageing_bracket=ageing_bracket,
        min_quantity=min_quantity,
        limit=limit,
        offset=offset,
    )


# ============================================================================
# Phase 3D.5: CSV Streaming Export Endpoints
# ============================================================================

@router.get(
    "/current-stock/export",
    summary="Export current physical stock report as CSV",
    description="Streams memory-bounded CSV export of current physical inventory with formula protection and customer topology masking.",
)
async def export_current_stock_endpoint(
    warehouse_id: Optional[uuid.UUID] = Query(None, description="Filter by warehouse facility"),
    chamber_id: Optional[uuid.UUID] = Query(None, description="Filter by cold storage chamber"),
    storage_slot_id: Optional[uuid.UUID] = Query(None, description="Filter by storage slot (internal only)"),
    customer_id: Optional[uuid.UUID] = Query(None, description="Filter by owner customer"),
    commodity: Optional[str] = Query(None, description="Filter by commodity name"),
    variety: Optional[str] = Query(None, description="Filter by variety name"),
    status: Optional[BatchStatus] = Query(None, description="Filter by batch status"),
    min_quantity: Optional[Decimal] = Query(None, ge=0, description="Minimum batch quantity threshold"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    _rate_limit: None = Depends(check_export_rate_limit),
):
    """Stream CSV export of physical stock inventory."""
    generator = await report_service.stream_current_stock_csv(
        db,
        current_user.organization_id,
        current_user,
        warehouse_id=warehouse_id,
        chamber_id=chamber_id,
        storage_slot_id=storage_slot_id,
        customer_id=customer_id,
        commodity=commodity,
        variety=variety,
        status_filter=status,
        min_quantity=min_quantity,
    )
    filename = report_service.generate_export_filename("current_stock")
    return StreamingResponse(
        generator,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/warehouse-capacity/export",
    summary="Export warehouse capacity utilization report as CSV",
    description="Streams memory-bounded CSV export of slot-level capacity audit (internal staff only).",
)
async def export_warehouse_capacity_endpoint(
    warehouse_id: Optional[uuid.UUID] = Query(None, description="Filter by warehouse facility"),
    chamber_id: Optional[uuid.UUID] = Query(None, description="Filter by cold storage chamber"),
    floor_id: Optional[uuid.UUID] = Query(None, description="Filter by floor level"),
    slot_status: Optional[SlotStatus] = Query(None, description="Filter by slot operational status"),
    capacity_unit: Optional[CapacityUnit] = Query(None, description="Filter by capacity measurement unit"),
    only_over_capacity: bool = Query(False, description="Filter slots exceeding nominal capacity"),
    only_available: bool = Query(False, description="Filter slots with positive available capacity"),
    current_user: User = Depends(STAFF_ROLES),
    db: AsyncSession = Depends(get_db),
    _rate_limit: None = Depends(check_export_rate_limit),
):
    """Stream CSV export of warehouse capacity and reservation utilization."""
    generator = await report_service.stream_warehouse_capacity_csv(
        db,
        current_user.organization_id,
        current_user,
        warehouse_id=warehouse_id,
        chamber_id=chamber_id,
        floor_id=floor_id,
        slot_status=slot_status,
        capacity_unit=capacity_unit,
        only_over_capacity=only_over_capacity,
        only_available=only_available,
    )
    filename = report_service.generate_export_filename("warehouse_capacity")
    return StreamingResponse(
        generator,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/customer-stock/export",
    summary="Export customer stock statement as CSV",
    description="Streams memory-bounded CSV export of customer inventory statements with topology masking.",
)
async def export_customer_stock_endpoint(
    customer_id: Optional[uuid.UUID] = Query(None, description="Filter by customer identifier"),
    commodity: Optional[str] = Query(None, description="Filter by produce commodity name"),
    variety: Optional[str] = Query(None, description="Filter by produce variety name"),
    status: Optional[BatchStatus] = Query(None, description="Filter by batch status"),
    warehouse_id: Optional[uuid.UUID] = Query(None, description="Filter by warehouse facility"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    _rate_limit: None = Depends(check_export_rate_limit),
):
    """Stream CSV export of customer stock statement."""
    generator = await report_service.stream_customer_stock_csv(
        db,
        current_user.organization_id,
        current_user,
        customer_id=customer_id,
        commodity=commodity,
        variety=variety,
        status_filter=status,
        warehouse_id=warehouse_id,
    )
    filename = report_service.generate_export_filename("customer_stock")
    return StreamingResponse(
        generator,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/inward-history/export",
    summary="Export inward / GRN history report as CSV",
    description="Streams memory-bounded CSV export of inward goods receipts with line aggregates.",
)
async def export_inward_history_endpoint(
    from_date: Optional[date] = Query(None, description="Start date filter (UTC)"),
    to_date: Optional[date] = Query(None, description="End date filter (UTC)"),
    customer_id: Optional[uuid.UUID] = Query(None, description="Filter by customer owner"),
    warehouse_id: Optional[uuid.UUID] = Query(None, description="Filter by warehouse facility"),
    status: Optional[GoodsReceiptStatus] = Query(None, description="Filter by GRN status"),
    vehicle_number: Optional[str] = Query(None, description="Filter by transport vehicle number"),
    commodity: Optional[str] = Query(None, description="Filter by produce commodity name in lines"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    _rate_limit: None = Depends(check_export_rate_limit),
):
    """Stream CSV export of inward GRN history."""
    generator = await report_service.stream_inward_history_csv(
        db,
        current_user.organization_id,
        current_user,
        from_date=from_date,
        to_date=to_date,
        customer_id=customer_id,
        warehouse_id=warehouse_id,
        status_filter=status,
        vehicle_number=vehicle_number,
        commodity=commodity,
    )
    filename = report_service.generate_export_filename("inward_history")
    return StreamingResponse(
        generator,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/outward-history/export",
    summary="Export outward / dispatch history report as CSV",
    description="Streams memory-bounded CSV export of outward dispatches with returns and gate pass audit.",
)
async def export_outward_history_endpoint(
    from_date: Optional[date] = Query(None, description="Start date filter (UTC)"),
    to_date: Optional[date] = Query(None, description="End date filter (UTC)"),
    customer_id: Optional[uuid.UUID] = Query(None, description="Filter by customer owner"),
    warehouse_id: Optional[uuid.UUID] = Query(None, description="Filter by warehouse facility"),
    status: Optional[DispatchStatus] = Query(None, description="Filter by dispatch status"),
    order_id: Optional[uuid.UUID] = Query(None, description="Filter by outward order identifier"),
    vehicle_number: Optional[str] = Query(None, description="Filter by transport vehicle number"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    _rate_limit: None = Depends(check_export_rate_limit),
):
    """Stream CSV export of outward dispatch history."""
    generator = await report_service.stream_outward_history_csv(
        db,
        current_user.organization_id,
        current_user,
        from_date=from_date,
        to_date=to_date,
        customer_id=customer_id,
        warehouse_id=warehouse_id,
        status_filter=status,
        order_id=order_id,
        vehicle_number=vehicle_number,
    )
    filename = report_service.generate_export_filename("outward_history")
    return StreamingResponse(
        generator,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/booking-history/export",
    summary="Export booking and reservation history report as CSV",
    description="Streams memory-bounded CSV export of advance bookings and slot reservation status.",
)
async def export_booking_history_endpoint(
    from_date: Optional[date] = Query(None, description="Start date filter (UTC)"),
    to_date: Optional[date] = Query(None, description="End date filter (UTC)"),
    customer_id: Optional[uuid.UUID] = Query(None, description="Filter by customer owner"),
    warehouse_id: Optional[uuid.UUID] = Query(None, description="Filter by warehouse facility"),
    status: Optional[BookingStatus] = Query(None, description="Filter by booking status"),
    commodity: Optional[str] = Query(None, description="Filter by commodity name"),
    only_active_reservations: bool = Query(False, description="Filter for unexpired active reservations"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    _rate_limit: None = Depends(check_export_rate_limit),
):
    """Stream CSV export of booking and reservation history."""
    generator = await report_service.stream_booking_history_csv(
        db,
        current_user.organization_id,
        current_user,
        from_date=from_date,
        to_date=to_date,
        customer_id=customer_id,
        warehouse_id=warehouse_id,
        status_filter=status,
        commodity=commodity,
        only_active_reservations=only_active_reservations,
    )
    filename = report_service.generate_export_filename("booking_history")
    return StreamingResponse(
        generator,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/stock-ledger/export",
    summary="Export stock movement compliance ledger as CSV",
    description="Streams memory-bounded CSV export of append-only physical inventory movements (internal staff only).",
)
async def export_stock_ledger_endpoint(
    from_date: Optional[date] = Query(None, description="Start date filter (UTC)"),
    to_date: Optional[date] = Query(None, description="End date filter (UTC)"),
    movement_type: Optional[StockMovementType] = Query(None, description="Filter by movement type"),
    batch_id: Optional[uuid.UUID] = Query(None, description="Filter by inventory batch identifier"),
    batch_number: Optional[str] = Query(None, description="Filter by batch tracking number"),
    customer_id: Optional[uuid.UUID] = Query(None, description="Filter by batch customer owner"),
    warehouse_id: Optional[uuid.UUID] = Query(None, description="Filter by warehouse facility"),
    commodity: Optional[str] = Query(None, description="Filter by produce commodity name"),
    reference_type: Optional[str] = Query(None, description="Filter by source transaction reference type"),
    current_user: User = Depends(STAFF_ROLES),
    db: AsyncSession = Depends(get_db),
    _rate_limit: None = Depends(check_export_rate_limit),
):
    """Stream CSV export of compliance stock movement ledger."""
    generator = await report_service.stream_stock_ledger_csv(
        db,
        current_user.organization_id,
        current_user,
        from_date=from_date,
        to_date=to_date,
        movement_type=movement_type,
        batch_id=batch_id,
        batch_number=batch_number,
        customer_id=customer_id,
        warehouse_id=warehouse_id,
        commodity=commodity,
        reference_type=reference_type,
    )
    filename = report_service.generate_export_filename("stock_ledger")
    return StreamingResponse(
        generator,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/batch-ageing/export",
    summary="Export batch storage ageing report as CSV",
    description="Streams memory-bounded CSV export of produce storage ageing analysis with bracket categorization.",
)
async def export_batch_ageing_endpoint(
    customer_id: Optional[uuid.UUID] = Query(None, description="Filter by customer identifier"),
    warehouse_id: Optional[uuid.UUID] = Query(None, description="Filter by warehouse facility"),
    commodity: Optional[str] = Query(None, description="Filter by produce commodity name"),
    variety: Optional[str] = Query(None, description="Filter by produce variety name"),
    status: Optional[BatchStatus] = Query(None, description="Filter by batch status"),
    ageing_bracket: Optional[str] = Query(None, description="Filter by ageing bucket ('0-30', '31-60', '61-90', '91-180', '>180')"),
    min_quantity: Optional[Decimal] = Query(None, ge=0, description="Minimum batch quantity threshold"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    _rate_limit: None = Depends(check_export_rate_limit),
):
    """Stream CSV export of batch storage ageing analysis."""
    generator = await report_service.stream_batch_ageing_csv(
        db,
        current_user.organization_id,
        current_user,
        customer_id=customer_id,
        warehouse_id=warehouse_id,
        commodity=commodity,
        variety=variety,
        status_filter=status,
        ageing_bracket=ageing_bracket,
        min_quantity=min_quantity,
    )
    filename = report_service.generate_export_filename("batch_ageing")
    return StreamingResponse(
        generator,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
