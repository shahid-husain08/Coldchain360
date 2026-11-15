import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

import app.models as models
from app.core import security
from app.models.enums import (
    UserRole,
    OrganizationStatus,
    CustomerType,
    CustomerStatus,
    BillingRunStatus,
    ChargeLineStatus,
    TariffChargeType,
    TaxCategory,
    BillingFrequency,
    InvoiceStatus,
    InvoiceType,
    InternalAdjustmentStatus,
)
from app.services.invoicing_service import invoicing_service


def auth_header(user: models.User, org: models.Organization) -> dict:
    token = security.create_access_token(
        user_id=user.id,
        organization_id=org.id,
        role=user.role.value,
    )
    return {"Authorization": f"Bearer {token}"}


async def setup_tenant_and_users(db: AsyncSession, suffix: str):
    org = models.Organization(
        id=uuid.uuid4(),
        name=f"Org {suffix}",
        code=f"ORG_{suffix.upper()}",
        status=OrganizationStatus.ACTIVE,
        legal_name=f"Org {suffix} Pvt Ltd",
        trade_name=f"Org {suffix}",
        gstin="27AABCC1234D1Z5",
        pan="AABCC1234D",
        state_code="27",
        billing_address="Navi Mumbai, Maharashtra",
        registered_address="Navi Mumbai, Maharashtra",
    )
    db.add(org)
    await db.flush()

    owner = models.User(
        id=uuid.uuid4(),
        organization_id=org.id,
        email=f"owner_{suffix}@test.com",
        password_hash=security.hash_password("Pass123!"),
        full_name=f"Owner {suffix}",
        role=UserRole.OWNER,
        is_active=True,
    )
    manager = models.User(
        id=uuid.uuid4(),
        organization_id=org.id,
        email=f"manager_{suffix}@test.com",
        password_hash=security.hash_password("Pass123!"),
        full_name=f"Manager {suffix}",
        role=UserRole.WAREHOUSE_MANAGER,
        is_active=True,
    )
    staff = models.User(
        id=uuid.uuid4(),
        organization_id=org.id,
        email=f"staff_{suffix}@test.com",
        password_hash=security.hash_password("Pass123!"),
        full_name=f"Staff {suffix}",
        role=UserRole.STAFF,
        is_active=True,
    )

    customer = models.Customer(
        id=uuid.uuid4(),
        organization_id=org.id,
        code=f"CUST_{suffix.upper()}",
        name=f"Customer {suffix}",
        customer_type=CustomerType.TRADER,
        phone="9876543210",
        status=CustomerStatus.ACTIVE,
        legal_name=f"Customer {suffix} Ltd",
        trade_name=f"Customer {suffix}",
        gstin="27AABCA5678E1Z2",
        pan="AABCA5678E",
        state_code="27",
        billing_address="Vashi, Maharashtra",
        credit_period_days=15,
    )
    customer2 = models.Customer(
        id=uuid.uuid4(),
        organization_id=org.id,
        code=f"CUST2_{suffix.upper()}",
        name=f"Customer2 {suffix}",
        customer_type=CustomerType.TRADER,
        phone="9876543211",
        status=CustomerStatus.ACTIVE,
        legal_name=f"Customer2 {suffix} Ltd",
        trade_name=f"Customer2 {suffix}",
        gstin="27AABCB9999F1Z3",
        pan="AABCB9999F",
        state_code="27",
        billing_address="Thane, Maharashtra",
        credit_period_days=15,
    )
    db.add_all([owner, manager, staff, customer, customer2])
    await db.flush()

    cust_user = models.User(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=customer.id,
        email=f"cust_{suffix}@test.com",
        password_hash=security.hash_password("Pass123!"),
        full_name=f"CustUser {suffix}",
        role=UserRole.CUSTOMER,
        is_active=True,
    )
    db.add(cust_user)
    await db.commit()

    return org, owner, manager, staff, customer, customer2, cust_user


# ============================================================================
# Stage B Tests: Billing Run & Invoice APIs
# ============================================================================

