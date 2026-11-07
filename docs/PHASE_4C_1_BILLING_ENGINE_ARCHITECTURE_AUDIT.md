# Phase 4C.1 — Billing Calculation Engine & Financial Integrity Architecture Audit

**ColdChain360 — Multi-Tenant Cold Storage Management SaaS Platform**
**Audit Phase:** Phase 4C.1 — Billing Engine Architecture & Financial Data Integrity
**Auditor:** Senior SaaS Billing Architect, PostgreSQL Specialist & Financial Data Integrity Auditor
**Date:** November 7, 2026
**Git Checkpoint Reference:** Commit `3a9b6bc5575b284d309eda484be6fcb40c5e09b1` (`feat(billing): add commercial tariffs and contract foundations`)
**Audit Mode:** STRICTLY READ-ONLY Architecture Audit

---

## 1. Executive Summary & Verdict

### Final Verdict: **`APPROVED FOR IMPLEMENTATION`**

ColdChain360 has completed its operational inventory foundation (Phases 1–3) and statutory commercial tariff/contract records (Phase 4B, commit `3a9b6bc`).

Billing calculation in agricultural cold storage is fundamentally distinct from standard subscription or retail SaaS billing:
1. **Perishable physical inventory fluctuates continuously:** Batches arrive in partial consignments, are subdivided across multiple physical chambers/slots, experience moisture shrinkage, are partially dispatched over months, and may undergo pre-departure dock returns.
2. **Multi-dimensional rate structures:** Charges depend on commodity classification, rate basis (daily, monthly calendar, seasonal lump-sum), packaging units (bags, crates, quintals, metric tons), labor handling (hamali/coolie), weighbridge slips, free storage grace periods, and contractual take-or-pay minimum commitments.
3. **Statutory sensitivity:** Indian GST regulations mandate that cold storage and handling of raw agricultural produce is **Exempt / Nil-Rated** (Notification No. 12/2017-CT(R), Entry 54(e), Heading 9986 / SAC 9967), whereas processed foods, commercial goods, and space leases are **Taxable at 18%**. Overbilling, duplicate charges, or inaccurate tax classification expose the warehouse operator and customers to financial disputes and statutory penalties.

### Core Audit Conclusions
1. **Physical Operational Models are Authoritative:** Existing operational entities (`GoodsReceipt`, `InventoryBatch`, `BatchLocation`, `StockMovement`, `OutwardDispatch`, `OutwardDispatchReturn`, `GatePass`) provide an immutable physical paper trail. Billing must strictly consume these operational records as inputs without altering physical inventory workflows.
2. **Bookings Are Not Physical Stock:** A booking (`Booking`) is merely an advance capacity reservation. A booking must **never** generate physical storage charges. Only physical truck arrivals confirmed via an **Approved Goods Receipt** generate inventory and billable storage.
3. **Decoupled Billable-Event Architecture:** The billing engine must use an asynchronous or decoupled event ingestion layer that transforms operational events into immutable `BillableEvent` records with deterministic idempotency keys.
4. **Historical Pricing Preservation:** Once a billing run is calculated and finalized, rate changes or customer assignment modifications must never retroactively alter historical charges. Charge lines must store an immutable snapshot of applicable tariff rates.
5. **No Floating Point Numbers:** All monetary amounts, line calculations, and tax totals must strictly utilize PostgreSQL `NUMERIC(12, 2)`, with unit rates defined at `NUMERIC(12, 4)` to prevent daily pro-rata compounding truncation errors.

---

## 2. Git Checkpoint Verification & Discrepancy Resolution

### 2.1 Git Status & Commit Verification
- **Current Branch:** `master`
- **Current HEAD Commit:** `3a9b6bc5575b284d309eda484be6fcb40c5e09b1`
- **Commit Message:** `feat(billing): add commercial tariffs and contract foundations`
- **Working Tree:** Clean. Only `frontend/tsconfig.tsbuildinfo` remains unstaged (generated TypeScript build cache, explicitly excluded per instructions).
- **Remote Push:** None. Commit remains strictly local.

### 2.2 Resolution of the 23 vs 24 Paths Reporting Clarification
In the Phase 4B Checkpoint Summary, Section 2 listed files committed under thematic subsection headers:
- Backend Migration & Infrastructure: 1 file
- Backend Models & Enums: 6 files
- Backend Schemas & Services: *Header stated 4 files, but listed exactly 3 items*
- Backend API Endpoints: 6 files
- Test Suite: 1 file
- Architecture & Audit Reports: *Header stated 5 files, but listed exactly 6 items*

Sum of bulleted files: $1 + 6 + 3 + 6 + 1 + 6 = 23\text{ files}$.
Sum of subsection header numbers: $1 + 6 + 4 + 6 + 1 + 5 = 23\text{ files}$.
*(If someone naively added $1 + 6 + 4 + 6 + 1 + 6$, they would arrive at $24$, but the subsection labels contained offsetting typographical errors).*

Verification via `git show --stat --oneline HEAD` confirms:
```text
3a9b6bc feat(billing): add commercial tariffs and contract foundations
 23 files changed, 6664 insertions(+), 4 deletions(-)
```
**Conclusion:** Exactly **23 files** were staged and committed. There are no missing, untracked, or orphaned files.

---

## 3. Existing Code & Model Inventory

The billing engine interacts directly with the following existing models across the repository:

