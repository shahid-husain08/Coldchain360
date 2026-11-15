# ColdChain360 — Phase 5A.4.4: Outward Dispatch Orders, Batch Picking & Gate-Out UI Implementation Report

**Project:** ColdChain360  
**Phase:** 5A.4.4 — Outward Dispatch Orders, Batch Picking & Gate-Out UI  
**Execution Date:** November 8, 2026  
**Status:** Complete & Fully Verified  

---

## 1. Executive Summary & Deliverables

Phase 5A.4.4 delivers the production-grade frontend user interface for ColdChain360 Outward Fulfillment, Batch Picking, Staging, Logistics Weighbridge recording, Manager Dispatch Authorization, and Security Perimeter Gate-Out clearance.

All user interfaces adhere strictly to ColdChain360's architectural invariants:
- **Commercial Intent vs. Physical Inventory:** Outward Order creation and confirmation capture commercial withdrawal demand without deducting inventory.
- **Soft Reservation vs. Hard Deduction:** Dispatch creation places soft reservations (`available_to_pick` decremented) while leaving physical inventory intact. Physical stock deduction occurs **exclusively** during atomic manager authorization.
- **Independent Weighbridge Scale Metrics:** Scale weighbridge figures (gross/tare/net in KG) are kept separate from physical produce packaging units (BAGS, CRATES, QUINTAL).
- **Perimeter Security Gate Clearance:** Once authorized, official printable Gate Passes are issued. Security guards log exit timestamps at perimeter gates, permanently sealing the record and locking pre-departure returns.
- **Compensating Return Lineage:** Pre-departure returns strictly classify condition (`GOOD`, `QUARANTINE`, `DAMAGED`) with mandatory rationales and generate compensating ledger movements.

