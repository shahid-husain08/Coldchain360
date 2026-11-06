"""Reporting service implementing set-oriented aggregation for ColdChain360 Phase 3D.

Provides:
- Report 1: Current physical stock report with unit-segregated totals and slot topology masking.
- Report 2: Warehouse capacity and utilization report with slot-first accounting and unclamped signed capacity.
- Report 3: Customer stock statement report with customer sandboxing and slot masking.
- Report 4: Inward / GRN history report.
- Report 5: Outward / Dispatch history report.
- Report 6: Booking and reservation history report.
- Report 7: Stock movement compliance ledger report.
- Report 8: Batch storage ageing report.
"""
import logging
import re
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, AsyncIterator, Dict, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

from fastapi import HTTPException, status
from sqlalchemy import case, distinct, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models.booking import Booking, BookingAllocation
from app.models.customer import Customer
from app.models.enums import (
    BatchStatus,
    BookingStatus,
    CapacityUnit,
    CustomerType,
    DispatchStatus,
    GatePassStatus,
    GoodsReceiptStatus,
    SlotStatus,
    StockMovementType,
    UserRole,
)
from app.models.goods_receipt import GoodsReceipt, GoodsReceiptLine
from app.models.inventory import BatchLocation, InventoryBatch, StockMovement
from app.models.organization import User
from app.models.outward import GatePass, OutwardDispatch, OutwardDispatchItem, OutwardDispatchReturn, OutwardOrder
from app.models.warehouse import Chamber, Floor, StorageSlot, Warehouse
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
    UnitQuantitySummary,
)
from app.utils.reporting import (
    DateRangeValidationError,
    build_report_page,
    calculate_ageing_bracket,
    format_csv_cell,
    format_csv_row,
    resolve_date_filter_boundaries,
    serialize_csv_rows,
    validate_pagination,
)


def generate_export_filename(report_name: str) -> str:
    """Generate safe, timestamped attachment filename without user-controlled input."""
    clean_name = re.sub(r"[^a-zA-Z0-9_]", "", report_name.strip().lower())
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    return f"{clean_name}_{timestamp}.csv"


def _to_decimal(val: Any) -> Decimal:
    """Safely convert any numeric / float / Decimal to Decimal rounded to 2 decimal places."""
    if val is None:
        return Decimal("0.00")
    if isinstance(val, Decimal):
        return val.quantize(Decimal("0.01"))
    return Decimal(str(val)).quantize(Decimal("0.01"))


def _to_optional_decimal(val: Any) -> Optional[Decimal]:
    """Safely convert an optional numeric / float / Decimal to Decimal rounded to 2 decimal places."""
    if val is None:
        return None
    if isinstance(val, Decimal):
        return val.quantize(Decimal("0.01"))
    return Decimal(str(val)).quantize(Decimal("0.01"))


# ============================================================================
# Report 1: Current Stock Report
# ============================================================================

async def get_current_stock_report(
    db: AsyncSession,
    org_id: uuid.UUID,
    current_user: User,
    *,
    warehouse_id: Optional[uuid.UUID] = None,
    chamber_id: Optional[uuid.UUID] = None,
    storage_slot_id: Optional[uuid.UUID] = None,
    customer_id: Optional[uuid.UUID] = None,
    commodity: Optional[str] = None,
    variety: Optional[str] = None,
    status_filter: Optional[BatchStatus] = None,
    min_quantity: Optional[Decimal] = None,
    limit: int = 50,
    offset: int = 0,
) -> ReportPageResponse[CurrentStockItem]:
    """
    Generate paginated physical stock report.
    Authoritative source: BatchLocation.current_quantity (> 0).
    Internal users receive full slot hierarchy; customer users have slot topology masked.
    """
    clean_limit, clean_offset = validate_pagination(limit, offset)

    # 1. Customer role sandboxing
    is_customer = current_user.role == UserRole.CUSTOMER
    if is_customer:
        if not current_user.customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customer user account is not linked to a customer record.",
            )
        if customer_id and customer_id != current_user.customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customers are not permitted to access data for other customer accounts.",
            )
        if storage_slot_id or chamber_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customers are not permitted to filter by internal warehouse slot topology.",
            )
        target_customer_id = current_user.customer_id
    else:
        target_customer_id = customer_id

    # 2. Build base query with 1:1 joins (zero Cartesian multiplication)
    base_query = (
        select(
            BatchLocation.id.label("location_id"),
            BatchLocation.batch_id,
            InventoryBatch.batch_number,
            InventoryBatch.customer_id,
            Customer.name.label("customer_name"),
            Customer.code.label("customer_code"),
            Chamber.warehouse_id,
            Warehouse.name.label("warehouse_name"),
            Chamber.name.label("chamber_name"),
            Floor.floor_number,
            StorageSlot.id.label("slot_id"),
            StorageSlot.code.label("slot_code"),
            InventoryBatch.commodity,
            InventoryBatch.variety,
            InventoryBatch.grade,
            BatchLocation.current_quantity,
            BatchLocation.unit,
            InventoryBatch.received_date,
            InventoryBatch.status.label("batch_status"),
        )
        .select_from(BatchLocation)
        .join(InventoryBatch, (InventoryBatch.id == BatchLocation.batch_id) & (InventoryBatch.organization_id == org_id))
        .join(Customer, (Customer.id == InventoryBatch.customer_id) & (Customer.organization_id == org_id))
        .join(StorageSlot, (StorageSlot.id == BatchLocation.storage_slot_id) & (StorageSlot.organization_id == org_id))
        .join(Floor, (Floor.id == StorageSlot.floor_id) & (Floor.organization_id == org_id))
        .join(Chamber, (Chamber.id == Floor.chamber_id) & (Chamber.organization_id == org_id))
        .join(Warehouse, (Warehouse.id == Chamber.warehouse_id) & (Warehouse.organization_id == org_id))
    )

    where_clauses = [
        BatchLocation.organization_id == org_id,
        BatchLocation.current_quantity > Decimal("0.00"),
        InventoryBatch.status != BatchStatus.DEPLETED,
    ]

    if target_customer_id:
        where_clauses.append(InventoryBatch.customer_id == target_customer_id)
    if warehouse_id:
        where_clauses.append(Chamber.warehouse_id == warehouse_id)
    if chamber_id:
        where_clauses.append(Floor.chamber_id == chamber_id)
    if storage_slot_id:
        where_clauses.append(StorageSlot.id == storage_slot_id)
    if commodity:
        where_clauses.append(func.lower(InventoryBatch.commodity).contains(commodity.lower().strip()))
    if variety:
        where_clauses.append(func.lower(InventoryBatch.variety).contains(variety.lower().strip()))
    if status_filter:
        where_clauses.append(InventoryBatch.status == status_filter)
    if min_quantity is not None:
        where_clauses.append(BatchLocation.current_quantity >= min_quantity)

    # 3. Total count query
    count_stmt = (
        select(func.count(BatchLocation.id))
        .select_from(BatchLocation)
        .join(InventoryBatch, (InventoryBatch.id == BatchLocation.batch_id) & (InventoryBatch.organization_id == org_id))
        .join(Customer, (Customer.id == InventoryBatch.customer_id) & (Customer.organization_id == org_id))
        .join(StorageSlot, (StorageSlot.id == BatchLocation.storage_slot_id) & (StorageSlot.organization_id == org_id))
        .join(Floor, (Floor.id == StorageSlot.floor_id) & (Floor.organization_id == org_id))
        .join(Chamber, (Chamber.id == Floor.chamber_id) & (Chamber.organization_id == org_id))
        .join(Warehouse, (Warehouse.id == Chamber.warehouse_id) & (Warehouse.organization_id == org_id))
        .where(*where_clauses)
    )
    total = (await db.execute(count_stmt)).scalar() or 0

    # 4. Unit-segregated totals summary
    unit_summary_stmt = (
        select(
            BatchLocation.unit,
            func.coalesce(func.sum(BatchLocation.current_quantity), Decimal("0.00")).label("total_quantity"),
            func.count(distinct(BatchLocation.batch_id)).label("item_count"),
        )
        .select_from(BatchLocation)
        .join(InventoryBatch, (InventoryBatch.id == BatchLocation.batch_id) & (InventoryBatch.organization_id == org_id))
        .join(Customer, (Customer.id == InventoryBatch.customer_id) & (Customer.organization_id == org_id))
        .join(StorageSlot, (StorageSlot.id == BatchLocation.storage_slot_id) & (StorageSlot.organization_id == org_id))
        .join(Floor, (Floor.id == StorageSlot.floor_id) & (Floor.organization_id == org_id))
        .join(Chamber, (Chamber.id == Floor.chamber_id) & (Chamber.organization_id == org_id))
        .join(Warehouse, (Warehouse.id == Chamber.warehouse_id) & (Warehouse.organization_id == org_id))
        .where(*where_clauses)
        .group_by(BatchLocation.unit)
        .order_by(BatchLocation.unit)
    )
    unit_rows = (await db.execute(unit_summary_stmt)).all()
    unit_summaries = [
        UnitQuantitySummary(
            unit=row.unit,
            total_quantity=_to_decimal(row.total_quantity),
            item_count=row.item_count,
        )
        for row in unit_rows
    ]

    # 5. Deterministic paginated items query
    page_stmt = (
        base_query.where(*where_clauses)
        .order_by(
            Warehouse.name.asc(),
            StorageSlot.code.asc(),
            InventoryBatch.received_date.asc(),
            InventoryBatch.batch_number.asc(),
            BatchLocation.id.asc(),
        )
        .limit(clean_limit)
        .offset(clean_offset)
    )
    rows = (await db.execute(page_stmt)).all()

    today_d = datetime.now(timezone.utc).date()
    items: List[CurrentStockItem] = []
    for row in rows:
        days_in_storage = max((today_d - row.received_date).days, 0)
        items.append(
            CurrentStockItem(
                batch_id=row.batch_id,
                batch_number=row.batch_number,
                customer_id=row.customer_id,
                customer_name=row.customer_name,
                customer_code=row.customer_code,
                warehouse_id=row.warehouse_id,
                warehouse_name=row.warehouse_name,
                # Mask slot topology for customer role
                chamber_name=None if is_customer else row.chamber_name,
                floor_number=None if is_customer else row.floor_number,
                slot_id=None if is_customer else row.slot_id,
                slot_code=None if is_customer else row.slot_code,
                commodity=row.commodity,
                variety=row.variety,
                grade=row.grade,
                current_quantity=_to_decimal(row.current_quantity),
                unit=row.unit,
                received_date=row.received_date,
                days_in_storage=days_in_storage,
                batch_status=row.batch_status,
            )
        )

    return build_report_page(
        items=items,
        total=total,
        limit=clean_limit,
        offset=clean_offset,
        unit_summaries=unit_summaries,
    )


# ============================================================================
# Report 2: Warehouse Capacity & Utilization Report
# ============================================================================

async def get_warehouse_capacity_report(
    db: AsyncSession,
    org_id: uuid.UUID,
    current_user: User,
    *,
    warehouse_id: Optional[uuid.UUID] = None,
    chamber_id: Optional[uuid.UUID] = None,
    floor_id: Optional[uuid.UUID] = None,
    slot_status: Optional[SlotStatus] = None,
    capacity_unit: Optional[CapacityUnit] = None,
    only_over_capacity: bool = False,
    only_available: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> ReportPageResponse[CapacityReportItem]:
    """
    Generate slot-level capacity and reservation audit report (internal staff only).
    Applies slot-first CTE aggregation to prevent join multiplication.
    Preserves signed negative available capacity without clamping to zero.
    Clamps maintenance/inactive available capacity to 0.00 while preserving physical stock.
    Safely calculates occupancy % without ZeroDivisionError.
    """
    if current_user.role == UserRole.CUSTOMER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Customer accounts are not permitted to access warehouse capacity reports.",
        )

    clean_limit, clean_offset = validate_pagination(limit, offset)
    now_utc = datetime.now(timezone.utc)

    # 1. slot_phys CTE: aggregate physical stock per slot
    slot_phys = (
        select(
            BatchLocation.storage_slot_id,
            func.coalesce(func.sum(BatchLocation.current_quantity), Decimal("0.00")).label("physical_stock"),
            func.count(distinct(BatchLocation.batch_id)).label("stored_batches_count"),
        )
        .where(
            BatchLocation.organization_id == org_id,
            BatchLocation.current_quantity > Decimal("0.00"),
        )
        .group_by(BatchLocation.storage_slot_id)
        .cte("slot_phys")
    )

    # 2. slot_res CTE: active unexpired inward reservations
    rem_alloc = case(
        (
            BookingAllocation.reserved_quantity > BookingAllocation.received_quantity,
            BookingAllocation.reserved_quantity - BookingAllocation.received_quantity,
        ),
        else_=Decimal("0.00"),
    )
    slot_res = (
        select(
            BookingAllocation.storage_slot_id,
            func.coalesce(func.sum(rem_alloc), Decimal("0.00")).label("active_reservations"),
        )
        .join(
            Booking,
            (Booking.id == BookingAllocation.booking_id)
            & (Booking.organization_id == BookingAllocation.organization_id),
        )
        .where(
            BookingAllocation.organization_id == org_id,
            Booking.status.in_([BookingStatus.PENDING, BookingStatus.CONFIRMED, BookingStatus.PARTIALLY_RECEIVED]),
            or_(Booking.expires_at.is_(None), Booking.expires_at > now_utc),
        )
        .group_by(BookingAllocation.storage_slot_id)
        .cte("slot_res")
    )

    # 3. Base slot calculation expressions
    phys_val = func.coalesce(slot_phys.c.physical_stock, Decimal("0.00"))
    res_val = func.coalesce(slot_res.c.active_reservations, Decimal("0.00"))
    batches_cnt = func.coalesce(slot_phys.c.stored_batches_count, 0)

    # Maintenance / Inactive slots clamp usable available capacity to 0.00
    avail_val = case(
        (StorageSlot.status.in_([SlotStatus.MAINTENANCE, SlotStatus.INACTIVE]), Decimal("0.00")),
        else_=StorageSlot.capacity - (phys_val + res_val),
    )
    is_over_val = case(
        ((phys_val + res_val) > StorageSlot.capacity, True),
        else_=False,
    )
    occ_pct = case(
        (StorageSlot.capacity > Decimal("0.00"), func.round((phys_val / StorageSlot.capacity) * Decimal("100.0"), 2)),
        else_=None,
    )

    # 4. CTE for slot calculation with hierarchy
    slot_calc = (
        select(
            StorageSlot.id.label("slot_id"),
            StorageSlot.code.label("slot_code"),
            StorageSlot.name.label("slot_name"),
            StorageSlot.status.label("slot_status"),
            StorageSlot.capacity.label("nominal_capacity"),
            StorageSlot.capacity_unit.label("capacity_unit"),
            Floor.id.label("floor_id"),
            Floor.floor_number,
            Chamber.id.label("chamber_id"),
            Chamber.name.label("chamber_name"),
            Chamber.warehouse_id,
            Warehouse.name.label("warehouse_name"),
            phys_val.label("physical_occupied"),
            res_val.label("active_reservations"),
            avail_val.label("available_capacity"),
            occ_pct.label("occupancy_percentage"),
            is_over_val.label("is_over_capacity"),
            batches_cnt.label("stored_batches_count"),
        )
        .select_from(StorageSlot)
        .join(Floor, (Floor.id == StorageSlot.floor_id) & (Floor.organization_id == org_id))
        .join(Chamber, (Chamber.id == Floor.chamber_id) & (Chamber.organization_id == org_id))
        .join(Warehouse, (Warehouse.id == Chamber.warehouse_id) & (Warehouse.organization_id == org_id))
        .outerjoin(slot_phys, slot_phys.c.storage_slot_id == StorageSlot.id)
        .outerjoin(slot_res, slot_res.c.storage_slot_id == StorageSlot.id)
        .where(StorageSlot.organization_id == org_id)
    ).cte("slot_calc")

    # 5. Apply filters on slot_calc
    filters = []
    if warehouse_id:
        filters.append(slot_calc.c.warehouse_id == warehouse_id)
    if chamber_id:
        filters.append(slot_calc.c.chamber_id == chamber_id)
    if floor_id:
        filters.append(slot_calc.c.floor_id == floor_id)
    if slot_status:
        filters.append(slot_calc.c.slot_status == slot_status)
    if capacity_unit:
        filters.append(slot_calc.c.capacity_unit == capacity_unit)
    if only_over_capacity:
        filters.append(slot_calc.c.is_over_capacity.is_(True))
    if only_available:
        filters.append(slot_calc.c.available_capacity > Decimal("0.00"))

    # 6. Count query
    count_stmt = select(func.count(slot_calc.c.slot_id)).where(*filters)
    total = (await db.execute(count_stmt)).scalar() or 0

    # 7. Unit-segregated totals summary
    unit_summary_stmt = (
        select(
            slot_calc.c.capacity_unit,
            func.coalesce(func.sum(slot_calc.c.nominal_capacity), Decimal("0.00")).label("total_nominal"),
            func.coalesce(func.sum(slot_calc.c.physical_occupied), Decimal("0.00")).label("total_physical"),
            func.coalesce(func.sum(slot_calc.c.active_reservations), Decimal("0.00")).label("total_reserved"),
            func.coalesce(func.sum(slot_calc.c.available_capacity), Decimal("0.00")).label("total_available"),
            func.count(slot_calc.c.slot_id).label("slot_count"),
        )
        .where(*filters)
        .group_by(slot_calc.c.capacity_unit)
        .order_by(slot_calc.c.capacity_unit)
    )
    unit_rows = (await db.execute(unit_summary_stmt)).all()
    unit_summaries = [
        UnitQuantitySummary(
            unit=row.capacity_unit,
            total_quantity=_to_decimal(row.total_physical),
            item_count=row.slot_count,
        )
        for row in unit_rows
    ]

    extra_summary: Dict[str, Any] = {
        "unit_capacity_rollups": [
            {
                "unit": row.capacity_unit.value,
                "nominal_capacity": str(_to_decimal(row.total_nominal)),
                "physical_occupied": str(_to_decimal(row.total_physical)),
                "active_reservations": str(_to_decimal(row.total_reserved)),
                "available_capacity": str(_to_decimal(row.total_available)),
                "slot_count": row.slot_count,
            }
            for row in unit_rows
        ]
    }

    # 8. Deterministic paginated items query
    page_stmt = (
        select(slot_calc)
        .where(*filters)
        .order_by(
            slot_calc.c.warehouse_name.asc(),
            slot_calc.c.slot_code.asc(),
            slot_calc.c.slot_id.asc(),
        )
        .limit(clean_limit)
        .offset(clean_offset)
    )
    rows = (await db.execute(page_stmt)).all()

    items = [
        CapacityReportItem(
            warehouse_id=row.warehouse_id,
            warehouse_name=row.warehouse_name,
            chamber_name=row.chamber_name,
            floor_number=row.floor_number,
            slot_id=row.slot_id,
            slot_code=row.slot_code,
            slot_name=row.slot_name,
            slot_status=row.slot_status,
            nominal_capacity=_to_decimal(row.nominal_capacity),
            capacity_unit=row.capacity_unit,
            physical_occupied=_to_decimal(row.physical_occupied),
            active_reservations=_to_decimal(row.active_reservations),
            available_capacity=_to_decimal(row.available_capacity),
            occupancy_percentage=_to_optional_decimal(row.occupancy_percentage),
            is_over_capacity=bool(row.is_over_capacity),
            stored_batches_count=row.stored_batches_count,
        )
        for row in rows
    ]

    return build_report_page(
        items=items,
        total=total,
        limit=clean_limit,
        offset=clean_offset,
        unit_summaries=unit_summaries,
        extra_summary=extra_summary,
    )


