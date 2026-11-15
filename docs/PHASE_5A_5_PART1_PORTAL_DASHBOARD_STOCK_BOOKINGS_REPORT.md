# Phase 5A.5 Part 1 — Customer Portal UI Implementation Report

**Project:** ColdChain360  
**Phase:** 5A.5 Part 1 — Portal Layout, Dashboard, My Stock, and My Bookings  
**Role:** Senior Full-Stack Engineer, UI/UX Engineer, and QA Engineer  
**Date:** March 2026 / Completed  
**Status:** Implemented, Fully Tested, and Production-Verified  

---

## 1. Executive Summary

Phase 5A.5 Part 1 establishes the customer-facing core of ColdChain360, delivering:
1. **Customer Portal Layout and Navigation:** A dedicated, responsive portal frame restricted strictly to supported Phase 5A.5 Part 1 routes: **Portal Overview** (`/portal`), **My Produce Stock** (`/portal/stock`), and **My Bookings** (`/portal/bookings`). All subsequent modules (inward, outward, invoices, payments, statements) are deferred to incremental steps.
2. **Customer Dashboard (`/portal`):** Live integration of `/api/v1/dashboard/customer-summary`. Strictly renders only verified fields from the real response schema: physical stock grouped by packaging unit, active batch counts, space reservation breakdown, and real-time recent stock movements without inventing unreturned fields.
3. **My Produce Stock (`/portal/stock`):** Dual-view integration of `/api/v1/reports/customer-stock` (active batches) and `/api/v1/reports/batch-ageing` (storage duration brackets) with streaming RFC 4180 CSV exports. Internal warehouse slot coordinates are strictly masked for facility confidentiality.
4. **My Space Bookings (`/portal/bookings`):** Live integration of `/api/v1/reports/booking-history` and streaming CSV export. Accurately reports requested quantities, received intake, and active reservation holds alongside a prominent capacity policy notice that advance holds and modifications are administered by warehouse staff.
5. **Security & Data Isolation:** Multi-tenant customer identity is derived solely from the authenticated JWT token. `RoleGuard` safely bounces customer users back to `/portal` if internal facility routes (`/dashboard`, `/warehouses`, `/inventory`, etc.) are accessed.

---

## 2. Changed & Created Files

### Frontend Files Modified / Created
| File Path | Description of Changes |
| :--- | :--- |
| `frontend/src/components/layout/PortalLayout.tsx` | Scoped navigation items strictly to supported Part 1 routes (`Overview`, `My Produce Stock`, `My Bookings`). Added responsive mobile drawer, customer profile badge, and clean sign-out handler. |
| `frontend/src/App.tsx` | Scoped `/portal` child routes strictly to supported Part 1 pages (`PortalOverviewPage`, `PortalStockPage`, `PortalBookingsPage`). Preserved `RootRedirect` and operational `RoleGuard`. |
| `frontend/src/pages/portal/PortalOverviewPage.tsx` | Built dashboard integrating `/api/v1/dashboard/customer-summary`. Displays physical stock by unit, batch counts, booking pipeline, and recent activity audit feed. Stripped unreturned fields. |
| `frontend/src/pages/portal/PortalStockPage.tsx` | Built dual-tab produce stock view: Tab 1 Active Batches (`customer-stock`) and Tab 2 Storage Ageing (`batch-ageing`). Added filters, slot masking confidentiality notice, and streaming CSV export for both tabs. |
| `frontend/src/pages/portal/PortalBookingsPage.tsx` | Built read-only reservation history view (`booking-history`) with arrival schedule, active reservation holds, capacity policy notice, and streaming CSV export. |
| `frontend/src/api/portalApi.ts` | Added `getBatchAgeing` and `exportBatchAgeingCsv` endpoints alongside existing `getDashboardSummary`, `getCustomerStock`, `getCustomerBookings`, and CSV streaming helpers. |
| `frontend/src/hooks/usePortal.ts` | Added `batchAgeing` query key to `portalKeys` and implemented `useCustomerBatchAgeing` hook with 30s stale time. |
| `frontend/src/types/portal.ts` | Maintained strict TypeScript interfaces mirroring FastAPI schemas (`CustomerDashboardResponse`, `CustomerStockItem`, `BatchAgeingItem`, `BookingReportItem`). |
| `frontend/src/test/portal_part1.test.tsx` | Dedicated unit and component test suite covering layout navigation scoping, role guards, dashboard response fidelity, dual-tab stock, slot masking, bookings holds, and CSV exports (6 tests). |
| `frontend/src/test/portal.test.tsx` | Updated existing test suite to align with revised Part 1 dashboard assertions (8 tests). |

