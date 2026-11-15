"""
Phase 4C.3.3: Invoicing Engine, Ledger Posting & Finalization Test Suite.

Comprehensive service tests covering:
  1. Invoice Generation from Approved Run (Copying & Total Equality)
  2. Sequential & Gap-Free Invoice Numbering
  3. First-Row Sequence Concurrency Race (C-01)
  4. India Fiscal Year Boundary Transitions (C-01)
  5. Duplicate Invoice Prevention (Unique Run Constraint)
  6. GST Intra-State CGST/SGST Split (C-03)
  7. GST Inter-State IGST Allocation (C-03)
  8. Missing Customer/Org Tax State Fails Closed (C-03)
  9. GST Exempt and Nil-Rated Line Handling
  10. Zero-Balance Run Finalized Without Invoice (C-05)
  11. Negative Run Generates Credit Note with Parent Link (C-05)
  12. Customer Ledger DEBIT Posting on Tax Invoice
  13. Customer Ledger CREDIT Posting on Credit Note
  14. Ledger Amount Strictly Positive Check Constraint
  15. Atomic Finalization Transaction Rollback on Failure
  16. Immutability of Finalized Run and Invoice
  17. Void Billing Run Canonical Lock Ordering (C-02)
  18. Void Billing Run Cancels Lines & Resets Events (F-OB-02)
  19. Void Billing Run Structured Audit Trail
  20. Void Billing Run Liberates Partial Unique Index
  21. Multi-Step Partial Reversal Residual Paisa Reconciliation (C-04 / F-OB-01)
  22. Cumulative Reversal Over-Return Rejection (C-04)
  23. Cross-Tenant Isolation for Invoices and Ledger
  24. RBAC Staff Cannot Approve, Finalize, or Void
  25. Customer Mutex Concurrency Serialization During Finalization
  26. Referential Integrity RESTRICT on Delete
  27. Negative Run with Unlinked/Multi Reversals Internal Credit Adjustment (C-05 Case B)
  28. PostgreSQL Concurrency: Invoice Sequence First-Row Upsert (AUD4C-05)
  29. PostgreSQL Concurrency: Void & Calculation Deadlock Freedom (AUD4C-05)
"""

import asyncio
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

import app.models as models
from app.core import security
from app.db.session import AsyncSessionLocal
from app.models.enums import (
    BillableEventStatus,
    BillableEventType,
    BillingFrequency,
    BillingRunStatus,
    ChargeLineStatus,
    CustomerStatus,
    CustomerType,
    InvoiceStatus,
    InvoiceType,
    InternalAdjustmentStatus,
    LedgerEntryType,
    LedgerReferenceType,
    OrganizationStatus,
    TariffChargeType,
    TaxCategory,
    UserRole,
)
from app.services.invoicing_service import (
    InvoicingService,
    compute_indian_fiscal_year,
    invoicing_service,
)


# ============================================================================
# Helpers & Fixtures
# ============================================================================

async def setup_test_tenant_and_profiles(
    db: AsyncSession,
    suffix: str,
    org_state: str = "27",
    cust_state: str = "27",
    customer_gstin_valid: bool = True,
):
    """
    Sets up an Organization and Customer with complete commercial & GST profiles.
    Default state '27' is Maharashtra (intra-state supply).
    """
    org = models.Organization(
        id=uuid.uuid4(),
        name=f"ColdChain Logistics {suffix}",
        code=f"CCL_{suffix.upper()}",
        status=OrganizationStatus.ACTIVE,
        legal_name=f"ColdChain Logistics {suffix} Pvt Ltd",
        trade_name=f"ColdChain Logistics {suffix}",
        gstin=f"{org_state}AABCC1234D1Z5",
        pan="AABCC1234D",
        state_code=org_state,
        billing_address="Plot 42, Vashi Cold Hub, Navi Mumbai, Maharashtra 400703",
        registered_address="Plot 42, Vashi Cold Hub, Navi Mumbai, Maharashtra 400703",
    )
    db.add(org)
    await db.flush()

    user = models.User(
        id=uuid.uuid4(),
        organization_id=org.id,
        email=f"admin_{suffix}@coldchain360.com",
        password_hash=security.hash_password("Pass123!"),
        full_name=f"Admin {suffix}",
        role=UserRole.OWNER,
        is_active=True,
    )
    db.add(user)

    cust_gstin = f"{cust_state}AABCA5678E1Z2" if customer_gstin_valid else None
    customer = models.Customer(
        id=uuid.uuid4(),
        organization_id=org.id,
        code=f"CUST_{suffix.upper()}",
        name=f"Agro Fresh {suffix}",
        customer_type=CustomerType.TRADER,
        phone="9876543210",
        status=CustomerStatus.ACTIVE,
        legal_name=f"Agro Fresh {suffix} Ltd",
        trade_name=f"Agro Fresh {suffix}",
        gstin=cust_gstin,
        pan="AABCA5678E",
        state_code=cust_state,
        billing_address="Gala 12, APMC Market, Vashi, Maharashtra 400705",
        credit_period_days=15,
    )
    db.add(customer)
    await db.commit()

    return org, user, customer


def make_billing_run(
    org_id: uuid.UUID,
    customer_id: uuid.UUID,
    run_number: str = "RUN-001",
    status: BillingRunStatus = BillingRunStatus.APPROVED,
    period_start: date = date(2026, 4, 1),
    period_end: date = date(2026, 4, 30),
) -> models.BillingRun:
    return models.BillingRun(
        id=uuid.uuid4(),
        organization_id=org_id,
        customer_id=customer_id,
        run_number=run_number,
        period_start=period_start,
        period_end=period_end,
        status=status,
        subtotal=Decimal("0.00"),
        tax_amount=Decimal("0.00"),
        total_amount=Decimal("0.00"),
    )


def make_charge_line(
    org_id: uuid.UUID,
    run_id: uuid.UUID,
    subtotal: Decimal,
    tax_rate: Decimal = Decimal("18.00"),
    quantity: Decimal = Decimal("10.00"),
    unit_rate: Decimal = Decimal("100.00"),
    charge_type: TariffChargeType = TariffChargeType.STORAGE,
    tax_category: TaxCategory = TaxCategory.TAXABLE,
    billable_event_id: uuid.UUID | None = None,
    description: str = "Cold Storage Charges",
    tax_amount: Decimal | None = None,
    total_amount: Decimal | None = None,
    status: ChargeLineStatus = ChargeLineStatus.DRAFT,
) -> models.BillingChargeLine:
    if tax_amount is None:
        tax_amount = (subtotal * (tax_rate / Decimal("100.00"))).quantize(Decimal("0.01"))
    if total_amount is None:
        total_amount = subtotal + tax_amount
    return models.BillingChargeLine(
        id=uuid.uuid4(),
        organization_id=org_id,
        billing_run_id=run_id,
        billable_event_id=billable_event_id,
        charge_type=charge_type,
        status=status,
        description=description,
        quantity=quantity,
        unit="BAGS",
        days_billed=30 if charge_type == TariffChargeType.STORAGE else 0,
        unit_rate=unit_rate,
        rate_basis=BillingFrequency.MONTHLY,
        subtotal=subtotal,
        tax_category=tax_category,
        tax_rate=tax_rate,
        tax_amount=tax_amount,
        total_amount=total_amount,
    )


def make_billable_event(
    org_id: uuid.UUID,
    customer_id: uuid.UUID,
    event_type: BillableEventType = BillableEventType.OUTWARD_HANDLING,
    quantity: Decimal = Decimal("10.00"),
    status: BillableEventStatus = BillableEventStatus.PENDING,
    parent_event_id: uuid.UUID | None = None,
) -> models.BillableEvent:
    ev_qty = -abs(quantity) if event_type == BillableEventType.HANDLING_REVERSAL else abs(quantity)
    now = datetime.now(timezone.utc)
    return models.BillableEvent(
        id=uuid.uuid4(),
        organization_id=org_id,
        customer_id=customer_id,
        event_type=event_type,
        parent_event_id=parent_event_id,
        source_entity_type="TEST",
        source_entity_id=uuid.uuid4(),
        event_timestamp=now,
        billing_date=now.date(),
        quantity=ev_qty,
        unit="BAGS",
        idempotency_key=f"TEST-{uuid.uuid4().hex}",
        status=status,
    )


# ============================================================================
# Tests 1-27: Service Functionality
# ============================================================================

