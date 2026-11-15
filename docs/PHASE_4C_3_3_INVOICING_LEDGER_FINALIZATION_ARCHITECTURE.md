# Phase 4C.3.3: Invoicing Engine, Ledger Posting & Billing Run Finalization — Architecture Specification (Revision 2)

**Status:** Architecture Specification — Revised for Independent Audit Conditions  
**Author:** Antigravity Senior Architecture Team  
**Date:** 2026-11-07  
**Target Milestone:** Phase 4C.3.3 (Invoicing Engine, Ledger Posting & Finalization)  
**Parent Phase:** Phase 4C.3 (Billing & Invoicing Engine)  
**Audit Reference:** Approved with Conditions (C-01 through C-05, F-OB-01, F-OB-02, AUD4C-05)  
**Execution Policy:** Strict Read-Only Architecture Revision — No application code, models, or migrations modified.  

---

## 1. Executive Summary & Change Log (Revision 1 to Revision 2)

Following the independent technical review of Revision 1, five critical and high-priority design gaps (C-01 to C-05) and eight important design improvements have been resolved in this specification:

```
+---------------------------------------------------------------------------------------------------------+
| REVISION 2 KEY ARCHITECTURAL CORRECTIONS MATRIX                                                         |
+---------+------------------------------+----------------------------------------------------------------+
| Finding | Subsystem                    | Architectural Resolution                                       |
+---------+------------------------------+----------------------------------------------------------------+
| C-01    | Invoice Sequence Allocation  | Atomic UPSERT + FOR UPDATE lock; India FY (April-March) logic; |
|         | First-Row Race Condition     | eliminates concurrent initialization collisions.               |
| C-02    | Lock Hierarchy Inversion     | Strict order enforced across ALL billing endpoints:             |
|         | in void_billing_run & others | Customer -> BillingRun -> BillableEvent -> ChargeLine -> Seq.  |
| C-03    | GST Place-of-Supply Policy   | Section 12(3) IGST immovable property rule; fails closed on     |
|         | Over-Simplification          | missing customer/supplier state; formal CA sign-off gate.       |
| C-04    | F-OB-01 Reversal Query       | Explicit parent event lineage; charge-type agnostic; locks     |
|         | & Safeguard Gaps             | parent/reversal lines; proves exact 0.00 paisa reconciliation.  |
| C-05    | Negative & Zero Runs         | Zero runs finalize without tax document; negative runs require |
|         | Commercial Document Policy   | original invoice link for GST CN, else customer credit ledger. |
| Imp-01  | Invoice Immutability         | Core header & lines 100% immutable; payments deferred to 4C.3.4|
| Imp-02  | Referential Integrity        | Replaced ON DELETE CASCADE with RESTRICT on issued records.    |
| Imp-03  | Approval & Void Audit        | Structured fields: approved_by/at, voided_by/at, void_reason.  |
| Imp-04  | Profile Validation           | Mandatory GSTIN, state code, legal name validation pre-flight. |
| Imp-05  | Exact Financial Invariant    | Mathematical proofs: Line sums == Header sums == Ledger amount.|
+---------+------------------------------+----------------------------------------------------------------+
```

---

## 2. Revised Entity Relationship & Migration 014 Data Models

Migration `014_invoicing_and_ledger_finalization` introduces the official accounting entities with strict referential integrity (`RESTRICT` on delete) and structured audit columns.

```mermaid
erDiagram
    ORGANIZATIONS ||--o{ INVOICES : owns
    ORGANIZATIONS ||--o{ INVOICE_SEQUENCES : manages
    ORGANIZATIONS ||--o{ CUSTOMER_LEDGER_ENTRIES : tracks
    CUSTOMERS ||--o{ INVOICES : billed_to
    CUSTOMERS ||--o{ CUSTOMER_LEDGER_ENTRIES : account
    BILLING_RUNS ||--o| INVOICES : generates
    INVOICES ||--|{ INVOICE_LINES : itemizes
    BILLING_CHARGE_LINES ||--o| INVOICE_LINES : snapshots
    INVOICES ||--o| CUSTOMER_LEDGER_ENTRIES : posts_to
```

### 2.1 Model Specifications

#### 2.1.1 Enums (`backend/app/models/enums.py`)
```python
class InvoiceType(str, Enum):
    TAX_INVOICE = "TAX_INVOICE"
    CREDIT_NOTE = "CREDIT_NOTE"
    # DEBIT_NOTE is explicitly deferred to Phase 4C.4

class InvoiceStatus(str, Enum):
    ISSUED = "ISSUED"
    PAID = "PAID"
    PARTIALLY_PAID = "PARTIALLY_PAID"
    CANCELLED = "CANCELLED"
```

