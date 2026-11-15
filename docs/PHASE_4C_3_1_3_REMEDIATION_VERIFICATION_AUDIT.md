# ColdChain360 — Phase 4C.3.1.3: Snapshot Remediation Verification Audit

**Audit Date:** 2026-11-07  
**Auditor:** Lead System Architect & Financial Safety Auditor (Read-Only Independent Audit)  
**Subject:** Code-Level Verification of Phase 4C.3.1.2 Snapshot Remediation & Gate Pass Cancellation  
**Baseline Commit:** `b2ad25d` (`feat(billing): add commercial billing event capture`)  
**Reference Document:** `docs/PHASE_4C_3_1_2_DAILY_SNAPSHOT_REMEDIATION_REPORT.md`  
**Verdict:** **APPROVED WITH CONDITIONS** (3 Code Remediations + 1 Staging Verification Gate Required Before Phase 4C.3.2)

---

## 1. Executive Summary & Audit Verdict

This audit performs an independent, code-level verification of the remediations reported in Phase 4C.3.1.2. The verification covered five distinct dimensions:
1. `BillingRun` status correctness and finalized period sealing.
2. `BatchLocation` authoritative quantity fields, gate pass cancellation stock restoration, and slot capacity invariants.
3. Movement history reconstruction and opening balance integrity.
4. Range generation transaction boundaries and session ownership.
5. Live PostgreSQL 16 test environment availability.

### Audit Verdict: **APPROVED WITH CONDITIONS**
The snapshot generation foundation and gate pass physical restoration mechanisms are directionally robust and substantially improved over Phase 4C.3.1. All 311 SQLite integration tests pass cleanly with 0 regressions. However, three critical code-level discrepancies and one environmental constraint prevent an unconditional sign-off for Phase 4C.3.2:
- **Condition 1 (High):** `cancel_gate_pass()` unconditionally restores physical stock into `item.storage_slot_id` without verifying available slot capacity via `calculate_slot_capacity_accounting()`. If the originating slot was refilled while the vehicle was at the gate, cancellation silently overfills the physical slot.
- **Condition 2 (Medium):** `check_snapshot_finalized_billing_conflict()` only checks `BillingRunStatus.FINALIZED`. It must also protect `BillingRunStatus.APPROVED` to prevent snapshot mutation while an approved billing run is pending ledger posting.
- **Condition 3 (Medium):** The opening-balance completeness check verifies that the earliest movement is `INWARD` and sums to `original_quantity`, but does not verify that the movement anchors to `batch.goods_receipt_id` or an authoritative origin.
- **Condition 4 (Operational):** PostgreSQL 16 is unavailable in the local environment (`TcpTestSucceeded: False` on port 5432). All 23 PostgreSQL concurrency tests remain **UNVERIFIED**.

---

## 2. Detailed Verification Findings

### Area 1: BillingRun Status Correctness & Period Sealing
- **Schema & Model Inspection:**
  - In `backend/app/models/enums.py` (lines 193-199):
    ```python
    class BillingRunStatus(str, Enum):
        DRAFT = "DRAFT"
        CALCULATING = "CALCULATING"
        CALCULATED = "CALCULATED"
        APPROVED = "APPROVED"
        FINALIZED = "FINALIZED"
        VOIDED = "VOIDED"
    ```
  - In `backend/app/models/billing.py` (lines 240-256):
    - Table: `billing_runs`
    - Column: `organization_id` (`Uuid`, FK `organizations.id`)
    - Column: `customer_id` (`Uuid`, FK `customers.id`)
    - Column: `status` (`Enum(BillingRunStatus, native_enum=False)`)
    - Columns: `period_start`, `period_end` (`Date`)
- **Code Inspection in `backend/app/services/daily_snapshot_service.py`:**
  - Lines 71-82:
    ```python
    run_query = (
        select(BillingRun.run_number)
        .where(
            BillingRun.organization_id == org_id,
            BillingRun.customer_id == customer_id,
            BillingRun.status == BillingRunStatus.FINALIZED,
            BillingRun.period_start <= snapshot_date,
            BillingRun.period_end >= snapshot_date,
        )
        .order_by(BillingRun.created_at.desc())
        .limit(1)
    )
    ```
- **Discrepancy Analysis:**
  1. **Documentation vs Code:** The Phase 4C.3.1.2 remediation report (Section 3.1) claimed the query checked `finalized_statuses = [BillingRunStatus.INVOICED, BillingRunStatus.PAID]` and filtered on `tenant_id`. That snippet was inaccurate. In the actual codebase, `BillingRunStatus` contains neither `INVOICED` nor `PAID`, and the model correctly uses `organization_id`. The actual implementation queries `BillingRun.organization_id` and `BillingRun.status == BillingRunStatus.FINALIZED`.
  2. **Missing `APPROVED` Status Protection:**
     Under the ColdChain360 billing lifecycle (`DRAFT` $\rightarrow$ `CALCULATING` $\rightarrow$ `CALCULATED` $\rightarrow$ `APPROVED` $\rightarrow$ `FINALIZED`), an `APPROVED` billing run has been reviewed and authorized for invoicing. Recalculating underlying snapshots while a run is in `APPROVED` status would alter the underlying physical storage quantities after managerial approval.
     - **Recommendation:** The query must seal periods covering `status.in_([BillingRunStatus.FINALIZED, BillingRunStatus.APPROVED])`.

