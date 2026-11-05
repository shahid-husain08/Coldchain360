import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Dict, List, Optional, Tuple
from fastapi import HTTPException, status
from sqlalchemy import select, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.organization import Organization
from app.models.customer import Customer
from app.models.warehouse import Warehouse, StorageSlot
from app.models.booking import Booking, BookingAllocation
from app.models.inventory import BatchLocation
from app.models.enums import BookingStatus, CapacityUnit, SlotStatus, CustomerStatus
from app.schemas.booking import BookingCreate, BookingAllocationItem


# ============================================================================
# Shared Deterministic Storage Slot Locking Protocol
# ============================================================================
# Any operation that mutates or evaluates slot capacity (Booking, GRN, Transfer,
# Dispatch, Adjustment) MUST acquire slot locks using this deterministic order
# to guarantee absolute immunity from database deadlocks.
# ============================================================================

async def lock_storage_slots_deterministic(
    db: AsyncSession,
    org_id: uuid.UUID,
    slot_ids: List[uuid.UUID],
) -> Dict[uuid.UUID, StorageSlot]:
    """
    Acquire row-level locks on target storage slots in ascending UUID order.
    Returns mapping {slot_id: StorageSlot}.
    Raises HTTP 404 if any slot is missing or belongs to another organization.
    """
    sorted_unique_ids = sorted(list(set(slot_ids)))
    if not sorted_unique_ids:
        return {}

    query = (
        select(StorageSlot)
        .where(
            StorageSlot.organization_id == org_id,
            StorageSlot.id.in_(sorted_unique_ids)
        )
        .order_by(StorageSlot.id.asc())
        .with_for_update()
    )
    result = await db.execute(query)
    slots = list(result.scalars().all())

    if len(slots) != len(sorted_unique_ids):
        found_ids = {s.id for s in slots}
        missing_ids = set(sorted_unique_ids) - found_ids
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Storage slot(s) not found: {[str(m) for m in missing_ids]}"
        )

    return {s.id: s for s in slots}


async def calculate_slot_available_capacity(
    db: AsyncSession,
    org_id: uuid.UUID,
    slot: StorageSlot,
    exclude_booking_id: Optional[uuid.UUID] = None,
) -> Decimal:
    """
    Recalculate live unreserved capacity for a locked storage slot.
    Formula:
        Available = Rated Capacity - (Physical Inventory + Active Reservations)
    Where:
        Physical Inventory = SUM(BatchLocation.current_quantity)
        Active Reservations = SUM(BookingAllocation.reserved_quantity)
                              where status in ('PENDING', 'CONFIRMED')
                              and (expires_at IS NULL or expires_at > now())
    """
    # 1. Physical Inventory Stored
    inv_query = select(func.coalesce(func.sum(BatchLocation.current_quantity), Decimal("0"))).where(
        BatchLocation.storage_slot_id == slot.id,
        BatchLocation.organization_id == org_id,
    )
    physical_inventory = (await db.execute(inv_query)).scalar_one()

    # 2. Active Reservations
    now_utc = datetime.now(timezone.utc)
    from sqlalchemy import case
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
            BookingAllocation.storage_slot_id == slot.id,
            BookingAllocation.organization_id == org_id,
            Booking.status.in_([BookingStatus.PENDING, BookingStatus.CONFIRMED, BookingStatus.PARTIALLY_RECEIVED]),
            Booking.expires_at > now_utc,
        )
    )
    if exclude_booking_id:
        res_query = res_query.where(Booking.id != exclude_booking_id)

    active_reservations = (await db.execute(res_query)).scalar_one()

    total_committed = physical_inventory + active_reservations
    available = slot.capacity - total_committed
    return available if available > Decimal("0") else Decimal("0")


async def generate_booking_number(db: AsyncSession, org_id: uuid.UUID) -> str:
    """
    Generate unique sequential booking reference number scoped to organization.
    Format: BK-YYYY-XXXX (e.g. BK-2026-0001)
    """
    current_year = date.today().year
    prefix = f"BK-{current_year}-"

    count_query = select(func.count()).select_from(Booking).where(
        Booking.organization_id == org_id,
        Booking.booking_number.like(f"{prefix}%")
    )
    count = (await db.execute(count_query)).scalar_one()

    candidate_idx = count + 1
    for _ in range(100):
        candidate_number = f"{prefix}{candidate_idx:04d}"
        check_query = select(Booking.id).where(
            Booking.organization_id == org_id,
            Booking.booking_number == candidate_number
        )
        if not (await db.execute(check_query)).scalar_one_or_none():
            return candidate_number
        candidate_idx += 1

    return f"BK-{current_year}-{uuid.uuid4().hex[:6].upper()}"


# ============================================================================
# Booking CRUD & Capacity Lifecycle Services
# ============================================================================

