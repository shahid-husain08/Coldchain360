# Phase 4B.1 Audit Report — Commercial Foundation Security & Integrity Audit

**Audit Date:** 2026-11-06
**Auditor:** Senior Backend Architect, PostgreSQL Specialist & Financial Data Integrity Auditor
**Audit Scope:** Read-only inspection of Phase 4B Commercial Foundations (Tariffs, Contracts, Tax Profiles, Effective-Dated Assignments)
**Git Checkpoint Analyzed:** `88d48c4` (Working tree uncommitted, no unapproved commits or pushes)
**Final Audit Verdict:** `APPROVED WITH DOCUMENTED LIMITATIONS`

---

## 1. Executive Summary

A comprehensive, read-only security and integrity audit of Phase 4B (Customer Tariff Plans & Commercial Contracts) was conducted across the ColdChain360 codebase. The audit inspected:
- Database models (`backend/app/models/commercial.py`, `organization.py`, `customer.py`, `enums.py`).
- Alembic migration `010_commercial_tariffs_contracts` and migration history.
- Service implementations (`backend/app/services/commercial_service.py`).
- API routers (`backend/app/api/v1/endpoints/tariffs.py`, `contracts.py`, `customer_tariff_assignments.py`, `organization.py`, `customers.py`).
- Pydantic schemas (`backend/app/schemas/commercial.py`).
- Tax & statutory utilities (`backend/app/utils/tax.py`).
- Automated test suites (`backend/tests/test_commercial.py` and the full regression suite).

The audit confirms that the core architectural mandates established in Phase 4A have been faithfully laid down:
1. Commercial rules, rates, contracts, and tax profiles are strictly separated from physical inventory and booking allocations.
2. High precision (`Numeric(12, 4)`) is used for storage rate storage to prevent rounding truncation during daily pro-rata accumulation.
3. Database-level multitenancy is enforced by composite foreign keys referencing `[organization_id, id]` on all parent entities.
4. Migration 010 chains linearly from `009_reporting_indexes` and upgrades/downgrades cleanly.
5. All 260 backend tests pass (253 existing platform tests + 7 commercial tests; 20 skipped are the documented live PostgreSQL tests).
6. Frontend production build succeeds cleanly (built in 12.30s).

The audit identified three High-severity issues, four Medium-severity issues, and three Low-severity issues that require resolution in Phase 4B.2 prior to proceeding to Phase 4C (Billable Events Calculation).

---

## 2. Git & Migration Integrity

### 2.1 Git State
- **Branch:** `master`
- **Current HEAD:** `88d48c4 feat(frontend): add reporting dashboard and report screens`
- **Modified files:**
  - `backend/app/api/v1/api.py`
  - `backend/app/api/v1/endpoints/customers.py`
  - `backend/app/models/__init__.py`
  - `backend/app/models/customer.py`
  - `backend/app/models/enums.py`
  - `backend/app/models/organization.py`
  - `backend/app/schemas/__init__.py`
- **Untracked files:**
  - `backend/alembic/versions/2026_03_03_0010-010_commercial_tariffs_contracts.py`
  - `backend/app/api/v1/endpoints/contracts.py`
  - `backend/app/api/v1/endpoints/customer_tariff_assignments.py`
  - `backend/app/api/v1/endpoints/organization.py`
  - `backend/app/api/v1/endpoints/tariffs.py`
  - `backend/app/models/commercial.py`
  - `backend/app/schemas/commercial.py`
  - `backend/app/services/commercial_service.py`
  - `backend/app/utils/tax.py`
  - `backend/tests/test_commercial.py`
  - `docs/PHASE_3E_3_INTEGRATION_AUDIT.md`
  - `docs/PHASE_4A_BILLING_ARCHITECTURE_AUDIT.md`
  - `docs/PHASE_4B_IMPLEMENTATION_REPORT.md`
- **Generated build artifacts:** `frontend/tsconfig.tsbuildinfo` was checked out and kept clean.

### 2.2 Alembic Migration Integrity
- **Revision History:**
  `009_reporting_indexes -> 010_commercial_tariffs_contracts (head)`
  Verified via `alembic history`. The migration chain is strictly linear with no branching or head conflicts.