# ============================================================================
# Report 3: Customer Stock Report
# ============================================================================

async def get_customer_stock_report(
    db: AsyncSession,
    org_id: uuid.UUID,
    current_user: User,
    *,
    customer_id: Optional[uuid.UUID] = None,
    commodity: Optional[str] = None,
    variety: Optional[str] = None,
    status_filter: Optional[BatchStatus] = None,
    warehouse_id: Optional[uuid.UUID] = None,
    limit: int = 50,
    offset: int = 0,
) -> ReportPageResponse[CustomerStockItem]:
    """
    Generate customer produce inventory statements.
    - Customer users: Sandboxed to current_user.customer_id; slot codes masked.
    - Staff users: Single-customer statement mode if customer_id supplied (404 if not found),
      or organization-wide customer inventory mode if customer_id omitted.
    - Two-phase query pattern eliminates join multiplication and avoids N+1 queries.
    """
    clean_limit, clean_offset = validate_pagination(limit, offset)
    is_customer = current_user.role == UserRole.CUSTOMER

    if is_customer:
        if not current_user.customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customer user account is not linked to a customer record.",
            )
        if customer_id and customer_id != current_user.customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customers are not permitted to access data for other customer accounts.",
            )
        target_customer_id = current_user.customer_id
    else:
        if customer_id:
            # Single-customer statement mode: verify customer exists in tenant
            cust_check = (
                await db.execute(
                    select(Customer.id)
                    .where(Customer.id == customer_id, Customer.organization_id == org_id)
                )
            ).scalar_one_or_none()
            if not cust_check:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Customer record not found.",
                )
            target_customer_id = customer_id
        else:
            # Organization-wide mode across all customers
            target_customer_id = None

    # 1. Base batch query joined with Customer
    where_clauses = [
        InventoryBatch.organization_id == org_id,
        InventoryBatch.status != BatchStatus.DEPLETED,
        InventoryBatch.current_quantity > Decimal("0.00"),
    ]

    if target_customer_id:
        where_clauses.append(InventoryBatch.customer_id == target_customer_id)
    if commodity:
        where_clauses.append(func.lower(InventoryBatch.commodity).contains(commodity.lower().strip()))
    if variety:
        where_clauses.append(func.lower(InventoryBatch.variety).contains(variety.lower().strip()))
    if status_filter:
        where_clauses.append(InventoryBatch.status == status_filter)
    if warehouse_id:
        # Filter batches residing in specified warehouse via subquery
        wh_subq = (
            select(distinct(BatchLocation.batch_id))
            .join(StorageSlot, (StorageSlot.id == BatchLocation.storage_slot_id) & (StorageSlot.organization_id == org_id))
            .join(Floor, (Floor.id == StorageSlot.floor_id) & (Floor.organization_id == org_id))
            .join(Chamber, (Chamber.id == Floor.chamber_id) & (Chamber.organization_id == org_id))
            .where(
                BatchLocation.organization_id == org_id,
                Chamber.warehouse_id == warehouse_id,
                BatchLocation.current_quantity > Decimal("0.00"),
            )
        )
        where_clauses.append(InventoryBatch.id.in_(wh_subq))

    # 2. Count query
    count_stmt = (
        select(func.count(InventoryBatch.id))
        .select_from(InventoryBatch)
        .join(Customer, (Customer.id == InventoryBatch.customer_id) & (Customer.organization_id == org_id))
        .where(*where_clauses)
    )
    total = (await db.execute(count_stmt)).scalar() or 0

    # 3. Unit-segregated totals summary
    unit_summary_stmt = (
        select(
            InventoryBatch.unit,
            func.coalesce(func.sum(InventoryBatch.current_quantity), Decimal("0.00")).label("total_quantity"),
            func.count(distinct(InventoryBatch.id)).label("item_count"),
        )
        .select_from(InventoryBatch)
        .join(Customer, (Customer.id == InventoryBatch.customer_id) & (Customer.organization_id == org_id))
        .where(*where_clauses)
        .group_by(InventoryBatch.unit)
        .order_by(InventoryBatch.unit)
    )
    unit_rows = (await db.execute(unit_summary_stmt)).all()
    unit_summaries = [
        UnitQuantitySummary(
            unit=row.unit,
            total_quantity=_to_decimal(row.total_quantity),
            item_count=row.item_count,
        )
        for row in unit_rows
    ]

    # 4. Paginated batch query (Phase 1)
    page_stmt = (
        select(
            InventoryBatch.id.label("batch_id"),
            InventoryBatch.batch_number,
            InventoryBatch.customer_id,
            Customer.name.label("customer_name"),
            Customer.code.label("customer_code"),
            Customer.customer_type,
            InventoryBatch.commodity,
            InventoryBatch.variety,
            InventoryBatch.grade,
            InventoryBatch.original_quantity,
            InventoryBatch.current_quantity,
            InventoryBatch.unit,
            InventoryBatch.received_date,
            InventoryBatch.status,
        )
        .select_from(InventoryBatch)
        .join(Customer, (Customer.id == InventoryBatch.customer_id) & (Customer.organization_id == org_id))
        .where(*where_clauses)
        .order_by(
            Customer.name.asc(),
            InventoryBatch.received_date.asc(),
            InventoryBatch.batch_number.asc(),
            InventoryBatch.id.asc(),
        )
        .limit(clean_limit)
        .offset(clean_offset)
    )
    batch_rows = (await db.execute(page_stmt)).all()

    # 5. Fetch warehouse and slot mappings for only the batches in this page (Phase 2)
    batch_ids = [r.batch_id for r in batch_rows]
    slot_map: Dict[uuid.UUID, List[str]] = {}
    warehouse_map: Dict[uuid.UUID, str] = {}

    if batch_ids and not is_customer:
        loc_stmt = (
            select(
                BatchLocation.batch_id,
                StorageSlot.code.label("slot_code"),
                Warehouse.name.label("warehouse_name"),
            )
            .select_from(BatchLocation)
            .join(StorageSlot, (StorageSlot.id == BatchLocation.storage_slot_id) & (StorageSlot.organization_id == org_id))
            .join(Floor, (Floor.id == StorageSlot.floor_id) & (Floor.organization_id == org_id))
            .join(Chamber, (Chamber.id == Floor.chamber_id) & (Chamber.organization_id == org_id))
            .join(Warehouse, (Warehouse.id == Chamber.warehouse_id) & (Warehouse.organization_id == org_id))
            .where(
                BatchLocation.organization_id == org_id,
                BatchLocation.batch_id.in_(batch_ids),
                BatchLocation.current_quantity > Decimal("0.00"),
            )
            .order_by(StorageSlot.code.asc())
        )
        loc_rows = (await db.execute(loc_stmt)).all()
        for loc in loc_rows:
            slot_map.setdefault(loc.batch_id, []).append(loc.slot_code)
            if loc.batch_id not in warehouse_map:
                warehouse_map[loc.batch_id] = loc.warehouse_name
    elif batch_ids and is_customer:
        # Customer users still receive warehouse name, but slot codes are omitted
        wh_stmt = (
            select(
                BatchLocation.batch_id,
                Warehouse.name.label("warehouse_name"),
            )
            .distinct()
            .select_from(BatchLocation)
            .join(StorageSlot, (StorageSlot.id == BatchLocation.storage_slot_id) & (StorageSlot.organization_id == org_id))
            .join(Floor, (Floor.id == StorageSlot.floor_id) & (Floor.organization_id == org_id))
            .join(Chamber, (Chamber.id == Floor.chamber_id) & (Chamber.organization_id == org_id))
            .join(Warehouse, (Warehouse.id == Chamber.warehouse_id) & (Warehouse.organization_id == org_id))
            .where(
                BatchLocation.organization_id == org_id,
                BatchLocation.batch_id.in_(batch_ids),
                BatchLocation.current_quantity > Decimal("0.00"),
            )
        )
        wh_rows = (await db.execute(wh_stmt)).all()
        for wh in wh_rows:
            warehouse_map[wh.batch_id] = wh.warehouse_name

    today_d = datetime.now(timezone.utc).date()
    items: List[CustomerStockItem] = []
    for row in batch_rows:
        days_in_storage = max((today_d - row.received_date).days, 0)
        items.append(
            CustomerStockItem(
                customer_id=row.customer_id,
                customer_name=row.customer_name,
                customer_code=row.customer_code,
                customer_type=row.customer_type,
                batch_id=row.batch_id,
                batch_number=row.batch_number,
                commodity=row.commodity,
                variety=row.variety,
                grade=row.grade,
                warehouse_name=warehouse_map.get(row.batch_id, "Unknown Facility"),
                # Mask slot codes for customer users
                slot_codes=None if is_customer else slot_map.get(row.batch_id, []),
                original_quantity=_to_decimal(row.original_quantity),
                current_quantity=_to_decimal(row.current_quantity),
                unit=row.unit,
                received_date=row.received_date,
                days_in_storage=days_in_storage,
                status=row.status,
            )
        )

    return build_report_page(
        items=items,
        total=total,
        limit=clean_limit,
        offset=clean_offset,
        unit_summaries=unit_summaries,
    )


# ============================================================================
# Report 4: Inward / GRN History Report
# ============================================================================