---

## 3. Endpoint Contracts & Data Mapping

### A. Customer Dashboard Summary
- **Endpoint:** `GET /api/v1/dashboard/customer-summary`
- **Roles Permitted:** `CUSTOMER`, `STAFF`, `WAREHOUSE_MANAGER`, `OWNER`
- **Customer Scoping:** For `CUSTOMER` role, backend ignores any client query parameter and forces `target_customer_id = current_user.customer_id`. Providing a mismatched `customer_id` raises HTTP 403 Forbidden.
- **Request Parameters:** None (for customer users).
- **Response Schema (`CustomerDashboardResponse`):**
  ```typescript
  interface CustomerDashboardResponse {
    customer_id: string;
    customer_name: string;
    customer_code: string;
    customer_type: 'FARMER' | 'TRADER' | 'PROCESSOR' | 'EXPORTER' | 'OTHER';
    as_of: string;
    physical_stock: Array<{
      unit: 'BAGS' | 'CRATES' | 'BOXES' | 'PALLETS' | 'KG' | 'MT' | 'QUINTAL';
      quantity: string;
      batch_count?: number;
    }>;
    active_batches_count: number;
    booking_counts: {
      pending: number;
      confirmed: number;
      partially_received: number;
      completed: number;
      cancelled: number;
    };
    recent_activity: Array<{
      id: string;
      activity_type: string;
      reference_number: string;
      timestamp: string;
      commodity: string;
      quantity: string;
      unit: string;
      status: string;
    }>;
  }
  ```
- **UI Mapping:**
  - Stock KPI & Summary: Formatted via `formatDecimal(quantity) unit` for each item in `physical_stock`.
  - Active Batches KPI: `active_batches_count`.
  - Active Space Holds KPI: `(booking_counts.pending + booking_counts.confirmed + booking_counts.partially_received)`.
  - Stock by Produce Unit Card: Itemized list showing unit, quantity, and batch count.
  - Space Reservation Pipeline: Status badges for pending, confirmed, partially received, completed, and cancelled.
  - Recent Produce Activity: Audit table with reference numbers, commodity, quantity, timestamp, and status badges.

### B. Customer Produce Stock & Ageing
- **Endpoints:**
  - `GET /api/v1/reports/customer-stock` (JSON pagination)
  - `GET /api/v1/reports/customer-stock/export` (RFC 4180 CSV streaming)
  - `GET /api/v1/reports/batch-ageing` (JSON pagination)
  - `GET /api/v1/reports/batch-ageing/export` (RFC 4180 CSV streaming)
- **Roles Permitted:** `CUSTOMER`, `STAFF`, `WAREHOUSE_MANAGER`, `OWNER`
- **Customer Scoping:** Sandboxed in SQL to `current_user.customer_id`.
- **Confidentiality Invariant:** `slot_codes` is forced to `None` / `null` in backend serialization. The frontend explicitly informs customers: *"Internal storage slot coordinates are masked for facility confidentiality"*.
- **Response Schema (`CustomerStockItem`):**
  - `batch_id`, `batch_number`, `commodity`, `variety`, `grade`, `warehouse_name`, `original_quantity`, `current_quantity`, `unit`, `received_date`, `days_in_storage`, `status`.
- **Response Schema (`BatchAgeingItem`):**
  - `batch_id`, `batch_number`, `commodity`, `variety`, `grade`, `warehouse_name`, `current_quantity`, `unit`, `received_date`, `days_in_storage`, `ageing_bracket` (`0-30`, `31-60`, `61-90`, `91-180`, `>180`), `status`.

### C. Booking History & Capacity Holds
- **Endpoints:**
  - `GET /api/v1/reports/booking-history` (JSON pagination)
  - `GET /api/v1/reports/booking-history/export` (RFC 4180 CSV streaming)
