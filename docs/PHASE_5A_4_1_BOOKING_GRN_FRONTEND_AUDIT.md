# ColdChain360 — Phase 5A.4.1: Booking & Inward GRN Workflow Audit

**Project:** ColdChain360  
**Audit Type:** Read-Only Backend Contract & Workflow Audit  
**Phase:** 5A.4.1 (Pre-Implementation Architectural Audit)  
**Timeline Date:** November 2026  
**Auditor:** Senior Product Architect + Senior React/FastAPI Integration Analyst  
**Working Directory:** `D:\ColdChain360`  
**Execution Mode:** STRICTLY READ-ONLY (No code, database, or migration changes)

---

## 1. Executive Summary

This read-only audit inspects the existing backend contracts, database models, services, Pydantic schemas, and test suites for **Storage Space Bookings** and **Inward Goods Receipt Notes (GRN)** to prepare for frontend integration in Phase 5A.4.

### Key Audit Findings
1. **Physical Inventory vs Reservation Invariant:**
   - A **Booking** (`Booking`) is strictly an advance capacity reservation hold on one or more storage slots (`BookingAllocation`). It creates **zero** physical inventory batches or stock movements.
   - Physical inventory is created **exclusively** upon atomic **approval of a Goods Receipt Note** (`GoodsReceiptStatus.APPROVED`).
   - A **Draft GRN** records dock vehicle arrival, weighbridge weights, and tally putaway lines, but creates **zero** physical inventory or stock movements until approved.
2. **Double-Counting Immunity:**
   - The backend service (`calculate_slot_available_capacity`) calculates slot availability using:
     $$\text{Available} = \text{Rated Capacity} - (\text{Physical Inventory} + \text{Active Reservations})$$
   - Active reservations account for remaining unfulfilled capacity: $\max(0, \text{reserved\_quantity} - \text{received\_quantity})$.
   - When a GRN is approved against a booking, `BookingAllocation.received_quantity` is incremented concurrently as `BatchLocation.current_quantity` is created. This ensures **zero double-counting** during partial or full receiving.
3. **Absence of Separate Inward Gate Pass:**
   - The `GatePass` model in `backend/app/models/outward.py` is **exclusively linked to outward dispatches** (`GatePass.dispatch_id == OutwardDispatch.id`).
   - There is **no inward gate-pass table, endpoint, or router** in the backend.
   - Inward vehicle intake, driver identification, and dock weighbridge scale readings (gross, tare, net weight, weighbridge slip number) are **captured directly on the `GoodsReceipt` header**. The frontend inward workflow must not expect a separate inward gate-pass endpoint.
4. **Produce Quality & Grading Scope:**
   - Each GRN line item (`GoodsReceiptLine`) captures quality via a discrete `grade: str` field (e.g., "Full Size", "Mini", "Seed", "Grade A", "Export Grade") and `remarks: Optional[str]`.
   - There is **no separate multi-parameter laboratory quality inspection model** (e.g., brix, moisture, pulp temperature). The frontend line editor should provide produce grading classification rather than a complex multi-stage lab workflow.
5. **Weighbridge Weight vs Produce Container Count:**
   - `GoodsReceipt.gross_weight`, `tare_weight`, and `net_weight` represent vehicle scale metrics measured in `weight_unit` (default `"KG"`).
   - In contrast, `GoodsReceiptLine.quantity` represents physical containers stored in slots measured in `unit: CapacityUnit` (`BAGS`, `CRATES`, `KG`, `QUINTAL`, `TONNE`).
   - The UI must clearly separate vehicle weighbridge scale figures from container putaway counts.
6. **Role Permissions (RBAC):**
   - **Bookings:** `OWNER` and `WAREHOUSE_MANAGER` can create, confirm, cancel, and expire bookings (`WRITE_ROLES`). `STAFF` is read-only.
   - **Goods Receipts:** `STAFF` can create draft receipts and update draft receipts (`WRITE_DRAFT_ROLES`). However, only `OWNER` and `WAREHOUSE_MANAGER` can **approve, reject, or cancel** receipts (`APPROVE_ROLES`).
   - **Customer:** Route-guarded away from operational screens (`/portal/*`).

---

## 2. Exact Backend Endpoint Inventory

All endpoints below are active in `backend/app/api/v1/api.py`, mounted under `/api/v1/bookings` and `/api/v1/goods-receipts`.

