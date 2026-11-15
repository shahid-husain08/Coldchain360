import uuid
from datetime import datetime, timezone, time
from decimal import Decimal
from typing import Dict, List, Optional, Tuple
from fastapi import HTTPException, status
from sqlalchemy import select, func, case, or_, cast, String
from sqlalchemy.orm import aliased
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.customer import Customer
from app.models.warehouse import Warehouse, Chamber, Floor, StorageSlot
from app.models.booking import Booking, BookingAllocation
from app.models.goods_receipt import GoodsReceipt, GoodsReceiptLine
from app.models.inventory import InventoryBatch, BatchLocation, StockMovement, PhysicalStockCount
from app.models.temperature import TemperatureAlert
from app.models.outward import OutwardOrder, OutwardDispatch, OutwardDispatchItem, OutwardDispatchReturn, GatePass
from app.models.organization import User
from app.models.enums import (
    CapacityUnit,
    StockMovementType,
    SlotStatus,
    BookingStatus,
    GoodsReceiptStatus,
    DispatchStatus,
    OutwardOrderStatus,
    GatePassStatus,
    BatchStatus,
    PhysicalCountStatus,
    TemperatureAlertStatus,
)
from app.schemas.dashboard import (
    UnitQuantityBreakdown,
    UnitCapacityBreakdown,
    SlotStatusBreakdown,
    ThroughputBreakdown,
    ThroughputSummary,
    OperationalQueues,
    RecentStockMovementItem,
    DashboardSummaryResponse,
    WarehouseOverviewItem,
    WarehouseOverviewResponse,
    CustomerBookingCounts,
    CustomerRecentActivityItem,
    CustomerDashboardResponse,
)


def _get_utc_today_boundaries() -> Tuple[datetime, datetime]:
    """Return the start and end timestamps of the current UTC calendar day."""
    now_utc = datetime.now(timezone.utc)
    today_start = datetime.combine(now_utc.date(), time.min).replace(tzinfo=timezone.utc)
    today_end = datetime.combine(now_utc.date(), time.max).replace(tzinfo=timezone.utc)
    return today_start, today_end