| Model | Source File | Existing Fields Consumed by Billing | Key Constraints & Invariants |
| :--- | :--- | :--- | :--- |
| **`Organization`** | `organization.py` | `id`, `legal_name`, `trade_name`, `gstin`, `pan`, `state_code`, `billing_address`, `bank_account_number` | Verified GSTIN/PAN formatting; multi-tenant root |
| **`Customer`** | `customer.py` | `id`, `code`, `name`, `customer_type`, `gstin`, `pan`, `state_code`, `credit_period_days`, `status` | Composite unique `(organization_id, id)` |
| **`GoodsReceipt`** | `goods_receipt.py` | `id`, `grn_number`, `customer_id`, `warehouse_id`, `status` (`APPROVED`), `received_at`, `approved_at`, `weighbridge_slip_number`, `gross_weight`, `tare_weight`, `net_weight`, `weight_unit` | Inward handling billable trigger; net weight check |
| **`GoodsReceiptLine`**| `goods_receipt.py` | `commodity`, `variety`, `grade`, `quantity`, `unit`, `storage_slot_id` | Itemized inward quantities |
| **`InventoryBatch`** | `inventory.py` | `id`, `batch_number`, `customer_id`, `commodity`, `original_quantity`, `current_quantity`, `unit`, `received_date`, `status` (`ACTIVE`, `DEPLETED`) | Core entity for daily storage balance tracking |
| **`StockMovement`** | `inventory.py` | `batch_id`, `movement_type` (`INWARD`, `OUTWARD`, `TRANSFER`, `ADJUSTMENT`), `quantity`, `unit`, `created_at`, `reference_type`, `reference_id` | Immutable physical audit trail for closing balance reconstruction |
| **`OutwardDispatch`** | `outward.py` | `id`, `dispatch_number`, `customer_id`, `warehouse_id`, `status` (`DISPATCHED`), `dispatched_at`, `weighbridge_slip_number`, `gross_weight`, `tare_weight`, `net_weight` | Outward handling billable trigger |
| **`OutwardDispatchItem`**| `outward.py` | `batch_id`, `allocated_quantity`, `picked_quantity`, `dispatched_quantity`, `returned_quantity`, `unit` | Itemized dispatch quantities and cutoff dates |
| **`OutwardDispatchReturn`**| `outward.py` | `return_number`, `original_batch_id`, `returned_quantity`, `unit`, `condition`, `reason`, `created_at` | Restocking charges and handling reversals |
| **`GatePass`** | `outward.py` | `gate_pass_number`, `status` (`DEPARTED`), `departed_at`, `total_quantity`, `unit` | Physical gate security departure timestamp |
| **`TariffPlan`** | `commercial.py` | `id`, `code`, `commodity`, `warehouse_id`, `is_default`, `is_active`, `effective_from`, `effective_to` | Price list container |
| **`TariffRateItem`** | `commercial.py` | `charge_type`, `rate_amount`, `rate_unit`, `rate_basis`, `min_charge_amount`, `min_billable_units`, `free_grace_units`, `sac_code`, `tax_category`, `tax_rate`, `effective_from`, `effective_to`, `is_active` | Immutable unit rate definition |
| **`CustomerContract`** | `commercial.py` | `contract_number`, `tariff_plan_id`, `start_date`, `end_date`, `billing_frequency`, `pro_rata_basis`, `credit_period_days`, `min_storage_days`, `free_grace_days`, `take_or_pay_minimum_quantity`, `take_or_pay_unit`, `status` (`ACTIVE`) | Commercial terms and customer commitments |
| **`CustomerTariffAssignment`**| `commercial.py` | `customer_id`, `tariff_plan_id`, `contract_id`, `warehouse_id`, `commodity`, `effective_from`, `effective_to`, `is_active` | Effective-dated rate assignment |

---

## 4. The Billable-Event Model

Operational events must be transformed into immutable, standardized `BillableEvent` records before they can be billed.

```mermaid
flowchart LR
    subgraph OperationalEvents["Authoritative Operational Events"]
        E1["Approved GRN (Dock Arrival)"]
        E2["Midnight Batch Balance (Storage)"]
        E3["Outward Dispatch (Gate Exit)"]
        E4["Dock Return-to-Stock (Pre-Departure)"]
    end

    subgraph Ingestion["Event Ingestion Engine"]
        T["Deterministic Idempotency Key Engine"]
    end

    subgraph CommercialEvents["Immutable Billable Events"]
        B1["INWARD_HANDLING & WEIGHBRIDGE"]
        B2["STORAGE (Daily / Monthly / Seasonal)"]
        B3["OUTWARD_HANDLING & WEIGHBRIDGE"]
        B4["RESTOCKING_FEE & HANDLING_REVERSAL"]
    end

    E1 --> T
    E2 --> T
    E3 --> T
    E4 --> T
    T --> B1
    T --> B2
    T --> B3
    T --> B4
```

### 4.1 Billable Event Specifications

#### 1. Inward Handling & Weighbridge
- **Source Entity:** `GoodsReceipt` + `GoodsReceiptLine`.
- **Authoritative Source Fields:** `grn_number`, `customer_id`, `warehouse_id`, `net_weight`, `weighbridge_slip_number`, `lines.commodity`, `lines.quantity`, `lines.unit`, `received_at`, `approved_at`.
- **Trigger Condition:** `GoodsReceipt.status == GoodsReceiptStatus.APPROVED`.
- **Applicable Billing Date:** `received_at.date()`. *(Physical dock arrival date is when labor and weighbridge services were performed).*
- **Quantity & Unit:**
  - `INWARD_HANDLING`: Line quantity (`lines.quantity`, `lines.unit`) or total Net Weight (`net_weight`, `KG`).
  - `WEIGHBRIDGE`: Quantity = `1.00`, Unit = `VEHICLE` (if `weighbridge_slip_number` is present).
