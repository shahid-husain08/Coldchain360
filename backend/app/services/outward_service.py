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
from app.models.inventory import (
    InventoryBatch,
    BatchLocation,
    StockMovement,
    InventoryBatchStatusLog,
)
from app.models.outward import (
    DocumentSequence,
    OutwardOrder,
    OutwardOrderLine,
    OutwardDispatch,
    OutwardDispatchItem,
    OutwardDispatchReturn,
    GatePass,
)
from app.models.enums import (
    CapacityUnit,
    OutwardOrderStatus,
    DispatchStatus,
    GatePassStatus,
    ReturnCondition,
    BatchStatus,
    SlotStatus,
    StockMovementType,
    UserRole,
)
from app.schemas.outward import (
    OutwardOrderCreate,
    OutwardOrderUpdate,
    OutwardOrderResponse,
    OutwardOrderLineResponse,
    OutwardDispatchCreate,
    OutwardDispatchResponse,
    OutwardDispatchItemResponse,
    ConfirmPickRequest,
    DispatchLogisticsUpdate,
    PickSheetResponse,
    PickSheetTaskResponse,
    DispatchReturnCreate,
    OutwardDispatchReturnResponse,
    GatePassResponse,
    GatePassItemTally,
    GatePassExitRequest,
    GatePassCancelRequest,
)
from app.services import billing_event_service
from app.services.inventory_service import (
    is_deadlock_error,
    lock_storage_slots_deterministic,
    lock_batch_locations_deterministic,
    lock_inventory_batches_deterministic,
    calculate_slot_capacity_accounting,
    assert_batch_balance_invariant,
)


# ============================================================================
# Concurrency-Safe Document Sequence Allocation
# ============================================================================

async def generate_document_number(
    db: AsyncSession,
    org_id: uuid.UUID,
    doc_type: str,
    prefix: str
) -> str:
    """
    Generate unique sequential reference number scoped to organization, document type, and calendar year.
    Uses PostgreSQL atomic UPSERT (ON CONFLICT DO UPDATE ... RETURNING) to eliminate concurrency collisions.
    Format: {PREFIX}-{YYYY}-{00001}
    """
    current_year = date.today().year
    bind = db.bind
    dialect_name = bind.dialect.name if bind is not None else "postgresql"

    if dialect_name == "postgresql":
        upsert_query = text("""
            INSERT INTO document_sequences (id, organization_id, document_type, year, last_number, updated_at)
            VALUES (:id, :org_id, :doc_type, :year, 1, now())
            ON CONFLICT (organization_id, document_type, year)
            DO UPDATE SET 
                last_number = document_sequences.last_number + 1,
                updated_at = now()
            RETURNING last_number;
        """)
        params = {
            "id": uuid.uuid4(),
            "org_id": org_id,
            "doc_type": doc_type,
            "year": current_year,
        }
        last_num = (await db.execute(upsert_query, params)).scalar_one()
    else:
        # SQLite fallback for unit tests
        seq_query = (
            select(DocumentSequence)
            .where(
                DocumentSequence.organization_id == org_id,
                DocumentSequence.document_type == doc_type,
                DocumentSequence.year == current_year
            )
            .with_for_update()
        )
        seq = (await db.execute(seq_query)).scalar_one_or_none()
        if not seq:
            seq = DocumentSequence(
                organization_id=org_id,
                document_type=doc_type,
                year=current_year,
                last_number=1
            )
            db.add(seq)
            await db.flush()
            last_num = 1
        else:
            seq.last_number += 1
            await db.flush()
            last_num = seq.last_number

    return f"{prefix}-{current_year}-{last_num:05d}"


# ============================================================================
# Available-to-Pick Calculation
# ============================================================================

async def calculate_available_to_pick(
    db: AsyncSession,
    org_id: uuid.UUID,
    batch_id: uuid.UUID,
    slot_id: uuid.UUID,
    exclude_dispatch_id: Optional[uuid.UUID] = None
) -> Tuple[Decimal, Decimal, Decimal]:
    """
    Compute Available-to-Pick for a specific batch and storage slot:
    AvailableToPick = Physical Stock (BatchLocation.current_quantity) - Active Outward Reservations

    Where Active Outward Reservations is sum of ItemReservation across active dispatches:
    - allocated_quantity for parent dispatches in DRAFT or PICKING
    - picked_quantity for parent dispatches in PICKED
    - 0.00 for DISPATCHED, CANCELLED, RETURNED_TO_STOCK, PARTIALLY_RETURNED

    Returns:
    (physical_stock, active_reservations, available_to_pick)
    """
    # 1. Physical stock
    loc_query = select(BatchLocation.current_quantity).where(
        BatchLocation.organization_id == org_id,
        BatchLocation.batch_id == batch_id,
        BatchLocation.storage_slot_id == slot_id
    )
    physical_stock = (await db.execute(loc_query)).scalar_one_or_none() or Decimal("0.00")

    # 2. Active reservations
    res_expr = case(
        (
            OutwardDispatch.status.in_([DispatchStatus.DRAFT, DispatchStatus.PICKING]),
            OutwardDispatchItem.allocated_quantity
        ),
        (
            OutwardDispatch.status == DispatchStatus.PICKED,
            OutwardDispatchItem.picked_quantity
        ),
        else_=Decimal("0.00")
    )

    res_conditions = [
        OutwardDispatchItem.organization_id == org_id,
        OutwardDispatchItem.batch_id == batch_id,
        OutwardDispatchItem.storage_slot_id == slot_id,
        OutwardDispatch.status.in_([DispatchStatus.DRAFT, DispatchStatus.PICKING, DispatchStatus.PICKED])
    ]
    if exclude_dispatch_id is not None:
        res_conditions.append(OutwardDispatch.id != exclude_dispatch_id)

    res_query = (
        select(func.coalesce(func.sum(res_expr), Decimal("0.00")))
        .join(OutwardDispatch, OutwardDispatch.id == OutwardDispatchItem.dispatch_id)
        .where(*res_conditions)
    )
    active_reservations = (await db.execute(res_query)).scalar_one() or Decimal("0.00")

    available_to_pick = physical_stock - active_reservations
    if available_to_pick < Decimal("0.00"):
        available_to_pick = Decimal("0.00")

    return physical_stock, active_reservations, available_to_pick


# ============================================================================
# Outward Order Service Functions
# ============================================================================

async def create_outward_order(
    db: AsyncSession,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: OutwardOrderCreate,
    caller_role: UserRole = UserRole.STAFF,
    caller_customer_id: Optional[uuid.UUID] = None
) -> OutwardOrderResponse:
    """
    Create a new draft outward commercial order.
    Enforces customer isolation: if caller is CUSTOMER, customer_id is strictly bound to caller_customer_id.
    """
    target_customer_id = payload.customer_id
    if caller_role == UserRole.CUSTOMER:
        if caller_customer_id is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customer user is not linked to a Customer record."
            )
        target_customer_id = caller_customer_id

    # Verify customer exists in organization
    cust = (await db.execute(
        select(Customer).where(Customer.id == target_customer_id, Customer.organization_id == org_id)
    )).scalar_one_or_none()
    if not cust:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found in organization.")

    # Verify warehouse exists in organization
    wh = (await db.execute(
        select(Warehouse).where(Warehouse.id == payload.warehouse_id, Warehouse.organization_id == org_id)
    )).scalar_one_or_none()
    if not wh:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Warehouse not found in organization.")

    order_number = await generate_document_number(db, org_id, "OUTWARD_ORDER", "ORD")

    order = OutwardOrder(
        organization_id=org_id,
        order_number=order_number,
        customer_id=target_customer_id,
        warehouse_id=wh.id,
        order_date=payload.order_date or date.today(),
        status=OutwardOrderStatus.DRAFT,
        requested_dispatch_date=payload.requested_dispatch_date,
        notes=payload.notes,
        created_by_user_id=user_id
    )
    db.add(order)
    await db.flush()

    line_responses = []
    for line_in in payload.lines:
        # If batch_id specified, verify it belongs to customer and organization
        if line_in.batch_id:
            batch = (await db.execute(
                select(InventoryBatch).where(
                    InventoryBatch.id == line_in.batch_id,
                    InventoryBatch.organization_id == org_id,
                    InventoryBatch.customer_id == target_customer_id
                )
            )).scalar_one_or_none()
            if not batch:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Specified batch {line_in.batch_id} not found for customer."
                )

        line = OutwardOrderLine(
            organization_id=org_id,
            order_id=order.id,
            commodity=line_in.commodity,
            variety=line_in.variety,
            grade=line_in.grade,
            batch_id=line_in.batch_id,
            requested_quantity=line_in.requested_quantity,
            allocated_quantity=Decimal("0.00"),
            dispatched_quantity=Decimal("0.00"),
            unit=line_in.unit
        )
        db.add(line)
        await db.flush()
        line_responses.append(OutwardOrderLineResponse.model_validate(line))

    await db.commit()
    return await get_outward_order_detail(db, org_id, order.id)


async def confirm_outward_order(
    db: AsyncSession,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    order_id: uuid.UUID
) -> OutwardOrderResponse:
    """
    Confirm an outward order, locking requested quantities and enabling dispatch fulfillment.
    """
    order = (await db.execute(
        select(OutwardOrder)
        .options(selectinload(OutwardOrder.lines))
        .where(OutwardOrder.id == order_id, OutwardOrder.organization_id == org_id)
        .with_for_update()
    )).scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Outward order not found.")

    if order.status != OutwardOrderStatus.DRAFT:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Order cannot be confirmed from status '{order.status.value}'."
        )

    order.status = OutwardOrderStatus.CONFIRMED
    order.confirmed_by_user_id = user_id
    order.confirmed_at = datetime.now(timezone.utc)
    await db.commit()
    return await get_outward_order_detail(db, org_id, order.id)