- **Upgrade/Downgrade Analysis:**
  - `upgrade()`: Adds nullable columns to `organizations`, adds nullable columns + `credit_period_days` (server default 15) to `customers`. Existing customer and organization rows remain completely valid. Creates 4 new tables: `tariff_plans`, `tariff_rate_items`, `customer_contracts`, `customer_tariff_assignments`. All composite foreign keys, unique constraints, check constraints, and performance indexes are defined.
  - `downgrade()`: Drops tables and added columns in reverse dependency order: `customer_tariff_assignments` -> `customer_contracts` -> `tariff_rate_items` -> `tariff_plans` -> customer columns -> organization columns.
  - **Verdict:** Migration 010 is structurally sound, safe for existing data, and completely reversible.

---

## 3. Findings & Detailed Analysis

### 3.1 High-Severity Findings

#### [H-1] Concurrency Race Condition in Tariff Assignment Overlap Prevention
- **Severity:** High
- **Component:** `backend/app/services/commercial_service.py` (`check_tariff_assignment_overlap`, `create_customer_tariff_assignment`, `update_customer_tariff_assignment`)
- **Observed Behavior:** Overlap validation is executed purely in application Python via an unlocked `SELECT ... WHERE ...` query. Under standard PostgreSQL `READ COMMITTED` isolation, there is no database-level constraint (e.g. GiST exclusion constraint on date ranges) or transaction row lock on the customer.
- **Risk:** Two simultaneous HTTP requests attempting to create overlapping active assignments for the same customer, warehouse, and commodity scope can both execute `check_tariff_assignment_overlap()` simultaneously, both find 0 conflicting rows, and both execute `INSERT INTO customer_tariff_assignments`. Both transactions commit successfully, violating interval exclusivity.
- **Recommended Correction:** In `create_customer_tariff_assignment` and `update_customer_tariff_assignment`, acquire a pessimistic lock on the parent customer record:
  ```python
  await db.execute(
      select(Customer.id)
      .where(Customer.organization_id == org_id, Customer.id == data.customer_id)
      .with_for_update()
  )
  ```
  This serializes concurrent assignment operations for the same customer, guaranteeing that the second transaction waits for the first to commit before evaluating `check_tariff_assignment_overlap()`. For PostgreSQL defense-in-depth, configure a GiST exclusion constraint on `daterange(effective_from, coalesce(effective_to, 'infinity'::date), '[]')` when PostgreSQL is provisioned.

---

#### [H-2] Silent Historical Rate Mutation via Rate Item In-Place PATCH
- **Severity:** High
- **Component:** `backend/app/services/commercial_service.py` (`update_tariff_rate_item`), `backend/app/api/v1/endpoints/tariffs.py` (`update_tariff_rate_item_endpoint`)
- **Observed Behavior:** The endpoint `PATCH /tariffs/{tariff_id}/rate-items/{item_id}` allows modifying `rate_amount`, `rate_unit`, `tax_category`, and `tax_rate` in-place. The service executes `setattr(item, field, value)` without checking whether the `TariffPlan` is referenced by active or approved `CustomerContract` records, active `CustomerTariffAssignment` records, or historical billing events.
- **Risk:** Modifying a rate item in-place silently rewrites commercial rates for all existing and past customer contracts bound to that tariff plan. Historical contract rates cannot be audited or reconstructed.
- **Recommended Correction:**
  1. Enforce immutability: When `update_tariff_rate_item` is called, check if the tariff plan has any associated contracts (`select(CustomerContract.id).where(CustomerContract.tariff_plan_id == tariff_id)`). If associated contracts exist, reject the update with `409 Conflict` (requiring the operator to create a new `TariffPlan` or a new rate item with distinct `effective_from`/`effective_to` dates).
  2. Alternatively, prevent modifying `rate_amount` on active items and require rate adjustments to be effective-dated.

---