- **Idempotency Key:**
  - Inward Handling: `SHA256("INWARD_HANDLING:{org_id}:{grn_id}:{line_id}")`
  - Inward Weighbridge: `SHA256("WEIGHBRIDGE_INWARD:{org_id}:{grn_id}")`
- **Duplicate Prevention:** Unique database index on `(organization_id, idempotency_key)`.
- **Cancellation / Reversal:** Approved GRNs cannot be deleted. If a goods receipt is voided via audit override, a compensating `REVERSAL` event is generated referencing the original event ID.

#### 2. Physical Storage Over Time
- **Source Entity:** Daily closing balance of `InventoryBatch` (derived from `StockMovement` ledger or daily snapshots).
- **Authoritative Source Fields:** `batch.id`, `batch.batch_number`, `batch.customer_id`, `batch.commodity`, `batch.unit`, `closing_quantity`, `snapshot_date`.
- **Trigger Condition:** Batch closing balance $> 0$ on date $T$.
- **Applicable Billing Date:** Date $T$ ($YYYY-MM-DD$).
- **Quantity & Unit:** Closing physical balance on date $T$ in batch unit (`BAGS`, `CRATES`, `KG`).
- **Idempotency Key:** `SHA256("STORAGE:{org_id}:{batch_id}:{snapshot_date}")`.
- **Duplicate Prevention:** Unique constraint on `(organization_id, batch_id, snapshot_date)`.
- **Movements Between Slots:** Moving 500 bags from Slot A to Slot B generates a `StockMovementType.TRANSFER` record. The total batch quantity remains 500 bags. Storage is evaluated at the **Batch level**, preventing double billing.

#### 3. Outward Handling & Weighbridge
- **Source Entity:** `OutwardDispatch` + `OutwardDispatchItem`.
- **Authoritative Source Fields:** `dispatch_number`, `customer_id`, `warehouse_id`, `net_weight`, `weighbridge_slip_number`, `items.batch_id`, `items.dispatched_quantity`, `items.unit`, `dispatched_at`.
- **Trigger Condition:** `OutwardDispatch.status == DispatchStatus.DISPATCHED`.
- **Applicable Billing Date:** `dispatched_at.date()`.
- **Quantity & Unit:**
  - `OUTWARD_HANDLING`: Sum of item `dispatched_quantity` in `CapacityUnit` (or net weight).
  - `WEIGHBRIDGE`: Quantity = `1.00`, Unit = `VEHICLE` (if slip number is present).
- **Idempotency Key:**
  - Outward Handling: `SHA256("OUTWARD_HANDLING:{org_id}:{dispatch_id}:{item_id}")`
  - Outward Weighbridge: `SHA256("WEIGHBRIDGE_OUTWARD:{org_id}:{dispatch_id}")`
- **Security Check:** If a `GatePass` is cancelled prior to perimeter exit (`GatePassStatus.CANCELLED`), a compensating event voids outward handling.

#### 4. Pre-Departure Returns to Stock
- **Source Entity:** `OutwardDispatchReturn`.
- **Authoritative Source Fields:** `return_number`, `dispatch_id`, `dispatch_item_id`, `original_batch_id`, `receiving_batch_id`, `destination_slot_id`, `returned_quantity`, `unit`, `condition`, `created_at`.
- **Trigger Condition:** Creation of `OutwardDispatchReturn` record.
- **Applicable Billing Date:** `created_at.date()`.
- **Billing Treatment:**
  - **Handling Reversal:** Credits back outward handling for the returned quantity: Quantity = `-1 * returned_quantity`.
  - **Restocking Fee:** If labor was incurred to return produce to a chamber slot, assesses `RESTOCKING_FEE` per returned unit (if configured in tariff).
  - **Storage Resumption:** The returned quantity is restored to inventory via `receiving_batch_id`, resuming daily storage tracking from date $T$.
- **Idempotency Key:** `SHA256("RETURN:{org_id}:{return_id}")`.

#### 5. Take-or-Pay Minimums & Unused Capacity Holds
- **Source Entity:** `CustomerContract`.
- **Authoritative Source Fields:** `customer_id`, `take_or_pay_minimum_quantity`, `take_or_pay_unit`, `start_date`, `end_date`, `billing_frequency`.
- **Trigger Condition:** At the end of the billing cycle (e.g. monthly close), the customer's average or peak stored quantity is lower than `take_or_pay_minimum_quantity`.
- **Applicable Billing Date:** Last day of the billing period (`period_end`).
- **Quantity:** $\text{Shortfall Quantity} = \text{take\_or\_pay\_minimum\_quantity} - \text{Actual Stored Quantity}$.
- **Idempotency Key:** `SHA256("TAKE_OR_PAY:{org_id}:{contract_id}:{period_start}:{period_end}")`.

---

## 5. Storage Billing Calculation Rules & Edge Cases

### 5.1 Storage Day Cutoff Conventions

In cold storage warehousing, the exact boundaries of the arrival and departure days must be mathematically defined:

```mermaid
gantt
    title Storage Day Calculation Timeline
    dateFormat YYYY-MM-DD
    section Physical Presence
    Inward Arrival (May 10)       :active, 2026-05-10, 1d
    Storage Duration (May 11-19)  :crit, 2026-05-11, 2026-05-20
    Outward Departure (May 20)    :active, 2026-05-20, 1d
```

#### Convention Standards:
- **Standard Industry Rule (Day-In Billable, Day-Out Free):**
  - **Rule:** The arrival day is billed. The departure day is not billed.
  - **Mathematical Definition:** If received on May 10 and dispatched on May 20:
    $$\text{Billable Days} = \text{Date}(\text{May 20}) - \text{Date}(\text{May 10}) = 10\text{ days (May 10 through May 19)}.$$
