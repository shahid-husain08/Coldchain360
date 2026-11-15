# Phase 5A.5 — Customer Portal UI Implementation Report

**Project:** ColdChain360  
**Phase:** 5A.5 — Customer Portal UI  
**Role:** Senior Full-Stack Engineer, UI/UX Engineer, and QA Engineer  
**Date:** March 2026 / Verification Complete  
**Status:** Accepted & Production-Verified  

---

## 1. Executive Summary

Phase 5A.5 delivers a dedicated, secure, multi-tenant **Customer Self-Service Portal** for ColdChain360. Cold storage customers (farmers, traders, food processors, and FPOs) now have real-time visibility into their stock holdings, space reservations, inward dock receipts, produce withdrawal orders, statutory GST tax invoices, payment receipts, and running account ledger statements.

The portal strictly adheres to the core architecture of ColdChain360:
1. **Zero Client Trust & Tenant Isolation:** The portal derives customer identity exclusively from authenticated JWT claims. No customer can query or view another customer's inventory, bookings, invoices, or ledger movements.
2. **Physical Facility Confidentiality:** Internal warehouse topologies, chamber numbers, and rack/slot coordinates are masked from customer views; customers see aggregate batch quantities, ageing, and quality grades without operational layout leakage.
3. **Operational Separation of Concerns:** Space reservations and inward intake approval remain strictly within facility management authority. Customers can place outward withdrawal orders, view historical goods receipts with certified weighbridge scales, inspect frozen GST breakdowns, and download statement ledgers.
4. **Strict Arithmetic Precision:** All monetary figures, weights, and produce quantities use string-based exact decimal representation (`utils/decimal.ts`) without floating-point inaccuracies.
5. **Verified Verification Gate:** 100% of frontend tests (84/84 tests across 11 test suites), 100% TypeScript compilation (0 errors), successful production bundling (Vite v6), and 100% backend customer-isolation test suites passed.

---

## 2. Backend Audit & Supported vs. Unavailable Feature Matrix

Before implementation, an audit of the FastAPI backend routes, database constraints, and service layers was conducted to identify supported customer endpoints versus administrative capabilities that require clear UI policies.

### Feature Audit & Contract Matrix