- **Roles Permitted:** `CUSTOMER`, `STAFF`, `WAREHOUSE_MANAGER`, `OWNER`
- **Customer Scoping:** Backend query enforces `customer_id = current_user.customer_id`.
- **Policy Invariant:** Read-only for customers (`POST /api/v1/bookings` returns HTTP 403 Forbidden). The UI displays a prominent banner: *"Capacity Reservation Policy: Space bookings are reviewed and confirmed by warehouse administration to ensure slot temperature compatibility."*
- **Response Schema (`BookingReportItem`):**
  - `booking_id`, `booking_number`, `booking_date`, `expected_arrival_date`, `expires_at`, `status`, `warehouse_name`, `commodity`, `variety`, `requested_quantity`, `received_quantity`, `allocated_remaining_reserved_quantity`, `capacity_unit`, `is_active_reservation`.

---

## 4. Security & Architecture Verification

### 1. In-Memory Token Security
- JWT access tokens remain strictly in memory within `frontend/src/api/client.ts`.
- Session restoration uses `HttpOnly`, `SameSite=Lax` refresh cookies via `/api/v1/auth/refresh`. No tokens are stored in `localStorage` or `sessionStorage`.

### 2. Client-Side Route Protection (`RoleGuard.tsx` & `ProtectedRoute.tsx`)
- Unauthenticated users attempting to access `/portal` are redirected to `/login`.
- If a `CUSTOMER` attempts to browse internal warehouse routes (`/dashboard`, `/warehouses`, `/inventory`, `/bookings`, etc.), `RoleGuard` blocks them and redirects them safely to `/portal`.

### 3. Backend Zero-Trust Enforcement
- Database constraint `chk_users_customer_role_mapping` ensures every `CUSTOMER` user record has a valid foreign key `customer_id`.
- FastAPI route dependencies derive `current_user.customer_id` from the decoded JWT payload. Even if a customer crafts an HTTP request with `?customer_id=<another_id>`, the backend rejects it with `403 Forbidden`.

---

## 5. Testing and Verification Results

### A. Frontend Unit & Component Tests

#### 1. Dedicated Part 1 Suite (`frontend/src/test/portal_part1.test.tsx`)
```
 ✓ src/test/portal_part1.test.tsx (6 tests) 1599ms
   ✓ Phase 5A.5 Part 1: Portal Layout, Dashboard, My Stock, My Bookings > renders Portal Layout with only supported Part 1 navigation links and customer badge 320ms
   ✓ Phase 5A.5 Part 1: Portal Layout, Dashboard, My Stock, My Bookings > redirects CUSTOMER users attempting to access internal warehouse routes to portal 55ms
   ✓ Phase 5A.5 Part 1: Portal Layout, Dashboard, My Stock, My Bookings > renders Customer Dashboard with verified response fields without inventing unreturned fields 403ms
   ✓ Phase 5A.5 Part 1: Portal Layout, Dashboard, My Stock, My Bookings > renders My Produce Stock with batch list, slot masking notice, and triggers CSV export 530ms
   ✓ Phase 5A.5 Part 1: Portal Layout, Dashboard, My Stock, My Bookings > switches to Storage Ageing Analysis tab, renders brackets, and triggers ageing CSV export 306ms
   ✓ Phase 5A.5 Part 1: Portal Layout, Dashboard, My Stock, My Bookings > renders My Space Bookings with reservation schedule, policy notice, and CSV export 385ms

 Test Files  1 passed (1)
      Tests  6 passed (6)
```

#### 2. Consolidated Portal Suite (`frontend/src/test/portal.test.tsx`)
```
 ✓ src/test/portal.test.tsx (8 tests) 2495ms
   ✓ Customer Overview Page with real stock figures, active holds, and balance 630ms
   ✓ My Produce Stock Page with batch tracking, quality badge, and slot masking notice 386ms
   ✓ My Bookings Page with reservations and admin management notice 312ms
   ✓ Inward Goods Receipts Page with weighbridge scales 340ms
   ✓ Outward Orders placement and invalidation 652ms
   ✓ Tax Invoices Page and modal 483ms
   ✓ Payments Page and allocations modal 360ms
   ✓ Account Statement Page and aging 332ms

 Test Files  2 passed (2)
      Tests  14 passed (14)
```

### B. TypeScript Compilation
```
Command: npm --prefix frontend run build (tsc -b)
Result: 0 errors
Exit Code: 0
```

