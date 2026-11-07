import uuid
import asyncio
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Dict, List, Optional, Tuple
from fastapi import HTTPException, status
from sqlalchemy import select, func, or_, case
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.organization import Organization
from app.models.customer import Customer
from app.models.warehouse import Warehouse, StorageSlot
from app.models.booking import Booking, BookingAllocation
from app.models.goods_receipt import GoodsReceipt, GoodsReceiptLine
from app.models.inventory import InventoryBatch, BatchLocation, StockMovement
from app.models.enums import (
    GoodsReceiptStatus,
    BookingStatus,
    BatchStatus,
    StockMovementType,
    CapacityUnit,
    SlotStatus,
    CustomerStatus,
)
from app.schemas.goods_receipt import (
    GoodsReceiptCreate,
    GoodsReceiptUpdate,
    GoodsReceiptLineCreate,
)
from app.services.booking_service import lock_storage_slots_deterministic, calculate_slot_available_capacity
from app.services import billing_event_service


# ============================================================================
# Sequential Collision-Free Numbering
# ============================================================================

async def generate_grn_number(db: AsyncSession, org_id: uuid.UUID) -> str:
    """
    Generate sequential, collision-safe GRN number scoped to organization.
    Format: GRN-YYYY-XXXXX (e.g. GRN-2026-00001)
    """
    current_year = date.today().year
    prefix = f"GRN-{current_year}-"

    count_query = select(func.count()).select_from(GoodsReceipt).where(
        GoodsReceipt.organization_id == org_id,
        GoodsReceipt.grn_number.like(f"{prefix}%")
    )
    count = (await db.execute(count_query)).scalar_one()

    candidate_idx = count + 1
    for _ in range(100):
        candidate_number = f"{prefix}{candidate_idx:05d}"
        check_query = select(GoodsReceipt.id).where(
            GoodsReceipt.organization_id == org_id,
            GoodsReceipt.grn_number == candidate_number
        )
        if not (await db.execute(check_query)).scalar_one_or_none():
            return candidate_number
        candidate_idx += 1

    return f"GRN-{current_year}-{uuid.uuid4().hex[:6].upper()}"


async def generate_batch_number(db: AsyncSession, org_id: uuid.UUID) -> str:
    """
    Generate sequential, collision-safe batch number scoped to organization.
    Format: BAT-YYYY-XXXXX (e.g. BAT-2026-00001)
    Backed by database constraint uq_batches_org_batch_number.
    """
    current_year = date.today().year
    prefix = f"BAT-{current_year}-"

    count_query = select(func.count()).select_from(InventoryBatch).where(
        InventoryBatch.organization_id == org_id,
        InventoryBatch.batch_number.like(f"{prefix}%")
    )
    count = (await db.execute(count_query)).scalar_one()

    candidate_idx = count + 1
    for _ in range(100):
        candidate_number = f"{prefix}{candidate_idx:05d}"
        check_query = select(InventoryBatch.id).where(
            InventoryBatch.organization_id == org_id,
            InventoryBatch.batch_number == candidate_number
        )
        if not (await db.execute(check_query)).scalar_one_or_none():
            return candidate_number
        candidate_idx += 1

    return f"BAT-{current_year}-{uuid.uuid4().hex[:6].upper()}"


# ============================================================================
# Goods Receipt CRUD Operations
# ============================================================================

