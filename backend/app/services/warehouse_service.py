import uuid
from decimal import Decimal
from typing import List, Optional
from fastapi import HTTPException, status
from sqlalchemy import select, func, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.warehouse import Warehouse, Chamber, Floor, StorageSlot
from app.models.inventory import BatchLocation, StockMovement
from app.models.booking import Booking
from app.models.enums import CapacityUnit, SlotStatus
from app.schemas.warehouse import (
    WarehouseCreate,
    WarehouseUpdate,
    ChamberCreate,
    ChamberUpdate,
    FloorCreate,
    FloorUpdate,
    StorageSlotCreate,
    StorageSlotUpdate,
    MANUAL_ALLOWED_SLOT_STATUSES,
)


# ============================================================================
# Warehouse Services
# ============================================================================

async def get_warehouses(
    db: AsyncSession,
    org_id: uuid.UUID,
    is_active: Optional[bool] = None,
) -> List[Warehouse]:
    """Retrieve all warehouses belonging to the organization."""
    query = select(Warehouse).where(Warehouse.organization_id == org_id)
    if is_active is not None:
        query = query.where(Warehouse.is_active == is_active)
    query = query.order_by(Warehouse.name)
    result = await db.execute(query)
    return list(result.scalars().all())


async def get_warehouse_by_id(
    db: AsyncSession,
    warehouse_id: uuid.UUID,
    org_id: uuid.UUID,
) -> Warehouse:
    """Retrieve a single warehouse ensuring tenant isolation."""
    query = select(Warehouse).where(
        Warehouse.id == warehouse_id,
        Warehouse.organization_id == org_id
    )
    result = await db.execute(query)
    warehouse = result.scalar_one_or_none()
    if not warehouse:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Warehouse not found."
        )
    return warehouse


async def create_warehouse(
    db: AsyncSession,
    org_id: uuid.UUID,
    payload: WarehouseCreate,
) -> Warehouse:
    """Create a new warehouse scoped to the organization."""
    # Check code uniqueness within organization
    dup_query = select(Warehouse).where(
        Warehouse.organization_id == org_id,
        Warehouse.code == payload.code.strip()
    )
    dup = (await db.execute(dup_query)).scalar_one_or_none()
    if dup:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Warehouse with code '{payload.code.strip()}' already exists in your organization."
        )

    warehouse = Warehouse(
        organization_id=org_id,
        name=payload.name.strip(),
        code=payload.code.strip(),
        address=payload.address.strip() if payload.address else None,
        is_active=payload.is_active,
    )
    db.add(warehouse)
    await db.commit()
    await db.refresh(warehouse)
    return warehouse


async def update_warehouse(
    db: AsyncSession,
    warehouse_id: uuid.UUID,
    org_id: uuid.UUID,
    payload: WarehouseUpdate,
) -> Warehouse:
    """Update warehouse details with uniqueness validation."""
    warehouse = await get_warehouse_by_id(db, warehouse_id, org_id)

    if payload.code is not None and payload.code.strip() != warehouse.code:
        clean_code = payload.code.strip()
        dup_query = select(Warehouse).where(
            Warehouse.organization_id == org_id,
            Warehouse.code == clean_code,
            Warehouse.id != warehouse.id
        )
        if (await db.execute(dup_query)).scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Warehouse with code '{clean_code}' already exists in your organization."
            )
        warehouse.code = clean_code

    if payload.name is not None:
        warehouse.name = payload.name.strip()
    if payload.address is not None:
        warehouse.address = payload.address.strip() if payload.address else None
    if payload.is_active is not None:
        warehouse.is_active = payload.is_active

    await db.commit()
    await db.refresh(warehouse)
    return warehouse


async def delete_warehouse(
    db: AsyncSession,
    warehouse_id: uuid.UUID,
    org_id: uuid.UUID,
) -> None:
    """Safely delete warehouse only if it has no chambers."""
    warehouse = await get_warehouse_by_id(db, warehouse_id, org_id)

    chambers_count_query = select(func.count()).select_from(Chamber).where(
        Chamber.warehouse_id == warehouse.id,
        Chamber.organization_id == org_id
    )
    chambers_count = (await db.execute(chambers_count_query)).scalar_one()
    if chambers_count > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot delete warehouse '{warehouse.name}' because it contains {chambers_count} chamber(s). Delete or reassign chambers first."
        )

    await db.delete(warehouse)
    await db.commit()