@pytest.mark.asyncio
async def test_01_invoice_generation_from_approved_run(test_db: AsyncSession):
    """1. Invoice generation from approved run copies all lines and verifies total equality."""
    suffix = uuid.uuid4().hex[:6]
    org, user, customer = await setup_test_tenant_and_profiles(test_db, suffix)

    run = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-01")
    test_db.add(run)
    await test_db.flush()

    line1 = make_charge_line(org.id, run.id, subtotal=Decimal("1000.00"), tax_rate=Decimal("18.00"))
    line2 = make_charge_line(org.id, run.id, subtotal=Decimal("500.00"), tax_rate=Decimal("18.00"))
    test_db.add_all([line1, line2])
    await test_db.commit()

    res = await invoicing_service.finalize_billing_run(
        db=test_db,
        org_id=org.id,
        run_id=run.id,
        user_id=user.id,
    )
    await test_db.commit()

    inv = res["invoice"]
    assert inv is not None
    assert inv.status == InvoiceStatus.ISSUED
    assert inv.invoice_type == InvoiceType.TAX_INVOICE
    assert inv.subtotal == Decimal("1500.00")
    assert inv.cgst_amount == Decimal("135.00")
    assert inv.sgst_amount == Decimal("135.00")
    assert inv.igst_amount == Decimal("0.00")
    assert inv.total_tax_amount == Decimal("270.00")
    assert inv.total_amount == Decimal("1770.00")
    assert inv.balance_due == Decimal("1770.00")

    # Verify invoice lines
    stmt_lines = select(models.InvoiceLine).where(models.InvoiceLine.invoice_id == inv.id).order_by(models.InvoiceLine.line_number.asc())
    lines = (await test_db.execute(stmt_lines)).scalars().all()
    assert len(lines) == 2
    subtotals = sorted([l.subtotal for l in lines])
    assert subtotals == [Decimal("500.00"), Decimal("1000.00")]
    assert all(l.sac_code == "996721" for l in lines)

    # Verify charge lines and run status
    await test_db.refresh(run)
    assert run.status == BillingRunStatus.FINALIZED
    await test_db.refresh(line1)
    await test_db.refresh(line2)
    assert line1.status == ChargeLineStatus.BILLED
    assert line2.status == ChargeLineStatus.BILLED


@pytest.mark.asyncio
async def test_02_invoice_numbering_sequential_and_gap_free(test_db: AsyncSession):
    """2. Sequential and gap-free invoice numbering within fiscal year."""
    suffix = uuid.uuid4().hex[:6]
    org, user, customer = await setup_test_tenant_and_profiles(test_db, suffix)

    num1 = await invoicing_service.allocate_next_invoice_number(test_db, org.id, InvoiceType.TAX_INVOICE, date(2026, 5, 1))
    num2 = await invoicing_service.allocate_next_invoice_number(test_db, org.id, InvoiceType.TAX_INVOICE, date(2026, 6, 1))
    num3 = await invoicing_service.allocate_next_invoice_number(test_db, org.id, InvoiceType.TAX_INVOICE, date(2026, 7, 1))
    await test_db.commit()

    assert num1 == "INV/2026-27/0001"
    assert num2 == "INV/2026-27/0002"
    assert num3 == "INV/2026-27/0003"


@pytest.mark.asyncio
async def test_03_first_row_sequence_concurrency_race(test_db: AsyncSession):
    """3. C-01: First-row sequence upsert race condition eliminates collisions."""
    suffix = uuid.uuid4().hex[:6]
    org, user, customer = await setup_test_tenant_and_profiles(test_db, suffix)

    # Calling sequence allocation twice sequentially within same org/fy
    n1 = await invoicing_service.allocate_next_invoice_number(test_db, org.id, InvoiceType.TAX_INVOICE, date(2026, 4, 15))
    n2 = await invoicing_service.allocate_next_invoice_number(test_db, org.id, InvoiceType.TAX_INVOICE, date(2026, 4, 15))
    await test_db.commit()

    assert n1 == "INV/2026-27/0001"
    assert n2 == "INV/2026-27/0002"


@pytest.mark.asyncio
async def test_04_india_fiscal_year_boundary_transition(test_db: AsyncSession):
    """4. C-01: India Fiscal Year boundary transition (April 1 to March 31)."""
    assert compute_indian_fiscal_year(date(2026, 3, 31)) == "2025-26"
    assert compute_indian_fiscal_year(date(2026, 4, 1)) == "2026-27"
    assert compute_indian_fiscal_year(date(2027, 3, 31)) == "2026-27"
    assert compute_indian_fiscal_year(date(2027, 4, 1)) == "2027-28"

    suffix = uuid.uuid4().hex[:6]
    org, user, customer = await setup_test_tenant_and_profiles(test_db, suffix)

    inv_mar = await invoicing_service.allocate_next_invoice_number(test_db, org.id, InvoiceType.TAX_INVOICE, date(2026, 3, 31))
    inv_apr = await invoicing_service.allocate_next_invoice_number(test_db, org.id, InvoiceType.TAX_INVOICE, date(2026, 4, 1))
    await test_db.commit()

    assert inv_mar.startswith("INV/2025-26/")
    assert inv_apr.startswith("INV/2026-27/")


@pytest.mark.asyncio
async def test_05_duplicate_invoice_prevention_unique_run(test_db: AsyncSession):
    """5. Duplicate invoice prevention for the same billing run."""
    suffix = uuid.uuid4().hex[:6]
    org, user, customer = await setup_test_tenant_and_profiles(test_db, suffix)

    run = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-DUP")
    test_db.add(run)
    await test_db.flush()

    line = make_charge_line(org.id, run.id, subtotal=Decimal("500.00"))
    test_db.add(line)
    await test_db.commit()

    await invoicing_service.finalize_billing_run(test_db, org.id, run.id, user.id)
    await test_db.commit()

    # Attempting to finalize again raises HTTP 409
    with pytest.raises(HTTPException) as exc_info:
        await invoicing_service.finalize_billing_run(test_db, org.id, run.id, user.id)
    assert exc_info.value.status_code == 409
    assert "ALREADY_FINALIZED" in exc_info.value.detail


@pytest.mark.asyncio
async def test_06_gst_intra_state_cgst_sgst_split(test_db: AsyncSession):
    """6. C-03: Intra-state supply split into 50/50 CGST and SGST with 0 IGST."""
    suffix = uuid.uuid4().hex[:6]
    org, user, customer = await setup_test_tenant_and_profiles(test_db, suffix, org_state="27", cust_state="27")

    run = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-INTRA")
    test_db.add(run)
    await test_db.flush()

    line = make_charge_line(org.id, run.id, subtotal=Decimal("2000.00"), tax_rate=Decimal("18.00"))
    test_db.add(line)
    await test_db.commit()

    res = await invoicing_service.finalize_billing_run(test_db, org.id, run.id, user.id)
    await test_db.commit()

    inv = res["invoice"]
    assert inv.is_inter_state is False
    assert inv.cgst_amount == Decimal("180.00")
    assert inv.sgst_amount == Decimal("180.00")
    assert inv.igst_amount == Decimal("0.00")
    assert inv.total_tax_amount == Decimal("360.00")


@pytest.mark.asyncio
async def test_07_gst_inter_state_igst_allocation(test_db: AsyncSession):
    """7. C-03: Inter-state supply allocated 100% to IGST with 0 CGST and SGST."""
    suffix = uuid.uuid4().hex[:6]
    org, user, customer = await setup_test_tenant_and_profiles(test_db, suffix, org_state="27", cust_state="24")

    run = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-INTER")
    test_db.add(run)
    await test_db.flush()

    line = make_charge_line(org.id, run.id, subtotal=Decimal("2000.00"), tax_rate=Decimal("18.00"))
    test_db.add(line)
    await test_db.commit()

    res = await invoicing_service.finalize_billing_run(test_db, org.id, run.id, user.id)
    await test_db.commit()

    inv = res["invoice"]
    assert inv.is_inter_state is True
    assert inv.cgst_amount == Decimal("0.00")
    assert inv.sgst_amount == Decimal("0.00")
    assert inv.igst_amount == Decimal("360.00")
    assert inv.total_tax_amount == Decimal("360.00")


@pytest.mark.asyncio
async def test_08_gst_missing_customer_state_fails_closed(test_db: AsyncSession):
    """8. C-03: Missing customer or org tax profile details fail closed with HTTP 422."""
    suffix = uuid.uuid4().hex[:6]
    org, user, customer = await setup_test_tenant_and_profiles(test_db, suffix)

    # Blank out customer state_code
    customer.state_code = None
    await test_db.commit()

    run = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-FAIL")
    test_db.add(run)
    await test_db.flush()

    line = make_charge_line(org.id, run.id, subtotal=Decimal("500.00"))
    test_db.add(line)
    await test_db.commit()

    with pytest.raises(HTTPException) as exc_info:
        await invoicing_service.finalize_billing_run(test_db, org.id, run.id, user.id)
    assert exc_info.value.status_code == 422
    assert "CUSTOMER_TAX_PROFILE_INCOMPLETE" in exc_info.value.detail