#### [H-3] Missing Contract State Machine Guards & In-Place Mutation of Active Contracts
- **Severity:** High
- **Component:** `backend/app/services/commercial_service.py` (`update_customer_contract`), `backend/app/schemas/commercial.py` (`CustomerContractUpdate`)
- **Observed Behavior:** `update_customer_contract` allows updating any field (`tariff_plan_id`, `start_date`, `end_date`, `take_or_pay_minimum_quantity`, `billing_frequency`, `pro_rata_basis`) regardless of whether the contract is currently in `ACTIVE`, `EXPIRED`, or `TERMINATED` status. Furthermore, there is no state-machine validation: a `TERMINATED` or `EXPIRED` contract can be silently reverted to `ACTIVE` or `DRAFT` via PATCH.
- **Risk:** Once a commercial contract has been approved to `ACTIVE` by management, commercial terms can be unilaterally changed without a formal amendment or audit log. Terminated contracts can be resurrected without re-approval.
- **Recommended Correction:**
  1. Implement a state-machine transition guard in `update_customer_contract`:
     - Allowed transitions: `DRAFT -> ACTIVE`, `ACTIVE -> EXPIRED`, `ACTIVE -> TERMINATED`.
     - Disallowed transitions: `TERMINATED -> ANY`, `EXPIRED -> ANY`.
  2. When a contract is `ACTIVE`, prohibit modifying core commercial terms (`tariff_plan_id`, `customer_id`, `start_date`, `billing_frequency`, `pro_rata_basis`, `take_or_pay_minimum_quantity`, `take_or_pay_unit`). Allow modifying only non-commercial operational fields (e.g. `end_date`, `notes`) or require contract amendment versioning.

---

### 3.2 Medium-Severity Findings

#### [M-1] Partial PATCH Tax Profile Updates Can Desynchronize GSTIN, PAN, and State Code
- **Severity:** Medium
- **Component:** `backend/app/schemas/commercial.py` (`OrganizationBillingProfileUpdate`, `CustomerBillingProfileUpdate`), `backend/app/services/commercial_service.py` (`update_organization_billing_profile`, `update_customer_billing_profile`)
- **Observed Behavior:** Pydantic model validator `validate_tax_fields` only inspects fields present in the PATCH request body. If an existing record in the database has `gstin = "27AAPFU0939F1ZV"` (Maharashtra, state code 27), and an operator sends `PATCH {"state_code": "29"}` (Karnataka), the Pydantic validator passes because `self.gstin` is `None`. The service then updates `state_code` in the database, resulting in a database row with `gstin = "27..."` and `state_code = "29"`.
- **Risk:** Data corruption of statutory tax profiles where GSTIN prefix no longer matches the entity's recorded state code or PAN.
- **Recommended Correction:** In the service layer (`update_organization_billing_profile` and `update_customer_billing_profile`), merge the incoming payload with existing database values before running `derive_and_validate_tax_profile(merged_gstin, merged_pan, merged_state)`.

---

#### [M-2] Unmasked Bank Account Number Exposure to Warehouse Managers
- **Severity:** Medium
- **Component:** `backend/app/schemas/commercial.py` (`OrganizationBillingProfileRead`), `backend/app/api/v1/endpoints/organization.py` (`get_org_billing_profile`)
- **Observed Behavior:** The endpoint `GET /api/v1/organization/billing-profile` is accessible to `WAREHOUSE_MANAGER`. The returned schema `OrganizationBillingProfileRead` includes the full, plaintext `bank_account_number`.
- **Risk:** Warehouse operations personnel can inspect full corporate bank account credentials when only billing/executive leadership (`OWNER`) requires full account number visibility.
- **Recommended Correction:** Mask `bank_account_number` (e.g., `••••••••1234`) in the response when requested by `WAREHOUSE_MANAGER`, or restrict banking details to `OWNER`.

---

#### [M-3] Unrestricted Contract and Assignment Binding to Inactive Tariff Plans
- **Severity:** Medium
- **Component:** `backend/app/services/commercial_service.py` (`create_customer_contract`, `create_customer_tariff_assignment`)
- **Observed Behavior:** When creating a `CustomerContract` or `CustomerTariffAssignment`, the service checks that `TariffPlan.id` exists in the organization, but does not check `TariffPlan.is_active == True`. It also does not verify that contract start dates or assignment effective dates fall within the plan's `[effective_from, effective_to]` window.
- **Risk:** Deprecated, soft-deactivated, or future-dated tariff plans can be inadvertently attached to new contracts or active customer assignments.
- **Recommended Correction:** In `create_customer_contract` and `create_customer_tariff_assignment`, assert `plan.is_active is True` and validate that the contract/assignment effective dates fall within the tariff plan's validity period.

---

#### [M-4] Internal Notes Exposed to External Customers in Contract & Assignment Read Schemas
- **Severity:** Medium
- **Component:** `backend/app/schemas/commercial.py` (`CustomerContractRead`, `CustomerTariffAssignmentRead`), endpoints in `contracts.py` & `customer_tariff_assignments.py`
- **Observed Behavior:** Both `CustomerContractRead` and `CustomerTariffAssignmentRead` include the `notes` field. Customers reading their own contracts (`GET /contracts/{id}`) or assignments (`GET /customer-tariff-assignments/{id}`) receive `notes`.
- **Risk:** Internal commercial remarks, margin discussions, or credit evaluations entered into `notes` by warehouse managers or owners are exposed to external customer users.
- **Recommended Correction:** Strip or nullify `notes` in the response when `current_user.role == UserRole.CUSTOMER`, or split notes into `public_notes` and `internal_notes`.