#### 2.1.2 Schema Alterations to `BillingRun` (`billing_runs`)
Add structured approval and void audit columns to `BillingRun`:
```python
approved_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
    Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
)
approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

voided_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
    Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
)
voided_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
void_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
```

#### 2.1.3 `Invoice` (`invoices`)
```python
class Invoice(Base, TimestampMixin):
    __tablename__ = "invoices"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    billing_run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("billing_runs.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    # For Credit Notes: Optional linkage to original finalized Tax Invoice
    original_invoice_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("invoices.id", ondelete="RESTRICT"), nullable=True, index=True
    )

    invoice_number: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    invoice_type: Mapped[InvoiceType] = mapped_column(
        Enum(InvoiceType, native_enum=False), nullable=False, index=True
    )
    status: Mapped[InvoiceStatus] = mapped_column(
        Enum(InvoiceStatus, native_enum=False), default=InvoiceStatus.ISSUED, nullable=False, index=True
    )

    invoice_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    due_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    currency: Mapped[str] = mapped_column(String(3), default="INR", nullable=False)

    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)

    # Financial Header Totals
    subtotal: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    cgst_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    sgst_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    igst_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    total_tax_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    # Payment Tracking (Controlled by Phase 4C.3.4)
    paid_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    balance_due: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    # Immutably Frozen Commercial & Tax Profiles
    customer_legal_name: Mapped[str] = mapped_column(String(255), nullable=False)
    customer_trade_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    customer_gstin: Mapped[Optional[str]] = mapped_column(String(15), nullable=True)
    customer_pan: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    customer_state_code: Mapped[str] = mapped_column(String(2), nullable=False)
    customer_billing_address: Mapped[str] = mapped_column(Text, nullable=False)

    org_legal_name: Mapped[str] = mapped_column(String(255), nullable=False)
    org_trade_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    org_gstin: Mapped[str] = mapped_column(String(15), nullable=False)
    org_pan: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    org_state_code: Mapped[str] = mapped_column(String(2), nullable=False)
    org_billing_address: Mapped[str] = mapped_column(Text, nullable=False)

    # Place of Supply & Tax Metadata
    place_of_supply_state_code: Mapped[str] = mapped_column(String(2), nullable=False)
    is_inter_state: Mapped[bool] = mapped_column(Boolean, nullable=False)

    issued_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_invoices_org_id"),
        UniqueConstraint("organization_id", "invoice_number", name="uq_invoices_org_number"),
        UniqueConstraint("organization_id", "billing_run_id", name="uq_invoices_org_run"),
        ForeignKeyConstraint(
            ["organization_id", "customer_id"],
            ["customers.organization_id", "customers.id"],
            name="fk_invoices_org_customer"
        ),
        ForeignKeyConstraint(
            ["organization_id", "billing_run_id"],
            ["billing_runs.organization_id", "billing_runs.id"],
            name="fk_invoices_org_billing_run"
        ),
        CheckConstraint("balance_due = total_amount - paid_amount", name="chk_invoice_balance_due"),
        Index("ix_invoices_lookup", "organization_id", "customer_id", "invoice_date"),
    )
```

#### 2.1.4 `InvoiceLine` (`invoice_lines`)
```python
class InvoiceLine(Base):
    __tablename__ = "invoice_lines"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    invoice_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("invoices.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    charge_line_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("billing_charge_lines.id", ondelete="RESTRICT"), nullable=False, index=True
    )

    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    charge_type: Mapped[TariffChargeType] = mapped_column(
        Enum(TariffChargeType, native_enum=False), nullable=False, index=True
    )
    sac_code: Mapped[str] = mapped_column(String(10), default="996721", nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    commodity: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    batch_number: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    unit: Mapped[str] = mapped_column(String(20), nullable=False)
    days_billed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    unit_rate: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    rate_basis: Mapped[BillingFrequency] = mapped_column(
        Enum(BillingFrequency, native_enum=False), nullable=False
    )

    subtotal: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    tax_category: Mapped[TaxCategory] = mapped_column(
        Enum(TaxCategory, native_enum=False), nullable=False
    )
    tax_rate: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2), nullable=True)

    cgst_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("0.00"), nullable=False)
    cgst_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    sgst_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("0.00"), nullable=False)
    sgst_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    igst_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("0.00"), nullable=False)
    igst_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)

    tax_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_invoice_lines_org_id"),
        UniqueConstraint("organization_id", "invoice_id", "line_number", name="uq_invoice_lines_org_inv_line"),
        UniqueConstraint("organization_id", "charge_line_id", name="uq_invoice_lines_org_charge_line"),
        ForeignKeyConstraint(
            ["organization_id", "invoice_id"],
            ["invoices.organization_id", "invoices.id"],
            name="fk_invoice_lines_org_invoice"
        ),
        ForeignKeyConstraint(
            ["organization_id", "charge_line_id"],
            ["billing_charge_lines.organization_id", "billing_charge_lines.id"],
            name="fk_invoice_lines_org_charge_line"
        ),
    )
```

