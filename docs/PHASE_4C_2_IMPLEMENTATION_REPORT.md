# ColdChain360 — Phase 4C.2 Implementation Report
## Billing Event Foundation, Database Entities & Transactional Ingestion

**Document Version:** 1.0.0
**Phase:** 4C.2 — Billing Event Foundation & Transactional Ingestion
**Status:** Completed & Validated
**Date:** March 2026 (Simulation Timestamp: 2026-11-07)
**Parent Architecture Audit:** `docs/PHASE_4C_1_BILLING_ENGINE_ARCHITECTURE_AUDIT.md`
**Git HEAD:** `3a9b6bc5575b284d309eda484be6fcb40c5e09b1` (Uncommitted working tree ready for review)

---

### Executive Summary

Phase 4C.2 establishes the immutable commercial event foundation for ColdChain360. In cold storage warehouse operations, financial charges cannot be reliably derived from ephemeral state snapshots or retrospective ledger queries; they must be anchored to explicit, tamper-evident **Billable Events** captured atomically during physical operational transitions.

Following the approved Phase 4C.1 Architecture Audit and confirmed business decisions (BD-1 through BD-5), this phase introduces:
1. **Core Billing Entities:** 5 new database models (`billable_events`, `daily_storage_snapshots`, `billing_runs`, `billing_charge_lines`, `customer_ledger_entries`) with strict tenant isolation, composite foreign keys, numeric precision guarantees, and idempotency constraints.
2. **Alembic Migration:** `011_billing_events_and_runs`, maintaining linear schema history downstream of `010_commercial_tariffs_contracts`.
3. **Deterministic Idempotency Key Engine:** Cryptographic SHA-256 hashing across `(organization_id, event_type, source_entity_type, source_entity_id, source_line_id)` guaranteeing absolute deduplication against network retries and duplicate operational submissions.
4. **Coupled Transactional Hooks:** Direct integration into Goods Receipt Note (GRN) approval and Outward Dispatch authorization/returns immediately prior to atomic database commit (`await db.commit()`), ensuring operational status changes and billable event ingestion succeed or roll back together.
5. **Compensating Reversal Architecture:** Pre-departure gate returns never rewrite or delete past events; they append immutable `HANDLING_REVERSAL` events with explicit negative quantities referencing parent events.
6. **Zero-Event Operational Invariants:** Confirmed that booking capacity reservations and internal warehouse slot transfers generate zero billable events.
7. **Read-Only API Surface:** Implemented `GET /api/v1/billing-events` and `GET /api/v1/billing-events/{event_id}` with RBAC and customer sandboxing; all mutating HTTP methods (POST/PUT/PATCH/DELETE) are prohibited (405 Method Not Allowed).

---

### Business Decisions Implementation Mapping

| Decision ID | Rule Approved | Phase 4C.2 Implementation Mechanism | Verification Test |
| :--- | :--- | :--- | :--- |
| **BD-1** | **Storage Day Cutoff**<br>Arrival day billable; departure day free. Same-day produces 0 days unless minimum applies. | Model structure supports discrete `event_timestamp`, `billing_date`, and date-scoped `DailyStorageSnapshot`. `BillableEvent` records exact timestamp and date. | `test_numeric_precision_and_explicit_units`, `test_grn_approval_creates_billable_events` |
| **BD-2** | **Free Grace Days & Lot Continuity**<br>Grace days deduct from total eligible days; internal slot transfers must NOT reset grace days. | Slot transfers execute stock movements without generating billable events or altering batch inward timestamps. Lot continuity is preserved. | `test_internal_slot_transfer_creates_no_billable_events` |
| **BD-3** | **Explicit Versioned Weight**<br>No hardcoded 50 kg bag assumptions. Rates bind to explicit weight or capacity units. | `BillableEvent.quantity` and `BillableEvent.unit` record explicit physical units (`BAGS`, `BOXES`, `KG`, `MT`, etc.) with `Numeric(12, 2)`. | `test_numeric_precision_and_explicit_units` |
| **BD-4** | **Seasonal Minimum Billing**<br>Seasonal lump sum applies only when explicitly selected in signed contract/tariff. | `BillingChargeLine` schema stores `rate_basis`, `days_billed`, `unit_rate`, and `rate_snapshot` JSON, enabling subsequent billing runs (Phase 4C.3) to distinguish daily vs seasonal charges. | `test_alembic_migration_011_history`, `backend/app/models/billing.py` |
| **BD-5** | **Pre-Departure Dock Returns**<br>Reverse outward handling if recorded; restocking fee applies only when configured. | `record_dispatch_return_events` creates `HANDLING_REVERSAL` event with negative quantity referencing `parent_event_id`. Original event remains untouched. | `test_dispatch_return_creates_compensating_reversal_events` |