### Key Deliverables Implemented:
1. **Types & Domain Models:** [`frontend/src/types/outward.ts`](file:///d:/ColdChain360/frontend/src/types/outward.ts), [`frontend/src/types/inventory.ts`](file:///d:/ColdChain360/frontend/src/types/inventory.ts).
2. **API Client Services:** [`frontend/src/api/outwardApi.ts`](file:///d:/ColdChain360/frontend/src/api/outwardApi.ts) covering 18 REST endpoints.
3. **Reactive Query & Mutation Hooks:** [`frontend/src/hooks/useOutward.ts`](file:///d:/ColdChain360/frontend/src/hooks/useOutward.ts) with cache invalidation across orders, dispatches, gate passes, and inventory.
4. **Status Badges:** [`OutwardOrderStatusBadge.tsx`](file:///d:/ColdChain360/frontend/src/components/outward/OutwardOrderStatusBadge.tsx), [`DispatchStatusBadge.tsx`](file:///d:/ColdChain360/frontend/src/components/outward/DispatchStatusBadge.tsx), [`GatePassStatusBadge.tsx`](file:///d:/ColdChain360/frontend/src/components/outward/GatePassStatusBadge.tsx).
5. **Modals & Dialogs:**
   - [`OutwardOrderFormModal.tsx`](file:///d:/ColdChain360/frontend/src/components/outward/OutwardOrderFormModal.tsx): Multi-line produce order form.
   - [`CreateDispatchModal.tsx`](file:///d:/ColdChain360/frontend/src/components/outward/CreateDispatchModal.tsx): Automatic FIFO vs manual batch/slot picking.
   - [`ConfirmPickModal.tsx`](file:///d:/ColdChain360/frontend/src/components/outward/ConfirmPickModal.tsx): Physical pick verification and short-pick release.
   - [`DispatchLogisticsModal.tsx`](file:///d:/ColdChain360/frontend/src/components/outward/DispatchLogisticsModal.tsx): Vehicle, driver, and dock weighbridge readings.
   - [`DispatchAuthorizationDialog.tsx`](file:///d:/ColdChain360/frontend/src/components/outward/DispatchAuthorizationDialog.tsx): 4-step atomic stock deduction modal.
   - [`ReturnToStockModal.tsx`](file:///d:/ColdChain360/frontend/src/components/outward/ReturnToStockModal.tsx): Pre-departure return with condition classification.
   - [`GatePassSlip.tsx`](file:///d:/ColdChain360/frontend/src/components/outward/GatePassSlip.tsx): Browser-native printable gate pass document.
6. **Pages & Routing:**
   - [`OutwardOrderListPage.tsx`](file:///d:/ColdChain360/frontend/src/pages/outward/OutwardOrderListPage.tsx): Unified hub with Orders, Dispatches, and Gate Passes tabs.
   - [`OutwardOrderDetailPage.tsx`](file:///d:/ColdChain360/frontend/src/pages/outward/OutwardOrderDetailPage.tsx): Order header, produce lines table, dispatches, and actions.
   - [`OutwardDispatchDetailPage.tsx`](file:///d:/ColdChain360/frontend/src/pages/outward/OutwardDispatchDetailPage.tsx): Dispatch fulfillment control center.
   - [`GatePassDetailPage.tsx`](file:///d:/ColdChain360/frontend/src/pages/outward/GatePassDetailPage.tsx): Security checkpoint and exit logging.
   - App routing updated in [`frontend/src/App.tsx`](file:///d:/ColdChain360/frontend/src/App.tsx).
7. **Comprehensive Automated Test Suite:** [`frontend/src/test/outward.test.tsx`](file:///d:/ColdChain360/frontend/src/test/outward.test.tsx) passing 11/11 tests. Total frontend tests: 76/76 passing.

---

## 2. Outward Fulfillment Lifecycle & Status State Machines

```mermaid
stateDiagram-v2
    direction TB

    state "Outward Order Lifecycle" as OrderFlow {
        DRAFT_ORD: DRAFT
        CONFIRMED_ORD: CONFIRMED
        PARTIAL_ORD: PARTIALLY_DISPATCHED
        COMPLETED_ORD: COMPLETED
        CANCELLED_ORD: CANCELLED

        [*] --> DRAFT_ORD: Create Order
        DRAFT_ORD --> CONFIRMED_ORD: Confirm Order (Manager)
        DRAFT_ORD --> CANCELLED_ORD: Cancel (Manager)
        CONFIRMED_ORD --> PARTIAL_ORD: Partial Dispatch Authorized
        PARTIAL_ORD --> COMPLETED_ORD: Final Dispatch Authorized
        CONFIRMED_ORD --> COMPLETED_ORD: Full Dispatch Authorized
    }

    state "Outward Dispatch Lifecycle" as DispatchFlow {
        DRAFT_DSP: DRAFT
        PICKING_DSP: PICKING
        PICKED_DSP: PICKED
        DISPATCHED_DSP: DISPATCHED
        PARTIAL_RET: PARTIALLY_RETURNED
        RETURNED_STOCK: RETURNED_TO_STOCK
        CANCELLED_DSP: CANCELLED

        [*] --> DRAFT_DSP: Create Dispatch (Soft Reserve)
        DRAFT_DSP --> PICKING_DSP: Print Pick Sheet
        PICKING_DSP --> PICKED_DSP: Confirm Pick (Short-pick Released)
        DRAFT_DSP --> CANCELLED_DSP: Cancel Dispatch (Release Soft Reserve)
        PICKING_DSP --> CANCELLED_DSP: Cancel Dispatch (Release Soft Reserve)
        PICKED_DSP --> CANCELLED_DSP: Cancel Dispatch (Release Soft Reserve)
        PICKED_DSP --> DISPATCHED_DSP: Authorize Dispatch (Atomic Deduction & GatePass)
        DISPATCHED_DSP --> PARTIAL_RET: Pre-Departure Return (Partial)
        DISPATCHED_DSP --> RETURNED_STOCK: Pre-Departure Return (Full)
    }

    state "Security Gate Pass Lifecycle" as GatePassFlow {
        ISSUED_GP: ISSUED (At Dock)
        DEPARTED_GP: DEPARTED (Gate-Out)
        CANCELLED_GP: CANCELLED_AT_GATE

        [*] --> ISSUED_GP: Issued on Dispatch Authorization
        ISSUED_GP --> DEPARTED_GP: Record Exit (Security Guard)
        ISSUED_GP --> CANCELLED_GP: Void Gate Pass (Supervisor)
    }
```

---

## 3. Strict Inventory & Accounting Invariants

| Action | Physical Inventory State | Available-to-Pick State | Ledger Movement Appended? | Gate Pass Generated? |
| :--- | :--- | :--- | :--- | :--- |
| **Create Outward Order** | Unchanged | Unchanged | No | No |
| **Confirm Outward Order** | Unchanged | Unchanged | No | No |
| **Create Dispatch (FIFO / Manual)** | Unchanged | **Decremented** (Soft Reservation) | No | No |
| **Cancel Dispatch** | Unchanged | **Restored** (Reservation Released) | No | No |
| **Confirm Pick (Short-Pick)** | Unchanged | Shortfall released back to stock | No | No |
| **Manager Authorization** | **Deducted** atomically | Reservation finalized | **Yes** (`OUTWARD`) | **Yes** (`ISSUED`) |
| **Pre-Departure Return** | **Restored** / Sub-batch created | Restored | **Yes** (`RETURN_TO_STOCK`) | Status retained |
| **Gate Exit (Departed)** | Unchanged | Unchanged | No | Locked permanently |

---

## 4. UI Component Hierarchy & Architecture Map

```
frontend/src/
├── types/
│   ├── outward.ts               # Outward order, dispatch, pick task, gate pass types
│   └── inventory.ts             # Batch and batch location types
├── api/
│   └── outwardApi.ts            # 18 REST client endpoints with Axios
├── hooks/
│   └── useOutward.ts            # TanStack Query hooks and cache invalidation
├── components/
│   └── outward/
│       ├── OutwardOrderStatusBadge.tsx    # Order badge (DRAFT, CONFIRMED, etc.)
│       ├── DispatchStatusBadge.tsx        # Dispatch badge (DRAFT, PICKING, PICKED, etc.)
│       ├── GatePassStatusBadge.tsx        # Gate pass badge (ISSUED, DEPARTED, CANCELLED)
│       ├── OutwardOrderFormModal.tsx      # Multi-line produce withdrawal form
│       ├── CreateDispatchModal.tsx        # Dispatch allocation strategy modal
│       ├── ConfirmPickModal.tsx           # Physical pick tally confirmation modal
│       ├── DispatchLogisticsModal.tsx     # Vehicle & dock weighbridge modal
│       ├── DispatchAuthorizationDialog.tsx# 4-step atomic stock deduction modal
│       ├── ReturnToStockModal.tsx         # Pre-departure return with condition modal
│       └── GatePassSlip.tsx               # Printable official security gate pass
└── pages/
    └── outward/
        ├── OutwardOrderListPage.tsx       # Main hub with 3-tab directory table
        ├── OutwardOrderDetailPage.tsx     # Order details, lines, dispatches list
        ├── OutwardDispatchDetailPage.tsx  # Dispatch fulfillment control center
        └── GatePassDetailPage.tsx         # Gate pass detail & security exit logging
```

---

## 5. Outward Orders Management

### Order Creation Modal (`OutwardOrderFormModal`)
- Multi-line produce itemization using React Hook Form and Zod array validation.
- Selects requesting customer and fulfillment warehouse from active master data.
- Live tally calculation showing total requested packaging containers.
- Operational invariant card reminding users that order creation does NOT deduct physical inventory.

### Order Detail Page (`OutwardOrderDetailPage`)
- Visual banner displaying status-specific invariants (Draft notice vs Confirmed notice).
- Header action buttons guarded by RBAC:
  - **Confirm Order:** Restricted to `OWNER` and `WAREHOUSE_MANAGER`. Locks requested demand and allows dispatch allocations.
  - **Create Dispatch:** Available on confirmed orders with remaining unfulfilled demand.
  - **Cancel Order:** Prohibited if any active dispatches exist.
- Produce lines table itemizing Requested, Allocated, and Dispatched quantities with remaining balance calculation.
- Linked Dispatches table with live status badges and direct navigation.

---

## 6. Dispatch Planning & Stock Allocation

### Allocation Strategy in `CreateDispatchModal`
The dispatch creation modal offers two allocation mechanisms:
1. **Automatic FIFO Allocation (Recommended):**
   - Flags `auto_allocate_fifo: true`.
   - The backend locks batches/slots using 3-level database row locks and assigns the oldest produce by `received_date ASC`.
2. **Manual Batch & Slot Selection:**
   - Queries customer's active batches in the warehouse: `GET /api/v1/inventory/batches?customer_id=...&warehouse_id=...&status=ACTIVE`.
   - Flattens available slot locations and displays batch number, commodity, variety, grade, slot code, and available quantity.
   - Allows explicit specification of `order_line_id`, `batch_id`, `storage_slot_id`, and `allocated_quantity`.
   - Validates that allocated quantity does not exceed available unreserved slot capacity.

---

## 7. Pick Sheet Generation & Tally Verification

### Pick Sheet Generation
- Triggered by "Print Pick Sheet" on `OutwardDispatchDetailPage`.
- Calling `GET /api/v1/dispatches/{id}/pick-sheet` automatically transitions dispatch from `DRAFT` to `PICKING`.
- Browser print dialog is opened with a printable warehouse pick sheet itemizing Chamber, Floor, Slot Code, Batch Number, Commodity, and Allocated Quantity.

### Confirm Pick Modal (`ConfirmPickModal`)
- Pick crew verifies physical produce containers pulled from storage slots.
- **Short-Pick Handling:** If physical pick is less than allocated (e.g. 480 bags picked vs 500 allocated), entering 480 triggers the backend short-pick release rule:
  $$\text{Released Quantity} = \text{Allocated Quantity} - \text{Picked Quantity}$$
  The 20 bags are immediately released back to available-to-pick stock and returned to unfulfilled order demand.
- Dispatch status transitions from `PICKING` to `PICKED`.

---

## 8. Transport Logistics & Dock Weighbridge Integration

### Strict Scale Separation in `DispatchLogisticsModal`
- Vehicle registration number, driver name, driver phone, and transporter name.
- Dock scale weighbridge inputs:
  - **Gross Weight (Loaded Vehicle in KG)**
  - **Tare Weight (Empty Vehicle in KG)**
  - **Derived Net Weight:**
    $$\text{Net Weight (KG)} = \text{Gross Weight} - \text{Tare Weight}$$
- Real-time client-side calculation using `subtractDecimals` utility.
- Prevents submission if Gross < Tare.
- Weighbridge slip reference number captured for statutory transport audit trails.
- Weighbridge scale figures (KG) remain separate from produce packaging units (BAGS/CRATES).

---

## 9. Manager Dispatch Authorization

### Atomic 4-Step Stock Deduction in `DispatchAuthorizationDialog`
The authorization modal explicitly educates warehouse managers on the 4 atomic steps committed upon confirmation:
1. **Physical Inventory Deduction:** Permanently decrements batch quantity and slot quantity under row locks.
2. **Inventory Movement Ledger:** Appends immutable `OUTWARD` stock movement record with audit attribution.
3. **Gate Pass Generation:** Issues official security `GatePass` in `ISSUED` status.
4. **Order Line Fulfillment:** Updates order line fulfilled quantities; automatically marks order `COMPLETED` if demand is satisfied.

### 409 Conflict Handling
If another transaction depleted slot inventory or state mismatch occurs, the frontend gracefully catches HTTP 409 and surfaces the exact conflict detail in an `ErrorAlert` banner without corrupting UI state.

---

## 10. Perimeter Security Gate Pass & Exit Clearance

### Printable Gate Pass Slip (`GatePassSlip`)
- Designed with `@media print` CSS utility classes:
  - Hides action buttons, navigation bars, and breadcrumbs during printing.
  - Formats black-and-white high-contrast document borders.
  - Itemizes authorized commodities, varieties, grades, loaded container counts, and scale net weight.
  - Displays formal signature blocks for Warehouse Supervisor, Transport Driver, and Security Guard.

### Exit Clearance in `GatePassDetailPage`
- Security guard inspects transport vehicle at perimeter gate.
- Logs security observations or seal numbers in modal.
- Submitting `POST /api/v1/gate-passes/{id}/record-exit` permanently stamps `departed_at` timestamp and transitions status to `DEPARTED`.
- Once departed, vehicle has left facility perimeter; pre-departure returns are permanently disabled.

---

## 11. Pre-Departure Return to Stock

### Return Modal (`ReturnToStockModal`)
Permitted only when dispatch is `DISPATCHED` and gate pass has NOT departed.
- **Mandatory Reason:** Enforces minimum 10-character operational justification.
- **Condition Classification:**
  - `GOOD`: Restores stock directly back to original batch and slot.
  - `QUARANTINE`: Creates a quarantined child sub-batch with lineage tracking.
  - `DAMAGED`: Creates a damaged child sub-batch with lineage tracking.
- Updates dispatch status to `PARTIALLY_RETURNED` or `RETURNED_TO_STOCK`.

---

## 12. Role-Based Access Control (RBAC) Matrix

| Operational Action | OWNER | WAREHOUSE_MANAGER | STAFF | CUSTOMER |
| :--- | :---: | :---: | :---: | :---: |
| **View Orders & Dispatches Directory** | Yes | Yes | Yes | Route Guarded |
| **Create Outward Order** | Yes | Yes | Yes | Route Guarded |
| **Confirm Outward Order** | Yes | Yes | No | Route Guarded |
| **Cancel Outward Order** | Yes | Yes | No | Route Guarded |
| **Create Dispatch Allocation** | Yes | Yes | Yes | Route Guarded |
| **Print Pick Sheet** | Yes | Yes | Yes | Route Guarded |
| **Confirm Pick Tallies** | Yes | Yes | Yes | Route Guarded |
| **Update Logistics & Weighbridge** | Yes | Yes | Yes | Route Guarded |
| **Authorize Dispatch (Stock Deduction)** | **Yes** | **Yes** | **No** | Route Guarded |
| **Cancel Outward Dispatch** | Yes | Yes | No | Route Guarded |
| **Return to Stock** | **Yes** | **Yes** | **No** | Route Guarded |
| **Record Security Gate Exit** | Yes | Yes | **Yes** | Route Guarded |
| **Customer Portal Access (`/portal/*`)** | N/A | N/A | N/A | **Yes** |

---

## 13. TanStack Query Cache Invalidation Strategy

All mutation hooks implement comprehensive cache invalidation:
```typescript
// useCreateOutwardDispatch
queryClient.invalidateQueries({ queryKey: outwardKeys.dispatchLists() });
queryClient.invalidateQueries({ queryKey: outwardKeys.orderDetail(data.order_id) });
queryClient.invalidateQueries({ queryKey: ['inventory'] });

// useAuthorizeDispatch
queryClient.invalidateQueries({ queryKey: outwardKeys.dispatchLists() });
queryClient.invalidateQueries({ queryKey: outwardKeys.dispatchDetail(data.id) });
queryClient.invalidateQueries({ queryKey: outwardKeys.orderDetail(data.order_id) });
queryClient.invalidateQueries({ queryKey: outwardKeys.gatePassLists() });
queryClient.invalidateQueries({ queryKey: ['inventory'] });

// useReturnToStock
queryClient.invalidateQueries({ queryKey: outwardKeys.dispatchLists() });
queryClient.invalidateQueries({ queryKey: outwardKeys.dispatchDetail(data.id) });
queryClient.invalidateQueries({ queryKey: outwardKeys.orderDetail(data.order_id) });
queryClient.invalidateQueries({ queryKey: ['inventory'] });

// useRecordGatePassExit
queryClient.invalidateQueries({ queryKey: outwardKeys.gatePassLists() });
queryClient.invalidateQueries({ queryKey: outwardKeys.gatePassDetail(data.id) });
```

---

## 14. Error Handling & 409 Conflict Management

- **Client-Side Validation:** React Hook Form + Zod schema resolvers validate required fields, numeric constraints, and positive decimals before any network request.
- **Backend Conflict Surfacing:** Axios error interceptor preserves `error.response.data.detail`. Modals and pages extract this message and display structured `ErrorAlert` banners.
- **State Preservation:** Form values remain intact when backend errors occur, allowing operators to fix allocation or quantity discrepancies without retyping.

---

## 15. Verification & Testing Matrix

### 1. Vitest Test Suite (`frontend/src/test/outward.test.tsx`)
11 comprehensive integration tests covering all outward workflows:
```
 ✓ src/test/outward.test.tsx (11 tests) 5457ms
   ✓ renders OutwardOrderListPage with order directory, status badges, and tab navigation
   ✓ renders OutwardOrderFormModal and validates required multi-line produce request
   ✓ renders OutwardOrderDetailPage and supports manager confirmation
   ✓ blocks STAFF from confirming or cancelling outward orders
   ✓ renders CreateDispatchModal and submits automatic FIFO dispatch reservation
   ✓ renders OutwardDispatchDetailPage, prints pick sheet, and confirms pick with short-pick adjustment
   ✓ updates dispatch logistics and scale weighbridge readings in DispatchLogisticsModal
   ✓ renders DispatchAuthorizationDialog with 4-step atomic stock deduction details and executes authorization
   ✓ renders GatePassDetailPage, printable GatePassSlip, and records vehicle gate exit
   ✓ renders ReturnToStockModal and enforces condition tracking and minimum 10-char reason
   ✓ surfaces backend 409 conflict error clearly on insufficient stock or state mismatch
```

### 2. Full Frontend Vitest Suite
```
 Test Files  10 passed (10)
      Tests  76 passed (76)
   Duration  52.05s
```

### 3. TypeScript Compilation Check
```bash
cd frontend; npx tsc -b
# Exit code: 0 (Zero errors)
```

### 4. Production Build Verification
```bash
cd frontend; npm run build
# Exit code: 0
# built in 19.04s
# dist/assets/index-CfqGJEVw.js: 757.95 kB (gzip: 193.57 kB)
# dist/assets/index-D2YE15nB.css: 43.54 kB (gzip: 7.51 kB)
```

### 5. Backend Outward Regression Suite
```bash
backend/.venv/Scripts/python -m pytest backend/tests/test_outward_dispatch.py -q
# Result: 41 passed, 8 skipped in 65.28s (PostgreSQL concurrency tests skipped under SQLite)
# Zero regressions in backend outward dispatch services or endpoints.
```

---

## 16. Deployment & Operational Readiness Checklist

- [x] Outward Order creation and confirmation UI implemented without physical stock deduction.
- [x] Dispatch soft-reservation implemented with FIFO auto-allocation and manual lot selection.
- [x] Pick sheet generation transitions dispatch to PICKING and opens browser print dialog.
- [x] Pick confirmation verifies physical counts and immediately releases short-picks.
- [x] Dock logistics captures vehicle, driver, and scale weights (tare/gross/net in KG).
- [x] Manager dispatch authorization executes atomic 4-step stock deduction and issues GatePass.
- [x] Printable official GatePassSlip with `@media print` formatting and signature blocks.
- [x] Security gate exit recording stamps `departed_at` timestamp and permanently locks returns.
- [x] Pre-departure return to stock enforces condition tracking and minimum 10-character rationale.
- [x] Role-Based Access Control enforced across OWNER, WAREHOUSE_MANAGER, STAFF, and CUSTOMER.
- [x] Zero backend source or migration modifications; working-tree state preserved.
- [x] All 76 frontend tests and 41 backend tests passing cleanly. Production build validated.