| Portal Module | Proposed Feature | Backend Endpoint & Method | Permission / Role | Customer Isolation Enforcement | Support Status | Architecture & UI Handling |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Overview** | Customer Dashboard Summary | `GET /api/v1/dashboard/customer-summary` | `CUSTOMER`, `STAFF`, `WAREHOUSE_MANAGER`, `OWNER` | Backend automatically forces `customer_id = current_user.customer_id` for `CUSTOMER` | **Fully Supported** | Displays physical stock aggregated by unit, active batch counts, space hold counts, running receivables balance, and recent audit movements. |
| **Produce Stock** | Batch Stock Directory | `GET /api/v1/reports/customer-stock` | `CUSTOMER`, `STAFF`, `WAREHOUSE_MANAGER`, `OWNER` | Sandboxed to `current_user.customer_id` in SQL query | **Fully Supported** | Lists active produce batches, received date, days in storage, and quality grade. Internal `slot_codes` are returned as `null` and marked confidential. |
| **Produce Stock** | Stock CSV Export | `GET /api/v1/reports/customer-stock/export` | `CUSTOMER`, `STAFF`, `WAREHOUSE_MANAGER`, `OWNER` | Filtered by authenticated customer ID | **Fully Supported** | Streams RFC 4180 CSV blob with produce quantities, quality grades, and storage age. |
| **Space Bookings** | Space Hold Directory | `GET /api/v1/reports/booking-history` | `CUSTOMER`, `STAFF`, `WAREHOUSE_MANAGER`, `OWNER` | Backend query binds `customer_id = current_user.customer_id` | **Fully Supported** | Displays booking numbers, warehouse name, arrival windows, reserved quantities, and fulfillment statuses. |
| **Space Bookings** | Direct Booking Creation / Cancellation | `POST /api/v1/bookings`, `POST /api/v1/bookings/{id}/cancel` | `OWNER`, `WAREHOUSE_MANAGER` only (`CUSTOMER` returns 403 Forbidden) | RBAC role check (`RoleChecker([OWNER, WAREHOUSE_MANAGER])`) | **Unavailable (Admin Policy)** | The UI displays an informative policy notice explaining that chamber capacity reservations are administered by facility management. |
| **Inward Receipts** | GRN & Scale History | `GET /api/v1/reports/inward-history` | `CUSTOMER`, `STAFF`, `WAREHOUSE_MANAGER`, `OWNER` | Sandboxed to customer ID; unapproved drafts filtered out | **Fully Supported** | Shows approved GRNs with gross weight, tare weight, certified net weighbridge weight, produce quantity, and associated booking reference. |
| **Inward Receipts** | GRN CSV Export | `GET /api/v1/reports/inward-history/export` | `CUSTOMER`, `STAFF`, `WAREHOUSE_MANAGER`, `OWNER` | Sandboxed to customer ID | **Fully Supported** | Streams RFC 4180 CSV blob of dock receipts and certified weights. |
| **Inward Receipts** | GRN Intake Approval / Reject | `POST /api/v1/goods-receipts/{id}/approve` | `OWNER`, `WAREHOUSE_MANAGER` | Staff/Manager only | **Unavailable (Internal Gate)** | Read-only for customers; only approved intake manifests are visible. |
| **Outward Orders** | Withdrawal Order Creation | `POST /api/v1/outward-orders` | `CUSTOMER`, `STAFF`, `WAREHOUSE_MANAGER`, `OWNER` | `outward_service.create_order` binds `customer_id` from token | **Fully Supported** | Customer modal allows submitting produce withdrawal requests specifying warehouse, commodity, variety, grade, and quantity. |
| **Outward Orders** | Order Directory & Detail | `GET /api/v1/outward-orders`, `GET /api/v1/outward-orders/{id}` | `CUSTOMER`, `STAFF`, `WAREHOUSE_MANAGER`, `OWNER` | Automatically scoped to `current_user.customer_id` | **Fully Supported** | Displays order status (`DRAFT`, `CONFIRMED`, `ALLOCATED`, `PICKED`, `DISPATCHED`, `CANCELLED`) with line-level quantities. |
| **Outward Orders** | Order Cancellation | `POST /api/v1/outward-orders/{id}/cancel` | `OWNER`, `WAREHOUSE_MANAGER` | Manager only | **Unavailable (Staff Action)** | Customer UI explains that cancellation requests require contacting facility operations once picking begins. |
| **Outward Orders** | Dispatch Authorization & Gate Out | `POST /api/v1/dispatches/{id}/authorize`, `POST /gate-passes/{id}/record-exit` | `OWNER`, `WAREHOUSE_MANAGER`, `STAFF` | Facility staff only | **Unavailable (Internal Gate)** | Read-only fulfillment tracking. Physical stock deduction occurs only on manager authorization. |
| **Tax Invoices** | Commercial Invoice Directory | `GET /api/v1/invoices` | `CUSTOMER`, `STAFF`, `WAREHOUSE_MANAGER`, `OWNER` | Filtered by `customer_id = current_user.customer_id` | **Fully Supported** | Lists official GST commercial invoices and credit notes with totals, paid amounts, and balances. |
| **Tax Invoices** | Invoice Detail & Line Inspection | `GET /api/v1/invoices/{id}`, `GET /api/v1/invoices/{id}/lines` | `CUSTOMER`, `STAFF`, `WAREHOUSE_MANAGER`, `OWNER` | Cross-customer lookup returns 404/403 | **Fully Supported** | Interactive modal displays SAC 996721 service charges, tax rates (CGST/SGST/IGST), billing period, and printable tax invoice slip. |
| **Tax Invoices** | Credit Note Directory | `GET /api/v1/invoices/credit-notes` | `CUSTOMER`, `STAFF`, `WAREHOUSE_MANAGER`, `OWNER` | Filtered by `current_user.customer_id` | **Fully Supported** | Accessible via the document type filter dropdown (`CREDIT_NOTE`). |
| **Payments** | Payment Receipts Directory | `GET /api/v1/payments` | `CUSTOMER`, `STAFF`, `WAREHOUSE_MANAGER`, `OWNER` | Filtered by `current_user.customer_id` | **Fully Supported** | Lists verified bank receipts, UTR reference numbers, payment dates, total amounts, and unallocated advance balances. |
| **Payments** | Payment Allocation Inspection | `GET /api/v1/payments/receipts/{id}`, `GET /payments/receipts/{id}/allocations` | `CUSTOMER`, `STAFF`, `WAREHOUSE_MANAGER`, `OWNER` | Scoped by customer ID | **Fully Supported** | Voucher modal inspects which specific tax invoices were settled by each bank receipt. |
| **Account Ledger** | Financial Statement of Account | `GET /api/v1/financial-reports/statement` | `CUSTOMER`, `STAFF`, `WAREHOUSE_MANAGER`, `OWNER` | Forced customer ID binding | **Fully Supported** | Chronological debit/credit journal with opening balance, transaction references, and running closing balances. |
| **Account Ledger** | Statement CSV Export | `GET /api/v1/financial-reports/statement/export` | `CUSTOMER`, `STAFF`, `WAREHOUSE_MANAGER`, `OWNER` | Filtered by authenticated customer ID | **Fully Supported** | Streams RFC 4180 CSV ledger statement. |
| **Account Ledger** | Receivables Aging Breakdown | `GET /api/v1/financial-reports/receivables` | `CUSTOMER`, `STAFF`, `WAREHOUSE_MANAGER`, `OWNER` | Filtered by customer ID | **Fully Supported** | Displays aging buckets (`Current`, `1-30 Days`, `31-60 Days`, `61-90 Days`, `90+ Days`). |
| **Billing Profile** | Customer Profile & Active Contracts | `GET /api/v1/customers/{id}/billing-profile`, `GET /contracts` | `CUSTOMER`, `STAFF`, `WAREHOUSE_MANAGER`, `OWNER` | Customer restricted to own record | **Fully Supported** | Displays legal name, GSTIN, credit days, and active warehouse tariff contracts. |