---

### Area 2: Gate Pass Cancellation Inventory Invariants
- **`BatchLocation` Model & Authoritative Field:**
  - In `backend/app/models/inventory.py` (lines 148-163):
    ```python
    class BatchLocation(Base, TimestampMixin):
        batch_id: Mapped[uuid.UUID]
        storage_slot_id: Mapped[uuid.UUID]
        current_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
        unit: Mapped[CapacityUnit]
    ```
  - The authoritative physical quantity field across all warehouse operations and snapshot calculations is **`current_quantity`**.
  - In `backend/app/services/outward_service.py` (lines 1857-1872):
    - `loc.current_quantity += ret_qty` (or creates `BatchLocation(current_quantity=ret_qty)`)
    - `orig_batch.current_quantity += ret_qty`
    - Calls `await assert_batch_balance_invariant(db, org_id, orig_batch.id)`, verifying `InventoryBatch.current_quantity == SUM(BatchLocation.current_quantity)`.
    - The remediation report's reference to `quantity_occupied` was a documentation naming misstatement; the actual code operates strictly on `current_quantity`.

- **Originating Slot Capacity & Compatibility Defect (Condition 1 - High):**
  - In `outward_service.py` (lines 1818-1835), `cancel_gate_pass()` verifies:
    - Slot belongs to the dispatch warehouse.
    - Slot status is not `INACTIVE` or `MAINTENANCE`.
  - **CRITICAL OMISSION:** Unlike `return_to_stock()` (lines 1368-1375), `cancel_gate_pass()` **omits slot capacity validation**:
    ```python
    # In return_to_stock (ENFORCED):
    _, _, avail_cap, is_over, _, _ = await calculate_slot_capacity_accounting(
        db, org_id, dest_slot.id, dest_slot.capacity
    )
    if is_over or ret_qty > avail_cap:
        raise HTTPException(status_code=409, detail="Lacks available capacity...")

    # In cancel_gate_pass (MISSING):
    # Restores ret_qty into dest_slot unconditionally!
    ```
  - **Physical Risk Scenario:** A truck is loaded with 500 bags from Slot S-01. While the truck waits at the gate, another GRN arrives and receives 500 bags into Slot S-01 (now at 100% capacity). Gate pass cancellation occurs. `cancel_gate_pass()` dumps 500 bags back into S-01, creating an invisible physical over-capacity condition (1000 bags in a 500-bag slot) without error.
  - **Remediation Required:** Call `calculate_slot_capacity_accounting()` for each destination slot in `cancel_gate_pass()`. If `ret_qty > avail_cap` or slot capacity unit differs from batch unit, reject cancellation with HTTP 409: `"Originating slot '{slot.code}' lacks available capacity for returned stock ({ret_qty} > {avail_cap}). Process formal return-to-stock to select an alternative destination slot."`

- **Partial Return, Immutability & Allocations:**
  - `ret_qty` is computed as `item.dispatched_quantity - item.returned_quantity`, strictly excluding previously returned quantities.
  - The original `StockMovement` (OUTWARD) remains immutable.
  - Exactly one compensating `StockMovement` (`INWARD`, `reference_type="GATE_PASS_CANCEL"`) and one `OutwardDispatchReturn` record are appended.
  - Line allocations: `line.dispatched_quantity -= ret_qty`. `line.allocated_quantity` is not touched because reservation was already consumed during authorization. Parent order status correctly reverts to `CONFIRMED` or `PARTIALLY_DISPATCHED`.
  - Re-cancellation and return attempts are rejected with HTTP 400 by `gate_pass.status == CANCELLED_AT_GATE`.

---

### Area 3: Opening History Completeness
- **Batch Genesis & `original_quantity`:**
  - In `goods_receipt_service.py` (line 747), `original_quantity = line.quantity`.
  - In `outward_service.py` (line 1433), child quarantine/damaged batches set `original_quantity = ret_qty`.
  - `original_quantity` represents the initial physical volume received and is never updated.
- **Completeness Check in `daily_snapshot_service.py` (lines 140-165):**
  - Validates that `all_movements[0].movement_type == StockMovementType.INWARD` and initial inward movements sum to $\ge \text{batch.original\_quantity}$.
