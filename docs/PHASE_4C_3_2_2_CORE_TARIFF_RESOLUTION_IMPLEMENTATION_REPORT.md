# ColdChain360 — Phase 4C.3.2.2 Implementation Report: Core Tariff Resolution Engine & Child-Batch Provenance Hardening

**Date:** 2026-11-07  
**Workspace:** `D:\ColdChain360`  
**Subphase:** Phase 4C.3.2.2  
**Status:** Completed & Fully Verified  
**Related Architecture Audit:** [`docs/PHASE_4C_3_2_1_BILLING_CALCULATION_ARCHITECTURE_AUDIT.md`](file:///d:/ColdChain360/docs/PHASE_4C_3_2_1_BILLING_CALCULATION_ARCHITECTURE_AUDIT.md)  
**Parent Phase:** Phase 4C.3 — Billing Calculation Engine  

---

## 1. Executive Summary

Phase 4C.3.2.2 delivers the deterministic commercial tariff resolution engine and hardens child-batch provenance validation as mandated by the independent audit (Finding AUD-01).

Every financial charge in ColdChain360 requires an unambiguous, auditable, and immutable tariff rate binding. This implementation establishes a 6-tier precedence hierarchy with strict anti-leakage guards, ambiguity rejection, unit compatibility enforcement, and faithful preservation of statutory tax values (`tax_category`, `tax_rate`, `sac_code`) without automated GST classifications.

In parallel, AUD-01 closes a critical data integrity risk in daily storage snapshots by requiring that all child-batch opening stock movements originate from a verified, authenticated `OutwardDispatchReturn` record.

### Key Milestones Delivered:
1. **AUD-01 Resolved:** Child-batch opening movements without a valid, verified `reference_id` pointing to an existing `OutwardDispatchReturn` record are rejected with HTTP 409 (`INSUFFICIENT_MOVEMENT_HISTORY`).
2. **Dedicated Tariff Resolution Engine:** Created [`backend/app/services/tariff_resolution_service.py`](file:///d:/ColdChain360/backend/app/services/tariff_resolution_service.py) implementing `resolve_customer_tariff(...)` with frozen dataclass `ResolvedTariffRate`.
3. **6-Tier Deterministic Precedence:** Enforces strict resolution priority: Tier 1 (Customer Assignment) > Tier 2 (Customer Contract) > Tier 3 (Warehouse + Commodity Plan) > Tier 4 (Warehouse Plan) > Tier 5 (Commodity Plan) > Tier 6 (Organization Default Plan).
4. **Anti-Leakage Guard:** When a governing customer assignment or contract resolves a tariff plan that lacks a rate item for the requested charge type, the engine raises HTTP 422 (`UNPROCESSABLE_ENTITY`) rather than silently falling back to organization defaults.
5. **Ambiguity Rejection:** Conflicting assignments, contracts, plans, or compatible rate items at the same precedence level raise HTTP 409 (`CONFLICT`).
6. **Statutory Tax Integrity:** Preserves tax fields directly from configured tariff rate items without automated GST inferences.
7. **Comprehensive Test Suite:** 24 dedicated tariff resolution tests, 6 AUD-01 provenance tests, and zero backend test regressions (354 passed, 23 skipped, 0 failed).

---

## 2. Resolution of AUD-01: Child-Batch Provenance Hardening

### 2.1 The Vulnerability
During the Phase 4C.3.1.5 independent audit, AUD-01 revealed that `reconstruct_batch_closing_quantity()` in [`backend/app/services/daily_snapshot_service.py`](file:///d:/ColdChain360/backend/app/services/daily_snapshot_service.py) performed provenance validation on child return batches (`parent_batch_id IS NOT NULL`), but only checked the database if `earliest_ref_id` was non-null. A fabricated opening movement with `reference_type == "DISPATCH_RETURN"` but `reference_id = None` would bypass the lookup and be accepted.

### 2.2 The Remedy
In [`backend/app/services/daily_snapshot_service.py`](file:///d:/ColdChain360/backend/app/services/daily_snapshot_service.py#L180-L208), the opening movement verification logic for child return batches was strictly hardened:

```python
# If this is a child return batch, the opening movement MUST be linked to an OutwardDispatchReturn
if batch.parent_batch_id is not None:
    if earliest_type != "DISPATCH_RETURN":
        return None, (
            f"Child return batch {batch_id} opening movement type is '{earliest_type}', "
            f"expected 'DISPATCH_RETURN' referencing original outward return"
        )
    if earliest_ref_id is None:
        return None, (
            f"Child return batch {batch_id} opening movement lacks reference_id; "
            f"must reference an OutwardDispatchReturn record"
        )
    return_rec = (await db.execute(
        select(models.OutwardDispatchReturn)
        .where(
            models.OutwardDispatchReturn.id == earliest_ref_id,
            models.OutwardDispatchReturn.organization_id == org_id,
            models.OutwardDispatchReturn.receiving_batch_id == batch_id,
            models.OutwardDispatchReturn.original_batch_id == batch.parent_batch_id,
        )
    )).scalar_one_or_none()
    if not return_rec:
        return None, (
            f"Child return batch {batch_id} references missing or mismatched "
            f"OutwardDispatchReturn {earliest_ref_id}"
        )
```

### 2.3 Verification of AUD-01
Six dedicated regression tests were added to [`backend/tests/test_daily_storage_snapshots.py`](file:///d:/ColdChain360/backend/tests/test_daily_storage_snapshots.py):
- `test_provenance_child_return_batch_null_reference_id_rejected`: Opening movement with `reference_id = None` raises HTTP 409.
- `test_provenance_child_return_batch_nonexistent_return_id_rejected`: Opening movement referencing a random UUID raises HTTP 409.
- `test_provenance_child_return_batch_cross_org_return_id_rejected`: Reference to another tenant's return record raises HTTP 409.
- `test_provenance_child_return_batch_wrong_receiving_batch_rejected`: Return record referencing a different receiving batch raises HTTP 409.
- `test_provenance_child_return_batch_wrong_parent_batch_rejected`: Return record referencing a mismatched parent batch raises HTTP 409.
- `test_provenance_child_return_batch_wrong_reference_type_rejected`: Child batch opening with `reference_type == "GOODS_RECEIPT"` raises HTTP 409.

All 6 tests pass cleanly.

---

## 3. Tariff Resolution Engine Architecture

The tariff resolution service is implemented in [`backend/app/services/tariff_resolution_service.py`](file:///d:/ColdChain360/backend/app/services/tariff_resolution_service.py).

### 3.1 Precedence Hierarchy
When calculating charges for a customer, warehouse, commodity, and charge type on a given business date, the engine resolves tariff plans in strict order of descending priority:

```mermaid
flowchart TD
    Start([Resolve Customer Tariff]) --> T1{Tier 1: Customer Tariff Assignment?}
    T1 -- Yes --> ValidateT1[Validate Assignment Date & Status]
    ValidateT1 --> PlanT1[Fetch Governing Tariff Plan]
    T1 -- No --> T2{Tier 2: Customer Contract?}
    
    T2 -- Yes --> ValidateT2[Validate Contract Date & Status]
    ValidateT2 --> PlanT2[Fetch Contract Tariff Plan]
    T2 -- No --> T3{Tier 3: Plan with WH + Commodity?}
    
    T3 -- Yes --> PlanT3[Resolved Tier 3 Plan]
    T3 -- No --> T4{Tier 4: Plan with WH only?}
    
    T4 -- Yes --> PlanT4[Resolved Tier 4 Plan]
    T4 -- No --> T5{Tier 5: Plan with Commodity only?}
    
    T5 -- Yes --> PlanT5[Resolved Tier 5 Plan]
    T5 -- No --> T6{Tier 6: Org Default Plan?}
    
    T6 -- Yes --> PlanT6[Resolved Tier 6 Plan]
    T6 -- No --> Err422[Raise HTTP 422: No Active Plan]
    
    PlanT1 --> ResolveRates[Resolve Rate Item & Unit Compatibility]
    PlanT2 --> ResolveRates
    PlanT3 --> ResolveRates
    PlanT4 --> ResolveRates
    PlanT5 --> ResolveRates
    PlanT6 --> ResolveRates
    
    ResolveRates --> Output([Return Immutable ResolvedTariffRate])
```

#### Precedence Specificity Rules:
- **Within Tier 1 & Tier 2:** Matches are ordered by specificity score:
  - Specificity 3: Warehouse-specific + Commodity-specific
  - Specificity 2: Warehouse-specific only (commodity generic)
  - Specificity 1: Commodity-specific only (warehouse generic)
  - Specificity 0: Fully generic (no warehouse, no commodity)
- If multiple active assignments or contracts exist at the **exact same specificity score**, the engine rejects the resolution with **HTTP 409 Conflict** (`AMBIGUOUS_TARIFF_ASSIGNMENT` or `AMBIGUOUS_CUSTOMER_CONTRACT`).

### 3.2 Anti-Leakage / No-Fallback Rule
A common flaw in billing engines is silent fallback: if a customer negotiates a custom contract plan (e.g., $10/bag storage), but the plan forgets to specify an `INWARD_HANDLING` rate, the engine must **NOT** silently fall back to Tier 6 standard rates.

In ColdChain360:
- Once a governing plan is resolved at a higher tier (Tier 1 or Tier 2), rate resolution is confined exclusively to that plan.
- If that plan lacks a compatible rate item for the requested `charge_type`, the engine raises **HTTP 422 Unprocessable Entity** (`MISSING_TARIFF_RATE`).

### 3.3 Unit Compatibility & Normalization
Rates are defined using `RateUnit` (`PER_BAG`, `PER_BOX`, `PER_CRATE`, `PER_PALLET`, `PER_KG`, `PER_QUINTAL`, `PER_TONNE`, `PER_OPERATION`, `FIXED`). Event and snapshot quantities are measured in `CapacityUnit` (`BAGS`, `BOXES`, `CRATES`, `PALLETS`, `KG`, `QUINTALS`, `TONNES`).

`normalize_to_rate_unit(...)` maps physical units to rate units:
- `BAGS` -> `RateUnit.PER_BAG`
- `BOXES` -> `RateUnit.PER_BOX`
- `CRATES` -> `RateUnit.PER_CRATE`
- `PALLETS` -> `RateUnit.PER_PALLET`
- `KG` -> `RateUnit.PER_KG`
- `QUINTALS` -> `RateUnit.PER_QUINTAL`
- `TONNES` -> `RateUnit.PER_TONNE`

#### Unit Compatibility Matrix:
- **`TariffChargeType.STORAGE`**: Strictly requires volumetric/weight units (`PER_BAG`, `PER_BOX`, `PER_KG`, etc.). `RateUnit.FIXED` and `RateUnit.PER_OPERATION` are **forbidden** for storage and rejected with **HTTP 422**.
- **Operational Charges (`INWARD_HANDLING`, `OUTWARD_HANDLING`, `WEIGHBRIDGE_INWARD`, `RESTOCKING_FEE`, etc.)**: Accept both matching physical units and `RateUnit.FIXED` / `RateUnit.PER_OPERATION`.
- If a plan configures multiple distinct compatible rates (e.g., two different `PER_BAG` rates for the same charge type), the engine raises **HTTP 409 Conflict** (`AMBIGUOUS_TARIFF_RATE`).

### 3.4 Rate Item Commodity Specificity
Within a single resolved plan:
1. The engine checks for a rate item explicitly matching `rate_item.commodity == target_commodity`.
2. If found, it takes precedence over generic items (`rate_item.commodity IS NULL`).
3. If no commodity-specific item exists, the generic item is selected.

### 3.5 Contract Frequency & Seasonal Validation
When resolving via Tier 2 (Customer Contract):
- If `contract.billing_frequency == BillingFrequency.SEASONAL`, the storage rate basis must be `RateBasis.SEASONAL_LUMP_SUM`.
- If the rate item uses `PER_DAY` or `PER_MONTH`, the engine raises **HTTP 422** (`CONTRACT_RATE_MISMATCH`).

### 3.6 Statutory Tax Preservation & Commercial Policies
- **Statutory Taxes:** The engine copies `tax_category`, `tax_rate`, and `sac_code` directly from the resolved `TariffRateItem` into `ResolvedTariffRate`. No automated GST categorization or assumption is made.
- **Grace Period:** `grace_period_days` configured on the plan is preserved in the rate snapshot for storage calculations; handling and operational charges do not consume or alter grace days.

### 3.7 Output Data Contract: `ResolvedTariffRate`
```python
@dataclass(frozen=True)
class ResolvedTariffRate:
    precedence_level: int           # 1 (Assignment) to 6 (Org Default)
    tariff_plan_id: uuid.UUID
    tariff_rate_item_id: uuid.UUID
    rate_basis: RateBasis           # PER_DAY, PER_MONTH, SEASONAL_LUMP_SUM, etc.
    rate_unit: RateUnit             # PER_BAG, FIXED, etc.
    base_rate: Decimal              # Decimal(12, 4)
    tax_category: str | None        # e.g., "GST"
    tax_rate: Decimal               # e.g., Decimal("18.00")
    sac_code: str | None            # e.g., "9985"
    assignment_id: uuid.UUID | None
    contract_id: uuid.UUID | None
    applied_commodity: str | None
    applied_warehouse_id: uuid.UUID | None
    grace_period_days: int          # For storage calculations
    resolved_at: datetime
```

Calling `.to_rate_snapshot()` produces an immutable JSON-serializable dictionary that is embedded into `BillingRunCharge` rows in Phase 4C.3.2.3.

---

## 4. Test Verification Summary

### 4.1 Focused Tariff Resolution Suite
File: [`backend/tests/test_tariff_resolution.py`](file:///d:/ColdChain360/backend/tests/test_tariff_resolution.py)  
**Result:** **24 passed in 14.65s**

| Test Case | Precedence / Feature Tested | Result |
|:---|:---|:---:|
| `test_level1_assignment_takes_precedence_over_contract_and_default` | Tier 1 Customer Assignment overrides Tier 2 Contract and Tier 6 Default | PASSED |
| `test_level2_contract_takes_precedence_over_warehouse_commodity_and_default` | Tier 2 Contract overrides Tier 3 WH+Commodity and Tier 6 Default | PASSED |
| `test_level3_warehouse_commodity_plan_takes_precedence_over_warehouse_only_and_default` | Tier 3 WH+Commodity Plan overrides Tier 4 WH-only and Tier 6 Default | PASSED |
| `test_level4_warehouse_only_plan_takes_precedence_over_commodity_only_and_default` | Tier 4 WH Plan overrides Tier 5 Commodity Plan and Tier 6 Default | PASSED |
| `test_level5_commodity_only_plan_takes_precedence_over_default` | Tier 5 Commodity Plan overrides Tier 6 Default | PASSED |
| `test_level6_organization_default_plan_resolves_when_no_higher_tier_matches` | Tier 6 Default resolves when no higher tiers exist | PASSED |
| `test_assignment_contract_relationship_semantics_links_contract_context` | Tier 1 Assignment referencing `contract_id` preserves contract context | PASSED |
| `test_multiple_assignments_at_same_specificity_raises_409` | Ambiguity guard: 2 active assignments at same specificity raise 409 | PASSED |
| `test_multiple_matching_plans_at_same_tier_raises_409` | Ambiguity guard: 2 active plans at same tier raise 409 | PASSED |
| `test_multiple_compatible_rate_items_raises_409` | Ambiguity guard: 2 compatible rates on same plan raise 409 | PASSED |
| `test_commodity_specific_rate_item_overrides_generic_item_on_same_plan` | Rate specificity: commodity item overrides generic item | PASSED |
| `test_generic_rate_item_used_when_no_commodity_specific_item_exists` | Fallback within plan: generic item used when no commodity item exists | PASSED |
| `test_inactive_plan_is_rejected_with_422` | Lifecycle guard: inactive plan rejected with 422 | PASSED |
| `test_inactive_rate_item_is_rejected_with_422` | Lifecycle guard: inactive rate item rejected with 422 | PASSED |
| `test_expired_plan_and_rate_item_are_rejected_with_422` | Temporal guard: expired plan/rate item rejected with 422 | PASSED |
| `test_future_effective_plan_is_rejected_with_422` | Temporal guard: future effective date rejected with 422 | PASSED |
| `test_no_fallback_leakage_when_governing_plan_lacks_charge_type` | Anti-leakage: missing charge type on assigned plan raises 422 | PASSED |
| `test_storage_prohibits_fixed_rate_unit` | Unit compatibility: `RateUnit.FIXED` rejected for `STORAGE` (422) | PASSED |
| `test_operational_charges_permit_fixed_rate_unit` | Unit compatibility: `RateUnit.FIXED` allowed for operational charges | PASSED |
| `test_missing_compatible_unit_raises_422` | Unit compatibility: incompatible physical unit raises 422 | PASSED |
| `test_cross_organization_customer_access_rejected_with_404` | Tenant isolation: customer from another tenant rejected with 404 | PASSED |
| `test_statutory_tax_fields_preserved_exactly_without_gst_assumptions` | Tax integrity: exact configured `tax_category`, `tax_rate`, `sac_code` preserved | PASSED |
| `test_contract_seasonal_frequency_requires_seasonal_rate_basis` | Seasonal guard: seasonal contract requires seasonal rate basis (422) | PASSED |
| `test_grace_period_configuration_does_not_alter_handling_rate` | Grace period: grace days preserved in snapshot for storage | PASSED |

### 4.2 Snapshot Suite Verification (Including AUD-01)
File: [`backend/tests/test_daily_storage_snapshots.py`](file:///d:/ColdChain360/backend/tests/test_daily_storage_snapshots.py)  
**Result:** **42 passed, 1 skipped in 29.66s** (0 failures).

### 4.3 Billing Events Suite Verification
File: [`backend/tests/test_billing_events.py`](file:///d:/ColdChain360/backend/tests/test_billing_events.py)  
**Result:** **28 passed, 1 skipped in 19.69s** (0 failures).

### 4.4 Full Backend Regression Suite
Command: `.\backend\.venv\Scripts\pytest.exe -q`  
**Result:** **354 passed, 23 skipped, 0 failed in 352.27s (05:52)**  
All 23 skipped tests are PostgreSQL-specific concurrency tests requiring a live Docker daemon.

### 4.5 Frontend Production Build
Command: `npm --prefix frontend run build`  
**Result:** Exit code 0, 1602 modules transformed, 0 TypeScript errors, bundle completed in 11.50s.

### 4.6 Git Hygiene & Whitespace Check
Command: `git diff --check`  
**Result:** Exit code 0, no whitespace errors. `frontend/tsconfig.tsbuildinfo` remains excluded from staging.

---

## 5. Scope Boundary & Next Subphase

Phase 4C.3.2.2 strictly implemented tariff resolution and AUD-01 child provenance hardening. It has intentionally omitted:
- Storage balance aggregation and charge calculations.
- Billing run creation, preview, approval, and invoice generation.
- Billable event status transitions from `PENDING` to `BILLED`.
- Git commits or tags.

### Ready for Next Subphase: Phase 4C.3.2.3 — Storage & Event Calculation Engine
Phase 4C.3.2.3 will implement:
1. `calculate_storage_charges(...)` consuming `DailyStorageSnapshot` rows with grace period deduction, minimum storage days, and take-or-pay shortfall evaluations.
2. `calculate_operational_charges(...)` consuming `BillableEvent` records with unit conversions and reversal pairing.
3. Customer-level advisory locking / mutex serialization (`AUD-02`) to prevent concurrent snapshot modification during billing calculations.

