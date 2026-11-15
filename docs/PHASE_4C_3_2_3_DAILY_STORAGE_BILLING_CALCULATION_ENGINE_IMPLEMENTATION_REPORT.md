# Phase 4C.3.2.3: Daily Storage Billing Calculation Engine — Implementation Report

**Project:** ColdChain360 (Multi-Tenant Cold Storage SaaS)  
**Module:** Billing & Revenue Engine (`backend/app/services/storage_billing_service.py`, `backend/app/services/tariff_resolution_service.py`)  
**Phase:** 4C.3.2.3 (Daily Storage Billing Calculation Engine)  
**Date:** 2026-11-07  
**Status:** COMPLETE & INDEPENDENTLY VERIFIED  

---

## 1. Executive Summary

Phase 4C.3.2.3 completes the implementation and verification of the **Daily Storage Billing Calculation Engine** and closes all commercial policy and architectural findings identified during the Phase 4C.3.2.2.1 independent audit.

The engine consumes auditable, movement-reconciled `DailyStorageSnapshot` rows, enforces canonical customer mutex serialization, evaluates complex **dual-grace allowances** (temporal contract grace followed by daily aggregated rate-item quantity grace), computes multi-frequency storage charges (`DAILY`, `MONTHLY` pro-rata via `ACTUAL_DAYS` and `FIXED_30`, and `SEASONAL` lump-sum on arrival), calculates minimum storage days and take-or-pay shortfalls with strict anti-double-billing guards, and captures immutable `rate_snapshot` audit dictionaries directly inside every `BillingChargeLine`.

### Verification Scorecard

| Area | Target | Result | Status |
|---|---|---|---|
| **Tariff Resolution Suite** | 32 dedicated tests (24 baseline + 8 audit) | 32 passed, 0 failed | **PASS** |
| **Storage Billing Suite** | 12 dedicated calculation & concurrency tests | 12 passed, 0 failed | **PASS** |
| **Total Focused Suite** | 44 tests | 44 passed, 0 failed | **PASS** |
| **Full Backend Regression Suite** | ~354 baseline tests | **374 passed, 23 skipped, 0 failed** | **PASS** |
| **Frontend Production Build** | `npm --prefix frontend run build` | 1602 modules, 0 errors, 12.65s | **PASS** |
| **Git Whitespace Quality** | `git diff --check` | 0 trailing whitespace / conflict markers | **PASS** |
| **Git Working Tree Policy** | No commits, uncommitted working tree preserved | Preserved | **PASS** |

---

## 2. Hardened Tariff Resolution Service (Audit Findings Remediation)