async def get_inward_history_report(
    db: AsyncSession,
    org_id: uuid.UUID,
    current_user: User,
    *,
    from_date: Optional[date] = None,
    to_date: Optional[date] = None,
    customer_id: Optional[uuid.UUID] = None,
    warehouse_id: Optional[uuid.UUID] = None,
    status_filter: Optional[GoodsReceiptStatus] = None,
    commodity: Optional[str] = None,
    vehicle_number: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> ReportPageResponse[InwardHistoryItem]:
    """
    Generate paginated inward / GRN history report.
    Authoritative source: GoodsReceipt and GoodsReceiptLine.
    Distinguishes draft, approved, rejected, and cancelled receipts without line multiplication.
    """
    clean_limit, clean_offset = validate_pagination(limit, offset)

    try:
        date_bounds = resolve_date_filter_boundaries(from_date, to_date)
    except DateRangeValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )

    # 1. Customer role sandboxing
    is_customer = current_user.role == UserRole.CUSTOMER
    if is_customer:
        if not current_user.customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customer user account is not linked to a customer record.",
            )
        if customer_id and customer_id != current_user.customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customers are not permitted to access or override other customer records.",
            )
        target_customer_id: Optional[uuid.UUID] = current_user.customer_id
    else:
        if customer_id:
            cust_check = (
                await db.execute(
                    select(Customer.id).where(Customer.id == customer_id, Customer.organization_id == org_id)
                )
            ).scalar_one_or_none()
            if not cust_check:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Customer record not found.",
                )
            target_customer_id = customer_id
        else:
            target_customer_id = None

    # 2. Line aggregation CTE to prevent Cartesian multiplication
    lines_agg = (
        select(
            GoodsReceiptLine.goods_receipt_id,
            func.coalesce(func.sum(GoodsReceiptLine.quantity), Decimal("0.00")).label("total_produce_quantity"),
            func.min(GoodsReceiptLine.unit).label("produce_unit"),
            func.count(GoodsReceiptLine.id).label("lines_count"),
        )
        .where(GoodsReceiptLine.organization_id == org_id)
        .group_by(GoodsReceiptLine.goods_receipt_id)
        .cte("lines_agg")
    )

    # 3. Base filters on GoodsReceipt
    where_clauses = [
        GoodsReceipt.organization_id == org_id,
        GoodsReceipt.received_at >= date_bounds.start_utc,
        GoodsReceipt.received_at < date_bounds.end_utc_exclusive,
    ]
    if target_customer_id:
        where_clauses.append(GoodsReceipt.customer_id == target_customer_id)
    if warehouse_id:
        where_clauses.append(GoodsReceipt.warehouse_id == warehouse_id)
    if status_filter:
        where_clauses.append(GoodsReceipt.status == status_filter)
    if vehicle_number:
        where_clauses.append(func.lower(GoodsReceipt.vehicle_number).contains(vehicle_number.lower().strip()))
    if commodity:
        comm_subq = (
            select(GoodsReceiptLine.goods_receipt_id)
            .where(
                GoodsReceiptLine.organization_id == org_id,
                func.lower(GoodsReceiptLine.commodity).contains(commodity.lower().strip()),
            )
        )
        where_clauses.append(GoodsReceipt.id.in_(comm_subq))

    creator = aliased(User, name="creator")
    approver = aliased(User, name="approver")

    # 4. Count query
    count_stmt = (
        select(func.count(GoodsReceipt.id))
        .select_from(GoodsReceipt)
        .join(Customer, (Customer.id == GoodsReceipt.customer_id) & (Customer.organization_id == org_id))
        .where(*where_clauses)
    )
    total = (await db.execute(count_stmt)).scalar() or 0

    # 5. Unit-segregated totals summary
    unit_summary_stmt = (
        select(
            lines_agg.c.produce_unit,
            func.coalesce(func.sum(lines_agg.c.total_produce_quantity), Decimal("0.00")).label("total_quantity"),
            func.count(GoodsReceipt.id).label("item_count"),
        )
        .select_from(GoodsReceipt)
        .join(Customer, (Customer.id == GoodsReceipt.customer_id) & (Customer.organization_id == org_id))
        .join(lines_agg, lines_agg.c.goods_receipt_id == GoodsReceipt.id)
        .where(*where_clauses)
        .group_by(lines_agg.c.produce_unit)
        .order_by(lines_agg.c.produce_unit)
    )
    unit_rows = (await db.execute(unit_summary_stmt)).all()
    unit_summaries = [
        UnitQuantitySummary(
            unit=row.produce_unit,
            total_quantity=_to_decimal(row.total_quantity),
            item_count=row.item_count,
        )
        for row in unit_rows
        if row.produce_unit is not None
    ]

    # 6. Paginated items query
    page_stmt = (
        select(
            GoodsReceipt.id.label("grn_id"),
            GoodsReceipt.grn_number,
            GoodsReceipt.status,
            GoodsReceipt.received_at,
            GoodsReceipt.approved_at,
            GoodsReceipt.customer_id,
            Customer.name.label("customer_name"),
            Customer.code.label("customer_code"),
            GoodsReceipt.warehouse_id,
            Warehouse.name.label("warehouse_name"),
            GoodsReceipt.booking_id,
            Booking.booking_number,
            GoodsReceipt.vehicle_number,
            GoodsReceipt.driver_name,
            GoodsReceipt.weighbridge_slip_number,
            GoodsReceipt.gross_weight,
            GoodsReceipt.tare_weight,
            GoodsReceipt.net_weight,
            GoodsReceipt.weight_unit,
            GoodsReceipt.notes,
            creator.full_name.label("creator_name"),
            approver.full_name.label("approver_name"),
            lines_agg.c.total_produce_quantity,
            lines_agg.c.produce_unit,
            lines_agg.c.lines_count,
        )
        .select_from(GoodsReceipt)
        .join(Customer, (Customer.id == GoodsReceipt.customer_id) & (Customer.organization_id == org_id))
        .outerjoin(Warehouse, (Warehouse.id == GoodsReceipt.warehouse_id) & (Warehouse.organization_id == org_id))
        .outerjoin(Booking, (Booking.id == GoodsReceipt.booking_id) & (Booking.organization_id == org_id))
        .outerjoin(creator, (creator.id == GoodsReceipt.created_by_user_id) & (creator.organization_id == org_id))
        .outerjoin(approver, (approver.id == GoodsReceipt.approved_by_user_id) & (approver.organization_id == org_id))
        .outerjoin(lines_agg, lines_agg.c.goods_receipt_id == GoodsReceipt.id)
        .where(*where_clauses)
        .order_by(GoodsReceipt.received_at.desc(), GoodsReceipt.id.desc())
        .limit(clean_limit)
        .offset(clean_offset)
    )
    rows = (await db.execute(page_stmt)).all()

    items: List[InwardHistoryItem] = [
        InwardHistoryItem(
            grn_id=row.grn_id,
            grn_number=row.grn_number,
            status=row.status,
            received_at=row.received_at,
            approved_at=row.approved_at,
            customer_id=row.customer_id,
            customer_name=row.customer_name,
            customer_code=row.customer_code,
            warehouse_id=row.warehouse_id,
            warehouse_name=row.warehouse_name,
            booking_id=row.booking_id,
            booking_number=row.booking_number,
            vehicle_number=row.vehicle_number,
            driver_name=row.driver_name,
            weighbridge_slip_number=row.weighbridge_slip_number,
            gross_weight=_to_decimal(row.gross_weight),
            tare_weight=_to_decimal(row.tare_weight),
            net_weight=_to_decimal(row.net_weight),
            weight_unit=row.weight_unit or "KG",
            total_produce_quantity=_to_decimal(row.total_produce_quantity),
            produce_unit=row.produce_unit or CapacityUnit.BAGS,
            lines_count=row.lines_count or 0,
            created_by_user_name=None if is_customer else row.creator_name,
            approved_by_user_name=None if is_customer else row.approver_name,
            notes=None if is_customer else row.notes,
        )
        for row in rows
    ]

    return build_report_page(
        items=items,
        total=total,
        limit=clean_limit,
        offset=clean_offset,
        unit_summaries=unit_summaries,
    )


# ============================================================================
# Report 5: Outward / Dispatch History Report
# ============================================================================

async def get_outward_history_report(
    db: AsyncSession,
    org_id: uuid.UUID,
    current_user: User,
    *,
    from_date: Optional[date] = None,
    to_date: Optional[date] = None,
    customer_id: Optional[uuid.UUID] = None,
    warehouse_id: Optional[uuid.UUID] = None,
    status_filter: Optional[DispatchStatus] = None,
    order_id: Optional[uuid.UUID] = None,
    vehicle_number: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> ReportPageResponse[OutwardHistoryItem]:
    """
    Generate paginated outward / dispatch history report.
    Authoritative source: OutwardDispatch, OutwardOrder, GatePass, and OutwardDispatchReturn.
    Separates gross dispatched quantity from returned quantity to yield exact net dispatch.
    """
    clean_limit, clean_offset = validate_pagination(limit, offset)

    try:
        date_bounds = resolve_date_filter_boundaries(from_date, to_date)
    except DateRangeValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )

    # 1. Customer role sandboxing
    is_customer = current_user.role == UserRole.CUSTOMER
    if is_customer:
        if not current_user.customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customer user account is not linked to a customer record.",
            )
        if customer_id and customer_id != current_user.customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customers are not permitted to access or override other customer records.",
            )
        target_customer_id: Optional[uuid.UUID] = current_user.customer_id
    else:
        if customer_id:
            cust_check = (
                await db.execute(
                    select(Customer.id).where(Customer.id == customer_id, Customer.organization_id == org_id)
                )
            ).scalar_one_or_none()
            if not cust_check:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Customer record not found.",
                )
            target_customer_id = customer_id
        else:
            target_customer_id = None

    # 2. Pre-aggregate items and returns per dispatch to prevent Cartesian multiplication
    disp_items_agg = (
        select(
            OutwardDispatchItem.dispatch_id,
            func.coalesce(func.sum(OutwardDispatchItem.dispatched_quantity), Decimal("0.00")).label("gross_dispatched"),
        )
        .where(OutwardDispatchItem.organization_id == org_id)
        .group_by(OutwardDispatchItem.dispatch_id)
        .cte("disp_items_agg")
    )

    disp_returns_agg = (
        select(
            OutwardDispatchReturn.dispatch_id,
            func.coalesce(func.sum(OutwardDispatchReturn.returned_quantity), Decimal("0.00")).label("total_returned"),
            func.count(OutwardDispatchReturn.id).label("returns_count"),
        )
        .where(OutwardDispatchReturn.organization_id == org_id)
        .group_by(OutwardDispatchReturn.dispatch_id)
        .cte("disp_returns_agg")
    )

    # 3. Base filters on OutwardDispatch
    where_clauses = [
        OutwardDispatch.organization_id == org_id,
        OutwardDispatch.created_at >= date_bounds.start_utc,
        OutwardDispatch.created_at < date_bounds.end_utc_exclusive,
    ]
    if target_customer_id:
        where_clauses.append(OutwardDispatch.customer_id == target_customer_id)
    if warehouse_id:
        where_clauses.append(OutwardDispatch.warehouse_id == warehouse_id)
    if status_filter:
        where_clauses.append(OutwardDispatch.status == status_filter)
    if order_id:
        where_clauses.append(OutwardDispatch.order_id == order_id)
    if vehicle_number:
        where_clauses.append(func.lower(OutwardDispatch.vehicle_number).contains(vehicle_number.lower().strip()))

    dispatcher = aliased(User, name="dispatcher")

    # 4. Count query
    count_stmt = (
        select(func.count(OutwardDispatch.id))
        .select_from(OutwardDispatch)
        .join(Customer, (Customer.id == OutwardDispatch.customer_id) & (Customer.organization_id == org_id))
        .where(*where_clauses)
    )
    total = (await db.execute(count_stmt)).scalar() or 0

    # 5. Unit-segregated totals summary
    unit_summary_stmt = (
        select(
            OutwardDispatch.unit,
            func.coalesce(
                func.sum(
                    func.coalesce(disp_items_agg.c.gross_dispatched, Decimal("0.00"))
                    - func.coalesce(disp_returns_agg.c.total_returned, Decimal("0.00"))
                ),
                Decimal("0.00"),
            ).label("total_quantity"),
            func.count(OutwardDispatch.id).label("item_count"),
        )
        .select_from(OutwardDispatch)
        .join(Customer, (Customer.id == OutwardDispatch.customer_id) & (Customer.organization_id == org_id))
        .outerjoin(disp_items_agg, disp_items_agg.c.dispatch_id == OutwardDispatch.id)
        .outerjoin(disp_returns_agg, disp_returns_agg.c.dispatch_id == OutwardDispatch.id)
        .where(*where_clauses)
        .group_by(OutwardDispatch.unit)
        .order_by(OutwardDispatch.unit)
    )
    unit_rows = (await db.execute(unit_summary_stmt)).all()
    unit_summaries = [
        UnitQuantitySummary(
            unit=row.unit,
            total_quantity=_to_decimal(row.total_quantity),
            item_count=row.item_count,
        )
        for row in unit_rows
    ]

    # 6. Paginated items query
    page_stmt = (
        select(
            OutwardDispatch.id.label("dispatch_id"),
            OutwardDispatch.dispatch_number,
            OutwardDispatch.order_id,
            OutwardOrder.order_number,
            OutwardOrder.order_date,
            OutwardDispatch.customer_id,
            Customer.name.label("customer_name"),
            Customer.code.label("customer_code"),
            OutwardDispatch.warehouse_id,
            Warehouse.name.label("warehouse_name"),
            OutwardDispatch.status,
            OutwardDispatch.unit,
            OutwardDispatch.vehicle_number,
            OutwardDispatch.driver_name,
            OutwardDispatch.transporter_name,
            OutwardDispatch.weighbridge_slip_number,
            OutwardDispatch.gross_weight,
            OutwardDispatch.tare_weight,
            OutwardDispatch.net_weight,
            OutwardDispatch.weight_unit,
            OutwardDispatch.dispatched_at,
            dispatcher.full_name.label("dispatcher_name"),
            GatePass.id.label("gate_pass_id"),
            GatePass.gate_pass_number,
            GatePass.status.label("gate_pass_status"),
            GatePass.departed_at,
            disp_items_agg.c.gross_dispatched,
            disp_returns_agg.c.total_returned,
            disp_returns_agg.c.returns_count,
        )
        .select_from(OutwardDispatch)
        .join(OutwardOrder, (OutwardOrder.id == OutwardDispatch.order_id) & (OutwardOrder.organization_id == org_id))
        .join(Customer, (Customer.id == OutwardDispatch.customer_id) & (Customer.organization_id == org_id))
        .join(Warehouse, (Warehouse.id == OutwardDispatch.warehouse_id) & (Warehouse.organization_id == org_id))
        .outerjoin(dispatcher, (dispatcher.id == OutwardDispatch.dispatched_by_user_id) & (dispatcher.organization_id == org_id))
        .outerjoin(GatePass, (GatePass.dispatch_id == OutwardDispatch.id) & (GatePass.organization_id == org_id))
        .outerjoin(disp_items_agg, disp_items_agg.c.dispatch_id == OutwardDispatch.id)
        .outerjoin(disp_returns_agg, disp_returns_agg.c.dispatch_id == OutwardDispatch.id)
        .where(*where_clauses)
        .order_by(OutwardDispatch.created_at.desc(), OutwardDispatch.id.desc())
        .limit(clean_limit)
        .offset(clean_offset)
    )
    rows = (await db.execute(page_stmt)).all()

    items: List[OutwardHistoryItem] = []
    for row in rows:
        gross_qty = _to_decimal(row.gross_dispatched)
        returned_qty = _to_decimal(row.total_returned)
        net_qty = max(gross_qty - returned_qty, Decimal("0.00"))
        items.append(
            OutwardHistoryItem(
                dispatch_id=row.dispatch_id,
                dispatch_number=row.dispatch_number,
                order_id=row.order_id,
                order_number=row.order_number,
                order_date=row.order_date,
                customer_id=row.customer_id,
                customer_name=row.customer_name,
                customer_code=row.customer_code,
                warehouse_id=row.warehouse_id,
                warehouse_name=row.warehouse_name,
                status=row.status,
                unit=row.unit,
                vehicle_number=row.vehicle_number,
                driver_name=row.driver_name,
                transporter_name=row.transporter_name,
                weighbridge_slip_number=row.weighbridge_slip_number,
                gross_weight=_to_optional_decimal(row.gross_weight),
                tare_weight=_to_optional_decimal(row.tare_weight),
                net_weight=_to_optional_decimal(row.net_weight),
                weight_unit=row.weight_unit or "KG",
                dispatched_at=row.dispatched_at,
                gate_pass_id=row.gate_pass_id,
                gate_pass_number=row.gate_pass_number,
                gate_pass_status=row.gate_pass_status,
                departed_at=row.departed_at,
                gross_dispatched_quantity=gross_qty,
                returned_quantity=returned_qty,
                net_dispatched_quantity=net_qty,
                returns_count=row.returns_count or 0,
                dispatched_by_user_name=None if is_customer else row.dispatcher_name,
            )
        )

    return build_report_page(
        items=items,
        total=total,
        limit=clean_limit,
        offset=clean_offset,
        unit_summaries=unit_summaries,
    )


# ============================================================================
# Report 6: Booking & Reservation History Report
# ============================================================================

