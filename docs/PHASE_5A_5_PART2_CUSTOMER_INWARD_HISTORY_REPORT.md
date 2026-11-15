# ColdChain360 Phase 5A.5 Part 2 — Customer Inward History Report

**Project:** ColdChain360  
**Phase:** 5A.5 Part 2 — Customer Inward Receipt History  
**Date:** 2026-11-09  
**Role:** Senior Full-Stack Engineer, UI/UX Engineer, and QA Engineer  
**Status:** Complete & Fully Verified  

---

## 1. Executive Summary

Phase 5A.5 Part 2 delivers the **Customer Inward Receipt History** module (`/portal/inward`) for the ColdChain360 Customer Self-Service Portal. This module enables cold storage customers to track physical produce deliveries, view weighbridge certified scale readings (Gross, Tare, Net in KG), inspect packaging unit tally counts (BAGS, CRATES), monitor manager approval status, and download RFC 4180 streaming CSV receipt ledgers while upholding strict multi-tenant isolation.

### Key Verification Metrics
- **Frontend Inward Suite:** 8/8 tests passed in [`portal_inward.test.tsx`](file:///d:/ColdChain360/frontend/src/test/portal_inward.test.tsx).
- **Full Frontend Suite:** 13/13 test files passed, 98/98 unit and integration tests passing.
- **TypeScript Compilation (`tsc -b`):** 0 errors.
- **Production Build (`vite build`):** Clean build completed in 15.58 seconds.
- **Backend Inward & Customer Report Suite:** 18/18 pytest cases passed.
- **Backend Schema & Volume Integrity:** 0 backend migrations required, existing PostgreSQL containers and volumes preserved.

---

## 2. API Contract Matrix & Sandboxing Verification

The inward receipt module strictly integrates with the audited Phase 3E backend endpoints:

| Endpoint | HTTP Method | Request Parameters | Response Schema | Customer Isolation & Masking |
| :--- | :---: | :--- | :--- | :--- |
| `/api/v1/reports/inward-history` | `GET` | `from_date`, `to_date`, `customer_id` (enforced), `warehouse_id`, `status`, `commodity`, `vehicle_number`, `limit`, `offset` | `ReportPageResponse[InwardHistoryItem]` | Restricted to `current_user.customer_id`. Overrides trigger `403 Forbidden`. `created_by_user_name`, `approved_by_user_name`, and `notes` masked to `None`. |
| `/api/v1/reports/inward-history/export` | `GET` | Identical filter parameters as above | `text/csv` stream (RFC 4180) | Enforces identical customer scoping and date window rules (max 365 calendar days). |

### Concrete Data Schema (`InwardHistoryItem`)
```typescript
export interface InwardHistoryItem {
  grn_id: string;                         // UUID
  grn_number: string;                     // e.g. "GRN-2026-0001"
  status: 'DRAFT' | 'APPROVED' | 'CANCELLED';
  received_at: string;                    // ISO 8601 UTC timestamp
  approved_at?: string | null;            // ISO 8601 UTC timestamp or null
  customer_id: string;                    // Tenant isolation UUID
  customer_name: string;                  // e.g. "Nashik Agro FPO Ltd"
  customer_code: string;                  // e.g. "CUST-0001"
  warehouse_id?: string | null;
  warehouse_name?: string | null;         // e.g. "Ambad Central Facility"
  booking_id?: string | null;             // Advance space reservation UUID
  booking_number?: string | null;         // e.g. "BK-2026-0010"
  vehicle_number: string;                 // e.g. "MH-15-EG-4521"
  driver_name?: string | null;            // Transport driver name
  weighbridge_slip_number?: string | null;// Certified scale ticket reference
  gross_weight: string | number;          // Certified scale reading (KG)
  tare_weight: string | number;           // Unloaded vehicle tare (KG)
  net_weight: string | number;            // Certified net produce weight (KG)
  weight_unit: string;                    // Strictly "KG"
  total_produce_quantity: string | number;// Packaging count (BAGS / CRATES)
  produce_unit: CapacityUnit;             // Discrete inventory unit
  lines_count: number;                    // Count of produce tally lines
  created_by_user_name?: string | null;   // MASKED to null for CUSTOMER
  approved_by_user_name?: string | null;  // MASKED to null for CUSTOMER
  notes?: string | null;                  // MASKED to null for CUSTOMER
}
```

---

## 3. UI/UX Architecture & Features Implemented

### 3.1 Portal Navigation & Routing
1. **Navigation Item:** Added `Inward History` to `customerNav` in [`PortalLayout.tsx`](file:///d:/ColdChain360/frontend/src/components/layout/PortalLayout.tsx) alongside `Portal Overview`, `My Produce Stock`, and `My Bookings` using the `ArrowDownToLine` icon.
2. **Protected Route:** Configured `<Route path="inward" element={<PortalInwardPage />} />` under `/portal` within [`App.tsx`](file:///d:/ColdChain360/frontend/src/App.tsx) wrapped in `<RoleGuard allowedRoles={['CUSTOMER']}>`. Internal warehouse intake routes (`/inward/*`) remain protected and inaccessible to customer accounts.

### 3.2 Summary Metric KPI Cards
Top of [`PortalInwardPage.tsx`](file:///d:/ColdChain360/frontend/src/pages/portal/PortalInwardPage.tsx) renders 4 live summary cards:
1. **Total Goods Receipts:** Live count from the paginated API envelope `total`.
2. **Certified Net Weight:** Real-time BigInt decimal sum of all loaded produce bulk weights in `KG`.
3. **Produce Tally Received:** Real-time BigInt decimal sum of discrete package intake counts (e.g. `460.00 BAGS`).
4. **Receipts Status:** Visual breakdown of `APPROVED` vs `DRAFT` intakes on the current view.

### 3.3 Dock Intake Invariant Notice
A dedicated operational banner explains cold storage physics:
> **Dock & Weighbridge Invariant:** Draft Goods Receipts (GRN) record physical arrival scale weights. Physical inventory batches and ledger entries are activated atomically only upon warehouse manager approval.

### 3.4 Multi-Parameter Filter Toolbar
- **Vehicle Registration Search:** Case-insensitive search on `vehicle_number`.
- **Produce Commodity Search:** Live search filtering receipts by produce commodity name via backend line subquery.
- **Receipt Status Selector:** Dropdown filtering by `APPROVED`, `DRAFT`, or `CANCELLED`.
- **Date Range Pickers:** Start (`from_date`) and end (`to_date`) dates adhering to the backend's 365-day maximum window rule.
- **Clear All Filters Button:** One-click reset returning to default pagination and parameter states.
- **CSV Export Button:** Streams active filter parameters directly into `exportCustomerInwardCsv`.

### 3.5 Inward Receipts Directory Table
- **GRN Number:** Monospace styling with receipt identifier.
- **Transport Logistics:** Vehicle registration badge with driver name and weighbridge slip docket reference.
- **Certified Weighbridge Weights:** Bold net weight in `KG` with gross and tare vehicle weights displayed beneath.
- **Produce Received:** BigInt-formatted package count with packaging unit (e.g. `400.00 BAGS`) and tally line count.
- **Linked Booking Reference:** Direct reference to advance reservation (`#BK-2026-0010`) or clear "Walk-in Intake" badge.
- **Arrival & Approval Dates:** Formatted arrival timestamp with manager approval date when activated.
- **Status Badge:** `APPROVED` (success), `DRAFT INTAKE` (warning), `CANCELLED` (danger).
- **Interactive Action:** "Details" button opening the full inspection modal.

### 3.6 Interactive Detail Modal ([`PortalInwardDetailModal.tsx`](file:///d:/ColdChain360/frontend/src/components/portal/PortalInwardDetailModal.tsx))
- **Transport & Vehicle Logistics Section:** Complete truck registration, driver name, and weighbridge slip docket number.
- **Certified Scale Readings Section:** 3-card scale breakdown (Gross Weight, Tare Weight, Net Produce Weight in KG) emphasizing that certified scale tonnage is measured in kilograms.
- **Produce Intake Packaging & Booking Section:** Discrete package count (BAGS/CRATES) and linked space booking reservation information.
- **Data Isolation Notice:** Clearly notifies the customer that internal staff operator names and individual chamber slot rack coordinates are protected for operational and commercial security.
- **Print Capability:** Native browser print integration for customer dispatch/receipt records.

---

## 4. Security & Data Isolation Guarantees

1. **Backend Enforcement:**
   - In `report_service.py` (lines 801-813), any call from a user with `role == 'CUSTOMER'` forces `target_customer_id = current_user.customer_id`.
   - If a customer client attempts to pass a different `customer_id`, the backend rejects the request with `403 Forbidden` (`"Customers are not permitted to access or override other customer records."`).
2. **Field Masking Invariant:**
   - `created_by_user_name`, `approved_by_user_name`, and operational internal `notes` are masked to `None` in the database projection before returning to the frontend.
3. **No Staff Mutation Controls:**
   - The customer portal contains no buttons, forms, or actions for creating, editing, approving, rejecting, or deleting Goods Receipts.
4. **Strict Unit Separation:**
   - Vehicle weighbridge load measured in kilograms (`KG`) is strictly separated from discrete produce packaging quantities (`BAGS` / `CRATES`), avoiding any cross-unit arithmetic errors.

---

## 5. Verification & Test Evidence

### 5.1 Frontend Inward Test Suite ([`portal_inward.test.tsx`](file:///d:/ColdChain360/frontend/src/test/portal_inward.test.tsx))
Executed via `npm --prefix frontend test -- src/test/portal_inward.test.tsx --run`:
```
 ✓ src/test/portal_inward.test.tsx (8 tests) 5946ms
   ✓ Phase 5A.5 Part 2 — Customer Inward History Portal > 1. Renders Inward History page, navigation link, invariant notice, and KPI summary cards (1041ms)
   ✓ Phase 5A.5 Part 2 — Customer Inward History Portal > 2. Formats weighbridge scale weights in KG and produce package counts in BAGS/CRATES (850ms)
   ✓ Phase 5A.5 Part 2 — Customer Inward History Portal > 3. Filters by vehicle number, status, commodity, and date range (1087ms)
   ✓ Phase 5A.5 Part 2 — Customer Inward History Portal > 4. Opens and closes interactive GRN detail modal with complete scale and produce breakdown (1163ms)
   ✓ Phase 5A.5 Part 2 — Customer Inward History Portal > 5. Exports inward history CSV preserving active query filters (625ms)
   ✓ Phase 5A.5 Part 2 — Customer Inward History Portal > 6. Displays empty state when no goods receipts match query (340ms)
   ✓ Phase 5A.5 Part 2 — Customer Inward History Portal > 7. Displays error alert and supports refetch retry when API fails (315ms)
   ✓ Phase 5A.5 Part 2 — Customer Inward History Portal > 8. Verifies CUSTOMER users have no staff-only GRN modification controls (633ms)

 Test Files  1 passed (1)
      Tests  8 passed (8)
   Duration  16.50s
```

### 5.2 Full Frontend Regression Suite
Executed via `npm --prefix frontend test -- --run`:
```
 Test Files  13 passed (13)
      Tests  98 passed (98)
   Duration  78.31s
```
All 13 test files passed:
- `portal_inward.test.tsx` (8/8)
- `portal_part1.test.tsx` (6/6)
- `portal.test.tsx` (8/8)
- `bookings.test.tsx` (8/8)
- `outward.test.tsx` (11/11)
- `goods_receipts.test.tsx` (9/9)
- `warehouses.test.tsx` (8/8)
- `customers.test.tsx` (6/6)
- `auth.test.tsx` (5/5)
- `routing.test.tsx` (5/5)
- `client.test.ts` (8/8)
- `components.test.tsx` (9/9)
- `decimal.test.ts` (7/7)

### 5.3 TypeScript & Production Build
Executed via `npm --prefix frontend run build`:
```
> coldchain360-frontend@0.1.0 build
> tsc -b && vite build

vite v6.4.5 building for production...
transforming...
✓ 1800 modules transformed.
rendering chunks...
computing gzip size...
dist/index.html                   0.85 kB │ gzip:   0.49 kB
dist/assets/index-BuROuUiI.css   46.92 kB │ gzip:   8.11 kB
dist/assets/index-Bi9Uz1Z7.js   819.30 kB │ gzip: 202.08 kB
✓ built in 15.58s
```
**Result:** 0 TypeScript errors, production distribution bundled successfully.

### 5.4 Backend Inward & Customer Report Pytest Suite
Executed via `backend\.venv\Scripts\pytest.exe backend\tests\test_reports.py -k "customer or inward or booking" -v`:
```
============================= test session starts =============================
platform win32 -- Python 3.13.15, pytest-9.2.0, pluggy-1.7.0 -- d:\ColdChain360\backend\.venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: D:\ColdChain360\backend
configfile: pytest.ini
plugins: anyio-4.16.0, asyncio-1.4.1.post1
collecting ... collected 61 items / 43 deselected / 18 selected

backend\tests\test_reports.py::test_customer_stock_item_schema_validation PASSED [  5%]
backend\tests\test_reports.py::test_inward_history_item_schema_validation PASSED [ 11%]
backend\tests\test_reports.py::test_booking_report_item_schema_validation PASSED [ 16%]
backend\tests\test_reports.py::test_current_stock_customer_sandboxing_and_topology_masking PASSED [ 22%]
backend\tests\test_reports.py::test_warehouse_capacity_rbac_customer_forbidden PASSED [ 27%]
backend\tests\test_reports.py::test_customer_stock_sandboxing_and_slot_masking PASSED [ 33%]
backend\tests\test_reports.py::test_customer_stock_staff_single_customer_and_org_wide PASSED [ 38%]
backend\tests\test_reports.py::test_customer_stock_multi_slot_batch_aggregation PASSED [ 44%]
backend\tests\test_reports.py::test_inward_history_line_aggregation_and_no_duplication PASSED [ 50%]
backend\tests\test_reports.py::test_inward_history_customer_sandboxing_and_masking PASSED [ 55%]
backend\tests\test_reports.py::test_outward_history_customer_sandboxing_and_masking PASSED [ 61%]
backend\tests\test_reports.py::test_booking_history_commercial_vs_allocated_accounting PASSED [ 66%]
backend\tests\test_reports.py::test_booking_history_cancelled_and_expired_zero_hold PASSED [ 72%]
backend\tests\test_reports.py::test_stock_ledger_customer_forbidden_and_internal_audit_trail PASSED [ 77%]
backend\tests\test_reports.py::test_batch_ageing_multi_slot_and_customer_masking PASSED [ 83%]
backend\tests\test_reports.py::test_export_customer_stock_csv_streaming PASSED [ 88%]
backend\tests\test_reports.py::test_export_inward_history_csv_streaming PASSED [ 94%]
backend\tests\test_reports.py::test_export_booking_history_csv_streaming PASSED [100%]

===================== 18 passed, 43 deselected in 22.84s ======================
```

---

## 6. Demo Account Presentation Credentials

For live demonstration of the customer portal and inward receipt history:

| Role | Email Address | Demo Password | Customer Entity Linkage |
| :--- | :--- | :--- | :--- |
| **CUSTOMER** | `customer@coldchain360.demo` | `DemoCustomer@2026` | **Nashik Agro FPO Ltd** (`CUST-0001` / `cust-demo-1`) |

### Verification Steps
1. Navigate to `http://localhost:5173/login`.
2. Authenticate with `customer@coldchain360.demo` / `DemoCustomer@2026`.
3. The customer is automatically routed to `/portal`.
4. In the sidebar or top navigation, click **Inward History** (`/portal/inward`).
5. Observe the live summary cards (Total Receipts, Certified Net Weight in KG, Produce Tally in BAGS/CRATES).
6. Filter receipts by vehicle registration or commodity (e.g., `Potato`).
7. Click **Details** on any row to open the certified weighbridge inspection modal.
8. Click **Export Receipts CSV** to verify live streaming export with active filter preservation.

---

## 7. Scope Boundary & Next Steps

Phase 5A.5 Part 2 implementation is complete. In strict accordance with instructions, work has stopped here. Subsequent phases will address:
- **Phase 5A.5 Part 3:** Outward Dispatch Orders, Batch Picking status, and Gate-Out passes.
- **Phase 5A.5 Part 4:** Invoices, GST Breakdown, and Credit Adjustments.
- **Phase 5A.5 Part 5:** Payment Receipts, Ledger Allocations, and Account Statements.

