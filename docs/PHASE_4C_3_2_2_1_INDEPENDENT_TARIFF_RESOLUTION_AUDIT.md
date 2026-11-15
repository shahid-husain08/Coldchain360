# ColdChain360 — Phase 4C.3.2.2.1 Independent Tariff Resolution Integrity Audit

**Date:** 2026-11-07  
**Workspace:** `D:\ColdChain360`  
**Auditor:** Principal SaaS Architect & Financial Systems Specialist (Antigravity Agent)  
**Baseline Commit:** `b2ad25d` (`feat(billing): add commercial billing event capture`)  
**Audit Target:** Phase 4C.3.2.2 Core Tariff Resolution Engine & Child-Batch Provenance Hardening  
**Target Document:** [`docs/PHASE_4C_3_2_2_CORE_TARIFF_RESOLUTION_IMPLEMENTATION_REPORT.md`](file:///d:/ColdChain360/docs/PHASE_4C_3_2_2_CORE_TARIFF_RESOLUTION_IMPLEMENTATION_REPORT.md)  
**Scope Boundary:** READ-ONLY Source-Code & Schema Verification. Zero code or migration changes.  

---

## 1. Executive Summary & Audit Verdict

### Verdict: APPROVED WITH CONDITIONS

The Phase 4C.3.2.2 implementation was subjected to an exhaustive, independent, read-only source-code and schema audit. 

The implementation satisfies its core mandates:
1. **AUD-01 Provenance Hardening:** Child-batch return provenance in [`daily_snapshot_service.py`](file:///d:/ColdChain360/backend/app/services/daily_snapshot_service.py) is verified and impenetrable. Unlinked or fabricated opening movements are flagged with `"INSUFFICIENT_MOVEMENT_HISTORY"` and skipped from snapshot generation.
2. **Deterministic 6-Tier Tariff Resolution:** The resolver in [`tariff_resolution_service.py`](file:///d:/ColdChain360/backend/app/services/tariff_resolution_service.py) correctly enforces strict precedence, tenant isolation, inclusive effective-date bounds, specificity ranking, ambiguity rejection (HTTP 409), and anti-leakage guards (HTTP 422).
3. **Statutory Tax Integrity:** Preserves configured `tax_category`, `tax_rate`, and `sac_code` exactly from tariff rate items without automated GST inferences.
4. **Regression Free:** All 354 backend tests pass, 23 PostgreSQL-dependent tests skip cleanly, and frontend builds with 0 errors.

However, the audit identified **four discrepancies** between the implementation report prose and the actual codebase, along with **three technical conditions** that must be remediated in Phase 4C.3.2.3 before storage charges are calculated.

---

## 2. Source Files Inspected

The following source files, models, migrations, and test suites were audited:

| File / Component | Role in Audit |
|:---|:---|
| [`backend/app/services/daily_snapshot_service.py`](file:///d:/ColdChain360/backend/app/services/daily_snapshot_service.py) | Inspected `reconstruct_batch_closing_quantity` (lines 115–235) and `generate_snapshots_for_date` (lines 290–405) for AUD-01. |
| [`backend/app/services/tariff_resolution_service.py`](file:///d:/ColdChain360/backend/app/services/tariff_resolution_service.py) | Full audit of resolver logic, enums, precedence, ambiguity, anti-leakage, and snapshot serialization (lines 1–660). |
| [`backend/app/models/commercial.py`](file:///d:/ColdChain360/backend/app/models/commercial.py) | Inspected models: `TariffPlan`, `TariffRateItem`, `CustomerContract`, `CustomerTariffAssignment`. |
| [`backend/app/models/enums.py`](file:///d:/ColdChain360/backend/app/models/enums.py) | Verified actual canonical enum definitions (`RateUnit`, `CapacityUnit`, `BillingFrequency`, `TariffChargeType`, `TaxCategory`). |
| [`backend/app/services/commercial_service.py`](file:///d:/ColdChain360/backend/app/services/commercial_service.py) | Audited historical tariff immutability guards in `update_tariff_rate_item` (lines 450–515). |
| [`backend/alembic/versions/2026_03_03_0010-010_commercial_tariffs_contracts.py`](file:///d:/ColdChain360/backend/alembic/versions/2026_03_03_0010-010_commercial_tariffs_contracts.py) | Audited database schema column definitions and foreign key constraints for commercial tables. |
| [`backend/tests/test_tariff_resolution.py`](file:///d:/ColdChain360/backend/tests/test_tariff_resolution.py) | Audited all 24 dedicated tariff resolution test cases. |
| [`backend/tests/test_daily_storage_snapshots.py`](file:///d:/ColdChain360/backend/tests/test_daily_storage_snapshots.py) | Audited all 6 dedicated AUD-01 child-batch provenance regression tests (lines 2715–3027). |
| [`backend/tests/test_billing_events.py`](file:///d:/ColdChain360/backend/tests/test_billing_events.py) | Audited migration history tests and verified paths. |

---

## 3. AUD-01 Independent Verification

### 3.1 Code Inspection: `reconstruct_batch_closing_quantity`
Lines 180–206 of [`backend/app/services/daily_snapshot_service.py`](file:///d:/ColdChain360/backend/app/services/daily_snapshot_service.py) implement the AUD-01 provenance verification:

1. **Child-Batch Identification:** Triggers whenever `batch_parent_id is not None` (`InventoryBatch.parent_batch_id`).
2. **Reference Type Enforcement:** Requires `earliest_ref_type == "DISPATCH_RETURN"`. Any other movement type (e.g. `GOODS_RECEIPT`, `ADJUSTMENT`) returns `is_history_complete = False`.
3. **Non-Null Reference ID:** Explicitly validates `earliest_ref_id is not None`. Null references are rejected immediately.
4. **Database Record Existence & Integrity:** Queries `OutwardDispatchReturn` matching:
   - `id == earliest_ref_id`
   - `organization_id == org_id` (cross-tenant rejection)
   - `receiving_batch_id == batch_id` (prevents cross-batch return spoofing)
   - `original_batch_id == batch_parent_id` (prevents parent-batch mismatch)
5. **Deterministic Ordering:** Lines 130–142 sort movements by `created_at.asc()`, then by a `case(...)` statement prioritizing genesis INWARD movements over secondary movements, with tie-breaking on `StockMovement.id.asc()`.
6. **Root Batch Protection:** GRN batches (`batch_grn_id is not None`) remain guarded, strictly requiring `earliest_ref_type in {"GOODS_RECEIPT", "GRN"}` and `earliest_ref_id == batch_grn_id`.

### 3.2 Handling of Corrupted Provenance
When provenance fails, `reconstruct_batch_closing_quantity()` returns `is_history_complete = False`. In `generate_snapshots_for_date()`, lines 358–370 intercept this, record an error discrepancy:
```json
{
  "code": "INSUFFICIENT_MOVEMENT_HISTORY",
  "severity": "ERROR",
  "message": "Batch BAT-01 history incomplete: ...",
  "reconstructed_quantity": "0.00"
}
```
and increment `skipped_count += 1`. No corrupted snapshot is persisted.

### 3.3 Test Verification
All 6 dedicated regression tests in [`backend/tests/test_daily_storage_snapshots.py`](file:///d:/ColdChain360/backend/tests/test_daily_storage_snapshots.py#L2719-L3027) were inspected:
- `test_provenance_child_return_batch_null_reference_id_rejected`
- `test_provenance_child_return_batch_nonexistent_return_id_rejected`
- `test_provenance_child_return_batch_cross_org_return_id_rejected`
- `test_provenance_child_return_batch_wrong_receiving_batch_rejected`
- `test_provenance_child_return_batch_wrong_parent_batch_rejected`
- `test_provenance_child_return_batch_wrong_reference_type_rejected`

**Finding:** The tests insert authentic ORM rows into SQLite and invoke the real snapshot generation service. No mocks are used. AUD-01 is verified as fully resolved.

---

## 4. Actual Enum and Schema Reconciliation

### 4.1 Investigation of the RateUnit Discrepancy
The audit investigated the apparent contradiction between:
- **Architecture Audit:** `BAG, CRATE, KG, QUINTAL, TONNE, FIXED`
- **Implementation Report Prose:** `PER_BAG, PER_BOX, PER_CRATE, PER_PALLET, PER_KG, PER_QUINTAL, PER_TONNE, PER_OPERATION`

**Findings:**
1. **Actual Enum Definition:** [`backend/app/models/enums.py`](file:///d:/ColdChain360/backend/app/models/enums.py#L144-L156) defines:
   ```python
   class RateUnit(str, Enum):
       BAG = "BAG"
       CRATE = "CRATE"
       KG = "KG"
       QUINTAL = "QUINTAL"
       TONNE = "TONNE"
       DAY = "DAY"
       MONTH = "MONTH"
       SEASON = "SEASON"
       VEHICLE = "VEHICLE"
       SLOT = "SLOT"
       FIXED = "FIXED"
   ```
2. **Actual Database Migration:** Migration `010_commercial_tariffs_contracts.py` defines `rate_unit` as `sa.String(20)` with `native_enum=False`.
3. **Actual Resolver Implementation:** [`backend/app/services/tariff_resolution_service.py`](file:///d:/ColdChain360/backend/app/services/tariff_resolution_service.py#L27-L61) uses the actual canonical enum values (`RateUnit.BAG`, `RateUnit.CRATE`, `RateUnit.KG`, etc.).
4. **Alias Mapping:** Lines 35–61 map input aliases safely (e.g. `"BAGS"` -> `RateUnit.BAG`, `"OPERATION"` / `"FIXED_PER_OPERATION"` -> `RateUnit.FIXED`).

**Audit Conclusion:** The implementation report contained descriptive documentation errors citing non-existent `PER_*` enums. However, the actual application code, models, and migrations are 100% faithful to the actual `RateUnit` enum. No invalid or incompatible enum values exist in the codebase.

---

## 5. Assignment and Contract Relationship Audit

### 5.1 Precedence and Plan Selection
In [`tariff_resolution_service.py`](file:///d:/ColdChain360/backend/app/services/tariff_resolution_service.py#L205-L401):
1. **Level 1 (Assignment) strictly precedes Level 2 (Contract):** If an active, date-valid assignment matches the customer, Level 2 is skipped.
2. **Governing Plan:** Lines 284–288 fetch `selected_assign.tariff_plan_id`. If `selected_assign.contract_id` is also populated, the assignment's `tariff_plan_id` **strictly governs** the rate item resolution.
3. **Contract Context Preservation:** `resolved_contract_id` is set to `selected_assign.contract_id` and carried forward into the immutable result.

### 5.2 Findings & Identified Risks

#### [F-TR-01] Medium Severity: Unvalidated Contract Reference on Assignment
- **Location:** [`backend/app/services/tariff_resolution_service.py#L241-L247`](file:///d:/ColdChain360/backend/app/services/tariff_resolution_service.py#L241) and lines 620–635.
- **Issue:** When resolving via Level 1 (`CustomerTariffAssignment`), if `selected_assign.contract_id` is present, the resolver accepts the contract ID without verifying whether that contract has `status == ContractStatus.ACTIVE` or is within its `[start_date, end_date]`.
- **Impact:** An assignment referencing an expired, terminated, or draft contract attaches that contract context to the charge, potentially applying contract-level rules (such as seasonal frequency validation) from an inactive contract.
- **Recommended Action for Phase 4C.3.2.3:** Add an active-status and date-validity check when loading `contract_id` referenced by an assignment.

#### [F-TR-02] High Severity: Silent Fall-Through on Inactive or Expired Agreements
- **Location:** [`backend/app/services/tariff_resolution_service.py#L207-L350`](file:///d:/ColdChain360/backend/app/services/tariff_resolution_service.py#L207)
- **Issue:** The SQL queries for assignments and contracts filter strictly on `is_active.is_(True)` and `status == ContractStatus.ACTIVE`. If a customer previously had an assignment or contract that is now **expired or deactivated**, the query returns empty, causing the resolver to silently fall through to Level 3, 4, 5, or Level 6 (Organization Default Plan).
- **Commercial Impact:** If a customer's negotiated contract expires, billing them at standard organization rack rates without an explicit rejection or warning creates a significant dispute risk.
- **Recommended Action:** In Phase 4C.3.2.3, distinguish between *never configured* and *expired/inactive customer agreement*. If an expired customer agreement exists, raise HTTP 422 (`EXPIRED_CUSTOMER_AGREEMENT`) unless fallback to default is explicitly configured.

---

## 6. Grace-Period Authority

### 6.1 Authoritative Sources in the Model
The ColdChain360 domain models define two distinct grace concepts:
1. **`CustomerContract.free_grace_days`** (`Integer` on `customer_contracts`):
   - Contractual temporal grace period.
   - Represents the number of calendar days from receipt during which storage charges are waived (e.g. 3 days for cross-docking).
2. **`TariffRateItem.free_grace_units`** (`Numeric(12, 2)` on `tariff_rate_items`):
   - Rate-level quantity allowance.
   - Represents a free volume/quantity allowance before billing units apply.
3. **`TariffPlan`:** Does **NOT** have a grace period column.

### 6.2 Implementation Report Discrepancy
The implementation report claimed `grace_period_days` is returned on `ResolvedTariffRate`. In the actual code:
- `ResolvedTariffRate` has `free_grace_units: Optional[Decimal]` mapped directly from `TariffRateItem.free_grace_units`.
- `CustomerContract.free_grace_days` is **not** currently exposed on `ResolvedTariffRate`.

### 6.3 Rule for Storage Calculation (Phase 4C.3.2.3)
Storage charge calculation in Phase 4C.3.2.3 must enforce this exact dual-grace hierarchy:
1. **Temporal Exemption:** Check `CustomerContract.free_grace_days`. If elapsed storage days $\le \text{free\_grace\_days}$, billable storage days = 0.
2. **Quantity Exemption:** Check `TariffRateItem.free_grace_units`. If storage days $> \text{free\_grace\_days}$, subtract $\text{free\_grace\_units}$ from billable storage quantity.
3. **Operational Independence:** Grace periods apply **strictly to storage**. Handling and weighbridge charges are never waived by grace days or grace units (verified by `test_grace_period_configuration_does_not_alter_handling_rate`).

---

## 7. Seasonal Contract Validation

### 7.1 Validation Trace
In [`tariff_resolution_service.py#L620-L635`](file:///d:/ColdChain360/backend/app/services/tariff_resolution_service.py#L620):
- If `resolved_contract_id` is present, it inspects `CustomerContract.billing_frequency`.
- If `contract.billing_frequency == BillingFrequency.SEASONAL` and `charge_type == TariffChargeType.STORAGE`:
  - Enforces `selected_rate.rate_basis == BillingFrequency.SEASONAL`.
  - Rejects monthly or daily rates with HTTP 422 (`CONTRACT_RATE_MISMATCH`).

### 7.2 Finding: [F-TR-03] Low Severity: Inverse Seasonal Rate Selection
- **Issue:** While a seasonal contract cannot resolve a non-seasonal rate, the code does not prohibit a non-seasonal contract (or default customer) from resolving a seasonal rate item if such an item is present on the governing plan.
- **Recommended Action:** In Phase 4C.3.2.3, add reverse validation: non-seasonal contracts must not resolve rate items with `rate_basis == BillingFrequency.SEASONAL`.

---

## 8. Precedence & Anti-Ambiguity Verification

The 6-tier precedence hierarchy was independently audited:

| Tier | Governing Entity | Verification Status | Specificity Ranking | Ambiguity Guard |
|:---:|:---|:---:|:---|:---:|
| **1** | `CustomerTariffAssignment` | **VERIFIED** | WH+Comm > WH > Comm > Generic | HTTP 409 on tie |
| **2** | `CustomerContract` | **VERIFIED** | WH+Comm > WH > Comm > Generic | HTTP 409 on tie |
| **3** | WH + Commodity `TariffPlan` | **VERIFIED** | Exact WH & Commodity | HTTP 409 on >1 plan |
| **4** | WH-only `TariffPlan` | **VERIFIED** | Exact WH, `commodity IS NULL` | HTTP 409 on >1 plan |
| **5** | Commodity-only `TariffPlan` | **VERIFIED** | Exact Comm, `warehouse_id IS NULL` | HTTP 409 on >1 plan |
| **6** | Org Default `TariffPlan` | **VERIFIED** | `is_default == True` | HTTP 409 on >1 plan |

- **No Fallback Leakage:** Verified. Lines 544–551 guarantee that once a plan is resolved at any tier, failure to find a matching rate item for `charge_type` raises HTTP 422. It never cascades down to lower tiers.
- **Unit Compatibility:** Prohibits `RateUnit.FIXED` for `TariffChargeType.STORAGE` (HTTP 422), while permitting it for operational handling and weighbridge fees.

---

## 9. Tax and Historical Integrity

### 9.1 `ResolvedTariffRate` & `to_rate_snapshot()`
- All statutory fields (`tax_category`, `tax_rate`, `sac_code`, `currency`, `rate_amount`, `rate_basis`, `rate_unit`) are faithfully extracted without modification.
- `to_rate_snapshot()` returns a dictionary containing purely native Python types (`str`, `None`).
- **Audit Test:** Evaluated with `json.dumps(res.to_rate_snapshot())`. Result is completely JSON-serializable and deterministic.

### 9.2 Database Immutability Limitations
- `@dataclass(frozen=True)` prevents in-memory tampering during the Python request lifecycle.
- **Database Reality:** While `commercial_service.py` blocks modifying rate items linked to contracts or assignments, **default plans and warehouse plans can be modified in the database**.
- **Mandatory Billing Rule:** The billing calculation engine in Phase 4C.3.2.3 **MUST persist `rate_snapshot` directly into each `BillingChargeLine` record**. Charge calculations must rely on the persisted snapshot, never re-querying live tariff tables during invoice rendering or audit checks.

---

## 10. Test Audit & Identified Gaps

The 24 tests in [`backend/tests/test_tariff_resolution.py`](file:///d:/ColdChain360/backend/tests/test_tariff_resolution.py) provide solid coverage of the primary pathways. However, the audit identified several untested edge cases:

| Missing Test Case | Risk Addressed | Priority |
|:---|:---|:---:|
| Assignment linked to an expired contract | Verifies whether inactive contract context is rejected | Medium |
| Assignment pointing to Plan A while linked Contract points to Plan B | Confirms assignment plan strictly governs without conflict | Medium |
| Two active assignments with different specificity (WH+Comm vs Generic) | Verifies specificity bucket prioritization in practice | Medium |
| Two active contracts with different specificity | Verifies contract specificity bucket prioritization | Medium |
| Non-seasonal contract attempting to resolve seasonal rate item | Verifies reverse seasonal validation | Low |
| Assignment in Org A referencing TariffPlan in Org B | Confirms tenant isolation on foreign key references | Low |
| `json.dumps(res.to_rate_snapshot())` round-trip assertion | Explicit test for JSON serialization | Low |

---

## 11. Git and Migration Verification

- **Git Working Tree:**
  - Branch: `master`
  - Latest Commit: `b2ad25d` (`feat(billing): add commercial billing event capture`)
  - Status: Only intended Phase 4C.3 files modified/untracked. `frontend/tsconfig.tsbuildinfo` remains excluded.
  - Zero files staged; zero commits made.
- **Alembic Heads:** `012_billing_event_quantity_integrity (head)` (Confirmed no migration changes).
- **PostgreSQL 16 Status:** Port 5432 unreachable. The 23 skipped concurrency tests remain an outstanding staging verification gate.

---

## 12. Remediation Plan Before / During Phase 4C.3.2.3

To ensure bulletproof financial calculations in Phase 4C.3.2.3, the following technical actions are required:

1. **[F-TR-01 Fix]:** Validate that `CustomerContract` linked to an assignment is `ACTIVE` and date-valid before attaching `contract_id` to `ResolvedTariffRate`.
2. **[F-TR-02 Fix]:** Add an explicit check for expired customer agreements so that customers with expired contracts/assignments do not silently revert to default rates without warning.
3. **[F-TR-03 Fix]:** Prevent non-seasonal contracts from resolving `SEASONAL` rate basis items.
4. **Dual-Grace Integration:** In `calculate_storage_charges()`, implement the clear two-stage grace period:
   $$\text{Billable Days} = \max(0, \text{Storage Days} - \text{Contract.free\_grace\_days})$$
   $$\text{Billable Qty} = \max(0, \text{Closing Qty} - \text{RateItem.free\_grace\_units})$$
5. **Snapshot Persistence:** Ensure `rate_snapshot` dictionary is stored in the billing charge line for immutable historical reproducibility.
6. **Add Missing Tests:** Add the 7 identified edge-case tests to `test_tariff_resolution.py`.

