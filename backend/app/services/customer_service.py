import uuid
from typing import List, Optional, Tuple
from fastapi import HTTPException, status
from sqlalchemy import select, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.organization import Organization
from app.models.customer import Customer
from app.models.booking import Booking
from app.models.inventory import InventoryBatch
from app.models.enums import CustomerStatus, CustomerType, BookingStatus, BatchStatus
from app.schemas.customer import CustomerCreate, CustomerUpdate


# Active booking statuses that block customer deactivation
ACTIVE_BOOKING_STATUSES = [
    BookingStatus.PENDING,
    BookingStatus.CONFIRMED,
    BookingStatus.PARTIALLY_RECEIVED,
]


async def generate_unique_customer_code(db: AsyncSession, org_id: uuid.UUID) -> str:
    """
    Generate an incremental, collision-free customer code scoped to the organization.
    Format: CUST-0001, CUST-0002...
    Expects caller to hold lock or safely verify candidate existence.
    """
    count_query = select(func.count()).select_from(Customer).where(Customer.organization_id == org_id)
    count = (await db.execute(count_query)).scalar_one()

    candidate_idx = count + 1
    for _ in range(100):
        candidate_code = f"CUST-{candidate_idx:04d}"
        check_query = select(Customer.id).where(
            Customer.organization_id == org_id,
            Customer.code == candidate_code
        )
        existing = (await db.execute(check_query)).scalar_one_or_none()
        if not existing:
            return candidate_code
        candidate_idx += 1

    # Fallback with random hex suffix
    return f"CUST-{uuid.uuid4().hex[:6].upper()}"


async def create_customer(
    db: AsyncSession,
    org_id: uuid.UUID,
    payload: CustomerCreate,
) -> Customer:
    """
    Create a new customer account scoped to the authenticated organization.
    Locks parent Organization row to eliminate concurrent code generation race conditions.
    """
    # 1. Lock the parent Organization row for update to serialize auto-code generation
    lock_org_query = select(Organization).where(Organization.id == org_id).with_for_update()
    org = (await db.execute(lock_org_query)).scalar_one_or_none()
    if not org:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization not found."
        )

    # 2. Determine and validate code
    if payload.code:
        clean_code = payload.code.strip().upper()
        dup_query = select(Customer).where(
            Customer.organization_id == org_id,
            Customer.code == clean_code
        )
        if (await db.execute(dup_query)).scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Customer with code '{clean_code}' already exists in your organization."
            )
        code = clean_code
    else:
        code = await generate_unique_customer_code(db, org_id)

    customer = Customer(
        organization_id=org_id,
        code=code,
        name=payload.name.strip(),
        customer_type=payload.customer_type,
        phone=payload.phone,
        alternate_phone=payload.alternate_phone,
        email=payload.email,
        address=payload.address.strip() if payload.address else None,
        village=payload.village,
        taluka=payload.taluka,
        district=payload.district,
        state=payload.state,
        pincode=payload.pincode,
        tax_id=payload.tax_id,
        notes=payload.notes.strip() if payload.notes else None,
        is_active=True,
        status=CustomerStatus.ACTIVE,
    )
    db.add(customer)

    try:
        await db.commit()
        await db.refresh(customer)
        return customer
    except IntegrityError as exc:
        await db.rollback()
        err_msg = str(exc).lower()
        if "uq_customers_org_code" in err_msg or "duplicate key" in err_msg:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Customer with code '{code}' already exists in your organization."
            )
        raise


async def get_customers(
    db: AsyncSession,
    org_id: uuid.UUID,
    search: Optional[str] = None,
    customer_type: Optional[CustomerType] = None,
    is_active: Optional[bool] = None,
    limit: int = 20,
    offset: int = 0,
) -> Tuple[List[Customer], int]:
    """
    Search, filter, and paginate customers within the organization.
    Supports case-insensitive search by name, code, or phone.
    """
    base_query = select(Customer).where(Customer.organization_id == org_id)

    if customer_type is not None:
        base_query = base_query.where(Customer.customer_type == customer_type)

    if is_active is not None:
        base_query = base_query.where(Customer.is_active == is_active)

    if search:
        search_pattern = f"%{search.strip()}%"
        base_query = base_query.where(
            or_(
                Customer.name.ilike(search_pattern),
                Customer.code.ilike(search_pattern),
                Customer.phone.ilike(search_pattern),
                Customer.village.ilike(search_pattern),
            )
        )

    # Count total matching rows
    count_query = select(func.count()).select_from(base_query.subquery())
    total = (await db.execute(count_query)).scalar_one()

    # Apply stable ordering and pagination
    data_query = (
        base_query
        .order_by(Customer.name.asc(), Customer.created_at.desc(), Customer.id.asc())
        .limit(limit)
        .offset(offset)
    )
    result = await db.execute(data_query)
    customers = list(result.scalars().all())

    return customers, total