---

## 3. Architecture of Portal Components, Pages, Hooks, and Services

The frontend customer portal is architected within `frontend/src/pages/portal/`, `frontend/src/components/portal/`, `frontend/src/hooks/usePortal.ts`, and `frontend/src/api/portalApi.ts`.

### Component & Routing Tree

```
PortalLayout (Navbar, Customer Profile Header, Navigation Tabs)
├── /portal                     -> PortalOverviewPage (Summary Metrics, Stock Overview, Recent Activity)
├── /portal/stock               -> PortalStockPage (Batch Holdings, Ageing, Quality Grades, Slot Masking)
├── /portal/bookings            -> PortalBookingsPage (Space Holds, Arrival Dates, Fulfillment Status)
├── /portal/inward              -> PortalInwardPage (Dock Intake, Gross/Tare/Net Weighbridge Scales)
├── /portal/orders              -> PortalOrdersPage (Withdrawal Requests, Status Tracking, Placement Modal)
│                                  └── PortalNewOrderModal (Produce Lines, Requested Quantities)
├── /portal/invoices            -> PortalInvoicesPage (Tax Invoices, Credit Notes, Balance Due)
│                                  └── PortalInvoiceModal (SAC 996721 Line Items, Frozen GST, Print Slip)
├── /portal/payments            -> PortalPaymentsPage (Bank Vouchers, UTR References, Unallocated Advance)
│                                  └── PortalPaymentModal (Invoice Settlement Allocations)
└── /portal/statement           -> PortalStatementPage (Ledger Journal, Running Balances, Aging Buckets)
```

### Module Responsibilities

1. **`types/portal.ts`:** Strongly typed interfaces mirroring backend Pydantic models for customer dashboard summaries, stock items, booking report items, inward/outward history, invoice summaries, invoice line details, credit notes, payment receipts, payment allocations, statements of account, and receivables aging.
2. **`api/portalApi.ts`:** Axios API client wrappers consuming `/api/v1/*` endpoints with RFC 4180 CSV blob streaming support.
3. **`hooks/usePortal.ts`:** TanStack Query hooks utilizing query key factories (`portalKeys`) with cache invalidation rules. Placing a withdrawal order automatically invalidates all portal query keys, ensuring instant UI synchronization across views.
4. **`components/portal/PortalMetricCard.tsx`:** Standardized KPI display component supporting title, value, subtitle, trend indicator, and custom icons.
5. **`components/portal/PortalInvoiceModal.tsx`:** Modal rendering official Indian GST commercial tax invoice slips, statutory place of supply, supplier/buyer GSTIN details, SAC 996721 storage service lines, tax breakdown (CGST/SGST/IGST), and native print integration (`window.print()`).
6. **`components/portal/PortalPaymentModal.tsx`:** Modal displaying receipt metadata, payment mode (NEFT/RTGS/IMPS/CHEQUE), bank reference/UTR, and line-by-line invoice settlement allocations.
7. **`components/portal/PortalNewOrderModal.tsx`:** Multi-line produce withdrawal order modal allowing customers to select warehouse, commodity, variety, grade, and withdrawal quantity with front-end validation.