---

### Database Architecture & Alembic Migration

#### Migration Script: `011_billing_events_and_runs`
- **Revision ID:** `011_billing_events_and_runs`
- **Down Revision:** `010_commercial_tariffs_contracts`
- **Linear Status:** Confirmed via `alembic heads` -> `011_billing_events_and_runs (head)`.

```
009_reports_views -> 010_commercial_tariffs_contracts -> 011_billing_events_and_runs (HEAD)
```

#### Entity Details

```mermaid
erDiagram
    ORGANIZATIONS ||--o{ BILLABLE_EVENTS : owns
    CUSTOMERS ||--o{ BILLABLE_EVENTS : incurs
    WAREHOUSES ||--o{ BILLABLE_EVENTS : locates
    BILLABLE_EVENTS ||--o{ BILLABLE_EVENTS : reverses

    ORGANIZATIONS ||--o{ DAILY_STORAGE_SNAPSHOTS : owns
    CUSTOMERS ||--o{ DAILY_STORAGE_SNAPSHOTS : stores
    INVENTORY_BATCHES ||--o{ DAILY_STORAGE_SNAPSHOTS : tracks

    ORGANIZATIONS ||--o{ BILLING_RUNS : owns
    CUSTOMERS ||--o{ BILLING_RUNS : evaluates
    CUSTOMER_CONTRACTS ||--o{ BILLING_RUNS : governs
    BILLING_RUNS ||--o{ BILLING_CHARGE_LINES : contains

    BILLABLE_EVENTS ||--o{ BILLING_CHARGE_LINES : liquidates
    TARIFF_RATE_ITEMS ||--o{ BILLING_CHARGE_LINES : prices

    ORGANIZATIONS ||--o{ CUSTOMER_LEDGER_ENTRIES : owns
    CUSTOMERS ||--o{ CUSTOMER_LEDGER_ENTRIES : balances
```

1. **`billable_events`**:
   - `id`: UUID Primary Key.
   - `organization_id`: UUID tenant boundary.
   - `customer_id`: UUID customer reference.
   - `warehouse_id`: Optional UUID warehouse facility.
   - `event_type`: `BillableEventType` (`INWARD_HANDLING`, `OUTWARD_HANDLING`, `STORAGE_DAY`, `WEIGHBRIDGE_INWARD`, `WEIGHBRIDGE_OUTWARD`, `HANDLING_REVERSAL`, `RESTOCKING_FEE`, `PALLET_STORAGE_DAY`, `CUSTOM_SERVICE`).
   - `source_entity_type` & `source_entity_id`: Operational provenance (`GOODS_RECEIPT`, `OUTWARD_DISPATCH`, `DISPATCH_RETURN`, `STORAGE_RUN`).
   - `source_line_id`: Line-item grain tracking (e.g., specific receipt line or dispatch item).
   - `event_timestamp` & `billing_date`: Operational occurrence timestamp and commercial accounting date.
   - `quantity` & `unit`: Explicit numeric quantity `Numeric(12, 2)` and measurement unit string.
   - `commodity` & `variety`: Produce classification snapshot.
   - `idempotency_key`: SHA-256 64-char hex string with unique constraint `uq_billable_events_org_idempotency(organization_id, idempotency_key)`.
   - `status`: `BillableEventStatus` (`PENDING`, `BILLED`, `DISPUTED`, `EXEMPT`).
   - `parent_event_id`: Self-referential UUID foreign key for compensating reversals.
   - `metadata_json`: Extensible JSON payload capturing vehicle numbers, slip IDs, lot numbers, return condition.

2. **`daily_storage_snapshots`**:
   - Tracks daily batch occupancy for daily pro-rata storage billing.
   - Unique constraint `uq_daily_storage_snapshots_org_batch_date(organization_id, batch_id, snapshot_date)`.
   - Positive quantity check constraint `closing_quantity >= 0`.

3. **`billing_runs`**:
   - Customer-scoped periodic billing evaluation header.
   - Status lifecycle: `DRAFT` -> `CALCULATED` -> `FINALIZED` -> `CANCELLED`.
   - Unique constraint `uq_billing_runs_org_run_number(organization_id, run_number)`.
   - Preserves audit timestamps and user IDs for calculation and finalization.

4. **`billing_charge_lines`**:
   - Itemized charge line with snapshot rate capture (`rate_snapshot` JSON).
   - Links to parent `billing_run_id`, optional originating `billable_event_id`, `batch_id`, and `tariff_rate_item_id`.
   - Preserves `quantity`, `unit`, `days_billed`, `unit_rate` `Numeric(12, 4)`, `subtotal`, `tax_rate`, `tax_amount`, `total_amount`.

