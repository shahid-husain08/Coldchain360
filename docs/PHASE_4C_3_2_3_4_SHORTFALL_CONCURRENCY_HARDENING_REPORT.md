# Phase 4C.3.2.3.4 — Shortfall Concurrency & Integrity Hardening Report

**Project:** ColdChain360  
**Phase:** 4C.3.2.3.4 (Shortfall Concurrency & Integrity Hardening)  
**Date:** 2026-11-07  
**Status:** Completed & Ready for Independent Audit Review  
**Branch:** `master` (Uncommitted working tree preserved)

---

## 1. Executive Summary

Phase 4C.3.2.3.4 completes the shortfall concurrency and integrity hardening required following the independent storage billing audit (Phase 4C.3.2.3.3). This subphase unifies the transaction and lock hierarchy across all storage billing calculation methods, introduces comprehensive departed quantity bounds and customer-boundary validation, audits database-level unique constraint feasibility on `billing_charge_lines`, and expands test coverage with 8 new regression tests.

### Key Verification Metrics
- **Storage Billing Suite:** 29 passed (21 existing + 8 new Phase 4C.3.2.3.4 hardening tests) in 17.06s.
- **Full Backend Regression Suite:** **391 passed, 23 skipped, 0 failed** in 336.93s.
- **Frontend Production Build:** `tsc -b && vite build` succeeded in 8.04s with 0 diagnostics.
- **Git Hygiene:** No trailing whitespace errors; `frontend/tsconfig.tsbuildinfo` excluded from tracking.
- **Phase Boundaries:** Strictly limited to storage calculation engine hardening. **No operational event billing (Phase 4C.3.2.4), invoice generation, or ledger posting was implemented.**

---

## 2. Technical Remediation Details

### 2.1 Customer Mutex Unification (AUD-02)

Prior to Phase 4C.3.2.3.4, `calculate_daily_storage_charges()` acquired the canonical customer mutex via `await self.acquire_customer_mutex(db, org_id, customer_id)`, but `calculate_min_storage_shortfall()` and `calculate_take_or_pay_shortfall()` accessed `InventoryBatch`, `CustomerContract`, and `BillingRun` without first locking the parent `Customer`.

**Implementation:**
- Both `calculate_min_storage_shortfall()` and `calculate_take_or_pay_shortfall()` now execute `await self.acquire_customer_mutex(db, org_id, customer_id)` as their first database operation.
- This establishes a strictly enforced, canonical lock hierarchy across all billing and snapshot services:
  $$\text{Customer} \longrightarrow \text{BillingRun} \longrightarrow \text{InventoryBatch} \longrightarrow \text{BillingChargeLine}$$
- Concurrent executions targeting the same customer serialize cleanly at the database level, preventing race conditions between snapshot reconciliation, daily storage calculations, and shortfall generation.

```python
# Entry in calculate_min_storage_shortfall and calculate_take_or_pay_shortfall:
await self.acquire_customer_mutex(db, org_id, customer_id)
```

---

### 2.2 Departed Quantity & Customer Scoping Validation (F-SB-02 Hardening)

To prevent commercial shortfall leakage or invalid inventory departures from generating fraudulent or corrupt charges, `calculate_min_storage_shortfall()` now enforces multi-tier domain validation:

1. **Strict Positivity Check:**
   Departed quantity must be strictly greater than zero (`> Decimal("0.00")`). Zero or negative inputs immediately raise HTTP 422 `INVALID_DEPARTED_QUANTITY`.

2. **Batch Customer Ownership:**
   Verifies `batch.customer_id == customer_id`. Cross-customer batch references raise HTTP 422 `BATCH_CUSTOMER_MISMATCH`.

3. **Outward Dispatch Customer Ownership:**
   When `outward_dispatch_id` is supplied and exists in the database, verifies `dispatch.customer_id == customer_id`. Cross-customer dispatches raise HTTP 422 `DISPATCH_CUSTOMER_MISMATCH`.

4. **Eligible Dispatched Quantity Bound:**
   When `outward_dispatch_id` is supplied with associated `OutwardDispatchItem` records, `departed_quantity` cannot exceed `sum(OutwardDispatchItem.dispatched_quantity)` for that batch and dispatch. Violations raise HTTP 422 `EXCESSIVE_DEPARTED_QUANTITY`.

5. **Cumulative Batch Departure Bound:**
   The sum of all prior non-cancelled shortfall charges for the batch plus the current `departed_quantity` cannot exceed `batch.original_quantity`. Violations raise HTTP 422 `EXCESSIVE_DEPARTED_QUANTITY`.

6. **Anti-Double-Billing Execution Ordering:**
   The anti-double-billing check (`stmt_exist`) is evaluated **before** the cumulative batch departure check. Consequently, repeat invocations for an already-billed dispatch/batch return `None` idempotently rather than triggering false-positive cumulative excess errors.

---

### 2.3 BillingRun Lifecycle & Cross-Customer Isolation

All three storage calculation methods now enforce consistent billing run protections:
- **Status Guard:** Billing runs must be in `BillingRunStatus.DRAFT` status. Calls targeting `APPROVED` or `FINALIZED` runs raise HTTP 422 with `"only DRAFT runs may be modified"`.
- **Customer Matching:** Verifies `billing_run.customer_id == customer_id`. Mismatches raise HTTP 422 `BILLING_RUN_CUSTOMER_MISMATCH`.
- **Contract Customer Matching (Take-or-Pay):** In `calculate_take_or_pay_shortfall()`, verifies `contract.customer_id == customer_id`. Mismatches raise HTTP 422 `CONTRACT_CUSTOMER_MISMATCH`.

---

## 3. Database-Level Unique Constraint Feasibility Audit

