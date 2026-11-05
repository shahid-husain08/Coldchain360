# Acceptance Criteria & Verification Guide — ColdChain360

**Version:** 1.0.0-MVP  
**Status:** Implementation-Ready  
**Document:** `docs/ACCEPTANCE_CRITERIA.md`  

---

## 1. Quality & Verification Standards

All acceptance criteria follow the industry-standard **Gherkin (Given-When-Then)** format to enable automated integration testing using **Pytest** on the backend and **Vitest / React Testing Library / Playwright** on the frontend.

Every scenario must pass before an MVP feature is considered production-ready.

---

## 2. Module-by-Module Acceptance Criteria

### 2.1 Module 1: Multi-Tenancy, Authentication & RBAC

#### Scenario 1.1: Multi-Tenant Data Isolation
- **Given** Tenant A ("North Cold Storage") and Tenant B ("Valley Agro Cold Storage") exist in the system.
- **When** an authenticated user belonging to Tenant A requests `/api/v1/customers` or `/api/v1/inventory/batches`.
- **Then** the response must contain only records where `tenant_id == Tenant_A.id`.
- **And** any attempt by Tenant A to query or mutate a resource ID belonging to Tenant B must return HTTP `404 Not Found` or `403 Forbidden` with zero data leakage.

#### Scenario 1.2: Role-Based Endpoint Protection
- **Given** an authenticated user with role `STAFF`.
- **When** the user attempts to execute a managerial action (e.g., `POST /api/v1/inventory/adjustments` or `DELETE /api/v1/masters/chambers/{id}`).
- **Then** the backend must reject the request with HTTP `403 Forbidden` (`INSUFFICIENT_PERMISSIONS`).
- **And** no database changes or ledger movements are written.

#### Scenario 1.3: Secure JWT Token Authentication
- **Given** a registered user with valid email and password.
- **When** submitting valid credentials to `POST /api/v1/auth/login`.
- **Then** the system returns HTTP `200 OK` containing an `access_token` (short-lived, 15m), a `refresh_token` (HTTP-only secure cookie, 7d), and user profile payload with assigned role and tenant ID.
- **And** subsequent requests with an expired or tampered token return HTTP `401 Unauthorized`.

---

### 2.2 Module 2: Warehouse, Chamber, Floor & Slot Master Management

#### Scenario 2.1: Bulk Master Structure Generator
- **Given** a manager initiates the bulk generator for Chamber "Chamber 1" with parameters:
  - `floor_count`: 4
  - `slots_per_floor`: 10
  - `default_slot_capacity_bags`: 150
  - `chamber_capacity_bags`: 6000
- **When** submitting `POST /api/v1/masters/chambers/generate`.
- **Then** the API executes an atomic transaction creating 1 Chamber, 4 Floors, and 40 Slots.
- **And** each slot is assigned a unique hierarchical code (e.g., `C1-F1-S01` to `C1-F4-S10`), status `AVAILABLE`, and capacity of 150 bags.
- **And** the transaction commits in $< 500\text{ ms}$.

#### Scenario 2.2: Prevention of Deleting Occupied Locations (Referential Guard)
- **Given** Slot `C1-F1-S04` currently holds 80 bags of Batch `BAT-2026-0005`.
- **When** any user attempts `DELETE /api/v1/masters/slots/{slot_id}` or `DELETE /api/v1/masters/chambers/{chamber_id}`.
- **Then** the API rejects the deletion with HTTP `409 Conflict` (`ACTIVE_INVENTORY_PRESENT`).
- **And** the slot, chamber, and inventory remain completely intact in the database.

#### Scenario 2.3: Slot Maintenance State Toggle
- **Given** an available slot `C1-F2-S08` requiring refrigeration fan maintenance.
- **When** a manager updates status to `MAINTENANCE` via `PATCH /api/v1/masters/slots/{id}`.
- **Then** the slot status updates to `MAINTENANCE`.
- **And** the slot is excluded from available booking recommendations and cannot be selected for new putaway until reset to `AVAILABLE`.

---

### 2.3 Module 3: Customer Management

