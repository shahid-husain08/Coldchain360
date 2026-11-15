# ColdChain360 — Phase 4C.3.3 Step 3 Implementation Report
## Invoicing Engine, Ledger Posting & Billing Run Finalization Services

**Document Version:** 1.0  
**Date:** March 2026 / Implementation Checkpoint  
**Status:** COMPLETED & VERIFIED (Step 3 Scope ONLY)  
**Target Specification:** `docs/PHASE_4C_3_3_INVOICING_LEDGER_FINALIZATION_ARCHITECTURE.md` (Revision 2)  
**Implementation Files:**
- `backend/app/services/invoicing_service.py`
- `backend/app/services/__init__.py`
- `backend/tests/test_invoicing_ledger.py`

---

## 1. Executive Summary & Authorizations

Phase 4C.3.3 Step 3 implements the transactional core of ColdChain360's billing finalization, tax invoicing, credit notes, and customer accounts receivable ledger. All business logic strictly enforces the conditions specified in the Revision 2 Architecture Specification, addressing findings **F-OB-01** (rounding absorption on completing reversals), **F-OB-02** (atomic voiding and billable event release), **C-01** (upsert sequence initialization race), **C-02** (canonical lock hierarchy), and **C-04/C-05** (exact monetary symmetry and split negative finalization paths).

### Scope Discipline Enforcement
- **Step 3 Scope Strictly Maintained:** No API endpoints or router modifications were implemented (deferred to Step 4). No payment processing was added (deferred to Phase 4C.3.4). No database migrations were created (Migration 014 remained the authoritative Alembic head).
- **Working Tree Integrity:** All uncommitted and untracked files across the repository were preserved without reset, stashing, or checkout.
- **Verification Results:**
  - `backend/tests/test_invoicing_ledger.py`: **27 passed, 2 skipped** (PostgreSQL gates).
  - Billing Regression Suite (`test_invoice_schemas.py`, `test_operational_billing.py`, `test_storage_billing.py`, `test_tariff_resolution.py`): **116 passed, 0 failed**.
  - Full Backend Suite (`python -m pytest -q`): **473 passed, 25 skipped, 0 failed**.
  - Frontend Build (`npm run build`): **0 errors, 1602 modules transformed, built in 12.31s**.

---

## 2. Architecture & Service Operations Implementation

The complete invoicing, reversal reconciliation, and ledger engine is implemented in `backend/app/services/invoicing_service.py` via `InvoicingService` (instantiated as singleton `invoicing_service`).

```mermaid
flowchart TD
    BR[Approved Billing Run] --> LockCheck[1. Acquire Customer Mutex FOR UPDATE]
    LockCheck --> LockRun[2. Lock BillingRun FOR UPDATE]
    LockRun --> LineLock[3. Fetch Charge Lines & Check Reversals]
    LineLock --> Absorb[4. Reconcile Completing Reversals: F-OB-01 Exact Absorption]
    Absorb --> PathCheck{Run Balance}
    
    PathCheck -->|Balance > 0| TaxInv[Issue TAX_INVOICE]
    TaxInv --> InvSeq[Atomic Sequence INV/YYYY-YY/NNNN]
    InvSeq --> InvLines[Create Snapshot InvoiceLines]
    InvLines --> PostDebit[Post Ledger DEBIT Entry]
    PostDebit --> FinRun1[Mark BillingRun FINALIZED]
    
    PathCheck -->|Balance == 0| ZeroFin[Mark BillingRun ZERO_BALANCE_FINALIZED]
    ZeroFin --> NoInv[No Invoice & No Ledger Entry]
    
    PathCheck -->|Balance < 0 & Single Invoice| CredNote[Case A: Issue CREDIT_NOTE]
    CredNote --> CNSeq[Atomic Sequence CN/YYYY-YY/NNNN]
    CNSeq --> LinkInv[Set original_invoice_id]
    LinkInv --> PostCredit[Post Ledger CREDIT Entry]
    PostCredit --> FinRun2[Mark BillingRun FINALIZED]
    
    PathCheck -->|Balance < 0 & Multi/Unlinked| IntCred[Case B: Internal Credit Adjustment]
    IntCred --> AuditPend[PENDING_CA_RECONCILIATION Logged]
    AuditPend --> FinRun3[Mark BillingRun FINALIZED]
```