@pytest.mark.asyncio
async def test_api_create_billing_run(async_client: AsyncClient, test_db: AsyncSession):
    """Test creating a draft billing run via API with RBAC enforcement."""
    suffix = uuid.uuid4().hex[:6]
    org, owner, manager, staff, customer, _, cust_user = await setup_tenant_and_users(test_db, suffix)

    payload = {
        "customer_id": str(customer.id),
        "period_start": "2026-04-01",
        "period_end": "2026-04-30",
        "notes": "April Monthly Billing",
    }

    # 1. Staff is rejected (403)
    resp = await async_client.post("/api/v1/billing-runs/", json=payload, headers=auth_header(staff, org))
    assert resp.status_code == 403

    # 2. Customer user is rejected (403)
    resp = await async_client.post("/api/v1/billing-runs/", json=payload, headers=auth_header(cust_user, org))
    assert resp.status_code == 403

    # 3. Owner succeeds (201)
    resp = await async_client.post("/api/v1/billing-runs/", json=payload, headers=auth_header(owner, org))
    assert resp.status_code == 201
    data = resp.json()
    assert data["status"] == "DRAFT"
    assert data["customer_id"] == str(customer.id)
    assert data["run_number"].startswith("BR-202604-")

    # 4. Invalid date range rejected (422)
    bad_payload = {**payload, "period_start": "2026-05-01", "period_end": "2026-04-01"}
    resp = await async_client.post("/api/v1/billing-runs/", json=bad_payload, headers=auth_header(owner, org))
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_api_list_and_get_billing_runs(async_client: AsyncClient, test_db: AsyncSession):
    """Test listing billing runs, customer data isolation, and detailed view."""
    suffix = uuid.uuid4().hex[:6]
    org, owner, _, staff, customer1, customer2, cust_user1 = await setup_tenant_and_users(test_db, suffix)

    # Create run for customer 1
    run1 = models.BillingRun(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=customer1.id,
        run_number=f"RUN-CUST1-{suffix}",
        period_start=date(2026, 4, 1),
        period_end=date(2026, 4, 30),
        status=BillingRunStatus.DRAFT,
        subtotal=Decimal("1000.00"),
        tax_amount=Decimal("180.00"),
        total_amount=Decimal("1180.00"),
    )
    # Create run for customer 2
    run2 = models.BillingRun(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=customer2.id,
        run_number=f"RUN-CUST2-{suffix}",
        period_start=date(2026, 4, 1),
        period_end=date(2026, 4, 30),
        status=BillingRunStatus.DRAFT,
        subtotal=Decimal("2000.00"),
        tax_amount=Decimal("360.00"),
        total_amount=Decimal("2360.00"),
    )
    test_db.add_all([run1, run2])
    await test_db.commit()

    # 1. Staff sees all runs in tenant
    resp = await async_client.get("/api/v1/billing-runs/", headers=auth_header(staff, org))
    assert resp.status_code == 200
    assert resp.json()["total"] >= 2

    # 2. Customer user only sees their own runs
    resp = await async_client.get("/api/v1/billing-runs/", headers=auth_header(cust_user1, org))
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert len(items) == 1
    assert items[0]["id"] == str(run1.id)

    # 3. Customer user cannot access details of customer 2 run (403)
    resp = await async_client.get(f"/api/v1/billing-runs/{run2.id}", headers=auth_header(cust_user1, org))
    assert resp.status_code == 403

    # 4. Customer user can access their own run details (200)
    resp = await async_client.get(f"/api/v1/billing-runs/{run1.id}", headers=auth_header(cust_user1, org))
    assert resp.status_code == 200
    assert resp.json()["id"] == str(run1.id)