- **Same-Day In-and-Out (Cross-Docking):**
  - Arrives May 10 at 08:00, departs May 10 at 16:00.
  - Under Day-In Billable / Day-Out Free, $\text{May 10} - \text{May 10} = 0\text{ storage days}$. Inward and Outward handling fees still apply.
- **Contractual Minimum Storage Days (`min_storage_days`):**
  - If a contract defines `min_storage_days = 15`:
  - If produce departs after 4 days: $\text{Billed Days} = \max(4, 15) = 15\text{ days}$.

### 5.2 Free Grace Days & Grace Units

When `CustomerContract.free_grace_days` or `TariffRateItem.free_grace_units` are configured:

1. **Free Grace Days (`free_grace_days`):**
   - *Example:* `free_grace_days = 3` for cross-docking operations.
   - **Case A: Stored for 2 days:** $2 \le 3 \implies \text{Storage Charge} = \text{₹0.00}$.
   - **Case B: Stored for 10 days:**
     - *Policy 1 (Deduct Grace Period):* Customer is billed for $10 - 3 = 7\text{ days}$.
     - *Policy 2 (Threshold Only / Grace Voided):* Once the threshold is exceeded, grace is forfeited; customer is billed for all $10\text{ days}$.
     - > **BUSINESS DECISION REQUIRED (BD-1):** Confirm default grace day policy (Deduct vs Threshold). Recommended: Deduct grace days (`billable_days = total_days - grace_days`).

2. **Rate-Level Free Grace Units (`free_grace_units`):**
   - *Example:* First 20 bags stored are exempt from storage fees (e.g. sample bags).
   - If batch has 100 bags: $\text{Billable Quantity} = 100 - 20 = 80\text{ bags}$.

### 5.3 Pro-Rata Monthly Rate Formulas

When a monthly rate is defined ($R_{\text{month}}$) and stock resides for a fraction of a month ($D$ days):

1. **Actual Calendar Days (`ProRataBasis.ACTUAL_DAYS`):**
   $$r_{\text{daily}} = \frac{R_{\text{month}}}{\text{Days in Month } M} \quad (\text{where } \text{Days in Month} \in \{28, 29, 30, 31\})$$
   $$\text{Charge} = \sum_{d=1}^{D} (\text{Closing Quantity on Day } d) \times r_{\text{daily}}$$

2. **Fixed 30-Day Commercial Month (`ProRataBasis.FIXED_30`):**
   $$r_{\text{daily}} = \frac{R_{\text{month}}}{30}$$
   $$\text{Charge} = \sum_{d=1}^{D} (\text{Closing Quantity on Day } d) \times r_{\text{daily}}$$

### 5.4 Comprehensive Calculation Examples

#### Scenario 1: Partial Inward, Multiple Slots, and Mid-Month Partial Dispatch
- **Customer:** AgriFresh Traders (Monthly Billing, `ACTUAL_DAYS`, Rate: ₹31.00 / bag / month = ₹1.00 / bag / day in March).
- **March 1:** Batch B-101 received: 1,000 bags (Slot 1: 600 bags, Slot 2: 400 bags).
  - Inward Handling: $1,000\text{ bags} \times \text{₹4.00} = \text{₹4,000.00}$.
- **March 10:** 200 bags moved from Slot 1 to Slot 3 (Transfer movement).
  - Batch total remains 1,000 bags. Storage impact = ₹0.00.
- **March 16:** 400 bags dispatched (Gate Pass departed).
  - Outward Handling: $400\text{ bags} \times \text{₹4.00} = \text{₹1,600.00}$.
  - Closing balance on March 16 drops to 600 bags.
- **Storage Calculation (March 1 to March 31 = 31 days):**
  - March 1 to March 15 (15 days): $1,000\text{ bags} \times \text{₹1.00} \times 15 = \text{₹15,000.00}$.
  - March 16 to March 31 (16 days): $600\text{ bags} \times \text{₹1.00} \times 16 = \text{₹9,600.00}$.
  - Total Storage = $\text{₹24,600.00}$. Total March Charges = $\text{₹4,000} + \text{₹1,600} + \text{₹24,600} = \text{₹30,200.00}$.

#### Scenario 2: Partial Dispatch with Pre-Departure Dock Return
- **April 10:** 500 bags dispatched (Outward Handling billed at ₹4.00/bag = ₹2,000.00).
- **April 10 (2 hours later, pre-departure):** Transporter truck defective. 200 bags returned to warehouse dock and re-stowed in Slot 4. `OutwardDispatchReturn` logged for 200 bags.
- **Adjustments:**
  - Net Dispatched Quantity for April 10 = $500 - 200 = 300\text{ bags}$.
  - Handling Reversal generated: $-200\text{ bags} \times \text{₹4.00} = -\text{₹800.00}$.
  - Restocking Fee (if configured at ₹2.00/bag): $+200\text{ bags} \times \text{₹2.00} = +\text{₹400.00}$.
  - April 10 Closing Balance includes the 200 returned bags, preventing storage loss.

#### Scenario 3: Take-or-Pay Contract with Shortfall
- **Customer:** ColdEx Logistics. Contract terms: `take_or_pay_minimum_quantity = 2,000 BAGS`.
- **Monthly Storage Rate:** ₹30.00 / bag / month.
- **May Actual Storage:** Average closing balance was 1,400 bags.
  - Physical Storage Billed: $1,400\text{ bags} \times \text{₹30.00} = \text{₹42,000.00}$.
  - Shortfall Calculated: $2,000 - 1,400 = 600\text{ bags}$.
  - Unused Capacity Hold Billed: $600\text{ bags} \times \text{₹30.00} = \text{₹18,000.00}$.
  - Total Billed = $\text{₹60,000.00}$ (Honoring the 2,000 bag contract commitment).

