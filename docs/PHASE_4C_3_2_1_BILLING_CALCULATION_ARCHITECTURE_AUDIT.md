# ColdChain360 — Phase 4C.3.2.1: Tariff Resolution & Billing Calculation Architecture Audit

**Audit Date:** 2026-11-07  
**Auditor:** Principal SaaS Architect, Senior Python/FastAPI Engineer & Financial Systems Auditor  
**Subject:** Implementation Architecture Design for Phase 4C.3.2 (Tariff Resolution & Billing Run Calculation Engine)  
**Baseline Commit:** `b2ad25d` (`feat(billing): add commercial billing event capture`)  
**Audit Scope:** Read-Only Architectural Inspection & Technical Specification  
**Verdict:** **READY FOR IMPLEMENTATION UPON ARCHITECTURAL ALIGNMENT**

---

## 1. Executive Summary

Phase 4C.3.2 introduces the core financial engine of ColdChain360: transforming operational daily storage snapshots and discrete billable events into auditable, itemized customer billing runs. 

Following the successful integrity verification of Phase 4C.3.1 (daily closing physical snapshots, immutable movement reconstruction, and gate-pass cancellation capacity safeguards), this architecture audit establishes the exact mathematical, transactional, and architectural specifications required to implement the billing calculation engine without regression or financial drift.

### Core Architectural Mandates
1. **Deterministic Tariff Resolution:** Strict hierarchical resolution from `CustomerTariffAssignment` $\rightarrow$ `CustomerContract` $\rightarrow$ `Warehouse/Commodity TariffPlan` $\rightarrow$ `Organization Default TariffPlan`. Zero arbitrary `limit(1)` rate selection; explicit rejection of ambiguous rate configurations.
2. **Canonical Billing-Snapshot Serialization (AUD-02):** A robust transaction locking strategy that serializes snapshot generation against billing run creation, calculation, and approval.
3. **Provable Child Batch Provenance (AUD-01):** Rejection of child return batches lacking a strictly verified `OutwardDispatchReturn` link.
4. **Exact Decimal Precision:** Floating-point operations strictly forbidden. Decimal arithmetic with `ROUND_HALF_UP` preserving exact paise (INR `0.01`).
5. **State-Guarded Invoicing:** No operational event is marked `BILLED` and no ledger entry is posted until the billing run completes managerial `APPROVED` $\rightarrow$ `FINALIZED` transition.

---

## 2. Existing Schema & Model Verification

Every field, relationship, and constraint across the commercial and billing domain has been verified directly against the running codebase:

### 2.1 Model & Table Inventory