---

### 3.3 Low-Severity Findings

#### [L-1] GSTIN Checksum Validation Omits Full Luhn Modulo 36 Check Digit Algorithm
- **Severity:** Low
- **Component:** `backend/app/utils/tax.py` (`normalize_gstin`)
- **Observed Behavior:** `normalize_gstin` validates the 15-character regex structure, length, character sets, and state code lookup, but does not calculate the Luhn Modulo 36 check digit algorithm for the 15th character.
- **Risk:** Typographical errors in the entity or PAN portion that still conform to regex character classes will pass normalization.
- **Recommended Correction:** Add the standard Luhn Modulo 36 check digit algorithm to `normalize_gstin` for full mathematical verification of GSTIN check characters.

---

#### [L-2] `take_or_pay_minimum_quantity` and `take_or_pay_unit` Are Not Validated Together
- **Severity:** Low
- **Component:** `backend/app/schemas/commercial.py` (`CustomerContractBase`)
- **Observed Behavior:** `take_or_pay_minimum_quantity` and `take_or_pay_unit` can be provided independently. A user can set a quantity of `500.0` with no unit, or specify `BAG` with no quantity.
- **Risk:** Ambiguous contract commitments.
- **Recommended Correction:** Add a Pydantic model validator verifying that `take_or_pay_minimum_quantity` and `take_or_pay_unit` must either both be provided or both be null.

---

#### [L-3] Discrepancy in Documentation Regarding Staff Access to Organization Billing Profile
- **Severity:** Low
- **Component:** `docs/PHASE_4B_IMPLEMENTATION_REPORT.md` (RBAC table) vs `backend/app/api/v1/endpoints/organization.py`
- **Observed Behavior:** The implementation report documentation table listed `GET /organization/billing-profile` as permitted for `OWNER, WAREHOUSE_MANAGER, STAFF`, but the actual endpoint code in `organization.py` strictly requires `require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER)` (STAFF receives 403 Forbidden).
- **Risk:** Documentation mismatch; code is actually stricter than documented.
- **Recommended Correction:** Update the documentation table to reflect that `STAFF` is excluded from organization billing profile access.

---

## 4. Architectural Verification Matrix

| Area | Audit Target | Audit Finding | Status |
| :--- | :--- | :--- | :--- |
| **Separation of Concerns** | Decoupling of billing from inventory/bookings | No physical inventory or booking record holds tariff pricing. All rates and contracts live in `commercial.py`. | **Verified** |
| **Numeric Precision** | Storage rate decimal precision | `TariffRateItem.rate_amount` stored as `Numeric(12, 4)`. Serializes to/from Pydantic `Decimal`. | **Verified** |
| **Overlap Logic** | Interval overlap evaluation | Closed intervals $[S_1, E_1]$ and $[S_2, E_2]$ correctly checked via $S_1 \le E_2 \land E_1 \ge S_2$. Open-ended intervals ($E = \text{None}$) properly handled. Two NULL warehouse or commodity scopes are matched as identical scopes. | **Verified** |
| **Overlap Concurrency** | Race condition under concurrent requests | Python-only check without row locking or exclusion constraints. Concurrent requests can create overlapping active assignments. | **Vulnerable (H-1)** |
| **Rate Immutability** | Historical rate reconstruction after update | `PATCH /tariffs/{id}/rate-items/{id}` allows in-place mutation of rate amounts on active plans with existing contracts. | **Vulnerable (H-2)** |
| **Contract Lifecycle** | Approval & transition guards | Contract approval records `approved_by_user_id` and timestamp. However, no state machine prevents reverting `TERMINATED` contracts or mutating commercial terms of `ACTIVE` contracts. | **Vulnerable (H-3)** |
| **Multitenancy & RBAC** | Tenant isolation & customer sandboxing | All tables enforce composite foreign keys `[organization_id, id]`. Customer users cannot access other customers' profiles, contracts, or assignments. | **Verified** |
| **Sensitive Data Exposure** | Bank account visibility | Full bank account number visible to `WAREHOUSE_MANAGER` on GET. Contract internal notes visible to `CUSTOMER`. | **Partial (M-2, M-4)** |

