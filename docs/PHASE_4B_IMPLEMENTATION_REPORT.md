# Phase 4B Implementation Report — Customer Tariff Plans & Commercial Contracts

**Date:** 2026-11-06
**Phase:** 4B — Customer Tariff Plans & Commercial Contracts
**Status:** Completed & Verified (Awaiting Review for Phase 4B.1 Audit)
**Git Base Commit:** `88d48c4` (No unapproved commits or pushes)

---

## 1. Executive Summary

Phase 4B establishes the foundational commercial and contract layer for ColdChain360. In accordance with the Phase 4A Billing Architecture Audit decisions, commercial rules, rates, contracts, and tax profiles are strictly decoupled from physical inventory records, bookings, and receipts.

All requirements for Phase 4B have been implemented, tested, and verified:
- **Tax & Billing Profiles:** Multi-tenant billing profiles for both Organizations (service provider) and Customers (clients), supporting GSTIN validation, embedded PAN extraction, 2-digit state codes, registered/billing addresses, and bank IFSC details.
- **Tariff Plan Architecture:** Reusable `TariffPlan` catalogs with version tracking, organization default flags, and individual `TariffRateItem` entries with `Numeric(12, 4)` precision, SAC codes, and evidence-backed tax category classifications (`EXEMPT`, `TAXABLE`, `NIL_RATED`, `NON_GST`, `PENDING_CLASSIFICATION`).
- **Commercial Contracts:** `CustomerContract` agreements governing commercial terms: billing frequency (`DAILY`, `WEEKLY`, `MONTHLY`, `SEASONAL`), pro-rata basis (`ACTUAL_DAYS`, `FIXED_30`), credit period, take-or-pay minimums, minimum storage days, free grace days, and formal approval lifecycle (`DRAFT` → `ACTIVE` → `EXPIRED` / `TERMINATED`).
- **Effective-Dated Assignments:** `CustomerTariffAssignment` enabling point-in-time rate binding that guarantees historical billing immutability. An overlap prevention algorithm rejects overlapping active date intervals within the same customer, warehouse, and commodity scope.
- **Database & Migrations:** Alembic revision `010_commercial_tariffs_contracts` chaining linearly from `009_reporting_indexes`, backed by composite foreign keys `[organization_id, id]` to guarantee tenant isolation at the database engine level.
- **Verification:** 7 comprehensive test suites in `tests/test_commercial.py` passed with 0 warnings. The full backend test suite passed with **260 passed, 20 skipped** (zero regressions from 253 previously passed). The frontend production build succeeded cleanly.

---

## 2. Architectural Design & Compliance

| Architectural Principle | Implementation Details | Compliance Status |
| :--- | :--- | :--- |
| **Separation of Commercials from Inventory** | Tariffs and contracts are defined in dedicated `commercial.py` tables. No physical inventory record or inward receipt directly hardcodes pricing. | **Compliant** |
| **Historical Rate Preservation** | Contracts and Tariff Assignments use explicit `start_date`/`end_date` and `effective_from`/`effective_to`. Modifying or adding a future tariff never modifies historical rates. | **Compliant** |
| **Configurable GST Classifications** | No hardcoded assumptions that commodities are uniformly GST-exempt. `TariffRateItem` holds `tax_category`, `tax_rate`, and `tax_evidence_reference` (e.g., Notification No. 12/2017-CT(R)). | **Compliant** |
| **High-Precision Storage Rates** | `rate_amount` stored as `Numeric(12, 4)` to eliminate daily pro-rata rounding truncation (e.g. ₹0.0416/day). | **Compliant** |
| **Overlap Prevention** | Service layer performs date interval overlap validation `[start, end]` before creating or updating active assignments for the same scope. | **Compliant** |
| **Tenant Isolation by Construction** | All commercial tables include `organization_id` with composite foreign key constraints referencing `[organization_id, id]` on parent entities. | **Compliant** |

---

## 3. Database Models & Schema Specifications

### 3.1 Extended Models

1. **`Organization` (`app/models/organization.py`)**:
   - `legal_name`: String(255)
   - `trade_name`: String(255)
   - `gstin`: String(15)
   - `pan`: String(10)
   - `state_code`: String(2)
   - `registered_address`: Text
   - `billing_address`: Text
   - `bank_name`: String(150)
   - `bank_account_number`: String(50)
   - `bank_ifsc`: String(11)
   - `bank_branch`: String(100)
   - `billing_contact_email`: String(255)
   - `billing_contact_phone`: String(20)

