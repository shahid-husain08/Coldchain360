# ColdChain360 — Phase 4C.3.1.5: Snapshot Integrity Independent Verification Audit

**Audit Date:** 2026-11-07  
**Auditor:** Lead System Architect & Financial Safety Auditor (Read-Only Independent Audit)  
**Subject:** Code-Level Verification of Phase 4C.3.1.4 Snapshot Integrity Remediations  
**Baseline Commit:** `b2ad25d` (`feat(billing): add commercial billing event capture`)  
**Reference Document:** `docs/PHASE_4C_3_1_4_SNAPSHOT_INTEGRITY_REMEDIATION_REPORT.md`  
**Audit Scope:** Read-Only Verification of Source Code, Models, Services, and Test Implementations  
**Audit Verdict:** **APPROVED WITH CONDITIONS** (Phase 4C.3.2 Authorized Under Documented Conditions)

---

## 1. Executive Summary & Audit Verdict

This audit performs a strict, code-level independent verification of the remediations reported in Phase 4C.3.1.4:
1. **V-01:** Gate-pass cancellation slot capacity & unit accounting invariants.
2. **V-02:** Dual sealing of snapshots for `APPROVED` and `FINALIZED` billing runs.
3. **V-03:** Opening movement provenance verification for GRN, child-return, and standalone batches.
4. **V-05:** PostgreSQL 16 staging environment status.

### Audit Verdict: **APPROVED WITH CONDITIONS**

The daily snapshot engine, stock movement reconstruction, and gate-pass cancellation capacity safeguards are structurally sound, logically correct, and backed by **324 passing backend automated tests**. The codebase is in a sufficiently reliable state to proceed to **Phase 4C.3.2 (Tariff Resolution & Billing Run Calculations)** under four specific conditions detailed herein.

### Summary of Conditions & Findings

| Finding ID | Severity | Area | Description | Status & Required Action |
| :--- | :--- | :--- | :--- | :--- |
| **AUD-01** | **Medium** | V-03 Provenance | In `reconstruct_batch_closing_quantity()`, child batches check `if earliest_ref_id:`, allowing `None` reference IDs to bypass the `OutwardDispatchReturn` lookup. | Condition for Phase 4C.3.2: Enforce `earliest_ref_id is not None` for child return batches. |
| **AUD-02** | **Medium** | V-02 Concurrency | `check_snapshot_finalized_billing_conflict()` performs an unshared/unlocked `SELECT` on `BillingRun`. A race exists where a billing run could transition to `APPROVED` concurrently after the conflict check but before snapshot commit. | Documented architectural serialization strategy; to be enforced in Phase 4C.3.2 billing run approval service. |
| **AUD-03** | **Low** | Test Coverage | Missing 3 specific edge-case tests: (1) negative test for child batch return ID mismatch, (2) explicit test for snapshot update under `APPROVED` run, (3) concurrent test for gate-pass cancellation racing with inward GRN. | Add to test suite during Phase 4C.3.2 staging preparation. |
| **AUD-04** | **Operational** | Staging Gate | PostgreSQL 16 is unavailable on localhost (port 5432 closed; Docker inactive). 23 concurrency tests remain unexecuted. | Retained as mandatory staging deployment gate. |

---

## 2. Detailed Verification Findings

### 2.1 Area 1: V-01 — Concurrent Capacity Safety