#### Scenario 3.1: Customer Creation & Validation
- **Given** a valid customer payload with `name`, `phone`, `email`, and `address`.
- **When** submitting `POST /api/v1/customers`.
- **Then** a new customer record is created with status `ACTIVE` and assigned a system ID.
- **And** duplicate registration attempts with the same phone or tax ID within the same tenant return HTTP `422 Unprocessable Entity`.

#### Scenario 3.2: Customer Ledger & Active Stock Holding
- **Given** Customer "Rajesh Agro" has 2 active batches stored across 3 slots totaling 500 bags.
- **When** querying `GET /api/v1/customers/{id}/stock-summary`.
- **Then** the response returns aggregated current bags (500), total net weight, list of active batch numbers, and historical booking count.

---

### 2.4 Module 4: Booking & Advance Capacity Reservation

#### Scenario 4.1: Capacity Reservation Without Inventory Creation
- **Given** an active customer and an available slot `C1-F1-S01` with capacity 150 bags.
- **When** submitting a booking request for 100 estimated bags of "Kufri Jyoti" arriving next week.
- **Then** a Booking record is created with status `CONFIRMED`.
- **And** the targeted slot status updates to `RESERVED` (or available capacity decrements by 100).
- **And** zero rows are added to `batches` or `stock_movements`.
- **And** total warehouse physical stock remains unchanged.

#### Scenario 4.2: Booking Conflict & Concurrent Double-Booking Prevention
- **Given** Slot `C1-F3-S10` with capacity 100 bags is currently `AVAILABLE`.
- **When** User A and User B simultaneously submit bookings for Slot `C1-F3-S10` for 100 bags.
- **Then** the backend uses pessimistic row locking (`SELECT FOR UPDATE`).
- **And** exactly one booking succeeds with HTTP `201 Created`.
- **And** the second booking fails with HTTP `409 Conflict` ("Slot already reserved or insufficient capacity").

#### Scenario 4.3: Booking Cancellation Releases Capacity
- **Given** Booking `BK-2026-0045` holds a reservation on Slot `C1-F1-S01`.
- **When** the manager cancels the booking via `POST /api/v1/bookings/{id}/cancel`.
- **Then** the booking status changes to `CANCELLED`.
- **And** the slot status immediately reverts to `AVAILABLE`.
- **And** zero stock ledger movements are created.

---

### 2.5 Module 5: Goods Receiving & Inward (GRN)

#### Scenario 5.1: Weighbridge Gross-Tare-Net Calculation
- **Given** a truck arrives at the weighbridge.
- **When** the operator records:
  - `gross_weight_kg`: 15,400.00
  - `tare_weight_kg`: 4,200.00
- **Then** the system computes `net_weight_kg` as exactly `11,200.00`.
- **And** if `tare_weight_kg >= gross_weight_kg`, the request is rejected with HTTP `422 Unprocessable Entity` ("Tare weight must be strictly less than gross weight").

#### Scenario 5.2: Inward GRN Execution & Atomic Batch Creation
- **Given** truck weighbridge net weight of 11,200 kg and physical dock tally of:
  - `full_size_bags`: 200
  - `mini_size_bags`: 50
  - `variety`: "Pukhraj"
  - `target_slot_id`: Slot `C1-F1-S02` (Capacity 300 bags)
- **When** the manager approves `POST /api/v1/goods-receipts`.
- **Then** an atomic database transaction performs:
  1. Creates `goods_receipts` record with unique GRN number (e.g. `GRN-2026-0012`).
  2. Creates `batches` record with unique Batch number (e.g. `BAT-2026-0012`), `initial_bags = 250`, `current_bags = 250`, `net_weight_kg = 11200.00`.
  3. Creates `batch_locations` allocating 250 bags to Slot `C1-F1-S02`.
  4. Creates an immutable `stock_movements` record of type `INWARD` for +250 bags.
  5. Updates Slot `C1-F1-S02` status to `PARTIALLY_OCCUPIED` (250/300 capacity).
- **And** if linked to a booking, marks the booking as `COMPLETED`.

---

### 2.6 Module 6: Batch Inventory & Slot Putaway