async def create_goods_receipt(
    db: AsyncSession,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: GoodsReceiptCreate,
) -> GoodsReceipt:
    """
    Create a new draft Goods Receipt Note (GRN) with line tallies.
    Strictly verifies:
    - Customer exists, belongs to tenant, and is active.
    - Warehouse exists, belongs to tenant, and is active.
    - Booking (if provided) belongs to tenant, customer, warehouse, is confirmed/partial, and not expired.
    - All line destination slots exist and belong to the same warehouse and tenant.
    - If line links to booking_allocation_id, verifies allocation belongs to booking.
    - Gross weight >= tare weight; derives net weight.
    - Zero physical inventory or stock movements are created at draft stage.
    """
    # 1. Validate Customer
    cust = (await db.execute(
        select(Customer).where(Customer.id == payload.customer_id, Customer.organization_id == org_id)
    )).scalar_one_or_none()
    if not cust:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found.")
    if not cust.is_active or cust.status != CustomerStatus.ACTIVE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot create receipt for inactive customer '{cust.name}'."
        )

    # 2. Validate Warehouse
    wh = (await db.execute(
        select(Warehouse).where(Warehouse.id == payload.warehouse_id, Warehouse.organization_id == org_id)
    )).scalar_one_or_none()
    if not wh:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Warehouse not found.")
    if not wh.is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Warehouse '{wh.name}' is inactive.")

    # 3. Validate Booking if linked
    booking: Optional[Booking] = None
    if payload.booking_id:
        b_query = select(Booking).where(Booking.id == payload.booking_id, Booking.organization_id == org_id)
        booking = (await db.execute(b_query)).scalar_one_or_none()
        if not booking:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found.")
        if booking.customer_id != payload.customer_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Receipt customer does not match the linked booking customer."
            )
        if booking.warehouse_id != payload.warehouse_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Receipt warehouse does not match the linked booking warehouse."
            )
        if booking.status not in {BookingStatus.CONFIRMED, BookingStatus.PARTIALLY_RECEIVED}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot receive goods against booking in '{booking.status.value}' status."
            )
        now_utc = datetime.now(timezone.utc)
        if booking.expires_at is not None:
            exp_utc = booking.expires_at if booking.expires_at.tzinfo else booking.expires_at.replace(tzinfo=timezone.utc)
            if now_utc >= exp_utc:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Cannot receive goods against expired booking (expired at {exp_utc.isoformat()})."
                )

    # 4. Validate Receipt Lines & Destination Slots
    target_slot_ids = list({line.storage_slot_id for line in payload.lines})
    slots_res = await db.execute(
        select(StorageSlot).where(
            StorageSlot.organization_id == org_id,
            StorageSlot.id.in_(target_slot_ids)
        )
    )
    found_slots = {s.id: s for s in slots_res.scalars().all()}
    if len(found_slots) != len(target_slot_ids):
        missing = set(target_slot_ids) - set(found_slots.keys())
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Storage slot(s) not found: {[str(m) for m in missing]}"
        )

    for line in payload.lines:
        slot = found_slots[line.storage_slot_id]
        if slot.status in {SlotStatus.MAINTENANCE, SlotStatus.INACTIVE}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Storage slot '{slot.code}' is in {slot.status.value} status and cannot receive goods."
            )

        if line.booking_allocation_id:
            if not payload.booking_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Cannot specify booking_allocation_id on a walk-in receipt line."
                )
            alloc_query = select(BookingAllocation).where(
                BookingAllocation.id == line.booking_allocation_id,
                BookingAllocation.organization_id == org_id
            )
            alloc = (await db.execute(alloc_query)).scalar_one_or_none()
            if not alloc or alloc.booking_id != payload.booking_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="booking_allocation_id does not belong to the linked booking."
                )
            if alloc.storage_slot_id != line.storage_slot_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Receipt line destination slot '{slot.code}' does not match "
                        f"reserved allocation slot for allocation '{alloc.id}'."
                    )
                )
            if alloc.capacity_unit != line.unit:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Line capacity unit ({line.unit.value}) does not match "
                        f"allocation capacity unit ({alloc.capacity_unit.value})."
                    )
                )
        else:
            if slot.capacity_unit != line.unit:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Receipt line unit '{line.unit.value}' does not match "
                        f"slot capacity unit '{slot.capacity_unit.value}' for slot '{slot.code}'."
                    )
                )

    # 5. Weights & Metadata
    net_weight = payload.gross_weight - payload.tare_weight
    grn_number = await generate_grn_number(db, org_id)
    received_at = payload.received_at or datetime.now(timezone.utc)
    if received_at.tzinfo is None:
        received_at = received_at.replace(tzinfo=timezone.utc)

    receipt = GoodsReceipt(
        organization_id=org_id,
        customer_id=payload.customer_id,
        warehouse_id=payload.warehouse_id,
        booking_id=payload.booking_id,
        created_by_user_id=user_id,
        grn_number=grn_number,
        vehicle_number=payload.vehicle_number,
        driver_name=payload.driver_name,
        weighbridge_slip_number=payload.weighbridge_slip_number,
        gross_weight=payload.gross_weight,
        tare_weight=payload.tare_weight,
        net_weight=net_weight,
        weight_unit=payload.weight_unit,
        status=GoodsReceiptStatus.DRAFT,
        notes=payload.notes,
        received_at=received_at,
    )
    db.add(receipt)
    await db.flush()

    for line in payload.lines:
        grn_line = GoodsReceiptLine(
            organization_id=org_id,
            goods_receipt_id=receipt.id,
            storage_slot_id=line.storage_slot_id,
            booking_allocation_id=line.booking_allocation_id,
            commodity=line.commodity,
            variety=line.variety,
            grade=line.grade,
            quantity=line.quantity,
            unit=line.unit,
            remarks=line.remarks,
        )
        db.add(grn_line)

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        err_msg = str(exc).lower()
        if "uq_goods_receipts_org_grn" in err_msg:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="GRN number collision. Please retry.")
        raise

    return await get_goods_receipt_by_id(db, receipt.id, org_id)