async def get_warehouse_tree(
    db: AsyncSession,
    warehouse_id: uuid.UUID,
    org_id: uuid.UUID,
) -> Warehouse:
    """Fetch complete nested warehouse hierarchy with sorted chambers, floors, and slots."""
    query = (
        select(Warehouse)
        .options(
            selectinload(Warehouse.chambers)
            .selectinload(Chamber.floors)
            .selectinload(Floor.slots)
        )
        .where(
            Warehouse.id == warehouse_id,
            Warehouse.organization_id == org_id
        )
    )
    result = await db.execute(query)
    warehouse = result.scalar_one_or_none()
    if not warehouse:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Warehouse not found."
        )

    # Sort hierarchy deterministically
    warehouse.chambers.sort(key=lambda c: c.code)
    for chamber in warehouse.chambers:
        chamber.floors.sort(key=lambda f: f.floor_number)
        for floor in chamber.floors:
            floor.slots.sort(key=lambda s: s.code)

    return warehouse


# ============================================================================
# Chamber Services
# ============================================================================

async def get_chambers_by_warehouse(
    db: AsyncSession,
    warehouse_id: uuid.UUID,
    org_id: uuid.UUID,
) -> List[Chamber]:
    """List all chambers in a warehouse."""
    # Ensure warehouse exists and belongs to org
    await get_warehouse_by_id(db, warehouse_id, org_id)

    query = (
        select(Chamber)
        .where(
            Chamber.warehouse_id == warehouse_id,
            Chamber.organization_id == org_id
        )
        .order_by(Chamber.code)
    )
    result = await db.execute(query)
    return list(result.scalars().all())


async def get_chamber_by_id(
    db: AsyncSession,
    chamber_id: uuid.UUID,
    org_id: uuid.UUID,
) -> Chamber:
    """Retrieve single chamber ensuring tenant isolation."""
    query = select(Chamber).where(
        Chamber.id == chamber_id,
        Chamber.organization_id == org_id
    )
    result = await db.execute(query)
    chamber = result.scalar_one_or_none()
    if not chamber:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Chamber not found."
        )
    return chamber


async def create_chamber(
    db: AsyncSession,
    warehouse_id: uuid.UUID,
    org_id: uuid.UUID,
    payload: ChamberCreate,
) -> Chamber:
    """Create a new chamber inside a warehouse."""
    await get_warehouse_by_id(db, warehouse_id, org_id)

    clean_code = payload.code.strip()
    dup_query = select(Chamber).where(
        Chamber.warehouse_id == warehouse_id,
        Chamber.organization_id == org_id,
        Chamber.code == clean_code
    )
    if (await db.execute(dup_query)).scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Chamber with code '{clean_code}' already exists in this warehouse."
        )

    chamber = Chamber(
        organization_id=org_id,
        warehouse_id=warehouse_id,
        name=payload.name.strip(),
        code=clean_code,
        capacity=payload.capacity,
        capacity_unit=payload.capacity_unit,
        status=payload.status.strip(),
    )
    db.add(chamber)
    await db.commit()
    await db.refresh(chamber)
    return chamber


async def update_chamber(
    db: AsyncSession,
    chamber_id: uuid.UUID,
    org_id: uuid.UUID,
    payload: ChamberUpdate,
) -> Chamber:
    """Update chamber with capacity and uniqueness validation."""
    chamber = await get_chamber_by_id(db, chamber_id, org_id)

    if payload.code is not None and payload.code.strip() != chamber.code:
        clean_code = payload.code.strip()
        dup_query = select(Chamber).where(
            Chamber.warehouse_id == chamber.warehouse_id,
            Chamber.organization_id == org_id,
            Chamber.code == clean_code,
            Chamber.id != chamber.id
        )
        if (await db.execute(dup_query)).scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Chamber with code '{clean_code}' already exists in this warehouse."
            )
        chamber.code = clean_code

    if payload.capacity_unit is not None and payload.capacity_unit != chamber.capacity_unit:
        # Check if any floors exist; changing unit when floors exist is forbidden
        floors_count = (await db.execute(
            select(func.count()).select_from(Floor).where(
                Floor.chamber_id == chamber.id,
                Floor.organization_id == org_id
            )
        )).scalar_one()
        if floors_count > 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot change chamber capacity unit while floors exist. Delete or reassign floors first."
            )
        chamber.capacity_unit = payload.capacity_unit

    if payload.capacity is not None:
        # Validate that new chamber capacity is not less than the sum of floor capacities
        floors_sum = (await db.execute(
            select(func.coalesce(func.sum(Floor.capacity), Decimal('0'))).where(
                Floor.chamber_id == chamber.id,
                Floor.organization_id == org_id
            )
        )).scalar_one()
        if payload.capacity < floors_sum:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Chamber capacity ({payload.capacity}) cannot be less than sum of existing floor capacities ({floors_sum})."
            )
        chamber.capacity = payload.capacity

    if payload.name is not None:
        chamber.name = payload.name.strip()
    if payload.status is not None:
        chamber.status = payload.status.strip()

    await db.commit()
    await db.refresh(chamber)
    return chamber