@pytest.mark.asyncio
async def test_api_approve_void_finalize_lifecycle(async_client: AsyncClient, test_db: AsyncSession):
    """Test the complete state transition lifecycle of a billing run via API."""
    suffix = uuid.uuid4().hex[:6]
    org, owner, manager, staff, customer, _, _ = await setup_tenant_and_users(test_db, suffix)

    # 1. Setup a calculated billing run
    run = models.BillingRun(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=customer.id,
        run_number=f"RUN-CYCLE-{suffix}",
        period_start=date(2026, 4, 1),
        period_end=date(2026, 4, 30),
        status=BillingRunStatus.CALCULATED,
        subtotal=Decimal("5000.00"),
        tax_amount=Decimal("900.00"),
        total_amount=Decimal("5900.00"),
    )
    test_db.add(run)
    await test_db.flush()

    line = models.BillingChargeLine(
        id=uuid.uuid4(),
        organization_id=org.id,
        billing_run_id=run.id,
        charge_type=TariffChargeType.STORAGE,
        status=ChargeLineStatus.CALCULATED,
        description="Cold Storage Charges",
        quantity=Decimal("50.00"),
        unit="BAGS",
        days_billed=30,
        unit_rate=Decimal("100.00"),
        rate_basis=BillingFrequency.MONTHLY,
        subtotal=Decimal("5000.00"),
        tax_category=TaxCategory.TAXABLE,
        tax_rate=Decimal("18.00"),
        tax_amount=Decimal("900.00"),
        total_amount=Decimal("5900.00"),
    )
    test_db.add(line)
    await test_db.commit()

    # Staff cannot approve (403)
    resp = await async_client.post(f"/api/v1/billing-runs/{run.id}/approve", headers=auth_header(staff, org))
    assert resp.status_code == 403

    # Manager approves (200)
    resp = await async_client.post(f"/api/v1/billing-runs/{run.id}/approve", headers=auth_header(manager, org))
    assert resp.status_code == 200
    assert resp.json()["status"] == "APPROVED"

    # Staff cannot finalize (403)
    resp = await async_client.post(f"/api/v1/billing-runs/{run.id}/finalize", headers=auth_header(staff, org))
    assert resp.status_code == 403

    # Owner finalizes (200) -> emits Tax Invoice and Ledger DEBIT
    resp = await async_client.post(f"/api/v1/billing-runs/{run.id}/finalize", headers=auth_header(owner, org))
    assert resp.status_code == 200
    fin_data = resp.json()
    assert fin_data["billing_run"]["status"] == "FINALIZED"
    assert fin_data["invoice"] is not None
    assert fin_data["invoice"]["invoice_type"] == "TAX_INVOICE"
    assert fin_data["invoice"]["total_amount"] == "5900.00"
    assert fin_data["ledger_entry"] is not None
    assert fin_data["ledger_entry"]["entry_type"] == "DEBIT"

    # Second finalization attempt raises 409
    resp_again = await async_client.post(f"/api/v1/billing-runs/{run.id}/finalize", headers=auth_header(owner, org))
    assert resp_again.status_code == 409

    # Attempting to void a finalized run raises 409
    resp_void = await async_client.post(
        f"/api/v1/billing-runs/{run.id}/void",
        json={"reason": "Mistake made"},
        headers=auth_header(owner, org),
    )
    assert resp_void.status_code == 409