---

## 6. Tariff Selection & Historical Pricing Architecture

### 6.1 Tariff Resolution Precedence

When the billing engine evaluates a billable event (e.g., storage for batch $B$ of commodity $C$ at warehouse $W$ on date $T$), the engine applies strict 5-tier deterministic precedence:

```mermaid
flowchart TD
    Start["Billable Event (Customer, Warehouse, Commodity, Date T)"] --> S1{"1. Active CustomerTariffAssignment matching (Cust, Warehouse, Commodity) on Date T?"}
    S1 -- Yes --> R1["Select Assigned TariffPlan"]
    S1 -- No --> S2{"2. Active CustomerContract for Customer on Date T?"}
    S2 -- Yes --> R2["Select Contract TariffPlan"]
    S2 -- No --> S3{"3. Specific TariffPlan matching (Warehouse, Commodity) on Date T?"}
    S3 -- Yes --> R3["Select Warehouse/Commodity Plan"]
    S3 -- No --> S4{"4. Commodity-level TariffPlan (Warehouse is NULL) on Date T?"}
    S4 -- Yes --> R4["Select Commodity Plan"]
    S4 -- No --> S5{"5. Default Organization TariffPlan (is_default=True) on Date T?"}
    S5 -- Yes --> R5["Select Organization Default Plan"]
    S5 -- No --> Fail["RAISE 422: NO_ELIGIBLE_TARIFF_FOUND"]
```

### 6.2 Rate Item Matching & Unit Conversion

Within the selected `TariffPlan`, rate items are matched by:
1. `charge_type` (e.g. `STORAGE`, `INWARD_HANDLING`).
2. `commodity` (exact match or NULL plan default).
3. `effective_from <= Date T <= (effective_to or max_date)`.
4. `is_active == True`.

#### Rate Unit Compatibility & Conversion Table:
| Operational Unit (`CapacityUnit`) | Tariff `RateUnit` | Conversion Strategy |
| :--- | :--- | :--- |
| `BAGS` | `BAG` | $1:1$ direct multiplication |
| `CRATES` | `CRATE` | $1:1$ direct multiplication |
| `KG` | `KG` | $1:1$ direct multiplication |
| `KG` | `QUINTAL` | Quantity in Quintals = $\text{Quantity in KG} / 100.0$ |
| `KG` | `TONNE` | Quantity in Metric Tons = $\text{Quantity in KG} / 1000.0$ |
| `BAGS` | `KG` / `QUINTAL` | **Requires Standard Bag Weight:** Agricultural bags vary (e.g., 50 kg potato bag vs 25 kg seed bag). If not configured on commodity, raises `UNIT_CONVERSION_ERROR`. |
| `VEHICLE` | `VEHICLE` | $1:1$ flat weighbridge charge |

### 6.3 Investigation of Phase 4B Contract End-Date Extension Limitation

In Phase 4B.2.1 audit, Limitation 2 documented that `update_customer_contract` validates `end_date >= start_date`, but does not query `tariff_plan.effective_to` when an active contract is extended.

#### Financial Integrity Guardrail in Billing Engine:
The billing engine must enforce date validity at calculation runtime:
1. When evaluating an event on date $T$, the engine resolves the rate item and checks:
   $$\text{rate\_item.effective\_from} \le T \le (\text{rate\_item.effective\_to} \lor \text{date.max})$$
   $$\text{tariff\_plan.effective\_from} \le T \le (\text{tariff\_plan.effective\_to} \lor \text{date.max})$$
2. If the contract was extended into June 2026, but the underlying `TariffPlan` expired on April 30, 2026:
   - Events up to April 30 are calculated under the plan.
   - Events from May 1 onward fail rate resolution with an explicit exception:
     `EXPIRED_TARIFF_PLAN: Tariff plan 'TP-001' expired on 2026-04-30. Active contract 'CTR-2026-001' cannot bill events on 2026-05-01 without an updated tariff plan.`
   - This prevents silent pricing errors and alerts management to execute a tariff extension or new assignment.

---

## 7. Financial Integrity & Relational Database Design

To ensure zero loss of historical data, audit compliance, and strict multi-tenant isolation, the following relational schema is recommended for Phase 4C:

```mermaid
erDiagram
    organizations ||--o{ billable_events : owns
    customers ||--o{ billable_events : charged
    billable_events ||--o{ billing_charge_lines : produces
    billing_runs ||--o{ billing_charge_lines : contains
    billing_runs ||--o{ customer_ledger_entries : posts
    customers ||--o{ customer_ledger_entries : tracks
```

### 7.1 Proposed Relational Entities

#### 1. `BillableEvent` (`billable_events`)
- **Purpose:** Immutable ledger of raw, operational events eligible for commercial billing.
- **Key Columns:**
  - `id`: `UUID` (PK).
  - `organization_id`: `UUID` (FK `organizations.id`, indexed).
  - `customer_id`: `UUID` (FK `customers.id`, indexed).
  - `warehouse_id`: `UUID` (FK `warehouses.id`, nullable).
  - `charge_type`: `VARCHAR(50)` (e.g. `INWARD_HANDLING`, `STORAGE`, `OUTWARD_HANDLING`, `WEIGHBRIDGE`, `RESTOCKING_FEE`).
  - `source_reference_type`: `VARCHAR(50)` (e.g. `GOODS_RECEIPT`, `STOCK_MOVEMENT`, `OUTWARD_DISPATCH`, `DISPATCH_RETURN`, `CONTRACT`).
  - `source_reference_id`: `UUID` (ID of the source operational record).
  - `event_date`: `DATE` (Date the billable service occurred).
  - `commodity`: `VARCHAR(100)` (nullable).
  - `quantity`: `NUMERIC(12, 2)` (Quantity serviced/stored).
  - `unit`: `VARCHAR(20)` (`BAGS`, `CRATES`, `KG`, `VEHICLE`).
  - `idempotency_key`: `VARCHAR(64)` (SHA-256 hash).
  - `status`: `VARCHAR(20)` (`PENDING`, `CALCULATED`, `BILLED`, `CANCELLED`).
  - `created_at`: `TIMESTAMP WITH TIME ZONE`.
