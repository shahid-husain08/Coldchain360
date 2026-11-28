"""
ColdChain360 — User Management & RBAC Service
============================================
Handles user registration, permanent registration ID generation, tenant isolation,
pre-validation authorization checks, and concurrency-safe status management.
"""
import uuid
from datetime import datetime, timezone
from typing import List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import select, func, update, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import security
from app.models.organization import Organization, User
from app.models.customer import Customer
from app.models.refresh_session import RefreshSession
from app.models.enums import UserRole, OrganizationStatus
from app.schemas.user import UserCreate

SYSTEM_ORG_ID = uuid.UUID('00000000-0000-0000-0000-000000000001')
SUPER_ADMIN_MUTEX_ID = 3600001


async def _generate_next_registration_id(db: AsyncSession) -> str:
    """Generate the next unique registration ID using sequence or fallback."""
    is_postgres = False
    try:
        bind = db.get_bind()
        if bind and bind.dialect.name == "postgresql":
            is_postgres = True
    except Exception:
        is_postgres = True

    if is_postgres:
        seq_val = await db.scalar(select(func.nextval('user_registration_id_seq')))
    else:
        # SQLite / in-memory test fallback
        count = await db.scalar(select(func.count()).select_from(User)) or 0
        seq_val = count + 1

    return f"CC360-USR-{seq_val:06d}"


async def create_user(
    db: AsyncSession,
    payload: UserCreate,
    current_user: User,
) -> User:
    """
    Register a new user with strict pre-validation authorization checks.
    """
    # -------------------------------------------------------------------------
    # 1. Preemptive Authorization Checks (Prior to role-specific validation)
    # -------------------------------------------------------------------------
    if current_user.role not in (UserRole.SUPER_ADMIN, UserRole.OWNER):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to register users.",
        )

    # OWNER caller rules
    if current_user.role == UserRole.OWNER:
        if payload.role == UserRole.SUPER_ADMIN:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Owners do not have permission to register Super Admin accounts.",
            )
        if payload.role == UserRole.OWNER:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Owners do not have permission to register Owner accounts.",
            )
        if payload.organization_id is not None and payload.organization_id != current_user.organization_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Owners cannot create users for other organizations.",
            )
        target_org_id = current_user.organization_id

    # SUPER_ADMIN caller rules
    elif current_user.role == UserRole.SUPER_ADMIN:
        if payload.role == UserRole.SUPER_ADMIN:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Super Admin accounts cannot be created via the API. Use the secure CLI bootstrap command.",
            )
        if payload.organization_id is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Target organization_id is required when creating tenant accounts.",
            )
        if payload.organization_id == SYSTEM_ORG_ID:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Tenant users cannot be created in the platform SYSTEM organization.",
            )
        target_org_id = payload.organization_id

    # -------------------------------------------------------------------------
    # 2. Target Organization Verification
    # -------------------------------------------------------------------------
    org_res = await db.execute(
        select(Organization).where(Organization.id == target_org_id)
    )
    target_org = org_res.scalar_one_or_none()
    if not target_org:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Target organization does not exist.",
        )
    if target_org.status != OrganizationStatus.ACTIVE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Target organization is not active.",
        )

    # -------------------------------------------------------------------------
    # 3. Role-Specific Payload Validation
    # -------------------------------------------------------------------------
    if payload.role == UserRole.CUSTOMER:
        if not payload.customer_id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Customer association (customer_id) is mandatory when creating CUSTOMER accounts.",
            )
        cust_res = await db.execute(
            select(Customer).where(
                Customer.id == payload.customer_id,
                Customer.organization_id == target_org_id,
            )
        )
        customer = cust_res.scalar_one_or_none()
        if not customer:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Specified customer does not exist in target organization.",
            )
    else:
        # Non-customer roles must not have customer_id assigned
        if payload.customer_id is not None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="customer_id must be null for non-customer roles.",
            )

    # -------------------------------------------------------------------------
    # 4. Email Uniqueness within Target Organization
    # -------------------------------------------------------------------------
    normalized_email = payload.email.strip().lower()
    existing_user_res = await db.execute(
        select(User).where(
            User.organization_id == target_org_id,
            User.email == normalized_email,
        )
    )
    if existing_user_res.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A user with email '{normalized_email}' already exists in this organization.",
        )

    # -------------------------------------------------------------------------
    # 5. Password Validation & Argon2id Hashing
    # -------------------------------------------------------------------------
    try:
        security.validate_password_complexity(payload.password)
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(err),
        )
    password_hash = security.hash_password(payload.password)

    # -------------------------------------------------------------------------
    # 6. Allocation of Permanent Registration ID & Persistence
    # -------------------------------------------------------------------------
    registration_id = await _generate_next_registration_id(db)

    new_user = User(
        id=uuid.uuid4(),
        organization_id=target_org_id,
        email=normalized_email,
        password_hash=password_hash,
        full_name=payload.full_name.strip(),
        role=payload.role,
        is_active=True,
        customer_id=payload.customer_id if payload.role == UserRole.CUSTOMER else None,
        registration_id=registration_id,
    )

    db.add(new_user)
    await db.commit()
    await db.refresh(new_user)

    return new_user