### 3.1 Problem Statement
The independent audit asked whether a database-level unique constraint or partial unique index on `billing_charge_lines` could permanently eliminate duplicate daily storage charge lines during recalculations.

### 3.2 Schema Analysis
The current schema of `billing_charge_lines` ([`models/billing.py`](file:///d:/ColdChain360/backend/app/models/billing.py#L350-L440)) contains:
```sql
CREATE TABLE billing_charge_lines (
    id UUID PRIMARY KEY,
    organization_id UUID NOT NULL,
    billing_run_id UUID NOT NULL,
    billable_event_id UUID,
    batch_id UUID,
    charge_type VARCHAR NOT NULL,
    status VARCHAR NOT NULL,
    description VARCHAR(255) NOT NULL,
    quantity NUMERIC(12, 2) NOT NULL,
    days_billed INTEGER NOT NULL,
    unit_rate NUMERIC(12, 4) NOT NULL,
    subtotal NUMERIC(12, 2) NOT NULL,
    ...
);
```

### 3.3 Why an Un-Scoped or Current-Column Unique Index Fails
1. **Multi-Day Storage Billing:** In a monthly billing run (e.g., April 1 to April 30), a single batch `batch_id` produces **30 distinct daily storage charge lines** (one per snapshot date). The snapshot date is currently stored in `description` and embedded within the `rate_snapshot` JSON column.
2. **Missing `service_date` Column:** There is no dedicated `service_date: Mapped[Optional[date]]` column on `billing_charge_lines`.
3. **Catastrophic Failure Modes:**
   - A unique constraint on `(organization_id, billing_run_id, batch_id)` would reject day 2 of any multi-day billing run with a database unique violation.
   - An operational event index without service date would prevent multiple handling events (e.g., unloading 2 pallets on separate days) for the same batch within the same run.

### 3.4 Future Schema Migration Path
To safely implement a database-level unique guarantee for daily storage charges:
1. Introduce a schema migration adding `service_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True, index=True)`.
2. Construct a PostgreSQL partial unique index:
   ```sql
   CREATE UNIQUE INDEX uq_charge_lines_daily_storage
   ON billing_charge_lines (organization_id, billing_run_id, batch_id, service_date)
   WHERE charge_type = 'STORAGE' AND billable_event_id IS NULL AND service_date IS NOT NULL;
   ```

### 3.5 Conclusion & Current Guarantee
Until `service_date` is migrated in a dedicated schema release, the current service architecture provides mathematical and transactional safety:
- Complete customer-level serialization via `acquire_customer_mutex` prevents concurrent recalculations.
- Atomic pre-purge (`DELETE FROM billing_charge_lines WHERE billing_run_id = :id AND charge_type = 'STORAGE' AND billable_event_id IS NULL`) executes inside the same transaction before recomputing lines.
- Shortfall calculations use explicit idempotency checks (`status != 'CANCELLED'`).

---

## 4. Test Verification Suite

The storage billing test suite in [`backend/tests/test_storage_billing.py`](file:///d:/ColdChain360/backend/tests/test_storage_billing.py) now contains 29 comprehensive test cases, including 8 dedicated Phase 4C.3.2.3.4 hardening tests:

| Test Name | Focus | Result |
| :--- | :--- | :---: |
| `test_min_storage_shortfall_zero_and_negative_quantity_rejected` | Rejection of `<= 0` departed quantities (`INVALID_DEPARTED_QUANTITY`) | PASS |
| `test_min_storage_shortfall_batch_customer_mismatch_rejected` | Cross-customer batch isolation (`BATCH_CUSTOMER_MISMATCH`) | PASS |
| `test_min_storage_shortfall_dispatch_customer_mismatch_rejected` | Cross-customer dispatch isolation (`DISPATCH_CUSTOMER_MISMATCH`) | PASS |
| `test_min_storage_shortfall_excessive_dispatch_quantity_rejected` | Dispatched quantity upper bound check (`EXCESSIVE_DEPARTED_QUANTITY`) | PASS |
| `test_min_storage_shortfall_cumulative_excess_over_batch_quantity_rejected` | Cumulative departures vs `original_quantity` bound | PASS |
| `test_min_storage_shortfall_billing_run_validations` | DRAFT status & customer scoping on BillingRun | PASS |
| `test_take_or_pay_shortfall_billing_run_and_contract_validations` | DRAFT status, run customer scoping, & contract customer scoping | PASS |
| `test_shortfall_customer_mutex_acquired_for_all_calculations` | Verifies `acquire_customer_mutex` is invoked at entry for both methods | PASS |

### Full Test Suite Execution Summary
```
391 passed, 23 skipped, 27 warnings in 336.93s (0:05:36)
```
*(The 23 skipped tests represent PostgreSQL 16-specific live concurrency stress tests which run in the operational PostgreSQL container).*

---

## 5. Scope Boundary Compliance

| Requirement | Scope Status |
| :--- | :---: |
| Mutex unification across shortfall methods | Complete |
| Departed quantity validation & customer isolation | Complete |
| Database unique constraint feasibility analysis | Complete & Documented |
| Dedicated hardening regression tests | Complete (8 tests) |
| Phase 4C.3.2.4 (Operational & Event Billing) | **Deferred (Not Started)** |
| Invoicing, payments, and general ledger posting | **Deferred (Out of Scope)** |
| Git commit / staging | **None (Working Tree Preserved)** |

---

## 6. Recommendation

Phase 4C.3.2.3.4 hardening is fully implemented, verified, and regression-free. All conditions from the independent audit (Phase 4C.3.2.3.3) regarding customer mutex unification and quantity bounds validation have been satisfied.

**Recommendation:** Proceed with Independent Audit Review of Phase 4C.3.2.3.4. Upon independent approval, authorize Phase 4C.3.2.4 (Operational & Event Billing Calculation Engine).