- **Vulnerability Analysis (Condition 3 - Medium):**
  - The check does not verify `StockMovement.reference_type` or `reference_id`.
  - If a batch's original `GOODS_RECEIPT` movement was omitted or truncated, a subsequent `INWARD` movement (e.g. from a large return or positive adjustment) could happen to have `quantity >= original_quantity`. The algorithm would accept this return as the opening balance and fail to detect the missing opening GRN.
  - **Recommendation:** Strengthen verification to confirm the earliest movement matches the batch origin:
    - If `batch.goods_receipt_id` is set: verify earliest movement has `reference_type == "GOODS_RECEIPT"` and `reference_id == batch.goods_receipt_id`.
    - If `batch.parent_batch_id` is set: verify earliest movement has `reference_type == "DISPATCH_RETURN"`.

---

### Area 4: Range Transaction Ownership & Locking
- **Code Inspection in `daily_snapshot_service.py` (lines 521-555):**
  - Loop processes dates chronologically.
  - When `commit_per_date=True`, executes `await db.commit()` at the end of each date iteration.
  - On exception, executes `await db.rollback()`, records discrepancy, and breaks out of the loop.
- **API Caller Inspection in `billing_snapshots.py` (lines 100-122):**
  - Endpoint injects `db: AsyncSession = Depends(get_db)`.
  - No database mutations precede the `generate_snapshots_for_range()` call in this request.
- **Assessment:**
  1. **Lock Bloat Avoidance:** Committing per date successfully releases row locks on `InventoryBatch` day-by-day, preventing multi-day lock accumulation.
  2. **Partial Progress Safety:** If date $N$ fails, dates $1 \dots N-1$ remain safely committed, and date $N$ is rolled back. No dangling transactions exist when `get_db()` closes the session.
  3. **Architectural Caveat:** If `generate_snapshots_for_range(..., commit_per_date=True)` is ever called from an internal workflow holding uncommitted dirty objects on `db`, those objects will be committed prematurely.
  - **Recommendation:** Document that `commit_per_date=True` requires a dedicated or clean session, or refactor to manage an internal session per date via `async_sessionmaker`.

---

### Area 5: PostgreSQL Verification Status
- **Environment Inspection:**
  - Docker daemon is not active.
  - Host loopback port 5432: `TcpTestSucceeded: False`.
- **Status of Concurrency Tests:**
  - `test_concurrent_snapshot_generation_does_not_duplicate`: **UNVERIFIED on PostgreSQL** (Skipped in test run).
  - Outward dispatch concurrency tests (8 tests): **UNVERIFIED on PostgreSQL** (Skipped in test run).
  - Billing event concurrency test: **UNVERIFIED on PostgreSQL** (Skipped in test run).
- **Audit Requirement:**
  SQLite unit tests pass with in-memory concurrency serializing on a single thread lock. PostgreSQL row-level locks (`SELECT ... FOR UPDATE`), transaction isolation levels, and concurrency conflicts must be verified against a live PostgreSQL 16 instance before production deployment.

---

## 3. Findings & Required Remediation Matrix

| Finding ID | Severity | Area | Description | Remediation Required |
| :--- | :--- | :--- | :--- | :--- |
| **V-01** | **HIGH** | Stock Restoration | `cancel_gate_pass()` omits slot capacity verification (`calculate_slot_capacity_accounting()`), allowing physical overfill of originating slots. | Add unclamped slot capacity check before restoring stock; reject with HTTP 409 if slot lacks capacity. |
| **V-02** | **MEDIUM** | Finalized Protection | `check_snapshot_finalized_billing_conflict()` only checks `FINALIZED`; omits `APPROVED` billing runs. | Protect both `FINALIZED` and `APPROVED` runs in conflict query. |
| **V-03** | **MEDIUM** | Movement Completeness | Opening history check accepts any `INWARD` movement without validating link to `batch.goods_receipt_id` or origin. | Validate earliest movement references `batch.goods_receipt_id` (or return origin). |
| **V-04** | **LOW** | Documentation | Phase 4C.3.1.2 report claimed `[INVOICED, PAID]` and `tenant_id`, which diverged from actual schema. | Corrected in this verification audit. |
| **V-05** | **OPERATIONAL** | Staging Gate | 23 PostgreSQL concurrency tests remain unexecuted due to inactive PostgreSQL 16 container. | Mandatory staging verification gate prior to production release. |

---

## 4. Phase 4C.3.2 Readiness Decision

### Decision: **CONDITIONAL APPROVAL (REMEDIATE BEFORE PHASE 4C.3.2)**
The codebase must not begin **Phase 4C.3.2: Tariff Resolution & Billing Run Calculation Engine** until the three code remediations (V-01, V-02, V-03) are applied:
1. Enforce slot capacity validation on gate pass cancellation to protect physical warehouse space integrity (V-01).
2. Seal snapshots against both `APPROVED` and `FINALIZED` billing runs to preserve financial immutability (V-02).
3. Anchor opening balance verification to `batch.goods_receipt_id` to guarantee ledger provenance (V-03).

Once these three focused adjustments are implemented, the daily snapshot and billing journal foundation will be fully trustworthy for Phase 4C.3.2 billing calculations.

