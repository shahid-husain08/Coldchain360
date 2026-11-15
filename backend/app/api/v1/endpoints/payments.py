import uuid
from datetime import date
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.api.deps import get_current_user
from app.models.organization import User
from app.models.enums import UserRole, PaymentReceiptStatus
from app.models.billing import PaymentReceipt, PaymentAllocation
from app.schemas.billing import (
    PaymentReceiptCreate,
    PaymentReceiptRead,
    PaymentReceiptList,
    PaymentAllocationRequest,
    PaymentAllocationRead,
    PaymentReceiptCancelRequest,
)
from app.services.payment_service import payment_service

router = APIRouter()


@router.post(
    "/receipts",
    response_model=PaymentReceiptRead,
    status_code=status.HTTP_201_CREATED,
    summary="Record Payment Receipt",
)
async def record_payment_receipt_endpoint(
    payload: PaymentReceiptCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Record an advance or ad-hoc payment receipt against a customer.
    Posts an immediate CREDIT entry to the Customer Ledger.
    Serialized on Customer Mutex row lock.
    Authorized for OWNER, WAREHOUSE_MANAGER, and STAFF.
    """
    receipt = await payment_service.record_payment_receipt(
        db=db,
        org_id=current_user.organization_id,
        payload=payload,
        user_id=current_user.id,
        user_role=current_user.role,
    )
    await db.commit()
    await db.refresh(receipt)
    return receipt


@router.get(
    "/receipts",
    response_model=PaymentReceiptList,
    summary="List Payment Receipts",
)
async def list_payment_receipts_endpoint(
    customer_id: Optional[uuid.UUID] = Query(None, description="Filter by customer"),
    status_filter: Optional[PaymentReceiptStatus] = Query(None, alias="status", description="Filter by status"),
    from_date: Optional[date] = Query(None, description="Filter payment_date >= from_date"),
    to_date: Optional[date] = Query(None, description="Filter payment_date <= to_date"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    List payment receipts with optional filters.
    Customer portal users are strictly restricted to their own customer account.
    """
    if current_user.role == UserRole.CUSTOMER:
        customer_id = current_user.customer_id
    elif current_user.role not in (UserRole.OWNER, UserRole.WAREHOUSE_MANAGER, UserRole.STAFF):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access forbidden: Insufficient permissions to view payment receipts.",
        )

    base_conditions = [PaymentReceipt.organization_id == current_user.organization_id]
    if customer_id:
        base_conditions.append(PaymentReceipt.customer_id == customer_id)
    if status_filter:
        base_conditions.append(PaymentReceipt.status == status_filter)
    if from_date:
        base_conditions.append(PaymentReceipt.payment_date >= from_date)
    if to_date:
        base_conditions.append(PaymentReceipt.payment_date <= to_date)

    count_stmt = select(func.count(PaymentReceipt.id)).where(*base_conditions)
    total = (await db.execute(count_stmt)).scalar() or 0

    stmt = (
        select(PaymentReceipt)
        .where(*base_conditions)
        .order_by(PaymentReceipt.payment_date.desc(), PaymentReceipt.created_at.desc())
        .offset(skip)
        .limit(limit)
    )
    items = (await db.execute(stmt)).scalars().all()

    return PaymentReceiptList(items=items, total=total)


@router.get(
    "/receipts/{receipt_id}",
    response_model=PaymentReceiptRead,
    summary="Get Payment Receipt Details",
)
async def get_payment_receipt_endpoint(
    receipt_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Get detailed payment receipt record.
    """
    conditions = [
        PaymentReceipt.organization_id == current_user.organization_id,
        PaymentReceipt.id == receipt_id,
    ]
    if current_user.role == UserRole.CUSTOMER:
        conditions.append(PaymentReceipt.customer_id == current_user.customer_id)

    stmt = select(PaymentReceipt).where(*conditions)
    receipt = (await db.execute(stmt)).scalar_one_or_none()
    if not receipt:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Payment receipt {receipt_id} not found.",
        )

    return receipt


@router.post(
    "/receipts/{receipt_id}/allocate",
    response_model=PaymentReceiptRead,
    summary="Allocate Payment Receipt to Invoices",
)
async def allocate_payment_receipt_endpoint(
    receipt_id: uuid.UUID,
    payload: PaymentAllocationRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Allocate payment receipt funds to one or more outstanding invoices.
    Atomically updates invoice balance_due, paid_amount, status, and receipt unallocated_amount.
    Serialized on Customer Mutex row lock.
    Authorized for OWNER, WAREHOUSE_MANAGER, and STAFF.
    """
    receipt, _ = await payment_service.allocate_payment_receipt(
        db=db,
        org_id=current_user.organization_id,
        receipt_id=receipt_id,
        payload=payload,
        user_id=current_user.id,
        user_role=current_user.role,
    )
    await db.commit()
    await db.refresh(receipt)
    return receipt


@router.get(
    "/receipts/{receipt_id}/allocations",
    response_model=List[PaymentAllocationRead],
    summary="List Allocations for Payment Receipt",
)
async def list_receipt_allocations_endpoint(
    receipt_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    List invoice settlement allocations made from this payment receipt.
    """
    conditions = [
        PaymentReceipt.organization_id == current_user.organization_id,
        PaymentReceipt.id == receipt_id,
    ]
    if current_user.role == UserRole.CUSTOMER:
        conditions.append(PaymentReceipt.customer_id == current_user.customer_id)

    stmt_rcpt = select(PaymentReceipt).where(*conditions)
    receipt = (await db.execute(stmt_rcpt)).scalar_one_or_none()
    if not receipt:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Payment receipt {receipt_id} not found.",
        )

    stmt_alloc = (
        select(PaymentAllocation)
        .where(
            PaymentAllocation.organization_id == current_user.organization_id,
            PaymentAllocation.payment_receipt_id == receipt_id,
        )
        .order_by(PaymentAllocation.allocated_at.asc())
    )
    allocations = (await db.execute(stmt_alloc)).scalars().all()
    return allocations


@router.post(
    "/receipts/{receipt_id}/cancel",
    response_model=PaymentReceiptRead,
    summary="Cancel Payment Receipt",
)
async def cancel_payment_receipt_endpoint(
    receipt_id: uuid.UUID,
    payload: PaymentReceiptCancelRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Cancel a payment receipt via audited compensating workflow:
    - Restores balance_due and paid_amount on all allocated invoices.
    - Reverts invoice status from PAID/PARTIALLY_PAID back to PARTIALLY_PAID or ISSUED.
    - Posts compensating DEBIT entry to the Customer Ledger.
    - Marks receipt status = CANCELLED.
    Restricted to OWNER and WAREHOUSE_MANAGER.
    """
    receipt = await payment_service.cancel_payment_receipt(
        db=db,
        org_id=current_user.organization_id,
        receipt_id=receipt_id,
        reason=payload.reason,
        user_id=current_user.id,
        user_role=current_user.role,
    )
    await db.commit()
    await db.refresh(receipt)
    return receipt