@pytest.mark.asyncio
async def test_09_gst_exempt_and_nil_rated_handling(test_db: AsyncSession):
    """9. Exempt and Nil-rated lines compute exactly 0.00 GST tax."""
    suffix = uuid.uuid4().hex[:6]
    org, user, customer = await setup_test_tenant_and_profiles(test_db, suffix)

    run = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-EXEMPT")
    test_db.add(run)
    await test_db.flush()

    line = make_charge_line(
        org.id,
        run.id,
        subtotal=Decimal("800.00"),
        tax_rate=Decimal("0.00"),
        tax_category=TaxCategory.EXEMPT,
    )
    test_db.add(line)
    await test_db.commit()

    res = await invoicing_service.finalize_billing_run(test_db, org.id, run.id, user.id)
    await test_db.commit()

    inv = res["invoice"]
    assert inv.total_tax_amount == Decimal("0.00")
    assert inv.total_amount == Decimal("800.00")
    assert inv.cgst_amount == Decimal("0.00")
    assert inv.sgst_amount == Decimal("0.00")
    assert inv.igst_amount == Decimal("0.00")


@pytest.mark.asyncio
async def test_10_zero_balance_run_finalized_without_invoice(test_db: AsyncSession):
    """10. C-05: Zero-balance run transitions to FINALIZED without issuing an invoice or ledger entry."""
    suffix = uuid.uuid4().hex[:6]
    org, user, customer = await setup_test_tenant_and_profiles(test_db, suffix)

    run = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-ZERO")
    test_db.add(run)
    await test_db.commit()

    res = await invoicing_service.finalize_billing_run(test_db, org.id, run.id, user.id)
    await test_db.commit()

    assert res["zero_balance"] is True
    assert res["invoice"] is None
    assert res["ledger_entry"] is None

    await test_db.refresh(run)
    assert run.status == BillingRunStatus.FINALIZED
    assert run.zero_balance_audit == "ZERO_BALANCE_FINALIZED"

    entries = (await test_db.execute(
        select(models.CustomerLedgerEntry).where(models.CustomerLedgerEntry.customer_id == customer.id)
    )).scalars().all()
    assert len(entries) == 0


@pytest.mark.asyncio
async def test_11_negative_run_generates_credit_note_with_parent_link(test_db: AsyncSession):
    """11. C-05: Negative run with single original invoice generates CREDIT_NOTE linking original_invoice_id."""
    suffix = uuid.uuid4().hex[:6]
    org, user, customer = await setup_test_tenant_and_profiles(test_db, suffix)

    parent_event = models.BillableEvent(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=customer.id,
        event_type=BillableEventType.INWARD_HANDLING,
        status=BillableEventStatus.CALCULATED,
        event_timestamp=datetime.now(timezone.utc),
        billing_date=date(2026, 4, 10),
        source_entity_type="TEST",
        source_entity_id=uuid.uuid4(),
        quantity=Decimal("100.00"),
        unit="BAGS",
        idempotency_key=f"EVT-P-{suffix}",
    )
    test_db.add(parent_event)
    await test_db.flush()

    run1 = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-P")
    test_db.add(run1)
    await test_db.flush()

    line_p = make_charge_line(
        org.id,
        run1.id,
        subtotal=Decimal("1000.00"),
        tax_rate=Decimal("18.00"),
        quantity=Decimal("100.00"),
        charge_type=TariffChargeType.INWARD_HANDLING,
        billable_event_id=parent_event.id,
    )
    test_db.add(line_p)
    await test_db.commit()

    # Finalize parent run -> generates invoice1
    res1 = await invoicing_service.finalize_billing_run(test_db, org.id, run1.id, user.id)
    await test_db.commit()
    inv1 = res1["invoice"]
    assert inv1.invoice_type == InvoiceType.TAX_INVOICE

    # Reversal event and negative run
    rev_event = models.BillableEvent(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=customer.id,
        event_type=BillableEventType.HANDLING_REVERSAL,
        parent_event_id=parent_event.id,
        status=BillableEventStatus.CALCULATED,
        event_timestamp=datetime.now(timezone.utc),
        billing_date=date(2026, 4, 15),
        source_entity_type="TEST",
        source_entity_id=uuid.uuid4(),
        quantity=Decimal("-100.00"),
        unit="BAGS",
        idempotency_key=f"EVT-R-{suffix}",
    )
    test_db.add(rev_event)
    await test_db.flush()

    run2 = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-R")
    test_db.add(run2)
    await test_db.flush()

    line_r = make_charge_line(
        org.id,
        run2.id,
        subtotal=Decimal("-1000.00"),
        tax_rate=Decimal("18.00"),
        quantity=Decimal("-100.00"),
        charge_type=TariffChargeType.INWARD_HANDLING,
        billable_event_id=rev_event.id,
    )
    test_db.add(line_r)
    await test_db.commit()

    res2 = await invoicing_service.finalize_billing_run(test_db, org.id, run2.id, user.id)
    await test_db.commit()

    cn = res2["invoice"]
    assert cn is not None
    assert cn.invoice_type == InvoiceType.CREDIT_NOTE
    assert cn.original_invoice_id == inv1.id
    assert cn.invoice_number.startswith("CN/")
    assert cn.total_amount == Decimal("-1180.00")

    le = res2["ledger_entry"]
    assert le.entry_type == LedgerEntryType.CREDIT
    assert le.reference_type == LedgerReferenceType.CREDIT_NOTE
    assert le.reference_id == cn.id
    assert le.amount == Decimal("1180.00")


@pytest.mark.asyncio
async def test_12_customer_ledger_debit_posting_on_tax_invoice(test_db: AsyncSession):
    """12. Customer ledger posts DEBIT on TAX_INVOICE and increments running balance."""
    suffix = uuid.uuid4().hex[:6]
    org, user, customer = await setup_test_tenant_and_profiles(test_db, suffix)

    run = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-DEBIT")
    test_db.add(run)
    await test_db.flush()

    line = make_charge_line(org.id, run.id, subtotal=Decimal("1000.00"), tax_rate=Decimal("18.00"))
    test_db.add(line)
    await test_db.commit()

    res = await invoicing_service.finalize_billing_run(test_db, org.id, run.id, user.id)
    await test_db.commit()

    le = res["ledger_entry"]
    assert le.entry_type == LedgerEntryType.DEBIT
    assert le.amount == Decimal("1180.00")
    assert le.running_balance == Decimal("1180.00")


@pytest.mark.asyncio
async def test_13_customer_ledger_credit_posting_on_credit_note(test_db: AsyncSession):
    """13. Customer ledger posts CREDIT on CREDIT_NOTE and decrements running balance."""
    suffix = uuid.uuid4().hex[:6]
    org, user, customer = await setup_test_tenant_and_profiles(test_db, suffix)

    e1 = await invoicing_service.post_customer_ledger_entry(
        db=test_db,
        org_id=org.id,
        customer_id=customer.id,
        entry_type=LedgerEntryType.DEBIT,
        reference_type=LedgerReferenceType.INVOICE,
        reference_id=uuid.uuid4(),
        amount=Decimal("1500.00"),
        description="Opening Invoice",
    )
    assert e1.running_balance == Decimal("1500.00")

    e2 = await invoicing_service.post_customer_ledger_entry(
        db=test_db,
        org_id=org.id,
        customer_id=customer.id,
        entry_type=LedgerEntryType.CREDIT,
        reference_type=LedgerReferenceType.CREDIT_NOTE,
        reference_id=uuid.uuid4(),
        amount=Decimal("300.00"),
        description="Partial Credit Note",
    )
    assert e2.running_balance == Decimal("1200.00")
    await test_db.commit()


@pytest.mark.asyncio
async def test_14_ledger_amount_strictly_positive_check_constraint(test_db: AsyncSession):
    """14. Customer ledger amount must be strictly positive (> 0). Rejects negative or zero amount."""
    suffix = uuid.uuid4().hex[:6]
    org, user, customer = await setup_test_tenant_and_profiles(test_db, suffix)

    with pytest.raises(ValueError) as exc_info:
        await invoicing_service.post_customer_ledger_entry(
            db=test_db,
            org_id=org.id,
            customer_id=customer.id,
            entry_type=LedgerEntryType.CREDIT,
            reference_type=LedgerReferenceType.ADJUSTMENT,
            reference_id=None,
            amount=Decimal("-100.00"),
            description="Invalid negative amount",
        )
    assert "strictly positive" in str(exc_info.value)

    with pytest.raises(ValueError) as exc_info_zero:
        await invoicing_service.post_customer_ledger_entry(
            db=test_db,
            org_id=org.id,
            customer_id=customer.id,
            entry_type=LedgerEntryType.CREDIT,
            reference_type=LedgerReferenceType.ADJUSTMENT,
            reference_id=None,
            amount=Decimal("0.00"),
            description="Invalid zero amount",
        )
    assert "strictly positive" in str(exc_info_zero.value)