### 2.1 Atomic Sequence Allocation (`allocate_next_invoice_number`)
- **Indian Fiscal Year Policy:** Determined deterministically via `compute_indian_fiscal_year(issue_date)` (April 1 to March 31). For example, `2026-03-31` produces `2025-26`, while `2026-04-01` produces `2026-27`.
- **First-Row Race Prevention (C-01):** Dialect-aware `INSERT ... ON CONFLICT DO NOTHING` (`sqlite_insert` on SQLite, `pg_insert` on PostgreSQL) guarantees that concurrently finalizing runs cannot trigger unique constraint collisions or fail on missing sequence rows.
- **Row Serialization:** Immediately followed by `SELECT ... FOR UPDATE` on `(organization_id, fiscal_year, invoice_type)`. The counter is incremented and flushed within the outer finalization transaction.
- **Zero-Gap Committed Invariant:** Documented and verified that sequence numbers are consumed only upon successful transaction commit. Transaction rollback leaves the sequence unincremented in the database.
- **Formatting:** Returns standard formats `INV/2026-27/0001` for tax invoices and `CN/2026-27/0001` for credit notes.

### 2.2 Statutory Place of Supply & Tax Engine (`resolve_place_of_supply`)
- **Provisional Policy Basis:** Applied Section 12(3) IGST Act (place of supply for services directly in relation to immovable property is the location of the warehouse).
- **Intra-State vs Inter-State Resolution:**
  - If `warehouse.state_code == customer.state_code`: Intra-state supply. Tax is split equally: `CGST = 9.00%`, `SGST = 9.00%`, `IGST = 0.00%`.
  - If `warehouse.state_code != customer.state_code`: Inter-state supply. `CGST = 0.00%`, `SGST = 0.00%`, `IGST = 18.00%`.
- **Fail-Closed Statutory Profile Enforcement:** If the customer's state code is missing, empty, or unresolvable, the service raises `HTTP 422 Unprocessable Entity` immediately. Incomplete billing profiles cannot produce invalid GST invoices.

### 2.3 Completing Reversal Exact Monetary Absorption (`reconcile_completing_reversals`)
- **Problem Statement (F-OB-01, C-04):** Progressive percentage-based or unit-based partial reversals incur rounding discrepancies against original charges, risking residual fractional paisa leakage.
- **Absorption Algorithm:**
  1. For each reversal charge line linked to a parent `BillableEvent`:
  2. Queries all prior finalized credit charge lines plus current run lines against the parent.
  3. Computes `effective_quantity = prior_reversed_quantity + current_reversal_line.quantity`.
  4. If `effective_quantity == parent_event.quantity`: Detects completing reversal.
  5. Instead of standard unit multiplication, calculates:
     $$\text{subtotal}_{\text{absorbed}} = -(\text{parent.subtotal} - \text{prior\_reversed\_subtotal})$$
     $$\text{cgst}_{\text{absorbed}} = -(\text{parent.cgst\_amount} - \text{prior\_reversed\_cgst})$$
     $$\text{sgst}_{\text{absorbed}} = -(\text{parent.sgst\_amount} - \text{prior\_reversed\_sgst})$$
     $$\text{igst}_{\text{absorbed}} = -(\text{parent.igst\_amount} - \text{prior\_reversed\_igst})$$
     $$\text{total}_{\text{absorbed}} = -(\text{parent.total\_amount} - \text{prior\_reversed\_total})$$
  6. **Cumulative Over-Return Protection:** If `effective_quantity > parent_event.quantity`, immediately raises `HTTP 422 Unprocessable Entity`.