2. **`Customer` (`app/models/customer.py`)**:
   - `legal_name`: String(255)
   - `trade_name`: String(255)
   - `gstin`: String(15)
   - `pan`: String(10)
   - `state_code`: String(2)
   - `billing_address`: Text
   - `billing_contact_name`: String(100)
   - `billing_contact_phone`: String(20)
   - `billing_contact_email`: String(255)
   - `credit_period_days`: Integer (default 15)

### 3.2 New Commercial Models (`app/models/commercial.py`)

1. **`TariffPlan`**:
   - Organization-scoped commercial price book.
   - Fields: `id`, `organization_id`, `name`, `code`, `description`, `commodity`, `warehouse_id`, `is_default`, `is_active`, `effective_from`, `effective_to`, `version`, `created_by_user_id`.
   - Constraints: `uq_tariff_plans_org_code` `(organization_id, code)`, `uq_tariff_plans_org_id` `(organization_id, id)`, `fk_tariff_plans_org_warehouse`, `chk_tariff_plans_effective_dates`.

2. **`TariffRateItem`**:
   - Individual charge item belonging to a `TariffPlan`.
   - Fields: `id`, `organization_id`, `tariff_plan_id`, `charge_type` (Enum: `STORAGE`, `INWARD_HANDLING`, `OUTWARD_HANDLING`, `LOADING`, `UNLOADING`, `WEIGHBRIDGE`, `PACKING`, `RESERVATION_HOLD`, `RESTOCKING_FEE`, `OTHER`), `commodity`, `rate_unit` (Enum: `BAG`, `CRATE`, `KG`, `QUINTAL`, `TONNE`, `DAY`, `MONTH`, `SEASON`, `VEHICLE`, `SLOT`, `FIXED`), `rate_amount` (`Numeric(12, 4)`), `currency` (INR), `rate_basis` (`BillingFrequency`), `min_charge_amount`, `min_billable_units`, `free_grace_units`, `sac_code`, `tax_category` (Enum: `EXEMPT`, `TAXABLE`, `NIL_RATED`, `NON_GST`, `PENDING_CLASSIFICATION`), `tax_rate` (`Numeric(5, 2)`), `tax_evidence_reference`, `effective_from`, `effective_to`, `is_active`.
   - Constraints: `fk_tariff_rate_items_org_plan`, non-negative check constraints on amounts and units.

3. **`CustomerContract`**:
   - Formal commercial agreement between an Organization and a Customer.
   - Fields: `id`, `organization_id`, `customer_id`, `contract_number`, `tariff_plan_id`, `warehouse_id`, `commodity`, `start_date`, `end_date`, `billing_frequency`, `pro_rata_basis`, `credit_period_days`, `min_storage_days`, `free_grace_days`, `take_or_pay_minimum_quantity`, `take_or_pay_unit`, `status` (`DRAFT`, `ACTIVE`, `EXPIRED`, `TERMINATED`), `notes`, `created_by_user_id`, `approved_by_user_id`, `approved_at`.
   - Constraints: `uq_customer_contracts_org_number`, `uq_customer_contracts_org_id`, composite foreign keys to customer, tariff plan, warehouse, and approval user.

4. **`CustomerTariffAssignment`**:
   - Effective-dated binding assigning a `TariffPlan` to a Customer.
   - Fields: `id`, `organization_id`, `customer_id`, `tariff_plan_id`, `contract_id`, `warehouse_id`, `commodity`, `effective_from`, `effective_to`, `is_active`, `notes`, `created_by_user_id`.
   - Indexes & Constraints: composite tenant keys, `chk_tariff_assignments_effective_dates`, `ix_tariff_assignments_lookup`.

### 3.3 Database Migration

- **Revision File:** `backend/alembic/versions/2026_03_03_0010-010_commercial_tariffs_contracts.py`
- **Revision ID:** `010_commercial_tariffs_contracts`
- **Revises:** `009_reporting_indexes`
- **Verification:** Verified linear migration history via `alembic history`.

---

## 4. Business Logic & Tax Validation

### 4.1 Statutory Tax Validation (`app/utils/tax.py`)