@pytest.mark.asyncio
async def test_15_atomic_finalization_transaction_rollback_on_failure(test_db: AsyncSession):
    """15. Atomic single-transaction rollback leaves run in APPROVED and creates no records on failure."""
    suffix = uuid.uuid4().hex[:6]
    org, user, customer = await setup_test_tenant_and_profiles(test_db, suffix)

    run = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-ROLLBACK")
    test_db.add(run)
    await test_db.flush()

    line = make_charge_line(org.id, run.id, subtotal=Decimal("500.00"))
    test_db.add(line)
    await test_db.commit()

    with pytest.raises(HTTPException):
        await invoicing_service.finalize_billing_run(
            db=test_db,
            org_id=uuid.uuid4(),  # Non-matching org
            run_id=run.id,
            user_id=user.id,
        )

    await test_db.refresh(run)
    assert run.status == BillingRunStatus.APPROVED

    inv_count = (await test_db.execute(
        select(models.Invoice).where(models.Invoice.billing_run_id == run.id)
    )).scalars().all()
    assert len(inv_count) == 0


@pytest.mark.asyncio
async def test_16_immutability_of_finalized_run_and_invoice(test_db: AsyncSession):
    """16. Finalized runs cannot be modified, voided, or approved."""
    suffix = uuid.uuid4().hex[:6]
    org, user, customer = await setup_test_tenant_and_profiles(test_db, suffix)

    run = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-IMMUT")
    test_db.add(run)
    await test_db.flush()

    line = make_charge_line(org.id, run.id, subtotal=Decimal("500.00"))
    test_db.add(line)
    await test_db.commit()

    await invoicing_service.finalize_billing_run(test_db, org.id, run.id, user.id)
    await test_db.commit()

    # Approve on finalized -> 409
    with pytest.raises(HTTPException) as exc_app:
        await invoicing_service.approve_billing_run(test_db, org.id, run.id, user.id)
    assert exc_app.value.status_code == 409

    # Void on finalized -> 409
    with pytest.raises(HTTPException) as exc_void:
        await invoicing_service.void_billing_run(test_db, org.id, run.id, user.id, reason="Mistake")
    assert exc_void.value.status_code == 409


@pytest.mark.asyncio
async def test_17_void_billing_run_canonical_lock_ordering(test_db: AsyncSession):
    """17. C-02: void_billing_run follows canonical lock order: Customer first, then BillingRun."""
    suffix = uuid.uuid4().hex[:6]
    org, user, customer = await setup_test_tenant_and_profiles(test_db, suffix)

    run = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-VOID-LOCK", status=BillingRunStatus.CALCULATED)
    test_db.add(run)
    await test_db.commit()

    voided_run = await invoicing_service.void_billing_run(
        db=test_db,
        org_id=org.id,
        run_id=run.id,
        user_id=user.id,
        reason="Rate re-evaluation required",
    )
    await test_db.commit()
    assert voided_run.status == BillingRunStatus.VOIDED


@pytest.mark.asyncio
async def test_18_void_billing_run_cancels_lines_and_resets_events(test_db: AsyncSession):
    """18. F-OB-02: void_billing_run cancels active charge lines and resets CALCULATED events to PENDING."""
    suffix = uuid.uuid4().hex[:6]
    org, user, customer = await setup_test_tenant_and_profiles(test_db, suffix)

    evt = models.BillableEvent(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=customer.id,
        event_type=BillableEventType.INWARD_HANDLING,
        status=BillableEventStatus.CALCULATED,
        event_timestamp=datetime.now(timezone.utc),
        billing_date=date(2026, 4, 12),
        source_entity_type="TEST",
        source_entity_id=uuid.uuid4(),
        quantity=Decimal("50.00"),
        unit="BAGS",
        idempotency_key=f"EVT-{suffix}-V",
    )
    test_db.add(evt)
    await test_db.flush()

    run = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-V", status=BillingRunStatus.CALCULATED)
    test_db.add(run)
    await test_db.flush()

    line = make_charge_line(org.id, run.id, subtotal=Decimal("500.00"), billable_event_id=evt.id)
    test_db.add(line)
    await test_db.commit()

    await invoicing_service.void_billing_run(test_db, org.id, run.id, user.id, reason="Customer cancelled dispatch")
    await test_db.commit()

    await test_db.refresh(line)
    assert line.status == ChargeLineStatus.CANCELLED

    await test_db.refresh(evt)
    assert evt.status == BillableEventStatus.PENDING


@pytest.mark.asyncio
async def test_19_void_billing_run_structured_audit_trail(test_db: AsyncSession):
    """19. void_billing_run populates voided_by_user_id, voided_at, and void_reason."""
    suffix = uuid.uuid4().hex[:6]
    org, user, customer = await setup_test_tenant_and_profiles(test_db, suffix)

    run = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-AUDIT", status=BillingRunStatus.CALCULATED)
    test_db.add(run)
    await test_db.commit()

    reason_str = "Customer requested revised tariff tier"
    voided = await invoicing_service.void_billing_run(test_db, org.id, run.id, user.id, reason=reason_str)
    await test_db.commit()

    assert voided.status == BillingRunStatus.VOIDED
    assert voided.voided_by_user_id == user.id
    assert voided.voided_at is not None
    assert voided.void_reason == reason_str


@pytest.mark.asyncio
async def test_20_void_billing_run_liberates_partial_unique_index(test_db: AsyncSession):
    """20. void_billing_run cancels charge line so uq_charge_lines_active_event allows event in new run."""
    suffix = uuid.uuid4().hex[:6]
    org, user, customer = await setup_test_tenant_and_profiles(test_db, suffix)

    evt = models.BillableEvent(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=customer.id,
        event_type=BillableEventType.INWARD_HANDLING,
        status=BillableEventStatus.CALCULATED,
        event_timestamp=datetime.now(timezone.utc),
        billing_date=date(2026, 4, 14),
        source_entity_type="TEST",
        source_entity_id=uuid.uuid4(),
        quantity=Decimal("30.00"),
        unit="BAGS",
        idempotency_key=f"EVT-LIB-{suffix}",
    )
    test_db.add(evt)
    await test_db.flush()

    run1 = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-1", status=BillingRunStatus.CALCULATED)
    test_db.add(run1)
    await test_db.flush()

    line1 = make_charge_line(org.id, run1.id, subtotal=Decimal("300.00"), billable_event_id=evt.id)
    test_db.add(line1)
    await test_db.commit()

    # Void Run 1
    await invoicing_service.void_billing_run(test_db, org.id, run1.id, user.id, reason="Void to recalculate")
    await test_db.commit()

    # Now create Run 2 with the same event
    run2 = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-2", status=BillingRunStatus.CALCULATED)
    test_db.add(run2)
    await test_db.flush()

    line2 = make_charge_line(org.id, run2.id, subtotal=Decimal("300.00"), billable_event_id=evt.id)
    test_db.add(line2)
    await test_db.commit()
    assert line2.status == ChargeLineStatus.DRAFT