### C. Vite Production Bundle
```
Command: vite build
Output:
vite v6.4.5 building for production...
✓ 1799 modules transformed.
rendering chunks...
computing gzip size...
dist/index.html                   0.85 kB │ gzip:   0.48 kB
dist/assets/index-BFaDOoln.css   46.53 kB │ gzip:   8.06 kB
dist/assets/index-B2mNTtVu.js   792.29 kB │ gzip: 198.27 kB
✓ built in 20.39s
Exit Code: 0
```

### D. Backend Customer Report & Isolation Regression Tests
```
1. Customer Reports & Ageing Isolation:
Command: backend\.venv\Scripts\pytest.exe backend\tests\test_reports.py -k "customer or ageing or booking" -v
Result: 19 passed, 42 deselected (PASSED)
- test_calculate_ageing_bracket_classification: PASSED
- test_customer_stock_item_schema_validation: PASSED
- test_booking_report_item_schema_validation: PASSED
- test_batch_ageing_item_schema_validation: PASSED
- test_current_stock_customer_sandboxing_and_topology_masking: PASSED
- test_warehouse_capacity_rbac_customer_forbidden: PASSED
- test_customer_stock_sandboxing_and_slot_masking: PASSED
- test_customer_stock_staff_single_customer_and_org_wide: PASSED
- test_customer_stock_multi_slot_batch_aggregation: PASSED
- test_inward_history_customer_sandboxing_and_masking: PASSED
- test_outward_history_customer_sandboxing_and_masking: PASSED
- test_booking_history_commercial_vs_allocated_accounting: PASSED
- test_booking_history_cancelled_and_expired_zero_hold: PASSED
- test_stock_ledger_customer_forbidden_and_internal_audit_trail: PASSED
- test_batch_ageing_brackets_and_boundaries: PASSED
- test_batch_ageing_multi_slot_and_customer_masking: PASSED
- test_export_customer_stock_csv_streaming: PASSED
- test_export_booking_history_csv_streaming: PASSED
- test_export_batch_ageing_csv_streaming: PASSED

2. Customer Space Booking RBAC & Lifecycle:
Command: backend\.venv\Scripts\pytest.exe backend\tests\test_bookings.py -k "customer" -v
Result: 3 passed, 16 deselected (PASSED)
- test_create_booking_inactive_customer_rejected: PASSED
- test_staff_and_customer_role_permissions: PASSED
- test_customer_deactivation_blocked_by_active_booking: PASSED

3. Customer Dashboard Sandboxing & Activity Feed:
Command: backend\.venv\Scripts\pytest.exe backend\tests\test_dashboard.py -k "customer" -v
Result: 2 passed, 15 deselected (PASSED)
- test_customer_summary_sandboxing: PASSED
- test_customer_summary_activity_feed: PASSED
```

### E. Skipped Tests Explicitly Recorded
- No tests were skipped in `portal_part1.test.tsx` (6/6 executed and passed).
- In pytest backend runs, 42 non-matching tests in `test_reports.py`, 16 in `test_bookings.py`, and 15 in `test_dashboard.py` were deselected by `-k` filtering to target customer endpoints specifically.

---

## 6. Demo Account Presentation Credentials

For local presentation and manual verification:
- **Role:** `CUSTOMER`
- **Email:** `customer@coldchain360.demo`
- **Customer Account:** Nashik Agro FPO Ltd (`cust-demo-1`)
- **Landing URL:** `/portal`
- **Navigation Options:**
  - `Portal Overview` (`/portal`)
  - `My Produce Stock` (`/portal/stock`)
  - `My Bookings` (`/portal/bookings`)

---

## 7. Known Limitations & Scope Boundaries

1. **Incremental Scope Boundary:** Inward receipts, outward withdrawal orders, invoices, payments, and account statement ledgers are deferred to subsequent Phase 5A.5 increments per instructions.
2. **Read-Only Bookings:** Customers cannot create bookings directly from `/portal/bookings` because chamber allocation requires staff review of temperature and produce compatibility.
3. **Ageing Buckets:** Storage ageing brackets are calculated as elapsed days (`CURRENT_DATE - received_date`) using standard industry tiers (`0-30`, `31-60`, `61-90`, `91-180`, `>180` days).

---

## 8. Readiness Assessment

Phase 5A.5 Part 1 is **100% complete**, verified, and ready for review. All code changes were frontend-only, with no schema or database modifications.

