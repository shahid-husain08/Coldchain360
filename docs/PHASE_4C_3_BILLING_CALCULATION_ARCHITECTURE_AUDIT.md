# Phase 4C.3 — Billing Calculation Engine Architecture & Integrity Audit

**ColdChain360 — Multi-Tenant Cold Storage Management SaaS Platform**  
**Audit Phase:** Phase 4C.3 — Commercial Billing Calculation Engine Architecture & Integrity Audit  
**Auditor:** Senior SaaS Billing Architect, PostgreSQL Specialist & Financial Systems Integrity Engineer  
**Date:** November 7, 2026  
**Git Checkpoint Reference:** Commit `b2ad25d` (`feat(billing): add commercial billing event capture`)  
**Previous Foundation:** Commit `3a9b6bc` (`feat(billing): add commercial tariffs and contract foundations`)  
**Audit Mode:** STRICTLY READ-ONLY Architecture & Integrity Audit  

---

## 1. Executive Summary & Verdict

### Final Verdict: **`APPROVED FOR IMPLEMENTATION`**

ColdChain360 has successfully implemented and verified the operational inventory foundation (Phases 1–3), commercial tariffs and contracts (Phase 4B, commit `3a9b6bc`), and the commercial billable event capture layer (Phase 4C.2, commit `b2ad25d`).

The objective of **Phase 4C.3** is to architect the core calculation engine that transforms raw physical stock snapshots and captured operational billable events into accurate, reproducible, customer-specific billing charges, encapsulated in immutable billing runs and customer ledger entries.

### Key Audit Findings & Conclusions

1. **Existing Schema Sufficiency:** The 5 core billing tables created in Migration 011 (`billable_events`, `daily_storage_snapshots`, `billing_runs`, `billing_charge_lines`, `customer_ledger_entries`) and the quantity sign integrity constraint in Migration 012 provide a complete structural foundation. **No mandatory new database tables are required for Phase 4C.3.**
2. **Midnight Closing Snapshot Foundation (BD-1):** Midnight closing physical balances at the batch level automatically and mathematically satisfy the standard cold storage rule: **Arrival day billable; departure day free**. Partial dispatches and slot transfers leave the batch physical closing balance completely accurate without double counting.
3. **Grace Period Anchoring (BD-2):** Grace periods are deducted from total eligible storage duration (`billable_days = total_days - grace_days`) anchored strictly to the immutable `batch.received_date`. Slot transfers (`StockMovementType.TRANSFER`) do not modify `batch.received_date` or reset grace periods.
4. **Reversal Rate Inheritance (BD-5):** To eliminate rate drift, compensating reversals (`HANDLING_REVERSAL`) must inherit the exact unit rate, tax category, tax rate, and tariff snapshot from the parent `OUTWARD_HANDLING` event rather than re-resolving current tariffs.
5. **Strict Unit Conversion Protocol (BD-3):** If physical stock is measured in `BAGS` and a tariff rate is quoted in `QUINTAL` or `KG`, the engine must reject calculation with `HTTP 422 UNPROCESSABLE_ENTITY` unless an explicit, versioned conversion factor is configured. Defaulting to 50 kg/bag is strictly prohibited.
6. **Concurrency & Overlap Prevention:** Overlapping billing runs for the same customer must be prevented via transactional locking on the `Customer` row (`SELECT ... FOR UPDATE`) coupled with period non-overlap verification. Events claimed by a billing run must transition immediately from `PENDING` to `CALCULATED` to prevent duplicate processing.
7. **Statutory Tax Integrity:** GST classifications (`EXEMPT`, `TAXABLE`, `NIL_RATED`) and rates must never be inferred from commodity names. They must be extracted from the active `TariffRateItem` and preserved in `BillingChargeLine.rate_snapshot`.

---

## 2. Existing Implementation Inventory

The Phase 4C.3 billing engine builds upon an extensive set of existing models, schemas, and services across the repository:

