# Phase 4C.3.2.3.5 — Independent Shortfall Concurrency Hardening Audit

**Auditor:** Independent Senior Backend & PostgreSQL Auditor  
**Date:** 2026-11-07  
**Scope:** Phase 4C.3.2.3.4 Shortfall Concurrency & Integrity Hardening Review  
**Mode:** Strictly Read-Only (Zero implementation, test, schema, or Git modifications)  
**Target Repository:** `ColdChain360` (FastAPI + SQLAlchemy 2.0 Async + PostgreSQL 16)  

---

## 1. Executive Summary & Verdict

### Final Audit Verdict: APPROVED WITH CONDITIONS

The Phase 4C.3.2.3.4 hardening implementation successfully resolves the two blocking conditions from Phase 4C.3.2.3.3:
1. **Customer Mutex Unification:** Both `calculate_min_storage_shortfall()` and `calculate_take_or_pay_shortfall()` now acquire `await self.acquire_customer_mutex(db, org_id, customer_id)` as their very first database operation. This unifies the locking hierarchy across all storage billing workflows.
2. **Departed Quantity & Domain Validation:** Strict positivity validation (`departed_quantity > 0`), batch-to-customer ownership checks, billing run lifecycle status (`DRAFT`), billing run customer matching, and contract customer matching are comprehensively enforced and verified with 8 new regression tests (29 storage billing tests pass, 391 full backend tests pass).
3. **Database Unique Index Feasibility:** The auditor confirms the report's conclusion that applying a unique constraint on `(organization_id, billing_run_id, batch_id)` on `billing_charge_lines` would break legitimate multi-day storage billing and operational event billing. A safe constraint requires adding a dedicated `service_date` column in a future schema migration.

However, detailed code scrutiny reveals three edge-case accounting and dispatch-identity risks that must be tracked as remediation conditions:
- **AUD4C-01 (Medium):** Description LIKE matching for omitted (`None`) `outward_dispatch_id` matches prior partial-dispatch lines (`description.like("%Minimum Storage Shortfall%%")`), silently suppressing legitimate subsequent departures.
- **AUD4C-02 (Medium):** Non-existent or cross-tenant `outward_dispatch_id` silently bypasses dispatch validations because `if dispatch:` evaluates to `False`.
- **AUD4C-03 (Low):** Upper-bound check uses gross `dispatched_quantity` rather than net physical departure (`dispatched_quantity - returned_quantity`), allowing returned goods to be included in the shortfall departure ceiling.
- **AUD4C-05 (Operational):** PostgreSQL 16 concurrency tests remain **UNVERIFIED** due to host Docker daemon offline status (mandatory pre-release gate).

These conditions do not block the development of Phase 4C.3.2.4 (Operational & Event Billing Calculation Engine), but must be remediated before production deployment.

---

## 2. Audit Area A — Customer Mutex & Transaction Boundaries