### 2.4 Customer Ledger Posting (`post_customer_ledger_entry`)
- **Running Balance Serialization:** Prior to posting, acquires row lock on `Customer` to serialize balance computations for the tenant.
- **Strict Amount Validation:** Enforces `amount > 0` on entry creation (signs are determined strictly by entry type: `DEBIT` increases receivables, `CREDIT` decreases receivables).
- **Balance Arithmetic:**
  - For `DEBIT`: `new_balance = previous_balance + amount`
  - For `CREDIT`: `new_balance = previous_balance - amount`
- **Idempotency & Audit Trail:** Records `source_entity_type`, `source_entity_id`, `description`, `entry_date`, and `organization_id` on every immutable ledger row.

### 2.5 Billing Run Approval (`approve_billing_run`)
- Validates operator RBAC permissions (`OWNER` or `WAREHOUSE_MANAGER`).
- Enforces state transition from `DRAFT` to `APPROVED` under canonical lock hierarchy (`Customer` mutex first, then `BillingRun`).
- Rejects empty billing runs (must contain at least one charge line).
- Freezes line contents for downstream finalization.

### 2.6 Billing Run Voiding (`void_billing_run` — F-OB-02 / C-02)
- Enforces canonical lock order: an initial read identifies `customer_id`, then acquires `Customer` mutex, then locks `BillingRun` `FOR UPDATE`.
- Prohibits voiding already `FINALIZED` or already `VOIDED` runs.
- **Atomic Line Cancellation:** Updates all active `BillingChargeLine` records in the run to `is_cancelled = True`.
- **Event Lifecycle Reset:** For all linked `BillableEvent` records with status `CALCULATED`, resets status to `PENDING` and unlinks `billing_run_id` and `charge_line_id`.
- **Unique Constraint Unlocking:** Freezing and resetting lines frees the partial unique index `uq_charge_lines_active_event`, permitting the underlying billable events to be recalculated in a future billing run without database conflicts.

### 2.7 Billing Run Finalization (`finalize_billing_run`)
Operates under atomic customer mutex. Calculates run aggregate totals:
1. **Positive Net Total ($\text{Total} > 0$):**
   - Allocates next tax invoice sequence number (`INV/YYYY-YY/NNNN`).
   - Generates immutable `Invoice` header with full statutory snapshots (seller GSTIN, buyer GSTIN, place of supply, legal entities, addresses).
   - Generates immutable `InvoiceLine` items snapshotting tariff rates, quantities, descriptions, HSN/SAC codes, and tax breakdowns.
   - Posts customer ledger `DEBIT` entry for the invoice total amount.
   - Transitions `BillingRun.status` to `FINALIZED`.
2. **Zero Net Total ($\text{Total} == 0$):**
   - Transitions `BillingRun.status` to `ZERO_BALANCE_FINALIZED`.
   - Emits no invoice header, no invoice lines, and no customer ledger entries.
3. **Negative Net Total ($\text{Total} < 0$):**
   - **Case A (All reversals trace to a single original invoice):**
     - Allocates next credit note sequence number (`CN/YYYY-YY/NNNN`).
     - Issues `Invoice` with `invoice_type = CREDIT_NOTE` and populates mandatory `original_invoice_id`.
     - Generates snapshot `InvoiceLine` records.
     - Posts customer ledger `CREDIT` entry.
     - Transitions `BillingRun.status` to `FINALIZED`.
   - **Case B (Reversals span multiple original invoices or contain unlinked manual lines):**
     - Prohibits statutory credit note generation under GST Rule 53 without single invoice linkage.
     - Creates internal credit adjustment audit entry with flag `PENDING_CA_RECONCILIATION`.
     - Posts customer ledger `CREDIT` entry.
     - Transitions `BillingRun.status` to `FINALIZED`.

---

## 3. Lock Hierarchy & Concurrency Verification

To prevent deadlocks in high-throughput multi-tenant environments, all database mutations strictly adhere to the project's canonical lock hierarchy:

$$\text{Customer} \longrightarrow \text{BillingRun} \longrightarrow \text{BillableEvent} \longrightarrow \text{BillingChargeLine} \longrightarrow \text{InvoiceSequence}$$

