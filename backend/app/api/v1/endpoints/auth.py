import uuid
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.core import security
from app.db.session import get_db
from app.api.deps import get_current_user, require_roles
from app.models.organization import Organization, User
from app.models.refresh_session import RefreshSession
from app.models.enums import OrganizationStatus, UserRole
from app.schemas.auth import LoginRequest, TokenResponse, UserSafeProfile, MessageResponse

router = APIRouter()


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Authenticate User and Create Session",
    description="Authenticates email & password within the specified organization. Issues JWT access token and HttpOnly refresh cookie."
)
async def login(
    login_data: LoginRequest,
    response: Response,
    db: AsyncSession = Depends(get_db)
) -> TokenResponse:
    # 1. Lookup organization by code
    org_query = select(Organization).where(Organization.code == login_data.organization_code.strip())
    org_res = await db.execute(org_query)
    organization = org_res.scalar_one_or_none()

    # Generic invalid credentials message to prevent tenant or user enumeration
    generic_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid organization, email, or password.",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if not organization or organization.status != OrganizationStatus.ACTIVE:
        raise generic_error

    # 2. Lookup user within organization
    user_query = select(User).where(
        User.organization_id == organization.id,
        User.email == login_data.email.strip().lower()
    )
    user_res = await db.execute(user_query)
    user = user_res.scalar_one_or_none()

    if not user:
        raise generic_error

    # 3. Verify Argon2 password hash
    if not security.verify_password(login_data.password, user.password_hash):
        raise generic_error

    # 4. Check active status
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is deactivated.",
        )

    # 5. Issue JWT access token (15 mins)
    access_token = security.create_access_token(
        user_id=user.id,
        organization_id=organization.id,
        role=user.role.value
    )

    # 6. Issue rotating opaque refresh token (7 days) & store SHA-256 hash
    raw_refresh_token, token_hash = security.generate_opaque_refresh_token()
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)

    session = RefreshSession(
        organization_id=organization.id,
        user_id=user.id,
        token_hash=token_hash,
        family_id=uuid.uuid4(),
        expires_at=expires_at,
    )
    db.add(session)
    await db.commit()

    # 7. Set secure HttpOnly cookie
    response.set_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        value=raw_refresh_token,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        path=settings.REFRESH_COOKIE_PATH,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
    )

    return TokenResponse(
        access_token=access_token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    )


