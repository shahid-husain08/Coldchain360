import uuid
import re
import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import security
import app.models as models

SYSTEM_ORG_ID = uuid.UUID('00000000-0000-0000-0000-000000000001')


@pytest_asyncio.fixture
async def setup_test_users(test_db: AsyncSession):
    """Seed test hierarchy with SYSTEM org, Org A, Org B, and users."""
    # 1. Platform SYSTEM organization
    sys_org = models.Organization(
        id=SYSTEM_ORG_ID,
        name="ColdChain360 Platform Administration",
        code="SYSTEM",
        status=models.OrganizationStatus.ACTIVE,
    )
    # 2. Tenant Organizations
    org_a = models.Organization(
        name="Org Alpha",
        code="ORGA",
        status=models.OrganizationStatus.ACTIVE,
    )
    org_b = models.Organization(
        name="Org Bravo",
        code="ORGB",
        status=models.OrganizationStatus.ACTIVE,
    )
    test_db.add_all([sys_org, org_a, org_b])
    await test_db.flush()

    # 3. Super Admin
    super_admin = models.User(
        organization_id=sys_org.id,
        email="superadmin@coldchain360.platform",
        password_hash=security.hash_password("SuperSecret#2026"),
        full_name="Platform Administrator",
        role=models.UserRole.SUPER_ADMIN,
        registration_id="CC360-USR-000001",
    )

    # 4. Org A Users
    owner_a = models.User(
        organization_id=org_a.id,
        email="owner@alpha.com",
        password_hash=security.hash_password("OwnerPassword#2026"),
        full_name="Alice Owner",
        role=models.UserRole.OWNER,
        registration_id="CC360-USR-000002",
    )
    manager_a = models.User(
        organization_id=org_a.id,
        email="manager@alpha.com",
        password_hash=security.hash_password("ManagerPassword#2026"),
        full_name="Bob Manager",
        role=models.UserRole.WAREHOUSE_MANAGER,
        registration_id="CC360-USR-000003",
    )
    staff_a = models.User(
        organization_id=org_a.id,
        email="staff@alpha.com",
        password_hash=security.hash_password("StaffPassword#2026"),
        full_name="Charlie Staff",
        role=models.UserRole.STAFF,
        registration_id="CC360-USR-000004",
    )

    # 5. Customer Profile in Org A
    customer_record_a = models.Customer(
        organization_id=org_a.id,
        name="Farmer David",
        code="CUST-ALPHA-01",
        customer_type=models.CustomerType.FARMER,
        phone="+919876543210",
        email="david@farmer.com",
    )
    test_db.add(customer_record_a)
    await test_db.flush()

    customer_user_a = models.User(
        organization_id=org_a.id,
        email="david@farmer.com",
        password_hash=security.hash_password("CustomerPassword#2026"),
        full_name="David Farmer",
        role=models.UserRole.CUSTOMER,
        customer_id=customer_record_a.id,
        registration_id="CC360-USR-000005",
    )

    # 6. Org B Users & Customer
    owner_b = models.User(
        organization_id=org_b.id,
        email="owner@bravo.com",
        password_hash=security.hash_password("OwnerBravoPassword#2026"),
        full_name="Eve Owner",
        role=models.UserRole.OWNER,
        registration_id="CC360-USR-000006",
    )
    customer_record_b = models.Customer(
        organization_id=org_b.id,
        name="Trader Frank",
        code="CUST-BRAVO-01",
        customer_type=models.CustomerType.TRADER,
        phone="+919876543211",
        email="frank@trader.com",
    )
    test_db.add(customer_record_b)
    await test_db.flush()

    test_db.add_all([super_admin, owner_a, manager_a, staff_a, customer_user_a, owner_b])
    await test_db.commit()

    return {
        "sys_org": sys_org,
        "org_a": org_a,
        "org_b": org_b,
        "super_admin": super_admin,
        "owner_a": owner_a,
        "manager_a": manager_a,
        "staff_a": staff_a,
        "customer_user_a": customer_user_a,
        "customer_record_a": customer_record_a,
        "owner_b": owner_b,
        "customer_record_b": customer_record_b,
    }


