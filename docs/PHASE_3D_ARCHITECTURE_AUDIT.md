# ColdChain360 — Phase 3D Architecture Audit: Reporting APIs & CSV Exports

**Status:** Architecture Blueprint & Reporting Engine Design (Read-Only Audit)
**Author:** Senior Backend Architect & WMS Specialist
**Target Phase:** Phase 3D (Reporting Subsystem & Bounded CSV Streaming Engine)
**Repository State:** `D:\ColdChain360` (Commit `02a4bd3`, Alembic revision `009_reporting_indexes`, branch `master`)
**Previous Test Suite:** 212 tests (212 passed, 0 skipped, 0 failed, 1 warning; 100% pass rate)
**Audit Mode:** STRICT READ-ONLY. No code modifications, schema migrations, or database changes applied.

---

## 1. Actual Schema and Service Findings

Direct source code inspection of SQLAlchemy models, Alembic migrations, database session configuration, and existing services reveals the following structural landscape:

### 1.1 Model & Schema Inspection

| Model | Table | Inspected File & Key Columns | Relevant Indexes & Constraints |
|---|---|---|---|
| `InventoryBatch` | `inventory_batches` | [`backend/app/models/inventory.py:20-132`](file:///d:/ColdChain360/backend/app/models/inventory.py#L20-L132)<br>`id`, `organization_id`, `customer_id`, `goods_receipt_id`, `parent_batch_id`, `batch_number`, `commodity`, `variety`, `grade`, `original_quantity`, `current_quantity`, `unit`, `received_date`, `status` | Composite: `(organization_id, status, received_date)`, `(organization_id, customer_id, status)`. Unique: `(organization_id, batch_number)`. Checks: `current_quantity >= 0`, `original_quantity > 0`. |
| `BatchLocation` | `batch_locations` | [`backend/app/models/inventory.py:134-196`](file:///d:/ColdChain360/backend/app/models/inventory.py#L134-L196)<br>`id`, `organization_id`, `batch_id`, `storage_slot_id`, `current_quantity`, `unit` | Unique: `(batch_id, storage_slot_id)`. FKs to `inventory_batches` and `storage_slots`. Check: `current_quantity >= 0`. **Authoritative source of physical stock in slots.** |
| `StockMovement` | `stock_movements` | [`backend/app/models/inventory.py:198-301`](file:///d:/ColdChain360/backend/app/models/inventory.py#L198-L301)<br>`id`, `organization_id`, `batch_id`, `movement_type`, `quantity`, `unit`, `source_slot_id`, `destination_slot_id`, `reference_type`, `reference_id`, `performed_by_user_id`, `remarks`, `created_at` | Composite: `(organization_id, movement_type, created_at DESC)`, `(organization_id, created_at DESC)`. Check: `quantity > 0`. **Append-only ledger.** |
| `Warehouse` | `warehouses` | [`backend/app/models/warehouse.py:14-46`](file:///d:/ColdChain360/backend/app/models/warehouse.py#L14-L46)<br>`id`, `organization_id`, `name`, `code`, `is_active` | Unique: `(organization_id, code)`. |
| `Chamber` | `chambers` | [`backend/app/models/warehouse.py:48-97`](file:///d:/ColdChain360/backend/app/models/warehouse.py#L48-L97)<br>`id`, `organization_id`, `warehouse_id`, `name`, `code`, `capacity`, `capacity_unit`, `status` | Unique: `(warehouse_id, code)`. Check: `capacity >= 0`. |
| `Floor` | `floors` | [`backend/app/models/warehouse.py:99-147`](file:///d:/ColdChain360/backend/app/models/warehouse.py#L99-L147)<br>`id`, `organization_id`, `chamber_id`, `name`, `floor_number`, `capacity`, `capacity_unit` | Unique: `(chamber_id, floor_number)`. Check: `capacity >= 0`. |
| `StorageSlot` | `storage_slots` | [`backend/app/models/warehouse.py:149-200`](file:///d:/ColdChain360/backend/app/models/warehouse.py#L149-L200)<br>`id`, `organization_id`, `floor_id`, `code`, `name`, `capacity`, `capacity_unit`, `status` | Composite: `(organization_id, status, capacity_unit)`. Unique: `(floor_id, code)`. Check: `capacity >= 0`. |
| `Booking` | `bookings` | [`backend/app/models/booking.py:20-147`](file:///d:/ColdChain360/backend/app/models/booking.py#L20-L147)<br>`id`, `organization_id`, `customer_id`, `warehouse_id`, `preferred_slot_id`, `booking_number`, `booking_date`, `expected_arrival_date`, `expires_at`, `commodity`, `variety`, `requested_quantity`, `received_quantity`, `capacity_unit`, `status` | Unique: `(organization_id, booking_number)`. Index on `status`, `customer_id`, `warehouse_id`, `expires_at`. Checks: `requested_quantity > 0`, `received_quantity >= 0`. |
| `BookingAllocation` | `booking_allocations` | [`backend/app/models/booking.py:149-216`](file:///d:/ColdChain360/backend/app/models/booking.py#L149-L216)<br>`id`, `organization_id`, `booking_id`, `storage_slot_id`, `reserved_quantity`, `received_quantity`, `capacity_unit`, `created_at` | Unique: `(booking_id, storage_slot_id)`. Checks: `reserved_quantity > 0`, `received_quantity >= 0`. **Authoritative source of inward capacity reservations.** |
| `GoodsReceipt` | `goods_receipts` | [`backend/app/models/goods_receipt.py:21-150`](file:///d:/ColdChain360/backend/app/models/goods_receipt.py#L21-L150)<br>`id`, `organization_id`, `customer_id`, `warehouse_id`, `booking_id`, `created_by_user_id`, `approved_by_user_id`, `grn_number`, `vehicle_number`, `driver_name`, `weighbridge_slip_number`, `gross_weight`, `tare_weight`, `net_weight`, `weight_unit`, `status`, `received_at`, `approved_at` | Composite: `(organization_id, status, approved_at DESC)`, `(organization_id, received_at DESC)`. Unique: `(organization_id, grn_number)`. Checks: `gross_weight >= tare_weight`, `net_weight >= 0`. |
| `GoodsReceiptLine` | `goods_receipt_lines` | [`backend/app/models/goods_receipt.py:153-236`](file:///d:/ColdChain360/backend/app/models/goods_receipt.py#L153-L236)<br>`id`, `organization_id`, `goods_receipt_id`, `storage_slot_id`, `booking_allocation_id`, `commodity`, `variety`, `grade`, `quantity`, `unit` | Check: `quantity > 0`. Line item tally on dock receipts. |
| `OutwardOrder` | `outward_orders` | [`backend/app/models/outward.py:59-158`](file:///d:/ColdChain360/backend/app/models/outward.py#L59-L158)<br>`id`, `organization_id`, `order_number`, `customer_id`, `warehouse_id`, `order_date`, `status`, `requested_dispatch_date`, `created_by_user_id`, `confirmed_by_user_id`, `confirmed_at` | Unique: `(organization_id, order_number)`. Index on `status`, `customer_id`, `warehouse_id`. |
| `OutwardOrderLine` | `outward_order_lines` | [`backend/app/models/outward.py:160-224`](file:///d:/ColdChain360/backend/app/models/outward.py#L160-L224)<br>`id`, `organization_id`, `order_id`, `commodity`, `variety`, `grade`, `batch_id`, `requested_quantity`, `allocated_quantity`, `dispatched_quantity`, `unit` | Checks: `requested > 0`, `allocated >= 0`, `dispatched >= 0`, `allocated + dispatched <= requested`. |
| `OutwardDispatch` | `outward_dispatches` | [`backend/app/models/outward.py:226-360`](file:///d:/ColdChain360/backend/app/models/outward.py#L226-L360)<br>`id`, `organization_id`, `dispatch_number`, `order_id`, `customer_id`, `warehouse_id`, `status`, `unit`, `vehicle_number`, `driver_name`, `driver_phone`, `transporter_name`, `weighbridge_slip_number`, `gross_weight`, `tare_weight`, `net_weight`, `weight_unit`, `dispatched_at`, `dispatched_by_user_id`, `created_by_user_id` | Composite: `(organization_id, status, dispatched_at DESC)`. Unique: `(organization_id, dispatch_number)`. Checks: `gross >= tare`, `net >= 0`. |
| `OutwardDispatchItem` | `outward_dispatch_items` | [`backend/app/models/outward.py:362-452`](file:///d:/ColdChain360/backend/app/models/outward.py#L362-L452)<br>`id`, `organization_id`, `dispatch_id`, `order_line_id`, `batch_id`, `storage_slot_id`, `allocated_quantity`, `picked_quantity`, `dispatched_quantity`, `returned_quantity`, `unit` | Checks: `allocated > 0`, `dispatched <= picked OR picked == 0`, `returned <= dispatched`. |
| `OutwardDispatchReturn` | `outward_dispatch_returns` | [`backend/app/models/outward.py:454-564`](file:///d:/ColdChain360/backend/app/models/outward.py#L454-L564)<br>`id`, `organization_id`, `return_number`, `dispatch_id`, `dispatch_item_id`, `original_batch_id`, `receiving_batch_id`, `destination_slot_id`, `returned_quantity`, `unit`, `condition`, `reason`, `returned_by_user_id`, `created_at` | Unique: `(organization_id, return_number)`. Check: `returned_quantity > 0`. Compensating inward movement logged. |
| `GatePass` | `gate_passes` | [`backend/app/models/outward.py:566-659`](file:///d:/ColdChain360/backend/app/models/outward.py#L566-L659)<br>`id`, `organization_id`, `gate_pass_number`, `dispatch_id`, `warehouse_id`, `status`, `vehicle_number`, `driver_name`, `total_quantity`, `unit`, `net_weight`, `issued_at`, `departed_at` | Unique: `(organization_id, gate_pass_number)`. 1:1 with `OutwardDispatch`. |
| `Customer` | `customers` | [`backend/app/models/customer.py:15-71`](file:///d:/ColdChain360/backend/app/models/customer.py#L15-L71)<br>`id`, `organization_id`, `code`, `name`, `customer_type`, `phone`, `email`, `status`, `is_active` | Unique: `(organization_id, code)`. Indexes on `name`, `phone`, `type`. |
| `User` | `users` | [`backend/app/models/organization.py:52-114`](file:///d:/ColdChain360/backend/app/models/organization.py#L52-L114)<br>`id`, `organization_id`, `email`, `role`, `is_active`, `customer_id` | Check: `ck_users_chk_users_customer_role_mapping` enforcing `(role == 'CUSTOMER' AND customer_id IS NOT NULL) OR (role != 'CUSTOMER' AND customer_id IS NULL)`. |

### 1.2 Critical Service Findings & Architecture Patterns

1. **Dashboard CTE Pattern ([`dashboard_service.py:53-157`](file:///d:/ColdChain360/backend/app/services/dashboard_service.py#L53-L157)):**
   Phase 3C established the gold-standard pattern for non-multiplying aggregations:
   - CTE 1 (`slot_phys`): Groups `batch_locations` strictly by `storage_slot_id`.
   - CTE 2 (`slot_res`): Groups `booking_allocations` strictly by `storage_slot_id` for active reservations ($\max(0, \text{reserved} - \text{received})$).
   - CTE 3 (`slot_calc`): Selects from `StorageSlot`, joins `Floor -> Chamber`, and left-joins `slot_phys` (1:1) and `slot_res` (1:1).
   - Result: Each storage slot appears **exactly once**, eliminating Cartesian join explosion.
2. **Database Driver & Session Streaming Support:**
   - Production driver: `postgresql+asyncpg` ([`backend/app/core/config.py:50`](file:///d:/ColdChain360/backend/app/core/config.py#L50)).
   - Test driver: `sqlite+aiosqlite` with `StaticPool` ([`backend/tests/conftest.py:13`](file:///d:/ColdChain360/backend/tests/conftest.py#L13)).
   - Session lifecycle: `get_db()` yields `AsyncSession`, commits on clean exit, rolls back on exception, and closes in `finally` ([`backend/app/db/session.py:22-31`](file:///d:/ColdChain360/backend/app/db/session.py#L22-L31)).
   - Under `asyncpg`, calling `session.stream(stmt.execution_options(yield_per=chunk_size))` uses a PostgreSQL server-side cursor (`DECLARE cursor_name CURSOR FOR ...`). Server-side cursors **require an active transaction block** (`autocommit=False`).
   - Under `aiosqlite` (test suite), `session.stream()` emulates chunked streaming transparently.
   - **Crucial Rule:** SQLAlchemy ORM collection loading (`selectinload`, `subqueryload`) is incompatible with `yield_per()`. Reporting queries must execute flat column selections or scalar joins, never collections.
3. **No Existing CSV Utilities:**
   Inspection of `backend/app` confirms **zero** existing CSV or `StreamingResponse` implementations. Phase 3D must establish the foundational CSV formatting, escaping, formula injection sanitization, and streaming pipeline.

---

## 2. Proposed Endpoints and Query Parameters

All reports will be exposed under `/api/v1/reports`, registered in `backend/app/api/v1/api.py`. Every report provides both a paginated JSON response endpoint and a bounded streaming CSV export endpoint.

```
/api/v1/reports/
├── current-stock                  [GET] (JSON)
├── current-stock/export           [GET] (CSV)
├── capacity-utilization           [GET] (JSON)
├── capacity-utilization/export    [GET] (CSV)
├── customer-stock                 [GET] (JSON)
├── customer-stock/export          [GET] (CSV)
├── inward-history                 [GET] (JSON)
├── inward-history/export          [GET] (CSV)
├── outward-history                [GET] (JSON)
├── outward-history/export         [GET] (CSV)
├── bookings-reservations          [GET] (JSON)
├── bookings-reservations/export   [GET] (CSV)
├── stock-ledger                   [GET] (JSON)
├── stock-ledger/export            [GET] (CSV)
├── batch-ageing                   [GET] (JSON)
└── batch-ageing/export            [GET] (CSV)
```

### Query Parameter Specifications

| Endpoint | Mandatory Query Parameters | Optional Filter Parameters | Pagination & Sorting Parameters |
|---|---|---|---|
| `GET /current-stock` | *None* | `warehouse_id: Optional[UUID]`, `chamber_id: Optional[UUID]`, `storage_slot_id: Optional[UUID]`*, `customer_id: Optional[UUID]`*, `commodity: Optional[str]`, `variety: Optional[str]`, `status: Optional[BatchStatus]`, `min_quantity: Optional[Decimal]` | `limit: int = 50` (1..100), `offset: int = 0`, `sort_by: str = "received_date"`, `sort_order: str = "asc"` |
| `GET /current-stock/export` | *None* | Same filters as JSON endpoint (except `limit` and `offset`) | `sort_by`, `sort_order`. Capped at max 50,000 rows. |
| `GET /capacity-utilization` | *None* | `warehouse_id: Optional[UUID]`, `chamber_id: Optional[UUID]`, `floor_id: Optional[UUID]`, `slot_status: Optional[SlotStatus]`, `capacity_unit: Optional[CapacityUnit]`, `only_over_capacity: bool = False`, `only_available: bool = False` | `limit: int = 50`, `offset: int = 0`, `sort_by: str = "slot_code"`, `sort_order: str = "asc"` |
| `GET /capacity-utilization/export` | *None* | Same filters as JSON endpoint | Capped at max 50,000 rows. |
| `GET /customer-stock` | `customer_id: Optional[UUID]` (Mandatory for staff if no org-wide aggregate requested; auto-bound for `CUSTOMER`) | `commodity: Optional[str]`, `variety: Optional[str]`, `status: Optional[BatchStatus]` (default: `ACTIVE`), `warehouse_id: Optional[UUID]` | `limit: int = 50`, `offset: int = 0`, `sort_by: str = "received_date"`, `sort_order: str = "asc"` |
| `GET /customer-stock/export` | Same as JSON | Same filters as JSON endpoint | Capped at max 50,000 rows. |
| `GET /inward-history` | *None* | `from_date: Optional[date]`, `to_date: Optional[date]`, `customer_id: Optional[UUID]`*, `warehouse_id: Optional[UUID]`, `status: Optional[GoodsReceiptStatus]`, `vehicle_number: Optional[str]`, `grn_number: Optional[str]` | `limit: int = 50`, `offset: int = 0`, `sort_by: str = "received_at"`, `sort_order: str = "desc"` |
| `GET /inward-history/export` | *None* | Same filters as JSON endpoint (Max 365 days window enforced) | Capped at max 50,000 rows. |
| `GET /outward-history` | *None* | `from_date: Optional[date]`, `to_date: Optional[date]`, `customer_id: Optional[UUID]`*, `warehouse_id: Optional[UUID]`, `status: Optional[DispatchStatus]`, `vehicle_number: Optional[str]`, `dispatch_number: Optional[str]`, `order_number: Optional[str]` | `limit: int = 50`, `offset: int = 0`, `sort_by: str = "dispatched_at"`, `sort_order: str = "desc"` |
| `GET /outward-history/export` | *None* | Same filters as JSON endpoint (Max 365 days window enforced) | Capped at max 50,000 rows. |
| `GET /bookings-reservations` | *None* | `from_date: Optional[date]`, `to_date: Optional[date]`, `customer_id: Optional[UUID]`*, `warehouse_id: Optional[UUID]`, `status: Optional[BookingStatus]`, `only_active_reservations: bool = False` | `limit: int = 50`, `offset: int = 0`, `sort_by: str = "expected_arrival_date"`, `sort_order: str = "asc"` |
| `GET /bookings-reservations/export` | *None* | Same filters as JSON endpoint (Max 365 days window enforced) | Capped at max 50,000 rows. |
| `GET /stock-ledger` | *None* | `from_date: Optional[date]`, `to_date: Optional[date]`, `movement_type: Optional[StockMovementType]`, `batch_id: Optional[UUID]`, `batch_number: Optional[str]`, `storage_slot_id: Optional[UUID]`, `reference_type: Optional[str]`, `performed_by_user_id: Optional[UUID]` | `limit: int = 50`, `offset: int = 0`, `sort_by: str = "created_at"`, `sort_order: str = "desc"` |
| `GET /stock-ledger/export` | *None* | Same filters as JSON endpoint (Max 365 days window enforced) | Capped at max 50,000 rows. |
| `GET /batch-ageing` | *None* | `warehouse_id: Optional[UUID]`, `customer_id: Optional[UUID]`*, `commodity: Optional[str]`, `ageing_bracket: Optional[str]`, `status: Optional[BatchStatus]`, `min_days: Optional[int]` | `limit: int = 50`, `offset: int = 0`, `sort_by: str = "days_in_storage"`, `sort_order: str = "desc"` |
| `GET /batch-ageing/export` | *None* | Same filters as JSON endpoint | Capped at max 50,000 rows. |

*\*Note on customer query parameters:* If authenticated user has role `UserRole.CUSTOMER`, `customer_id` is derived strictly from `current_user.customer_id`. Any query attempt to specify a different `customer_id` is rejected with `HTTP 403 Forbidden`. Internal slot query parameters (`storage_slot_id`) are rejected with `HTTP 403` for customers.

---

## 3. Per-Report Field Definitions and Source-of-Truth Mappings

### Report 1: Current Stock Report
- **Business Purpose:** Point-in-time itemized audit of all physical produce currently held in warehouse slots.
- **Primary Source Table:** `batch_locations` (joined 1:1 with `inventory_batches`, `storage_slots`, `floors`, `chambers`, `warehouses`, `customers`).
- **Condition:** `batch_locations.current_quantity > 0` and `inventory_batches.status != 'DEPLETED'`.
- **Fields:**
  - `batch_id: UUID`
  - `batch_number: str` (Source: `inventory_batches.batch_number`)
  - `customer_id: UUID`
  - `customer_name: str` (Source: `customers.name`)
  - `customer_code: str` (Source: `customers.code`)
  - `warehouse_id: UUID`
  - `warehouse_name: str` (Source: `warehouses.name`)
  - `chamber_name: Optional[str]` (Source: `chambers.name`; `None` for customer role)
  - `floor_number: Optional[int]` (Source: `floors.floor_number`; `None` for customer role)
  - `slot_id: Optional[UUID]` (Source: `storage_slots.id`; `None` for customer role)
  - `slot_code: Optional[str]` (Source: `storage_slots.code`; `None` for customer role)
  - `commodity: str` (Source: `inventory_batches.commodity`)
  - `variety: str` (Source: `inventory_batches.variety`)
  - `grade: Optional[str]` (Source: `inventory_batches.grade`)
  - `current_quantity: Decimal` (Source: `batch_locations.current_quantity`, quantize `0.01`)
  - `unit: CapacityUnit` (Source: `batch_locations.unit`)
  - `received_date: date` (Source: `inventory_batches.received_date`)
  - `days_in_storage: int` (Computed: `CURRENT_DATE - inventory_batches.received_date`)
  - `batch_status: BatchStatus` (Source: `inventory_batches.status`)
- **Rollup Totals:** Grouped by `unit`: `{ unit: "BAGS", total_quantity: Decimal("14500.00"), batch_count: 28 }`.

### Report 2: Warehouse Capacity & Utilization Report
- **Business Purpose:** Structural capacity audit identifying slot utilization, active inward reservation commitments, over-capacity slots, and maintenance lockouts.
- **Primary Source Table:** `storage_slots` (joined with `floors -> chambers -> warehouses`).
- **Secondary CTEs:**
  - `slot_phys`: $\sum \text{batch\_locations.current\_quantity}$ per slot.
  - `slot_res`: $\sum \max(0, \text{reserved} - \text{received})$ per slot for unexpired bookings in status `PENDING`, `CONFIRMED`, `PARTIALLY_RECEIVED`.
- **Fields:**
  - `warehouse_name: str`
  - `chamber_name: str`
  - `floor_number: int`
  - `slot_id: UUID`
  - `slot_code: str`
  - `slot_name: str`
  - `slot_status: SlotStatus`
  - `nominal_capacity: Decimal` (Source: `storage_slots.capacity`)
  - `capacity_unit: CapacityUnit` (Source: `storage_slots.capacity_unit`)
  - `physical_occupied: Decimal` (From `slot_phys`, default `0.00`)
  - `active_reservations: Decimal` (From `slot_res`, default `0.00`)
  - `available_capacity: Decimal` (Unclamped signed value: `nominal - (phys + res)`; clamped to `0.00` if `slot_status IN ('MAINTENANCE', 'INACTIVE')`)
  - `occupancy_percentage: Optional[Decimal]` (Computed: `ROUND((phys / nominal) * 100, 2)` if `nominal > 0` else `None`)
  - `is_over_capacity: bool` (Evaluated: `(phys + res) > nominal`)
  - `stored_batches_count: int` (Count of distinct batches in slot)

### Report 3: Customer Stock Report
- **Business Purpose:** Client-facing statement of produce held in storage, supporting farmer settlement and customer invoicing.
- **Primary Source Table:** `inventory_batches` joined with `customers` and `warehouses`.
- **Secondary Aggregations:** Array/string concatenation of associated slot codes (masked for customers) and rollup of `batch_locations.current_quantity`.
- **Fields:**
  - `customer_id: UUID`
  - `customer_name: str`
  - `customer_code: str`
  - `customer_type: CustomerType`
  - `batch_id: UUID`
  - `batch_number: str`
  - `commodity: str`
  - `variety: str`
  - `grade: Optional[str]`
  - `warehouse_name: str`
  - `slot_codes: Optional[List[str]]` (Omitted / `None` for customer role)
  - `original_quantity: Decimal`
  - `current_quantity: Decimal`
  - `unit: CapacityUnit`
  - `received_date: date`
  - `days_in_storage: int`
  - `status: BatchStatus`

### Report 4: Inward / GRN History Report
- **Business Purpose:** Historical audit log of all produce received through the dock gates, capturing weighbridge weights and quality grading.
- **Primary Source Table:** `goods_receipts` joined with `customers`, `warehouses`, `bookings`, `users` (creator and approver).
- **Secondary Aggregations:** Rollup of `goods_receipt_lines.quantity` grouped by unit.
- **Fields:**
  - `grn_id: UUID`
  - `grn_number: str`
  - `status: GoodsReceiptStatus`
  - `received_at: datetime` (UTC)
  - `approved_at: Optional[datetime]` (UTC)
  - `customer_name: str`
  - `customer_code: str`
  - `warehouse_name: str`
  - `booking_number: Optional[str]`
  - `vehicle_number: str`
  - `driver_name: Optional[str]`
  - `weighbridge_slip_number: Optional[str]`
  - `gross_weight: Decimal`
  - `tare_weight: Decimal`
  - `net_weight: Decimal`
  - `weight_unit: str` (Default `"KG"`)
  - `total_produce_quantity: Decimal` (Sum of lines)
  - `produce_unit: CapacityUnit`
  - `created_by_user_name: Optional[str]` (Masked for customer)
  - `approved_by_user_name: Optional[str]` (Masked for customer)
  - `lines_summary: str` (e.g., `"Potato (Jyoti, Seed): 400.00 BAGS; Potato (Kufri, Full): 200.00 BAGS"`)

### Report 5: Outward / Dispatch History Report
- **Business Purpose:** Fulfillment audit of customer dispatch requests, loaded quantities, weighbridge exit weights, gate clearance, and pre-departure returns.
- **Primary Source Table:** `outward_dispatches` joined with `outward_orders`, `customers`, `warehouses`, `gate_passes`, and `users`.
- **Secondary CTE:** Pre-departure returns aggregated from `outward_dispatch_returns` grouped by dispatch ID.
- **Fields:**
  - `dispatch_id: UUID`
  - `dispatch_number: str`
  - `order_number: str`
  - `order_date: date`
  - `customer_name: str`
  - `customer_code: str`
  - `warehouse_name: str`
  - `status: DispatchStatus`
  - `unit: CapacityUnit`
  - `vehicle_number: Optional[str]`
  - `driver_name: Optional[str]`
  - `transporter_name: Optional[str]`
  - `weighbridge_slip_number: Optional[str]`
  - `gross_weight: Optional[Decimal]`
  - `tare_weight: Optional[Decimal]`
  - `net_weight: Optional[Decimal]`
  - `weight_unit: str`
  - `dispatched_at: Optional[datetime]` (UTC)
  - `gate_pass_number: Optional[str]`
  - `gate_pass_status: Optional[GatePassStatus]`
  - `departed_at: Optional[datetime]` (UTC)
  - `gross_dispatched_quantity: Decimal` ($\sum \text{items.dispatched\_quantity}$)
  - `returned_quantity: Decimal` ($\sum \text{returns.returned\_quantity}$)
  - `net_dispatched_quantity: Decimal` ($\text{gross} - \text{returns}$)
  - `dispatched_by_user_name: Optional[str]` (Masked for customer)

### Report 6: Booking & Reservation Report
- **Business Purpose:** Audit of space reservation commitments, fulfillment completion, and reservation expirations.
- **Primary Source Table:** `bookings` joined with `customers`, `warehouses`, and `booking_allocations`.
- **Fields:**
  - `booking_id: UUID`
  - `booking_number: str`
  - `booking_date: date`
  - `expected_arrival_date: date`
  - `expires_at: Optional[datetime]` (UTC)
  - `status: BookingStatus`
  - `customer_name: str`
  - `customer_code: str`
  - `warehouse_name: Optional[str]`
  - `commodity: str`
  - `variety: Optional[str]`
  - `requested_quantity: Decimal`
  - `received_quantity: Decimal`
  - `remaining_reserved_quantity: Decimal` (Computed: $\max(0, \text{requested} - \text{received})$ if unexpired and active, else `0.00`)
  - `capacity_unit: CapacityUnit`
  - `allocated_slots_count: int` (Masked for customer)
  - `is_active_reservation: bool` (Evaluated: `status IN ('PENDING', 'CONFIRMED', 'PARTIALLY_RECEIVED') AND (expires_at IS NULL OR expires_at > NOW())`)

### Report 7: Stock Movement Ledger Report
- **Business Purpose:** Immutable compliance and forensic tracking of every physical inventory change across the cold storage facility.
- **Primary Source Table:** `stock_movements` joined with `inventory_batches`, `storage_slots` (source and destination), and `users`.
- **Fields:**
  - `movement_id: UUID`
  - `created_at: datetime` (UTC)
  - `movement_type: StockMovementType` (`INWARD`, `OUTWARD`, `TRANSFER`, `ADJUSTMENT`)
  - `batch_number: str`
  - `commodity: str`
  - `variety: str`
  - `quantity: Decimal`
  - `unit: CapacityUnit`
  - `source_slot_code: Optional[str]`
  - `destination_slot_code: Optional[str]`
  - `reference_type: str` (`GOODS_RECEIPT`, `OUTWARD_DISPATCH`, `DISPATCH_RETURN`, `INTERNAL_TRANSFER`, `STOCK_ADJUSTMENT`, `PHYSICAL_COUNT`)
  - `reference_id: Optional[UUID]`
  - `performed_by_user_name: Optional[str]`
  - `remarks: Optional[str]`

### Report 8: Batch Storage Ageing Report
- **Business Purpose:** Produce inventory ageing analysis by elapsed storage duration, supporting FIFO dispatch prioritization and decay risk management.
- **Primary Source Table:** `inventory_batches` joined with `customers`, `warehouses`, and `batch_locations`.
- **Ageing Calculation:**
  $$\text{Days in Storage} = \text{CURRENT\_DATE} - \text{inventory\_batches.received\_date}$$
- **Ageing Brackets:**
  1. `0-30 Days`: Fresh receipts
  2. `31-60 Days`: Standard storage
  3. `61-90 Days`: Maturing lot
  4. `91-180 Days`: Extended storage (Priority dispatch candidate)
  5. `>180 Days`: Critical ageing (Mandatory inspection required)
- **Fields:**
  - `batch_id: UUID`
  - `batch_number: str`
  - `customer_name: str`
  - `customer_code: str`
  - `warehouse_name: str`
  - `slot_codes: Optional[List[str]]` (Masked for customer)
  - `commodity: str`
  - `variety: str`
  - `grade: Optional[str]`
  - `original_quantity: Decimal`
  - `current_quantity: Decimal`
  - `unit: CapacityUnit`
  - `received_date: date`
  - `days_in_storage: int`
  - `ageing_bracket: str` (`"0-30"`, `"31-60"`, `"61-90"`, `"91-180"`, `">180"`)
  - `status: BatchStatus`

---

## 4. RBAC and Customer Isolation Matrix

| Report Path & Action | `OWNER` | `WAREHOUSE_MANAGER` | `STAFF` | `CUSTOMER` | Customer Masking & Sandboxing Enforcement |
|---|---|---|---|---|---|
| `GET /reports/current-stock` | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | `customer_id` derived from `current_user.customer_id`. Explicit 403 on override attempt. **Mask slot topology** (`slot_code`, `slot_id`, `floor`, `chamber` $\rightarrow$ `None`). |
| `GET /reports/current-stock/export` | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | Same as above. CSV column headers omit slot/chamber/floor. |
| `GET /reports/capacity-utilization` | **ALLOW** | **ALLOW** | **ALLOW** | **DENY (403)** | Facility structural capacity is internal operational data. Customer role blocked at routing layer. |
| `GET /reports/capacity-utilization/export` | **ALLOW** | **ALLOW** | **ALLOW** | **DENY (403)** | Blocked at routing layer. |
| `GET /reports/customer-stock` | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | Scope restricted to `current_user.customer_id`. Slot codes masked. |
| `GET /reports/customer-stock/export` | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | Same as above. CSV excludes slot codes. |
| `GET /reports/inward-history` | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | Scope restricted to `current_user.customer_id`. Creator and approver staff names omitted. |
| `GET /reports/inward-history/export` | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | Same as above. |
| `GET /reports/outward-history` | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | Scope restricted to `current_user.customer_id`. Internal picker/dispatcher names omitted. |
| `GET /reports/outward-history/export` | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | Same as above. |
| `GET /reports/bookings-reservations` | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | Scope restricted to `current_user.customer_id`. Internal slot allocation counts omitted. |
| `GET /reports/bookings-reservations/export` | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | Same as above. |
| `GET /reports/stock-ledger` | **ALLOW** | **ALLOW** | **ALLOW** | **DENY (403)** | Forensic movement ledger discloses internal slot moves, transfers, and operator actions. Customer role blocked. |
| `GET /reports/stock-ledger/export` | **ALLOW** | **ALLOW** | **ALLOW** | **DENY (403)** | Blocked at routing layer. |
| `GET /reports/batch-ageing` | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | Scope restricted to `current_user.customer_id`. Slot codes masked. |
| `GET /reports/batch-ageing/export` | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** | Same as above. |

### Customer Sandboxing Code Rule:
```python
def enforce_customer_scoping(
    current_user: User,
    requested_customer_id: Optional[uuid.UUID] = None,
) -> uuid.UUID:
    """Enforce strict customer isolation with explicit 403 on parameter override."""
    if current_user.role == UserRole.CUSTOMER:
        if not current_user.customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customer user account is not linked to a customer record.",
            )
        if requested_customer_id and requested_customer_id != current_user.customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customers are not permitted to access data for other customer accounts.",
            )
        return current_user.customer_id
    if not requested_customer_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="customer_id query parameter is required for internal staff queries.",
        )
    return requested_customer_id
```

---

## 5. Pagination and CSV Streaming Design

### 5.1 JSON Pagination Standard
Following existing ColdChain360 conventions established in [`inventory.py`](file:///d:/ColdChain360/backend/app/schemas/inventory.py#L57) and [`outward.py`](file:///d:/ColdChain360/backend/app/schemas/outward.py#L242):
- `limit: int = Query(50, ge=1, le=100)`
- `offset: int = Query(0, ge=0)`
- Response envelope:
  ```python
  class ReportPageResponse(BaseModel, Generic[T]):
      items: List[T]
      total: int
      limit: int
      offset: int
      summary: Optional[Dict[str, Any]] = None  # e.g., unit totals
  ```
- Two-query execution pattern:
  1. Count query: `SELECT COUNT(*) FROM (...)` (applying identical `WHERE` clauses).
  2. Page query: `SELECT ... LIMIT :limit OFFSET :offset`.

### 5.2 Bounded CSV Streaming Engine Architecture

```
+----------------------------------------------------------------------------------------------------+
|                                    BOUNDED CSV STREAMING ARCHITECTURE                              |
+----------------------------------------------------------------------------------------------------+
| 1. HTTP Request GET /api/v1/reports/{report}/export                                                |
|    - Validates JWT, tenant organization_id, and RBAC permissions                                  |
|    - Validates date window (max 365 days) and query filters                                        |
|                                                                                                    |
| 2. Count Pre-Flight Check                                                                           |
|    - Executes fast COUNT(*) with filters                                                           |
|    - If count > 50,000: Raises HTTP 400 ("Export exceeds 50,000 rows. Narrow your filters.")       |
|                                                                                                    |
| 3. FastAPI StreamingResponse(content=stream_generator(), media_type="text/csv")                   |
|    - Headers: Content-Disposition: attachment; filename="{report_name}_{timestamp}.csv"           |
|                                                                                                    |
| 4. Async Generator Execution (stream_generator)                                                    |
|    - Yields UTF-8 BOM (\ufeff) for seamless Excel UTF-8 recognition                                |
|    - Yields CSV Header row                                                                         |
|    - Executes db.stream(stmt.execution_options(yield_per=1000))                                    |
|    - Iterates chunks of 1,000 rows                                                                 |
|    - In-Memory Buffer: io.StringIO()                                                               |
|    - Cell-Level Formula Injection Sanitization (_sanitize_csv_cell)                                |
|    - Yields string chunk, buffer.seek(0), buffer.truncate(0)                                       |
|    - Constant memory footprint: O(chunk_size) < 1.0 MB                                             |
|                                                                                                    |
| 5. Cancellation & Exception Handling (try ... finally)                                             |
|    - On client disconnect (asyncio.CancelledError) or network abort:                               |
|    - finally: closes AsyncResult, releases server-side cursor, releases DB connection to pool      |
+----------------------------------------------------------------------------------------------------+
```

### 5.3 Critical CSV Security: Spreadsheet Formula Injection Prevention
If user-provided data (e.g. commodity name, vehicle registration, remarks, or notes) begins with sensitive formula trigger characters, spreadsheet applications (Excel, LibreOffice, Google Sheets) execute dynamic formulas or system commands (`=cmd|' /C ...'!A0`).

**Sanitization Rule:**
Any string value beginning with `=`, `+`, `-`, `@`, `\t`, or `\r` must be escaped by prefixing a single quote `'`:
```python
def sanitize_csv_field(val: Any) -> Any:
    """Prevent CSV formula injection by quoting command triggers."""
    if val is None:
        return ""
    if isinstance(val, (int, float, Decimal)):
        return val
    s = str(val).strip()
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{s}"
    return s
```

### 5.4 Null Values, Formatting, and Encoding
1. **Null Values:** Emitted strictly as empty strings `""`, never the string `"None"` or `"null"`.
2. **Decimals:** Explicitly quantized and formatted to two decimal places: `f"{val:.2f}"`.
3. **Dates & Timestamps:**
   - Dates: ISO 8601 `YYYY-MM-DD`.
   - Timestamps: ISO 8601 UTC `YYYY-MM-DD HH:MM:SS UTC`.
4. **Excel Compatibility:** Prepend byte order mark `\ufeff` (UTF-8 BOM) at the start of the stream so Excel automatically parses UTF-8 produce names and accents correctly without garbling characters.

---

## 6. Date Filtering and Timestamp Semantics

### 6.1 Strict UTC Date Boundaries
As approved in Phase 3C.1, ColdChain360 operates on UTC calendar days. Date filtering parameters `from_date: Optional[date]` and `to_date: Optional[date]` must be converted to UTC datetime boundaries:
```python
def resolve_date_filter_boundaries(
    from_date: Optional[date],
    to_date: Optional[date],
    default_days_back: int = 30,
    max_days_allowed: int = 365,
) -> Tuple[datetime, datetime]:
    """
    Convert date filters to inclusive UTC datetime boundaries.
    Enforces maximum date window guardrail.
    """
    today_utc = datetime.now(timezone.utc).date()

    end_d = to_date if to_date else today_utc
    start_d = from_date if from_date else (end_d - timedelta(days=default_days_back))

    if start_d > end_d:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"from_date ({start_d}) cannot be after to_date ({end_d}).",
        )

    if (end_d - start_d).days > max_days_allowed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Date range cannot exceed {max_days_allowed} days. Requested: {(end_d - start_d).days} days.",
        )

    from_datetime = datetime.combine(start_d, time.min).replace(tzinfo=timezone.utc)
    to_datetime = datetime.combine(end_d, time.max).replace(tzinfo=timezone.utc)
    return from_datetime, to_datetime
```

### 6.2 Timestamp Filtering Target per History Report
- **Inward / GRN History:** Filters on `goods_receipts.received_at >= :from_datetime AND goods_receipts.received_at <= :to_datetime`.
- **Outward / Dispatch History:** Filters on `outward_dispatches.dispatched_at >= :from_datetime AND outward_dispatches.dispatched_at <= :to_datetime` (or `created_at` for undispatched draft shipments).
- **Stock Movement Ledger:** Filters on `stock_movements.created_at >= :from_datetime AND stock_movements.created_at <= :to_datetime`.
- **Booking & Reservations:** Filters on `bookings.booking_date >= :start_d AND bookings.booking_date <= :end_d` (or `expected_arrival_date`).

### 6.3 Documented India / IST Operational Implication
UTC calendar days reset at `00:00:00 UTC`, which corresponds to `05:30:00 AM IST`. Operational warehouse receipts occurring between 12:00:00 AM IST and 05:29:59 AM IST fall into the previous UTC day. This is a documented MVP architectural characteristic, consistent with Phase 3C.1. Configurable warehouse-local timezones are deferred to a post-MVP phase.

---

## 7. Query/Index Plan and Potential Missing Indexes

### 7.1 Existing Migration 009 Composite Index Utilization

| Target Report | Existing Migration 009 Index | Optimization Mechanism |
|---|---|---|
| Report 7 (Ledger) | `ix_stock_movements_org_type_created`<br>`(organization_id, movement_type, created_at DESC)` | Exact seek on tenant + movement type, pre-sorted index traversal on `created_at DESC`. Eliminates sort nodes. |
| Report 7 (Ledger) | `ix_stock_movements_org_created`<br>`(organization_id, created_at DESC)` | Direct index scan on tenant with pre-sorted chronologic retrieval. |
| Report 4 (Inward History) | `ix_goods_receipts_org_received_at`<br>`(organization_id, received_at DESC)` | Indexed range scan on tenant + received date range. |
| Report 4 (Approved GRNs) | `ix_goods_receipts_org_status_approved`<br>`(organization_id, status, approved_at DESC)` | Immediate seek on approved receipts with pre-sorted approval date. |
| Report 5 (Outward History) | `ix_outward_dispatches_org_status_dispatched`<br>`(organization_id, status, dispatched_at DESC)` | Fast range scan for dispatched outward shipments. |
| Report 8 (Batch Ageing) | `ix_inventory_batches_org_status_received`<br>`(organization_id, status, received_date)` | Tenant-scoped seek on active batches pre-sorted by receipt date. |
| Report 3 (Customer Stock) | `ix_inventory_batches_org_customer_status`<br>`(organization_id, customer_id, status)` | Fast index scan isolating a specific customer's active batches. |
| Report 2 (Capacity) | `ix_storage_slots_org_status_unit`<br>`(organization_id, status, capacity_unit)` | Index-only scan for slot status and unit capacity rollups. |

### 7.2 Potential Missing Composite Indexes (Post-MVP / Phase 3E Evaluation)
While Migration 009 provides outstanding coverage for the primary queries, the following candidate indexes were identified during query plan review for future optimization:
1. `outward_dispatches(organization_id, created_at DESC)`: For outward history filtering across all statuses (including `DRAFT`, `PICKING`, `CANCELLED` where `dispatched_at` is `NULL`).
2. `bookings(organization_id, expected_arrival_date ASC)`: For booking pipeline filtering and arrival scheduling.
3. `batch_locations(organization_id, storage_slot_id, current_quantity)`: Partial index where `current_quantity > 0` for ultra-fast slot inventory lookups on million-row warehouses.

> [!NOTE]
> Per the user's explicit directive, **no new migrations or database indexes are added during this Phase 3D architecture audit**. Migration 009 remains the active database head.

---

## 8. Performance and Memory Risks

### Risk 1: Unbounded Joins & Cartesian Multiplication
- **Hazard:** Joining line items or allocations directly into header queries duplicates header quantities. For example, joining `goods_receipt_lines` onto `goods_receipts` while calculating net weight would multiply `net_weight` by the number of line items!
- **Mitigation:** Strict separation of grain. All aggregations across 1:N relations must occur in independent subqueries or CTEs grouped by parent ID prior to joining.

### Risk 2: Memory Spikes from In-Memory CSV Generation
- **Hazard:** Calling `.all()` on a 50,000-record query and serializing it into a giant string in RAM can consume 150–300 MB of memory per request, triggering OOM container crashes.
- **Mitigation:** True chunked streaming using `session.stream()` with `yield_per(1000)` and `io.StringIO()`. Memory consumption remains bounded at $< 1.0\text{ MB}$ regardless of export row count.

### Risk 3: Database Connection Pool Exhaustion on Slow Clients
- **Hazard:** In PostgreSQL with `asyncpg`, a server-side cursor holds an active transaction and pins a database connection from the connection pool until streaming finishes. If multiple users on slow mobile networks download large exports simultaneously, the connection pool (default pool size: 5–20) could be exhausted, blocking other API operations!
- **Mitigation:**
  1. Enforce strict **50,000 row cap** per export.
  2. Enforce strict **365-day maximum date window** per export.
  3. Pre-flight count check: If matching rows exceed 50,000, reject the request immediately with `HTTP 400 Bad Request` *before* opening a server-side cursor.

### Risk 4: Mid-Stream Client Abort & Connection Leaks
- **Hazard:** A user cancels the download or closes their browser tab mid-export. If the generator does not trap `asyncio.CancelledError`, the server-side cursor and transaction may remain dangling.
- **Mitigation:** Wrap the async generator in a robust `try ... finally` block ensuring explicit cursor closure and session commit/rollback.

---

## 9. Required Tests and PostgreSQL Verification Strategy

### 9.1 Unit & Integration Test Matrix (`backend/tests/test_reports.py`)

A comprehensive test suite of at least 25 dedicated test scenarios must be implemented:

1. **Common Foundations & Guardrails:**
   - `test_report_date_boundary_validation`: Validates 365-day cap rejection (400), `from_date > to_date` rejection (400), and UTC midnight boundaries.
   - `test_report_export_row_cap`: Simulates export exceeding 50,000 rows, asserting pre-flight 400 rejection.
   - `test_csv_formula_injection_sanitization`: Asserts leading `=`, `+`, `-`, `@` characters are safely escaped with `'`.
   - `test_csv_null_value_and_decimal_formatting`: Asserts `None` renders as `""` and Decimals render as `#.##`.

2. **Report 1 (Current Stock):**
   - `test_current_stock_aggregation_and_unit_segregation`: Verifies multi-slot batches and multi-unit facilities.
   - `test_current_stock_customer_sandboxing_and_slot_masking`: Verifies customer user sees only own stock and has `slot_code`, `chamber`, and `floor` masked to `None`.
   - `test_current_stock_csv_export`: Verifies streaming CSV generation and header correctness.

3. **Report 2 (Warehouse Capacity):**
   - `test_capacity_report_slot_first_accounting`: Verifies nominal, physical, reserved, and unclamped signed available capacity.
   - `test_capacity_report_rbac_customer_forbidden`: Asserts `CUSTOMER` role receives `HTTP 403 Forbidden`.
   - `test_capacity_report_csv_export`: Verifies capacity CSV export for warehouse managers.

4. **Report 3 (Customer Stock):**
   - `test_customer_stock_report_isolation`: Verifies customer sees only own batches; staff can query any customer within tenant; cross-tenant query returns 404.
   - `test_customer_stock_csv_export`: Verifies customer statement CSV.

5. **Report 4 (Inward / GRN History):**
   - `test_inward_history_date_filtering`: Verifies inclusive date boundaries and status filtering.
   - `test_inward_history_customer_sandboxing`: Verifies customer role sees only their receipts with staff names masked.
   - `test_inward_history_csv_export`: Verifies GRN CSV export.

6. **Report 5 (Outward / Dispatch History):**
   - `test_outward_history_gross_returns_and_net`: Verifies gross dispatched, pre-departure returns, and net dispatched quantities.
   - `test_outward_history_customer_sandboxing`: Verifies customer isolation.
   - `test_outward_history_csv_export`: Verifies dispatch CSV export.

7. **Report 6 (Bookings & Reservations):**
   - `test_bookings_report_active_reservations_filter`: Verifies active vs expired/completed reservations.
   - `test_bookings_report_customer_sandboxing`: Verifies customer isolation.
   - `test_bookings_report_csv_export`: Verifies booking CSV export.

8. **Report 7 (Stock Movement Ledger):**
   - `test_stock_ledger_immutable_chronology`: Verifies strict `(created_at DESC, id DESC)` ordering.
   - `test_stock_ledger_rbac_customer_forbidden`: Asserts `CUSTOMER` role receives `HTTP 403 Forbidden`.
   - `test_stock_ledger_csv_export`: Verifies ledger CSV export for compliance audit.

9. **Report 8 (Batch Storage Ageing):**
   - `test_batch_ageing_bracket_bucketing`: Verifies calculation of days in storage and bracket classification (`0-30`, `31-60`, `61-90`, `91-180`, `>180`).
   - `test_batch_ageing_customer_sandboxing`: Verifies customer isolation.
   - `test_batch_ageing_csv_export`: Verifies ageing CSV export.

10. **Live PostgreSQL 16 Parity:**
    - `test_live_postgresql_report_queries`: Executes reporting queries against live PostgreSQL container `coldchain360_db` to verify index utilization and execution plans.

---

## 10. Recommended Implementation Subphases and Acceptance Criteria

To maintain code quality and prevent regressions, Phase 3D should be sequenced into 5 distinct subphases:

```
+----------------------------------------------------------------------------------------------------+
|                                PHASE 3D IMPLEMENTATION SEQUENCING                                  |
+----------------------------------------------------------------------------------------------------+
| Phase 3D.1: Foundations, Schemas & Common Utilities                                               |
| - Implement Pydantic response and filter schemas in backend/app/schemas/reports.py                 |
| - Implement CSV sanitization, formatting, and date boundary utilities                              |
| - Implement common count/pagination helpers                                                        |
+----------------------------------------------------------------------------------------------------+
| Phase 3D.2: Current Stock, Capacity & Customer Stock Reports                                       |
| - Implement service functions for Reports 1, 2, and 3 in backend/app/services/report_service.py     |
| - Implement JSON API endpoints in backend/app/api/v1/endpoints/reports.py                          |
| - Implement customer sandboxing and slot topology masking                                          |
+----------------------------------------------------------------------------------------------------+
| Phase 3D.3: Inward History, Outward History & Booking Reports                                      |
| - Implement service functions for Reports 4, 5, and 6                                              |
| - Implement JSON API endpoints with date-range filtering and net dispatch calculation              |
+----------------------------------------------------------------------------------------------------+
| Phase 3D.4: Stock Movement Ledger & Batch Ageing Reports                                           |
| - Implement service functions for Reports 7 and 8                                                  |
| - Implement age-bracket bucketing and immutable ledger chronological feeds                         |
| - Implement RBAC safeguards blocking customer access to Report 7                                   |
+----------------------------------------------------------------------------------------------------+
| Phase 3D.5: Bounded Streaming CSV Engine & Export Endpoints                                        |
| - Implement generic async CSV streaming generator with server-side cursor support                  |
| - Mount /export endpoints for all 8 reports                                                        |
| - Implement pre-flight 50k row guardrail and Excel UTF-8 BOM encoding                              |
+----------------------------------------------------------------------------------------------------+
```

### Acceptance Criteria for Phase 3D
1. **Mathematical & Inventory Truth:** Physical stock derives strictly from `BatchLocation.current_quantity`; inward reservations derive strictly from `BookingAllocation`; capacity is calculated slot-first.
2. **Produce Unit Segregation:** Quantities are strictly segregated and grouped by `CapacityUnit`; incompatible units are never summed.
3. **Tenant & Customer Sandboxing:** Tenant scoping is enforced in every SQL query. Customer users can only access permitted reports and their own records; internal warehouse slot layouts and operational reports (Capacity and Ledger) return `HTTP 403 Forbidden`.
4. **Export Safety & Boundaries:** CSV exports enforce a 50,000-row pre-flight limit and a 365-day date range cap. Formula injection characters are sanitized.
5. **Constant Memory Streaming:** Streaming exports maintain an $O(\text{chunk\_size})$ memory footprint ($< 1$ MB) through chunked iteration.
6. **Zero Regression:** All 212 existing tests continue to pass.

---

## 11. Explicit Limitations and Deferred Features

1. **Storage Ageing vs. Expiry Date:**
   `InventoryBatch` possesses a `received_date: date` column but **does not contain an `expiry_date` column**. Report 8 calculates elapsed storage duration ($\text{CURRENT\_DATE} - \text{received\_date}$) into age brackets. Biological shelf-life and expiration forecasting are deferred to a future schema migration.
2. **UTC Calendar Day Boundary:**
   All date filtering and daily throughput boundaries operate strictly on UTC `[00:00:00 UTC, 23:59:59.999999 UTC]`. For facilities operating in India Standard Time (IST, UTC+05:30), the reporting day resets at 05:30:00 AM IST. Configurable tenant/facility local timezones are deferred.
3. **Point-in-Time Historical Stock Snapshots:**
   Current Stock and Batch Ageing provide real-time point-in-time visibility of active inventory. Historical stock balance reconstruction (e.g. "What was Customer X's stock balance on 15-November-2025?") is out of scope for Phase 3D and deferred to a dedicated historical snapshot engine.
4. **Document Formats (PDF/Excel):**
   Phase 3D implements streaming CSV exports. Native Microsoft Excel binary (`.xlsx`) and PDF generation are deferred to post-MVP reporting enhancements.

---

## 12. Final Architecture Verdict

### Verdict: **READY WITH DOCUMENTED LIMITATIONS**

### Justification:
1. **Schema & Service Alignment:** The authoritative source-of-truth mapping, slot-first capacity accounting, produce unit segregation, and customer isolation mechanisms are completely established in the codebase and proven by Phase 3C/3C.1.
2. **Driver Parity:** The `postgresql+asyncpg` production stack and `sqlite+aiosqlite` test harness support server-side streaming and async chunked iteration when collection-loading relationships are excluded from flat reporting queries.
3. **Index Readiness:** Migration 009 provides composite indexes for throughput, ledger chronology, batch ageing, customer scoping, and slot health aggregations.
4. **Security & Data Isolation:** Strict RBAC rules, customer sandboxing with explicit 403 rejections, internal slot topology masking, and formula injection sanitization are fully designed.
5. **Documented Limitations:** The lack of `expiry_date`, the UTC calendar boundary behavior, the 50,000-row export cap, and point-in-time scope are explicitly documented and acknowledged.

The architecture is sound, complete, and ready for Phase 3D implementation.
