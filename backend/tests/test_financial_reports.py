import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

import app.models as models
from app.core import security
from app.models.enums import (
    UserRole,
    OrganizationStatus,
    CustomerType,
    CustomerStatus,
    PaymentMode,
    PaymentReceiptStatus,
    InvoiceStatus,
    InvoiceType,
    LedgerEntryType,
    LedgerReferenceType,
)
from app.models.billing import (
    Invoice,
    CustomerLedgerEntry,
    PaymentReceipt,
)
from app.services.financial_reporting_service import financial_reporting_service
from app.services.invoicing_service import invoicing_service
from app.services.payment_service import payment_service
from app.schemas.billing import PaymentReceiptCreate
from fastapi import HTTPException


def auth_header(user: models.User, org: models.Organization) -> dict:
    token = security.create_access_token(
        user_id=user.id,
        organization_id=org.id,
        role=user.role.value,
    )
    return {"Authorization": f"Bearer {token}"}


async def setup_test_tenant(db: AsyncSession, suffix: str):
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

    manager = models.User(
        id=uuid.uuid4(),
        organization_id=org.id,
        email=f"manager_{suffix}@test.com",
        password_hash=security.hash_password("Pass123!"),
        full_name=f"Manager {suffix}",
        role=UserRole.WAREHOUSE_MANAGER,
        is_active=True,
    )
    db.add(manager)
    await db.flush()

    customer1 = models.Customer(
        id=uuid.uuid4(),
        organization_id=org.id,
        name=f"Customer 1 {suffix}",
        code=f"CUST-1-{suffix.upper()}",
        customer_type=CustomerType.BUSINESS,
        status=CustomerStatus.ACTIVE,
        phone="9876543210",
        billing_address="Mumbai, MH",
        state_code="27",
        gstin="27XYZAB5678C1Z2",
        pan="XYZAB5678C",
    )
    customer2 = models.Customer(
        id=uuid.uuid4(),
        organization_id=org.id,
        name=f"Customer 2 {suffix}",
        code=f"CUST-2-{suffix.upper()}",
        customer_type=CustomerType.BUSINESS,
        status=CustomerStatus.ACTIVE,
        phone="9876543211",
        billing_address="Pune, MH",
        state_code="27",
    )
    db.add_all([customer1, customer2])
    await db.flush()

    user_cust1 = models.User(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=customer1.id,
        email=f"user_c1_{suffix}@test.com",
        password_hash=security.hash_password("Pass123!"),
        full_name=f"Customer User 1 {suffix}",
        role=UserRole.CUSTOMER,
        is_active=True,
    )
    db.add(user_cust1)
    await db.flush()

    return org, manager, customer1, customer2, user_cust1


async def create_helper_invoice(
    db: AsyncSession,
    org_id: uuid.UUID,
    customer_id: uuid.UUID,
    invoice_number: str,
    invoice_date: date,
    due_date: date,
    total_amount: Decimal,
    status: InvoiceStatus = InvoiceStatus.ISSUED,
) -> Invoice:
    run = models.BillingRun(
        id=uuid.uuid4(),
        organization_id=org_id,
        run_number=f"RUN-{uuid.uuid4().hex[:8].upper()}",
        customer_id=customer_id,
        period_start=invoice_date.replace(day=1),
        period_end=invoice_date,
        status=models.BillingRunStatus.FINALIZED,
        subtotal=(total_amount / Decimal("1.18")).quantize(Decimal("0.01")),
        tax_amount=(total_amount - (total_amount / Decimal("1.18"))).quantize(Decimal("0.01")),
        total_amount=total_amount,
    )
    db.add(run)
    await db.flush()

    subtotal = run.subtotal
    tax = run.tax_amount
    cgst = (tax / Decimal("2.00")).quantize(Decimal("0.01"))
    sgst = tax - cgst

    invoice = Invoice(
        id=uuid.uuid4(),
        organization_id=org_id,
        billing_run_id=run.id,
        customer_id=customer_id,
        original_invoice_id=None,
        invoice_number=invoice_number,
        invoice_type=InvoiceType.TAX_INVOICE,
        status=status,
        invoice_date=invoice_date,
        due_date=due_date,
        currency="INR",
        period_start=run.period_start,
        period_end=run.period_end,
        subtotal=subtotal,
        cgst_amount=cgst,
        sgst_amount=sgst,
        igst_amount=Decimal("0.00"),
        total_tax_amount=tax,
        total_amount=total_amount,
        paid_amount=Decimal("0.00"),
        balance_due=total_amount,
        customer_legal_name="Customer",
        customer_state_code="27",
        customer_billing_address="Mumbai",
        org_legal_name="Supplier Pvt Ltd",
        org_gstin="27AABCC1234D1Z5",
        org_state_code="27",
        org_billing_address="Mumbai",
        place_of_supply_state_code="27",
        is_inter_state=False,
        issued_at=datetime.now(timezone.utc),
    )
    db.add(invoice)
    await db.flush()
    return invoice