async def cancel_outward_order(
    db: AsyncSession,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    order_id: uuid.UUID
) -> OutwardOrderResponse:
    """
    Cancel an outward order. Prohibited if any active dispatches exist.
    """
    order = (await db.execute(
        select(OutwardOrder)
        .options(selectinload(OutwardOrder.lines))
        .where(OutwardOrder.id == order_id, OutwardOrder.organization_id == org_id)
        .with_for_update()
    )).scalar_one_or_none()

    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Outward order not found.")

    if order.status in {OutwardOrderStatus.CANCELLED, OutwardOrderStatus.COMPLETED}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Order is already in terminal status '{order.status.value}'."
        )

    # Check for active dispatches
    active_disp_query = select(OutwardDispatch.id).where(
        OutwardDispatch.order_id == order.id,
        OutwardDispatch.organization_id == org_id,
        OutwardDispatch.status.in_([
            DispatchStatus.DRAFT,
            DispatchStatus.PICKING,
            DispatchStatus.PICKED,
            DispatchStatus.DISPATCHED,
            DispatchStatus.PARTIALLY_RETURNED
        ])
    )
    if (await db.execute(active_disp_query)).scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot cancel order while active dispatches exist. Cancel active dispatches first."
        )

    order.status = OutwardOrderStatus.CANCELLED
    await db.commit()
    return await get_outward_order_detail(db, org_id, order.id)


async def get_outward_order_detail(
    db: AsyncSession,
    org_id: uuid.UUID,
    order_id: uuid.UUID,
    caller_role: UserRole = UserRole.STAFF,
    caller_customer_id: Optional[uuid.UUID] = None
) -> OutwardOrderResponse:
    """
    Get detailed outward order with lines and fulfillment progress.
    Enforces customer isolation (returns 404 if caller is CUSTOMER and does not own order).
    """
    query = (
        select(OutwardOrder)
        .options(selectinload(OutwardOrder.lines))
        .where(OutwardOrder.id == order_id, OutwardOrder.organization_id == org_id)
    )
    if caller_role == UserRole.CUSTOMER:
        query = query.where(OutwardOrder.customer_id == caller_customer_id)

    order = (await db.execute(query)).scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Outward order not found.")

    return OutwardOrderResponse.model_validate(order)


async def list_outward_orders(
    db: AsyncSession,
    org_id: uuid.UUID,
    status_filter: Optional[OutwardOrderStatus] = None,
    customer_id: Optional[uuid.UUID] = None,
    warehouse_id: Optional[uuid.UUID] = None,
    order_number: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
    caller_role: UserRole = UserRole.STAFF,
    caller_customer_id: Optional[uuid.UUID] = None
) -> Tuple[List[OutwardOrderResponse], int]:
    """
    List outward orders with filters and pagination. Scoped to organization and customer.
    """
    conditions = [OutwardOrder.organization_id == org_id]

    if caller_role == UserRole.CUSTOMER:
        conditions.append(OutwardOrder.customer_id == caller_customer_id)
    elif customer_id:
        conditions.append(OutwardOrder.customer_id == customer_id)

    if warehouse_id:
        conditions.append(OutwardOrder.warehouse_id == warehouse_id)
    if status_filter:
        conditions.append(OutwardOrder.status == status_filter)
    if order_number:
        conditions.append(OutwardOrder.order_number.ilike(f"%{order_number}%"))

    count_query = select(func.count()).select_from(OutwardOrder).where(*conditions)
    total = (await db.execute(count_query)).scalar_one()

    query = (
        select(OutwardOrder)
        .options(selectinload(OutwardOrder.lines))
        .where(*conditions)
        .order_by(OutwardOrder.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    orders = (await db.execute(query)).scalars().all()
    return [OutwardOrderResponse.model_validate(o) for o in orders], total


# ============================================================================
# Outward Dispatch Service Functions (with Deterministic Locks)
# ============================================================================

async def create_outward_dispatch(
    db: AsyncSession,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: OutwardDispatchCreate
) -> OutwardDispatchResponse:
    """
    Create an outward dispatch shipment, allocating stock from physical slots and batches.
    Strictly enforces:
    - 3-level deterministic ascending lock ordering
    - Recalculation of Available-to-Pick after acquiring row locks
    - Short-circuit rejection if unreserved stock is insufficient (409 Conflict)
    - Rejection of QUARANTINE, DAMAGED, and DEPLETED batches
    - FIFO auto-allocation or validated manual item allocations
    - PostgreSQL SQLSTATE 40P01 deadlock retry loop
    """
    for attempt in range(3):
        try:
            # 1. Lock outward order row
            order = (await db.execute(
                select(OutwardOrder)
                .options(selectinload(OutwardOrder.lines))
                .where(OutwardOrder.id == payload.order_id, OutwardOrder.organization_id == org_id)
                .with_for_update()
            )).scalar_one_or_none()

            if not order:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Outward order not found.")

            if order.status not in {OutwardOrderStatus.CONFIRMED, OutwardOrderStatus.PARTIALLY_DISPATCHED}:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Dispatches can only be created for CONFIRMED or PARTIALLY_DISPATCHED orders (current: {order.status.value})."
                )

            # Build candidate allocation plan: list of (order_line, batch_id, slot_id, quantity)
            plan: List[Tuple[OutwardOrderLine, uuid.UUID, uuid.UUID, Decimal]] = []

            if not payload.auto_allocate_fifo:
                if not payload.manual_items:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="manual_items must be provided when auto_allocate_fifo is False."
                    )
                line_map = {line.id: line for line in order.lines}
                for item_in in payload.manual_items:
                    line = line_map.get(item_in.order_line_id)
                    if not line:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"Order line {item_in.order_line_id} does not belong to order."
                        )
                    plan.append((line, item_in.batch_id, item_in.storage_slot_id, item_in.allocated_quantity))
            else:
                # FIFO auto-allocation across order lines
                for line in order.lines:
                    rem_needed = line.requested_quantity - (line.dispatched_quantity + line.allocated_quantity)
                    if rem_needed <= Decimal("0.00"):
                        continue

                    # Query candidate active batches belonging to customer with matching commodity/variety
                    batch_conditions = [
                        InventoryBatch.organization_id == org_id,
                        InventoryBatch.customer_id == order.customer_id,
                        InventoryBatch.commodity == line.commodity,
                        InventoryBatch.variety == line.variety,
                        InventoryBatch.status == BatchStatus.ACTIVE,
                        InventoryBatch.unit == payload.unit,
                        InventoryBatch.current_quantity > Decimal("0.00"),
                    ]
                    if line.grade:
                        batch_conditions.append(InventoryBatch.grade == line.grade)
                    if line.batch_id:
                        batch_conditions.append(InventoryBatch.id == line.batch_id)

                    candidate_batches = (await db.execute(
                        select(InventoryBatch)
                        .where(*batch_conditions)
                        .order_by(InventoryBatch.received_date.asc(), InventoryBatch.created_at.asc())
                    )).scalars().all()

                    for b in candidate_batches:
                        if rem_needed <= Decimal("0.00"):
                            break
                        # Find slots holding this batch in warehouse
                        locs_query = (
                            select(BatchLocation.storage_slot_id, BatchLocation.current_quantity)
                            .join(StorageSlot, StorageSlot.id == BatchLocation.storage_slot_id)
                            .join(Floor, Floor.id == StorageSlot.floor_id)
                            .join(Chamber, Chamber.id == Floor.chamber_id)
                            .where(
                                BatchLocation.organization_id == org_id,
                                BatchLocation.batch_id == b.id,
                                BatchLocation.current_quantity > Decimal("0.00"),
                                Chamber.warehouse_id == order.warehouse_id
                            )
                        )
                        loc_rows = (await db.execute(locs_query)).all()
                        for slot_id, loc_qty in loc_rows:
                            if rem_needed <= Decimal("0.00"):
                                break
                            # Temporary provisional qty to lock
                            take = min(rem_needed, loc_qty)
                            plan.append((line, b.id, slot_id, take))
                            rem_needed -= take

            if not plan:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="No available stock could be allocated for this order. Check physical inventory and active reservations."
                )

            # Extract distinct IDs for deterministic 3-level locking
            target_slot_ids = sorted(list({p[2] for p in plan}))
            target_loc_pairs = sorted(list({(p[2], p[1]) for p in plan}), key=lambda x: (x[0], x[1]))
            target_batch_ids = sorted(list({p[1] for p in plan}))

            # Level 1 Lock: StorageSlot (ordered by ID ASC)
            slots_map = await lock_storage_slots_deterministic(db, org_id, target_slot_ids)

            # Level 2 Lock: BatchLocation (ordered by ID ASC)
            locs_map = await lock_batch_locations_deterministic(db, org_id, target_loc_pairs)

            # Level 3 Lock: InventoryBatch (ordered by ID ASC)
            batches_map = await lock_inventory_batches_deterministic(db, org_id, target_batch_ids)

            # Validate destination warehouse ownership for all slots
            for slot_id, slot in slots_map.items():
                slot_wh_query = (
                    select(Chamber.warehouse_id)
                    .join(Floor, Floor.chamber_id == Chamber.id)
                    .where(Floor.id == slot.floor_id)
                )
                slot_wh_id = (await db.execute(slot_wh_query)).scalar_one_or_none()
                if slot_wh_id != order.warehouse_id:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Storage slot '{slot.code}' does not belong to dispatch warehouse."
                    )
                if slot.status in {SlotStatus.INACTIVE, SlotStatus.MAINTENANCE}:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Storage slot '{slot.code}' is in {slot.status.value} status and cannot dispatch stock."
                    )

            # Recalculate Available-to-Pick under row locks and validate
            dispatch_number = await generate_document_number(db, org_id, "OUTWARD_DISPATCH", "DSP")
            dispatch = OutwardDispatch(
                organization_id=org_id,
                dispatch_number=dispatch_number,
                order_id=order.id,
                customer_id=order.customer_id,
                warehouse_id=order.warehouse_id,
                status=DispatchStatus.DRAFT,
                unit=payload.unit,
                vehicle_number=payload.vehicle_number,
                driver_name=payload.driver_name,
                driver_phone=payload.driver_phone,
                transporter_name=payload.transporter_name,
                remarks=payload.remarks,
                created_by_user_id=user_id
            )
            db.add(dispatch)
            await db.flush()

            dispatch_item_responses = []
            slot_reserved_tracker: Dict[Tuple[uuid.UUID, uuid.UUID], Decimal] = {}

            for line, batch_id, slot_id, alloc_qty in plan:
                batch = batches_map[batch_id]
                slot = slots_map[slot_id]

                # Check unit compatibility
                if batch.unit != payload.unit or line.unit != payload.unit:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Capacity unit mismatch: batch is {batch.unit.value}, order line is {line.unit.value}, dispatch is {payload.unit.value}."
                    )

                # Check batch status
                if batch.status != BatchStatus.ACTIVE:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"Cannot allocate from batch '{batch.batch_number}' in {batch.status.value} status."
                    )

                # Recalculate AvailableToPick under lock
                phys_stock, active_res, avail_pick = await calculate_available_to_pick(
                    db, org_id, batch.id, slot.id, exclude_dispatch_id=dispatch.id
                )
                prior_allocated_in_txn = slot_reserved_tracker.get((slot.id, batch.id), Decimal("0.00"))
                effective_avail = avail_pick - prior_allocated_in_txn

                if alloc_qty > effective_avail:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=(
                            f"Insufficient available-to-pick stock in slot '{slot.code}' for batch '{batch.batch_number}'. "
                            f"Requested: {alloc_qty} {batch.unit.value}, Available to pick: {effective_avail} {batch.unit.value} "
                            f"(Physical: {phys_stock}, Active Reservations: {active_res + prior_allocated_in_txn})."
                        )
                    )

                slot_reserved_tracker[(slot.id, batch.id)] = prior_allocated_in_txn + alloc_qty

                # Validate line unallocated demand
                rem_unallocated = line.requested_quantity - (line.dispatched_quantity + line.allocated_quantity)
                if alloc_qty > rem_unallocated:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Allocation ({alloc_qty}) exceeds unallocated remaining demand ({rem_unallocated}) for line {line.commodity}."
                    )

                line.allocated_quantity += alloc_qty

                disp_item = OutwardDispatchItem(
                    organization_id=org_id,
                    dispatch_id=dispatch.id,
                    order_line_id=line.id,
                    batch_id=batch.id,
                    storage_slot_id=slot.id,
                    allocated_quantity=alloc_qty,
                    picked_quantity=Decimal("0.00"),
                    dispatched_quantity=Decimal("0.00"),
                    returned_quantity=Decimal("0.00"),
                    unit=payload.unit
                )
                db.add(disp_item)
                await db.flush()

                item_resp = OutwardDispatchItemResponse.model_validate(disp_item)
                item_resp.batch_number = batch.batch_number
                item_resp.commodity = batch.commodity
                item_resp.variety = batch.variety
                item_resp.storage_slot_code = slot.code
                item_resp.remaining_returnable = Decimal("0.00")
                dispatch_item_responses.append(item_resp)

            await db.commit()
            return await get_outward_dispatch_detail(db, org_id, dispatch.id)

        except Exception as exc:
            await db.rollback()
            if is_deadlock_error(exc) and attempt < 2:
                backoff = (0.05 * (2 ** attempt)) + random.uniform(0.005, 0.025)
                await asyncio.sleep(backoff)
                continue
            raise