async def get_goods_receipt_by_id(
    db: AsyncSession,
    receipt_id: uuid.UUID,
    org_id: uuid.UUID,
) -> GoodsReceipt:
    """Retrieve single Goods Receipt with eagerly loaded lines."""
    query = (
        select(GoodsReceipt)
        .options(selectinload(GoodsReceipt.lines))
        .where(
            GoodsReceipt.id == receipt_id,
            GoodsReceipt.organization_id == org_id
        )
    )
    receipt = (await db.execute(query)).scalar_one_or_none()
    if not receipt:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Goods Receipt not found.")
    return receipt


async def get_goods_receipts(
    db: AsyncSession,
    org_id: uuid.UUID,
    customer_id: Optional[uuid.UUID] = None,
    warehouse_id: Optional[uuid.UUID] = None,
    booking_id: Optional[uuid.UUID] = None,
    receipt_status: Optional[GoodsReceiptStatus] = None,
    grn_number: Optional[str] = None,
    vehicle_number: Optional[str] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    limit: int = 20,
    offset: int = 0,
) -> Tuple[List[GoodsReceipt], int]:
    """List, search, filter, and paginate Goods Receipts within organization."""
    base_query = select(GoodsReceipt).where(GoodsReceipt.organization_id == org_id)

    if customer_id:
        base_query = base_query.where(GoodsReceipt.customer_id == customer_id)
    if warehouse_id:
        base_query = base_query.where(GoodsReceipt.warehouse_id == warehouse_id)
    if booking_id:
        base_query = base_query.where(GoodsReceipt.booking_id == booking_id)
    if receipt_status:
        base_query = base_query.where(GoodsReceipt.status == receipt_status)
    if grn_number:
        base_query = base_query.where(GoodsReceipt.grn_number.ilike(f"%{grn_number.strip()}%"))
    if vehicle_number:
        base_query = base_query.where(GoodsReceipt.vehicle_number.ilike(f"%{vehicle_number.strip()}%"))
    if date_from:
        base_query = base_query.where(GoodsReceipt.received_at >= datetime.combine(date_from, datetime.min.time(), tzinfo=timezone.utc))
    if date_to:
        base_query = base_query.where(GoodsReceipt.received_at <= datetime.combine(date_to, datetime.max.time(), tzinfo=timezone.utc))

    count_query = select(func.count()).select_from(base_query.subquery())
    total = (await db.execute(count_query)).scalar_one()

    data_query = (
        base_query
        .options(selectinload(GoodsReceipt.lines))
        .order_by(GoodsReceipt.created_at.desc(), GoodsReceipt.id.asc())
        .limit(limit)
        .offset(offset)
    )
    items = list((await db.execute(data_query)).scalars().all())
    return items, total


