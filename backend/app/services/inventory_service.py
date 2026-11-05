import uuid
import random
import asyncio
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Dict, List, Optional, Tuple, Sequence
from fastapi import HTTPException, status
from sqlalchemy import select, func, or_, and_, case, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.organization import Organization, User
from app.models.customer import Customer
from app.models.warehouse import Warehouse, Chamber, Floor, StorageSlot
from app.models.booking import Booking, BookingAllocation
from app.models.inventory import (
    InventoryBatch,
    BatchLocation,
    StockMovement,
    InventoryBatchStatusLog,
    PhysicalStockCount,
)
from app.models.enums import (
    BatchStatus,
    PhysicalCountStatus,
    StockMovementType,
    CapacityUnit,
    SlotStatus,
    BookingStatus,
)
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
    FloorInventoryResponse,
    ChamberInventoryResponse,
    WarehouseInventorySummaryResponse,
    InventorySummaryResponse,
    BatchLocationDetailResponse,
    BatchResponse,
    BatchListResponse,
    StockMovementResponse,
    StockMovementListResponse,
)


# ============================================================================
# Deadlock Detection & Retry Helpers
# ============================================================================

def is_deadlock_error(exc: Exception) -> bool:
    """Detect PostgreSQL SQLSTATE 40P01 (deadlock_detected) or driver deadlock message."""
    orig = getattr(exc, "orig", None)
    if orig is not None:
        sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
        if sqlstate == "40P01":
            return True
        msg = str(orig).lower()
        if "deadlock detected" in msg:
            return True
    msg = str(exc).lower()
    return "deadlock detected" in msg or "40p01" in msg


# ============================================================================
# Deterministic Ascending Lock Ordering Helpers
# ============================================================================

async def lock_storage_slots_deterministic(
    db: AsyncSession,
    org_id: uuid.UUID,
    slot_ids: Sequence[uuid.UUID]
) -> Dict[uuid.UUID, StorageSlot]:
    """
    Level 1 Lock: Lock StorageSlot rows in deterministic ascending UUID order.
    """
    sorted_ids = sorted(list(set(slot_ids)))
    if not sorted_ids:
        return {}

    query = (
        select(StorageSlot)
        .where(
            StorageSlot.organization_id == org_id,
            StorageSlot.id.in_(sorted_ids)
        )
        .order_by(StorageSlot.id.asc())
        .with_for_update()
    )
    slots = list((await db.execute(query)).scalars().all())
    if len(slots) != len(sorted_ids):
        found = {s.id for s in slots}
        missing = set(sorted_ids) - found
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Storage slot(s) not found: {[str(m) for m in missing]}"
        )
    return {s.id: s for s in slots}


async def lock_batch_locations_deterministic(
    db: AsyncSession,
    org_id: uuid.UUID,
    slot_id_batch_id_pairs: Sequence[Tuple[uuid.UUID, uuid.UUID]]
) -> Dict[Tuple[uuid.UUID, uuid.UUID], BatchLocation]:
    """
    Level 2 Lock: Lock BatchLocation rows in deterministic ascending ID order.
    """
    if not slot_id_batch_id_pairs:
        return {}

    conditions = [
        and_(BatchLocation.storage_slot_id == s_id, BatchLocation.batch_id == b_id)
        for s_id, b_id in slot_id_batch_id_pairs
    ]
    query = (
        select(BatchLocation)
        .where(
            BatchLocation.organization_id == org_id,
            or_(*conditions)
        )
        .order_by(BatchLocation.id.asc())
        .with_for_update()
    )
    locs = list((await db.execute(query)).scalars().all())
    return {(loc.storage_slot_id, loc.batch_id): loc for loc in locs}


async def lock_inventory_batches_deterministic(
    db: AsyncSession,
    org_id: uuid.UUID,
    batch_ids: Sequence[uuid.UUID]
) -> Dict[uuid.UUID, InventoryBatch]:
    """
    Level 3 Lock: Lock InventoryBatch rows in deterministic ascending UUID order.
    """
    sorted_ids = sorted(list(set(batch_ids)))
    if not sorted_ids:
        return {}

    query = (
        select(InventoryBatch)
        .where(
            InventoryBatch.organization_id == org_id,
            InventoryBatch.id.in_(sorted_ids)
        )
        .order_by(InventoryBatch.id.asc())
        .with_for_update()
    )
    batches = list((await db.execute(query)).scalars().all())
    if len(batches) != len(sorted_ids):
        found = {b.id for b in batches}
        missing = set(sorted_ids) - found
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Inventory batch(es) not found: {[str(m) for m in missing]}"
        )
    return {b.id: b for b in batches}


# ============================================================================
# Authoritative Balance & Unclamped Capacity Accounting
# ============================================================================

async def calculate_slot_capacity_accounting(
    db: AsyncSession,
    org_id: uuid.UUID,
    slot_id: uuid.UUID,
    slot_capacity: Decimal
) -> Tuple[Decimal, Decimal, Decimal, bool, Decimal, Decimal]:
    """
    Compute unclamped slot capacity accounting:
    Available Capacity = Capacity - (Physical Inventory + Active Reservations)
    Where:
    - Physical Inventory = sum BatchLocation.current_quantity
    - Active Reservations = sum max(0, reserved - received) for unexpired active bookings
    Returns:
    (physical_inventory, active_reservations, available_capacity, is_over_capacity, over_capacity_quantity, effective_available_capacity)
    """
    # 1. Physical Inventory
    inv_query = select(
        func.coalesce(func.sum(BatchLocation.current_quantity), Decimal("0.00"))
    ).where(
        BatchLocation.storage_slot_id == slot_id,
        BatchLocation.organization_id == org_id
    )
    physical_inventory = (await db.execute(inv_query)).scalar_one() or Decimal("0.00")

    # 2. Active Reservations
    now_utc = datetime.now(timezone.utc)
    remaining_alloc_expr = case(
        (
            BookingAllocation.reserved_quantity > BookingAllocation.received_quantity,
            BookingAllocation.reserved_quantity - BookingAllocation.received_quantity
        ),
        else_=Decimal("0.00")
    )
    res_query = (
        select(
            func.coalesce(
                func.sum(remaining_alloc_expr),
                Decimal("0.00")
            )
        )
        .join(Booking, Booking.id == BookingAllocation.booking_id)
        .where(
            BookingAllocation.storage_slot_id == slot_id,
            BookingAllocation.organization_id == org_id,
            Booking.status.in_([BookingStatus.PENDING, BookingStatus.CONFIRMED, BookingStatus.PARTIALLY_RECEIVED]),
            or_(Booking.expires_at.is_(None), Booking.expires_at > now_utc)
        )
    )
    active_reservations = (await db.execute(res_query)).scalar_one() or Decimal("0.00")

    # 3. Unclamped accounting
    total_committed = physical_inventory + active_reservations
    available_capacity = slot_capacity - total_committed
    is_over_capacity = available_capacity < Decimal("0.00")
    over_capacity_quantity = abs(available_capacity) if is_over_capacity else Decimal("0.00")
    effective_available_capacity = available_capacity if available_capacity > Decimal("0.00") else Decimal("0.00")

    return (
        physical_inventory,
        active_reservations,
        available_capacity,
        is_over_capacity,
        over_capacity_quantity,
        effective_available_capacity,
    )