5. **`customer_ledger_entries`**:
   - Append-only commercial account ledger for customer balances.
   - `entry_type`: `DEBIT`, `CREDIT`.
   - `reference_type`: `INVOICE`, `PAYMENT`, `CREDIT_NOTE`, `DEBIT_NOTE`, `OPENING_BALANCE`, `WRITE_OFF`.
   - Preserves strictly positive `amount > 0` and running account balance.

---

### Transactional Ingestion Engine

#### 1. Deterministic Idempotency Key Engine
```python
def compute_event_idempotency_key(
    organization_id: uuid.UUID,
    event_type: str,
    source_entity_type: str,
    source_entity_id: uuid.UUID,
    source_line_id: Optional[uuid.UUID] = None,
) -> str:
    raw = f"{organization_id}:{event_type}:{source_entity_type}:{source_entity_id}:{source_line_id or ''}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
```
- Completely deterministic; immune to wall-clock variance or retries.
- Enforced at database engine level via `uq_billable_events_org_idempotency`.

#### 2. Goods Receipt (GRN) Ingestion Hook
- Located in `backend/app/services/goods_receipt_service.py` within `_execute_grn_approval_transaction`.
- Executes inside Step 10 before `await db.commit()`:
  - Generates 1 `INWARD_HANDLING` event per receipt line item.
  - Generates 1 `WEIGHBRIDGE_INWARD` event if `weighbridge_slip_number` is populated.
- **Atomic Rollback Guarantee:** Wrapped in `try ... except Exception: await db.rollback(); raise`. If event persistence fails, the entire GRN approval, inventory batches, and stock movements roll back completely; GRN status remains `DRAFT`.

#### 3. Outward Dispatch Ingestion Hook
- Located in `backend/app/services/outward_service.py` within `authorize_dispatch`.
- Executes before `await db.commit()`:
  - Generates 1 `OUTWARD_HANDLING` event per dispatched line item (`dispatched_quantity > 0`).
  - Generates 1 `WEIGHBRIDGE_OUTWARD` event if `weighbridge_slip_number` is present on the dispatch record.
- **Atomic Rollback Guarantee:** Any database or validation error aborts authorization and rolls back all reservation decrements and stock movements.

#### 4. Pre-Departure Return Ingestion Hook
- Located in `backend/app/services/outward_service.py` within `return_to_stock`.
- Operates on pre-departure dock returns:
  - Generates 1 `HANDLING_REVERSAL` event with **negative quantity** (`-returned_quantity`) linking to `parent_event_id` of the original `OUTWARD_HANDLING` event.
  - Generates 1 `RESTOCKING_FEE` operational event fact if a return fee is warranted.
  - **Immutability Guarantee:** Original outward handling event is never modified, cancelled, or deleted.

---

### API Surface & Security

#### Endpoints Implemented (`backend/app/api/v1/endpoints/billing_events.py`)

1. **`GET /api/v1/billing-events`**:
   - RBAC: Internal roles (`OWNER`, `ADMIN`, `WAREHOUSE_MANAGER`, `STAFF`) have full tenant scope.
   - Customer Sandboxing: `CUSTOMER` role is strictly sandboxed to their own linked `customer_id`.
   - Filters: `customer_id`, `event_type`, `status`, `date_from`, `date_to`, `source_entity_type`.
   - Pagination: Standard `limit` (max 100) and `offset`.

2. **`GET /api/v1/billing-events/{event_id}`**:
   - Strict tenant boundary check (`organization_id == current_user.organization_id`).
   - Customer isolation check (`CUSTOMER` user can only retrieve events where `customer_id == current_user.customer_id`; cross-customer queries return 404).

3. **Immutability Enforcement**:
   - No `POST`, `PUT`, `PATCH`, or `DELETE` endpoints exist on `/billing-events`.
   - Mutation requests return HTTP `405 Method Not Allowed`.

---

### Verification and Test Suite Results

#### 1. Dedicated Billing Event Suite (`backend/tests/test_billing_events.py`)
- **11 Passed, 1 Skipped** (live PostgreSQL concurrency skipped due to test environment Docker requirement).