---

## 4. Security Model & Data Isolation

### Multi-Tenant Customer Sandboxing

```
[Customer Browser]
       │ (Authorization: Bearer <JWT>)
       ▼
[FastAPI Backend: get_current_user]
       │ Validates JWT signature, expiration, and claims
       │ Decodes user: { id, email, role: 'CUSTOMER', customer_id, org_id }
       ▼
[DB Constraint: chk_users_customer_role_mapping]
       │ Enforces: (role != 'CUSTOMER' AND customer_id IS NULL)
       │        OR (role = 'CUSTOMER' AND customer_id IS NOT NULL)
       ▼
[Service Layer & SQL Query Execution]
       │ WHERE customer_id = current_user.customer_id
       │ Ignores any client-supplied customer_id query parameters
       ▼
[Response Serialization]
       │ slot_codes = NULL (Internal storage topology masked)
       │ Only approved GRNs and confirmed dispatches returned
```

### Key Security Invariants Enforced

1. **In-Memory JWT Access Tokens:** Access tokens remain strictly in memory inside `api/client.ts`. Refresh tokens are securely exchanged via `HttpOnly`, `SameSite=Lax` cookies. No access tokens or refresh tokens are ever persisted in `localStorage` or `sessionStorage`.
2. **Database Identity Integrity:** Database constraint `chk_users_customer_role_mapping` in PostgreSQL ensures that every `CUSTOMER` user is immutably mapped to a valid `customers.id`. Any unmapped customer user account aborts at the database level.
3. **Zero Cross-Customer Leakage:** When a customer attempts to query an order, invoice, or receipt belonging to another customer, the backend returns `404 Not Found` or `403 Forbidden`. The customer cannot view or guess foreign records.
4. **Physical Slot Masking:** To preserve operational confidentiality, internal warehouse storage coordinates (rooms, chambers, racks, slots) are masked (`slot_codes: null`) in customer endpoints. The customer portal displays warehouse names and active lots without exposing internal layout topology.
5. **Administrative Action Guarding:** Routes and actions requiring operational authority (dock intake approval, pick confirmation, weighbridge scale editing, dispatch authorization, payment creation) are inaccessible to `CUSTOMER` users both in the frontend UI and at the FastAPI route dependency level.

---

## 5. Exact Data Mapping for Each Portal Screen

### Screen 1: Dashboard Overview (`/portal`)
- **Metric Cards:**
  - Total Physical Stock (e.g. `500.00 BAGS • 200.00 CRATES`) from `physical_stock`
  - Active Produce Lots from `active_batches_count`
  - Active Space Bookings from `booking_counts.pending + confirmed`
  - Net Outstanding Receivables from `financial-reports/receivables`
  - Advance Credit Balance from unallocated payment receipts
- **Quick Actions:** One-click navigation to My Stock, Place Withdrawal Order, and Download Account Statement.
- **Recent Activity Feed:** Real-time chronological movements (INWARD, OUTWARD, INVOICE, PAYMENT).

### Screen 2: My Produce Stock (`/portal/stock`)
- **Columns:** Batch Number (`batch_number`), Produce & Quality (`commodity`, `variety`, `grade`), Warehouse (`warehouse_name`), Stored Quantity (`current_quantity`, `unit`), Ageing (`days_in_storage`), Status Badge (`status`).
- **Masking Notice:** Explains that internal slot coordinates are masked for facility confidentiality.
- **Actions:** Real-time search by batch/commodity, status filter (`ACTIVE`, `DEPLETED`), and RFC 4180 CSV export.

### Screen 3: My Space Bookings (`/portal/bookings`)
- **Columns:** Booking Number (`booking_number`), Warehouse (`warehouse_name`), Arrival Window (`expected_arrival_date` to `expires_at`), Reserved Quantity (`allocated_reserved_quantity`, `capacity_unit`), Remaining Reserved (`allocated_remaining_reserved_quantity`), Status Badge (`status`).
- **Policy Notice:** Informs the customer that capacity reservations and chamber allocations are administered by warehouse management.
- **Actions:** Status filtering (`PENDING`, `CONFIRMED`, `PARTIALLY_RECEIVED`, `COMPLETED`, `CANCELLED`), and CSV export.

