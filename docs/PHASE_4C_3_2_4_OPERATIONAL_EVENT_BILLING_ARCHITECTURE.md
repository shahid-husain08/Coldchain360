# Phase 4C.3.2.4: Operational & Event Billing Calculation Engine
## Architectural Analysis & Implementation Specification

**Document Reference:** `docs/PHASE_4C_3_2_4_OPERATIONAL_EVENT_BILLING_ARCHITECTURE.md`  
**Phase:** 4C.3.2.4 — Operational & Event Billing Calculation Engine (Step 1: Read-Only Architecture Analysis)  
**Author:** Senior Backend Architect & PostgreSQL Financial Systems Engineer  
**Date:** 2026-11-07  
**Status:** ARCHITECTURAL SPECIFICATION & PLANNING BASELINE  
**Target Recommendation:** READY WITH CONDITIONS  

---

## Executive Summary

Phase 4C.3.2 has progressively established the commercial foundation for ColdChain360:
1. **Phase 4C.3.2.1:** Billing Calculation Architecture & Concurrency Blueprint.
2. **Phase 4C.3.2.2:** Core Tariff Resolution Engine (6-tier precedence, strict anti-fallback, Option A Expired Agreement guard).
3. **Phase 4C.3.2.3:** Daily Storage Billing Calculation Engine (reconciled snapshots, arrival-day inclusion, departure-day exclusion, dual grace mechanics, minimum storage shortfall, take-or-pay shortfall, customer mutex serialization).
4. **Phase 4C.3.2.3.4 & 4C.3.2.3.5:** Shortfall Concurrency & Integrity Hardening and Independent Verification.

This document delivers the **read-only architectural analysis and integration plan** for **Phase 4C.3.2.4: Operational & Event Billing Calculation Engine**. This engine evaluates captured operational transactions (`BillableEvent` records with status `PENDING`) and transforms them into itemized, audited, and immutable financial charge lines (`BillingChargeLine` records) attached to a customer `BillingRun`.

The architecture guarantees:
- **Zero Double-Billing & Idempotency:** Deterministic event-to-charge linkage with safe recalculation for `DRAFT` billing runs without affecting daily storage charge lines.
- **Historical Tariff Integrity:** Reversals (`HANDLING_REVERSAL`) inherit the exact unit rate and tax parameters of their parent event rather than silently re-resolving tariffs on the reversal date.
- **Strict Concurrency Hierarchy:** All calculations acquire the canonical row-level customer mutex before touching any entity, eliminating deadlock and race conditions.
- **Unbroken Financial Auditability:** Applied pricing parameters are permanently frozen in `rate_snapshot` JSON on every charge line.
- **Explicit Tracking of Open Findings:** Seamless remediation tracking for audit findings `AUD4C-01`, `AUD4C-02`, `AUD4C-03`, and `AUD4C-05`.

---

## 1. Existing Implementation Map

The repository was systematically audited to identify all active models, fields, constraints, services, and hooks involved in operational and event billing:

```
+-------------------------------------------------------------------------------------------------------------+
|                                         EXISTING REPOSITORY ASSETS                                          |
+-------------------------------------------------------------------------------------------------------------+
| Module / Entity         | File Path & Line Numbers       | Key Responsibilities & Architectural Notes        |
+-------------------------+--------------------------------+---------------------------------------------------+
| BillableEvent           | backend/app/models/billing.py  | Immutable physical operational event record:      |
|                         | Lines 31-148                   | - Fields: id, organization_id, customer_id,       |
|                         |                                |   warehouse_id, event_type, source_entity_type,   |
|                         |                                |   source_entity_id, source_line_id, timestamp,    |
|                         |                                |   billing_date, quantity, unit, commodity,        |
|                         |                                |   variety, idempotency_key, status, parent_event, |
|                         |                                |   metadata_json, created_by_user_id.              |
|                         |                                | - Constraints:                                    |
|                         |                                |   * uq_billable_events_org_idempotency            |
|                         |                                |   * chk_billable_events_quantity_sign:            |
|                         |                                |     HANDLING_REVERSAL requires quantity < 0       |
|                         |                                |     Non-reversals require quantity > 0            |
|                         |                                |   * ix_billable_events_lookup:                    |
|                         |                                |     (organization_id, customer_id, status,        |
|                         |                                |      billing_date)                                |
+-------------------------+--------------------------------+---------------------------------------------------+
| BillingChargeLine       | backend/app/models/billing.py  | Itemized calculated financial charge line:        |
|                         | Lines 331-443                  | - Fields: id, organization_id, billing_run_id,    |
|                         |                                |   billable_event_id, batch_id, charge_type,       |
|                         |                                |   status, description, quantity, unit,            |
|                         |                                |   days_billed, unit_rate, rate_basis, subtotal,   |
|                         |                                |   tax_category, tax_rate, tax_amount, total,      |
|                         |                                |   tariff_rate_item_id, rate_snapshot JSON.        |
|                         |                                | - Constraints:                                    |
|                         |                                |   * fk_charge_lines_org_event (SET NULL)          |
|                         |                                |   * chk_charge_lines_rate_non_negative            |
|                         |                                |   * chk_charge_lines_days_non_negative            |
|                         |                                |   * ix_charge_lines_run (org_id, billing_run_id)  |
+-------------------------+--------------------------------+---------------------------------------------------+
| BillingRun              | backend/app/models/billing.py  | Customer financial evaluation period header:      |
|                         | Lines 225-329                  | - Fields: id, organization_id, run_number,        |
|                         |                                |   customer_id, contract_id, period_start,         |
|                         |                                |   period_end, status (DRAFT, CALCULATING,         |
|                         |                                |   CALCULATED, APPROVED, FINALIZED, VOIDED),       |
|                         |                                |   subtotal, tax_amount, total_amount.             |
|                         |                                | - Constraints:                                    |
|                         |                                |   * uq_billing_runs_org_run_number                |
|                         |                                |   * chk_billing_runs_dates (end >= start)         |
+-------------------------+--------------------------------+---------------------------------------------------+
| Tariff Resolution       | backend/app/services/          | 6-level precedence resolver:                      |
| Service                 | tariff_resolution_service.py   | 1. CustomerTariffAssignment                       |
|                         | Lines 1-785                    | 2. CustomerContract                               |
|                         |                                | 3. Warehouse + Commodity TariffPlan               |
|                         |                                | 4. Warehouse TariffPlan                           |
|                         |                                | 5. Commodity TariffPlan                           |
|                         |                                | 6. Organization Default TariffPlan                |
|                         |                                | - Strict anti-fallback leakage guard              |
|                         |                                | - Option A Expired Agreement guard (HTTP 422)     |
|                         |                                | - RateUnit.FIXED allowed for non-storage charges  |
|                         |                                | - Preserves exact configured tax values           |
+-------------------------+--------------------------------+---------------------------------------------------+
| Billing Event           | backend/app/services/          | Ingestion hooks for operational events:           |
| Service                 | billing_event_service.py       | - record_grn_approved_events (lines 70-187)       |
|                         | Lines 1-876                    | - record_dispatch_authorized_events (190-318)     |
|                         |                                | - record_dispatch_return_events (525-711)         |
|                         |                                | - record_gate_pass_cancelled_events (714-814)     |
|                         |                                | - resolve_applicable_restocking_fee_rate (320-523)|
|                         |                                | - list_billable_events & get_billable_event       |
+-------------------------+--------------------------------+---------------------------------------------------+
| Storage Billing         | backend/app/services/          | Daily storage engine:                             |
| Service                 | storage_billing_service.py     | - Customer mutex (acquire_customer_mutex, 111-134)|
|                         | Lines 1-898                    | - Storage calculation (136-419)                   |
|                         |                                | - calculate_min_storage_shortfall (421-620)       |
|                         |                                | - calculate_take_or_pay_shortfall (622-897)       |
+-------------------------+--------------------------------+---------------------------------------------------+
| Operational Event Hooks | backend/app/services/          | - goods_receipt_service.py: line 501 calls        |
|                         | goods_receipt_service.py       |   record_grn_approved_events                      |
|                         | outward_service.py             | - outward_service.py: line 1012 calls             |
|                         |                                |   record_dispatch_authorized_events               |
|                         |                                | - outward_service.py: line 1450 calls             |
|                         |                                |   record_gate_pass_cancelled_events               |
|                         |                                | - outward_service.py: line 1516 calls             |
|                         |                                |   record_dispatch_return_events                   |
+-------------------------+--------------------------------+---------------------------------------------------+
| API Endpoints &         | backend/app/api/v1/endpoints/  | - billing_events.py: GET list/detail              |
| Schemas                 | billing_events.py              | - billing_snapshots.py: snapshot endpoints        |
|                         | backend/app/schemas/billing.py | - schemas/billing.py: BillableEventRead,          |
|                         |                                |   BillingRunRead, BillingChargeLineRead           |
+-------------------------+--------------------------------+---------------------------------------------------+
```