async def assert_batch_balance_invariant(
    db: AsyncSession,
    org_id: uuid.UUID,
    batch_id: uuid.UUID
) -> None:
    """
    Enforces invariant: Batch.current_quantity == sum(BatchLocation.current_quantity)
    Fails with 500 Internal Server Error if invariant is violated.
    """
    batch_query = select(InventoryBatch.current_quantity).where(
        InventoryBatch.id == batch_id,
        InventoryBatch.organization_id == org_id
    )
    master_qty = (await db.execute(batch_query)).scalar_one_or_none()
    if master_qty is None:
        return

    loc_sum_query = select(
        func.coalesce(func.sum(BatchLocation.current_quantity), Decimal("0.00"))
    ).where(
        BatchLocation.batch_id == batch_id,
        BatchLocation.organization_id == org_id
    )
    loc_sum = (await db.execute(loc_sum_query)).scalar_one() or Decimal("0.00")

    if master_qty != loc_sum:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=(
                f"Authoritative inventory balance invariant violated: "
                f"batch master current_quantity ({master_qty}) does not equal sum of locations ({loc_sum})."
            )
        )


async def generate_physical_count_number(db: AsyncSession, org_id: uuid.UUID) -> str:
    """
    Generate unique sequential physical stock count reference number scoped to organization.
    Format: PSC-YYYY-XXXXX (e.g. PSC-2026-00001)
    """
    current_year = date.today().year
    prefix = f"PSC-{current_year}-"

    count_query = select(func.count()).select_from(PhysicalStockCount).where(
        PhysicalStockCount.organization_id == org_id,
        PhysicalStockCount.count_number.like(f"{prefix}%")
    )
    count = (await db.execute(count_query)).scalar_one()

    candidate_idx = count + 1
    for _ in range(100):
        candidate_number = f"{prefix}{candidate_idx:05d}"
        check_query = select(PhysicalStockCount.id).where(
            PhysicalStockCount.organization_id == org_id,
            PhysicalStockCount.count_number == candidate_number
        )
        if not (await db.execute(check_query)).scalar_one_or_none():
            return candidate_number
        candidate_idx += 1

    return f"PSC-{current_year}-{uuid.uuid4().hex[:6].upper()}"


# ============================================================================
# Inter-Slot Stock Transfers
# ============================================================================

async def execute_stock_transfer(
    db: AsyncSession,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: StockTransferCreate
) -> StockTransferResponse:
    """
    Execute an inter-slot stock transfer within the same warehouse.
    Adheres strictly to:
    - 3-level deterministic ascending lock ordering
    - Intra-warehouse boundary validation
    - Source slot balance check
    - Destination slot available capacity check (unclamped)
    - Single StockMovement record of type TRANSFER
    - Net InventoryBatch.current_quantity unchanged
    - PostgreSQL SQLSTATE 40P01 deadlock retry with jitter
    """
    if payload.source_slot_id == payload.destination_slot_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Source and destination storage slots must be distinct."
        )

    if payload.quantity <= Decimal("0.00"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Transfer quantity must be greater than zero."
        )

    for attempt in range(3):
        try:
            # 1. Level 1 Lock: Storage slots in ascending UUID order
            slots_map = await lock_storage_slots_deterministic(
                db, org_id, [payload.source_slot_id, payload.destination_slot_id]
            )
            src_slot = slots_map[payload.source_slot_id]
            dst_slot = slots_map[payload.destination_slot_id]

            # Intra-warehouse check
            src_wh_query = (
                select(Chamber.warehouse_id)
                .join(Floor, Floor.chamber_id == Chamber.id)
                .where(Floor.id == src_slot.floor_id)
            )
            dst_wh_query = (
                select(Chamber.warehouse_id)
                .join(Floor, Floor.chamber_id == Chamber.id)
                .where(Floor.id == dst_slot.floor_id)
            )
            src_wh_id = (await db.execute(src_wh_query)).scalar_one_or_none()
            dst_wh_id = (await db.execute(dst_wh_query)).scalar_one_or_none()

            if not src_wh_id or not dst_wh_id or src_wh_id != dst_wh_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Cross-warehouse stock transfers are not permitted. Source and destination slots must reside in the same warehouse."
                )

            # Destination slot maintenance / inactive check
            if dst_slot.status in {SlotStatus.MAINTENANCE, SlotStatus.INACTIVE}:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Destination slot '{dst_slot.code}' is in {dst_slot.status.value} status and cannot receive stock."
                )

            # 2. Level 2 Lock: Batch locations
            loc_pairs = [
                (payload.source_slot_id, payload.batch_id),
                (payload.destination_slot_id, payload.batch_id),
            ]
            locs_map = await lock_batch_locations_deterministic(db, org_id, loc_pairs)
            src_loc = locs_map.get((payload.source_slot_id, payload.batch_id))
            dst_loc = locs_map.get((payload.destination_slot_id, payload.batch_id))

            # 3. Level 3 Lock: Batch master
            batches_map = await lock_inventory_batches_deterministic(db, org_id, [payload.batch_id])
            batch = batches_map[payload.batch_id]

            # Unit matching
            if src_slot.capacity_unit != batch.unit or dst_slot.capacity_unit != batch.unit:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Capacity unit mismatch: batch unit is {batch.unit.value}, "
                        f"source slot is {src_slot.capacity_unit.value}, destination slot is {dst_slot.capacity_unit.value}."
                    )
                )

            # Depleted batch check
            if batch.status == BatchStatus.DEPLETED:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Cannot transfer stock from a depleted batch."
                )

            # Source balance check
            if not src_loc or src_loc.current_quantity < payload.quantity:
                avail = src_loc.current_quantity if src_loc else Decimal("0.00")
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Insufficient stock in source slot '{src_slot.code}'. Available: {avail} {batch.unit.value}, Requested: {payload.quantity} {batch.unit.value}."
                )

            # Destination capacity check (unclamped)
            _, _, dst_avail, dst_over, _, _ = await calculate_slot_capacity_accounting(
                db, org_id, dst_slot.id, dst_slot.capacity
            )
            if dst_over or payload.quantity > dst_avail:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Insufficient capacity in destination slot '{dst_slot.code}'. Available: {dst_avail} {dst_slot.capacity_unit.value}, Requested: {payload.quantity} {dst_slot.capacity_unit.value}."
                )

            # Mutate locations
            src_loc.current_quantity -= payload.quantity
            if dst_loc:
                dst_loc.current_quantity += payload.quantity
            else:
                dst_loc = BatchLocation(
                    organization_id=org_id,
                    batch_id=batch.id,
                    storage_slot_id=dst_slot.id,
                    current_quantity=payload.quantity,
                    unit=batch.unit
                )
                db.add(dst_loc)

            # Batch current_quantity remains unchanged (+Q - Q = 0)

            # Insert single StockMovement (TRANSFER)
            movement = StockMovement(
                organization_id=org_id,
                batch_id=batch.id,
                movement_type=StockMovementType.TRANSFER,
                quantity=payload.quantity,
                unit=batch.unit,
                source_slot_id=src_slot.id,
                destination_slot_id=dst_slot.id,
                reference_type="TRANSFER",
                reference_id=None,
                performed_by_user_id=user_id,
                remarks=payload.remarks
            )
            db.add(movement)
            await db.flush()

            # Invariant assertion
            await assert_batch_balance_invariant(db, org_id, batch.id)
            await db.commit()

            return StockTransferResponse(
                movement_id=movement.id,
                batch_id=batch.id,
                batch_number=batch.batch_number,
                source_slot_id=src_slot.id,
                source_slot_code=src_slot.code,
                destination_slot_id=dst_slot.id,
                destination_slot_code=dst_slot.code,
                quantity=payload.quantity,
                unit=batch.unit,
                performed_by_user_id=user_id,
                remarks=payload.remarks,
                created_at=movement.created_at
            )
        except Exception as exc:
            await db.rollback()
            if is_deadlock_error(exc) and attempt < 2:
                backoff = (0.05 * (2 ** attempt)) + random.uniform(0.005, 0.025)
                await asyncio.sleep(backoff)
                continue
            raise