async def get_customer_by_id(
    db: AsyncSession,
    customer_id: uuid.UUID,
    org_id: uuid.UUID,
) -> Customer:
    """Retrieve customer by ID strictly scoped to the organization."""
    query = select(Customer).where(
        Customer.id == customer_id,
        Customer.organization_id == org_id
    )
    result = await db.execute(query)
    customer = result.scalar_one_or_none()
    if not customer:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Customer not found."
        )
    return customer


async def check_active_customer_commitments(
    db: AsyncSession,
    customer_id: uuid.UUID,
    org_id: uuid.UUID,
    customer_name: str,
) -> None:
    """Verify that no active bookings or active stored inventory exist before deactivation."""
    # 1. Check active unexpired bookings
    from datetime import datetime, timezone
    now_utc = datetime.now(timezone.utc)
    active_bookings_count = (await db.execute(
        select(func.count()).select_from(Booking).where(
            Booking.customer_id == customer_id,
            Booking.organization_id == org_id,
            Booking.status.in_(ACTIVE_BOOKING_STATUSES),
            or_(Booking.expires_at.is_(None), Booking.expires_at > now_utc),
        )
    )).scalar_one()
    if active_bookings_count > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot deactivate customer '{customer_name}' because {active_bookings_count} active booking(s) exist. Complete or cancel active bookings first."
        )

    # 2. Check active inventory batches
    active_batches_count = (await db.execute(
        select(func.count()).select_from(InventoryBatch).where(
            InventoryBatch.customer_id == customer_id,
            InventoryBatch.organization_id == org_id,
            InventoryBatch.status == BatchStatus.ACTIVE,
            InventoryBatch.current_quantity > 0
        )
    )).scalar_one()
    if active_batches_count > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot deactivate customer '{customer_name}' because active inventory ({active_batches_count} batch(es)) is stored. Dispatch or deplete stored batches first."
        )


async def update_customer(
    db: AsyncSession,
    customer_id: uuid.UUID,
    org_id: uuid.UUID,
    payload: CustomerUpdate,
) -> Customer:
    """Update customer details with code uniqueness and referential deactivation checks."""
    customer = await get_customer_by_id(db, customer_id, org_id)

    # Update code if provided
    if payload.code is not None and payload.code.strip().upper() != customer.code:
        clean_code = payload.code.strip().upper()
        dup_query = select(Customer).where(
            Customer.organization_id == org_id,
            Customer.code == clean_code,
            Customer.id != customer.id
        )
        if (await db.execute(dup_query)).scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Customer with code '{clean_code}' already exists in your organization."
            )
        customer.code = clean_code

    # Deactivation check if is_active is toggled to False
    if payload.is_active is False and customer.is_active is True:
        await check_active_customer_commitments(db, customer.id, org_id, customer.name)
        customer.is_active = False
        customer.status = CustomerStatus.INACTIVE
    elif payload.is_active is True and customer.is_active is False:
        customer.is_active = True
        customer.status = CustomerStatus.ACTIVE

    if payload.name is not None:
        customer.name = payload.name.strip()
    if payload.customer_type is not None:
        customer.customer_type = payload.customer_type
    if payload.phone is not None:
        customer.phone = payload.phone
    if payload.alternate_phone is not None:
        customer.alternate_phone = payload.alternate_phone
    if payload.email is not None:
        customer.email = payload.email
    if payload.address is not None:
        customer.address = payload.address.strip() if payload.address else None
    if payload.village is not None:
        customer.village = payload.village
    if payload.taluka is not None:
        customer.taluka = payload.taluka
    if payload.district is not None:
        customer.district = payload.district
    if payload.state is not None:
        customer.state = payload.state
    if payload.pincode is not None:
        customer.pincode = payload.pincode
    if payload.tax_id is not None:
        customer.tax_id = payload.tax_id
    if payload.notes is not None:
        customer.notes = payload.notes.strip() if payload.notes else None

    try:
        await db.commit()
        await db.refresh(customer)
        return customer
    except IntegrityError as exc:
        await db.rollback()
        err_msg = str(exc).lower()
        if "uq_customers_org_code" in err_msg or "duplicate key" in err_msg:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Customer code conflict detected."
            )
        raise


async def deactivate_customer(
    db: AsyncSession,
    customer_id: uuid.UUID,
    org_id: uuid.UUID,
) -> Customer:
    """
    Safely deactivate customer.
    Enforces referential guard: rejects if active bookings or stored inventory batches exist.
    """
    customer = await get_customer_by_id(db, customer_id, org_id)

    # Check active commitments
    await check_active_customer_commitments(db, customer.id, org_id, customer.name)

    customer.is_active = False
    customer.status = CustomerStatus.INACTIVE
    await db.commit()
    await db.refresh(customer)
    return customer