@pytest.mark.asyncio
async def test_customer_statement_calculation_and_running_balance(test_db: AsyncSession):
    org, manager, customer1, customer2, user_cust1 = await setup_test_tenant(test_db, "stmt1")

    # 1. Post a prior transaction before April 2026 (Opening balance)
    await invoicing_service.post_customer_ledger_entry(
        db=test_db,
        org_id=org.id,
        customer_id=customer1.id,
        entry_type=LedgerEntryType.DEBIT,
        reference_type=LedgerReferenceType.INVOICE,
        reference_id=uuid.uuid4(),
        amount=Decimal("10000.00"),
        description="March Cold Storage Invoice",
        user_id=manager.id,
        entry_date=date(2026, 3, 31),
    )

    # 2. Record transactions in April 2026
    # Apr 5: Payment of 5000 (CREDIT)
    rcpt_payload = PaymentReceiptCreate(
        customer_id=customer1.id,
        payment_date=date(2026, 4, 5),
        payment_mode=PaymentMode.NEFT,
        reference_number="UTR-PAY-1",
        amount=Decimal("5000.00"),
    )
    await payment_service.record_payment_receipt(
        db=test_db, org_id=org.id, payload=rcpt_payload, user_id=manager.id, user_role=manager.role
    )

    # Apr 15: New Invoice of 20000 (DEBIT)
    inv = await create_helper_invoice(
        test_db, org.id, customer1.id, "INV/2026-27/00021", date(2026, 4, 15), date(2026, 5, 15), Decimal("20000.00")
    )
    await invoicing_service.post_customer_ledger_entry(
        db=test_db,
        org_id=org.id,
        customer_id=customer1.id,
        entry_type=LedgerEntryType.DEBIT,
        reference_type=LedgerReferenceType.INVOICE,
        reference_id=inv.id,
        amount=Decimal("20000.00"),
        description=f"Tax Invoice {inv.invoice_number}",
        user_id=manager.id,
        entry_date=date(2026, 4, 15),
    )

    # Fetch statement for 2026-04-01 to 2026-04-30
    statement = await financial_reporting_service.get_customer_statement(
        db=test_db,
        org_id=org.id,
        customer_id=customer1.id,
        from_date=date(2026, 4, 1),
        to_date=date(2026, 4, 30),
        user_role=manager.role,
        user_customer_id=None,
    )

    assert statement.customer_id == customer1.id
    assert statement.opening_balance == Decimal("10000.00")
    assert statement.total_debits == Decimal("20000.00")
    assert statement.total_credits == Decimal("5000.00")
    # Closing balance = 10000 + 20000 - 5000 = 25000
    assert statement.closing_balance == Decimal("25000.00")
    assert len(statement.transactions) == 2

    txn1 = statement.transactions[0]
    assert txn1.entry_date == date(2026, 4, 5)
    assert txn1.credit_amount == Decimal("5000.00")
    assert txn1.running_balance == Decimal("5000.00")

    txn2 = statement.transactions[1]
    assert txn2.entry_date == date(2026, 4, 15)
    assert txn2.debit_amount == Decimal("20000.00")
    assert txn2.running_balance == Decimal("25000.00")
    assert txn2.reference_number == "INV/2026-27/00021"