async def delete_chamber(
    db: AsyncSession,
    chamber_id: uuid.UUID,
    org_id: uuid.UUID,
) -> None:
    """Safely delete chamber only if it has no floors."""
    chamber = await get_chamber_by_id(db, chamber_id, org_id)

    floors_count = (await db.execute(
        select(func.count()).select_from(Floor).where(
            Floor.chamber_id == chamber.id,
            Floor.organization_id == org_id
        )
    )).scalar_one()
    if floors_count > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot delete chamber '{chamber.name}' because it contains {floors_count} floor(s). Delete floors first."
        )

    await db.delete(chamber)
    await db.commit()


# ============================================================================
# Floor Services (with Concurrency Locking on Chamber)
# ============================================================================

async def get_floors_by_chamber(
    db: AsyncSession,
    chamber_id: uuid.UUID,
    org_id: uuid.UUID,
) -> List[Floor]:
    """List all floors in a chamber."""
    await get_chamber_by_id(db, chamber_id, org_id)

    query = (
        select(Floor)
        .where(
            Floor.chamber_id == chamber_id,
            Floor.organization_id == org_id
        )
        .order_by(Floor.floor_number)
    )
    result = await db.execute(query)
    return list(result.scalars().all())


async def get_floor_by_id(
    db: AsyncSession,
    floor_id: uuid.UUID,
    org_id: uuid.UUID,
) -> Floor:
    """Retrieve single floor ensuring tenant isolation."""
    query = select(Floor).where(
        Floor.id == floor_id,
        Floor.organization_id == org_id
    )
    result = await db.execute(query)
    floor = result.scalar_one_or_none()
    if not floor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Floor not found."
        )
    return floor


async def create_floor(
    db: AsyncSession,
    chamber_id: uuid.UUID,
    org_id: uuid.UUID,
    payload: FloorCreate,
) -> Floor:
    """
    Create a floor under a chamber.
    Enforces row-level lock on the parent Chamber to eliminate concurrency race conditions.
    """
    # 1. Row-level lock on the parent Chamber
    lock_chamber_query = (
        select(Chamber)
        .where(
            Chamber.id == chamber_id,
            Chamber.organization_id == org_id
        )
        .with_for_update()
    )
    chamber = (await db.execute(lock_chamber_query)).scalar_one_or_none()
    if not chamber:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Chamber not found."
        )

    # 2. Check floor number uniqueness in chamber
    dup_query = select(Floor).where(
        Floor.chamber_id == chamber_id,
        Floor.organization_id == org_id,
        Floor.floor_number == payload.floor_number
    )
    if (await db.execute(dup_query)).scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Floor #{payload.floor_number} already exists in this chamber."
        )

    # 3. Unit validation
    target_unit = payload.capacity_unit or chamber.capacity_unit
    if target_unit != chamber.capacity_unit:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Floor capacity unit ({target_unit.value}) must match chamber capacity unit ({chamber.capacity_unit.value})."
        )

    # 4. Check total floor capacity against chamber capacity
    floors_sum = (await db.execute(
        select(func.coalesce(func.sum(Floor.capacity), Decimal('0'))).where(
            Floor.chamber_id == chamber_id,
            Floor.organization_id == org_id
        )
    )).scalar_one()

    new_total = floors_sum + payload.capacity
    if new_total > chamber.capacity:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Total floor capacity ({new_total} {target_unit.value}) exceeds chamber capacity ({chamber.capacity} {chamber.capacity_unit.value})."
        )

    floor = Floor(
        organization_id=org_id,
        chamber_id=chamber_id,
        name=payload.name.strip(),
        floor_number=payload.floor_number,
        capacity=payload.capacity,
        capacity_unit=target_unit,
    )
    db.add(floor)
    await db.commit()
    await db.refresh(floor)
    return floor