- **Constraints & Indexes:**
  - `UNIQUE(organization_id, idempotency_key)`
  - `INDEX(organization_id, customer_id, status, event_date)`

#### 2. `DailyStorageSnapshot` (`daily_storage_snapshots`)
- **Purpose:** Immutable closing-balance record of physical stock per batch per day.
- **Key Columns:**
  - `id`: `UUID` (PK).
  - `organization_id`: `UUID` (FK `organizations.id`).
  - `snapshot_date`: `DATE` (Date of snapshot).
  - `batch_id`: `UUID` (FK `inventory_batches.id`, indexed).
  - `customer_id`: `UUID` (FK `customers.id`, indexed).
  - `warehouse_id`: `UUID` (FK `warehouses.id`, indexed).
  - `commodity`: `VARCHAR(100)`.
  - `closing_quantity`: `NUMERIC(12, 2)`.
  - `unit`: `VARCHAR(20)`.
  - `reconciled_from_movements`: `BOOLEAN` (True if derived from physical ledger).
  - `created_at`: `TIMESTAMP WITH TIME ZONE`.
- **Constraints & Indexes:**
  - `UNIQUE(organization_id, batch_id, snapshot_date)`
  - `INDEX(organization_id, customer_id, snapshot_date)`

#### 3. `BillingRun` (`billing_runs`)
- **Purpose:** Batch calculation header representing a period billing evaluation for a customer or organization.
- **Key Columns:**
  - `id`: `UUID` (PK).
  - `organization_id`: `UUID` (FK `organizations.id`).
  - `run_number`: `VARCHAR(50)` (Sequential human-readable code: `RUN-2026-00001`).
  - `customer_id`: `UUID` (FK `customers.id`).
  - `contract_id`: `UUID` (FK `customer_contracts.id`, nullable).
  - `period_start`: `DATE` (Start of billing period).
  - `period_end`: `DATE` (End of billing period).
  - `status`: `VARCHAR(20)` (`DRAFT`, `CALCULATED`, `APPROVED`, `FINALIZED`, `VOIDED`).
  - `subtotal`: `NUMERIC(12, 2)` (Sum of charge line amounts).
  - `tax_amount`: `NUMERIC(12, 2)` (Calculated tax metadata).
  - `total_amount`: `NUMERIC(12, 2)` (Gross billable total).
  - `notes`: `TEXT`.
  - `calculated_by_user_id`: `UUID` (FK `users.id`).
  - `finalized_by_user_id`: `UUID` (FK `users.id`, nullable).
  - `finalized_at`: `TIMESTAMP WITH TIME ZONE` (nullable).
- **Constraints & Indexes:**
  - `UNIQUE(organization_id, run_number)`
  - `INDEX(organization_id, customer_id, period_start, period_end)`

#### 4. `BillingChargeLine` (`billing_charge_lines`)
- **Purpose:** Granular calculated line items within a `BillingRun`, containing immutable pricing snapshots.
- **Key Columns:**
  - `id`: `UUID` (PK).
  - `organization_id`: `UUID` (FK `organizations.id`).
  - `billing_run_id`: `UUID` (FK `billing_runs.id` ON DELETE CASCADE).
  - `billable_event_id`: `UUID` (FK `billable_events.id`, nullable for lump-sum charges).
  - `charge_type`: `VARCHAR(50)` (`STORAGE`, `INWARD_HANDLING`, `OUTWARD_HANDLING`, `WEIGHBRIDGE`, etc.).
  - `description`: `VARCHAR(255)`.
  - `commodity`: `VARCHAR(100)` (nullable).
  - `batch_number`: `VARCHAR(50)` (nullable).
  - `quantity`: `NUMERIC(12, 2)` (Units billed).
  - `unit`: `VARCHAR(20)`.
  - `days_billed`: `INTEGER` (Applicable for storage).
  - `unit_rate`: `NUMERIC(12, 4)` (Precise applied rate).
  - `rate_basis`: `VARCHAR(20)` (`DAILY`, `MONTHLY`, `SEASONAL`, etc.).
  - `subtotal`: `NUMERIC(12, 2)`.
  - `tax_category`: `VARCHAR(30)` (`EXEMPT`, `TAXABLE`, `NIL_RATED`, `NON_GST`).
  - `tax_rate`: `NUMERIC(5, 2)` (e.g. 0.00 or 18.00).
  - `tax_amount`: `NUMERIC(12, 2)`.
  - `total_amount`: `NUMERIC(12, 2)`.
  - `tariff_rate_item_id`: `UUID` (FK `tariff_rate_items.id`).
  - `rate_snapshot`: `JSONB` (Complete copy of tariff rate item at calculation time).
- **Constraints:**
  - `CHECK(subtotal >= 0)`
  - `CHECK(unit_rate >= 0)`