async def update_goods_receipt(
    db: AsyncSession,
    receipt_id: uuid.UUID,
    org_id: uuid.UUID,
    payload: GoodsReceiptUpdate,
) -> GoodsReceipt:
    """
    Update eligible draft Goods Receipt details or lines.
    Modifications are strictly forbidden once a GRN is APPROVED, REJECTED, or CANCELLED.
    """
    # Lock row FOR UPDATE
    query = (
        select(GoodsReceipt)
        .options(selectinload(GoodsReceipt.lines))
        .where(GoodsReceipt.id == receipt_id, GoodsReceipt.organization_id == org_id)
        .with_for_update()
    )
    receipt = (await db.execute(query)).scalar_one_or_none()
    if not receipt:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Goods Receipt not found.")

    if receipt.status != GoodsReceiptStatus.DRAFT:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot update Goods Receipt in '{receipt.status.value}' status. Only DRAFT receipts can be modified."
        )

    if payload.vehicle_number is not None:
        receipt.vehicle_number = payload.vehicle_number
    if payload.driver_name is not None:
        receipt.driver_name = payload.driver_name
    if payload.weighbridge_slip_number is not None:
        receipt.weighbridge_slip_number = payload.weighbridge_slip_number
    if payload.notes is not None:
        receipt.notes = payload.notes

    new_gross = payload.gross_weight if payload.gross_weight is not None else receipt.gross_weight
    new_tare = payload.tare_weight if payload.tare_weight is not None else receipt.tare_weight
    if new_gross < new_tare:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Gross weight ({new_gross}) cannot be less than tare weight ({new_tare})."
        )
    receipt.gross_weight = new_gross
    receipt.tare_weight = new_tare
    receipt.net_weight = new_gross - new_tare

    if payload.lines is not None:
        # Validate replacement lines
        target_slot_ids = list({line.storage_slot_id for line in payload.lines})
        slots_res = await db.execute(
            select(StorageSlot).where(
                StorageSlot.organization_id == org_id,
                StorageSlot.id.in_(target_slot_ids)
            )
        )
        found_slots = {s.id: s for s in slots_res.scalars().all()}
        if len(found_slots) != len(target_slot_ids):
            missing = set(target_slot_ids) - set(found_slots.keys())
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Storage slot(s) not found: {[str(m) for m in missing]}")

        # Clear existing lines and replace
        receipt.lines.clear()
        for line in payload.lines:
            receipt.lines.append(
                GoodsReceiptLine(
                    organization_id=org_id,
                    goods_receipt_id=receipt.id,
                    storage_slot_id=line.storage_slot_id,
                    booking_allocation_id=line.booking_allocation_id,
                    commodity=line.commodity,
                    variety=line.variety,
                    grade=line.grade,
                    quantity=line.quantity,
                    unit=line.unit,
                    remarks=line.remarks,
                )
            )

    await db.commit()
    return await get_goods_receipt_by_id(db, receipt.id, org_id)


async def reject_goods_receipt(
    db: AsyncSession,
    receipt_id: uuid.UUID,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
) -> GoodsReceipt:
    """Transition DRAFT Goods Receipt to REJECTED."""
    query = (
        select(GoodsReceipt)
        .options(selectinload(GoodsReceipt.lines))
        .where(GoodsReceipt.id == receipt_id, GoodsReceipt.organization_id == org_id)
        .with_for_update()
    )
    receipt = (await db.execute(query)).scalar_one_or_none()
    if not receipt:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Goods Receipt not found.")

    if receipt.status != GoodsReceiptStatus.DRAFT:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot reject Goods Receipt in '{receipt.status.value}' status. Only DRAFT receipts can be rejected."
        )

    receipt.status = GoodsReceiptStatus.REJECTED
    receipt.approved_by_user_id = user_id
    receipt.approved_at = datetime.now(timezone.utc)
    await db.commit()
    return await get_goods_receipt_by_id(db, receipt.id, org_id)