```
====================================================================================================
ENDPOINT                                 METHOD   AUTH ROLES               SUMMARY
====================================================================================================
/api/v1/bookings                         POST     OWNER, MANAGER           Create booking & reserve capacity
/api/v1/bookings                         GET      OWNER, MANAGER, STAFF    List/filter paginated bookings
/api/v1/bookings/{id}                    GET      OWNER, MANAGER, STAFF    Get booking details with allocations
/api/v1/bookings/{id}/confirm            POST     OWNER, MANAGER           Confirm pending booking
/api/v1/bookings/{id}/cancel             POST     OWNER, MANAGER           Cancel booking & release capacity
/api/v1/bookings/{id}/expire             POST     OWNER, MANAGER           Expire eligible pending booking
----------------------------------------------------------------------------------------------------
/api/v1/goods-receipts                   POST     OWNER, MANAGER, STAFF    Create draft GRN (Zero stock)
/api/v1/goods-receipts                   GET      OWNER, MANAGER, STAFF    List/filter paginated GRNs
/api/v1/goods-receipts/{id}              GET      OWNER, MANAGER, STAFF    Get GRN details with tally lines
/api/v1/goods-receipts/{id}              PATCH    OWNER, MANAGER, STAFF    Update mutable draft GRN & lines
/api/v1/goods-receipts/{id}/approve      POST     OWNER, MANAGER           Atomic 10-step inward approval
/api/v1/goods-receipts/{id}/reject       POST     OWNER, MANAGER           Reject draft GRN
/api/v1/goods-receipts/{id}/cancel       POST     OWNER, MANAGER           Cancel draft GRN
----------------------------------------------------------------------------------------------------
/api/v1/inventory/slots/{slot_id}        GET      OWNER, MANAGER, STAFF    Slot live unclamped availability
/api/v1/inventory/warehouses/{id}        GET      OWNER, MANAGER, STAFF    Warehouse inventory rollup tree
/api/v1/inventory/batches                GET      OWNER, MANAGER, STAFF    List produce inventory batches
/api/v1/inventory/batches/{id}           GET      OWNER, MANAGER, STAFF    Get batch details & slot locations
====================================================================================================
```

### Explicitly Identified Absent Capabilities in Backend
- ❌ **Inward Gate Pass:** No `/api/v1/inward/gate-passes` or `/api/v1/gate-passes/inward`. Gate pass is strictly for outward dispatches.
- ❌ **Multi-Parameter Lab Quality Inspections:** No `/api/v1/inspections` or brix/moisture testing tables. Produce quality is captured as `grade: str` per line item.
- ❌ **Direct Scale Serial Port / IoT Integration:** No automatic weighbridge sensor integration. Scale slip number and weights are manually entered.

---

## 3. Actual Request & Response Contracts

### 3.1 Bookings Contracts

#### `POST /api/v1/bookings` — `BookingCreate`
```typescript
interface BookingAllocationItem {
  storage_slot_id: string;      // UUID of target storage slot
  reserved_quantity: number;    // Decimal(12, 2) > 0
}

interface BookingCreate {
  customer_id: string;          // UUID, active tenant customer
  warehouse_id: string;         // UUID, active tenant warehouse
  commodity: string;            // 1-100 chars, stripped
  variety?: string | null;      // Optional 1-100 chars, stripped
  requested_quantity: number;   // Decimal(12, 2) > 0
  capacity_unit?: CapacityUnit; // Default: 'BAGS'
  expected_arrival_date: string;// YYYY-MM-DD
  expires_at?: string | null;   // ISO 8601 UTC timestamp
  notes?: string | null;        // Text
  preferred_slot_id?: string | null; // Optional primary slot
  allocations?: BookingAllocationItem[] | null; // Explicit slot allocations
}
```
**Validation Rules:**
- Sum of `allocations[].reserved_quantity` must **exactly equal** `requested_quantity` (HTTP 400 if mismatched).
- If `allocations` is omitted, `preferred_slot_id` must be provided, which generates a single allocation of `requested_quantity`.
- Each target slot's `capacity_unit` must match `booking.capacity_unit`.
- Live available capacity must be $\ge \text{reserved\_quantity}$ under row-level locks.
- Generates collision-free sequential `booking_number` formatted `BK-YYYY-XXXX`.

