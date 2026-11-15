import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

import app.models as models
from app.core import security
from app.models.enums import (
    UserRole,
    OrganizationStatus,
    CustomerType,
    CustomerStatus,
    CapacityUnit,
    BillingFrequency,
    ProRataBasis,
    TariffChargeType,
    RateUnit,
    ContractStatus,
    TaxCategory,
)
from app.utils.tax import (
    TaxValidationError,
    derive_and_validate_tax_profile,
    normalize_gstin,
    normalize_pan,
    normalize_state_code,
    normalize_ifsc,
    mask_bank_account,
    compute_gstin_check_digit,
)


async def create_tenant_and_user(
    db: AsyncSession,
    org_code: str,
    org_name: str,
    user_email: str,
    role: UserRole = UserRole.OWNER,
    customer_id: uuid.UUID | None = None,
):
    org = models.Organization(
        id=uuid.uuid4(),
        name=org_name,
        code=org_code,
        status=OrganizationStatus.ACTIVE,
    )
    db.add(org)
    await db.flush()

    user = models.User(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=customer_id,
        email=user_email,
        password_hash=security.hash_password("Password123!"),
        full_name=f"User {org_code}",
        role=role,
        is_active=True,
    )
    db.add(user)
    await db.commit()

    token = security.create_access_token(
        user_id=user.id,
        organization_id=org.id,
        role=user.role.value,
    )
    return org, user, token


async def create_test_customer(
    db: AsyncSession,
    org_id: uuid.UUID,
    code: str,
    name: str = "Test Customer",
    phone: str = "9876543210",
) -> models.Customer:
    cust = models.Customer(
        id=uuid.uuid4(),
        organization_id=org_id,
        code=code,
        name=name,
        customer_type=CustomerType.TRADER,
        status=CustomerStatus.ACTIVE,
        phone=phone,
        is_active=True,
    )
    db.add(cust)
    await db.commit()
    await db.refresh(cust)
    return cust


# ============================================================================
# 1. Tax & Statutory Identifier Normalization & Validation Unit Tests
# ============================================================================

def test_tax_profile_normalization_and_validation():
    # Valid Maharashtra GSTIN (Luhn Mod 36 verified: check digit 'V')
    gstin = "27AAPFU0939F1ZV"
    norm_gstin, norm_pan, norm_state = derive_and_validate_tax_profile(gstin, None, None)
    assert norm_gstin == "27AAPFU0939F1ZV"
    assert norm_pan == "AAPFU0939F"
    assert norm_state == "27"

    # Additional known valid GSTIN test vectors
    valid_vectors = [
        ("27AABCU9603R1ZN", "AABCU9603R", "27"),
        ("29AAAAA0000A1ZY", "AAAAA0000A", "29"),
        ("07AAAAA0000A1Z4", "AAAAA0000A", "07"),
    ]
    for vg, vp, vs in valid_vectors:
        ng, np, ns = derive_and_validate_tax_profile(vg, None, None)
        assert ng == vg
        assert np == vp
        assert ns == vs

    # Check digit mismatch rejected by Luhn Mod 36 validation
    with pytest.raises(TaxValidationError, match="Invalid GSTIN check digit"):
        normalize_gstin("27AAPFU0939F1ZX")  # X instead of V

    with pytest.raises(TaxValidationError, match="Invalid GSTIN check digit"):
        normalize_gstin("27AABCU9603R1ZM")  # M instead of N

    # Valid with matching explicit PAN and state
    norm_gstin, norm_pan, norm_state = derive_and_validate_tax_profile(
        " 27aapfu0939f1zv ", " aapfu0939f ", "27"
    )
    assert norm_gstin == "27AAPFU0939F1ZV"
    assert norm_pan == "AAPFU0939F"
    assert norm_state == "27"

    # Mismatched state code raises error
    with pytest.raises(TaxValidationError, match="does not match GSTIN state prefix"):
        derive_and_validate_tax_profile("27AAPFU0939F1ZV", None, "24")

    # Mismatched PAN raises error
    with pytest.raises(TaxValidationError, match="does not match embedded PAN"):
        derive_and_validate_tax_profile("27AAPFU0939F1ZV", "BBBBB1234C", None)

    # Standalone PAN and State Code for unregistered customer (No GSTIN)
    norm_gstin, norm_pan, norm_state = derive_and_validate_tax_profile(None, "aapfu0939f", " 27 ")
    assert norm_gstin is None
    assert norm_pan == "AAPFU0939F"
    assert norm_state == "27"

    # Invalid GSTIN structure
    with pytest.raises(TaxValidationError, match="must be exactly 15 characters"):
        normalize_gstin("SHORT")

    with pytest.raises(TaxValidationError, match="Invalid GSTIN format"):
        normalize_gstin("27AAPFU0939F1Z!")  # bad symbol

    with pytest.raises(TaxValidationError, match="Invalid State Code"):
        normalize_gstin("00AAPFU0939F1ZV")  # 00 is not a valid state

    # IFSC validation
    assert normalize_ifsc(" hdfc0001234 ") == "HDFC0001234"
    with pytest.raises(TaxValidationError, match="Invalid IFSC code"):
        normalize_ifsc("HDFC1234567")  # 5th char must be 0

    # Bank account masking verification
    assert mask_bank_account("50200012345678") == "••••••••••5678"
    assert mask_bank_account("1234") == "••••"
    assert mask_bank_account(None) is None


# ============================================================================
# 2. Organization Commercial & Tax Profile Tests
# ============================================================================