---

## 5. Test Execution Evidence

### 5.1 Commercial Suite Execution
Command executed:
```powershell
pytest backend/tests/test_commercial.py -v
```
Output:
```
============================= test session starts =============================
platform win32 -- Python 3.13.15, pytest-9.2.0, pluggy-1.7.0 -- D:\ColdChain360\backend\.venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: D:\ColdChain360\backend
configfile: pytest.ini
plugins: anyio-4.16.0, asyncio-1.4.1.post1
collected 7 items

tests/test_commercial.py::test_tax_profile_normalization_and_validation PASSED [ 14%]
tests/test_commercial.py::test_organization_billing_profile_lifecycle PASSED [ 28%]
tests/test_customer_billing_profile_rbac_and_isolation PASSED [ 42%]
tests/test_commercial.py::test_tariff_plan_and_rate_items_management PASSED [ 57%]
tests/test_customer_contract_lifecycle PASSED        [ 71%]
tests/test_customer_tariff_assignment_and_overlap_prevention PASSED [ 85%]
tests/test_cross_tenant_commercial_isolation PASSED  [100%]

============================== 7 passed in 3.90s ==============================
```

### 5.2 Full Platform Regression Suite
```
================= 260 passed, 20 skipped in 264.83s (0:04:24) =================
```
- **Passed:** 260
- **Skipped:** 20 (PostgreSQL-specific tests requiring Docker)
- **Regressions:** 0

### 5.3 Frontend Build Verification
```
✓ 1602 modules transformed.
dist/index.html                   0.85 kB │ gzip:  0.48 kB
dist/assets/index-dg9kaObi.css   25.34 kB │ gzip:  5.04 kB
dist/assets/index-Df5qwa3t.js   271.74 kB │ gzip: 72.38 kB
✓ built in 12.30s
```

---

## 6. Environment Limitations & Unverified Items

1. **Docker / PostgreSQL Inactivity:** Docker Desktop is currently stopped on the Windows host (`failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine`). Live PostgreSQL verification (asyncpg server-side cursors, concurrency locking, and live Alembic migration execution) remains unverified on live PostgreSQL. Testing was executed on the async SQLite test harness.
2. **PostgreSQL GiST Exclusion Constraints:** Live database exclusion constraints for date ranges require the PostgreSQL `btree_gist` extension, which can only be verified when Docker Desktop is running.

---

## 7. Recommended Action Plan (Phase 4B.2)

To close all findings prior to creating the Phase 4B Git checkpoint and proceeding to Phase 4C:

1. **Fix H-1:** Add pessimistic customer row locking (`SELECT id FROM customers WHERE id = :id FOR UPDATE`) in `create_customer_tariff_assignment` and `update_customer_tariff_assignment`.
2. **Fix H-2:** Add immutability check to `update_tariff_rate_item`: reject modifying `rate_amount` or `rate_unit` if the tariff plan is associated with any `CustomerContract` or active `CustomerTariffAssignment`.
3. **Fix H-3:** Add contract state machine validator: prohibit transitions out of `TERMINATED` or `EXPIRED`, and freeze commercial terms when contract status is `ACTIVE`.
4. **Fix M-1:** Merge existing database values with partial updates in `update_organization_billing_profile` and `update_customer_billing_profile` before running `derive_and_validate_tax_profile`.
5. **Fix M-2:** Mask `bank_account_number` for `WAREHOUSE_MANAGER` in `OrganizationBillingProfileRead`.
6. **Fix M-3:** Verify `TariffPlan.is_active` and validity window in `create_customer_contract` and `create_customer_tariff_assignment`.
7. **Fix M-4:** Suppress `notes` in `CustomerContractRead` and `CustomerTariffAssignmentRead` for `CUSTOMER` role users.
8. **Fix L-1 & L-2:** Add Luhn Mod 36 checksum calculation to `normalize_gstin` and validate take-or-pay quantity/unit coherence.
9. **Add Focused Tests:** Expand `test_commercial.py` to assert each of the fixes above.

---

## 8. Final Audit Verdict

`APPROVED WITH DOCUMENTED LIMITATIONS`

The architectural separation, database schemas, migration, and isolation boundaries are approved. The 10 documented findings (H-1 to H-3, M-1 to M-4, L-1 to L-3) must be resolved in Phase 4B.2 before committing the checkpoint.
