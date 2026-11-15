"""
Phase 5A.7.1 — Security Closure Verification Test Suite

Comprehensive audit & verification of:
1. SEC-01: Standardized Foreign Resource Responses (HTTP 404 Not Found)
   - Verified across ALL customer-scoped detail endpoints:
     * Tax Invoices (GET /api/v1/invoices/{id})
     * Invoice Lines (GET /api/v1/invoices/{id}/lines)
     * Statutory Credit Notes (GET /api/v1/invoices/{id} type=CREDIT_NOTE)
     * Internal Credit Adjustments (GET /api/v1/invoices/internal-adjustments/{id})
     * Payment Receipts (GET /api/v1/payments/receipts/{id})
     * Receipt Allocations (GET /api/v1/payments/receipts/{id}/allocations)
     * Customer Billing Profiles (GET /api/v1/customers/{id}/billing-profile)
     * Customer Contracts (GET /api/v1/contracts/{id})
     * Outward Orders (GET /api/v1/outward-orders/{id})
   - Indistinguishable response status (404) and response body between foreign and nonexistent records.
   - Preservation of HTTP 401 for unauthenticated calls and HTTP 403 for customer mutations.

2. SEC-02: Export Rate Limiting & Architectural Limitations
   - Verification across ALL ten streaming CSV export routes:
     * /api/v1/financial-reports/statement/export
     * /api/v1/financial-reports/receivables/export
     * /api/v1/reports/customer-stock/export
     * /api/v1/reports/inward-history/export
     * /api/v1/reports/outward-history/export
     * /api/v1/reports/booking-history/export
     * /api/v1/reports/batch-ageing/export
     * /api/v1/reports/current-stock/export
     * /api/v1/reports/warehouse-capacity/export
     * /api/v1/reports/stock-ledger/export
   - Quota enforcement (10 exports/min default -> 11th returns HTTP 429 with Retry-After).
   - Multi-tenant / customer quota isolation.
   - Demonstration of process-local memory limitations and fail-open resilience.

3. SEC-03: Date-Range Guardrails Across Operational & Financial Endpoints
   - Rejection of inverted date ranges (to_date < from_date -> HTTP 400).
   - 365 calendar-day cap on operational queries and operational CSV exports.
   - Multi-year financial statement reconciliation window (730 calendar days).

4. SEC-04: Server-Side Refresh Session Lifecycle & Revocation
   - RefreshSession database record tracking and absolute expiry.
   - /api/v1/auth/logout revokes session in PostgreSQL and clears HttpOnly cookie.
   - Silent refresh blocked after logout (returns 401 Token reuse detected).
"""

import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import Request

import app.models as models
from app.core import security
from app.core.config import settings
from app.core.rate_limiter import export_rate_limiter, InMemorySlidingWindowRateLimiter
from app.models.enums import (
    UserRole,
    OrganizationStatus,
    ContractStatus,
    CustomerType,
    CustomerStatus,
    PaymentMode,
    PaymentReceiptStatus,
    InvoiceStatus,
    InvoiceType,
    InternalAdjustmentStatus,
    OutwardOrderStatus,
)
from app.models.billing import (
    Invoice,
    InvoiceLine,
    PaymentReceipt,
    PaymentAllocation,
    InternalCreditAdjustment,
)
from app.models.commercial import CustomerContract, TariffPlan, CustomerTariffAssignment
from app.models.outward import OutwardOrder
from app.models.refresh_session import RefreshSession


def auth_header(user: models.User, org: models.Organization) -> dict:
    token = security.create_access_token(
        user_id=user.id,
        organization_id=org.id,
        role=user.role.value,
    )
    return {"Authorization": f"Bearer {token}"}