@pytest.mark.asyncio
async def test_organization_billing_profile_lifecycle(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    org, owner, owner_token = await create_tenant_and_user(
        test_db, "ORG_COMM_1", "Cold Logistics Ltd", "owner@cold.com", role=UserRole.OWNER
    )

    # 1. Update organization billing profile as OWNER
    payload = {
        "legal_name": "Cold Logistics India Private Limited",
        "trade_name": "ColdLogistics Central",
        "gstin": "27AAPFU0939F1ZV",
        "registered_address": "Plot 42, Vashi APMC Market, Navi Mumbai, MH",
        "billing_address": "Plot 42, Vashi APMC Market, Navi Mumbai, MH",
        "bank_name": "HDFC Bank",
        "bank_account_number": "50200012345678",
        "bank_ifsc": "HDFC0000042",
        "bank_branch": "Vashi Sector 19",
        "billing_contact_email": "accounts@coldlogistics.com",
        "billing_contact_phone": "9876543210",
    }
    res_upd = await async_client.patch(
        "/api/v1/organization/billing-profile",
        json=payload,
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_upd.status_code == 200, res_upd.text
    data = res_upd.json()
    assert data["legal_name"] == "Cold Logistics India Private Limited"
    assert data["gstin"] == "27AAPFU0939F1ZV"
    assert data["pan"] == "AAPFU0939F"  # Auto-derived from GSTIN
    assert data["state_code"] == "27"    # Auto-derived from GSTIN
    assert data["bank_ifsc"] == "HDFC0000042"

    # 2. Read profile as WAREHOUSE_MANAGER (Bank account number must be masked)
    mgr = models.User(
        id=uuid.uuid4(),
        organization_id=org.id,
        email="mgr@cold.com",
        password_hash=security.hash_password("Password123!"),
        full_name="Manager Bob",
        role=UserRole.WAREHOUSE_MANAGER,
        is_active=True,
    )
    test_db.add(mgr)
    await test_db.commit()
    mgr_token = security.create_access_token(user_id=mgr.id, organization_id=org.id, role="WAREHOUSE_MANAGER")

    res_get = await async_client.get(
        "/api/v1/organization/billing-profile",
        headers={"Authorization": f"Bearer {mgr_token}"},
    )
    assert res_get.status_code == 200
    assert res_get.json()["trade_name"] == "ColdLogistics Central"
    assert res_get.json()["bank_account_number"] == "••••••••••5678"  # M-2: Masked for WAREHOUSE_MANAGER

    # Read profile as OWNER (Bank account number is unmasked)
    res_owner_get = await async_client.get(
        "/api/v1/organization/billing-profile",
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_owner_get.status_code == 200
    assert res_owner_get.json()["bank_account_number"] == "50200012345678"  # M-2: Unmasked for OWNER

    # 3. M-1: Test merged tax profile validation on PATCH
    # Mismatched state code against existing GSTIN (27...) rejected with 400
    res_bad_state = await async_client.patch(
        "/api/v1/organization/billing-profile",
        json={"state_code": "29"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_bad_state.status_code == 400
    assert "does not match gstin state prefix" in res_bad_state.json()["detail"].lower()

    # Mismatched PAN against existing GSTIN rejected with 400
    res_bad_pan = await async_client.patch(
        "/api/v1/organization/billing-profile",
        json={"pan": "BNZPK1234A"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_bad_pan.status_code == 400
    assert "does not match embedded pan" in res_bad_pan.json()["detail"].lower()

    # Valid partial update on unrelated field succeeds
    res_valid_partial = await async_client.patch(
        "/api/v1/organization/billing-profile",
        json={"billing_contact_email": "accounts2@coldlogistics.com"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_valid_partial.status_code == 200
    assert res_valid_partial.json()["billing_contact_email"] == "accounts2@coldlogistics.com"

    # Clearing GSTIN allows standalone PAN and State Code
    res_clear_gstin = await async_client.patch(
        "/api/v1/organization/billing-profile",
        json={"gstin": None},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_clear_gstin.status_code == 200
    assert res_clear_gstin.json()["gstin"] is None
    assert res_clear_gstin.json()["pan"] == "AAPFU0939F"

    # 4. WAREHOUSE_MANAGER cannot update organization billing profile (OWNER only)
    res_mgr_upd = await async_client.patch(
        "/api/v1/organization/billing-profile",
        json={"trade_name": "Unauthorized Change"},
        headers={"Authorization": f"Bearer {mgr_token}"},
    )
    assert res_mgr_upd.status_code == 403

    # 5. STAFF cannot access organization billing profile
    staff = models.User(
        id=uuid.uuid4(),
        organization_id=org.id,
        email="staff@cold.com",
        password_hash=security.hash_password("Password123!"),
        full_name="Staff Sam",
        role=UserRole.STAFF,
        is_active=True,
    )
    test_db.add(staff)
    await test_db.commit()
    staff_token = security.create_access_token(user_id=staff.id, organization_id=org.id, role="STAFF")

    res_staff = await async_client.get(
        "/api/v1/organization/billing-profile",
        headers={"Authorization": f"Bearer {staff_token}"},
    )
    assert res_staff.status_code == 403


# ============================================================================
# 3. Customer Commercial & Tax Profile Tests
# ============================================================================

@pytest.mark.asyncio
async def test_customer_billing_profile_rbac_and_isolation(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    org, owner, owner_token = await create_tenant_and_user(
        test_db, "ORG_CUST_PROF", "Agri Hub", "owner@hub.com"
    )
    cust1 = await create_test_customer(test_db, org.id, "CUST-001", "Kisan Trader Co")
    cust2 = await create_test_customer(test_db, org.id, "CUST-002", "FarmFresh Organics")

    # Customer user for cust1
    cust_user = models.User(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=cust1.id,
        email="farmer@kisan.com",
        password_hash=security.hash_password("Password123!"),
        full_name="Farmer Ramesh",
        role=UserRole.CUSTOMER,
        is_active=True,
    )
    test_db.add(cust_user)
    await test_db.commit()
    cust_token = security.create_access_token(user_id=cust_user.id, organization_id=org.id, role="CUSTOMER")

    # 1. OWNER updates cust1 commercial profile with valid GSTIN and credit terms
    upd_payload = {
        "legal_name": "Kisan Trading Enterprises LLP",
        "trade_name": "Kisan Traders",
        "gstin": "24AAPFU0939F1Z1",  # Gujarat GSTIN (Luhn Mod 36 checksum: 1)
        "billing_address": "GIDC Estate, Surat, Gujarat",
        "billing_contact_name": "Ramesh Patel",
        "billing_contact_phone": "9825012345",
        "billing_contact_email": "billing@kisantrading.com",
        "credit_period_days": 30,
    }
    res_upd = await async_client.patch(
        f"/api/v1/customers/{cust1.id}/billing-profile",
        json=upd_payload,
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_upd.status_code == 200, res_upd.text
    d = res_upd.json()
    assert d["legal_name"] == "Kisan Trading Enterprises LLP"
    assert d["gstin"] == "24AAPFU0939F1Z1"
    assert d["state_code"] == "24"
    assert d["credit_period_days"] == 30

    # M-1: Mismatched state code update against existing customer GSTIN (24...) rejected
    res_cust_bad_state = await async_client.patch(
        f"/api/v1/customers/{cust1.id}/billing-profile",
        json={"state_code": "27"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_cust_bad_state.status_code == 400
    assert "does not match gstin state prefix" in res_cust_bad_state.json()["detail"].lower()

    # 2. Customer 1 can read own billing profile
    res_cust_get = await async_client.get(
        f"/api/v1/customers/{cust1.id}/billing-profile",
        headers={"Authorization": f"Bearer {cust_token}"},
    )
    assert res_cust_get.status_code == 200
    assert res_cust_get.json()["trade_name"] == "Kisan Traders"

    # 3. Customer 1 cannot access Customer 2's billing profile (SEC-01: HTTP 404 Not Found prevents enumeration)
    res_cross = await async_client.get(
        f"/api/v1/customers/{cust2.id}/billing-profile",
        headers={"Authorization": f"Bearer {cust_token}"},
    )
    assert res_cross.status_code == 404

    # 4. Customer role cannot modify billing profile (HTTP 403 Forbidden)
    res_cust_upd = await async_client.patch(
        f"/api/v1/customers/{cust1.id}/billing-profile",
        json={"credit_period_days": 90},
        headers={"Authorization": f"Bearer {cust_token}"},
    )
    assert res_cust_upd.status_code == 403

    # 5. Negative credit period rejected with 422
    res_neg = await async_client.patch(
        f"/api/v1/customers/{cust1.id}/billing-profile",
        json={"credit_period_days": -5},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_neg.status_code == 422


# ============================================================================
# 4. Tariff Plan & Tariff Rate Items Tests
# ============================================================================

@pytest.mark.asyncio
async def test_tariff_plan_and_rate_items_management(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    org, owner, owner_token = await create_tenant_and_user(
        test_db, "ORG_TARIFF", "Chilled Grid", "owner@grid.com"
    )

    # 1. Create a Tariff Plan with initial rate items
    today_d = date.today()
    plan_payload = {
        "name": "Standard Potato Storage Plan",
        "code": "TARIFF-POTATO-2026",
        "description": "Commercial tariff schedule for table and seed potatoes",
        "commodity": "Potato",
        "is_default": True,
        "is_active": True,
        "effective_from": str(today_d),
        "version": 1,
        "rate_items": [
            {
                "charge_type": "STORAGE",
                "commodity": "Potato",
                "rate_unit": "BAG",
                "rate_amount": "1.2500",  # Numeric(12, 4)
                "currency": "INR",
                "rate_basis": "MONTHLY",
                "min_charge_amount": "50.00",
                "min_billable_units": "15.00",  # minimum 15 days
                "free_grace_units": "2.00",    # 2 free grace days
                "sac_code": "996721",
                "tax_category": "EXEMPT",
                "tax_rate": "0.00",
                "tax_evidence_reference": "Notification 12/2017-CT(R) Entry 54(e)",
                "effective_from": str(today_d),
            },
            {
                "charge_type": "INWARD_HANDLING",
                "commodity": "Potato",
                "rate_unit": "BAG",
                "rate_amount": "4.5000",
                "currency": "INR",
                "rate_basis": "MONTHLY",
                "sac_code": "996721",
                "tax_category": "EXEMPT",
                "effective_from": str(today_d),
            },
        ],
    }

    res_create = await async_client.post(
        "/api/v1/tariffs",
        json=plan_payload,
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_create.status_code == 201, res_create.text
    plan_data = res_create.json()
    assert plan_data["code"] == "TARIFF-POTATO-2026"
    assert len(plan_data["rate_items"]) == 2
    # Verify rate precision Numeric(12, 4)
    storage_item = next(i for i in plan_data["rate_items"] if i["charge_type"] == "STORAGE")
    assert Decimal(str(storage_item["rate_amount"])) == Decimal("1.2500")
    assert storage_item["tax_category"] == "EXEMPT"

    plan_id = plan_data["id"]

    # 2. Duplicate plan code within same organization rejected (HTTP 400)
    res_dup = await async_client.post(
        "/api/v1/tariffs",
        json=plan_payload,
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_dup.status_code == 400

    # 3. Add a new Rate Item to existing plan (WEIGHBRIDGE)
    wb_payload = {
        "charge_type": "WEIGHBRIDGE",
        "rate_unit": "VEHICLE",
        "rate_amount": "100.0000",
        "currency": "INR",
        "rate_basis": "MONTHLY",
        "sac_code": "996799",
        "tax_category": "TAXABLE",
        "tax_rate": "18.00",
        "tax_evidence_reference": "Weighment slip fee taxable at 18%",
        "effective_from": str(today_d),
    }
    res_wb = await async_client.post(
        f"/api/v1/tariffs/{plan_id}/rate-items",
        json=wb_payload,
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_wb.status_code == 201, res_wb.text
    wb_data = res_wb.json()
    assert wb_data["charge_type"] == "WEIGHBRIDGE"
    assert wb_data["tax_category"] == "TAXABLE"
    assert Decimal(str(wb_data["tax_rate"])) == Decimal("18.00")

    # 4. Update rate item
    item_id = wb_data["id"]
    res_item_upd = await async_client.patch(
        f"/api/v1/tariffs/{plan_id}/rate-items/{item_id}",
        json={"rate_amount": "120.0000", "min_charge_amount": "100.00"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_item_upd.status_code == 200
    assert Decimal(str(res_item_upd.json()["rate_amount"])) == Decimal("120.0000")

    # 5. Invalid date interval (effective_to < effective_from) rejected with 422
    res_bad_date = await async_client.patch(
        f"/api/v1/tariffs/{plan_id}/rate-items/{item_id}",
        json={"effective_from": "2026-05-10", "effective_to": "2026-05-01"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_bad_date.status_code == 422

    # 6. H-2: Historical rate immutability when referenced by contracts or assignments
    cust = await create_test_customer(test_db, org.id, "CUST-IMMUT-01", "Immutable Agri")
    contract = models.CustomerContract(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=cust.id,
        contract_number="IMMUT-CNT-001",
        tariff_plan_id=uuid.UUID(plan_id),
        start_date=today_d,
        status=models.ContractStatus.ACTIVE,
    )
    test_db.add(contract)
    await test_db.commit()

    # Attempting to modify commercial rate fields rejected with HTTP 409 Conflict
    res_mut_rate = await async_client.patch(
        f"/api/v1/tariffs/{plan_id}/rate-items/{item_id}",
        json={"rate_amount": "150.0000"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_mut_rate.status_code == 409
    assert "bound to existing customer contracts or tariff assignments" in res_mut_rate.json()["detail"].lower()

    res_mut_tax = await async_client.patch(
        f"/api/v1/tariffs/{plan_id}/rate-items/{item_id}",
        json={"tax_rate": "12.00"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_mut_tax.status_code == 409

    res_mut_unit = await async_client.patch(
        f"/api/v1/tariffs/{plan_id}/rate-items/{item_id}",
        json={"rate_unit": "KG"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_mut_unit.status_code == 409

    # Non-commercial descriptive field update is permitted (HTTP 200)
    res_desc_upd = await async_client.patch(
        f"/api/v1/tariffs/{plan_id}/rate-items/{item_id}",
        json={"tax_evidence_reference": "Updated clarification circular 2026/02"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_desc_upd.status_code == 200
    assert res_desc_upd.json()["tax_evidence_reference"] == "Updated clarification circular 2026/02"

    # Even after contract termination, commercial rate modifications remain permanently blocked (HTTP 409)
    contract.status = models.ContractStatus.TERMINATED
    await test_db.commit()

    res_post_term = await async_client.patch(
        f"/api/v1/tariffs/{plan_id}/rate-items/{item_id}",
        json={"rate_amount": "199.0000"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_post_term.status_code == 409
    assert "bound to existing customer contracts or tariff assignments" in res_post_term.json()["detail"].lower()


# ============================================================================
# 5. Customer Contract Lifecycle & Exclusivity Tests
# ============================================================================

@pytest.mark.asyncio
async def test_customer_contract_lifecycle(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    org, owner, owner_token = await create_tenant_and_user(
        test_db, "ORG_CONTRACT", "Contract Corp", "owner@contract.com"
    )
    cust = await create_test_customer(test_db, org.id, "CUST-AGRO", "Agro Exports")

    # Create a test tariff plan
    plan = models.TariffPlan(
        id=uuid.uuid4(),
        organization_id=org.id,
        name="Export Apple Plan",
        code="TARIFF-APPLE",
        commodity="Apple",
        effective_from=date(2026, 1, 1),
    )
    test_db.add(plan)
    await test_db.commit()

    # 1. Create a customer contract
    contract_payload = {
        "customer_id": str(cust.id),
        "contract_number": "AGRO-CNT-2026-01",
        "tariff_plan_id": str(plan.id),
        "commodity": "Apple",
        "start_date": "2026-04-01",
        "end_date": "2026-10-31",
        "billing_frequency": "MONTHLY",
        "pro_rata_basis": "ACTUAL_DAYS",
        "credit_period_days": 21,
        "min_storage_days": 15,
        "free_grace_days": 3,
        "take_or_pay_minimum_quantity": "500.00",
        "take_or_pay_unit": "CRATES",
        "status": "DRAFT",
        "notes": "Export grade storage agreement",
    }
    res_cnt = await async_client.post(
        "/api/v1/contracts",
        json=contract_payload,
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_cnt.status_code == 201, res_cnt.text
    cnt_data = res_cnt.json()
    assert cnt_data["contract_number"] == "AGRO-CNT-2026-01"
    assert cnt_data["status"] == "DRAFT"
    assert cnt_data["credit_period_days"] == 21
    assert Decimal(str(cnt_data["take_or_pay_minimum_quantity"])) == Decimal("500.00")
    contract_id = cnt_data["id"]

    # 2. Transition contract from DRAFT to ACTIVE (Approval)
    res_approve = await async_client.patch(
        f"/api/v1/contracts/{contract_id}",
        json={"status": "ACTIVE"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_approve.status_code == 200, res_approve.text
    appr_data = res_approve.json()
    assert appr_data["status"] == "ACTIVE"
    assert appr_data["approved_by_user_id"] == str(owner.id)
    assert appr_data["approved_at"] is not None

    # 3. Duplicate contract number rejected
    res_dup = await async_client.post(
        "/api/v1/contracts",
        json=contract_payload,
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_dup.status_code == 400

    # 4. Invalid contract dates (end_date < start_date) rejected with 422
    bad_payload = dict(contract_payload)
    bad_payload["contract_number"] = "AGRO-CNT-INVALID"
    bad_payload["start_date"] = "2026-10-01"
    bad_payload["end_date"] = "2026-05-01"
    res_bad = await async_client.post(
        "/api/v1/contracts",
        json=bad_payload,
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_bad.status_code == 422

    # 5. M-3: Plan status and date window eligibility checks
    inactive_plan = models.TariffPlan(
        id=uuid.uuid4(),
        organization_id=org.id,
        name="Inactive Apple Plan",
        code="TARIFF-INACTIVE",
        commodity="Apple",
        is_active=False,
        effective_from=date(2026, 1, 1),
    )
    window_plan = models.TariffPlan(
        id=uuid.uuid4(),
        organization_id=org.id,
        name="Windowed Apple Plan",
        code="TARIFF-WINDOWED",
        commodity="Apple",
        is_active=True,
        effective_from=date(2026, 4, 1),
        effective_to=date(2026, 9, 30),
    )
    test_db.add_all([inactive_plan, window_plan])
    await test_db.commit()

    # Inactive plan rejected with HTTP 400
    res_inact = await async_client.post(
        "/api/v1/contracts",
        json={**contract_payload, "contract_number": "CNT-INACT-01", "tariff_plan_id": str(inactive_plan.id)},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_inact.status_code == 400
    assert "inactive" in res_inact.json()["detail"].lower()

    # Contract start date earlier than plan effective_from rejected with HTTP 400
    res_early = await async_client.post(
        "/api/v1/contracts",
        json={
            **contract_payload,
            "contract_number": "CNT-EARLY-01",
            "tariff_plan_id": str(window_plan.id),
            "start_date": "2026-03-01",
            "end_date": "2026-08-31",
        },
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_early.status_code == 400
    assert "earlier than tariff plan" in res_early.json()["detail"].lower()

    # Contract end date later than plan effective_to rejected with HTTP 400
    res_late = await async_client.post(
        "/api/v1/contracts",
        json={
            **contract_payload,
            "contract_number": "CNT-LATE-01",
            "tariff_plan_id": str(window_plan.id),
            "start_date": "2026-04-01",
            "end_date": "2026-10-31",
        },
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_late.status_code == 400
    assert "cannot exceed tariff plan" in res_late.json()["detail"].lower()

    # 6. L-2: Take-or-pay validator requires quantity and unit as a coherent pair
    # Quantity without unit -> HTTP 422
    res_top_no_unit = await async_client.post(
        "/api/v1/contracts",
        json={
            **contract_payload,
            "contract_number": "CNT-TOP-1",
            "take_or_pay_minimum_quantity": "250.00",
            "take_or_pay_unit": None,
        },
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_top_no_unit.status_code == 422

    # Unit without quantity -> HTTP 422
    res_top_no_qty = await async_client.post(
        "/api/v1/contracts",
        json={
            **contract_payload,
            "contract_number": "CNT-TOP-2",
            "take_or_pay_minimum_quantity": None,
            "take_or_pay_unit": "BAG",
        },
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_top_no_qty.status_code == 422

    # 7. H-3: Contract state machine transitions and commercial term immutability
    # Currently contract_id is ACTIVE
    # Invalid transition ACTIVE -> DRAFT rejected with HTTP 409 Conflict
    res_to_draft = await async_client.patch(
        f"/api/v1/contracts/{contract_id}",
        json={"status": "DRAFT"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_to_draft.status_code == 409
    assert "invalid contract transition" in res_to_draft.json()["detail"].lower()

    # Modifying commercial terms on ACTIVE contract rejected with HTTP 409 Conflict
    res_mod_start = await async_client.patch(
        f"/api/v1/contracts/{contract_id}",
        json={"start_date": "2026-03-01"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_mod_start.status_code == 409
    assert "cannot be modified in-place" in res_mod_start.json()["detail"].lower()

    res_mod_plan = await async_client.patch(
        f"/api/v1/contracts/{contract_id}",
        json={"tariff_plan_id": str(window_plan.id)},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_mod_plan.status_code == 409

    res_mod_top = await async_client.patch(
        f"/api/v1/contracts/{contract_id}",
        json={"take_or_pay_minimum_quantity": "800.00", "take_or_pay_unit": "CRATES"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_mod_top.status_code == 409

    # Operational update on ACTIVE contract is permitted (notes, extended end_date)
    res_oper_upd = await async_client.patch(
        f"/api/v1/contracts/{contract_id}",
        json={"notes": "Confidential internal agreement notes", "end_date": "2026-11-30"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_oper_upd.status_code == 200
    assert res_oper_upd.json()["notes"] == "Confidential internal agreement notes"
    assert res_oper_upd.json()["end_date"] == "2026-11-30"

    # 8. M-4: Notes masked for CUSTOMER role
    cust_user = models.User(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=cust.id,
        email="agro_user@contract.com",
        password_hash=security.hash_password("Password123!"),
        full_name="Agro Customer",
        role=UserRole.CUSTOMER,
        is_active=True,
    )
    test_db.add(cust_user)
    await test_db.commit()
    cust_token = security.create_access_token(user_id=cust_user.id, organization_id=org.id, role="CUSTOMER")

    # Customer reads contract detail: notes must be None
    res_cust_get = await async_client.get(
        f"/api/v1/contracts/{contract_id}",
        headers={"Authorization": f"Bearer {cust_token}"},
    )
    assert res_cust_get.status_code == 200
    assert res_cust_get.json()["notes"] is None

    # Customer lists contracts: all notes must be None
    res_cust_list = await async_client.get(
        "/api/v1/contracts",
        headers={"Authorization": f"Bearer {cust_token}"},
    )
    assert res_cust_list.status_code == 200
    assert len(res_cust_list.json()["items"]) >= 1
    for item in res_cust_list.json()["items"]:
        assert item["notes"] is None

    # OWNER reads contract detail: notes must be visible
    res_owner_get = await async_client.get(
        f"/api/v1/contracts/{contract_id}",
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_owner_get.status_code == 200
    assert res_owner_get.json()["notes"] == "Confidential internal agreement notes"

    # 9. H-3: Transition to terminal state TERMINATED and verify irreversibility
    res_term = await async_client.patch(
        f"/api/v1/contracts/{contract_id}",
        json={"status": "TERMINATED"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_term.status_code == 200
    assert res_term.json()["status"] == "TERMINATED"

    # Attempting to reactivate TERMINATED contract rejected with HTTP 409
    res_term_reactivate = await async_client.patch(
        f"/api/v1/contracts/{contract_id}",
        json={"status": "ACTIVE"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_term_reactivate.status_code == 409
    assert "terminal status" in res_term_reactivate.json()["detail"].lower()

    # Attempting to edit notes on TERMINATED contract rejected with HTTP 409
    res_term_edit = await async_client.patch(
        f"/api/v1/contracts/{contract_id}",
        json={"notes": "Post termination update attempt"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_term_edit.status_code == 409


# ============================================================================
# 6. Customer Tariff Assignment & Overlap Prevention Tests
# ============================================================================

@pytest.mark.asyncio
async def test_customer_tariff_assignment_and_overlap_prevention(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    org, owner, owner_token = await create_tenant_and_user(
        test_db, "ORG_ASSIGN", "Dynamic Storage", "owner@dynamic.com"
    )
    cust = await create_test_customer(test_db, org.id, "CUST-DYNAMIC", "Dynamic Foods")

    plan1 = models.TariffPlan(
        id=uuid.uuid4(), organization_id=org.id, name="Plan Q1", code="PLAN-Q1", effective_from=date(2026, 1, 1)
    )
    plan2 = models.TariffPlan(
        id=uuid.uuid4(), organization_id=org.id, name="Plan Q2", code="PLAN-Q2", effective_from=date(2026, 4, 1)
    )
    test_db.add_all([plan1, plan2])
    await test_db.commit()

    # 1. Create active assignment for Q1: 2026-01-01 to 2026-03-31 (Potato scope)
    a1_payload = {
        "customer_id": str(cust.id),
        "tariff_plan_id": str(plan1.id),
        "commodity": "Potato",
        "effective_from": "2026-01-01",
        "effective_to": "2026-03-31",
        "is_active": True,
    }
    res_a1 = await async_client.post(
        "/api/v1/customer-tariff-assignments",
        json=a1_payload,
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_a1.status_code == 201, res_a1.text

    # 2. Non-overlapping assignment for Q2: 2026-04-01 onwards -> Succeeds
    a2_payload = {
        "customer_id": str(cust.id),
        "tariff_plan_id": str(plan2.id),
        "commodity": "Potato",
        "effective_from": "2026-04-01",
        "effective_to": "2026-06-30",
        "is_active": True,
    }
    res_a2 = await async_client.post(
        "/api/v1/customer-tariff-assignments",
        json=a2_payload,
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_a2.status_code == 201, res_a2.text

    # 3. Overlapping assignment for same scope (Potato): 2026-02-15 to 2026-04-15 -> Rejected with HTTP 409 Conflict
    overlap_payload = {
        "customer_id": str(cust.id),
        "tariff_plan_id": str(plan1.id),
        "commodity": "Potato",
        "effective_from": "2026-02-15",
        "effective_to": "2026-04-15",
        "is_active": True,
    }
    res_overlap = await async_client.post(
        "/api/v1/customer-tariff-assignments",
        json=overlap_payload,
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_overlap.status_code == 409
    assert "overlapping dates" in res_overlap.json()["detail"].lower()

    # 4. Overlapping date interval but for a DIFFERENT commodity (Apple) -> Permitted (HTTP 201)
    apple_payload = {
        "customer_id": str(cust.id),
        "tariff_plan_id": str(plan1.id),
        "commodity": "Apple",
        "effective_from": "2026-02-15",
        "effective_to": "2026-04-15",
        "is_active": True,
    }
    res_apple = await async_client.post(
        "/api/v1/customer-tariff-assignments",
        json=apple_payload,
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_apple.status_code == 201

    # 5. M-3: Plan status, validity window, and contract status checks
    inactive_plan = models.TariffPlan(
        id=uuid.uuid4(),
        organization_id=org.id,
        name="Inactive Plan",
        code="PLAN-INACT",
        is_active=False,
        effective_from=date(2026, 1, 1),
    )
    bounded_plan = models.TariffPlan(
        id=uuid.uuid4(),
        organization_id=org.id,
        name="Bounded Plan",
        code="PLAN-BOUND",
        is_active=True,
        effective_from=date(2026, 7, 1),
        effective_to=date(2026, 9, 30),
    )
    test_db.add_all([inactive_plan, bounded_plan])
    await test_db.commit()

    # Inactive plan assignment rejected with HTTP 400
    res_inact_assign = await async_client.post(
        "/api/v1/customer-tariff-assignments",
        json={
            "customer_id": str(cust.id),
            "tariff_plan_id": str(inactive_plan.id),
            "commodity": "Grape",
            "effective_from": "2026-01-01",
        },
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_inact_assign.status_code == 400
    assert "inactive" in res_inact_assign.json()["detail"].lower()

    # Assignment starting before plan effective_from rejected with HTTP 400
    res_early_assign = await async_client.post(
        "/api/v1/customer-tariff-assignments",
        json={
            "customer_id": str(cust.id),
            "tariff_plan_id": str(bounded_plan.id),
            "commodity": "Grape",
            "effective_from": "2026-06-01",
            "effective_to": "2026-08-31",
        },
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_early_assign.status_code == 400
    assert "earlier than tariff plan" in res_early_assign.json()["detail"].lower()

    # Assignment ending after plan effective_to rejected with HTTP 400
    res_late_assign = await async_client.post(
        "/api/v1/customer-tariff-assignments",
        json={
            "customer_id": str(cust.id),
            "tariff_plan_id": str(bounded_plan.id),
            "commodity": "Grape",
            "effective_from": "2026-07-01",
            "effective_to": "2026-10-15",
        },
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_late_assign.status_code == 400
    assert "cannot exceed tariff plan" in res_late_assign.json()["detail"].lower()

    # Contract binding checks: Draft contract rejected with HTTP 400
    draft_cnt = models.CustomerContract(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=cust.id,
        contract_number="DRAFT-CNT-01",
        tariff_plan_id=plan1.id,
        start_date=date(2026, 1, 1),
        end_date=date(2026, 12, 31),
        status=models.ContractStatus.DRAFT,
    )
    test_db.add(draft_cnt)
    await test_db.commit()

    res_draft_cnt = await async_client.post(
        "/api/v1/customer-tariff-assignments",
        json={
            "customer_id": str(cust.id),
            "tariff_plan_id": str(plan1.id),
            "contract_id": str(draft_cnt.id),
            "commodity": "Mango",
            "effective_from": "2026-02-01",
            "effective_to": "2026-05-31",
        },
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_draft_cnt.status_code == 400
    assert "must be active" in res_draft_cnt.json()["detail"].lower()

    # 6. H-1: Open-ended interval overlap checks
    # Create open-ended assignment A3: 2026-07-01 to infinity (Orange)
    a3_payload = {
        "customer_id": str(cust.id),
        "tariff_plan_id": str(plan1.id),
        "commodity": "Orange",
        "effective_from": "2026-07-01",
        "effective_to": None,
        "is_active": True,
    }
    res_a3 = await async_client.post(
        "/api/v1/customer-tariff-assignments",
        json=a3_payload,
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_a3.status_code == 201

    # Overlapping bounded assignment inside open-ended interval rejected (HTTP 409)
    res_overlap_open1 = await async_client.post(
        "/api/v1/customer-tariff-assignments",
        json={
            "customer_id": str(cust.id),
            "tariff_plan_id": str(plan2.id),
            "commodity": "Orange",
            "effective_from": "2026-08-01",
            "effective_to": "2026-10-31",
            "is_active": True,
        },
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_overlap_open1.status_code == 409
    assert "overlapping dates" in res_overlap_open1.json()["detail"].lower()

    # Second open-ended assignment starting before or after rejected (HTTP 409)
    res_overlap_open2 = await async_client.post(
        "/api/v1/customer-tariff-assignments",
        json={
            "customer_id": str(cust.id),
            "tariff_plan_id": str(plan2.id),
            "commodity": "Orange",
            "effective_from": "2026-06-01",
            "effective_to": None,
            "is_active": True,
        },
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_overlap_open2.status_code == 409

    # 7. H-1: Same-scope NULL warehouse and NULL commodity overlap checks
    # N1: warehouse=None, commodity=None from 2026-11-01 to 2026-12-31
    res_n1 = await async_client.post(
        "/api/v1/customer-tariff-assignments",
        json={
            "customer_id": str(cust.id),
            "tariff_plan_id": str(plan1.id),
            "warehouse_id": None,
            "commodity": None,
            "effective_from": "2026-11-01",
            "effective_to": "2026-12-31",
            "is_active": True,
        },
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_n1.status_code == 201

    # N2: warehouse=None, commodity=None overlapping 2026-11-15 to 2027-01-15 -> Rejected (HTTP 409)
    res_n2 = await async_client.post(
        "/api/v1/customer-tariff-assignments",
        json={
            "customer_id": str(cust.id),
            "tariff_plan_id": str(plan2.id),
            "warehouse_id": None,
            "commodity": None,
            "effective_from": "2026-11-15",
            "effective_to": "2027-01-15",
            "is_active": True,
        },
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_n2.status_code == 409
    assert "overlapping dates" in res_n2.json()["detail"].lower()

    # N3: Specific warehouse scope does not collide with NULL warehouse scope
    wh = models.Warehouse(
        id=uuid.uuid4(),
        organization_id=org.id,
        name="Scope Test Warehouse",
        code="WH-SCOPE-1",
    )
    test_db.add(wh)
    await test_db.commit()

    res_n3 = await async_client.post(
        "/api/v1/customer-tariff-assignments",
        json={
            "customer_id": str(cust.id),
            "tariff_plan_id": str(plan2.id),
            "warehouse_id": str(wh.id),
            "commodity": None,
            "effective_from": "2026-11-15",
            "effective_to": "2027-01-15",
            "is_active": True,
        },
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_n3.status_code == 201

    # 8. H-1: Self-update without conflict and conflict on modification
    a1_id = res_a1.json()["id"]
    # Updating notes and shifting end date within non-conflicting bounds succeeds (HTTP 200)
    res_self_upd = await async_client.patch(
        f"/api/v1/customer-tariff-assignments/{a1_id}",
        json={"notes": "Special contracted Q1 potato rate", "effective_to": "2026-03-25"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_self_upd.status_code == 200
    assert res_self_upd.json()["effective_to"] == "2026-03-25"
    assert res_self_upd.json()["notes"] == "Special contracted Q1 potato rate"

    # Expanding A1 effective_to to 2026-04-15 collides with A2 (starting 2026-04-01) -> HTTP 409 Conflict
    res_colliding_upd = await async_client.patch(
        f"/api/v1/customer-tariff-assignments/{a1_id}",
        json={"effective_to": "2026-04-15"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_colliding_upd.status_code == 409
    assert "overlapping dates" in res_colliding_upd.json()["detail"].lower()

    # 9. M-4: Notes masked for CUSTOMER role
    cust_user = models.User(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=cust.id,
        email="dynamic_cust@food.com",
        password_hash=security.hash_password("Password123!"),
        full_name="Dynamic Rep",
        role=UserRole.CUSTOMER,
        is_active=True,
    )
    test_db.add(cust_user)
    await test_db.commit()
    cust_token = security.create_access_token(user_id=cust_user.id, organization_id=org.id, role="CUSTOMER")

    # Customer reads assignment detail: notes must be None
    res_cust_a_get = await async_client.get(
        f"/api/v1/customer-tariff-assignments/{a1_id}",
        headers={"Authorization": f"Bearer {cust_token}"},
    )
    assert res_cust_a_get.status_code == 200
    assert res_cust_a_get.json()["notes"] is None

    # Customer lists assignments: all notes must be None
    res_cust_a_list = await async_client.get(
        "/api/v1/customer-tariff-assignments",
        headers={"Authorization": f"Bearer {cust_token}"},
    )
    assert res_cust_a_list.status_code == 200
    assert len(res_cust_a_list.json()["items"]) >= 1
    for item in res_cust_a_list.json()["items"]:
        assert item["notes"] is None

    # OWNER reads assignment detail: notes must be visible
    res_owner_a_get = await async_client.get(
        f"/api/v1/customer-tariff-assignments/{a1_id}",
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert res_owner_a_get.status_code == 200
    assert res_owner_a_get.json()["notes"] == "Special contracted Q1 potato rate"


# ============================================================================
# 7. Cross-Tenant Isolation Tests
# ============================================================================

@pytest.mark.asyncio
async def test_cross_tenant_commercial_isolation(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    org_a, owner_a, token_a = await create_tenant_and_user(
        test_db, "ORG_SEC_A", "Tenant Alpha", "owner@alpha.com"
    )
    org_b, owner_b, token_b = await create_tenant_and_user(
        test_db, "ORG_SEC_B", "Tenant Beta", "owner@beta.com"
    )

    cust_a = await create_test_customer(test_db, org_a.id, "CUST-A-01")
    plan_a = models.TariffPlan(
        id=uuid.uuid4(), organization_id=org_a.id, name="Plan Alpha", code="PLAN-ALPHA", effective_from=date.today()
    )
    test_db.add(plan_a)
    await test_db.commit()

    # 1. Tenant B attempting to access Tenant A's tariff plan directly returns 404
    res_cross_tariff = await async_client.get(
        f"/api/v1/tariffs/{plan_a.id}",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert res_cross_tariff.status_code == 404

    # 2. Tenant B listing tariffs returns 0 items
    res_list_b = await async_client.get(
        "/api/v1/tariffs",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert res_list_b.status_code == 200
    assert res_list_b.json()["total"] == 0

    # 3. Tenant B attempting to create contract referencing Tenant A's customer returns 404
    cross_contract = {
        "customer_id": str(cust_a.id),
        "contract_number": "B-ATTEMPT-01",
        "tariff_plan_id": str(plan_a.id),
        "start_date": "2026-01-01",
    }
    res_cross_cnt = await async_client.post(
        "/api/v1/contracts",
        json=cross_contract,
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert res_cross_cnt.status_code == 404


# ============================================================================
# 8. Live PostgreSQL Concurrency & Row-Level Locking Tests
# ============================================================================

@pytest.mark.asyncio
async def test_live_postgres_commercial_assignment_concurrency(async_client: AsyncClient):
    """Verify that concurrent conflicting tariff assignment creation requests are serialized
    by parent Customer row-level locking (SELECT ... FOR UPDATE) in live PostgreSQL, preventing
    double assignment."""
    from app.db.session import AsyncSessionLocal
    from app.api.deps import get_db
    from app.main import app
    from sqlalchemy import text
    import asyncio

    # Try connecting to live PostgreSQL
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(text("SELECT 1"))
    except Exception as exc:
        pytest.skip(f"Live PostgreSQL container not reachable: {exc}")

    # Override get_db to use AsyncSessionLocal
    async def override_get_db():
        async with AsyncSessionLocal() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_db] = override_get_db

    try:
        async with AsyncSessionLocal() as db_session:
            unique_suffix = uuid.uuid4().hex[:6]
            org = models.Organization(
                name=f"Conc Comm Org {unique_suffix}",
                code=f"CCO_{unique_suffix.upper()}",
                status=models.OrganizationStatus.ACTIVE,
            )
            db_session.add(org)
            await db_session.flush()

            user = models.User(
                organization_id=org.id,
                email=f"conc_comm_{unique_suffix}@test.com",
                password_hash=security.hash_password("Password123!"),
                full_name="Concurrency Commercial Tester",
                role=models.UserRole.OWNER,
                is_active=True,
            )
            cust = models.Customer(
                organization_id=org.id,
                name=f"Conc Cust {unique_suffix}",
                code=f"CCC_{unique_suffix.upper()}",
                customer_type=models.CustomerType.TRADER,
                phone="9876543210",
                status=models.CustomerStatus.ACTIVE,
            )
            plan = models.TariffPlan(
                organization_id=org.id,
                name=f"Conc Plan {unique_suffix}",
                code=f"CCP_{unique_suffix.upper()}",
                commodity="Onion",
                effective_from=date(2026, 1, 1),
                is_active=True,
            )
            db_session.add_all([user, cust, plan])
            await db_session.commit()

            owner_token = security.create_access_token(
                user_id=user.id, organization_id=org.id, role="OWNER"
            )

            # Two concurrent requests attempting to create identical overlapping assignments
            payload = {
                "customer_id": str(cust.id),
                "tariff_plan_id": str(plan.id),
                "commodity": "Onion",
                "effective_from": "2026-05-01",
                "effective_to": "2026-08-31",
                "is_active": True,
            }

            async def send_assignment():
                return await async_client.post(
                    "/api/v1/customer-tariff-assignments",
                    json=payload,
                    headers={"Authorization": f"Bearer {owner_token}"},
                )

            res1, res2 = await asyncio.gather(send_assignment(), send_assignment())
            statuses = {res1.status_code, res2.status_code}
            assert 201 in statuses
            assert 409 in statuses
    finally:
        app.dependency_overrides.pop(get_db, None)
