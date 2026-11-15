# Phase 4C.3.2.4: Operational & Event Billing Calculation Engine — Implementation Report

**Document ID:** CC360-REP-4C-3-2-4  
**Date:** March 2026 (System Context: 2026-11-07)  
**Status:** IMPLEMENTED (Awaiting Independent Technical Audit)  
**Author:** Antigravity (Advanced Agentic Pair Programmer)  
**Target Architecture Reference:** [`docs/PHASE_4C_3_2_4_OPERATIONAL_EVENT_BILLING_ARCHITECTURE.md`](file:///d:/ColdChain360/docs/PHASE_4C_3_2_4_OPERATIONAL_EVENT_BILLING_ARCHITECTURE.md)  
**Previous Step:** Phase 4C.3.2.4 — Architecture Review & Audit Authorization  

---

## 1. Executive Summary

Phase 4C.3.2.4 completes the financial calculation core of ColdChain360's commercial billing engine by implementing the **Operational & Event Billing Calculation Engine**. This engine transforms immutable, append-only operational warehouse events (`BillableEvent`) into itemized, auditable, and immutable financial charge lines (`BillingChargeLine`) associated with customer billing runs (`BillingRun`).

In addition to implementing operational billing, this milestone remediates the three open findings from the daily storage billing shortfall audit:
- **AUD4C-01:** Scoping batch-level shortfall queries when `outward_dispatch_id` is omitted to match only generic lines, ensuring dispatch-specific lines do not mask batch shortfall.
- **AUD4C-02:** Strict tenant-scoped 404 validation for nonexistent or cross-tenant outward dispatch IDs.
- **AUD4C-03:** Calculating net physical departed quantity ($Q_{\text{departed}} = \text{dispatched\_qty} - \text{returned\_qty}$) and rejecting dispatches with status `CANCELLED` or `RETURNED_TO_STOCK` with HTTP 422.

The implementation was verified through a dedicated 27-scenario test suite in `backend/tests/test_operational_billing.py` and the full backend regression suite. All **421 backend tests passed** (23 PostgreSQL-dependent tests skipped for SQLite runtime), the frontend production build passed cleanly, and migration `013` was created and verified at head.

---

## 2. Inventory of Changes and Files Delivered

### 2.1 Backend Services and Domain Logic
1. **[`backend/app/services/operational_billing_service.py`](file:///d:/ColdChain360/backend/app/services/operational_billing_service.py) (NEW):**
   - `acquire_customer_mutex()`: Implements canonical customer row lock (`SELECT id FROM customers WHERE id = :customer_id FOR UPDATE`) to serialize billing evaluations.
   - `purge_and_reset_draft_operational_lines()`: Idempotently deletes existing operational charge lines (`billable_event_id IS NOT NULL`) for DRAFT runs and resets their linked events from `CALCULATED` back to `PENDING`. Leaves daily storage lines (`billable_event_id IS NULL`) and shortfall lines untouched.
   - `calculate_operational_charges()`: Selects candidate `PENDING` events within billing period ordered deterministically by `billing_date ASC, created_at ASC, id ASC`. Processes standard operational events first, then handling reversals.
   - `_calculate_standard_event()`: Resolves governing tariff via 6-tier precedence, supports `RateUnit.FIXED` flat per-operation charges, applies minimum charges and GST, creates `BillingChargeLine`, transitions event to `CALCULATED`.
   - `_calculate_reversal_event()`: Inherits parent charge line's rate, basis, tax, SAC code, and rate snapshot. Enforces exact mathematical symmetry for full reversals ($-\text{subtotal}$, $-\text{tax}$, $-\text{total}$). Rejects reversals if parent was never billed (`REVERSAL_PARENT_NOT_BILLED`). Prohibits partial reversals of flat fixed-fee operations (`FIXED_RATE_PARTIAL_REVERSAL_PROHIBITED`). Validates cumulative reversals against original billed quantity (`CUMULATIVE_REVERSAL_EXCEEDED`).
   - `update_billing_run_totals()`: Recomputes subtotal, tax_amount, total_amount for non-cancelled lines.
   - `recalculate_all_charges()`: Single-transaction composite recalculation for daily storage charges and operational charges under a single shared customer mutex.

2. **[`backend/app/services/storage_billing_service.py`](file:///d:/ColdChain360/backend/app/services/storage_billing_service.py) (MODIFIED):**
   - **AUD4C-01 Remediation:** Updated `calculate_min_storage_shortfall` when `outward_dispatch_id is None` to filter descriptions matching `not_(description.like("%(Dispatch %"))`, preventing dispatch-specific shortfall lines from suppressing batch-level evaluations.
   - **AUD4C-02 Remediation:** Added explicit verification that `OutwardDispatch` exists within `organization_id`; raises HTTP 404 if missing or belongs to another tenant.
   - **AUD4C-03 Remediation:** Subtracted returned quantity via `OutwardDispatchReturn` to determine true net departed physical quantity. Added validation rejecting dispatches in `CANCELLED` or `RETURNED_TO_STOCK` status with HTTP 422.

### 2.2 Database Schema and Alembic Migration
3. **[`backend/app/models/billing.py`](file:///d:/ColdChain360/backend/app/models/billing.py) (MODIFIED):**
   - Added partial unique index `uq_charge_lines_active_event` on `(organization_id, billable_event_id)` where `billable_event_id IS NOT NULL AND status != 'CANCELLED'`.
   - Prohibits cross-run double billing: an event cannot be charged into more than one active billing run.
   - Preserves multiple `NULL` event charge lines (daily storage charges and shortfalls) and allows cancelled reversal charge lines.

4. **[`backend/alembic/versions/2026_03_03_0013-013_operational_billing_charge_line_uniqueness.py`](file:///d:/ColdChain360/backend/alembic/versions/2026_03_03_0013-013_operational_billing_charge_line_uniqueness.py) (NEW):**
   - Sequential Alembic migration `013` (down_revision: `012_billing_event_quantity_integrity`).
   - Generates partial unique index `uq_charge_lines_active_event` with PostgreSQL and SQLite conditional DDL syntax.

5. **[`backend/app/schemas/billing.py`](file:///d:/ColdChain360/backend/app/schemas/billing.py) and [`backend/app/schemas/__init__.py`](file:///d:/ColdChain360/backend/app/schemas/__init__.py) (MODIFIED):**
   - Removed `ge=0` constraints on `subtotal`, `tax_amount`, and `total_amount` in `BillingChargeLineBase` to allow signed negative reversal charge lines, while preserving `ge=0` on `unit_rate` and `days_billed`.
   - Added request and response schemas: `CalculateOperationalChargesRequest`, `RecalculateAllRequest`, `RecalculateAllResponse`.

### 2.3 API Endpoints
6. **[`backend/app/api/v1/endpoints/billing_runs.py`](file:///d:/ColdChain360/backend/app/api/v1/endpoints/billing_runs.py) (NEW):**
   - `GET /api/v1/billing-runs/{run_id}`: Detailed view of billing run with itemized charge lines; enforces customer role sandbox and tenant scoping.
   - `POST /api/v1/billing-runs/{run_id}/calculate-operational-charges`: Triggers operational charge calculation for DRAFT runs.
   - `POST /api/v1/billing-runs/{run_id}/calculate-storage-charges`: Triggers daily storage charge calculation for DRAFT runs.
   - `POST /api/v1/billing-runs/{run_id}/recalculate-all`: Triggers single-transaction composite recalculation.
   - Protected by `STAFF_ROLES` (`require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER, UserRole.STAFF)`).

7. **[`backend/app/api/v1/endpoints/billing_snapshots.py`](file:///d:/ColdChain360/backend/app/api/v1/endpoints/billing_snapshots.py) (MODIFIED):**
   - Standardized role dependency formatting using unpacked arguments for `require_roles`.

8. **[`backend/app/api/v1/api.py`](file:///d:/ColdChain360/backend/app/api/v1/api.py) (MODIFIED):**
   - Included `billing_runs.router` under prefix `/billing-runs` with tag `"Billing Runs"`.

### 2.4 Test Suites
9. **[`backend/tests/test_operational_billing.py`](file:///d:/ColdChain360/backend/tests/test_operational_billing.py) (NEW):**
   - 27 comprehensive scenarios covering all calculation, edge case, concurrency, uniqueness, and API endpoint behaviors.
10. **[`backend/tests/test_storage_billing.py`](file:///d:/ColdChain360/backend/tests/test_storage_billing.py) (MODIFIED):**
   - Added 3 dedicated regression tests verifying AUD4C-01, AUD4C-02, and AUD4C-03 fixes (total 32 passing tests).

---

## 3. Database Migration and Partial Unique Index Details

### 3.1 Migration Specifications
- **Revision ID:** `013_operational_billing_charge_line_uniqueness`
- **Revises:** `012_billing_event_quantity_integrity`
- **Current Head:** Confirmed via `alembic heads`:
  ```
  013_operational_billing_charge_line_uniqueness (head)
  ```

### 3.2 Index Mechanics and Null Handling
```sql
CREATE UNIQUE INDEX uq_charge_lines_active_event 
ON billing_charge_lines (organization_id, billable_event_id) 
WHERE billable_event_id IS NOT NULL AND status != 'CANCELLED';
```
- **Storage Lines Compatibility:** Daily storage lines and shortfall lines have `billable_event_id IS NULL`. The partial index predicate `WHERE billable_event_id IS NOT NULL` completely excludes storage lines, allowing multiple storage charge lines per billing run.
- **Cancelled Lines Compatibility:** When a billing run or line is cancelled, `status = 'CANCELLED'`. The predicate `status != 'CANCELLED'` ensures cancelled historical lines do not block legitimate subsequent recalculations.
- **Cross-Run Protection:** Prohibits two active billing runs from calculating and attaching the same operational `BillableEvent`.

---

## 4. Operational Billing Calculation Mechanics

### 4.1 Standard Event Processing
For each eligible `PENDING` event ordered chronologically:
1. **Tariff Resolution:** Resolves rate using 6-tier precedence (`Customer Contract -> Warehouse + Commodity Plan -> Warehouse Plan -> Commodity Plan -> Customer Assigned Plan -> Organization Default Plan`).
2. **Fixed vs. Per-Unit Rate Logic:**
   - **`RateUnit.FIXED`:** Billed quantity is set to `Decimal("1.00")`, subtotal equals `unit_rate.quantize(0.01)` regardless of event physical quantity.
   - **Per-Unit (`BAG`, `KG`, `CRATE`, `TONNE`):** Subtotal equals `(event.quantity * unit_rate).quantize(0.01, rounding=ROUND_HALF_UP)`.
3. **Minimum Charge Enforcement:** If `rate.min_charge_amount` is defined and `subtotal < min_charge_amount`, subtotal is bumped to `min_charge_amount`.
4. **GST Calculation:** Calculated using `ROUND_HALF_UP` on subtotal $\times (\text{tax\_rate} / 100)$.
5. **State Transition:** Created `BillingChargeLine` has `status = DRAFT`. The source event transitions from `PENDING` to `CALCULATED`.

### 4.2 Handling Reversal Calculations (`HANDLING_REVERSAL`)
1. **Parent Event Validation:** Reversal must reference `parent_event_id`. If `parent_event_id` is missing or parent event has not been billed into an active charge line, engine rejects with **HTTP 422 `REVERSAL_PARENT_NOT_BILLED`** (prevents unbacked standalone credits).
2. **Historical Tariff Inheritance:** Reversal line strictly inherits `unit_rate`, `rate_basis`, `tax_category`, `tax_rate`, `sac_code`, and `rate_snapshot` from the parent's `BillingChargeLine`, completely bypassing current date tariff lookups.
3. **Full Reversal Exact Symmetry:**
   $$\text{subtotal}_{\text{rev}} = -1 \times \text{subtotal}_{\text{parent}}$$
   $$\text{tax}_{\text{rev}} = -1 \times \text{tax}_{\text{parent}}$$
   $$\text{total}_{\text{rev}} = -1 \times \text{total}_{\text{parent}}$$
   Guarantees that summing parent and reversal line yields exactly ₹0.00 subtotal, ₹0.00 tax, and ₹0.00 total with zero 1-paisa rounding discrepancies.
4. **Fixed Rate Partial Reversal Prohibition:** Flat per-operation fees (`RateUnit.FIXED`) cannot be partially credited upon partial returns; attempting to do so raises **HTTP 422 `FIXED_RATE_PARTIAL_REVERSAL_PROHIBITED`**. Full cancellation negates the full flat fee.
5. **Cumulative Reversal Bounds:** Ensures $\sum |Q_{\text{reversals}}| \le Q_{\text{parent}}$. If exceeded, raises **HTTP 422 `CUMULATIVE_REVERSAL_EXCEEDED`**.
6. **Cross-Period Reversals:** If outward dispatch occurred in January (Run 1) and return occurs in February (Run 2), Run 2 generates the negative credit line using January's rate snapshot without altering closed Run 1.

### 4.3 DRAFT Recalculation Idempotency
Recalculating a DRAFT run:
1. Deletes existing operational charge lines (`billable_event_id IS NOT NULL`) for this run.
2. Resets their associated `BillableEvent` records from `CALCULATED` back to `PENDING`.
3. Daily storage charge lines (`billable_event_id IS NULL`) and minimum storage shortfalls are completely preserved.
4. Re-evaluates candidate events and updates `BillingRun` totals.
5. Non-DRAFT runs (`APPROVED`, `FINALIZED`, `VOIDED`) are immutable; calculation attempts raise **HTTP 422**.

---

## 5. Storage Billing Shortfall Audit Remediations (AUD4C-01, 02, 03)

| Audit ID | Defect Description | Remediation Implemented | Verification Test |
| :--- | :--- | :--- | :--- |
| **AUD4C-01** | Omitted `outward_dispatch_id` matched dispatch-specific shortfall lines, suppressing batch-level shortfall calculations. | Added `not_(BillingChargeLine.description.like("%(Dispatch %"))` filter when `outward_dispatch_id is None`. | `test_min_storage_shortfall_aud4c01_omitted_dispatch_does_not_match_dispatch_specific_lines` |
| **AUD4C-02** | Nonexistent or cross-tenant `outward_dispatch_id` bypassed entity check and calculated shortfall silently. | Added explicit query for `OutwardDispatch` within `organization_id`; raises HTTP 404 if missing or belongs to another tenant. | `test_min_storage_shortfall_aud4c02_nonexistent_and_cross_tenant_dispatch_returns_404` |
| **AUD4C-03** | Cancelled dispatches or full dispatch returns were evaluated for shortfall, causing phantom charges. | Subtracted `returned_quantity` to compute true net physical departure ($Q_{\text{departed}} = \text{dispatched} - \text{returned}$). Rejected `CANCELLED` and `RETURNED_TO_STOCK` dispatches with HTTP 422. | `test_min_storage_shortfall_aud4c03_net_physical_departure_and_cancelled_dispatch` |

---

## 6. Concurrency and Mutex Architecture

### 6.1 Canonical Lock Ordering
To prevent deadlocks during concurrent billing calculations:
$$\text{Customer} \longrightarrow \text{BillingRun} \longrightarrow \text{BillableEvent} \longrightarrow \text{BillingChargeLine}$$
Both `OperationalBillingService.acquire_customer_mutex()` and `StorageBillingService.acquire_customer_mutex()` execute:
```sql
SELECT id FROM customers WHERE organization_id = :org_id AND id = :customer_id FOR UPDATE;
```
No charge lines or run headers are read or modified until the customer row lock is held.

### 6.2 Single-Transaction Composite Recalculation (`recalculate_all_charges`)
To eliminate lock flapping or race conditions between daily storage calculations and operational calculations:
1. `acquire_customer_mutex()` is called once at the start of the transaction.
2. `storage_billing_service.calculate_daily_storage_charges()` purges and regenerates daily storage lines.
3. `operational_billing_service.calculate_operational_charges()` purges and regenerates operational lines.
4. `update_billing_run_totals()` aggregates all active lines and updates `BillingRun`.
5. Entire composite operation commits in a single database transaction.

---

## 7. Test Coverage Matrix

The dedicated test suite [`backend/tests/test_operational_billing.py`](file:///d:/ColdChain360/backend/tests/test_operational_billing.py) covers 27 comprehensive scenarios:

| # | Test Name | Scenario & Coverage | Status |
| :--- | :--- | :--- | :--- |
| 1 | `test_01_inward_handling_calculation` | Standard inward handling, rate resolution, GST, event status transition to `CALCULATED`. | PASSED |
| 2 | `test_02_outward_handling_calculation` | Standard outward handling calculation and run total updates. | PASSED |
| 3 | `test_03_weighbridge_inward_and_outward_calculation` | Weighbridge events for vehicle operations (fixed rate). | PASSED |
| 4 | `test_04_fixed_rate_per_operation` | `RateUnit.FIXED` flat per-operation fee (not multiplied by physical quantity). | PASSED |
| 5 | `test_05_rate_unit_mismatch_rejection` | Incompatible unit between event and tariff plan rejected with HTTP 422. | PASSED |
| 6 | `test_06_strict_anti_fallback` | Plan lacking charge type rate does not fall back to org default; raises HTTP 422. | PASSED |
| 7 | `test_07_expired_customer_agreement_halt` | Expired customer agreement halts billing with HTTP 422 `EXPIRED_CUSTOMER_AGREEMENT`. | PASSED |
| 8 | `test_08_full_reversal_exact_monetary_symmetry` | 100% reversal produces exact negation ($-\text{parent}$), zero net balance, no rounding drift. | PASSED |
| 9 | `test_09_partial_reversal_and_cumulative_bounds` | Partial reversal calculations and rejection of cumulative reversals exceeding parent quantity. | PASSED |
| 10 | `test_10_historical_tariff_inheritance` | Reversal inherits parent's historical rate snapshot even if current tariff rate changed. | PASSED |
| 11 | `test_11_parent_event_not_billed_rejection` | Reversal referencing unbilled parent rejected with HTTP 422 `REVERSAL_PARENT_NOT_BILLED`. | PASSED |
| 12 | `test_12_cross_period_reversal` | January outward handling credited in February run without altering January run. | PASSED |
| 13 | `test_13_configured_restocking_fee_calculation` | Configured restocking fee event calculation with GST. | PASSED |
| 14 | `test_14_missing_restocking_fee_behavior` | Unconfigured restocking fee generates no event; manual event rejected with HTTP 422. | PASSED |
| 15 | `test_15_duplicate_calculation_idempotency` | Multiple calculation passes produce identical line counts and totals. | PASSED |
| 16 | `test_16_draft_recalculation_preserves_daily_storage_lines` | Recalculating operational lines preserves existing daily storage and shortfall lines. | PASSED |
| 17 | `test_17_approved_and_finalized_run_immutability` | Non-DRAFT billing runs cannot be calculated; raises HTTP 422. | PASSED |
| 18 | `test_18_voided_run_behavior` | VOIDED runs rejected with HTTP 422. | PASSED |
| 19 | `test_19_cross_tenant_isolation` | Tenant B cannot calculate or access Tenant A runs (HTTP 404). | PASSED |
| 20 | `test_20_customer_mutex_row_lock` | Customer row lock acquired; nonexistent customer raises HTTP 404. | PASSED |
| 21 | `test_21_cross_run_double_billing_blocked` | Event billed in Run 1 ignored in Run 2 (already `CALCULATED`). | PASSED |
| 22 | `test_22_partial_unique_index_enforcement` | Database partial unique index `uq_charge_lines_active_event` enforces single active line. | PASSED |
| 23 | `test_23_fixed_rate_partial_reversal_prohibited` | Partial return under fixed rate operation rejected with HTTP 422. | PASSED |
| 24 | `test_24_recalculate_all_charges_composite` | Single-transaction composite recalculation of storage + operational charges. | PASSED |
| 25 | `test_25_api_endpoint_calculate_operational_charges` | API endpoint `POST /billing-runs/{id}/calculate-operational-charges` verified via HTTP. | PASSED |
| 26 | `test_26_api_endpoint_recalculate_all` | API endpoint `POST /billing-runs/{id}/recalculate-all` verified via HTTP. | PASSED |
| 27 | `test_27_api_endpoint_get_and_role_isolation` | API endpoint `GET /billing-runs/{id}` and customer role isolation verified. | PASSED |

---

## 8. Full Regression Suite Results

```text
============================= test session starts =============================
platform win32 -- Python 3.13.15, pytest-9.2.0, pluggy-1.7.0
rootdir: D:\ColdChain360\backend
collected 444 items

421 passed, 23 skipped, 39 warnings in 390.71s (0:06:30)
```

- **Operational Billing Tests:** 27 passed, 0 failed.
- **Daily Storage Billing Tests:** 32 passed, 0 failed.
- **Tariff Resolution Tests:** 32 passed, 0 failed.
- **Daily Storage Snapshots & Billing Events:** 70 passed, 2 skipped, 0 failed.
- **Total Backend Tests:** **421 passed, 23 skipped (PostgreSQL concurrency tests), 0 failures**.
- **Frontend Production Build (`npm run build`):** Built successfully in 10.63s without warnings or errors.
- **Git Working Tree:** Intact, clean, zero whitespace/merge artifacts (`git diff --check` passed).

---

## 9. Tracking of Operational Release Gate (AUD4C-05)

> [!IMPORTANT]
> **Operational Staging Pre-Release Gate (AUD4C-05):**  
> While all functional calculation logic, arithmetic boundaries, mathematical symmetry, and SQLite partial unique index constraints are verified green across 421 unit and service tests, true live concurrency lock serialization (`SELECT ... FOR UPDATE` row blocking) requires a PostgreSQL 16 server. The 23 skipped PostgreSQL concurrency tests remain tracked under `AUD4C-05` and must be executed in the target staging environment prior to production deployment.

---

## 10. Verification Checklist & Gate Status

- [x] Canonical customer row mutex acquired before querying/mutating run entities.
- [x] Operational events ordered deterministically (`billing_date ASC, created_at ASC, id ASC`).
- [x] Standard operational charges support both per-unit and `RateUnit.FIXED` flat per-operation rates.
- [x] Reversals strictly inherit parent's historical rate, basis, and tax snapshot.
- [x] Full reversals apply exact mathematical negation ($-\text{parent}$), zero rounding drift.
- [x] Reversals for unbilled parents rejected with HTTP 422 `REVERSAL_PARENT_NOT_BILLED`.
- [x] Partial reversals of flat fixed-fee operations prohibited with HTTP 422 `FIXED_RATE_PARTIAL_REVERSAL_PROHIBITED`.
- [x] Cumulative reversals validated against parent quantity with HTTP 422 `CUMULATIVE_REVERSAL_EXCEEDED`.
- [x] Cross-period reversals generate negative lines in current period run without mutating closed parent run.
- [x] Partial unique index `uq_charge_lines_active_event` added via Migration 013 and verified.
- [x] Shortfall audit findings AUD4C-01, AUD4C-02, AUD4C-03 remediated and verified with regression tests.
- [x] Single-transaction composite recalculation (`recalculate_all_charges`) implemented.
- [x] API endpoints implemented with strict RBAC (`STAFF_ROLES`) and tenant isolation.
- [x] Full test suite green (421 passed, 23 skipped, 0 failed).
- [x] Frontend build green (10.63s).
- [x] Uncommitted working tree preserved (no staging, committing, or pushing).

**Verdict:** **Step 2 Implementation Complete. Phase 4C.3.2.4 ready for Independent Technical Audit.**