| Layer | Component | File Path | Existing Capabilities Consumed |
| :--- | :--- | :--- | :--- |
| **Operational Models** | `GoodsReceipt`, `GoodsReceiptLine` | [`goods_receipt.py`](file:///d:/ColdChain360/backend/app/models/goods_receipt.py) | `status == APPROVED`, `received_at`, `lines.quantity`, `lines.unit`, `net_weight`, `weighbridge_slip_number`. |
| | `InventoryBatch`, `BatchLocation` | [`inventory.py`](file:///d:/ColdChain360/backend/app/models/inventory.py) | Authoritative physical source of truth (`BatchLocation.current_quantity`, `InventoryBatch.current_quantity`), `received_date`. |
| | `StockMovement` | [`inventory.py`](file:///d:/ColdChain360/backend/app/models/inventory.py) | Append-only movement ledger (`INWARD`, `OUTWARD`, `TRANSFER`, `ADJUSTMENT`) for snapshot reconstruction. |
| | `OutwardDispatch`, `GatePass` | [`outward.py`](file:///d:/ColdChain360/backend/app/models/outward.py) | `dispatched_at`, `gate_pass.status == DEPARTED`, dispatch lines, weighbridge slips. |
| | `OutwardDispatchReturn` | [`outward.py`](file:///d:/ColdChain360/backend/app/models/outward.py) | `returned_quantity`, `condition`, `receiving_batch_id`, pre-departure dock return facts. |
| **Commercial Models** | `TariffPlan`, `TariffRateItem` | [`commercial.py`](file:///d:/ColdChain360/backend/app/models/commercial.py) | Rate schedules, `charge_type`, `rate_amount` (Numeric 12,4), `rate_unit`, `rate_basis`, `tax_category`, `tax_rate`, date boundaries. |
| | `CustomerContract` | [`commercial.py`](file:///d:/ColdChain360/backend/app/models/commercial.py) | `start_date`, `end_date`, `billing_frequency`, `pro_rata_basis`, `free_grace_days`, `min_storage_days`, `take_or_pay_minimum_quantity`. |
| | `CustomerTariffAssignment` | [`commercial.py`](file:///d:/ColdChain360/backend/app/models/commercial.py) | Effective-dated customer-to-tariff binding with non-overlapping date intervals. |
| **Billing Foundation** | `BillableEvent` | [`billing.py`](file:///d:/ColdChain360/backend/app/models/billing.py) | Immutable operational billable facts with SHA-256 idempotency key, quantity sign check constraint (Migration 012). |
| | `DailyStorageSnapshot` | [`billing.py`](file:///d:/ColdChain360/backend/app/models/billing.py) | Physical closing balance per batch per date with `uq_daily_storage_snapshots_org_batch_date`. |
| | `BillingRun` | [`billing.py`](file:///d:/ColdChain360/backend/app/models/billing.py) | Customer billing run header with `period_start`, `period_end`, versioning, status (`DRAFT`, `CALCULATING`, `CALCULATED`, `APPROVED`, `FINALIZED`, `VOIDED`). |
| | `BillingChargeLine` | [`billing.py`](file:///d:/ColdChain360/backend/app/models/billing.py) | Itemized charge lines with `rate_snapshot` JSON, `days_billed`, `unit_rate`, `subtotal`, `tax_amount`, `total_amount`. |
| | `CustomerLedgerEntry` | [`billing.py`](file:///d:/ColdChain360/backend/app/models/billing.py) | Append-only financial ledger with `DEBIT` / `CREDIT` entries and running balances. |
| **Services & APIs** | `billing_event_service` | [`billing_event_service.py`](file:///d:/ColdChain360/backend/app/services/billing_event_service.py) | Event capture on GRN approval, GatePass departure, dock return, cancellation reversals, restocking fee rate matching. |
| | `billing_events` API | [`billing_events.py`](file:///d:/ColdChain360/backend/app/api/v1/endpoints/billing_events.py) | Tenant-scoped event listing and detail endpoints. |

---

## 3. Billing Calculation Engine Architecture

The Phase 4C.3 calculation engine is structured into a clean, layered pipeline that decouples physical inventory facts from commercial valuation rules:

```mermaid
flowchart TD
    subgraph DataSources["Authoritative Physical & Event Layer"]
        B["InventoryBatch & StockMovement Ledger"] --> S["Daily Closing Storage Snapshots (Midnight)"]
        E["Immutable Billable Events (Inward, Outward, Weighbridge, Reversals)"]
        C["Signed CustomerContract & CustomerTariffAssignment"]
    end

    subgraph CalculationEngine["Billing Calculation Engine (Phase 4C.3)"]
        RunInit["1. Initialize BillingRun (Tenant, Customer, Period, Lock)"]
        ResolveTariff["2. Resolve Applicable Tariff Plan & Rate Items (5-Tier Precedence)"]
        CalcStorage["3. Calculate Storage Charges (Pro-Rata, Grace Days, Min Days, Take-or-Pay)"]
        CalcHandling["4. Calculate Handling & Service Charges (Event Valuation, Reversal Inheritance)"]
        Aggregate["5. Aggregate Charge Lines, Tax Categorization & Financial Precision"]
    end

    subgraph Output["Financial & Ledger Records"]
        RunInit --> ResolveTariff
        S --> CalcStorage
        E --> CalcHandling
        C --> ResolveTariff
        ResolveTariff --> CalcStorage
        ResolveTariff --> CalcHandling
        CalcStorage --> Aggregate
        CalcHandling --> Aggregate
        Aggregate --> BRun["BillingRun (CALCULATED / APPROVED)"]
        BRun --> Finalize["Finalize Billing Run (Immutability Lock)"]
        Finalize --> Ledger["CustomerLedgerEntry (DEBIT / CREDIT)"]
        Finalize --> EventUpdate["BillableEvent.status = BILLED"]
    end
```

### Architectural Principles

1. **Physical Facts are Immutable:** The calculation engine never alters batch quantities, locations, or operational timestamps. It reads physical balances and billable events as read-only inputs.
2. **Reproducibility:** Given identical operational data, rate items, and contract terms, re-running calculation on a draft run must produce bit-for-bit identical charges.
3. **Snapshot Isolation:** Calculated charge lines embed the complete resolved rate item in `BillingChargeLine.rate_snapshot`. Future tariff price modifications never impact historical finalized runs.
4. **Zero Float Arithmetic:** All monetary calculations use Python `Decimal` with PostgreSQL `NUMERIC(12, 2)` (amounts) and `NUMERIC(12, 4)` (unit rates).

---

## 4. Storage Calculation Rules & Mathematical Models

### 4.1 Midnight Closing Physical Snapshots (BD-1 Implementation)

Daily storage billing is founded on daily midnight physical closing balances per batch:

$$\text{Closing Balance}(B, D) = \text{Opening Balance}(B, D) + \sum \text{Inward Movements}(B, D) - \sum \text{Outward Movements}(B, D) \pm \sum \text{Adjustments}(B, D)$$

#### Arrival Day Billable, Departure Day Free Proof

- **Case 1: Full Storage Duration (May 10 Inward, May 20 Outward)**
  - On May 10 (arrival day), 1,000 bags are received. Midnight balance on May 10 = 1,000 bags. $\implies$ **Billed (Day 1)**.
  - On May 11 through May 19, midnight balance = 1,000 bags. $\implies$ **Billed (Days 2 to 10)**.
  - On May 20 (departure day), 1,000 bags are dispatched at 14:00. Midnight balance on May 20 = 0 bags. $\implies$ **Not Billed (Free)**.
  - Total Billable Days = $\text{May 20} - \text{May 10} = 10\text{ days}$. Exact match.
- **Case 2: Partial Dispatch (May 10 Inward 1,000 bags; May 15 Dispatch 400 bags; May 25 Dispatch 600 bags)**
  - May 10 to May 14 (5 days): Closing balance = 1,000 bags.
  - May 15 (departure day for 400 bags): 400 bags depart. Midnight balance = 600 bags. (The 400 departed bags are not in the midnight balance; May 15 is free for them).
  - May 15 to May 24 (10 days): Closing balance = 600 bags.
  - May 25 (departure day for remaining 600 bags): 600 bags depart. Midnight balance = 0 bags.
  - Total bag-days: $(1,000 \times 5) + (600 \times 10) = 5,000 + 6,000 = 11,000\text{ bag-days}$. Mathematically exact.
- **Case 3: Same-Day In-and-Out / Cross-Docking (Arrive May 10 at 08:00, Depart May 10 at 16:00)**
  - Midnight balance on May 10 = 0 bags.
  - Storage days = $0$. (Inward and Outward handling events are billed; storage is ₹0.00 unless contractual `min_storage_days` applies).

### 4.2 Grace Period Deduction (BD-2 Implementation)

Grace periods are configured via `CustomerContract.free_grace_days` or `TariffRateItem.free_grace_units`.

1. **Free Grace Days (`free_grace_days`):**
   Grace is anchored to the immutable `batch.received_date`. The first $N$ days of a batch's life are free:
   $$\text{Grace Interval} = [\text{received\_date}, \text{received\_date} + (N - 1)\text{ days}]$$
   For any snapshot date $D$:
   $$\text{If } D < \text{received\_date} + N \implies \text{Rate Applied} = \text{₹0.00 (Grace Day)}$$
   $$\text{If } D \ge \text{received\_date} + N \implies \text{Rate Applied} = R_{\text{daily}}$$
   - **Cross-Period Continuity:** If a batch arrives on March 29 with 5 grace days:
     - March 29, 30, 31 (3 days in March run) are grace days ($\text{Rate} = \text{₹0.00}$).
     - April 1, 2 (2 days in April run) are grace days ($\text{Rate} = \text{₹0.00}$).
     - April 3 onward is billable at $R_{\text{daily}}$.
     - Zero cumulative drift across monthly billing boundaries.
   - **Transfers between slots:** `StockMovementType.TRANSFER` moves bags between slots but never alters `batch.received_date`. Grace is never restarted or extended by transfers.

2. **Free Grace Units (`free_grace_units`):**
   If configured on `TariffRateItem` (e.g. 10 sample bags free):
   $$\text{Billable Quantity}(D) = \max(0, \text{Closing Quantity}(D) - \text{free\_grace\_units})$$

### 4.3 Contractual Minimum Storage Days (`min_storage_days`)

If `CustomerContract.min_storage_days` is configured (e.g. 15 days minimum):
- When a batch is fully depleted within the billing period, the engine checks:
  $$\text{Total Days Stored} = \text{depletion\_date} - \text{received\_date}$$
  $$\text{Shortfall Days} = \max(0, \text{min\_storage\_days} - \text{Total Days Stored})$$
- If $\text{Shortfall Days} > 0$, an additional charge line is generated:
  - `charge_type = TariffChargeType.STORAGE`
  - `description = "Minimum Storage Commitment Shortfall: Batch {batch_number} ({shortfall_days} days)"`
  - `quantity = batch.original_quantity`, `days_billed = shortfall_days`, `subtotal = quantity \times shortfall_days \times R_{daily}`.

### 4.4 Pro-Rata Monthly Rate Formulas

When the applicable tariff item specifies a monthly rate ($R_{\text{month}}$) with `rate_basis = BillingFrequency.MONTHLY`:

1. **Actual Calendar Days (`ProRataBasis.ACTUAL_DAYS`):**
   $$R_{\text{daily}}(M) = \frac{R_{\text{month}}}{\text{Days in Month } M} \quad (\text{Days} \in \{28, 29, 30, 31\})$$
   *Example:* Rate is ₹31.00/bag/month. In March (31 days), $R_{\text{daily}} = \text{₹1.0000}$. In April (30 days), $R_{\text{daily}} = \text{₹1.0333}$.
2. **Fixed 30-Day Commercial Month (`ProRataBasis.FIXED_30`):**
   $$R_{\text{daily}} = \frac{R_{\text{month}}}{30.0000}$$
   *Example:* Rate is ₹30.00/bag/month. $R_{\text{daily}} = \text{₹1.0000}$ for every calendar month.

### 4.5 Seasonal Lump-Sum Billing (BD-4 Implementation)

- **Strict Contractual Rule:** Seasonal lump-sum billing applies **ONLY** when `CustomerContract.billing_frequency == BillingFrequency.SEASONAL` AND the resolved `TariffRateItem.rate_basis == BillingFrequency.SEASONAL`.
- **Valuation:** The seasonal rate (e.g. ₹150.00 / bag / season) is assessed as a one-time lump-sum charge line when the batch is received:
  $$\text{Seasonal Storage Charge} = \text{batch.original\_quantity} \times R_{\text{season}}$$
- **Subsequent Daily Snapshots:** All subsequent daily closing snapshots for this batch during the active season are evaluated at $\text{₹0.00}$ to prevent double-charging.
- **Mid-Season Arrivals:** Any new batch arriving mid-season is charged the full contractual seasonal rate or pro-rata according to the signed contract terms.

### 4.6 Take-or-Pay Capacity Commitments

If `CustomerContract.take_or_pay_minimum_quantity` is configured (e.g. 2,000 bags):
1. At period end, compute the customer's average daily physical stored balance across the $P$ days of the billing period:
   $$\bar{Q}_{\text{stored}} = \frac{\sum_{d=1}^{P} \sum_{B} \text{Closing Quantity}(B, d)}{P}$$
2. If $\bar{Q}_{\text{stored}} < \text{take\_or\_pay\_minimum\_quantity}$:
   $$\text{Shortfall Quantity} = \text{take\_or\_pay\_minimum\_quantity} - \bar{Q}_{\text{stored}}$$
   $$\text{Shortfall Charge} = \text{Shortfall Quantity} \times R_{\text{storage\_monthly}}$$
3. Itemized as a separate `BillingChargeLine`:
   - `charge_type = TariffChargeType.RESERVATION_HOLD`
   - `description = "Take-or-Pay Capacity Commitment Shortfall ({period_start} to {period_end})"`
   - `quantity = Shortfall Quantity`, `subtotal = Shortfall Charge`.

---

## 5. Handling and Event-Based Billing Mapping

Every captured `BillableEvent` record is mapped deterministically to a `BillingChargeLine` during the billing run:

| `BillableEventType` | Operational Trigger | Quantity & Unit | Chargeable vs Reversing | Charge Type Mapped | Rate Resolution & Tariff Item |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`INWARD_HANDLING`** | GRN Approved Line | Line quantity, Line unit (`BAGS`, `CRATES`, `KG`) | Chargeable | `INWARD_HANDLING` | Resolves `TariffChargeType.INWARD_HANDLING` on customer tariff. Unit must match. |
| **`WEIGHBRIDGE_INWARD`** | GRN Weighbridge Slip | `1.00`, `VEHICLE` (or Net Weight in `TONNE`) | Chargeable | `WEIGHBRIDGE` | Resolves `TariffChargeType.WEIGHBRIDGE`. Fixed per vehicle or per tonne. |
| **`OUTWARD_HANDLING`** | GatePass Issued | Dispatched quantity, Unit (`BAGS`, `CRATES`, `KG`) | Chargeable | `OUTWARD_HANDLING` | Resolves `TariffChargeType.OUTWARD_HANDLING` on customer tariff. Unit must match. |
| **`WEIGHBRIDGE_OUTWARD`** | Outward Weighbridge Slip | `1.00`, `VEHICLE` (or Net Weight in `TONNE`) | Chargeable | `WEIGHBRIDGE` | Resolves `TariffChargeType.WEIGHBRIDGE`. Fixed per vehicle or per tonne. |
| **`HANDLING_REVERSAL`** | Dock Return / GatePass Cancel | Negative quantity (e.g. `-200.00`), Unit | **Reversing (Credit)** | `OUTWARD_HANDLING` | **Inherits parent rate.** Must use the exact unit rate and tariff item of the original `OUTWARD_HANDLING` event. |
| **`RESTOCKING_FEE`** | Return-to-Stock Condition Check | `1.00` (`OPERATION`) if `FIXED`, else Returned Qty | Chargeable | `RESTOCKING_FEE` | Resolves `TariffChargeType.RESTOCKING_FEE`. If not configured, no event or charge exists (BD-5). |
| **`STORAGE_CLOSING_BALANCE`** | Daily Snapshots | Batch closing qty, Days billed | Chargeable | `STORAGE` | Resolves `TariffChargeType.STORAGE` with pro-rata monthly or daily rate basis. |
| **`RESERVATION_HOLD`** | Contract Period Close | Shortfall qty, Contract unit | Chargeable | `RESERVATION_HOLD` | Resolves contract take-or-pay rate or default storage rate. |
| **`OTHER`** | Manual Adjustment | Adjustment qty, Specified unit | Chargeable / Credit | `OTHER` | Resolves explicit rate or manual amount specified by authorized manager. |

### Handling Reversal Rate Inheritance & Immutability

When evaluating `HANDLING_REVERSAL`:
1. The engine reads `event.parent_event_id` to locate the original `OUTWARD_HANDLING` event.
2. If the parent event was already billed in a prior finalized run, the engine loads the parent `BillingChargeLine` and extracts its `unit_rate`, `tax_category`, and `tax_rate`.
3. The reversal charge line is created with:
   - `quantity = event.quantity` (negative value, e.g. `-200.00`)
   - `unit_rate = parent_charge_line.unit_rate`
   - `subtotal = quantity \times unit_rate` (negative value, e.g. `-₹800.00`)
   - `tax_category = parent_charge_line.tax_category`
   - `tax_rate = parent_charge_line.tax_rate`
   - `tax_amount = round(subtotal \times (tax_rate / 100), 2)`
   - `total_amount = subtotal + tax_amount` (negative value)
4. **Historical Isolation:** The prior finalized run is **never modified**. The credit is applied to the current billing run, reducing the current period invoice or generating a net credit note.

---

## 6. Tariff Resolution Precedence & Unit Validation

### 6.1 Deterministic 5-Tier Precedence Hierarchy

For any customer $C$, warehouse $W$, commodity $M$, and calculation date $D$, rate items are resolved via strict waterfall:

```mermaid
flowchart TD
    Start["Request Rate (Customer, Warehouse, Commodity, ChargeType, Date D)"] --> T1{"1. Active CustomerTariffAssignment on Date D?"}
    T1 -- Yes --> Plan1["Select Assigned TariffPlan"]
    T1 -- No --> T2{"2. Active CustomerContract on Date D?"}
    T2 -- Yes --> Plan2["Select Contract TariffPlan"]
    T2 -- No --> T3{"3. Specific TariffPlan (Warehouse == W, Commodity == M)?"}
    T3 -- Yes --> Plan3["Select Warehouse/Commodity Plan"]
    T3 -- No --> T4{"4. Commodity TariffPlan (Warehouse IS NULL, Commodity == M)?"}
    T4 -- Yes --> Plan4["Select Commodity Plan"]
    T4 -- No --> T5{"5. Organization Default TariffPlan (is_default == True)?"}
    T5 -- Yes --> Plan5["Select Org Default Plan"]
    T5 -- No --> Error["RAISE 422: NO_ELIGIBLE_TARIFF_PLAN"]

    Plan1 --> RateMatch["Match TariffRateItem within Plan"]
    Plan2 --> RateMatch
    Plan3 --> RateMatch
    Plan4 --> RateMatch
    Plan5 --> RateMatch

    RateMatch --> CheckType{"charge_type matches?"}
    CheckType -- No --> RateError["RAISE 422: NO_COMPATIBLE_RATE_ITEM"]
    CheckType -- Yes --> CheckComm{"Commodity specific matches or generic NULL?"}
    CheckComm --> CheckDate{"effective_from <= D <= effective_to?"}
    CheckDate --> CheckUnit{"RateUnit compatible with event unit?"}
    CheckUnit -- Compatible --> Success["Resolved TariffRateItem"]
    CheckUnit -- Incompatible --> UnitError["RAISE 422: INCOMPATIBLE_RATE_UNIT"]
```

### 6.2 Unit Compatibility & Conversion Rules (BD-3 Enforcement)

| Event / Stock Unit | Compatible Tariff `RateUnit` | Conversion Logic |
| :--- | :--- | :--- |
| `CapacityUnit.BAGS` | `RateUnit.BAG` | Direct $1:1$ multiplication. |
| `CapacityUnit.CRATES`| `RateUnit.CRATE` | Direct $1:1$ multiplication. |
| `CapacityUnit.KG` | `RateUnit.KG` | Direct $1:1$ multiplication. |
| `CapacityUnit.QUINTAL`| `RateUnit.QUINTAL` | Direct $1:1$ multiplication. |
| `CapacityUnit.TONNE` | `RateUnit.TONNE` | Direct $1:1$ multiplication. |
| `CapacityUnit.KG` | `RateUnit.QUINTAL` | Standard metric conversion: $\text{Quantity} / 100.00$. |
| `CapacityUnit.KG` | `RateUnit.TONNE` | Standard metric conversion: $\text{Quantity} / 1000.00$. |
| `CapacityUnit.QUINTAL`| `RateUnit.KG` | Standard metric conversion: $\text{Quantity} \times 100.00$. |
| `CapacityUnit.TONNE` | `RateUnit.KG` | Standard metric conversion: $\text{Quantity} \times 1000.00$. |
| `CapacityUnit.BAGS` | `RateUnit.QUINTAL` / `KG` / `TONNE` | **REJECTED WITH 422** unless explicit `kg_per_bag` conversion factor is configured on contract or commodity. Never assume 50 kg/bag. |
| Any | `RateUnit.FIXED` | Explicit fixed per-operation fee ($\text{Quantity} = 1.00$, $\text{Unit} = \text{OPERATION}$). |

---

## 7. Billing Run State Machine & Lifecycle

The billing run lifecycle models the commercial approval flow from initial draft creation to permanent financial posting:

```mermaid
stateDiagram-v2
    [*] --> DRAFT: Create BillingRun(customer, period_start, period_end)
    
    DRAFT --> CALCULATING: Trigger calculate_billing_run() [Acquire Customer Lock]
    CALCULATING --> CALCULATED: Calculation Successful (Lines Generated, Events CALCULATED)
    CALCULATING --> DRAFT: Calculation Error / Rollback
    
    CALCULATED --> CALCULATING: Recalculate (Version increment, Re-evaluate Events)
    CALCULATED --> APPROVED: Manager Review & Approval
    CALCULATED --> VOIDED: Discard Run (Events revert to PENDING)
    
    APPROVED --> CALCULATING: Reject / Reopen (Requires Manager Override)
    APPROVED --> FINALIZED: Finalize Billing Run (Permanent Financial Lock)
    APPROVED --> VOIDED: Cancel Run (Events revert to PENDING)
    
    FINALIZED --> [*]: Post CustomerLedgerEntry (DEBIT/CREDIT), Events BILLED, IMMUTABLE
    VOIDED --> [*]: Events released to PENDING
```

### State Transition Invariants

1. **`DRAFT` / `CALCULATING`:**
   - Run is mutable. Charge lines can be generated, deleted, or replaced.
   - `calculation_version` starts at 1 and increments on every recalculation.
2. **`CALCULATED`:**
   - Charge lines exist in `ChargeLineStatus.CALCULATED`.
   - Associated billable events are in `BillableEventStatus.CALCULATED`.
   - Operator can inspect itemized breakdown, subtotals, and tax calculations.
3. **`APPROVED`:**
   - Formal sign-off by `OWNER` or `WAREHOUSE_MANAGER`.
   - Charge lines are locked against standard operator recalculation.
4. **`FINALIZED`:**
   - **Absolute Financial Immutability:** No `UPDATE` or `DELETE` permitted.
   - Charge lines transition to `ChargeLineStatus.BILLED`.
   - Billable events transition to `BillableEventStatus.BILLED`.
   - An immutable `CustomerLedgerEntry` is posted immediately within the finalization transaction:
     - If `total_amount > 0`: `entry_type = DEBIT`, `amount = total_amount`.
     - If `total_amount < 0`: `entry_type = CREDIT`, `amount = abs(total_amount)`.
     - `running_balance` updated atomically.
   - Sets `finalized_by_user_id` and `finalized_at = now()`.
5. **`VOIDED`:**
   - Only permitted from `DRAFT`, `CALCULATED`, or `APPROVED`.
   - Attempting to void a `FINALIZED` run raises `HTTP 409 CONFLICT`.
   - Associated billable events revert to `BillableEventStatus.PENDING`.

---

## 8. Database Architecture & Schema Verification

### 8.1 Existing Table Audit

Migration `011_billing_events_and_runs.py` and `012_billing_event_quantity_integrity.py` have created all necessary tables:

1. **`billable_events`**: Holds operational event journal with `idempotency_key` unique constraint and `chk_billable_events_quantity_sign` constraint.
2. **`daily_storage_snapshots`**: Holds batch-level daily midnight physical balances with `uq_daily_storage_snapshots_org_batch_date`.
3. **`billing_runs`**: Holds run header, period dates, versioning, status, and financial totals.
4. **`billing_charge_lines`**: Holds itemized charges with `rate_snapshot` JSON, `days_billed`, `unit_rate`, and `total_amount`.
5. **`customer_ledger_entries`**: Holds append-only debits/credits with `chk_ledger_amount_positive`.

### 8.2 Database Optimization Recommendation (Migration 013 - Optional / Staging)

While existing tables are fully functional, the audit identifies one missing foreign key index in Migration 011:
- `billing_charge_lines.billable_event_id`: Missing index in Migration 011 DDL (though present in Python model).
- **Recommendation:** Add index `ix_billing_charge_lines_billable_event_id` in Migration 013 to optimize event reconciliation and reversal lookups.

---

## 9. Transaction & Locking Strategy

To guarantee strict concurrency safety in multi-user and background processing environments:

```mermaid
sequenceDiagram
    autonumber
    actor Operator
    participant API as Billing API
    participant Service as Billing Calculation Service
    participant DB as PostgreSQL 16
    
    Operator->>API: POST /billing-runs/{id}/calculate
    API->>Service: calculate_billing_run(org_id, run_id, user_id)
    Service->>DB: BEGIN TRANSACTION (Read Committed / Serializable)
    Service->>DB: SELECT * FROM billing_runs WHERE id = :run_id FOR UPDATE
    Service->>DB: SELECT * FROM customers WHERE id = :cust_id FOR UPDATE
    Note over Service,DB: Root lock on Customer serializes all billing operations for this customer
    Service->>DB: Assert no overlapping active runs for customer
    Service->>DB: SELECT * FROM billable_events WHERE customer_id = :cust_id AND status = 'PENDING' FOR UPDATE
    Service->>DB: Materialize missing daily_storage_snapshots for period
    Service->>Service: Execute Storage, Handling & Tax Calculations
    Service->>DB: DELETE FROM billing_charge_lines WHERE billing_run_id = :run_id
    Service->>DB: INSERT INTO billing_charge_lines (...)
    Service->>DB: UPDATE billable_events SET status = 'CALCULATED' WHERE id IN (...)
    Service->>DB: UPDATE billing_runs SET status = 'CALCULATED', version = version + 1, totals...
    Service->>DB: COMMIT TRANSACTION
    Service-->>API: BillingRunRead (with Charge Lines)
    API-->>Operator: 200 OK
```

### Deterministic Lock Hierarchy

To prevent database deadlocks across operational transactions and billing runs:
1. `Organization` (Implicit tenant root)
2. `Customer` (Exclusive row lock via `SELECT ... FOR UPDATE`)
3. `BillingRun` (Exclusive row lock)
4. `BillableEvent` rows (Ordered by `id` ascending `FOR UPDATE`)
5. `InventoryBatch` / `BatchLocation` rows (Ordered by `id` ascending `FOR UPDATE`)

---

## 10. Financial Precision, Rounding & GST Tax Rules

### 10.1 Decimal Precision Invariants

- **Monetary Amounts:** Python `Decimal`, PostgreSQL `NUMERIC(12, 2)`.
- **Unit Rates:** Python `Decimal`, PostgreSQL `NUMERIC(12, 4)`. (Maintains precise daily rate fractions, e.g. ₹0.8065/day for ₹25/month).
- **Physical Quantities:** Python `Decimal`, PostgreSQL `NUMERIC(12, 2)`.
- **Tax Rates:** Python `Decimal`, PostgreSQL `NUMERIC(5, 2)`.
- **Rounding Mode:** `ROUND_HALF_UP` strictly applied at the line total level, never on intermediate unit rates.

### 10.2 Line Subtotal vs Accumulation Formula

To eliminate truncation compounding errors across a 31-day billing month:
$$\text{Line Subtotal} = \text{quantize}\left(\sum_{d=1}^{D} (\text{Closing Quantity}_d \times \text{Unit Rate}), \text{Decimal}('0.01'), \text{ROUND\_HALF\_UP}\right)$$
$$\text{Line Tax Amount} = \text{quantize}\left(\text{Line Subtotal} \times \frac{\text{Tax Rate}}{100}, \text{Decimal}('0.01'), \text{ROUND\_HALF\_UP}\right)$$
$$\text{Line Total Amount} = \text{Line Subtotal} + \text{Line Tax Amount}$$
$$\text{Run Subtotal} = \sum \text{Line Subtotal}, \quad \text{Run Tax Total} = \sum \text{Line Tax Amount}, \quad \text{Run Total} = \sum \text{Line Total Amount}$$

### 10.3 Statutory GST Handling

- **Raw Agricultural Produce:** Storage, inward/outward handling, loading/unloading, and weighbridge charges for raw fruits and vegetables are categorized as **`TaxCategory.EXEMPT`** or **`TaxCategory.NIL_RATED`** (Heading 9986 / Notification No. 12/2017-CT(R), Entry 54(e)). Tax rate = `0.00%`.
- **Processed Commodities & Space Lease:** Storage of processed goods, commercial frozen items, or chamber space leasing is **`TaxCategory.TAXABLE`** at `18.00%` GST (CGST 9% + SGST 9% or IGST 18%).
- **Restocking Fees:** Administrative labor charges are categorized according to tariff plan configuration (typically `TAXABLE` at 18%).
- **Strict Rule:** The calculation engine never guesses tax status. It extracts `tax_category` and `tax_rate` directly from `TariffRateItem`. If `tax_category == TaxCategory.PENDING_CLASSIFICATION`, the engine flags the charge line requiring operator verification before finalization.

---

## 11. API Design for Phase 4C.3

Phase 4C.3 will expose the commercial calculation endpoints under `/api/v1/billing`:

```
POST   /api/v1/billing/runs                  Create draft billing run for customer & period
GET    /api/v1/billing/runs                  List billing runs with filtering (customer, status, dates)
GET    /api/v1/billing/runs/{id}             Get billing run detail including itemized charge lines
POST   /api/v1/billing/runs/{id}/calculate   Execute calculation engine (generates charge lines)
POST   /api/v1/billing/runs/{id}/approve     Approve calculated billing run (Manager review)
POST   /api/v1/billing/runs/{id}/finalize    Finalize run (posts ledger entry, marks events BILLED)
POST   /api/v1/billing/runs/{id}/void        Void draft/calculated/approved run (releases events)
GET    /api/v1/billing/snapshots             Query daily storage snapshots by batch and date
POST   /api/v1/billing/snapshots/generate    Ad-hoc snapshot generation / reconciliation worker
GET    /api/v1/billing/ledger                Query customer commercial ledger entries and balance
```

---

## 12. Prioritized Findings Matrix

| Finding ID | Severity | Description | Architecture / Implementation Resolution |
| :--- | :--- | :--- | :--- |
| **C-1** | **CRITICAL** | **Overlapping Billing Runs Duplicate Storage Charges:** If two runs overlap in dates for the same customer, storage snapshots could be billed twice. | Serialize on `Customer` row lock; enforce strict non-overlapping date check in `create_billing_run`. |
| **C-2** | **CRITICAL** | **Concurrent Billing Run Event Contention:** Concurrent runs could query identical `PENDING` events before either commits. | Acquire row-level locks on `BillableEvent` rows (`FOR UPDATE`) and immediately transition status to `CALCULATED`. |
| **H-1** | **HIGH** | **Reversal Rate Drift on Expired Tariffs:** Reversals evaluated after a tariff plan change could credit a different rate than originally debited. | `HANDLING_REVERSAL` must inherit `unit_rate`, `tax_category`, and `tax_rate` directly from the parent event's charge line. |
| **H-2** | **HIGH** | **Incompatible Rate Unit Conversion Risk:** Converting bags to quintals without explicit bag weight causes commercial misbilling. | Enforce explicit `kg_per_bag` conversion rule; fail fast with HTTP 422 if units cannot be converted deterministically. |
| **H-3** | **HIGH** | **Finalized Billing Run Immutability Bypass:** Modifying a finalized run corrupts customer financial statements and ledgers. | Hard state machine guard: Any update/delete/recalculation on `status == FINALIZED` raises HTTP 409. |
| **M-1** | **MEDIUM** | **Seasonal Storage Double-Billing:** Assessing both seasonal lump-sum and daily pro-rata charges on the same batch. | When `rate_basis == SEASONAL`, assess lump sum once on receipt; evaluate subsequent daily snapshots at ₹0.00. |
| **M-2** | **MEDIUM** | **Snapshot Table Bloat from Depleted Batches:** Generating daily snapshot rows indefinitely for depleted batches. | Snapshot generator must only generate records for active batches (`current_quantity > 0`) or the single depletion day. |
| **M-3** | **MEDIUM** | **Net Negative Billing Run Ledger Posting:** If reversals exceed charges, run total is negative. | Support negative run totals; post `CustomerLedgerEntry` with `entry_type = CREDIT` and `amount = abs(total)`. |
| **L-1** | **LOW** | **Missing FK Index on `charge_lines.billable_event_id`:** Slower reconciliation lookups. | Add index in Migration 013 or query via `billing_run_id`. |

---

## 13. Open Business & CA Decisions

The following commercial decisions have been established or require formal Chartered Accountant (CA) confirmation prior to tax invoicing:

1. **Storage Cutoff Rule (Ratified BD-1):** Arrival day is billable; departure day is free.
2. **Grace Period Rule (Ratified BD-2):** Grace days deduct from total eligible storage duration (`billable_days = total - grace`), anchored to `batch.received_date`.
3. **Weight Conversion Rule (Ratified BD-3):** Explicit conversion factors required. Never assume 50 kg/bag.
4. **Seasonal Lump-Sum Rule (Ratified BD-4):** Seasonal billing only applies when explicitly contracted.
5. **Dock Return Handling Reversals (Ratified BD-5):** Outward handling is reversed; restocking fee applies only when configured.
6. **Open CA Decision 1 (Tax Treatment of Restocking Fees):** Whether labor-based restocking fees for exempt agricultural produce share the exemption under Heading 9986 or attract 18% GST as an administrative penalty. *Current architecture supports both via tariff configuration.*
7. **Open CA Decision 2 (Take-or-Pay Tax Classification):** Whether space reservation shortfall charges are treated as exempt agricultural warehousing or taxable commercial space leasing (18% GST). *Current architecture supports both via rate item tax category.*

---

## 14. Detailed Test Matrix for Phase 4C.3

A comprehensive automated test suite (`backend/tests/test_billing_calculation.py`) must validate the calculation engine:

| Test Case Category | Test Scenario Description | Expected Outcome |
| :--- | :--- | :--- |
| **Storage Calculation** | Batch stored for full month (1,000 bags, 31 days @ ₹1.00/day) | Exactly 1 charge line, quantity=1,000, days=31, subtotal=₹31,000.00. |
| | Arrival day billable, departure day free (May 10 In, May 20 Out) | Exactly 10 days billed (May 10–19), May 20 is ₹0.00. |
| | Same-day cross-docking (May 10 In, May 10 Out) | 0 storage days billed; inward and outward handling charges billed. |
| | Contractual minimum storage days (Arrive May 10, Out May 13, min=15) | 3 physical days billed + 12 shortfall days billed = 15 total days. |
| | Grace period deduction (10 days stored, 3 grace days) | Exactly 7 billable days. Grace days evaluated at ₹0.00. |
| | Mid-month partial dispatch (1,000 bags for 15 days, 600 for 16 days) | Two lines: 1,000x15=₹15,000; 600x16=₹9,600. Total=₹24,600. |
| | Slot transfer mid-storage (200 bags moved Slot A -> Slot B) | Total batch storage unaffected; grace period not reset; no extra fees. |
| **Tariff Precedence** | Customer with specific assignment vs default plan | Assignment plan rate selected over default organization rate. |
| | Customer with active contract vs assignment | Assignment takes precedence, fallback to contract, fallback to default. |
| | Expired tariff plan during billing period | Calculation fails fast with HTTP 422 `EXPIRED_TARIFF_PLAN`. |
| | Incompatible rate units (Bags vs Quintals without conversion) | Calculation fails fast with HTTP 422 `INCOMPATIBLE_RATE_UNIT`. |
| **Event Valuation** | Inward handling, outward handling, and weighbridge charges | Charge lines generated with exact event quantities and unit rates. |
| | Handling reversal matching original event rate | Reversal charge line has negative quantity & subtotal; inherits parent rate. |
| | Fixed restocking fee valuation | Charge line has quantity=1.00, unit=OPERATION, subtotal=fixed rate. |
| **Take-or-Pay Commitments**| Customer stores 1,400 bags against 2,000 bag contract commitment | Shortfall line generated for 600 bags @ contract storage rate. |
| **Billing Run Lifecycle** | Create draft -> Calculate -> Approve -> Finalize | State transitions validated; totals aggregated; events marked BILLED. |
| | Finalized run immutability | Attempt to update, recalculate, or delete finalized run rejected with 409. |
| | Overlapping run rejection | Attempt to create run overlapping existing active run rejected with 409. |
| | Voiding calculated run | Associated billable events cleanly revert from CALCULATED to PENDING. |
| **Ledger Integration** | Finalize positive billing run (Total = ₹35,000.00) | `CustomerLedgerEntry` created with DEBIT, amount=₹35,000, balance updated. |
| | Finalize net negative billing run (Total = -₹2,000.00) | `CustomerLedgerEntry` created with CREDIT, amount=₹2,000, balance reduced. |
| **PostgreSQL Concurrency** | Concurrent calculation triggers on same customer | Serialized via Customer row lock; zero race conditions or duplicate lines. |

---

## 15. Exact Recommended Implementation Sequence

To implement Phase 4C.3 cleanly and safely, execute the following staged sequence:

1. **Phase 4C.3.1 — Daily Storage Snapshot Service:**
   - Implement `DailyStorageSnapshotService` to compute point-in-time midnight closing balances from `InventoryBatch` and `StockMovement`.
   - Implement backfill / generation worker for date intervals.
2. **Phase 4C.3.2 — Tariff Resolution Service:**
   - Implement 5-tier waterfall rate resolution engine with unit compatibility verification, contract term extraction, and ambiguity rejection.
3. **Phase 4C.3.3 — Billing Calculation Engine Core:**
   - Implement storage valuation (daily pro-rata, grace periods, minimum days, take-or-pay).
   - Implement handling event valuation (rate inheritance for reversals, fixed fees).
   - Implement financial precision accumulation and statutory GST tax snapshotting.
4. **Phase 4C.3.4 — Billing Run Lifecycle & Ledger Posting:**
   - Implement state machine (`DRAFT`, `CALCULATING`, `CALCULATED`, `APPROVED`, `FINALIZED`, `VOIDED`).
   - Implement append-only `CustomerLedgerEntry` posting on finalization.
   - Implement customer row-level locking and period overlap prevention.
5. **Phase 4C.3.5 — API Endpoints & Router Registration:**
   - Implement `/api/v1/billing/runs`, `/billing/snapshots`, and `/billing/ledger` endpoints with role-based access control.
6. **Phase 4C.3.6 — Comprehensive Automated Regression Suite:**
   - Implement `backend/tests/test_billing_calculation.py` covering all 22 test matrix scenarios.
7. **Phase 4C.3.7 — Independent Read-Only Audit & Git Checkpoint:**
   - Conduct Phase 4C.3.8 audit and create Git checkpoint.