- **GSTIN Normalization & Validation:** Validates Indian 15-character alphanumeric GSTIN syntax (`^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$`).
- **Coherence Verification:** Confirms that GSTIN characters 1–2 match the official Indian State Code (01–38, 97, 99) and characters 3–12 match the customer/org PAN.
- **Fallback for Unregistered Customers:** Allows customers without GSTINs to supply standalone valid PAN and 2-digit State Codes.
- **Bank IFSC Normalization:** Validates 11-character Indian Financial System Code with 5th character guaranteed to be `'0'`.

### 4.2 Overlap Prevention Engine (`app/services/commercial_service.py`)

When creating or modifying an active `CustomerTariffAssignment`:
$$\text{Overlap Condition: } \neg (E_1 < S_2 \lor S_1 > E_2)$$
Where:
- $S_1, E_1$ is the new/updated assignment interval.
- $S_2, E_2$ is an existing active assignment for the identical `(organization_id, customer_id, warehouse_id, commodity)` scope.
- Open-ended intervals ($E = \infty$) are fully supported.
- If a conflict is detected, an HTTP 409 Conflict exception is raised containing the conflicting assignment ID and date bounds.

---

## 5. API Endpoints & Role-Based Access Control (RBAC)

| Endpoint | Method | Permitted Roles | Description |
| :--- | :--- | :--- | :--- |
| `/api/v1/organization/billing-profile` | GET | OWNER, WAREHOUSE_MANAGER | Read organization tax, address, and bank details (masked bank account for WAREHOUSE_MANAGER; STAFF excluded) |
| `/api/v1/organization/billing-profile` | PATCH | OWNER | Update organization billing profile |
| `/api/v1/customers/{id}/billing-profile` | GET | OWNER, WAREHOUSE_MANAGER, STAFF, CUSTOMER (own profile) | Read customer tax and billing profile |
| `/api/v1/customers/{id}/billing-profile` | PATCH | OWNER, WAREHOUSE_MANAGER | Update customer tax and billing profile |
| `/api/v1/tariffs` | POST | OWNER, WAREHOUSE_MANAGER | Create a new TariffPlan |
| `/api/v1/tariffs` | GET | OWNER, WAREHOUSE_MANAGER, STAFF | List TariffPlans (filterable by active/commodity/warehouse) |
| `/api/v1/tariffs/{id}` | GET | OWNER, WAREHOUSE_MANAGER, STAFF | Retrieve a TariffPlan with nested rate items |
| `/api/v1/tariffs/{id}` | PATCH | OWNER, WAREHOUSE_MANAGER | Update TariffPlan header metadata |
| `/api/v1/tariffs/{id}/rate-items` | POST | OWNER, WAREHOUSE_MANAGER | Append a new rate item to a TariffPlan |
| `/api/v1/tariffs/{id}/rate-items/{item_id}` | PATCH | OWNER, WAREHOUSE_MANAGER | Update an individual rate item |
| `/api/v1/contracts` | POST | OWNER, WAREHOUSE_MANAGER | Create a customer contract in DRAFT status |
| `/api/v1/contracts` | GET | OWNER, WAREHOUSE_MANAGER, STAFF, CUSTOMER (own contracts) | List customer contracts |
| `/api/v1/contracts/{id}` | GET | OWNER, WAREHOUSE_MANAGER, STAFF, CUSTOMER (own contract) | Get detailed contract terms |
| `/api/v1/contracts/{id}` | PATCH | OWNER, WAREHOUSE_MANAGER | Update contract or transition status (`ACTIVE`, `TERMINATED`) |
| `/api/v1/customer-tariff-assignments` | POST | OWNER, WAREHOUSE_MANAGER | Assign a tariff plan to a customer with overlap validation |
| `/api/v1/customer-tariff-assignments` | GET | OWNER, WAREHOUSE_MANAGER, STAFF, CUSTOMER (own assignments) | List effective-dated tariff assignments |
| `/api/v1/customer-tariff-assignments/{id}` | GET | OWNER, WAREHOUSE_MANAGER, STAFF, CUSTOMER (own assignment) | Get specific tariff assignment |
| `/api/v1/customer-tariff-assignments/{id}` | PATCH | OWNER, WAREHOUSE_MANAGER | Update assignment dates/status with overlap checks |