| Model Name | Table Name | Key Columns & Storage Types | Verified Constraints & Indexes |
| :--- | :--- | :--- | :--- |
| **`CustomerContract`** | `customer_contracts` | `id` (Uuid), `organization_id` (Uuid), `customer_id` (Uuid), `contract_number` (String 50), `tariff_plan_id` (Uuid), `warehouse_id` (Uuid), `commodity` (String 100), `start_date` (Date), `end_date` (Date), `billing_frequency` (Enum), `pro_rata_basis` (Enum), `credit_period_days` (Int), `min_storage_days` (Int), `free_grace_days` (Int), `take_or_pay_minimum_quantity` (Numeric 12,2), `take_or_pay_unit` (Enum), `status` (Enum), `approved_by_user_id` (Uuid), `approved_at` (DateTime) | `uq_customer_contracts_org_number`, `uq_customer_contracts_org_id`, FKs to `organizations`, `customers`, `tariff_plans`, `warehouses`, `users`. Check constraints on dates, positive credit/storage days. |
| **`TariffPlan`** | `tariff_plans` | `id` (Uuid), `organization_id` (Uuid), `name` (String 150), `code` (String 50), `commodity` (String 100), `warehouse_id` (Uuid), `is_default` (Boolean), `is_active` (Boolean), `effective_from` (Date), `effective_to` (Date), `version` (Int) | `uq_tariff_plans_org_code`, `uq_tariff_plans_org_id`, composite indexes on `(org_id, is_default)` and `(org_id, is_active)`. Check constraint `effective_to >= effective_from`. |
| **`TariffRateItem`** | `tariff_rate_items` | `id` (Uuid), `organization_id` (Uuid), `tariff_plan_id` (Uuid), `charge_type` (Enum), `commodity` (String 100), `rate_unit` (Enum), `rate_amount` (Numeric 12,4), `currency` (String 3), `rate_basis` (Enum), `min_charge_amount` (Numeric 12,2), `min_billable_units` (Numeric 12,2), `free_grace_units` (Numeric 12,2), `sac_code` (String 10), `tax_category` (Enum), `tax_rate` (Numeric 5,2), `effective_from` (Date), `effective_to` (Date), `is_active` (Boolean) | `uq_tariff_rate_items_org_id`, FK to `tariff_plans` with CASCADE. Checks on non-negative amounts and tax rate range (0-100%). |
| **`CustomerTariffAssignment`** | `customer_tariff_assignments` | `id` (Uuid), `organization_id` (Uuid), `customer_id` (Uuid), `tariff_plan_id` (Uuid), `contract_id` (Uuid), `warehouse_id` (Uuid), `commodity` (String 100), `effective_from` (Date), `effective_to` (Date), `is_active` (Boolean) | `uq_customer_tariff_assignments_org_id`, FKs to `customers`, `tariff_plans`, `customer_contracts`. Index on `(org_id, customer_id, is_active, effective_from)`. Enforced non-overlapping active intervals. |
| **`DailyStorageSnapshot`** | `daily_storage_snapshots` | `id` (Uuid), `organization_id` (Uuid), `customer_id` (Uuid), `warehouse_id` (Uuid), `batch_id` (Uuid), `snapshot_date` (Date), `closing_quantity` (Numeric 12,2), `unit` (String 20), `commodity` (String 100), `reconciled_from_movements` (Boolean), `metadata_json` (JSON) | `uq_daily_storage_snapshots_org_batch_date`, `uq_daily_storage_snapshots_org_id`, Check `closing_quantity >= 0`. Index on `(org_id, customer_id, snapshot_date)`. |
| **`BillableEvent`** | `billable_events` | `id` (Uuid), `organization_id` (Uuid), `customer_id` (Uuid), `warehouse_id` (Uuid), `event_type` (Enum), `source_entity_type` (String 50), `source_entity_id` (Uuid), `source_line_id` (Uuid), `event_timestamp` (DateTime), `billing_date` (Date), `quantity` (Numeric 12,2), `unit` (String 20), `commodity` (String 100), `idempotency_key` (String 64), `status` (Enum), `parent_event_id` (Uuid), `metadata_json` (JSON) | `uq_billable_events_org_idempotency`, Check `(HANDLING_REVERSAL AND qty < 0) OR (NOT REVERSAL AND qty > 0)`. Index on `(org_id, customer_id, status, billing_date)`. |
| **`BillingRun`** | `billing_runs` | `id` (Uuid), `organization_id` (Uuid), `run_number` (String 50), `customer_id` (Uuid), `contract_id` (Uuid), `period_start` (Date), `period_end` (Date), `status` (Enum), `calculation_version` (Int), `subtotal` (Numeric 12,2), `tax_amount` (Numeric 12,2), `total_amount` (Numeric 12,2), `notes` (Text), `calculated_by_user_id` (Uuid), `calculated_at` (DateTime), `finalized_by_user_id` (Uuid), `finalized_at` (DateTime) | `uq_billing_runs_org_run_number`, `uq_billing_runs_org_id`. Check `period_end >= period_start`. Index on `(org_id, customer_id, status, period_start, period_end)`. |
| **`BillingChargeLine`** | `billing_charge_lines` | `id` (Uuid), `organization_id` (Uuid), `billing_run_id` (Uuid), `billable_event_id` (Uuid), `batch_id` (Uuid), `charge_type` (Enum), `status` (Enum), `description` (String 255), `commodity` (String 100), `batch_number` (String 50), `quantity` (Numeric 12,2), `unit` (String 20), `days_billed` (Int), `unit_rate` (Numeric 12,4), `rate_basis` (Enum), `subtotal` (Numeric 12,2), `tax_category` (Enum), `tax_rate` (Numeric 5,2), `tax_amount` (Numeric 12,2), `total_amount` (Numeric 12,2), `tariff_rate_item_id` (Uuid), `rate_snapshot` (JSON) | `uq_billing_charge_lines_org_id`, FK to `billing_runs` with CASCADE, FKs to `billable_events`, `inventory_batches`, `tariff_rate_items`. Check `unit_rate >= 0`, `days_billed >= 0`. Index on `(org_id, billing_run_id)`. |
| **`CustomerLedgerEntry`** | `customer_ledger_entries` | `id` (Uuid), `organization_id` (Uuid), `customer_id` (Uuid), `entry_date` (Date), `entry_type` (Enum: DEBIT/CREDIT), `reference_type` (Enum), `reference_id` (Uuid), `amount` (Numeric 12,2), `running_balance` (Numeric 12,2), `description` (String 255) | `uq_customer_ledger_entries_org_id`, Check `amount > 0`. Index on `(org_id, customer_id, entry_date, created_at)`. Append-only. |

---

## 3. Resolution of Verification Audit Findings (AUD-01 & AUD-02)