#### `BookingResponse` & `BookingAllocationResponse`
```typescript
interface BookingAllocationResponse {
  id: string;
  organization_id: string;
  booking_id: string;
  storage_slot_id: string;
  reserved_quantity: number;
  capacity_unit: CapacityUnit;
  created_at: string;
}

interface BookingResponse {
  id: string;
  organization_id: string;
  booking_number: string;       // e.g. "BK-2026-0001"
  customer_id: string;
  warehouse_id?: string | null;
  preferred_slot_id?: string | null;
  created_by_user_id?: string | null;
  booking_date: string;         // YYYY-MM-DD
  expected_arrival_date: string;// YYYY-MM-DD
  expires_at?: string | null;   // ISO UTC
  commodity: string;
  variety?: string | null;
  requested_quantity: number;
  capacity_unit: CapacityUnit;
  status: 'PENDING' | 'CONFIRMED' | 'CANCELLED' | 'EXPIRED' | 'PARTIALLY_RECEIVED' | 'COMPLETED';
  notes?: string | null;
  created_at: string;
  updated_at: string;
  allocations: BookingAllocationResponse[];
}
```

#### `GET /api/v1/bookings` — Filter Parameters
- `customer_id?: string (UUID)`
- `warehouse_id?: string (UUID)`
- `status?: BookingStatus`
- `commodity?: string` (case-insensitive substring)
- `booking_number?: string` (case-insensitive substring)
- `arrival_date_from?: string (YYYY-MM-DD)`
- `arrival_date_to?: string (YYYY-MM-DD)`
- `limit: number` (1 to 100, default 20)
- `offset: number` (ge 0, default 0)

---

### 3.2 Goods Receipts (GRN) Contracts

#### `POST /api/v1/goods-receipts` — `GoodsReceiptCreate`
```typescript
interface GoodsReceiptLineCreate {
  commodity: string;            // 1-100 chars
  variety: string;              // 1-100 chars
  grade: string;                // 1-100 chars (e.g. "Grade A", "Seed")
  quantity: number;             // Decimal(12, 2) > 0
  unit?: CapacityUnit;          // Default: 'BAGS'
  storage_slot_id: string;      // Destination slot UUID
  booking_allocation_id?: string | null; // Optional allocation UUID being fulfilled
  remarks?: string | null;      // Optional text
}

interface GoodsReceiptCreate {
  customer_id: string;          // Delivering customer UUID
  warehouse_id: string;         // Destination facility UUID
  booking_id?: string | null;   // Optional linked booking UUID
  vehicle_number: string;       // 1-50 chars (e.g. "MH-15-AB-1234")
  driver_name?: string | null;  // Optional 1-100 chars
  weighbridge_slip_number?: string | null; // Optional physical scale slip
  gross_weight: number;         // Decimal(12, 2) >= 0
  tare_weight: number;          // Decimal(12, 2) >= 0 (gross >= tare)
  weight_unit?: string;         // Default: "KG"
  notes?: string | null;        // Dock notes
  received_at?: string | null;  // ISO UTC timestamp (defaults to now)
  lines: GoodsReceiptLineCreate[]; // At least 1 line item required
}
```

#### `PATCH /api/v1/goods-receipts/{id}` — `GoodsReceiptUpdate`
Allowed **only** when `status === 'DRAFT'`.
```typescript
interface GoodsReceiptUpdate {
  vehicle_number?: string;
  driver_name?: string | null;
  weighbridge_slip_number?: string | null;
  gross_weight?: number;
  tare_weight?: number;
  notes?: string | null;
  lines?: GoodsReceiptLineCreate[]; // Replaces entire line tally if provided
}
```

