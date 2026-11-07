# ColdChain360 — Phase 4C.2.1 Audit Report
## Billing Event Integrity, Transaction & Security Audit

**Audit Date:** March 2026 (Simulation Timestamp: 2026-11-07)
**Auditor Role:** Senior Backend Architect & Database Security Auditor
**Audit Scope:** Strictly Read-Only Audit of Phase 4C.2 Implementation
**Git HEAD:** `3a9b6bc5575b284d309eda484be6fcb40c5e09b1` (Uncommitted working tree changes)
**Alembic Head:** `011_billing_events_and_runs`

---

### Executive Verdict

### **VERDICT: NOT APPROVED FOR GIT COMMIT / REMEDIATION REQUIRED BEFORE PHASE 4C.3**

The Phase 4C.2 implementation establishes a solid architectural foundation for commercial event capture: operational transactions are directly coupled to event persistence, deterministic SHA-256 idempotency keys prevent duplicate operational retries, and the Alembic migration history (`011_billing_events_and_runs`) is clean and linear.

However, this read-only audit identifies **three high-severity lifecycle and event integrity defects** and **one medium-severity database constraint gap** that must be resolved before authorizing a Git checkpoint or implementing the billing calculation engine (Phase 4C.3):
1. **Gate Pass Cancellation Gap (H-1):** `authorize_dispatch` records `OUTWARD_HANDLING`, but the supervisor action `cancel_gate_pass` voids the shipment at the gate without generating compensating reversals, leaving orphaned outward handling charges.
2. **Phantom Reversals (H-2):** `record_dispatch_return_events` creates a `HANDLING_REVERSAL` event even when the original outward event does not exist (`parent_event_id=None`), allowing negative quantities to float without a parent reference.
3. **Unconditional Restocking Fee Ingestion (H-3):** A `RESTOCKING_FEE` billable event is created on *every* pre-departure return regardless of customer contract or tariff configuration, directly conflicting with confirmed business decision BD-5.
4. **Unconstrained Negative Quantities in Database (M-1):** The database schema permits arbitrary negative quantities on any event type because `billable_events.quantity` lacks a conditional check constraint restricting negative values to `HANDLING_REVERSAL`.

---

### Detailed Findings by Severity

```
+---------------------------------------------------------------------------------------------------+
| ID  | Severity | Category            | Title                                                      |
+-----+----------+---------------------+------------------------------------------------------------+
| H-1 | HIGH     | Lifecycle & Billing | Gate Pass Cancellation Leaves Unreversed Handling Events   |
| H-2 | HIGH     | Data Integrity      | Phantom Reversal Created When Parent Outward Event Missing |
| H-3 | HIGH     | Commercial Policy   | Restocking Fee Created Unconditionally (Violates BD-5)     |
| M-1 | MEDIUM   | Database Integrity  | Lack of Database Check Constraint on Negative Quantities   |
| L-1 | LOW      | Security / Privacy  | HTTP 403 vs 404 Discrepancy Enables Customer ID Enumeration|
| L-2 | LOW      | Code Hygiene        | Trailing Blank Line at EOF in models/enums.py              |
+---------------------------------------------------------------------------------------------------+
```

---

### Finding Details & Evidence