async def generate_pick_sheet(
    db: AsyncSession,
    org_id: uuid.UUID,
    dispatch_id: uuid.UUID
) -> PickSheetResponse:
    """
    Retrieve structured pick instructions ordered by chamber, floor, and storage slot.
    Transitions dispatch status from DRAFT to PICKING if in DRAFT.
    """
    dispatch = (await db.execute(
        select(OutwardDispatch)
        .options(
            selectinload(OutwardDispatch.order),
            selectinload(OutwardDispatch.customer),
            selectinload(OutwardDispatch.warehouse),
            selectinload(OutwardDispatch.items)
        )
        .where(OutwardDispatch.id == dispatch_id, OutwardDispatch.organization_id == org_id)
        .with_for_update()
    )).scalar_one_or_none()

    if not dispatch:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Outward dispatch not found.")

    if dispatch.status == DispatchStatus.DRAFT:
        dispatch.status = DispatchStatus.PICKING
        await db.commit()
        await db.refresh(dispatch)

    # Build tasks with location hierarchy details
    tasks = []
    for item in dispatch.items:
        slot_info = (await db.execute(
            select(
                StorageSlot.code,
                Floor.id,
                Floor.floor_number,
                Chamber.id,
                Chamber.name
            )
            .join(Floor, Floor.id == StorageSlot.floor_id)
            .join(Chamber, Chamber.id == Floor.chamber_id)
            .where(StorageSlot.id == item.storage_slot_id, StorageSlot.organization_id == org_id)
        )).first()

        batch_info = (await db.execute(
            select(
                InventoryBatch.batch_number,
                InventoryBatch.commodity,
                InventoryBatch.variety,
                InventoryBatch.grade
            )
            .where(InventoryBatch.id == item.batch_id, InventoryBatch.organization_id == org_id)
        )).first()

        slot_code = slot_info[0] if slot_info else "UNKNOWN"
        floor_id = slot_info[1] if slot_info else None
        floor_num = slot_info[2] if slot_info else None
        chamber_id = slot_info[3] if slot_info else None
        chamber_name = slot_info[4] if slot_info else "UNKNOWN"

        batch_num = batch_info[0] if batch_info else "UNKNOWN"
        comm = batch_info[1] if batch_info else "UNKNOWN"
        var = batch_info[2] if batch_info else "UNKNOWN"
        grade = batch_info[3] if batch_info else None

        tasks.append(PickSheetTaskResponse(
            item_id=item.id,
            order_line_id=item.order_line_id,
            chamber_id=chamber_id,
            chamber_name=chamber_name,
            floor_id=floor_id,
            floor_number=floor_num,
            storage_slot_id=item.storage_slot_id,
            storage_slot_code=slot_code,
            batch_id=item.batch_id,
            batch_number=batch_num,
            commodity=comm,
            variety=var,
            grade=grade,
            allocated_quantity=item.allocated_quantity,
            unit=item.unit
        ))

    # Sort tasks hierarchically for picker efficiency: chamber_name, floor_number, slot_code
    tasks.sort(key=lambda t: (t.chamber_name or "", t.floor_number or 0, t.storage_slot_code))

    return PickSheetResponse(
        dispatch_id=dispatch.id,
        dispatch_number=dispatch.dispatch_number,
        order_number=dispatch.order.order_number,
        warehouse_id=dispatch.warehouse_id,
        warehouse_name=dispatch.warehouse.name,
        customer_id=dispatch.customer_id,
        customer_name=dispatch.customer.name,
        status=dispatch.status,
        unit=dispatch.unit,
        tasks=tasks
    )