@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Rotate Refresh Token & Issue Access Token",
    description="Validates opaque refresh token from HttpOnly cookie, detects token reuse, rotates the refresh token, and issues a new access token."
)
async def refresh_token(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db)
) -> TokenResponse:
    raw_token = request.cookies.get(settings.REFRESH_COOKIE_NAME)
    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token missing from request.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token_hash = security.hash_token(raw_token)

    # Query refresh session with user and organization with row-level lock for atomic rotation
    query = (
        select(RefreshSession)
        .options(
            selectinload(RefreshSession.user),
            selectinload(RefreshSession.organization)
        )
        .where(RefreshSession.token_hash == token_hash)
        .with_for_update(of=RefreshSession)
    )
    res = await db.execute(query)
    session = res.scalar_one_or_none()

    if not session:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # REUSE DETECTION: If token was already revoked/replaced, compromise detected!
    if session.revoked_at is not None:
        # Revoke all sessions in the family immediately
        revoke_family_query = (
            update(RefreshSession)
            .where(
                RefreshSession.family_id == session.family_id,
                RefreshSession.revoked_at.is_(None)
            )
            .values(revoked_at=datetime.now(timezone.utc))
        )
        await db.execute(revoke_family_query)
        await db.commit()

        # Clear cookie
        response.delete_cookie(
            key=settings.REFRESH_COOKIE_NAME,
            path=settings.REFRESH_COOKIE_PATH
        )

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token reuse detected. All sessions in this chain have been revoked.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Check expiration
    now = datetime.now(timezone.utc)
    session_expires_at = session.expires_at.replace(tzinfo=timezone.utc) if session.expires_at.tzinfo is None else session.expires_at
    if session_expires_at <= now:
        session.revoke()
        await db.commit()
        response.delete_cookie(key=settings.REFRESH_COOKIE_NAME, path=settings.REFRESH_COOKIE_PATH)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token has expired.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Verify user and organization active status
    if not session.user.is_active or session.organization.status != OrganizationStatus.ACTIVE:
        session.revoke()
        await db.commit()
        response.delete_cookie(key=settings.REFRESH_COOKIE_NAME, path=settings.REFRESH_COOKIE_PATH)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is inactive.",
        )

    # SUCCESSFUL ROTATION:
    # 1. Generate new opaque token & hash
    new_raw_token, new_token_hash = security.generate_opaque_refresh_token()
    new_expires_at = now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)

    # 2. Revoke current session and link to replacement
    session.revoked_at = now
    session.replaced_by_hash = new_token_hash

    # 3. Create new session inheriting the same family_id
    new_session = RefreshSession(
        organization_id=session.organization_id,
        user_id=session.user_id,
        token_hash=new_token_hash,
        family_id=session.family_id,
        expires_at=new_expires_at,
    )
    db.add(new_session)
    await db.commit()

    # 4. Generate new short-lived access token
    new_access_token = security.create_access_token(
        user_id=session.user.id,
        organization_id=session.organization_id,
        role=session.user.role.value
    )

    # 5. Set rotated HttpOnly cookie
    response.set_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        value=new_raw_token,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        path=settings.REFRESH_COOKIE_PATH,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
    )

    return TokenResponse(
        access_token=new_access_token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    )


@router.post(
    "/logout",
    response_model=MessageResponse,
    summary="Revoke Active Session & Clear Cookie",
    description="Revokes the active refresh token session in the database and removes the HttpOnly cookie."
)
async def logout(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db)
) -> MessageResponse:
    raw_token = request.cookies.get(settings.REFRESH_COOKIE_NAME)
    if raw_token:
        token_hash = security.hash_token(raw_token)
        query = select(RefreshSession).where(RefreshSession.token_hash == token_hash)
        res = await db.execute(query)
        session = res.scalar_one_or_none()
        if session and session.revoked_at is None:
            session.revoke()
            await db.commit()

    # Clear HttpOnly cookie
    response.delete_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        path=settings.REFRESH_COOKIE_PATH
    )

    return MessageResponse(message="Successfully logged out.")


@router.get(
    "/me",
    response_model=UserSafeProfile,
    summary="Current User Profile",
    description="Returns the authenticated user's profile and active organization context. Requires Bearer access token."
)
async def get_me(
    current_user: User = Depends(get_current_user)
) -> UserSafeProfile:
    return UserSafeProfile.model_validate(current_user)


# --- RBAC Verification Test Routes ---

@router.get(
    "/test-owner",
    summary="Owner Guard Test",
    description="Protected endpoint restricted to OWNER role only."
)
async def test_owner_access(
    current_user: User = Depends(require_roles(UserRole.OWNER))
):
    return {"message": "Access granted to Owner", "user_id": str(current_user.id)}


@router.get(
    "/test-manager",
    summary="Manager Guard Test",
    description="Protected endpoint restricted to WAREHOUSE_MANAGER and OWNER roles."
)
async def test_manager_access(
    current_user: User = Depends(require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER))
):
    return {"message": "Access granted to Manager/Owner", "user_id": str(current_user.id)}


@router.get(
    "/test-staff",
    summary="Staff Guard Test",
    description="Protected endpoint restricted to STAFF, WAREHOUSE_MANAGER, and OWNER."
)
async def test_staff_access(
    current_user: User = Depends(require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER, UserRole.STAFF))
):
    return {"message": "Access granted to Operational Staff", "user_id": str(current_user.id)}