# ============================================================================
# Batch Status Lifecycle Management
# ============================================================================

async def update_batch_status(
    db: AsyncSession,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    batch_id: uuid.UUID,
    payload: BatchStatusUpdate
) -> BatchStatusLogResponse:
    """
    Manage produce lot status transitions (ACTIVE, QUARANTINE, DAMAGED).
    Adheres strictly to:
    - Batch-wide scope
    - Allowed transition matrix
    - Mandatory audited reason string (min 10 characters)
    - Physical quantity & ledger unchanged
    - Dedicated append-only log in inventory_batch_status_logs
    """
    for attempt in range(3):
        try:
            batches_map = await lock_inventory_batches_deterministic(db, org_id, [batch_id])
            batch = batches_map[batch_id]

            old_status = batch.status
            new_status = payload.status

            if old_status == new_status:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Batch is already in {new_status.value} status."
                )

            # Depleted batch cannot be altered
            if old_status == BatchStatus.DEPLETED:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Depleted batch cannot be altered."
                )

            # Depleted cannot be set manually
            if new_status == BatchStatus.DEPLETED:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="DEPLETED status is automated upon zero physical balance and cannot be set manually."
                )

            # Transition validation matrix
            allowed = False
            if old_status == BatchStatus.ACTIVE and new_status in {BatchStatus.QUARANTINE, BatchStatus.DAMAGED}:
                allowed = True
            elif old_status == BatchStatus.QUARANTINE and new_status in {BatchStatus.ACTIVE, BatchStatus.DAMAGED}:
                allowed = True
            elif old_status == BatchStatus.DAMAGED and new_status == BatchStatus.QUARANTINE:
                allowed = True
            elif old_status == BatchStatus.DAMAGED and new_status == BatchStatus.ACTIVE:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Damaged stock cannot directly revert to ACTIVE without quarantine re-inspection."
                )

            if not allowed:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Invalid status transition from {old_status.value} to {new_status.value}."
                )

            batch.status = new_status

            status_log = InventoryBatchStatusLog(
                organization_id=org_id,
                batch_id=batch.id,
                from_status=old_status.value,
                to_status=new_status.value,
                reason=payload.reason,
                changed_by_user_id=user_id
            )
            db.add(status_log)
            await db.flush()
            await db.commit()

            return BatchStatusLogResponse(
                id=status_log.id,
                batch_id=batch.id,
                from_status=status_log.from_status,
                to_status=status_log.to_status,
                reason=status_log.reason,
                changed_by_user_id=user_id,
                created_at=status_log.created_at
            )
        except Exception as exc:
            await db.rollback()
            if is_deadlock_error(exc) and attempt < 2:
                backoff = (0.05 * (2 ** attempt)) + random.uniform(0.005, 0.025)
                await asyncio.sleep(backoff)
                continue
            raise


async def get_batch_status_history(
    db: AsyncSession,
    org_id: uuid.UUID,
    batch_id: uuid.UUID
) -> BatchStatusHistoryResponse:
    """
    Retrieve full append-only audit trail for a batch's status transitions.
    """
    batch_query = select(InventoryBatch).where(
        InventoryBatch.id == batch_id,
        InventoryBatch.organization_id == org_id
    )
    batch = (await db.execute(batch_query)).scalar_one_or_none()
    if not batch:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Inventory batch not found.")

    history_query = (
        select(InventoryBatchStatusLog, User.full_name)
        .outerjoin(User, User.id == InventoryBatchStatusLog.changed_by_user_id)
        .where(
            InventoryBatchStatusLog.batch_id == batch_id,
            InventoryBatchStatusLog.organization_id == org_id
        )
        .order_by(InventoryBatchStatusLog.created_at.asc())
    )
    rows = (await db.execute(history_query)).all()

    logs = [
        BatchStatusLogResponse(
            id=log.id,
            batch_id=log.batch_id,
            from_status=log.from_status,
            to_status=log.to_status,
            reason=log.reason,
            changed_by_user_id=log.changed_by_user_id,
            changed_by_user_name=user_name,
            created_at=log.created_at
        )
        for log, user_name in rows
    ]

    return BatchStatusHistoryResponse(
        batch_id=batch.id,
        batch_number=batch.batch_number,
        current_status=batch.status,
        history=logs
    )


# ============================================================================
# Stock Adjustments
# ============================================================================