---

## 2. Current Data Flow and Transaction Boundaries

### 2.1 Event Ingestion Lifecycle (Completed in Prior Phases)
Operational transactions create immutable `BillableEvent` records atomically within the parent business transaction:

```
[GRN Approval] -------------> record_grn_approved_events()
                              ├── INWARD_HANDLING (per line, status: PENDING)
                              └── WEIGHBRIDGE_INWARD (if slip present, status: PENDING)

[Dispatch Authorization] ---> record_dispatch_authorized_events()
                              ├── OUTWARD_HANDLING (per item, status: PENDING)
                              └── WEIGHBRIDGE_OUTWARD (if slip present, status: PENDING)

[Dispatch Return] ----------> record_dispatch_return_events()
                              ├── HANDLING_REVERSAL (qty < 0, links parent_event_id, PENDING)
                              └── RESTOCKING_FEE (conditional if configured, PENDING)

[Gate Pass Cancel] ---------> record_gate_pass_cancelled_events()
                              └── HANDLING_REVERSAL (for unreturned qty, links parent, PENDING)
```

**Key Architectural Fact:**  
All event ingestion hooks generate `BillableEvent` records in `BillableEventStatus.PENDING`. No commercial financial calculation is performed at event creation time (except evaluating if a restocking fee rate exists). The physical operations commit safely regardless of tariff changes or future billing run schedules.

### 2.2 Existing Storage Calculation Boundaries
`StorageBillingService.calculate_daily_storage_charges()` operates strictly on `DailyStorageSnapshot` records where `closing_quantity > 0`:
1. Acquires row-level customer mutex (`SELECT id FROM customers WHERE id = :customer_id FOR UPDATE`).
2. Validates `BillingRun` is `DRAFT` and owned by the customer.
3. Purges existing DRAFT lines matching:
   ```sql
   DELETE FROM billing_charge_lines
   WHERE organization_id = :org_id
     AND billing_run_id = :run_id
     AND charge_type = 'STORAGE'
     AND billable_event_id IS NULL
     AND description NOT LIKE '%Shortfall%';
   ```
4. **Isolation Guarantee:** Storage recalculation **never** touches `BillingChargeLine` records where `billable_event_id IS NOT NULL` or `description LIKE '%Shortfall%'`.

### 2.3 Current Missing Link: Operational Event Calculation
Currently, no service method calculates financial charge lines from `BillableEvent` records. The events remain in `status = PENDING` indefinitely. Phase 4C.3.2.4 bridges this exact gap.

---

## 3. Proposed Event Calculation Lifecycle

### 3.1 Supported Operational Event Types