#### Code Inspection
- **File:** [`backend/app/services/outward_service.py`](file:///d:/ColdChain360/backend/app/services/outward_service.py) (`cancel_gate_pass`, lines 1740-1995)
- **File:** [`backend/app/services/inventory_service.py`](file:///d:/ColdChain360/backend/app/services/inventory_service.py) (`calculate_slot_capacity_accounting`, lines 174-239)

#### Findings:
1. **Pre-Validation Slot Locking:**
   - Line 1807 extracts unique destination slots:
     `distinct_dest_slots = sorted(list(set(item.storage_slot_id for item in unreturned_items)))`.
   - Line 1814 acquires row locks:
     `slots_map = await lock_storage_slots_deterministic(db, org_id, distinct_dest_slots)`.
   - Row locks are acquired in ascending UUID order with `.with_for_update()` before capacity is calculated or stock is modified.
2. **Aggregation of Restitution Quantities for Shared Slots:**
   - Lines 1838-1866 iterate over `unreturned_items` and accumulate total required restitution per slot:
     ```python
     slot_restitution_totals[dest_slot.id] = (
         slot_restitution_totals.get(dest_slot.id, Decimal("0.00")) + ret_qty
     )
     ```
   - Lines 1869-1883 iterate over `slot_restitution_totals.items()`, validating `required_qty > avail_cap` across the aggregate requirement.
3. **Capacity Accounting Invariants:**
   - `calculate_slot_capacity_accounting()` computes:
     - `physical_inventory = sum(BatchLocation.current_quantity)` (lines 190-196)
     - `active_reservations = sum(max(0, reserved - received))` for unexpired active bookings (`PENDING`, `CONFIRMED`, `PARTIALLY_RECEIVED`) (lines 198-222)
     - `total_committed = physical_inventory + active_reservations` (line 225)
     - `available_capacity = slot_capacity - total_committed` (line 226)
   - Capacity accounting reflects both physical stock and pending inward reservations.
4. **Single Transaction & Failure Semantics:**
   - All locks, validations, and updates occur within a single database transaction on session `db`.
   - Lines 1987-1990:
     ```python
     await db.commit()
     except Exception:
         await db.rollback()
         raise
     ```
   - If capacity is exceeded at lines 1874-1882 (`HTTPException(409)`), or if unit mismatch occurs at lines 1845-1862, the transaction executes `await db.rollback()`.
   - Zero partial records (no batch balance changes, no location modifications, no return records, no movements, and no order line updates) persist on failure.
5. **Lock Ordering Consistency:**
   - Hierarchy: `OutwardDispatch` $\rightarrow$ `GatePass` $\rightarrow$ `OutwardOrder` $\rightarrow$ `OutwardOrderLine` $\rightarrow$ `StorageSlot` $\rightarrow$ `BatchLocation` $\rightarrow$ `InventoryBatch`.
   - Inward GRN approval locks: `Booking` $\rightarrow$ `BookingAllocation` $\rightarrow$ `StorageSlot`.
   - Both services acquire `StorageSlot` locks via `lock_storage_slots_deterministic` in ascending UUID order. Deadlocks between outward cancellation and inward receipt are mathematically precluded by this uniform global ordering.
6. **Concurrent Inward Receipt Race & Test Analysis:**
   - When gate-pass cancellation and GRN approval target the same `StorageSlot`, row-level locking on `StorageSlot` serializes the two transactions. The second transaction unblocks only after the first commits, reading the updated `BatchLocation` balances.
   - **AUDIT NOTICE:** While the locking mechanism is architecturally correct, **no dedicated automated concurrency test exists** where `cancel_gate_pass` and `approve_goods_receipt` execute concurrently via `asyncio.gather` against PostgreSQL.
   - *Missing Test Identified:* `test_concurrent_cancel_gate_pass_and_goods_receipt_competing_for_slot_capacity`.

---

### 2.2 Area 2: V-02 — Billing-Period Snapshot Protection

#### Code Inspection
- **File:** [`backend/app/services/daily_snapshot_service.py`](file:///d:/ColdChain360/backend/app/services/daily_snapshot_service.py) (lines 58-88, 474-500)
- **File:** [`backend/tests/test_daily_storage_snapshots.py`](file:///d:/ColdChain360/backend/tests/test_daily_storage_snapshots.py) (lines 818-915, 1117-1180, 2256-2315)

#### Findings:
1. **Status Protection Correctness:**
   - In `check_snapshot_finalized_billing_conflict()`:
     ```python
     protected_statuses = [BillingRunStatus.FINALIZED, BillingRunStatus.APPROVED]
     run_query = (
         select(BillingRun.run_number)
         .where(
             BillingRun.organization_id == org_id,
             BillingRun.customer_id == customer_id,
             BillingRun.status.in_(protected_statuses),
             BillingRun.period_start <= snapshot_date,
             BillingRun.period_end >= snapshot_date,
         )
         .order_by(BillingRun.created_at.desc())
         .limit(1)
     )
     ```
   - Both `APPROVED` and `FINALIZED` runs prevent snapshot generation. `VOIDED`, `DRAFT`, `CALCULATING`, and `CALCULATED` runs correctly permit snapshot generation.
2. **Organization, Customer, and Boundary Scoping:**
   - Filters on `organization_id == org_id` and `customer_id == customer_id`.
   - Date range check `period_start <= snapshot_date` and `period_end >= snapshot_date` is strictly inclusive, protecting the entire billing span.
3. **Dual Guarding (Insertion and Update):**
   - In `generate_daily_snapshots_for_date()`, `check_snapshot_finalized_billing_conflict()` is called at line 477, directly *before* line 501 (`if existing_snap:`) and line 512 (`else:` new snapshot).
   - If a conflict is detected, it logs an error discrepancy and calls `continue`, bypassing both the update branch and insertion branch.
4. **Concurrency Window Analysis (AUD-02):**
   - `check_snapshot_finalized_billing_conflict()` executes a non-locking `SELECT` on `BillingRun` without `FOR SHARE` or `FOR UPDATE`.
   - *Theoretical Race Condition:*
     1. Snapshot generation worker begins for customer $C$ covering date $D$.
     2. Billing run $R$ for customer $C$ covering date $D$ is in status `CALCULATED`.
     3. Conflict check reads $R$, sees status `CALCULATED`, and returns `is_conflict = False`.
     4. A billing manager approves run $R$ (`UPDATE billing_runs SET status = 'APPROVED' WHERE id = ...; COMMIT;`).
     5. Snapshot worker writes modified snapshots for date $D$ and commits.
     6. Snapshot values have changed under an approved billing run.
   - *Architectural Serialization Strategy for Phase 4C.3.2:*
     When authoring the billing run approval service in Phase 4C.3.2:
     - The approval endpoint (`approve_billing_run`) must acquire an exclusive lock or advisory lock on `(organization_id, customer_id, period)`.
     - Alternatively, snapshot generation should lock overlapping `BillingRun` records with `FOR SHARE` (`select(BillingRun.id)...with_for_update(read=True)`), preventing approval status transition until snapshot generation finishes and commits.
5. **Test Coverage Analysis:**
   - `FINALIZED` status has separate, explicit tests for both update and insertion:
     - **Update:** `test_snapshot_used_by_finalized_billing_run_not_silently_rewritten` (L818)
     - **Insertion:** `test_new_snapshot_insertion_into_finalized_period_rejected` (L1117)
   - `APPROVED` status:
     - **Insertion:** `test_approved_billing_run_blocks_snapshot_insertion_and_update` (L2256) tests the insertion path.
     - **Update:** Not tested with a separate, dedicated test (the update branch relies on the identical pre-check).

---

### 2.3 Area 3: V-03 — Opening Movement Provenance

#### Code Inspection
- **File:** [`backend/app/services/daily_snapshot_service.py`](file:///d:/ColdChain360/backend/app/services/daily_snapshot_service.py) (lines 114-229)
- **File:** [`backend/tests/test_daily_storage_snapshots.py`](file:///d:/ColdChain360/backend/tests/test_daily_storage_snapshots.py) (lines 2350-2670)

#### Findings:
1. **GRN-Origin Batches (`batch_grn_id is not None`):**
   - Lines 172-179:
     ```python
     if earliest_ref_type not in {"GOODS_RECEIPT", "GRN"} or earliest_ref_id != batch_grn_id:
         return Decimal("0.00"), 0, None, False, False, (
             f"Opening movement provenance mismatch for GRN batch..."
         )
     ```
   - Strictly enforces that the opening movement has `reference_type` of `GOODS_RECEIPT` or `GRN` and `reference_id` matching `batch.goods_receipt_id`.
   - Verified by `test_provenance_valid_grn_origin_batch`, `test_provenance_missing_original_grn_movement_rejected`, and `test_provenance_grn_reference_id_mismatch_rejected`.
2. **Child Batches (`batch_parent_id is not None`) & Identified Vulnerability (AUD-01):**
   - Lines 180-203:
     ```python
     elif batch_parent_id is not None:
         if earliest_ref_type != "DISPATCH_RETURN":
             return Decimal("0.00"), ..., (f"Opening movement provenance mismatch...")
         if earliest_ref_id:
             ret_rec = (await db.execute(
                 select(OutwardDispatchReturn.id)
                 .where(
                     OutwardDispatchReturn.id == earliest_ref_id,
                     OutwardDispatchReturn.organization_id == org_id,
                     or_(
                         OutwardDispatchReturn.receiving_batch_id == batch_id,
                         OutwardDispatchReturn.original_batch_id == batch_parent_id,
                     ),
                 )
             )).scalar_one_or_none()
             if not ret_rec:
                 return Decimal("0.00"), ..., (f"Opening movement provenance mismatch...")
     ```
   - **VULNERABILITY IDENTIFIED:** Line 187 uses `if earliest_ref_id:`. If a movement has `reference_type == "DISPATCH_RETURN"` but `reference_id == None`, the lookup is skipped entirely, passing validation!
   - *Remediation Condition for Phase 4C.3.2:*
     Replace `if earliest_ref_id:` with an explicit check that `earliest_ref_id is not None` (reject if `None`), ensuring every child batch strictly links to a valid `OutwardDispatchReturn` record.
3. **Standalone Batches:**
   - Lines 205-212: Rejects secondary movements (`ADJUSTMENT`, `TRANSFER`, `OUTWARD`, `GATE_PASS_CANCEL`, `DISPATCH_RETURN`) from serving as opening movements for standalone batches.
   - Verified by `test_provenance_standalone_batch_secondary_opening_rejected`.
4. **Timestamp Tie-Breaking:**
   - Lines 130-141 implement SQL `case` ordering:
     1. Inward opening movements (`GOODS_RECEIPT`, `GRN`, `MANUAL_IN`, `OPENING_STOCK`, `INITIAL_BALANCE`): weight 1.
     2. `TRANSFER`: weight 2.
     3. `ADJUSTMENT`: weight 3.
     4. `OUTWARD`: weight 4.
     5. Secondary `INWARD` (`DISPATCH_RETURN`, `GATE_PASS_CANCEL`): weight 5.
   - Prevents microsecond collisions from misordering opening movements behind secondary returns or adjustments.
5. **Batch Genesis Coverage:**
   - Covers all 3 batch creation paths in the system: GRN receipts, dispatch return sub-batches, and standalone opening stock.

---

### 2.4 Area 4: Regression and Test Coverage Review

#### Test Suite Metrics
- Total tests collected: **347**
- Passing tests: **324** (SQLite in-memory)
- Skipped tests: **23** (Live PostgreSQL 16 concurrency tests)
- Failed tests: **0**

#### Detailed Inspection of Skipped Tests
All 23 skipped tests were inspected. Every skip is guarded by a connection check to port 5432 (`pytest.skip("Live PostgreSQL container not reachable")`):
- `test_auth.py:279` (1 test)
- `test_billing_events.py:959` (1 test)
- `test_bookings.py:1015` (1 test)
- `test_commercial.py:1297` (1 test)
- `test_customers.py:662` (1 test)
- `test_daily_storage_snapshots.py:1058` (1 test: `test_concurrent_snapshot_generation_does_not_duplicate`)
- `test_dashboard.py:1826` (1 test)
- `test_goods_receipts.py:1643, 1810, 1996` (3 tests)
- `test_inventory.py:1327, 1397, 1468, 1540` (4 tests)
- `test_outward_dispatch.py:1907, 1950, 2018, 2101, 2194, 2418, 2465, 2568` (8 tests)
- `test_warehouses.py:563` (1 test)

Zero business logic tests were skipped.

---

### 2.5 Area 5: PostgreSQL Staging Status

- **Host Loopback 127.0.0.1:5432:** `TcpTestSucceeded: False` (Port closed).
- **Docker Engine:** `npipe:////./pipe/dockerDesktopLinuxEngine: The system cannot find the file specified` (Daemon inactive).
- **Staging Gate Classification:**
  **UNVERIFIED — PostgreSQL 16 concurrency tests not executed**.
  This status is explicitly retained and must be validated in staging or CI prior to production deployment.

---

## 3. Phase 4C.3.2 Readiness Decision

### Audit Verdict: **APPROVED WITH CONDITIONS**

The snapshot integrity foundation and event journal are ready for **Phase 4C.3.2: Tariff Resolution & Billing Run Calculations**, subject to the following 4 engineering conditions:

### Engineering Conditions for Phase 4C.3.2:
1. **Child Batch Return ID Non-Null Enforcement (AUD-01):**
   In `reconstruct_batch_closing_quantity()`, require `earliest_ref_id is not None` when `batch_parent_id is not None`, rejecting opening movements with null reference IDs.
2. **Approval-Snapshot Concurrency Serialization (AUD-02):**
   When implementing Phase 4C.3.2 `approve_billing_run()`, implement locking or transaction checks preventing concurrent snapshot regeneration while a billing run is being approved.
3. **Missing Test Additions (AUD-03):**
   Add dedicated regression tests for:
   - Child batch with invalid return reference ID (rejected with 409).
   - Snapshot update attempt under an `APPROVED` billing run (rejected with conflict).
   - Concurrent gate-pass cancellation racing against inward GRN approval on PostgreSQL.
4. **Mandatory PostgreSQL Staging Gate (AUD-04):**
   Execute all 23 skipped concurrency tests on a live PostgreSQL 16 instance prior to production release.

---

### Verification Sign-Off
- **Source Files Verified:**
  - [`backend/app/services/outward_service.py`](file:///d:/ColdChain360/backend/app/services/outward_service.py)
  - [`backend/app/services/daily_snapshot_service.py`](file:///d:/ColdChain360/backend/app/services/daily_snapshot_service.py)
  - [`backend/app/services/inventory_service.py`](file:///d:/ColdChain360/backend/app/services/inventory_service.py)
  - [`backend/app/services/goods_receipt_service.py`](file:///d:/ColdChain360/backend/app/services/goods_receipt_service.py)
  - [`backend/tests/test_daily_storage_snapshots.py`](file:///d:/ColdChain360/backend/tests/test_daily_storage_snapshots.py)
- **Scope Compliance:** Read-only audit completed. Zero source, test, or migration files modified. Git working directory untouched. Phase 4C.3.2 code not authored.