async def confirm_pick(
    db: AsyncSession,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    dispatch_id: uuid.UUID,
    payload: ConfirmPickRequest
) -> OutwardDispatchResponse:
    """
    Confirm actual picked tallies and release any short-picked reservations.
    Strict Invariant:
    Allocated 100, picked 85 -> exactly 85 remains reserved, 15 unpicked bags immediately released
    to AvailableToPick and to order line's unallocated remaining demand.
    """
    for attempt in range(3):
        try:
            dispatch = (await db.execute(
                select(OutwardDispatch)
                .options(selectinload(OutwardDispatch.items))
                .where(OutwardDispatch.id == dispatch_id, OutwardDispatch.organization_id == org_id)
                .with_for_update()
            )).scalar_one_or_none()

            if not dispatch:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Outward dispatch not found.")

            if dispatch.status not in {DispatchStatus.DRAFT, DispatchStatus.PICKING, DispatchStatus.PICKED}:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Cannot confirm pick for dispatch in status '{dispatch.status.value}'."
                )

            item_map = {item.id: item for item in dispatch.items}
            submitted_item_ids = {i.item_id for i in payload.items}
            if not submitted_item_ids.issubset(item_map.keys()):
                unknown = submitted_item_ids - set(item_map.keys())
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Unknown dispatch item ID(s): {[str(u) for u in unknown]}"
                )

            # Gather target entities for deterministic locking
            target_items = [item_map[i.item_id] for i in payload.items]
            target_slot_ids = sorted(list({i.storage_slot_id for i in target_items}))
            target_loc_pairs = sorted(list({(i.storage_slot_id, i.batch_id) for i in target_items}), key=lambda x: (x[0], x[1]))
            target_batch_ids = sorted(list({i.batch_id for i in target_items}))
            target_order_line_ids = sorted(list({i.order_line_id for i in target_items}))

            # Lock order lines in ascending order
            order_lines = (await db.execute(
                select(OutwardOrderLine)
                .where(OutwardOrderLine.id.in_(target_order_line_ids), OutwardOrderLine.organization_id == org_id)
                .order_by(OutwardOrderLine.id.asc())
                .with_for_update()
            )).scalars().all()
            lines_map = {l.id: l for l in order_lines}

            # 3-level lock hierarchy
            slots_map = await lock_storage_slots_deterministic(db, org_id, target_slot_ids)
            locs_map = await lock_batch_locations_deterministic(db, org_id, target_loc_pairs)
            batches_map = await lock_inventory_batches_deterministic(db, org_id, target_batch_ids)

            # Process pick confirmation
            for pick_in in payload.items:
                item = item_map[pick_in.item_id]
                line = lines_map[item.order_line_id]

                if pick_in.picked_quantity < Decimal("0.00"):
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Picked quantity cannot be negative."
                    )
                if pick_in.picked_quantity > item.allocated_quantity:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Over-picking rejected: picked ({pick_in.picked_quantity}) exceeds allocated ({item.allocated_quantity})."
                    )

                old_picked = item.picked_quantity
                item.picked_quantity = pick_in.picked_quantity

                # Adjust order line active allocation:
                # If moving from DRAFT/PICKING to PICKED: allocation decreases by (allocated - picked)
                if dispatch.status in {DispatchStatus.DRAFT, DispatchStatus.PICKING}:
                    short_fall = item.allocated_quantity - pick_in.picked_quantity
                    line.allocated_quantity -= short_fall
                elif dispatch.status == DispatchStatus.PICKED:
                    # Difference between old and new picked
                    diff = pick_in.picked_quantity - old_picked
                    line.allocated_quantity += diff

            dispatch.status = DispatchStatus.PICKED
            await db.commit()
            await db.refresh(dispatch)

            # Reload dispatch with relations for clean response
            return await get_outward_dispatch_detail(db, org_id, dispatch.id)

        except Exception as exc:
            await db.rollback()
            if is_deadlock_error(exc) and attempt < 2:
                backoff = (0.05 * (2 ** attempt)) + random.uniform(0.005, 0.025)
                await asyncio.sleep(backoff)
                continue
            raise


async def update_dispatch_logistics(
    db: AsyncSession,
    org_id: uuid.UUID,
    dispatch_id: uuid.UUID,
    payload: DispatchLogisticsUpdate
) -> OutwardDispatchResponse:
    """
    Update vehicle registration, driver details, and dock weighbridge scale weights.
    """
    dispatch = (await db.execute(
        select(OutwardDispatch)
        .where(OutwardDispatch.id == dispatch_id, OutwardDispatch.organization_id == org_id)
        .with_for_update()
    )).scalar_one_or_none()

    if not dispatch:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Outward dispatch not found.")

    if dispatch.status not in {DispatchStatus.DRAFT, DispatchStatus.PICKING, DispatchStatus.PICKED}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot update logistics for dispatch in status '{dispatch.status.value}'."
        )

    dispatch.vehicle_number = payload.vehicle_number
    dispatch.driver_name = payload.driver_name
    dispatch.driver_phone = payload.driver_phone
    dispatch.transporter_name = payload.transporter_name
    dispatch.weighbridge_slip_number = payload.weighbridge_slip_number
    dispatch.gross_weight = payload.gross_weight
    dispatch.tare_weight = payload.tare_weight
    if payload.gross_weight is not None and payload.tare_weight is not None:
        dispatch.net_weight = payload.gross_weight - payload.tare_weight
    dispatch.weight_unit = payload.weight_unit
    if payload.remarks:
        dispatch.remarks = payload.remarks

    await db.commit()
    await db.refresh(dispatch)
    return await get_outward_dispatch_detail(db, org_id, dispatch.id)


async def authorize_dispatch(
    db: AsyncSession,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    dispatch_id: uuid.UUID
) -> OutwardDispatchResponse:
    """
    Authorize outward dispatch:
    - Decrements physical stock from BatchLocation and InventoryBatch
    - Asserts authoritative batch balance invariant
    - Appends immutable OUTWARD StockMovement entries
    - Issues GatePass in ISSUED status
    - Updates order fulfillment progress (PARTIALLY_DISPATCHED or COMPLETED)
    - Zero duplicate dispatch execution guarantee
    """
    for attempt in range(3):
        try:
            dispatch = (await db.execute(
                select(OutwardDispatch)
                .options(selectinload(OutwardDispatch.items))
                .where(OutwardDispatch.id == dispatch_id, OutwardDispatch.organization_id == org_id)
                .with_for_update()
            )).scalar_one_or_none()

            if not dispatch:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Outward dispatch not found.")

            if dispatch.status == DispatchStatus.DISPATCHED:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Dispatch has already been authorized and dispatched."
                )

            if dispatch.status != DispatchStatus.PICKED:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Dispatch must be in 'PICKED' status to authorize (current: {dispatch.status.value})."
                )

            # Validate mandatory logistics
            if not dispatch.vehicle_number or not dispatch.driver_name:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Vehicle number and driver name are required before authorizing dispatch."
                )

            if dispatch.gross_weight is not None and dispatch.tare_weight is not None:
                if dispatch.gross_weight < dispatch.tare_weight:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Gross weight must be greater than or equal to tare weight."
                    )

            # Lock parent order and lines
            order = (await db.execute(
                select(OutwardOrder)
                .where(OutwardOrder.id == dispatch.order_id, OutwardOrder.organization_id == org_id)
                .with_for_update()
            )).scalar_one()

            line_ids = sorted(list({item.order_line_id for item in dispatch.items}))
            order_lines = (await db.execute(
                select(OutwardOrderLine)
                .where(OutwardOrderLine.id.in_(line_ids), OutwardOrderLine.organization_id == org_id)
                .order_by(OutwardOrderLine.id.asc())
                .with_for_update()
            )).scalars().all()
            lines_map = {l.id: l for l in order_lines}

            # 3-level lock hierarchy
            target_slot_ids = sorted(list({item.storage_slot_id for item in dispatch.items}))
            target_loc_pairs = sorted(list({(item.storage_slot_id, item.batch_id) for item in dispatch.items}), key=lambda x: (x[0], x[1]))
            target_batch_ids = sorted(list({item.batch_id for item in dispatch.items}))

            slots_map = await lock_storage_slots_deterministic(db, org_id, target_slot_ids)
            locs_map = await lock_batch_locations_deterministic(db, org_id, target_loc_pairs)
            batches_map = await lock_inventory_batches_deterministic(db, org_id, target_batch_ids)

            total_dispatched_units = Decimal("0.00")

            for item in dispatch.items:
                picked_qty = item.picked_quantity
                if picked_qty <= Decimal("0.00"):
                    item.dispatched_quantity = Decimal("0.00")
                    continue

                batch = batches_map[item.batch_id]
                slot = slots_map[item.storage_slot_id]
                loc = locs_map.get((item.storage_slot_id, item.batch_id))
                line = lines_map[item.order_line_id]

                # Re-verify batch is ACTIVE
                if batch.status != BatchStatus.ACTIVE:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"Batch '{batch.batch_number}' is in {batch.status.value} status and cannot be dispatched."
                    )

                # Re-verify physical stock
                if not loc or loc.current_quantity < picked_qty:
                    avail = loc.current_quantity if loc else Decimal("0.00")
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"Insufficient physical stock in slot '{slot.code}' for batch '{batch.batch_number}'. Physical: {avail}, Requested dispatch: {picked_qty}."
                    )

                # Mutate physical inventory
                loc.current_quantity -= picked_qty
                batch.current_quantity -= picked_qty
                item.dispatched_quantity = picked_qty
                total_dispatched_units += picked_qty

                # Assert authoritative balance invariant
                await assert_batch_balance_invariant(db, org_id, batch.id)

                # If batch depleted, auto-transition to DEPLETED
                if batch.current_quantity == Decimal("0.00"):
                    batch.status = BatchStatus.DEPLETED
                    status_log = InventoryBatchStatusLog(
                        organization_id=org_id,
                        batch_id=batch.id,
                        from_status=BatchStatus.ACTIVE.value,
                        to_status=BatchStatus.DEPLETED.value,
                        reason="Automated transition: produce lot fully dispatched (current physical balance reached zero).",
                        changed_by_user_id=user_id
                    )
                    db.add(status_log)

                # Append immutable StockMovement (OUTWARD)
                movement = StockMovement(
                    organization_id=org_id,
                    batch_id=batch.id,
                    movement_type=StockMovementType.OUTWARD,
                    quantity=picked_qty,
                    unit=batch.unit,
                    source_slot_id=slot.id,
                    destination_slot_id=None,
                    reference_type="OUTWARD_DISPATCH",
                    reference_id=dispatch.id,
                    performed_by_user_id=user_id,
                    remarks=f"Outward dispatch {dispatch.dispatch_number} (Order: {order.order_number})"
                )
                db.add(movement)

                # Update order line fulfillment
                line.allocated_quantity -= picked_qty
                line.dispatched_quantity += picked_qty

            # Re-evaluate parent order status
            all_lines_query = select(OutwardOrderLine).where(
                OutwardOrderLine.order_id == order.id,
                OutwardOrderLine.organization_id == org_id
            )
            all_lines = (await db.execute(all_lines_query)).scalars().all()
            total_req = sum(l.requested_quantity for l in all_lines)
            total_disp = sum(l.dispatched_quantity for l in all_lines)

            if total_disp >= total_req:
                order.status = OutwardOrderStatus.COMPLETED
            elif total_disp > Decimal("0.00"):
                order.status = OutwardOrderStatus.PARTIALLY_DISPATCHED

            # Issue GatePass
            gate_pass_num = await generate_document_number(db, org_id, "GATE_PASS", "GP")
            gate_pass = GatePass(
                organization_id=org_id,
                gate_pass_number=gate_pass_num,
                dispatch_id=dispatch.id,
                warehouse_id=dispatch.warehouse_id,
                vehicle_number=dispatch.vehicle_number,
                driver_name=dispatch.driver_name,
                driver_phone=dispatch.driver_phone,
                total_quantity=total_dispatched_units,
                unit=dispatch.unit,
                net_weight=dispatch.net_weight,
                status=GatePassStatus.ISSUED,
                issued_by_user_id=user_id
            )
            db.add(gate_pass)

            # Finalize dispatch status
            dispatch.status = DispatchStatus.DISPATCHED
            dispatch.dispatched_at = datetime.now(timezone.utc)
            dispatch.dispatched_by_user_id = user_id

            # Transactional commercial event ingestion (OUTWARD_HANDLING, WEIGHBRIDGE_OUTWARD)
            await billing_event_service.record_dispatch_authorized_events(db, dispatch, user_id)

            await db.commit()
            await db.refresh(dispatch)

            return await get_outward_dispatch_detail(db, org_id, dispatch.id)

        except Exception as exc:
            await db.rollback()
            if is_deadlock_error(exc) and attempt < 2:
                backoff = (0.05 * (2 ** attempt)) + random.uniform(0.005, 0.025)
                await asyncio.sleep(backoff)
                continue
            raise