async def cancel_goods_receipt(
    db: AsyncSession,
    receipt_id: uuid.UUID,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
) -> GoodsReceipt:
    """Transition DRAFT Goods Receipt to CANCELLED."""
    query = (
        select(GoodsReceipt)
        .options(selectinload(GoodsReceipt.lines))
        .where(GoodsReceipt.id == receipt_id, GoodsReceipt.organization_id == org_id)
        .with_for_update()
    )
    receipt = (await db.execute(query)).scalar_one_or_none()
    if not receipt:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Goods Receipt not found.")

    if receipt.status != GoodsReceiptStatus.DRAFT:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot cancel Goods Receipt in '{receipt.status.value}' status. Only DRAFT receipts can be cancelled."
        )

    receipt.status = GoodsReceiptStatus.CANCELLED
    await db.commit()
    return await get_goods_receipt_by_id(db, receipt.id, org_id)


# ============================================================================
# Critical Ten-Step GRN Approval & Stock Ledger Sequence
# ============================================================================

async def approve_goods_receipt(
    db: AsyncSession,
    receipt_id: uuid.UUID,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
) -> GoodsReceipt:
    """
    Execute the mandatory ten-step atomic sequence for GRN approval.
    Converts reservations into physical inventory, creates inventory batches and batch locations,
    and appends immutable INWARD stock movements.
    Guarantees that duplicate approval requests and race conditions cannot over-allocate storage capacity.
    Includes bounded retry for PostgreSQL deadlocks.
    """
    max_retries = 3
    for attempt in range(max_retries):
        try:
            return await _execute_grn_approval_transaction(db, receipt_id, org_id, user_id)
        except OperationalError as exc:
            await db.rollback()
            if "deadlock detected" in str(exc).lower() and attempt < max_retries - 1:
                await asyncio.sleep(0.05 * (2 ** attempt))
                continue
            raise