async def setup_test_environment(db: AsyncSession, suffix: str):
    """Setup multi-tenant test fixtures with two distinct customers and full resource graph."""
    org = models.Organization(
        id=uuid.uuid4(),
        name=f"Sec Remediation Org {suffix}",
        code=f"SEC_{suffix.upper()}",
        status=OrganizationStatus.ACTIVE,
        legal_name=f"Sec Remediation {suffix} Pvt Ltd",
        trade_name=f"Sec Rem {suffix}",
        gstin="27AABCC1234D1Z5",
        pan="AABCC1234D",
        state_code="27",
        billing_address="Navi Mumbai, Maharashtra",
        registered_address="Navi Mumbai, Maharashtra",
    )
    db.add(org)
    await db.flush()

    manager = models.User(
        id=uuid.uuid4(),
        organization_id=org.id,
        email=f"manager_{suffix}@sec.com",
        password_hash=security.hash_password("Pass123!"),
        full_name=f"Manager {suffix}",
        role=UserRole.WAREHOUSE_MANAGER,
        is_active=True,
    )
    db.add(manager)

    # Customer 1 & User 1
    cust1 = models.Customer(
        id=uuid.uuid4(),
        organization_id=org.id,
        name=f"Customer 1 {suffix}",
        code=f"C1-{suffix.upper()}",
        customer_type=CustomerType.BUSINESS,
        status=CustomerStatus.ACTIVE,
        phone="9876543210",
        billing_address="Mumbai, MH",
        state_code="27",
        gstin="27XYZAB5678C1Z2",
        pan="XYZAB5678C",
    )
    # Customer 2 & User 2
    cust2 = models.Customer(
        id=uuid.uuid4(),
        organization_id=org.id,
        name=f"Customer 2 {suffix}",
        code=f"C2-{suffix.upper()}",
        customer_type=CustomerType.BUSINESS,
        status=CustomerStatus.ACTIVE,
        phone="9876543211",
        billing_address="Pune, MH",
        state_code="27",
        gstin="27XYZAB5678C1Z3",
        pan="XYZAB5678D",
    )
    db.add_all([cust1, cust2])
    await db.flush()

    user_cust1 = models.User(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=cust1.id,
        email=f"cust1_{suffix}@sec.com",
        password_hash=security.hash_password("Pass123!"),
        full_name=f"Customer User 1 {suffix}",
        role=UserRole.CUSTOMER,
        is_active=True,
    )
    user_cust2 = models.User(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=cust2.id,
        email=f"cust2_{suffix}@sec.com",
        password_hash=security.hash_password("Pass123!"),
        full_name=f"Customer User 2 {suffix}",
        role=UserRole.CUSTOMER,
        is_active=True,
    )
    db.add_all([user_cust1, user_cust2])
    await db.flush()

    # Create Warehouse
    warehouse = models.Warehouse(
        id=uuid.uuid4(),
        organization_id=org.id,
        name=f"Sec Warehouse {suffix}",
        code=f"WH_{suffix.upper()}",
        address="Turbhe MIDC, Navi Mumbai",
        is_active=True,
    )
    db.add(warehouse)
    await db.flush()

    # Create Tariff Plan
    tariff = TariffPlan(
        id=uuid.uuid4(),
        organization_id=org.id,
        name=f"Tariff {suffix}",
        code=f"TP_{suffix.upper()}",
        is_active=True,
        effective_from=date(2026, 1, 1),
        created_by_user_id=manager.id,
    )
    db.add(tariff)
    await db.flush()

    # Create Contract for Customer 1 and Customer 2
    contract_c1 = CustomerContract(
        id=uuid.uuid4(),
        organization_id=org.id,
        contract_number=f"CON-{suffix.upper()}-1",
        customer_id=cust1.id,
        warehouse_id=warehouse.id,
        tariff_plan_id=tariff.id,
        start_date=date(2026, 1, 1),
        status=ContractStatus.ACTIVE,
        created_by_user_id=manager.id,
    )
    contract_c2 = CustomerContract(
        id=uuid.uuid4(),
        organization_id=org.id,
        contract_number=f"CON-{suffix.upper()}-2",
        customer_id=cust2.id,
        warehouse_id=warehouse.id,
        tariff_plan_id=tariff.id,
        start_date=date(2026, 1, 1),
        status=ContractStatus.ACTIVE,
        created_by_user_id=manager.id,
    )
    db.add_all([contract_c1, contract_c2])
    await db.flush()

    # Create Customer Tariff Assignments for Customer 1 and Customer 2
    assign_c1 = CustomerTariffAssignment(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=cust1.id,
        tariff_plan_id=tariff.id,
        effective_from=date(2026, 1, 1),
        notes="Customer 1 private rate notes",
        is_active=True,
        created_by_user_id=manager.id,
    )
    assign_c2 = CustomerTariffAssignment(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=cust2.id,
        tariff_plan_id=tariff.id,
        effective_from=date(2026, 1, 1),
        notes="Customer 2 private rate notes",
        is_active=True,
        created_by_user_id=manager.id,
    )
    db.add_all([assign_c1, assign_c2])
    await db.flush()

    # Create Invoices & Lines for Customer 1
    run1 = models.BillingRun(
        id=uuid.uuid4(),
        organization_id=org.id,
        run_number=f"RUN1-{suffix.upper()}",
        customer_id=cust1.id,
        period_start=date(2026, 4, 1),
        period_end=date(2026, 4, 30),
        status=models.BillingRunStatus.FINALIZED,
        subtotal=Decimal("10000.00"),
        tax_amount=Decimal("1800.00"),
        total_amount=Decimal("11800.00"),
    )
    db.add(run1)
    await db.flush()

    inv1 = Invoice(
        id=uuid.uuid4(),
        organization_id=org.id,
        billing_run_id=run1.id,
        customer_id=cust1.id,
        invoice_number=f"INV-SEC-{suffix.upper()}-01",
        invoice_type=InvoiceType.TAX_INVOICE,
        status=InvoiceStatus.ISSUED,
        invoice_date=date(2026, 4, 30),
        due_date=date(2026, 5, 15),
        currency="INR",
        period_start=date(2026, 4, 1),
        period_end=date(2026, 4, 30),
        subtotal=Decimal("10000.00"),
        cgst_amount=Decimal("900.00"),
        sgst_amount=Decimal("900.00"),
        igst_amount=Decimal("0.00"),
        total_tax_amount=Decimal("1800.00"),
        total_amount=Decimal("11800.00"),
        paid_amount=Decimal("0.00"),
        balance_due=Decimal("11800.00"),
        customer_legal_name=f"Customer 1 {suffix} Ltd",
        customer_state_code="27",
        customer_billing_address="Mumbai, MH",
        org_legal_name="ColdChain360 Logistics",
        org_gstin="27AABCC1234D1Z5",
        org_state_code="27",
        org_billing_address="Navi Mumbai, MH",
        place_of_supply_state_code="27",
        is_inter_state=False,
        issued_at=datetime.now(timezone.utc),
    )
    db.add(inv1)
    await db.flush()

    inv1_line = InvoiceLine(
        id=uuid.uuid4(),
        organization_id=org.id,
        invoice_id=inv1.id,
        charge_line_id=uuid.uuid4(),
        line_number=1,
        charge_type="STORAGE",
        description="Cold Storage Bags",
        quantity=Decimal("100.00"),
        unit="BAGS",
        days_billed=30,
        unit_rate=Decimal("100.00"),
        rate_basis="MONTHLY",
        subtotal=Decimal("10000.00"),
        tax_category="TAXABLE",
        cgst_rate=Decimal("9.00"),
        cgst_amount=Decimal("900.00"),
        sgst_rate=Decimal("9.00"),
        sgst_amount=Decimal("900.00"),
        igst_rate=Decimal("0.00"),
        igst_amount=Decimal("0.00"),
        tax_amount=Decimal("1800.00"),
        total_amount=Decimal("11800.00"),
        sac_code="996721",
    )
    db.add(inv1_line)

    # Statutory Credit Note for Customer 1 with its own finalized billing run
    run_cn1 = models.BillingRun(
        id=uuid.uuid4(),
        organization_id=org.id,
        run_number=f"RUN-CN1-{suffix.upper()}",
        customer_id=cust1.id,
        period_start=date(2026, 4, 1),
        period_end=date(2026, 4, 30),
        status=models.BillingRunStatus.FINALIZED,
        subtotal=Decimal("1000.00"),
        tax_amount=Decimal("180.00"),
        total_amount=Decimal("1180.00"),
    )
    db.add(run_cn1)
    await db.flush()

    cn1 = Invoice(
        id=uuid.uuid4(),
        organization_id=org.id,
        billing_run_id=run_cn1.id,
        customer_id=cust1.id,
        original_invoice_id=inv1.id,
        invoice_number=f"CN-SEC-{suffix.upper()}-01",
        invoice_type=InvoiceType.CREDIT_NOTE,
        status=InvoiceStatus.ISSUED,
        invoice_date=date(2026, 5, 5),
        due_date=date(2026, 5, 5),
        currency="INR",
        period_start=date(2026, 4, 1),
        period_end=date(2026, 4, 30),
        subtotal=Decimal("1000.00"),
        cgst_amount=Decimal("90.00"),
        sgst_amount=Decimal("90.00"),
        igst_amount=Decimal("0.00"),
        total_tax_amount=Decimal("180.00"),
        total_amount=Decimal("1180.00"),
        paid_amount=Decimal("0.00"),
        balance_due=Decimal("1180.00"),
        customer_legal_name=f"Customer 1 {suffix} Ltd",
        customer_state_code="27",
        customer_billing_address="Mumbai, MH",
        org_legal_name="ColdChain360 Logistics",
        org_gstin="27AABCC1234D1Z5",
        org_state_code="27",
        org_billing_address="Navi Mumbai, MH",
        place_of_supply_state_code="27",
        is_inter_state=False,
        issued_at=datetime.now(timezone.utc),
    )
    db.add(cn1)

    # Internal Credit Adjustment for Customer 1 with its own finalized billing run
    run_ica1 = models.BillingRun(
        id=uuid.uuid4(),
        organization_id=org.id,
        run_number=f"RUN-ICA1-{suffix.upper()}",
        customer_id=cust1.id,
        period_start=date(2026, 4, 1),
        period_end=date(2026, 4, 30),
        status=models.BillingRunStatus.FINALIZED,
        subtotal=Decimal("500.00"),
        tax_amount=Decimal("0.00"),
        total_amount=Decimal("500.00"),
    )
    db.add(run_ica1)
    await db.flush()

    ica1 = InternalCreditAdjustment(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=cust1.id,
        billing_run_id=run_ica1.id,
        adjustment_number=f"ICA-SEC-{suffix.upper()}-01",
        status=InternalAdjustmentStatus.PENDING_CA_RECONCILIATION,
        amount=Decimal("500.00"),
        currency="INR",
        reason="Disputed handling surcharge",
        created_by_user_id=manager.id,
    )
    db.add(ica1)

    # Create Invoice & Lines for Customer 2
    run2 = models.BillingRun(
        id=uuid.uuid4(),
        organization_id=org.id,
        run_number=f"RUN2-{suffix.upper()}",
        customer_id=cust2.id,
        period_start=date(2026, 4, 1),
        period_end=date(2026, 4, 30),
        status=models.BillingRunStatus.FINALIZED,
        subtotal=Decimal("50000.00"),
        tax_amount=Decimal("9000.00"),
        total_amount=Decimal("59000.00"),
    )
    db.add(run2)
    await db.flush()

    inv2 = Invoice(
        id=uuid.uuid4(),
        organization_id=org.id,
        billing_run_id=run2.id,
        customer_id=cust2.id,
        invoice_number=f"INV-SEC-{suffix.upper()}-02",
        invoice_type=InvoiceType.TAX_INVOICE,
        status=InvoiceStatus.ISSUED,
        invoice_date=date(2026, 4, 30),
        due_date=date(2026, 5, 15),
        currency="INR",
        period_start=date(2026, 4, 1),
        period_end=date(2026, 4, 30),
        subtotal=Decimal("50000.00"),
        cgst_amount=Decimal("4500.00"),
        sgst_amount=Decimal("4500.00"),
        igst_amount=Decimal("0.00"),
        total_tax_amount=Decimal("9000.00"),
        total_amount=Decimal("59000.00"),
        paid_amount=Decimal("0.00"),
        balance_due=Decimal("59000.00"),
        customer_legal_name=f"Customer 2 {suffix} Ltd",
        customer_state_code="27",
        customer_billing_address="Pune, MH",
        org_legal_name="ColdChain360 Logistics",
        org_gstin="27AABCC1234D1Z5",
        org_state_code="27",
        org_billing_address="Navi Mumbai, MH",
        place_of_supply_state_code="27",
        is_inter_state=False,
        issued_at=datetime.now(timezone.utc),
    )
    db.add(inv2)
    await db.flush()

    inv2_line = InvoiceLine(
        id=uuid.uuid4(),
        organization_id=org.id,
        invoice_id=inv2.id,
        charge_line_id=uuid.uuid4(),
        line_number=1,
        charge_type="STORAGE",
        description="Cold Storage Crates",
        quantity=Decimal("500.00"),
        unit="CRATES",
        days_billed=30,
        unit_rate=Decimal("100.00"),
        rate_basis="MONTHLY",
        subtotal=Decimal("50000.00"),
        tax_category="TAXABLE",
        cgst_rate=Decimal("9.00"),
        cgst_amount=Decimal("4500.00"),
        sgst_rate=Decimal("9.00"),
        sgst_amount=Decimal("4500.00"),
        igst_rate=Decimal("0.00"),
        igst_amount=Decimal("0.00"),
        tax_amount=Decimal("9000.00"),
        total_amount=Decimal("59000.00"),
        sac_code="996721",
    )
    db.add(inv2_line)

    # Statutory Credit Note for Customer 2 with its own finalized billing run
    run_cn2 = models.BillingRun(
        id=uuid.uuid4(),
        organization_id=org.id,
        run_number=f"RUN-CN2-{suffix.upper()}",
        customer_id=cust2.id,
        period_start=date(2026, 4, 1),
        period_end=date(2026, 4, 30),
        status=models.BillingRunStatus.FINALIZED,
        subtotal=Decimal("5000.00"),
        tax_amount=Decimal("900.00"),
        total_amount=Decimal("5900.00"),
    )
    db.add(run_cn2)
    await db.flush()

    cn2 = Invoice(
        id=uuid.uuid4(),
        organization_id=org.id,
        billing_run_id=run_cn2.id,
        customer_id=cust2.id,
        original_invoice_id=inv2.id,
        invoice_number=f"CN-SEC-{suffix.upper()}-02",
        invoice_type=InvoiceType.CREDIT_NOTE,
        status=InvoiceStatus.ISSUED,
        invoice_date=date(2026, 5, 6),
        due_date=date(2026, 5, 6),
        currency="INR",
        period_start=date(2026, 4, 1),
        period_end=date(2026, 4, 30),
        subtotal=Decimal("5000.00"),
        cgst_amount=Decimal("450.00"),
        sgst_amount=Decimal("450.00"),
        igst_amount=Decimal("0.00"),
        total_tax_amount=Decimal("900.00"),
        total_amount=Decimal("5900.00"),
        paid_amount=Decimal("0.00"),
        balance_due=Decimal("5900.00"),
        customer_legal_name=f"Customer 2 {suffix} Ltd",
        customer_state_code="27",
        customer_billing_address="Pune, MH",
        org_legal_name="ColdChain360 Logistics",
        org_gstin="27AABCC1234D1Z5",
        org_state_code="27",
        org_billing_address="Navi Mumbai, MH",
        place_of_supply_state_code="27",
        is_inter_state=False,
        issued_at=datetime.now(timezone.utc),
    )
    db.add(cn2)

    # Internal Credit Adjustment for Customer 2 with its own finalized billing run
    run_ica2 = models.BillingRun(
        id=uuid.uuid4(),
        organization_id=org.id,
        run_number=f"RUN-ICA2-{suffix.upper()}",
        customer_id=cust2.id,
        period_start=date(2026, 4, 1),
        period_end=date(2026, 4, 30),
        status=models.BillingRunStatus.FINALIZED,
        subtotal=Decimal("1500.00"),
        tax_amount=Decimal("0.00"),
        total_amount=Decimal("1500.00"),
    )
    db.add(run_ica2)
    await db.flush()

    ica2 = InternalCreditAdjustment(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=cust2.id,
        billing_run_id=run_ica2.id,
        adjustment_number=f"ICA-SEC-{suffix.upper()}-02",
        status=InternalAdjustmentStatus.PENDING_CA_RECONCILIATION,
        amount=Decimal("1500.00"),
        currency="INR",
        reason="Storage shortfall adjustment",
        created_by_user_id=manager.id,
    )
    db.add(ica2)

    # Create Payment Receipt & Allocation for Customer 1
    rcpt1 = PaymentReceipt(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=cust1.id,
        receipt_number=f"REC-SEC-{suffix.upper()}-01",
        payment_date=date(2026, 5, 2),
        amount=Decimal("11800.00"),
        unallocated_amount=Decimal("0.00"),
        payment_mode=PaymentMode.NEFT,
        reference_number=f"NEFT-{suffix.upper()}-01",
        status=PaymentReceiptStatus.ALLOCATED,
        recorded_by_user_id=manager.id,
    )
    db.add(rcpt1)
    await db.flush()

    alloc1 = PaymentAllocation(
        id=uuid.uuid4(),
        organization_id=org.id,
        payment_receipt_id=rcpt1.id,
        invoice_id=inv1.id,
        allocated_amount=Decimal("11800.00"),
        allocated_by_user_id=manager.id,
        allocated_at=datetime.now(timezone.utc),
    )
    db.add(alloc1)

    # Create Payment Receipt & Allocation for Customer 2
    rcpt2 = PaymentReceipt(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=cust2.id,
        receipt_number=f"REC-SEC-{suffix.upper()}-02",
        payment_date=date(2026, 5, 5),
        amount=Decimal("20000.00"),
        unallocated_amount=Decimal("15000.00"),
        payment_mode=PaymentMode.RTGS,
        reference_number=f"RTGS-{suffix.upper()}-02",
        status=PaymentReceiptStatus.PARTIALLY_ALLOCATED,
        recorded_by_user_id=manager.id,
    )
    db.add(rcpt2)
    await db.flush()

    alloc2 = PaymentAllocation(
        id=uuid.uuid4(),
        organization_id=org.id,
        payment_receipt_id=rcpt2.id,
        invoice_id=inv2.id,
        allocated_amount=Decimal("5000.00"),
        allocated_by_user_id=manager.id,
        allocated_at=datetime.now(timezone.utc),
    )
    db.add(alloc2)

    # Create Outward Orders for Customer 1 and Customer 2
    order1 = OutwardOrder(
        id=uuid.uuid4(),
        organization_id=org.id,
        order_number=f"ORD-SEC-{suffix.upper()}-01",
        customer_id=cust1.id,
        warehouse_id=warehouse.id,
        order_date=date(2026, 5, 8),
        status=OutwardOrderStatus.DRAFT,
        created_by_user_id=manager.id,
    )
    order2 = OutwardOrder(
        id=uuid.uuid4(),
        organization_id=org.id,
        order_number=f"ORD-SEC-{suffix.upper()}-02",
        customer_id=cust2.id,
        warehouse_id=warehouse.id,
        order_date=date(2026, 5, 10),
        status=OutwardOrderStatus.DRAFT,
        created_by_user_id=manager.id,
    )
    db.add_all([order1, order2])

    await db.commit()

    return {
        "org": org,
        "manager": manager,
        "cust1": cust1,
        "cust2": cust2,
        "user_cust1": user_cust1,
        "user_cust2": user_cust2,
        "inv1": inv1,
        "inv2": inv2,
        "cn1": cn1,
        "cn2": cn2,
        "ica1": ica1,
        "ica2": ica2,
        "rcpt1": rcpt1,
        "rcpt2": rcpt2,
        "alloc1": alloc1,
        "alloc2": alloc2,
        "order1": order1,
        "order2": order2,
        "contract_c1": contract_c1,
        "contract_c2": contract_c2,
        "assign_c1": assign_c1,
        "assign_c2": assign_c2,
    }