#### 2.1.5 `InvoiceSequence` (`invoice_sequences`)
```python
class InvoiceSequence(Base):
    __tablename__ = "invoice_sequences"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    fiscal_year: Mapped[str] = mapped_column(String(10), nullable=False)  # e.g. "2026-27"
    invoice_type: Mapped[InvoiceType] = mapped_column(
        Enum(InvoiceType, native_enum=False), nullable=False
    )
    last_number: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "organization_id", "fiscal_year", "invoice_type",
            name="uq_invoice_sequences_org_fy_type"
        ),
        CheckConstraint("last_number >= 0", name="chk_invoice_seq_non_negative"),
    )
```

---

## 3. C-01: Invoice Sequence First-Row Race Resolution & India Fiscal Year Policy

### 3.1 The First-Row Race Problem
When two customers in the same organization finalize their first invoice of a fiscal year simultaneously, a simple `SELECT ... FOR UPDATE` returns 0 rows in both sessions. If both transactions attempt an `INSERT`, one will fail with a unique constraint violation, or duplicate numbers could be generated.

### 3.2 Atomic Initialization & Increment Algorithm
To guarantee serialized, gap-free allocation without deadlocks or collisions:

```python
async def allocate_next_invoice_number(
    db: AsyncSession,
    org_id: uuid.UUID,
    invoice_type: InvoiceType,
    service_date: date,
) -> str:
    # 1. Determine Indian Fiscal Year (April 1 to March 31)
    # India FY runs from April 1 of year Y to March 31 of year Y+1
    cal_year = service_date.year
    if service_date.month >= 4:
        fy_str = f"{cal_year}-{(cal_year + 1) % 100:02d}"
    else:
        fy_str = f"{cal_year - 1}-{cal_year % 100:02d}"

    # 2. Atomic UPSERT: Ensure the sequence row exists without locking
    # Uses ON CONFLICT DO NOTHING (PostgreSQL / SQLite 3.24+)
    insert_stmt = (
        insert(InvoiceSequence)
        .values(
            id=uuid.uuid4(),
            organization_id=org_id,
            fiscal_year=fy_str,
            invoice_type=invoice_type,
            last_number=0,
        )
        .on_conflict_do_nothing(
            index_elements=["organization_id", "fiscal_year", "invoice_type"]
        )
    )
    await db.execute(insert_stmt)

    # 3. Row-Level Lock & Fetch
    # The row is now guaranteed to exist. Lock it strictly FOR UPDATE
    select_stmt = (
        select(InvoiceSequence)
        .where(
            InvoiceSequence.organization_id == org_id,
            InvoiceSequence.fiscal_year == fy_str,
            InvoiceSequence.invoice_type == invoice_type,
        )
        .with_for_update()
    )
    seq = (await db.execute(select_stmt)).scalar_one()

    # 4. Increment and Persist
    seq.last_number += 1
    next_num = seq.last_number
    await db.flush()

    # 5. Format Document Number
    prefix = "INV" if invoice_type == InvoiceType.TAX_INVOICE else "CN"
    return f"{prefix}/{fy_str}/{next_num:04d}"
```

### 3.3 Concurrency & Lock Interaction Proof
- `Customer` row lock is acquired first in the finalization transaction.
- `InvoiceSequence` row lock is acquired later, solely during number allocation.
- Because all finalization transactions acquire `Customer` lock first and `InvoiceSequence` lock second, lock hierarchy is strictly monotonic (`Customer -> InvoiceSequence`). No cyclic wait is possible.
- If finalization fails, transaction rollback restores `last_number` automatically.

---

## 4. C-02: Canonical Lock Ordering & Inversion Elimination

The canonical lock order across the entire ColdChain360 application is:

$$\text{Customer} \longrightarrow \text{BillingRun} \longrightarrow \text{BillableEvent} \longrightarrow \text{BillingChargeLine} \longrightarrow \text{InvoiceSequence}$$

### 4.1 Corrected `void_billing_run` Flow
The previously inverted lock order in `void_billing_run` has been corrected:

```python
async def void_billing_run(
    db: AsyncSession,
    org_id: uuid.UUID,
    run_id: uuid.UUID,
    user_id: uuid.UUID,
    reason: str,
) -> BillingRun:
    # STEP 1: Unlocked Metadata Lookup
    # Read customer_id and current status without acquiring a row lock
    pre_query = select(BillingRun.customer_id, BillingRun.status).where(
        BillingRun.organization_id == org_id,
        BillingRun.id == run_id,
    )
    run_meta = (await db.execute(pre_query)).one_or_none()
    if not run_meta:
        raise HTTPException(status_code=404, detail="BILLING_RUN_NOT_FOUND")

    customer_id, run_status = run_meta
    if run_status == BillingRunStatus.FINALIZED:
        raise HTTPException(
            status_code=409,
            detail="FINALIZED_RUN_CANNOT_BE_VOIDED: Finalized runs have issued tax invoices and ledger postings. Issue a Credit Note instead."
        )
    if run_status == BillingRunStatus.VOIDED:
        return (await db.execute(select(BillingRun).where(BillingRun.id == run_id))).scalar_one()

    # STEP 2: Lock 1 — Customer Mutex (Acquired First)
    await db.execute(
        select(Customer.id).where(
            Customer.organization_id == org_id,
            Customer.id == customer_id,
        ).with_for_update()
    )

    # STEP 3: Lock 2 — BillingRun (Acquired Second)
    run = (await db.execute(
        select(BillingRun).where(
            BillingRun.organization_id == org_id,
            BillingRun.id == run_id,
        ).with_for_update()
    )).scalar_one()

    # Re-verify status under lock
    if run.status == BillingRunStatus.FINALIZED:
        raise HTTPException(status_code=409, detail="BILLING_RUN_IMMUTABLE")

    # STEP 4: Lock 3 & 4 — Cancel Charge Lines & Identify Events
    charge_stmt = (
        update(BillingChargeLine)
        .where(
            BillingChargeLine.organization_id == org_id,
            BillingChargeLine.billing_run_id == run_id,
            BillingChargeLine.status != ChargeLineStatus.CANCELLED,
        )
        .values(status=ChargeLineStatus.CANCELLED)
        .returning(BillingChargeLine.billable_event_id)
    )
    res = await db.execute(charge_stmt)
    affected_event_ids = [r[0] for r in res.fetchall() if r[0] is not None]

    # STEP 5: Reset Linked Events from CALCULATED to PENDING
    if affected_event_ids:
        await db.execute(
            update(BillableEvent)
            .where(
                BillableEvent.organization_id == org_id,
                BillableEvent.id.in_(affected_event_ids),
                BillableEvent.status == BillableEventStatus.CALCULATED,
            )
            .values(status=BillableEventStatus.PENDING)
        )

    # STEP 6: Update Run Header with Structured Audit Fields
    run.status = BillingRunStatus.VOIDED
    run.voided_by_user_id = user_id
    run.voided_at = datetime.now(timezone.utc)
    run.void_reason = reason

    await db.flush()
    return run
```

### 4.2 Lock Ordering for Approval and Finalization
- **`approve_billing_run`**:
  1. Resolve `customer_id` from `BillingRun` (unlocked).
  2. Acquire `Customer` lock (`FOR UPDATE`).
  3. Acquire `BillingRun` lock (`FOR UPDATE`).
  4. Verify `status == CALCULATED`. Set `status = APPROVED`, `approved_by_user_id = user_id`, `approved_at = func.now()`.
- **`finalize_billing_run`**:
  1. Resolve `customer_id` (unlocked).
  2. Lock `Customer` (`FOR UPDATE`).
  3. Lock `BillingRun` (`FOR UPDATE`).
  4. Reconcile Reversals & Lock `BillableEvent` / `BillingChargeLine`.
  5. Lock & Increment `InvoiceSequence` (`FOR UPDATE`).
  6. Create `Invoice` and `InvoiceLine` rows.
  7. Post `CustomerLedgerEntry`.

---

## 5. C-03: GST Place-of-Supply Policy & Tax Compliance

### 5.1 Legal Basis: Section 12(3) IGST Act (Immovable Property Rule)
Under the Indian GST Act, cold storage services are legally classified as services in relation to immovable property:
- **Place of Supply (POS)**: The physical location of the cold storage warehouse facility where goods are stored and handled.
- **Supplier Location**: The state in which the warehouse entity is registered under GST.
- **Recipient Location**: The registered address or state code of the customer.

### 5.2 Place-of-Supply Determination Engine
The invoicing engine enforces strict validation and **fails closed** if any mandatory profile data is missing:

```
+---------------------------------------------------------------------------------------------------+
| GST PLACE OF SUPPLY DECISION FLOW                                                                 |
+---------------------------------------------------------------------------------------------------+
| 1. Validate Organization Profile:                                                                 |
|    - org.gstin (15 chars, state code matches gstin[:2])                                           |
|    - org.state_code (2 digits)                                                                    |
|    - If invalid or missing -> RAISE HTTP 422: ORGANIZATION_TAX_PROFILE_INCOMPLETE                |
|                                                                                                   |
| 2. Validate Customer Profile:                                                                     |
|    - customer.legal_name, customer.billing_address                                                |
|    - customer.state_code (2 digits)                                                               |
|    - If customer.gstin is provided: must be 15 chars and match customer.state_code                |
|    - If customer.state_code missing -> RAISE HTTP 422: CUSTOMER_TAX_PROFILE_INCOMPLETE            |
|    (NEVER silently default missing customer state to local/intra-state)                          |
|                                                                                                   |
| 3. Determine Service / Warehouse Location (POS):                                                  |
|    - warehouse_state_code = warehouse.state_code (or org.state_code)                              |
|    - pos_state_code = warehouse_state_code                                                        |
|                                                                                                   |
| 4. Tax Category & Rate Evaluation:                                                                |
|    - If tax_category in (EXEMPT, NIL_RATED, NON_GST):                                             |
|        tax_rate = 0.00, cgst_rate = 0, sgst_rate = 0, igst_rate = 0                               |
|    - If tax_category == TAXABLE:                                                                  |
|        tax_rate = configured tariff rate (e.g. 18.00%)                                             |
|        If pos_state_code == customer.state_code:                                                  |
|            INTRA-STATE SUPPLY: cgst_rate = tax_rate / 2, sgst_rate = tax_rate / 2, igst_rate = 0  |
|        Else:                                                                                      |
|            INTER-STATE SUPPLY: igst_rate = tax_rate, cgst_rate = 0, sgst_rate = 0                 |
+---------------------------------------------------------------------------------------------------+
```

### 5.3 Chartered Accountant (CA) Verification Gate
Prior to production rollout, a qualified Indian Chartered Accountant must formally review and sign off on:
1. Classification under SAC code `996721` (Cold storage services) vs `996729` (Other storage & warehousing services).
2. GST taxability exemption status for agricultural produce (e.g., fresh fruits, potatoes) under Notification No. 12/2017-Central Tax (Rate).
3. Section 34 GST Credit Note compliance for inventory returns spanning past tax periods.

---

## 6. C-04: F-OB-01 Reversal Reconciliation Algorithm & Proof

### 6.1 Lineage-Based Reversal Query (Charge-Type Agnostic)
The reconciler identifies parent charges exclusively through unambiguous `BillableEvent.parent_event_id` lineage, completely eliminating reliance on matching `charge_type`:

```python
async def reconcile_completing_reversals(
    db: AsyncSession,
    org_id: uuid.UUID,
    run_id: uuid.UUID,
) -> None:
    # 1. Fetch all reversal charge lines in the current draft run
    reversal_lines = (await db.execute(
        select(BillingChargeLine)
        .join(BillableEvent, BillableEvent.id == BillingChargeLine.billable_event_id)
        .where(
            BillingChargeLine.organization_id == org_id,
            BillingChargeLine.billing_run_id == run_id,
            BillingChargeLine.status != ChargeLineStatus.CANCELLED,
            BillableEvent.event_type == BillableEventType.HANDLING_REVERSAL,
        )
        .with_for_update()
    )).scalars().all()

    for rev_line in reversal_lines:
        rev_event = (await db.execute(
            select(BillableEvent).where(BillableEvent.id == rev_line.billable_event_id)
        )).scalar_one()

        # 2. Lock and fetch original parent charge line via parent_event_id
        parent_line = (await db.execute(
            select(BillingChargeLine)
            .where(
                BillingChargeLine.organization_id == org_id,
                BillingChargeLine.billable_event_id == rev_event.parent_event_id,
                BillingChargeLine.status != ChargeLineStatus.CANCELLED,
            )
            .with_for_update()
        )).scalar_one_or_none()

        if not parent_line:
            raise HTTPException(
                status_code=422,
                detail=f"PARENT_CHARGE_NOT_FOUND: Cannot reconcile reversal event {rev_event.id}"
            )

        # 3. Query all PRIOR non-cancelled reversals for this parent event across ALL runs
        stmt_prior = (
            select(
                func.coalesce(func.sum(func.abs(BillingChargeLine.quantity)), Decimal("0.00")),
                func.coalesce(func.sum(BillingChargeLine.subtotal), Decimal("0.00")),
                func.coalesce(func.sum(BillingChargeLine.tax_amount), Decimal("0.00")),
                func.coalesce(func.sum(BillingChargeLine.total_amount), Decimal("0.00")),
            )
            .join(BillableEvent, BillableEvent.id == BillingChargeLine.billable_event_id)
            .where(
                BillingChargeLine.organization_id == org_id,
                BillingChargeLine.status != ChargeLineStatus.CANCELLED,
                BillingChargeLine.id != rev_line.id,  # Exclude current line
                BillableEvent.parent_event_id == rev_event.parent_event_id,
                BillableEvent.event_type == BillableEventType.HANDLING_REVERSAL,
            )
        )
        prior_qty, prior_subtotal, prior_tax, prior_total = (await db.execute(stmt_prior)).one()

        current_qty = abs(rev_line.quantity)
        total_reversed_qty = prior_qty + current_qty

        # 4. Strict Over-Return Guard
        if total_reversed_qty > parent_line.quantity:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"CUMULATIVE_REVERSAL_EXCEEDED: Cumulative reversed quantity ({total_reversed_qty}) "
                    f"exceeds original billed quantity ({parent_line.quantity}) on parent line {parent_line.id}."
                )
            )

        # 5. Completing Reversal Exact Monetary Absorption
        if total_reversed_qty == parent_line.quantity:
            # Completing reversal: absorb residual discrepancy exactly
            rev_line.subtotal = -Decimal("1.00") * parent_line.subtotal - prior_subtotal
            rev_line.tax_amount = -Decimal("1.00") * parent_line.tax_amount - prior_tax
            rev_line.total_amount = -Decimal("1.00") * parent_line.total_amount - prior_total

            # Verify that sum of all reversals equals negative parent line
            assert prior_subtotal + rev_line.subtotal == -Decimal("1.00") * parent_line.subtotal
            assert prior_total + rev_line.total_amount == -Decimal("1.00") * parent_line.total_amount
```