### 3.1 AUD-01: Child Batch Return Provenance Hardening
In Phase 4C.3.1.5, the audit identified that [`backend/app/services/daily_snapshot_service.py`](file:///d:/ColdChain360/backend/app/services/daily_snapshot_service.py#L187) checked `if earliest_ref_id:`, which allowed child batches with `earliest_ref_id = None` to bypass the `OutwardDispatchReturn` existence check.

#### Exact Implementation Fix for Phase 4C.3.2:
```python
elif batch_parent_id is not None:
    # Child return sub-batch genesis check:
    if earliest_ref_type != "DISPATCH_RETURN":
        return Decimal("0.00"), 0, None, False, False, (
            f"Opening movement provenance mismatch for return child batch: expected reference_type 'DISPATCH_RETURN', "
            f"found '{earliest_ref_type}'."
        )
    if earliest_ref_id is None:
        return Decimal("0.00"), 0, None, False, False, (
            f"Corrupted provenance for return child batch '{batch_id}': opening DISPATCH_RETURN movement "
            f"lacks required reference_id pointing to OutwardDispatchReturn."
        )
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
        return Decimal("0.00"), 0, None, False, False, (
            f"Opening movement provenance mismatch for return child batch: return record '{earliest_ref_id}' "
            f"does not exist or does not link to child batch '{batch_id}'."
        )
```

---

### 3.2 AUD-02: Billing and Snapshot Serialization Architecture

#### The Concurrency Vulnerability
Without serialization, two race conditions are possible:
1. **Creation Race:** A snapshot worker reads `is_conflict = False` for date $D$. Concurrently, a billing manager creates or calculates a billing run covering $D$. The billing calculation reads snapshot $S$, while the snapshot worker updates $S$ to $S'$.
2. **Approval Race:** A snapshot worker verifies conflict on run $R$ (`CALCULATED`). Concurrently, $R$ is approved (`status = APPROVED`). The snapshot worker commits modified snapshots for date $D$ retroactively after the run was approved.

#### Canonical Mutual Exclusion Architecture
To guarantee serializability across SQLite (testing) and PostgreSQL (production), all billing operations for a given customer serialize on the authoritative **`Customer`** database row.

```
       SNAPSHOT WORKER                          BILLING RUN WORKER
              │                                         │
              ▼                                         ▼
   Acquire Lock on Customer                  Acquire Lock on Customer
   (SELECT ... FROM customers                (SELECT ... FROM customers
    WHERE id = :cid FOR UPDATE)               WHERE id = :cid FOR UPDATE)
              │                                         │
              ▼                                         ▼
   Check Overlapping Runs                    Check Overlapping Runs
   (Active/Approved/Finalized)               (Draft/Approved/Finalized)
              │                                         │
   ┌──────────┴──────────┐                   ┌──────────┴──────────┐
   │ Conflict?           │                   │ Overlap?            │
   ▼                     ▼                   ▼                     ▼
Reject (409)         Proceed                 Reject (409)      Proceed
                     Update Snaps                              Create/Approve
                     Commit                                    Commit
```

#### Lock Acquisition Protocol
1. **Canonical Mutex:** `SELECT id FROM customers WHERE id = :customer_id AND organization_id = :org_id FOR UPDATE`.
2. **Deterministic Hierarchy:**
   `Customer` $\rightarrow$ `BillingRun` (by UUID asc) $\rightarrow$ `DailyStorageSnapshot` (by batch_id, snapshot_date asc) $\rightarrow$ `BillableEvent` (by UUID asc).
3. **Transaction Boundaries:**
   - **Snapshot Generation:** Acquires `Customer` lock $\rightarrow$ queries overlapping `BillingRun` in `APPROVED` or `FINALIZED` status $\rightarrow$ updates/inserts snapshots $\rightarrow$ commits and releases `Customer` lock.
   - **Billing Run Creation:** Acquires `Customer` lock $\rightarrow$ verifies no overlapping `BillingRun` in status `[DRAFT, CALCULATING, CALCULATED, APPROVED, FINALIZED]` exists $\rightarrow$ inserts new `BillingRun(status=DRAFT)` $\rightarrow$ commits and releases lock.
   - **Billing Run Approval:** Acquires `Customer` lock $\rightarrow$ locks `BillingRun` row $\rightarrow$ re-verifies snapshots covering `[period_start, period_end]` against calculation hashes $\rightarrow$ transitions `BillingRun.status = APPROVED` $\rightarrow$ commits.
4. **Deadlock Immunity:** Because all competing workers acquire the `Customer` row lock as their very first action, deadlock between snapshot generation and billing run calculation/approval is impossible.

---

## 4. Tariff Resolution Architecture

### 4.1 Hierarchical Precedence Model
Tariff resolution resolves the applicable `TariffRateItem` for a specific service (`charge_type`), commodity, warehouse, date, and unit:

```
┌─────────────────────────────────────────────────────────────┐
│ Level 1: Customer Tariff Assignment                         │
│ (CustomerTariffAssignment: customer_id, active, date valid) │
└──────────────────────────────┬──────────────────────────────┘
                               │ (if not found)
                               ▼
┌─────────────────────────────────────────────────────────────┐
│ Level 2: Customer Contract                                  │
│ (CustomerContract: customer_id, status=ACTIVE, date valid)  │
└──────────────────────────────┬──────────────────────────────┘
                               │ (if not found)
                               ▼
┌─────────────────────────────────────────────────────────────┐
│ Level 3: Warehouse/Commodity Tariff Plan                    │
│ (TariffPlan: warehouse_id == W, commodity == C, active)     │
└──────────────────────────────┬──────────────────────────────┘
                               │ (if not found)
                               ▼
┌─────────────────────────────────────────────────────────────┐
│ Level 4: Warehouse Tariff Plan                              │
│ (TariffPlan: warehouse_id == W, commodity IS NULL, active)  │
└──────────────────────────────┬──────────────────────────────┘
                               │ (if not found)
                               ▼
┌─────────────────────────────────────────────────────────────┐
│ Level 5: Commodity Tariff Plan                              │
│ (TariffPlan: warehouse_id IS NULL, commodity == C, active)  │
└──────────────────────────────┬──────────────────────────────┘
                               │ (if not found)
                               ▼
┌─────────────────────────────────────────────────────────────┐
│ Level 6: Organization Default Tariff Plan                   │
│ (TariffPlan: is_default=True, is_active=True, date valid)   │
└─────────────────────────────────────────────────────────────┘
```

### 4.2 Specificity Within Resolved Tier
Once a `TariffPlan` is identified, rate items on that plan are filtered:
1. `charge_type == requested_charge_type`
2. `is_active == True`
3. `effective_from <= service_date AND (effective_to IS NULL OR effective_to >= service_date)`
4. **Unit Compatibility:** Match exact unit or `FIXED` (e.g. `CapacityUnit.BAGS` matches `RateUnit.BAG` or `RateUnit.FIXED`).
5. **Commodity Specificity:** A rate item matching `commodity == requested_commodity` strictly overrides a generic rate item (`commodity IS NULL`) on the same plan.

### 4.3 Anti-Ambiguity Enforcement
- **Strict Single-Match Rule:** If after filtering and commodity preference, $> 1$ rate items remain, the engine raises `HTTPException(409, detail="Ambiguous tariff configuration: multiple compatible rate items found on plan ...")`.
- **No Fallback Leakage:** If a higher tier (e.g. Contract) is matched, but the contract's tariff plan does not define a rate for that charge type, the engine raises `HTTP 422 Unprocessable Entity` rather than silently falling back to the organization default plan.

---

## 5. Storage Calculation Rules & Formulas

Storage charges are calculated by evaluating `DailyStorageSnapshot` records across the billing period `[period_start, period_end]`.

### 5.1 Storage Calculation Rules

#### Rule 1: Arrival Day Billable, Departure Day Free
- **Arrival Day:** Produce arrives during the day. At 23:59:59 cutoff, closing snapshot reflects the received quantity. **Day 1 is billed.**
- **Departure Day:** Produce departs during the day. At 23:59:59 cutoff, closing snapshot reflects `0.00` quantity. **Departure day is 0.00 billed (free).**
- *Same-Day Storage:* If produce arrives and departs on the same calendar day, closing snapshot is `0.00`. Standard storage charge is `0.00` (unless `min_storage_days` applies).

#### Rule 2: Daily Rate Pro-Rata Formulations
For `BillingFrequency.MONTHLY` storage rates ($R_{monthly}$):
- **Actual Days Basis (`ProRataBasis.ACTUAL_DAYS`):**
  $$\text{Daily Rate}(d) = \frac{R_{monthly}}{\text{days\_in\_month}(d)}$$
  *(e.g., in November, days = 30; in December, days = 31; in February leap year, days = 29).*
- **Fixed 30 Basis (`ProRataBasis.FIXED_30`):**
  $$\text{Daily Rate} = \frac{R_{monthly}}{30.0000}$$

#### Rule 3: Grace Period Application (`free_grace_days`)
If contract specifies $G$ grace days:
- For batch with `received_date`, calendar days $d \in [\text{received\_date}, \text{received\_date} + G - 1]$ have $\text{Effective Rate} = 0.00$.

#### Rule 4: Minimum Storage Days (`min_storage_days`)
If contract specifies $M$ minimum storage days:
- If batch departs with total days stored $D_{stored} < M$:
- On the departure/depletion billing run, an adjustment charge is generated:
  $$\text{Adjustment Quantity} = \text{Batch Original Quantity} \times (M - D_{stored})$$
  $$\text{Adjustment Amount} = \text{Adjustment Quantity} \times \text{Daily Rate}$$
- *Anti-Double-Billing Check:* $D_{stored}$ counts all days previously billed in prior runs.

#### Rule 5: Take-or-Pay Minimum Capacity
If contract specifies $Q_{min}$ in unit $U$:
- Total capacity committed for period = $Q_{min} \times \text{Period Days}$.
- Total capacity consumed = $\sum_{d} \text{Daily Stored Quantity}$.
- If $\text{Consumed} < \text{Committed}$:
  $$\text{Shortfall Quantity} = \text{Committed} - \text{Consumed}$$
  $$\text{Take-or-Pay Charge} = \text{Shortfall Quantity} \times \text{Daily Storage Rate}$$

---

### 5.2 Storage Numerical Decimal Examples

#### Example A: Standard Monthly Storage (Actual Days)
- **Batch:** 500 bags of Potatoes arriving 2026-11-01, remaining stored full month.
- **Tariff Rate:** ₹30.0000 per bag/month.
- **November Days:** 30 days. Daily rate = $30.0000 / 30 = \text{₹}1.0000$ per bag-day.
- **Calculation:**
  $$\text{Subtotal} = 500 \times 30 \times 1.0000 = \text{₹}15,000.00$$
  $$\text{GST (Exempt)} = \text{₹}0.00$$
  $$\text{Total Amount} = \text{₹}15,000.00$$

#### Example B: Mid-Month Partial Dispatch
- **Batch:** 1,000 bags arriving 2026-11-01.
- **Movement:** 400 bags dispatched on 2026-11-16.
- **Closing Snapshots:**
  - Nov 1 to Nov 15 (15 days): 1,000 bags $\rightarrow$ $1,000 \times 15 = 15,000$ bag-days.
  - Nov 16 to Nov 30 (15 days): 600 bags $\rightarrow$ $600 \times 15 = 9,000$ bag-days.
  - Total Bag-Days = $24,000$ bag-days.
- **Calculation:**
  $$\text{Subtotal} = 24,000 \times 1.0000 = \text{₹}24,000.00$$

#### Example C: Grace Days and Minimum Storage Days
- **Batch:** 200 bags arriving 2026-11-01, fully dispatched 2026-11-05 (stored 4 days).
- **Contract Terms:** Grace days = 2, Minimum storage days = 10. Rate = ₹1.0000 / bag / day.
- **Daily Snapshots:**
  - Nov 1 (Grace Day 1): 200 bags @ ₹0.00 = ₹0.00
  - Nov 2 (Grace Day 2): 200 bags @ ₹0.00 = ₹0.00
  - Nov 3 (Billed Day 1): 200 bags @ ₹1.0000 = ₹200.00
  - Nov 4 (Billed Day 2): 200 bags @ ₹1.0000 = ₹200.00
  - Nov 5 (Departure Day): 0 bags @ ₹0.00 = ₹0.00
- **Actual Days Stored:** 4 days (2 grace + 2 billed).
- **Min Days Shortfall:** $10 - 4 = 6$ days.
- **Shortfall Charge:** $200 \times 6 \times 1.0000 = \text{₹}1,200.00$.
- **Total Storage Charge:** $\text{₹}400.00 + \text{₹}1,200.00 = \text{₹}1,600.00$.

---

## 6. Operational Event Calculations

Event charges evaluate unprocessed `BillableEvent` records within `[period_start, period_end]`:

### 6.1 Event Charge Formulation Matrix

| Event Type | Rate Basis | Quantity Basis | Tax Handling | Reversal / Offset Behavior |
| :--- | :--- | :--- | :--- | :--- |
| **`INWARD_HANDLING`** | Per Bag / Crate / Quintal | `event.quantity` | Agricultural Produce: EXEMPT; Processed: 18% | Reversible via `HANDLING_REVERSAL` |
| **`WEIGHBRIDGE_INWARD`** | Fixed Per Operation / Vehicle | `1.00` (VEHICLE) | TAXABLE 18% (SAC 9967) | Fixed charge; non-refundable once weighed |
| **`OUTWARD_HANDLING`** | Per Bag / Crate / Quintal | `event.quantity` | Inherits commodity tax category | Reversible on gate-pass cancellation |
| **`WEIGHBRIDGE_OUTWARD`** | Fixed Per Operation / Vehicle | `1.00` (VEHICLE) | TAXABLE 18% (SAC 9967) | Fixed charge |
| **`HANDLING_REVERSAL`** | Original Event Rate | `event.quantity` (Negative) | Inherits parent event tax category | Exactly offsets original outward handling |
| **`RESTOCKING_FEE`** | Per Bag or Fixed Operation | Dispatched Qty or `1.00` | TAXABLE 18% (SAC 9997) | Billed only if contract/tariff specifies |
| **`RESERVATION_HOLD`** | Per Slot / Day | Reserved slots $\times$ days | TAXABLE 18% | Billed for reserved unutilized space |

### 6.2 Reversal & Cancellation Precision
- When processing a `HANDLING_REVERSAL` event:
  - Must lookup parent `OUTWARD_HANDLING` `BillableEvent`.
  - Must apply the **identical `unit_rate` and `tax_rate`** snapshot stored in the parent event's charge line.
  - Multiplies negative quantity by unit rate:
    $$\text{Subtotal} = -400.00 \times \text{₹}5.0000 = -\text{₹}2,000.00$$
    $$\text{Tax Amount} = -\text{₹}2,000.00 \times 0.18 = -\text{₹}360.00$$
    $$\text{Total Amount} = -\text{₹}2,360.00$$
- In partial returns, `HANDLING_REVERSAL` quantity matches the returned portion; the non-returned portion retains its valid outward handling charge.

---

## 7. Financial Precision & Unit Conversion

### 7.1 Precision Invariants
- **Monetary Storage:** `Numeric(12, 2)` across `BillingRun.total_amount`, `BillingChargeLine.total_amount`, `CustomerLedgerEntry.amount`.
- **Unit Rate Storage:** `Numeric(12, 4)` on `TariffRateItem.rate_amount` and `BillingChargeLine.unit_rate`.
- **Tax Rate Storage:** `Numeric(5, 2)` (e.g. `18.00`, `5.00`, `0.00`).
- **Rounding Mode:** `decimal.ROUND_HALF_UP` on every line-item subtotal, tax calculation, and run total.
  $$\text{tax\_amount} = (\text{subtotal} \times \text{tax\_rate} / 100).\text{quantize}(\text{Decimal("0.01")}, \text{ROUND\_HALF\_UP})$$

### 7.2 Strict Unit Conversion Rules
- **Universal Bag Weights Prohibited:** The engine shall **never** assume a universal bag weight (e.g., assuming 1 bag = 50 kg).
- **Explicit Conversion Factor:** If a customer stores in `BAGS` but the tariff rate is defined in `QUINTAL` or `TONNE`:
  - An explicit conversion weight must exist on `InventoryBatch` (e.g., `batch.metadata_json["average_bag_weight_kg"]`).
  - If missing, the engine **must reject calculation with HTTP 422 Unprocessable Entity**: `"Cannot convert BAGS to QUINTAL: batch lacks verified bag weight conversion factor."`

---

## 8. Billing Run Lifecycle State Machine

```
              ┌──────────────────────────────────────────────────┐
              │                      DRAFT                       │
              │  (Period defined; customer locked; no lines yet) │
              └─────────────────────────┬────────────────────────┘
                                        │
                                        │ POST /calculate
                                        ▼
              ┌──────────────────────────────────────────────────┐
              │                   CALCULATING                    │
              │  (Customer mutex held; evaluating events/snaps)  │
              └─────────────────────────┬────────────────────────┘
                                        │
                                        │ Success
                                        ▼
              ┌──────────────────────────────────────────────────┐
              │                   CALCULATED                     │
              │  (Charge lines populated; subtotal/taxes summed) │
              └────────────┬────────────────────────┬────────────┘
                           │                        │
                           │ POST /approve          │ POST /void
                           ▼                        ▼
┌──────────────────────────────────────┐       ┌──────────────┐
│               APPROVED               │       │    VOIDED    │
│  (Manager verified; period sealed;   │       │ (Charge lines│
│   events transition to CALCULATED)   │       │  cancelled)  │
└──────────────────┬───────────────────┘       └──────────────┘
                   │
                   │ POST /finalize
                   ▼
┌──────────────────────────────────────┐
│              FINALIZED               │
│  (Invoiced; CustomerLedgerEntry DEBIT│
│   appended; events marked BILLED)    │
└──────────────────────────────────────┘
```

### 8.1 State Transitions & Invariants
1. **DRAFT $\rightarrow$ CALCULATING:** Initiates engine. Locks `Customer` row. Clears any pre-existing draft lines.
2. **CALCULATING $\rightarrow$ CALCULATED:** Populates itemized `BillingChargeLine` records. Computes subtotal, tax, and total. Increments `calculation_version`.
3. **CALCULATED $\rightarrow$ APPROVED:** Managerial sign-off. Transitions `BillableEvent.status` to `CALCULATED`. Prevents further snapshot updates in period.
4. **APPROVED $\rightarrow$ FINALIZED:** Commercial post. Appends immutable `CustomerLedgerEntry(entry_type=DEBIT, reference_type=BILLING_RUN)`. Marks all evaluated `BillableEvent.status = BILLED`. Sets `finalized_at` and `finalized_by_user_id`.
5. **[DRAFT, CALCULATED] $\rightarrow$ VOIDED:** Cancels run. Reverts any linked events back to `PENDING`. Charge lines marked `CANCELLED`.

---

## 9. Comprehensive Test Plan & New Tests (AUD-03)

### 9.1 Unit & SQLite Regression Suite (Fast Mock/In-Memory)
1. **`test_provenance_child_return_batch_with_null_or_invalid_return_id_rejected` (AUD-01):**
   Verifies that a child batch with `parent_batch_id` having an opening movement with `reference_id = None` or pointing to a non-existent return record is rejected with 409.
2. **`test_approved_billing_run_blocks_existing_snapshot_update` (AUD-03):**
   Verifies that an attempt to update a pre-existing snapshot covered by an `APPROVED` run is rejected with `FINALIZED_RUN_CONFLICT`.
3. **`test_storage_calculation_arrival_billable_departure_free`:**
   Verifies bag-day calculation for 5-day lifespan matches exactly 4 billable days.
4. **`test_storage_calculation_minimum_storage_days_shortfall`:**
   Verifies minimum storage days clamp generates correct shortfall line.
5. **`test_storage_calculation_grace_days_exemption`:**
   Verifies grace days have ₹0.00 charge.
6. **`test_handling_reversal_matches_parent_event_rate_and_tax`:**
   Verifies negative subtotal and tax match original dispatch item rate.
7. **`test_tariff_resolution_hierarchical_precedence`:**
   Verifies assignment overrides contract, which overrides default plan.
8. **`test_tariff_resolution_ambiguity_rejection`:**
   Verifies multiple matching rate items raise HTTP 409.

### 9.2 Live PostgreSQL 16 Concurrency Suite (Mandatory Staging Gate)
1. **`test_concurrent_gate_pass_cancellation_and_goods_receipt` (AUD-03):**
   Simultaneous execution of gate-pass cancellation and inward GRN receipt competing for the same slot. Verifies capacity check serializes and one rejects with 409 if full.
2. **`test_concurrent_billing_run_creation_and_snapshot_generation` (AUD-02):**
   Worker 1 creates and calculates a billing run while Worker 2 attempts snapshot generation. Verifies `Customer` mutex prevents dirty reads.
3. **`test_concurrent_billing_run_approval_and_snapshot_recalculation` (AUD-02):**
   Worker 1 approves billing run while Worker 2 triggers force-recalculation. Verifies approval seals period and snapshot update is rejected.

---

## 10. API Specification & Security Matrix

### 10.1 Endpoint Routing (`/api/v1/billing-runs`)

| Method | Endpoint | Description | Permitted Roles | Response Schema |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/billing-runs` | Create DRAFT billing run for customer & period | OWNER, WAREHOUSE_MANAGER, STAFF | `BillingRunRead` |
| `GET` | `/api/v1/billing-runs` | List billing runs with status, customer, date filters | OWNER, WAREHOUSE_MANAGER, STAFF | `BillingRunList` |
| `GET` | `/api/v1/billing-runs/{id}` | Get billing run header and line item summary | OWNER, WAREHOUSE_MANAGER, STAFF, CUSTOMER (own only) | `BillingRunRead` |
| `POST` | `/api/v1/billing-runs/{id}/calculate` | Trigger tariff resolution & charge calculation | OWNER, WAREHOUSE_MANAGER | `BillingRunRead` |
| `GET` | `/api/v1/billing-runs/{id}/charge-lines`| Retrieve itemized calculated charge lines | OWNER, WAREHOUSE_MANAGER, STAFF, CUSTOMER (own only) | `List[BillingChargeLineRead]` |
| `POST` | `/api/v1/billing-runs/{id}/approve` | Managerial commercial approval | OWNER, WAREHOUSE_MANAGER | `BillingRunRead` |
| `POST` | `/api/v1/billing-runs/{id}/finalize` | Commercial posting to customer ledger & invoicing | OWNER, WAREHOUSE_MANAGER | `BillingRunRead` |
| `POST` | `/api/v1/billing-runs/{id}/void` | Void draft or calculated billing run | OWNER, WAREHOUSE_MANAGER | `BillingRunRead` |
| `GET` | `/api/v1/customers/{id}/billing-summary`| Customer balance, running ledger & unbilled events | OWNER, WAREHOUSE_MANAGER, STAFF, CUSTOMER (own only) | `CustomerBillingSummaryRead` |

### 10.2 Tenant & Role Isolation Invariants
- `organization_id` is extracted strictly from verified JWT claims. Cross-organization access is rejected with HTTP 404.
- `CUSTOMER` role is strictly filtered by `current_user.customer_id == requested_customer_id`. Any query attempting to access another customer's run returns HTTP 404.

---

## 11. Database Migration Assessment

The existing schema contains all required tables and columns:
- `billing_runs`: All columns (`status`, `subtotal`, `tax_amount`, `total_amount`, `period_start`, `period_end`) exist.
- `billing_charge_lines`: All columns (`unit_rate`, `days_billed`, `rate_snapshot`, `tax_category`) exist.
- `customer_ledger_entries`: Table exists with running balance.
- **Verdict:** **No database schema migration is required** for Phase 4C.3.2. All necessary fields, constraints, and JSON metadata containers were established in migrations 001–012.

---

## 12. Business Decisions Requiring User Confirmation

Prior to coding Phase 4C.3.2, user confirmation is requested on the following commercial policies:

1. **Grace Period Treatment on Handling:**
   - *Current Design:* `free_grace_days` exempts **storage charges only**. Inward handling is billed upon receipt regardless of grace days.
   - *Confirmation:* Confirm that grace days do not exempt inward handling.
2. **Seasonal Rate Proration:**
   - *Current Design:* If a seasonal tariff is configured, the seasonal rate is charged as a flat fee on the arrival month, without daily proration.
   - *Confirmation:* Confirm that seasonal rates are non-prorated lump sums.
3. **GST Exemption for Agricultural Cold Storage:**
   - *Current Design:* Default storage of agricultural produce is marked `TaxCategory.EXEMPT` (0% GST), while handling, weighbridge, and value-added services default to `TaxCategory.TAXABLE` (18% GST).
   - *Confirmation:* Confirm agricultural storage exemption policy.

---

## 13. Phased Implementation Roadmap

To maintain strict verification and review gates, Phase 4C.3.2 shall be executed in the following sequential sub-phases:

```
┌─────────────────────────────────────────────────────────────┐
│ Subphase 4C.3.2.2: Core Tariff Resolution Engine            │
│ - Implement resolve_customer_tariff()                       │
│ - Implement AUD-01 child batch provenance hardening         │
│ - Unit test tariff precedence, ambiguity, and date validity │
└──────────────────────────────┬──────────────────────────────┘
                               │
                               ▼
┌─────────────────────────────────────────────────────────────┐
│ Subphase 4C.3.2.3: Storage & Event Calculation Services     │
│ - Implement calculate_storage_charges() from snapshots      │
│ - Implement calculate_event_charges() with reversal matching│
│ - Implement Decimal precision & rate snapshot capture       │
└──────────────────────────────┬──────────────────────────────┘
                               │
                               ▼
┌─────────────────────────────────────────────────────────────┐
│ Subphase 4C.3.2.4: Billing Run Service & Mutex Lifecycle    │
│ - Implement Customer mutex locking strategy (AUD-02)        │
│ - Implement DRAFT -> CALCULATED -> APPROVED -> FINALIZED    │
│ - Implement CustomerLedgerEntry posting                     │
└──────────────────────────────┬──────────────────────────────┘
                               │
                               ▼
┌─────────────────────────────────────────────────────────────┐
│ Subphase 4C.3.2.5: API Endpoints, Router & Role Security    │
│ - Author /api/v1/billing-runs router                        │
│ - Enforce OWNER / WAREHOUSE_MANAGER / CUSTOMER RBAC         │
│ - Frontend schema alignment                                 │
└──────────────────────────────┬──────────────────────────────┘
                               │
                               ▼
┌─────────────────────────────────────────────────────────────┐
│ Subphase 4C.3.2.6: Comprehensive Verification & Audit       │
│ - Execute 324+ backend tests + 15 new tests                 │
│ - Independent read-only financial safety audit              │
└─────────────────────────────────────────────────────────────┘
```

---

## 14. Risks & Acceptance Criteria

### Technical & Commercial Risks
- **Overlapping Billing Runs:** Handled via `Customer` row lock and strict interval collision checks on `BillingRun.period_start` and `period_end`.
- **Paise Discrepancy Accumulation:** Handled via line-item rounding with `ROUND_HALF_UP` and explicit decimal summation.
- **Unverified Bag Weight Conversions:** Prevented by rejecting conversions without verified lot weight factors with HTTP 422.

### Final Acceptance Criteria
- [ ] All 324 existing tests pass with 0 regressions.
- [ ] 100% of new billing calculation unit tests pass.
- [ ] Child return batches with null `reference_id` are rejected with HTTP 409 (AUD-01).
- [ ] Snapshot generation and billing run approval serialize without race conditions (AUD-02).
- [ ] Rate snapshots on `BillingChargeLine` preserve exact applied commercial parameters.
- [ ] Finalized billing runs append immutable debit entries to `customer_ledger_entries`.
- [ ] Clean frontend production build (`npm run build` exits 0).