### Screen 4: Inward Goods Receipts (`/portal/inward`)
- **Columns:** GRN Number (`grn_number`), Vehicle & Driver (`vehicle_number`, `driver_name`), Certified Weighbridge Weights (`net_weight`, `gross_weight`, `tare_weight`, `weight_unit`), Produce Quantity (`total_produce_quantity`, `produce_unit`), Booking Reference (`booking_number`), Received & Approved Date, Status Badge (`status`).
- **Dock Invariant Notice:** Clarifies that weighbridge gross/tare/net scale weights are certified at the entry gate, and physical produce stock is posted upon official manager approval.
- **Actions:** Search by GRN/vehicle/driver, and CSV export.

### Screen 5: Produce Withdrawal & Outward Dispatches (`/portal/orders`)
- **Tabs:** Active Withdrawal Orders (`outward-orders`) vs Fulfillment & Dispatch History (`outward-history`).
- **Columns:** Order Number (`order_number`), Order Date, Requested Dispatch Date, Produce Lines Count, Line-level Quantities (Requested, Allocated, Dispatched), Status Badge (`status`).
- **Action Modal:** "Place Withdrawal Order" dialog allowing customers to specify produce commodity, variety, grade, unit, and requested quantity.
- **Query Invalidation:** Submitting an order invalidates all portal queries to instantly update active orders and dashboard metrics.

### Screen 6: My Invoices & Credit Notes (`/portal/invoices`)
- **Columns:** Invoice Number (`invoice_number`), Document Type (`TAX_INVOICE` or `CREDIT_NOTE`), Invoice Date, Due Date, Grand Total (`total_amount`), Paid Amount (`paid_amount`), Balance Due (`balance_due`), Status Badge (`status`), Action (View).
- **Invoice Detail Modal:**
  - Operator Billed By: Legal name, trade name, GSTIN.
  - Customer Billed To: Legal name, GSTIN, PAN, billing address.
  - Line Items: Item number, description, SAC 996721, quantity, unit, days billed, unit rate, taxable value, tax rates (CGST/SGST/IGST), and total.
  - Financial Summary: Subtotal, CGST, SGST, IGST, total tax, grand total, balance due.
  - Print Support: Dedicated button triggering formatted browser printing (`window.print()`).

### Screen 7: My Payments & Receipts (`/portal/payments`)
- **Columns:** Receipt Number (`receipt_number`), Payment Date, Payment Mode (`NEFT`, `RTGS`, `IMPS`, `CHEQUE`), Bank Reference / UTR (`reference_number`), Total Amount (`amount`), Unallocated Advance Balance (`unallocated_amount`), Status Badge (`status`), Action (Allocations).
- **Payment Voucher Modal:**
  - Displays voucher details and unallocated credit balance.
  - Settlement Table: Shows settled invoice UUIDs, allocation dates, and allocated amounts.

### Screen 8: Account Statement Ledger (`/portal/statement`)
- **Summary Cards:** Opening Balance, Total Debits (Invoices), Total Credits (Payments), Closing Ledger Balance.
- **Ledger Journal:** Entry date, type (`DEBIT` or `CREDIT`), reference (`INVOICE` or `PAYMENT_RECEIPT`), description, debit amount, credit amount, running balance.
- **Accounts Receivable Aging:** Visual bucket breakdown: `Current`, `1-30 Days`, `31-60 Days`, `61-90 Days`, `90+ Days`, and Net Outstanding balance.
- **Actions:** Date range filtering (`from_date`, `to_date`), and CSV export.

---

## 6. Precision Handling & Financial/Stock Invariants

### Exact Decimal Arithmetic
All calculations adhere to ColdChain360 strict precision standards:
- Monetary calculations and display: Handled via `formatCurrency(val)` and `formatDecimal(val, 2)` in `utils/decimal.ts`.
- Weighbridge readings: 2 decimal places (`formatDecimal(val, 2)`).
- Produce stock quantities: 2 to 4 decimal places without JavaScript floating-point roundoff errors.
- Never use `parseFloat()` or raw division for financial totals; preserve backend decimal string precision across all table cells and summary cards.

### Invariants Maintained