async def _get_slot_capacity_and_statuses(
    db: AsyncSession,
    org_id: uuid.UUID,
    warehouse_id: Optional[uuid.UUID] = None,
) -> Tuple[SlotStatusBreakdown, List[UnitCapacityBreakdown], int]:
    """
    Execute slot-first capacity accounting and slot status categorization.
    Computes nominal, physical, reserved, available, occupancy percentage, and over-capacity slot counts.
    Ensures maintenance/inactive slots have 0 available capacity while maintaining signed over-capacity visibility.
    """
    now_utc = datetime.now(timezone.utc)

    # 1. slot_phys CTE
    slot_phys = (
        select(
            BatchLocation.storage_slot_id,
            func.coalesce(func.sum(BatchLocation.current_quantity), Decimal("0.00")).label("physical_stock"),
        )
        .where(BatchLocation.organization_id == org_id)
        .group_by(BatchLocation.storage_slot_id)
        .cte("slot_phys")
    )

    # 2. slot_res CTE (active, unexpired inward reservations)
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

    phys_val = func.coalesce(slot_phys.c.physical_stock, Decimal("0.00"))
    res_val = func.coalesce(slot_res.c.active_reservations, Decimal("0.00"))
    avail_val = case(
        (StorageSlot.status.in_([SlotStatus.MAINTENANCE, SlotStatus.INACTIVE]), Decimal("0.00")),
        else_=StorageSlot.capacity - (phys_val + res_val),
    )
    is_over_val = case(
        ((phys_val + res_val) > StorageSlot.capacity, 1),
        else_=0,
    )

    slot_calc_query = (
        select(
            StorageSlot.id.label("slot_id"),
            Chamber.warehouse_id.label("warehouse_id"),
            StorageSlot.status.label("slot_status"),
            StorageSlot.capacity.label("nominal_capacity"),
            StorageSlot.capacity_unit.label("capacity_unit"),
            phys_val.label("physical_stock"),
            res_val.label("active_reservations"),
            avail_val.label("available_capacity"),
            is_over_val.label("is_over_capacity"),
        )
        .select_from(StorageSlot)
        .join(Floor, (Floor.id == StorageSlot.floor_id) & (Floor.organization_id == StorageSlot.organization_id))
        .join(Chamber, (Chamber.id == Floor.chamber_id) & (Chamber.organization_id == StorageSlot.organization_id))
        .outerjoin(slot_phys, slot_phys.c.storage_slot_id == StorageSlot.id)
        .outerjoin(slot_res, slot_res.c.storage_slot_id == StorageSlot.id)
        .where(
            StorageSlot.organization_id == org_id,
            *([Chamber.warehouse_id == warehouse_id] if warehouse_id else []),
        )
    )
    slot_calc = slot_calc_query.cte("slot_calc")

    agg_query = (
        select(
            slot_calc.c.capacity_unit,
            func.coalesce(func.sum(slot_calc.c.nominal_capacity), Decimal("0.00")).label("nominal_capacity"),
            func.coalesce(func.sum(slot_calc.c.physical_stock), Decimal("0.00")).label("physical_stock"),
            func.coalesce(func.sum(slot_calc.c.active_reservations), Decimal("0.00")).label("active_reservations"),
            func.coalesce(func.sum(slot_calc.c.available_capacity), Decimal("0.00")).label("available_capacity"),
            func.coalesce(func.sum(slot_calc.c.is_over_capacity), 0).label("over_capacity_count"),
            func.count().label("total_slots"),
            func.coalesce(func.sum(case((slot_calc.c.slot_status == SlotStatus.AVAILABLE, 1), else_=0)), 0).label("available_slots"),
            func.coalesce(func.sum(case((slot_calc.c.slot_status == SlotStatus.PARTIAL, 1), else_=0)), 0).label("partial_slots"),
            func.coalesce(func.sum(case((slot_calc.c.slot_status == SlotStatus.OCCUPIED, 1), else_=0)), 0).label("occupied_slots"),
            func.coalesce(func.sum(case((slot_calc.c.slot_status == SlotStatus.RESERVED, 1), else_=0)), 0).label("reserved_slots"),
            func.coalesce(func.sum(case((slot_calc.c.slot_status == SlotStatus.MAINTENANCE, 1), else_=0)), 0).label("maintenance_slots"),
            func.coalesce(func.sum(case((slot_calc.c.slot_status == SlotStatus.INACTIVE, 1), else_=0)), 0).label("inactive_slots"),
        )
        .group_by(slot_calc.c.capacity_unit)
        .order_by(slot_calc.c.capacity_unit)
    )

    result = await db.execute(agg_query)
    rows = result.all()

    slot_statuses = SlotStatusBreakdown()
    unit_capacities: List[UnitCapacityBreakdown] = []
    total_over_capacity = 0

    for r in rows:
        unit = r.capacity_unit
        if isinstance(unit, str):
            unit = CapacityUnit(unit)
        nominal = Decimal(str(r.nominal_capacity)).quantize(Decimal("0.01"))
        phys = Decimal(str(r.physical_stock)).quantize(Decimal("0.01"))
        active_res = Decimal(str(r.active_reservations)).quantize(Decimal("0.01"))
        avail = Decimal(str(r.available_capacity)).quantize(Decimal("0.01"))
        over_cap = int(r.over_capacity_count)
        total_over_capacity += over_cap

        occupancy_pct: Optional[Decimal] = None
        if nominal > Decimal("0.00"):
            occupancy_pct = (phys / nominal * Decimal("100.00")).quantize(Decimal("0.01"))

        unit_capacities.append(
            UnitCapacityBreakdown(
                unit=unit,
                nominal_capacity=nominal,
                physical_stock=phys,
                active_reservations=active_res,
                available_capacity=avail,
                occupancy_percentage=occupancy_pct,
            )
        )

        slot_statuses.total_slots += int(r.total_slots)
        slot_statuses.available_slots += int(r.available_slots)
        slot_statuses.partial_slots += int(r.partial_slots)
        slot_statuses.occupied_slots += int(r.occupied_slots)
        slot_statuses.reserved_slots += int(r.reserved_slots)
        slot_statuses.maintenance_slots += int(r.maintenance_slots)
        slot_statuses.inactive_slots += int(r.inactive_slots)

    return slot_statuses, unit_capacities, total_over_capacity