---

## 6. Test Suite & Verification Results

### 6.1 Commercial Test Suite (`backend/tests/test_commercial.py`)

| Test Function | Scenarios Tested | Result |
| :--- | :--- | :--- |
| `test_tax_profile_normalization_and_validation` | GSTIN validation, PAN derivation, state code check, IFSC validation, invalid checksum rejection. | **Passed** |
| `test_organization_billing_profile_lifecycle` | OWNER profile updates, STAFF read-only enforcement, invalid GSTIN/PAN rejection. | **Passed** |
| `test_customer_billing_profile_rbac_and_isolation` | Customer self-read, customer self-update rejection, cross-tenant isolation. | **Passed** |
| `test_tariff_plan_and_rate_items_management` | Tariff plan creation, rate item append with `Numeric(12, 4)` rate, tax evidence reference, soft deactivation. | **Passed** |
| `test_customer_contract_lifecycle` | DRAFT creation, take-or-pay terms, date validation (`end_date < start_date` rejection), OWNER contract approval to ACTIVE. | **Passed** |
| `test_customer_tariff_assignment_and_overlap_prevention` | Active interval assignment, non-overlapping succession, HTTP 409 Conflict on overlapping interval, commodity segregation. | **Passed** |
| `test_cross_tenant_commercial_isolation` | Full cross-tenant isolation across Org A and Org B for tariffs, contracts, and assignments. | **Passed** |

**Commercial Test Execution Output:**
```
============================= test session starts =============================
platform win32 -- Python 3.13.15, pytest-9.2.0, pluggy-1.7.0
rootdir: D:\ColdChain360\backend
collected 7 items

tests/test_commercial.py::test_tax_profile_normalization_and_validation PASSED [ 14%]
tests/test_commercial.py::test_organization_billing_profile_lifecycle PASSED [ 28%]
tests/test_commercial.py::test_customer_billing_profile_rbac_and_isolation PASSED [ 42%]
tests/test_commercial.py::test_tariff_plan_and_rate_items_management PASSED [ 57%]
tests/test_commercial.py::test_customer_contract_lifecycle PASSED        [ 71%]
tests/test_commercial.py::test_customer_tariff_assignment_and_overlap_prevention PASSED [ 85%]
tests/test_commercial.py::test_cross_tenant_commercial_isolation PASSED  [100%]

============================== 7 passed in 3.79s ==============================
```

### 6.2 Full Platform Regression Suite

```
================= 260 passed, 20 skipped in 264.83s (0:04:24) =================
```
- **Passed:** 260 (253 existing platform & reporting tests + 7 new commercial tests).
- **Regressions:** 0.
- **Skipped:** 20 (the documented live PostgreSQL concurrency and cursor tests skipped when running under SQLite async harness).

### 6.3 Frontend Production Build

```
> coldchain360-frontend@0.1.0 build
> tsc -b && vite build

vite v6.4.5 building for production...
transforming...
✓ 1602 modules transformed.
rendering chunks...
computing gzip size...
dist/index.html                   0.85 kB │ gzip:  0.48 kB
dist/assets/index-dg9kaObi.css   25.34 kB │ gzip:  5.04 kB
dist/assets/index-Df5qwa3t.js   271.74 kB │ gzip: 72.38 kB
✓ built in 12.30s
```

---

## 7. Known Limitations & Deferred Items

1. **Live PostgreSQL Verification:** Docker is currently offline on the host machine. The 20 skipped tests covering PostgreSQL server-side cursor lifecycle and concurrency locks will be run once Docker Desktop is started.
2. **Phase 4C Deferred Scope:** Calculation of storage charges, minimum billing unit rounding, and generation of billable events are deferred to Phase 4C.
3. **Phase 4D Deferred Scope:** Invoice numbering, GST debit/credit notes, and invoice PDF/CSV exports are deferred to Phase 4D.
4. **Phase 4E Deferred Scope:** Payment gateways, customer balance ledgers, and receipts are deferred to Phase 4E.
5. **No Frontend Billing Screens:** In accordance with the Phase 4B boundary, no frontend screens were introduced in this phase.

---

## 8. Git Status

- **Base Commit:** `88d48c4`
- **Working Tree:** Uncommitted changes staged for Phase 4B.1 audit.
- **Push Status:** No remote push performed.