| Event Type (`BillableEventType`) | Applicable Tariff Charge (`TariffChargeType`) | Chargeable | Reversible | Unit & Basis Mapping | Calculation Rule |
|---|---|---|---|---|---|
| `INWARD_HANDLING` | `INWARD_HANDLING` (legacy fallback: `UNLOADING`) | Yes | Yes (compensating reversal) | `event.unit` -> `RateUnit` or `RateUnit.FIXED` | Unit rate $\times$ `event.quantity` or flat `FIXED` amount |
| `OUTWARD_HANDLING` | `OUTWARD_HANDLING` (legacy fallback: `LOADING`) | Yes | Yes (compensating reversal) | `event.unit` -> `RateUnit` or `RateUnit.FIXED` | Unit rate $\times$ `event.quantity` or flat `FIXED` amount |
| `WEIGHBRIDGE_INWARD` | `WEIGHBRIDGE` | Yes | No (executed physical fact) | `VEHICLE` -> `RateUnit.VEHICLE` or `RateUnit.FIXED` | Unit rate $\times$ `1.00` vehicle slip |
| `WEIGHBRIDGE_OUTWARD` | `WEIGHBRIDGE` | Yes | No (executed physical fact) | `VEHICLE` -> `RateUnit.VEHICLE` or `RateUnit.FIXED` | Unit rate $\times$ `1.00` vehicle slip |
| `HANDLING_REVERSAL` | Same charge type as parent event | Yes (negative credit) | No | Inherits parent event's exact rate unit and basis | **Inherits parent event's unit rate and tax parameters** |
| `RESTOCKING_FEE` | `RESTOCKING_FEE` | Yes | No | `RateUnit.FIXED` or `RateUnit` matching return unit | `FIXED` amount per operation or per-unit rate $\times$ `returned_qty` |
| `OTHER` | `OTHER` | Yes | Yes | Explicit unit or `RateUnit.FIXED` | Unit rate $\times$ quantity |

### 3.2 Non-Billable / Excluded Types
- `STORAGE_CLOSING_BALANCE`: Excluded from operational event calculation. Managed exclusively by `DailyStorageSnapshot` and `StorageBillingService.calculate_daily_storage_charges()`.
- `RESERVATION_HOLD`: Excluded from operational calculation unless explicit reservation billing contracts are active.

---

## 4. Tariff and Tax Resolution Rules

### 4.1 Six-Level Tariff Precedence Integration
Operational event calculation reuses the canonical `resolve_customer_tariff()` function from `app.services.tariff_resolution_service`:

$$\text{Assignment} \succ \text{Contract} \succ \text{Wh+Comm Plan} \succ \text{Wh Plan} \succ \text{Comm Plan} \succ \text{Org Default Plan}$$

1. **Deterministic Resolution:** If multiple candidate assignments or contracts match at the same specificity, raises `HTTP 409 Conflict`.
2. **Strict Anti-Fallback Leakage:** If an agreement (assignment, contract, or warehouse plan) is identified, it **must** define an active, unit-compatible rate for the requested charge type. It never falls back to lower tiers. Missing rate raises `HTTP 422 Unprocessable Entity`.
3. **Option A Expired Agreement Guard:** If the customer had a dedicated assignment or contract that is inactive, expired, or terminated, raises `HTTP 422 EXPIRED_CUSTOMER_AGREEMENT`.

### 4.2 Reversal Rate Inheritance (Financial Principle)
A `HANDLING_REVERSAL` event (created during gate-pass cancellation or dispatch return) represents a compensating credit for a physical operation that was undone.

> [!IMPORTANT]
> **Strict Reversal Pricing Invariant:**  
> A reversal line item **MUST NOT** re-resolve tariffs using today's tariff schedule or current date. It **MUST INHERIT** the exact unit rate, rate basis, SAC code, tax category, and tax rate applied to the original event.

#### Reversal Rate Resolution Algorithm:
```
1. Fetch parent BillableEvent via event.parent_event_id.
2. Check if parent event already has an existing BillingChargeLine:
   a. If YES:
      - Inherit parent_line.unit_rate
      - Inherit parent_line.rate_basis
      - Inherit parent_line.tax_category
      - Inherit parent_line.tax_rate
      - Inherit parent_line.sac_code (from rate_snapshot)
      - Inherit parent_line.tariff_rate_item_id
   b. If NO (parent event is in the SAME DRAFT billing run and calculated together):
      - Resolve tariff for parent event as of parent_event.billing_date.
      - Apply the exact same resolved rate to both parent and reversal.
   c. If NO (parent event was never billed, e.g. unbilled historical event):
      - Resolve tariff for parent event as of parent_event.billing_date.
      - Inherit those parameters for the reversal.
3. Quantity Basis:
   - For PER_UNIT rates:
     subtotal = round(event.quantity * inherited_unit_rate, 2)  [Note: event.quantity is NEGATIVE]
     tax_amount = round(subtotal * (inherited_tax_rate / 100), 2)  [NEGATIVE]
     total_amount = subtotal + tax_amount  [NEGATIVE]
   - For FIXED rates:
     * Full Cancellation: subtotal = -1.00 * inherited_unit_rate
     * Partial Return: Fixed operational charges are NOT partially credited (per commercial policy).
```