async def cancel_outward_dispatch(
    db: AsyncSession,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    dispatch_id: uuid.UUID
) -> OutwardDispatchResponse:
    """
    Cancel a dispatch prior to authorization, releasing active reservations.
    Zero physical inventory change and zero stock movements.
    """
    for attempt in range(3):
        try:
            dispatch = (await db.execute(
                select(OutwardDispatch)
                .options(selectinload(OutwardDispatch.items))
                .where(OutwardDispatch.id == dispatch_id, OutwardDispatch.organization_id == org_id)
                .with_for_update()
            )).scalar_one_or_none()

            if not dispatch:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Outward dispatch not found.")

            if dispatch.status in {DispatchStatus.DISPATCHED, DispatchStatus.RETURNED_TO_STOCK, DispatchStatus.PARTIALLY_RETURNED}:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Authorized dispatch cannot be cancelled. Use return-to-stock."
                )

            if dispatch.status == DispatchStatus.CANCELLED:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Dispatch is already cancelled.")

            # Lock order lines in ascending order
            line_ids = sorted(list({item.order_line_id for item in dispatch.items}))
            order_lines = (await db.execute(
                select(OutwardOrderLine)
                .where(OutwardOrderLine.id.in_(line_ids), OutwardOrderLine.organization_id == org_id)
                .order_by(OutwardOrderLine.id.asc())
                .with_for_update()
            )).scalars().all()
            lines_map = {l.id: l for l in order_lines}

            # Drop reservations
            for item in dispatch.items:
                line = lines_map[item.order_line_id]
                cur_alloc = item.picked_quantity if dispatch.status == DispatchStatus.PICKED else item.allocated_quantity
                line.allocated_quantity -= cur_alloc

            dispatch.status = DispatchStatus.CANCELLED
            await db.commit()
            await db.refresh(dispatch)

            return await get_outward_dispatch_detail(db, org_id, dispatch.id)

        except Exception as exc:
            await db.rollback()
            if is_deadlock_error(exc) and attempt < 2:
                backoff = (0.05 * (2 ** attempt)) + random.uniform(0.005, 0.025)
                await asyncio.sleep(backoff)
                continue
            raise


# ============================================================================
# Return to Stock Service Functions (with Quality & Lineage Rules)
# ============================================================================