@pytest.mark.asyncio
async def test_customer_statement_isolation_enforced(test_db: AsyncSession):
    org, manager, customer1, customer2, user_cust1 = await setup_test_tenant(test_db, "stmt2")

    # Customer 1 user trying to access Customer 2 statement
    with pytest.raises(HTTPException) as exc_info:
        await financial_reporting_service.get_customer_statement(
            db=test_db,
            org_id=org.id,
            customer_id=customer2.id,
            from_date=date(2026, 4, 1),
            to_date=date(2026, 4, 30),
            user_role=user_cust1.role,
            user_customer_id=user_cust1.customer_id,
        )
    assert exc_info.value.status_code == 403
    assert "ACCESS_FORBIDDEN" in exc_info.value.detail


@pytest.mark.asyncio
async def test_receivables_aging_buckets(test_db: AsyncSession):
    org, manager, customer1, customer2, user_cust1 = await setup_test_tenant(test_db, "aging")

    as_of = date(2026, 5, 30)

    # 1. Current (due in future: June 15) -> 10,000
    await create_helper_invoice(test_db, org.id, customer1.id, "INV-CURR", date(2026, 5, 15), date(2026, 6, 15), Decimal("10000.00"))

    # 2. 1-30 days past due (due May 10, 20 days overdue) -> 12,000
    await create_helper_invoice(test_db, org.id, customer1.id, "INV-1-30", date(2026, 4, 10), date(2026, 5, 10), Decimal("12000.00"))

    # 3. 31-60 days past due (due April 15, 45 days overdue) -> 15,000
    await create_helper_invoice(test_db, org.id, customer1.id, "INV-31-60", date(2026, 3, 15), date(2026, 4, 15), Decimal("15000.00"))

    # 4. 61-90 days past due (due March 10, 81 days overdue) -> 18,000
    await create_helper_invoice(test_db, org.id, customer1.id, "INV-61-90", date(2026, 2, 10), date(2026, 3, 10), Decimal("18000.00"))

    # 5. 90+ days past due (due January 15, 135 days overdue) -> 20,000
    await create_helper_invoice(test_db, org.id, customer1.id, "INV-90+", date(2025, 12, 15), date(2026, 1, 15), Decimal("20000.00"))

    # 6. Unallocated payment of 5,000
    rcpt_payload = PaymentReceiptCreate(
        customer_id=customer1.id,
        payment_date=date(2026, 5, 20),
        payment_mode=PaymentMode.IMPS,
        amount=Decimal("5000.00"),
    )
    await payment_service.record_payment_receipt(
        db=test_db, org_id=org.id, payload=rcpt_payload, user_id=manager.id, user_role=manager.role
    )

    resp = await financial_reporting_service.get_customer_receivables(
        db=test_db,
        org_id=org.id,
        customer_id=customer1.id,
        as_of_date=as_of,
        user_role=manager.role,
        user_customer_id=None,
    )

    assert resp.total_outstanding == Decimal("75000.00")
    assert resp.total_unallocated_payments == Decimal("5000.00")
    assert resp.net_receivable == Decimal("70000.00")

    assert resp.bucket_current == Decimal("10000.00")
    assert resp.bucket_1_30 == Decimal("12000.00")
    assert resp.bucket_31_60 == Decimal("15000.00")
    assert resp.bucket_61_90 == Decimal("18000.00")
    assert resp.bucket_90_plus == Decimal("20000.00")