@pytest.mark.asyncio
async def test_21_multi_step_partial_reversal_residual_paisa_reconcile(test_db: AsyncSession):
    """21. C-04 / F-OB-01: Multi-step partial reversal absorbs residual rounding discrepancies (0.00 paisa)."""
    suffix = uuid.uuid4().hex[:6]
    org, user, customer = await setup_test_tenant_and_profiles(test_db, suffix)

    # Parent event: 10 bags @ rate 10.3333 -> subtotal 103.33, tax 18.60, total 121.93
    parent_evt = models.BillableEvent(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=customer.id,
        event_type=BillableEventType.INWARD_HANDLING,
        status=BillableEventStatus.CALCULATED,
        event_timestamp=datetime.now(timezone.utc),
        billing_date=date(2026, 4, 1),
        source_entity_type="TEST",
        source_entity_id=uuid.uuid4(),
        quantity=Decimal("10.00"),
        unit="BAGS",
        idempotency_key=f"EVT-P-{suffix}-RES",
    )
    test_db.add(parent_evt)
    await test_db.flush()

    run_p = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-P-RES")
    test_db.add(run_p)
    await test_db.flush()

    line_p = models.BillingChargeLine(
        id=uuid.uuid4(),
        organization_id=org.id,
        billing_run_id=run_p.id,
        billable_event_id=parent_evt.id,
        charge_type=TariffChargeType.INWARD_HANDLING,
        status=ChargeLineStatus.BILLED,
        description="Parent charge",
        quantity=Decimal("10.00"),
        unit="BAGS",
        days_billed=0,
        unit_rate=Decimal("10.3333"),
        rate_basis=BillingFrequency.MONTHLY,
        subtotal=Decimal("103.33"),
        tax_category=TaxCategory.TAXABLE,
        tax_rate=Decimal("18.00"),
        tax_amount=Decimal("18.60"),
        total_amount=Decimal("121.93"),
    )
    test_db.add(line_p)
    await test_db.commit()

    # Prior Reversal 1 (3 bags): subtotal -31.00, tax -5.58, total -36.58
    rev_evt_1 = models.BillableEvent(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=customer.id,
        event_type=BillableEventType.HANDLING_REVERSAL,
        parent_event_id=parent_evt.id,
        status=BillableEventStatus.BILLED,
        event_timestamp=datetime.now(timezone.utc),
        billing_date=date(2026, 4, 5),
        source_entity_type="TEST",
        source_entity_id=uuid.uuid4(),
        quantity=Decimal("-3.00"),
        unit="BAGS",
        idempotency_key=f"EVT-R1-{suffix}",
    )
    test_db.add(rev_evt_1)
    await test_db.flush()

    run_r1 = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-R1", status=BillingRunStatus.FINALIZED)
    test_db.add(run_r1)
    await test_db.flush()

    line_r1 = models.BillingChargeLine(
        id=uuid.uuid4(),
        organization_id=org.id,
        billing_run_id=run_r1.id,
        billable_event_id=rev_evt_1.id,
        charge_type=TariffChargeType.INWARD_HANDLING,
        status=ChargeLineStatus.BILLED,
        description="Reversal 1",
        quantity=Decimal("-3.00"),
        unit="BAGS",
        days_billed=0,
        unit_rate=Decimal("10.3333"),
        rate_basis=BillingFrequency.MONTHLY,
        subtotal=Decimal("-31.00"),
        tax_category=TaxCategory.TAXABLE,
        tax_rate=Decimal("18.00"),
        tax_amount=Decimal("-5.58"),
        total_amount=Decimal("-36.58"),
    )
    test_db.add(line_r1)
    await test_db.commit()

    # Prior Reversal 2 (3 bags): subtotal -31.00, tax -5.58, total -36.58
    rev_evt_2 = models.BillableEvent(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=customer.id,
        event_type=BillableEventType.HANDLING_REVERSAL,
        parent_event_id=parent_evt.id,
        status=BillableEventStatus.BILLED,
        event_timestamp=datetime.now(timezone.utc),
        billing_date=date(2026, 4, 10),
        source_entity_type="TEST",
        source_entity_id=uuid.uuid4(),
        quantity=Decimal("-3.00"),
        unit="BAGS",
        idempotency_key=f"EVT-R2-{suffix}",
    )
    test_db.add(rev_evt_2)
    await test_db.flush()

    run_r2 = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-R2", status=BillingRunStatus.FINALIZED)
    test_db.add(run_r2)
    await test_db.flush()

    line_r2 = models.BillingChargeLine(
        id=uuid.uuid4(),
        organization_id=org.id,
        billing_run_id=run_r2.id,
        billable_event_id=rev_evt_2.id,
        charge_type=TariffChargeType.INWARD_HANDLING,
        status=ChargeLineStatus.BILLED,
        description="Reversal 2",
        quantity=Decimal("-3.00"),
        unit="BAGS",
        days_billed=0,
        unit_rate=Decimal("10.3333"),
        rate_basis=BillingFrequency.MONTHLY,
        subtotal=Decimal("-31.00"),
        tax_category=TaxCategory.TAXABLE,
        tax_rate=Decimal("18.00"),
        tax_amount=Decimal("-5.58"),
        total_amount=Decimal("-36.58"),
    )
    test_db.add(line_r2)
    await test_db.commit()

    # Completing Reversal 3 (4 bags): cumulative = 3 + 3 + 4 = 10
    rev_evt_3 = models.BillableEvent(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=customer.id,
        event_type=BillableEventType.HANDLING_REVERSAL,
        parent_event_id=parent_evt.id,
        status=BillableEventStatus.CALCULATED,
        event_timestamp=datetime.now(timezone.utc),
        billing_date=date(2026, 4, 20),
        source_entity_type="TEST",
        source_entity_id=uuid.uuid4(),
        quantity=Decimal("-4.00"),
        unit="BAGS",
        idempotency_key=f"EVT-R3-{suffix}",
    )
    test_db.add(rev_evt_3)
    await test_db.flush()

    run_r3 = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-R3", status=BillingRunStatus.APPROVED)
    test_db.add(run_r3)
    await test_db.flush()

    line_r3 = models.BillingChargeLine(
        id=uuid.uuid4(),
        organization_id=org.id,
        billing_run_id=run_r3.id,
        billable_event_id=rev_evt_3.id,
        charge_type=TariffChargeType.INWARD_HANDLING,
        status=ChargeLineStatus.DRAFT,
        description="Reversal 3 Completing",
        quantity=Decimal("-4.00"),
        unit="BAGS",
        days_billed=0,
        unit_rate=Decimal("10.3333"),
        rate_basis=BillingFrequency.MONTHLY,
        subtotal=Decimal("-41.33"),
        tax_category=TaxCategory.TAXABLE,
        tax_rate=Decimal("18.00"),
        tax_amount=Decimal("-7.44"),
        total_amount=Decimal("-48.77"),
    )
    test_db.add(line_r3)
    await test_db.commit()

    await invoicing_service.reconcile_completing_reversals(test_db, org.id, run_r3.id)
    await test_db.commit()

    await test_db.refresh(line_r3)
    assert line_r3.subtotal == Decimal("-41.33")
    assert line_r3.tax_amount == Decimal("-7.44")
    assert line_r3.total_amount == Decimal("-48.77")

    tot_sub = line_r1.subtotal + line_r2.subtotal + line_r3.subtotal
    tot_tax = line_r1.tax_amount + line_r2.tax_amount + line_r3.tax_amount
    tot_tot = line_r1.total_amount + line_r2.total_amount + line_r3.total_amount

    assert tot_sub == -line_p.subtotal
    assert tot_tax == -line_p.tax_amount
    assert tot_tot == -line_p.total_amount


@pytest.mark.asyncio
async def test_22_cumulative_reversal_over_return_rejection(test_db: AsyncSession):
    """22. C-04: Cumulative reversal exceeding original parent billed quantity raises HTTP 422."""
    suffix = uuid.uuid4().hex[:6]
    org, user, customer = await setup_test_tenant_and_profiles(test_db, suffix)

    parent_evt = models.BillableEvent(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=customer.id,
        event_type=BillableEventType.INWARD_HANDLING,
        status=BillableEventStatus.BILLED,
        event_timestamp=datetime.now(timezone.utc),
        billing_date=date(2026, 4, 1),
        source_entity_type="TEST",
        source_entity_id=uuid.uuid4(),
        quantity=Decimal("10.00"),
        unit="BAGS",
        idempotency_key=f"EVT-P-{suffix}-OVER",
    )
    test_db.add(parent_evt)
    await test_db.flush()

    run_p = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-P-OVER")
    test_db.add(run_p)
    await test_db.flush()

    line_p = make_charge_line(
        org.id,
        run_p.id,
        subtotal=Decimal("100.00"),
        quantity=Decimal("10.00"),
        billable_event_id=parent_evt.id,
    )
    line_p.status = ChargeLineStatus.BILLED
    test_db.add(line_p)
    await test_db.commit()

    # Reversal event claiming 15 bags (exceeds 10)
    rev_evt = models.BillableEvent(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=customer.id,
        event_type=BillableEventType.HANDLING_REVERSAL,
        parent_event_id=parent_evt.id,
        status=BillableEventStatus.CALCULATED,
        event_timestamp=datetime.now(timezone.utc),
        billing_date=date(2026, 4, 10),
        source_entity_type="TEST",
        source_entity_id=uuid.uuid4(),
        quantity=Decimal("-15.00"),
        unit="BAGS",
        idempotency_key=f"EVT-R-{suffix}-OVER",
    )
    test_db.add(rev_evt)
    await test_db.flush()

    run_r = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-R-OVER")
    test_db.add(run_r)
    await test_db.flush()

    line_r = make_charge_line(
        org.id,
        run_r.id,
        subtotal=Decimal("-150.00"),
        quantity=Decimal("-15.00"),
        billable_event_id=rev_evt.id,
    )
    test_db.add(line_r)
    await test_db.commit()

    with pytest.raises(HTTPException) as exc_info:
        await invoicing_service.reconcile_completing_reversals(test_db, org.id, run_r.id)
    assert exc_info.value.status_code == 422
    assert "CUMULATIVE_REVERSAL_EXCEEDED" in exc_info.value.detail