#### [H-1] Gate Pass Cancellation Leaves Unreversed Handling Events
- **Severity:** HIGH
- **File / Location:** [`backend/app/services/outward_service.py:1711-1741`](file:///d:/ColdChain360/backend/app/services/outward_service.py#L1711-L1741) (`cancel_gate_pass`)
- **Vulnerability / Flaw:**
  During `authorize_dispatch` (lines 1130-1136), physical stock is decremented and `record_dispatch_authorized_events` persists `OUTWARD_HANDLING` and `WEIGHBRIDGE_OUTWARD` events.
  Subsequently, if a warehouse supervisor voids the shipment before the vehicle departs the facility using `cancel_gate_pass`, `gate_pass.status` transitions to `CANCELLED_AT_GATE`.
  However, `cancel_gate_pass` contains **zero commercial reversal logic**. The original `OUTWARD_HANDLING` event remains in `PENDING` status. When Phase 4C.3 runs, the customer will be billed for outward handling of goods that never left the facility and whose gate pass was cancelled!
- **Evidence:**
  ```python
  # outward_service.py:1736-1740
  gate_pass.status = GatePassStatus.CANCELLED_AT_GATE
  gate_pass.cancellation_reason = payload.cancellation_reason
  await db.commit()  # <-- Commits without reversing OUTWARD_HANDLING or WEIGHBRIDGE_OUTWARD!
  ```
- **Remediation Required:**
  Add a hook `record_gate_pass_cancelled_events` inside `cancel_gate_pass` before `db.commit()` that generates compensating `HANDLING_REVERSAL` events for all items on the cancelled dispatch, or alternatively evaluate moving the outward billable trigger to physical gate departure (`confirm_gate_exit`).

---

#### [H-2] Phantom Reversal Created When Parent Outward Event Missing
- **Severity:** HIGH
- **File / Location:** [`backend/app/services/billing_event_service.py:311-366`](file:///d:/ColdChain360/backend/app/services/billing_event_service.py#L311-L366) (`record_dispatch_return_events`)
- **Vulnerability / Flaw:**
  When a return-to-stock occurs, `record_dispatch_return_events` queries for the original outward handling event. If `orig_event` is `None` (e.g. if the dispatch was created prior to billing event instrumentation or if event ingestion was skipped), line 355 sets:
  ```python
  parent_event_id = orig_event.id if orig_event else None
  ```
  And line 365 executes `db.add(reversal_event)` with a negative quantity (`-returned_quantity`) and `parent_event_id=None`!
  A reversal cannot logically exist without an originating event to reverse. Creating unanchored negative events violates commercial ledger integrity and allows phantom credit generation.
- **Evidence:**
  ```python
  # billing_event_service.py:318, 355
  orig_event = (await db.execute(orig_query)).scalar_one_or_none()
  # ...
  parent_event_id=orig_event.id if orig_event else None,  # Permitted None!
  ```
- **Remediation Required:**
  If `orig_event` is `None`, `record_dispatch_return_events` must raise an explicit exception (e.g. `HTTPException(400, "Cannot reverse outward handling: original billable event not found")`) or log an operational anomaly and skip reversal creation. A reversal must never be persisted with `parent_event_id=None`.

---

#### [H-3] Restocking Fee Created Unconditionally (Violates BD-5)
- **Severity:** HIGH
- **File / Location:** [`backend/app/services/billing_event_service.py:368-410`](file:///d:/ColdChain360/backend/app/services/billing_event_service.py#L368-L410) (`record_dispatch_return_events`)
- **Vulnerability / Flaw:**
  Confirmed Business Decision **BD-5** explicitly specifies:
  > *"Pre-departure dock returns: Reverse outward handling if it was already recorded as billable. **Apply a restocking fee only when configured.**"*

  In `billing_event_service.py`, lines 368-410 create a `RESTOCKING_FEE` billable event for **every** return, regardless of whether the customer contract or tariff plan specifies a restocking fee.
  While the implementation report describes this as an "unpriced operational event fact", creating an event of type `RESTOCKING_FEE` in `billable_events` means that any customer with a dock return will have an unrequested charge line evaluated during Phase 4C.3 billing runs.
- **Evidence:**
  ```python
  # billing_event_service.py:387-409
  restock_event = BillableEvent(
      organization_id=dispatch_return.organization_id,
      customer_id=customer_id,
      warehouse_id=warehouse_id,
      event_type=BillableEventType.RESTOCKING_FEE,
      ...
  )
  db.add(restock_event)  # Unconditionally added on every return!
  ```
- **Remediation Required:**
  Only generate a `RESTOCKING_FEE` event if the customer's active contract or assigned tariff plan explicitly includes a `RESTOCKING_FEE` rate item. If no restocking rate is configured, do not create the event.

---

#### [M-1] Lack of Database Check Constraint on Negative Quantities
- **Severity:** MEDIUM
- **File / Location:** [`backend/app/models/billing.py:31-139`](file:///d:/ColdChain360/backend/app/models/billing.py#L31-L139), [`backend/alembic/versions/2026_03_03_0011-011_billing_events_and_runs.py:22-71`](file:///d:/ColdChain360/backend/alembic/versions/2026_03_03_0011-011_billing_events_and_runs.py#L22-L71)
- **Vulnerability / Flaw:**
  Both `daily_storage_snapshots` (`closing_quantity >= 0`) and `customer_ledger_entries` (`amount > 0`) have database-level `CheckConstraint` definitions.
  In contrast, `billable_events.quantity` is declared as bare `Numeric(12, 2)` with no check constraint.
  Because compensating events like `HANDLING_REVERSAL` legitimately require negative values, while standard operational events (`INWARD_HANDLING`, `OUTWARD_HANDLING`, `STORAGE_DAY`, `WEIGHBRIDGE_INWARD`, `WEIGHBRIDGE_OUTWARD`) must be strictly positive, the absence of a conditional check constraint allows accidental negative quantities on forward events.
- **Evidence:**
  `billable_events` table definition in migration 011 lacks:
  ```sql
  CHECK (
      (quantity > 0 AND event_type != 'HANDLING_REVERSAL') OR
      (quantity < 0 AND event_type = 'HANDLING_REVERSAL')
  )
  ```
- **Remediation Required:**
  Add a conditional database check constraint ensuring negative quantities are restricted exclusively to `HANDLING_REVERSAL` events.

---

#### [L-1] HTTP 403 vs 404 Discrepancy Enables Customer ID Enumeration
- **Severity:** LOW
- **File / Location:** [`backend/app/api/v1/endpoints/billing_events.py:75-80`](file:///d:/ColdChain360/backend/app/api/v1/endpoints/billing_events.py#L75-L80)
- **Vulnerability / Flaw:**
  In `GET /api/v1/billing-events/{event_id}`, if an event ID does not exist in the caller's organization, `get_billable_event` returns `404 Not Found`.
  However, if the event exists in the caller's organization but belongs to another customer, line 77 raises `HTTPException(403, "Forbidden: Cannot access billable events of another customer.")`.
  This allows an authenticated customer to determine whether arbitrary event UUIDs exist within their shared organization (ID enumeration / oracle attack).
- **Remediation Required:**
  Return `404 Not Found` uniformly for both cross-tenant and cross-customer queries on single-item retrieval.

---

#### [L-2] Trailing Blank Line at EOF in `models/enums.py`
- **Severity:** LOW
- **File / Location:** [`backend/app/models/enums.py:220`](file:///d:/ColdChain360/backend/app/models/enums.py#L220)
- **Finding:**
  `git diff --check` flagged an extra trailing blank line at line 220 of `backend/app/models/enums.py`.
- **Remediation Required:**
  Remove the trailing blank line before staging.

---

### Audit Topic Evaluations

#### 1. Dispatch Timing Analysis & Recommendation
- **Current Lifecycle Tracing:**
  1. `create_outward_dispatch`: Reserves stock, status `DRAFT`.
  2. `confirm_pick`: Pulls physical stock to staging dock, status `PICKED`.
  3. `update_dispatch_logistics`: Records vehicle number and weighbridge slip.
  4. `authorize_dispatch`: Decrements batch current quantity, records `StockMovement(OUTWARD)`, generates `GatePass(ISSUED)`, sets `status=DISPATCHED`, and calls `record_dispatch_authorized_events` (`OUTWARD_HANDLING` + `WEIGHBRIDGE_OUTWARD`).
  5. `return_to_stock`: Pre-departure return allowed ONLY while `gate_pass.status != DEPARTED`. Generates `HANDLING_REVERSAL`.
  6. `cancel_gate_pass`: Voids gate pass (`CANCELLED_AT_GATE`). **Missing reversal hook.**
  7. `confirm_gate_exit`: Sets `gate_pass.status = DEPARTED`, `gate_pass.departed_at = now()`. Terminal action.
- **Architectural Assessment:**
  - Physical handling labor (laborers pulling bags and forklift loading at the dock) is expended during dock authorization.
  - However, commercial ownership and shipment completion only finalize when the truck exits the gate (`confirm_gate_exit`).
  - **Audit Recommendation:**
    - If outward handling is captured at `authorize_dispatch` (to reflect dock loading), then `cancel_gate_pass` MUST generate compensating `HANDLING_REVERSAL` events.
    - Furthermore, storage day calculations (Phase 4C.3) MUST use `gate_pass.departed_at.date()` (the actual departure date under BD-1), NOT `dispatch.dispatched_at.date()`, because a shipment loaded at 11:00 PM on Friday may not depart until Saturday morning.

#### 2. Reversal Integrity & Return Limits
- **Returnable Limit Validation:**
  Verified in `outward_service.py:1295-1305`:
  `rem_returnable = item.dispatched_quantity - item.returned_quantity`
  `if ret_in.returned_quantity > rem_returnable: raise HTTPException(400, ...)`
  The operational service strictly prevents over-returns across partial return sequences.
- **Reversal Event Matching:**
  The reversal event matches the original event's `organization_id`, `customer_id`, `warehouse_id`, and `unit`.
  Original events are preserved without modification (immutability verified in `test_dispatch_return_creates_compensating_reversal_events`).
- **Defect Identified:** As noted in [H-2], if `orig_event` is missing, a phantom reversal with `parent_event_id=None` is created instead of failing.

#### 3. Idempotency Assessment
- `compute_event_idempotency_key` canonical serialization format:
  `{organization_id}:{event_type}:{source_entity_type}:{source_entity_id}:{source_line_id}:{qualifier}`
- **Security Check:** `organization_id` is validated from the caller/source record.
- **Concurrency & Deduplication:**
  - Database uniqueness constraint `uq_billable_events_org_idempotency(organization_id, idempotency_key)` provides hard enforcement.
  - Operational transactions lock parent rows (`GoodsReceipt` and `OutwardDispatch`) using `SELECT FOR UPDATE`, preventing concurrent race conditions at the service layer.
  - Retries correctly query existing keys and return without duplicating events.
- **Caution:** SHA-256 alone is not an absolute deduplication guarantee; it functions correctly only because the composite source identities (`receipt.id + line.id`, `dispatch.id + item.id`, `dispatch_return.id + item.id`) are unique, stable UUIDs.

#### 4. Transactional Rollback & Ownership
- **GRN Approval:**
  Step 10 is wrapped in `try: receipt.status = APPROVED; await billing_event_service.record_grn_approved_events(...); await db.commit() except Exception: await db.rollback(); raise`.
  Verified: If event insertion throws an exception, the entire transaction rolls back; `GoodsReceipt.status` remains `DRAFT`, and zero batches or movements persist.
- **Outward Dispatch:**
  Wrapped in `try: ... await billing_event_service.record_dispatch_authorized_events(...); await db.commit() except Exception: await db.rollback(); raise`.
  Verified: Failure rolls back all stock decrements, stock movements, and gate pass creation.
- **Return to Stock:**
  Wrapped in `try: ... await billing_event_service.record_dispatch_return_events(...); await db.commit() except Exception: await db.rollback(); raise`.
  Verified: Failure rolls back inventory restoration and gate pass adjustments.

#### 5. Zero-Event Invariants & Storage Continuity
- **Bookings:**
  `test_booking_creation_does_not_create_physical_storage_events` passed. Both `PENDING` and `CONFIRMED` bookings create zero billable events. `booking_service.py` has zero billing imports.
- **Slot Transfers:**
  `test_internal_slot_transfer_creates_no_billable_events` passed. Transfers mutate `BatchLocation` entries but leave `InventoryBatch.current_quantity` and `InventoryBatch.received_date` unaltered.
  Grace-day eligibility (BD-2) remains unbroken across internal transfers.
- **Batch Splitting:**
  A batch distributed across multiple slots retains a single `InventoryBatch` header and a single `batch_id` for daily snapshots.
- **Premature Calculation:**
  No storage day calculations, tariff rates, or charges have been prematurely implemented in Phase 4C.2.

#### 6. Database Immutability vs Application-Level Immutability
- **Application Level:** PASS. No update or delete endpoints exist; `PUT`, `PATCH`, `DELETE` return HTTP `405 Method Not Allowed`. No service mutation methods exist for `BillableEvent`.
- **Database Level:** DOCUMENTED LIMITATION. The database lacks PostgreSQL row-level triggers (`BEFORE UPDATE OR DELETE ON billable_events RAISE EXCEPTION`). Application-level protection is currently the sole barrier against direct SQL mutations.

---

### Verification and Test Suite Results

```
+---------------------------------------------------------------------------------------------------+
| Suite                                              | Passed | Failed | Skipped | Total | Duration |
+----------------------------------------------------+--------+--------+---------+-------+----------+
| test_billing_events.py                             | 11     | 0      | 1*      | 12    | 7.36s    |
| test_commercial.py                                 | 7      | 0      | 1*      | 8     | 9.73s    |
| Full Backend Test Suite (all 16 test modules)      | 271    | 0      | 22*     | 293   | 271.21s  |
| Frontend Production Build (tsc -b && vite build)   | SUCCESS (0 errors, 1602 modules, 8.32s)      |
+---------------------------------------------------------------------------------------------------+
```
*\*All 22 skipped tests correspond to live PostgreSQL concurrency fixtures that require an active Docker container. SQLite results do not prove PostgreSQL row-locking concurrency (`SELECT FOR UPDATE`). Live PostgreSQL concurrency remains on the pre-production deployment checklist.*

---

### Migration & Git Baseline Assessment

- **Current Git Branch:** `master`
- **Current HEAD Commit:** `3a9b6bc` (Phase 4B checkpoint)
- **Working Tree Inspection:**
  - Modified files: 6 backend files (`api.py`, `models/__init__.py`, `models/enums.py`, `schemas/__init__.py`, `goods_receipt_service.py`, `outward_service.py`) + 1 generated frontend file (`frontend/tsconfig.tsbuildinfo`).
  - Untracked files: 5 implementation files (`011_billing_events_and_runs.py`, `billing_events.py`, `models/billing.py`, `schemas/billing.py`, `services/billing_event_service.py`) + 1 test file (`test_billing_events.py`) + 2 docs.
- **Alembic History:**
  - `010_commercial_tariffs_contracts` -> `011_billing_events_and_runs` (HEAD).
  - Sole head confirmed via `alembic heads`.

---

### Required Fixes Before Git Checkpoint or Phase 4C.3

Before authorizing a Git commit for Phase 4C.2 or proceeding to Phase 4C.3, the following remediation tasks must be completed:

1. **Fix H-1 (Gate Pass Cancellation Hook):**
   Implement `record_gate_pass_cancelled_events` in `billing_event_service.py` and hook it into `cancel_gate_pass` in `outward_service.py` to reverse outward handling when a gate pass is cancelled before departure. Add a unit test verifying this behavior.
2. **Fix H-2 (Phantom Reversal Rejection):**
   In `record_dispatch_return_events`, verify that `orig_event` exists. If `orig_event` is missing, reject the operation or skip reversal creation with a warning. Ensure `parent_event_id` is never `None` on a `HANDLING_REVERSAL`.
3. **Fix H-3 (Configurable Restocking Fee):**
   In `record_dispatch_return_events`, only create a `RESTOCKING_FEE` billable event if a restocking fee is explicitly configured in the customer contract or tariff plan.
4. **Fix M-1 (Check Constraint on Negative Quantities):**
   Update `models/billing.py` and migration `011` to add a check constraint on `billable_events.quantity` restricting negative values to `event_type = 'HANDLING_REVERSAL'`.
5. **Fix L-1 (Customer 404 Uniformity):**
   In `get_billable_event_endpoint`, return `404 Not Found` (instead of `403 Forbidden`) when a customer requests an event ID belonging to another customer in the same tenant.
6. **Fix L-2 (Code Hygiene):**
   Remove the trailing blank line at EOF in `backend/app/models/enums.py`.
7. **Exclude Build Artifact:**
   Ensure `frontend/tsconfig.tsbuildinfo` is excluded from git staging.
