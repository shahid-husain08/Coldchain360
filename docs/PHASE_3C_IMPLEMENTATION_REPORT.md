# ColdChain360 — Phase 3C Implementation Report

**Implementation Target:** Phase 3C — Core Dashboard Services & APIs  
**Branch:** `master`  
**Previous Commit:** `de9b738`  
**Execution Date:** 2026-11-06  
**Status:** Complete & Fully Verified  

---

## 1. Executive Summary

Phase 3C delivers the core dashboard services and high-performance read-only API endpoints for ColdChain360, providing real-time visibility into cold storage capacity, physical inventory, daily inward/outward throughput, live operational bottlenecks, and customer-sandboxed balances.

### Delivered Endpoints
1. `GET /api/v1/dashboard/summary` — Organization-wide facility overview:
   - Categorized slot status counts (`AVAILABLE`, `PARTIAL`, `OCCUPIED`, `RESERVED`, `MAINTENANCE`, `INACTIVE`).
   - Unit-segregated physical inventory balances and distinct active batch counts.
   - Slot-first capacity accounting per produce unit: nominal capacity, physical stock, active inward reservations, available capacity, and occupancy percentage.
   - Facility-wide over-capacity slot count.
   - Current-day throughput disaggregation: Inward, Gross Outward, Pre-Departure Returns, and Net Outward (both produce quantities by unit and weighbridge net weights in KG).
   - Real-time operational bottleneck queues: pending bookings, confirmed bookings awaiting arrival, draft GRNs pending floor approval, confirmed outward orders awaiting dispatch, active picking dispatches, vehicles awaiting gate exit, quarantined batches, and damaged batches.
   - Deterministic live audit feed: 10 most recent stock movements.

2. `GET /api/v1/dashboard/warehouse-overview` — Comparative multi-site facility rollup:
   - Warehouse metadata (`id`, `name`, `code`, `is_active`).
   - Facility hierarchy counts: total chambers, total floors, total slots.
   - Slot status breakdown per warehouse.
   - Unit-segregated capacity accounting and occupancy % per warehouse.
   - Over-capacity slot count per warehouse.
   - Warehouse-scoped current-day throughput.

3. `GET /api/v1/dashboard/customer-summary` — Customer-specific sandboxed portal summary:
   - Physical produce stock segregated by unit with batch counts.
   - Active batch count.
   - Booking pipeline breakdown: `pending`, `confirmed`, `partially_received`, `completed`, `cancelled`.
   - Customer-scoped live activity feed (latest inward, outward, and ledger movements without internal slot/warehouse topology exposure).

---

## 2. Architectural Design & Invariants Enforced

### 2.1 Slot-First Capacity Accounting Invariant
Capacity is strictly computed at the individual storage slot level before being rolled up to chambers, floors, warehouses, or the organization:
$$\text{Available Capacity}_{\text{slot}} = \text{Nominal Capacity}_{\text{slot}} - (\text{Physical Stock}_{\text{slot}} + \text{Active Reservations}_{\text{slot}})$$
- **Physical Stock:** $\sum \text{BatchLocation.current\_quantity}$ for all batches residing in the slot.
- **Active Reservations:** $\sum \max(0, \text{reserved\_quantity} - \text{received\_quantity})$ for all `BookingAllocation` holds belonging to unexpired bookings in status `PENDING`, `CONFIRMED`, or `PARTIALLY_RECEIVED`.
- **Signed Unclamped Accounting:** When physical inventory and reservations exceed nominal capacity, available capacity is **never clamped to 0.00**. Over-capacity remains explicitly visible as a signed negative value (e.g., `-150.00 BAGS`), and increments `over_capacity_slots_count`.
- **Maintenance / Inactive Slot Clamp:** Slots with `status == SlotStatus.MAINTENANCE` or `INACTIVE` have their available capacity clamped to `0.00` (they cannot accept new inward reservations or stock), while any existing physical inventory is preserved and reported.

### 2.2 Produce Unit Segregation Invariant
In accordance with ColdChain360 physical constraints, different produce units (`CapacityUnit.BAGS`, `CRATES`, `KG`) are never summed together. All capacity metrics, physical inventory summaries, and throughput quantities are segregated by unit into type-safe breakdowns.