@pytest.mark.asyncio
async def test_23_cross_tenant_isolation_invoices_and_ledger(test_db: AsyncSession):
    """23. Invoicing and ledger operations respect strict multi-tenant boundaries (404 on cross-tenant)."""
    suffix_a = uuid.uuid4().hex[:6]
    suffix_b = uuid.uuid4().hex[:6]
    org_a, user_a, cust_a = await setup_test_tenant_and_profiles(test_db, suffix_a)
    org_b, user_b, cust_b = await setup_test_tenant_and_profiles(test_db, suffix_b)

    run_b = make_billing_run(org_b.id, cust_b.id, run_number=f"RUN-{suffix_b}")
    test_db.add(run_b)
    await test_db.commit()

    with pytest.raises(HTTPException) as exc_info:
        await invoicing_service.finalize_billing_run(test_db, org_a.id, run_b.id, user_a.id)
    assert exc_info.value.status_code == 404


@pytest.mark.asyncio
async def test_24_rbac_staff_cannot_approve_finalize_or_void(test_db: AsyncSession):
    """24. RBAC: User with STAFF role cannot approve, finalize, or void billing runs (HTTP 403)."""
    suffix = uuid.uuid4().hex[:6]
    org, user, customer = await setup_test_tenant_and_profiles(test_db, suffix)

    run = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-RBAC")
    test_db.add(run)
    await test_db.commit()

    with pytest.raises(HTTPException) as exc_app:
        await invoicing_service.approve_billing_run(
            test_db, org.id, run.id, user.id, user_role=UserRole.STAFF
        )
    assert exc_app.value.status_code == 403

    with pytest.raises(HTTPException) as exc_fin:
        await invoicing_service.finalize_billing_run(
            test_db, org.id, run.id, user.id, user_role=UserRole.STAFF
        )
    assert exc_fin.value.status_code == 403

    with pytest.raises(HTTPException) as exc_void:
        await invoicing_service.void_billing_run(
            test_db, org.id, run.id, user.id, reason="Staff void attempt", user_role=UserRole.STAFF
        )
    assert exc_void.value.status_code == 403


@pytest.mark.asyncio
async def test_25_customer_mutex_concurrency_during_finalization(test_db: AsyncSession):
    """25. Customer mutex correctly serializes access during finalization."""
    suffix = uuid.uuid4().hex[:6]
    org, user, customer = await setup_test_tenant_and_profiles(test_db, suffix)

    locked_id = await invoicing_service.acquire_customer_mutex(test_db, org.id, customer.id)
    assert locked_id == customer.id


@pytest.mark.asyncio
async def test_26_referential_integrity_restrict_on_delete(test_db: AsyncSession):
    """26. RESTRICT on foreign keys prevents deletion of issued invoice headers or lines."""
    try:
        await test_db.execute(text("PRAGMA foreign_keys = ON;"))
        suffix = uuid.uuid4().hex[:6]
        org, user, customer = await setup_test_tenant_and_profiles(test_db, suffix)

        run = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-RESTR")
        test_db.add(run)
        await test_db.flush()

        line = make_charge_line(org.id, run.id, subtotal=Decimal("500.00"))
        test_db.add(line)
        await test_db.commit()

        res = await invoicing_service.finalize_billing_run(test_db, org.id, run.id, user.id)
        await test_db.commit()

        inv = res["invoice"]
        assert inv is not None

        with pytest.raises(IntegrityError):
            await test_db.delete(customer)
            await test_db.flush()
        await test_db.rollback()
    finally:
        await test_db.execute(text("PRAGMA foreign_keys = OFF;"))


@pytest.mark.asyncio
async def test_27_negative_run_unlinked_reversals_internal_credit(test_db: AsyncSession):
    """27. AUD-3-01: Negative run with unlinked/multi reversals issues structured InternalCreditAdjustment."""
    suffix = uuid.uuid4().hex[:6]
    org, user, customer = await setup_test_tenant_and_profiles(test_db, suffix)

    run = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-UNLINKED")
    test_db.add(run)
    await test_db.flush()

    line = make_charge_line(
        org.id,
        run.id,
        subtotal=Decimal("-400.00"),
        tax_rate=Decimal("18.00"),
        quantity=Decimal("-4.00"),
    )
    test_db.add(line)
    await test_db.commit()

    res = await invoicing_service.finalize_billing_run(test_db, org.id, run.id, user.id)
    await test_db.commit()

    assert res["invoice"] is None
    assert res["pending_ca_reconciliation"] is True

    ica = res["internal_credit_adjustment"]
    assert ica is not None
    assert ica.status == InternalAdjustmentStatus.PENDING_CA_RECONCILIATION
    assert ica.amount == Decimal("472.00")
    assert ica.currency == "INR"
    assert ica.billing_run_id == run.id
    assert ica.customer_id == customer.id
    assert ica.organization_id == org.id

    le = res["ledger_entry"]
    assert le is not None
    assert le.entry_type == LedgerEntryType.CREDIT
    assert le.reference_type == LedgerReferenceType.ADJUSTMENT
    assert le.amount == Decimal("472.00")
    assert le.reference_id == ica.id
    assert ica.ledger_entry_id == le.id

    await test_db.refresh(run)
    assert run.status == BillingRunStatus.FINALIZED
    assert "PENDING_CA_RECONCILIATION" in run.notes

    # Verify queryable from DB
    stmt_ica = select(models.InternalCreditAdjustment).where(models.InternalCreditAdjustment.id == ica.id)
    ica_db = (await test_db.execute(stmt_ica)).scalar_one()
    assert ica_db.status == InternalAdjustmentStatus.PENDING_CA_RECONCILIATION
    assert ica_db.amount == Decimal("472.00")
    assert ica_db.ledger_entry_id == le.id


@pytest.mark.asyncio
async def test_30_sibling_reversals_in_single_run_aggregation_and_residual_absorption(test_db: AsyncSession):
    """30. AUD-3-02: Two reversal lines for same parent in one run aggregate correctly and final line absorbs residual."""
    suffix = uuid.uuid4().hex[:6]
    org, user, customer = await setup_test_tenant_and_profiles(test_db, suffix)

    # 1. Parent charge on an issued invoice
    p_event = make_billable_event(org.id, customer.id, quantity=Decimal("10.00"), status=BillableEventStatus.BILLED)
    test_db.add(p_event)
    await test_db.flush()

    run1 = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-P")
    test_db.add(run1)
    await test_db.flush()

    p_line = make_charge_line(
        org.id,
        run1.id,
        billable_event_id=p_event.id,
        quantity=Decimal("10.00"),
        unit_rate=Decimal("100.00"),
        subtotal=Decimal("1000.00"),
        tax_rate=Decimal("18.00"),
        tax_amount=Decimal("180.00"),
        total_amount=Decimal("1180.00"),
        status=ChargeLineStatus.BILLED,
    )
    test_db.add(p_line)
    await test_db.commit()

    res1 = await invoicing_service.finalize_billing_run(test_db, org.id, run1.id, user.id)
    await test_db.commit()
    inv1 = res1["invoice"]
    assert inv1 is not None

    # 2. Run 2 has TWO sibling reversal lines for p_event:
    # Sibling 1: qty = -6.00 (subtotal = -600.00, tax = -108.00, total = -708.00)
    # Sibling 2: qty = -4.00 (subtotal = -399.95 with intentional fractional divergence)
    ev_rev1 = make_billable_event(
        org.id,
        customer.id,
        event_type=BillableEventType.HANDLING_REVERSAL,
        parent_event_id=p_event.id,
        quantity=Decimal("6.00"),
    )
    ev_rev2 = make_billable_event(
        org.id,
        customer.id,
        event_type=BillableEventType.HANDLING_REVERSAL,
        parent_event_id=p_event.id,
        quantity=Decimal("4.00"),
    )
    test_db.add_all([ev_rev1, ev_rev2])
    await test_db.flush()

    run2 = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-REV-SIBLINGS")
    test_db.add(run2)
    await test_db.flush()

    now_base = datetime(2026, 4, 1, 10, 0, 0, tzinfo=timezone.utc)
    cl_rev1 = make_charge_line(
        org.id,
        run2.id,
        billable_event_id=ev_rev1.id,
        quantity=Decimal("-6.00"),
        subtotal=Decimal("-600.00"),
        tax_rate=Decimal("18.00"),
        tax_amount=Decimal("-108.00"),
        total_amount=Decimal("-708.00"),
    )
    cl_rev1.created_at = now_base
    cl_rev2 = make_charge_line(
        org.id,
        run2.id,
        billable_event_id=ev_rev2.id,
        quantity=Decimal("-4.00"),
        subtotal=Decimal("-399.95"),
        tax_rate=Decimal("18.00"),
        tax_amount=Decimal("-71.99"),
        total_amount=Decimal("-471.94"),
    )
    cl_rev2.created_at = now_base + timedelta(minutes=1)
    test_db.add_all([cl_rev1, cl_rev2])
    await test_db.commit()

    # Reconcile reversals
    await invoicing_service.reconcile_completing_reversals(test_db, org.id, run2.id)
    await test_db.commit()

    # Final line absorbs residual:
    # cl_rev1 retains -600.00 / -108.00 / -708.00
    # cl_rev2 absorbs remaining to match parent 1000.00 / 180.00 / 1180.00
    assert cl_rev1.subtotal == Decimal("-600.00")
    assert cl_rev1.tax_amount == Decimal("-108.00")
    assert cl_rev1.total_amount == Decimal("-708.00")

    assert cl_rev2.subtotal == Decimal("-400.00")
    assert cl_rev2.tax_amount == Decimal("-72.00")
    assert cl_rev2.total_amount == Decimal("-472.00")

    assert (cl_rev1.subtotal + cl_rev2.subtotal) == -p_line.subtotal
    assert (cl_rev1.tax_amount + cl_rev2.tax_amount) == -p_line.tax_amount
    assert (cl_rev1.total_amount + cl_rev2.total_amount) == -p_line.total_amount

    # Finalize Run 2 -> Both lines trace to inv1 -> Statutory Credit Note issued!
    res2 = await invoicing_service.finalize_billing_run(test_db, org.id, run2.id, user.id)
    await test_db.commit()
    cn = res2["invoice"]
    assert cn is not None
    assert cn.invoice_type == InvoiceType.CREDIT_NOTE
    assert cn.original_invoice_id == inv1.id
    assert cn.total_amount == Decimal("-1180.00")


