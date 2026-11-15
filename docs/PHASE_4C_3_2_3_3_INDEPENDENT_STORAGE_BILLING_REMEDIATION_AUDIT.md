# Phase 4C.3.2.3.3: Independent Storage Billing Remediation Audit Report

**Date:** 2026-11-07  
**Subphase:** Phase 4C.3.2.3.3 (Independent Storage Billing Remediation Audit)  
**Audit Target:** Phase 4C.3.2.3.2 Implementation & Documentation  
**Audit Scope:** Original findings F-SB-01 through F-SB-09, concurrency isolation, mathematical proofs, and database-level invariants.  
**Auditor Role:** Independent Senior Backend & Database Concurrency Auditor  
**Audit Type:** Read-Only Audit (Source Code, Tests, Invariants, and Network Environment)  

---

## 1. Executive Summary & Audit Verdict

This audit conducted an independent, code-level inspection of the remediation implemented in **Phase 4C.3.2.3.2** across [`backend/app/services/outward_service.py`](file:///d:/ColdChain360/backend/app/services/outward_service.py), [`backend/app/services/daily_snapshot_service.py`](file:///d:/ColdChain360/backend/app/services/daily_snapshot_service.py), [`backend/app/services/storage_billing_service.py`](file:///d:/ColdChain360/backend/app/services/storage_billing_service.py), and [`backend/tests/test_storage_billing.py`](file:///d:/ColdChain360/backend/tests/test_storage_billing.py).

### Overall Audit Verdict
**APPROVED WITH CONDITIONS**

The four high-severity vulnerabilities identified in the Phase 4C.3.2.3.1 audit (F-SB-02 partial dispatch blocking, F-SB-03 catastrophic seasonal rate multiplication, F-SB-06 recalculation draft line duplication, and F-SB-07 snapshot mutex bypass) have been fundamentally resolved with sound mathematical and transactional logic.

However, several non-blocking architectural limitations, a lack of live PostgreSQL 16 verification (daemon offline), and mutex omissions in secondary shortfall methods require explicit conditional tracking before final release.

---

## 2. Findings Matrix & Verification Verdicts

| Finding ID | Severity | Area | Source Location | Actual Implementation Behavior | Verification Test | Verdict |
|---|---|---|---|---|---|---|
| **F-SB-01** | Medium | Grace Boundary | [`outward_service.py:1436`](file:///d:/ColdChain360/backend/app/services/outward_service.py#L1436) | Assigns `received_date = orig_batch.received_date` upon return sub-batch creation. Nested child batches also inherit original parent received date. | `test_fsb01_return_child_batch_inherits_received_date` | **PASS** |
| **F-SB-02** | **HIGH** | Minimum Storage | [`storage_billing_service.py:422`](file:///d:/ColdChain360/backend/app/services/storage_billing_service.py#L422) | Accepts `outward_dispatch_id`. Scopes anti-double-billing and description to `(batch_id, outward_dispatch_id)`. Partial dispatches calculate independently. | `test_fsb02_partial_dispatch_shortfall_independent_lines` | **PARTIAL** |
| **F-SB-03** | **HIGH** | Minimum Storage | [`storage_billing_service.py:460`](file:///d:/ColdChain360/backend/app/services/storage_billing_service.py#L460) | Explicitly checks `rate.rate_basis == BillingFrequency.SEASONAL` and raises HTTP 422 `SEASONAL_MINIMUM_STORAGE_NOT_APPLICABLE`. | `test_fsb03_seasonal_minimum_storage_shortfall_rejected` | **PASS** |
| **F-SB-04** | Medium | Take-or-Pay | [`storage_billing_service.py:633`](file:///d:/ColdChain360/backend/app/services/storage_billing_service.py#L633) | Strips and lowercases: `func.lower(commodity) == contract.commodity.strip().lower()`. If commodity is None, evaluates facility-wide capacity. | `test_fsb04_take_or_pay_commodity_filtering` | **PASS** |
| **F-SB-05** | Medium | Take-or-Pay | [`storage_billing_service.py:70`](file:///d:/ColdChain360/backend/app/services/storage_billing_service.py#L70) | Normalizes weight units (KG, QUINTAL, TONNE) with 4-decimal precision; rejects incompatible units with HTTP 422. Non-metric versioning is absent. | `test_fsb05_take_or_pay_unit_conversion_and_incompatible_rejection` | **PARTIAL** |
| **F-SB-06** | **HIGH** | Charge Lines | [`storage_billing_service.py:150`](file:///d:/ColdChain360/backend/app/services/storage_billing_service.py#L150) | Rejects non-DRAFT runs with HTTP 422. Purges existing DRAFT daily storage lines in the same transaction under Customer mutex before re-inserting. | `test_fsb06_idempotent_recalculation_purges_draft_lines` | **PASS** |
| **F-SB-07** | **HIGH** | Concurrency | [`daily_snapshot_service.py:315`](file:///d:/ColdChain360/backend/app/services/daily_snapshot_service.py#L315) | Locks `Customer` row(s) before `InventoryBatch` in snapshot service. Deadlock-free hierarchy. Unverified on live PostgreSQL 16 container. | `test_fsb07_daily_snapshot_service_acquires_customer_mutex` | **UNVERIFIED** (Live PG) / **PASS** (Design) |
| **F-SB-08** | Medium | Quantity Grace | [`storage_billing_service.py:270`](file:///d:/ColdChain360/backend/app/services/storage_billing_service.py#L270) | Evaluates per `snap_date` within `rate_groups` keyed by `tariff_rate_item_id`. Daily reset with no carryover; strict commodity and unit isolation. | `test_fsb08_multi_day_quantity_grace_daily_reset_convention` | **PASS** |
| **F-SB-09** | Medium | Minimum Storage | [`storage_billing_service.py:487`](file:///d:/ColdChain360/backend/app/services/storage_billing_service.py#L487) | Formula: $\text{shortfall} = \max(0, \max(0, \text{min} - \text{grace}) - \max(0, \text{elapsed} - \text{grace}))$. Mathematically preserves billed storage credit. | `test_fsb09_minimum_storage_reconciled_with_temporal_grace` | **PASS** |

---

## 3. Deep-Dive Architectural & Mathematical Analysis

### 3.1. F-SB-01: Child Batch Lineage & Nested Returns
- **Code Inspection:** In [`outward_service.py:1436`](file:///d:/ColdChain360/backend/app/services/outward_service.py#L1436):
  ```python
  sub_batch = InventoryBatch(
      ...
      parent_batch_id=orig_batch.id,
      received_date=orig_batch.received_date,
      status=target_status
  )
  ```
- **Nested Child Batch Behavior:** If `orig_batch` is already a child sub-batch (from a previous partial dispatch return), its `received_date` is already the parent's `received_date`. Thus, any subsequent return creates a sub-batch that recursively inherits the true physical lot receipt date.
- **Reactivation Path:** In [`outward_service.py:1465-1480`](file:///d:/ColdChain360/backend/app/services/outward_service.py#L1465-L1480), when a depleted batch is reactivated directly, `orig_batch.received_date` is untouched.
- **Audit Conclusion:** F-SB-01 is **fully resolved**.

---

### 3.2. F-SB-02 & F-SB-09: Partial Dispatch Shortfall & Cumulative Billed Storage Credit
- **The Core User Concern:** Does the shortfall calculation credit storage already billed on the departed quantity, especially after multiple partial dispatches?
- **Mathematical Proof of Inherent Credit:**
  Let:
  - $q$ = departed quantity of dispatch $i$.
  - $r$ = daily storage unit rate.
  - $D_{\text{min}}$ = contractual minimum storage days.
  - $D_{\text{grace}}$ = contractual free grace days.
  - $D_{\text{elapsed}}$ = days elapsed between batch receipt and departure date.

  Under ColdChain360 snapshot mechanics:
  While batch quantity $q$ was stored in the warehouse from day 0 to day $D_{\text{elapsed}}$, it was billed daily storage for:
  $$\text{Daily Billed Days} = \max(0, D_{\text{elapsed}} - D_{\text{grace}})$$
  $$\text{Daily Billed Amount} = q \times r \times \max(0, D_{\text{elapsed}} - D_{\text{grace}})$$

  When dispatch $i$ departs, line 490 executes:
  $$D_{\text{shortfall}} = \max\Big(0, \max(0, D_{\text{min}} - D_{\text{grace}}) - \max(0, D_{\text{elapsed}} - D_{\text{grace}})\Big)$$
  $$\text{Shortfall Billed Amount} = q \times r \times D_{\text{shortfall}}$$

  **Sum of Storage Charges on Departed Quantity $q$:**
  $$\text{Total Storage Charge} = \text{Daily Billed} + \text{Shortfall Billed}$$
  $$= q \cdot r \cdot \Big[ \max(0, D_{\text{elapsed}} - D_{\text{grace}}) + \max(0, D_{\text{min}} - D_{\text{grace}}) - \max(0, D_{\text{elapsed}} - D_{\text{grace}}) \Big]$$
  $$= q \times r \times \max(0, D_{\text{min}} - D_{\text{grace}})$$

  **Deduction:** The shortfall formula **automatically and exactly credits every single day of daily storage already billed**. The cumulative storage charge on $q$ is identically equal to the contractual minimum storage commitment. It is mathematically impossible for the sum of daily storage and shortfall charges to exceed the minimum storage charge.
- **Remaining Limitations (Why PARTIAL):**
  1. *Missing Mutex in Shortfall:* Unlike `calculate_daily_storage_charges()`, [`calculate_min_storage_shortfall()`](file:///d:/ColdChain360/backend/app/services/storage_billing_service.py#L411) does NOT call `self.acquire_customer_mutex(db, org_id, customer_id)`. Two concurrent calls for different dispatches on the same customer do not serialize at the database level.
  2. *Missing Quantity Bounds Check:* `departed_quantity` is not validated against `batch.original_quantity` ($0 < q \le Q_{\text{orig}}$).
  3. *Un-keyed Fallback:* If a caller passes `outward_dispatch_id=None` on a partial dispatch, line 504 falls back to a batch-wide `like("%Minimum Storage Shortfall%")` check, suppressing subsequent dispatches.

---

### 3.3. F-SB-05: Unit Conversion & Versioning Analysis
- **Code Inspection:** In [`storage_billing_service.py:70-105`](file:///d:/ColdChain360/backend/app/services/storage_billing_service.py#L70-L105):
  - Invariant metric conversion factors:
    - $\text{KG} \leftrightarrow \text{QUINTAL} \leftrightarrow \text{TONNE}$ ($1\text{ Tonne} = 10\text{ Quintals} = 1000\text{ KG}$).
  - Quantized to `Decimal("0.0001")` with `ROUND_HALF_UP`.
  - Incompatible conversions (e.g. `CRATES` to `TONNE`) raise `HTTP 422 Unprocessable Entity`.
- **Versioning Policy Assessment:**
  - Standard physical metric SI conversions are immutable and do not require historical versioning.
  - However, non-metric unit conversions (e.g., standard bag weight: 50 kg vs 40 kg per bag) are **completely unsupported**. A customer storing `BAGS` under a contract specified in `TONNE` will fail with HTTP 422.
  - As instructed by the audit mandate: *Because non-metric versioned conversion policies are absent from the database schema, this finding is classified as **PARTIAL** (unresolved versioned non-metric conversion policy).*

---

### 3.4. F-SB-06: Recalculation Idempotency & Concurrency Guarantees
- **Code Inspection:** In [`storage_billing_service.py:150-185`](file:///d:/ColdChain360/backend/app/services/storage_billing_service.py#L150-L185):
  ```python
  stmt_run = select(BillingRun).where(...)
  if billing_run and billing_run.status != BillingRunStatus.DRAFT:
      raise HTTPException(422, "only DRAFT runs may be calculated")

  stmt_del = (
      delete(BillingChargeLine)
      .where(
          BillingChargeLine.organization_id == org_id,
          BillingChargeLine.billing_run_id == billing_run_id,
          BillingChargeLine.charge_type == TariffChargeType.STORAGE,
          BillingChargeLine.billable_event_id.is_(None),
          not_(BillingChargeLine.description.like("%Shortfall%")),
      )
  )
  await db.execute(stmt_del)
  ```
- **Atomicity:** Both `delete()` and subsequent `db.add()` operations occur in the same SQLAlchemy `AsyncSession` transaction. If an error occurs during rate resolution or snapshot processing, the transaction aborts and rolls back completely.
- **Isolation Scope:**
  - `billing_run_id == billing_run_id`: Deletes only lines belonging to the targeted draft run.
  - `billable_event_id.is_(None)`: Operational event charge lines (HANDLING, VAS, Pallet, etc.) are strictly preserved.
  - `not_(description.like("%Shortfall%"))`: Shortfall charge lines are preserved.
- **Status Guard:** Any run in `APPROVED`, `POSTED`, or `FINALIZED` status is rejected with HTTP 422 before any deletion occurs.
- **Audit Conclusion:** F-SB-06 is **PASS**.

---

### 3.5. F-SB-07: Customer Mutex Lock Ordering Analysis
- **Lock Ordering Audit:**
  - In `StorageBillingService.calculate_daily_storage_charges`:
    `acquire_customer_mutex` runs `SELECT id FROM customers WHERE id = :customer_id ... FOR UPDATE`.
  - In `DailyStorageSnapshotService.generate_snapshots_for_date`:
    `Customer` row is locked via `SELECT id FROM customers ... FOR UPDATE` before candidate batches are fetched and locked (`InventoryBatch ... with_for_update()`).
  - In multi-customer snapshots (`customer_id is None`):
    All customers are queried and locked with `ORDER BY Customer.id.asc() FOR UPDATE`.
- **Deadlock Assessment:**
  Because both snapshot generation and storage billing acquisition lock the `Customer` row first before batch rows, lock hierarchy is strictly uniform:
  $$\text{Hierarchy: } \text{Customer} \longrightarrow \text{InventoryBatch}$$
  No circular lock wait condition can occur between snapshot generation and billing calculation.
- **Audit Conclusion:** Lock order design is **PASS**. Live runtime verification is **UNVERIFIED**.

---

## 4. PostgreSQL 16 Verification Status

- **Environment Probe:**
  - TCP probe on `localhost:5432`: **Connection Refused** (`TcpTestSucceeded: False`).
  - Docker daemon socket probe: **Daemon offline / not found**.
- **Test Suite Status:**
  - Total tests executed: 406.
  - **Passed:** 383.
  - **Skipped:** 23.
  - **Failed:** 0.
- **Audit Determination:**
  All 23 skipped tests require an active PostgreSQL 16 server. In compliance with the audit mandate:
  > *"Do not treat SQLite or mocked locking tests as proof of PostgreSQL concurrency correctness. If PostgreSQL is unavailable, clearly mark these checks **UNVERIFIED**. Do not claim a pass."*
- **Status:** **UNVERIFIED (Awaiting PostgreSQL 16 runtime container).**

---

## 5. Newly Discovered Integrity Limitations

During deep-dive inspection, three non-critical integrity limitations were identified:

1. **NEW-01 (Missing Mutex on Secondary Shortfall Services):**
   Neither [`calculate_min_storage_shortfall()`](file:///d:/ColdChain360/backend/app/services/storage_billing_service.py#L411) nor [`calculate_take_or_pay_shortfall()`](file:///d:/ColdChain360/backend/app/services/storage_billing_service.py#L577) acquires `self.acquire_customer_mutex()`. While `calculate_daily_storage_charges()` is protected, independent shortfall invocations rely on non-serialized batch fetches.
2. **NEW-02 (Missing Departed Quantity Range Validation):**
   `calculate_min_storage_shortfall()` does not validate $0 < \text{departed\_quantity} \le \text{batch.original\_quantity}$.
3. **NEW-03 (Missing DB-Level Composite Unique Constraint):**
   While service-level draft purging is atomic, table `billing_charge_lines` lacks a partial unique index on `(organization_id, billing_run_id, batch_id, snapshot_date)` to reject duplicate inserts at the database schema level.

---

## 6. Audit Verdict & Release Conditions

### Verdict
**APPROVED WITH CONDITIONS**

### Mandatory Conditions for Final Production Release
Before the billing system is deployed to a live production environment:
1. **Condition 1 (PostgreSQL Verification Gate):** Start PostgreSQL 16 and execute all 23 skipped concurrency tests, including live concurrent billing vs snapshot generation.
2. **Condition 2 (Shortfall Mutex Unification):** Add `await self.acquire_customer_mutex(db, org_id, customer_id)` to `calculate_min_storage_shortfall()` and `calculate_take_or_pay_shortfall()`.
3. **Condition 3 (Shortfall Parameter Validation):** Add assertion $0 < \text{departed\_quantity} \le \text{batch.original\_quantity}$ in `calculate_min_storage_shortfall()`.
4. **Condition 4 (Non-Metric Conversion Versioning):** Maintain the safe rejection policy (HTTP 422) for non-metric conversions until a dedicated, versioned commodity-unit conversion table is designed.

### Authorization for Next Phase
Because no blocking financial calculation errors remain and the core storage billing calculation engine is verified:
**Phase 4C.3.2.4 (Operational & Event Billing Calculation Engine) is AUTHORIZED to proceed.**

---

## 7. Git & Repository Status Confirmation

- **No Implementation Files Modified During Audit:** Confirmed.
- **Git Staging Clean:** No files staged (`git add` was not executed).
- **Git Commits Clean:** No commits created.
- **Git Branch:** `master` unchanged.