### 2.3 Throughput Disaggregation & UTC Day Boundaries
- **Date Boundary:** Current calendar day in UTC:
  $$\text{today\_start} = [\text{00:00:00 UTC}], \quad \text{today\_end} = [\text{23:59:59.999999 UTC}]$$
- **Inward Throughput:** Derived exclusively from approved Goods Receipt Notes (`GoodsReceipt.status == GoodsReceiptStatus.APPROVED` and `approved_at` within today). DRAFT or unapproved receipts are strictly excluded.
- **Gross Outward Throughput:** Derived from outward dispatches in status `DISPATCHED`, `PARTIALLY_RETURNED`, or `RETURNED_TO_STOCK` with `dispatched_at` within today.
- **Pre-Departure Returns:** Item-level returns recorded in `OutwardDispatchReturn` within today.
- **Net Outward Throughput:**
  $$\text{Net Quantity}_{\text{unit}} = \text{Gross Dispatched Quantity}_{\text{unit}} - \text{Returned Quantity}_{\text{unit}}$$
  $$\text{Net Weight}_{\text{KG}} = \text{Gross Weighbridge Weight}_{\text{KG}} - \text{Return Weight}_{\text{KG}}$$

### 2.4 Customer Portal Sandboxing & Strict Access Control
- **Customer Role Sandboxing:** For authenticated users with `role == UserRole.CUSTOMER`, the customer identity is strictly derived from `current_user.customer_id`. Any client-supplied `customer_id` query parameter is completely ignored, preventing unauthorized cross-customer visibility.
- **Internal Facility Safeguards:** `GET /api/v1/dashboard/summary` and `GET /api/v1/dashboard/warehouse-overview` are strictly protected by `require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER, UserRole.STAFF)`. Attempts by `CUSTOMER` users to access internal facility dashboards return `HTTP 403 Forbidden`.
- **Internal User Validation on Customer Summary:** Internal staff/management querying `GET /api/v1/dashboard/customer-summary` must provide a `customer_id` query parameter belonging to their authenticated organization. Cross-tenant customer queries return `HTTP 404 Not Found`.

### 2.5 N+1 Query Avoidance & Dialect Independence
- All capacity aggregations utilize set-oriented Common Table Expressions (CTEs) compiled via SQLAlchemy Core expressions, guaranteeing single-roundtrip execution without join multiplication or Cartesian explosion.
- Expressions utilize database-agnostic constructs (`case`, `func.coalesce`, `func.sum`) ensuring identical execution and precision across both SQLite (in-memory unit testing) and PostgreSQL 16 (live container production).
- Quantization to `Decimal("0.01")` ensures uniform two-decimal formatting for all currency, weight, and produce quantity fields.

---

## 3. Implementation Details

### 3.1 Pydantic Response Schemas (`backend/app/schemas/dashboard.py`)
- `UnitQuantityBreakdown`: `unit`, `quantity`, `batch_count`.
- `UnitCapacityBreakdown`: `unit`, `nominal_capacity`, `physical_stock`, `active_reservations`, `available_capacity`, `occupancy_percentage`.
- `SlotStatusBreakdown`: `total_slots`, `available_slots`, `partial_slots`, `occupied_slots`, `reserved_slots`, `maintenance_slots`, `inactive_slots`.
- `ThroughputBreakdown`: `count`, `quantities`, `total_weight_kg`.
- `ThroughputSummary`: `inward`, `gross_outward`, `returns`, `net_outward`.
- `OperationalQueues`: `pending_bookings_count`, `confirmed_bookings_awaiting_receipt_count`, `draft_grns_count`, `confirmed_orders_awaiting_dispatch_count`, `dispatches_picking_count`, `vehicles_at_gate_count`, `quarantined_batches_count`, `damaged_batches_count`.
- `RecentStockMovementItem`: `id`, `timestamp`, `movement_type`, `batch_number`, `commodity`, `variety`, `quantity`, `unit`, `source_slot_code`, `destination_slot_code`, `reference_type`, `reference_id`, `performed_by_name`.
- `DashboardSummaryResponse`: Comprehensive organization summary model.
- `WarehouseOverviewItem` & `WarehouseOverviewResponse`: Warehouse-level rollup models.
- `CustomerBookingCounts`, `CustomerRecentActivityItem`, & `CustomerDashboardResponse`: Sandboxed customer summary models.