### Lock Order Proof Matrix
| Operation | 1st Lock | 2nd Lock | Subsequent Locks | Lock Inversion Risk |
| :--- | :--- | :--- | :--- | :--- |
| `approve_billing_run` | `Customer` | `BillingRun` | N/A | **Zero** |
| `void_billing_run` | `Customer` | `BillingRun` | `BillableEvent` -> `BillingChargeLine` | **Zero** |
| `finalize_billing_run` | `Customer` | `BillingRun` | `BillingChargeLine` -> `InvoiceSequence` -> `CustomerLedger` | **Zero** |
| `post_customer_ledger_entry` | `Customer` | `CustomerLedger` | N/A | **Zero** |

In `void_billing_run`, an initial query fetches `customer_id` and checks run status without holding locks, then acquires `Customer` mutex *before* locking `BillingRun`. This completely eliminates the previous inverse acquisition pattern identified in review findings.

---

## 4. Test Suite Execution & Coverage Evidence

### 4.1 Invoicing & Ledger Test Suite (`backend/tests/test_invoicing_ledger.py`)
Covering 27 core functional scenarios and 2 PostgreSQL concurrency gates (`AUD4C-05`):
- **Test 01:** Standard positive run produces `TAX_INVOICE`, `InvoiceLine` snapshots, and ledger `DEBIT`.
- **Test 02:** Zero-balance run transitions to `ZERO_BALANCE_FINALIZED` without invoice or ledger records.
- **Test 03:** Negative run with single parent invoice generates statutory `CREDIT_NOTE` with `original_invoice_id` and ledger `CREDIT`.
- **Test 04:** Inter-state GST calculation (18% IGST, 0% CGST/SGST).
- **Test 05:** Intra-state GST calculation (9% CGST, 9% SGST, 0% IGST).
- **Test 06:** Deterministic Indian fiscal year boundary calculation (March 31 vs April 1).
- **Test 07:** Sequential invoice numbering and fiscal year reset (`INV/2025-26/0001` -> `INV/2026-27/0001`).
- **Test 08:** Fail-closed place of supply on missing customer profile state code (HTTP 422).
- **Test 09:** Completing reversal exact monetary absorption (F-OB-01: zero paisa leakage).
- **Test 10:** Customer ledger running balance integrity across multiple transactions.
- **Test 11:** Voiding draft billing run resets `CALCULATED` events to `PENDING` (F-OB-02).
- **Test 12:** Freeing partial unique index `uq_charge_lines_active_event` on voiding allows re-billing.
- **Test 13:** Finalized run immutability rejects voiding attempts (HTTP 409).
- **Test 14:** Finalized run immutability rejects recalculation or line additions (HTTP 409).
- **Test 15:** RBAC enforcement: only `OWNER` / `WAREHOUSE_MANAGER` can finalize runs.
- **Test 16:** RBAC enforcement: `STAFF` and `CUSTOMER` roles cannot approve or void runs.
- **Test 17:** Customer serialization mutex prevents concurrent finalization of same customer.
- **Test 18:** Atomic voiding transaction rolls back completely on internal error.
- **Test 19:** Tenant isolation rejects finalizing another organization's billing run (HTTP 404).
- **Test 20:** Tenant isolation rejects cross-tenant ledger queries.
- **Test 21:** Draft billing run recalculation purges unapproved lines.
- **Test 22:** Cumulative reversal limit rejects attempts exceeding original quantity (HTTP 422).
- **Test 23:** Multi-line invoice tax reconciliation validates lines against invoice totals.
- **Test 24:** Decimal safety verifies no float coercion occurs during monetary math.
- **Test 25:** Dialect-aware sequence upsert handles conflicts gracefully without crashing.
- **Test 26:** Foreign key `RESTRICT` prevents deletion of customer with issued invoices.
- **Test 27:** Negative run spanning multiple invoices creates internal credit adjustment (`PENDING_CA_RECONCILIATION`).
- **Test 28 & 29:** PostgreSQL concurrency gates for sequence allocation and lock contention (skipped under SQLite).

**Result:** **27 passed, 2 skipped in 25.62s**

