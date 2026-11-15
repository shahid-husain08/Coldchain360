# Phase 4C.3.1.1 — Daily Snapshot Integrity Audit Report

**ColdChain360 — Multi-Tenant Cold Storage Management SaaS Platform**  
**Audit Phase:** Phase 4C.3.1.1 — Daily Storage Snapshot Integrity Audit  
**Auditor:** Principal Financial Software Systems Architect & Database Integrity Auditor  
**Date:** November 7, 2026  
**Target Service:** `DailyStorageSnapshotService` ([`backend/app/services/daily_snapshot_service.py`](file:///d:/ColdChain360/backend/app/services/daily_snapshot_service.py))  
**Git Checkpoint Reference:** Commit `b2ad25d` (`feat(billing): add commercial billing event capture`)  
**Audit Scope:** Read-only, code-level integrity audit verifying stock movement reconstruction, historical completeness, depletion/restoration, finalized billing protection, concurrency/locking behavior, and timezone cutoff semantics.

---

## 1. Audit Verdict & Executive Summary

### Verdict: APPROVED WITH CONDITIONS

The core architecture of `DailyStorageSnapshotService` represents a substantial advancement in financial and physical stock integrity for ColdChain360:
1. It reconstructs daily physical balances directly from the append-only [`StockMovement`](file:///d:/ColdChain360/backend/app/models/inventory.py) ledger rather than relying on unfulfilled allocations or mutable batch balances.
2. It correctly implements business decision **BD-1**: arrival day is billable ($\text{balance} > 0$ at midnight cutoff) and departure day is free ($\text{closing\_quantity} = 0.00$ at midnight cutoff).
3. It writes exactly one zero-balance snapshot on the date of batch depletion (`is_depleted: True`) and skips subsequent depleted days, successfully preventing unbounded database table bloat.
4. It enforces database uniqueness via `uq_daily_storage_snapshots_org_batch_date` and orders candidate batches deterministically (`id ASC FOR UPDATE`) to prevent deadlocks.

However, the audit identified **two High-severity integrity vulnerabilities** in finalized billing protection and dispatch cancellation, along with **three Medium-severity architectural limitations** that must be addressed or strictly guarded before Phase 4C.3.2 (Tariff Resolution & Billing Calculation Engine) commences.

---

## 2. Findings Summary Matrix

| ID | Severity | Category | Title | Code Location | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **F-01** | **HIGH** | Finalized Protection | Insertion Bypass: Snapshots Created in Closed/Finalized Periods | [`daily_snapshot_service.py:328-364`](file:///d:/ColdChain360/backend/app/services/daily_snapshot_service.py#L328-L364) | Action Required |
| **F-02** | **HIGH** | Operational Disconnect | Gate Pass Cancellation Reverses Billing but Does Not Compensate Stock | [`outward_service.py:1270-1274`](file:///d:/ColdChain360/backend/app/services/outward_service.py#L1270-L1274), [`1717-1777`](file:///d:/ColdChain360/backend/app/services/outward_service.py#L1717-L1777) | Action Required |
| **F-03** | **MEDIUM** | Finalized Protection | Overly Narrow Conflict Scope via `BillingChargeLine` Inner Join | [`daily_snapshot_service.py:70-85`](file:///d:/ColdChain360/backend/app/services/daily_snapshot_service.py#L70-L85) | Action Required |
| **F-04** | **MEDIUM** | Concurrency / Testing | PostgreSQL Concurrency Test Missing `session.commit()` | [`test_daily_storage_snapshots.py:1085-1099`](file:///d:/ColdChain360/backend/tests/test_daily_storage_snapshots.py#L1085-L1099) | Action Required |
| **F-05** | **MEDIUM** | Concurrency / Perf | Lock Bloat & Operational Starvation in Range Generation | [`billing_snapshots.py:109-121`](file:///d:/ColdChain360/backend/app/api/v1/endpoints/billing_snapshots.py#L109-L121) | Action Required |
| **F-06** | **LOW** | Timezone Ownership | Timezone Hardcoded to `"Asia/Kolkata"` with No Organization/Warehouse Column | [`daily_snapshot_service.py:17-18`](file:///d:/ColdChain360/backend/app/services/daily_snapshot_service.py#L17-L18) | Documented |
| **F-07** | **LOW** | Auditability | Reconciliation Discrepancies Ephemeral in HTTP Responses | [`daily_snapshot_service.py:229-253`](file:///d:/ColdChain360/backend/app/services/daily_snapshot_service.py#L229-L253), [`336-350`](file:///d:/ColdChain360/backend/app/services/daily_snapshot_service.py#L336-L350) | Documented |
| **F-08** | **LOW** | Historical Completeness| Unchecked Assumption: `movement_count > 0` Equated to Complete History | [`daily_snapshot_service.py:228-239`](file:///d:/ColdChain360/backend/app/services/daily_snapshot_service.py#L228-L239) | Documented |

---

## 3. Detailed Audit Findings & Reproduction Scenarios

### F-01 (HIGH) — Insertion Bypass: Snapshots Created in Closed/Finalized Periods

#### Verified Fact
In `DailyStorageSnapshotService.generate_snapshots_for_date()`, the protection check `check_snapshot_finalized_billing_conflict()` is invoked **strictly within the update branch** (`if existing_snap:`):
```python
# daily_snapshot_service.py:322-378
if existing_snap:
    if existing_snap.closing_quantity == closing_qty and not force_recalculate:
        unchanged_count += 1
        continue

    # Conflict Check: Is the snapshot protected by a FINALIZED billing run?
    is_conflict, run_num = await check_snapshot_finalized_billing_conflict(...)
    if is_conflict:
        # Skips update and flags discrepancy
        ...
        continue
    ...
else:
    # INSERTION BRANCH: No conflict check performed!
    new_snap = DailyStorageSnapshot(
        organization_id=org_id,
        customer_id=batch.customer_id,
        ...
    )
    db.add(new_snap)
    created_count += 1
```

#### Impact & Reproduction Scenario
1. Customer $C$ has a finalized billing run for October 2026 (`period_start = 2026-10-01`, `period_end = 2026-10-31`, `status = FINALIZED`).
2. Due to a previous omission, delayed cutover, or backdated batch creation, no snapshot existed for batch $B$ on `2026-10-15`.
3. An administrative user calls `/api/v1/billing-snapshots/generate` for `business_date = 2026-10-15`.
4. `existing_snap` is `None`. The code executes the `else:` branch, creating and persisting a brand-new snapshot for `2026-10-15` without checking whether October 2026 is finalized.
5. **Result:** Financial history for a closed, finalized billing period is retroactively altered by creating a snapshot that was never billed, introducing an unreconciled discrepancy between billed storage days and snapshot records.

#### Required Remediation
Move `check_snapshot_finalized_billing_conflict()` **before** branching on `if existing_snap:`. If a finalized billing run covers `business_date`, reject both updates and new insertions for that customer/batch.

---

### F-02 (HIGH) — Gate Pass Cancellation Reverses Billing but Does Not Compensate Stock

#### Verified Fact
1. When an outward dispatch is executed ([`outward_service.py:1079`](file:///d:/ColdChain360/backend/app/services/outward_service.py#L1079)), physical inventory is decremented and a `StockMovement` of type `OUTWARD` is appended.
2. If the gate pass is subsequently cancelled at the gate ([`outward_service.py:1717-1784`](file:///d:/ColdChain360/backend/app/services/outward_service.py#L1717-L1784)):
   - `gate_pass.status = GatePassStatus.CANCELLED_AT_GATE` is set.
   - `billing_event_service.record_gate_pass_cancelled_events()` generates `HANDLING_REVERSAL` billable events.
   - **No compensating `StockMovement` is created.**
   - `InventoryBatch.current_quantity` remains decremented.
3. If an operator subsequently attempts to return the physical goods to stock via `record_dispatch_return()` ([`outward_service.py:1270-1274`](file:///d:/ColdChain360/backend/app/services/outward_service.py#L1270-L1274)):
```python
if gate_pass.status == GatePassStatus.CANCELLED_AT_GATE:
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Cannot process return on a cancelled gate pass.",
    )
```
The return is explicitly blocked!

#### Impact & Reproduction Scenario
1. 100 bags are dispatched; `StockMovement(OUTWARD, qty=100)` is written. The batch balance drops to 0 (depleted).
2. The gate pass is cancelled before departure because the transport vehicle failed inspection.
3. Handling billing events are reversed (the customer is not charged for outward handling).
4. However, `cancel_gate_pass()` did not return stock, and `record_dispatch_return()` rejects any return because the gate pass is already marked `CANCELLED_AT_GATE`.
5. The 100 bags physically remain on the warehouse dock or are returned to storage slots manually without a movement.
6. `DailyStorageSnapshotService` reconstructs closing balance as `100 - 100 = 0 bags`.
7. **Result:** The physical goods are stored in the cold chamber, but the customer is never billed storage for them because the snapshot service treats them as permanently dispatched.

#### Required Remediation
Ensure that whenever a gate pass is cancelled before departure, either:
- `cancel_gate_pass()` atomically appends compensating `INWARD` stock movements and restores `InventoryBatch.current_quantity`, OR
- The system mandates calling `record_dispatch_return()` *prior* to gate pass cancellation, and allows returning items on a cancelled gate pass if unreturned quantities remain.

---

### F-03 (MEDIUM) — Overly Narrow Conflict Scope via `BillingChargeLine` Inner Join

#### Verified Fact
[`check_snapshot_finalized_billing_conflict()`](file:///d:/ColdChain360/backend/app/services/daily_snapshot_service.py#L57-L89) joins `BillingRun` with `BillingChargeLine`:
```python
# daily_snapshot_service.py:70-85
run_query = (
    select(BillingRun.run_number)
    .join(BillingChargeLine, BillingChargeLine.billing_run_id == BillingRun.id)
    .where(
        BillingRun.organization_id == org_id,
        BillingRun.customer_id == customer_id,
        BillingRun.status == BillingRunStatus.FINALIZED,
        BillingRun.period_start <= snapshot_date,
        BillingRun.period_end >= snapshot_date,
        or_(
            BillingChargeLine.batch_id == batch_id,
            BillingChargeLine.batch_id.is_(None)  # Customer-wide run
        )
    )
    .limit(1)
)
```

#### Impact & Reproduction Scenario
1. A customer has a `FINALIZED` billing run for October 2026.
2. In that run, Batch $B_1$ was billed for storage. Batch $B_2$ arrived late in October and was covered entirely by contractual free grace days (`free_grace_days`), resulting in zero billable days and **zero `BillingChargeLine` records**.
3. No customer-wide fee was charged in that specific run.
4. A backdated movement is subsequently posted for Batch $B_2$ in October.
5. `run_query` returns `None` because no `BillingChargeLine` references `B_2.id`.
6. **Result:** The conflict check reports `(False, None)`, and the snapshot for Batch $B_2$ is mutated after the billing period was finalized.

#### Required Remediation
If a customer has a `FINALIZED` billing run covering `[period_start, period_end]`, the customer's billing period is closed. The conflict query should verify `BillingRun` directly:
```python
select(BillingRun.run_number).where(
    BillingRun.organization_id == org_id,
    BillingRun.customer_id == customer_id,
    BillingRun.status == BillingRunStatus.FINALIZED,
    BillingRun.period_start <= snapshot_date,
    BillingRun.period_end >= snapshot_date,
).limit(1)
```
Protect the entire customer billing period against retroactive physical changes.

---

### F-04 (MEDIUM) — PostgreSQL Concurrency Test Missing `session.commit()`

#### Verified Fact
In [`backend/tests/test_daily_storage_snapshots.py`](file:///d:/ColdChain360/backend/tests/test_daily_storage_snapshots.py#L1085-L1099), `test_concurrent_snapshot_generation_does_not_duplicate` defines worker sessions as:
```python
async def run_worker():
    async with AsyncSessionLocal() as s:
        return await DailyStorageSnapshotService.generate_snapshots_for_date(
            db=s,
            org_id=org.id,
            business_date=today,
        )

results = await asyncio.gather(run_worker(), run_worker(), run_worker())
```
`DailyStorageSnapshotService.generate_snapshots_for_date()` calls `await db.flush()`, but **never calls `db.commit()`**. (Committing is the responsibility of the caller/endpoint).

#### Impact
When `run_worker` exits `async with AsyncSessionLocal() as s:` without calling `await s.commit()`, SQLAlchemy async sessions roll back the transaction. When this test is run against a live PostgreSQL 16 container, all 3 workers roll back. The assertion on line 1098 (`assert snaps["total"] == 1`) will fail with `0 != 1`.

#### Required Remediation
Add `await s.commit()` inside `run_worker()` after `generate_snapshots_for_date()`.

---

### F-05 (MEDIUM) — Lock Bloat & Operational Starvation in Range Generation

#### Verified Fact
In [`generate_snapshots_range_endpoint()`](file:///d:/ColdChain360/backend/app/api/v1/endpoints/billing_snapshots.py#L100-L122):
```python
result = await DailyStorageSnapshotService.generate_snapshots_for_range(...)
await db.commit()
```
`generate_snapshots_for_range` executes a `while curr <= end_date:` loop over up to 366 days in a **single transaction**. On every day, it issues `SELECT ... FROM inventory_batches ... FOR UPDATE`.

#### Impact
In PostgreSQL, `FOR UPDATE` holds exclusive row locks until transaction commit. If a user triggers a range generation for a 90-day season, row locks on all candidate batches are held continuously for the entire duration of the 90-day calculation loop. Any concurrent warehouse operations (`dispatch_outward`, `transfer_stock`, `adjust_stock`) attempting to access those batches will hang until the range endpoint finishes.

#### Required Remediation
Range generation should commit or partition transaction boundaries day-by-day (or in bounded date chunks) so that locks on `InventoryBatch` are released between dates rather than held across the entire range.

---

### F-06 (LOW) — Timezone Hardcoded to `"Asia/Kolkata"` with No Organization/Warehouse Column

#### Verified Fact
1. [`Organization`](file:///d:/ColdChain360/backend/app/models/organization.py#L15) and [`Warehouse`](file:///d:/ColdChain360/backend/app/models/warehouse.py#L14) contain no `timezone` column.
2. `DEFAULT_BUSINESS_TIMEZONE = "Asia/Kolkata"` is hardcoded in [`daily_snapshot_service.py:17`](file:///d:/ColdChain360/backend/app/services/daily_snapshot_service.py#L17).
3. The API endpoints provide a query/body param `tz_name`, but background schedulers or internal service calls default to `"Asia/Kolkata"` (`UTC+05:30`).

#### Impact
Deploying ColdChain360 for a tenant in the Middle East (`Asia/Dubai`, UTC+04:00) or UK (`Europe/London`, UTC+00:00/01:00) will calculate midnight cutoffs at 23:59:59 IST (18:29 UTC) instead of local midnight, leading to movements occurring between 18:30 UTC and 20:00 UTC being attributed to the wrong storage day.

---

### F-07 (LOW) — Reconciliation Discrepancies Ephemeral in HTTP Responses

#### Verified Fact
Discrepancies such as `NEGATIVE_PHYSICAL_BALANCE`, `INSUFFICIENT_MOVEMENT_HISTORY`, and `FINALIZED_RUN_CONFLICT` are appended to a Python list `discrepancies: List[Dict[str, Any]]` and returned in the HTTP response body. They are not written to any persistent table (e.g., `inventory_discrepancy_logs` or `audit_logs`).

#### Impact
If snapshot generation is triggered by an automated cron worker or scheduled task, any detected financial or movement discrepancies will be lost unless the worker's stdout/JSON log is parsed.

---

### F-08 (LOW) — Unchecked Assumption: `movement_count > 0` Equated to Complete History

#### Verified Fact
In `DailyStorageSnapshotService.generate_snapshots_for_date()`:
```python
if movement_count == 0:
    # Flags INSUFFICIENT_MOVEMENT_HISTORY and skips
    ...
```
If `movement_count > 0`, the service assumes that summing movements from the beginning of time yields the true balance. It does not verify that the earliest movement is an inward receipt with `quantity == batch.original_quantity`.

#### Impact
If an external batch is imported into the database with `original_quantity = 500` but without its initial `INWARD` movement, and later a single return of 10 bags is recorded, `movement_count == 1`. The service will reconstruct closing stock as 10 bags instead of 510 bags without raising an error.

---

## 4. Verification of Physical Movement Accounting & Sign Invariants

The audit thoroughly verified the 4 `StockMovementType` enums across all writers:

```mermaid
flowchart TD
    subgraph Writers ["StockMovement Writers"]
        W1["GoodsReceiptService.approve_goods_receipt()"]
        W2["OutwardDispatchService.dispatch_outward()"]
        W3["InventoryService.transfer_stock()"]
        W4["InventoryService.adjust_stock() & reconcile_physical_count()"]
        W5["OutwardDispatchService.record_dispatch_return()"]
    end

    subgraph Types ["Movement Types & Signs"]
        T1["INWARD (qty > 0, src=None, dst=Slot)"]
        T2["OUTWARD (qty > 0, src=Slot, dst=None)"]
        T3["TRANSFER (qty > 0, src=Slot, dst=Slot)"]
        T4["ADJUSTMENT (qty > 0, src XOR dst)"]
    end

    subgraph Service ["DailyStorageSnapshotService Reconstruction"]
        S1["closing_qty += qty"]
        S2["closing_qty -= qty"]
        S3["pass (Net Zero at Batch Level)"]
        S4["dst != None ? +qty : -qty"]
    end

    W1 --> T1 --> S1
    W5 --> T1 --> S1
    W2 --> T2 --> S2
    W3 --> T3 --> S3
    W4 --> T4 --> S4
```

### Verified Facts
1. **Quantity Sign Invariant:** All movements are strictly positive (`quantity > 0`), enforced by database `CheckConstraint("quantity > 0", name="quantity_positive")` on `stock_movements`.
2. **Transfer Invariant:** `TRANSFER` moves stock between slots of the same batch. Batch balance is invariant ($+Q - Q = 0$). `DailyStorageSnapshotService` correctly uses `pass`, leaving batch closing balance untouched.
3. **Adjustment Invariant:**
   - Gain: `dst_slot IS NOT NULL, src_slot IS NULL` $\rightarrow$ `closing_qty += qty`.
   - Loss/Shrinkage: `src_slot IS NOT NULL, dst_slot IS NULL` $\rightarrow$ `closing_qty -= qty`.
   - Matches both `adjust_stock()` and `reconcile_physical_count()`.
4. **Dock Return Invariant:**
   - Sound goods returned to active lot: `orig_batch.current_quantity += ret_qty`; `StockMovement(INWARD)` appended with `batch_id = orig_batch.id`.
   - Damaged/quarantine goods: New `sub_batch` created; `StockMovement(INWARD)` appended with `batch_id = sub_batch.id`.
   - Neither flow causes double-counting or omission.

---

## 5. PostgreSQL Staging Verification Checklist

Before deploying Phase 4C.3 to production or staging with PostgreSQL 16, execute this checklist:

- [ ] **1. Concurrency Safety Test:**
  Update `test_concurrent_snapshot_generation_does_not_duplicate` in `backend/tests/test_daily_storage_snapshots.py` to include `await s.commit()`. Spin up PostgreSQL on `localhost:5432` and verify the test passes with 3 concurrent workers.
- [ ] **2. Finalized Conflict Protection:**
  Add a test verifying that calling `generate_snapshots_for_date` on a finalized period with `existing_snap = None` (new insertion) is blocked with `FINALIZED_RUN_CONFLICT`.
- [ ] **3. Customer-Wide Run Conflict Protection:**
  Add a test verifying that a batch with zero charge lines in a finalized run is still protected against snapshot mutation.
- [ ] **4. Gate Pass Cancellation Return Path:**
  Verify whether operational SOP requires dock returns before gate pass cancellation, or update `cancel_gate_pass` to handle inventory reversal.
- [ ] **5. Timezone Cutoff Boundaries:**
  Test timestamp comparisons with movements recorded at `23:59:59.000000` local time and `00:00:01.000000` next day local time to confirm exact boundary assignment in PostgreSQL `TIMESTAMPTZ`.

---

## 6. Recommendations for Phase 4C.3.2 Transition

1. **Remediate F-01 & F-03 in `daily_snapshot_service.py`:**
   Refactor `check_snapshot_finalized_billing_conflict()` to query `BillingRun` directly without requiring an inner join on `BillingChargeLine`, and execute the check *before* the `if existing_snap:` branch.
2. **Fix F-04 in `test_daily_storage_snapshots.py`:**
   Add `await s.commit()` in the worker loop of Test 15.
3. **Formalize Gate Pass Cancellation Inventory Behavior (F-02):**
   Document that `cancel_gate_pass()` is an administrative voiding action that must be preceded by `record_dispatch_return()` if produce is to be returned to stock, or align the service to restore stock automatically.
4. **Proceed to Phase 4C.3.2:**
   With these guardrails defined, authorization for **Phase 4C.3.2 (Commercial Tariff Resolution & Rate Matching Service)** can proceed safely.