async def return_to_stock(
    db: AsyncSession,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    dispatch_id: uuid.UUID,
    payload: DispatchReturnCreate
) -> OutwardDispatchResponse:
    """
    Process an item-level partial or full pre-departure return-to-stock:
    - Enforces destination slot belongs to dispatch warehouse
    - Enforces unit matching and remaining returnable limits per item
    - Preserves produce quality condition:
      - GOOD: restores original batch; reactivates if depleted to ACTIVE
      - QUARANTINE / DAMAGED: creates child sub-batch with parent_batch_id lineage; excluded from Available-to-Pick
    - Appends compensating INWARD StockMovement referencing return record and actual receiving batch
    - Updates GatePass quantity or marks CANCELLED_AT_GATE
    - Re-evaluates order line fulfillment progress
    """
    for attempt in range(3):
        try:
            dispatch = (await db.execute(
                select(OutwardDispatch)
                .options(selectinload(OutwardDispatch.items))
                .where(OutwardDispatch.id == dispatch_id, OutwardDispatch.organization_id == org_id)
                .with_for_update()
            )).scalar_one_or_none()

            if not dispatch:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Outward dispatch not found.")

            # Lock GatePass adhering to lock hierarchy: OutwardDispatch -> GatePass
            gate_pass = (await db.execute(
                select(GatePass)
                .where(GatePass.dispatch_id == dispatch.id, GatePass.organization_id == org_id)
                .with_for_update()
            )).scalar_one_or_none()

            if not gate_pass:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Gate pass not found for dispatch.")

            if gate_pass.status == GatePassStatus.DEPARTED:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Vehicle has already departed the facility. Post-departure customer returns must be processed via formal inward return receipt."
                )

            if gate_pass.status == GatePassStatus.CANCELLED_AT_GATE:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Cannot process return on a cancelled gate pass.",
                )

            if dispatch.status not in {DispatchStatus.DISPATCHED, DispatchStatus.PARTIALLY_RETURNED}:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Return-to-stock can only be processed for DISPATCHED shipments (current: {dispatch.status.value})."
                )

            # Lock parent OutwardOrder BEFORE any order lines or inventory resources!
            # Preserves lock hierarchy: OutwardDispatch -> GatePass -> OutwardOrder -> OutwardOrderLine -> StorageSlot -> BatchLocation -> InventoryBatch
            parent_order = (await db.execute(
                select(OutwardOrder)
                .options(selectinload(OutwardOrder.lines))
                .where(OutwardOrder.id == dispatch.order_id, OutwardOrder.organization_id == org_id)
                .with_for_update()
            )).scalar_one_or_none()

            if not parent_order:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parent outward order not found.")

            item_map = {item.id: item for item in dispatch.items}
            submitted_item_ids = {r.dispatch_item_id for r in payload.items}
            if not submitted_item_ids.issubset(item_map.keys()):
                unknown = submitted_item_ids - set(item_map.keys())
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Unknown dispatch item ID(s): {[str(u) for u in unknown]}"
                )

            # Validate returnable limits and destination slots
            dest_slot_ids = []
            for ret_in in payload.items:
                item = item_map[ret_in.dispatch_item_id]
                rem_returnable = item.dispatched_quantity - item.returned_quantity
                if ret_in.returned_quantity <= Decimal("0.00"):
                    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Returned quantity must be greater than zero.")
                if ret_in.returned_quantity > rem_returnable:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=(
                            f"Cumulative over-return rejected for item {item.id}. "
                            f"Requested return: {ret_in.returned_quantity}, Remaining returnable: {rem_returnable}."
                        )
                    )
                target_slot_id = ret_in.destination_slot_id or item.storage_slot_id
                dest_slot_ids.append(target_slot_id)

            # Lock order lines in ascending order
            order_line_ids = sorted(list({item_map[r.dispatch_item_id].order_line_id for r in payload.items}))
            order_lines = (await db.execute(
                select(OutwardOrderLine)
                .where(OutwardOrderLine.id.in_(order_line_ids), OutwardOrderLine.organization_id == org_id)
                .order_by(OutwardOrderLine.id.asc())
                .with_for_update()
            )).scalars().all()
            lines_map = {l.id: l for l in order_lines}

            # 3-level lock hierarchy for returns
            distinct_dest_slots = sorted(list(set(dest_slot_ids)))
            target_batch_ids = sorted(list({item_map[r.dispatch_item_id].batch_id for r in payload.items}))
            target_loc_pairs = sorted(
                list({(ret_in.destination_slot_id or item_map[ret_in.dispatch_item_id].storage_slot_id, item_map[ret_in.dispatch_item_id].batch_id) for ret_in in payload.items}),
                key=lambda x: (x[0], x[1])
            )

            slots_map = await lock_storage_slots_deterministic(db, org_id, distinct_dest_slots)
            locs_map = await lock_batch_locations_deterministic(db, org_id, target_loc_pairs)
            batches_map = await lock_inventory_batches_deterministic(db, org_id, target_batch_ids)

            # Verify all destination slots belong to dispatch warehouse
            for slot_id, slot in slots_map.items():
                slot_wh_query = (
                    select(Chamber.warehouse_id)
                    .join(Floor, Floor.chamber_id == Chamber.id)
                    .where(Floor.id == slot.floor_id)
                )
                slot_wh_id = (await db.execute(slot_wh_query)).scalar_one_or_none()
                if slot_wh_id != dispatch.warehouse_id:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Destination slot '{slot.code}' does not belong to dispatch warehouse."
                    )
                if slot.status in {SlotStatus.INACTIVE, SlotStatus.MAINTENANCE}:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Destination slot '{slot.code}' is in {slot.status.value} status and cannot receive returned stock."
                    )

            # Process returns
            total_returned_qty_this_call = Decimal("0.00")

            for ret_in in payload.items:
                item = item_map[ret_in.dispatch_item_id]
                orig_batch = batches_map[item.batch_id]
                target_slot_id = ret_in.destination_slot_id or item.storage_slot_id
                dest_slot = slots_map[target_slot_id]
                line = lines_map[item.order_line_id]
                ret_qty = ret_in.returned_quantity

                # Capacity validation (unclamped)
                _, _, avail_cap, is_over, _, _ = await calculate_slot_capacity_accounting(
                    db, org_id, dest_slot.id, dest_slot.capacity
                )
                if is_over or ret_qty > avail_cap:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"Destination slot '{dest_slot.code}' lacks available capacity for returned produce (Available: {avail_cap}, Requested: {ret_qty})."
                    )

                return_num = await generate_document_number(db, org_id, "DISPATCH_RETURN", "RET")
                receiving_batch_id: uuid.UUID

                if ret_in.condition == ReturnCondition.GOOD:
                    receiving_batch_id = orig_batch.id
                    # Reactivate depleted batch if needed
                    if orig_batch.status == BatchStatus.DEPLETED:
                        orig_batch.status = BatchStatus.ACTIVE
                        db.add(InventoryBatchStatusLog(
                            organization_id=org_id,
                            batch_id=orig_batch.id,
                            from_status=BatchStatus.DEPLETED.value,
                            to_status=BatchStatus.ACTIVE.value,
                            reason=f"Produce lot reactivated to ACTIVE from return {return_num}: {payload.reason}",
                            changed_by_user_id=user_id
                        ))

                    # Restore physical stock on original batch
                    orig_batch.current_quantity += ret_qty
                    loc = locs_map.get((dest_slot.id, orig_batch.id))
                    if loc:
                        loc.current_quantity += ret_qty
                    else:
                        loc = BatchLocation(
                            organization_id=org_id,
                            batch_id=orig_batch.id,
                            storage_slot_id=dest_slot.id,
                            current_quantity=ret_qty,
                            unit=orig_batch.unit
                        )
                        db.add(loc)
                    await db.flush()
                    await assert_batch_balance_invariant(db, org_id, orig_batch.id)

                else:
                    # QUARANTINE or DAMAGED condition
                    target_status = BatchStatus.QUARANTINE if ret_in.condition == ReturnCondition.QUARANTINE else BatchStatus.DAMAGED

                    if orig_batch.current_quantity > Decimal("0.00"):
                        # Original batch active stock must remain uncontaminated: create child sub-batch
                        sub_count_query = select(func.count()).where(
                            InventoryBatch.organization_id == org_id,
                            InventoryBatch.parent_batch_id == orig_batch.id
                        )
                        sub_idx = (await db.execute(sub_count_query)).scalar_one() + 1
                        suffix = "Q" if ret_in.condition == ReturnCondition.QUARANTINE else "D"
                        sub_batch_num = f"{orig_batch.batch_number}-{suffix}{sub_idx:03d}"

                        sub_batch = InventoryBatch(
                            organization_id=org_id,
                            customer_id=orig_batch.customer_id,
                            parent_batch_id=orig_batch.id,
                            batch_number=sub_batch_num,
                            commodity=orig_batch.commodity,
                            variety=orig_batch.variety,
                            grade=orig_batch.grade,
                            original_quantity=ret_qty,
                            current_quantity=ret_qty,
                            unit=orig_batch.unit,
                            received_date=orig_batch.received_date,
                            status=target_status
                        )
                        db.add(sub_batch)
                        await db.flush()
                        receiving_batch_id = sub_batch.id

                        # Add location for sub-batch in destination slot
                        sub_loc = BatchLocation(
                            organization_id=org_id,
                            batch_id=sub_batch.id,
                            storage_slot_id=dest_slot.id,
                            current_quantity=ret_qty,
                            unit=orig_batch.unit
                        )
                        db.add(sub_loc)
                        await db.flush()
                        await assert_batch_balance_invariant(db, org_id, sub_batch.id)

                        db.add(InventoryBatchStatusLog(
                            organization_id=org_id,
                            batch_id=sub_batch.id,
                            from_status="NONE",
                            to_status=target_status.value,
                            reason=f"Return sub-batch created in {target_status.value} status: {payload.reason}",
                            changed_by_user_id=user_id
                        ))
                    else:
                        # Depleted original batch: reactivate directly to QUARANTINE/DAMAGED
                        orig_batch.status = target_status
                        orig_batch.current_quantity += ret_qty
                        receiving_batch_id = orig_batch.id

                        loc = locs_map.get((dest_slot.id, orig_batch.id))
                        if loc:
                            loc.current_quantity += ret_qty
                        else:
                            loc = BatchLocation(
                                organization_id=org_id,
                                batch_id=orig_batch.id,
                                storage_slot_id=dest_slot.id,
                                current_quantity=ret_qty,
                                unit=orig_batch.unit
                            )
                            db.add(loc)
                        await db.flush()
                        await assert_batch_balance_invariant(db, org_id, orig_batch.id)

                        db.add(InventoryBatchStatusLog(
                            organization_id=org_id,
                            batch_id=orig_batch.id,
                            from_status=BatchStatus.DEPLETED.value,
                            to_status=target_status.value,
                            reason=f"Depleted produce lot reactivated directly to {target_status.value} from return {return_num}: {payload.reason}",
                            changed_by_user_id=user_id
                        ))

                # Update dispatch item returned quantity
                item.returned_quantity += ret_qty
                total_returned_qty_this_call += ret_qty

                # Create audit return record
                ret_record = OutwardDispatchReturn(
                    organization_id=org_id,
                    return_number=return_num,
                    dispatch_id=dispatch.id,
                    dispatch_item_id=item.id,
                    original_batch_id=orig_batch.id,
                    receiving_batch_id=receiving_batch_id,
                    destination_slot_id=dest_slot.id,
                    returned_quantity=ret_qty,
                    unit=item.unit,
                    condition=ret_in.condition,
                    reason=payload.reason,
                    returned_by_user_id=user_id
                )
                db.add(ret_record)
                await db.flush()

                # Transactional commercial event ingestion (HANDLING_REVERSAL, RESTOCKING_FEE)
                await billing_event_service.record_dispatch_return_events(
                    db=db,
                    dispatch_return=ret_record,
                    customer_id=dispatch.customer_id,
                    warehouse_id=dispatch.warehouse_id,
                    user_id=user_id,
                )

                # Compensating INWARD StockMovement
                movement = StockMovement(
                    organization_id=org_id,
                    batch_id=receiving_batch_id,
                    movement_type=StockMovementType.INWARD,
                    quantity=ret_qty,
                    unit=item.unit,
                    source_slot_id=None,
                    destination_slot_id=dest_slot.id,
                    reference_type="DISPATCH_RETURN",
                    reference_id=ret_record.id,
                    performed_by_user_id=user_id,
                    remarks=f"Compensating return {return_num} ({ret_in.condition.value}, Orig: {orig_batch.batch_number}): {payload.reason}"
                )
                db.add(movement)

                # Update order line dispatched quantity
                line.dispatched_quantity -= ret_qty

            # Determine Full vs. Partial return per item
            all_items_fully_returned = all(
                i.dispatched_quantity == i.returned_quantity for i in dispatch.items
            )

            if all_items_fully_returned:
                dispatch.status = DispatchStatus.RETURNED_TO_STOCK
                gate_pass.status = GatePassStatus.CANCELLED_AT_GATE
                gate_pass.cancellation_reason = f"Cancelled via return-to-stock: {payload.reason}"
                gate_pass.total_quantity = Decimal("0.00")
            else:
                dispatch.status = DispatchStatus.PARTIALLY_RETURNED
                gate_pass.total_quantity -= total_returned_qty_this_call
                gate_pass.gate_remarks = (gate_pass.gate_remarks or "") + f" [Amended via return: -{total_returned_qty_this_call} {dispatch.unit.value}]"

            # Re-evaluate parent order status (parent_order already locked in hierarchy above)
            total_req = sum(l.requested_quantity for l in parent_order.lines)
            total_disp = sum(l.dispatched_quantity for l in parent_order.lines)

            if total_disp == Decimal("0.00"):
                parent_order.status = OutwardOrderStatus.CONFIRMED
            elif total_disp < total_req:
                parent_order.status = OutwardOrderStatus.PARTIALLY_DISPATCHED

            await db.commit()
            await db.refresh(dispatch)

            return await get_outward_dispatch_detail(db, org_id, dispatch.id)

        except Exception as exc:
            await db.rollback()
            if is_deadlock_error(exc) and attempt < 2:
                backoff = (0.05 * (2 ** attempt)) + random.uniform(0.005, 0.025)
                await asyncio.sleep(backoff)
                continue
            raise