async def _get_today_throughput(
    db: AsyncSession,
    org_id: uuid.UUID,
    warehouse_id: Optional[uuid.UUID],
    today_start: datetime,
    today_end: datetime,
) -> ThroughputSummary:
    """
    Compute current-day inward, gross outward, returns, and net outward throughput.
    Disaggregates quantities by CapacityUnit and weights in KG.
    """
    # 1. Inward GRNs Header count and weighbridge weight
    inward_hdr_res = await db.execute(
        select(
            func.count(func.distinct(GoodsReceipt.id)).label("grn_count"),
            func.coalesce(func.sum(GoodsReceipt.net_weight), Decimal("0.00")).label("total_weight_kg"),
        )
        .where(
            GoodsReceipt.organization_id == org_id,
            GoodsReceipt.status == GoodsReceiptStatus.APPROVED,
            GoodsReceipt.approved_at >= today_start,
            GoodsReceipt.approved_at <= today_end,
            *([GoodsReceipt.warehouse_id == warehouse_id] if warehouse_id else []),
        )
    )
    inward_hdr = inward_hdr_res.one()
    inward_count = int(inward_hdr.grn_count)
    inward_weight = Decimal(str(inward_hdr.total_weight_kg)).quantize(Decimal("0.01"))

    # Inward Produce Quantities by Unit
    inward_lines_res = await db.execute(
        select(
            GoodsReceiptLine.unit,
            func.coalesce(func.sum(GoodsReceiptLine.quantity), Decimal("0.00")).label("quantity"),
        )
        .join(
            GoodsReceipt,
            (GoodsReceipt.id == GoodsReceiptLine.goods_receipt_id)
            & (GoodsReceipt.organization_id == GoodsReceiptLine.organization_id),
        )
        .where(
            GoodsReceipt.organization_id == org_id,
            GoodsReceipt.status == GoodsReceiptStatus.APPROVED,
            GoodsReceipt.approved_at >= today_start,
            GoodsReceipt.approved_at <= today_end,
            *([GoodsReceipt.warehouse_id == warehouse_id] if warehouse_id else []),
        )
        .group_by(GoodsReceiptLine.unit)
        .order_by(GoodsReceiptLine.unit)
    )
    inward_quantities = [
        UnitQuantityBreakdown(
            unit=CapacityUnit(r.unit) if isinstance(r.unit, str) else r.unit,
            quantity=Decimal(str(r.quantity)).quantize(Decimal("0.01")),
        )
        for r in inward_lines_res.all()
    ]
    inward_breakdown = ThroughputBreakdown(
        count=inward_count,
        quantities=inward_quantities,
        total_weight_kg=inward_weight,
    )

    # 2. Gross Outward Dispatches Header count and weighbridge weight
    gross_hdr_res = await db.execute(
        select(
            func.count(func.distinct(OutwardDispatch.id)).label("dispatch_count"),
            func.coalesce(func.sum(OutwardDispatch.net_weight), Decimal("0.00")).label("total_weight_kg"),
        )
        .where(
            OutwardDispatch.organization_id == org_id,
            OutwardDispatch.status.in_([
                DispatchStatus.DISPATCHED,
                DispatchStatus.PARTIALLY_RETURNED,
                DispatchStatus.RETURNED_TO_STOCK,
            ]),
            OutwardDispatch.dispatched_at >= today_start,
            OutwardDispatch.dispatched_at <= today_end,
            *([OutwardDispatch.warehouse_id == warehouse_id] if warehouse_id else []),
        )
    )
    gross_hdr = gross_hdr_res.one()
    gross_count = int(gross_hdr.dispatch_count)
    gross_weight = Decimal(str(gross_hdr.total_weight_kg)).quantize(Decimal("0.01"))

    # Gross Outward Produce Quantities by Unit
    gross_lines_res = await db.execute(
        select(
            OutwardDispatchItem.unit,
            func.coalesce(func.sum(OutwardDispatchItem.dispatched_quantity), Decimal("0.00")).label("quantity"),
        )
        .join(
            OutwardDispatch,
            (OutwardDispatch.id == OutwardDispatchItem.dispatch_id)
            & (OutwardDispatch.organization_id == OutwardDispatchItem.organization_id),
        )
        .where(
            OutwardDispatch.organization_id == org_id,
            OutwardDispatch.status.in_([
                DispatchStatus.DISPATCHED,
                DispatchStatus.PARTIALLY_RETURNED,
                DispatchStatus.RETURNED_TO_STOCK,
            ]),
            OutwardDispatch.dispatched_at >= today_start,
            OutwardDispatch.dispatched_at <= today_end,
            *([OutwardDispatch.warehouse_id == warehouse_id] if warehouse_id else []),
        )
        .group_by(OutwardDispatchItem.unit)
        .order_by(OutwardDispatchItem.unit)
    )
    gross_quantities_map: Dict[CapacityUnit, Decimal] = {}
    gross_quantities: List[UnitQuantityBreakdown] = []
    for r in gross_lines_res.all():
        u = CapacityUnit(r.unit) if isinstance(r.unit, str) else r.unit
        q = Decimal(str(r.quantity)).quantize(Decimal("0.01"))
        gross_quantities_map[u] = q
        gross_quantities.append(UnitQuantityBreakdown(unit=u, quantity=q))

    gross_breakdown = ThroughputBreakdown(
        count=gross_count,
        quantities=gross_quantities,
        total_weight_kg=gross_weight,
    )

    # 3. Returns
    returns_res = await db.execute(
        select(
            OutwardDispatchReturn.unit,
            func.count(func.distinct(OutwardDispatchReturn.id)).label("return_count"),
            func.coalesce(func.sum(OutwardDispatchReturn.returned_quantity), Decimal("0.00")).label("quantity"),
        )
        .join(
            OutwardDispatch,
            (OutwardDispatch.id == OutwardDispatchReturn.dispatch_id)
            & (OutwardDispatch.organization_id == OutwardDispatchReturn.organization_id),
        )
        .where(
            OutwardDispatchReturn.organization_id == org_id,
            OutwardDispatchReturn.created_at >= today_start,
            OutwardDispatchReturn.created_at <= today_end,
            OutwardDispatch.dispatched_at >= today_start,
            OutwardDispatch.dispatched_at <= today_end,
            *([OutwardDispatch.warehouse_id == warehouse_id] if warehouse_id else []),
        )
        .group_by(OutwardDispatchReturn.unit)
        .order_by(OutwardDispatchReturn.unit)
    )
    return_rows = returns_res.all()

    return_quantities_map: Dict[CapacityUnit, Decimal] = {}
    return_quantities: List[UnitQuantityBreakdown] = []
    total_returns_count = 0
    return_weight_kg = Decimal("0.00")

    for r in return_rows:
        u = CapacityUnit(r.unit) if isinstance(r.unit, str) else r.unit
        q = Decimal(str(r.quantity)).quantize(Decimal("0.01"))
        c = int(r.return_count)
        total_returns_count += c
        return_quantities_map[u] = q
        return_quantities.append(UnitQuantityBreakdown(unit=u, quantity=q))
        if u == CapacityUnit.KG:
            return_weight_kg += q

    return_weight_kg = return_weight_kg.quantize(Decimal("0.01"))
    returns_breakdown = ThroughputBreakdown(
        count=total_returns_count,
        quantities=return_quantities,
        total_weight_kg=return_weight_kg,
    )

    # 4. Net Outward (Gross Outward - Returns)
    all_out_units = set(gross_quantities_map.keys()).union(set(return_quantities_map.keys()))
    net_quantities: List[UnitQuantityBreakdown] = []
    for u in sorted(all_out_units, key=lambda x: x.value):
        g_qty = gross_quantities_map.get(u, Decimal("0.00"))
        r_qty = return_quantities_map.get(u, Decimal("0.00"))
        net_qty = (g_qty - r_qty).quantize(Decimal("0.01"))
        net_quantities.append(UnitQuantityBreakdown(unit=u, quantity=net_qty))

    net_weight_kg = (gross_weight - return_weight_kg).quantize(Decimal("0.01"))
    net_breakdown = ThroughputBreakdown(
        count=gross_count,
        quantities=net_quantities,
        total_weight_kg=net_weight_kg,
    )

    return ThroughputSummary(
        inward=inward_breakdown,
        gross_outward=gross_breakdown,
        returns=returns_breakdown,
        net_outward=net_breakdown,
    )