async def get_booking_history_report(
    db: AsyncSession,
    org_id: uuid.UUID,
    current_user: User,
    *,
    from_date: Optional[date] = None,
    to_date: Optional[date] = None,
    customer_id: Optional[uuid.UUID] = None,
    warehouse_id: Optional[uuid.UUID] = None,
    status_filter: Optional[BookingStatus] = None,
    commodity: Optional[str] = None,
    only_active_reservations: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> ReportPageResponse[BookingReportItem]:
    """
    Generate paginated advance booking and capacity reservation history report.
    Authoritative source: Booking and BookingAllocation.
    Reports commercial request figures separately from physical slot allocation holds.
    """
    clean_limit, clean_offset = validate_pagination(limit, offset)

    try:
        date_bounds = resolve_date_filter_boundaries(from_date, to_date)
    except DateRangeValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )

    # 1. Customer role sandboxing
    is_customer = current_user.role == UserRole.CUSTOMER
    if is_customer:
        if not current_user.customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customer user account is not linked to a customer record.",
            )
        if customer_id and customer_id != current_user.customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customers are not permitted to access or override other customer records.",
            )
        target_customer_id: Optional[uuid.UUID] = current_user.customer_id
    else:
        if customer_id:
            cust_check = (
                await db.execute(
                    select(Customer.id).where(Customer.id == customer_id, Customer.organization_id == org_id)
                )
            ).scalar_one_or_none()
            if not cust_check:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Customer record not found.",
                )
            target_customer_id = customer_id
        else:
            target_customer_id = None

    # 2. Allocation aggregation CTE to prevent Cartesian multiplication
    alloc_agg = (
        select(
            BookingAllocation.booking_id,
            func.coalesce(func.sum(BookingAllocation.reserved_quantity), Decimal("0.00")).label("allocated_reserved"),
            func.coalesce(func.sum(BookingAllocation.received_quantity), Decimal("0.00")).label("allocated_received"),
            func.coalesce(
                func.sum(
                    case(
                        (
                            BookingAllocation.reserved_quantity > BookingAllocation.received_quantity,
                            BookingAllocation.reserved_quantity - BookingAllocation.received_quantity,
                        ),
                        else_=Decimal("0.00"),
                    )
                ),
                Decimal("0.00"),
            ).label("allocated_remaining"),
            func.count(BookingAllocation.id).label("slots_count"),
        )
        .where(BookingAllocation.organization_id == org_id)
        .group_by(BookingAllocation.booking_id)
        .cte("alloc_agg")
    )

    now_utc = datetime.now(timezone.utc)

    # 3. Base filters on Booking
    where_clauses = [
        Booking.organization_id == org_id,
        Booking.booking_date >= date_bounds.start_date,
        Booking.booking_date <= date_bounds.end_date,
    ]
    if target_customer_id:
        where_clauses.append(Booking.customer_id == target_customer_id)
    if warehouse_id:
        where_clauses.append(Booking.warehouse_id == warehouse_id)
    if status_filter:
        where_clauses.append(Booking.status == status_filter)
    if commodity:
        where_clauses.append(func.lower(Booking.commodity).contains(commodity.lower().strip()))
    if only_active_reservations:
        where_clauses.append(
            Booking.status.in_([BookingStatus.PENDING, BookingStatus.CONFIRMED, BookingStatus.PARTIALLY_RECEIVED])
        )
        where_clauses.append(or_(Booking.expires_at.is_(None), Booking.expires_at > now_utc))

    # 4. Count query
    count_stmt = (
        select(func.count(Booking.id))
        .select_from(Booking)
        .join(Customer, (Customer.id == Booking.customer_id) & (Customer.organization_id == org_id))
        .where(*where_clauses)
    )
    total = (await db.execute(count_stmt)).scalar() or 0

    # 5. Unit-segregated totals summary
    unit_summary_stmt = (
        select(
            Booking.capacity_unit,
            func.coalesce(func.sum(Booking.requested_quantity), Decimal("0.00")).label("total_quantity"),
            func.count(Booking.id).label("item_count"),
        )
        .select_from(Booking)
        .join(Customer, (Customer.id == Booking.customer_id) & (Customer.organization_id == org_id))
        .where(*where_clauses)
        .group_by(Booking.capacity_unit)
        .order_by(Booking.capacity_unit)
    )
    unit_rows = (await db.execute(unit_summary_stmt)).all()
    unit_summaries = [
        UnitQuantitySummary(
            unit=row.capacity_unit,
            total_quantity=_to_decimal(row.total_quantity),
            item_count=row.item_count,
        )
        for row in unit_rows
    ]

    # 6. Paginated items query
    page_stmt = (
        select(
            Booking.id.label("booking_id"),
            Booking.booking_number,
            Booking.booking_date,
            Booking.expected_arrival_date,
            Booking.expires_at,
            Booking.status,
            Booking.customer_id,
            Customer.name.label("customer_name"),
            Customer.code.label("customer_code"),
            Booking.warehouse_id,
            Warehouse.name.label("warehouse_name"),
            Booking.commodity,
            Booking.variety,
            Booking.requested_quantity,
            Booking.received_quantity,
            Booking.capacity_unit,
            alloc_agg.c.allocated_reserved,
            alloc_agg.c.allocated_received,
            alloc_agg.c.allocated_remaining,
            alloc_agg.c.slots_count,
        )
        .select_from(Booking)
        .join(Customer, (Customer.id == Booking.customer_id) & (Customer.organization_id == org_id))
        .outerjoin(Warehouse, (Warehouse.id == Booking.warehouse_id) & (Warehouse.organization_id == org_id))
        .outerjoin(alloc_agg, alloc_agg.c.booking_id == Booking.id)
        .where(*where_clauses)
        .order_by(Booking.booking_date.desc(), Booking.id.desc())
        .limit(clean_limit)
        .offset(clean_offset)
    )
    rows = (await db.execute(page_stmt)).all()

    items: List[BookingReportItem] = []
    for row in rows:
        exp_at = row.expires_at
        if exp_at is not None and exp_at.tzinfo is None:
            exp_at = exp_at.replace(tzinfo=timezone.utc)
        is_active = (
            row.status in [BookingStatus.PENDING, BookingStatus.CONFIRMED, BookingStatus.PARTIALLY_RECEIVED]
            and (exp_at is None or exp_at > now_utc)
        )
        # Active remaining capacity hold: zero if booking is expired, cancelled, or completed
        allocated_remaining = _to_decimal(row.allocated_remaining) if is_active else Decimal("0.00")

        items.append(
            BookingReportItem(
                booking_id=row.booking_id,
                booking_number=row.booking_number,
                booking_date=row.booking_date,
                expected_arrival_date=row.expected_arrival_date,
                expires_at=exp_at,
                status=row.status,
                customer_id=row.customer_id,
                customer_name=row.customer_name,
                customer_code=row.customer_code,
                warehouse_id=row.warehouse_id,
                warehouse_name=row.warehouse_name,
                commodity=row.commodity,
                variety=row.variety,
                requested_quantity=_to_decimal(row.requested_quantity),
                received_quantity=_to_decimal(row.received_quantity),
                allocated_reserved_quantity=_to_decimal(row.allocated_reserved),
                allocated_received_quantity=_to_decimal(row.allocated_received),
                allocated_remaining_reserved_quantity=allocated_remaining,
                capacity_unit=row.capacity_unit,
                # Mask slot details for customer users
                allocated_slots_count=0 if is_customer else (row.slots_count or 0),
                is_active_reservation=is_active,
            )
        )

    return build_report_page(
        items=items,
        total=total,
        limit=clean_limit,
        offset=clean_offset,
        unit_summaries=unit_summaries,
    )


# ============================================================================
# Report 7: Stock Movement Ledger Report
# ============================================================================

async def get_stock_ledger_report(
    db: AsyncSession,
    org_id: uuid.UUID,
    current_user: User,
    *,
    from_date: Optional[date] = None,
    to_date: Optional[date] = None,
    movement_type: Optional[StockMovementType] = None,
    batch_id: Optional[uuid.UUID] = None,
    batch_number: Optional[str] = None,
    customer_id: Optional[uuid.UUID] = None,
    warehouse_id: Optional[uuid.UUID] = None,
    commodity: Optional[str] = None,
    reference_type: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> ReportPageResponse[StockLedgerItem]:
    """
    Generate paginated stock movement ledger report.
    Authoritative source: StockMovement append-only compliance ledger.
    Internal staff only (HTTP 403 for CUSTOMER role).
    """
    if current_user.role == UserRole.CUSTOMER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Customers are not permitted to access the internal inventory movement ledger.",
        )

    clean_limit, clean_offset = validate_pagination(limit, offset)

    try:
        date_bounds = resolve_date_filter_boundaries(from_date, to_date)
    except DateRangeValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )

    # 1. Base filters on StockMovement
    where_clauses = [
        StockMovement.organization_id == org_id,
        StockMovement.created_at >= date_bounds.start_utc,
        StockMovement.created_at < date_bounds.end_utc_exclusive,
    ]
    if movement_type:
        where_clauses.append(StockMovement.movement_type == movement_type)
    if batch_id:
        where_clauses.append(StockMovement.batch_id == batch_id)
    if reference_type:
        where_clauses.append(StockMovement.reference_type == reference_type.strip().upper())

    # Joined table aliases
    src_slot = aliased(StorageSlot, name="src_slot")
    dst_slot = aliased(StorageSlot, name="dst_slot")
    actor = aliased(User, name="actor")

    if customer_id:
        where_clauses.append(InventoryBatch.customer_id == customer_id)
    if commodity:
        where_clauses.append(func.lower(InventoryBatch.commodity).contains(commodity.lower().strip()))
    if batch_number:
        where_clauses.append(func.lower(InventoryBatch.batch_number).contains(batch_number.lower().strip()))
    if warehouse_id:
        # Match movements where source or destination slot belongs to target warehouse
        wh_slots = (
            select(StorageSlot.id)
            .join(Floor, (Floor.id == StorageSlot.floor_id) & (Floor.organization_id == org_id))
            .join(Chamber, (Chamber.id == Floor.chamber_id) & (Chamber.organization_id == org_id))
            .where(StorageSlot.organization_id == org_id, Chamber.warehouse_id == warehouse_id)
        )
        where_clauses.append(
            or_(
                StockMovement.source_slot_id.in_(wh_slots),
                StockMovement.destination_slot_id.in_(wh_slots),
            )
        )

    # 2. Count query
    count_stmt = (
        select(func.count(StockMovement.id))
        .select_from(StockMovement)
        .join(InventoryBatch, (InventoryBatch.id == StockMovement.batch_id) & (InventoryBatch.organization_id == org_id))
        .where(*where_clauses)
    )
    total = (await db.execute(count_stmt)).scalar() or 0

    # 3. Unit-segregated totals summary
    unit_summary_stmt = (
        select(
            StockMovement.unit,
            func.coalesce(func.sum(StockMovement.quantity), Decimal("0.00")).label("total_quantity"),
            func.count(StockMovement.id).label("item_count"),
        )
        .select_from(StockMovement)
        .join(InventoryBatch, (InventoryBatch.id == StockMovement.batch_id) & (InventoryBatch.organization_id == org_id))
        .where(*where_clauses)
        .group_by(StockMovement.unit)
        .order_by(StockMovement.unit)
    )
    unit_rows = (await db.execute(unit_summary_stmt)).all()
    unit_summaries = [
        UnitQuantitySummary(
            unit=row.unit,
            total_quantity=_to_decimal(row.total_quantity),
            item_count=row.item_count,
        )
        for row in unit_rows
    ]

    # 4. Paginated items query
    page_stmt = (
        select(
            StockMovement.id.label("movement_id"),
            StockMovement.created_at,
            StockMovement.movement_type,
            StockMovement.batch_id,
            InventoryBatch.batch_number,
            InventoryBatch.commodity,
            InventoryBatch.variety,
            StockMovement.quantity,
            StockMovement.unit,
            StockMovement.source_slot_id,
            src_slot.code.label("source_slot_code"),
            StockMovement.destination_slot_id,
            dst_slot.code.label("destination_slot_code"),
            StockMovement.reference_type,
            StockMovement.reference_id,
            StockMovement.performed_by_user_id,
            actor.full_name.label("performed_by_user_name"),
            StockMovement.remarks,
        )
        .select_from(StockMovement)
        .join(InventoryBatch, (InventoryBatch.id == StockMovement.batch_id) & (InventoryBatch.organization_id == org_id))
        .outerjoin(src_slot, (src_slot.id == StockMovement.source_slot_id) & (src_slot.organization_id == org_id))
        .outerjoin(dst_slot, (dst_slot.id == StockMovement.destination_slot_id) & (dst_slot.organization_id == org_id))
        .outerjoin(actor, (actor.id == StockMovement.performed_by_user_id) & (actor.organization_id == org_id))
        .where(*where_clauses)
        .order_by(StockMovement.created_at.desc(), StockMovement.id.desc())
        .limit(clean_limit)
        .offset(clean_offset)
    )
    rows = (await db.execute(page_stmt)).all()

    items: List[StockLedgerItem] = [
        StockLedgerItem(
            movement_id=row.movement_id,
            created_at=row.created_at,
            movement_type=row.movement_type,
            batch_id=row.batch_id,
            batch_number=row.batch_number,
            commodity=row.commodity,
            variety=row.variety,
            quantity=_to_decimal(row.quantity),
            unit=row.unit,
            source_slot_id=row.source_slot_id,
            source_slot_code=row.source_slot_code,
            destination_slot_id=row.destination_slot_id,
            destination_slot_code=row.destination_slot_code,
            reference_type=row.reference_type,
            reference_id=row.reference_id,
            performed_by_user_id=row.performed_by_user_id,
            performed_by_user_name=row.performed_by_user_name,
            remarks=row.remarks,
        )
        for row in rows
    ]

    return build_report_page(
        items=items,
        total=total,
        limit=clean_limit,
        offset=clean_offset,
        unit_summaries=unit_summaries,
    )


# ============================================================================
# Report 8: Batch Storage Ageing Report
# ============================================================================