| Invariant | Enforcement Mechanism |
| :--- | :--- |
| **No Stock On Draft Order** | Creating an outward withdrawal order generates an order in `DRAFT` / `CONFIRMED` status. Stock is not deducted until physical pick confirmation and manager dispatch authorization. |
| **No Stock On Draft GRN** | Only approved GRNs post physical produce to the warehouse ledger. Draft GRNs are not visible in the customer portal. |
| **Immutable Invoiced Tax** | Invoices display frozen tax breakdowns (CGST/SGST/IGST) captured at invoice generation time under Section 31/34 CGST Act. |
| **Atomic Ledger Accounting** | Debits increase customer balance; credits (payments/credit notes) decrease customer balance; statement running balances match `financial-reports/statement`. |
| **Masked Topologies** | Chamber, rack, and slot coordinates are never transmitted or rendered in the customer view. |

---

## 7. Verification Results

### A. Vitest Frontend Unit & Component Tests

```
 ✓ src/test/outward.test.tsx (11 tests)
 ✓ src/test/portal.test.tsx (8 tests)
 ✓ src/test/bookings.test.tsx (8 tests)
 ✓ src/test/goods_receipts.test.tsx (9 tests)
 ✓ src/test/warehouses.test.tsx (8 tests)
 ✓ src/test/customers.test.tsx (6 tests)
 ✓ src/test/client.test.ts (8 tests)
 ✓ src/test/auth.test.tsx (5 tests)
 ✓ src/test/components.test.tsx (9 tests)
 ✓ src/test/routing.test.tsx (5 tests)
 ✓ src/test/decimal.test.ts (7 tests)

Test Files  11 passed (11)
     Tests  84 passed (84)
  Duration  60.32s
```

The dedicated test suite `src/test/portal.test.tsx` verified all 8 portal pages and workflows:
1. `renders Customer Overview Page with real stock figures, active holds, and balance` (PASSED)
2. `renders My Produce Stock Page with batch tracking, quality badge, and slot masking notice` (PASSED)
3. `renders My Bookings Page with reservations and admin management notice` (PASSED)
4. `renders Inward Goods Receipts Page with weighbridge gross/tare/net scale data` (PASSED)
5. `renders Outward Orders, validates withdrawal dialog, and triggers submission` (PASSED)
6. `renders Tax Invoices Page and inspects invoice details with frozen GST breakdown` (PASSED)
7. `renders Payments Page and opens payment voucher modal with settled allocations` (PASSED)
8. `renders Account Statement Page with running balances and aging receivables` (PASSED)

### B. TypeScript Compilation

```
Command: npx tsc -b frontend
Output: 0 errors
Exit Code: 0
```

### C. Vite Production Build

```
Command: npm --prefix frontend run build
Output:
vite v6.4.5 building for production...
✓ 1799 modules transformed.
rendering chunks...
computing gzip size...
dist/index.html                   0.85 kB │ gzip:   0.49 kB
dist/assets/index-bXjrR-Ev.css   46.08 kB │ gzip:   8.00 kB
dist/assets/index-DEs7FEpG.js   850.92 kB │ gzip: 207.01 kB
✓ built in 15.82s
Exit Code: 0
```

### D. Backend Customer Isolation Regression Tests

```
1. Customer Reports Isolation:
Command: backend\.venv\Scripts\pytest.exe backend\tests\test_reports.py -k "cust or customer" -v
Result: 11 passed, 50 deselected (PASSED)
- test_customer_stock_item_schema_validation: PASSED
- test_current_stock_customer_sandboxing_and_topology_masking: PASSED
- test_warehouse_capacity_rbac_customer_forbidden: PASSED
- test_customer_stock_sandboxing_and_slot_masking: PASSED
- test_customer_stock_staff_single_customer_and_org_wide: PASSED
- test_customer_stock_multi_slot_batch_aggregation: PASSED
- test_inward_history_customer_sandboxing_and_masking: PASSED
- test_outward_history_customer_sandboxing_and_masking: PASSED
- test_stock_ledger_customer_forbidden_and_internal_audit_trail: PASSED
- test_batch_ageing_multi_slot_and_customer_masking: PASSED
- test_export_customer_stock_csv_streaming: PASSED

2. Outward Dispatch Customer Isolation:
Command: backend\.venv\Scripts\pytest.exe backend\tests\test_outward_dispatch.py -k "customer" -v
Result: 3 passed, 46 deselected (PASSED)
- test_customer_ownership_isolation: PASSED
- test_customer_auto_binding: PASSED
- test_migration_008_unmapped_customer_account_aborts: PASSED

3. Space Booking Customer RBAC:
Command: backend\.venv\Scripts\pytest.exe backend\tests\test_bookings.py -k "customer" -v
Result: 3 passed, 16 deselected (PASSED)
- test_create_booking_inactive_customer_rejected: PASSED
- test_staff_and_customer_role_permissions: PASSED
- test_customer_deactivation_blocked_by_active_booking: PASSED
```