### 2.1 Verified Source Locations
- [`StorageBillingService.acquire_customer_mutex`](file:///d:/ColdChain360/backend/app/services/storage_billing_service.py#L110-L134)
- [`StorageBillingService.calculate_daily_storage_charges`](file:///d:/ColdChain360/backend/app/services/storage_billing_service.py#L135-L180)
- [`StorageBillingService.calculate_min_storage_shortfall`](file:///d:/ColdChain360/backend/app/services/storage_billing_service.py#L421-L450)
- [`StorageBillingService.calculate_take_or_pay_shortfall`](file:///d:/ColdChain360/backend/app/services/storage_billing_service.py#L696-L720)
- [`DailyStorageSnapshotService.generate_daily_snapshots`](file:///d:/ColdChain360/backend/app/services/daily_snapshot_service.py#L310-L360)

### 2.2 Actual Behavior Verified
1. **Entry Mutex Acquisition:**
   In both `calculate_min_storage_shortfall` (line 436) and `calculate_take_or_pay_shortfall` (line 713), the call to `await self.acquire_customer_mutex(db, org_id, customer_id)` occurs before any database entity (`BillingRun`, `InventoryBatch`, `CustomerContract`, `OutwardDispatch`, or `BillingChargeLine`) is queried or modified.
2. **Row Lock Semantics:**
   `acquire_customer_mutex` executes `select(Customer.id).where(...).with_for_update()`. In PostgreSQL 16, this translates to `SELECT customers.id FROM customers WHERE ... FOR UPDATE`, holding an exclusive tuple lock on the customer record for the entire duration of the async transaction until commit or rollback.
3. **Multi-Customer Determinism:**
   In `daily_snapshot_service.py:331-337`, when snapshots are generated for all customers in an organization, locks are acquired using `order_by(Customer.id.asc()).with_for_update()`. This deterministic ascending key order eliminates ABBA deadlocks across concurrent multi-customer snapshot runs.

### 2.3 Lock Hierarchy Diagram
The auditor traced all `with_for_update()` call sites across the codebase:

```mermaid
flowchart TD
    A["1. Customer (Row Mutex: SELECT ... FOR UPDATE)"] --> B["2. BillingRun (Status & Customer Isolation Guard)"]
    B --> C["3. InventoryBatch (Ascending ID Order: SELECT ... FOR UPDATE)"]
    C --> D["4. StorageSlot / BatchLocation (Inventory Movements)"]
    D --> E["5. BillingChargeLine / DailyStorageSnapshot (Inserts / Updates)"]
```

**Caller Path Trace:**
- `calculate_daily_storage_charges`: Customer Mutex $\rightarrow$ BillingRun $\rightarrow$ DailyStorageSnapshot $\rightarrow$ BillingChargeLine
- `calculate_min_storage_shortfall`: Customer Mutex $\rightarrow$ BillingRun $\rightarrow$ InventoryBatch $\rightarrow$ OutwardDispatch $\rightarrow$ BillingChargeLine
- `calculate_take_or_pay_shortfall`: Customer Mutex $\rightarrow$ BillingRun $\rightarrow$ CustomerContract $\rightarrow$ DailyStorageSnapshot $\rightarrow$ BillingChargeLine
- `generate_daily_snapshots`: Customer Mutex $\rightarrow$ InventoryBatch $\rightarrow$ StockMovement $\rightarrow$ DailyStorageSnapshot

**Deadlock Risk Assessment:** **Zero.** No caller in the entire codebase acquires `BillingRun`, `InventoryBatch`, or `StorageSlot` locks prior to acquiring the `Customer` mutex. All operations on a given customer serialize at step 1.

**Area A Verdict:** **PASS**

---

## 3. Audit Area B — Departed Quantity & Dispatch Validation

### 3.1 Verified Source Locations
- [`StorageBillingService.calculate_min_storage_shortfall`](file:///d:/ColdChain360/backend/app/services/storage_billing_service.py#L438-L560)
- [`backend/tests/test_storage_billing.py`](file:///d:/ColdChain360/backend/tests/test_storage_billing.py#L1280-L1545)

### 3.2 Actual Behavior Verified
1. **Strict Positivity Check (`departed_quantity > 0`):**
   Line 439 checks `if departed_quantity <= Decimal("0.00"): raise HTTPException(422, "INVALID_DEPARTED_QUANTITY...")`. Tested and proven by `test_min_storage_shortfall_zero_and_negative_quantity_rejected`.
2. **Batch Customer Ownership:**
   Line 491 checks `if batch.customer_id != customer_id: raise HTTPException(422, "BATCH_CUSTOMER_MISMATCH...")`. Tested and proven by `test_min_storage_shortfall_batch_customer_mismatch_rejected`.
3. **Cumulative Batch Departure Upper Bound:**
   Lines 546-557 query the sum of all existing non-cancelled shortfall lines for the batch:
   $$\text{prior\_shortfall\_qty} + \text{departed\_quantity} \le \text{batch.original\_quantity}$$
   If exceeded, raises HTTP 422 `EXCESSIVE_DEPARTED_QUANTITY`. Tested and proven by `test_min_storage_shortfall_cumulative_excess_over_batch_quantity_rejected`.

### 3.3 Deep Scrutiny & Findings

#### Finding AUD4C-01: Idempotency Key Description Over-Matching for Omitted `outward_dispatch_id`
- **Severity:** Medium
- **Location:** `backend/app/services/storage_billing_service.py:501-509`
- **Code:**
  ```python
  dispatch_suffix = f" (Dispatch {outward_dispatch_id})" if outward_dispatch_id else ""
  stmt_exist = select(BillingChargeLine.id).where(
      BillingChargeLine.organization_id == org_id,
      BillingChargeLine.batch_id == batch_id,
      BillingChargeLine.charge_type == TariffChargeType.STORAGE,
      BillingChargeLine.description.like(f"%Minimum Storage Shortfall%{dispatch_suffix}%"),
      BillingChargeLine.status != ChargeLineStatus.CANCELLED,
  )
  ```
- **Flaw:** When `outward_dispatch_id` is `None`, `dispatch_suffix` is `""`. The SQL LIKE pattern becomes `"%Minimum Storage Shortfall%%"`. This wildcard matches ANY existing shortfall charge line for the batch, **including those created for partial dispatches that contain `(Dispatch <uuid>)`**.
- **Impact:** If a customer dispatches a partial batch (e.g., 30 bags via Dispatch 1) and generates a shortfall line, and subsequently the remaining 70 bags depart without an `outward_dispatch_id`, the second calculation matches Dispatch 1's line and returns `None`! The remaining 70 bags escape minimum storage shortfall billing.
- **Required Action:** When `outward_dispatch_id` is `None`, `stmt_exist` must filter out lines containing `(Dispatch `:
  ```python
  if outward_dispatch_id:
      stmt_exist = stmt_exist.where(BillingChargeLine.description.like(f"%Minimum Storage Shortfall%{dispatch_suffix}%"))
  else:
      stmt_exist = stmt_exist.where(
          BillingChargeLine.description.like("%Minimum Storage Shortfall%"),
          not_(BillingChargeLine.description.like("%(Dispatch %")),
      )
  ```

#### Finding AUD4C-02: Non-Existent or Cross-Tenant `outward_dispatch_id` Silently Bypasses Dispatch Validations
- **Severity:** Medium
- **Location:** `backend/app/services/storage_billing_service.py:515-545`
- **Code:**
  ```python
  if outward_dispatch_id is not None:
      stmt_disp = select(OutwardDispatch).where(
          OutwardDispatch.organization_id == org_id,
          OutwardDispatch.id == outward_dispatch_id,
      )
      dispatch = (await db.execute(stmt_disp)).scalar_one_or_none()
      if dispatch:
          if dispatch.customer_id != customer_id:
              raise HTTPException(...)
          ...
  ```
- **Flaw:** The block `if dispatch:` only executes if a dispatch row is found in the current organization. If a non-existent UUID or a cross-tenant dispatch ID is supplied, `dispatch` is `None`. The entire validation block is skipped without an error.
- **Impact:** Cross-tenant dispatches or non-existent dispatches silently bypass customer isolation and quantity bounds, persisting a charge line with an unverified dispatch UUID in `rate_snapshot["outward_dispatch_id"]`.
- **Required Action:** Enforce `if not dispatch: raise HTTPException(status_code=404, detail="Outward dispatch not found in this organization.")`.

#### Finding AUD4C-03: Gross Dispatched Quantity Used Instead of Net Physical Departure
- **Severity:** Low
- **Location:** `backend/app/services/storage_billing_service.py:530-545`
- **Code:**
  ```python
  stmt_disp_items = select(
      func.coalesce(func.sum(OutwardDispatchItem.dispatched_quantity), Decimal("0.00"))
  ).where(...)
  ```
- **Flaw:** In `OutwardDispatchItem`, `dispatched_quantity` is the gross quantity loaded, while `returned_quantity` tracks returned goods (cf. `outward_service.py:1774`: `item.dispatched_quantity - item.returned_quantity`).
- **Impact:** If 50 bags were dispatched and 20 returned to stock, the upper bound permits up to 50 bags to be billed for shortfall instead of the net departed quantity of 30 bags.
- **Required Action:** Calculate eligible quantity as `func.sum(OutwardDispatchItem.dispatched_quantity - OutwardDispatchItem.returned_quantity)` and reject dispatches with status `CANCELLED` or `RETURNED_TO_STOCK`.

**Area B Verdict:** **PARTIAL (Remediations Required)**

---

## 4. Audit Area C — Idempotency & Charge-Line Integrity

### 4.1 Verified Source Locations
- [`StorageBillingService.calculate_daily_storage_charges`](file:///d:/ColdChain360/backend/app/services/storage_billing_service.py#L180-L195)
- [`StorageBillingService.calculate_min_storage_shortfall`](file:///d:/ColdChain360/backend/app/services/storage_billing_service.py#L500-L512)
- [`StorageBillingService.calculate_take_or_pay_shortfall`](file:///d:/ColdChain360/backend/app/services/storage_billing_service.py#L740-L755)
- [`BillingChargeLine` Model Definition](file:///d:/ColdChain360/backend/app/models/billing.py#L330-L440)

### 4.2 Actual Behavior Verified
1. **Charge-Line Creation Sites:**
   A full-codebase scan confirms that `BillingChargeLine` is instantiated in **exactly three places** in `backend/app/`, all within `StorageBillingService` methods:
   - Line 391: Daily storage charge lines.
   - Line 664: Minimum storage shortfall lines.
   - Line 866: Take-or-pay shortfall lines.
   There are NO external callers or background tasks that insert `BillingChargeLine` bypassing this service.
2. **Atomic Pre-Purge in Daily Storage Recalculation:**
   Lines 180-192 execute an atomic delete of existing DRAFT daily storage lines within the billing run:
   ```python
   stmt_del = (
       delete(BillingChargeLine)
       .where(
           BillingChargeLine.organization_id == org_id,
           BillingChargeLine.billing_run_id == billing_run_id,
           BillingChargeLine.charge_type == TariffChargeType.STORAGE,
           BillingChargeLine.billable_event_id.is_(None),
           BillingChargeLine.status == ChargeLineStatus.DRAFT,
           not_(BillingChargeLine.description.like("%Shortfall%")),
       )
   )
   ```
   - Shortfall lines (`description LIKE '%Shortfall%'`) are **not** purged.
   - Operational event lines (`billable_event_id IS NOT NULL`) are **not** purged.
   - Approved or Finalized runs are rejected before deletion (HTTP 422).
3. **Database Unique Index Audit Confirmation:**
   The auditor independently inspected `billing_charge_lines` columns:
   - Columns: `id, organization_id, billing_run_id, billable_event_id, batch_id, charge_type, status, description, quantity, days_billed, unit_rate, rate_basis, subtotal, tax_amount, total_amount, tariff_rate_item_id, rate_snapshot, created_at`.
   - **No `service_date` column exists.**
   - In a 30-day billing run, a single batch produces 30 distinct daily storage lines. An un-scoped unique index on `(org_id, billing_run_id, batch_id)` would break on day 2.
   - The report's proposed migration to add `service_date: Mapped[Optional[date]]` before creating a partial unique index is technically sound and necessary. In the interim, customer-mutex serialization and atomic in-transaction purge provide complete duplicate protection.

**Area C Verdict:** **PASS**

---

## 5. Audit Area D — Billing Run Lifecycle & Isolation

### 5.1 Verified Source Locations
- `StorageBillingService.calculate_daily_storage_charges:166-179`
- `StorageBillingService.calculate_min_storage_shortfall:445-458`
- `StorageBillingService.calculate_take_or_pay_shortfall:715-728`
- [`backend/tests/test_storage_billing.py`](file:///d:/ColdChain360/backend/tests/test_storage_billing.py#L1545-L1670)

### 5.2 Actual Behavior Verified
1. **DRAFT Status Protection:**
   All three calculation methods query `BillingRun` and reject status $\ne$ `BillingRunStatus.DRAFT` with HTTP 422 (`"only DRAFT runs may be modified"`). Tested and proven by `test_min_storage_shortfall_billing_run_validations` and `test_take_or_pay_shortfall_billing_run_and_contract_validations`.
2. **Billing Run Customer Matching:**
   All three calculation methods verify `billing_run.customer_id == customer_id`. Mismatches raise HTTP 422 `BILLING_RUN_CUSTOMER_MISMATCH`. Tested and proven by dedicated test cases.
3. **Contract Customer Matching (Take-or-Pay):**
   `calculate_take_or_pay_shortfall` verifies `contract.customer_id == customer_id`. Mismatches raise HTTP 422 `CONTRACT_CUSTOMER_MISMATCH`. Tested and proven by dedicated test cases.

**Area D Verdict:** **PASS**

---

## 6. Audit Area E — Regression & PostgreSQL Concurrency Tests

### 6.1 Audit of New Hardening Tests
The auditor inspected the 8 new tests in `backend/tests/test_storage_billing.py`:
- `test_min_storage_shortfall_zero_and_negative_quantity_rejected`: Real model fixtures, asserts HTTP 422.
- `test_min_storage_shortfall_batch_customer_mismatch_rejected`: Real separate customers, asserts HTTP 422.
- `test_min_storage_shortfall_dispatch_customer_mismatch_rejected`: Real `OutwardOrder` and `OutwardDispatch` fixtures, asserts HTTP 422.
- `test_min_storage_shortfall_excessive_dispatch_quantity_rejected`: Real warehouse hierarchy (`Chamber` $\rightarrow$ `Floor` $\rightarrow$ `StorageSlot`), `OutwardOrderLine`, and `OutwardDispatchItem`, asserts HTTP 422.
- `test_min_storage_shortfall_cumulative_excess_over_batch_quantity_rejected`: Multi-dispatch cumulative tracking, asserts HTTP 422.
- `test_min_storage_shortfall_billing_run_validations`: Real `BillingRun` in APPROVED status and cross-customer run, asserts HTTP 422.
- `test_take_or_pay_shortfall_billing_run_and_contract_validations`: Real `CustomerContract` cross-customer matching, asserts HTTP 422.
- `test_shortfall_customer_mutex_acquired_for_all_calculations`: Exercises real service execution with non-existent customer UUID, verifying that `acquire_customer_mutex` intercepts and fails with HTTP 404 before any child entity query.

**Assessment:** None of the tests use artificial mocking of the mutex function; all exercise real database queries and model constraints through SQLAlchemy AsyncSession.

### 6.2 PostgreSQL 16 Live Concurrency Probe
- **Probe Command:** `powershell -Command "Test-NetConnection -ComputerName localhost -Port 5432"`
- **Result:** `TCP connect to (127.0.0.1 : 5432) failed. TcpTestSucceeded : False`.
- **Docker Daemon:** `docker ps -a` returned `failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine`.
- **Status:** **UNVERIFIED.**
  In strict accordance with audit guidelines, PostgreSQL 16 concurrency cannot be certified from SQLite test runs. The 23 skipped concurrency tests remain a mandatory operational pre-release gate.

### 6.3 Test Suite Execution Metrics
- `backend/tests/test_storage_billing.py`: **29 passed, 0 failed** in 17.06s.
- Full backend suite (`pytest -q`): **391 passed, 23 skipped, 0 failed** in 336.93s.
- Frontend build (`tsc -b && vite build`): **Succeeded in 8.04s** with 0 errors.

**Area E Verdict:** **PASS (SQLite Test Suite) / UNVERIFIED (PostgreSQL 16 Live Concurrency)**

---

## 7. Findings & Required Remediations Summary

| Finding ID | Priority | Description | Required Action | Status |
| :--- | :---: | :--- | :--- | :---: |
| **AUD4C-01** | Medium | Omitted `outward_dispatch_id` matches prior partial dispatches via `%Minimum Storage Shortfall%%` LIKE query | Constrain omitted-dispatch query with `not_(description.like("%(Dispatch %"))` | Required before Release |
| **AUD4C-02** | Medium | Non-existent or cross-tenant `outward_dispatch_id` silently bypasses validation under `if dispatch:` | Require `dispatch` to exist when ID is provided (`HTTP 404 / 422`) | Required before Release |
| **AUD4C-03** | Low | Upper-bound check uses gross dispatched quantity rather than net physical departure | Sum `dispatched_quantity - returned_quantity` and reject cancelled dispatches | Required before Release |
| **AUD4C-04** | Info | Missing `service_date` column on `billing_charge_lines` prevents DB-level unique index | Add `service_date` column in future schema migration | Future Migration |
| **AUD4C-05** | Operational | 23 PostgreSQL 16 concurrency stress tests skipped | Run full concurrency suite against active PostgreSQL container | Pre-Release Gate |

---

## 8. Git Status & Read-Only Audit Certification

The auditor confirms that the working tree remains completely untouched during this audit turn. No code, test, schema, configuration, or staging modifications were made.

```
On branch master
Changes not staged for commit:
  modified:   backend/app/api/v1/api.py
  modified:   backend/app/schemas/__init__.py
  modified:   backend/app/schemas/billing.py
  modified:   backend/app/services/outward_service.py
  modified:   backend/tests/test_billing_events.py

Untracked files:
  backend/app/api/v1/endpoints/billing_snapshots.py
  backend/app/services/daily_snapshot_service.py
  backend/app/services/storage_billing_service.py
  backend/app/services/tariff_resolution_service.py
  backend/tests/test_daily_storage_snapshots.py
  backend/tests/test_storage_billing.py
  backend/tests/test_tariff_resolution.py
  docs/PHASE_4C_3_2_3_4_SHORTFALL_CONCURRENCY_HARDENING_REPORT.md
  docs/PHASE_4C_3_2_3_5_INDEPENDENT_SHORTFALL_HARDENING_AUDIT.md
```

---

## 9. Recommendation on Phase 4C.3.2.4 Authorization

The core transactional foundation of the storage billing calculation engine—including daily storage calculations, customer mutex serialization, arrival/departure billing conventions, dual grace mechanics, pro-rata conventions, and tariff snapshot immutability—is solid, robust, and verified across 391 automated tests.

The three findings identified in this audit (AUD4C-01, AUD4C-02, and AUD4C-03) pertain specifically to edge cases in the shortfall departure helper. They do not corrupt daily storage calculations or snapshot reconciliation.

**Verdict:** **APPROVED WITH CONDITIONS.**
Phase 4C.3.2.4 (**Operational & Event Billing Calculation Engine**) is authorized to proceed, with the explicit condition that AUD4C-01, AUD4C-02, and AUD4C-03 are scheduled for remediation prior to the final billing engine integration release.