async def get_batch_ageing_report(
    db: AsyncSession,
    org_id: uuid.UUID,
    current_user: User,
    *,
    customer_id: Optional[uuid.UUID] = None,
    warehouse_id: Optional[uuid.UUID] = None,
    commodity: Optional[str] = None,
    variety: Optional[str] = None,
    status_filter: Optional[BatchStatus] = None,
    ageing_bracket: Optional[str] = None,
    min_quantity: Optional[Decimal] = None,
    limit: int = 50,
    offset: int = 0,
) -> ReportPageResponse[BatchAgeingItem]:
    """
    Generate paginated batch storage ageing report.
    Authoritative source: InventoryBatch.received_date and BatchLocation.current_quantity.
    Calculates storage duration in days and classifies batches into standard ageing buckets.
    """
    clean_limit, clean_offset = validate_pagination(limit, offset)
    today_d = datetime.now(timezone.utc).date()

    # 1. Customer role sandboxing
    is_customer = current_user.role == UserRole.CUSTOMER
    if is_customer:
        if not current_user.customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customer user account is not linked to a customer record.",
            )
        if customer_id and customer_id != current_user.customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customers are not permitted to access or override other customer records.",
            )
        target_customer_id: Optional[uuid.UUID] = current_user.customer_id
    else:
        if customer_id:
            cust_check = (
                await db.execute(
                    select(Customer.id).where(Customer.id == customer_id, Customer.organization_id == org_id)
                )
            ).scalar_one_or_none()
            if not cust_check:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Customer record not found.",
                )
            target_customer_id = customer_id
        else:
            target_customer_id = None

    # 2. Base filters on InventoryBatch
    where_clauses = [
        InventoryBatch.organization_id == org_id,
        InventoryBatch.status != BatchStatus.DEPLETED,
        InventoryBatch.current_quantity > Decimal("0.00"),
    ]
    if target_customer_id:
        where_clauses.append(InventoryBatch.customer_id == target_customer_id)
    if commodity:
        where_clauses.append(func.lower(InventoryBatch.commodity).contains(commodity.lower().strip()))
    if variety:
        where_clauses.append(func.lower(InventoryBatch.variety).contains(variety.lower().strip()))
    if status_filter:
        where_clauses.append(InventoryBatch.status == status_filter)
    if min_quantity is not None:
        where_clauses.append(InventoryBatch.current_quantity >= min_quantity)

    if warehouse_id:
        wh_subq = (
            select(distinct(BatchLocation.batch_id))
            .join(StorageSlot, (StorageSlot.id == BatchLocation.storage_slot_id) & (StorageSlot.organization_id == org_id))
            .join(Floor, (Floor.id == StorageSlot.floor_id) & (Floor.organization_id == org_id))
            .join(Chamber, (Chamber.id == Floor.chamber_id) & (Chamber.organization_id == org_id))
            .where(
                BatchLocation.organization_id == org_id,
                Chamber.warehouse_id == warehouse_id,
                BatchLocation.current_quantity > Decimal("0.00"),
            )
        )
        where_clauses.append(InventoryBatch.id.in_(wh_subq))

    # Ageing bracket date-window filter
    if ageing_bracket:
        clean_bracket = ageing_bracket.strip()
        valid_brackets = {"0-30", "31-60", "61-90", "91-180", ">180"}
        if clean_bracket not in valid_brackets:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid ageing bracket '{clean_bracket}'. Valid brackets: {', '.join(sorted(valid_brackets))}",
            )
        if clean_bracket == "0-30":
            where_clauses.append(InventoryBatch.received_date >= today_d - timedelta(days=30))
        elif clean_bracket == "31-60":
            where_clauses.append(InventoryBatch.received_date >= today_d - timedelta(days=60))
            where_clauses.append(InventoryBatch.received_date <= today_d - timedelta(days=31))
        elif clean_bracket == "61-90":
            where_clauses.append(InventoryBatch.received_date >= today_d - timedelta(days=90))
            where_clauses.append(InventoryBatch.received_date <= today_d - timedelta(days=61))
        elif clean_bracket == "91-180":
            where_clauses.append(InventoryBatch.received_date >= today_d - timedelta(days=180))
            where_clauses.append(InventoryBatch.received_date <= today_d - timedelta(days=91))
        elif clean_bracket == ">180":
            where_clauses.append(InventoryBatch.received_date < today_d - timedelta(days=180))

    # 3. Count query
    count_stmt = (
        select(func.count(InventoryBatch.id))
        .select_from(InventoryBatch)
        .join(Customer, (Customer.id == InventoryBatch.customer_id) & (Customer.organization_id == org_id))
        .where(*where_clauses)
    )
    total = (await db.execute(count_stmt)).scalar() or 0

    # 4. Unit-segregated totals summary
    unit_summary_stmt = (
        select(
            InventoryBatch.unit,
            func.coalesce(func.sum(InventoryBatch.current_quantity), Decimal("0.00")).label("total_quantity"),
            func.count(distinct(InventoryBatch.id)).label("item_count"),
        )
        .select_from(InventoryBatch)
        .join(Customer, (Customer.id == InventoryBatch.customer_id) & (Customer.organization_id == org_id))
        .where(*where_clauses)
        .group_by(InventoryBatch.unit)
        .order_by(InventoryBatch.unit)
    )
    unit_rows = (await db.execute(unit_summary_stmt)).all()
    unit_summaries = [
        UnitQuantitySummary(
            unit=row.unit,
            total_quantity=_to_decimal(row.total_quantity),
            item_count=row.item_count,
        )
        for row in unit_rows
    ]

    # 5. Paginated batch query (Phase 1)
    page_stmt = (
        select(
            InventoryBatch.id.label("batch_id"),
            InventoryBatch.batch_number,
            InventoryBatch.customer_id,
            Customer.name.label("customer_name"),
            Customer.code.label("customer_code"),
            InventoryBatch.commodity,
            InventoryBatch.variety,
            InventoryBatch.grade,
            InventoryBatch.original_quantity,
            InventoryBatch.current_quantity,
            InventoryBatch.unit,
            InventoryBatch.received_date,
            InventoryBatch.status,
        )
        .select_from(InventoryBatch)
        .join(Customer, (Customer.id == InventoryBatch.customer_id) & (Customer.organization_id == org_id))
        .where(*where_clauses)
        .order_by(
            InventoryBatch.received_date.asc(),
            InventoryBatch.batch_number.asc(),
            InventoryBatch.id.asc(),
        )
        .limit(clean_limit)
        .offset(clean_offset)
    )
    batch_rows = (await db.execute(page_stmt)).all()

    # 6. Fetch warehouse and slot mappings for only the batches in this page (Phase 2)
    batch_ids = [r.batch_id for r in batch_rows]
    slot_map: Dict[uuid.UUID, List[str]] = {}
    warehouse_map: Dict[uuid.UUID, str] = {}

    if batch_ids and not is_customer:
        loc_stmt = (
            select(
                BatchLocation.batch_id,
                StorageSlot.code.label("slot_code"),
                Warehouse.name.label("warehouse_name"),
            )
            .select_from(BatchLocation)
            .join(StorageSlot, (StorageSlot.id == BatchLocation.storage_slot_id) & (StorageSlot.organization_id == org_id))
            .join(Floor, (Floor.id == StorageSlot.floor_id) & (Floor.organization_id == org_id))
            .join(Chamber, (Chamber.id == Floor.chamber_id) & (Chamber.organization_id == org_id))
            .join(Warehouse, (Warehouse.id == Chamber.warehouse_id) & (Warehouse.organization_id == org_id))
            .where(
                BatchLocation.organization_id == org_id,
                BatchLocation.batch_id.in_(batch_ids),
                BatchLocation.current_quantity > Decimal("0.00"),
            )
            .order_by(StorageSlot.code.asc())
        )
        loc_rows = (await db.execute(loc_stmt)).all()
        for loc in loc_rows:
            slot_map.setdefault(loc.batch_id, []).append(loc.slot_code)
            if loc.batch_id not in warehouse_map:
                warehouse_map[loc.batch_id] = loc.warehouse_name
    elif batch_ids and is_customer:
        wh_stmt = (
            select(
                BatchLocation.batch_id,
                Warehouse.name.label("warehouse_name"),
            )
            .distinct()
            .select_from(BatchLocation)
            .join(StorageSlot, (StorageSlot.id == BatchLocation.storage_slot_id) & (StorageSlot.organization_id == org_id))
            .join(Floor, (Floor.id == StorageSlot.floor_id) & (Floor.organization_id == org_id))
            .join(Chamber, (Chamber.id == Floor.chamber_id) & (Chamber.organization_id == org_id))
            .join(Warehouse, (Warehouse.id == Chamber.warehouse_id) & (Warehouse.organization_id == org_id))
            .where(
                BatchLocation.organization_id == org_id,
                BatchLocation.batch_id.in_(batch_ids),
                BatchLocation.current_quantity > Decimal("0.00"),
            )
        )
        wh_rows = (await db.execute(wh_stmt)).all()
        for wh in wh_rows:
            warehouse_map[wh.batch_id] = wh.warehouse_name

    items: List[BatchAgeingItem] = []
    for row in batch_rows:
        days_in_storage = max((today_d - row.received_date).days, 0)
        items.append(
            BatchAgeingItem(
                batch_id=row.batch_id,
                batch_number=row.batch_number,
                customer_id=row.customer_id,
                customer_name=row.customer_name,
                customer_code=row.customer_code,
                warehouse_name=warehouse_map.get(row.batch_id, "Unknown Facility"),
                # Mask slot codes for customer users
                slot_codes=None if is_customer else slot_map.get(row.batch_id, []),
                commodity=row.commodity,
                variety=row.variety,
                grade=row.grade,
                original_quantity=_to_decimal(row.original_quantity),
                current_quantity=_to_decimal(row.current_quantity),
                unit=row.unit,
                received_date=row.received_date,
                days_in_storage=days_in_storage,
                ageing_bracket=calculate_ageing_bracket(days_in_storage),
                status=row.status,
            )
        )

    return build_report_page(
        items=items,
        total=total,
        limit=clean_limit,
        offset=clean_offset,
        unit_summaries=unit_summaries,
    )


# ============================================================================
# Phase 3D.5: CSV Streaming Export Services
# ============================================================================

async def stream_current_stock_csv(
    db: AsyncSession,
    org_id: uuid.UUID,
    current_user: User,
    *,
    warehouse_id: Optional[uuid.UUID] = None,
    chamber_id: Optional[uuid.UUID] = None,
    storage_slot_id: Optional[uuid.UUID] = None,
    customer_id: Optional[uuid.UUID] = None,
    commodity: Optional[str] = None,
    variety: Optional[str] = None,
    status_filter: Optional[BatchStatus] = None,
    min_quantity: Optional[Decimal] = None,
) -> AsyncIterator[str]:
    """Stream current physical stock report as CSV rows with formula-injection protection and customer masking."""
    is_customer = current_user.role == UserRole.CUSTOMER
    if is_customer:
        if not current_user.customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customer user account is not linked to a customer record.",
            )
        if customer_id and customer_id != current_user.customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customers are not permitted to access or override other customer records.",
            )
        target_customer_id: Optional[uuid.UUID] = current_user.customer_id
        target_storage_slot_id: Optional[uuid.UUID] = None
    else:
        if customer_id:
            cust_check = (
                await db.execute(
                    select(Customer.id).where(Customer.id == customer_id, Customer.organization_id == org_id)
                )
            ).scalar_one_or_none()
            if not cust_check:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Customer record not found.",
                )
            target_customer_id = customer_id
        else:
            target_customer_id = None
        target_storage_slot_id = storage_slot_id

    where_clauses = [
        InventoryBatch.organization_id == org_id,
        BatchLocation.organization_id == org_id,
        BatchLocation.current_quantity > Decimal("0.00"),
        InventoryBatch.status != BatchStatus.DEPLETED,
    ]
    if target_customer_id:
        where_clauses.append(InventoryBatch.customer_id == target_customer_id)
    if warehouse_id:
        where_clauses.append(Chamber.warehouse_id == warehouse_id)
    if chamber_id:
        where_clauses.append(Floor.chamber_id == chamber_id)
    if target_storage_slot_id:
        where_clauses.append(BatchLocation.storage_slot_id == target_storage_slot_id)
    if commodity:
        where_clauses.append(func.lower(InventoryBatch.commodity).contains(commodity.lower().strip()))
    if variety:
        where_clauses.append(func.lower(InventoryBatch.variety).contains(variety.lower().strip()))
    if status_filter:
        where_clauses.append(InventoryBatch.status == status_filter)
    if min_quantity is not None:
        where_clauses.append(BatchLocation.current_quantity >= min_quantity)

    stmt = (
        select(
            InventoryBatch.batch_number,
            Customer.name.label("customer_name"),
            Customer.code.label("customer_code"),
            Warehouse.name.label("warehouse_name"),
            Chamber.name.label("chamber_name"),
            Floor.floor_number,
            StorageSlot.code.label("slot_code"),
            InventoryBatch.commodity,
            InventoryBatch.variety,
            InventoryBatch.grade,
            BatchLocation.current_quantity,
            BatchLocation.unit,
            InventoryBatch.received_date,
            InventoryBatch.status.label("batch_status"),
        )
        .select_from(BatchLocation)
        .join(InventoryBatch, (InventoryBatch.id == BatchLocation.batch_id) & (InventoryBatch.organization_id == org_id))
        .join(Customer, (Customer.id == InventoryBatch.customer_id) & (Customer.organization_id == org_id))
        .join(StorageSlot, (StorageSlot.id == BatchLocation.storage_slot_id) & (StorageSlot.organization_id == org_id))
        .join(Floor, (Floor.id == StorageSlot.floor_id) & (Floor.organization_id == org_id))
        .join(Chamber, (Chamber.id == Floor.chamber_id) & (Chamber.organization_id == org_id))
        .join(Warehouse, (Warehouse.id == Chamber.warehouse_id) & (Warehouse.organization_id == org_id))
        .where(*where_clauses)
        .order_by(
            Warehouse.name.asc(),
            Chamber.name.asc(),
            Floor.floor_number.asc(),
            StorageSlot.code.asc(),
            InventoryBatch.batch_number.asc(),
        )
        .execution_options(yield_per=100)
    )

    async def row_generator() -> AsyncIterator[str]:
        today_d = datetime.now(timezone.utc).date()
        stream = await db.stream(stmt)
        try:
            headers = [
                "Batch Number", "Customer Name", "Customer Code", "Warehouse",
                "Chamber", "Floor", "Slot Code", "Commodity", "Variety", "Grade",
                "Current Quantity", "Unit", "Received Date", "Days in Storage", "Status",
            ]
            yield serialize_csv_rows([headers])

            async for row in stream:
                days_in_storage = max((today_d - row.received_date).days, 0)
                yield serialize_csv_rows([[
                    row.batch_number,
                    row.customer_name,
                    row.customer_code,
                    row.warehouse_name,
                    "" if is_customer else (row.chamber_name or ""),
                    "" if is_customer else (row.floor_number if row.floor_number is not None else ""),
                    "" if is_customer else (row.slot_code or ""),
                    row.commodity,
                    row.variety,
                    row.grade or "",
                    _to_decimal(row.current_quantity),
                    row.unit.value if hasattr(row.unit, "value") else str(row.unit),
                    row.received_date,
                    days_in_storage,
                    row.batch_status.value if hasattr(row.batch_status, "value") else str(row.batch_status),
                ]])
        finally:
            try:
                await stream.close()
            except Exception:
                logger.warning("Error closing AsyncResult cursor stream in stream_current_stock_csv", exc_info=True)

    return row_generator()