### 4.3 Exact Decimal Arithmetic & Statutory Tax Calculation
All monetary values preserve financial rounding standards without floating-point errors:
- Quantities: `Numeric(12, 2)` (using `Decimal`)
- Unit Rates: `Numeric(12, 4)`
- Subtotals: `(quantity * unit_rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)`
- Taxes: `(subtotal * (tax_rate / 100)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)` if taxable; else `Decimal("0.00")`
- Totals: `subtotal + tax_amount`
- Preserves configured `tax_category` (e.g. `TAXABLE`, `EXEMPT`, `NIL_RATED`) and `tax_rate` directly from the tariff rate item. **Never infers GST exemption from commodity names.**

---

## 5. Idempotency, Recalculation, and Lifecycle Strategy

### 5.1 Billing Run Status Flow
```
+-------------+      calculate_charges()      +------------------+
|    DRAFT    | ----------------------------> |    CALCULATED    |
+-------------+                               +------------------+
       |                                                |
       | recalculate (purge & reset events)             | approve_run()
       v                                                v
+-------------+                               +------------------+
|    DRAFT    |                               |     APPROVED     | (Immutable)
+-------------+                               +------------------+
                                                        |
                                                        | finalize_run()
                                                        v
                                              +------------------+
                                              |    FINALIZED     | (Ledger Posted)
                                              +------------------+
```

### 5.2 Safe DRAFT Recalculation
When recalculating operational charges for a `DRAFT` billing run:
1. **Find Existing Operational Lines:**
   ```sql
   SELECT id, billable_event_id
   FROM billing_charge_lines
   WHERE organization_id = :org_id
     AND billing_run_id = :run_id
     AND billable_event_id IS NOT NULL;
   ```
2. **Reset Associated Events Back to PENDING:**
   ```sql
   UPDATE billable_events
   SET status = 'PENDING'
   WHERE organization_id = :org_id
     AND id IN (:event_ids)
     AND status = 'CALCULATED';
   ```
3. **Purge Only Operational Charge Lines:**
   ```sql
   DELETE FROM billing_charge_lines
   WHERE organization_id = :org_id
     AND billing_run_id = :run_id
     AND billable_event_id IS NOT NULL;
   ```
4. **Safety Verification:** Daily storage charge lines (`billable_event_id IS NULL`) and shortfall lines are **completely untouched**.

### 5.3 APPROVED and FINALIZED Immutability
- If `billing_run.status != BillingRunStatus.DRAFT`, any calculation attempt immediately raises `HTTP 422 Unprocessable Entity`.
- Once a billing run is `APPROVED` or `FINALIZED`, all associated `BillableEvent` records transition from `CALCULATED` $\rightarrow$ `BILLED`.
- A `BILLED` event can never be included in any subsequent billing run.

### 5.4 Database-Level Uniqueness Constraint
To guarantee zero double-billing at the database level without restricting multi-day storage charge lines:
- Storage lines have `billable_event_id IS NULL` and legitimately produce multiple lines per batch.
- Operational lines have `billable_event_id IS NOT NULL`.
- We specify a **partial unique index** in PostgreSQL / SQLite:
  ```sql
  CREATE UNIQUE INDEX uq_charge_lines_run_event
  ON billing_charge_lines (organization_id, billing_run_id, billable_event_id)
  WHERE billable_event_id IS NOT NULL;
  ```
- This guarantees that within a billing run, a billable event can **never** have more than one charge line.

---

## 6. Concurrency and Tenant Isolation Design

### 6.1 Canonical Lock Ordering Hierarchy
To prevent deadlock across concurrent processes (GRN approval, dispatch authorization, daily snapshot generation, and billing calculations), all operations strictly follow the canonical lock order:

$$\mathbf{Customer\ (Row\ Mutex)} \longrightarrow \mathbf{BillingRun} \longrightarrow \mathbf{BillableEvent} \longrightarrow \mathbf{BillingChargeLine}$$