# ============================================================================
# 1. SEC-01: Comprehensive Endpoint Coverage Tests
# ============================================================================

@pytest.mark.asyncio
async def test_sec01_complete_detail_endpoints_coverage(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """
    SEC-01 Requirement:
    - Verify EVERY customer-scoped detail resource individually:
      1. Tax Invoice
      2. Invoice Lines
      3. Statutory Credit Note
      4. Internal Credit Adjustment
      5. Payment Receipt
      6. Receipt Allocations
      7. Customer Billing Profile
      8. Customer Contract
      9. Outward Order
    - Verify:
      * Authenticated customer accesses own resource (200 OK)
      * Foreign customer resource returns 404 Not Found
      * Nonexistent resource returns 404 Not Found
      * Response body and status between foreign and nonexistent are identical/indistinguishable
      * Unauthenticated request returns 401 Unauthorized
      * Customer mutation attempt returns 403 Forbidden
    """
    suffix = uuid.uuid4().hex[:6]
    env = await setup_test_environment(test_db, suffix)
    headers_c1 = auth_header(env["user_cust1"], env["org"])
    random_uuid = uuid.uuid4()

    # --- 1.1 Tax Invoice Detail Lookup ---
    # Owned -> 200 OK
    resp_inv_owned = await async_client.get(f"/api/v1/invoices/{env['inv1'].id}", headers=headers_c1)
    assert resp_inv_owned.status_code == 200
    assert resp_inv_owned.json()["id"] == str(env["inv1"].id)
    # Foreign -> 404 Not Found
    resp_inv_foreign = await async_client.get(f"/api/v1/invoices/{env['inv2'].id}", headers=headers_c1)
    assert resp_inv_foreign.status_code == 404
    # Nonexistent -> 404 Not Found
    resp_inv_nonexistent = await async_client.get(f"/api/v1/invoices/{random_uuid}", headers=headers_c1)
    assert resp_inv_nonexistent.status_code == 404
    # Indistinguishable error format
    assert f"Invoice {env['inv2'].id} not found" in resp_inv_foreign.json()["detail"]
    assert f"Invoice {random_uuid} not found" in resp_inv_nonexistent.json()["detail"]
    # Unauthenticated -> 401
    assert (await async_client.get(f"/api/v1/invoices/{env['inv1'].id}")).status_code == 401

    # --- 1.2 Invoice Lines Lookup ---
    # Owned -> 200 OK
    resp_lines_owned = await async_client.get(f"/api/v1/invoices/{env['inv1'].id}/lines", headers=headers_c1)
    assert resp_lines_owned.status_code == 200
    assert len(resp_lines_owned.json()) >= 1
    # Foreign -> 404 Not Found
    resp_lines_foreign = await async_client.get(f"/api/v1/invoices/{env['inv2'].id}/lines", headers=headers_c1)
    assert resp_lines_foreign.status_code == 404
    # Nonexistent -> 404 Not Found
    resp_lines_nonexistent = await async_client.get(f"/api/v1/invoices/{random_uuid}/lines", headers=headers_c1)
    assert resp_lines_nonexistent.status_code == 404
    # Indistinguishable
    assert f"Invoice {env['inv2'].id} not found" in resp_lines_foreign.json()["detail"]
    assert f"Invoice {random_uuid} not found" in resp_lines_nonexistent.json()["detail"]
    # Unauthenticated -> 401
    assert (await async_client.get(f"/api/v1/invoices/{env['inv1'].id}/lines")).status_code == 401

    # --- 1.3 Statutory Credit Note Lookup ---
    # Owned -> 200 OK
    resp_cn_owned = await async_client.get(f"/api/v1/invoices/{env['cn1'].id}", headers=headers_c1)
    assert resp_cn_owned.status_code == 200
    assert resp_cn_owned.json()["invoice_type"] == "CREDIT_NOTE"
    # Foreign -> 404 Not Found
    resp_cn_foreign = await async_client.get(f"/api/v1/invoices/{env['cn2'].id}", headers=headers_c1)
    assert resp_cn_foreign.status_code == 404
    # Nonexistent -> 404 Not Found
    resp_cn_nonexistent = await async_client.get(f"/api/v1/invoices/{random_uuid}", headers=headers_c1)
    assert resp_cn_nonexistent.status_code == 404
    assert f"Invoice {env['cn2'].id} not found" in resp_cn_foreign.json()["detail"]
    # Unauthenticated -> 401
    assert (await async_client.get(f"/api/v1/invoices/{env['cn1'].id}")).status_code == 401

    # --- 1.4 Internal Credit Adjustment Lookup ---
    # Owned -> 200 OK
    resp_ica_owned = await async_client.get(f"/api/v1/invoices/internal-adjustments/{env['ica1'].id}", headers=headers_c1)
    assert resp_ica_owned.status_code == 200
    assert resp_ica_owned.json()["id"] == str(env["ica1"].id)
    # Foreign -> 404 Not Found
    resp_ica_foreign = await async_client.get(f"/api/v1/invoices/internal-adjustments/{env['ica2'].id}", headers=headers_c1)
    assert resp_ica_foreign.status_code == 404
    # Nonexistent -> 404 Not Found
    resp_ica_nonexistent = await async_client.get(f"/api/v1/invoices/internal-adjustments/{random_uuid}", headers=headers_c1)
    assert resp_ica_nonexistent.status_code == 404
    # Indistinguishable error format
    assert f"Internal credit adjustment {env['ica2'].id} not found" in resp_ica_foreign.json()["detail"]
    assert f"Internal credit adjustment {random_uuid} not found" in resp_ica_nonexistent.json()["detail"]
    # Unauthenticated -> 401
    assert (await async_client.get(f"/api/v1/invoices/internal-adjustments/{env['ica1'].id}")).status_code == 401

    # --- 1.5 Payment Receipt Detail Lookup ---
    # Owned -> 200 OK
    resp_rcpt_owned = await async_client.get(f"/api/v1/payments/receipts/{env['rcpt1'].id}", headers=headers_c1)
    assert resp_rcpt_owned.status_code == 200
    assert resp_rcpt_owned.json()["id"] == str(env["rcpt1"].id)
    # Foreign -> 404 Not Found
    resp_rcpt_foreign = await async_client.get(f"/api/v1/payments/receipts/{env['rcpt2'].id}", headers=headers_c1)
    assert resp_rcpt_foreign.status_code == 404
    # Nonexistent -> 404 Not Found
    resp_rcpt_nonexistent = await async_client.get(f"/api/v1/payments/receipts/{random_uuid}", headers=headers_c1)
    assert resp_rcpt_nonexistent.status_code == 404
    # Indistinguishable error format
    assert f"Payment receipt {env['rcpt2'].id} not found." in resp_rcpt_foreign.json()["detail"]
    assert f"Payment receipt {random_uuid} not found." in resp_rcpt_nonexistent.json()["detail"]
    # Unauthenticated -> 401
    assert (await async_client.get(f"/api/v1/payments/receipts/{env['rcpt1'].id}")).status_code == 401

    # --- 1.6 Payment Receipt Allocations Lookup ---
    # Owned -> 200 OK
    resp_alloc_owned = await async_client.get(f"/api/v1/payments/receipts/{env['rcpt1'].id}/allocations", headers=headers_c1)
    assert resp_alloc_owned.status_code == 200
    assert len(resp_alloc_owned.json()) >= 1
    # Foreign -> 404 Not Found
    resp_alloc_foreign = await async_client.get(f"/api/v1/payments/receipts/{env['rcpt2'].id}/allocations", headers=headers_c1)
    assert resp_alloc_foreign.status_code == 404
    # Nonexistent -> 404 Not Found
    resp_alloc_nonexistent = await async_client.get(f"/api/v1/payments/receipts/{random_uuid}/allocations", headers=headers_c1)
    assert resp_alloc_nonexistent.status_code == 404
    assert f"Payment receipt {env['rcpt2'].id} not found." in resp_alloc_foreign.json()["detail"]
    # Unauthenticated -> 401
    assert (await async_client.get(f"/api/v1/payments/receipts/{env['rcpt1'].id}/allocations")).status_code == 401

    # --- 1.7 Customer Billing Profile Lookup ---
    # Owned -> 200 OK
    resp_prof_owned = await async_client.get(f"/api/v1/customers/{env['cust1'].id}/billing-profile", headers=headers_c1)
    assert resp_prof_owned.status_code == 200
    assert resp_prof_owned.json()["name"] == env["cust1"].name
    # Foreign -> 404 Not Found
    resp_prof_foreign = await async_client.get(f"/api/v1/customers/{env['cust2'].id}/billing-profile", headers=headers_c1)
    assert resp_prof_foreign.status_code == 404
    # Nonexistent -> 404 Not Found
    resp_prof_nonexistent = await async_client.get(f"/api/v1/customers/{random_uuid}/billing-profile", headers=headers_c1)
    assert resp_prof_nonexistent.status_code == 404
    # Exactly identical error detail string
    assert resp_prof_foreign.json()["detail"] == resp_prof_nonexistent.json()["detail"]
    assert "Customer not found in this organization." in resp_prof_foreign.json()["detail"]
    # Unauthenticated -> 401
    assert (await async_client.get(f"/api/v1/customers/{env['cust1'].id}/billing-profile")).status_code == 401
    # Customer mutation attempt -> 403 Forbidden
    resp_prof_mutate = await async_client.patch(
        f"/api/v1/customers/{env['cust1'].id}/billing-profile",
        headers=headers_c1,
        json={"credit_period_days": 45},
    )
    assert resp_prof_mutate.status_code == 403

    # --- 1.8 Customer Contract Lookup ---
    # Owned -> 200 OK
    resp_con_owned = await async_client.get(f"/api/v1/contracts/{env['contract_c1'].id}", headers=headers_c1)
    assert resp_con_owned.status_code == 200
    assert resp_con_owned.json()["id"] == str(env["contract_c1"].id)
    # Foreign -> 404 Not Found
    resp_con_foreign = await async_client.get(f"/api/v1/contracts/{env['contract_c2'].id}", headers=headers_c1)
    assert resp_con_foreign.status_code == 404
    # Nonexistent -> 404 Not Found
    resp_con_nonexistent = await async_client.get(f"/api/v1/contracts/{random_uuid}", headers=headers_c1)
    assert resp_con_nonexistent.status_code == 404
    # Exactly identical error detail string
    assert resp_con_foreign.json()["detail"] == resp_con_nonexistent.json()["detail"]
    assert "Customer contract not found." in resp_con_foreign.json()["detail"]
    # Unauthenticated -> 401
    assert (await async_client.get(f"/api/v1/contracts/{env['contract_c1'].id}")).status_code == 401
    # Customer contract creation attempt -> 403 Forbidden
    resp_con_mutate = await async_client.post(
        "/api/v1/contracts",
        headers=headers_c1,
        json={
            "customer_id": str(env["cust1"].id),
            "warehouse_id": str(env["org"].id),
            "tariff_plan_id": str(env["org"].id),
            "start_date": "2026-06-01",
        },
    )
    assert resp_con_mutate.status_code == 403

    # --- 1.9 Outward Order Detail Lookup ---
    # Owned -> 200 OK
    resp_ord_owned = await async_client.get(f"/api/v1/outward-orders/{env['order1'].id}", headers=headers_c1)
    assert resp_ord_owned.status_code == 200
    assert resp_ord_owned.json()["id"] == str(env["order1"].id)
    # Foreign -> 404 Not Found
    resp_ord_foreign = await async_client.get(f"/api/v1/outward-orders/{env['order2'].id}", headers=headers_c1)
    assert resp_ord_foreign.status_code == 404
    # Nonexistent -> 404 Not Found
    resp_ord_nonexistent = await async_client.get(f"/api/v1/outward-orders/{random_uuid}", headers=headers_c1)
    assert resp_ord_nonexistent.status_code == 404
    # Exactly identical error detail string
    assert resp_ord_foreign.json()["detail"] == resp_ord_nonexistent.json()["detail"]
    assert "Outward order not found" in resp_ord_foreign.json()["detail"]
    # Unauthenticated -> 401
    assert (await async_client.get(f"/api/v1/outward-orders/{env['order1'].id}")).status_code == 401

    # --- 1.10 Customer Tariff Assignment Detail Lookup (Phase 5A.7.3 Fix) ---
    # Owned -> 200 OK (with notes stripped for customer)
    resp_assign_owned = await async_client.get(
        f"/api/v1/customer-tariff-assignments/{env['assign_c1'].id}",
        headers=headers_c1,
    )
    assert resp_assign_owned.status_code == 200
    assert resp_assign_owned.json()["id"] == str(env["assign_c1"].id)
    assert resp_assign_owned.json()["notes"] is None
    # Foreign -> 404 Not Found (Previously 403 oracle; now uniform 404)
    resp_assign_foreign = await async_client.get(
        f"/api/v1/customer-tariff-assignments/{env['assign_c2'].id}",
        headers=headers_c1,
    )
    assert resp_assign_foreign.status_code == 404
    # Nonexistent -> 404 Not Found
    resp_assign_nonexistent = await async_client.get(
        f"/api/v1/customer-tariff-assignments/{random_uuid}",
        headers=headers_c1,
    )
    assert resp_assign_nonexistent.status_code == 404
    # Indistinguishable error detail
    assert resp_assign_foreign.json()["detail"] == resp_assign_nonexistent.json()["detail"]
    assert "Tariff assignment not found." in resp_assign_foreign.json()["detail"]
    # Unauthenticated -> 401
    assert (await async_client.get(f"/api/v1/customer-tariff-assignments/{env['assign_c1'].id}")).status_code == 401
    # Customer mutation attempt -> 403 Forbidden
    resp_assign_mutate = await async_client.patch(
        f"/api/v1/customer-tariff-assignments/{env['assign_c1'].id}",
        headers=headers_c1,
        json={"notes": "Malicious update"},
    )
    assert resp_assign_mutate.status_code == 403
    # Authorized staff access -> 200 OK (with notes visible)
    headers_mgr = auth_header(env["manager"], env["org"])
    resp_assign_staff = await async_client.get(
        f"/api/v1/customer-tariff-assignments/{env['assign_c1'].id}",
        headers=headers_mgr,
    )
    assert resp_assign_staff.status_code == 200
    assert resp_assign_staff.json()["notes"] == "Customer 1 private rate notes"

    # --- 1.11 Forbidden Customer Mutations ---
    # Customer cannot record payment receipts (staff only) -> 403 Forbidden
    resp_mutate_rcpt = await async_client.post(
        "/api/v1/payments/receipts",
        headers=headers_c1,
        json={
            "customer_id": str(env["cust1"].id),
            "amount": "1000.00",
            "payment_mode": "NEFT",
            "reference_number": "MALICIOUS",
            "payment_date": date.today().isoformat(),
        },
    )
    assert resp_mutate_rcpt.status_code == 403


# ============================================================================
# 2. SEC-02: Complete Export Route Coverage Tests
# ============================================================================

@pytest.mark.asyncio
async def test_sec02_all_ten_export_routes_coverage(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """
    SEC-02 Requirement:
    - Verify rate limiting and authentication across ALL TEN CSV export routes:
      1. /api/v1/financial-reports/statement/export
      2. /api/v1/financial-reports/receivables/export
      3. /api/v1/reports/customer-stock/export
      4. /api/v1/reports/inward-history/export
      5. /api/v1/reports/outward-history/export
      6. /api/v1/reports/booking-history/export
      7. /api/v1/reports/batch-ageing/export
      8. /api/v1/reports/current-stock/export
      9. /api/v1/reports/warehouse-capacity/export
      10. /api/v1/reports/stock-ledger/export
    - For EACH route:
      * Unauthenticated request -> HTTP 401 Unauthorized (auth evaluated before quota)
      * Authenticated request -> HTTP 200 OK with text/csv StreamingResponse
    - Quota exhaustion -> HTTP 429 Too Many Requests with integer Retry-After
    - Independent quota isolation between distinct users
    """
    suffix = uuid.uuid4().hex[:6]
    env = await setup_test_environment(test_db, suffix)
    headers_c1 = auth_header(env["user_cust1"], env["org"])
    headers_c2 = auth_header(env["user_cust2"], env["org"])
    headers_mgr = auth_header(env["manager"], env["org"])

    await export_rate_limiter.reset()

    # Route definitions and appropriate user roles
    export_routes = [
        ("financial_statement", "/api/v1/financial-reports/statement/export?from_date=2026-04-01&to_date=2026-04-30", headers_c1),
        ("financial_receivables", "/api/v1/financial-reports/receivables/export?as_of_date=2026-04-30", headers_mgr),
        ("customer_stock", "/api/v1/reports/customer-stock/export", headers_c1),
        ("inward_history", "/api/v1/reports/inward-history/export?from_date=2026-04-01&to_date=2026-04-30", headers_c1),
        ("outward_history", "/api/v1/reports/outward-history/export?from_date=2026-04-01&to_date=2026-04-30", headers_c1),
        ("booking_history", "/api/v1/reports/booking-history/export?from_date=2026-04-01&to_date=2026-04-30", headers_c1),
        ("batch_ageing", "/api/v1/reports/batch-ageing/export?as_of_date=2026-04-30", headers_c1),
        ("current_stock", "/api/v1/reports/current-stock/export", headers_c1),
        ("warehouse_capacity", "/api/v1/reports/warehouse-capacity/export", headers_mgr),
        ("stock_ledger", "/api/v1/reports/stock-ledger/export?from_date=2026-04-01&to_date=2026-04-30", headers_mgr),
    ]

    assert len(export_routes) == 10, "Must cover exactly 10 streaming CSV export endpoints."

    # 1. Verify all 10 endpoints enforce HTTP 401 when unauthenticated
    for name, path, _ in export_routes:
        unauth_resp = await async_client.get(path)
        assert unauth_resp.status_code == 401, f"{name} must return 401 when unauthenticated, got {unauth_resp.status_code}"

    # 2. Verify all 10 endpoints succeed with text/csv StreamingResponse when authenticated
    for name, path, auth in export_routes:
        await export_rate_limiter.reset()
        resp = await async_client.get(path, headers=auth)
        assert resp.status_code == 200, f"{name} failed with {resp.status_code}: {resp.text}"
        assert "text/csv" in resp.headers.get("content-type", "").lower()
        assert "Content-Disposition" in resp.headers, f"{name} missing Content-Disposition streaming header"

    # 3. Exhaust quota on the primary customer endpoint to verify 429 and Retry-After
    await export_rate_limiter.reset()
    test_path = "/api/v1/financial-reports/statement/export?from_date=2026-04-01&to_date=2026-04-30"
    limit = settings.EXPORT_RATE_LIMIT_PER_MINUTE  # Default: 10

    for i in range(limit):
        res = await async_client.get(test_path, headers=headers_c1)
        assert res.status_code == 200, f"Request {i+1} failed"

    # 11th request returns 429
    res_429 = await async_client.get(test_path, headers=headers_c1)
    assert res_429.status_code == 429
    assert "Retry-After" in res_429.headers
    retry_after = int(res_429.headers["Retry-After"])
    assert retry_after > 0
    assert "Export rate limit exceeded" in res_429.json()["detail"]

    # 4. Confirm Customer 2 quota remains completely unaffected (isolation)
    res_c2 = await async_client.get(test_path, headers=headers_c2)
    assert res_c2.status_code == 200, "Customer 2 quota should not be affected by Customer 1"

    # 5. Reset clears quota
    await export_rate_limiter.reset()
    res_restored = await async_client.get(test_path, headers=headers_c1)
    assert res_restored.status_code == 200


# ============================================================================
# 3. SEC-02: Rate Limiter Architectural Limitations & Fail-Open Verification
# ============================================================================

@pytest.mark.asyncio
async def test_sec02_rate_limiter_architectural_limitations():
    """
    SEC-02 Architectural Audit:
    - Demonstrates that process-local in-memory limiters do not share quotas across processes/workers.
    - Demonstrates that restarting/re-instantiating resets buckets.
    - Demonstrates fail-open resilience (internal error does not bring down request).
    """
    # Create two separate limiter instances representing two separate Uvicorn workers
    worker1_limiter = InMemorySlidingWindowRateLimiter(default_limit=2, window_seconds=60.0)
    worker2_limiter = InMemorySlidingWindowRateLimiter(default_limit=2, window_seconds=60.0)

    class DummyRequest:
        url = type("URL", (), {"path": "/export"})()
        client = type("Client", (), {"host": "127.0.0.1"})()

    dummy_user = type("DummyUser", (), {"id": uuid.uuid4()})()
    req = DummyRequest()

    # Worker 1 receives 2 requests -> quota consumed
    await worker1_limiter.check_rate_limit(req, current_user=dummy_user, limit_override=2)
    await worker1_limiter.check_rate_limit(req, current_user=dummy_user, limit_override=2)

    # Worker 1 receives 3rd request -> raises HTTP 429
    with pytest.raises(Exception) as exc_info:
        await worker1_limiter.check_rate_limit(req, current_user=dummy_user, limit_override=2)
    assert exc_info.value.status_code == 429

    # Worker 2 has NOT seen these requests: process isolation means Worker 2 quota is still fresh (0/2)
    # This demonstrates the multi-worker limitation documented in Phase 5A.7.1
    count_w2 = await worker2_limiter.get_count(f"user:{dummy_user.id}")
    assert count_w2 == 0
    # Request to Worker 2 succeeds
    await worker2_limiter.check_rate_limit(req, current_user=dummy_user, limit_override=2)
    assert await worker2_limiter.get_count(f"user:{dummy_user.id}") == 1

    # Reset clears worker 1
    await worker1_limiter.reset()
    assert await worker1_limiter.get_count(f"user:{dummy_user.id}") == 0

    # Fail-Open resilience test: if rate limiter internals encounter an unexpected error, it does not raise 500
    corrupt_limiter = InMemorySlidingWindowRateLimiter(default_limit=2, window_seconds=60.0)
    # Corrupt internal bucket structure with incompatible data type
    corrupt_limiter._buckets[f"user:{dummy_user.id}"] = "not_a_list"  # will cause TypeError on iteration
    # Should catch error, log it, and fail-open (no exception raised)
    await corrupt_limiter.check_rate_limit(req, current_user=dummy_user, limit_override=2)


# ============================================================================
# 4. SEC-03: Date-Range Guardrails Across Operational & Financial Endpoints
# ============================================================================

@pytest.mark.asyncio
async def test_sec03_date_range_guardrails_operational_and_statement(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """
    SEC-03 Requirement:
    - Reject to_date < from_date with HTTP 400 across all reporting routes and CSV exports.
    - Operational history cap: 365 calendar days (366 days -> HTTP 400).
    - Multi-year financial statement reconciliation window: 730 calendar days (731 days -> HTTP 400).
    """
    suffix = uuid.uuid4().hex[:6]
    env = await setup_test_environment(test_db, suffix)
    headers_c1 = auth_header(env["user_cust1"], env["org"])
    headers_mgr = auth_header(env["manager"], env["org"])

    await export_rate_limiter.reset()

    # --- 1. Inverted Ranges (to_date < from_date -> HTTP 400) ---
    # Statement JSON
    resp = await async_client.get("/api/v1/financial-reports/statement?from_date=2026-05-30&to_date=2026-05-01", headers=headers_c1)
    assert resp.status_code == 400
    assert "cannot be earlier than" in resp.json()["detail"]

    # Statement CSV export
    resp_exp = await async_client.get("/api/v1/financial-reports/statement/export?from_date=2026-05-30&to_date=2026-05-01", headers=headers_c1)
    assert resp_exp.status_code == 400
    assert "cannot be earlier than" in resp_exp.json()["detail"]

    # Inward History JSON
    resp_in = await async_client.get("/api/v1/reports/inward-history?from_date=2026-05-30&to_date=2026-05-01", headers=headers_c1)
    assert resp_in.status_code == 400
    assert "cannot be after" in resp_in.json()["detail"]

    # Inward History CSV export
    resp_in_exp = await async_client.get("/api/v1/reports/inward-history/export?from_date=2026-05-30&to_date=2026-05-01", headers=headers_c1)
    assert resp_in_exp.status_code == 400
    assert "cannot be after" in resp_in_exp.json()["detail"]

    # Outward History JSON
    resp_out = await async_client.get("/api/v1/reports/outward-history?from_date=2026-05-30&to_date=2026-05-01", headers=headers_c1)
    assert resp_out.status_code == 400

    # Stock Ledger CSV export (Staff)
    resp_ledger_rev = await async_client.get("/api/v1/reports/stock-ledger/export?from_date=2026-05-30&to_date=2026-05-01", headers=headers_mgr)
    assert resp_ledger_rev.status_code == 400

    # --- 2. Operational 365-Day Cap ---
    # Exactly 365 calendar days -> 200 OK
    resp_in_365 = await async_client.get("/api/v1/reports/inward-history?from_date=2025-01-01&to_date=2025-12-31", headers=headers_c1)
    assert resp_in_365.status_code == 200

    # 366 calendar days -> 400 Bad Request
    resp_in_366 = await async_client.get("/api/v1/reports/inward-history?from_date=2025-01-01&to_date=2026-01-01", headers=headers_c1)
    assert resp_in_366.status_code == 400
    assert "365 calendar days" in resp_in_366.json()["detail"]

    # 366 calendar days on CSV export -> 400 Bad Request
    resp_in_exp_366 = await async_client.get("/api/v1/reports/inward-history/export?from_date=2025-01-01&to_date=2026-01-01", headers=headers_c1)
    assert resp_in_exp_366.status_code == 400
    assert "365 calendar days" in resp_in_exp_366.json()["detail"]

    # --- 3. Financial Statement Reconciliation Window (up to 730 days) ---
    # 500 calendar days (> 365 operational cap) -> 200 OK for statement JSON
    resp_stmt_500 = await async_client.get("/api/v1/financial-reports/statement?from_date=2025-01-01&to_date=2026-05-15", headers=headers_c1)
    assert resp_stmt_500.status_code == 200

    # 500 calendar days -> 200 OK for statement CSV export
    await export_rate_limiter.reset()
    resp_stmt_exp_500 = await async_client.get("/api/v1/financial-reports/statement/export?from_date=2025-01-01&to_date=2026-05-15", headers=headers_c1)
    assert resp_stmt_exp_500.status_code == 200
    assert "text/csv" in resp_stmt_exp_500.headers.get("content-type", "")

    # Exceeding 730 days: 731 calendar days -> 400 Bad Request
    from_d = date(2024, 1, 1)
    to_d = from_d + timedelta(days=730)
    resp_stmt_731 = await async_client.get(f"/api/v1/financial-reports/statement?from_date={from_d}&to_date={to_d}", headers=headers_c1)
    assert resp_stmt_731.status_code == 400
    assert "730 calendar days" in resp_stmt_731.json()["detail"]


# ============================================================================
# 5. SEC-04: Server-Side Refresh Session Lifecycle & Revocation
# ============================================================================

@pytest.mark.asyncio
async def test_sec04_server_refresh_session_lifecycle(
    async_client: AsyncClient,
    test_db: AsyncSession,
):
    """
    SEC-04 Server-Side Verification:
    - User login creates active RefreshSession with expires_at (7 days).
    - Logout endpoint marks RefreshSession.revoked_at in database and clears HttpOnly cookie.
    - Subsequent attempt to use revoked refresh cookie fails with HTTP 401 Unauthorized.
    - Demonstrates server-side revocation barrier.
    """
    suffix = uuid.uuid4().hex[:6]
    env = await setup_test_environment(test_db, suffix)

    # 1. Login user to establish server-side refresh session and cookie
    login_resp = await async_client.post(
        "/api/v1/auth/login",
        json={
            "organization_code": f"SEC_{suffix.upper()}",
            "email": f"cust1_{suffix}@sec.com",
            "password": "Pass123!",
        },
    )
    assert login_resp.status_code == 200, f"Login failed: {login_resp.text}"
    token_data = login_resp.json()
    assert "access_token" in token_data
    access_token = token_data["access_token"]

    # Verify refresh cookie was set
    assert settings.REFRESH_COOKIE_NAME in async_client.cookies
    raw_refresh_token = async_client.cookies[settings.REFRESH_COOKIE_NAME]
    token_hash = security.hash_token(raw_refresh_token)

    # 2. Query PostgreSQL to verify active RefreshSession record exists
    query = select(RefreshSession).where(RefreshSession.token_hash == token_hash)
    res = await test_db.execute(query)
    session = res.scalar_one_or_none()
    assert session is not None
    assert session.revoked_at is None
    assert session.is_active is True
    exp = session.expires_at if session.expires_at.tzinfo else session.expires_at.replace(tzinfo=timezone.utc)
    assert exp > datetime.now(timezone.utc)

    # 3. Call /api/v1/auth/logout with refresh cookie
    logout_resp = await async_client.post("/api/v1/auth/logout")
    assert logout_resp.status_code == 200
    assert logout_resp.json()["message"] == "Successfully logged out."

    # Verify server response instructed browser to delete cookie
    # httpx automatically removes expired cookies from cookie jar
    cookie_header = logout_resp.headers.get("set-cookie", "")
    assert settings.REFRESH_COOKIE_NAME in cookie_header
    assert "max-age=0" in cookie_header.lower() or "expires=" in cookie_header.lower()

    # 4. Check PostgreSQL database: session must now be REVOKED
    await test_db.refresh(session)
    assert session.revoked_at is not None
    assert session.is_active is False

    # 5. Attempting to call /api/v1/auth/refresh with the revoked token must fail
    # Manually re-inject the revoked token into cookie jar to simulate attacker using stolen/prior cookie
    async_client.cookies.set(settings.REFRESH_COOKIE_NAME, raw_refresh_token, path=settings.REFRESH_COOKIE_PATH)
    refresh_fail_resp = await async_client.post("/api/v1/auth/refresh")
    assert refresh_fail_resp.status_code == 401
    assert "Token reuse detected" in refresh_fail_resp.json()["detail"] or "Invalid refresh token" in refresh_fail_resp.json()["detail"]

    # 6. Unauthenticated /api/v1/auth/me returns 401
    me_resp = await async_client.get("/api/v1/auth/me")
    assert me_resp.status_code == 401