# ============================================================================
# Gate Pass & Detail Queries
# ============================================================================

async def get_outward_dispatch_detail(
    db: AsyncSession,
    org_id: uuid.UUID,
    dispatch_id: uuid.UUID
) -> OutwardDispatchResponse:
    """
    Get full dispatch details with items, weighbridge summary, and gate pass.
    """
    dispatch = (await db.execute(
        select(OutwardDispatch)
        .options(
            selectinload(OutwardDispatch.items),
            selectinload(OutwardDispatch.gate_pass)
        )
        .where(OutwardDispatch.id == dispatch_id, OutwardDispatch.organization_id == org_id)
    )).scalar_one_or_none()

    if not dispatch:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Outward dispatch not found.")

    item_responses = []
    for item in dispatch.items:
        batch_info = (await db.execute(
            select(InventoryBatch.batch_number, InventoryBatch.commodity, InventoryBatch.variety)
            .where(InventoryBatch.id == item.batch_id, InventoryBatch.organization_id == org_id)
        )).first()
        slot_code = (await db.execute(
            select(StorageSlot.code).where(StorageSlot.id == item.storage_slot_id, StorageSlot.organization_id == org_id)
        )).scalar_one_or_none()

        item_resp = OutwardDispatchItemResponse.model_validate(item)
        if batch_info:
            item_resp.batch_number = batch_info[0]
            item_resp.commodity = batch_info[1]
            item_resp.variety = batch_info[2]
        item_resp.storage_slot_code = slot_code
        item_resp.remaining_returnable = item.dispatched_quantity - item.returned_quantity
        item_responses.append(item_resp)

    resp = OutwardDispatchResponse.model_validate(dispatch)
    resp.items = item_responses
    if dispatch.gate_pass:
        resp.gate_pass_id = dispatch.gate_pass.id
        resp.gate_pass_number = dispatch.gate_pass.gate_pass_number
    return resp


async def list_outward_dispatches(
    db: AsyncSession,
    org_id: uuid.UUID,
    status_filter: Optional[DispatchStatus] = None,
    order_id: Optional[uuid.UUID] = None,
    warehouse_id: Optional[uuid.UUID] = None,
    dispatch_number: Optional[str] = None,
    limit: int = 50,
    offset: int = 0
) -> Tuple[List[OutwardDispatchResponse], int]:
    """
    List dispatches with filters and pagination.
    """
    conditions = [OutwardDispatch.organization_id == org_id]
    if status_filter:
        conditions.append(OutwardDispatch.status == status_filter)
    if order_id:
        conditions.append(OutwardDispatch.order_id == order_id)
    if warehouse_id:
        conditions.append(OutwardDispatch.warehouse_id == warehouse_id)
    if dispatch_number:
        conditions.append(OutwardDispatch.dispatch_number.ilike(f"%{dispatch_number}%"))

    total = (await db.execute(select(func.count()).select_from(OutwardDispatch).where(*conditions))).scalar_one()

    query = (
        select(OutwardDispatch)
        .options(
            selectinload(OutwardDispatch.items),
            selectinload(OutwardDispatch.gate_pass)
        )
        .where(*conditions)
        .order_by(OutwardDispatch.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    dispatches = (await db.execute(query)).scalars().all()
    results = []
    for d in dispatches:
        resp = OutwardDispatchResponse.model_validate(d)
        if d.gate_pass:
            resp.gate_pass_id = d.gate_pass.id
            resp.gate_pass_number = d.gate_pass.gate_pass_number
        results.append(resp)
    return results, total


async def record_gate_pass_exit(
    db: AsyncSession,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    gate_pass_id: uuid.UUID,
    payload: GatePassExitRequest
) -> GatePassResponse:
    """
    Record vehicle departure at the security gate (ISSUED -> DEPARTED).
    Terminal action: once departed, return-to-stock and gate pass cancellation are permanently blocked.
    """
    gate_pass = (await db.execute(
        select(GatePass)
        .options(selectinload(GatePass.dispatch).selectinload(OutwardDispatch.items))
        .where(GatePass.id == gate_pass_id, GatePass.organization_id == org_id)
        .with_for_update()
    )).scalar_one_or_none()

    if not gate_pass:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Gate pass not found.")

    if gate_pass.status == GatePassStatus.DEPARTED:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Gate pass has already been marked as departed.")

    if gate_pass.status == GatePassStatus.CANCELLED_AT_GATE:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot record departure for a cancelled gate pass.")

    gate_pass.status = GatePassStatus.DEPARTED
    gate_pass.departed_at = datetime.now(timezone.utc)
    gate_pass.verified_by_user_id = user_id
    if payload.gate_remarks:
        gate_pass.gate_remarks = payload.gate_remarks

    await db.commit()
    await db.refresh(gate_pass)
    return await get_gate_pass_detail(db, org_id, gate_pass.id)


async def cancel_gate_pass(
    db: AsyncSession,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    gate_pass_id: uuid.UUID,
    payload: GatePassCancelRequest
) -> GatePassResponse:
    """
    Supervisor action to void gate pass before departure.
    Preserves strict lock hierarchy: OutwardDispatch -> GatePass.
    """
    # 1. Non-locking lookup to determine dispatch_id and perform initial validation
    gp_meta = (await db.execute(
        select(GatePass.id, GatePass.dispatch_id, GatePass.status)
        .where(GatePass.id == gate_pass_id, GatePass.organization_id == org_id)
    )).first()

    if not gp_meta:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Gate pass not found.")

    if gp_meta.status == GatePassStatus.DEPARTED:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot cancel a gate pass after vehicle departure.")

    if gp_meta.status == GatePassStatus.CANCELLED_AT_GATE:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Gate pass is already cancelled.")

    # 2. Acquire locks strictly adhering to the hierarchy: OutwardDispatch -> GatePass
    dispatch = (await db.execute(
        select(OutwardDispatch)
        .options(selectinload(OutwardDispatch.items))
        .where(OutwardDispatch.id == gp_meta.dispatch_id, OutwardDispatch.organization_id == org_id)
        .with_for_update()
    )).scalar_one_or_none()

    if not dispatch:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Associated outward dispatch not found.")

    gate_pass = (await db.execute(
        select(GatePass)
        .where(GatePass.id == gate_pass_id, GatePass.organization_id == org_id)
        .with_for_update()
    )).scalar_one_or_none()

    if not gate_pass:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Gate pass not found.")

    # Re-verify gate pass status under the lock
    if gate_pass.status == GatePassStatus.DEPARTED:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot cancel a gate pass after vehicle departure.")

    if gate_pass.status == GatePassStatus.CANCELLED_AT_GATE:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Gate pass is already cancelled.")

    try:
        # 3. Identify unreturned items requiring restitution to inventory (Scope B / F-02)
        unreturned_items = [
            item for item in dispatch.items
            if (item.dispatched_quantity - item.returned_quantity) > Decimal("0.00")
        ]

        if unreturned_items:
            # Verify every unreturned item has a verified originating storage slot
            for item in unreturned_items:
                if not item.storage_slot_id:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=(
                            f"Cannot identify verified receiving slot for dispatch item {item.id}; "
                            f"cancellation rejected. Complete formal return-to-stock first."
                        )
                    )

            # Lock parent OutwardOrder and lines adhering to hierarchy: OutwardDispatch -> GatePass -> OutwardOrder -> OutwardOrderLine -> StorageSlot -> BatchLocation -> InventoryBatch
            parent_order = (await db.execute(
                select(OutwardOrder)
                .options(selectinload(OutwardOrder.lines))
                .where(OutwardOrder.id == dispatch.order_id, OutwardOrder.organization_id == org_id)
                .with_for_update()
            )).scalar_one_or_none()

            order_line_ids = sorted(list({item.order_line_id for item in unreturned_items}))
            order_lines = (await db.execute(
                select(OutwardOrderLine)
                .where(OutwardOrderLine.id.in_(order_line_ids), OutwardOrderLine.organization_id == org_id)
                .order_by(OutwardOrderLine.id.asc())
                .with_for_update()
            )).scalars().all()
            lines_map = {l.id: l for l in order_lines}

            # Lock slots, locations, and batches deterministically
            distinct_dest_slots = sorted(list(set(item.storage_slot_id for item in unreturned_items)))
            target_batch_ids = sorted(list(set(item.batch_id for item in unreturned_items)))
            target_loc_pairs = sorted(
                list({(item.storage_slot_id, item.batch_id) for item in unreturned_items}),
                key=lambda x: (x[0], x[1])
            )

            slots_map = await lock_storage_slots_deterministic(db, org_id, distinct_dest_slots)
            locs_map = await lock_batch_locations_deterministic(db, org_id, target_loc_pairs)
            batches_map = await lock_inventory_batches_deterministic(db, org_id, target_batch_ids)

            # Verify destination slots belong to dispatch warehouse and are active
            for slot_id, slot in slots_map.items():
                slot_wh_query = (
                    select(Chamber.warehouse_id)
                    .join(Floor, Floor.chamber_id == Chamber.id)
                    .where(Floor.id == slot.floor_id)
                )
                slot_wh_id = (await db.execute(slot_wh_query)).scalar_one_or_none()
                if slot_wh_id != dispatch.warehouse_id:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"Originating slot '{slot.code}' does not belong to dispatch warehouse."
                    )
                if slot.status in {SlotStatus.INACTIVE, SlotStatus.MAINTENANCE}:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"Originating slot '{slot.code}' is in {slot.status.value} status and cannot receive returned stock."
                    )

            # Pre-validate capacity units and available capacity for all destination slots (V-01)
            slot_restitution_totals: Dict[uuid.UUID, Decimal] = {}
            for item in unreturned_items:
                ret_qty = item.dispatched_quantity - item.returned_quantity
                orig_batch = batches_map[item.batch_id]
                dest_slot = slots_map[item.storage_slot_id]

                # Validate capacity unit compatibility
                if dest_slot.capacity_unit != item.unit:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=(
                            f"Capacity unit mismatch for originating slot '{dest_slot.code}' "
                            f"(slot unit: {dest_slot.capacity_unit.value}, item unit: {item.unit.value}). "
                            f"Cancellation rejected. Process formal return-to-stock first to select a compatible destination slot."
                        ),
                    )
                if dest_slot.capacity_unit != orig_batch.unit:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=(
                            f"Capacity unit mismatch between batch '{orig_batch.batch_number}' and originating slot '{dest_slot.code}' "
                            f"(slot unit: {dest_slot.capacity_unit.value}, batch unit: {orig_batch.unit.value}). "
                            f"Cancellation rejected. Process formal return-to-stock first to select a compatible destination slot."
                        ),
                    )

                slot_restitution_totals[dest_slot.id] = (
                    slot_restitution_totals.get(dest_slot.id, Decimal("0.00")) + ret_qty
                )

            # Verify total restitution quantity per destination slot against unclamped available capacity
            for slot_id, required_qty in slot_restitution_totals.items():
                slot = slots_map[slot_id]
                _, _, avail_cap, is_over, _, _ = await calculate_slot_capacity_accounting(
                    db, org_id, slot.id, slot.capacity
                )
                if is_over or required_qty > avail_cap:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=(
                            f"Originating slot '{slot.code}' lacks available capacity for returned produce "
                            f"(Available: {avail_cap}, Required: {required_qty}). "
                            f"Cancellation rejected. Process formal return-to-stock first to select an alternative destination slot."
                        ),
                    )

            # Process stock restitution for each unreturned item
            for item in unreturned_items:
                ret_qty = item.dispatched_quantity - item.returned_quantity
                orig_batch = batches_map[item.batch_id]
                dest_slot = slots_map[item.storage_slot_id]

                # 1. Restore batch physical balance
                orig_batch.current_quantity += ret_qty
                if orig_batch.status == BatchStatus.DEPLETED:
                    orig_batch.status = BatchStatus.ACTIVE
                    db.add(InventoryBatchStatusLog(
                        organization_id=org_id,
                        batch_id=orig_batch.id,
                        from_status=BatchStatus.DEPLETED.value,
                        to_status=BatchStatus.ACTIVE.value,
                        reason=f"Depleted produce lot reactivated to ACTIVE from cancelled gate pass {gate_pass.gate_pass_number}: {payload.cancellation_reason}",
                        changed_by_user_id=user_id,
                    ))

                # 2. Restore slot location physical balance
                loc = locs_map.get((dest_slot.id, orig_batch.id))
                if loc:
                    loc.current_quantity += ret_qty
                else:
                    loc = BatchLocation(
                        organization_id=org_id,
                        batch_id=orig_batch.id,
                        storage_slot_id=dest_slot.id,
                        current_quantity=ret_qty,
                        unit=orig_batch.unit,
                    )
                    db.add(loc)
                    locs_map[(dest_slot.id, orig_batch.id)] = loc

                await db.flush()
                await assert_batch_balance_invariant(db, org_id, orig_batch.id)

                # 3. Create audit return record
                return_num = await generate_document_number(db, org_id, "DISPATCH_RETURN", "RET")
                ret_record = OutwardDispatchReturn(
                    organization_id=org_id,
                    return_number=return_num,
                    dispatch_id=dispatch.id,
                    dispatch_item_id=item.id,
                    original_batch_id=orig_batch.id,
                    receiving_batch_id=orig_batch.id,
                    destination_slot_id=dest_slot.id,
                    returned_quantity=ret_qty,
                    unit=item.unit,
                    condition=ReturnCondition.GOOD,
                    reason=f"Gate pass cancellation ({payload.cancellation_reason})",
                    returned_by_user_id=user_id,
                )
                db.add(ret_record)

                # 4. Append compensating INWARD StockMovement
                movement = StockMovement(
                    organization_id=org_id,
                    batch_id=orig_batch.id,
                    movement_type=StockMovementType.INWARD,
                    quantity=ret_qty,
                    unit=item.unit,
                    source_slot_id=None,
                    destination_slot_id=dest_slot.id,
                    reference_type="GATE_PASS_CANCEL",
                    reference_id=gate_pass.id,
                    performed_by_user_id=user_id,
                    remarks=f"Compensating return from cancelled gate pass {gate_pass.gate_pass_number}: {payload.cancellation_reason}",
                )
                db.add(movement)

                # 5. Update dispatch item returned quantity
                item.returned_quantity += ret_qty

                # 6. Update order line fulfillment
                if item.order_line_id in lines_map:
                    line = lines_map[item.order_line_id]
                    line.dispatched_quantity -= ret_qty

            # Re-evaluate parent order status if applicable
            if parent_order:
                all_lines_query = select(OutwardOrderLine).where(
                    OutwardOrderLine.order_id == parent_order.id,
                    OutwardOrderLine.organization_id == org_id,
                )
                all_lines = (await db.execute(all_lines_query)).scalars().all()
                total_disp = sum(l.dispatched_quantity for l in all_lines)
                if total_disp <= Decimal("0.00"):
                    parent_order.status = OutwardOrderStatus.CONFIRMED
                else:
                    parent_order.status = OutwardOrderStatus.PARTIALLY_DISPATCHED

        # 4. Transition dispatch and gate pass status
        dispatch.status = DispatchStatus.RETURNED_TO_STOCK
        gate_pass.status = GatePassStatus.CANCELLED_AT_GATE
        gate_pass.cancellation_reason = payload.cancellation_reason

        # 5. Ingest commercial billing reversal events
        await billing_event_service.record_gate_pass_cancelled_events(
            db=db,
            gate_pass=gate_pass,
            user_id=user_id,
        )
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    await db.refresh(gate_pass)
    return await get_gate_pass_detail(db, org_id, gate_pass.id)