async def update_floor(
    db: AsyncSession,
    floor_id: uuid.UUID,
    org_id: uuid.UUID,
    payload: FloorUpdate,
) -> Floor:
    """Update floor with parent chamber row locking for capacity checks."""
    floor = await get_floor_by_id(db, floor_id, org_id)

    # Acquire lock on parent chamber for concurrency safety
    lock_chamber_query = (
        select(Chamber)
        .where(
            Chamber.id == floor.chamber_id,
            Chamber.organization_id == org_id
        )
        .with_for_update()
    )
    chamber = (await db.execute(lock_chamber_query)).scalar_one()

    if payload.floor_number is not None and payload.floor_number != floor.floor_number:
        dup_query = select(Floor).where(
            Floor.chamber_id == floor.chamber_id,
            Floor.organization_id == org_id,
            Floor.floor_number == payload.floor_number,
            Floor.id != floor.id
        )
        if (await db.execute(dup_query)).scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Floor #{payload.floor_number} already exists in this chamber."
            )
        floor.floor_number = payload.floor_number

    if payload.capacity_unit is not None and payload.capacity_unit != floor.capacity_unit:
        if payload.capacity_unit != chamber.capacity_unit:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Floor capacity unit ({payload.capacity_unit.value}) must match chamber capacity unit ({chamber.capacity_unit.value})."
            )
        # Check if slots exist with current unit
        slots_count = (await db.execute(
            select(func.count()).select_from(StorageSlot).where(
                StorageSlot.floor_id == floor.id,
                StorageSlot.organization_id == org_id
            )
        )).scalar_one()
        if slots_count > 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot change floor capacity unit while storage slots exist. Delete or reassign slots first."
            )
        floor.capacity_unit = payload.capacity_unit

    if payload.capacity is not None:
        # Check 1: does new capacity exceed chamber capacity along with siblings?
        other_floors_sum = (await db.execute(
            select(func.coalesce(func.sum(Floor.capacity), Decimal('0'))).where(
                Floor.chamber_id == floor.chamber_id,
                Floor.organization_id == org_id,
                Floor.id != floor.id
            )
        )).scalar_one()
        new_chamber_floors_total = other_floors_sum + payload.capacity
        if new_chamber_floors_total > chamber.capacity:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Total floor capacity ({new_chamber_floors_total} {chamber.capacity_unit.value}) exceeds chamber capacity ({chamber.capacity} {chamber.capacity_unit.value})."
            )

        # Check 2: is new capacity less than sum of existing slots on this floor?
        slots_sum = (await db.execute(
            select(func.coalesce(func.sum(StorageSlot.capacity), Decimal('0'))).where(
                StorageSlot.floor_id == floor.id,
                StorageSlot.organization_id == org_id
            )
        )).scalar_one()
        if payload.capacity < slots_sum:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Floor capacity ({payload.capacity}) cannot be less than sum of existing slot capacities ({slots_sum})."
            )
        floor.capacity = payload.capacity

    if payload.name is not None:
        floor.name = payload.name.strip()

    await db.commit()
    await db.refresh(floor)
    return floor


async def delete_floor(
    db: AsyncSession,
    floor_id: uuid.UUID,
    org_id: uuid.UUID,
) -> None:
    """Safely delete floor only if it has no storage slots."""
    floor = await get_floor_by_id(db, floor_id, org_id)

    slots_count = (await db.execute(
        select(func.count()).select_from(StorageSlot).where(
            StorageSlot.floor_id == floor.id,
            StorageSlot.organization_id == org_id
        )
    )).scalar_one()
    if slots_count > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot delete floor '{floor.name}' because it contains {slots_count} slot(s). Delete slots first."
        )

    await db.delete(floor)
    await db.commit()


# ============================================================================
# Storage Slot Services (with Concurrency Locking on Floor)
# ============================================================================

