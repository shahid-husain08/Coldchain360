# ColdChain360 — Phase 4C.3.4 Payment, Ledger & Allocation Architecture
## Architectural Specification & Design Note

**Document Version:** 1.0  
**Date:** March 2026  
**Status:** APPROVED FOR IMPLEMENTATION  
**Scope:** Stage C — Phase 4C.3.4: Payment Receipts, Invoice Allocation, and Customer Accounts Receivable Ledger Integration

---

## 1. Domain Foundations & Core Invariants

### 1.1 Non-Gateway Manual Recording
In accordance with ColdChain360 MVP requirements, payments are recorded manually by authorized warehouse accountants and managers (cash, NEFT, RTGS, IMPS, UPI, Cheque, Bank Transfer). No direct payment gateway card processing is performed, ensuring zero PCI-DSS exposure and no storage of sensitive credentials (card numbers, CVVs, banking passwords, or UPI PINs).

### 1.2 Tenets of Financial Integrity
1. **Double-Entry Symmetry:** Every valid `PaymentReceipt` posted to the system immediately credits the customer's accounts receivable ledger (`CustomerLedgerEntry` with `entry_type = CREDIT`), decreasing their total outstanding liability.
2. **Decoupled Receipt vs Allocation:** A customer may remit a lump-sum payment (e.g. ₹5,00,000) that is subsequently allocated across multiple outstanding invoices. The receipt's `unallocated_amount` represents unapplied customer credit on account.
3. **Canonical Customer Mutex Locking:** All mutations modifying customer ledger balances, payment receipts, allocations, or invoice balances must first acquire the row lock on `Customer` (`SELECT FOR UPDATE`), preventing concurrent race conditions.
4. **Zero Over-Allocation:**
   $$\sum \text{allocated\_amount} \le \text{receipt.amount}$$
   $$\text{invoice.paid\_amount} \le \text{invoice.total\_amount}$$
   $$\text{invoice.balance\_due} = \text{invoice.total\_amount} - \text{invoice.paid\_amount} \ge 0$$
5. **Compensating Audit Trail:** No historical financial record or ledger entry is ever updated or deleted to rectify an error. Cancelled payment receipts trigger an audited compensating `DEBIT` ledger entry and restore affected invoice balances.

---

## 2. Database Schema Specification

### 2.1 Enumerations (`app.models.enums`)
- **`PaymentMode`**: `CASH`, `BANK_TRANSFER`, `NEFT`, `RTGS`, `IMPS`, `UPI`, `CHEQUE`, `OTHER`.
- **`PaymentReceiptStatus`**: `RECORDED`, `PARTIALLY_ALLOCATED`, `ALLOCATED`, `CANCELLED`.

### 2.2 Table: `payment_receipts`
| Column | Type | Constraints | Description |
|:---|:---|:---|:---|
| `id` | UUID | PK | Unique receipt identifier |
| `organization_id` | UUID | FK `organizations.id` RESTRICT | Tenant isolation |
| `customer_id` | UUID | FK `customers.id` RESTRICT | Remitting customer |
| `receipt_number` | VARCHAR(50) | NOT NULL | Sequential receipt number `REC/YYYY-YY/NNNN` |
| `payment_date` | DATE | NOT NULL | Date payment was realized |
| `payment_mode` | VARCHAR(30) | NOT NULL | Mode of remittance |
| `reference_number`| VARCHAR(100)| NULL | Bank UTR / Cheque / Txn reference |
| `bank_name` | VARCHAR(100)| NULL | Remitting or depositing bank |
| `amount` | NUMERIC(12, 2) | CHECK `amount > 0` | Total receipt amount in INR |
| `unallocated_amount` | NUMERIC(12, 2) | CHECK `>= 0` & `<= amount` | Remaining unapplied amount |
| `currency` | VARCHAR(3) | DEFAULT `'INR'` | Currency code |
| `status` | VARCHAR(30) | NOT NULL | `RECORDED`, `PARTIALLY_ALLOCATED`, `ALLOCATED`, `CANCELLED` |
| `notes` | TEXT | NULL | Commercial remarks |
| `ledger_entry_id` | UUID | FK `customer_ledger_entries.id` RESTRICT | Link to initial credit ledger entry |
| `recorded_by_user_id`| UUID | FK `users.id` SET NULL | Recording operator |
| `created_at` | TIMESTAMPTZ | NOT NULL, DEFAULT now() | System audit timestamp |
| `cancelled_by_user_id`| UUID | FK `users.id` SET NULL | Cancelling operator |
| `cancelled_at`| TIMESTAMPTZ | NULL | Cancellation timestamp |
| `cancellation_reason` | TEXT | NULL | Audit justification for cancellation |