async def get_dashboard_summary(db: AsyncSession, org_id: uuid.UUID) -> DashboardSummaryResponse:
    """
    Retrieve organization-level high-priority metrics for facility managers and owners.
    """
    today_start, today_end = _get_utc_today_boundaries()

    # 1. Capacity & Slot Statuses
    slot_statuses, unit_capacities, over_capacity_count = await _get_slot_capacity_and_statuses(
        db, org_id, warehouse_id=None
    )

    # 2. Total Physical Stock by Unit
    phys_stock_res = await db.execute(
        select(
            InventoryBatch.unit,
            func.coalesce(func.sum(InventoryBatch.current_quantity), Decimal("0.00")).label("quantity"),
            func.count(InventoryBatch.id).label("batch_count"),
        )
        .where(
            InventoryBatch.organization_id == org_id,
            InventoryBatch.current_quantity > Decimal("0.00"),
        )
        .group_by(InventoryBatch.unit)
        .order_by(InventoryBatch.unit)
    )
    physical_stock = [
        UnitQuantityBreakdown(
            unit=CapacityUnit(r.unit) if isinstance(r.unit, str) else r.unit,
            quantity=Decimal(str(r.quantity)).quantize(Decimal("0.01")),
            batch_count=int(r.batch_count),
        )
        for r in phys_stock_res.all()
    ]

    # 3. Today's Throughput
    throughput = await _get_today_throughput(db, org_id, None, today_start, today_end)

    # 4. Operational Queues
    pending_bookings_cnt = (await db.execute(
        select(func.count(Booking.id)).where(Booking.organization_id == org_id, Booking.status == BookingStatus.PENDING)
    )).scalar_one()

    confirmed_bookings_cnt = (await db.execute(
        select(func.count(Booking.id)).where(
            Booking.organization_id == org_id,
            Booking.status.in_([BookingStatus.CONFIRMED, BookingStatus.PARTIALLY_RECEIVED]),
        )
    )).scalar_one()

    draft_grns_cnt = (await db.execute(
        select(func.count(GoodsReceipt.id)).where(GoodsReceipt.organization_id == org_id, GoodsReceipt.status == GoodsReceiptStatus.DRAFT)
    )).scalar_one()

    confirmed_orders_cnt = (await db.execute(
        select(func.count(OutwardOrder.id)).where(OutwardOrder.organization_id == org_id, OutwardOrder.status == OutwardOrderStatus.CONFIRMED)
    )).scalar_one()

    active_dispatches_cnt = (await db.execute(
        select(func.count(OutwardDispatch.id)).where(
            OutwardDispatch.organization_id == org_id,
            OutwardDispatch.status.in_([DispatchStatus.DRAFT, DispatchStatus.PICKING, DispatchStatus.PICKED]),
        )
    )).scalar_one()

    gate_passes_cnt = (await db.execute(
        select(func.count(GatePass.id)).where(GatePass.organization_id == org_id, GatePass.status == GatePassStatus.ISSUED)
    )).scalar_one()

    quarantined_batches_cnt = (await db.execute(
        select(func.count(InventoryBatch.id)).where(
            InventoryBatch.organization_id == org_id,
            InventoryBatch.status == BatchStatus.QUARANTINE,
            InventoryBatch.current_quantity > Decimal("0.00"),
        )
    )).scalar_one()

    damaged_batches_cnt = (await db.execute(
        select(func.count(InventoryBatch.id)).where(
            InventoryBatch.organization_id == org_id,
            InventoryBatch.status == BatchStatus.DAMAGED,
            InventoryBatch.current_quantity > Decimal("0.00"),
        )
    )).scalar_one()

    # Cycle Count queues (Phase 5B.3)
    pending_stock_counts_cnt = (await db.execute(
        select(func.count(PhysicalStockCount.id)).where(
            PhysicalStockCount.organization_id == org_id,
            PhysicalStockCount.status.in_([PhysicalCountStatus.DRAFT, PhysicalCountStatus.SUBMITTED]),
        )
    )).scalar_one()

    approved_stock_counts_cnt = (await db.execute(
        select(func.count(PhysicalStockCount.id)).where(
            PhysicalStockCount.organization_id == org_id,
            PhysicalStockCount.status == PhysicalCountStatus.APPROVED,
        )
    )).scalar_one()

    # Temperature Alert queues (Phase 5B.4)
    open_temp_alerts_cnt = (await db.execute(
        select(func.count(TemperatureAlert.id)).where(
            TemperatureAlert.organization_id == org_id,
            TemperatureAlert.status == TemperatureAlertStatus.OPEN,
        )
    )).scalar_one()

    ack_temp_alerts_cnt = (await db.execute(
        select(func.count(TemperatureAlert.id)).where(
            TemperatureAlert.organization_id == org_id,
            TemperatureAlert.status == TemperatureAlertStatus.ACKNOWLEDGED,
        )
    )).scalar_one()

    operational_queues = OperationalQueues(
        pending_bookings_count=pending_bookings_cnt or 0,
        confirmed_bookings_awaiting_receipt_count=confirmed_bookings_cnt or 0,
        draft_grns_count=draft_grns_cnt or 0,
        confirmed_orders_awaiting_dispatch_count=confirmed_orders_cnt or 0,
        dispatches_picking_count=active_dispatches_cnt or 0,
        vehicles_at_gate_count=gate_passes_cnt or 0,
        quarantined_batches_count=quarantined_batches_cnt or 0,
        damaged_batches_count=damaged_batches_cnt or 0,
        pending_stock_counts_count=pending_stock_counts_cnt or 0,
        approved_stock_counts_count=approved_stock_counts_cnt or 0,
        open_temperature_alerts_count=open_temp_alerts_cnt or 0,
        acknowledged_temperature_alerts_count=ack_temp_alerts_cnt or 0,
    )

    # 5. Recent Stock Movements (Live Feed: Top 10)
    source_slot = aliased(StorageSlot)
    dest_slot = aliased(StorageSlot)
    movements_res = await db.execute(
        select(
            StockMovement.id,
            StockMovement.created_at.label("timestamp"),
            StockMovement.movement_type,
            InventoryBatch.batch_number,
            InventoryBatch.commodity,
            InventoryBatch.variety,
            StockMovement.quantity,
            StockMovement.unit,
            source_slot.code.label("source_slot_code"),
            dest_slot.code.label("destination_slot_code"),
            StockMovement.reference_type,
            StockMovement.reference_id,
            User.full_name.label("performed_by_name"),
        )
        .join(
            InventoryBatch,
            (InventoryBatch.id == StockMovement.batch_id)
            & (InventoryBatch.organization_id == StockMovement.organization_id),
        )
        .outerjoin(
            source_slot,
            (source_slot.id == StockMovement.source_slot_id)
            & (source_slot.organization_id == StockMovement.organization_id),
        )
        .outerjoin(
            dest_slot,
            (dest_slot.id == StockMovement.destination_slot_id)
            & (dest_slot.organization_id == StockMovement.organization_id),
        )
        .outerjoin(
            User,
            (User.id == StockMovement.performed_by_user_id)
            & (User.organization_id == StockMovement.organization_id),
        )
        .where(StockMovement.organization_id == org_id)
        .order_by(StockMovement.created_at.desc(), StockMovement.id.desc())
        .limit(10)
    )
    recent_movements = [
        RecentStockMovementItem(
            id=r.id,
            timestamp=r.timestamp,
            movement_type=StockMovementType(r.movement_type) if isinstance(r.movement_type, str) else r.movement_type,
            batch_number=r.batch_number,
            commodity=r.commodity,
            variety=r.variety,
            quantity=Decimal(str(r.quantity)).quantize(Decimal("0.01")),
            unit=CapacityUnit(r.unit) if isinstance(r.unit, str) else r.unit,
            source_slot_code=r.source_slot_code,
            destination_slot_code=r.destination_slot_code,
            reference_type=r.reference_type,
            reference_id=r.reference_id,
            performed_by_name=r.performed_by_name,
        )
        for r in movements_res.all()
    ]

    return DashboardSummaryResponse(
        organization_id=org_id,
        as_of=datetime.now(timezone.utc),
        slot_statuses=slot_statuses,
        physical_stock=physical_stock,
        capacity=unit_capacities,
        over_capacity_slots_count=over_capacity_count,
        throughput_today=throughput,
        operational_queues=operational_queues,
        recent_movements=recent_movements,
    )