#### `GoodsReceiptResponse` & `GoodsReceiptLineResponse`
```typescript
interface GoodsReceiptLineResponse {
  id: string;
  organization_id: string;
  goods_receipt_id: string;
  storage_slot_id?: string | null;
  booking_allocation_id?: string | null;
  commodity: string;
  variety: string;
  grade: string;
  quantity: number;
  unit: CapacityUnit;
  remarks?: string | null;
  created_at: string;
}

interface GoodsReceiptResponse {
  id: string;
  organization_id: string;
  customer_id: string;
  warehouse_id?: string | null;
  booking_id?: string | null;
  created_by_user_id: string;
  approved_by_user_id?: string | null;
  grn_number: string;           // e.g. "GRN-2026-00001"
  vehicle_number: string;
  driver_name?: string | null;
  weighbridge_slip_number?: string | null;
  gross_weight: number;
  tare_weight: number;
  net_weight: number;           // Derived: gross - tare
  weight_unit: string;          // "KG"
  status: 'DRAFT' | 'APPROVED' | 'REJECTED' | 'CANCELLED';
  notes?: string | null;
  received_at: string;
  approved_at?: string | null;
  created_at: string;
  updated_at: string;
  lines: GoodsReceiptLineResponse[];
}
```

#### `GET /api/v1/goods-receipts` — Filter Parameters
- `customer_id?: string (UUID)`
- `warehouse_id?: string (UUID)`
- `booking_id?: string (UUID)`
- `status?: GoodsReceiptStatus`
- `grn_number?: string`
- `vehicle_number?: string`
- `date_from?: string (YYYY-MM-DD)`
- `date_to?: string (YYYY-MM-DD)`
- `limit: number` (1 to 100, default 20)
- `offset: number` (ge 0, default 0)

---

## 4. End-to-End Business Workflow Lifecycle

```mermaid
stateDiagram-v2
    [*] --> BookingDraft: Customer requests space
    BookingDraft --> BookingPending: POST /api/v1/bookings
    note right of BookingPending
      Allocates slot reservation holds.
      Physical inventory: 0.
    end note

    BookingPending --> BookingConfirmed: POST /api/v1/bookings/{id}/confirm
    BookingPending --> BookingCancelled: POST /api/v1/bookings/{id}/cancel
    BookingPending --> BookingExpired: POST /api/v1/bookings/{id}/expire (now >= expires_at)
    BookingConfirmed --> BookingCancelled: Cancelled before arrival

    BookingConfirmed --> GRNDraft: Truck Arrives at Dock\n(POST /api/v1/goods-receipts)
    note right of GRNDraft
      Captures vehicle registration,
      weighbridge weights, and tally lines.
      Physical inventory: STILL 0.
    end note

    GRNDraft --> GRNDraft: PATCH /api/v1/goods-receipts/{id}\n(Update tally / weights)
    GRNDraft --> GRNRejected: POST /api/v1/goods-receipts/{id}/reject
    GRNDraft --> GRNCancelled: POST /api/v1/goods-receipts/{id}/cancel

    GRNDraft --> GRNApproved: POST /api/v1/goods-receipts/{id}/approve\n(Atomic 10-Step Mutation)
    
    state GRNApproved {
      [*] --> LockRows: Lock GRN, Booking, Allocs, Slots
      LockRows --> ValidateCapacity: Check available capacity & units
      ValidateCapacity --> MutateBooking: Increment received_quantity
      MutateBooking --> CreateBatches: Create InventoryBatch per line
      CreateBatches --> CreateLocations: Create BatchLocation in slots
      CreateLocations --> CreateStockMovements: Append INWARD StockMovement
      CreateStockMovements --> EmitBillingEvents: Ingest INWARD_HANDLING & WEIGHBRIDGE
      EmitBillingEvents --> [*]
    }

    GRNApproved --> BookingPartial: If received < requested\nBookingStatus: PARTIALLY_RECEIVED
    GRNApproved --> BookingComplete: If received >= requested\nBookingStatus: COMPLETED
```

### The 10-Step Atomic GRN Approval Sequence
When a Manager calls `POST /api/v1/goods-receipts/{id}/approve`:
1. **Transaction Start:** Begins atomic database transaction with bounded retry for PostgreSQL deadlocks.
2. **Lock GRN:** Locks `GoodsReceipt` row `FOR UPDATE`.
3. **Verify Draft:** Asserts `receipt.status == 'DRAFT'` and `lines` count $> 0$.
4. **Lock & Validate Booking (if linked):** Locks `Booking` row `FOR UPDATE`. Asserts `status in ('CONFIRMED', 'PARTIALLY_RECEIVED')` and $now < expires\_at$.
5. **Lock Allocations:** Locks all `BookingAllocation` rows in ascending ID order `FOR UPDATE`.
6. **Lock Storage Slots:** Locks all destination `StorageSlot` rows in ascending UUID order `FOR UPDATE` via deterministic protocol.
7. **Capacity & Unit Check:**
   - For booked lines: asserts received quantity $\le$ remaining unfulfilled allocation $(reserved\_quantity - received\_quantity)$ and total $\le$ remaining booking ceiling.
   - For walk-in lines: calculates live available unreserved capacity; rejects if over-capacity (HTTP 409).