#### Scenario 6.1: Non-Negative Capacity Guarantee
- **Given** Slot `C1-F1-S03` has a maximum capacity of 200 bags and currently holds 180 bags.
- **When** an operator attempts to put away an additional 50 bags into Slot `C1-F1-S03`.
- **Then** the transaction is aborted with HTTP `422 Unprocessable Entity` ("Putaway exceeds slot rated capacity by 30 bags").
- **And** slot occupancy remains at 180 bags.

#### Scenario 6.2: Immutable Stock Ledger Audit
- **Given** an existing batch with 250 bags.
- **When** any balance-altering event occurs (Inward, Transfer, Outward, Adjustment).
- **Then** the batch `current_bags` must equal:
  $$\text{initial\_bags} + \sum (\text{stock\_movements.quantity\_bags})$$
- **And** any discrepancy triggers a system audit alert.

#### Scenario 6.3: Inter-Slot Stock Transfer
- **Given** Batch `BAT-2026-0012` has 100 bags in Slot `C1-F1-S01` and Slot `C1-F2-S05` is `AVAILABLE`.
- **When** submitting a transfer of 40 bags from `C1-F1-S01` to `C1-F2-S05`.
- **Then** `batch_locations` for `C1-F1-S01` decrements to 60 bags.
- **And** `batch_locations` for `C1-F2-S05` increments to 40 bags.
- **And** an immutable `stock_movements` row is inserted with `movement_type = 'TRANSFER'`, `source_slot_id = C1-F1-S01`, `destination_slot_id = C1-F2-S05`, `quantity_bags = 40`.
- **And** both slots update their occupancy statuses accurately.

---

### 2.7 Module 7: Stock Outward & Dispatch

#### Scenario 7.1: Preventing Outward Exceeding Available Batch Balance
- **Given** Batch `BAT-2026-0014` has an active balance of 75 bags.
- **When** a user creates a dispatch order requesting 80 bags from `BAT-2026-0014`.
- **Then** the system rejects the dispatch order with HTTP `422 Unprocessable Entity` ("Requested dispatch quantity exceeds active batch balance of 75 bags").

#### Scenario 7.2: Dispatch Completion & Slot Release
- **Given** Slot `C1-F1-S09` holds exactly 50 bags of Batch `BAT-2026-0020` (and no other batches).
- **When** a dispatch order for all 50 bags is executed and confirmed at the exit gate.
- **Then** Batch `BAT-2026-0020` current bags becomes 0 and status updates to `DEPLETED`.
- **And** `batch_locations` record for that slot is cleared (`allocated_bags = 0`).
- **And** an immutable `stock_movements` record of type `OUTWARD` for -50 bags is logged.
- **And** Slot `C1-F1-S09` status automatically reverts to `AVAILABLE`.
- **And** a printable Exit Gate Pass with vehicle number and delivery details is generated.

---

### 2.8 Module 8: Operational Reports & Visual Dashboard

#### Scenario 8.1: Interactive Visual Chamber Matrix Accuracy
- **Given** Chamber 1 contains 40 slots across 4 floors.
- **When** the user opens the Chamber 1 Dashboard and selects Floor 2.
- **Then** the UI renders all slots on Floor 2 matching their real-time state:
  - Green for `AVAILABLE`
  - Red for `OCCUPIED`
  - Yellow/Amber for `PARTIALLY_OCCUPIED`
  - Blue for `RESERVED`
  - Grey for `MAINTENANCE`
- **And** clicking any slot opens an inspection drawer showing: Slot Code, Capacity, Allocated Bags, Occupancy %, and current Batch Numbers + Customer Names.

#### Scenario 8.2: Server-Side Paginated Reporting & CSV Export
- **Given** a database with 10,000 historical movements.
- **When** the user accesses the Date-Wise Inward/Outward report and applies a date filter.
- **Then** the backend executes an optimized SQL query with `LIMIT` and `OFFSET` / keyset pagination returning in $< 300\text{ ms}$.
- **And** clicking "Export CSV" generates a streamable CSV containing all matching records without browser memory crashes.

