import uuid
from datetime import datetime, timedelta, timezone
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession
import jwt

from app.core import security
from app.core.config import settings
import app.models as models


# --- STEP 2: Password Security Tests ---

def test_password_hashing_and_verification():
    plain = "SuperSecretPassword123!"
    hashed = security.hash_password(plain)

    # Hash is not plaintext
    assert plain not in hashed
    assert hashed.startswith("$argon2")

    # Correct password verifies
    assert security.verify_password(plain, hashed) is True

    # Incorrect password fails
    assert security.verify_password("WrongPassword!", hashed) is False
    assert security.verify_password("", hashed) is False


def test_password_length_validation():
    with pytest.raises(ValueError, match="at least 8 characters"):
        security.hash_password("short")

    with pytest.raises(ValueError, match="cannot exceed 128 characters"):
        security.hash_password("a" * 129)


# --- STEP 3: JWT Access Token Security Tests ---

def test_jwt_access_token_creation_and_decoding():
    user_id = uuid.uuid4()
    org_id = uuid.uuid4()
    token = security.create_access_token(user_id=user_id, organization_id=org_id, role="OWNER")

    payload = security.decode_access_token(token)
    assert payload["sub"] == str(user_id)
    assert payload["org_id"] == str(org_id)
    assert payload["role"] == "OWNER"
    assert payload["type"] == "access"
    assert "jti" in payload


def test_jwt_access_token_expired_rejection():
    user_id = uuid.uuid4()
    org_id = uuid.uuid4()
    expired_token = security.create_access_token(
        user_id=user_id,
        organization_id=org_id,
        role="STAFF",
        expires_delta=timedelta(seconds=-10)
    )
    with pytest.raises(jwt.ExpiredSignatureError):
        security.decode_access_token(expired_token)


def test_jwt_access_token_invalid_signature():
    user_id = uuid.uuid4()
    org_id = uuid.uuid4()
    token = security.create_access_token(user_id=user_id, organization_id=org_id, role="STAFF")
    # Tamper with token
    tampered_token = token[:-4] + "abcd"
    with pytest.raises(jwt.PyJWTError):
        security.decode_access_token(tampered_token)


def test_jwt_access_token_wrong_type():
    now = datetime.now(timezone.utc)
    # Token with wrong type 'refresh'
    payload = {
        "sub": str(uuid.uuid4()),
        "org_id": str(uuid.uuid4()),
        "role": "OWNER",
        "jti": str(uuid.uuid4()),
        "type": "refresh",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=15)).timestamp()),
    }
    wrong_token = jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    with pytest.raises(jwt.InvalidTokenError, match="Invalid token type"):
        security.decode_access_token(wrong_token)


# --- STEP 4 & 5: Login, Refresh, RBAC Tests ---

@pytest.mark.asyncio
async def test_auth_login_success(async_client: AsyncClient, test_db: AsyncSession):
    # Setup Organization and User
    org = models.Organization(name="Test Org", code="ORG-TEST", status=models.OrganizationStatus.ACTIVE)
    test_db.add(org)
    await test_db.flush()

    pwd_hash = security.hash_password("ValidPassword123!")
    user = models.User(
        organization_id=org.id,
        email="testuser@example.com",
        password_hash=pwd_hash,
        full_name="Test Operator",
        role=models.UserRole.STAFF,
        is_active=True,
    )
    test_db.add(user)
    await test_db.commit()

    # Successful login
    response = await async_client.post(
        "/api/v1/auth/login",
        json={
            "email": "testuser@example.com",
            "password": "ValidPassword123!",
            "organization_code": "ORG-TEST"
        }
    )
    assert response.status_code == 200
    data = response.json()
    assert "access_token" in data
    assert data["token_type"] == "bearer"
    assert data["expires_in"] == 900

    # Verify HttpOnly cookie is set
    assert settings.REFRESH_COOKIE_NAME in response.cookies


