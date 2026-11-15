# Phase 4C.3.2.3.1: Independent Storage Billing Integrity Audit

**Audit Title:** Independent Financial & Concurrency Integrity Audit of Daily Storage Billing Engine  
**Target Codebase:** ColdChain360 (`backend/app/services/storage_billing_service.py`, `backend/app/services/tariff_resolution_service.py`, `backend/app/services/daily_snapshot_service.py`, `backend/app/models/billing.py`)  
**Auditor:** Antigravity Advanced Agentic Coding Senior Architect (Read-Only Audit)  
**Date:** 2026-11-07  
**Mode:** STRICTLY READ-ONLY (Zero code, test, migration, or working-tree modifications)  
**Audit Verdict:** **REJECTED — REMEDIATION REQUIRED**  

---

## Executive Summary & Scope

An independent, rigorous, read-only audit of Phase 4C.3.2.3 (Daily Storage Billing Calculation Engine) was conducted. The audit inspected the actual source code, database models, Alembic migrations, mathematical formulas, and concurrency controls rather than relying on implementation reports.

While core daily snapshot consumption, pro-rata mathematics (`ACTUAL_DAYS` vs `FIXED_30`), and audit tariff snapshots (`rate_snapshot`) are correctly structured, the audit uncovered **4 High-Severity** and **4 Medium-Severity** financial and architectural vulnerabilities that prevent production authorization and require remediation prior to starting Phase 4C.3.2.4:

1. **F-SB-02 (High):** Minimum storage shortfall anti-double-billing guard completely blocks shortfall charges on all subsequent partial dispatches from the same batch.
2. **F-SB-03 (High):** Seasonal rate basis multiplies the entire seasonal lump sum by shortfall days (`departed_quantity * 250.00 * 9 days`), resulting in catastrophic overbilling.
3. **F-SB-06 (High):** `calculate_daily_storage_charges()` lacks draft line purging and unique constraints, creating duplicate payable charge lines if recalculated.
4. **F-SB-07 (High):** `DailyStorageSnapshotService` does not acquire the canonical Customer mutex, leaving snapshot generation and billing calculation concurrent and vulnerable to dirty reads under PostgreSQL (violating AUD-02).
5. **F-SB-01 (Medium):** Return child batches assign `received_date = date.today()`, resetting the contract temporal grace clock for returned goods.
6. **F-SB-04 (Medium):** Take-or-pay aggregation omits commodity filtering, erroneously netting across commodities.
7. **F-SB-05 (Medium):** Take-or-pay directly sums heterogeneous unit values without capacity unit normalization.
8. **F-SB-08 (Medium):** Implicit daily recurring reset of quantity grace allowance without contract-level basis configuration.

---

## 1. Temporal Grace Boundary Analysis

