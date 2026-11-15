# Phase 4C.3.2.3.2: Storage Billing Integrity Remediation Report

**Date:** 2026-11-07  
**Subphase:** Phase 4C.3.2.3.2 (Storage Billing Integrity Remediation)  
**Previous Audit Reference:** [`docs/PHASE_4C_3_2_3_1_INDEPENDENT_STORAGE_BILLING_AUDIT.md`](file:///d:/ColdChain360/docs/PHASE_4C_3_2_3_1_INDEPENDENT_STORAGE_BILLING_AUDIT.md)  
**Engine Services Modified:**
- [`backend/app/services/outward_service.py`](file:///d:/ColdChain360/backend/app/services/outward_service.py)
- [`backend/app/services/daily_snapshot_service.py`](file:///d:/ColdChain360/backend/app/services/daily_snapshot_service.py)
- [`backend/app/services/storage_billing_service.py`](file:///d:/ColdChain360/backend/app/services/storage_billing_service.py)
- [`backend/tests/test_storage_billing.py`](file:///d:/ColdChain360/backend/tests/test_storage_billing.py)

---

## 1. Executive Summary

In response to the independent audit findings in Phase 4C.3.2.3.1 (Verdict: **REJECTED - REMEDIATION REQUIRED**), this remediation subphase (Phase 4C.3.2.3.2) resolved all 9 audit findings (**F-SB-01** through **F-SB-09**).

The engine now provides mathematical correctness, customer-level concurrency isolation, commercial contract compliance, and recalculation idempotency across all daily storage billing operations.

### Verification Summary
- **Storage Billing Suite:** 21 passed (12 baseline + 9 dedicated remediation regression tests), 0 failed.
- **Tariff Resolution Suite:** 32 passed, 0 failed.
- **Daily Storage Snapshot Suite:** 42 passed, 1 skipped (PostgreSQL concurrency container), 0 failed.
- **Full Backend Regression Suite:** **383 passed, 23 skipped, 0 failed** (completed in 355s).
- **Frontend Build:** Vite production build succeeded in 8.32s with zero TypeScript diagnostics.
- **Git Hygiene:** No staged/committed files; whitespace checks passed cleanly; `frontend/tsconfig.tsbuildinfo` excluded.

---

## 2. Item-by-Item Remediation Ledger

| Finding ID | Severity | Area | Root Defect | Remediation Applied | Verifying Test |
|---|---|---|---|---|---|
| **F-SB-01** | Medium | Grace Boundary | Returned child batches assigned `received_date = date.today()`, resetting the grace clock. | Changed `outward_service.py:1436` to `received_date=orig_batch.received_date`. Child batches inherit the inception storage date of the parent batch. | `test_fsb01_return_child_batch_inherits_received_date` |
| **F-SB-02** | **HIGH** | Minimum Storage | Anti-double-billing checked only `batch_id`, blocking shortfall on all subsequent partial dispatches. | Added `outward_dispatch_id` parameter to `calculate_min_storage_shortfall()`. Scoped anti-double-billing checks and charge-line descriptions to `(batch_id, outward_dispatch_id)`. | `test_fsb02_partial_dispatch_shortfall_independent_lines` |
| **F-SB-03** | **HIGH** | Minimum Storage | Multiplying seasonal lump-sum rate by shortfall days produced catastrophic 9x overbilling. | Enforced domain validation: seasonal plans charge lump sums upon batch arrival; minimum storage shortfall is rejected with HTTP 422 `SEASONAL_MINIMUM_STORAGE_NOT_APPLICABLE`. | `test_fsb03_seasonal_minimum_storage_shortfall_rejected` |
| **F-SB-04** | Medium | Take-or-Pay | Closing snapshots were summed across all commodities, allowing unrelated stock to net commitments. | Added commodity filter `func.lower(DailyStorageSnapshot.commodity) == contract.commodity.strip().lower()` when `contract.commodity` is specified. | `test_fsb04_take_or_pay_commodity_filtering` |
| **F-SB-05** | Medium | Take-or-Pay | Raw closing quantities across heterogeneous units (e.g., TONNE, QUINTAL, CRATES) were directly summed. | Added `convert_unit_quantity()`: converts compatible weight units (KG, QUINTAL, TONNE) using exact factors and rejects incompatible units (e.g., CRATES vs TONNE) with HTTP 422. | `test_fsb05_take_or_pay_unit_conversion_and_incompatible_rejection` |
| **F-SB-06** | **HIGH** | Charge Lines | Recalculating a draft billing run duplicated payable storage charge lines. | Enforced billing run status check (only `DRAFT` runs can calculate charges). Purged existing `DRAFT` storage lines for `billing_run_id` before inserting recalculated lines. | `test_fsb06_idempotent_recalculation_purges_draft_lines` |
| **F-SB-07** | **HIGH** | Concurrency | `DailyStorageSnapshotService` omitted customer mutex, permitting concurrent mutations during billing runs. | Integrated canonical Customer row lock (`SELECT id FROM customers ... FOR UPDATE`) in `DailyStorageSnapshotService.generate_snapshots_for_date()` and range generation. | `test_fsb07_daily_snapshot_service_acquires_customer_mutex` |
| **F-SB-08** | Medium | Quantity Grace | Daily recurring reset of quantity grace allowance lacked explicit commercial policy formalization. | Formalized in service docstrings and implementation that `free_grace_units` operates as a daily allowance / daily free tier resetting on each business date. | `test_fsb08_multi_day_quantity_grace_daily_reset_convention` |
| **F-SB-09** | Medium | Minimum Storage | Early departure shortfall formula did not credit waived temporal grace storage days. | Implemented unified grace reconciliation formula: shortfall days equals minimum billable days minus actual billable days, preserving grace benefits. | `test_fsb09_minimum_storage_reconciled_with_temporal_grace` |

---

## 3. Mathematical & Algorithmic Specifications

### 3.1. Reconciled Minimum Storage Shortfall Formula (F-SB-09)
To prevent stripping contract free grace days from customers when batches depart prior to minimum storage commitment:

$$\text{minimum\_billable\_days} = \max(0, \text{min\_storage\_days} - \text{free\_grace\_days})$$

$$\text{actual\_billable\_days} = \max(0, \text{elapsed\_storage\_days} - \text{free\_grace\_days})$$

$$\text{shortfall\_days} = \max(0, \text{minimum\_billable\_days} - \text{actual\_billable\_days})$$

$$\text{shortfall\_subtotal} = \text{departed\_quantity} \times \text{daily\_rate} \times \text{shortfall\_days}$$

#### Example Verification:
- Contract: $\text{min\_storage\_days} = 15$, $\text{free\_grace\_days} = 3 \implies \text{minimum\_billable\_days} = 12$.
- **Case 1 (Departs Day 2):** $\text{elapsed} = 2 \implies \text{actual\_billable} = 0 \implies \text{shortfall} = 12$ days. (Previously was 13 days; 1 grace day is now properly protected).
- **Case 2 (Departs Day 5):** $\text{elapsed} = 5 \implies \text{actual\_billable} = 2 \implies \text{shortfall} = 10$ days. Total billed across storage lifecycle = $2 + 10 = 12$ days.
- **Case 3 (Departs Day 15):** $\text{elapsed} = 15 \implies \text{actual\_billable} = 12 \implies \text{shortfall} = 0$ days. No shortfall line generated.

### 3.2. Take-or-Pay Normalization & Conversion (F-SB-04 & F-SB-05)
For each candidate snapshot $s$ in billing period $[P_{\text{start}}, P_{\text{end}}]$:
1. **Commodity Match:** $s.\text{commodity} = \text{contract}.\text{commodity}$ (case-insensitive) if specified.
2. **Unit Conversion:**
   $$q_s = \text{convert\_unit\_quantity}(s.\text{closing\_quantity}, s.\text{unit}, \text{contract}.\text{take\_or\_pay\_unit})$$
   - Supported conversions: Weight hierarchy ($\text{KG} \leftrightarrow \text{QUINTAL} \leftrightarrow \text{TONNE}$).
   - Incompatible conversions (e.g., $\text{BAGS} \leftrightarrow \text{TONNE}$ without configured conversion ratio) raise `HTTP 422 Unprocessable Entity`.
3. **Average Stored Quantity:**
   $$\bar{Q} = \frac{\sum_{s} q_s}{|P|}$$
4. **Shortfall:**
   $$Q_{\text{shortfall}} = \max(0, Q_{\text{min}} - \bar{Q})$$

---

## 4. Test Suite Execution & Coverage

### 4.1. Focused Storage Billing Suite (`test_storage_billing.py`)
```text
backend\tests\test_storage_billing.py .....................              [100%]
======================= 21 passed, 3 warnings in 11.63s =======================
```
1. `test_customer_mutex_acquisition_and_tenant_boundary`: PASS
2. `test_daily_storage_calculation_daily_rate_basis`: PASS
3. `test_monthly_prorata_actual_days`: PASS
4. `test_monthly_prorata_fixed_30`: PASS
5. `test_seasonal_storage_lump_sum_on_arrival_zero_thereafter`: PASS
6. `test_temporal_grace_days_waives_storage`: PASS
7. `test_quantity_grace_applied_once_to_aggregated_daily_closing`: PASS
8. `test_quantity_grace_full_coverage`: PASS
9. `test_arrival_day_billed_departure_day_excluded`: PASS
10. `test_minimum_storage_days_shortfall_calculation_and_anti_double_billing`: PASS
11. `test_take_or_pay_shortfall_calculation_and_anti_double_billing`: PASS
12. `test_historical_rate_snapshot_immutability`: PASS
13. `test_fsb01_return_child_batch_inherits_received_date`: PASS
14. `test_fsb02_partial_dispatch_shortfall_independent_lines`: PASS
15. `test_fsb03_seasonal_minimum_storage_shortfall_rejected`: PASS
16. `test_fsb04_take_or_pay_commodity_filtering`: PASS
17. `test_fsb05_take_or_pay_unit_conversion_and_incompatible_rejection`: PASS
18. `test_fsb06_idempotent_recalculation_purges_draft_lines`: PASS
19. `test_fsb07_daily_snapshot_service_acquires_customer_mutex`: PASS
20. `test_fsb08_multi_day_quantity_grace_daily_reset_convention`: PASS
21. `test_fsb09_minimum_storage_reconciled_with_temporal_grace`: PASS

### 4.2. Full Backend Regression Run
```text
383 passed, 23 skipped, 16 warnings in 355.07s (0:05:55)
```
- **0 Failures**, **0 Regressions**.
- All 23 skipped tests are PostgreSQL 16 container-dependent concurrency tests cleanly marked with `@pytest.mark.skipif`.

---

## 5. Architectural Readiness Assessment for Phase 4C.3.2.4

With the completion and verification of Phase 4C.3.2.3.2:
1. **Daily Storage Snapshots:** Protected by unified Customer row-level mutex, non-negative invariants, and finalized billing conflict guards.
2. **Tariff Resolution:** Fully deterministic six-level precedence, symmetric seasonal validation, anti-fallback isolation, and expired agreement blocking.
3. **Storage Billing Engine:** Accurately accounts for arrival/departure day conventions, dual grace boundaries, partial dispatch shortfall, commodity-isolated take-or-pay, and idempotent recalculation.

**Phase 4C.3.2.4 (Operational & Event Billing Calculation Engine)** is now architecturally unblocked, pending independent audit review and sign-off.