async def get_gate_pass_detail(
    db: AsyncSession,
    org_id: uuid.UUID,
    gate_pass_id: uuid.UUID
) -> GatePassResponse:
    """
    Get full gate pass details with itemized produce tally breakdown.
    """
    gate_pass = (await db.execute(
        select(GatePass)
        .options(
            selectinload(GatePass.dispatch).selectinload(OutwardDispatch.items),
            selectinload(GatePass.warehouse)
        )
        .where(GatePass.id == gate_pass_id, GatePass.organization_id == org_id)
    )).scalar_one_or_none()

    if not gate_pass:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Gate pass not found.")

    tallies = []
    if gate_pass.dispatch:
        for item in gate_pass.dispatch.items:
            loaded_qty = item.dispatched_quantity - item.returned_quantity
            if loaded_qty <= Decimal("0.00"):
                continue
            batch_info = (await db.execute(
                select(InventoryBatch.commodity, InventoryBatch.variety, InventoryBatch.grade)
                .where(InventoryBatch.id == item.batch_id, InventoryBatch.organization_id == org_id)
            )).first()
            tallies.append(GatePassItemTally(
                commodity=batch_info[0] if batch_info else "UNKNOWN",
                variety=batch_info[1] if batch_info else "UNKNOWN",
                grade=batch_info[2] if batch_info else None,
                loaded_quantity=loaded_qty,
                unit=item.unit
            ))

    resp = GatePassResponse.model_validate(gate_pass)
    resp.dispatch_number = gate_pass.dispatch.dispatch_number if gate_pass.dispatch else None
    resp.warehouse_name = gate_pass.warehouse.name if gate_pass.warehouse else None
    resp.tallies = tallies
    return resp


async def list_gate_passes(
    db: AsyncSession,
    org_id: uuid.UUID,
    status_filter: Optional[GatePassStatus] = None,
    warehouse_id: Optional[uuid.UUID] = None,
    vehicle_number: Optional[str] = None,
    limit: int = 50,
    offset: int = 0
) -> Tuple[List[GatePassResponse], int]:
    """
    List security gate passes with pagination and filters.
    """
    conditions = [GatePass.organization_id == org_id]
    if status_filter:
        conditions.append(GatePass.status == status_filter)
    if warehouse_id:
        conditions.append(GatePass.warehouse_id == warehouse_id)
    if vehicle_number:
        conditions.append(GatePass.vehicle_number.ilike(f"%{vehicle_number}%"))

    total = (await db.execute(select(func.count()).select_from(GatePass).where(*conditions))).scalar_one()

    passes = (await db.execute(
        select(GatePass)
        .options(
            selectinload(GatePass.dispatch),
            selectinload(GatePass.warehouse)
        )
        .where(*conditions)
        .order_by(GatePass.created_at.desc())
        .limit(limit)
        .offset(offset)
    )).scalars().all()

    results = []
    for p in passes:
        resp = GatePassResponse.model_validate(p)
        resp.dispatch_number = p.dispatch.dispatch_number if p.dispatch else None
        resp.warehouse_name = p.warehouse.name if p.warehouse else None
        results.append(resp)
    return results, total