async def stream_warehouse_capacity_csv(
    db: AsyncSession,
    org_id: uuid.UUID,
    current_user: User,
    *,
    warehouse_id: Optional[uuid.UUID] = None,
    chamber_id: Optional[uuid.UUID] = None,
    floor_id: Optional[uuid.UUID] = None,
    slot_status: Optional[SlotStatus] = None,
    capacity_unit: Optional[CapacityUnit] = None,
    only_over_capacity: bool = False,
    only_available: bool = False,
) -> AsyncIterator[str]:
    """Stream warehouse capacity and utilization report as CSV rows (internal staff only)."""
    if current_user.role == UserRole.CUSTOMER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Customers are not permitted to access warehouse capacity reports.",
        )

    slot_phys_agg = (
        select(
            BatchLocation.storage_slot_id,
            func.coalesce(func.sum(BatchLocation.current_quantity), Decimal("0.00")).label("physical_occupied"),
            func.count(distinct(BatchLocation.batch_id)).label("stored_batches_count"),
        )
        .join(InventoryBatch, (InventoryBatch.id == BatchLocation.batch_id) & (InventoryBatch.organization_id == org_id))
        .where(
            BatchLocation.organization_id == org_id,
            BatchLocation.current_quantity > Decimal("0.00"),
            InventoryBatch.status != BatchStatus.DEPLETED,
        )
        .group_by(BatchLocation.storage_slot_id)
        .cte("slot_phys_agg")
    )

    now_utc = datetime.now(timezone.utc)
    slot_res_agg = (
        select(
            BookingAllocation.storage_slot_id,
            func.coalesce(
                func.sum(
                    case(
                        (
                            BookingAllocation.reserved_quantity > BookingAllocation.received_quantity,
                            BookingAllocation.reserved_quantity - BookingAllocation.received_quantity,
                        ),
                        else_=Decimal("0.00"),
                    )
                ),
                Decimal("0.00"),
            ).label("active_reservations"),
        )
        .join(Booking, (Booking.id == BookingAllocation.booking_id) & (Booking.organization_id == org_id))
        .where(
            BookingAllocation.organization_id == org_id,
            Booking.status.in_([BookingStatus.PENDING, BookingStatus.CONFIRMED, BookingStatus.PARTIALLY_RECEIVED]),
            or_(Booking.expires_at.is_(None), Booking.expires_at > now_utc),
        )
        .group_by(BookingAllocation.storage_slot_id)
        .cte("slot_res_agg")
    )

    where_clauses = [StorageSlot.organization_id == org_id]
    if warehouse_id:
        where_clauses.append(Chamber.warehouse_id == warehouse_id)
    if chamber_id:
        where_clauses.append(Floor.chamber_id == chamber_id)
    if floor_id:
        where_clauses.append(StorageSlot.floor_id == floor_id)
    if slot_status:
        where_clauses.append(StorageSlot.status == slot_status)
    if capacity_unit:
        where_clauses.append(StorageSlot.capacity_unit == capacity_unit)

    stmt = (
        select(
            Warehouse.name.label("warehouse_name"),
            Chamber.name.label("chamber_name"),
            Floor.floor_number,
            StorageSlot.id.label("slot_id"),
            StorageSlot.code.label("slot_code"),
            StorageSlot.name.label("slot_name"),
            StorageSlot.status.label("slot_status"),
            StorageSlot.capacity.label("nominal_capacity"),
            StorageSlot.capacity_unit,
            func.coalesce(slot_phys_agg.c.physical_occupied, Decimal("0.00")).label("physical_occupied"),
            func.coalesce(slot_res_agg.c.active_reservations, Decimal("0.00")).label("active_reservations"),
            func.coalesce(slot_phys_agg.c.stored_batches_count, 0).label("stored_batches_count"),
        )
        .select_from(StorageSlot)
        .join(Floor, (Floor.id == StorageSlot.floor_id) & (Floor.organization_id == org_id))
        .join(Chamber, (Chamber.id == Floor.chamber_id) & (Chamber.organization_id == org_id))
        .join(Warehouse, (Warehouse.id == Chamber.warehouse_id) & (Warehouse.organization_id == org_id))
        .outerjoin(slot_phys_agg, slot_phys_agg.c.storage_slot_id == StorageSlot.id)
        .outerjoin(slot_res_agg, slot_res_agg.c.storage_slot_id == StorageSlot.id)
        .where(*where_clauses)
        .order_by(
            Warehouse.name.asc(),
            Chamber.name.asc(),
            Floor.floor_number.asc(),
            StorageSlot.code.asc(),
        )
        .execution_options(yield_per=100)
    )

    async def row_generator() -> AsyncIterator[str]:
        stream = await db.stream(stmt)
        try:
            headers = [
                "Warehouse", "Chamber", "Floor", "Slot Code", "Slot Name",
                "Slot Status", "Nominal Capacity", "Capacity Unit", "Physical Occupied",
                "Active Reservations", "Available Capacity", "Occupancy Percentage",
                "Over Capacity", "Stored Batches Count",
            ]
            yield serialize_csv_rows([headers])

            async for row in stream:
                nominal = _to_decimal(row.nominal_capacity)
                physical = _to_decimal(row.physical_occupied)
                reserved = _to_decimal(row.active_reservations)
                committed = physical + reserved
                is_over = committed > nominal

                is_usable = row.slot_status not in [SlotStatus.MAINTENANCE, SlotStatus.INACTIVE]
                raw_available = nominal - committed
                if not is_usable:
                    available_capacity = min(raw_available, Decimal("0.00"))
                else:
                    available_capacity = raw_available

                if only_over_capacity and not is_over:
                    continue
                if only_available and available_capacity <= Decimal("0.00"):
                    continue

                if nominal > Decimal("0.00"):
                    occupancy_pct = ((physical / nominal) * Decimal("100.00")).quantize(Decimal("0.01"))
                else:
                    occupancy_pct = None

                yield serialize_csv_rows([[
                    row.warehouse_name,
                    row.chamber_name,
                    row.floor_number,
                    row.slot_code,
                    row.slot_name or "",
                    row.slot_status.value if hasattr(row.slot_status, "value") else str(row.slot_status),
                    nominal,
                    row.capacity_unit.value if hasattr(row.capacity_unit, "value") else str(row.capacity_unit),
                    physical,
                    reserved,
                    available_capacity,
                    occupancy_pct if occupancy_pct is not None else "",
                    "true" if is_over else "false",
                    row.stored_batches_count,
                ]])
        finally:
            try:
                await stream.close()
            except Exception:
                logger.warning("Error closing AsyncResult cursor stream in stream_warehouse_capacity_csv", exc_info=True)

    return row_generator()


async def stream_customer_stock_csv(
    db: AsyncSession,
    org_id: uuid.UUID,
    current_user: User,
    *,
    customer_id: Optional[uuid.UUID] = None,
    commodity: Optional[str] = None,
    variety: Optional[str] = None,
    status_filter: Optional[BatchStatus] = None,
    warehouse_id: Optional[uuid.UUID] = None,
) -> AsyncIterator[str]:
    """Stream customer stock statement report as CSV rows with bounded batching."""
    is_customer = current_user.role == UserRole.CUSTOMER
    if is_customer:
        if not current_user.customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customer user account is not linked to a customer record.",
            )
        if customer_id and customer_id != current_user.customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customers are not permitted to access or override other customer records.",
            )
        target_customer_id: Optional[uuid.UUID] = current_user.customer_id
    else:
        if customer_id:
            cust_check = (
                await db.execute(
                    select(Customer.id).where(Customer.id == customer_id, Customer.organization_id == org_id)
                )
            ).scalar_one_or_none()
            if not cust_check:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Customer record not found.",
                )
            target_customer_id = customer_id
        else:
            target_customer_id = None

    where_clauses = [
        InventoryBatch.organization_id == org_id,
        InventoryBatch.status != BatchStatus.DEPLETED,
        InventoryBatch.current_quantity > Decimal("0.00"),
    ]
    if target_customer_id:
        where_clauses.append(InventoryBatch.customer_id == target_customer_id)
    if commodity:
        where_clauses.append(func.lower(InventoryBatch.commodity).contains(commodity.lower().strip()))
    if variety:
        where_clauses.append(func.lower(InventoryBatch.variety).contains(variety.lower().strip()))
    if status_filter:
        where_clauses.append(InventoryBatch.status == status_filter)

    if warehouse_id:
        wh_subq = (
            select(BatchLocation.batch_id)
            .distinct()
            .join(StorageSlot, (StorageSlot.id == BatchLocation.storage_slot_id) & (StorageSlot.organization_id == org_id))
            .join(Floor, (Floor.id == StorageSlot.floor_id) & (Floor.organization_id == org_id))
            .join(Chamber, (Chamber.id == Floor.chamber_id) & (Chamber.organization_id == org_id))
            .where(
                BatchLocation.organization_id == org_id,
                Chamber.warehouse_id == warehouse_id,
                BatchLocation.current_quantity > Decimal("0.00"),
            )
        )
        where_clauses.append(InventoryBatch.id.in_(wh_subq))

    stmt = (
        select(
            InventoryBatch.id.label("batch_id"),
            Customer.name.label("customer_name"),
            Customer.code.label("customer_code"),
            Customer.customer_type,
            InventoryBatch.batch_number,
            InventoryBatch.commodity,
            InventoryBatch.variety,
            InventoryBatch.grade,
            InventoryBatch.original_quantity,
            InventoryBatch.current_quantity,
            InventoryBatch.unit,
            InventoryBatch.received_date,
            InventoryBatch.status.label("batch_status"),
        )
        .select_from(InventoryBatch)
        .join(Customer, (Customer.id == InventoryBatch.customer_id) & (Customer.organization_id == org_id))
        .where(*where_clauses)
        .order_by(
            Customer.name.asc(),
            InventoryBatch.batch_number.asc(),
            InventoryBatch.id.asc(),
        )
        .execution_options(yield_per=100)
    )

    async def row_generator() -> AsyncIterator[str]:
        today_d = datetime.now(timezone.utc).date()

        async def flush_chunk(rows: List[Any]) -> str:
            if not rows:
                return ""
            batch_ids = [r.batch_id for r in rows]
            slot_map: Dict[uuid.UUID, List[str]] = {}
            warehouse_map: Dict[uuid.UUID, str] = {}

            if batch_ids and not is_customer:
                loc_stmt = (
                    select(
                        BatchLocation.batch_id,
                        StorageSlot.code.label("slot_code"),
                        Warehouse.name.label("warehouse_name"),
                    )
                    .select_from(BatchLocation)
                    .join(StorageSlot, (StorageSlot.id == BatchLocation.storage_slot_id) & (StorageSlot.organization_id == org_id))
                    .join(Floor, (Floor.id == StorageSlot.floor_id) & (Floor.organization_id == org_id))
                    .join(Chamber, (Chamber.id == Floor.chamber_id) & (Chamber.organization_id == org_id))
                    .join(Warehouse, (Warehouse.id == Chamber.warehouse_id) & (Warehouse.organization_id == org_id))
                    .where(
                        BatchLocation.organization_id == org_id,
                        BatchLocation.batch_id.in_(batch_ids),
                        BatchLocation.current_quantity > Decimal("0.00"),
                    )
                    .order_by(StorageSlot.code.asc())
                )
                loc_rows = (await db.execute(loc_stmt)).all()
                for loc in loc_rows:
                    slot_map.setdefault(loc.batch_id, []).append(loc.slot_code)
                    if loc.batch_id not in warehouse_map:
                        warehouse_map[loc.batch_id] = loc.warehouse_name
            elif batch_ids and is_customer:
                wh_stmt = (
                    select(
                        BatchLocation.batch_id,
                        Warehouse.name.label("warehouse_name"),
                    )
                    .distinct()
                    .select_from(BatchLocation)
                    .join(StorageSlot, (StorageSlot.id == BatchLocation.storage_slot_id) & (StorageSlot.organization_id == org_id))
                    .join(Floor, (Floor.id == StorageSlot.floor_id) & (Floor.organization_id == org_id))
                    .join(Chamber, (Chamber.id == Floor.chamber_id) & (Chamber.organization_id == org_id))
                    .join(Warehouse, (Warehouse.id == Chamber.warehouse_id) & (Warehouse.organization_id == org_id))
                    .where(
                        BatchLocation.organization_id == org_id,
                        BatchLocation.batch_id.in_(batch_ids),
                        BatchLocation.current_quantity > Decimal("0.00"),
                    )
                )
                wh_rows = (await db.execute(wh_stmt)).all()
                for wh in wh_rows:
                    warehouse_map[wh.batch_id] = wh.warehouse_name

            csv_rows = []
            for r in rows:
                days_in_storage = max((today_d - r.received_date).days, 0)
                slot_codes_val = "" if is_customer else "; ".join(slot_map.get(r.batch_id, []))
                csv_rows.append([
                    r.customer_name,
                    r.customer_code,
                    r.customer_type.value if hasattr(r.customer_type, "value") else str(r.customer_type),
                    r.batch_number,
                    r.commodity,
                    r.variety,
                    r.grade or "",
                    warehouse_map.get(r.batch_id, "Unknown Facility"),
                    slot_codes_val,
                    _to_decimal(r.original_quantity),
                    _to_decimal(r.current_quantity),
                    r.unit.value if hasattr(r.unit, "value") else str(r.unit),
                    r.received_date,
                    days_in_storage,
                    r.batch_status.value if hasattr(r.batch_status, "value") else str(r.batch_status),
                ])
            return serialize_csv_rows(csv_rows)

        chunk: List[Any] = []
        stream = await db.stream(stmt)
        try:
            headers = [
                "Customer Name", "Customer Code", "Customer Type", "Batch Number",
                "Commodity", "Variety", "Grade", "Warehouse", "Slot Codes",
                "Original Quantity", "Current Quantity", "Unit", "Received Date",
                "Days in Storage", "Status",
            ]
            yield serialize_csv_rows([headers])

            async for row in stream:
                chunk.append(row)
                if len(chunk) >= 100:
                    yield await flush_chunk(chunk)
                    chunk.clear()

            if chunk:
                yield await flush_chunk(chunk)
                chunk.clear()
        finally:
            try:
                await stream.close()
            except Exception:
                logger.warning("Error closing AsyncResult cursor stream in stream_customer_stock_csv", exc_info=True)

    return row_generator()


