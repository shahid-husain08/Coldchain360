import uuid
from typing import Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles
from app.db.session import get_db
from app.models.organization import User
from app.models.enums import UserRole
from app.schemas.user import UserCreate, UserRead, UserStatusUpdate, UserListResponse
from app.services import user_service

router = APIRouter()

AUTHORIZED_ROLES = require_roles(UserRole.SUPER_ADMIN, UserRole.OWNER)


@router.post(
    "",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    summary="Register New User Account",
    description="Registers an account with role-based permission validation and backend-generated unique Registration ID."
)
async def register_user_endpoint(
    payload: UserCreate,
    current_user: User = Depends(AUTHORIZED_ROLES),
    db: AsyncSession = Depends(get_db),
) -> UserRead:
    return await user_service.create_user(db=db, payload=payload, current_user=current_user)


@router.get(
    "",
    response_model=UserListResponse,
    summary="List and Search Users",
    description="Lists users with multi-tenant isolation, search by name/email/ID, and role/status filtering."
)
async def list_users_endpoint(
    search: Optional[str] = Query(None, description="Search term for name, email, or Registration ID"),
    role: Optional[UserRole] = Query(None, description="Filter by role"),
    is_active: Optional[bool] = Query(None, description="Filter by active status"),
    organization_id: Optional[uuid.UUID] = Query(None, description="Filter by organization (Super Admin only)"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    current_user: User = Depends(AUTHORIZED_ROLES),
    db: AsyncSession = Depends(get_db),
) -> UserListResponse:
    users, total = await user_service.list_users(
        db=db,
        current_user=current_user,
        search=search,
        role=role,
        is_active=is_active,
        organization_id=organization_id,
        skip=skip,
        limit=limit,
    )
    return UserListResponse(
        items=[UserRead.model_validate(u) for u in users],
        total=total,
        skip=skip,
        limit=limit,
    )


@router.get(
    "/{user_id}",
    response_model=UserRead,
    summary="Get User Details",
    description="Retrieve details of an authorized user by ID."
)
async def get_user_endpoint(
    user_id: uuid.UUID,
    current_user: User = Depends(AUTHORIZED_ROLES),
    db: AsyncSession = Depends(get_db),
) -> UserRead:
    user = await user_service.get_user_by_id(db=db, user_id=user_id, current_user=current_user)
    return UserRead.model_validate(user)


@router.patch(
    "/{user_id}/status",
    response_model=UserRead,
    summary="Toggle User Active Status",
    description="Activate or deactivate a user with concurrency-safe last Super Admin protection and refresh session revocation."
)
async def update_user_status_endpoint(
    user_id: uuid.UUID,
    payload: UserStatusUpdate,
    current_user: User = Depends(AUTHORIZED_ROLES),
    db: AsyncSession = Depends(get_db),
) -> UserRead:
    user = await user_service.update_user_status(
        db=db,
        user_id=user_id,
        is_active=payload.is_active,
        current_user=current_user,
    )
    return UserRead.model_validate(user)