@pytest.mark.asyncio
async def test_financial_reconciliation_audit(test_db: AsyncSession):
    org, manager, customer1, customer2, user_cust1 = await setup_test_tenant(test_db, "recon")

    # In clean state, reconciliation should pass
    report = await financial_reporting_service.run_financial_reconciliation(
        db=test_db,
        org_id=org.id,
        user_role=manager.role,
    )
    assert report.status == "RECONCILED"
    assert report.discrepancies == []
    assert report.ledger_integrity_passed is True
    assert report.invoice_tax_reconciliation_passed is True
    assert report.receipt_allocation_passed is True

    # Now create an invoice and ledger entry correctly
    inv = await create_helper_invoice(
        test_db, org.id, customer1.id, "INV-RECON-1", date(2026, 4, 1), date(2026, 5, 1), Decimal("10000.00")
    )
    await invoicing_service.post_customer_ledger_entry(
        db=test_db,
        org_id=org.id,
        customer_id=customer1.id,
        entry_type=LedgerEntryType.DEBIT,
        reference_type=LedgerReferenceType.INVOICE,
        reference_id=inv.id,
        amount=Decimal("10000.00"),
        description="Clean invoice",
        user_id=manager.id,
        entry_date=date(2026, 4, 1),
    )

    # Recheck: clean
    clean_report = await financial_reporting_service.run_financial_reconciliation(
        db=test_db,
        org_id=org.id,
        user_role=manager.role,
    )
    assert clean_report.status == "RECONCILED"

    # Perturb ledger entry running balance to simulate a financial discrepancy
    stmt = select(CustomerLedgerEntry).where(CustomerLedgerEntry.reference_id == inv.id)
    entry = (await test_db.execute(stmt)).scalar_one()
    entry.running_balance = Decimal("15000.00")  # Corrupted running balance
    await test_db.flush()

    dirty_report = await financial_reporting_service.run_financial_reconciliation(
        db=test_db,
        org_id=org.id,
        user_role=manager.role,
    )
    assert dirty_report.status == "DISCREPANCIES_FOUND"
    assert len(dirty_report.discrepancies) >= 1
    assert any("running balance" in d for d in dirty_report.discrepancies)


@pytest.mark.asyncio
async def test_financial_reports_endpoints_and_csv_streaming(async_client: AsyncClient, test_db: AsyncSession):
    org, manager, customer1, customer2, user_cust1 = await setup_test_tenant(test_db, "api_recon")
    headers = auth_header(manager, org)

    # Create an invoice and post ledger entry
    inv = await create_helper_invoice(
        test_db, org.id, customer1.id, "INV-API-RECON", date(2026, 4, 10), date(2026, 5, 10), Decimal("15000.00")
    )
    await invoicing_service.post_customer_ledger_entry(
        db=test_db,
        org_id=org.id,
        customer_id=customer1.id,
        entry_type=LedgerEntryType.DEBIT,
        reference_type=LedgerReferenceType.INVOICE,
        reference_id=inv.id,
        amount=Decimal("15000.00"),
        description="API Test Invoice",
        user_id=manager.id,
        entry_date=date(2026, 4, 10),
    )
    await test_db.commit()

    # 1. GET /api/v1/financial-reports/statement
    stmt_resp = await async_client.get(
        f"/api/v1/financial-reports/statement?customer_id={customer1.id}&from_date=2026-04-01&to_date=2026-04-30",
        headers=headers,
    )
    assert stmt_resp.status_code == 200, stmt_resp.text
    data = stmt_resp.json()
    assert data["customer_name"] == customer1.name
    assert data["closing_balance"] == "15000.00"

    # 2. GET /api/v1/financial-reports/statement/export (CSV streaming)
    stmt_csv = await async_client.get(
        f"/api/v1/financial-reports/statement/export?customer_id={customer1.id}&from_date=2026-04-01&to_date=2026-04-30",
        headers=headers,
    )
    assert stmt_csv.status_code == 200
    assert "text/csv" in stmt_csv.headers["content-type"]
    assert "COLDCHAIN360 - CUSTOMER FINANCIAL STATEMENT" in stmt_csv.text
    assert "INV-API-RECON" in stmt_csv.text

    # 3. GET /api/v1/financial-reports/receivables (customer breakdown)
    rec_resp = await async_client.get(
        f"/api/v1/financial-reports/receivables?customer_id={customer1.id}&as_of_date=2026-05-30",
        headers=headers,
    )
    assert rec_resp.status_code == 200, rec_resp.text
    assert rec_resp.json()["total_outstanding"] == "15000.00"

    # 4. GET /api/v1/financial-reports/receivables (organization summary)
    org_rec_resp = await async_client.get(
        "/api/v1/financial-reports/receivables?as_of_date=2026-05-30",
        headers=headers,
    )
    assert org_rec_resp.status_code == 200
    assert org_rec_resp.json()["total_outstanding"] == "15000.00"

    # 5. GET /api/v1/financial-reports/receivables/export (CSV streaming)
    rec_csv = await async_client.get(
        "/api/v1/financial-reports/receivables/export?as_of_date=2026-05-30",
        headers=headers,
    )
    assert rec_csv.status_code == 200
    assert "text/csv" in rec_csv.headers["content-type"]
    assert "COLDCHAIN360 - ACCOUNTS RECEIVABLE AGING SUMMARY" in rec_csv.text

    # 6. GET /api/v1/financial-reports/reconciliation
    recon_resp = await async_client.get(
        "/api/v1/financial-reports/reconciliation",
        headers=headers,
    )
    assert recon_resp.status_code == 200
    assert recon_resp.json()["status"] == "RECONCILED"