async def stream_inward_history_csv(
    db: AsyncSession,
    org_id: uuid.UUID,
    current_user: User,
    *,
    from_date: Optional[date] = None,
    to_date: Optional[date] = None,
    customer_id: Optional[uuid.UUID] = None,
    warehouse_id: Optional[uuid.UUID] = None,
    status_filter: Optional[GoodsReceiptStatus] = None,
    commodity: Optional[str] = None,
    vehicle_number: Optional[str] = None,
) -> AsyncIterator[str]:
    """Stream inward / GRN history report as CSV rows with line pre-aggregation."""
    try:
        date_bounds = resolve_date_filter_boundaries(from_date, to_date)
    except DateRangeValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )

    is_customer = current_user.role == UserRole.CUSTOMER
    if is_customer:
        if not current_user.customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customer user account is not linked to a customer record.",
            )
        if customer_id and customer_id != current_user.customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customers are not permitted to access or override other customer records.",
            )
        target_customer_id: Optional[uuid.UUID] = current_user.customer_id
    else:
        if customer_id:
            cust_check = (
                await db.execute(
                    select(Customer.id).where(Customer.id == customer_id, Customer.organization_id == org_id)
                )
            ).scalar_one_or_none()
            if not cust_check:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Customer record not found.",
                )
            target_customer_id = customer_id
        else:
            target_customer_id = None

    lines_agg = (
        select(
            GoodsReceiptLine.goods_receipt_id,
            func.coalesce(func.sum(GoodsReceiptLine.quantity), Decimal("0.00")).label("total_produce_quantity"),
            func.min(GoodsReceiptLine.unit).label("produce_unit"),
            func.count(GoodsReceiptLine.id).label("lines_count"),
        )
        .where(GoodsReceiptLine.organization_id == org_id)
        .group_by(GoodsReceiptLine.goods_receipt_id)
        .cte("lines_agg")
    )

    where_clauses = [
        GoodsReceipt.organization_id == org_id,
        GoodsReceipt.received_at >= date_bounds.start_utc,
        GoodsReceipt.received_at < date_bounds.end_utc_exclusive,
    ]
    if target_customer_id:
        where_clauses.append(GoodsReceipt.customer_id == target_customer_id)
    if warehouse_id:
        where_clauses.append(GoodsReceipt.warehouse_id == warehouse_id)
    if status_filter:
        where_clauses.append(GoodsReceipt.status == status_filter)
    if vehicle_number:
        where_clauses.append(func.lower(GoodsReceipt.vehicle_number).contains(vehicle_number.lower().strip()))
    if commodity:
        comm_subq = (
            select(GoodsReceiptLine.goods_receipt_id)
            .where(
                GoodsReceiptLine.organization_id == org_id,
                func.lower(GoodsReceiptLine.commodity).contains(commodity.lower().strip()),
            )
        )
        where_clauses.append(GoodsReceipt.id.in_(comm_subq))

    creator = aliased(User, name="creator")
    approver = aliased(User, name="approver")

    stmt = (
        select(
            GoodsReceipt.grn_number,
            GoodsReceipt.status.label("grn_status"),
            GoodsReceipt.received_at,
            GoodsReceipt.approved_at,
            Customer.name.label("customer_name"),
            Customer.code.label("customer_code"),
            Warehouse.name.label("warehouse_name"),
            Booking.booking_number,
            GoodsReceipt.vehicle_number,
            GoodsReceipt.driver_name,
            GoodsReceipt.weighbridge_slip_number,
            GoodsReceipt.gross_weight,
            GoodsReceipt.tare_weight,
            GoodsReceipt.net_weight,
            GoodsReceipt.weight_unit,
            lines_agg.c.total_produce_quantity,
            lines_agg.c.produce_unit,
            lines_agg.c.lines_count,
            creator.full_name.label("creator_name"),
            approver.full_name.label("approver_name"),
            GoodsReceipt.notes,
        )
        .select_from(GoodsReceipt)
        .join(Customer, (Customer.id == GoodsReceipt.customer_id) & (Customer.organization_id == org_id))
        .outerjoin(Warehouse, (Warehouse.id == GoodsReceipt.warehouse_id) & (Warehouse.organization_id == org_id))
        .outerjoin(Booking, (Booking.id == GoodsReceipt.booking_id) & (Booking.organization_id == org_id))
        .outerjoin(creator, (creator.id == GoodsReceipt.created_by_user_id) & (creator.organization_id == org_id))
        .outerjoin(approver, (approver.id == GoodsReceipt.approved_by_user_id) & (approver.organization_id == org_id))
        .outerjoin(lines_agg, lines_agg.c.goods_receipt_id == GoodsReceipt.id)
        .where(*where_clauses)
        .order_by(GoodsReceipt.received_at.desc(), GoodsReceipt.id.desc())
        .execution_options(yield_per=100)
    )

    async def row_generator() -> AsyncIterator[str]:
        stream = await db.stream(stmt)
        try:
            headers = [
                "GRN Number", "Status", "Received At (UTC)", "Approved At (UTC)",
                "Customer Name", "Customer Code", "Warehouse", "Booking Number",
                "Vehicle Number", "Driver Name", "Weighbridge Slip", "Gross Weight",
                "Tare Weight", "Net Weight", "Weight Unit", "Total Produce Quantity",
                "Produce Unit", "Lines Count", "Created By", "Approved By", "Notes",
            ]
            yield serialize_csv_rows([headers])

            async for row in stream:
                yield serialize_csv_rows([[
                    row.grn_number,
                    row.grn_status.value if hasattr(row.grn_status, "value") else str(row.grn_status),
                    row.received_at,
                    row.approved_at,
                    row.customer_name,
                    row.customer_code,
                    row.warehouse_name or "",
                    row.booking_number or "",
                    row.vehicle_number,
                    row.driver_name or "",
                    row.weighbridge_slip_number or "",
                    _to_decimal(row.gross_weight),
                    _to_decimal(row.tare_weight),
                    _to_decimal(row.net_weight),
                    row.weight_unit or "KG",
                    _to_decimal(row.total_produce_quantity),
                    row.produce_unit.value if hasattr(row.produce_unit, "value") else str(row.produce_unit or CapacityUnit.BAGS),
                    row.lines_count or 0,
                    "" if is_customer else (row.creator_name or ""),
                    "" if is_customer else (row.approver_name or ""),
                    "" if is_customer else (row.notes or ""),
                ]])
        finally:
            try:
                await stream.close()
            except Exception:
                logger.warning("Error closing AsyncResult cursor stream in stream_inward_history_csv", exc_info=True)

    return row_generator()


async def stream_outward_history_csv(
    db: AsyncSession,
    org_id: uuid.UUID,
    current_user: User,
    *,
    from_date: Optional[date] = None,
    to_date: Optional[date] = None,
    customer_id: Optional[uuid.UUID] = None,
    warehouse_id: Optional[uuid.UUID] = None,
    status_filter: Optional[DispatchStatus] = None,
    order_id: Optional[uuid.UUID] = None,
    vehicle_number: Optional[str] = None,
) -> AsyncIterator[str]:
    """Stream outward / dispatch history report as CSV rows with returns and gate pass data."""
    try:
        date_bounds = resolve_date_filter_boundaries(from_date, to_date)
    except DateRangeValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )

    is_customer = current_user.role == UserRole.CUSTOMER
    if is_customer:
        if not current_user.customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customer user account is not linked to a customer record.",
            )
        if customer_id and customer_id != current_user.customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customers are not permitted to access or override other customer records.",
            )
        target_customer_id: Optional[uuid.UUID] = current_user.customer_id
    else:
        if customer_id:
            cust_check = (
                await db.execute(
                    select(Customer.id).where(Customer.id == customer_id, Customer.organization_id == org_id)
                )
            ).scalar_one_or_none()
            if not cust_check:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Customer record not found.",
                )
            target_customer_id = customer_id
        else:
            target_customer_id = None

    disp_items_agg = (
        select(
            OutwardDispatchItem.dispatch_id,
            func.coalesce(func.sum(OutwardDispatchItem.dispatched_quantity), Decimal("0.00")).label("gross_dispatched"),
        )
        .where(OutwardDispatchItem.organization_id == org_id)
        .group_by(OutwardDispatchItem.dispatch_id)
        .cte("disp_items_agg")
    )

    disp_returns_agg = (
        select(
            OutwardDispatchReturn.dispatch_id,
            func.coalesce(func.sum(OutwardDispatchReturn.returned_quantity), Decimal("0.00")).label("total_returned"),
            func.count(OutwardDispatchReturn.id).label("returns_count"),
        )
        .where(OutwardDispatchReturn.organization_id == org_id)
        .group_by(OutwardDispatchReturn.dispatch_id)
        .cte("disp_returns_agg")
    )

    where_clauses = [
        OutwardDispatch.organization_id == org_id,
        OutwardDispatch.created_at >= date_bounds.start_utc,
        OutwardDispatch.created_at < date_bounds.end_utc_exclusive,
    ]
    if target_customer_id:
        where_clauses.append(OutwardDispatch.customer_id == target_customer_id)
    if warehouse_id:
        where_clauses.append(OutwardDispatch.warehouse_id == warehouse_id)
    if status_filter:
        where_clauses.append(OutwardDispatch.status == status_filter)
    if order_id:
        where_clauses.append(OutwardDispatch.order_id == order_id)
    if vehicle_number:
        where_clauses.append(func.lower(OutwardDispatch.vehicle_number).contains(vehicle_number.lower().strip()))

    dispatcher = aliased(User, name="dispatcher")

    stmt = (
        select(
            OutwardDispatch.dispatch_number,
            OutwardOrder.order_number,
            OutwardOrder.order_date,
            Customer.name.label("customer_name"),
            Customer.code.label("customer_code"),
            Warehouse.name.label("warehouse_name"),
            OutwardDispatch.status.label("dispatch_status"),
            OutwardDispatch.unit,
            OutwardDispatch.vehicle_number,
            OutwardDispatch.driver_name,
            OutwardDispatch.transporter_name,
            OutwardDispatch.weighbridge_slip_number,
            OutwardDispatch.gross_weight,
            OutwardDispatch.tare_weight,
            OutwardDispatch.net_weight,
            OutwardDispatch.weight_unit,
            OutwardDispatch.dispatched_at,
            GatePass.gate_pass_number,
            GatePass.status.label("gate_pass_status"),
            GatePass.departed_at,
            disp_items_agg.c.gross_dispatched,
            disp_returns_agg.c.total_returned,
            disp_returns_agg.c.returns_count,
            dispatcher.full_name.label("dispatcher_name"),
        )
        .select_from(OutwardDispatch)
        .join(OutwardOrder, (OutwardOrder.id == OutwardDispatch.order_id) & (OutwardOrder.organization_id == org_id))
        .join(Customer, (Customer.id == OutwardDispatch.customer_id) & (Customer.organization_id == org_id))
        .join(Warehouse, (Warehouse.id == OutwardDispatch.warehouse_id) & (Warehouse.organization_id == org_id))
        .outerjoin(dispatcher, (dispatcher.id == OutwardDispatch.dispatched_by_user_id) & (dispatcher.organization_id == org_id))
        .outerjoin(GatePass, (GatePass.dispatch_id == OutwardDispatch.id) & (GatePass.organization_id == org_id))
        .outerjoin(disp_items_agg, disp_items_agg.c.dispatch_id == OutwardDispatch.id)
        .outerjoin(disp_returns_agg, disp_returns_agg.c.dispatch_id == OutwardDispatch.id)
        .where(*where_clauses)
        .order_by(OutwardDispatch.created_at.desc(), OutwardDispatch.id.desc())
        .execution_options(yield_per=100)
    )

    async def row_generator() -> AsyncIterator[str]:
        stream = await db.stream(stmt)
        try:
            headers = [
                "Dispatch Number", "Order Number", "Order Date", "Customer Name",
                "Customer Code", "Warehouse", "Status", "Unit", "Vehicle Number",
                "Driver Name", "Transporter Name", "Weighbridge Slip", "Gross Weight",
                "Tare Weight", "Net Weight", "Weight Unit", "Dispatched At (UTC)",
                "Gate Pass Number", "Gate Pass Status", "Departed At (UTC)",
                "Gross Dispatched Quantity", "Returned Quantity", "Net Dispatched Quantity",
                "Returns Count", "Dispatched By",
            ]
            yield serialize_csv_rows([headers])

            async for row in stream:
                gross_qty = _to_decimal(row.gross_dispatched)
                returned_qty = _to_decimal(row.total_returned)
                net_qty = max(gross_qty - returned_qty, Decimal("0.00"))
                yield serialize_csv_rows([[
                    row.dispatch_number,
                    row.order_number,
                    row.order_date,
                    row.customer_name,
                    row.customer_code,
                    row.warehouse_name,
                    row.dispatch_status.value if hasattr(row.dispatch_status, "value") else str(row.dispatch_status),
                    row.unit.value if hasattr(row.unit, "value") else str(row.unit),
                    row.vehicle_number or "",
                    row.driver_name or "",
                    row.transporter_name or "",
                    row.weighbridge_slip_number or "",
                    _to_optional_decimal(row.gross_weight) if row.gross_weight is not None else "",
                    _to_optional_decimal(row.tare_weight) if row.tare_weight is not None else "",
                    _to_optional_decimal(row.net_weight) if row.net_weight is not None else "",
                    row.weight_unit or "KG",
                    row.dispatched_at,
                    row.gate_pass_number or "",
                    row.gate_pass_status.value if (row.gate_pass_status and hasattr(row.gate_pass_status, "value")) else (str(row.gate_pass_status) if row.gate_pass_status else ""),
                    row.departed_at,
                    gross_qty,
                    returned_qty,
                    net_qty,
                    row.returns_count or 0,
                    "" if is_customer else (row.dispatcher_name or ""),
                ]])
        finally:
            try:
                await stream.close()
            except Exception:
                logger.warning("Error closing AsyncResult cursor stream in stream_outward_history_csv", exc_info=True)

    return row_generator()


async def stream_booking_history_csv(
    db: AsyncSession,
    org_id: uuid.UUID,
    current_user: User,
    *,
    from_date: Optional[date] = None,
    to_date: Optional[date] = None,
    customer_id: Optional[uuid.UUID] = None,
    warehouse_id: Optional[uuid.UUID] = None,
    status_filter: Optional[BookingStatus] = None,
    commodity: Optional[str] = None,
    only_active_reservations: bool = False,
) -> AsyncIterator[str]:
    """Stream booking and reservation history report as CSV rows."""
    try:
        date_bounds = resolve_date_filter_boundaries(from_date, to_date)
    except DateRangeValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )

    is_customer = current_user.role == UserRole.CUSTOMER
    if is_customer:
        if not current_user.customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customer user account is not linked to a customer record.",
            )
        if customer_id and customer_id != current_user.customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customers are not permitted to access or override other customer records.",
            )
        target_customer_id: Optional[uuid.UUID] = current_user.customer_id
    else:
        if customer_id:
            cust_check = (
                await db.execute(
                    select(Customer.id).where(Customer.id == customer_id, Customer.organization_id == org_id)
                )
            ).scalar_one_or_none()
            if not cust_check:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Customer record not found.",
                )
            target_customer_id = customer_id
        else:
            target_customer_id = None

    alloc_agg = (
        select(
            BookingAllocation.booking_id,
            func.coalesce(func.sum(BookingAllocation.reserved_quantity), Decimal("0.00")).label("allocated_reserved"),
            func.coalesce(func.sum(BookingAllocation.received_quantity), Decimal("0.00")).label("allocated_received"),
            func.coalesce(
                func.sum(
                    case(
                        (
                            BookingAllocation.reserved_quantity > BookingAllocation.received_quantity,
                            BookingAllocation.reserved_quantity - BookingAllocation.received_quantity,
                        ),
                        else_=Decimal("0.00"),
                    )
                ),
                Decimal("0.00"),
            ).label("allocated_remaining"),
            func.count(BookingAllocation.id).label("slots_count"),
        )
        .where(BookingAllocation.organization_id == org_id)
        .group_by(BookingAllocation.booking_id)
        .cte("alloc_agg")
    )

    now_utc = datetime.now(timezone.utc)

    where_clauses = [
        Booking.organization_id == org_id,
        Booking.booking_date >= date_bounds.start_date,
        Booking.booking_date <= date_bounds.end_date,
    ]
    if target_customer_id:
        where_clauses.append(Booking.customer_id == target_customer_id)
    if warehouse_id:
        where_clauses.append(Booking.warehouse_id == warehouse_id)
    if status_filter:
        where_clauses.append(Booking.status == status_filter)
    if commodity:
        where_clauses.append(func.lower(Booking.commodity).contains(commodity.lower().strip()))
    if only_active_reservations:
        where_clauses.append(
            Booking.status.in_([BookingStatus.PENDING, BookingStatus.CONFIRMED, BookingStatus.PARTIALLY_RECEIVED])
        )
        where_clauses.append(or_(Booking.expires_at.is_(None), Booking.expires_at > now_utc))

    stmt = (
        select(
            Booking.booking_number,
            Booking.booking_date,
            Booking.expected_arrival_date,
            Booking.expires_at,
            Booking.status.label("booking_status"),
            Customer.name.label("customer_name"),
            Customer.code.label("customer_code"),
            Warehouse.name.label("warehouse_name"),
            Booking.commodity,
            Booking.variety,
            Booking.requested_quantity,
            Booking.received_quantity,
            Booking.capacity_unit,
            alloc_agg.c.allocated_reserved,
            alloc_agg.c.allocated_received,
            alloc_agg.c.allocated_remaining,
            alloc_agg.c.slots_count,
        )
        .select_from(Booking)
        .join(Customer, (Customer.id == Booking.customer_id) & (Customer.organization_id == org_id))
        .outerjoin(Warehouse, (Warehouse.id == Booking.warehouse_id) & (Warehouse.organization_id == org_id))
        .outerjoin(alloc_agg, alloc_agg.c.booking_id == Booking.id)
        .where(*where_clauses)
        .order_by(Booking.booking_date.desc(), Booking.id.desc())
        .execution_options(yield_per=100)
    )

    async def row_generator() -> AsyncIterator[str]:
        stream = await db.stream(stmt)
        try:
            headers = [
                "Booking Number", "Booking Date", "Expected Arrival Date",
                "Expires At (UTC)", "Status", "Customer Name", "Customer Code",
                "Warehouse", "Commodity", "Variety", "Requested Quantity",
                "Received Quantity", "Allocated Reserved Quantity",
                "Allocated Received Quantity", "Allocated Remaining Reserved Quantity",
                "Capacity Unit", "Allocated Slots Count", "Active Reservation",
            ]
            yield serialize_csv_rows([headers])

            async for row in stream:
                exp_at = row.expires_at
                if exp_at is not None and exp_at.tzinfo is None:
                    exp_at = exp_at.replace(tzinfo=timezone.utc)
                is_active = (
                    row.booking_status in [BookingStatus.PENDING, BookingStatus.CONFIRMED, BookingStatus.PARTIALLY_RECEIVED]
                    and (exp_at is None or exp_at > now_utc)
                )
                allocated_remaining = _to_decimal(row.allocated_remaining) if is_active else Decimal("0.00")
                slots_count = 0 if is_customer else (row.slots_count or 0)

                yield serialize_csv_rows([[
                    row.booking_number,
                    row.booking_date,
                    row.expected_arrival_date,
                    exp_at,
                    row.booking_status.value if hasattr(row.booking_status, "value") else str(row.booking_status),
                    row.customer_name,
                    row.customer_code,
                    row.warehouse_name or "",
                    row.commodity,
                    row.variety or "",
                    _to_decimal(row.requested_quantity),
                    _to_decimal(row.received_quantity),
                    _to_decimal(row.allocated_reserved),
                    _to_decimal(row.allocated_received),
                    allocated_remaining,
                    row.capacity_unit.value if hasattr(row.capacity_unit, "value") else str(row.capacity_unit),
                    slots_count,
                    "true" if is_active else "false",
                ]])
        finally:
            try:
                await stream.close()
            except Exception:
                logger.warning("Error closing AsyncResult cursor stream in stream_booking_history_csv", exc_info=True)

    return row_generator()