#### 5. `CustomerLedgerEntry` (`customer_ledger_entries`)
- **Purpose:** Append-only commercial financial ledger tracking debits, credits, and customer running balances.
- **Key Columns:**
  - `id`: `UUID` (PK).
  - `organization_id`: `UUID` (FK `organizations.id`).
  - `customer_id`: `UUID` (FK `customers.id`, indexed).
  - `entry_date`: `DATE` (Accounting post date).
  - `entry_type`: `VARCHAR(10)` (`DEBIT`, `CREDIT`).
  - `amount`: `NUMERIC(12, 2)`.
  - `running_balance`: `NUMERIC(12, 2)` (Account balance after posting).
  - `reference_type`: `VARCHAR(50)` (`BILLING_RUN`, `PAYMENT`, `ADJUSTMENT_NOTE`).
  - `reference_id`: `UUID` (ID of the referenced billing run or payment).
  - `description`: `VARCHAR(255)`.
  - `created_by_user_id`: `UUID` (FK `users.id`).
  - `created_at`: `TIMESTAMP WITH TIME ZONE`.
- **Invariants:**
  - Strictly append-only: No `UPDATE` or `DELETE` operations permitted on finalized entries.

---

## 8. Billing Period Lifecycle & Controls

```mermaid
stateDiagram-v2
    [*] --> DRAFT: Initiate Billing Run
    DRAFT --> CALCULATING: Execute Engine Calculation
    CALCULATING --> CALCULATED: Engine Finishes Successfully
    CALCULATING --> DRAFT: Calculation Fails (Review Errors)
    CALCULATED --> CALCULATING: Recalculate (Refresh Data)
    CALCULATED --> APPROVED: Manager / Owner Approves
    APPROVED --> FINALIZED: Finalize & Post to Customer Ledger
    FINALIZED --> [*]: Locked (Immutable)
    FINALIZED --> ADJUSTED: Post-Finalization Adjustment (Correction via Reversal)
```

### 8.1 Lifecycle States & Transition Rules
1. **`DRAFT`:**
   - Calculation parameters established (`customer_id`, `period_start`, `period_end`).
   - No ledger impact.
2. **`CALCULATED`:**
   - Billable events aggregated and charge lines populated.
   - Associated `BillableEvent` records marked as `CALCULATED`.
   - **Recalculation Permitted:** Operator can re-run calculation at will; existing charge lines for the run are replaced atomically.
3. **`APPROVED`:**
   - Warehouse Manager or Owner reviews charge lines, verifies weight conversions, and validates grace day deductions.
4. **`FINALIZED` (The Immutability Boundary):**
   - Status transitions to `FINALIZED`.
   - Associated `BillableEvent` records transition to `status = 'BILLED'`.
   - A `DEBIT` entry is posted to `customer_ledger_entries`, updating customer's running balance.
   - **Completely Immutable:** No charge line, date, quantity, or rate on a finalized billing run may be updated or deleted.
5. **Post-Finalization Corrections (`ADJUSTED`):**
   - If an error is detected after finalization:
     - **Forbidden:** Direct editing or SQL deletion of finalized billing records.
     - **Required:** Generate an **Adjustment Run** (Correction-by-Reversal) with negative/positive differential charge lines and post a corresponding compensating entry to the customer ledger.

---

## 9. Concurrency, Row Locking & Transaction Strategy

### 9.1 Multi-Tenant Isolation & Transaction Boundaries
All billing operations are strictly executed inside an isolated database transaction (`db.begin()`).

### 9.2 Concurrency Protection & Deadlock Avoidance
When creating or finalizing a billing run:
1. **Pessimistic Row Lock on Customer:**
   ```sql
   SELECT id FROM customers
   WHERE organization_id = :org_id AND id = :customer_id
   FOR UPDATE;
   ```
   Acquiring an exclusive lock on the customer row guarantees that two concurrent billing calculation runs cannot execute simultaneously for the same customer.
2. **Overlapping Billing Period Check:**
   While holding the customer lock, the engine queries existing finalized or in-progress runs:
   ```sql
   SELECT id FROM billing_runs
   WHERE organization_id = :org_id
     AND customer_id = :customer_id
     AND status IN ('FINALIZED', 'APPROVED')
     AND period_start <= :new_period_end
     AND period_end >= :new_period_start;
   ```
   If an overlap is found, the transaction raises `409 Conflict: Overlapping billing period exists`.

### 9.3 Idempotency Strategy
- Every `BillableEvent` computes a unique SHA-256 hash across `(organization_id, charge_type, source_reference_id, event_date)`.
- If an operational background job runs twice, the unique constraint `uq_billable_events_org_idempotency` rejects the duplicate silently or returns the existing record.

---

## 10. RBAC & Permissions Matrix

| Billing Subsystem Action | Owner | Warehouse Manager | Staff | Customer |
| :--- | :---: | :---: | :---: | :---: |
| View Tariff Plans & Rate Items | Full | Full | Read-Only | Read-Only |
| Create / Edit Tariff Plans | Full | Full | Forbidden (403) | Forbidden (403) |
| Manage Customer Contracts | Full | Full | Forbidden (403) | Forbidden (403) |
| Trigger Draft Billing Run | Full | Full | Forbidden (403) | Forbidden (403) |
| View Draft Billing Runs | Full | Full | Forbidden (403) | Forbidden (403) |
| Approve / Finalize Billing Run | Full | Full | Forbidden (403) | Forbidden (403) |
| View Finalized Billing Runs | Full | Full | Read-Only | Own Account Only |
| View Customer Ledger & Balance | Full | Full | Read-Only | Own Account Only |
| Post Manual Commercial Adjustments | Full | Forbidden (403) | Forbidden (403) | Forbidden (403) |

---

## 11. GST & Statutory Compliance Boundaries