@pytest.mark.asyncio
async def test_auth_login_invalid_credentials(async_client: AsyncClient, test_db: AsyncSession):
    org = models.Organization(name="Test Org 2", code="ORG-TEST2", status=models.OrganizationStatus.ACTIVE)
    test_db.add(org)
    await test_db.flush()

    pwd_hash = security.hash_password("ValidPassword123!")
    user = models.User(
        organization_id=org.id,
        email="user2@example.com",
        password_hash=pwd_hash,
        full_name="User 2",
        role=models.UserRole.STAFF,
    )
    test_db.add(user)
    await test_db.commit()

    # Wrong password
    res1 = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "user2@example.com", "password": "WrongPassword!", "organization_code": "ORG-TEST2"}
    )
    assert res1.status_code == 401
    assert "Invalid organization, email, or password." in res1.json()["detail"]

    # Wrong org code
    res2 = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "user2@example.com", "password": "ValidPassword123!", "organization_code": "ORG-WRONG"}
    )
    assert res2.status_code == 401
    assert "Invalid organization, email, or password." in res2.json()["detail"]


@pytest.mark.asyncio
async def test_auth_login_inactive_user_or_org(async_client: AsyncClient, test_db: AsyncSession):
    # Inactive Org
    org_inactive = models.Organization(name="Inactive Org", code="ORG-INACTIVE", status=models.OrganizationStatus.INACTIVE)
    test_db.add(org_inactive)
    await test_db.flush()

    pwd_hash = security.hash_password("Password123!")
    user1 = models.User(
        organization_id=org_inactive.id,
        email="inactiveorg@example.com",
        password_hash=pwd_hash,
        full_name="Inactive Org User",
    )

    # Active Org with Inactive User
    org_active = models.Organization(name="Active Org", code="ORG-ACT", status=models.OrganizationStatus.ACTIVE)
    test_db.add(org_active)
    await test_db.flush()

    user_inactive = models.User(
        organization_id=org_active.id,
        email="deactivated@example.com",
        password_hash=pwd_hash,
        full_name="Deactivated User",
        is_active=False,
    )
    test_db.add_all([user1, user_inactive])
    await test_db.commit()

    # Login against inactive org fails
    res1 = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "inactiveorg@example.com", "password": "Password123!", "organization_code": "ORG-INACTIVE"}
    )
    assert res1.status_code == 401

    # Login with inactive user returns 403 Forbidden
    res2 = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "deactivated@example.com", "password": "Password123!", "organization_code": "ORG-ACT"}
    )
    assert res2.status_code == 403
    assert "User account is deactivated" in res2.json()["detail"]


@pytest.mark.asyncio
async def test_refresh_token_rotation_and_reuse_detection(async_client: AsyncClient, test_db: AsyncSession):
    org = models.Organization(name="Rotate Org", code="ORG-ROT", status=models.OrganizationStatus.ACTIVE)
    test_db.add(org)
    await test_db.flush()

    user = models.User(
        organization_id=org.id,
        email="rotator@example.com",
        password_hash=security.hash_password("Password123!"),
        full_name="Rotator",
        role=models.UserRole.WAREHOUSE_MANAGER,
    )
    test_db.add(user)
    await test_db.commit()

    # 1. Login to get initial refresh token
    login_res = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "rotator@example.com", "password": "Password123!", "organization_code": "ORG-ROT"}
    )
    assert login_res.status_code == 200
    token1 = login_res.cookies.get(settings.REFRESH_COOKIE_NAME)
    assert token1 is not None

    # 2. First refresh (Rotation) succeeds
    async_client.cookies.set(settings.REFRESH_COOKIE_NAME, token1)
    refresh_res1 = await async_client.post("/api/v1/auth/refresh")
    assert refresh_res1.status_code == 200
    data1 = refresh_res1.json()
    assert "access_token" in data1
    token2 = refresh_res1.cookies.get(settings.REFRESH_COOKIE_NAME)
    assert token2 is not None
    assert token2 != token1  # Must rotate to new token!

    # 3. REUSE DETECTION: Re-using token1 must trigger token family revocation!
    async_client.cookies.set(settings.REFRESH_COOKIE_NAME, token1)
    reuse_res = await async_client.post("/api/v1/auth/refresh")
    assert reuse_res.status_code == 401
    assert "Token reuse detected" in reuse_res.json()["detail"]

    # 4. Now token2 (and the entire family) must also be rejected
    async_client.cookies.set(settings.REFRESH_COOKIE_NAME, token2)
    refresh_res2 = await async_client.post("/api/v1/auth/refresh")
    assert refresh_res2.status_code == 401