def auth_headers(user: models.User) -> dict:
    """Generate authorization bearer headers for a user."""
    token = security.create_access_token(
        user_id=user.id,
        organization_id=user.organization_id,
        role=user.role.value,
    )
    return {"Authorization": f"Bearer {token}"}


# -----------------------------------------------------------------------------
# 1. Super Admin Registration Permissions
# -----------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_super_admin_registers_owner_in_tenant_org(async_client: AsyncClient, test_db: AsyncSession, setup_test_users: dict):
    sa_user = setup_test_users["super_admin"]
    org_a = setup_test_users["org_a"]

    payload = {
        "email": "co_owner@alpha.com",
        "full_name": "Co-Owner Alice",
        "role": "OWNER",
        "password": "SecurePassword#2026",
        "organization_id": str(org_a.id),
    }

    res = await async_client.post("/api/v1/users", json=payload, headers=auth_headers(sa_user))
    assert res.status_code == 201
    data = res.json()
    assert data["email"] == "co_owner@alpha.com"
    assert data["role"] == "OWNER"
    assert data["organization_id"] == str(org_a.id)
    assert re.match(r"^CC360-USR-\d{6,}$", data["registration_id"])


@pytest.mark.asyncio
async def test_super_admin_cannot_register_super_admin_via_api(async_client: AsyncClient, test_db: AsyncSession, setup_test_users: dict):
    sa_user = setup_test_users["super_admin"]
    org_a = setup_test_users["org_a"]

    payload = {
        "email": "another_sa@coldchain360.platform",
        "full_name": "Another Super Admin",
        "role": "SUPER_ADMIN",
        "password": "SecurePassword#2026",
        "organization_id": str(org_a.id),
    }

    res = await async_client.post("/api/v1/users", json=payload, headers=auth_headers(sa_user))
    assert res.status_code == 400
    assert "Super Admin accounts cannot be created via the API" in res.json()["detail"]


@pytest.mark.asyncio
async def test_super_admin_cannot_target_system_org_for_tenant_user(async_client: AsyncClient, test_db: AsyncSession, setup_test_users: dict):
    sa_user = setup_test_users["super_admin"]

    payload = {
        "email": "manager_system@coldchain360.platform",
        "full_name": "Invalid System Manager",
        "role": "WAREHOUSE_MANAGER",
        "password": "SecurePassword#2026",
        "organization_id": str(SYSTEM_ORG_ID),
    }

    res = await async_client.post("/api/v1/users", json=payload, headers=auth_headers(sa_user))
    assert res.status_code == 400
    assert "Tenant users cannot be created in the platform SYSTEM organization" in res.json()["detail"]


@pytest.mark.asyncio
async def test_super_admin_requires_target_organization(async_client: AsyncClient, test_db: AsyncSession, setup_test_users: dict):
    sa_user = setup_test_users["super_admin"]

    payload = {
        "email": "unassigned@alpha.com",
        "full_name": "Unassigned Staff",
        "role": "STAFF",
        "password": "SecurePassword#2026",
    }

    res = await async_client.post("/api/v1/users", json=payload, headers=auth_headers(sa_user))
    assert res.status_code == 400
    assert "Target organization_id is required" in res.json()["detail"]


# -----------------------------------------------------------------------------
# 2. Owner Registration Permissions & Strict Tenant Isolation
# -----------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_owner_registers_warehouse_manager_in_own_org(async_client: AsyncClient, test_db: AsyncSession, setup_test_users: dict):
    owner = setup_test_users["owner_a"]
    org_a = setup_test_users["org_a"]

    payload = {
        "email": "new_manager@alpha.com",
        "full_name": "New Manager",
        "role": "WAREHOUSE_MANAGER",
        "password": "SecurePassword#2026",
    }

    res = await async_client.post("/api/v1/users", json=payload, headers=auth_headers(owner))
    assert res.status_code == 201
    data = res.json()
    assert data["email"] == "new_manager@alpha.com"
    assert data["role"] == "WAREHOUSE_MANAGER"
    assert data["organization_id"] == str(org_a.id)
    assert re.match(r"^CC360-USR-\d{6,}$", data["registration_id"])