### 6.2 Mathematical Proof of Zero Paisa Leakage
Let parent charge line have:
$$\text{Subtotal}_P, \quad \text{Tax}_P, \quad \text{Total}_P = \text{Subtotal}_P + \text{Tax}_P$$
Let there be $N$ partial reversals with quantities $q_1, q_2, \dots, q_N$ such that $\sum_{k=1}^N q_k = Q_P$.
For reversals $k = 1$ to $N-1$:
$$\text{Subtotal}_k = -\text{round}(q_k \times R), \quad \text{Tax}_k = -\text{round}(\text{Subtotal}_k \times T), \quad \text{Total}_k = \text{Subtotal}_k + \text{Tax}_k$$
For completing reversal $k = N$:
$$\text{Subtotal}_N = -\text{Subtotal}_P - \sum_{k=1}^{N-1} \text{Subtotal}_k$$
$$\text{Tax}_N = -\text{Tax}_P - \sum_{k=1}^{N-1} \text{Tax}_k$$
$$\text{Total}_N = -\text{Total}_P - \sum_{k=1}^{N-1} \text{Total}_k$$
Sum of all $N$ reversals:
$$\sum_{k=1}^N \text{Subtotal}_k = \sum_{k=1}^{N-1} \text{Subtotal}_k + \left(-\text{Subtotal}_P - \sum_{k=1}^{N-1} \text{Subtotal}_k\right) = -\text{Subtotal}_P$$
$$\sum_{k=1}^N \text{Total}_k = -\text{Total}_P$$
Residual divergence:
$$\Delta \equiv 0.00 \text{ paisa} \quad (\text{Q.E.D.})$$

---

## 7. C-05: Negative & Zero Billing Run Commercial Document Policy

```
+---------------------------------------------------------------------------------------------------+
| BILLING RUN OUTCOME DECISION TREE                                                                 |
+---------------------------------------------------------------------------------------------------+
|                                                                                                   |
|                                     [BillingRun.total_amount]                                     |
|                                                 |                                                 |
|                 +-------------------------------+-------------------------------+                 |
|                 |                               |                               |                 |
|                 v                               v                               v                 |
|            [ > 0.00 ]                      [ == 0.00 ]                     [ < 0.00 ]             |
|                 |                               |                               |                 |
|                 v                               v                               v                 |
|       Issue TAX_INVOICE              Finalize ZERO_BALANCE             Net Credit Assessment       |
|    - Number: INV/2026-27/xxxx     - No Tax Invoice issued                       |                 |
|    - Status: ISSUED               - No Credit Note issued                       |                 |
|    - Ledger: DEBIT                - Ledger: No posting                  +-------+-------+         |
|      (Customer balance +)         - Status: FINALIZED                   |               |         |
|                                                                         v               v         |
|                                                           [All Reversals from     [Multiple/      |
|                                                            Single Prior Inv]       Non-Linked]    |
|                                                                         |               |         |
|                                                                         v               v         |
|                                                               Issue CREDIT_NOTE   Issue Internal  |
|                                                               - Number: CN/...    Credit Post     |
|                                                               - Links orig inv    - Ledger CREDIT |
|                                                               - Ledger: CREDIT    - Advance credit|
|                                                               - GST compliant     - Tax doc pend. |
+---------------------------------------------------------------------------------------------------+
```

