"""
Financial Reporting Endpoints for Phase 4C.3.4 & Stage D.
"""

import uuid
from datetime import date
from typing import Optional, Union
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.api.deps import get_current_user
from app.models.organization import User
from app.models.enums import UserRole
from app.schemas.billing import (
    CustomerStatementResponse,
    CustomerReceivablesResponse,
    OrganizationReceivablesSummary,
    FinancialReconciliationReport,
)
from app.services.financial_reporting_service import financial_reporting_service
from app.core.rate_limiter import check_export_rate_limit

router = APIRouter()


@router.get(
    "/statement",
    response_model=CustomerStatementResponse,
    summary="Customer Financial Statement",
)
async def get_customer_statement_endpoint(
    customer_id: Optional[uuid.UUID] = Query(None, description="Target customer ID"),
    from_date: date = Query(..., description="Statement period start date"),
    to_date: date = Query(..., description="Statement period end date"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Get customer ledger statement with opening balance, chronological transactions,
    itemized debits/credits, and closing balance.
    Customer portal users are strictly restricted to their own account.
    """
    if current_user.role == UserRole.CUSTOMER:
        target_customer_id = current_user.customer_id
    else:
        if not customer_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="customer_id query parameter is required for staff users.",
            )
        target_customer_id = customer_id

    return await financial_reporting_service.get_customer_statement(
        db=db,
        org_id=current_user.organization_id,
        customer_id=target_customer_id,
        from_date=from_date,
        to_date=to_date,
        user_role=current_user.role,
        user_customer_id=current_user.customer_id,
    )


@router.get(
    "/statement/export",
    summary="Export Customer Financial Statement CSV",
)
async def export_customer_statement_endpoint(
    customer_id: Optional[uuid.UUID] = Query(None, description="Target customer ID"),
    from_date: date = Query(..., description="Statement period start date"),
    to_date: date = Query(..., description="Statement period end date"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    _rate_limit: None = Depends(check_export_rate_limit),
):
    """
    Stream customer financial statement as CSV.
    """
    if current_user.role == UserRole.CUSTOMER:
        target_customer_id = current_user.customer_id
    else:
        if not customer_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="customer_id query parameter is required for staff users.",
            )
        target_customer_id = customer_id

    statement = await financial_reporting_service.get_customer_statement(
        db=db,
        org_id=current_user.organization_id,
        customer_id=target_customer_id,
        from_date=from_date,
        to_date=to_date,
        user_role=current_user.role,
        user_customer_id=current_user.customer_id,
    )

    filename = f"statement_{statement.customer_name}_{from_date}_{to_date}.csv"
    generator = financial_reporting_service.stream_customer_statement_csv(statement)
    return StreamingResponse(
        generator,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/receivables",
    response_model=Union[CustomerReceivablesResponse, OrganizationReceivablesSummary],
    summary="Accounts Receivable & Aging Report",
)
async def get_receivables_endpoint(
    customer_id: Optional[uuid.UUID] = Query(None, description="Filter by customer ID"),
    as_of_date: Optional[date] = Query(None, description="Evaluation date (default: today)"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Get Accounts Receivable aging analysis.
    If customer_id provided or if caller is a customer, returns itemized customer report.
    Otherwise returns organization-wide summary report.
    """
    eval_date = as_of_date or date.today()

    if current_user.role == UserRole.CUSTOMER:
        return await financial_reporting_service.get_customer_receivables(
            db=db,
            org_id=current_user.organization_id,
            customer_id=current_user.customer_id,
            as_of_date=eval_date,
            user_role=current_user.role,
            user_customer_id=current_user.customer_id,
        )

    if customer_id:
        return await financial_reporting_service.get_customer_receivables(
            db=db,
            org_id=current_user.organization_id,
            customer_id=customer_id,
            as_of_date=eval_date,
            user_role=current_user.role,
            user_customer_id=current_user.customer_id,
        )

    return await financial_reporting_service.get_organization_receivables_summary(
        db=db,
        org_id=current_user.organization_id,
        as_of_date=eval_date,
        user_role=current_user.role,
    )


@router.get(
    "/receivables/export",
    summary="Export Accounts Receivable Aging CSV",
)
async def export_receivables_endpoint(
    as_of_date: Optional[date] = Query(None, description="Evaluation date (default: today)"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    _rate_limit: None = Depends(check_export_rate_limit),
):
    """
    Stream organization-wide Accounts Receivable Aging report as CSV.
    Restricted to OWNER, WAREHOUSE_MANAGER, and STAFF.
    """
    eval_date = as_of_date or date.today()
    summary = await financial_reporting_service.get_organization_receivables_summary(
        db=db,
        org_id=current_user.organization_id,
        as_of_date=eval_date,
        user_role=current_user.role,
    )
    filename = f"receivables_aging_{eval_date}.csv"
    generator = financial_reporting_service.stream_receivables_csv(summary)
    return StreamingResponse(
        generator,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/reconciliation",
    response_model=FinancialReconciliationReport,
    summary="Run Automated Financial Reconciliation Audit",
)
async def run_financial_reconciliation_endpoint(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Run automated multi-point financial integrity audit:
    - Invoices tax and line totals reconciliation
    - Payment receipt allocation integrity
    - Customer ledger running balance and polarity verification
    Restricted to OWNER, WAREHOUSE_MANAGER, and STAFF.
    """
    return await financial_reporting_service.run_financial_reconciliation(
        db=db,
        org_id=current_user.organization_id,
        user_role=current_user.role,
    )