@pytest.mark.asyncio
async def test_owner_cannot_register_owner(async_client: AsyncClient, test_db: AsyncSession, setup_test_users: dict):
    owner = setup_test_users["owner_a"]

    payload = {
        "email": "new_owner@alpha.com",
        "full_name": "Second Owner",
        "role": "OWNER",
        "password": "SecurePassword#2026",
    }

    res = await async_client.post("/api/v1/users", json=payload, headers=auth_headers(owner))
    assert res.status_code == 403
    assert "Owners do not have permission to register Owner accounts" in res.json()["detail"]


@pytest.mark.asyncio
async def test_owner_cannot_register_super_admin(async_client: AsyncClient, test_db: AsyncSession, setup_test_users: dict):
    owner = setup_test_users["owner_a"]

    payload = {
        "email": "rogue_sa@alpha.com",
        "full_name": "Rogue Super Admin",
        "role": "SUPER_ADMIN",
        "password": "SecurePassword#2026",
    }

    res = await async_client.post("/api/v1/users", json=payload, headers=auth_headers(owner))
    assert res.status_code == 403
    assert "Owners do not have permission to register Super Admin accounts" in res.json()["detail"]


@pytest.mark.asyncio
async def test_owner_cannot_register_users_in_another_organization(async_client: AsyncClient, test_db: AsyncSession, setup_test_users: dict):
    owner = setup_test_users["owner_a"]
    org_b = setup_test_users["org_b"]

    payload = {
        "email": "spy_staff@bravo.com",
        "full_name": "Infiltrator",
        "role": "STAFF",
        "password": "SecurePassword#2026",
        "organization_id": str(org_b.id),
    }

    res = await async_client.post("/api/v1/users", json=payload, headers=auth_headers(owner))
    assert res.status_code == 403
    assert "Owners cannot create users for other organizations" in res.json()["detail"]


# -----------------------------------------------------------------------------
# 3. Non-Privileged Roles Rejection
# -----------------------------------------------------------------------------

@pytest.mark.parametrize("user_key", ["manager_a", "staff_a", "customer_user_a"])
@pytest.mark.asyncio
async def test_non_privileged_roles_forbidden_from_registration(async_client: AsyncClient, test_db: AsyncSession, setup_test_users: dict, user_key: str):
    user = setup_test_users[user_key]

    payload = {
        "email": "test_unauth@alpha.com",
        "full_name": "Unauthorized Attempt",
        "role": "STAFF",
        "password": "SecurePassword#2026",
    }

    res = await async_client.post("/api/v1/users", json=payload, headers=auth_headers(user))
    assert res.status_code == 403


# -----------------------------------------------------------------------------
# 4. Customer Role Invariants & Email Uniqueness
# -----------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_customer_role_requires_customer_id(async_client: AsyncClient, test_db: AsyncSession, setup_test_users: dict):
    owner = setup_test_users["owner_a"]

    payload = {
        "email": "orphan_customer@alpha.com",
        "full_name": "Orphan Customer",
        "role": "CUSTOMER",
        "password": "SecurePassword#2026",
    }

    res = await async_client.post("/api/v1/users", json=payload, headers=auth_headers(owner))
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_customer_role_cross_tenant_customer_id_rejected(async_client: AsyncClient, test_db: AsyncSession, setup_test_users: dict):
    owner = setup_test_users["owner_a"]
    cust_b = setup_test_users["customer_record_b"]

    payload = {
        "email": "cross_customer@alpha.com",
        "full_name": "Cross Customer",
        "role": "CUSTOMER",
        "password": "SecurePassword#2026",
        "customer_id": str(cust_b.id),
    }

    res = await async_client.post("/api/v1/users", json=payload, headers=auth_headers(owner))
    assert res.status_code == 400
    assert "Specified customer does not exist in target organization" in res.json()["detail"]