@pytest.mark.asyncio
async def test_concurrent_refresh_requests_cannot_both_succeed(test_db: AsyncSession):
    """
    Verify that when two refresh requests with the same token execute simultaneously,
    atomic row-level locking ensures that both requests CANNOT succeed.
    At most one succeeds; the other is rejected as rotated or reuse.
    """
    import asyncio
    from httpx import AsyncClient, ASGITransport
    from sqlalchemy import select
    from app.main import app
    from app.db.session import get_db, AsyncSessionLocal, async_engine

    # Connect to the live database for true multi-connection concurrency
    try:
        async with async_engine.connect() as conn:
            pass
    except Exception as exc:
        pytest.skip(f"Live PostgreSQL container not reachable: {exc}")

    async def override_get_db():
        async with AsyncSessionLocal() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_db] = override_get_db

    unique_id = uuid.uuid4().hex[:8]
    org_code = f"RC_{unique_id}"
    user_email = f"racer_{unique_id}@race.com"

    async with AsyncSessionLocal() as session:
        org = models.Organization(name=f"Race Org {unique_id}", code=org_code, status=models.OrganizationStatus.ACTIVE)
        session.add(org)
        await session.flush()

        user = models.User(
            organization_id=org.id,
            email=user_email,
            password_hash=security.hash_password("Password123!"),
            full_name=f"Racer {unique_id}",
            role=models.UserRole.STAFF,
        )
        session.add(user)
        await session.commit()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        # 1. Login to obtain initial refresh token
        login_res = await client.post(
            "/api/v1/auth/login",
            json={"email": user_email, "password": "Password123!", "organization_code": org_code}
        )
        assert login_res.status_code == 200
        raw_token = login_res.cookies.get(settings.REFRESH_COOKIE_NAME)
        assert raw_token is not None

        # 2. Fire two concurrent refresh requests using the exact same token
        async with AsyncClient(transport=transport, base_url="http://testserver") as client1, \
                   AsyncClient(transport=transport, base_url="http://testserver") as client2:
            client1.cookies.set(settings.REFRESH_COOKIE_NAME, raw_token)
            client2.cookies.set(settings.REFRESH_COOKIE_NAME, raw_token)

            res1, res2 = await asyncio.gather(
                client1.post("/api/v1/auth/refresh"),
                client2.post("/api/v1/auth/refresh")
            )

            statuses = [res1.status_code, res2.status_code]
            # Both requests CANNOT succeed (row-level lock ensures atomic rotation and reuse detection)
            assert statuses.count(200) <= 1, f"Concurrency violation: both succeeded ({statuses})"
            assert 401 in statuses, f"Expected at least one rejection, got {statuses}"

    app.dependency_overrides.clear()
    await async_engine.dispose()


@pytest.mark.asyncio
async def test_logout_revokes_session(async_client: AsyncClient, test_db: AsyncSession):
    org = models.Organization(name="Logout Org", code="ORG-LOG", status=models.OrganizationStatus.ACTIVE)
    test_db.add(org)
    await test_db.flush()

    user = models.User(
        organization_id=org.id,
        email="logout@example.com",
        password_hash=security.hash_password("Password123!"),
        full_name="Logout User",
        role=models.UserRole.STAFF,
    )
    test_db.add(user)
    await test_db.commit()

    # Login
    login_res = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "logout@example.com", "password": "Password123!", "organization_code": "ORG-LOG"}
    )
    refresh_token = login_res.cookies.get(settings.REFRESH_COOKIE_NAME)

    # Logout
    async_client.cookies.set(settings.REFRESH_COOKIE_NAME, refresh_token)
    logout_res = await async_client.post("/api/v1/auth/logout")
    assert logout_res.status_code == 200

    # Refresh attempt with logged out token must fail
    async_client.cookies.set(settings.REFRESH_COOKIE_NAME, refresh_token)
    refresh_res = await async_client.post("/api/v1/auth/refresh")
    assert refresh_res.status_code == 401