async def execute_stock_adjustment(
    db: AsyncSession,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: StockAdjustmentCreate
) -> StockAdjustmentResponse:
    """
    Execute an authorized positive or negative stock adjustment on a specific batch location.
    Enforces:
    - Mandatory business reason
    - Negative adjustment ceiling: |delta| <= current location balance
    - Positive adjustment ceiling: delta <= slot available capacity
    - Atomic synchronization of BatchLocation and InventoryBatch
    - Single StockMovement record of type ADJUSTMENT
    - Depleted state automation when balance reaches zero
    """
    delta = payload.adjustment_quantity
    if delta == Decimal("0.00"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Adjustment quantity cannot be zero."
        )

    for attempt in range(3):
        try:
            # 1. Level 1 Lock: Slot
            slots_map = await lock_storage_slots_deterministic(db, org_id, [payload.storage_slot_id])
            slot = slots_map[payload.storage_slot_id]

            # 2. Level 2 Lock: Batch Location
            loc_pairs = [(payload.storage_slot_id, payload.batch_id)]
            locs_map = await lock_batch_locations_deterministic(db, org_id, loc_pairs)
            location = locs_map.get((payload.storage_slot_id, payload.batch_id))

            # 3. Level 3 Lock: Batch Master
            batches_map = await lock_inventory_batches_deterministic(db, org_id, [payload.batch_id])
            batch = batches_map[payload.batch_id]

            prev_slot_qty = location.current_quantity if location else Decimal("0.00")
            prev_batch_qty = batch.current_quantity

            # Negative adjustment verification
            if delta < Decimal("0.00"):
                abs_delta = abs(delta)
                if not location or location.current_quantity < abs_delta:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=(
                            f"Negative adjustment ({abs_delta}) exceeds current physical stock "
                            f"({prev_slot_qty} {batch.unit.value}) in slot '{slot.code}'."
                        )
                    )
            else:
                # Positive adjustment verification (unclamped capacity check)
                _, _, avail_cap, is_over, _, _ = await calculate_slot_capacity_accounting(
                    db, org_id, slot.id, slot.capacity
                )
                if is_over or delta > avail_cap:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=(
                            f"Positive adjustment ({delta}) exceeds available capacity "
                            f"({avail_cap} {slot.capacity_unit.value}) in slot '{slot.code}'."
                        )
                    )

            # Mutate location & batch atomically
            new_slot_qty = prev_slot_qty + delta
            new_batch_qty = prev_batch_qty + delta

            if location:
                location.current_quantity = new_slot_qty
            else:
                location = BatchLocation(
                    organization_id=org_id,
                    batch_id=batch.id,
                    storage_slot_id=slot.id,
                    current_quantity=new_slot_qty,
                    unit=batch.unit
                )
                db.add(location)

            batch.current_quantity = new_batch_qty
            if new_batch_qty == Decimal("0.00"):
                batch.status = BatchStatus.DEPLETED

            # Insert StockMovement (ADJUSTMENT)
            movement = StockMovement(
                organization_id=org_id,
                batch_id=batch.id,
                movement_type=StockMovementType.ADJUSTMENT,
                quantity=abs(delta),
                unit=batch.unit,
                source_slot_id=slot.id if delta < Decimal("0.00") else None,
                destination_slot_id=slot.id if delta > Decimal("0.00") else None,
                reference_type="ADJUSTMENT",
                reference_id=None,
                performed_by_user_id=user_id,
                remarks=f"Stock Adjustment ({'+' if delta > 0 else ''}{delta} {batch.unit.value}): {payload.reason}"
            )
            db.add(movement)
            await db.flush()

            # Enforce invariant
            await assert_batch_balance_invariant(db, org_id, batch.id)
            await db.commit()

            return StockAdjustmentResponse(
                movement_id=movement.id,
                batch_id=batch.id,
                batch_number=batch.batch_number,
                storage_slot_id=slot.id,
                storage_slot_code=slot.code,
                previous_slot_quantity=prev_slot_qty,
                new_slot_quantity=new_slot_qty,
                previous_batch_quantity=prev_batch_qty,
                new_batch_quantity=new_batch_qty,
                adjustment_quantity=delta,
                unit=batch.unit,
                reason=payload.reason,
                performed_by_user_id=user_id,
                created_at=movement.created_at
            )
        except Exception as exc:
            await db.rollback()
            if is_deadlock_error(exc) and attempt < 2:
                backoff = (0.05 * (2 ** attempt)) + random.uniform(0.005, 0.025)
                await asyncio.sleep(backoff)
                continue
            raise


# ============================================================================
# Physical Stock Counts & Discrepancy Reconciliation
# ============================================================================

async def create_physical_stock_count(
    db: AsyncSession,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: PhysicalStockCountCreate
) -> PhysicalStockCountResponse:
    """
    Create a new draft physical stock count record.
    Snapshots the current expected physical balance, calculates variance, and prevents
    competing active count lines for the same slot and batch.
    """
    # Verify warehouse
    wh = (await db.execute(
        select(Warehouse).where(Warehouse.id == payload.warehouse_id, Warehouse.organization_id == org_id)
    )).scalar_one_or_none()
    if not wh:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Warehouse not found.")

    # Verify slot
    slot = (await db.execute(
        select(StorageSlot)
        .join(Floor, Floor.id == StorageSlot.floor_id)
        .join(Chamber, Chamber.id == Floor.chamber_id)
        .where(
            StorageSlot.id == payload.storage_slot_id,
            StorageSlot.organization_id == org_id,
            Chamber.warehouse_id == wh.id
        )
    )).scalar_one_or_none()
    if not slot:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Storage slot not found in specified warehouse.")

    # Verify batch
    batch = (await db.execute(
        select(InventoryBatch).where(InventoryBatch.id == payload.batch_id, InventoryBatch.organization_id == org_id)
    )).scalar_one_or_none()
    if not batch:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Inventory batch not found.")

    # Prevent duplicate active count line on (org_id, storage_slot_id, batch_id) where status IN ('DRAFT', 'SUBMITTED')
    duplicate_query = select(PhysicalStockCount.id).where(
        PhysicalStockCount.organization_id == org_id,
        PhysicalStockCount.storage_slot_id == payload.storage_slot_id,
        PhysicalStockCount.batch_id == payload.batch_id,
        PhysicalStockCount.status.in_([PhysicalCountStatus.DRAFT, PhysicalCountStatus.SUBMITTED])
    )
    if (await db.execute(duplicate_query)).scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An active physical stock count is already pending for this slot and batch."
        )

    # Snapshot current expected quantity
    loc_query = select(BatchLocation.current_quantity).where(
        BatchLocation.organization_id == org_id,
        BatchLocation.storage_slot_id == payload.storage_slot_id,
        BatchLocation.batch_id == payload.batch_id
    )
    expected_qty = (await db.execute(loc_query)).scalar_one_or_none() or Decimal("0.00")
    counted_qty = payload.counted_quantity
    variance_qty = counted_qty - expected_qty

    count_number = await generate_physical_count_number(db, org_id)

    count = PhysicalStockCount(
        organization_id=org_id,
        count_number=count_number,
        warehouse_id=wh.id,
        storage_slot_id=slot.id,
        batch_id=batch.id,
        expected_quantity=expected_qty,
        counted_quantity=counted_qty,
        variance_quantity=variance_qty,
        unit=batch.unit,
        status=PhysicalCountStatus.DRAFT,
        discrepancy_reason=payload.discrepancy_reason,
        counted_by_user_id=user_id,
        counted_at=datetime.now(timezone.utc)
    )
    db.add(count)
    await db.commit()
    await db.refresh(count)

    return PhysicalStockCountResponse(
        id=count.id,
        count_number=count.count_number,
        warehouse_id=wh.id,
        warehouse_name=wh.name,
        storage_slot_id=slot.id,
        storage_slot_code=slot.code,
        batch_id=batch.id,
        batch_number=batch.batch_number,
        commodity=batch.commodity,
        variety=batch.variety,
        expected_quantity=expected_qty,
        counted_quantity=counted_qty,
        variance_quantity=variance_qty,
        unit=batch.unit,
        status=count.status,
        discrepancy_reason=count.discrepancy_reason,
        counted_by_user_id=user_id,
        counted_at=count.counted_at,
        created_at=count.created_at,
        updated_at=count.updated_at
    )