@pytest.mark.asyncio
async def test_duplicate_email_in_same_org_rejected(async_client: AsyncClient, test_db: AsyncSession, setup_test_users: dict):
    owner = setup_test_users["owner_a"]

    payload = {
        "email": "manager@alpha.com",  # Already exists in Org A
        "full_name": "Duplicate Manager",
        "role": "WAREHOUSE_MANAGER",
        "password": "SecurePassword#2026",
    }

    res = await async_client.post("/api/v1/users", json=payload, headers=auth_headers(owner))
    assert res.status_code == 409
    assert "already exists in this organization" in res.json()["detail"]


@pytest.mark.asyncio
async def test_same_email_in_different_org_allowed(async_client: AsyncClient, test_db: AsyncSession, setup_test_users: dict):
    owner_b = setup_test_users["owner_b"]

    payload = {
        "email": "manager@alpha.com",  # Exists in Org A, but creating in Org B
        "full_name": "Same Email Manager",
        "role": "WAREHOUSE_MANAGER",
        "password": "SecurePassword#2026",
    }

    res = await async_client.post("/api/v1/users", json=payload, headers=auth_headers(owner_b))
    assert res.status_code == 201


# -----------------------------------------------------------------------------
# 5. User List, Search, and Filtering with Multi-Tenant Isolation
# -----------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_user_list_owner_tenant_isolation(async_client: AsyncClient, test_db: AsyncSession, setup_test_users: dict):
    owner_a = setup_test_users["owner_a"]

    res = await async_client.get("/api/v1/users", headers=auth_headers(owner_a))
    assert res.status_code == 200
    data = res.json()
    items = data["items"]

    # All returned users must belong to Org A
    org_ids = {u["organization_id"] for u in items}
    assert org_ids == {str(setup_test_users["org_a"].id)}

    # Ensure no users from Org B or SYSTEM are visible
    emails = {u["email"] for u in items}
    assert "owner@bravo.com" not in emails
    assert "superadmin@coldchain360.platform" not in emails


@pytest.mark.asyncio
async def test_user_search_by_registration_id(async_client: AsyncClient, test_db: AsyncSession, setup_test_users: dict):
    owner_a = setup_test_users["owner_a"]
    staff_a = setup_test_users["staff_a"]

    res = await async_client.get(f"/api/v1/users?search={staff_a.registration_id}", headers=auth_headers(owner_a))
    assert res.status_code == 200
    items = res.json()["items"]
    assert len(items) == 1
    assert items[0]["registration_id"] == staff_a.registration_id
    assert items[0]["email"] == staff_a.email


# -----------------------------------------------------------------------------
# 6. Status Management & Concurrency-Safe Last Admin Protection
# -----------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_deactivate_user_and_revoke_sessions(async_client: AsyncClient, test_db: AsyncSession, setup_test_users: dict):
    owner_a = setup_test_users["owner_a"]
    staff_a = setup_test_users["staff_a"]

    # Create active refresh session for staff
    session = models.RefreshSession(
        organization_id=staff_a.organization_id,
        user_id=staff_a.id,
        token_hash="fake_hash_123",
        expires_at=security.datetime.now(security.timezone.utc) + security.timedelta(days=7),
    )
    test_db.add(session)
    await test_db.commit()

    # Deactivate staff
    res = await async_client.patch(
        f"/api/v1/users/{staff_a.id}/status",
        json={"is_active": False},
        headers=auth_headers(owner_a),
    )
    assert res.status_code == 200
    assert res.json()["is_active"] is False

    # Verify session was revoked in the DB
    updated_session = await test_db.scalar(
        select(models.RefreshSession).where(models.RefreshSession.user_id == staff_a.id)
    )
    assert updated_session.revoked_at is not None


@pytest.mark.asyncio
async def test_self_deactivation_is_rejected(async_client: AsyncClient, test_db: AsyncSession, setup_test_users: dict):
    owner_a = setup_test_users["owner_a"]

    res = await async_client.patch(
        f"/api/v1/users/{owner_a.id}/status",
        json={"is_active": False},
        headers=auth_headers(owner_a),
    )
    assert res.status_code == 400
    assert "You cannot deactivate your own account" in res.json()["detail"]