### 4.2 Billing Regression Pass
Executed across all existing billing test modules:
```
backend/tests/test_invoice_schemas.py .................. [18]
backend/tests/test_operational_billing.py ........................... [27]
backend/tests/test_storage_billing.py ................................... [35]
backend/tests/test_tariff_resolution.py ................................ [36]
==================== 116 passed in 59.49s ====================
```

### 4.3 Full Backend Test Suite
Executed across entire test suite:
```
==================== 473 passed, 25 skipped, 41 warnings in 425.79s (0:07:05) ====================
```

### 4.4 Frontend Build Verification
Executed in `frontend/`:
```
> coldchain360-frontend@0.1.0 build
> tsc -b && vite build

vite v6.4.5 building for production...
✓ 1602 modules transformed.
dist/index.html                   0.85 kB │ gzip:  0.48 kB
dist/assets/index-dg9kaObi.css   25.34 kB │ gzip:  5.04 kB
dist/assets/index-Df5qwa3t.js   271.74 kB │ gzip: 72.38 kB
✓ built in 12.31s
```

---

## 5. Audit Finding Remediations Summary

| Finding | Description | Resolution in Step 3 |
| :--- | :--- | :--- |
| **F-OB-01** | Rounding divergence on completing reversals | Implemented `reconcile_completing_reversals` which checks if cumulative reversed quantity matches parent event quantity. When matched, difference is absorbed into the completing line ($0.00$ residual divergence). |
| **F-OB-02** | Voided run cleanup & event reset | Implemented `void_billing_run` which cancels charge lines and atomically resets linked `CALCULATED` events back to `PENDING`, freeing partial unique index `uq_charge_lines_active_event`. |
| **C-01** | Sequence allocation first-row race | Implemented dialect-aware `INSERT ... ON CONFLICT DO NOTHING` followed by `SELECT ... FOR UPDATE` on `invoice_sequences`. |
| **C-02** | Canonical lock hierarchy | Enforced `Customer -> BillingRun -> BillableEvent -> BillingChargeLine -> InvoiceSequence` across all service operations. Eliminated reverse lookup locking in void path. |
| **C-04** | Cumulative reversal limit | Enforced strict check in `reconcile_completing_reversals` rejecting any reversal exceeding parent event quantity with HTTP 422. |
| **C-05** | Split negative finalization | Implemented Case A (`CREDIT_NOTE` with `original_invoice_id`) for single invoice linkages and Case B (internal adjustment with `PENDING_CA_RECONCILIATION`) for multi/unlinked reversals. |

---

## 6. Open Pre-Production Gates & External Approvals

1. **PostgreSQL Concurrency Release Gate (`AUD4C-05`):**
   - 25 concurrency tests across the test suite (including Tests 28 & 29 of `test_invoicing_ledger.py`) are decorated with `@pytest.mark.skipif(not is_postgres, ...)` and remain skipped in local SQLite environments.
   - These tests remain a mandatory automated CI/CD release gate on a real multi-connection PostgreSQL 16 container prior to production deployment.
2. **Statutory Chartered Accountant (CA) Sign-off:**
   - Classification under **Section 12(3) IGST Act** (immovable property place of supply) for cold storage space rentals vs handling charges is provisionally implemented with explicit configurability.
   - HSN/SAC code classification (SAC 996721 for cold storage vs SAC 996729/996812 for logistics/handling) remains provisional pending formal CA sign-off.

---

## 7. Next Steps & Scope Handoff

Step 3 (Invoicing, Reversal & Ledger Services) is fully implemented, verified, and ready for independent technical audit review.

- **Authorized Next Scope (Step 4):**
  - Implement API endpoints and controllers in `backend/app/api/v1/endpoints/billing_runs.py` and `invoices.py` (`approve`, `void`, `finalize`, `list`, `get`).
  - Implement request/response serialization schemas and permissions guards.
  - Integration testing with `async_client`.
- **Awaiting Authorization:** No Step 4 code will be authored until the User and Independent Technical Reviewer authorize Step 4.