async def create_booking(
    db: AsyncSession,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: BookingCreate,
) -> Booking:
    """
    Create a new booking and reserve capacity atomically.
    Strictly verifies:
    - Customer exists, belongs to tenant, and is active.
    - Warehouse exists and belongs to tenant.
    - Sum of allocation reserved_quantities equals booking.requested_quantity.
    - Capacity units match across booking, allocations, and target slots.
    - Recalculates available capacity under deterministic slot row locks.
    - Zero physical inventory or stock movements are created.
    """
    # 1. Validate Customer
    cust_query = select(Customer).where(
        Customer.id == payload.customer_id,
        Customer.organization_id == org_id
    )
    customer = (await db.execute(cust_query)).scalar_one_or_none()
    if not customer:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Customer not found."
        )
    if not customer.is_active or customer.status != CustomerStatus.ACTIVE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot create booking for inactive customer '{customer.name}'."
        )

    # 2. Validate Warehouse
    wh_query = select(Warehouse).where(
        Warehouse.id == payload.warehouse_id,
        Warehouse.organization_id == org_id
    )
    warehouse = (await db.execute(wh_query)).scalar_one_or_none()
    if not warehouse:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Warehouse not found."
        )
    if not warehouse.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Warehouse '{warehouse.name}' is inactive."
        )

    # 3. Resolve Allocations (Refinement 2: Allocation Sum Constraint)
    allocations_to_apply: List[BookingAllocationItem] = []
    if payload.allocations:
        allocations_to_apply = payload.allocations
    elif payload.preferred_slot_id:
        allocations_to_apply = [
            BookingAllocationItem(
                storage_slot_id=payload.preferred_slot_id,
                reserved_quantity=payload.requested_quantity
            )
        ]
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one storage slot allocation or preferred_slot_id must be provided."
        )

    # Validate sum of allocation quantities equals requested quantity
    total_allocated = sum(item.reserved_quantity for item in allocations_to_apply)
    if total_allocated != payload.requested_quantity:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Sum of allocated quantities ({total_allocated}) must exactly equal "
                f"requested quantity ({payload.requested_quantity})."
            )
        )

    # 4. Acquire Deterministic Row Locks on all Target Storage Slots (Refinement 4)
    target_slot_ids = [item.storage_slot_id for item in allocations_to_apply]
    locked_slots = await lock_storage_slots_deterministic(db, org_id, target_slot_ids)

    # 5. Check Capacity & Status under Locks
    for item in allocations_to_apply:
        slot = locked_slots[item.storage_slot_id]

        # Unit match verification
        if slot.capacity_unit != payload.capacity_unit:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Storage slot '{slot.code}' capacity unit ({slot.capacity_unit.value}) "
                    f"does not match booking capacity unit ({payload.capacity_unit.value})."
                )
            )

        # Slot operational status check
        if slot.status in {SlotStatus.MAINTENANCE, SlotStatus.INACTIVE}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Storage slot '{slot.code}' is in {slot.status.value} status and cannot be reserved."
            )

        # Live available capacity check
        available = await calculate_slot_available_capacity(db, org_id, slot)
        if available < item.reserved_quantity:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Insufficient capacity in storage slot '{slot.code}'. "
                    f"Available: {available} {slot.capacity_unit.value}, "
                    f"Requested: {item.reserved_quantity} {payload.capacity_unit.value}."
                )
            )

    # 6. Generate Booking Number and Persist
    booking_number = await generate_booking_number(db, org_id)

    # Normalize expires_at to UTC if provided, or default to expected_arrival_date 23:59:59 + 24h
    expires_at = payload.expires_at
    if expires_at is not None:
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
    else:
        from datetime import time, timedelta
        expires_at = datetime.combine(
            payload.expected_arrival_date,
            time(23, 59, 59, tzinfo=timezone.utc)
        ) + timedelta(hours=24)

    booking = Booking(
        organization_id=org_id,
        customer_id=payload.customer_id,
        warehouse_id=payload.warehouse_id,
        preferred_slot_id=payload.preferred_slot_id or allocations_to_apply[0].storage_slot_id,
        created_by_user_id=user_id,
        booking_number=booking_number,
        booking_date=date.today(),
        expected_arrival_date=payload.expected_arrival_date,
        expires_at=expires_at,
        commodity=payload.commodity.strip(),
        variety=payload.variety.strip() if payload.variety else None,
        requested_quantity=payload.requested_quantity,
        capacity_unit=payload.capacity_unit,
        status=BookingStatus.PENDING,
        notes=payload.notes.strip() if payload.notes else None,
    )
    db.add(booking)
    await db.flush()

    # 7. Create Booking Allocations (Single source of truth)
    for item in allocations_to_apply:
        allocation = BookingAllocation(
            organization_id=org_id,
            booking_id=booking.id,
            storage_slot_id=item.storage_slot_id,
            reserved_quantity=item.reserved_quantity,
            capacity_unit=payload.capacity_unit,
        )
        db.add(allocation)

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        err_msg = str(exc).lower()
        if "uq_bookings_org_number" in err_msg:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Booking number conflict: {booking_number}"
            )
        raise

    # 8. Reload complete booking with allocations
    return await get_booking_by_id(db, booking.id, org_id)