@pytest.mark.asyncio
async def test_api_void_billing_run(async_client: AsyncClient, test_db: AsyncSession):
    """Test voiding a billing run via API."""
    suffix = uuid.uuid4().hex[:6]
    org, owner, _, staff, customer, _, _ = await setup_tenant_and_users(test_db, suffix)

    run = models.BillingRun(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=customer.id,
        run_number=f"RUN-VOID-{suffix}",
        period_start=date(2026, 4, 1),
        period_end=date(2026, 4, 30),
        status=BillingRunStatus.CALCULATED,
        subtotal=Decimal("100.00"),
        tax_amount=Decimal("18.00"),
        total_amount=Decimal("118.00"),
    )
    test_db.add(run)
    await test_db.commit()

    # 1. Missing reason or reason < 3 chars fails validation (422)
    resp = await async_client.post(
        f"/api/v1/billing-runs/{run.id}/void",
        json={"reason": "  "},
        headers=auth_header(owner, org),
    )
    assert resp.status_code == 422

    # 2. Staff cannot void (403)
    resp = await async_client.post(
        f"/api/v1/billing-runs/{run.id}/void",
        json={"reason": "Operational cancellation requested by manager"},
        headers=auth_header(staff, org),
    )
    assert resp.status_code == 403

    # 3. Owner voids run (200)
    resp = await async_client.post(
        f"/api/v1/billing-runs/{run.id}/void",
        json={"reason": "Operational cancellation requested by manager"},
        headers=auth_header(owner, org),
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "VOIDED"


@pytest.mark.asyncio
async def test_api_invoices_endpoints_and_customer_access(async_client: AsyncClient, test_db: AsyncSession):
    """Test invoice listing, line item retrieval, and customer isolation."""
    suffix = uuid.uuid4().hex[:6]
    org, owner, _, staff, customer1, customer2, cust_user1 = await setup_tenant_and_users(test_db, suffix)

    # Create approved run and finalize it to generate an invoice
    run = models.BillingRun(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=customer1.id,
        run_number=f"RUN-INV-{suffix}",
        period_start=date(2026, 4, 1),
        period_end=date(2026, 4, 30),
        status=BillingRunStatus.APPROVED,
        subtotal=Decimal("1000.00"),
        tax_amount=Decimal("180.00"),
        total_amount=Decimal("1180.00"),
    )
    test_db.add(run)
    await test_db.flush()

    line = models.BillingChargeLine(
        id=uuid.uuid4(),
        organization_id=org.id,
        billing_run_id=run.id,
        charge_type=TariffChargeType.STORAGE,
        status=ChargeLineStatus.CALCULATED,
        description="Storage Bags",
        quantity=Decimal("10.00"),
        unit="BAGS",
        days_billed=30,
        unit_rate=Decimal("100.00"),
        rate_basis=BillingFrequency.MONTHLY,
        subtotal=Decimal("1000.00"),
        tax_category=TaxCategory.TAXABLE,
        tax_rate=Decimal("18.00"),
        tax_amount=Decimal("180.00"),
        total_amount=Decimal("1180.00"),
    )
    test_db.add(line)
    await test_db.commit()

    fin_res = await invoicing_service.finalize_billing_run(test_db, org.id, run.id, owner.id)
    await test_db.commit()
    inv = fin_res["invoice"]
    assert inv is not None

    # 1. Staff lists invoices
    resp = await async_client.get("/api/v1/invoices/", headers=auth_header(staff, org))
    assert resp.status_code == 200
    assert resp.json()["total"] >= 1

    # 2. Customer user lists invoices (sees only their own)
    resp = await async_client.get("/api/v1/invoices/", headers=auth_header(cust_user1, org))
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert len(items) == 1
    assert items[0]["id"] == str(inv.id)

    # 3. Get invoice details
    resp = await async_client.get(f"/api/v1/invoices/{inv.id}", headers=auth_header(cust_user1, org))
    assert resp.status_code == 200
    inv_data = resp.json()
    assert inv_data["invoice_number"] == inv.invoice_number
    assert len(inv_data["lines"]) == 1
    assert inv_data["lines"][0]["subtotal"] == "1000.00"

    # 4. Get invoice lines
    resp = await async_client.get(f"/api/v1/invoices/{inv.id}/lines", headers=auth_header(cust_user1, org))
    assert resp.status_code == 200
    lines_data = resp.json()
    assert len(lines_data) == 1
    assert lines_data[0]["description"] == "Storage Bags"


@pytest.mark.asyncio
async def test_api_internal_credit_adjustments_separation(async_client: AsyncClient, test_db: AsyncSession):
    """Test that internal credit adjustments are accessible through their own endpoint and not as GST credit notes."""
    suffix = uuid.uuid4().hex[:6]
    org, owner, _, staff, customer, _, cust_user = await setup_tenant_and_users(test_db, suffix)

    # Create unlinked negative run -> finalizes to InternalCreditAdjustment (Case B)
    run = models.BillingRun(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=customer.id,
        run_number=f"RUN-ICA-API-{suffix}",
        period_start=date(2026, 4, 1),
        period_end=date(2026, 4, 30),
        status=BillingRunStatus.APPROVED,
        subtotal=Decimal("-500.00"),
        tax_amount=Decimal("0.00"),
        total_amount=Decimal("-500.00"),
    )
    test_db.add(run)
    await test_db.flush()

    line = models.BillingChargeLine(
        id=uuid.uuid4(),
        organization_id=org.id,
        billing_run_id=run.id,
        charge_type=TariffChargeType.INWARD_HANDLING,
        status=ChargeLineStatus.CALCULATED,
        description="Manual credit line",
        quantity=Decimal("-1.00"),
        unit="TRIPS",
        days_billed=0,
        unit_rate=Decimal("500.00"),
        rate_basis=BillingFrequency.MONTHLY,
        subtotal=Decimal("-500.00"),
        tax_category=TaxCategory.TAXABLE,
        tax_rate=Decimal("0.00"),
        tax_amount=Decimal("0.00"),
        total_amount=Decimal("-500.00"),
    )
    test_db.add(line)
    await test_db.commit()

    fin_res = await invoicing_service.finalize_billing_run(test_db, org.id, run.id, owner.id)
    await test_db.commit()

    ica = fin_res["internal_credit_adjustment"]
    assert ica is not None

    # 1. Statutory credit-notes list must be empty (0 items)
    resp = await async_client.get("/api/v1/invoices/credit-notes", headers=auth_header(staff, org))
    assert resp.status_code == 200
    assert resp.json()["total"] == 0

    # 2. Internal adjustments list contains the adjustment
    resp = await async_client.get("/api/v1/invoices/internal-adjustments", headers=auth_header(staff, org))
    assert resp.status_code == 200
    adj_data = resp.json()
    assert adj_data["total"] >= 1
    assert any(a["id"] == str(ica.id) for a in adj_data["items"])

    # 3. Get single adjustment details
    resp = await async_client.get(f"/api/v1/invoices/internal-adjustments/{ica.id}", headers=auth_header(cust_user, org))
    assert resp.status_code == 200
    assert resp.json()["status"] == "PENDING_CA_RECONCILIATION"
    assert resp.json()["amount"] == "500.00"