async def get_slots_by_floor(
    db: AsyncSession,
    floor_id: uuid.UUID,
    org_id: uuid.UUID,
) -> List[StorageSlot]:
    """List all slots on a floor."""
    await get_floor_by_id(db, floor_id, org_id)

    query = (
        select(StorageSlot)
        .where(
            StorageSlot.floor_id == floor_id,
            StorageSlot.organization_id == org_id
        )
        .order_by(StorageSlot.code)
    )
    result = await db.execute(query)
    return list(result.scalars().all())


async def get_slot_by_id(
    db: AsyncSession,
    slot_id: uuid.UUID,
    org_id: uuid.UUID,
) -> StorageSlot:
    """Retrieve single storage slot ensuring tenant isolation."""
    query = select(StorageSlot).where(
        StorageSlot.id == slot_id,
        StorageSlot.organization_id == org_id
    )
    result = await db.execute(query)
    slot = result.scalar_one_or_none()
    if not slot:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Storage slot not found."
        )
    return slot


async def create_slot(
    db: AsyncSession,
    floor_id: uuid.UUID,
    org_id: uuid.UUID,
    payload: StorageSlotCreate,
) -> StorageSlot:
    """
    Create a storage slot on a floor.
    Enforces row-level lock on the parent Floor to eliminate concurrency race conditions.
    """
    # 1. Lock the parent Floor
    lock_floor_query = (
        select(Floor)
        .where(
            Floor.id == floor_id,
            Floor.organization_id == org_id
        )
        .with_for_update()
    )
    floor = (await db.execute(lock_floor_query)).scalar_one_or_none()
    if not floor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Floor not found."
        )

    # 2. Check code uniqueness on this floor
    clean_code = payload.code.strip()
    dup_query = select(StorageSlot).where(
        StorageSlot.floor_id == floor_id,
        StorageSlot.organization_id == org_id,
        StorageSlot.code == clean_code
    )
    if (await db.execute(dup_query)).scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Storage slot with code '{clean_code}' already exists on this floor."
        )

    # 3. Validate and resolve capacity unit
    target_unit = payload.capacity_unit or floor.capacity_unit
    if target_unit != floor.capacity_unit:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Slot capacity unit ({target_unit.value}) must match floor capacity unit ({floor.capacity_unit.value})."
        )

    # 4. Status restriction
    if payload.status not in MANUAL_ALLOWED_SLOT_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Status '{payload.status.value}' cannot be manually assigned."
        )

    # 5. Check total slot capacity against floor capacity
    slots_sum = (await db.execute(
        select(func.coalesce(func.sum(StorageSlot.capacity), Decimal('0'))).where(
            StorageSlot.floor_id == floor_id,
            StorageSlot.organization_id == org_id
        )
    )).scalar_one()

    new_total = slots_sum + payload.capacity
    if new_total > floor.capacity:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Total slot capacity ({new_total} {target_unit.value}) exceeds floor capacity ({floor.capacity} {floor.capacity_unit.value})."
        )

    slot = StorageSlot(
        organization_id=org_id,
        floor_id=floor_id,
        name=payload.name.strip(),
        code=clean_code,
        capacity=payload.capacity,
        capacity_unit=target_unit,
        status=payload.status,
    )
    db.add(slot)
    await db.commit()
    await db.refresh(slot)
    return slot