async def get_booking_by_id(
    db: AsyncSession,
    booking_id: uuid.UUID,
    org_id: uuid.UUID,
) -> Booking:
    """Retrieve single booking ensuring tenant isolation and loading allocations."""
    query = (
        select(Booking)
        .options(selectinload(Booking.allocations))
        .where(
            Booking.id == booking_id,
            Booking.organization_id == org_id
        )
    )
    result = await db.execute(query)
    booking = result.scalar_one_or_none()
    if not booking:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Booking not found."
        )
    return booking


async def get_bookings(
    db: AsyncSession,
    org_id: uuid.UUID,
    customer_id: Optional[uuid.UUID] = None,
    warehouse_id: Optional[uuid.UUID] = None,
    booking_status: Optional[BookingStatus] = None,
    commodity: Optional[str] = None,
    booking_number: Optional[str] = None,
    arrival_date_from: Optional[date] = None,
    arrival_date_to: Optional[date] = None,
    limit: int = 20,
    offset: int = 0,
) -> Tuple[List[Booking], int]:
    """Search, filter, and paginate bookings for an organization."""
    base_query = select(Booking).where(Booking.organization_id == org_id)

    if customer_id:
        base_query = base_query.where(Booking.customer_id == customer_id)
    if warehouse_id:
        base_query = base_query.where(Booking.warehouse_id == warehouse_id)
    if booking_status:
        base_query = base_query.where(Booking.status == booking_status)
    if commodity:
        base_query = base_query.where(Booking.commodity.ilike(f"%{commodity.strip()}%"))
    if booking_number:
        base_query = base_query.where(Booking.booking_number.ilike(f"%{booking_number.strip()}%"))
    if arrival_date_from:
        base_query = base_query.where(Booking.expected_arrival_date >= arrival_date_from)
    if arrival_date_to:
        base_query = base_query.where(Booking.expected_arrival_date <= arrival_date_to)

    count_query = select(func.count()).select_from(base_query.subquery())
    total = (await db.execute(count_query)).scalar_one()

    data_query = (
        base_query
        .options(selectinload(Booking.allocations))
        .order_by(Booking.created_at.desc(), Booking.id.asc())
        .limit(limit)
        .offset(offset)
    )
    result = await db.execute(data_query)
    bookings = list(result.scalars().all())

    return bookings, total


async def confirm_booking(
    db: AsyncSession,
    booking_id: uuid.UUID,
    org_id: uuid.UUID,
) -> Booking:
    """
    Transition PENDING booking to CONFIRMED.
    Verifies that booking is in PENDING status and has not expired.
    """
    booking = await get_booking_by_id(db, booking_id, org_id)

    if booking.status != BookingStatus.PENDING:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot confirm booking in '{booking.status.value}' status. Only PENDING bookings can be confirmed."
        )

    # Verify not expired
    if booking.expires_at is not None:
        now_utc = datetime.now(timezone.utc)
        expires_at = booking.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if now_utc >= expires_at:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot confirm booking because it expired at {expires_at.isoformat()}."
            )

    booking.status = BookingStatus.CONFIRMED
    await db.commit()
    return await get_booking_by_id(db, booking.id, org_id)


async def cancel_booking(
    db: AsyncSession,
    booking_id: uuid.UUID,
    org_id: uuid.UUID,
) -> Booking:
    """
    Transition PENDING or CONFIRMED booking to CANCELLED.
    Immediately releases reserved slot capacity without deleting allocation audit history.
    """
    booking = await get_booking_by_id(db, booking_id, org_id)

    if booking.status not in {BookingStatus.PENDING, BookingStatus.CONFIRMED}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot cancel booking with status '{booking.status.value}'."
        )

    booking.status = BookingStatus.CANCELLED
    await db.commit()
    return await get_booking_by_id(db, booking.id, org_id)


async def expire_booking(
    db: AsyncSession,
    booking_id: uuid.UUID,
    org_id: uuid.UUID,
) -> Booking:
    """
    Expire an eligible PENDING booking.
    Mandatory Refinement 1:
        Expiration is ONLY allowed for PENDING bookings where expires_at is set
        and server-side UTC time is >= expires_at. Unexpired bookings cannot be expired.
    """
    booking = await get_booking_by_id(db, booking_id, org_id)

    if booking.status != BookingStatus.PENDING:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Only PENDING bookings can be expired. Current status is '{booking.status.value}'."
        )

    if booking.expires_at is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Booking does not have an expiration timestamp set."
        )

    now_utc = datetime.now(timezone.utc)
    expires_at = booking.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)

    if now_utc < expires_at:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Booking has not reached its expiration timestamp ({expires_at.isoformat()}). "
                f"Current server time is {now_utc.isoformat()}. Cannot expire an unexpired booking."
            )
        )

    booking.status = BookingStatus.EXPIRED
    await db.commit()
    return await get_booking_by_id(db, booking.id, org_id)
