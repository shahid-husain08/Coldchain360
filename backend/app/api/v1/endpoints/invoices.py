import uuid
from datetime import date
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.api.deps import get_current_user, require_roles
from app.models.organization import User
from app.models.enums import UserRole, InvoiceType, InvoiceStatus, InternalAdjustmentStatus
from app.models.billing import Invoice, InvoiceLine, InternalCreditAdjustment
from app.schemas.billing import (
    InvoiceResponse,
    InvoiceSummaryResponse,
    InvoiceListResponse,
    InvoiceLineResponse,
    InternalCreditAdjustmentRead,
    InternalCreditAdjustmentList,
)

router = APIRouter()

STAFF_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER, UserRole.STAFF)


@router.get(
    "/",
    response_model=InvoiceListResponse,
    summary="List Invoices and Credit Notes",
)
async def list_invoices_endpoint(
    customer_id: Optional[uuid.UUID] = Query(None, description="Filter by customer"),
    invoice_type: Optional[InvoiceType] = Query(None, description="Filter by TAX_INVOICE or CREDIT_NOTE"),
    status_filter: Optional[InvoiceStatus] = Query(None, alias="status", description="Filter by invoice status"),
    fiscal_year: Optional[str] = Query(None, description="Filter by fiscal year (e.g. 2026-27)"),
    from_date: Optional[date] = Query(None, description="Filter invoice_date >= from_date"),
    to_date: Optional[date] = Query(None, description="Filter invoice_date <= to_date"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    List issued commercial tax invoices and credit notes.
    Tenant-scoped. Customer users are strictly restricted to their own account.
    """
    if current_user.role == UserRole.CUSTOMER:
        customer_id = current_user.customer_id
    elif current_user.role not in (UserRole.OWNER, UserRole.WAREHOUSE_MANAGER, UserRole.STAFF):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access forbidden: Insufficient permissions to view invoices.",
        )

    base_conditions = [Invoice.organization_id == current_user.organization_id]
    if customer_id:
        base_conditions.append(Invoice.customer_id == customer_id)
    if invoice_type:
        base_conditions.append(Invoice.invoice_type == invoice_type)
    if status_filter:
        base_conditions.append(Invoice.status == status_filter)
    if fiscal_year:
        base_conditions.append(Invoice.invoice_number.contains(fiscal_year))
    if from_date:
        base_conditions.append(Invoice.invoice_date >= from_date)
    if to_date:
        base_conditions.append(Invoice.invoice_date <= to_date)

    count_stmt = select(func.count(Invoice.id)).where(*base_conditions)
    total = (await db.execute(count_stmt)).scalar() or 0

    stmt = (
        select(Invoice)
        .where(*base_conditions)
        .order_by(Invoice.issued_at.desc())
        .offset(skip)
        .limit(limit)
    )
    invoices = (await db.execute(stmt)).scalars().all()
    return InvoiceListResponse(items=invoices, total=total)


@router.get(
    "/credit-notes",
    response_model=InvoiceListResponse,
    summary="List Statutory Credit Notes",
)
async def list_credit_notes_endpoint(
    customer_id: Optional[uuid.UUID] = Query(None, description="Filter by customer"),
    status_filter: Optional[InvoiceStatus] = Query(None, alias="status", description="Filter by status"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Convenience endpoint listing only statutory Credit Notes issued under Section 34 CGST Act.
    """
    return await list_invoices_endpoint(
        customer_id=customer_id,
        invoice_type=InvoiceType.CREDIT_NOTE,
        status_filter=status_filter,
        fiscal_year=None,
        from_date=None,
        to_date=None,
        skip=skip,
        limit=limit,
        current_user=current_user,
        db=db,
    )


@router.get(
    "/internal-adjustments",
    response_model=InternalCreditAdjustmentList,
    summary="List Internal Credit Adjustments (AUD-3-01)",
)
async def list_internal_adjustments_endpoint(
    customer_id: Optional[uuid.UUID] = Query(None, description="Filter by customer"),
    status_filter: Optional[InternalAdjustmentStatus] = Query(None, alias="status", description="Filter by adjustment status"),
    from_date: Optional[date] = Query(None, description="Filter created_at date >= from_date"),
    to_date: Optional[date] = Query(None, description="Filter created_at date <= to_date"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    List non-statutory internal credit adjustments pending CA reconciliation or resolved.
    These are strictly distinct from statutory GST credit notes.
    """
    if current_user.role == UserRole.CUSTOMER:
        customer_id = current_user.customer_id
    elif current_user.role not in (UserRole.OWNER, UserRole.WAREHOUSE_MANAGER, UserRole.STAFF):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access forbidden: Insufficient permissions to view credit adjustments.",
        )

    base_conditions = [InternalCreditAdjustment.organization_id == current_user.organization_id]
    if customer_id:
        base_conditions.append(InternalCreditAdjustment.customer_id == customer_id)
    if status_filter:
        base_conditions.append(InternalCreditAdjustment.status == status_filter)
    if from_date:
        base_conditions.append(func.date(InternalCreditAdjustment.created_at) >= from_date)
    if to_date:
        base_conditions.append(func.date(InternalCreditAdjustment.created_at) <= to_date)

    count_stmt = select(func.count(InternalCreditAdjustment.id)).where(*base_conditions)
    total = (await db.execute(count_stmt)).scalar() or 0

    stmt = (
        select(InternalCreditAdjustment)
        .where(*base_conditions)
        .order_by(InternalCreditAdjustment.created_at.desc())
        .offset(skip)
        .limit(limit)
    )
    items = (await db.execute(stmt)).scalars().all()
    return InternalCreditAdjustmentList(items=items, total=total)


@router.get(
    "/internal-adjustments/{adjustment_id}",
    response_model=InternalCreditAdjustmentRead,
    summary="Get Internal Credit Adjustment Details",
)
async def get_internal_adjustment_endpoint(
    adjustment_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Get detailed information for a specific internal credit adjustment.
    """
    conditions = [
        InternalCreditAdjustment.organization_id == current_user.organization_id,
        InternalCreditAdjustment.id == adjustment_id,
    ]
    if current_user.role == UserRole.CUSTOMER:
        conditions.append(InternalCreditAdjustment.customer_id == current_user.customer_id)

    stmt = select(InternalCreditAdjustment).where(*conditions)
    ica = (await db.execute(stmt)).scalar_one_or_none()
    if not ica:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Internal credit adjustment {adjustment_id} not found in this organization.",
        )

    return ica


@router.get(
    "/{invoice_id}",
    response_model=InvoiceResponse,
    summary="Get Invoice Details",
)
async def get_invoice_endpoint(
    invoice_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Get full official Tax Invoice or Credit Note details including frozen tax snapshots
    and all line items.
    """
    conditions = [
        Invoice.organization_id == current_user.organization_id,
        Invoice.id == invoice_id,
    ]
    if current_user.role == UserRole.CUSTOMER:
        conditions.append(Invoice.customer_id == current_user.customer_id)

    stmt = (
        select(Invoice)
        .options(selectinload(Invoice.lines))
        .where(*conditions)
    )
    invoice = (await db.execute(stmt)).scalar_one_or_none()
    if not invoice:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Invoice {invoice_id} not found in this organization.",
        )

    return invoice


@router.get(
    "/{invoice_id}/lines",
    response_model=List[InvoiceLineResponse],
    summary="Get Invoice Line Items",
)
async def get_invoice_lines_endpoint(
    invoice_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Get itemized line snapshots for an issued invoice.
    """
    conditions = [
        Invoice.organization_id == current_user.organization_id,
        Invoice.id == invoice_id,
    ]
    if current_user.role == UserRole.CUSTOMER:
        conditions.append(Invoice.customer_id == current_user.customer_id)

    stmt_inv = select(Invoice.customer_id).where(*conditions)
    res = (await db.execute(stmt_inv)).one_or_none()
    if not res:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Invoice {invoice_id} not found in this organization.",
        )

    stmt_lines = (
        select(InvoiceLine)
        .where(
            InvoiceLine.organization_id == current_user.organization_id,
            InvoiceLine.invoice_id == invoice_id,
        )
        .order_by(InvoiceLine.line_number.asc())
    )
    lines = (await db.execute(stmt_lines)).scalars().all()
    return lines