async def stream_stock_ledger_csv(
    db: AsyncSession,
    org_id: uuid.UUID,
    current_user: User,
    *,
    from_date: Optional[date] = None,
    to_date: Optional[date] = None,
    movement_type: Optional[StockMovementType] = None,
    batch_id: Optional[uuid.UUID] = None,
    batch_number: Optional[str] = None,
    customer_id: Optional[uuid.UUID] = None,
    warehouse_id: Optional[uuid.UUID] = None,
    commodity: Optional[str] = None,
    reference_type: Optional[str] = None,
) -> AsyncIterator[str]:
    """Stream stock movement ledger as CSV rows (internal staff only)."""
    if current_user.role == UserRole.CUSTOMER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Customers are not permitted to access the internal inventory movement ledger.",
        )

    try:
        date_bounds = resolve_date_filter_boundaries(from_date, to_date)
    except DateRangeValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )

    where_clauses = [
        StockMovement.organization_id == org_id,
        StockMovement.created_at >= date_bounds.start_utc,
        StockMovement.created_at < date_bounds.end_utc_exclusive,
    ]
    if movement_type:
        where_clauses.append(StockMovement.movement_type == movement_type)
    if batch_id:
        where_clauses.append(StockMovement.batch_id == batch_id)
    if reference_type:
        where_clauses.append(StockMovement.reference_type == reference_type.strip().upper())
    if customer_id:
        where_clauses.append(InventoryBatch.customer_id == customer_id)
    if commodity:
        where_clauses.append(func.lower(InventoryBatch.commodity).contains(commodity.lower().strip()))
    if batch_number:
        where_clauses.append(func.lower(InventoryBatch.batch_number).contains(batch_number.lower().strip()))
    if warehouse_id:
        wh_slots = (
            select(StorageSlot.id)
            .join(Floor, (Floor.id == StorageSlot.floor_id) & (Floor.organization_id == org_id))
            .join(Chamber, (Chamber.id == Floor.chamber_id) & (Chamber.organization_id == org_id))
            .where(StorageSlot.organization_id == org_id, Chamber.warehouse_id == warehouse_id)
        )
        where_clauses.append(
            or_(
                StockMovement.source_slot_id.in_(wh_slots),
                StockMovement.destination_slot_id.in_(wh_slots),
            )
        )

    src_slot = aliased(StorageSlot, name="src_slot")
    dst_slot = aliased(StorageSlot, name="dst_slot")
    actor = aliased(User, name="actor")

    stmt = (
        select(
            StockMovement.created_at,
            StockMovement.movement_type,
            InventoryBatch.batch_number,
            InventoryBatch.commodity,
            InventoryBatch.variety,
            StockMovement.quantity,
            StockMovement.unit,
            src_slot.code.label("source_slot_code"),
            dst_slot.code.label("destination_slot_code"),
            StockMovement.reference_type,
            StockMovement.reference_id,
            actor.full_name.label("performed_by_user_name"),
            StockMovement.remarks,
        )
        .select_from(StockMovement)
        .join(InventoryBatch, (InventoryBatch.id == StockMovement.batch_id) & (InventoryBatch.organization_id == org_id))
        .outerjoin(src_slot, (src_slot.id == StockMovement.source_slot_id) & (src_slot.organization_id == org_id))
        .outerjoin(dst_slot, (dst_slot.id == StockMovement.destination_slot_id) & (dst_slot.organization_id == org_id))
        .outerjoin(actor, (actor.id == StockMovement.performed_by_user_id) & (actor.organization_id == org_id))
        .where(*where_clauses)
        .order_by(StockMovement.created_at.desc(), StockMovement.id.desc())
        .execution_options(yield_per=100)
    )

    async def row_generator() -> AsyncIterator[str]:
        stream = await db.stream(stmt)
        try:
            headers = [
                "Timestamp (UTC)", "Movement Type", "Batch Number", "Commodity",
                "Variety", "Quantity", "Unit", "Source Slot Code",
                "Destination Slot Code", "Reference Type", "Reference ID",
                "Performed By", "Remarks",
            ]
            yield serialize_csv_rows([headers])

            async for row in stream:
                yield serialize_csv_rows([[
                    row.created_at,
                    row.movement_type.value if hasattr(row.movement_type, "value") else str(row.movement_type),
                    row.batch_number,
                    row.commodity,
                    row.variety or "",
                    _to_decimal(row.quantity),
                    row.unit.value if hasattr(row.unit, "value") else str(row.unit),
                    row.source_slot_code or "",
                    row.destination_slot_code or "",
                    row.reference_type,
                    str(row.reference_id) if row.reference_id else "",
                    row.performed_by_user_name or "",
                    row.remarks or "",
                ]])
        finally:
            try:
                await stream.close()
            except Exception:
                logger.warning("Error closing AsyncResult cursor stream in stream_stock_ledger_csv", exc_info=True)

    return row_generator()


async def stream_batch_ageing_csv(
    db: AsyncSession,
    org_id: uuid.UUID,
    current_user: User,
    *,
    customer_id: Optional[uuid.UUID] = None,
    warehouse_id: Optional[uuid.UUID] = None,
    commodity: Optional[str] = None,
    variety: Optional[str] = None,
    status_filter: Optional[BatchStatus] = None,
    ageing_bracket: Optional[str] = None,
    min_quantity: Optional[Decimal] = None,
) -> AsyncIterator[str]:
    """Stream batch storage ageing report as CSV rows with bounded batching."""
    today_d = datetime.now(timezone.utc).date()

    is_customer = current_user.role == UserRole.CUSTOMER
    if is_customer:
        if not current_user.customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customer user account is not linked to a customer record.",
            )
        if customer_id and customer_id != current_user.customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customers are not permitted to access or override other customer records.",
            )
        target_customer_id: Optional[uuid.UUID] = current_user.customer_id
    else:
        if customer_id:
            cust_check = (
                await db.execute(
                    select(Customer.id).where(Customer.id == customer_id, Customer.organization_id == org_id)
                )
            ).scalar_one_or_none()
            if not cust_check:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Customer record not found.",
                )
            target_customer_id = customer_id
        else:
            target_customer_id = None

    where_clauses = [
        InventoryBatch.organization_id == org_id,
        InventoryBatch.status != BatchStatus.DEPLETED,
        InventoryBatch.current_quantity > Decimal("0.00"),
    ]
    if target_customer_id:
        where_clauses.append(InventoryBatch.customer_id == target_customer_id)
    if commodity:
        where_clauses.append(func.lower(InventoryBatch.commodity).contains(commodity.lower().strip()))
    if variety:
        where_clauses.append(func.lower(InventoryBatch.variety).contains(variety.lower().strip()))
    if status_filter:
        where_clauses.append(InventoryBatch.status == status_filter)
    if min_quantity is not None:
        where_clauses.append(InventoryBatch.current_quantity >= min_quantity)

    if warehouse_id:
        wh_subq = (
            select(distinct(BatchLocation.batch_id))
            .join(StorageSlot, (StorageSlot.id == BatchLocation.storage_slot_id) & (StorageSlot.organization_id == org_id))
            .join(Floor, (Floor.id == StorageSlot.floor_id) & (Floor.organization_id == org_id))
            .join(Chamber, (Chamber.id == Floor.chamber_id) & (Chamber.organization_id == org_id))
            .where(
                BatchLocation.organization_id == org_id,
                Chamber.warehouse_id == warehouse_id,
                BatchLocation.current_quantity > Decimal("0.00"),
            )
        )
        where_clauses.append(InventoryBatch.id.in_(wh_subq))

    if ageing_bracket:
        clean_bracket = ageing_bracket.strip()
        valid_brackets = {"0-30", "31-60", "61-90", "91-180", ">180"}
        if clean_bracket not in valid_brackets:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid ageing bracket '{clean_bracket}'. Valid brackets: {', '.join(sorted(valid_brackets))}",
            )
        if clean_bracket == "0-30":
            where_clauses.append(InventoryBatch.received_date >= today_d - timedelta(days=30))
        elif clean_bracket == "31-60":
            where_clauses.append(InventoryBatch.received_date >= today_d - timedelta(days=60))
            where_clauses.append(InventoryBatch.received_date <= today_d - timedelta(days=31))
        elif clean_bracket == "61-90":
            where_clauses.append(InventoryBatch.received_date >= today_d - timedelta(days=90))
            where_clauses.append(InventoryBatch.received_date <= today_d - timedelta(days=61))
        elif clean_bracket == "91-180":
            where_clauses.append(InventoryBatch.received_date >= today_d - timedelta(days=180))
            where_clauses.append(InventoryBatch.received_date <= today_d - timedelta(days=91))
        elif clean_bracket == ">180":
            where_clauses.append(InventoryBatch.received_date < today_d - timedelta(days=180))

    stmt = (
        select(
            InventoryBatch.id.label("batch_id"),
            InventoryBatch.batch_number,
            Customer.name.label("customer_name"),
            Customer.code.label("customer_code"),
            InventoryBatch.commodity,
            InventoryBatch.variety,
            InventoryBatch.grade,
            InventoryBatch.original_quantity,
            InventoryBatch.current_quantity,
            InventoryBatch.unit,
            InventoryBatch.received_date,
            InventoryBatch.status.label("batch_status"),
        )
        .select_from(InventoryBatch)
        .join(Customer, (Customer.id == InventoryBatch.customer_id) & (Customer.organization_id == org_id))
        .where(*where_clauses)
        .order_by(
            InventoryBatch.received_date.asc(),
            InventoryBatch.batch_number.asc(),
            InventoryBatch.id.asc(),
        )
        .execution_options(yield_per=100)
    )

    async def row_generator() -> AsyncIterator[str]:
        today_d = datetime.now(timezone.utc).date()

        async def flush_chunk(rows: List[Any]) -> str:
            if not rows:
                return ""
            batch_ids = [r.batch_id for r in rows]
            slot_map: Dict[uuid.UUID, List[str]] = {}
            warehouse_map: Dict[uuid.UUID, str] = {}

            if batch_ids and not is_customer:
                loc_stmt = (
                    select(
                        BatchLocation.batch_id,
                        StorageSlot.code.label("slot_code"),
                        Warehouse.name.label("warehouse_name"),
                    )
                    .select_from(BatchLocation)
                    .join(StorageSlot, (StorageSlot.id == BatchLocation.storage_slot_id) & (StorageSlot.organization_id == org_id))
                    .join(Floor, (Floor.id == StorageSlot.floor_id) & (Floor.organization_id == org_id))
                    .join(Chamber, (Chamber.id == Floor.chamber_id) & (Chamber.organization_id == org_id))
                    .join(Warehouse, (Warehouse.id == Chamber.warehouse_id) & (Warehouse.organization_id == org_id))
                    .where(
                        BatchLocation.organization_id == org_id,
                        BatchLocation.batch_id.in_(batch_ids),
                        BatchLocation.current_quantity > Decimal("0.00"),
                    )
                    .order_by(StorageSlot.code.asc())
                )
                loc_rows = (await db.execute(loc_stmt)).all()
                for loc in loc_rows:
                    slot_map.setdefault(loc.batch_id, []).append(loc.slot_code)
                    if loc.batch_id not in warehouse_map:
                        warehouse_map[loc.batch_id] = loc.warehouse_name
            elif batch_ids and is_customer:
                wh_stmt = (
                    select(
                        BatchLocation.batch_id,
                        Warehouse.name.label("warehouse_name"),
                    )
                    .distinct()
                    .select_from(BatchLocation)
                    .join(StorageSlot, (StorageSlot.id == BatchLocation.storage_slot_id) & (StorageSlot.organization_id == org_id))
                    .join(Floor, (Floor.id == StorageSlot.floor_id) & (Floor.organization_id == org_id))
                    .join(Chamber, (Chamber.id == Floor.chamber_id) & (Chamber.organization_id == org_id))
                    .join(Warehouse, (Warehouse.id == Chamber.warehouse_id) & (Warehouse.organization_id == org_id))
                    .where(
                        BatchLocation.organization_id == org_id,
                        BatchLocation.batch_id.in_(batch_ids),
                        BatchLocation.current_quantity > Decimal("0.00"),
                    )
                )
                wh_rows = (await db.execute(wh_stmt)).all()
                for wh in wh_rows:
                    warehouse_map[wh.batch_id] = wh.warehouse_name

            csv_rows = []
            for r in rows:
                days_in_storage = max((today_d - r.received_date).days, 0)
                slot_codes_val = "" if is_customer else "; ".join(slot_map.get(r.batch_id, []))
                csv_rows.append([
                    r.batch_number,
                    r.customer_name,
                    r.customer_code,
                    warehouse_map.get(r.batch_id, "Unknown Facility"),
                    slot_codes_val,
                    r.commodity,
                    r.variety,
                    r.grade or "",
                    _to_decimal(r.original_quantity),
                    _to_decimal(r.current_quantity),
                    r.unit.value if hasattr(r.unit, "value") else str(r.unit),
                    r.received_date,
                    days_in_storage,
                    calculate_ageing_bracket(days_in_storage),
                    r.batch_status.value if hasattr(r.batch_status, "value") else str(r.batch_status),
                ])
            return serialize_csv_rows(csv_rows)

        chunk: List[Any] = []
        stream = await db.stream(stmt)
        try:
            headers = [
                "Batch Number", "Customer Name", "Customer Code", "Warehouse",
                "Slot Codes", "Commodity", "Variety", "Grade", "Original Quantity",
                "Current Quantity", "Unit", "Received Date", "Days in Storage",
                "Ageing Bracket", "Status",
            ]
            yield serialize_csv_rows([headers])

            async for row in stream:
                chunk.append(row)
                if len(chunk) >= 100:
                    yield await flush_chunk(chunk)
                    chunk.clear()

            if chunk:
                yield await flush_chunk(chunk)
                chunk.clear()
        finally:
            try:
                await stream.close()
            except Exception:
                logger.warning("Error closing AsyncResult cursor stream in stream_batch_ageing_csv", exc_info=True)

    return row_generator()