async def get_warehouse_overview(db: AsyncSession, org_id: uuid.UUID) -> WarehouseOverviewResponse:
    """
    Retrieve warehouse-level comparative overview rollup with hierarchy counts and slot-first capacity accounting.
    """
    today_start, today_end = _get_utc_today_boundaries()

    wh_res = await db.execute(
        select(Warehouse)
        .where(Warehouse.organization_id == org_id)
        .order_by(Warehouse.name.asc())
    )
    warehouses = wh_res.scalars().all()

    items: List[WarehouseOverviewItem] = []

    for wh in warehouses:
        # Hierarchy counts
        c_res = await db.execute(
            select(func.count(Chamber.id)).where(
                Chamber.warehouse_id == wh.id,
                Chamber.organization_id == org_id,
            )
        )
        total_chambers = c_res.scalar() or 0

        f_res = await db.execute(
            select(func.count(Floor.id))
            .join(Chamber, (Chamber.id == Floor.chamber_id) & (Chamber.organization_id == Floor.organization_id))
            .where(
                Chamber.warehouse_id == wh.id,
                Floor.organization_id == org_id,
            )
        )
        total_floors = f_res.scalar() or 0

        # Slot capacity and status breakdown
        slot_statuses, unit_capacities, over_cap = await _get_slot_capacity_and_statuses(
            db, org_id, warehouse_id=wh.id
        )

        # Today's throughput
        wh_throughput = await _get_today_throughput(db, org_id, wh.id, today_start, today_end)

        items.append(
            WarehouseOverviewItem(
                warehouse_id=wh.id,
                warehouse_name=wh.name,
                warehouse_code=wh.code,
                is_active=wh.is_active,
                total_chambers=total_chambers,
                total_floors=total_floors,
                slot_statuses=slot_statuses,
                capacity=unit_capacities,
                over_capacity_slots_count=over_cap,
                throughput_today=wh_throughput,
            )
        )

    return WarehouseOverviewResponse(
        organization_id=org_id,
        as_of=datetime.now(timezone.utc),
        warehouses=items,
    )