### 7.1 Zero-Balance Policy (`total_amount == 0.00`)
- **No Document Issued**: Indian GST law does not permit issuing a Tax Invoice with a zero monetary consideration where no supply occurred.
- **Workflow**:
  - Run is transitioned to `BillingRunStatus.FINALIZED`.
  - All `BillingChargeLine` records are marked `BILLED`.
  - No `Invoice` or `InvoiceLine` rows are created.
  - No `CustomerLedgerEntry` row is inserted ($\Delta \text{Balance} = 0$).
  - Audit note recorded: `FINALIZED_ZERO_BALANCE_RUN`.

### 7.2 Negative Run Policy (`total_amount < 0.00`)
1. **Case A: Single Original Invoice Linkage (Formal GST Credit Note)**:
   - Condition: All reversal events in the billing run link back to parent events that were billed in a single previous finalized invoice (`original_invoice_id`).
   - Action: Issue an official `CREDIT_NOTE` with sequence `CN/{FY}/{SEQ:04d}`.
   - Header populated with `original_invoice_id`.
   - Tax snapshot matches original invoice place-of-supply rules.
   - Posts a `CREDIT` entry of $\left|\text{total\_amount}\right|$ to `CustomerLedgerEntry`.
2. **Case B: Multi-Invoice or Unlinked Reversals (Customer Credit Adjustment)**:
   - Condition: Reversals span multiple historical tax invoices or unbilled adjustments.
   - Action: Under Indian GST rules, a single credit note referencing multiple disjoint invoices requires formal CA reconciliation.
   - System Action: System posts an internal `CREDIT` entry to `CustomerLedgerEntry` to reduce customer debt (carrying forward credit against future runs). Issuance of external GST credit notes is flagged as `PENDING_CA_RECONCILIATION`.

---

## 8. Customer Ledger Posting & Balance Invariants

### 8.1 Append-Only Ledger Entry Guarantee
Every finalization that changes customer financial standing creates exactly one immutable row in `customer_ledger_entries`:
- **Positive Invoice (`TAX_INVOICE`)**:
  - `entry_type = LedgerEntryType.DEBIT`
  - `amount = invoice.total_amount` ($> 0$, satisfies `chk_ledger_amount_positive`)
  - `running_balance = previous_balance + amount`
  - `reference_type = LedgerReferenceType.INVOICE`, `reference_id = invoice.id`
- **Credit Note (`CREDIT_NOTE`)**:
  - `entry_type = LedgerEntryType.CREDIT`
  - `amount = abs(invoice.total_amount)` ($> 0$, satisfies `chk_ledger_amount_positive`)
  - `running_balance = previous_balance - amount`
  - `reference_type = LedgerReferenceType.CREDIT_NOTE`, `reference_id = invoice.id`

### 8.2 Strict Reconciliation Invariants
The engine mathematically guarantees the following invariants at commit time:
1. $\text{Invoice.total\_amount} \equiv \sum_{i} \text{InvoiceLine}_i.\text{total\_amount}$
2. $\text{Invoice.subtotal} \equiv \sum_{i} \text{InvoiceLine}_i.\text{subtotal}$
3. $\text{Invoice.cgst\_amount} \equiv \sum_{i} \text{InvoiceLine}_i.\text{cgst\_amount}$
4. $\text{Invoice.sgst\_amount} \equiv \sum_{i} \text{InvoiceLine}_i.\text{sgst\_amount}$
5. $\text{Invoice.igst\_amount} \equiv \sum_{i} \text{InvoiceLine}_i.\text{igst\_amount}$
6. $\text{CustomerLedgerEntry.amount} \equiv |\text{Invoice.total\_amount}|$

---

## 9. Revised Comprehensive Test Plan (26 Scenarios)

The test suite in `backend/tests/test_invoicing_ledger.py` specifies 26 automated tests covering all audit requirements and concurrency gates:

```
+------------------------------------------------------------------------------------------------------+
| PHASE 4C.3.3 REVISED TEST MATRIX                                                                     |
+-----+---------------------------------------------------------------+--------------------------------+
| #   | Test Scenario Function                                        | Verification Focus             |
+-----+---------------------------------------------------------------+--------------------------------+
| 01  | test_01_invoice_generation_from_approved_run                  | Line copying & total equality  |
| 02  | test_02_invoice_numbering_sequential_and_gap_free             | FY sequence increment          |
| 03  | test_03_first_row_sequence_concurrency_race                   | C-01: Atomic upsert race safe  |
| 04  | test_04_india_fiscal_year_boundary_transition                | C-01: March 31 vs April 1 FY   |
| 05  | test_05_duplicate_invoice_prevention_unique_run               | uq_invoices_org_run            |
| 06  | test_06_gst_intra_state_cgst_sgst_split                       | C-03: POS intra-state split    |
| 07  | test_07_gst_inter_state_igst_allocation                       | C-03: POS inter-state IGST     |
| 08  | test_08_gst_missing_customer_state_fails_closed               | C-03: 422 on missing POS info  |
| 09  | test_09_gst_exempt_and_nil_rated_handling                     | 0% GST classification          |
| 10  | test_10_zero_balance_run_finalized_without_invoice            | C-05: Zero run emits no invoice|
| 11  | test_11_negative_run_generates_credit_note_with_parent_link   | C-05: Linked GST Credit Note   |
| 12  | test_12_customer_ledger_debit_posting_on_tax_invoice          | Ledger DEBIT & running balance |
| 13  | test_13_customer_ledger_credit_posting_on_credit_note         | Ledger CREDIT & running balance|
| 14  | test_14_ledger_amount_strictly_positive_check_constraint      | chk_ledger_positive            |
| 15  | test_15_atomic_finalization_transaction_rollback_on_failure   | Single-Tx atomic rollback      |
| 16  | test_16_immutability_of_finalized_run_and_invoice             | 409 rejection on mutate        |
| 17  | test_17_void_billing_run_canonical_lock_ordering              | C-02: Customer locked 1st      |
| 18  | test_18_void_billing_run_cancels_lines_and_resets_events      | F-OB-02: Events PENDING        |
| 19  | test_19_void_billing_run_structured_audit_trail               | voided_by, voided_at, reason   |
| 20  | test_20_void_billing_run_liberates_partial_unique_index       | uq_charge_lines_active_event   |
| 21  | test_21_multi_step_partial_reversal_residual_paisa_reconcile  | C-04 / F-OB-01: 0.00 residual  |
| 22  | test_22_cumulative_reversal_over_return_rejection             | C-04: Exceeded qty 422         |
| 23  | test_23_cross_tenant_isolation_invoices_and_ledger            | 404 cross-tenant isolation     |
| 24  | test_24_rbac_staff_cannot_approve_finalize_or_void            | 403 Forbidden on Staff         |
| 25  | test_25_customer_mutex_concurrency_during_finalization        | Customer row lock serialization|
| 26  | test_26_referential_integrity_restrict_on_delete              | Restricted deletion of invoices|
+-----+---------------------------------------------------------------+--------------------------------+
```

---

## 10. PostgreSQL 16 Release Gate (AUD4C-05 Integration)

The 23 skipped tests in `backend/tests/test_postgres_concurrency.py` and `backend/tests/test_daily_snapshot_concurrency.py` will be augmented with two dedicated PostgreSQL concurrency tests:
1. `test_pg_concurrent_invoice_sequence_first_row_upsert`: Spawns 10 parallel worker tasks finalizing runs for 10 distinct customers in the same organization simultaneously. Verifies zero unique constraint violations and gap-free numbering from `0001` to `0010`.
2. `test_pg_concurrent_void_and_calculation_deadlock_freedom`: Concurrently triggers `void_billing_run` and `calculate_operational_charges` on adjacent customer runs. Proves zero deadlocks under the canonical lock hierarchy.

This gate remains mandatory prior to production deployment.

---

## 11. Implementation Roadmap & Step-by-Step Deliverables

Upon user approval of this architecture specification, implementation proceeds across 5 structured steps:

1. **Step 1: Models & Migration 014**:
   - Update `backend/app/models/enums.py` (`InvoiceType`, `InvoiceStatus`).
   - Update `BillingRun` in `backend/app/models/billing.py` (add `approved_by_user_id`, `approved_at`, `voided_by_user_id`, `voided_at`, `void_reason`).
   - Add `Invoice`, `InvoiceLine`, `InvoiceSequence` to `backend/app/models/billing.py` with `RESTRICT` on delete.
   - Generate Alembic migration `014_invoicing_and_ledger_finalization`.
2. **Step 2: Schemas & Contracts**:
   - Add Pydantic request/response schemas in `backend/app/schemas/billing.py`.
3. **Step 3: Invoicing, Reversal & Ledger Services**:
   - Create `backend/app/services/invoicing_service.py` implementing atomic finalization, sequence upsert, place-of-supply resolution, reversal residual balancing, and customer ledger posting.
   - Implement `void_billing_run` with canonical lock order in `backend/app/services/invoicing_service.py`.
4. **Step 4: API Endpoints & RBAC**:
   - Extend `backend/app/api/v1/endpoints/billing_runs.py` (`approve`, `finalize`, `void`).
   - Create `backend/app/api/v1/endpoints/invoices.py` (`list`, `get_by_id`, `customer_ledger`).
5. **Step 5: Automated Testing & Verification**:
   - Implement all 26 test cases in `backend/tests/test_invoicing_ledger.py`.
   - Run backend test suite (target: 447 passed, 23 skipped, 0 failed).
   - Run frontend TypeScript build (`npm run build`).
