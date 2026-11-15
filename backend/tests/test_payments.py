import uuid
from datetime import date, datetime, timezone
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
    PaymentReceipt,
    PaymentAllocation,
    Invoice,
    CustomerLedgerEntry,
)
from app.schemas.billing import (
    PaymentReceiptCreate,
    PaymentAllocationRequest,
    PaymentAllocationItem,
)
from app.services.payment_service import payment_service
from fastapi import HTTPException


def auth_header(user: models.User, org: models.Organization) -> dict:
    token = security.create_access_token(
        user_id=user.id,
        organization_id=org.id,
        role=user.role.value,
    )
    return {"Authorization": f"Bearer {token}"}


async def setup_tenant_and_customer(db: AsyncSession, suffix: str):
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
    staff = models.User(
        id=uuid.uuid4(),
        organization_id=org.id,
        email=f"staff_{suffix}@test.com",
        password_hash=security.hash_password("Pass123!"),
        full_name=f"Staff {suffix}",
        role=UserRole.STAFF,
        is_active=True,
    )
    db.add_all([manager, staff])
    await db.flush()

    customer = models.Customer(
        id=uuid.uuid4(),
        organization_id=org.id,
        name=f"Customer {suffix}",
        code=f"CUST-{suffix.upper()}",
        customer_type=CustomerType.BUSINESS,
        status=CustomerStatus.ACTIVE,
        phone="9876543210",
        billing_address="Mumbai, MH",
        state_code="27",
        gstin="27XYZAB5678C1Z2",
        pan="XYZAB5678C",
    )
    db.add(customer)
    await db.flush()

    return org, manager, staff, customer