async def get_customer_summary(
    db: AsyncSession,
    org_id: uuid.UUID,
    customer_id: uuid.UUID,
) -> CustomerDashboardResponse:
    """
    Retrieve sandboxed customer dashboard summary: physical stock by produce unit, active batches,
    booking pipeline counts, and recent activity feed.
    """
    cust_res = await db.execute(
        select(Customer).where(
            Customer.id == customer_id,
            Customer.organization_id == org_id,
        )
    )
    customer = cust_res.scalar_one_or_none()
    if not customer:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Customer not found.",
        )

    # 1. Physical stock by unit
    stock_res = await db.execute(
        select(
            InventoryBatch.unit,
            func.coalesce(func.sum(InventoryBatch.current_quantity), Decimal("0.00")).label("quantity"),
            func.count(InventoryBatch.id).label("batch_count"),
        )
        .where(
            InventoryBatch.organization_id == org_id,
            InventoryBatch.customer_id == customer_id,
            InventoryBatch.current_quantity > Decimal("0.00"),
        )
        .group_by(InventoryBatch.unit)
        .order_by(InventoryBatch.unit)
    )
    physical_stock = [
        UnitQuantityBreakdown(
            unit=CapacityUnit(r.unit) if isinstance(r.unit, str) else r.unit,
            quantity=Decimal(str(r.quantity)).quantize(Decimal("0.01")),
            batch_count=int(r.batch_count),
        )
        for r in stock_res.all()
    ]

    active_batches_count = sum(item.batch_count or 0 for item in physical_stock)

    # 2. Booking counts by status
    bookings_res = await db.execute(
        select(
            func.coalesce(func.sum(case((Booking.status == BookingStatus.PENDING, 1), else_=0)), 0).label("pending"),
            func.coalesce(func.sum(case((Booking.status == BookingStatus.CONFIRMED, 1), else_=0)), 0).label("confirmed"),
            func.coalesce(func.sum(case((Booking.status == BookingStatus.PARTIALLY_RECEIVED, 1), else_=0)), 0).label("partially_received"),
            func.coalesce(func.sum(case((Booking.status == BookingStatus.COMPLETED, 1), else_=0)), 0).label("completed"),
            func.coalesce(func.sum(case((Booking.status == BookingStatus.CANCELLED, 1), else_=0)), 0).label("cancelled"),
        )
        .where(
            Booking.organization_id == org_id,
            Booking.customer_id == customer_id,
        )
    )
    b_row = bookings_res.one()
    booking_counts = CustomerBookingCounts(
        pending=int(b_row.pending),
        confirmed=int(b_row.confirmed),
        partially_received=int(b_row.partially_received),
        completed=int(b_row.completed),
        cancelled=int(b_row.cancelled),
    )

    # 3. Recent activity feed (Customer stock movements)
    activity_res = await db.execute(
        select(
            StockMovement.id,
            cast(StockMovement.movement_type, String).label("activity_type"),
            InventoryBatch.batch_number.label("reference_number"),
            StockMovement.created_at.label("timestamp"),
            InventoryBatch.commodity,
            StockMovement.quantity,
            StockMovement.unit,
            StockMovement.reference_type.label("status"),
        )
        .join(
            InventoryBatch,
            (InventoryBatch.id == StockMovement.batch_id)
            & (InventoryBatch.organization_id == StockMovement.organization_id),
        )
        .where(
            StockMovement.organization_id == org_id,
            InventoryBatch.customer_id == customer_id,
        )
        .order_by(StockMovement.created_at.desc(), StockMovement.id.desc())
        .limit(10)
    )
    recent_activity = [
        CustomerRecentActivityItem(
            id=r.id,
            activity_type=r.activity_type,
            reference_number=r.reference_number,
            timestamp=r.timestamp,
            commodity=r.commodity,
            quantity=Decimal(str(r.quantity)).quantize(Decimal("0.01")),
            unit=CapacityUnit(r.unit) if isinstance(r.unit, str) else r.unit,
            status=r.status,
        )
        for r in activity_res.all()
    ]

    return CustomerDashboardResponse(
        customer_id=customer.id,
        customer_name=customer.name,
        customer_code=customer.code,
        customer_type=customer.customer_type,
        as_of=datetime.now(timezone.utc),
        physical_stock=physical_stock,
        active_batches_count=active_batches_count,
        booking_counts=booking_counts,
        recent_activity=recent_activity,
    )