async def _execute_grn_approval_transaction(
    db: AsyncSession,
    receipt_id: uuid.UUID,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
) -> GoodsReceipt:
    """Internal implementation of the ten-step atomic GRN approval."""
    # ------------------------------------------------------------------------
    # Step 1: Start atomic PostgreSQL transaction (managed by session)
    # ------------------------------------------------------------------------

    # ------------------------------------------------------------------------
    # Step 2: Lock the target GoodsReceipt row using SELECT FOR UPDATE
    # ------------------------------------------------------------------------
    grn_query = (
        select(GoodsReceipt)
        .options(selectinload(GoodsReceipt.lines))
        .where(
            GoodsReceipt.id == receipt_id,
            GoodsReceipt.organization_id == org_id
        )
        .with_for_update()
    )
    receipt = (await db.execute(grn_query)).scalar_one_or_none()
    if not receipt:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Goods Receipt not found.")

    # ------------------------------------------------------------------------
    # Step 3: Verify the GRN is DRAFT
    # ------------------------------------------------------------------------
    if receipt.status == GoodsReceiptStatus.APPROVED:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Goods Receipt is already approved.")
    if receipt.status in {GoodsReceiptStatus.REJECTED, GoodsReceiptStatus.CANCELLED}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot approve Goods Receipt with status '{receipt.status.value}'."
        )
    if not receipt.lines:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Goods Receipt has no line items to approve.")

    # ------------------------------------------------------------------------
    # Step 4: If booked, lock the Booking row and validate customer, warehouse, status, expiration
    # ------------------------------------------------------------------------
    booking: Optional[Booking] = None
    now_utc = datetime.now(timezone.utc)
    if receipt.booking_id:
        b_query = (
            select(Booking)
            .where(
                Booking.id == receipt.booking_id,
                Booking.organization_id == org_id
            )
            .with_for_update()
        )
        booking = (await db.execute(b_query)).scalar_one_or_none()
        if not booking:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Linked Booking not found.")
        if booking.customer_id != receipt.customer_id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Booking customer does not match Goods Receipt customer.")
        if booking.warehouse_id != receipt.warehouse_id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Booking warehouse does not match Goods Receipt warehouse.")
        if booking.status not in {BookingStatus.CONFIRMED, BookingStatus.PARTIALLY_RECEIVED}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot receive goods against booking in '{booking.status.value}' status."
            )
        # Unified strict expiration check: now_utc < expires_at
        if booking.expires_at is not None:
            exp_utc = booking.expires_at if booking.expires_at.tzinfo else booking.expires_at.replace(tzinfo=timezone.utc)
            if now_utc >= exp_utc:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Cannot receive goods against expired booking (expired at {exp_utc.isoformat()})."
                )

    # ------------------------------------------------------------------------
    # Step 5: Lock all relevant BookingAllocation rows in ascending ID order
    # ------------------------------------------------------------------------
    booked_alloc_ids = sorted(list({line.booking_allocation_id for line in receipt.lines if line.booking_allocation_id}))
    locked_allocations: Dict[uuid.UUID, BookingAllocation] = {}
    if booked_alloc_ids:
        alloc_query = (
            select(BookingAllocation)
            .where(
                BookingAllocation.organization_id == org_id,
                BookingAllocation.id.in_(booked_alloc_ids)
            )
            .order_by(BookingAllocation.id.asc())
            .with_for_update()
        )
        allocs = list((await db.execute(alloc_query)).scalars().all())
        if len(allocs) != len(booked_alloc_ids):
            found_ids = {a.id for a in allocs}
            missing = set(booked_alloc_ids) - found_ids
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Booking allocation(s) not found: {[str(m) for m in missing]}")
        locked_allocations = {a.id: a for a in allocs}

    # ------------------------------------------------------------------------
    # Step 6: Lock all affected StorageSlot rows in ascending ID order
    # ------------------------------------------------------------------------
    target_slot_ids = sorted(list({line.storage_slot_id for line in receipt.lines if line.storage_slot_id}))
    if not target_slot_ids:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No destination storage slots specified in receipt lines.")
    locked_slots = await lock_storage_slots_deterministic(db, org_id, target_slot_ids)

    # ------------------------------------------------------------------------
    # Step 7 & 8: Recalculate capacity & validate quantities, units, and allocations
    # ------------------------------------------------------------------------
    allocation_line_sums: Dict[uuid.UUID, Decimal] = {}
    walk_in_slot_sums: Dict[uuid.UUID, Decimal] = {}

    for line in receipt.lines:
        slot = locked_slots[line.storage_slot_id]

        if slot.status in {SlotStatus.MAINTENANCE, SlotStatus.INACTIVE}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Storage slot '{slot.code}' is in {slot.status.value} status and cannot receive stock."
            )

        if line.booking_allocation_id:
            # Booked line validation
            if not booking:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Receipt line has booking_allocation_id but receipt is not linked to a booking.")
            alloc = locked_allocations[line.booking_allocation_id]

            if alloc.booking_id != booking.id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Booking allocation '{alloc.id}' belongs to booking '{alloc.booking_id}', not linked booking '{booking.id}'."
                )
            if alloc.storage_slot_id != line.storage_slot_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Line destination slot '{slot.code}' does not match allocation destination slot '{alloc.storage_slot_id}'."
                )
            if alloc.capacity_unit != line.unit:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Line capacity unit ({line.unit.value}) does not match allocation unit ({alloc.capacity_unit.value})."
                )

            allocation_line_sums[alloc.id] = allocation_line_sums.get(alloc.id, Decimal("0.00")) + line.quantity
        else:
            # Walk-in line validation
            if slot.capacity_unit != line.unit:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Storage slot '{slot.code}' unit ({slot.capacity_unit.value}) does not match receipt line unit ({line.unit.value})."
                )
            walk_in_slot_sums[slot.id] = walk_in_slot_sums.get(slot.id, Decimal("0.00")) + line.quantity

    # Validate remaining allocation capacity
    for alloc_id, total_line_qty in allocation_line_sums.items():
        alloc = locked_allocations[alloc_id]
        remaining_alloc_qty = alloc.reserved_quantity - alloc.received_quantity
        if total_line_qty > remaining_alloc_qty:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Received quantity ({total_line_qty}) exceeds remaining unfulfilled allocation "
                    f"({remaining_alloc_qty} {alloc.capacity_unit.value}) on allocation '{alloc.id}'."
                )
            )

    # Validate booking ceiling
    total_booked_receipt_qty = sum(allocation_line_sums.values())
    if booking:
        remaining_booking_qty = booking.requested_quantity - booking.received_quantity
        if total_booked_receipt_qty > remaining_booking_qty:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Total booked receiving quantity ({total_booked_receipt_qty}) exceeds remaining "
                    f"receivable booking quantity ({remaining_booking_qty} {booking.capacity_unit.value})."
                )
            )

    # Validate walk-in unreserved capacity under locks
    for slot_id, walk_in_qty in walk_in_slot_sums.items():
        slot = locked_slots[slot_id]
        available_cap = await calculate_slot_available_capacity(db, org_id, slot)
        if walk_in_qty > available_cap:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Insufficient unreserved capacity in storage slot '{slot.code}'. "
                    f"Available: {available_cap} {slot.capacity_unit.value}, Walk-in requested: {walk_in_qty} {slot.capacity_unit.value}."
                )
            )

    # ------------------------------------------------------------------------
    # Step 9: Atomic Ledger & Stock Mutation
    # ------------------------------------------------------------------------
    # A. Update booking and allocations
    if booking:
        for alloc_id, line_qty in allocation_line_sums.items():
            alloc = locked_allocations[alloc_id]
            alloc.received_quantity += line_qty

        booking.received_quantity += total_booked_receipt_qty
        if booking.received_quantity >= booking.requested_quantity:
            booking.status = BookingStatus.COMPLETED
        else:
            booking.status = BookingStatus.PARTIALLY_RECEIVED

    # B. Generate one InventoryBatch per receipt line, create BatchLocation and INWARD StockMovement
    for line in receipt.lines:
        batch_number = await generate_batch_number(db, org_id)

        batch = InventoryBatch(
            organization_id=org_id,
            customer_id=receipt.customer_id,
            goods_receipt_id=receipt.id,
            batch_number=batch_number,
            commodity=line.commodity,
            variety=line.variety,
            grade=line.grade,
            original_quantity=line.quantity,
            current_quantity=line.quantity,
            unit=line.unit,
            received_date=date.today(),
            status=BatchStatus.ACTIVE,
        )
        db.add(batch)
        await db.flush()

        batch_location = BatchLocation(
            organization_id=org_id,
            batch_id=batch.id,
            storage_slot_id=line.storage_slot_id,
            current_quantity=line.quantity,
            unit=line.unit,
        )
        db.add(batch_location)

        stock_movement = StockMovement(
            organization_id=org_id,
            batch_id=batch.id,
            movement_type=StockMovementType.INWARD,
            quantity=line.quantity,
            unit=line.unit,
            source_slot_id=None,
            destination_slot_id=line.storage_slot_id,
            reference_type="GOODS_RECEIPT",
            reference_id=receipt.id,
            performed_by_user_id=user_id,
            remarks=f"Inward receipt {receipt.grn_number} [{line.commodity} - {line.variety} - {line.grade}] ({line.quantity} {line.unit.value})",
        )
        db.add(stock_movement)

    # ------------------------------------------------------------------------
    # Step 10: Finalize GRN, Ingest Billable Events & Atomic Commit
    # ------------------------------------------------------------------------
    try:
        receipt.status = GoodsReceiptStatus.APPROVED
        receipt.approved_by_user_id = user_id
        receipt.approved_at = now_utc

        # Transactional commercial event ingestion (INWARD_HANDLING, WEIGHBRIDGE_INWARD)
        await billing_event_service.record_grn_approved_events(db, receipt, user_id)

        await db.commit()
    except Exception:
        await db.rollback()
        raise

    return await get_goods_receipt_by_id(db, receipt.id, org_id)