| Test Name | Verification Focus | Result |
| :--- | :--- | :---: |
| `test_grn_approval_creates_billable_events` | Verifies INWARD_HANDLING and WEIGHBRIDGE_INWARD event creation upon GRN approval with exact quantities and units. | **PASS** |
| `test_failed_event_insertion_rolls_back_grn_approval` | Monkeypatches event service failure; verifies atomic rollback where GRN remains DRAFT and zero batches/movements exist. | **PASS** |
| `test_duplicate_approval_retry_does_not_duplicate_events` | Tests duplicate approval calls; verifies SHA-256 idempotency prevents duplicate events. | **PASS** |
| `test_outward_dispatch_authorization_creates_billable_events` | Verifies OUTWARD_HANDLING and WEIGHBRIDGE_OUTWARD events upon dispatch authorization. | **PASS** |
| `test_dispatch_return_creates_compensating_reversal_events` | Verifies pre-departure return creates compensating HANDLING_REVERSAL with negative quantity and parent link, preserving original event immutability. | **PASS** |
| `test_internal_slot_transfer_creates_no_billable_events` | Verifies warehouse slot transfers move physical stock without creating billable events. | **PASS** |
| `test_booking_creation_does_not_create_physical_storage_events` | Verifies booking reservations (both PENDING and CONFIRMED) create zero physical storage events. | **PASS** |
| `test_billable_events_api_and_cross_tenant_isolation` | Verifies RBAC, customer sandboxing, 404 cross-tenant isolation, and 405 Method Not Allowed on PUT. | **PASS** |
| `test_idempotency_key_uniqueness_db_constraint` | Tests DB-level unique constraint on `(organization_id, idempotency_key)` raising IntegrityError on duplicates. | **PASS** |
| `test_numeric_precision_and_explicit_units` | Tests exact Decimal precision up to 4 decimal places with zero float truncation. | **PASS** |
| `test_alembic_migration_011_history` | Tests linear migration chain from `010` to `011_billing_events_and_runs`. | **PASS** |
| `test_live_postgres_billing_event_concurrency` | PostgreSQL live concurrency test fixture. | **SKIPPED** |

#### 2. Commercial Contract Suite (`backend/tests/test_commercial.py`)
- **7 Passed, 1 Skipped** (Zero regressions).

#### 3. Full Backend Regression Suite (`backend/tests`)
- **271 Passed, 22 Skipped** (Zero failures across all 293 collected test items).
- Execution time: 271.21s (0:04:31).

#### 4. Frontend Production Build
- Command: `npm --prefix frontend run build` (`tsc -b && vite build`)
- Output:
  ```
  dist/index.html                   0.85 kB │ gzip:  0.48 kB
  dist/assets/index-dg9kaObi.css   25.34 kB │ gzip:  5.04 kB
  dist/assets/index-Df5qwa3t.js   271.74 kB │ gzip: 72.38 kB
  ✓ built in 8.32s
  ```
- Result: **0 compilation or bundling errors**.

---

### Files Modified and Created

#### New Backend Files
1. `backend/app/models/billing.py` (509 lines): 5 billing entities with composite FKs and constraints.
2. `backend/app/schemas/billing.py` (158 lines): Pydantic read schemas for billing entities.
3. `backend/app/services/billing_event_service.py` (477 lines): Transactional event ingestion and query engine.
4. `backend/app/api/v1/endpoints/billing_events.py` (104 lines): Read-only event list & detail endpoints.
5. `backend/alembic/versions/2026_03_03_0011-011_billing_events_and_runs.py` (197 lines): Alembic migration script.
6. `backend/tests/test_billing_events.py` (929 lines): Comprehensive unit, integration, and security test suite.

#### Modified Backend Files
1. `backend/app/models/enums.py`: Registered 6 billing enums (`BillableEventType`, `BillableEventStatus`, `BillingRunStatus`, `ChargeLineStatus`, `LedgerEntryType`, `LedgerReferenceType`).
2. `backend/app/models/__init__.py`: Registered 62 symbols (including all billing models and enums).
3. `backend/app/schemas/__init__.py`: Registered 123 schema symbols (including billing response schemas).
4. `backend/app/services/goods_receipt_service.py`: Added Step 10 transactional event hook wrapped in atomic error handling.
5. `backend/app/services/outward_service.py`: Added dispatch authorization and return transactional event hooks.
6. `backend/app/api/v1/api.py`: Mounted `/billing-events` router under `/api/v1`.

#### Documentation
1. `docs/PHASE_4C_1_BILLING_ENGINE_ARCHITECTURE_AUDIT.md`: Pre-implementation architecture audit.
2. `docs/PHASE_4C_2_IMPLEMENTATION_REPORT.md`: This comprehensive report.

---

### Git Checkpoint Readiness

- **Current Git Branch:** `master`
- **Current HEAD Commit:** `3a9b6bc5575b284d309eda484be6fcb40c5e09b1`
- **Working Tree State:** All Phase 4C.2 files created and modified on disk; `frontend/tsconfig.tsbuildinfo` unstaged.
- **No Git commit or push has been performed.**
- Ready for read-only audit review (Phase 4C.2.1) or Git checkpoint authorization.