### 3.2 Service Layer Implementation (`backend/app/services/dashboard_service.py`)
- `_get_utc_today_boundaries()`: Helper calculating UTC calendar day boundaries.
- `_get_slot_capacity_and_statuses()`: CTE-based set-oriented slot-first capacity accounting.
- `_get_today_throughput()`: Computes inward, gross outward, returns, and net outward throughput.
- `get_dashboard_summary()`: Assembles organization-level KPIs, queues, and recent stock movements.
- `get_warehouse_overview()`: Rolls up comparative warehouse hierarchy and capacity metrics.
- `get_customer_summary()`: Gathers customer physical stock, active batch counts, booking pipeline, and activity feed.

### 3.3 API Routing (`backend/app/api/v1/endpoints/dashboard.py` & `api.py`)
- Mounted under prefix `/api/v1/dashboard` with tag `"Dashboard"`.
- Enforces role-based dependencies (`STAFF_ROLES` for internal facility endpoints; customer sandboxing for customer summary).

---

## 4. Verification & Testing

### 4.1 Automated Test Suite (`backend/tests/test_dashboard.py`)
11 comprehensive test scenarios implemented covering all functional and security requirements:
1. `test_dashboard_summary_rbac`: Verified OWNER, WAREHOUSE_MANAGER, and STAFF access (200 OK); CUSTOMER access blocked (403 Forbidden); unauthenticated blocked (401 Unauthorized).
2. `test_warehouse_overview_rbac`: Verified internal access (200 OK) and customer block (403 Forbidden).
3. `test_customer_summary_sandboxing`: Verified customer user receives their own data without parameters; client override is ignored; missing parameters for staff return 400; cross-tenant query returns 404; unlinked customer accounts return 403.
4. `test_dashboard_cross_tenant_isolation`: Verified complete tenant data isolation between Organization Alpha and Organization Beta.
5. `test_slot_first_capacity_accounting_and_unit_segregation`: Verified independent capacity accounting for BAGS and CRATES, multi-batch slot rollup, and unexpired reservation deductions.
6. `test_over_capacity_signed_negative_and_maintenance_clamp`: Verified signed negative available capacity (`-150.00 BAGS`), over-capacity slot count increment, and maintenance slot capacity clamping.
7. `test_today_throughput_inward_gross_outward_returns_and_net`: Verified approved GRNs, dispatched orders, pre-departure returns, and net outward derivations.
8. `test_operational_queues_and_recent_movements`: Verified 8 distinct operational queue counters and deterministic 10-item limit for recent movements.
9. `test_warehouse_overview_hierarchical_rollup`: Verified multi-floor, multi-chamber hierarchy counts and warehouse-scoped capacity metrics.
10. `test_customer_summary_activity_feed`: Verified customer-specific stock movements and booking pipeline aggregation.
11. `test_empty_tenant_dashboard_summary`: Verified valid 200 OK responses with zero counts and empty arrays for fresh organizations.

### 4.2 Full Regression Suite Run
- **Test Command:** `pytest -v`
- **Results:** **206 passed**, 1 warning in 196.08s (100% pass rate).
- **Zero test failures, zero regressions.**

### 4.3 Production Build & Container Verification
- **Frontend Build:** `npm --prefix frontend run build` built successfully in 8.19s (`dist/assets/index-BMIFmS9b.js` 185.06 kB).
- **Docker Compose:** `docker compose config` executed with exit code 0.
- **Live Database:** Migration 009 head remains active and fully compatible on PostgreSQL 16 container.

---

## 5. Deliverables & Git Commit

- `backend/app/schemas/dashboard.py` (New)
- `backend/app/services/dashboard_service.py` (New)
- `backend/app/api/v1/endpoints/dashboard.py` (New)
- `backend/app/api/v1/api.py` (Updated to register `/dashboard` router)
- `backend/tests/test_dashboard.py` (New: 11 tests)
- `docs/PHASE_3C_IMPLEMENTATION_REPORT.md` (New)