async def post_physical_stock_count(
    db: AsyncSession,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    count_id: uuid.UUID
) -> PhysicalStockCountResponse:
    """
    Approve and post a physical stock count reconciliation to the ledger.
    Crucial Concurrency Invariant (Stale Count Rejection):
    Re-validates that physical inventory in slot has not moved since snapshot was taken.
    If physical inventory moved, rejects with HTTP 409 Conflict and mandates fresh recount.
    """
    for attempt in range(3):
        try:
            # 1. Lock count row
            count_query = (
                select(PhysicalStockCount)
                .where(PhysicalStockCount.id == count_id, PhysicalStockCount.organization_id == org_id)
                .with_for_update()
            )
            count = (await db.execute(count_query)).scalar_one_or_none()
            if not count:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Physical stock count not found.")

            if count.status == PhysicalCountStatus.POSTED:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Physical stock count has already been posted."
                )

            if count.status == PhysicalCountStatus.REJECTED:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Cannot post a rejected physical stock count."
                )

            # 2. Level 1 Lock: Slot
            slots_map = await lock_storage_slots_deterministic(db, org_id, [count.storage_slot_id])
            slot = slots_map[count.storage_slot_id]

            # 3. Level 2 Lock: Location
            loc_pairs = [(count.storage_slot_id, count.batch_id)]
            locs_map = await lock_batch_locations_deterministic(db, org_id, loc_pairs)
            location = locs_map.get((count.storage_slot_id, count.batch_id))

            # 4. Level 3 Lock: Batch
            batches_map = await lock_inventory_batches_deterministic(db, org_id, [count.batch_id])
            batch = batches_map[count.batch_id]

            # 5. Stale count verification
            current_physical = location.current_quantity if location else Decimal("0.00")
            if current_physical != count.expected_quantity:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"Stale physical stock count. Physical balance changed from {count.expected_quantity} "
                        f"to {current_physical} since snapshot was taken. A fresh recount is required."
                    )
                )

            # Reconcile variance
            variance = count.variance_quantity
            movement_id = None

            if variance != Decimal("0.00"):
                if variance < Decimal("0.00"):
                    # Negative variance: verify current physical >= |variance|
                    abs_var = abs(variance)
                    if current_physical < abs_var:
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail=f"Reconciliation write-off ({abs_var}) exceeds current physical stock ({current_physical})."
                        )
                else:
                    # Positive variance: verify slot available capacity >= variance
                    _, _, avail_cap, is_over, _, _ = await calculate_slot_capacity_accounting(
                        db, org_id, slot.id, slot.capacity
                    )
                    if is_over or variance > avail_cap:
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail=f"Reconciliation surplus ({variance}) exceeds available capacity ({avail_cap}) in slot '{slot.code}'."
                        )

                # Mutate location & batch
                new_slot_qty = current_physical + variance
                if location:
                    location.current_quantity = new_slot_qty
                else:
                    location = BatchLocation(
                        organization_id=org_id,
                        batch_id=batch.id,
                        storage_slot_id=slot.id,
                        current_quantity=new_slot_qty,
                        unit=batch.unit
                    )
                    db.add(location)

                batch.current_quantity += variance
                if batch.current_quantity == Decimal("0.00"):
                    batch.status = BatchStatus.DEPLETED

                # Insert StockMovement (ADJUSTMENT)
                movement = StockMovement(
                    organization_id=org_id,
                    batch_id=batch.id,
                    movement_type=StockMovementType.ADJUSTMENT,
                    quantity=abs(variance),
                    unit=batch.unit,
                    source_slot_id=slot.id if variance < Decimal("0.00") else None,
                    destination_slot_id=slot.id if variance > Decimal("0.00") else None,
                    reference_type="STOCK_COUNT",
                    reference_id=count.id,
                    performed_by_user_id=user_id,
                    remarks=f"Physical stock count reconciliation ({count.count_number}): variance {variance} {batch.unit.value}"
                )
                db.add(movement)
                await db.flush()
                movement_id = movement.id

            # Mark count as POSTED
            now_utc = datetime.now(timezone.utc)
            count.status = PhysicalCountStatus.POSTED
            count.approved_by_user_id = user_id
            count.approved_at = now_utc
            count.posted_at = now_utc
            count.stock_movement_id = movement_id

            response_obj = PhysicalStockCountResponse(
                id=count.id,
                count_number=count.count_number,
                warehouse_id=count.warehouse_id,
                storage_slot_id=slot.id,
                storage_slot_code=slot.code,
                batch_id=batch.id,
                batch_number=batch.batch_number,
                commodity=batch.commodity,
                variety=batch.variety,
                expected_quantity=count.expected_quantity,
                counted_quantity=count.counted_quantity,
                variance_quantity=count.variance_quantity,
                unit=count.unit,
                status=count.status,
                discrepancy_reason=count.discrepancy_reason,
                counted_by_user_id=count.counted_by_user_id,
                counted_at=count.counted_at,
                approved_by_user_id=count.approved_by_user_id,
                approved_at=count.approved_at,
                posted_at=count.posted_at,
                stock_movement_id=count.stock_movement_id,
                created_at=count.created_at,
                updated_at=now_utc
            )

            await assert_batch_balance_invariant(db, org_id, batch.id)
            await db.commit()

            return response_obj
        except Exception as exc:
            await db.rollback()
            if is_deadlock_error(exc) and attempt < 2:
                backoff = (0.05 * (2 ** attempt)) + random.uniform(0.005, 0.025)
                await asyncio.sleep(backoff)
                continue
            raise


async def reject_physical_stock_count(
    db: AsyncSession,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    count_id: uuid.UUID
) -> PhysicalStockCountResponse:
    """
    Reject a physical stock count without mutating physical balances.
    """
    count = (await db.execute(
        select(PhysicalStockCount)
        .where(PhysicalStockCount.id == count_id, PhysicalStockCount.organization_id == org_id)
        .with_for_update()
    )).scalar_one_or_none()
    if not count:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Physical stock count not found.")

    if count.status == PhysicalCountStatus.POSTED:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot reject an already posted stock count.")

    now_utc = datetime.now(timezone.utc)
    count.status = PhysicalCountStatus.REJECTED
    count.approved_by_user_id = user_id
    count.approved_at = now_utc

    response_obj = PhysicalStockCountResponse(
        id=count.id,
        count_number=count.count_number,
        warehouse_id=count.warehouse_id,
        storage_slot_id=count.storage_slot_id,
        batch_id=count.batch_id,
        expected_quantity=count.expected_quantity,
        counted_quantity=count.counted_quantity,
        variance_quantity=count.variance_quantity,
        unit=count.unit,
        status=count.status,
        discrepancy_reason=count.discrepancy_reason,
        counted_by_user_id=count.counted_by_user_id,
        counted_at=count.counted_at,
        approved_by_user_id=count.approved_by_user_id,
        approved_at=count.approved_at,
        created_at=count.created_at,
        updated_at=now_utc
    )

    await db.commit()
    return response_obj


