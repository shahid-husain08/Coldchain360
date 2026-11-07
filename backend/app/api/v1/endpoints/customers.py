import uuid
from typing import Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.api.deps import get_current_user, require_roles
from app.models.organization import User
from app.models.enums import UserRole, CustomerType
from app.schemas.customer import (
    CustomerCreate,
    CustomerUpdate,
    CustomerResponse,
    CustomerListResponse,
)
from app.services import customer_service, commercial_service
from app.schemas.commercial import (
    CustomerBillingProfileRead,
    CustomerBillingProfileUpdate,
)

router = APIRouter()

READ_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER, UserRole.STAFF)
WRITE_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER)


# ============================================================================
# Customer Management Endpoints
# ============================================================================

@router.post(
    "",
    response_model=CustomerResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new customer",
    description="Register a new customer account (Farmer, Trader, Business, or Other). Scoped to the organization.",
)
async def create_customer_endpoint(
    payload: CustomerCreate,
    current_user: User = Depends(WRITE_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Register a new customer. Customer code is auto-generated if omitted."""
    return await customer_service.create_customer(db, current_user.organization_id, payload)


@router.get(
    "",
    response_model=CustomerListResponse,
    summary="List and search customers",
    description="Retrieve paginated list of customers with search and filtering. Scoped strictly to the caller's organization.",
)
async def list_customers_endpoint(
    search: Optional[str] = Query(None, description="Search substring in name, customer code, phone, or village"),
    customer_type: Optional[CustomerType] = Query(None, description="Filter by customer classification type"),
    is_active: Optional[bool] = Query(None, description="Filter by active status"),
    limit: int = Query(20, ge=1, le=100, description="Page size limit"),
    offset: int = Query(0, ge=0, description="Offset index for pagination"),
    current_user: User = Depends(READ_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """List, search, filter, and paginate organization customers."""
    items, total = await customer_service.get_customers(
        db,
        current_user.organization_id,
        search=search,
        customer_type=customer_type,
        is_active=is_active,
        limit=limit,
        offset=offset,
    )
    return CustomerListResponse(items=items, total=total, limit=limit, offset=offset)


@router.get(
    "/{id}",
    response_model=CustomerResponse,
    summary="Get customer details",
    description="Retrieve full profile for a customer by UUID. Returns 404 if not found or belongs to another organization.",
)
async def get_customer_endpoint(
    id: uuid.UUID,
    current_user: User = Depends(READ_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Fetch customer details by ID."""
    return await customer_service.get_customer_by_id(db, id, current_user.organization_id)


@router.patch(
    "/{id}",
    response_model=CustomerResponse,
    summary="Update customer profile",
    description="Update profile attributes. Disallows deactivation if active bookings or stock holdings exist.",
)
async def update_customer_endpoint(
    id: uuid.UUID,
    payload: CustomerUpdate,
    current_user: User = Depends(WRITE_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Partially update customer profile."""
    return await customer_service.update_customer(db, id, current_user.organization_id, payload)


@router.delete(
    "/{id}",
    response_model=CustomerResponse,
    summary="Safely deactivate customer",
    description="Soft-deactivates the customer. Prevented with 409 Conflict if active bookings or active stock exist.",
)
async def deactivate_customer_endpoint(
    id: uuid.UUID,
    current_user: User = Depends(WRITE_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Safely deactivate a customer account."""
    return await customer_service.deactivate_customer(db, id, current_user.organization_id)


# ============================================================================
# Customer Billing Profile Endpoints
# ============================================================================

@router.get(
    "/{customer_id}/billing-profile",
    response_model=CustomerBillingProfileRead,
    summary="Get Customer Commercial & Tax Profile",
)
async def get_customer_billing_profile_endpoint(
    customer_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Fetch customer commercial billing profile.
    CUSTOMER role is strictly sandboxed to their own customer ID.
    Internal roles (OWNER, WAREHOUSE_MANAGER, STAFF) can access any customer in the organization.
    """
    return await commercial_service.get_customer_billing_profile(
        db=db,
        org_id=current_user.organization_id,
        customer_id=customer_id,
        current_user=current_user,
    )


@router.patch(
    "/{customer_id}/billing-profile",
    response_model=CustomerBillingProfileRead,
    summary="Update Customer Commercial & Tax Profile",
)
async def update_customer_billing_profile_endpoint(
    customer_id: uuid.UUID,
    payload: CustomerBillingProfileUpdate,
    current_user: User = Depends(WRITE_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """
    Update customer commercial billing profile (GSTIN, PAN, State Code, billing address, credit days).
    Restricted to OWNER and WAREHOUSE_MANAGER.
    """
    return await commercial_service.update_customer_billing_profile(
        db=db,
        org_id=current_user.organization_id,
        customer_id=customer_id,
        data=payload,
        current_user=current_user,
    )