### 1.1. Code Inspection
In [`backend/app/services/storage_billing_service.py`](file:///d:/ColdChain360/backend/app/services/storage_billing_service.py#L155-L163):
```python
batch_rcv_date = snap.batch.received_date if snap.batch else snap_date
elapsed_days = (snap_date - batch_rcv_date).days

temporally_waived = False
if rate.free_grace_days is not None and rate.free_grace_days > 0:
    if elapsed_days < rate.free_grace_days:
        temporally_waived = True
```

### 1.2. Exact Boundary & Day-Count Convention
- **Day 0 Definition:** On the arrival date (`snap_date == batch.received_date`), `elapsed_days = 0`. The receipt day is evaluated as completed 24-hour elapsed day index **0**.
- **Day-Count Comparison:**
  - Let $\text{storage\_day\_number} = \text{elapsed\_days} + 1$ (1-indexed count of calendar days since receipt).
  - The condition $\text{elapsed\_days} < \text{free\_grace\_days}$ is mathematically identical to $\text{storage\_day\_number} \le \text{free\_grace\_days}$.
  - The formula $\max(0, \text{storage\_days} - \text{free\_grace\_days})$ yields $\text{billable\_days} = 0$ precisely when $\text{storage\_days} \le \text{free\_grace\_days}$.

### 1.3. Date-by-Date Evaluation (`batch.received_date = 2026-04-01`)

| Snapshot Date | Storage Day # | `elapsed_days` | `free_grace_days = 0` | `free_grace_days = 1` | `free_grace_days = 7` |
|---|---|---|---|---|---|
| **2026-04-01 (Receipt)** | Day 1 | 0 | **Billed** (`0 < 0` F) | **Waived** (`0 < 1` T) | **Waived** (`0 < 7` T) |
| **2026-04-02** | Day 2 | 1 | **Billed** (`1 < 0` F) | **Billed** (`1 < 1` F) | **Waived** (`1 < 7` T) |
| **2026-04-03** | Day 3 | 2 | **Billed** | **Billed** | **Waived** (`2 < 7` T) |
| **2026-04-04** | Day 4 | 3 | **Billed** | **Billed** | **Waived** (`3 < 7` T) |
| **2026-04-05** | Day 5 | 4 | **Billed** | **Billed** | **Waived** (`4 < 7` T) |
| **2026-04-06** | Day 6 | 5 | **Billed** | **Billed** | **Waived** (`5 < 7` T) |
| **2026-04-07** | Day 7 | 6 | **Billed** | **Billed** | **Waived** (`6 < 7` T) |
| **2026-04-08** | Day 8 | 7 | **Billed** | **Billed** | **Billed** (`7 < 7` F) |

**Conclusion on Boundary:** The day-count convention waives exactly $N$ calendar days starting on receipt date. The boundary conditions for $0$, $1$, and $7$ days are verified as mathematically exact.

### 1.4. Transfers, Partial Dispatches, and Returns
1. **Inter-Slot Stock Transfers:** In `inventory_service.py:308-460`, transfers update `BatchLocation` and write a single `StockMovementType.TRANSFER` ledger line. The `InventoryBatch` row is preserved, and `batch.received_date` is untouched. **The grace clock is preserved across transfers.**
2. **Partial Dispatches:** Outward dispatch decrements `batch.current_quantity`. The remaining stock retains `batch.received_date`. **The grace clock is preserved for remaining stock.**
3. **Dispatch Returns (F-SB-01 - Medium Severity):** In `outward_service.py:1436`, when damaged or quarantine goods return from a gate pass, a child batch is created with `received_date = date.today()`. When `storage_billing_service.py:155` calculates storage, `batch.received_date` on the child batch is the return date rather than the parent batch's receipt date. **This incorrectly grants returned goods a fresh grace period, leaking storage revenue.**

---

## 2. Quantity Grace Accounting Analysis

### 2.1. Code Inspection
In [`backend/app/services/storage_billing_service.py`](file:///d:/ColdChain360/backend/app/services/storage_billing_service.py#L169-L205):
```python
rate_groups: Dict[uuid.UUID, List[Tuple[DailyStorageSnapshot, ResolvedTariffRate, int]]] = {}
for snap, rate, waived, elapsed in evaluated_items:
    if not waived:
        rate_groups.setdefault(rate.tariff_rate_item_id, []).append((snap, rate, elapsed))

allocated_billable_qty: Dict[uuid.UUID, Decimal] = {}
for rate_item_id, group in rate_groups.items():
    first_rate = group[0][1]
    free_grace_units = first_rate.free_grace_units or Decimal("0.00")
    total_group_qty = sum(item[0].closing_quantity for item in group)
```

### 2.2. Accounting Verification
1. **Aggregation Scope:** `rate_groups` groups by `rate.tariff_rate_item_id`. Since tariff resolution is deterministic per customer, warehouse, commodity, charge type, and unit, this strictly bounds aggregation to `(organization, customer, warehouse, commodity, rate_unit, TariffChargeType.STORAGE)`.
2. **Aggregation Once per Day:** Verified. `total_group_qty = sum(item[0].closing_quantity for item in group)` aggregates all candidate batch snapshots for that day. `free_grace_units` is subtracted once from the aggregate, not per batch.
3. **Temporal Grace Exclusion:** Verified. Line 170 explicitly checks `if not waived:`. Batches exempt under temporal grace are excluded prior to aggregation and consume zero quantity grace.
4. **Unit Isolation:** Batches with different rate units (e.g. BAGS vs TONNES) resolve to distinct `tariff_rate_item_id`s; they cannot be aggregated into the same group.
5. **Decimal Rounding Residuals:** Lines 191-201 allocate net billable quantity proportionally across batches. The last batch receives `item_billable = net_billable_total - allocated_sum`. This guarantees that $\sum \text{batch\_billable} \equiv \text{net\_billable\_total}$ with zero decimal drift.
6. **Operational Charge Immunity:** Verified. Grace calculations are restricted to `TariffChargeType.STORAGE`. Handling and weighbridge resolutions ignore grace.
7. **Daily Reset Ambiguity (F-SB-08 - Medium Severity):** The loop applies `free_grace_units` daily. If a customer stores 100 bags for 30 days under a 100-bag grace allowance, they receive 3,000 bag-days of free storage. While intended for a daily threshold capacity allowance, this is not configurable for a fixed periodic quantity cap.

---

## 3. Minimum Storage Days Shortfall Analysis

### 3.1. Code Inspection
In [`backend/app/services/storage_billing_service.py`](file:///d:/ColdChain360/backend/app/services/storage_billing_service.py#L371-L408):
```python
elapsed_days = (departure_date - batch.received_date).days
if elapsed_days >= contract.min_storage_days:
    return None

shortfall_days = contract.min_storage_days - elapsed_days

# Anti-double-billing guard
stmt_exist = select(BillingChargeLine.id).where(
    BillingChargeLine.organization_id == org_id,
    BillingChargeLine.batch_id == batch_id,
    BillingChargeLine.charge_type == TariffChargeType.STORAGE,
    BillingChargeLine.description.like("%Minimum Storage Shortfall%"),
    BillingChargeLine.status != ChargeLineStatus.CANCELLED,
)
existing = (await db.execute(stmt_exist)).scalars().first()
if existing:
    return None

subtotal = (departed_quantity * daily_rate * Decimal(shortfall_days)).quantize(
    Decimal("0.01"), rounding=ROUND_HALF_UP
)
```

### 3.2. Critical Findings & Flaws

#### F-SB-02 (High Severity): Partial Dispatch Lockout
- **The Defect:** When a batch undergoes partial dispatches (e.g., 100 bags dispatched on Day 5, then 200 bags on Day 8 of a 15-day minimum contract):
  - On Dispatch 1 (100 bags), a shortfall line is generated for `batch_id`.
  - On Dispatch 2 (200 bags), `stmt_exist` matches the existing line for `batch_id` and line 388 exits with `return None`.
- **Impact:** **The second dispatch (200 bags) and all future partial dispatches are completely exempt from minimum storage shortfall.** The warehouse loses revenue on 900 out of 1,000 bags.

#### F-SB-03 (High Severity): Seasonal Rate Catastrophic Overcharge
- **The Defect:** In line 401, for non-daily/non-monthly rates (i.e. `SEASONAL`), `daily_rate = rate.rate_amount`. If the seasonal rate is 250.00 INR/bag (for an entire 6-month season) and `shortfall_days = 9`:
  $$\text{subtotal} = \text{departed\_quantity} \times 250.00 \times 9 = 2,250.00 \text{ INR per bag!}$$
- **Impact:** The customer is billed 9 times the entire seasonal lump sum. Under seasonal billing, the arrival lump sum already covers the entire season; shortfall days cannot be multiplied against a seasonal lump-sum rate.

#### F-SB-09 (Medium Severity): Disregard of Temporal Grace in Shortfall
- **The Defect:** `shortfall_days = contract.min_storage_days - elapsed_days`. If a customer stored goods for 5 days under a 7-day temporal grace contract, those 5 days were billed at 0.00 INR. On early departure, the shortfall charges only 10 days ($15 - 5$), allowing the customer to retain 5 free storage days despite failing to meet the contractual 15-day storage minimum.

---

## 4. Take-or-Pay Shortfall Analysis

### 4.1. Code Inspection
In [`backend/app/services/storage_billing_service.py`](file:///d:/ColdChain360/backend/app/services/storage_billing_service.py#L491-L550):
```python
stmt_snaps = select(DailyStorageSnapshot.closing_quantity).where(
    DailyStorageSnapshot.organization_id == org_id,
    DailyStorageSnapshot.customer_id == customer_id,
    DailyStorageSnapshot.snapshot_date >= period_start,
    DailyStorageSnapshot.snapshot_date <= period_end,
)
if warehouse_id is not None:
    stmt_snaps = stmt_snaps.where(DailyStorageSnapshot.warehouse_id == warehouse_id)

all_closing = (await db.execute(stmt_snaps)).scalars().all()
total_quantity_days = sum(all_closing, Decimal("0.00"))
average_stored_qty = (total_quantity_days / Decimal(period_days)).quantize(
    Decimal("0.01"), rounding=ROUND_HALF_UP
)

min_required_qty = contract.take_or_pay_minimum_quantity
if average_stored_qty >= min_required_qty:
    return None

shortfall_qty = min_required_qty - average_stored_qty
```

### 4.2. Critical Findings & Flaws

#### F-SB-04 (Medium Severity): Cross-Commodity Take-or-Pay Scope Leakage
- **The Defect:** The snapshot query (line 491) does NOT filter by `commodity`.
- **Impact:** If `CustomerContract.commodity == "Apples"` with a 500-bag take-or-pay minimum, and the customer stores 500 bags of "Potatoes", the query sums the Potato snapshots. The Apple take-or-pay shortfall evaluates to 0, erroneously treating the potato storage as fulfilling the apple contract commitment.

#### F-SB-05 (Medium Severity): Heterogeneous Unit Direct Summation
- **The Defect:** Line 501 executes `sum(all_closing)` across raw decimal values without verifying or converting to `contract.take_or_pay_unit`.
- **Impact:** If a customer stores 50 TONNES and 100 BAGS, the code computes $50 + 100 = 150$, corrupting the average quantity.

#### Double-Charging Assessment
- **Principle:** The engine bills actual stored bags via daily charge lines ($300 \text{ bags} \times \text{rate}$), and bills unutilized capacity via the take-or-pay line ($200 \text{ bags} \times \text{rate}$). Total billed equals $500 \times \text{rate}$.
- **Result:** In the standard case without grace, take-or-pay acts as an unutilized commitment fee and does not double-charge actual storage. However, if daily storage was waived under temporal or quantity grace, raw closing quantity is counted in line 501, allowing waived storage to satisfy the commercial take-or-pay revenue commitment.

---

## 5. Billing Charge-Line Integrity

### 5.1. Database Constraints vs Service Guards
In `backend/app/models/billing.py:410-440`:
- **Existing Constraints:**
  - `UniqueConstraint("organization_id", "id", name="uq_billing_charge_lines_org_id")`
  - Foreign keys to `billing_runs`, `billable_events`, `inventory_batches`, `tariff_rate_items`.
  - Check constraints: `unit_rate >= 0`, `days_billed >= 0`.
- **Missing Constraint:** **There is NO unique constraint on `(organization_id, billing_run_id, batch_id, snapshot_date)` or `(organization_id, billing_run_id, ...)`!**

### 5.2. F-SB-06 (High Severity): Missing Charge Line Recalculation Purge
- **The Defect:** `calculate_daily_storage_charges()` creates and adds `BillingChargeLine` instances directly to `db`. It does not check whether `DRAFT` lines already exist for `billing_run_id`.
- **Impact:** Calling `calculate_daily_storage_charges()` twice on the same draft `BillingRun` duplicates all storage charge lines.
- **Remediation:** `calculate_daily_storage_charges()` must delete existing `DRAFT` storage charge lines for `billing_run_id` before inserting new lines, or enforce idempotency.

### 5.3. Zero-Value Audit Lines
- When temporal grace waives storage, a line is written with `quantity = 0.00`, `subtotal = 0.00`, `total_amount = 0.00`, and `rate_snapshot["waived_reason"] = "TEMPORAL_GRACE"`.
- When summing `total_amount` for an invoice, adding 0.00 does not corrupt invoice totals.
- However, because `BillingChargeLine` lacks an `is_audit_only` boolean flag, invoice presentation queries must filter `total_amount > 0` or check `days_billed > 0` to prevent cluttering customer-facing invoices.

---

## 6. Customer Mutex & Concurrency Verification

### 6.1. The Canonical Mutex in `storage_billing_service.py`
Line 60:
```sql
SELECT id FROM customers WHERE id = :customer_id AND organization_id = :org_id FOR UPDATE
```
Acquired at line 97 of `calculate_daily_storage_charges()`. The session holds the row lock until commit/rollback by the transaction owner.

### 6.2. F-SB-07 (High Severity): Snapshot Service Omits Mutex (AUD-02 Violation)
- `DailyStorageSnapshotService.generate_daily_snapshots` locks batches (`InventoryBatch ... with_for_update()`), but **NEVER acquires the Customer row lock**.
- **Consequence:** If Worker 1 calculates billing while Worker 2 recalculates snapshots for the same customer:
  - Worker 1 holds the customer mutex.
  - Worker 2 bypasses the customer mutex completely, locks batch rows, and mutates `DailyStorageSnapshot.closing_quantity`.
  - Worker 1 reads mutating snapshot data during its billing run.
- **Remediation:** `DailyStorageSnapshotService` must acquire the Customer row mutex at entry whenever `customer_id` is supplied.

### 6.3. Status of the 23 Skipped PostgreSQL Concurrency Tests
- All 23 skipped tests require a running PostgreSQL 16 container (`localhost:5432`).
- None of the 23 skipped tests verify `Customer` mutex serialization between `calculate_daily_storage_charges` and `generate_daily_snapshots`.
- A dedicated test `test_postgresql_concurrent_billing_and_snapshot_mutex` must be implemented and executed against PostgreSQL 16.

---

## 7. Findings Prioritization Matrix

| Finding ID | Severity | Area | Description |
|---|---|---|---|
| **F-SB-02** | **HIGH** | Minimum Storage | Anti-double-billing guard on batch ID completely blocks shortfall charges on subsequent partial dispatches. |
| **F-SB-03** | **HIGH** | Minimum Storage | Seasonal lump-sum rate is multiplied by shortfall days, creating catastrophic 9x overbilling. |
| **F-SB-06** | **HIGH** | Charge Lines | Recalculation of draft billing runs creates duplicate payable lines (missing draft purge/idempotency). |
| **F-SB-07** | **HIGH** | Concurrency | `DailyStorageSnapshotService` does not acquire Customer mutex, breaking AUD-02 serialization guarantee. |
| **F-SB-01** | **MEDIUM** | Grace Boundary | Returned goods in child batches assign `received_date = today`, resetting the temporal grace clock. |
| **F-SB-04** | **MEDIUM** | Take-or-Pay | Snapshot query lacks commodity filtering, allowing different commodities to net against contract commitment. |
| **F-SB-05** | **MEDIUM** | Take-or-Pay | Sums raw closing quantities across heterogeneous capacity units without normalization. |
| **F-SB-08** | **MEDIUM** | Quantity Grace | Daily recurring reset of quantity grace allowance lacks contract-level basis configuration. |
| **F-SB-09** | **MEDIUM** | Minimum Storage | Early departure shortfall does not reconcile waived temporal grace storage days. |

---

## 8. Final Audit Verdict & Mandatory Remediation Gates

### Verdict
**REJECTED — REMEDIATION REQUIRED**

Phase 4C.3.2.4 (Operational & Event Billing Engine) **must NOT proceed** until the four high-severity vulnerabilities (F-SB-02, F-SB-03, F-SB-06, F-SB-07) and key medium vulnerabilities are remediated in a dedicated **Phase 4C.3.2.3.2** subphase.

### Mandatory Remediation Gates Before Phase 4C.3.2.4
1. **Remediate F-SB-02 (Partial Dispatch Minimum Storage):** Key shortfall records by `(batch_id, dispatch_id)` or track cumulative departed volume rather than a blanket per-batch guard.
2. **Remediate F-SB-03 (Seasonal Rate Shortfall):** Prohibit multiplying seasonal lump sums by shortfall days; set seasonal shortfall to 0 or raise explicit validation error.
3. **Remediate F-SB-06 (Charge Line Idempotency):** Purge existing `DRAFT` storage charge lines for `billing_run_id` before inserting recalculated lines.
4. **Remediate F-SB-07 (Unified Customer Mutex):** Add `acquire_customer_mutex` to `DailyStorageSnapshotService.generate_daily_snapshots` and range generation when `customer_id` is present.
5. **Remediate F-SB-04 (Take-or-Pay Scope):** Filter snapshots by `commodity == contract.commodity` when contract commodity is defined.
6. **Live PostgreSQL Verification Gate:** Run full test suite with active PostgreSQL 16 container, including dedicated concurrency tests between billing calculation and snapshot generation.