async def get_physical_stock_counts(
    db: AsyncSession,
    org_id: uuid.UUID,
    warehouse_id: Optional[uuid.UUID] = None,
    status_filter: Optional[PhysicalCountStatus] = None,
    limit: int = 50,
    offset: int = 0
) -> PhysicalStockCountListResponse:
    """
    List physical stock count audits with pagination and status filters.
    """
    query = (
        select(PhysicalStockCount, Warehouse.name, StorageSlot.code, InventoryBatch.batch_number, InventoryBatch.commodity, InventoryBatch.variety)
        .join(Warehouse, Warehouse.id == PhysicalStockCount.warehouse_id)
        .join(StorageSlot, StorageSlot.id == PhysicalStockCount.storage_slot_id)
        .join(InventoryBatch, InventoryBatch.id == PhysicalStockCount.batch_id)
        .where(PhysicalStockCount.organization_id == org_id)
    )
    count_query = select(func.count()).select_from(PhysicalStockCount).where(PhysicalStockCount.organization_id == org_id)

    if warehouse_id:
        query = query.where(PhysicalStockCount.warehouse_id == warehouse_id)
        count_query = count_query.where(PhysicalStockCount.warehouse_id == warehouse_id)
    if status_filter:
        query = query.where(PhysicalStockCount.status == status_filter)
        count_query = count_query.where(PhysicalStockCount.status == status_filter)

    total = (await db.execute(count_query)).scalar_one()
    rows = (await db.execute(query.order_by(PhysicalStockCount.created_at.desc()).limit(limit).offset(offset))).all()

    items = [
        PhysicalStockCountResponse(
            id=c.id,
            count_number=c.count_number,
            warehouse_id=c.warehouse_id,
            warehouse_name=wh_name,
            storage_slot_id=c.storage_slot_id,
            storage_slot_code=slot_code,
            batch_id=c.batch_id,
            batch_number=batch_num,
            commodity=commodity,
            variety=variety,
            expected_quantity=c.expected_quantity,
            counted_quantity=c.counted_quantity,
            variance_quantity=c.variance_quantity,
            unit=c.unit,
            status=c.status,
            discrepancy_reason=c.discrepancy_reason,
            counted_by_user_id=c.counted_by_user_id,
            counted_at=c.counted_at,
            approved_by_user_id=c.approved_by_user_id,
            approved_at=c.approved_at,
            posted_at=c.posted_at,
            stock_movement_id=c.stock_movement_id,
            created_at=c.created_at,
            updated_at=c.updated_at
        )
        for c, wh_name, slot_code, batch_num, commodity, variety in rows
    ]

    return PhysicalStockCountListResponse(items=items, total=total, limit=limit, offset=offset)


# ============================================================================
# Hierarchical Aggregation & Queries
# ============================================================================

async def get_slot_inventory(
    db: AsyncSession,
    org_id: uuid.UUID,
    slot_id: uuid.UUID
) -> SlotInventoryResponse:
    """
    Retrieve fine-grained inventory balance and capacity accounting for a single storage slot.
    """
    slot = (await db.execute(
        select(StorageSlot).where(StorageSlot.id == slot_id, StorageSlot.organization_id == org_id)
    )).scalar_one_or_none()
    if not slot:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Storage slot not found.")

    phys, res, avail, is_over, over_qty, eff_avail = await calculate_slot_capacity_accounting(
        db, org_id, slot.id, slot.capacity
    )

    # Batch locations inside this slot
    loc_query = (
        select(BatchLocation, InventoryBatch.batch_number, InventoryBatch.commodity, InventoryBatch.variety, InventoryBatch.grade)
        .join(InventoryBatch, InventoryBatch.id == BatchLocation.batch_id)
        .where(BatchLocation.storage_slot_id == slot.id, BatchLocation.organization_id == org_id)
    )
    rows = (await db.execute(loc_query)).all()

    batches = [
        BatchLocationDetailResponse(
            id=loc.id,
            batch_id=loc.batch_id,
            batch_number=b_num,
            commodity=commodity,
            variety=variety,
            grade=grade,
            storage_slot_id=slot.id,
            storage_slot_code=slot.code,
            current_quantity=loc.current_quantity,
            unit=loc.unit
        )
        for loc, b_num, commodity, variety, grade in rows
    ]

    return SlotInventoryResponse(
        slot_id=slot.id,
        slot_code=slot.code,
        slot_name=slot.name,
        status=slot.status,
        capacity=slot.capacity,
        unit=slot.capacity_unit,
        physical_inventory=phys,
        active_reservations=res,
        available_capacity=avail,
        is_over_capacity=is_over,
        over_capacity_quantity=over_qty,
        effective_available_capacity=eff_avail,
        batches=batches
    )