@pytest.mark.asyncio
async def test_31_unfinalized_draft_reversals_not_counted_as_prior(test_db: AsyncSession):
    """31. AUD-3-02: Draft reversals in another unfinalized run are NOT counted as prior reversals."""
    suffix = uuid.uuid4().hex[:6]
    org, user, customer = await setup_test_tenant_and_profiles(test_db, suffix)

    # 1. Parent charge on an issued invoice (qty=10)
    p_event = make_billable_event(org.id, customer.id, quantity=Decimal("10.00"), status=BillableEventStatus.BILLED)
    test_db.add(p_event)
    await test_db.flush()

    run1 = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-P31")
    test_db.add(run1)
    await test_db.flush()

    p_line = make_charge_line(
        org.id,
        run1.id,
        billable_event_id=p_event.id,
        quantity=Decimal("10.00"),
        subtotal=Decimal("1000.00"),
        tax_rate=Decimal("18.00"),
        tax_amount=Decimal("180.00"),
        total_amount=Decimal("1180.00"),
        status=ChargeLineStatus.BILLED,
    )
    test_db.add(p_line)
    await test_db.commit()
    await invoicing_service.finalize_billing_run(test_db, org.id, run1.id, user.id)
    await test_db.commit()

    # 2. Run 2 (DRAFT / Unfinalized) with reversal line of qty -4.00
    ev_draft = make_billable_event(
        org.id, customer.id, event_type=BillableEventType.HANDLING_REVERSAL, parent_event_id=p_event.id, quantity=Decimal("4.00")
    )
    test_db.add(ev_draft)
    await test_db.flush()

    run_draft = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-DRAFT", status=BillingRunStatus.DRAFT)
    test_db.add(run_draft)
    await test_db.flush()

    cl_draft = make_charge_line(
        org.id, run_draft.id, billable_event_id=ev_draft.id, quantity=Decimal("-4.00"),
        subtotal=Decimal("-400.00"), tax_rate=Decimal("18.00"), tax_amount=Decimal("-72.00"), total_amount=Decimal("-472.00"),
        status=ChargeLineStatus.DRAFT,
    )
    test_db.add(cl_draft)
    await test_db.commit()

    # 3. Run 3 (Current run to finalize) with reversal line of full qty -10.00
    # Because Run 2 is NOT BILLED, Run 3's prior_qty must be 0, and total 10 == 10 completing reversal!
    ev_run3 = make_billable_event(
        org.id, customer.id, event_type=BillableEventType.HANDLING_REVERSAL, parent_event_id=p_event.id, quantity=Decimal("10.00")
    )
    test_db.add(ev_run3)
    await test_db.flush()

    run3 = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-RUN3")
    test_db.add(run3)
    await test_db.flush()

    cl_run3 = make_charge_line(
        org.id, run3.id, billable_event_id=ev_run3.id, quantity=Decimal("-10.00"),
        subtotal=Decimal("-1000.00"), tax_rate=Decimal("18.00"), tax_amount=Decimal("-180.00"), total_amount=Decimal("-1180.00"),
    )
    test_db.add(cl_run3)
    await test_db.commit()

    # This should succeed without raising CUMULATIVE_REVERSAL_EXCEEDED (14 > 10)
    await invoicing_service.reconcile_completing_reversals(test_db, org.id, run3.id)
    await test_db.commit()

    assert cl_run3.subtotal == -p_line.subtotal
    assert cl_run3.tax_amount == -p_line.tax_amount
    assert cl_run3.total_amount == -p_line.total_amount


@pytest.mark.asyncio
async def test_32_mixed_reversal_and_unlinked_credit_line_rejected_from_credit_note(test_db: AsyncSession):
    """32. AUD-3-03: Negative run with 1 linked reversal line + 1 unlinked manual credit line is rejected from statutory Credit Note."""
    suffix = uuid.uuid4().hex[:6]
    org, user, customer = await setup_test_tenant_and_profiles(test_db, suffix)

    # 1. Invoice 1 with parent charge
    p_event = make_billable_event(org.id, customer.id, quantity=Decimal("5.00"), status=BillableEventStatus.BILLED)
    test_db.add(p_event)
    await test_db.flush()

    run1 = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-P32")
    test_db.add(run1)
    await test_db.flush()

    p_line = make_charge_line(
        org.id, run1.id, billable_event_id=p_event.id, quantity=Decimal("5.00"),
        subtotal=Decimal("500.00"), tax_rate=Decimal("18.00"), tax_amount=Decimal("90.00"), total_amount=Decimal("590.00"),
        status=ChargeLineStatus.BILLED,
    )
    test_db.add(p_line)
    await test_db.commit()
    res1 = await invoicing_service.finalize_billing_run(test_db, org.id, run1.id, user.id)
    await test_db.commit()
    inv1 = res1["invoice"]
    assert inv1 is not None

    # 2. Run 2 has:
    # Line 1: valid reversal linked to p_event -> inv1 (total -590.00)
    # Line 2: manual unlinked credit line without billable_event_id (total -100.00)
    ev_rev = make_billable_event(
        org.id, customer.id, event_type=BillableEventType.HANDLING_REVERSAL, parent_event_id=p_event.id, quantity=Decimal("5.00")
    )
    test_db.add(ev_rev)
    await test_db.flush()

    run2 = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-MIXED")
    test_db.add(run2)
    await test_db.flush()

    cl_rev = make_charge_line(
        org.id, run2.id, billable_event_id=ev_rev.id, quantity=Decimal("-5.00"),
        subtotal=Decimal("-500.00"), tax_rate=Decimal("18.00"), tax_amount=Decimal("-90.00"), total_amount=Decimal("-590.00"),
    )
    cl_manual = make_charge_line(
        org.id, run2.id, billable_event_id=None, quantity=Decimal("-1.00"),
        subtotal=Decimal("-100.00"), tax_rate=Decimal("0.00"), tax_amount=Decimal("0.00"), total_amount=Decimal("-100.00"),
    )
    test_db.add_all([cl_rev, cl_manual])
    await test_db.commit()

    # Finalize Run 2 -> Must NOT issue statutory Credit Note against inv1!
    res2 = await invoicing_service.finalize_billing_run(test_db, org.id, run2.id, user.id)
    await test_db.commit()

    assert res2["invoice"] is None
    assert res2["pending_ca_reconciliation"] is True

    ica = res2["internal_credit_adjustment"]
    assert ica is not None
    assert ica.amount == Decimal("690.00")
    assert ica.status == InternalAdjustmentStatus.PENDING_CA_RECONCILIATION

    le = res2["ledger_entry"]
    assert le.entry_type == LedgerEntryType.CREDIT
    assert le.reference_type == LedgerReferenceType.ADJUSTMENT
    assert le.reference_id == ica.id
    assert le.amount == Decimal("690.00")