@pytest.mark.asyncio
async def test_customer_portal_statement_http_isolation(test_db: AsyncSession, async_client: AsyncClient):
    org, manager, customer1, customer2, user_cust1 = await setup_test_tenant(test_db, "portal_stmt")

    cust_headers = auth_header(user_cust1, org)

    # Post ledger entry for customer1
    await invoicing_service.post_customer_ledger_entry(
        db=test_db,
        org_id=org.id,
        customer_id=customer1.id,
        entry_type=LedgerEntryType.DEBIT,
        reference_type=LedgerReferenceType.INVOICE,
        reference_id=uuid.uuid4(),
        amount=Decimal("12000.00"),
        description="Portal Test Cold Storage",
        user_id=manager.id,
        entry_date=date(2026, 4, 15),
    )
    # Post ledger entry for customer2
    await invoicing_service.post_customer_ledger_entry(
        db=test_db,
        org_id=org.id,
        customer_id=customer2.id,
        entry_type=LedgerEntryType.DEBIT,
        reference_type=LedgerReferenceType.INVOICE,
        reference_id=uuid.uuid4(),
        amount=Decimal("99000.00"),
        description="Customer 2 Secret Invoice",
        user_id=manager.id,
        entry_date=date(2026, 4, 15),
    )
    await test_db.commit()

    # 1. Customer queries own statement without passing customer_id query param
    resp1 = await async_client.get(
        "/api/v1/financial-reports/statement?from_date=2026-04-01&to_date=2026-04-30",
        headers=cust_headers,
    )
    assert resp1.status_code == 200, resp1.text
    data1 = resp1.json()
    assert data1["customer_id"] == str(customer1.id)
    assert data1["customer_name"] == customer1.name
    assert data1["closing_balance"] == "12000.00"

    # 2. Customer maliciously passes foreign customer2 ID in query params
    # Backend endpoint forces target_customer_id = current_user.customer_id
    resp2 = await async_client.get(
        f"/api/v1/financial-reports/statement?customer_id={customer2.id}&from_date=2026-04-01&to_date=2026-04-30",
        headers=cust_headers,
    )
    assert resp2.status_code == 200
    data2 = resp2.json()
    assert data2["customer_id"] == str(customer1.id)
    assert data2["customer_name"] == customer1.name
    assert "99000.00" not in resp2.text

    # 3. Customer queries receivables -> scoped to customer1
    resp3 = await async_client.get(
        "/api/v1/financial-reports/receivables?as_of_date=2026-04-30",
        headers=cust_headers,
    )
    assert resp3.status_code == 200
    data3 = resp3.json()
    assert data3["customer_id"] == str(customer1.id)

    # 4. Customer attempts to access staff-only reconciliation endpoint -> 403 Forbidden
    resp4 = await async_client.get(
        "/api/v1/financial-reports/reconciliation",
        headers=cust_headers,
    )
    assert resp4.status_code == 403
    assert "ACCESS_FORBIDDEN" in resp4.text

    # 5. Customer streams CSV statement export
    csv_resp = await async_client.get(
        "/api/v1/financial-reports/statement/export?from_date=2026-04-01&to_date=2026-04-30",
        headers=cust_headers,
    )
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    assert customer1.name in csv_resp.text
    assert customer2.name not in csv_resp.text