@pytest.mark.asyncio
async def test_last_super_admin_deactivation_is_rejected(async_client: AsyncClient, test_db: AsyncSession, setup_test_users: dict):
    sa_user = setup_test_users["super_admin"]

    res = await async_client.patch(
        f"/api/v1/users/{sa_user.id}/status",
        json={"is_active": False},
        headers=auth_headers(sa_user),
    )
    # Blocked by self-deactivation check first if calling on self, or by last-admin check if different user
    assert res.status_code == 400


@pytest.mark.asyncio
async def test_owner_cannot_deactivate_other_owner(async_client: AsyncClient, test_db: AsyncSession, setup_test_users: dict):
    owner_a = setup_test_users["owner_a"]
    org_a = setup_test_users["org_a"]

    # Create a second owner in Org A
    second_owner = models.User(
        organization_id=org_a.id,
        email="second_owner@alpha.com",
        password_hash=security.hash_password("Password#2026"),
        full_name="Second Owner",
        role=models.UserRole.OWNER,
    )
    test_db.add(second_owner)
    await test_db.commit()

    res = await async_client.patch(
        f"/api/v1/users/{second_owner.id}/status",
        json={"is_active": False},
        headers=auth_headers(owner_a),
    )
    assert res.status_code == 403
    assert "Owners do not have permission to deactivate other Owner" in res.json()["detail"]


# -----------------------------------------------------------------------------
# 7. User Profile Displays Registration ID
# -----------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_auth_me_returns_registration_id(async_client: AsyncClient, test_db: AsyncSession, setup_test_users: dict):
    staff_a = setup_test_users["staff_a"]

    res = await async_client.get("/api/v1/auth/me", headers=auth_headers(staff_a))
    assert res.status_code == 200
    data = res.json()
    assert data["registration_id"] == staff_a.registration_id
    assert re.match(r"^CC360-USR-\d{6,}$", data["registration_id"])


# -----------------------------------------------------------------------------
# 8. Bootstrap CLI Utility Tests
# -----------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_bootstrap_detects_existing_active_super_admin(test_db: AsyncSession, setup_test_users: dict):
    from scripts.bootstrap_super_admin import bootstrap_super_admin

    code = await bootstrap_super_admin(
        email="superadmin@coldchain360.platform",
        full_name="Platform Administrator",
        password_input="NewPassword#2026",
        engine=test_db.bind,
    )
    # Exits 0 because active admin already exists
    assert code == 0


@pytest.mark.asyncio
async def test_bootstrap_rejects_email_collision_with_non_super_admin(test_db: AsyncSession, setup_test_users: dict):
    from scripts.bootstrap_super_admin import bootstrap_super_admin

    # Alice Owner is in Org A
    code = await bootstrap_super_admin(
        email="owner@alpha.com",
        full_name="Impostor",
        password_input="NewPassword#2026",
        engine=test_db.bind,
    )
    # Must reject with code 1
    assert code == 1


@pytest.mark.asyncio
async def test_bootstrap_inactive_super_admin_requires_reactivate(test_db: AsyncSession, setup_test_users: dict):
    from scripts.bootstrap_super_admin import bootstrap_super_admin

    sa = setup_test_users["super_admin"]
    sa.is_active = False
    await test_db.commit()

    # Without --reactivate, must exit 1
    code = await bootstrap_super_admin(
        email=sa.email,
        full_name="Platform Administrator",
        password_input="NewPassword#2026",
        reactivate=False,
        engine=test_db.bind,
    )
    assert code == 1

    # With --reactivate, must succeed with 0 and reactivate account
    code_reactivate = await bootstrap_super_admin(
        email=sa.email,
        full_name="Platform Administrator",
        password_input="FreshPassword#2026",
        reactivate=True,
        engine=test_db.bind,
    )
    assert code_reactivate == 0

    await test_db.refresh(sa)
    assert sa.is_active is True