async def get_warehouse_inventory(
    db: AsyncSession,
    org_id: uuid.UUID,
    warehouse_id: uuid.UUID
) -> WarehouseInventorySummaryResponse:
    """
    Rollup inventory across an entire warehouse: Warehouse -> Chamber -> Floor -> Slot -> Batch.
    """
    wh = (await db.execute(
        select(Warehouse).where(Warehouse.id == warehouse_id, Warehouse.organization_id == org_id)
    )).scalar_one_or_none()
    if not wh:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Warehouse not found.")

    # Load chambers
    chambers = list((await db.execute(
        select(Chamber).where(Chamber.warehouse_id == wh.id, Chamber.organization_id == org_id).order_by(Chamber.name.asc())
    )).scalars().all())

    ch_responses = []
    wh_capacity = Decimal("0.00")
    wh_physical = Decimal("0.00")
    wh_reservations = Decimal("0.00")
    wh_unit = CapacityUnit.BAGS

    for ch in chambers:
        floors = list((await db.execute(
            select(Floor).where(Floor.chamber_id == ch.id, Floor.organization_id == org_id).order_by(Floor.floor_number.asc())
        )).scalars().all())

        fl_responses = []
        ch_capacity = Decimal("0.00")
        ch_physical = Decimal("0.00")
        ch_reservations = Decimal("0.00")

        for fl in floors:
            slots = list((await db.execute(
                select(StorageSlot).where(StorageSlot.floor_id == fl.id, StorageSlot.organization_id == org_id).order_by(StorageSlot.code.asc())
            )).scalars().all())

            slot_responses = []
            fl_capacity = Decimal("0.00")
            fl_physical = Decimal("0.00")
            fl_reservations = Decimal("0.00")

            for sl in slots:
                phys, res, avail, is_over, over_qty, eff_avail = await calculate_slot_capacity_accounting(
                    db, org_id, sl.id, sl.capacity
                )
                fl_capacity += sl.capacity
                fl_physical += phys
                fl_reservations += res
                wh_unit = sl.capacity_unit

                # Batch details
                loc_query = (
                    select(BatchLocation, InventoryBatch.batch_number, InventoryBatch.commodity, InventoryBatch.variety, InventoryBatch.grade)
                    .join(InventoryBatch, InventoryBatch.id == BatchLocation.batch_id)
                    .where(BatchLocation.storage_slot_id == sl.id, BatchLocation.organization_id == org_id)
                )
                b_rows = (await db.execute(loc_query)).all()
                b_details = [
                    BatchLocationDetailResponse(
                        id=loc.id,
                        batch_id=loc.batch_id,
                        batch_number=b_num,
                        commodity=commodity,
                        variety=variety,
                        grade=grade,
                        storage_slot_id=sl.id,
                        storage_slot_code=sl.code,
                        current_quantity=loc.current_quantity,
                        unit=loc.unit
                    )
                    for loc, b_num, commodity, variety, grade in b_rows
                ]

                slot_responses.append(SlotInventoryResponse(
                    slot_id=sl.id,
                    slot_code=sl.code,
                    slot_name=sl.name,
                    status=sl.status,
                    capacity=sl.capacity,
                    unit=sl.capacity_unit,
                    physical_inventory=phys,
                    active_reservations=res,
                    available_capacity=avail,
                    is_over_capacity=is_over,
                    over_capacity_quantity=over_qty,
                    effective_available_capacity=eff_avail,
                    batches=b_details
                ))

            ch_capacity += fl_capacity
            ch_physical += fl_physical
            ch_reservations += fl_reservations
            fl_avail = fl_capacity - (fl_physical + fl_reservations)

            fl_responses.append(FloorInventoryResponse(
                floor_id=fl.id,
                floor_number=fl.floor_number,
                floor_name=fl.name,
                capacity=fl_capacity,
                physical_inventory=fl_physical,
                active_reservations=fl_reservations,
                available_capacity=fl_avail,
                unit=wh_unit,
                slots=slot_responses
            ))

        wh_capacity += ch_capacity
        wh_physical += ch_physical
        wh_reservations += ch_reservations
        ch_avail = ch_capacity - (ch_physical + ch_reservations)

        ch_responses.append(ChamberInventoryResponse(
            chamber_id=ch.id,
            chamber_name=ch.name,
            capacity=ch_capacity,
            physical_inventory=ch_physical,
            active_reservations=ch_reservations,
            available_capacity=ch_avail,
            unit=wh_unit,
            floors=fl_responses
        ))

    wh_avail = wh_capacity - (wh_physical + wh_reservations)

    return WarehouseInventorySummaryResponse(
        warehouse_id=wh.id,
        warehouse_name=wh.name,
        warehouse_code=wh.code,
        total_capacity=wh_capacity,
        total_physical_inventory=wh_physical,
        total_active_reservations=wh_reservations,
        total_available_capacity=wh_avail,
        unit=wh_unit,
        chambers=ch_responses
    )


async def get_inventory_summary(
    db: AsyncSession,
    org_id: uuid.UUID,
    warehouse_id: Optional[uuid.UUID] = None
) -> InventorySummaryResponse:
    """
    Top-level organizational inventory rollup:
    Total batches by status, total physical inventory, total capacity, reservations, and warehouse breakdown.
    """
    # Batch counts by status
    batch_status_query = (
        select(InventoryBatch.status, func.count(InventoryBatch.id))
        .where(InventoryBatch.organization_id == org_id)
        .group_by(InventoryBatch.status)
    )
    status_counts = dict((await db.execute(batch_status_query)).all())

    active_b = status_counts.get(BatchStatus.ACTIVE, 0)
    quar_b = status_counts.get(BatchStatus.QUARANTINE, 0)
    dam_b = status_counts.get(BatchStatus.DAMAGED, 0)
    depl_b = status_counts.get(BatchStatus.DEPLETED, 0)
    total_b = sum(status_counts.values())

    # Total physical inventory across organization
    total_phys_query = select(
        func.coalesce(func.sum(BatchLocation.current_quantity), Decimal("0.00"))
    ).where(BatchLocation.organization_id == org_id)
    total_physical = (await db.execute(total_phys_query)).scalar_one() or Decimal("0.00")

    # Warehouses
    wh_query = select(Warehouse).where(Warehouse.organization_id == org_id)
    if warehouse_id:
        wh_query = wh_query.where(Warehouse.id == warehouse_id)
    warehouses = list((await db.execute(wh_query.order_by(Warehouse.name.asc()))).scalars().all())

    wh_summaries = []
    org_capacity = Decimal("0.00")
    org_reservations = Decimal("0.00")
    org_unit = CapacityUnit.BAGS

    for wh in warehouses:
        wh_summary = await get_warehouse_inventory(db, org_id, wh.id)
        org_capacity += wh_summary.total_capacity
        org_reservations += wh_summary.total_active_reservations
        org_unit = wh_summary.unit
        wh_summaries.append(wh_summary)

    org_available = org_capacity - (total_physical + org_reservations)

    return InventorySummaryResponse(
        organization_id=org_id,
        total_batches=total_b,
        active_batches=active_b,
        quarantined_batches=quar_b,
        damaged_batches=dam_b,
        depleted_batches=depl_b,
        total_physical_quantity=total_physical,
        total_capacity=org_capacity,
        total_active_reservations=org_reservations,
        total_available_capacity=org_available,
        unit=org_unit,
        warehouses=wh_summaries
    )


# ============================================================================
# Batches & Movements CRUD / List
# ============================================================================