async def create_test_invoice(
    db: AsyncSession,
    org_id: uuid.UUID,
    customer_id: uuid.UUID,
    invoice_number: str,
    total_amount: Decimal,
    status: InvoiceStatus = InvoiceStatus.ISSUED,
) -> Invoice:
    run = models.BillingRun(
        id=uuid.uuid4(),
        organization_id=org_id,
        run_number=f"RUN-{uuid.uuid4().hex[:8].upper()}",
        customer_id=customer_id,
        period_start=date(2026, 4, 1),
        period_end=date(2026, 4, 30),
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
        invoice_date=date(2026, 4, 15),
        due_date=date(2026, 5, 15),
        currency="INR",
        period_start=date(2026, 4, 1),
        period_end=date(2026, 4, 30),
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
async def test_record_payment_receipt_service(test_db: AsyncSession):
    org, manager, staff, customer = await setup_tenant_and_customer(test_db, "pay1")

    payload = PaymentReceiptCreate(
        customer_id=customer.id,
        payment_date=date(2026, 4, 20),
        payment_mode=PaymentMode.NEFT,
        reference_number="UTR123456789",
        bank_name="HDFC Bank",
        amount=Decimal("50000.00"),
        notes="Advance payment for cold storage",
    )

    receipt = await payment_service.record_payment_receipt(
        db=test_db,
        org_id=org.id,
        payload=payload,
        user_id=staff.id,
        user_role=staff.role,
    )

    assert receipt.id is not None
    assert receipt.organization_id == org.id
    assert receipt.customer_id == customer.id
    assert receipt.amount == Decimal("50000.00")
    assert receipt.unallocated_amount == Decimal("50000.00")
    assert receipt.status == PaymentReceiptStatus.RECORDED
    assert receipt.receipt_number.startswith("REC/2026-27/")
    assert receipt.ledger_entry_id is not None

    # Verify Customer Ledger CREDIT entry was posted
    ledger_stmt = select(CustomerLedgerEntry).where(
        CustomerLedgerEntry.id == receipt.ledger_entry_id
    )
    ledger_entry = (await test_db.execute(ledger_stmt)).scalar_one()
    assert ledger_entry.entry_type == LedgerEntryType.CREDIT
    assert ledger_entry.reference_type == LedgerReferenceType.PAYMENT
    assert ledger_entry.reference_id == receipt.id
    assert ledger_entry.amount == Decimal("50000.00")
    assert ledger_entry.organization_id == org.id
    assert ledger_entry.customer_id == customer.id


@pytest.mark.asyncio
async def test_allocate_payment_exact_and_partial(test_db: AsyncSession):
    org, manager, staff, customer = await setup_tenant_and_customer(test_db, "pay2")

    # Create 2 invoices: Inv1 = 20,000, Inv2 = 30,000
    inv1 = await create_test_invoice(test_db, org.id, customer.id, "INV/2026-27/00001", Decimal("20000.00"))
    inv2 = await create_test_invoice(test_db, org.id, customer.id, "INV/2026-27/00002", Decimal("30000.00"))

    # Record 35,000 receipt
    rcpt_payload = PaymentReceiptCreate(
        customer_id=customer.id,
        payment_date=date(2026, 4, 21),
        payment_mode=PaymentMode.RTGS,
        amount=Decimal("35000.00"),
    )
    receipt = await payment_service.record_payment_receipt(
        db=test_db,
        org_id=org.id,
        payload=rcpt_payload,
        user_id=manager.id,
        user_role=manager.role,
    )

    # Allocate: 20,000 to Inv1 (fully paid), 10,000 to Inv2 (partially paid)
    alloc_req = PaymentAllocationRequest(
        allocations=[
            PaymentAllocationItem(invoice_id=inv1.id, amount=Decimal("20000.00")),
            PaymentAllocationItem(invoice_id=inv2.id, amount=Decimal("10000.00")),
        ],
        notes="Allocation across Inv 1 & 2",
    )

    updated_rcpt, allocs = await payment_service.allocate_payment_receipt(
        db=test_db,
        org_id=org.id,
        receipt_id=receipt.id,
        payload=alloc_req,
        user_id=manager.id,
        user_role=manager.role,
    )

    assert len(allocs) == 2
    assert updated_rcpt.unallocated_amount == Decimal("5000.00")
    assert updated_rcpt.status == PaymentReceiptStatus.PARTIALLY_ALLOCATED

    # Verify Inv1 status and balance
    await test_db.refresh(inv1)
    assert inv1.paid_amount == Decimal("20000.00")
    assert inv1.balance_due == Decimal("0.00")
    assert inv1.status == InvoiceStatus.PAID

    # Verify Inv2 status and balance
    await test_db.refresh(inv2)
    assert inv2.paid_amount == Decimal("10000.00")
    assert inv2.balance_due == Decimal("20000.00")
    assert inv2.status == InvoiceStatus.PARTIALLY_PAID


@pytest.mark.asyncio
async def test_allocate_full_receipt(test_db: AsyncSession):
    org, manager, staff, customer = await setup_tenant_and_customer(test_db, "pay3")

    inv = await create_test_invoice(test_db, org.id, customer.id, "INV/2026-27/00003", Decimal("15000.00"))
    rcpt_payload = PaymentReceiptCreate(
        customer_id=customer.id,
        payment_date=date(2026, 4, 22),
        payment_mode=PaymentMode.UPI,
        amount=Decimal("15000.00"),
    )
    receipt = await payment_service.record_payment_receipt(
        db=test_db, org_id=org.id, payload=rcpt_payload, user_id=manager.id, user_role=manager.role
    )

    alloc_req = PaymentAllocationRequest(
        allocations=[PaymentAllocationItem(invoice_id=inv.id, amount=Decimal("15000.00"))]
    )
    updated_rcpt, _ = await payment_service.allocate_payment_receipt(
        db=test_db, org_id=org.id, receipt_id=receipt.id, payload=alloc_req, user_id=manager.id, user_role=manager.role
    )

    assert updated_rcpt.unallocated_amount == Decimal("0.00")
    assert updated_rcpt.status == PaymentReceiptStatus.ALLOCATED
    await test_db.refresh(inv)
    assert inv.status == InvoiceStatus.PAID
    assert inv.balance_due == Decimal("0.00")


@pytest.mark.asyncio
async def test_allocation_validations_and_rejections(test_db: AsyncSession):
    org, manager, staff, customer1 = await setup_tenant_and_customer(test_db, "pay4a")

    # Create another customer in same org
    customer2 = models.Customer(
        id=uuid.uuid4(),
        organization_id=org.id,
        name="Customer 4B",
        code="CUST-4B",
        customer_type=CustomerType.BUSINESS,
        status=CustomerStatus.ACTIVE,
        phone="9876543211",
        billing_address="Pune, MH",
        state_code="27",
    )
    test_db.add(customer2)
    await test_db.flush()

    inv1 = await create_test_invoice(test_db, org.id, customer1.id, "INV/2026-27/00004", Decimal("10000.00"))
    inv2 = await create_test_invoice(test_db, org.id, customer2.id, "INV/2026-27/00005", Decimal("10000.00"))

    rcpt_payload = PaymentReceiptCreate(
        customer_id=customer1.id,
        payment_date=date(2026, 4, 22),
        payment_mode=PaymentMode.CHEQUE,
        amount=Decimal("5000.00"),
    )
    receipt = await payment_service.record_payment_receipt(
        db=test_db, org_id=org.id, payload=rcpt_payload, user_id=manager.id, user_role=manager.role
    )

    # 1. Over-allocation (exceeding receipt unallocated amount)
    with pytest.raises(HTTPException) as exc_info:
        await payment_service.allocate_payment_receipt(
            db=test_db,
            org_id=org.id,
            receipt_id=receipt.id,
            payload=PaymentAllocationRequest(
                allocations=[PaymentAllocationItem(invoice_id=inv1.id, amount=Decimal("6000.00"))]
            ),
            user_id=manager.id,
            user_role=manager.role,
        )
    assert "INSUFFICIENT_UNALLOCATED_AMOUNT" in exc_info.value.detail

    # 2. Exceeding invoice balance due
    rcpt_large_payload = PaymentReceiptCreate(
        customer_id=customer1.id,
        payment_date=date(2026, 4, 22),
        payment_mode=PaymentMode.CHEQUE,
        amount=Decimal("20000.00"),
    )
    receipt_large = await payment_service.record_payment_receipt(
        db=test_db, org_id=org.id, payload=rcpt_large_payload, user_id=manager.id, user_role=manager.role
    )

    with pytest.raises(HTTPException) as exc_info:
        await payment_service.allocate_payment_receipt(
            db=test_db,
            org_id=org.id,
            receipt_id=receipt_large.id,
            payload=PaymentAllocationRequest(
                allocations=[PaymentAllocationItem(invoice_id=inv1.id, amount=Decimal("12000.00"))]
            ),
            user_id=manager.id,
            user_role=manager.role,
        )
    assert "ALLOCATION_EXCEEDS_INVOICE_BALANCE" in exc_info.value.detail

    # 3. Cross-customer allocation prohibited
    with pytest.raises(HTTPException) as exc_info:
        await payment_service.allocate_payment_receipt(
            db=test_db,
            org_id=org.id,
            receipt_id=receipt.id,
            payload=PaymentAllocationRequest(
                allocations=[PaymentAllocationItem(invoice_id=inv2.id, amount=Decimal("5000.00"))]
            ),
            user_id=manager.id,
            user_role=manager.role,
        )
    assert "CROSS_CUSTOMER_ALLOCATION_PROHIBITED" in exc_info.value.detail


@pytest.mark.asyncio
async def test_cancel_payment_receipt_compensating_workflow(test_db: AsyncSession):
    org, manager, staff, customer = await setup_tenant_and_customer(test_db, "pay5")

    # Create 2 invoices
    inv1 = await create_test_invoice(test_db, org.id, customer.id, "INV/2026-27/00006", Decimal("10000.00"))
    inv2 = await create_test_invoice(test_db, org.id, customer.id, "INV/2026-27/00007", Decimal("15000.00"))

    # Record 20,000 receipt
    rcpt_payload = PaymentReceiptCreate(
        customer_id=customer.id,
        payment_date=date(2026, 4, 25),
        payment_mode=PaymentMode.NEFT,
        reference_number="REF-BOUNCE-1",
        amount=Decimal("20000.00"),
    )
    receipt = await payment_service.record_payment_receipt(
        db=test_db, org_id=org.id, payload=rcpt_payload, user_id=manager.id, user_role=manager.role
    )

    # Allocate: 10,000 to Inv1 (fully paid), 10,000 to Inv2 (partially paid)
    alloc_req = PaymentAllocationRequest(
        allocations=[
            PaymentAllocationItem(invoice_id=inv1.id, amount=Decimal("10000.00")),
            PaymentAllocationItem(invoice_id=inv2.id, amount=Decimal("10000.00")),
        ]
    )
    await payment_service.allocate_payment_receipt(
        db=test_db, org_id=org.id, receipt_id=receipt.id, payload=alloc_req, user_id=manager.id, user_role=manager.role
    )

    # Verify state before cancellation
    await test_db.refresh(inv1)
    await test_db.refresh(inv2)
    assert inv1.status == InvoiceStatus.PAID
    assert inv2.status == InvoiceStatus.PARTIALLY_PAID

    # Cancel payment receipt (e.g. cheque bounce / UTR recall)
    cancelled_rcpt = await payment_service.cancel_payment_receipt(
        db=test_db,
        org_id=org.id,
        receipt_id=receipt.id,
        reason="Cheque bounced by bank due to insufficient funds",
        user_id=manager.id,
        user_role=manager.role,
    )

    assert cancelled_rcpt.status == PaymentReceiptStatus.CANCELLED
    assert cancelled_rcpt.unallocated_amount == Decimal("0.00")
    assert cancelled_rcpt.cancellation_reason == "Cheque bounced by bank due to insufficient funds"
    assert cancelled_rcpt.cancelled_by_user_id == manager.id
    assert cancelled_rcpt.cancelled_at is not None

    # Invoices must be restored to original balance due
    await test_db.refresh(inv1)
    await test_db.refresh(inv2)
    assert inv1.paid_amount == Decimal("0.00")
    assert inv1.balance_due == Decimal("10000.00")
    assert inv1.status == InvoiceStatus.ISSUED

    assert inv2.paid_amount == Decimal("0.00")
    assert inv2.balance_due == Decimal("15000.00")
    assert inv2.status == InvoiceStatus.ISSUED

    # Allocations must be purged
    alloc_check = (
        await test_db.execute(
            select(PaymentAllocation).where(PaymentAllocation.payment_receipt_id == receipt.id)
        )
    ).scalars().all()
    assert len(alloc_check) == 0

    # Compensating DEBIT entry must exist in CustomerLedger
    ledger_entries = (
        await test_db.execute(
            select(CustomerLedgerEntry).where(
                CustomerLedgerEntry.organization_id == org.id,
                CustomerLedgerEntry.customer_id == customer.id,
                CustomerLedgerEntry.entry_type == LedgerEntryType.DEBIT,
                CustomerLedgerEntry.reference_type == LedgerReferenceType.PAYMENT,
                CustomerLedgerEntry.reference_id == receipt.id,
            )
        )
    ).scalars().all()
    assert len(ledger_entries) == 1
    comp_entry = ledger_entries[0]
    assert comp_entry.amount == Decimal("20000.00")
    assert "Compensating Debit" in comp_entry.description


@pytest.mark.asyncio
async def test_payment_api_endpoints_full_lifecycle(async_client: AsyncClient, test_db: AsyncSession):
    org, manager, staff, customer = await setup_tenant_and_customer(test_db, "payapi")
    headers = auth_header(manager, org)

    # 1. Create an invoice to allocate against
    inv = await create_test_invoice(test_db, org.id, customer.id, "INV/2026-27/00010", Decimal("25000.00"))
    await test_db.commit()

    # 2. POST /payments/receipts
    rcpt_resp = await async_client.post(
        "/api/v1/payments/receipts",
        headers=headers,
        json={
            "customer_id": str(customer.id),
            "payment_date": "2026-04-26",
            "payment_mode": "NEFT",
            "reference_number": "UTR-API-999",
            "bank_name": "State Bank of India",
            "amount": "25000.00",
            "notes": "Payment via API test",
        },
    )
    assert rcpt_resp.status_code == 201, rcpt_resp.text
    rcpt_data = rcpt_resp.json()
    receipt_id = rcpt_data["id"]
    assert rcpt_data["amount"] == "25000.00"
    assert rcpt_data["unallocated_amount"] == "25000.00"
    assert rcpt_data["status"] == "RECORDED"

    # 3. GET /payments/receipts
    list_resp = await async_client.get("/api/v1/payments/receipts", headers=headers)
    assert list_resp.status_code == 200
    list_data = list_resp.json()
    assert list_data["total"] >= 1
    assert any(item["id"] == receipt_id for item in list_data["items"])

    # 4. GET /payments/receipts/{id}
    detail_resp = await async_client.get(f"/api/v1/payments/receipts/{receipt_id}", headers=headers)
    assert detail_resp.status_code == 200
    assert detail_resp.json()["id"] == receipt_id

    # 5. POST /payments/receipts/{id}/allocate
    alloc_resp = await async_client.post(
        f"/api/v1/payments/receipts/{receipt_id}/allocate",
        headers=headers,
        json={
            "allocations": [
                {
                    "invoice_id": str(inv.id),
                    "amount": "25000.00",
                }
            ],
            "notes": "Full allocation via API",
        },
    )
    assert alloc_resp.status_code == 200, alloc_resp.text
    assert alloc_resp.json()["status"] == "ALLOCATED"
    assert alloc_resp.json()["unallocated_amount"] == "0.00"

    # 6. GET /payments/receipts/{id}/allocations
    allocs_resp = await async_client.get(f"/api/v1/payments/receipts/{receipt_id}/allocations", headers=headers)
    assert allocs_resp.status_code == 200
    allocs_list = allocs_resp.json()
    assert len(allocs_list) == 1
    assert allocs_list[0]["allocated_amount"] == "25000.00"

    # 7. POST /payments/receipts/{id}/cancel
    cancel_resp = await async_client.post(
        f"/api/v1/payments/receipts/{receipt_id}/cancel",
        headers=headers,
        json={"reason": "Payment failed clearing reconciliation"},
    )
    assert cancel_resp.status_code == 200, cancel_resp.text
    assert cancel_resp.json()["status"] == "CANCELLED"
    assert cancel_resp.json()["cancellation_reason"] == "Payment failed clearing reconciliation"


@pytest.mark.asyncio
async def test_customer_payment_receipts_isolation_and_permissions(
    async_client: AsyncClient, test_db: AsyncSession
):
    """
    Phase 5A.5 Part 5 Verification:
    Strictly verifies that CUSTOMER role users:
    1. Are scoped only to their own payment receipts on GET /payments/receipts.
    2. Are rejected with HTTP 403 Forbidden when accessing another customer's receipt or allocations.
    3. Are rejected with HTTP 403 Forbidden when attempting any mutation (record, allocate, cancel).
    """
    org, manager, staff, customer_a = await setup_tenant_and_customer(test_db, "custiso_a")

    # Create Customer B in the same org
    customer_b = models.Customer(
        id=uuid.uuid4(),
        organization_id=org.id,
        name="Customer B",
        code="CUST-B-ISO",
        customer_type=CustomerType.BUSINESS,
        status=CustomerStatus.ACTIVE,
        phone="9876543212",
        billing_address="Pune, MH",
    )
    test_db.add(customer_b)

    # Create CUSTOMER user linked to Customer A
    cust_user_a = models.User(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=customer_a.id,
        email="customer_a@test.com",
        password_hash=security.hash_password("Pass123!"),
        full_name="Customer User A",
        role=UserRole.CUSTOMER,
        is_active=True,
    )
    test_db.add(cust_user_a)
    await test_db.flush()

    manager_headers = auth_header(manager, org)
    cust_a_headers = auth_header(cust_user_a, org)

    # Manager records receipt for Customer A
    rcpt_a_resp = await async_client.post(
        "/api/v1/payments/receipts",
        headers=manager_headers,
        json={
            "customer_id": str(customer_a.id),
            "payment_date": "2026-05-01",
            "payment_mode": "NEFT",
            "reference_number": "UTR-A-100",
            "amount": "10000.00",
        },
    )
    assert rcpt_a_resp.status_code == 201
    rcpt_a_id = rcpt_a_resp.json()["id"]

    # Manager records receipt for Customer B
    rcpt_b_resp = await async_client.post(
        "/api/v1/payments/receipts",
        headers=manager_headers,
        json={
            "customer_id": str(customer_b.id),
            "payment_date": "2026-05-02",
            "payment_mode": "RTGS",
            "reference_number": "UTR-B-200",
            "amount": "20000.00",
        },
    )
    assert rcpt_b_resp.status_code == 201
    rcpt_b_id = rcpt_b_resp.json()["id"]

    await test_db.commit()

    # 1. Customer A lists receipts -> Must receive ONLY Customer A's receipt
    list_resp = await async_client.get("/api/v1/payments/receipts", headers=cust_a_headers)
    assert list_resp.status_code == 200
    list_items = list_resp.json()["items"]
    assert any(item["id"] == rcpt_a_id for item in list_items)
    assert not any(item["id"] == rcpt_b_id for item in list_items)

    # 2. Customer A attempts to view Customer A's receipt -> Success 200
    detail_a_resp = await async_client.get(f"/api/v1/payments/receipts/{rcpt_a_id}", headers=cust_a_headers)
    assert detail_a_resp.status_code == 200
    assert detail_a_resp.json()["id"] == rcpt_a_id

    # 3. Customer A attempts to view Customer B's receipt -> 404 Not Found (SEC-01 standardized)
    detail_b_resp = await async_client.get(f"/api/v1/payments/receipts/{rcpt_b_id}", headers=cust_a_headers)
    assert detail_b_resp.status_code == 404, detail_b_resp.text
    assert f"Payment receipt {rcpt_b_id} not found." in detail_b_resp.json()["detail"]

    # 4. Customer A attempts to view Customer B's allocations -> 404 Not Found (SEC-01 standardized)
    alloc_b_resp = await async_client.get(f"/api/v1/payments/receipts/{rcpt_b_id}/allocations", headers=cust_a_headers)
    assert alloc_b_resp.status_code == 404, alloc_b_resp.text
    assert f"Payment receipt {rcpt_b_id} not found." in alloc_b_resp.json()["detail"]

    # 5. Customer A attempts mutation: POST /payments/receipts -> 403 Forbidden
    mutate_post_resp = await async_client.post(
        "/api/v1/payments/receipts",
        headers=cust_a_headers,
        json={
            "customer_id": str(customer_a.id),
            "payment_date": "2026-05-03",
            "payment_mode": "UPI",
            "amount": "5000.00",
        },
    )
    assert mutate_post_resp.status_code == 403, mutate_post_resp.text

    # 6. Customer A attempts mutation: POST /payments/receipts/{id}/allocate -> 403 Forbidden
    mutate_alloc_resp = await async_client.post(
        f"/api/v1/payments/receipts/{rcpt_a_id}/allocate",
        headers=cust_a_headers,
        json={
            "allocations": [{"invoice_id": str(uuid.uuid4()), "amount": "1000.00"}],
        },
    )
    assert mutate_alloc_resp.status_code == 403, mutate_alloc_resp.text

    # 7. Customer A attempts mutation: POST /payments/receipts/{id}/cancel -> 403 Forbidden
    mutate_cancel_resp = await async_client.post(
        f"/api/v1/payments/receipts/{rcpt_a_id}/cancel",
        headers=cust_a_headers,
        json={"reason": "Customer attempting cancellation"},
    )
    assert mutate_cancel_resp.status_code == 403, mutate_cancel_resp.text