**Constraints & Indexes:**
- Multi-column FK: `(organization_id, customer_id)` -> `customers(organization_id, id)`
- Unique: `(organization_id, receipt_number)`
- Index: `(organization_id, customer_id, payment_date)`
- Index: `(organization_id, status)`

### 2.3 Table: `payment_allocations`
| Column | Type | Constraints | Description |
|:---|:---|:---|:---|
| `id` | UUID | PK | Unique allocation identifier |
| `organization_id` | UUID | FK `organizations.id` RESTRICT | Tenant isolation |
| `payment_receipt_id`| UUID | FK `payment_receipts.id` CASCADE | Parent payment receipt |
| `invoice_id` | UUID | FK `invoices.id` RESTRICT | Target invoice being settled |
| `allocated_amount` | NUMERIC(12, 2) | CHECK `allocated_amount > 0` | Amount applied to this invoice |
| `allocated_at` | TIMESTAMPTZ | NOT NULL, DEFAULT now() | Allocation timestamp |
| `allocated_by_user_id`| UUID | FK `users.id` SET NULL | Allocating operator |
| `notes` | TEXT | NULL | Allocation notes |

**Constraints & Indexes:**
- Multi-column FK: `(organization_id, payment_receipt_id)` -> `payment_receipts(organization_id, id)`
- Multi-column FK: `(organization_id, invoice_id)` -> `invoices(organization_id, id)`
- Index: `(organization_id, payment_receipt_id)`
- Index: `(organization_id, invoice_id)`

---

## 3. Transaction Flow & Lock Hierarchy

```mermaid
sequenceDiagram
    autonumber
    actor Staff as Accountant / Manager
    participant Svc as PaymentService
    participant DB as Database (PostgreSQL / SQLite)
    
    Staff->>Svc: record_payment_receipt(customer_id, amount, mode, ref)
    Svc->>DB: 1. SELECT Customer FOR UPDATE (Customer Mutex)
    Svc->>DB: 2. Insert PaymentReceipt (status=RECORDED, unallocated=amount)
    Svc->>DB: 3. Insert CustomerLedgerEntry (CREDIT, amount, ref=receipt.id)
    Svc->>DB: 4. Link receipt.ledger_entry_id = ledger.id
    Svc->>Staff: 201 Created (PaymentReceipt)

    Staff->>Svc: allocate_payment_receipt(receipt_id, [{invoice_id, amount}])
    Svc->>DB: 1. SELECT Customer FOR UPDATE (Customer Mutex)
    Svc->>DB: 2. SELECT PaymentReceipt FOR UPDATE
    loop For each target invoice
        Svc->>DB: 3. SELECT Invoice FOR UPDATE
        Svc->>Svc: Verify invoice.customer_id == receipt.customer_id
        Svc->>Svc: Verify allocated_amount <= invoice.balance_due
        Svc->>DB: 4. Insert PaymentAllocation
        Svc->>DB: 5. UPDATE Invoice (paid_amount += alloc, balance_due -= alloc, status=PAID/PARTIALLY_PAID)
    end
    Svc->>DB: 6. UPDATE PaymentReceipt (unallocated_amount -= sum(alloc), status=ALLOCATED/PARTIALLY_ALLOCATED)
    Svc->>Staff: 200 OK (Allocation Result)
```

---

## 4. Alembic Migration Plan

Migration `016_payment_receipts_and_allocations` will:
1. Create `payment_receipts` table with all columns, check constraints, foreign keys, and indexes.
2. Create `payment_allocations` table with check constraints, foreign keys, and indexes.
3. Safe downgrade drops `payment_allocations` then `payment_receipts`.