async def get_batches(
    db: AsyncSession,
    org_id: uuid.UUID,
    customer_id: Optional[uuid.UUID] = None,
    commodity: Optional[str] = None,
    status_filter: Optional[BatchStatus] = None,
    warehouse_id: Optional[uuid.UUID] = None,
    limit: int = 50,
    offset: int = 0
) -> BatchListResponse:
    """
    Search and filter inventory batches with pagination.
    """
    query = (
        select(InventoryBatch, Customer.name)
        .join(Customer, Customer.id == InventoryBatch.customer_id)
        .where(InventoryBatch.organization_id == org_id)
    )
    count_query = select(func.count(InventoryBatch.id.distinct())).select_from(InventoryBatch).where(InventoryBatch.organization_id == org_id)

    if customer_id:
        query = query.where(InventoryBatch.customer_id == customer_id)
        count_query = count_query.where(InventoryBatch.customer_id == customer_id)
    if commodity:
        query = query.where(InventoryBatch.commodity.ilike(f"%{commodity}%"))
        count_query = count_query.where(InventoryBatch.commodity.ilike(f"%{commodity}%"))
    if status_filter:
        query = query.where(InventoryBatch.status == status_filter)
        count_query = count_query.where(InventoryBatch.status == status_filter)
    if warehouse_id:
        query = (
            query.join(BatchLocation, BatchLocation.batch_id == InventoryBatch.id)
            .join(StorageSlot, StorageSlot.id == BatchLocation.storage_slot_id)
            .join(Floor, Floor.id == StorageSlot.floor_id)
            .join(Chamber, Chamber.id == Floor.chamber_id)
            .where(Chamber.warehouse_id == warehouse_id)
            .distinct()
        )
        count_query = (
            count_query.join(BatchLocation, BatchLocation.batch_id == InventoryBatch.id)
            .join(StorageSlot, StorageSlot.id == BatchLocation.storage_slot_id)
            .join(Floor, Floor.id == StorageSlot.floor_id)
            .join(Chamber, Chamber.id == Floor.chamber_id)
            .where(Chamber.warehouse_id == warehouse_id)
        )

    total = (await db.execute(count_query)).scalar_one()
    rows = (await db.execute(query.order_by(InventoryBatch.created_at.desc()).limit(limit).offset(offset))).all()

    items = []
    for batch, cust_name in rows:
        locs_query = (
            select(BatchLocation, StorageSlot.code)
            .join(StorageSlot, StorageSlot.id == BatchLocation.storage_slot_id)
            .where(BatchLocation.batch_id == batch.id, BatchLocation.organization_id == org_id)
        )
        loc_rows = (await db.execute(locs_query)).all()
        loc_details = [
            BatchLocationDetailResponse(
                id=loc.id,
                batch_id=batch.id,
                batch_number=batch.batch_number,
                commodity=batch.commodity,
                variety=batch.variety,
                grade=batch.grade,
                storage_slot_id=loc.storage_slot_id,
                storage_slot_code=slot_code,
                current_quantity=loc.current_quantity,
                unit=loc.unit
            )
            for loc, slot_code in loc_rows
        ]

        items.append(BatchResponse(
            id=batch.id,
            organization_id=batch.organization_id,
            batch_number=batch.batch_number,
            commodity=batch.commodity,
            variety=batch.variety,
            grade=batch.grade,
            original_quantity=batch.original_quantity,
            current_quantity=batch.current_quantity,
            unit=batch.unit,
            received_date=batch.received_date,
            status=batch.status,
            customer_id=batch.customer_id,
            customer_name=cust_name,
            goods_receipt_id=batch.goods_receipt_id,
            locations=loc_details,
            created_at=batch.created_at,
            updated_at=batch.updated_at
        ))

    return BatchListResponse(items=items, total=total, limit=limit, offset=offset)


async def get_batch_by_id(
    db: AsyncSession,
    org_id: uuid.UUID,
    batch_id: uuid.UUID
) -> BatchResponse:
    """
    Retrieve single batch details including all slot locations.
    """
    batch_query = (
        select(InventoryBatch, Customer.name)
        .join(Customer, Customer.id == InventoryBatch.customer_id)
        .where(InventoryBatch.id == batch_id, InventoryBatch.organization_id == org_id)
    )
    result = (await db.execute(batch_query)).first()
    if not result:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Inventory batch not found.")

    batch, cust_name = result

    locs_query = (
        select(BatchLocation, StorageSlot.code)
        .join(StorageSlot, StorageSlot.id == BatchLocation.storage_slot_id)
        .where(BatchLocation.batch_id == batch.id, BatchLocation.organization_id == org_id)
    )
    loc_rows = (await db.execute(locs_query)).all()
    loc_details = [
        BatchLocationDetailResponse(
            id=loc.id,
            batch_id=batch.id,
            batch_number=batch.batch_number,
            commodity=batch.commodity,
            variety=batch.variety,
            grade=batch.grade,
            storage_slot_id=loc.storage_slot_id,
            storage_slot_code=slot_code,
            current_quantity=loc.current_quantity,
            unit=loc.unit
        )
        for loc, slot_code in loc_rows
    ]

    return BatchResponse(
        id=batch.id,
        organization_id=batch.organization_id,
        batch_number=batch.batch_number,
        commodity=batch.commodity,
        variety=batch.variety,
        grade=batch.grade,
        original_quantity=batch.original_quantity,
        current_quantity=batch.current_quantity,
        unit=batch.unit,
        received_date=batch.received_date,
        status=batch.status,
        customer_id=batch.customer_id,
        customer_name=cust_name,
        goods_receipt_id=batch.goods_receipt_id,
        locations=loc_details,
        created_at=batch.created_at,
        updated_at=batch.updated_at
    )


async def get_stock_movements(
    db: AsyncSession,
    org_id: uuid.UUID,
    batch_id: Optional[uuid.UUID] = None,
    movement_type: Optional[StockMovementType] = None,
    slot_id: Optional[uuid.UUID] = None,
    limit: int = 50,
    offset: int = 0
) -> StockMovementListResponse:
    """
    Query append-only physical stock movements with pagination and filters.
    """
    from sqlalchemy.orm import aliased
    SrcSlot = aliased(StorageSlot)
    DstSlot = aliased(StorageSlot)

    query = (
        select(
            StockMovement,
            InventoryBatch.batch_number,
            InventoryBatch.commodity,
            InventoryBatch.variety,
            SrcSlot.code.label("src_code"),
            DstSlot.code.label("dst_code"),
            User.full_name.label("user_name")
        )
        .join(InventoryBatch, InventoryBatch.id == StockMovement.batch_id)
        .outerjoin(SrcSlot, SrcSlot.id == StockMovement.source_slot_id)
        .outerjoin(DstSlot, DstSlot.id == StockMovement.destination_slot_id)
        .outerjoin(User, User.id == StockMovement.performed_by_user_id)
        .where(StockMovement.organization_id == org_id)
    )
    count_query = select(func.count()).select_from(StockMovement).where(StockMovement.organization_id == org_id)

    if batch_id:
        query = query.where(StockMovement.batch_id == batch_id)
        count_query = count_query.where(StockMovement.batch_id == batch_id)
    if movement_type:
        query = query.where(StockMovement.movement_type == movement_type)
        count_query = count_query.where(StockMovement.movement_type == movement_type)
    if slot_id:
        query = query.where(or_(StockMovement.source_slot_id == slot_id, StockMovement.destination_slot_id == slot_id))
        count_query = count_query.where(or_(StockMovement.source_slot_id == slot_id, StockMovement.destination_slot_id == slot_id))

    total = (await db.execute(count_query)).scalar_one()
    rows = (await db.execute(query.order_by(StockMovement.created_at.desc()).limit(limit).offset(offset))).all()

    items = [
        StockMovementResponse(
            id=m.id,
            movement_type=m.movement_type,
            quantity=m.quantity,
            unit=m.unit,
            batch_id=m.batch_id,
            batch_number=b_num,
            commodity=commodity,
            variety=variety,
            source_slot_id=m.source_slot_id,
            source_slot_code=src_code,
            destination_slot_id=m.destination_slot_id,
            destination_slot_code=dst_code,
            reference_type=m.reference_type,
            reference_id=m.reference_id,
            performed_by_user_id=m.performed_by_user_id,
            performed_by_user_name=user_name,
            remarks=m.remarks,
            created_at=m.created_at
        )
        for m, b_num, commodity, variety, src_code, dst_code, user_name in rows
    ]

    return StockMovementListResponse(items=items, total=total, limit=limit, offset=offset)