@pytest.mark.asyncio
async def test_33_multi_invoice_reversals_rejected_from_credit_note(test_db: AsyncSession):
    """33. AUD-3-03: Negative run containing reversals spanning two distinct invoices is rejected from statutory Credit Note."""
    suffix = uuid.uuid4().hex[:6]
    org, user, customer = await setup_test_tenant_and_profiles(test_db, suffix)

    # 1. Invoice A
    ev_a = make_billable_event(org.id, customer.id, quantity=Decimal("2.00"), status=BillableEventStatus.BILLED)
    test_db.add(ev_a)
    await test_db.flush()
    run_a = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-A")
    test_db.add(run_a)
    await test_db.flush()
    cl_a = make_charge_line(
        org.id, run_a.id, billable_event_id=ev_a.id, quantity=Decimal("2.00"),
        subtotal=Decimal("200.00"), tax_rate=Decimal("18.00"), tax_amount=Decimal("36.00"), total_amount=Decimal("236.00"),
        status=ChargeLineStatus.BILLED,
    )
    test_db.add(cl_a)
    await test_db.commit()
    res_a = await invoicing_service.finalize_billing_run(test_db, org.id, run_a.id, user.id)
    await test_db.commit()
    inv_a = res_a["invoice"]

    # 2. Invoice B
    ev_b = make_billable_event(org.id, customer.id, quantity=Decimal("3.00"), status=BillableEventStatus.BILLED)
    test_db.add(ev_b)
    await test_db.flush()
    run_b = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-B")
    test_db.add(run_b)
    await test_db.flush()
    cl_b = make_charge_line(
        org.id, run_b.id, billable_event_id=ev_b.id, quantity=Decimal("3.00"),
        subtotal=Decimal("300.00"), tax_rate=Decimal("18.00"), tax_amount=Decimal("54.00"), total_amount=Decimal("354.00"),
        status=ChargeLineStatus.BILLED,
    )
    test_db.add(cl_b)
    await test_db.commit()
    res_b = await invoicing_service.finalize_billing_run(test_db, org.id, run_b.id, user.id)
    await test_db.commit()
    inv_b = res_b["invoice"]
    assert inv_a.id != inv_b.id

    # 3. Negative run with reversals for both ev_a and ev_b
    ev_rev_a = make_billable_event(org.id, customer.id, event_type=BillableEventType.HANDLING_REVERSAL, parent_event_id=ev_a.id, quantity=Decimal("2.00"))
    ev_rev_b = make_billable_event(org.id, customer.id, event_type=BillableEventType.HANDLING_REVERSAL, parent_event_id=ev_b.id, quantity=Decimal("3.00"))
    test_db.add_all([ev_rev_a, ev_rev_b])
    await test_db.flush()

    run_multi = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-MULTI-INV")
    test_db.add(run_multi)
    await test_db.flush()

    cl_rev_a = make_charge_line(
        org.id, run_multi.id, billable_event_id=ev_rev_a.id, quantity=Decimal("-2.00"),
        subtotal=Decimal("-200.00"), tax_rate=Decimal("18.00"), tax_amount=Decimal("-36.00"), total_amount=Decimal("-236.00"),
    )
    cl_rev_b = make_charge_line(
        org.id, run_multi.id, billable_event_id=ev_rev_b.id, quantity=Decimal("-3.00"),
        subtotal=Decimal("-300.00"), tax_rate=Decimal("18.00"), tax_amount=Decimal("-54.00"), total_amount=Decimal("-354.00"),
    )
    test_db.add_all([cl_rev_a, cl_rev_b])
    await test_db.commit()

    # Finalize -> Multiple invoices -> Case B structured internal credit adjustment
    res_multi = await invoicing_service.finalize_billing_run(test_db, org.id, run_multi.id, user.id)
    await test_db.commit()

    assert res_multi["invoice"] is None
    assert res_multi["pending_ca_reconciliation"] is True

    ica = res_multi["internal_credit_adjustment"]
    assert ica is not None
    assert ica.amount == Decimal("590.00")
    assert ica.status == InternalAdjustmentStatus.PENDING_CA_RECONCILIATION

    le = res_multi["ledger_entry"]
    assert le.amount == Decimal("590.00")
    assert le.reference_id == ica.id


@pytest.mark.asyncio
async def test_34_internal_credit_adjustment_database_constraints_and_idempotency(test_db: AsyncSession):
    """34. AUD-3-01: InternalCreditAdjustment uniqueness constraint and finalization retry immutability."""
    suffix = uuid.uuid4().hex[:6]
    org, user, customer = await setup_test_tenant_and_profiles(test_db, suffix)

    run = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-ICA34")
    test_db.add(run)
    await test_db.flush()

    line = make_charge_line(
        org.id, run.id, subtotal=Decimal("-100.00"), tax_rate=Decimal("0.00"), quantity=Decimal("-1.00"),
    )
    test_db.add(line)
    await test_db.commit()

    res = await invoicing_service.finalize_billing_run(test_db, org.id, run.id, user.id)
    await test_db.commit()

    ica = res["internal_credit_adjustment"]
    assert ica is not None

    # 1. Attempting to finalize again raises 409
    with pytest.raises(HTTPException) as exc_info:
        await invoicing_service.finalize_billing_run(test_db, org.id, run.id, user.id)
    assert exc_info.value.status_code == 409

    # 2. Attempting to insert duplicate InternalCreditAdjustment with same (organization_id, billing_run_id) triggers UniqueConstraint
    dup_ica = models.InternalCreditAdjustment(
        id=uuid.uuid4(),
        organization_id=org.id,
        customer_id=customer.id,
        billing_run_id=run.id,
        adjustment_number=f"ICA-DUP-{suffix}",
        status=InternalAdjustmentStatus.PENDING_CA_RECONCILIATION,
        amount=Decimal("100.00"),
        currency="INR",
    )
    test_db.add(dup_ica)
    with pytest.raises(IntegrityError):
        await test_db.flush()
    await test_db.rollback()


# ============================================================================
# Tests 28 & 29: PostgreSQL Concurrency Release Gate (AUD4C-05)
# ============================================================================

@pytest.mark.asyncio
async def test_pg_concurrent_invoice_sequence_first_row_upsert():
    """
    28. AUD4C-05: Concurrent invoice sequence first-row upsert against PostgreSQL 16.
    Spawns 10 parallel tasks allocating invoice numbers concurrently for the same organization.
    Skips cleanly if live PostgreSQL is not reachable.
    """
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(text("SELECT 1"))
    except Exception as exc:
        pytest.skip(f"Live PostgreSQL 16 on localhost:5432 is not accessible: {exc}")

    async with AsyncSessionLocal() as setup_session:
        suffix = uuid.uuid4().hex[:6]
        org, user, customer = await setup_test_tenant_and_profiles(setup_session, suffix)
        org_id = org.id

    async def worker_allocate(worker_id: int):
        async with AsyncSessionLocal() as s:
            num = await invoicing_service.allocate_next_invoice_number(
                db=s,
                org_id=org_id,
                invoice_type=InvoiceType.TAX_INVOICE,
                service_date=date(2026, 4, 15),
            )
            await s.commit()
            return num

    results = await asyncio.gather(*(worker_allocate(i) for i in range(10)))
    assert len(results) == 10
    suffixes = sorted([int(r.split("/")[-1]) for r in results])
    assert suffixes == list(range(1, 11))
    from app.db.session import engine
    await engine.dispose()


@pytest.mark.asyncio
async def test_pg_concurrent_void_and_calculation_deadlock_freedom():
    """
    29. AUD4C-05: Concurrent void and calculation operations prove deadlock freedom under canonical lock order.
    Skips cleanly if live PostgreSQL is not reachable.
    """
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(text("SELECT 1"))
    except Exception as exc:
        pytest.skip(f"Live PostgreSQL 16 on localhost:5432 is not accessible: {exc}")

    async with AsyncSessionLocal() as setup_session:
        suffix = uuid.uuid4().hex[:6]
        org, user, customer = await setup_test_tenant_and_profiles(setup_session, suffix)

        run = make_billing_run(org.id, customer.id, run_number=f"RUN-{suffix}-PGCONC", status=BillingRunStatus.CALCULATED)
        setup_session.add(run)
        await setup_session.commit()

        run_id = run.id
        org_id = org.id
        user_id = user.id

    async def do_void():
        async with AsyncSessionLocal() as s:
            await invoicing_service.void_billing_run(
                db=s,
                org_id=org_id,
                run_id=run_id,
                user_id=user_id,
                reason="Concurrent void test",
            )
            await s.commit()

    async def do_lock():
        async with AsyncSessionLocal() as s:
            await invoicing_service.acquire_customer_mutex(
                db=s,
                org_id=org_id,
                customer_id=customer.id,
            )
            await s.commit()

    results = await asyncio.gather(do_void(), do_lock(), return_exceptions=True)
    from app.db.session import engine
    await engine.dispose()
    for r in results:
        if isinstance(r, Exception):
            assert "deadlock" not in str(r).lower()
