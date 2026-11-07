# ColdChain360 — Phase 4C.2.3 Audit Report
## Final Billing Event Remediation & Commercial Integrity Audit

**Audit Date:** March 2026 (Simulation Timestamp: 2026-11-07)
**Auditor Role:** Senior Backend Architect & Database Integrity Auditor
**Audit Scope:** Strictly Read-Only Audit of Phase 4C.2.2 Implementation
**Git HEAD:** `3a9b6bc5575b284d309eda484be6fcb40c5e09b1` (Uncommitted working tree changes)
**Alembic Head:** `012_billing_event_quantity_integrity (head)`
**Workspace Document:** [`docs/PHASE_4C_2_3_AUDIT_REPORT.md`](file:///d:/ColdChain360/docs/PHASE_4C_2_3_AUDIT_REPORT.md)

---

### Executive Verdict

### **VERDICT: APPROVED WITH DOCUMENTED LIMITATIONS (OR RECOMMENDED MINOR REMEDIATION BEFORE PHASE 4C.3)**

The Phase 4C.2.2 remediation successfully resolves the core vulnerabilities identified in Phase 4C.2.1:
1. **Gate Pass Cancellation Compensating Reversals (H-1):** Operational voiding of a gate pass before facility exit triggers automatic `HANDLING_REVERSAL` events for all unreturned produce, preserving `WEIGHBRIDGE_OUTWARD` as an executed service fact.
2. **Elimination of Phantom Reversals (H-2):** Pre-departure dock returns fail safely with HTTP 409 Conflict if parent outward events are missing, customer/unit mismatch occurs, or cumulative returns exceed original outward quantities. `parent_event_id` is guaranteed non-null.
3. **Restocking Fee Conditioning per BD-5 (H-3):** Implemented tariff precedence hierarchy (Contract -> Assignment -> Default Plan); restocking fee events are created **only** when an active `RESTOCKING_FEE` rate item is effective on the return date.
4. **Database-Level Quantity Sign Enforcement (M-1):** Migration `012_billing_event_quantity_integrity` establishes database-level constraint `chk_billable_events_quantity_sign`.
5. **Uniform 404 Isolation (L-1):** Replaced HTTP 403 on cross-customer event retrieval with uniform HTTP 404.
6. **Code Hygiene (L-2):** Clean formatting confirmed via `git diff --check` (code 0).

The audit identifies **two medium-severity design observations** regarding rate-unit matching and operational guard completeness that should be addressed before initiating the billing calculation engine (Phase 4C.3).

---

### Detailed Findings by Severity

```
+---------------------------------------------------------------------------------------------------+
| ID  | Severity | Category            | Title                                                      |
+-----+----------+---------------------+------------------------------------------------------------+
| M-1 | MEDIUM   | Tariff Resolution   | Restocking Fee Rate Resolution Lacks Rate Unit Matching    |
| M-2 | MEDIUM   | Concurrency & State | return_to_stock Missing Gate Pass CANCELLED_AT_GATE Guard  |
+---------------------------------------------------------------------------------------------------+
```

---

### Finding Details & Evidence

#### [M-1] Restocking Fee Rate Resolution Lacks Rate Unit Matching
- **Severity:** MEDIUM
- **File / Location:** [`backend/app/services/billing_event_service.py:436-460`](file:///d:/ColdChain360/backend/app/services/billing_event_service.py#L436-L460) (`resolve_applicable_restocking_fee_rate`)
- **Observation:**
  When searching for an applicable `RESTOCKING_FEE` rate item on the resolved plan, step 4 filters by:
  - `charge_type == TariffChargeType.RESTOCKING_FEE`
  - `is_active == True`
  - Date validity (`effective_from <= as_of_date <= effective_to`)
  - Optional `commodity` match
  However, it does **not** filter by or match `rate_unit` against the returned item's `unit` (`dispatch_return.unit`).
  If a tariff plan contains multiple restocking fee rate items—e.g., ₹10 per `BAG` and ₹15 per `CRATE`, or a flat fee per `FIXED`—the query orders solely by `commodity.is_not(None).desc(), effective_from.desc()` and takes `limit(1)`. This can select an incompatible rate item (e.g. matching a `CRATE` rate for a `BAGS` return).
  Furthermore, if `RateUnit.FIXED` is configured (a flat administrative restocking fee per return), `record_dispatch_return_events` stores `quantity = dispatch_return.returned_quantity` rather than a standardized unit count of `1.00`.
- **Recommendation:**
  In `resolve_applicable_restocking_fee_rate`, pass the operational `unit: CapacityUnit` and match `TariffRateItem.rate_unit` where applicable (mapping `BAGS` -> `RateUnit.BAG`, `CRATES` -> `RateUnit.CRATE`, or allowing `RateUnit.FIXED`).

---

#### [M-2] `return_to_stock` Missing Gate Pass `CANCELLED_AT_GATE` Operational Guard
- **Severity:** MEDIUM
- **File / Location:** [`backend/app/services/outward_service.py:1264-1268`](file:///d:/ColdChain360/backend/app/services/outward_service.py#L1264-L1268) (`return_to_stock`)
- **Observation:**
  In `outward_service.py:return_to_stock`, line 1264 checks:
  ```python
  if gate_pass.status == GatePassStatus.DEPARTED:
      raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Vehicle has already departed the facility...")
  ```
  It does **not** check `if gate_pass.status == GatePassStatus.CANCELLED_AT_GATE`.
  If a gate pass has already been cancelled via `cancel_gate_pass`, `dispatch.status` remains `DISPATCHED`. If an operator subsequently submits a `return_to_stock` request, `return_to_stock` proceeds through physical stock restoration, and is only aborted at line 541 of `billing_event_service.py` when `record_dispatch_return_events` detects that `remaining_reversible == 0` and raises an HTTP 409 conflict.
  While the commercial event journal successfully catches and aborts the over-reversal, the operational service should fail fast at line 1264 with `HTTP 400 Bad Request` ("Cannot process return on a cancelled gate pass").
  Additionally, `cancel_gate_pass` locks `GatePass` directly with `FOR UPDATE` without first locking `OutwardDispatch`, whereas `return_to_stock` locks `OutwardDispatch` first and then `GatePass`. To ensure strict compliance with the documented lock hierarchy (`OutwardDispatch -> GatePass -> OutwardOrder ...`), `cancel_gate_pass` should lock `OutwardDispatch` first.
- **Recommendation:**
  Add `if gate_pass.status == GatePassStatus.CANCELLED_AT_GATE: raise HTTPException(400, "Gate pass is already cancelled.")` to `return_to_stock`, and acquire `OutwardDispatch` lock prior to `GatePass` in `cancel_gate_pass`.

---

### Audit Topic Evaluations

#### 1. Gate Pass Cancellation Reversal Correctness (H-1 Evaluation)
- **Transactional Atomicity:** PASS. `record_gate_pass_cancelled_events` is invoked directly within `cancel_gate_pass` inside the same database transaction before `await db.commit()`. If event ingestion fails, `except Exception: await db.rollback(); raise` rolls back the entire cancellation.
- **Affected Original Events:** PASS. Queries all `OUTWARD_HANDLING` events matching `gate_pass.dispatch_id`.
- **Existing Reversal Handling:** PASS. Evaluates all existing `HANDLING_REVERSAL` events for each parent event and subtracts `already_reversed` from `orig_event.quantity`.
- **Partial Return Interaction:** PASS. Verified in `test_cancel_gate_pass_after_partial_return_reverses_only_remaining`: Dispatched 100 bags, returned 30 bags (reversal = -30.00), gate pass cancelled (reversal = -70.00). Total reversed equals 100 bags without duplicate reversals.
- **Idempotency:** PASS. Scoped key with `qualifier="CANCEL"` guarantees operational retries return existing reversals without duplicate rows.
- **Missing Original Event:** PASS. Verified in `test_cancel_gate_pass_fails_if_original_outward_event_missing`: raises HTTP 409 Conflict.
- **Weighbridge Treatment:** PASS. `WEIGHBRIDGE_OUTWARD` is not reversed, remaining an executed physical service fact.
- **Gate Departure Guard:** PASS. `cancel_gate_pass` strictly rejects cancellation after departure (`gate_pass.status == DEPARTED` -> HTTP 400).

#### 2. Dock Return Reversal Integrity (H-2 Evaluation)
- **Parent Event Requirement:** PASS. Verified in `test_return_missing_original_event_rejected_with_409`: raises HTTP 409 Conflict when parent outward event does not exist.
- **Non-Null Parent Reference:** PASS. `reversal_event.parent_event_id = orig_event.id` is guaranteed non-null.
- **Entity Matching:** PASS. Enforces customer match (`orig_event.customer_id == customer_id`) and unit match (`orig_event.unit == dispatch_return.unit.value`).
- **Cumulative Reversal Limits:** PASS. Verified in `test_return_cumulative_reversal_overflow_rejected_with_409`: Attempts to return more than `orig_event.quantity - already_reversed` fail safely with HTTP 409.
- **Sign Invariant:** PASS. Quantities are explicitly multiplied by `Decimal("-1.00")` producing strictly negative values.
- **Original Event Immutability:** PASS. Original `OUTWARD_HANDLING` events remain in `PENDING` status with unchanged quantities.

#### 3. Critical Concurrency Audit — Return vs Cancellation
- **Serialization on Shared Rows:**
  - `return_to_stock` locks `OutwardDispatch` first with `SELECT ... FOR UPDATE`, followed by `GatePass` with `FOR UPDATE`.
  - `cancel_gate_pass` locks `GatePass` with `SELECT ... FOR UPDATE`.
  - Because `GatePass` is locked exclusively in both paths, a concurrent return and cancellation serialize on the `GatePass` row.
  - Whichever transaction completes first commits its events. The second transaction unblocks, re-reads committed event journal records, and enforces remaining quantity limits.
- **Defense in Depth:**
  - Idempotency uniqueness constraint `uq_billable_events_org_idempotency` prevents duplicate inserts on retries.
  - Database check constraint `chk_billable_events_quantity_sign` prevents accidental sign inversion.

#### 4. Restocking Fee Tariff Resolution (H-3 Evaluation)
- **Precedence Hierarchy:** PASS. Evaluates `CustomerContract` -> `CustomerTariffAssignment` -> default `TariffPlan`.
- **Default Plan Isolation:** PASS. If an active contract or assignment is present, the query sets `resolved_plan_id`. If that plan does not contain a restocking fee, the function returns `None` and NEVER falls back to the default organization plan.
- **Status & Validity Filtering:** PASS. Filters require `status == ACTIVE`, `is_active == True`, and `effective_from <= as_of_date <= effective_to`.
- **BD-5 Compliance:** PASS. Verified in `test_return_without_configured_restocking_fee_creates_no_event` (0 fee events) and `test_return_with_configured_restocking_fee_creates_event` (1 fee event created).

#### 5. Database Constraint & Migration Lineage (M-1 Evaluation)
- **Constraint Definition:**
  ```sql
  CONSTRAINT chk_billable_events_quantity_sign CHECK (
      (event_type = 'HANDLING_REVERSAL' AND quantity < 0) OR
      (event_type != 'HANDLING_REVERSAL' AND quantity > 0)
  )
  ```
- **Pre-Migration Audit:** PASS. Migration 012 queries for violating rows prior to applying constraint; raises `RuntimeError` if existing invalid rows are found.
- **Model Consistency:** PASS. `BillableEvent.__table_args__` matches migration constraint string identically.
- **Event Type Coverage:** PASS. Covers all 9 `BillableEventType` enum members. All 7 event constructors satisfy the constraint.
- **Constraint Verification:** PASS. Verified in `test_database_quantity_sign_check_constraint`: forward negative, reversal positive, and zero quantities are rejected with `IntegrityError`.

#### 6. Uniform HTTP 404 (L-1 Evaluation)
- **Uniformity:** PASS. Verified in `test_customer_detail_missing_vs_inaccessible_uniform_404`: Querying a non-existent event ID and querying another customer's event ID both return HTTP 404 with exact body `{"detail": "Billable event not found."}`.

---

### Test Suite Execution & Count Reconciliation

```
+---------------------------------------------------------------------------------------------------+
| Suite                                              | Passed | Failed | Skipped | Total | Duration |
+----------------------------------------------------+--------+--------+---------+-------+----------+
| test_billing_events.py                             | 22     | 0      | 1*      | 23    | 14.89s   |
| test_commercial.py                                 | 7      | 0      | 1*      | 8     | 9.67s    |
| test_outward_dispatch.py                           | 41     | 0      | 8*      | 49    | 77.80s   |
| Full Backend Regression Suite                      | 282    | 0      | 22*     | 304   | 296.35s  |
| Frontend Production Build (tsc -b && vite build)   | SUCCESS (0 errors, 1602 modules, 7.72s)     |
| Alembic Heads Check                                | 012_billing_event_quantity_integrity (head) |
| Git Diff Hygiene Check (git diff --check)          | CLEAN (Exit code 0, no trailing whitespace) |
+---------------------------------------------------------------------------------------------------+
```

#### Test Count Reconciliation
- The implementation report summary stated `23/23 in test_billing_events.py`, whereas the test runner output reports `22 passed, 1 skipped` (total 23 items).
- All 22 skipped tests in the full suite are live PostgreSQL concurrency/locking tests that check TCP port 5432 and skip cleanly when an external PostgreSQL Docker container is not reachable.
- Zero tests failed across the entire suite.

---

### Git and Migration Inspection

- **Branch:** `master`
- **HEAD Commit:** `3a9b6bc5575b284d309eda484be6fcb40c5e09b1`
- **Parent Commit:** `88d48c4`
- **Staging Status:** All Phase 4C.2 and 4C.2.2 changes remain uncommitted in the working tree.
- **Unrelated Files:** `frontend/tsconfig.tsbuildinfo` is present as an untracked/unstaged build artifact and must be excluded from Git staging.
- **Alembic Lineage:**
  `010_commercial_tariffs_contracts` -> `011_billing_events_and_runs` -> `012_billing_event_quantity_integrity (head)`
  Sole linear head confirmed via `alembic heads` and `alembic history`.

---

### Required Remediations Before Git Commit or Phase 4C.3

Before proceeding to Git commit or starting Phase 4C.3, the following two minor adjustments are recommended:
1. **Rate Unit Filtering in Restocking Fee:** Update `resolve_applicable_restocking_fee_rate` to filter by compatible `rate_unit` (e.g. `BAG` for `BAGS`, `CRATE` for `CRATES`, or `FIXED`), avoiding accidental cross-unit matching on multi-rate tariff plans.
2. **Cancelled Gate Pass Guard in `return_to_stock`:** Add `if gate_pass.status == GatePassStatus.CANCELLED_AT_GATE: raise HTTPException(400, "Cannot process return on a cancelled gate pass.")` to `outward_service.py:return_to_stock`.