async def update_slot(
    db: AsyncSession,
    slot_id: uuid.UUID,
    org_id: uuid.UUID,
    payload: StorageSlotUpdate,
) -> StorageSlot:
    """Update storage slot with concurrency locking on floor and inventory checks."""
    slot = await get_slot_by_id(db, slot_id, org_id)

    # Acquire lock on parent Floor
    lock_floor_query = (
        select(Floor)
        .where(
            Floor.id == slot.floor_id,
            Floor.organization_id == org_id
        )
        .with_for_update()
    )
    floor = (await db.execute(lock_floor_query)).scalar_one()

    if payload.code is not None and payload.code.strip() != slot.code:
        clean_code = payload.code.strip()
        dup_query = select(StorageSlot).where(
            StorageSlot.floor_id == slot.floor_id,
            StorageSlot.organization_id == org_id,
            StorageSlot.code == clean_code,
            StorageSlot.id != slot.id
        )
        if (await db.execute(dup_query)).scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Storage slot with code '{clean_code}' already exists on this floor."
            )
        slot.code = clean_code

    if payload.capacity_unit is not None and payload.capacity_unit != slot.capacity_unit:
        if payload.capacity_unit != floor.capacity_unit:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Slot capacity unit ({payload.capacity_unit.value}) must match floor capacity unit ({floor.capacity_unit.value})."
            )
        # Check if active inventory exists
        inv_count = (await db.execute(
            select(func.count()).select_from(BatchLocation).where(
                BatchLocation.storage_slot_id == slot.id,
                BatchLocation.organization_id == org_id,
                BatchLocation.current_quantity > 0
            )
        )).scalar_one()
        if inv_count > 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot change slot capacity unit while inventory is stored in this slot."
            )
        slot.capacity_unit = payload.capacity_unit

    if payload.capacity is not None:
        # Check against floor capacity
        other_slots_sum = (await db.execute(
            select(func.coalesce(func.sum(StorageSlot.capacity), Decimal('0'))).where(
                StorageSlot.floor_id == slot.floor_id,
                StorageSlot.organization_id == org_id,
                StorageSlot.id != slot.id
            )
        )).scalar_one()
        new_floor_slots_total = other_slots_sum + payload.capacity
        if new_floor_slots_total > floor.capacity:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Total slot capacity ({new_floor_slots_total} {floor.capacity_unit.value}) exceeds floor capacity ({floor.capacity} {floor.capacity_unit.value})."
            )

        # Check against current physical inventory stored
        current_inv_stored = (await db.execute(
            select(func.coalesce(func.sum(BatchLocation.current_quantity), Decimal('0'))).where(
                BatchLocation.storage_slot_id == slot.id,
                BatchLocation.organization_id == org_id
            )
        )).scalar_one()
        if payload.capacity < current_inv_stored:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Slot capacity ({payload.capacity}) cannot be less than currently stored inventory ({current_inv_stored})."
            )
        slot.capacity = payload.capacity

    if payload.status is not None:
        if payload.status not in MANUAL_ALLOWED_SLOT_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Status '{payload.status.value}' cannot be manually assigned."
            )
        if payload.status in {SlotStatus.MAINTENANCE, SlotStatus.INACTIVE}:
            # Cannot set to MAINTENANCE or INACTIVE if active inventory is present
            current_inv = (await db.execute(
                select(func.coalesce(func.sum(BatchLocation.current_quantity), Decimal('0'))).where(
                    BatchLocation.storage_slot_id == slot.id,
                    BatchLocation.organization_id == org_id
                )
            )).scalar_one()
            if current_inv > 0:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Cannot set slot to {payload.status.value} while active inventory ({current_inv} {slot.capacity_unit.value}) is stored."
                )
        slot.status = payload.status

    if payload.name is not None:
        slot.name = payload.name.strip()

    await db.commit()
    await db.refresh(slot)
    return slot


async def delete_slot(
    db: AsyncSession,
    slot_id: uuid.UUID,
    org_id: uuid.UUID,
) -> None:
    """
    Safely delete storage slot only if:
    - No BatchLocation records exist
    - No Bookings reference this slot as preferred_slot
    - No StockMovement records reference this slot as source or destination
    """
    slot = await get_slot_by_id(db, slot_id, org_id)

    # 1. BatchLocation check
    batch_loc_count = (await db.execute(
        select(func.count()).select_from(BatchLocation).where(
            BatchLocation.storage_slot_id == slot.id,
            BatchLocation.organization_id == org_id
        )
    )).scalar_one()
    if batch_loc_count > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete storage slot that has associated inventory batches."
        )

    # 2. Booking check
    booking_count = (await db.execute(
        select(func.count()).select_from(Booking).where(
            Booking.preferred_slot_id == slot.id,
            Booking.organization_id == org_id
        )
    )).scalar_one()
    if booking_count > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete storage slot that has associated customer bookings."
        )

    # 3. StockMovement check
    movement_count = (await db.execute(
        select(func.count()).select_from(StockMovement).where(
            or_(
                StockMovement.source_slot_id == slot.id,
                StockMovement.destination_slot_id == slot.id
            ),
            StockMovement.organization_id == org_id
        )
    )).scalar_one()
    if movement_count > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete storage slot that has associated stock movement records."
        )

    await db.delete(slot)
    await db.commit()

