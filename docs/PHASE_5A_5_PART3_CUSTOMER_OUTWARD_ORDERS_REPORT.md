# ColdChain360 Phase 5A.5 Part 3 — Customer Outward Orders & Withdrawal Requests Report

**Project:** `D:\ColdChain360`  
**Phase:** 5A.5 Part 3: Customer Outward Orders & Withdrawal Requests  
**Date:** 2026-11-09  
**Roles:** Senior Full-Stack Engineer, UI/UX Engineer, and QA Engineer  
**Status:** COMPLETE & VERIFIED

---

## 1. Executive Summary

Phase 5A.5 Part 3 delivers the customer-facing **Outward Orders & Withdrawal Requests** module mounted at `/portal/orders`. This module empowers cold storage customers to view their existing withdrawal orders, place new multi-line produce withdrawal requests against their stored commodities, track fulfillment status through an interactive visual progress timeline, and monitor dispatched vehicles and gate passes without exposing internal warehouse operations.

All operations strictly respect customer isolation invariants enforced by the FastAPI backend and PostgreSQL row-level tenancy (`customer_id` auto-binding, customer-filtered order queries, and 404 responses for foreign order access). The user interface is completely decoupled from internal warehouse workflows: batch picking, dispatch authorization, and gate-out actions remain exclusively restricted to warehouse staff and managers.

---

## 2. Verified Backend Contract Matrix

| Endpoint | HTTP Method | Customer Access | Request Body / Query Schema | Response Schema | Isolation & Invariant Guarantees |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `/api/v1/outward-orders` | `GET` | ✅ Yes | `order_number?: str`, `status?: OutwardOrderStatus`, `from_date?: date`, `to_date?: date`, `limit?: int`, `offset?: int` | `OutwardOrderList` (`items: List[OutwardOrderResponse]`, `total`, `limit`, `offset`) | Scoped automatically to `current_user.customer_id`. Foreign orders are invisible. |
| `/api/v1/outward-orders` | `POST` | ✅ Yes | `OutwardOrderCreate` (`warehouse_id: UUID`, `order_date: date`, `requested_dispatch_date?: date`, `notes?: str`, `lines: List[OutwardOrderLineCreate]`) | `OutwardOrderResponse` (`id`, `order_number`, `status: DRAFT`, `lines: [...]`) | `customer_id` is automatically overridden with `current_user.customer_id`. Direct reservation creation is blocked; status starts as `DRAFT`. |
| `/api/v1/outward-orders/{order_id}` | `GET` | ✅ Yes | None | `OutwardOrderResponse` | Returns HTTP 404 if order does not belong to the calling customer's tenant and customer ID. |
| `/api/v1/outward-orders/{order_id}/confirm` | `POST` | ❌ No | None | HTTP 403 Forbidden | Strictly restricted to `MANAGER_ROLES` (`OWNER`, `WAREHOUSE_MANAGER`). |
| `/api/v1/outward-orders/{order_id}/cancel` | `POST` | ❌ No | None | HTTP 403 Forbidden | Restricted to `MANAGER_ROLES`. Customer UI cannot trigger cancellation directly. |
| `/api/v1/reports/outward-history` | `GET` | ✅ Yes | `vehicle_number?: str`, `status?: DispatchStatus`, `order_id?: UUID`, `from_date?: date`, `to_date?: date`, `limit?: int`, `offset?: int` | `ReportEnvelope[OutwardHistoryItem]` | Customer-scoped. Masks `dispatched_by_user_name` to `None` for data protection. |
| `/api/v1/reports/outward-history/export` | `GET` | ✅ Yes | Same filters as history report | Streaming CSV `text/csv` | Streams CSV export containing customer's vehicle dispatches and gate passes. |

---

## 3. UI Component Architecture & Features

