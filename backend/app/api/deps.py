"""Authentication and authorization dependencies for FastAPI endpoints."""
import uuid
from typing import Callable, List
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
import jwt

from app.core.config import settings
from app.core import security
from app.db.session import get_db
from app.models.organization import Organization, User
from app.models.enums import OrganizationStatus, UserRole

# HTTP Bearer scheme for JWT Access Token authentication
security_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security_scheme),
    db: AsyncSession = Depends(get_db)
) -> User:
    """
    Validate incoming JWT access token and return the authenticated User.
    Strictly verifies:
    - Token signature and expiration
    - Token type is 'access'
    - User exists and is active
    - User belongs to an active Organization
    - Derives organization context exclusively from verified token claims and DB
    """
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = credentials.credentials
    try:
        payload = security.decode_access_token(token)
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Access token has expired.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_id_str = payload.get("sub")
    org_id_str = payload.get("org_id")

    if not user_id_str or not org_id_str:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed token claims.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        user_uuid = uuid.UUID(user_id_str)
        org_uuid = uuid.UUID(org_id_str)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token identifier format.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Query user ensuring tenant isolation at query level
    query = (
        select(User)
        .options(selectinload(User.organization))
        .where(User.id == user_uuid, User.organization_id == org_uuid)
    )
    result = await db.execute(query)
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or credentials revoked.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is deactivated.",
        )

    if user.organization.status != OrganizationStatus.ACTIVE:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Organization account is not active.",
        )

    return user


async def get_current_organization(
    current_user: User = Depends(get_current_user)
) -> Organization:
    """Return the authenticated user's organization."""
    return current_user.organization


def require_roles(*allowed_roles: UserRole) -> Callable:
    """
    FastAPI dependency factory enforcing Role-Based Access Control (RBAC).
    Rejects requests with HTTP 403 Forbidden if user's role is not in allowed_roles.
    """
    async def role_checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to perform this action.",
            )
        return current_user

    return role_checker