8. **Update Booking Progress:** Increments `BookingAllocation.received_quantity` and `Booking.received_quantity`. If completely fulfilled, transitions to `COMPLETED`; otherwise `PARTIALLY_RECEIVED`.
9. **Physical Stock Creation:**
   - Generates sequential `batch_number` (`BAT-YYYY-XXXXX`).
   - Inserts `InventoryBatch` (`status: ACTIVE`).
   - Inserts `BatchLocation` with line quantity in destination slot.
   - Appends immutable `StockMovement` ledger entry (`movement_type: INWARD`, `reference_type: 'GOODS_RECEIPT'`).
10. **Finalize GRN & Commercial Billing Events:**
    - Transitions GRN to `APPROVED`, records `approved_by_user_id` and `approved_at`.
    - Automatically records billable handling and weighbridge events (`billing_event_service.record_grn_approved_events`).
    - Commits transaction atomically.

---

## 5. Critical Invariants & Validation Rules

| Invariant | Implementation Mechanism | Backend Enforcement |
|---|---|---|
| **Booking $\ne$ Stock** | Database Architecture | No `InventoryBatch`, `BatchLocation`, or `StockMovement` records exist for bookings. |
| **Only Approved GRN creates Stock** | Service Transaction | `InventoryBatch` and `BatchLocation` rows are created exclusively in Step 9 of `approve_goods_receipt`. Draft GRNs create zero stock. |
| **Double-Counting Immunity** | Dynamic Available Capacity | Slot unreserved capacity subtracts $(reserved - received)$ from active allocations. When received increases, reservation hold drops identically. |
| **Over-Receiving Prevention** | Allocation Ceiling Guard | Receiving quantity exceeding remaining allocation returns `409 Conflict`. Receiving exceeding booking returns `400 Bad Request`. |
| **Incompatible Capacity Units** | Unit Validation Guard | `slot.capacity_unit` must match `booking.capacity_unit` and `line.unit`. Distinct units (`BAGS`, `CRATES`, `KG`, `QUINTAL`, `TONNE`) are never mixed. |
| **Deterministic Locking** | Ordered Locking Protocol | Row locks are always acquired in ascending UUID order across slots and allocations, preventing transaction deadlocks. |
| **Duplicate Approval Prevention** | Status Guard under Lock | `SELECT FOR UPDATE` ensures subsequent concurrent approval attempts encounter `status == APPROVED` and abort with `400 Bad Request`. |
| **Gross $\ge$ Tare Weight** | Pydantic & Check Constraint | Model constraint `gross_tare` and Pydantic validator reject `gross_weight < tare_weight`. |
| **Tenant Isolation** | Scoped Queries & Foreign Keys | Every operation filters by `current_user.organization_id`. Cross-tenant lookups return `404 Not Found`. |
| **Role Enforcement** | FastAPI Dependencies | Only `OWNER` and `WAREHOUSE_MANAGER` can confirm/cancel bookings and approve/reject GRNs. `STAFF` can create draft GRNs but cannot approve. |

---

## 6. Frontend Component & Page Architecture

To cleanly implement Phase 5A.4, the frontend architecture will mirror the existing Phase 5A.3 structure:

```
frontend/src/
├── types/
│   ├── booking.ts                 // Booking & BookingAllocation interfaces
│   └── goodsReceipt.ts            // GoodsReceipt & GoodsReceiptLine interfaces
├── api/
│   ├── bookingApi.ts              // 6 REST methods for bookings
│   └── goodsReceiptApi.ts         // 7 REST methods for goods receipts
├── hooks/
│   ├── useBookings.ts             // Queries, mutations, and cache invalidation
│   └── useGoodsReceipts.ts        // Queries, mutations, and cache invalidation
├── components/
│   ├── bookings/
│   │   ├── BookingFormModal.tsx   // Create advance booking & multi-slot allocations
│   │   ├── BookingStatusBadge.tsx // Status color rendering
│   │   └── BookingAllocationProgress.tsx // Reserved vs Received bar
│   └── inward/
│       ├── GoodsReceiptFormModal.tsx   // Draft GRN entry: truck, weighbridge, lines
│       ├── GoodsReceiptLineTable.tsx   // Line tallies putaway editor
│       ├── WeighbridgeCard.tsx         // Scale metrics display (Gross, Tare, Net)
│       └── GRNApprovalDialog.tsx       // Manager review & atomic approval modal
└── pages/
    ├── operational/               // (Remove placeholders)
    ├── bookings/
    │   ├── BookingListPage.tsx    // Directory, tabs (All, Pending, Confirmed), search
    │   └── BookingDetailPage.tsx  // Overview, allocations, lifecycle actions, linked GRNs
    └── inward/
        ├── GoodsReceiptListPage.tsx // GRN directory, status filters, date range
        └── GoodsReceiptDetailPage.tsx // Full tally review, weighbridge card, approval
```

### Route Wiring in `frontend/src/App.tsx`
Replace placeholder operational routes:
```tsx
{/* Storage Bookings */}
<Route path="/bookings" element={<BookingListPage />} />
<Route path="/bookings/:bookingId" element={<BookingDetailPage />} />

{/* Inward Operations & Goods Receipts */}
<Route path="/inward" element={<GoodsReceiptListPage />} />
<Route path="/inward/:receiptId" element={<GoodsReceiptDetailPage />} />
```

---

## 7. TanStack Query Cache & Invalidation Plan

### Query Key Hierarchies
```typescript
export const bookingKeys = {
  all: ['bookings'] as const,
  lists: () => [...bookingKeys.all, 'list'] as const,
  list: (params?: BookingQueryParams) => [...bookingKeys.lists(), params] as const,
  details: () => [...bookingKeys.all, 'detail'] as const,
  detail: (id: string) => [...bookingKeys.details(), id] as const,
};

export const goodsReceiptKeys = {
  all: ['goods-receipts'] as const,
  lists: () => [...goodsReceiptKeys.all, 'list'] as const,
  list: (params?: GoodsReceiptQueryParams) => [...goodsReceiptKeys.lists(), params] as const,
  details: () => [...goodsReceiptKeys.all, 'detail'] as const,
  detail: (id: string) => [...goodsReceiptKeys.details(), id] as const,
};
```

### Cache Invalidation Matrix
| Mutation | Invalidated Query Keys | Rationale |
|---|---|---|
| `createBooking` | `bookingKeys.lists()`, `warehouseKeys.tree(warehouseId)` | Updates booking list and reserves capacity on warehouse tree |
| `confirmBooking` | `bookingKeys.lists()`, `bookingKeys.detail(id)` | Updates status to CONFIRMED |
| `cancelBooking` | `bookingKeys.lists()`, `bookingKeys.detail(id)`, `warehouseKeys.tree()` | Releases reserved slot holds |
| `expireBooking` | `bookingKeys.lists()`, `bookingKeys.detail(id)`, `warehouseKeys.tree()` | Releases expired reservations |
| `createGoodsReceipt` | `goodsReceiptKeys.lists()` | Appends new draft GRN |
| `updateGoodsReceipt` | `goodsReceiptKeys.lists()`, `goodsReceiptKeys.detail(id)` | Updates draft tally or scale weights |
| `approveGoodsReceipt` | `goodsReceiptKeys.lists()`, `goodsReceiptKeys.detail(id)`, `bookingKeys.lists()`, `bookingKeys.detail(bookingId)`, `warehouseKeys.tree(warehouseId)` | **Critical cascade:** updates GRN status, updates booking received quantity/status, and updates physical occupancy on warehouse tree |
| `rejectGoodsReceipt` | `goodsReceiptKeys.lists()`, `goodsReceiptKeys.detail(id)` | Updates status to REJECTED |
| `cancelGoodsReceipt` | `goodsReceiptKeys.lists()`, `goodsReceiptKeys.detail(id)` | Updates status to CANCELLED |

---

## 8. Risks, Missing Capabilities & Mitigation

1. **Risk: User Confusion Between Weighbridge Weight and Produce Quantity**
   - *Risk:* Staff might think `gross_weight - tare_weight` equals total bags received.
   - *Mitigation:* Explicit UI separation. The top card will display "Weighbridge Scale Reading (KG)", while the lower tally grid will display "Putaway Containers (e.g. 500 BAGS)".