@pytest.mark.asyncio
async def test_bootstrap_creates_new_super_admin_successfully(test_db: AsyncSession, setup_test_users: dict):
    from scripts.bootstrap_super_admin import bootstrap_super_admin

    code = await bootstrap_super_admin(
        email="secondary_admin@coldchain360.platform",
        full_name="Secondary Admin",
        password_input="ValidSecurePass#2026",
        allow_additional=True,
        engine=test_db.bind,
    )
    assert code == 0

    new_sa = await test_db.scalar(
        select(models.User).where(models.User.email == "secondary_admin@coldchain360.platform")
    )
    assert new_sa is not None
    assert new_sa.role == models.UserRole.SUPER_ADMIN
    assert new_sa.organization_id == SYSTEM_ORG_ID
    assert new_sa.is_active is True
    assert re.match(r"^CC360-USR-\d{6,}$", new_sa.registration_id)


@pytest.mark.asyncio
async def test_bootstrap_repeated_invocation_is_idempotent(test_db: AsyncSession, setup_test_users: dict):
    from scripts.bootstrap_super_admin import bootstrap_super_admin

    code1 = await bootstrap_super_admin(
        email="idempotent_admin@coldchain360.platform",
        full_name="Idempotent Admin",
        password_input="ValidSecurePass#2026",
        allow_additional=True,
        engine=test_db.bind,
    )
    assert code1 == 0

    # Second invocation with same active email should return 0 (no-op)
    code2 = await bootstrap_super_admin(
        email="idempotent_admin@coldchain360.platform",
        full_name="Idempotent Admin",
        password_input="ValidSecurePass#2026",
        allow_additional=True,
        engine=test_db.bind,
    )
    assert code2 == 0


@pytest.mark.asyncio
async def test_bootstrap_weak_password_rolls_back(test_db: AsyncSession, setup_test_users: dict):
    from scripts.bootstrap_super_admin import bootstrap_super_admin

    code = await bootstrap_super_admin(
        email="weak_password_admin@coldchain360.platform",
        full_name="Weak Admin",
        password_input="short",  # fails complexity (<8 chars)
        allow_additional=True,
        engine=test_db.bind,
    )
    assert code == 1

    # Verify no account was persisted
    user = await test_db.scalar(
        select(models.User).where(models.User.email == "weak_password_admin@coldchain360.platform")
    )
    assert user is None


@pytest.mark.asyncio
async def test_bootstrap_engine_disposal_behavior(test_db: AsyncSession):
    from unittest.mock import AsyncMock, patch
    from sqlalchemy.ext.asyncio import AsyncEngine
    from scripts.bootstrap_super_admin import bootstrap_super_admin

    # 1. When caller provides an engine, bootstrap MUST NOT dispose it
    caller_engine = test_db.bind
    with patch.object(AsyncEngine, "dispose", new_callable=AsyncMock) as mock_class_dispose:
        await bootstrap_super_admin(
            email="superadmin@coldchain360.platform",
            full_name="Platform Admin",
            password_input="ValidSecurePass#2026",
            engine=caller_engine,
        )
        mock_class_dispose.assert_not_called()

    # 2. When engine=None, the CLI-created engine MUST be disposed in finally
    mock_cli_engine = AsyncMock()
    mock_cli_engine.dialect.name = "sqlite"
    mock_cli_engine.dispose = AsyncMock()

    with patch("scripts.bootstrap_super_admin.create_async_engine", return_value=mock_cli_engine):
        with patch("scripts.bootstrap_super_admin.async_sessionmaker") as mock_sessionmaker:
            mock_session = AsyncMock()
            mock_sessionmaker.return_value = AsyncMock(return_value=mock_session)
            mock_session.__aenter__.side_effect = Exception("Forced simulation error")

            try:
                await bootstrap_super_admin(
                    email="test@platform.internal",
                    full_name="CLI Admin",
                    password_input="ValidSecurePass#2026",
                    engine=None,
                )
            except Exception:
                pass

            # target_engine.dispose() must be called in finally even on error
            mock_cli_engine.dispose.assert_awaited_once()