@pytest.mark.asyncio
async def test_rbac_endpoint_access_control(async_client: AsyncClient, test_db: AsyncSession):
    org = models.Organization(name="RBAC Org", code="ORG-RBAC", status=models.OrganizationStatus.ACTIVE)
    test_db.add(org)
    await test_db.flush()

    cust_rec = models.Customer(
        organization_id=org.id,
        name="RBAC Customer",
        code="CUST-RBAC",
        customer_type=models.CustomerType.FARMER,
        phone="9876543210",
        is_active=True,
        status=models.CustomerStatus.ACTIVE,
    )
    test_db.add(cust_rec)
    await test_db.flush()

    owner = models.User(organization_id=org.id, email="owner@rbac.com", password_hash="h", full_name="Owner", role=models.UserRole.OWNER)
    manager = models.User(organization_id=org.id, email="mgr@rbac.com", password_hash="h", full_name="Mgr", role=models.UserRole.WAREHOUSE_MANAGER)
    staff = models.User(organization_id=org.id, email="staff@rbac.com", password_hash="h", full_name="Staff", role=models.UserRole.STAFF)
    customer = models.User(organization_id=org.id, customer_id=cust_rec.id, email="cust@rbac.com", password_hash="h", full_name="Cust", role=models.UserRole.CUSTOMER)
    test_db.add_all([owner, manager, staff, customer])
    await test_db.commit()

    token_owner = security.create_access_token(user_id=owner.id, organization_id=org.id, role=models.UserRole.OWNER.value)
    token_manager = security.create_access_token(user_id=manager.id, organization_id=org.id, role=models.UserRole.WAREHOUSE_MANAGER.value)
    token_staff = security.create_access_token(user_id=staff.id, organization_id=org.id, role=models.UserRole.STAFF.value)
    token_customer = security.create_access_token(user_id=customer.id, organization_id=org.id, role=models.UserRole.CUSTOMER.value)

    # 1. OWNER-only endpoint: /test-owner
    res_owner = await async_client.get("/api/v1/auth/test-owner", headers={"Authorization": f"Bearer {token_owner}"})
    assert res_owner.status_code == 200

    res_mgr_on_owner = await async_client.get("/api/v1/auth/test-owner", headers={"Authorization": f"Bearer {token_manager}"})
    assert res_mgr_on_owner.status_code == 403

    res_staff_on_owner = await async_client.get("/api/v1/auth/test-owner", headers={"Authorization": f"Bearer {token_staff}"})
    assert res_staff_on_owner.status_code == 403

    # 2. Manager endpoint: /test-manager (Owner + Manager allowed)
    res_mgr_on_mgr = await async_client.get("/api/v1/auth/test-manager", headers={"Authorization": f"Bearer {token_manager}"})
    assert res_mgr_on_mgr.status_code == 200

    res_staff_on_mgr = await async_client.get("/api/v1/auth/test-manager", headers={"Authorization": f"Bearer {token_staff}"})
    assert res_staff_on_mgr.status_code == 403

    # 3. Staff endpoint: /test-staff (Customer denied)
    res_staff_on_staff = await async_client.get("/api/v1/auth/test-staff", headers={"Authorization": f"Bearer {token_staff}"})
    assert res_staff_on_staff.status_code == 200

    res_cust_on_staff = await async_client.get("/api/v1/auth/test-staff", headers={"Authorization": f"Bearer {token_customer}"})
    assert res_cust_on_staff.status_code == 403