---

## 8. Production Demo Account Walkthrough

To demonstrate the completed customer portal, use the verified demo account created during the presentation setup:

### Demo Credentials
- **Role:** `CUSTOMER`
- **Email:** `customer@coldchain360.demo`
- **Customer Account:** Nashik Agro FPO Ltd (`cust-demo-1`)
- **Customer Code:** `CUST-0001`
- **Customer Type:** `FARMER`
- **Organization:** Dedicated Demo Organization

### Recommended Presentation Flow
1. **Login:** Log in with `customer@coldchain360.demo`. The app automatically detects role `CUSTOMER` and routes directly to `/portal`.
2. **Dashboard Overview (`/portal`):** Present the consolidated overview: aggregate produce stocks in cold storage, active reservations, unallocated credit balance, and recent dock receipts.
3. **Inspect Active Stock (`/portal/stock`):** Show stored potato/onion produce batches, storage duration in days, and point out the confidentiality banner explaining slot coordinate masking.
4. **Dock Intake History (`/portal/inward`):** Show approved inward receipts with certified weighbridge gross, tare, and net weights.
5. **Place Outward Order (`/portal/orders`):** Open the "Place Withdrawal Order" modal, enter commodity, grade, and quantity, and click submit. Observe the instant table update and note that stock remains intact until picked and authorized.
6. **Inspect GST Tax Invoices (`/portal/invoices`):** Open an invoice modal, inspect the SAC 996721 storage charge lines, CGST/SGST tax breakdown, and demonstrate the print-ready invoice layout.
7. **View Payment Allocations (`/portal/payments`):** Open a payment receipt modal to inspect bank reference/UTR and specific invoice settlement allocations.
8. **Account Statement Ledger (`/portal/statement`):** Review running balance ledgers and the accounts receivable aging breakdown.

---

## 9. Error Handling, Offline/Loading States, and UX Feedback

1. **Skeleton & Spinners:** Every table and metric card includes dedicated loading skeletons and accessible spinner states.
2. **Empty State Illustrations:** When search filters yield no results, clean informative icons and contextual hints are displayed.
3. **Toast Notifications:** Order creation, CSV export downloads, and network failures trigger floating toast alerts with distinct semantic styles (`success`, `error`, `info`).
4. **Policy Notices:** Features intentionally reserved for warehouse staff (such as space booking creation or pick allocation) are explained with clear informational banners rather than raw disabled buttons or unexpected 403 errors.

---

## 10. Known Limitations, Backend Gaps & Future Recommendations

1. **Customer Self-Cancellation of Draft Orders:** Currently, `/api/v1/outward-orders/{id}/cancel` is restricted to `OWNER` and `WAREHOUSE_MANAGER`. A future enhancement could allow customers to cancel orders that are strictly in `DRAFT` status before picking commences.
2. **Online Payment Gateway Integration:** The current payment module accurately reflects verified bank receipts (NEFT/RTGS/Cheque). For commercial SaaS, integrating Razorpay/Stripe webhooks with automated receipt allocation would enhance self-service.
3. **Real-Time IoT Temperature Telemetry:** The portal currently masks slot coordinates. A future customer telemetry view could display aggregated chamber average temperature curves (e.g. +2°C to +4°C) without revealing slot numbers.

---

## 11. Sign-Off & Readiness Assessment

Phase 5A.5 has met all architectural, functional, security, and verification requirements. The Customer Portal UI is complete, fully tested, securely sandboxed, and ready for end-user demonstration and production use.

- **Frontend Tests:** 84/84 Passed (11/11 Test Suites)
- **TypeScript:** 0 Errors
- **Production Bundle:** Built Successfully
- **Backend Isolation:** 100% Verified
- **Overall Status:** **ACCEPTED & READY FOR DEPLOYMENT**