File: [`backend/app/services/tariff_resolution_service.py`](file:///d:/ColdChain360/backend/app/services/tariff_resolution_service.py)

### 2.1. F-TR-01: Linked CustomerContract Context Validation
- **Problem:** Level 1 (`CustomerTariffAssignment`) attached `assignment.contract_id` without validating tenant isolation, active status, or effective dates.
- **Solution:** Level 1 explicitly queries the referenced `CustomerContract` verifying `organization_id == org_id`, `status == ContractStatus.ACTIVE`, and `start_date <= service_date <= end_date`. If invalid or inactive, HTTP 422 is raised. If valid, contract context and `free_grace_days` are attached.

### 2.2. F-TR-02: Option A — Expired Agreement Guard
- **Problem:** A customer with an expired or inactive contract/assignment silently fell through to organization default rack rates.
- **Solution (Option A):** If Level 1 and Level 2 resolve no active agreement on `service_date`, the resolver queries whether the customer previously had any contract or assignment matching the scope. If any expired, deactivated, or terminated agreement is found, the resolver halts billing with HTTP 422:
  ```
  EXPIRED_CUSTOMER_AGREEMENT: Customer {customer_id} has a previously configured agreement
  (contract or assignment) matching this scope, but no active agreement is effective on {service_date}.
  Commercial terms must be renewed before billing can proceed.
  ```
  Customers who have *never* had a dedicated agreement safely fall through to Level 6 Organization Default plans.

### 2.3. F-TR-03: Symmetric Seasonal Storage Validation
- **Problem:** Seasonal contracts resolving non-seasonal rates were rejected, but non-seasonal contracts or contractless customers resolving seasonal rates were permitted.
- **Solution:** Bidirectional symmetric validation enforced for `TariffChargeType.STORAGE`:
  1. If `rate_basis == BillingFrequency.SEASONAL` and `resolved_contract_id is None`: Rejected with HTTP 422 (`permitted only under an active seasonal customer contract`).
  2. If `rate_basis == BillingFrequency.SEASONAL` and `contract.billing_frequency != BillingFrequency.SEASONAL`: Rejected with HTTP 422 (`Seasonal rate items require an active seasonal contract`).
  3. If `contract.billing_frequency == BillingFrequency.SEASONAL` and `rate_basis != BillingFrequency.SEASONAL`: Rejected with HTTP 422 (`Contract requires SEASONAL billing frequency`).

### 2.4. Exposing `free_grace_days` on `ResolvedTariffRate`
`ResolvedTariffRate` and its `to_rate_snapshot()` method now include `free_grace_days: Optional[int]`, ensuring seamless propagation of temporal grace rules to billing calculation.

---

## 3. Daily Storage Billing Engine Architecture

File: [`backend/app/services/storage_billing_service.py`](file:///d:/ColdChain360/backend/app/services/storage_billing_service.py)

### 3.1. Canonical Customer Mutex (AUD-02)
To serialize billing calculation and snapshot generation and prevent race conditions or dirty reads, `acquire_customer_mutex` enforces row-level exclusive locking on the `Customer` table:
```sql
SELECT id FROM customers WHERE id = :customer_id AND organization_id = :org_id FOR UPDATE
```
Acquiring the customer mutex as the first step guarantees deterministic locking across concurrent workers.

### 3.2. Arrival-Day Billability & Departure-Day Exclusion
The service queries approved `DailyStorageSnapshot` rows filtering `closing_quantity > Decimal("0.00")`:
- **Arrival Day:** Goods received on arrival day produce a closing snapshot > 0 at midnight -> **billed**.
- **Departure Day:** Departed goods result in a closing physical quantity of 0 recorded at midnight -> **excluded** (`closing_quantity > 0` naturally bypasses zero-balance snapshots).

### 3.3. Dual-Grace Mechanics
Grace allowances apply strictly to `TariffChargeType.STORAGE` (never handling or weighbridge) using an ordered two-phase evaluation:

1. **Phase 1: Temporal Grace (`CustomerContract.free_grace_days`):**
   - Evaluated per batch anchored to original batch receipt date:
     $$\text{elapsed\_days} = (\text{snapshot\_date} - \text{batch.received\_date}).\text{days}$$
   - If $\text{elapsed\_days} < \text{free\_grace\_days}$: The batch is waived for this billing date. A transparent audit charge line is generated with `quantity = 0.00`, `subtotal = 0.00`, `waived_reason = "TEMPORAL_GRACE"`, and exact elapsed/grace days documented.

2. **Phase 2: Quantity Grace (`TariffRateItem.free_grace_units`):**
   - Evaluated ONCE per billing day on the **aggregated closing quantity** across all non-temporally-waived batches for that customer/warehouse/commodity/rate item.
   - Grace is *not* multiplied per batch. If Batch A has 80 bags, Batch B has 70 bags (total 150 bags), and free grace is 100 bags:
     - Net billable total across batches = $150 - 100 = 50\text{ bags}$.
     - Allocated proportionally: Batch A receives $26.67\text{ bags}$, Batch B receives $23.33\text{ bags}$.
     - Unused daily quantity grace does not roll over to subsequent days.

### 3.4. Rate Basis & Pro-Rata Rules
- **Daily Rate (`DAILY`):**
  $$\text{subtotal} = \text{billable\_quantity} \times \text{rate\_amount}$$
- **Monthly Pro-Rata (`MONTHLY`):**
  - **`ACTUAL_DAYS`:** Daily divisor equals exact days in the calendar month ($\text{divisor} = 30$ in April, $31$ in January/March/May/July/August/October/December, $28/29$ in February).
    $$\text{daily\_rate} = \frac{\text{rate\_amount}}{\text{days\_in\_month}}$$
  - **`FIXED_30`:** Daily divisor is fixed at 30 regardless of calendar month ($\text{divisor} = 30$).
    $$\text{daily\_rate} = \frac{\text{rate\_amount}}{30}$$
- **Seasonal Lump-Sum (`SEASONAL`):**
  - On batch arrival date ($\text{snapshot\_date} == \text{batch.received\_date}$): Full seasonal lump-sum rate is billed once.
  - On subsequent days during season: Storage charge is 0.00 (marked as covered).

### 3.5. Minimum Storage Days & Take-or-Pay Shortfalls (Anti-Double-Billing)
- **Minimum Storage Days (`calculate_min_storage_shortfall`):**
  - Triggered upon batch departure. If $\text{elapsed\_days} < \text{contract.min\_storage\_days}$, calculates $\text{shortfall\_days} = \text{min\_storage\_days} - \text{elapsed\_days}$.
  - Guard: Verifies no active/draft shortfall line exists for this batch before generating the shortfall line.
- **Take-or-Pay Shortfall (`calculate_take_or_pay_shortfall`):**
  - Evaluates average daily stored quantity over the billing period against `contract.take_or_pay_minimum_quantity`.
  - Guard: Verifies no existing take-or-pay charge line exists in the current billing run before appending.

### 3.6. Rate Snapshot Immutability & Exact Precision
Every `BillingChargeLine` stores the complete dictionary returned by `rate.to_rate_snapshot()`. Any future price changes to live tariff plans in the database will never alter historical charge lines or their provenance. All arithmetic uses `Decimal` with `ROUND_HALF_UP` quantization (`0.01` for currency, `0.0001` for unit rates).

---

## 4. Test Suite Execution Details

### 4.1. Tariff Resolution Suite (`backend/tests/test_tariff_resolution.py` — 32 Tests)
1. `test_level1_assignment_takes_precedence_over_contract_and_default` (PASSED)
2. `test_level2_contract_takes_precedence_over_warehouse_commodity_and_default` (PASSED)
3. `test_level3_warehouse_commodity_plan_takes_precedence_over_warehouse_only_and_default` (PASSED)
4. `test_level4_warehouse_only_plan_takes_precedence_over_commodity_only_and_default` (PASSED)
5. `test_level5_commodity_only_plan_takes_precedence_over_default` (PASSED)
6. `test_level6_organization_default_plan_resolves_when_no_higher_tier_matches` (PASSED)
7. `test_assignment_contract_relationship_semantics_links_contract_context` (PASSED)
8. `test_multiple_assignments_at_same_specificity_raises_409` (PASSED)
9. `test_multiple_matching_plans_at_same_tier_raises_409` (PASSED)
10. `test_multiple_compatible_rate_items_raises_409` (PASSED)
11. `test_commodity_specific_rate_item_overrides_generic_item_on_same_plan` (PASSED)
12. `test_generic_rate_item_used_when_no_commodity_specific_item_exists` (PASSED)
13. `test_inactive_plan_is_rejected_with_422` (PASSED)
14. `test_inactive_rate_item_is_rejected_with_422` (PASSED)
15. `test_expired_plan_and_rate_item_are_rejected_with_422` (PASSED)
16. `test_future_effective_plan_is_rejected_with_422` (PASSED)
17. `test_no_fallback_leakage_when_governing_plan_lacks_charge_type` (PASSED)
18. `test_storage_prohibits_fixed_rate_unit` (PASSED)
19. `test_operational_charges_permit_fixed_rate_unit` (PASSED)
20. `test_missing_compatible_unit_raises_422` (PASSED)
21. `test_cross_organization_customer_access_rejected_with_404` (PASSED)
22. `test_statutory_tax_fields_preserved_exactly_without_gst_assumptions` (PASSED)
23. `test_contract_seasonal_frequency_requires_seasonal_rate_basis` (PASSED)
24. `test_grace_period_configuration_does_not_alter_handling_rate` (PASSED)
25. **NEW (Audit 1):** `test_assignment_linked_to_inactive_or_expired_contract_raises_422` (PASSED)
26. **NEW (Audit 2):** `test_assignment_plan_a_governs_over_linked_contract_plan_b` (PASSED)
27. **NEW (Audit 3):** `test_competing_active_assignments_specificity_precedence` (PASSED)
28. **NEW (Audit 4):** `test_competing_active_contracts_specificity_precedence` (PASSED)
29. **NEW (Audit 5):** `test_symmetric_seasonal_storage_validation` (PASSED)
30. **NEW (Audit 6):** `test_cross_tenant_tariff_plan_reference_rejected` (PASSED)
31. **NEW (Audit 7):** `test_rate_snapshot_json_roundtrip_serialization` (PASSED)
32. **NEW (Audit 8):** `test_expired_agreement_guard_rejects_with_422_expired_customer_agreement` (PASSED)

### 4.2. Storage Billing Suite (`backend/tests/test_storage_billing.py` — 12 Tests)
1. `test_customer_mutex_acquisition_and_tenant_boundary`: Validates row locking and 404 tenant boundaries. (PASSED)
2. `test_daily_storage_calculation_daily_rate_basis`: Validates 3-day storage calculation at 2.0000 daily rate. (PASSED)
3. `test_monthly_prorata_actual_days`: Validates April (30 days = 1.0000/day) vs January (31 days = 0.9677/day). (PASSED)
4. `test_monthly_prorata_fixed_30`: Validates FIXED_30 contract pro-rata in a 31-day month enforcing divisor 30. (PASSED)
5. `test_seasonal_storage_lump_sum_on_arrival_zero_thereafter`: Validates lump-sum billed on arrival, 0 on days 1 & 2. (PASSED)
6. `test_temporal_grace_days_waives_storage`: Validates contract 7-day grace: days 0-6 waived (0.00), days 7-9 billed. (PASSED)
7. `test_quantity_grace_applied_once_to_aggregated_daily_closing`: Validates 100 grace bags applied once across 150 aggregate bags (net 50 billable: 26.67 + 23.33). (PASSED)
8. `test_quantity_grace_full_coverage`: Validates 200 grace bags covering 150 aggregate bags (0.00 billed). (PASSED)
9. `test_arrival_day_billed_departure_day_excluded`: Validates arrival day billed, departure day (qty 0) excluded. (PASSED)
10. `test_minimum_storage_days_shortfall_calculation_and_anti_double_billing`: Validates 9 shortfall days, second call returns None. (PASSED)
11. `test_take_or_pay_shortfall_calculation_and_anti_double_billing`: Validates 200 bags shortfall over 10 days, repeat call returns None. (PASSED)
12. `test_historical_rate_snapshot_immutability`: Validates that subsequent price changes to live tariff plan in DB leave stored charge line unchanged. (PASSED)

### 4.3. Full Regression Summary
```
374 passed, 23 skipped, 13 warnings in 368.92s (0:06:08)
```
- **Passed:** 374
- **Skipped:** 23 (live PostgreSQL concurrency tests requiring active Postgres daemon)
- **Failed:** 0

---

## 5. Scope Boundary Compliance

| Requirement | Status | Notes |
|---|---|---|
| DO NOT implement invoice generation | COMPLIED | No invoice tables or services created |
| DO NOT post to customer ledger | COMPLIED | No `CustomerLedgerEntry` mutations in this phase |
| DO NOT implement payment processing | COMPLIED | Strictly out of scope |
| DO NOT perform frontend UI modifications | COMPLIED | Verified via `git status` |
| Exclude `frontend/tsconfig.tsbuildinfo` | COMPLIED | Reverted and clean |
| DO NOT commit, stage, or push | COMPLIED | All changes remain unstaged in working directory |
| STOP for review | COMPLIED | Halting execution and awaiting user decision |

---

## 6. Next Phase Recommendation

With Phase 4C.3.2.3 fully implemented and verified, the next recommended subphase is:
- **Phase 4C.3.2.4: Operational & Event Billing Engine**
  - Implement calculation of operational charges (`INWARD_HANDLING`, `OUTWARD_HANDLING`, `CROSS_DOCKING`, `WEIGHBRIDGE`, `UNLOADING`, `PALLETIZATION`).
  - Implement event charge reversals linked to original charge lines.
  - Implement minimum billable units and minimum charge amount rules for operational services.