async def list_users(
    db: AsyncSession,
    current_user: User,
    search: Optional[str] = None,
    role: Optional[UserRole] = None,
    is_active: Optional[bool] = None,
    organization_id: Optional[uuid.UUID] = None,
    skip: int = 0,
    limit: int = 50,
) -> Tuple[List[User], int]:
    """
    List and search users with strict tenant isolation.
    """
    if current_user.role not in (UserRole.SUPER_ADMIN, UserRole.OWNER):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view user management.",
        )

    query = select(User)
    count_query = select(func.count()).select_from(User)

    # Tenant scoping
    if current_user.role == UserRole.OWNER:
        # Strictly force own organization
        query = query.where(User.organization_id == current_user.organization_id)
        count_query = count_query.where(User.organization_id == current_user.organization_id)
    elif current_user.role == UserRole.SUPER_ADMIN:
        if organization_id:
            query = query.where(User.organization_id == organization_id)
            count_query = count_query.where(User.organization_id == organization_id)
        else:
            # Exclude SYSTEM organization users by default to separate platform admins from tenant users
            query = query.where(User.organization_id != SYSTEM_ORG_ID)
            count_query = count_query.where(User.organization_id != SYSTEM_ORG_ID)

    # Search filter (name, email, registration_id)
    if search and search.strip():
        term = f"%{search.strip().lower()}%"
        search_filter = or_(
            func.lower(User.full_name).ilike(term),
            func.lower(User.email).ilike(term),
            func.lower(User.registration_id).ilike(term),
        )
        query = query.where(search_filter)
        count_query = count_query.where(search_filter)

    # Role filter
    if role:
        query = query.where(User.role == role)
        count_query = count_query.where(User.role == role)

    # Status filter
    if is_active is not None:
        query = query.where(User.is_active == is_active)
        count_query = count_query.where(User.is_active == is_active)

    total = await db.scalar(count_query) or 0

    query = query.order_by(User.created_at.desc(), User.id.desc()).offset(skip).limit(min(limit, 100))
    res = await db.execute(query)
    users = list(res.scalars().all())

    return users, total


async def get_user_by_id(
    db: AsyncSession,
    user_id: uuid.UUID,
    current_user: User,
) -> User:
    """Retrieve user details by ID with tenant isolation."""
    if current_user.role not in (UserRole.SUPER_ADMIN, UserRole.OWNER):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view user details.",
        )

    res = await db.execute(select(User).where(User.id == user_id))
    user = res.scalar_one_or_none()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found.",
        )

    # Tenant check for Owner
    if current_user.role == UserRole.OWNER and user.organization_id != current_user.organization_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found in your organization.",
        )

    return user


async def update_user_status(
    db: AsyncSession,
    user_id: uuid.UUID,
    is_active: bool,
    current_user: User,
) -> User:
    """
    Activate or deactivate a user with concurrency-safe last Super Admin protection.
    """
    if current_user.role not in (UserRole.SUPER_ADMIN, UserRole.OWNER):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to modify user status.",
        )

    # Self-deactivation prevention
    if user_id == current_user.id and not is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot deactivate your own account.",
        )

    res = await db.execute(select(User).where(User.id == user_id))
    target_user = res.scalar_one_or_none()
    if not target_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found.",
        )

    # Owner privilege checks
    if current_user.role == UserRole.OWNER:
        if target_user.organization_id != current_user.organization_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User not found in your organization.",
            )
        if target_user.role in (UserRole.OWNER, UserRole.SUPER_ADMIN):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Owners do not have permission to deactivate other Owner or Super Admin accounts.",
            )

    # Super Admin deactivation concurrency protection
    if target_user.role == UserRole.SUPER_ADMIN and not is_active:
        # Check dialect before acquiring PostgreSQL advisory lock
        try:
            bind = db.get_bind()
            if bind and bind.dialect.name == "postgresql":
                await db.execute(select(func.pg_advisory_xact_lock(SUPER_ADMIN_MUTEX_ID)))
        except Exception:
            pass

        count_query = select(func.count()).select_from(User).where(
            User.role == UserRole.SUPER_ADMIN,
            User.is_active.is_(True),
        )
        active_count = await db.scalar(count_query) or 0
        if active_count <= 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot deactivate the last active Super Admin account.",
            )

    target_user.is_active = is_active

    # When deactivating, revoke all active refresh token sessions in the same transaction
    if not is_active:
        now = datetime.now(timezone.utc)
        await db.execute(
            update(RefreshSession)
            .where(
                RefreshSession.user_id == user_id,
                RefreshSession.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )

    await db.commit()
    await db.refresh(target_user)

    return target_user