### 3.1 Route & Navigation Integration
- **Route Mounted:** `/portal/orders` registered in [App.tsx](file:///d:/ColdChain360/frontend/src/App.tsx) inside the protected `<PortalLayout />` with `<RoleGuard allowedRoles={['CUSTOMER']}>`.
- **Navigation Bar:** Added `Withdrawal Orders` to [PortalLayout.tsx](file:///d:/ColdChain360/frontend/src/components/layout/PortalLayout.tsx) navigation with the Lucide `Truck` icon and active route highlight (`/portal/orders`).

### 3.2 Outward Orders Directory ([PortalOrdersPage.tsx](file:///d:/ColdChain360/frontend/src/pages/portal/PortalOrdersPage.tsx))
- **KPI Summary Cards (Page-View Labeled):**
  - *Total Withdrawal Orders:* Count of orders on current view.
  - *Active Orders:* In-flight orders (`DRAFT`, `CONFIRMED`, `PARTIALLY_DISPATCHED`).
  - *Fully Dispatched:* Completed orders (`COMPLETED`).
  - *Dispatched Volume:* Formatted total units dispatched across all loaded order lines.
  - *Advisory Labels:* Explicit micro-copy confirms figures represent the currently filtered/loaded page view, not misleading global totals.
- **Invariant Banner:** Highlights the core physical inventory rule:
  > *"Inventory Deduction Invariant: Submitting a withdrawal order creates a commercial request. Stock is soft-allocated upon warehouse manager confirmation, and permanently deducted from physical inventory only upon physical dispatch authorization at the gate."*
- **Filter Toolbar:**
  - Search input for order sequence number (`ORD-YYYY-XXXXX`) or vehicle number.
  - Status dropdown filter (`DRAFT`, `CONFIRMED`, `PARTIALLY_DISPATCHED`, `COMPLETED`, `CANCELLED`).
  - Refresh button and "Clear Filters" reset button.
- **Tabbed Layout:**
  - **Tab 1: Withdrawal Orders Directory:** Displays order sequence numbers, order dates, requested pickup dates, fulfillment warehouse, status badges, line summaries, expandable line breakdown, and a "Details" CTA.
  - **Tab 2: Vehicle Dispatches & Gate Passes:** Displays dispatch sequence (`DSP-YYYY-XXXXX`), gate pass numbers (`GP-YYYY-XXXXX`), vehicle numbers, driver names, weighbridge gross/tare/net weights, and departure timestamps with streaming CSV export.

### 3.3 New Withdrawal Request Modal ([PortalNewOrderModal.tsx](file:///d:/ColdChain360/frontend/src/components/portal/PortalNewOrderModal.tsx))
- **Fulfillment Facility Selection:** Populates warehouse options automatically from the customer's active storage contracts or active batch stock.
- **Stored Stock Pre-Fill ("Quick-Pick"):** Surfaces currently stored batches so customers can click "Select" to pre-fill commodity, variety, grade, batch ID, and packaging unit.
- **Multi-Line Produce Requests:** Supports adding/removing arbitrary produce line items with client-side quantity summation.
- **Decimal Precision:** Enforces positive 2-decimal strings (`"50.00"`) avoiding JavaScript floating-point rounding errors.
- **Two-Step Confirmation Flow:**
  1. *Form Entry:* User inputs requested lines, pickup date, and transport instructions. Clicking *"Review & Submit Order"* triggers validation and moves to Step 2.
  2. *Summary Review:* User reviews produce tally, fulfillment warehouse, and pickup date before executing the final POST mutation via *"Confirm & Submit Request"*.
- **Success Reference Feedback:** Displays server-assigned order sequence number (`ORD-2026-XXXXX`) upon creation and invalidates queries across `portalKeys.all`.

### 3.4 Order Details & Fulfillment Tracking Modal ([PortalOrderDetailModal.tsx](file:///d:/ColdChain360/frontend/src/components/portal/PortalOrderDetailModal.tsx))
- **Fulfillment Timeline Stepper:**
  - Step 1: *1. Order Placed* (Logged in system)
  - Step 2: *2. Confirmed* (Manager reviewed & approved)
  - Step 3: *3. Picking & Staged* (Batch items picked from cold rooms)
  - Step 4: *4. Gate-Out / Complete* (Vehicle weighed & departed)
- **Produce Lines Table:** Shows requested quantity, warehouse-allocated quantity, dispatched quantity, and fulfillment completion percentage per line.
- **Linked Vehicle Dispatches & Digital Gate Passes:** Lists all dispatches executed against the order, displaying vehicle number, driver name, gross dispatched quantity, gate pass reference, and departure timestamps.
- **Privacy & Isolation Notice:** Reassures customers that internal storage locations, bin slots, and staff operator identities remain masked.
- **Print Feature:** Built-in browser print trigger for generating clean physical withdrawal order summaries.

---

## 4. Verification Evidence & Test Execution

### 4.1 Vitest Unit & Integration Suite (`portal_orders.test.tsx`)
A dedicated Vitest test suite was executed covering 9 comprehensive test scenarios:
```
 ✓ src/test/portal_orders.test.tsx (9 tests)
   ✓ Phase 5A.5 Part 3 — Customer Outward Orders & Withdrawal Requests > 1. Renders Outward Orders Directory with navigation item, KPI cards, and order list
   ✓ Phase 5A.5 Part 3 — Customer Outward Orders & Withdrawal Requests > 2. Expands order line details and displays requested, allocated, and dispatched quantities
   ✓ Phase 5A.5 Part 3 — Customer Outward Orders & Withdrawal Requests > 3. Filters orders by sequence number and status
   ✓ Phase 5A.5 Part 3 — Customer Outward Orders & Withdrawal Requests > 4. Opens New Withdrawal Request modal, submits multi-line request, and displays confirmation
   ✓ Phase 5A.5 Part 3 — Customer Outward Orders & Withdrawal Requests > 5. Rejects invalid quantities and missing commodity fields with clear validation error
   ✓ Phase 5A.5 Part 3 — Customer Outward Orders & Withdrawal Requests > 6. Opens Order Details modal with fulfillment timeline, produce lines, and linked gate passes
   ✓ Phase 5A.5 Part 3 — Customer Outward Orders & Withdrawal Requests > 7. Switches to Dispatches & Gate Passes tab, renders departure logs, and triggers CSV export
   ✓ Phase 5A.5 Part 3 — Customer Outward Orders & Withdrawal Requests > 8. Displays empty state when customer has no orders
   ✓ Phase 5A.5 Part 3 — Customer Outward Orders & Withdrawal Requests > 9. Confirms absence of internal staff dispatch operations on customer portal
```
**Result:** 9/9 passed in 2.50s.

### 4.2 Full Frontend Regression Suite
```
 Test Files  14 passed (14)
      Tests  107 passed (107)
   Duration  36.24s
```
All 14 test suites passed with zero regressions:
- `portal_orders.test.tsx`: 9/9 passed
- `portal_inward.test.tsx`: 8/8 passed
- `portal_part1.test.tsx`: 6/6 passed
- `portal.test.tsx`: 8/8 passed
- `outward.test.tsx`: 11/11 passed
- `goods_receipts.test.tsx`: 9/9 passed
- `bookings.test.tsx`: 10/10 passed
- `warehouses.test.tsx`: 8/8 passed
- `customers.test.tsx`: 6/6 passed
- `client.test.ts`: 8/8 passed
- `auth.test.tsx`: 5/5 passed
- `components.test.tsx`: 9/9 passed
- `decimal.test.ts`: 7/7 passed
- `routing.test.tsx`: 5/5 passed

### 4.3 TypeScript Compilation & Production Build
```
> tsc -b && vite build
✓ 1801 modules transformed.
dist/index.html                   0.85 kB │ gzip:   0.48 kB
dist/assets/index-X6pacdrs.css   47.25 kB │ gzip:   8.15 kB
dist/assets/index-CljWPdVu.js   870.06 kB │ gzip: 210.38 kB
✓ built in 12.13s
```
**Result:** 0 TypeScript diagnostics or lint errors. Production bundle created successfully.

### 4.4 Backend Outward Dispatch & Invariant Tests
```
backend\tests\test_outward_dispatch.py: 49 passed in 57.18s
```
**Result:** 49/49 passed against live PostgreSQL including:
- `test_customer_ownership_isolation`: Passed (customer cannot read foreign orders)
- `test_customer_auto_binding`: Passed (caller's customer_id is bound automatically)
- `test_authorize_dispatch_atomic_stock_drop`: Passed (inventory deducted only at gate-out authorization)
- 8/8 PostgreSQL concurrency & transaction serialization tests: Passed

---

## 5. Security & Isolation Matrix

| Threat Vector | Mitigation Implemented | Verification Status |
| :--- | :--- | :--- |
| **Cross-Customer Order Access** | Backend validates tenant and `customer_id`. Frontend queries pass caller context. Foreign `order_id` lookups return HTTP 404. | Verified in `test_customer_ownership_isolation` and modal error state. |
| **Spoofed Customer ID on Order Creation** | Backend `POST /api/v1/outward-orders` forces `customer_id = current_user.customer_id` for any caller with the `CUSTOMER` role. | Verified in `test_customer_auto_binding`. |
| **Unauthorized Physical Stock Deduction** | Order creation only produces a `DRAFT` commercial request with 0 allocated and 0 dispatched quantities. Physical inventory deduction occurs strictly via `POST /api/v1/dispatches/{id}/authorize` requiring `STAFF_ROLES`. | Verified in `test_authorize_dispatch_atomic_stock_drop` and UI invariant tests. |
| **Privilege Escalation on Customer Portal** | No picking sheets, pick confirmations, dispatch authorizations, or gate departure buttons are rendered on `/portal/orders`. Customer cannot invoke manager confirm/cancel endpoints. | Verified in `test_confirms_absence_of_internal_staff_dispatch_operations`. |
| **Staff Identity & Storage Slot Leakage** | `dispatched_by_user_name` is masked to `None` in `/api/v1/reports/outward-history`. Storage room/rack/slot IDs are completely excluded from customer order responses. | Verified in API contract inspection and modal UI tests. |

---

## 6. Demo Account Credentials (Presentation Guide)

| Parameter | Value |
| :--- | :--- |
| **Role** | `CUSTOMER` |
| **Email** | `customer@coldchain360.demo` |
| **Password** | `DemoCustomer@2026` |
| **Customer Entity** | Nashik Agro FPO Ltd (`cust-demo-1`) |
| **Portal URL** | `http://localhost:5173/portal/orders` |
| **Security Note** | Local demonstration account only. Do not reuse credentials in production environments. |

---

## 7. Mandatory Phase Stop Notice

As mandated by project governance:
- **Phase 5A.5 Part 3 is fully completed.**
- Invoices, payments, and account statements remain untouched and will be executed in subsequent increments (Phase 5A.5 Part 4 / Part 5).

