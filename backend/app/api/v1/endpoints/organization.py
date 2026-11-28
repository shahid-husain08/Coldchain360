import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models.organization import User
from app.models.enums import UserRole
from app.schemas.commercial import (
    OrganizationBillingProfileRead,
    OrganizationBillingProfileUpdate,
)
from app.services import commercial_service
from app.utils.tax import mask_bank_account

SYSTEM_ORG_ID = uuid.UUID('00000000-0000-0000-0000-000000000001')

router = APIRouter()


@router.get(
    "/billing-profile",
    response_model=OrganizationBillingProfileRead,
    summary="Get Organization Commercial & Tax Profile",
)
async def get_org_billing_profile(
    current_user: User = Depends(require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER)),
    db: AsyncSession = Depends(get_db),
):
    """
    Retrieve commercial tax profile (GSTIN, PAN, State Code, registered address, banking details).
    Accessible to OWNER and WAREHOUSE_MANAGER. Bank account is masked for WAREHOUSE_MANAGER.
    """
    if current_user.organization_id == SYSTEM_ORG_ID:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="The platform SYSTEM organization cannot be managed as a tenant."
        )
    org = await commercial_service.get_organization_billing_profile(
        db=db,
        org_id=current_user.organization_id,
    )
    profile = OrganizationBillingProfileRead.model_validate(org)
    if current_user.role != UserRole.OWNER:
        profile.bank_account_number = mask_bank_account(org.bank_account_number)
    return profile


@router.patch(
    "/billing-profile",
    response_model=OrganizationBillingProfileRead,
    summary="Update Organization Commercial & Tax Profile",
)
async def update_org_billing_profile(
    data: OrganizationBillingProfileUpdate,
    current_user: User = Depends(require_roles(UserRole.OWNER)),
    db: AsyncSession = Depends(get_db),
):
    """
    Update organization commercial tax and banking profile.
    Restricted to OWNER role only.
    """
    if current_user.organization_id == SYSTEM_ORG_ID:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="The platform SYSTEM organization cannot be managed as a tenant."
        )
    return await commercial_service.update_organization_billing_profile(
        db=db,
        org_id=current_user.organization_id,
        data=data,
    )
