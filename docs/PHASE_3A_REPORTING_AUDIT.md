# ColdChain360 — Phase 3A Architecture Audit: Dashboard & Reporting

**Status:** Architecture Blueprint & Reporting Design (Read-Only Audit)  
**Author:** Senior Backend Architect & WMS Specialist  
**Target Phase:** Phase 3 (Dashboard & Analytics Subsystem)  
**Repository State:** `D:\ColdChain360` (Commit `4bdd5e9`, Alembic revision `008_outward_dispatch_fulfillment`, branch `master`)  
**Previous Test Suite:** 193 tests (192 passed, 1 skipped, 0 failed)  
**Audit Mode:** STRICT READ-ONLY. No code modifications, migrations, or database changes applied.

---

## 1. Executive Summary & Existing Data Source Map

Phase 3 introduces the executive dashboard, operational metrics, and comprehensive reporting engine for ColdChain360. To ensure financial and operational truth, dashboard metrics and reports must derive strictly from **authoritative transactional tables**—never from unverified client inputs, denormalized caches, or disconnected assumptions.

### 1.1 Authoritative Source-of-Truth Mapping

Direct inspection of SQLAlchemy models ([`inventory.py`](file:///d:/ColdChain360/backend/app/models/inventory.py), [`warehouse.py`](file:///d:/ColdChain360/backend/app/models/warehouse.py), [`booking.py`](file:///d:/ColdChain360/backend/app/models/booking.py), [`goods_receipt.py`](file:///d:/ColdChain360/backend/app/models/goods_receipt.py), [`outward.py`](file:///d:/ColdChain360/backend/app/models/outward.py)), database migrations (001–008), and services establishes the following source-of-truth mapping:

| Metric / Domain | Authoritative Primary Source | Authoritative Aggregate / Supporting Source | Non-Authoritative / Anti-Patterns to Avoid |
|---|---|---|---|
| **Physical Stock by Slot** | `batch_locations.current_quantity` | Joined with `storage_slots`, `inventory_batches` | Do NOT use `goods_receipt_lines.quantity` (represents received tallies, not current balances). |
| **Physical Stock by Batch** | `inventory_batches.current_quantity` | Sum of child `batch_locations.current_quantity` (Invariant: Batch $\equiv \sum$ Locations) | Do NOT sum inward `stock_movements` without subtracting outward/transfers. |
| **Physical Stock by Warehouse / Chamber / Floor** | Rollup of `batch_locations` via `storage_slots.floor_id -> floors.chamber_id -> chambers.warehouse_id` | `BatchLocation.storage_slot_id` joined up the hierarchy tree | Do NOT query `warehouses` or `chambers` directly for stock quantities (they store static nominal capacities only). |
| **Customer-Wise Physical Stock** | `inventory_batches.current_quantity` where `customer_id = :id` | `BatchLocation` joined to `inventory_batches` for slot distribution | Do NOT use `bookings.requested_quantity` or `goods_receipts.net_weight`. |
| **Slot Nominal Capacity** | `storage_slots.capacity`, `storage_slots.capacity_unit` | Static configuration on slot master | Do NOT assume all slots share the same `CapacityUnit` (slots may be `BAGS`, `CRATES`, or `KG`). |
| **Occupied Capacity** | $\sum \text{BatchLocation.current\_quantity}$ for that slot | Verified against slot capacity unit | Do NOT aggregate stock across differing produce units into one single number. |
| **Inward Reservations (Bookings)** | $\sum \max(0, \text{reserved\_quantity} - \text{received\_quantity})$ on `booking_allocations` | Filter: `bookings.status IN ('PENDING', 'CONFIRMED', 'PARTIALLY_RECEIVED')` AND (`expires_at IS NULL` OR `expires_at > NOW()`) | Do NOT count `CANCELLED`, `EXPIRED`, or `COMPLETED` bookings. Do NOT count reservations whose goods have already arrived (`received_quantity`). |
| **Outward Reservations (Dispatches)** | $\sum \text{allocated\_quantity}$ (`DRAFT`/`PICKING`) or $\sum \text{picked\_quantity}$ (`PICKED`) on `outward_dispatch_items` | Filter: parent `outward_dispatches.status IN ('DRAFT', 'PICKING', 'PICKED')` | Do NOT count `DISPATCHED`, `CANCELLED`, or `RETURNED_TO_STOCK` dispatches (their reservations are already finalized or dropped). |
| **Available Capacity (Slot)** | $\text{Slot Capacity} - (\text{Physical Inventory} + \text{Inward Active Reservations})$ | Unclamped (can be negative if over-capacity) | Do NOT clamp with `MAX(0, ...)`. Over-capacity must be visibly surfaced. |
| **Available-to-Pick (ATP)** | $\text{BatchLocation.current\_quantity} - \text{Outward Active Reservations}$ | Per slot and batch (unclamped) | Do NOT subtract inward booking reservations from Available-to-Pick. |
| **Inward Physical Flow (Throughput)** | `stock_movements` with `movement_type = 'INWARD'` and `reference_type = 'GOODS_RECEIPT'` | `goods_receipts` with `status = 'APPROVED'` | Do NOT count `DRAFT` or `REJECTED` GRNs (they created zero physical stock). |
| **Outward Physical Flow (Throughput)** | `stock_movements` with `movement_type = 'OUTWARD'` and `reference_type = 'OUTWARD_DISPATCH'` | `outward_dispatches` with `status IN ('DISPATCHED', 'PARTIALLY_RETURNED')` | Do NOT count `DRAFT`, `PICKING`, or `PICKED` dispatches (stock has not left physical inventory). |
| **Pre-Departure Return Flow** | `stock_movements` with `movement_type = 'INWARD'` and `reference_type = 'DISPATCH_RETURN'` | `outward_dispatch_returns` audit log | Do NOT mutate historical `OUTWARD` stock movements (they are immutable audit records). |
| **Batch Quality Classification** | `inventory_batches.status` (`ACTIVE`, `QUARANTINE`, `DAMAGED`, `DEPLETED`) | `inventory_batch_status_logs` for status change audit trail | Do NOT look for quality flags in `stock_movements` (movements record physical quantity displacement only). |
| **Produce Ageing** | `CURRENT_DATE - inventory_batches.received_date` | Date arithmetic on `inventory_batches.received_date` | **LIMITATION:** Schema has NO `expiry_date` column on `inventory_batches`. Expiry cannot be reported without schema extension. |

---

## 2. Proposed MVP Executive & Operational Dashboard

### 2.1 Target Audiences and Scoping Rules

1. **`OWNER` & `WAREHOUSE_MANAGER`:** Full visibility across all facilities and customers belonging to `current_user.organization_id`. Includes optional `warehouse_id` query filter.
2. **`STAFF`:** Operational summary focused on active floor queues (draft GRNs to tally, dispatches to pick, gate passes pending departure).
3. **`CUSTOMER`:** Restricted self-service portal view showing only their own produce stock, active bookings, inward receipts, and outward dispatches.

---

### 2.2 Dashboard KPI Metrics & Formulations

```
+--------------------------------------------------------------------------------------------------+
|                                    COLDCHAIN360 EXECUTIVE DASHBOARD                              |
+------------------------------------+----------------------------------+--------------------------+
| 1. FACILITIES & SLOTS              | 2. PHYSICAL INVENTORY            | 3. STORAGE UTILIZATION   |
| Warehouses: 2                      | Bags: 14,500.00 BAGS             | Bags Occupied: 72.5%     |
| Total Slots: 120 (114 Active)      | Crates: 1,200.00 CRATES          | Crates Occupied: 40.0%   |
| Inactive / Maint: 6 slots          | Metric Tons: 0.00 TONS           | Over-Capacity Slots: 1   |
+------------------------------------+----------------------------------+--------------------------+
| 4. TODAY'S THROUGHPUT (INWARD)     | 5. TODAY'S THROUGHPUT (OUTWARD)  | 6. ACTIVE BATCH QUALITY  |
| Approved GRNs: 4                   | Authorized Dispatches: 3         | Active Batches: 28       |
| Received Produce: 850.00 BAGS      | Dispatched Produce: 620.00 BAGS  | Quarantined: 2 (150 BAGS)|
| Inward Net Weight: 42,500.00 KG    | Outward Net Weight: 31,000.00 KG | Damaged: 1 (25 BAGS)     |
|                                    | Returns Today: 1 (20.00 BAGS)    | Depleted Batches: 12     |
+------------------------------------+----------------------------------+--------------------------+
| 7. OPERATIONAL ACTION QUEUES       | 8. RECENT STOCK MOVEMENTS (LEDGER)| 9. WAREHOUSE ROLLUP      |
| Pending Bookings: 2                | [10:45] OUTWARD  -100 BAGS (S-01)| Central WH: 85% full     |
| Draft GRNs: 3                      | [10:12] INWARD   +250 BAGS (S-04)| North WH:   42% full     |
| Dispatches in Picking: 2           | [09:30] TRANSFER   50 BAGS (S->D)|                          |
| Vehicles at Gate: 1                |                                  |                          |
+------------------------------------+----------------------------------+--------------------------+
```

#### Metric 1: Facilities & Slot Health Overview
- **Calculation:**
  - `total_warehouses`: `COUNT(warehouses.id) WHERE organization_id = :org_id`
  - `total_chambers`: `COUNT(chambers.id) WHERE organization_id = :org_id`
  - `total_slots`: `COUNT(storage_slots.id) WHERE organization_id = :org_id`
  - `active_slots`: `COUNT(storage_slots.id) WHERE status NOT IN ('MAINTENANCE', 'INACTIVE')`
  - `maintenance_slots`: `COUNT(storage_slots.id) WHERE status = 'MAINTENANCE'`
  - `inactive_slots`: `COUNT(storage_slots.id) WHERE status = 'INACTIVE'`
- **Units:** Integer counts.
- **Tenant Scoping:** `WHERE organization_id = current_user.organization_id`.

#### Metric 2: Total Physical Inventory (Unit-Safe Grouping)
- **CRITICAL INVARIANT:** **Never sum quantities across different capacity units.**
- **Calculation:**
  ```sql
  SELECT 
      unit, 
      COALESCE(SUM(current_quantity), 0.00) AS total_physical_quantity
  FROM batch_locations
  WHERE organization_id = :org_id
  GROUP BY unit
  ORDER BY unit;
  ```
- **Output:** Map/List of `{ unit: "BAGS", quantity: 14500.00 }, { unit: "CRATES", quantity: 1200.00 }`.

#### Metric 3: Capacity & Occupancy Breakdown by Unit
- **Calculation:** Evaluates nominal capacity, physical stock, inward reservations, and available capacity grouped by `storage_slots.capacity_unit`:
  ```sql
  WITH slot_caps AS (
      SELECT 
          capacity_unit,
          COALESCE(SUM(capacity), 0.00) AS total_nominal_capacity
      FROM storage_slots
      WHERE organization_id = :org_id AND status != 'INACTIVE'
      GROUP BY capacity_unit
  ),
  phys_stock AS (
      SELECT 
          unit,
          COALESCE(SUM(current_quantity), 0.00) AS total_occupied
      FROM batch_locations
      WHERE organization_id = :org_id
      GROUP BY unit
  ),
  active_res AS (
      SELECT 
          ba.capacity_unit,
          COALESCE(SUM(GREATEST(0, ba.reserved_quantity - ba.received_quantity)), 0.00) AS total_reserved
      FROM booking_allocations ba
      JOIN bookings b ON b.id = ba.booking_id
      WHERE ba.organization_id = :org_id
        AND b.status IN ('PENDING', 'CONFIRMED', 'PARTIALLY_RECEIVED')
        AND (b.expires_at IS NULL OR b.expires_at > NOW())
      GROUP BY ba.capacity_unit
  )
  SELECT 
      c.capacity_unit,
      c.total_nominal_capacity,
      COALESCE(p.total_occupied, 0.00) AS physical_occupied,
      COALESCE(r.total_reserved, 0.00) AS inward_reserved,
      (c.total_nominal_capacity - (COALESCE(p.total_occupied, 0.00) + COALESCE(r.total_reserved, 0.00))) AS available_capacity,
      CASE 
          WHEN c.total_nominal_capacity > 0 
          THEN ROUND((COALESCE(p.total_occupied, 0.00) / c.total_nominal_capacity) * 100, 2)
          ELSE 0.00 
      END AS occupancy_percentage
  FROM slot_caps c
  LEFT JOIN phys_stock p ON p.unit = c.capacity_unit
  LEFT JOIN active_res r ON r.capacity_unit = c.capacity_unit;
  ```
- **Over-Capacity Slot Count:**
  Count of storage slots where `calculate_slot_capacity_accounting() < 0`.

#### Metric 4: Today's Inward & Outward Throughput
- **Date Boundary Semantics:**  
  Start of day: `DATE_TRUNC('day', NOW() AT TIME ZONE 'UTC')` (or tenant's local configured timezone offset).  
  End of day: current timestamp.
- **Inward Today:**
  - `approved_grns_count`: `COUNT(goods_receipts.id) WHERE status = 'APPROVED' AND approved_at >= :today_start`
  - `inward_produce_quantity`: `SUM(quantity) GROUP BY unit FROM stock_movements WHERE movement_type = 'INWARD' AND reference_type = 'GOODS_RECEIPT' AND created_at >= :today_start`
  - `inward_net_weight`: `SUM(net_weight) FROM goods_receipts WHERE status = 'APPROVED' AND approved_at >= :today_start`
- **Outward Today:**
  - `authorized_dispatches_count`: `COUNT(outward_dispatches.id) WHERE status IN ('DISPATCHED', 'PARTIALLY_RETURNED') AND dispatched_at >= :today_start`
  - `outward_produce_quantity`: `SUM(quantity) GROUP BY unit FROM stock_movements WHERE movement_type = 'OUTWARD' AND reference_type = 'OUTWARD_DISPATCH' AND created_at >= :today_start`
  - `outward_net_weight`: `SUM(net_weight) FROM outward_dispatches WHERE status IN ('DISPATCHED', 'PARTIALLY_RETURNED') AND dispatched_at >= :today_start`
  - `returns_today_count`: `COUNT(outward_dispatch_returns.id) WHERE created_at >= :today_start`
  - `returns_today_quantity`: `SUM(returned_quantity) GROUP BY unit FROM outward_dispatch_returns WHERE created_at >= :today_start`

#### Metric 5: Operational Action Queues (Actionable Bottlenecks)
- **Pending Bookings:** `COUNT(bookings.id) WHERE status = 'PENDING'` (requires manager review/confirmation).
- **Confirmed Bookings Awaiting Receipt:** `COUNT(bookings.id) WHERE status IN ('CONFIRMED', 'PARTIALLY_RECEIVED') AND expected_arrival_date <= CURRENT_DATE`.
- **Draft GRNs Pending Floor Approval:** `COUNT(goods_receipts.id) WHERE status = 'DRAFT'` (requires floor tally & weighbridge verification).
- **Confirmed Outward Orders Awaiting Dispatch:** `COUNT(outward_orders.id) WHERE status = 'CONFIRMED'` (ready for stock pick allocation).
- **Active Floor Dispatches:** `COUNT(outward_dispatches.id) WHERE status IN ('DRAFT', 'PICKING', 'PICKED')` (pickers currently active in warehouse).
- **Gate Passes Issued (Vehicles at Loading/Exit):** `COUNT(gate_passes.id) WHERE status = 'ISSUED'` (trucks loaded, awaiting security verification at gate).

#### Metric 6: Batch Quality & Quarantine Distribution
- **Active Batches:** `COUNT(id)`, `SUM(current_quantity) GROUP BY unit WHERE status = 'ACTIVE' AND current_quantity > 0`
- **Quarantined Batches:** `COUNT(id)`, `SUM(current_quantity) GROUP BY unit WHERE status = 'QUARANTINE' AND current_quantity > 0`
- **Damaged Batches:** `COUNT(id)`, `SUM(current_quantity) GROUP BY unit WHERE status = 'DAMAGED' AND current_quantity > 0`
- **Depleted Batches:** `COUNT(id) WHERE status = 'DEPLETED'`

#### Metric 7: Recent Stock Movements (Live Feed)
- **Query:** Top 10 most recent rows from `stock_movements` ordered by `created_at DESC`.
- **Fields:** `created_at`, `movement_type`, `batch_number`, `commodity`, `quantity`, `unit`, `source_slot_code`, `destination_slot_code`, `reference_type`, `performed_by_name`.

#### Metric 8: Warehouse-Wise Comparative Rollup Table
- **Per Warehouse Row:** `warehouse_id`, `warehouse_name`, `warehouse_code`, `total_slots`, `active_slots`, nominal capacity (by unit), occupied stock (by unit), active reservations (by unit), available capacity (by unit), and utilization percentage.

---

## 3. Proposed MVP Reports Engine

### Report 1: Current Stock Report
- **Purpose:** Full itemized visibility of all physical produce currently in cold storage.
- **Authoritative Table:** `batch_locations` joined with `inventory_batches`, `storage_slots`, `floors`, `chambers`, `warehouses`, and `customers`.
- **Filters:**
  - `warehouse_id: Optional[UUID]`
  - `chamber_id: Optional[UUID]`
  - `storage_slot_id: Optional[UUID]`
  - `customer_id: Optional[UUID]` (Enforced automatically for CUSTOMER users)
  - `commodity: Optional[str]`
  - `variety: Optional[str]`
  - `status: Optional[BatchStatus]` (`ACTIVE`, `QUARANTINE`, `DAMAGED`)
  - `min_quantity: Optional[Decimal]`
- **Pagination & Sorting:**
  - `limit: int = 50` (max 500)
  - `offset: int = 0`
  - `sort_by`: `warehouse_name`, `slot_code`, `batch_number`, `commodity`, `current_quantity`, `received_date` (default: `received_date ASC` for FIFO priority).
- **Response Fields:**
  `warehouse_name`, `chamber_name`, `floor_number`, `slot_code`, `batch_number`, `customer_name`, `customer_code`, `commodity`, `variety`, `grade`, `current_quantity`, `unit`, `received_date`, `days_in_storage`, `batch_status`.
- **Export Support:** CSV export enabled (`/api/v1/reports/current-stock/export`).

---

### Report 2: Warehouse Capacity & Utilization Report
- **Purpose:** Detailed capacity audit per storage slot, floor, chamber, and warehouse, identifying empty slots, fully occupied slots, reserved slots, and over-capacity exceptions.
- **Authoritative Tables:** `storage_slots` left-joined with `batch_locations` and active `booking_allocations`.
- **Filters:**
  - `warehouse_id: Optional[UUID]`
  - `chamber_id: Optional[UUID]`
  - `floor_id: Optional[UUID]`
  - `slot_status: Optional[SlotStatus]`
  - `capacity_unit: Optional[CapacityUnit]`
  - `only_over_capacity: bool = False`
  - `only_available: bool = False`
- **Pagination & Sorting:**
  - `limit: int = 50`, `offset: int = 0`
  - `sort_by`: `slot_code`, `capacity`, `available_capacity`, `occupancy_percentage` (default: `slot_code ASC`).
- **Response Fields:**
  `warehouse_name`, `chamber_name`, `floor_number`, `slot_code`, `slot_status`, `nominal_capacity`, `capacity_unit`, `physical_occupied`, `active_reservations`, `available_capacity`, `occupancy_percentage`, `is_over_capacity`, `stored_batches_count`.
- **Export Support:** CSV export enabled (`/api/v1/reports/capacity-utilization/export`).

---

### Report 3: Customer-Wise Stock Ledger Report
- **Purpose:** Summary and batch-level inventory balance statements for individual customers / depositors (used for client statements and billing reconciliation).
- **Authoritative Tables:** `inventory_batches` joined with `customers` and `batch_locations`.
- **Filters:**
  - `customer_id: Optional[UUID]` (Mandatory for CUSTOMER role; optional filter for OWNER/MANAGER)
  - `commodity: Optional[str]`
  - `variety: Optional[str]`
  - `status: Optional[BatchStatus]` (default: `ACTIVE`)
  - `warehouse_id: Optional[UUID]`
- **Pagination & Sorting:**
  - Grouped aggregation + detail rows.
  - `limit: int = 50`, `offset: int = 0`.
- **Response Fields:**
  `customer_name`, `customer_code`, `customer_type`, `commodity`, `variety`, `grade`, `batch_number`, `warehouse_name`, `slot_codes`, `original_quantity`, `current_quantity`, `unit`, `received_date`, `days_in_storage`, `status`.
- **Export Support:** CSV export enabled (`/api/v1/reports/customer-stock/export`).

---

### Report 4: Inward / GRN History Report
- **Purpose:** Historical log of all produce receipts, weighbridge gross/tare recordings, vehicle details, and line tallies.
- **Authoritative Tables:** `goods_receipts` joined with `goods_receipt_lines`, `customers`, `warehouses`, and `users`.
- **Filters:**
  - `from_date: Optional[date]` (default: 30 days ago)
  - `to_date: Optional[date]` (default: today)
  - `customer_id: Optional[UUID]`
  - `warehouse_id: Optional[UUID]`
  - `status: Optional[GoodsReceiptStatus]` (`DRAFT`, `APPROVED`, `REJECTED`, `CANCELLED`)
  - `vehicle_number: Optional[str]`
  - `grn_number: Optional[str]`
- **Pagination & Sorting:**
  - `limit: int = 50`, `offset: int = 0`
  - `sort_by`: `received_at`, `grn_number`, `net_weight` (default: `received_at DESC`).
- **Response Fields:**
  `grn_number`, `received_at`, `approved_at`, `status`, `customer_name`, `warehouse_name`, `booking_number`, `vehicle_number`, `driver_name`, `gross_weight`, `tare_weight`, `net_weight`, `weight_unit`, `total_produce_quantity`, `produce_unit`, `created_by_user`, `approved_by_user`, `lines_summary`.
- **Export Support:** CSV export enabled (`/api/v1/reports/inward-history/export`).

---

### Report 5: Outward / Dispatch History Report
- **Purpose:** Full audit trail of sales order dispatches, loading tallies, weighbridge weights, issued gate passes, and pre-departure returns.
- **Authoritative Tables:** `outward_dispatches` joined with `outward_orders`, `customers`, `gate_passes`, and `outward_dispatch_returns`.
- **Filters:**
  - `from_date: Optional[date]` (default: 30 days ago)
  - `to_date: Optional[date]` (default: today)
  - `customer_id: Optional[UUID]`
  - `warehouse_id: Optional[UUID]`
  - `status: Optional[DispatchStatus]`
  - `dispatch_number: Optional[str]`
  - `gate_pass_number: Optional[str]`
  - `vehicle_number: Optional[str]`
- **Pagination & Sorting:**
  - `limit: int = 50`, `offset: int = 0`
  - `sort_by`: `dispatched_at`, `created_at`, `dispatch_number` (default: `created_at DESC`).
- **Response Fields:**
  `dispatch_number`, `order_number`, `customer_name`, `warehouse_name`, `status`, `vehicle_number`, `driver_name`, `gate_pass_number`, `gate_pass_status`, `dispatched_at`, `departed_at`, `net_weight`, `weight_unit`, `total_allocated_quantity`, `total_picked_quantity`, `total_dispatched_quantity`, `total_returned_quantity`, `produce_unit`, `authorized_by_user`.
- **Export Support:** CSV export enabled (`/api/v1/reports/outward-history/export`).

---

### Report 6: Booking & Capacity Reservation Report
- **Purpose:** Audit of advance space reservations, fulfillment rates, received quantities against allocations, and expired reservations.
- **Authoritative Tables:** `bookings` joined with `booking_allocations`, `customers`, `warehouses`, and `storage_slots`.
- **Filters:**
  - `from_date: Optional[date]`
  - `to_date: Optional[date]`
  - `customer_id: Optional[UUID]`
  - `warehouse_id: Optional[UUID]`
  - `status: Optional[BookingStatus]` (`PENDING`, `CONFIRMED`, `PARTIALLY_RECEIVED`, `EXPIRED`, `CANCELLED`, `COMPLETED`)
  - `only_active_reservations: bool = False`
- **Pagination & Sorting:**
  - `limit: int = 50`, `offset: int = 0`
  - `sort_by`: `expected_arrival_date`, `booking_date`, `requested_quantity` (default: `expected_arrival_date ASC`).
- **Response Fields:**
  `booking_number`, `booking_date`, `expected_arrival_date`, `expires_at`, `status`, `customer_name`, `warehouse_name`, `commodity`, `variety`, `requested_quantity`, `received_quantity`, `remaining_reserved_quantity`, `capacity_unit`, `allocated_slots_count`.
- **Export Support:** CSV export enabled (`/api/v1/reports/bookings-reservations/export`).

---

### Report 7: Stock Movement Ledger Report
- **Purpose:** Immutable compliance and forensic ledger auditing every physical produce quantity change across the facility.
- **Authoritative Table:** `stock_movements` joined with `inventory_batches`, `storage_slots`, `users`, and reference entities.
- **Filters:**
  - `from_date: Optional[date]`
  - `to_date: Optional[date]`
  - `movement_type: Optional[StockMovementType]` (`INWARD`, `OUTWARD`, `TRANSFER`, `ADJUSTMENT`)
  - `batch_id: Optional[UUID]`
  - `batch_number: Optional[str]`
  - `storage_slot_id: Optional[UUID]`
  - `reference_type: Optional[str]` (`GOODS_RECEIPT`, `OUTWARD_DISPATCH`, `DISPATCH_RETURN`, `INTERNAL_TRANSFER`, `STOCK_ADJUSTMENT`, `PHYSICAL_COUNT`)
  - `performed_by_user_id: Optional[UUID]`
- **Pagination & Sorting:**
  - `limit: int = 50` (max 500)
  - `offset: int = 0`
  - `sort_by`: `created_at` (default: `created_at DESC` strict chronologic order).
- **Response Fields:**
  `movement_id`, `created_at`, `movement_type`, `batch_number`, `commodity`, `variety`, `quantity`, `unit`, `source_slot_code`, `destination_slot_code`, `reference_type`, `reference_number`, `performed_by_user_name`, `remarks`.
- **Export Support:** CSV export enabled (`/api/v1/reports/stock-ledger/export`).

---

### Report 8: Batch Storage Ageing Report (Schema-Supported Scope)
- **Detailed Evaluation against Current Database Schema:**
  - Direct inspection of [`backend/app/models/inventory.py`](file:///d:/ColdChain360/backend/app/models/inventory.py#L22-L65) confirms that `InventoryBatch` contains `received_date: Mapped[date]` ([Line 61](file:///d:/ColdChain360/backend/app/models/inventory.py#L61)).
  - **CRITICAL SCHEMA LIMITATION:** The model **does NOT contain an `expiry_date` column**. Expiration dates only exist on `bookings.expires_at` and `refresh_sessions.expires_at`.
  - Therefore, a true *Produce Expiry Report* cannot be implemented without adding an `expiry_date` column to `inventory_batches` via a future database migration.
  - However, the schema **fully supports a Produce Storage Ageing Report** based on elapsed days since receipt:
    $$\text{Days in Storage} = \text{CURRENT\_DATE} - \text{inventory\_batches.received\_date}$$
- **Ageing Bracket Buckets:**
  1. `0 - 30 Days` (Fresh receipt)
  2. `31 - 60 Days` (Normal storage)
  3. `61 - 90 Days` (Extended storage)
  4. `91 - 180 Days` (Ageing stock / priority dispatch candidate)
  5. `> 180 Days` (Critical ageing / inspection required)
- **Filters:**
  - `warehouse_id: Optional[UUID]`
  - `customer_id: Optional[UUID]`
  - `commodity: Optional[str]`
  - `ageing_bracket: Optional[str]` (`0-30`, `31-60`, `61-90`, `91-180`, `>180`)
  - `status: Optional[BatchStatus]` (`ACTIVE`, `QUARANTINE`, `DAMAGED`)
- **Pagination & Sorting:**
  - `limit: int = 50`, `offset: int = 0`
  - `sort_by`: `days_in_storage` (default: `days_in_storage DESC`).
- **Response Fields:**
  `batch_number`, `customer_name`, `warehouse_name`, `slot_codes`, `commodity`, `variety`, `grade`, `original_quantity`, `current_quantity`, `unit`, `received_date`, `days_in_storage`, `ageing_bracket`, `status`.
- **Export Support:** CSV export enabled (`/api/v1/reports/batch-ageing/export`).

---

## 4. Technical and Performance Review

### 4.1 Index Inspection & Query Optimization Analysis

Inspection of pg_indexes on PostgreSQL container `coldchain360_db` reveals existing indexes and index gaps:

```
Existing Single-Column Indexes (Satisfactory for simple PK/FK lookups):
- stock_movements: ix_stock_movements_organization_id, ix_stock_movements_batch_id, ix_stock_movements_created_at, ix_stock_movements_movement_type
- goods_receipts: ix_goods_receipts_organization_id, ix_goods_receipts_warehouse_id, ix_goods_receipts_status, ix_goods_receipts_customer_id
- outward_dispatches: ix_outward_dispatches_org_id, ix_outward_dispatches_status, ix_outward_dispatches_order_id
- inventory_batches: ix_inventory_batches_organization_id, ix_inventory_batches_customer_id, ix_inventory_batches_status
```

#### Identified Missing Composite Indexes for High-Performance Reporting

Because all queries in ColdChain360 are multi-tenant and enforce `WHERE organization_id = :org_id AND ...`, single-column indexes on date or status force PostgreSQL to perform Bitmap Index Scans and filter bitmaps in memory.

For Phase 3 reporting workloads, the following composite indexes are recommended in a dedicated migration:

| Target Table | Recommended Composite Index | Columns | Optimization Target |
|---|---|---|---|
| `stock_movements` | `ix_stock_movements_org_type_created` | `(organization_id, movement_type, created_at DESC)` | Today's throughput queries and ledger filtering |
| `stock_movements` | `ix_stock_movements_org_created` | `(organization_id, created_at DESC)` | Recent movements live dashboard feed |
| `goods_receipts` | `ix_goods_receipts_org_approved_at` | `(organization_id, status, approved_at DESC)` | Inward throughput and GRN history report |
| `outward_dispatches` | `ix_outward_dispatches_org_dispatched_at` | `(organization_id, status, dispatched_at DESC)` | Outward throughput and dispatch history report |
| `inventory_batches` | `ix_batches_org_status_received` | `(organization_id, status, received_date)` | Batch ageing report and FIFO candidate lookup |
| `inventory_batches` | `ix_batches_org_customer_status` | `(organization_id, customer_id, status)` | Customer-wise stock reports |
| `storage_slots` | `ix_slots_org_status_unit` | `(organization_id, status, capacity_unit)` | Slot capacity rollup and utilization metrics |

---

### 4.2 N+1 Query Elimination

In Phase 2E, [`inventory_service.py:get_inventory_summary`](file:///d:/ColdChain360/backend/app/services/inventory_service.py#L1400-L1406) exhibited a sequential loop:
```python
for wh in warehouses:
    wh_summary = await get_warehouse_inventory(db, org_id, wh.id)
```
Inside `get_warehouse_inventory`, it executed nested queries across chambers, floors, and slots. On a warehouse with 50 slots, this resulted in >100 round-trips!

**Mandatory Phase 3 Architecture Pattern:**
All dashboard KPIs and reports must execute set-oriented SQL aggregation queries using `GROUP BY`, CTEs, or window functions.
- Dashboard summary KPI card: Exactly **3 SQL queries** total (Facilities & Slots, Physical Stock & Quality by Unit, and Today's Throughput).
- Warehouse overview table: Exactly **1 SQL query** using `GROUP BY warehouses.id`.
- Report endpoints: Exactly **2 SQL queries** (one count query for total matching records, and one paginated select query fetching page records).

---

### 4.3 Large Report Streaming & Export Architecture

1. **Memory Protection:**  
   Loading 50,000 inventory or ledger records into a Python list before serializing to JSON or CSV causes extreme memory spikes and OOM container restarts.
2. **FastAPI StreamingResponse Pattern:**  
   Export endpoints will use `StreamingResponse(media_type="text/csv")` with an asynchronous generator that iterates over SQLAlchemy `yield_per(500)` batches:
   ```python
   async def stream_csv_export(query, db: AsyncSession, filename: str):
       async def row_generator():
           buffer = io.StringIO()
           writer = csv.writer(buffer)
           # Yield header
           writer.writerow(CSV_HEADERS)
           yield buffer.getvalue()
           buffer.seek(0)
           buffer.truncate(0)

           result = await db.stream(query)
           async for batch in result.yield_per(500):
               for row in batch:
                   writer.writerow(format_row(row))
               yield buffer.getvalue()
               buffer.seek(0)
               buffer.truncate(0)

       headers = {"Content-Disposition": f"attachment; filename={filename}"}
       return StreamingResponse(row_generator(), media_type="text/csv", headers=headers)
   ```
3. **Guardrails:**
   - Maximum export rows per query: Capped at **50,000 rows**.
   - Maximum date window per export: Capped at **365 days** (1 year).

---

### 4.4 Live SQL Aggregation vs. Background Caching

- **Analysis:**
  ColdChain360 is an operational B2B SaaS system where cold storage facilities operate between 1,000 and 500,000 active batch locations.
  On PostgreSQL 16 running on modern hardware (or containers with SSD storage), indexed aggregations on 100,000 rows execute in **5 ms to 25 ms**.
- **Architectural Decision:**
  **Live SQL aggregation is selected for the MVP.**  
  Redis, Celery, and PostgreSQL Materialized Views are explicitly **rejected** for Phase 3:
  - Materialized views require scheduled refreshes or complex trigger maintenance, introducing lag between physical floor movements and dashboard counts.
  - Redis adds infrastructure overhead and cache-invalidation bugs (e.g. stale available capacity causing operator confusion).
  - Live SQL aggregation guarantees 100% real-time consistency with physical warehouse movements.

---

## 5. API and Security Design

### 5.1 Endpoint Directory Structure

```
backend/app/api/v1/
├── endpoints/
│   ├── dashboard.py         <-- Mounted at /api/v1/dashboard
│   └── reports.py           <-- Mounted at /api/v1/reports
```

### 5.2 Endpoint Catalog & RBAC Access Matrix

| Endpoint Path | HTTP Method | Allowed Roles | Description |
|---|---|---|---|
| `/api/v1/dashboard/summary` | `GET` | `OWNER`, `WAREHOUSE_MANAGER`, `STAFF` | Tenant-wide executive & operational KPI summary. |
| `/api/v1/dashboard/warehouse-overview` | `GET` | `OWNER`, `WAREHOUSE_MANAGER`, `STAFF` | Warehouse comparative capacity and occupancy breakdown. |
| `/api/v1/dashboard/customer-summary` | `GET` | `CUSTOMER` | Customer self-service portal KPI summary (strictly bound to `current_user.customer_id`). |
| `/api/v1/reports/current-stock` | `GET` | `OWNER`, `WAREHOUSE_MANAGER`, `STAFF`, `CUSTOMER`* | Paginated current physical stock report (*CUSTOMER filtered to own stock). |
| `/api/v1/reports/current-stock/export` | `GET` | `OWNER`, `WAREHOUSE_MANAGER`, `STAFF`, `CUSTOMER`* | Streaming CSV export of current stock. |
| `/api/v1/reports/capacity-utilization` | `GET` | `OWNER`, `WAREHOUSE_MANAGER`, `STAFF` | Slot, floor, and warehouse capacity & utilization audit (HTTP 403 for CUSTOMER). |
| `/api/v1/reports/capacity-utilization/export` | `GET` | `OWNER`, `WAREHOUSE_MANAGER`, `STAFF` | Streaming CSV export of capacity utilization. |
| `/api/v1/reports/customer-stock` | `GET` | `OWNER`, `WAREHOUSE_MANAGER`, `STAFF`, `CUSTOMER`* | Customer produce balance statements. |
| `/api/v1/reports/customer-stock/export` | `GET` | `OWNER`, `WAREHOUSE_MANAGER`, `STAFF`, `CUSTOMER`* | Streaming CSV export of customer balances. |
| `/api/v1/reports/inward-history` | `GET` | `OWNER`, `WAREHOUSE_MANAGER`, `STAFF`, `CUSTOMER`* | GRN and goods receipt history. |
| `/api/v1/reports/inward-history/export` | `GET` | `OWNER`, `WAREHOUSE_MANAGER`, `STAFF`, `CUSTOMER`* | Streaming CSV export of inward history. |
| `/api/v1/reports/outward-history` | `GET` | `OWNER`, `WAREHOUSE_MANAGER`, `STAFF`, `CUSTOMER`* | Dispatch, order, and gate pass fulfillment history. |
| `/api/v1/reports/outward-history/export` | `GET` | `OWNER`, `WAREHOUSE_MANAGER`, `STAFF`, `CUSTOMER`* | Streaming CSV export of outward history. |
| `/api/v1/reports/bookings-reservations` | `GET` | `OWNER`, `WAREHOUSE_MANAGER`, `STAFF`, `CUSTOMER`* | Advance capacity reservations and booking fulfillment. |
| `/api/v1/reports/bookings-reservations/export` | `GET` | `OWNER`, `WAREHOUSE_MANAGER`, `STAFF`, `CUSTOMER`* | Streaming CSV export of bookings. |
| `/api/v1/reports/stock-ledger` | `GET` | `OWNER`, `WAREHOUSE_MANAGER`, `STAFF` | Forensic physical movement ledger (HTTP 403 for CUSTOMER). |
| `/api/v1/reports/stock-ledger/export` | `GET` | `OWNER`, `WAREHOUSE_MANAGER`, `STAFF` | Streaming CSV export of stock ledger. |
| `/api/v1/reports/batch-ageing` | `GET` | `OWNER`, `WAREHOUSE_MANAGER`, `STAFF`, `CUSTOMER`* | Produce storage ageing report by days in storage. |
| `/api/v1/reports/batch-ageing/export` | `GET` | `OWNER`, `WAREHOUSE_MANAGER`, `STAFF`, `CUSTOMER`* | Streaming CSV export of storage ageing. |

---

### 5.3 Security, Tenant Isolation & Data Protection Invariants

1. **Mandatory Tenant Scoping:**  
   Every query executed in the dashboard and reporting layer unconditionally injects:
   $$\text{WHERE organization\_id} == \text{current\_user.organization\_id}$$
2. **Customer Identity Sandboxing:**  
   When `current_user.role == UserRole.CUSTOMER`:
   - Any query parameter attempting to specify `customer_id` is forcefully overridden with `current_user.customer_id`.
   - Access to internal warehouse operational reports (`/reports/capacity-utilization`, `/reports/stock-ledger`, `/dashboard/summary`, `/dashboard/warehouse-overview`) raises `HTTP 403 Forbidden`.
   - Slot location codes (`storage_slot_id`, `slot_code`) are masked or excluded from customer export statements to prevent disclosing internal warehouse layout and security details.
3. **Financial / Commercial Data Privacy:**  
   Billing rates, customer contact details (phone, email), and tax IDs are excluded from general warehouse operational exports.
4. **Numeric / Decimal Precision:**  
   All quantities are cast and summed as `NUMERIC(12, 2)` / Python `Decimal`. Floating-point arithmetic (`float`) is strictly prohibited to prevent decimal drift.

---

## 6. Phase 2F Technical Debt Tracking & Phase 3B Resolution

The two follow-up items identified during the Phase 2F final review have been fully implemented, hardened, and verified in Phase 3B:

### Debt Item 1: `return_to_stock` Lock-Order Inversion Resolution — [RESOLVED & VERIFIED]
- **Issue:** In [`backend/app/services/outward_service.py:1234-1533`](file:///d:/ColdChain360/backend/app/services/outward_service.py#L1234-L1533), `return_to_stock` previously locked `StorageSlot` before `OutwardOrder`, while `create_outward_dispatch` and `authorize_dispatch` locked `OutwardOrder` before `StorageSlot`.
- **Resolution Applied in Phase 3B:** `return_to_stock` was refactored to acquire the row lock on `OutwardOrder` immediately after `GatePass` and prior to locking `OutwardOrderLine` and inventory resources (`StorageSlot`, `BatchLocation`, `InventoryBatch`).
- **Unified Global Lock Hierarchy:**
  $$\text{OutwardDispatch} \longrightarrow \text{GatePass} \longrightarrow \text{OutwardOrder} \longrightarrow \text{OutwardOrderLine (ASC)} \longrightarrow \text{StorageSlot (ASC)} \longrightarrow \text{BatchLocation (ASC)} \longrightarrow \text{InventoryBatch (ASC)}$$
- **Verification Result:** Verified on live PostgreSQL 16 via Scenario 49 (`test_concurrent_return_and_dispatch_creation_same_order`), confirming clean serialization, zero deadlocks, and exact quantity reconciliations.

### Debt Item 2: Automated Migration 008 Ambiguity Test — [RESOLVED & VERIFIED]
- **Issue:** Migration 008 contained an ambiguity guard raising `RuntimeError` when multiple Customer records shared the same normalized email within the organization ([`008_outward_dispatch_fulfillment.py:46-64`](file:///d:/ColdChain360/backend/alembic/versions/2026_03_02_0008-008_outward_dispatch_fulfillment.py#L46-L64)), but lacked a dedicated automated test.
- **Resolution Applied in Phase 3B:** Added Scenario 48 (`test_migration_008_ambiguity_aborts`) in `backend/tests/test_outward_dispatch.py`.
- **Verification Result:** Executed against isolated test tables in PostgreSQL; confirmed that two customers with identical emails (differing in case and whitespace) halt migration with `RuntimeError` matching `"Ambiguous customer email matches detected"` and leave `user.customer_id` strictly `NULL`.

---

## 7. Mandatory Data Correctness Invariants for Phase 3C & 3D

The following invariants must be adhered to during the implementation of Dashboard (Phase 3C) and Reporting (Phase 3D):

1. **Physical Inventory Source:**
   `BatchLocation.current_quantity` is the authoritative source for physical stock in slots.
   `InventoryBatch.current_quantity` is strictly an aggregate invariant: $\text{Batch.current\_quantity} \equiv \sum \text{BatchLocation.current\_quantity}$.
2. **Produce Unit Segregation:**
   Both `BatchLocation` and `InventoryBatch` contain the `unit: CapacityUnit` (`BAGS`, `CRATES`, `KG`). Quantities must strictly group by unit; incompatible units must never be summed.
3. **Slot-Level Capacity Calculation Prior to Rollup:**
   Capacity and occupancy calculations must be computed per slot first, then aggregated to warehouse/chamber:
   - $\text{Physical Stock} = \sum \text{BatchLocation.current\_quantity}$ for that slot.
   - $\text{Inward Active Reservations} = \sum \max(0, \text{reserved\_quantity} - \text{received\_quantity})$ for unexpired bookings in status `PENDING`, `CONFIRMED`, `PARTIALLY_RECEIVED`.
   - $\text{Available Capacity} = \text{Slot Capacity} - (\text{Physical Stock} + \text{Inward Reservations})$. Over-capacity remains signed and negative.
   - **Maintenance / Inactive Slots:** Nominal capacity is included in structural capacity, physical stock is counted in total physical inventory, but `usable_available_capacity` is strictly clamped to `0.00` (cannot receive new stock).
4. **Outward Dispatch Reservations Separate from Storage Capacity:**
   Outward dispatch allocations (`allocated_quantity`, `picked_quantity`) affect lot `available_to_pick`, not inward slot capacity.
5. **Throughput Metrics Disaggregation:**
   Show Gross Dispatched, Pre-Departure Returns, and Net Dispatched separately:
   $$\text{Net Dispatched} = \text{Gross Dispatched} - \text{Pre-departure Returns}$$
6. **Customer Sandboxing & Ownership Verification:**
   For users with `UserRole.CUSTOMER`, `customer_id` must be derived directly from `current_user.customer_id`. Any client-supplied customer or warehouse query filter must be ignored or rejected. Internal warehouse-wide endpoints must return HTTP 403 Forbidden.
7. **Streaming CSV Verification:**
   Streaming CSV exports must use asynchronous iterators with explicit session management and chunking to ensure constant memory footprint ($O(1)$) across large datasets.

---

## 8. Proposed Implementation Roadmap for Phase 3

```
+-------------------------------------------------------------------------------------------------+
|                                 PHASE 3 IMPLEMENTATION ROADMAP                                  |
+-------------------------------------------------------------------------------------------------+
| Phase 3B: Database Migration 009 & Follow-up Hardening [COMPLETE]                               |
| - Implement composite reporting indexes (Migration 009 applied and verified)                   |
| - Refactor return_to_stock lock acquisition order (Debt Item 1 resolved)                        |
| - Implement Migration 008 ambiguity test fixture (Debt Item 2 resolved)                         |
| - 195/195 tests passing, frontend build clean, Docker compose valid                             |
+-------------------------------------------------------------------------------------------------+
| Phase 3C: Core Dashboard Service & Endpoints                                                    |
| - Implement dashboard schemas in backend/app/schemas/dashboard.py                               |
| - Implement dashboard service in backend/app/services/dashboard_service.py                      |
| - Implement API endpoints in backend/app/api/v1/endpoints/dashboard.py                          |
| - Mount /api/v1/dashboard in api.py                                                             |
+-------------------------------------------------------------------------------------------------+
| Phase 3D: Reporting Service & Streaming CSV Engine                                              |
| - Implement report schemas in backend/app/schemas/reports.py                                    |
| - Implement report service in backend/app/services/report_service.py                            |
| - Implement streaming CSV generator                                                             |
| - Implement API endpoints in backend/app/api/v1/endpoints/reports.py                            |
| - Mount /api/v1/reports in api.py                                                               |
+-------------------------------------------------------------------------------------------------+
| Phase 3E: Automated Test Suite & Production Build                                               |
| - Implement test_dashboard.py and test_reports.py covering all 8 reports & RBAC rules           |
| - Verify 100% pass rate across entire regression suite                                          |
| - Frontend production build verification                                                        |
+-------------------------------------------------------------------------------------------------+
```

---

## 9. Acceptance Criteria for Phase 3

1. **Real-Time Accuracy:** Dashboard metrics reflect real-time physical inventory and approved transactions within <30 ms query latency.
2. **Unit Integrity:** Produce inventory is strictly segregated and displayed by `CapacityUnit`; incompatible units are never summed.
3. **Unclamped Capacity Visibility:** Slots and warehouses exceeding nominal capacity visibly display over-capacity quantities and trigger warning indicators.
4. **Tenant Isolation:** All queries unconditionally enforce `organization_id`; cross-tenant leakage returns HTTP 404 or empty sets.
5. **Customer RBAC Sandboxing:** Customer role users can only access customer-specific endpoints and their own data; internal warehouse reports return HTTP 403 Forbidden.
6. **Streaming Export Reliability:** Streaming CSV exports of up to 50,000 records complete without server memory spikes or timeouts.
7. **Zero Regression:** All 195 existing tests continue to pass.

---

## 10. Final Architecture Verdict

### Verdict: **READY FOR IMPLEMENTATION (WITH DOCUMENTED LIMITATIONS)**

- **Justification:**  
  The source-of-truth mapping, mathematical formulations, SQL aggregation queries, security rules, and streaming export patterns are completely defined and aligned with the existing Phase 2F schema. Phase 3B transaction and index hardening is complete.
- **Documented Limitation:**  
  As proven by source inspection, `InventoryBatch` contains `received_date` but lacks `expiry_date`. Report 8 will be implemented as a **Produce Storage Ageing Report** (based on elapsed storage days). True expiration date tracking is deferred to a future schema enhancement.
- **Next Step:** Proceed to **Phase 3C: Core Dashboard Service & Endpoints**.