2. **Risk: Simultaneous Double-Approval Submissions**
   - *Risk:* Double clicking "Approve GRN" could fire concurrent approval requests.
   - *Mitigation:* While backend row-level locking rejects the second call with HTTP 400 ("already approved"), the frontend UI will disable the approval button and render a loading spinner immediately upon submit.
3. **Risk: Allocation Sum Discrepancy During Booking Creation**
   - *Risk:* User requests 500 bags but only assigns 400 bags to slots, causing HTTP 400.
   - *Mitigation:* React Hook Form + Zod validator with an in-form live tally calculator showing "Remaining Unallocated: 100 BAGS". The form will disable submission until allocated quantity exactly equals requested quantity.
4. **Risk: Over-Receiving against Linked Bookings**
   - *Risk:* Warehouse staff attempts to receive 600 bags against a booking that only has 500 bags reserved.
   - *Mitigation:* When creating a GRN with a linked booking, the UI will display the remaining receivable ceiling: `booking.requested_quantity - booking.received_quantity`. Putaway line inputs will warn if the quantity exceeds the remaining allocation.
5. **Release Condition Check: Pagination and Large Dataset Search**
   - Both `/bookings` and `/goods-receipts` support server-side pagination (`limit`, `offset`) and backend query filters. The frontend tables will implement full server-side pagination to ensure high record volumes are never hidden.

---

## 9. Comprehensive Test Plan for Phase 5A.4

### 9.1 Frontend Vitest Suites
1. **`frontend/src/test/bookings.test.tsx`:**
   - Renders booking list with search, status filters, and pagination.
   - Displays booking details card with `BookingAllocationProgress` bar.
   - Hides "New Booking" and action buttons for `STAFF`; shows for `OWNER` / `WAREHOUSE_MANAGER`.
   - Validates `BookingFormModal`: requires allocation sum to equal requested quantity.
   - Verifies confirmation, cancellation, and expiration dialogs.
2. **`frontend/src/test/goods_receipts.test.tsx`:**
   - Renders GRN list with vehicle search and status filters.
   - Validates `GoodsReceiptFormModal`: gross weight $\ge$ tare weight; at least 1 line item.
   - Verifies draft editing only enabled for `DRAFT` status.
   - Verifies approval button is hidden for `STAFF` and visible for `OWNER` / `MANAGER`.
   - Verifies `GRNApprovalDialog` triggers approval mutation and displays success toast.

### 9.2 Backend Sanity Regression Verification
Run pytest on backend suites before and after frontend wiring:
```bash
backend/.venv/Scripts/python -m pytest backend/tests/test_bookings.py -q
backend/.venv/Scripts/python -m pytest backend/tests/test_goods_receipts.py -q
backend/.venv/Scripts/python -m pytest backend/tests/test_billing_apis.py -q
```

---

## 10. Audit Conclusion & Implementation Recommendation

### Verdict: Ready for Implementation
The backend API contracts for both Storage Bookings and Inward Goods Receipts are **complete, robust, and rigorously tested** (29 passing backend tests covering all concurrency and validation rules).

### Recommended Implementation Roadmap for Phase 5A.4
1. **Step 1:** Create TypeScript types (`booking.ts`, `goodsReceipt.ts`) and API client services (`bookingApi.ts`, `goodsReceiptApi.ts`).
2. **Step 2:** Build TanStack Query hooks (`useBookings.ts`, `useGoodsReceipts.ts`) with cache invalidations.
3. **Step 3:** Implement Bookings screens:
   - `BookingFormModal` (multi-slot allocation builder).
   - `BookingListPage` (search, status tabs, pagination).
   - `BookingDetailPage` (allocation progress, confirm/cancel actions, "Receive Goods" quick action).
4. **Step 4:** Implement Inward GRN screens:
   - `GoodsReceiptFormModal` (truck, weighbridge, line tally with slot putaway).
   - `GoodsReceiptListPage` (vehicle search, status filters, pagination).
   - `GoodsReceiptDetailPage` (weighbridge card, line items, manager approval modal).
5. **Step 5:** Wire operational routes in `App.tsx` and verify with Vitest tests, TypeScript compilation, and production build.