### 11.1 Configurable Metadata, Not Hardcoded Legal Advice
The billing calculation engine must treat tax categories as **configurable data contracts**:
- Tax categories are governed by the `TaxCategory` enum (`EXEMPT`, `TAXABLE`, `NIL_RATED`, `NON_GST`, `PENDING_CLASSIFICATION`).
- The engine computes tax amounts strictly as a mathematical function of `(subtotal * tax_rate / 100)` when `tax_category == TAXABLE`.
- The engine does **not** hardcode statutory conclusions based solely on commodity names (e.g. it does not assume "Potato" is always exempt, because processed potato flakes or seed potatoes under commercial contracts may carry different classifications).

### 11.2 Matters Requiring Formal CA / Tax Advisor Sign-Off
Before Phase 4D (Invoicing & Statutory GST Filing), the organization must obtain formal Chartered Accountant sign-off on:
1. **SAC Code Classification:** Confirmation of SAC 9986 vs SAC 9967 for ancillary handling and weighbridge operations.
2. **Place of Supply (POS) for Inter-State Agri-Depositors:** Whether storing agricultural goods owned by an out-of-state farmer in an intra-state warehouse constitutes intra-state supply or inter-state supply.
3. **Dual Document Requirements:** Confirming criteria for issuing a **Bill of Supply** (for 100% exempt agri-storage) vs a **Tax Invoice** (for taxable commercial storage).
4. **Paise-Level Precision:** Confirmation that paise-level precision is retained without whole-rupee round-off until the final statutory invoice total.

---

## 12. Unresolved Business Decisions Required

The following operational and commercial decisions are marked as **BUSINESS DECISIONS REQUIRED (BD)** and must be confirmed prior to Phase 4C implementation:

| Decision ID | Area | Question / Choice | Impact | Recommended Default |
| :--- | :--- | :--- | :--- | :--- |
| **BD-1** | Storage Cutoff | Inward arrival day billable? Outward departure day billable? | Affects daily storage day count | Day-In Billable, Day-Out Free |
| **BD-2** | Grace Period Policy | When `free_grace_days` is exceeded (e.g. stored 10 days, grace 3), are 3 days deducted or is full 10 days billed? | Affects short-stay billing amount | Deduct grace days (`10 - 3 = 7 days`) |
| **BD-3** | Weight-to-Bag Factor | When tariffs are per Quintal/MT but stock is in BAGS, how is bag weight resolved? | Unit conversion precision | Add optional `standard_bag_weight_kg` to commodity or tariff |
| **BD-4** | Seasonal Minimum Billing | Does early withdrawal before seasonal cutoff (e.g. in June) forfeit remaining season fees or require full season lump sum? | Revenue recognition | Full season lump sum billed upon deposit |
| **BD-5** | Handling on Pre-Departure Return | If goods are returned before departure, is outward handling labor fully reversed or does a restocking fee apply? | Handling labor compensation | Reverse outward handling; assess restocking fee if configured |

---

## 13. Risks, Limitations & Recommended Implementation Roadmap

### 13.1 Technical & Financial Risks
1. **Docker / PostgreSQL Concurrency Gap:** As documented in Phase 4B, Docker Desktop was offline on the Windows host. SQLite verifies schema and deterministic locking logic, but PostgreSQL row-level `SELECT ... FOR UPDATE` multi-connection lock contention must be verified on a live PostgreSQL instance prior to production deployment.
2. **Rate Immutability Leakage:** If charge lines do not store an exact JSONB snapshot of the applied `TariffRateItem`, any future database patch to tariffs could alter report representations. Storing an immutable `rate_snapshot` eliminates this risk.

### 13.2 Recommended Implementation Roadmap (Phase 4C)

To maintain safety and manageable pull requests, Phase 4C should be executed in 3 focused subphases:

```mermaid
flowchart LR
    P4C1["Phase 4C.1<br/>Architecture & Integrity Audit<br/>(COMPLETED)"]
    P4C2["Phase 4C.2<br/>Database Models, Migrations &<br/>Billable Event Ingestion Engine"]
    P4C3["Phase 4C.3<br/>Storage Calculation Engine,<br/>Pro-Rata & Tariff Resolution"]
    P4C4["Phase 4C.4<br/>Billing Runs, Ledger Posting,<br/>API Endpoints & Integration Tests"]

    P4C1 --> P4C2 --> P4C3 --> P4C4
```

1. **Phase 4C.2 — Database Entities, Migrations & Billable Event Ingestion:**
   - Implement Alembic migration `011_billing_events_and_runs`.
   - Create SQLAlchemy models: `BillableEvent`, `DailyStorageSnapshot`, `BillingRun`, `BillingChargeLine`, `CustomerLedgerEntry`.
   - Implement event listener / hook service that converts approved GRNs, outward dispatches, and pre-departure returns into `BillableEvent` records.
2. **Phase 4C.3 — Storage Calculation Engine & Tariff Resolution:**
   - Implement closing balance calculator and daily snapshot generator.
   - Implement tariff resolution service (5-tier precedence with unit conversions).
   - Implement storage day calculator (actual vs fixed-30 pro-rata, grace days, minimum days).
   - Unit tests covering all edge cases (partial dispatches, dock returns, take-or-pay).
3. **Phase 4C.4 — Billing Run API Endpoints, Customer Ledger & Regression Tests:**
   - Implement FastAPI endpoints for initiating, calculating, reviewing, and finalizing billing runs.
   - Implement customer ledger posting service.
   - Full regression test suite (`pytest`) and live PostgreSQL concurrency test.

---

*Phase 4C.1 Architecture Audit concluded. No application code, schemas, or migrations were modified during this phase.*