```
Step 0: Acquire Customer Row Mutex:
        SELECT id FROM customers
        WHERE organization_id = :org_id AND id = :customer_id
        FOR UPDATE;

Step 1: Validate / Lock BillingRun:
        SELECT * FROM billing_runs
        WHERE organization_id = :org_id AND id = :run_id
        FOR UPDATE;

Step 2: Lock Eligible BillableEvents:
        SELECT * FROM billable_events
        WHERE organization_id = :org_id
          AND customer_id = :customer_id
          AND status = 'PENDING'
          AND billing_date BETWEEN :start AND :end
        ORDER BY billing_date ASC, id ASC
        FOR UPDATE;

Step 3: Insert BillingChargeLines & Update Event Status to 'CALCULATED'.
```

### 6.2 Multi-Customer Batch Processing
If an organization-wide billing run evaluates multiple customers simultaneously, customers **MUST** be processed in strictly ascending `customer_id` order to eliminate AB/BA deadlocks.

### 6.3 Absolute Tenant Scoping
Every query across `BillableEvent`, `BillingRun`, `BillingChargeLine`, `CustomerContract`, `CustomerTariffAssignment`, `TariffPlan`, `TariffRateItem`, `InventoryBatch`, and `OutwardDispatch` includes `organization_id == org_id`.

---

## 7. API Changes Required

### 7.1 Schema Refinements (`backend/app/schemas/billing.py`)
In `backend/app/schemas/billing.py`, `BillingChargeLineBase` currently enforces `ge=0` on monetary fields:
```python
# CURRENT DEFINITION:
subtotal: Decimal = Field(..., ge=0, max_digits=12, decimal_places=2)
tax_amount: Decimal = Field(Decimal("0.00"), ge=0, max_digits=12, decimal_places=2)
total_amount: Decimal = Field(..., ge=0, max_digits=12, decimal_places=2)
```
> [!CAUTION]
> **API Serialization Blocker:**  
> `HANDLING_REVERSAL` charge lines have **negative subtotal, tax amount, and total amount**. The `ge=0` validation in Pydantic will raise a `ValidationError` when returning reversal charge lines!
>
> **Required Schema Change:**  
> Remove `ge=0` from `subtotal`, `tax_amount`, and `total_amount` in `BillingChargeLineBase` while retaining `unit_rate >= 0` and `days_billed >= 0`.

### 7.2 Endpoints to Add / Extend
1. `POST /api/v1/billing-runs/{run_id}/calculate-operational-charges`:
   - Triggers operational event calculation for a `DRAFT` billing run.
   - Accepts optional filters: `warehouse_id`, `event_types`.
   - Returns itemized calculated operational charge lines and summary statistics.
2. `POST /api/v1/billing-runs/{run_id}/recalculate-all`:
   - Atomically executes both daily storage calculations and operational event calculations under a single customer mutex transaction.
   - Updates `BillingRun.subtotal`, `tax_amount`, and `total_amount`.

---

## 8. Migration Requirements

### Migration 010: Operational Event Billing Indexes & Constraints
```python
"""add_operational_billing_partial_unique_index

Revision ID: 010_op_billing_idx
Revises: 009_billing_and_commercial
Create Date: 2026-11-07
"""
from alembic import op
import sqlalchemy as sa

def upgrade():
    # 1. Partial unique index on billing_charge_lines to guarantee 1 charge line per event per run
    op.create_index(
        "uq_charge_lines_run_event",
        "billing_charge_lines",
        ["organization_id", "billing_run_id", "billable_event_id"],
        unique=True,
        postgresql_where=sa.text("billable_event_id IS NOT NULL"),
        sqlite_where=sa.text("billable_event_id IS NOT NULL"),
    )

def downgrade():
    op.drop_index("uq_charge_lines_run_event", table_name="billing_charge_lines")
```

---

## 9. Explicit Tracking of Open Audit Findings

The table below details how findings from Phase 4C.3.2.3.5 are tracked, assigned ownership, and scheduled for remediation:

| Finding ID | Originating Module | Core Issue Description | Target Remediation in Phase 4C.3.2.4 | Validation Test & Gate |
|---|---|---|---|---|
| **AUD4C-01** | `storage_billing_service.py:506` | When `outward_dispatch_id` is omitted (`None`), `description.like("%Minimum Storage Shortfall%%")` matches ANY shortfall line for that batch, even lines belonging to a specific dispatch, suppressing legitimate batch-wide shortfall. | Update query to match only generic batch shortfall lines (where description does not contain `(Dispatch `) when `outward_dispatch_id is None`. | `test_min_storage_shortfall_omitted_dispatch_does_not_match_dispatch_specific_lines` |
| **AUD4C-02** | `storage_billing_service.py:521` | When `outward_dispatch_id` is supplied but does not exist in the tenant or organization, `if dispatch:` evaluates to false and quietly bypasses validation instead of returning 404. | Replace `if dispatch:` with immediate check: `if not dispatch: raise HTTPException(status_code=404, detail="Outward dispatch not found.")`. | `test_min_storage_shortfall_nonexistent_or_cross_tenant_dispatch_returns_404` |
| **AUD4C-03** | `storage_billing_service.py:530-550` | `disp_item_qty` sums gross `dispatched_quantity` without subtracting `returned_quantity` from `OutwardDispatchReturn`. Also fails to reject dispatches with status `CANCELLED`. | Compute net physical departure: `net_departed = sum(dispatched) - sum(returned)`. Reject dispatches with status `CANCELLED` with `HTTP 422`. | `test_min_storage_shortfall_net_departure_accounting_and_cancelled_dispatch_rejected` |
| **AUD4C-05** | Entire Billing Concurrency Suite | 23 PostgreSQL-dependent tests are skipped because Docker / PostgreSQL daemon is offline on `localhost:5432`. | Retain as operational pre-release gate. Execute full test suite against live PostgreSQL 16 before final release. | Pre-release CI/CD gate |

---

## 10. Detailed Implementation Sequence (Step 2 Preview)

```
[Step 2A: Shortfall Hardening]
 ├── Remediate AUD4C-01 (exact shortfall description scoping)
 ├── Remediate AUD4C-02 (strict 404 on invalid/cross-tenant dispatch)
 ├── Remediate AUD4C-03 (net physical departure & cancelled dispatch check)
 └── Verify 3 shortfall regression tests pass

[Step 2B: Schema & Migration]
 ├── Refactor BillingChargeLineBase to allow negative subtotal/tax/total for reversals
 └── Author Migration 010 (uq_charge_lines_run_event partial unique index)

[Step 2C: Operational Billing Engine]
 ├── Author OperationalBillingService in backend/app/services/operational_billing_service.py:
 │   ├── acquire_customer_mutex()
 │   ├── calculate_operational_charges()
 │   ├── resolve_reversal_rate_and_tax() (rate inheritance from parent)
 │   ├── purge_and_reset_draft_operational_lines()
 │   └── update_billing_run_totals()
 └── Add API endpoints in backend/app/api/v1/endpoints/billing_runs.py

[Step 2D: Verification & Audit]
 ├── Author backend/tests/test_operational_billing.py (covering all 12 test dimensions)
 ├── Run full backend regression suite (all 391+ tests passing)
 └── Compile Phase 4C.3.2.4 Implementation Report
```

---

## 11. Comprehensive Test Plan

The implementation in Step 2 will be validated by a dedicated test suite (`backend/tests/test_operational_billing.py`) covering 12 rigorous dimensions:

```
+---------------------------------------------------------------------------------------------------+
|                                  OPERATIONAL BILLING TEST MATRIX                                  |
+----+------------------------------------+---------------------------------------------------------+
| #  | Test Scenario                      | Verification Criteria                                   |
+----+------------------------------------+---------------------------------------------------------+
| 1  | INWARD_HANDLING calculation        | Verifies correct tariff rate item lookup, unit matching |
|    |                                    | (BAG/CRATE/KG), quantity multiplication, GST.           |
+----+------------------------------------+---------------------------------------------------------+
| 2  | OUTWARD_HANDLING calculation       | Verifies dispatch lines billed, status -> CALCULATED.   |
+----+------------------------------------+---------------------------------------------------------+
| 3  | WEIGHBRIDGE INWARD & OUTWARD       | Verifies 1.00 VEHICLE basis, fixed rate or per-vehicle. |
+----+------------------------------------+---------------------------------------------------------+
| 4  | RateUnit.FIXED per operation       | Verifies flat amount billed regardless of physical qty. |
+----+------------------------------------+---------------------------------------------------------+
| 5  | Strict anti-fallback leakage       | Verifies HTTP 422 if resolved plan lacks event rate.    |
+----+------------------------------------+---------------------------------------------------------+
| 6  | Option A Expired Agreement guard   | Verifies HTTP 422 EXPIRED_CUSTOMER_AGREEMENT.           |
+----+------------------------------------+---------------------------------------------------------+
| 7  | Reversal Rate Inheritance          | Verifies reversal inherits parent's exact unit rate and |
|    |                                    | tax parameters, not current date tariffs.               |
+----+------------------------------------+---------------------------------------------------------+
| 8  | Reversal exact mathematical symmetry| Verifies 100% reversal produces exact negative subtotal |
|    |                                    | and total (-subtotal_orig), zero net balance.          |
+----+------------------------------------+---------------------------------------------------------+
| 9  | Configured RESTOCKING_FEE billing  | Verifies restocking fee applied if configured; omitted  |
|    |                                    | if no rate configured on plan.                          |
+----+------------------------------------+---------------------------------------------------------+
| 10 | DRAFT Recalculation Idempotency    | Recalculating DRAFT run purges operational lines,       |
|    |                                    | resets events to PENDING, preserves storage lines.      |
+----+------------------------------------+---------------------------------------------------------+
| 11 | APPROVED / FINALIZED Immutability  | Attempting to calculate or alter non-DRAFT run returns  |
|    |                                    | HTTP 422. Billed events cannot be attached again.       |
+----+------------------------------------+---------------------------------------------------------+
| 12 | Customer Mutex & Tenant Isolation  | Verifies customer row mutex acquired first; cross-tenant|
|    |                                    | event or billing run IDs return 404 / 422.             |
+----+------------------------------------+---------------------------------------------------------+
```

---

## 12. Risks, Unresolved Business Decisions, and Limitations

1. **Fixed Rate Partial Reversals:**  
   *Risk:* If outward handling was billed under `RateUnit.FIXED` (e.g. ₹500 flat per truckload dispatch), how should a partial return (e.g. 50 bags returned out of 500) be credited?  
   *Decision Adopted:* Flat per-operation fixed charges represent executed truckload labor and are **only reversed upon full gate pass cancellation**, not upon partial returns. Partial returns reverse only per-unit handling charges.
2. **Cross-Period Reversals:**  
   *Scenario:* Outward dispatch occurs in January (billed in January run). Return occurs in February.  
   *Decision Adopted:* The February billing run generates a negative charge line referencing January's parent event rate snapshot. This directly reduces February's payable invoice, preserving exact historical tax integrity without retroactively modifying January's closed invoice.
3. **Storage Recalculation Cross-Talk:**  
   *Guarantee:* `StorageBillingService` deletes lines where `billable_event_id IS NULL`. `OperationalBillingService` deletes lines where `billable_event_id IS NOT NULL`. The two domains are completely orthogonal and cannot erase each other's charges.

---

## Final Recommendation

### **READY WITH CONDITIONS**

**Conditions for Implementation Authorization (Step 2):**
1. **Condition 1 (Shortfall Remediations):** Findings `AUD4C-01` (dispatch description matching), `AUD4C-02` (404 on missing dispatch), and `AUD4C-03` (net departure quantity accounting) must be remediated in `storage_billing_service.py` during Step 2 as an integrated hardening task.
2. **Condition 2 (Schema Amendment):** Pydantic schema `BillingChargeLineBase` in `backend/app/schemas/billing.py` must remove `ge=0` constraints on `subtotal`, `tax_amount`, and `total_amount` to permit valid negative reversal lines.
3. **Condition 3 (PostgreSQL Operational Gate):** Finding `AUD4C-05` (PostgreSQL 16 concurrency suite execution) remains tracked as an operational release gate before production deployment.

