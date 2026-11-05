# ColdChain360 — Phase 2E Architecture & Schema Audit: Inventory & Stock Movement Ledger APIs

**Document:** `docs/PHASE_2E_AUDIT.md`  
**Author:** Senior Backend Architect  
**Version:** 2.0.0 (Post-Review Final Blueprint)  
**Date:** March 2026 (System Reference: 2026-11-05)  
**Status:** Approved in Principle — Pending Final Audit Review

---

## 1. Executive Summary & Verification of Phase 2D Review Items

Before detailing the Phase 2E architecture, we explicitly document the verification of the three implementation items raised in the Phase 2D review:

### Verification Check 1: Remaining Reservation Formula
- **Requirement:** Capacity calculations must account for partial receiving using $\text{reserved\_quantity} - \text{received\_quantity}$, not original reserved quantity.
- **Evidence:**
  1. In `app/services/booking_service.py` (lines 91–97):
     ```python
     remaining_alloc_expr = case(
         (
             BookingAllocation.reserved_quantity > BookingAllocation.received_quantity,
             BookingAllocation.reserved_quantity - BookingAllocation.received_quantity
         ),
         else_=Decimal("0.00")
     )
     ```
     This expression evaluates $\max(0, \text{reserved\_quantity} - \text{received\_quantity})$ across both SQLite and PostgreSQL.
  2. In `app/services/goods_receipt_service.py` (lines 681–683):
     ```python
     for alloc_id, total_line_qty in allocation_line_sums.items():
         alloc = locked_allocations[alloc_id]
         remaining_alloc_qty = alloc.reserved_quantity - alloc.received_quantity
     ```
  3. In `tests/test_goods_receipts.py`:
     - `test_approve_booked_grn_partial_receiving`: Fully verifies that receiving 80 out of 200 bags leaves exactly 120 bags reserved, keeping total committed capacity unchanged at 200 bags.

### Verification Check 2: Exact Booking Allocation Binding
- **Requirement:** A GRN line cannot reference an allocation belonging to another booking in the same organization.
- **Evidence:**
  1. In `app/services/goods_receipt_service.py` at draft creation (lines 199–208):
     ```python
     alloc_query = select(BookingAllocation).where(
         BookingAllocation.id == line.booking_allocation_id,
         BookingAllocation.organization_id == org_id
     )
     alloc = (await db.execute(alloc_query)).scalar_one_or_none()
     if not alloc or alloc.booking_id != payload.booking_id:
         raise HTTPException(status_code=400, detail="booking_allocation_id does not belong to the linked booking.")
     ```
  2. At GRN approval under lock (lines 654–658):
     ```python
     if alloc.booking_id != booking.id:
         raise HTTPException(status_code=400, detail="Booking allocation belongs to another booking.")
     ```
  3. In `tests/test_goods_receipts.py`:
     - `test_reject_booked_receipt_wrong_allocation`: Explicitly tests and rejects referencing an allocation from a different booking.

### Verification Check 3: Database-Enforced Unique Constraint on Batch Numbers
- **Requirement:** PostgreSQL actually enforces a unique constraint on `(organization_id, batch_number)`.
- **Evidence:** Verified directly on live PostgreSQL container `coldchain360_db`:
  ```sql
  SELECT conname, pg_get_constraintdef(oid) 
  FROM pg_constraint 
  WHERE conrelid = 'inventory_batches'::regclass AND contype = 'u';
  ```
  **Output from container:**
  - `uq_batches_org_batch_number`: `UNIQUE (organization_id, batch_number)`
  - `uq_inventory_batches_org_id`: `UNIQUE (organization_id, id)`
  In addition, `generate_batch_number()` performs sequential lookups (`BAT-YYYY-XXXXX`), protected against collisions by this database-level constraint.

---

## 2. Existing Inventory Architecture Audit

```mermaid
erDiagram
    ORGANIZATIONS ||--o{ INVENTORY_BATCHES : owns
    ORGANIZATIONS ||--o{ BATCH_LOCATIONS : tracks
    ORGANIZATIONS ||--o{ STOCK_MOVEMENTS : logs
    CUSTOMERS ||--o{ INVENTORY_BATCHES : deposits
    GOODS_RECEIPTS ||--o{ INVENTORY_BATCHES : receives
    INVENTORY_BATCHES ||--o{ BATCH_LOCATIONS : distributed_to
    STORAGE_SLOTS ||--o{ BATCH_LOCATIONS : stores
    INVENTORY_BATCHES ||--o{ STOCK_MOVEMENTS : movements
    STORAGE_SLOTS ||--o{ STOCK_MOVEMENTS : src_dst

    INVENTORY_BATCHES {
        uuid id PK
        uuid organization_id FK
        uuid customer_id FK
        uuid goods_receipt_id FK
        string batch_number UK
        string commodity
        string variety
        string grade
        numeric original_quantity
        numeric current_quantity
        string unit
        date received_date
        string status
    }

    BATCH_LOCATIONS {
        uuid id PK
        uuid organization_id FK
        uuid batch_id FK
        uuid storage_slot_id FK
        numeric current_quantity
        string unit
    }

    STOCK_MOVEMENTS {
        uuid id PK
        uuid organization_id FK
        uuid batch_id FK
        string movement_type
        numeric quantity
        string unit
        uuid source_slot_id FK
        uuid destination_slot_id FK
        string reference_type
        uuid reference_id
        uuid performed_by_user_id FK
        text remarks
        timestamptz created_at
    }
```

### Table Assessment
1. **`inventory_batches`**:
   - Master entity for an inward produce lot.
   - Status column is `VARCHAR(50)`, supporting values defined in `app.models.enums.BatchStatus`.
   - Check constraints: `current_quantity >= 0`, `original_quantity > 0`.
   - Tenant isolation: composite FKs `fk_inventory_batches_org_customer` and `fk_inventory_batches_org_receipt`.
2. **`batch_locations`**:
   - Physical distribution entity connecting `InventoryBatch` to `StorageSlot`.
   - Unique constraint `uq_batch_locations_batch_slot` on `(batch_id, storage_slot_id)` enforces a single balance row per batch per slot.
   - Check constraint: `current_quantity >= 0`.
   - Supports M:N splitting: a single batch may be stored across multiple slots; a single slot may store multiple batches.
3. **`stock_movements`**:
   - Append-only physical quantity ledger.
   - Movement types supported: `INWARD`, `OUTWARD`, `TRANSFER`, `ADJUSTMENT`.
   - Check constraint `transfer_slots`: requires both `source_slot_id` and `destination_slot_id` when `movement_type == 'TRANSFER'`.
   - Check constraint: `quantity > 0`.

---

## 3. Authoritative Inventory Balance Strategy (Correction 1)

### 3.1 Dual-Field Relationship Definition
The existing architecture contains two balance fields:
1. `BatchLocation.current_quantity`: The fine-grained physical balance in a specific storage slot.
2. `InventoryBatch.current_quantity`: The master produce lot aggregate balance.

### 3.2 Fundamental Invariant
$$\text{InventoryBatch.current\_quantity} \equiv \sum_{\substack{l \in \text{BatchLocations} \\ l.\text{batch\_id} = B}} l.\text{current\_quantity}$$

### 3.3 Authoritative Strategy
- **Source of Truth for Physical Distribution:** `BatchLocation.current_quantity` is the atomic unit of location-level inventory.
- **Maintained Master Aggregate:** `InventoryBatch.current_quantity` is a maintained aggregate field on the batch entity, optimized for high-performance batch-level querying without requiring an expensive table-wide aggregation across all slots on every read.
- **Strict Transactional Synchronization:**
  In **every** database transaction that mutates inventory:
  1. **Inward Receipt (GRN Approval):** Creates `InventoryBatch(current_quantity = Q)`, creates `BatchLocation(current_quantity = Q)`, inserts `StockMovement(INWARD, quantity = Q)`. Invariant preserved: $Q = Q$.
  2. **Inter-Slot Transfer:** Decrements `source_loc.current_quantity -= Q`, increments `dest_loc.current_quantity += Q`. Net $\Delta \text{BatchLocation} = -Q + Q = 0$. `InventoryBatch.current_quantity` remains **unchanged**. Invariant preserved.
  3. **Stock Adjustment ($\Delta_{\text{adj}}$):** Updates `location.current_quantity += \Delta_{\text{adj}}`, updates `batch.current_quantity += \Delta_{\text{adj}}`, inserts `StockMovement(ADJUSTMENT, quantity = |\Delta_{\text{adj}}|)`. Invariant preserved.
  4. **Physical Stock Count Reconciliation ($\Delta_{\text{var}}$):** Updates `location.current_quantity += \Delta_{\text{var}}`, updates `batch.current_quantity += \Delta_{\text{var}}`, inserts `StockMovement(ADJUSTMENT, quantity = |\Delta_{\text{var}}|)`. Invariant preserved.
  5. **Outward Dispatch (Phase 2F):** Decrements `location.current_quantity -= Q`, decrements `batch.current_quantity -= Q`, inserts `StockMovement(OUTWARD, quantity = Q)`. Invariant preserved.
- **Continuous Invariant Assertion:**
  The service layer enforces this balance check in all update flows. If any discrepancy is detected between the batch aggregate and its locations, the transaction aborts with an integrity exception before commit.

---

## 4. Capacity Accounting & Over-Capacity Integrity (Correction 2)

### 4.1 Internal Accounting Formula
To prevent hiding over-allocation or data corruption behind artificial boundary clamping, the internal accounting formula **must not** use `MAX(0, ...)`.

$$\text{Available Capacity}(S) = \text{Capacity}(S) - (\text{Physical Inventory}(S) + \text{Remaining Active Reservations}(S))$$

Where:
$$\text{Physical Inventory}(S) = \sum_{l \in \text{Locations}(S)} l.\text{current\_quantity}$$
$$\text{Remaining Active Reservations}(S) = \sum_{A \in \text{ActiveAllocations}(S)} \max(0, A.\text{reserved\_quantity} - A.\text{received\_quantity})$$

### 4.2 Over-Capacity Integrity Rules
1. **Negative Available Capacity as Integrity Violation:**
   If $\text{Available Capacity}(S) < 0$, the slot is in an **over-capacity state**.
2. **Rejection of Stock-Increasing Operations:**
   Any operation that increases physical inventory or reservations in slot $S$ (inward putaway, incoming transfer, positive stock adjustment, positive recount posting) MUST verify:
   $$\text{Requested Delta} \le \text{Available Capacity}(S)$$
   If $\text{Available Capacity}(S) < 0$ or if $\text{Requested Delta} > \text{Available Capacity}(S)$, the operation is strictly rejected with HTTP `409 Conflict`.
3. **API Reporting & Warning Surface:**
   The API exposes both the raw signed accounting value and an explicit warning flag:
   ```json
   {
     "capacity": "500.00",
     "physical_inventory": "350.00",
     "active_reservations": "200.00",
     "available_capacity": "-50.00",
     "is_over_capacity": true,
     "over_capacity_quantity": "50.00",
     "effective_available_capacity": "0.00",
     "unit": "BAGS"
   }
   ```
   This alerts facility managers to over-capacity conditions immediately rather than masking the problem.

---

## 5. Physical Stock Count Concurrency & Stale Count Rejection (Correction 3)

### 5.1 Concurrency Hazard Scenario
1. **$T_0$:** Physical audit initiated on Slot `S1`, Batch `B1`. Snapshot recorded: `expected_quantity = 100.00 BAGS`.
2. **$T_1$:** Staff conducts manual physical count: `counted_quantity = 95.00 BAGS` (Variance: `-5.00 BAGS`). Reason: "Handling shrinkage / damaged bags". Count submitted as `DRAFT`.
3. **$T_2$:** Concurrent operation transfers 20 bags from `S1` to another slot. True physical balance in `S1` becomes `80.00 BAGS`.
4. **$T_3$:** Manager approves and attempts to post the count recorded at $T_1$.
   - **Naive Posting (Vulnerable):** Blindly sets balance to $95.00$, accidentally adding 15 bags out of thin air, or blindly deducts $-5.00$ from $80.00$ resulting in $75.00$ (corrupting actual stock).
   - **Stale Rejection Guard (Safe):** Detects that physical inventory changed between snapshot and posting, rejects the posting, and requires a fresh count.

### 5.2 Safe Posting Lifecycle & Revalidation Protocol
```mermaid
sequenceDiagram
    autonumber
    actor Mgr as Warehouse Manager / Owner
    participant API as Inventory API
    participant Svc as Inventory Service
    participant DB as PostgreSQL 16

    Mgr->>API: POST /api/v1/inventory/stock-counts/{id}/post
    API->>Svc: post_physical_stock_count(db, count_id, org_id, user_id)
    Note over Svc,DB: 1. Begin Atomic Transaction
    Svc->>DB: 2. SELECT FOR UPDATE physical_stock_counts WHERE id = :id AND org_id = :org_id
    Note over Svc: Verify status IN ('DRAFT', 'SUBMITTED', 'APPROVED') and status != 'POSTED'
    Svc->>DB: 3. SELECT FOR UPDATE storage_slots WHERE id = :slot_id
    Svc->>DB: 4. SELECT FOR UPDATE batch_locations WHERE batch_id = :batch_id AND slot_id = :slot_id
    Note over Svc: 5. Revalidation Check: Does current_quantity == expected_quantity?
    alt Balance Changed (Stale Count)
        Svc->>DB: ROLLBACK Transaction
        Svc-->>API: 409 Conflict: "Stale physical stock count. Physical balance changed from {expected} to {current} since snapshot was taken. A fresh recount is required."
        API-->>Mgr: 409 Conflict
    else Balance Unchanged (Valid Count)
        Note over Svc: 6. Calculate Variance = counted_quantity - expected_quantity
        opt Negative Variance
            Note over Svc: Verify location current_quantity >= |Variance|
        end
        opt Positive Variance
            Note over Svc: Verify slot available capacity >= Variance
        end
        Note over Svc: 7. Mutate location.current_quantity and batch.current_quantity
        Svc->>DB: 8. INSERT INTO stock_movements (movement_type='ADJUSTMENT', ref='STOCK_COUNT', ref_id=count_id)
        Svc->>DB: 9. UPDATE physical_stock_counts SET status='POSTED', posted_at=now(), stock_movement_id=movement_id
        Svc->>DB: 10. COMMIT Transaction
        Svc-->>API: 200 OK (Reconciled & Posted)
        API-->>Mgr: 200 OK
    end
```

### 5.3 Duplicate Count Line Prevention
To prevent multiple competing count lines for the same batch and slot:
- Table constraint or unique partial index on `physical_stock_counts`:
  `UNIQUE (organization_id, storage_slot_id, batch_id) WHERE status IN ('DRAFT', 'SUBMITTED')`
  ensures only one active physical count can be pending for a specific slot and batch at any time.

---

## 6. Batch Status Semantics & State Machine (Correction 4)

### 6.1 Batch-Level Scope Invariant
In Phase 2E, status is an attribute of the produce lot (`InventoryBatch.status`).
- **Batch-Wide Effect:** Changing a batch to `QUARANTINE` or `DAMAGED` applies across **all** physical storage slots (`BatchLocation` rows) where that batch resides.
- **Capacity Consumption:** Produce under `QUARANTINE` or `DAMAGED` remains physically inside the warehouse chambers and continues to occupy physical slot capacity.
- **Dispatch Ineligibility:** Neither `QUARANTINE` nor `DAMAGED` stock is eligible for normal dispatch orders (enforced by status checks in Phase 2E and Phase 2F).
- **Physical Quantity Preservation:** Changing batch status **never** alters physical container quantities or ledger movements.
- **No Partial Quarantine in Phase 2E:** Partial quarantine within a single batch is out-of-scope for Phase 2E. If part of a batch is damaged, managers use physical stock adjustments with reason codes to write off spoiled bags, keeping remaining bags active.

### 6.2 Allowed Status Transition Matrix

```mermaid
stateDiagram-v2
    [*] --> ACTIVE: GRN Inward Receipt
    ACTIVE --> QUARANTINE: Inspection / Suspected Decay (Reason required)
    QUARANTINE --> ACTIVE: Lab Cleared / Manager Release (Reason required)
    ACTIVE --> DAMAGED: Physical Rot / Spoilage Confirmed (Reason required)
    QUARANTINE --> DAMAGED: Test Failed / Quality Condemned (Reason required)
    DAMAGED --> QUARANTINE: Re-inspection Appeal (Reason required)
    ACTIVE --> DEPLETED: Auto-transition when current_quantity == 0
    QUARANTINE --> [*]
    DAMAGED --> [*]
    DEPLETED --> [*]
```

| Source Status | Allowed Target Status | Authorized Roles | Mandatory Requirements |
|---|---|---|---|
| `ACTIVE` | `QUARANTINE` | `OWNER`, `WAREHOUSE_MANAGER` | Reason string $\ge 10$ characters |
| `ACTIVE` | `DAMAGED` | `OWNER`, `WAREHOUSE_MANAGER` | Reason string $\ge 10$ characters |
| `QUARANTINE` | `ACTIVE` | `OWNER`, `WAREHOUSE_MANAGER` | Reason string $\ge 10$ characters |
| `QUARANTINE` | `DAMAGED` | `OWNER`, `WAREHOUSE_MANAGER` | Reason string $\ge 10$ characters |
| `DAMAGED` | `QUARANTINE` | `OWNER`, `WAREHOUSE_MANAGER` | Re-inspection reason $\ge 10$ characters |
| `DAMAGED` | `ACTIVE` | **Forbidden** | Damaged stock cannot directly revert to active without quarantine re-inspection |
| Any | `DEPLETED` | System Automated Only | Triggered only when `batch.current_quantity == 0` upon dispatch completion |
| `DEPLETED` | Any | **Forbidden** | Depleted batches cannot be revived |

---

## 7. Safe Transaction Concurrency & Deadlock Retry Strategy (Correction 5)

### 7.1 Reality of Concurrency Deadlocks
Ascending slot lock ordering (`ORDER BY id ASC`) prevents simple AB-BA lock inversion deadlocks across slots. However, in complex relational databases with composite foreign keys, index updates, and concurrent child table inserts (`batch_locations`, `stock_movements`), deadlocks can still occur under extreme concurrency.

### 7.2 Strict Concurrency & Retry Invariants
1. **Deterministic Lock Hierarchy:**
   Whenever multiple entities are locked in a single transaction:
   - **Level 1 (Storage Slots):** Lock all affected storage slot rows in ascending UUID order:
     `SELECT FOR UPDATE FROM storage_slots WHERE id IN (...) ORDER BY id ASC`
   - **Level 2 (Batch Locations):** Lock all affected batch location rows in ascending UUID order:
     `SELECT FOR UPDATE FROM batch_locations WHERE id IN (...) ORDER BY id ASC`
   - **Level 3 (Inventory Batches):** Lock all affected batch master rows in ascending UUID order:
     `SELECT FOR UPDATE FROM inventory_batches WHERE id IN (...) ORDER BY id ASC`
2. **PostgreSQL-Specific Error Filtering:**
   Only PostgreSQL SQLSTATE `40P01` (`deadlock_detected`) or SQLAlchemy `OperationalError` containing `"deadlock detected"` may trigger a retry.
   **NEVER retry arbitrary exceptions** (`IntegrityError`, `DataError`, `HTTPException`, validation failures, or lock timeouts).
3. **Clean Transaction Rollback:**
   Before sleeping or retrying, the active transaction must be completely rolled back:
   ```python
   await db.rollback()
   ```
4. **Fresh Session/Transaction per Attempt:**
   The retry loop must re-execute the complete operation from the beginning within a clean session context.
5. **Bounded Exponential Backoff with Jitter:**
   - Maximum retries: 3 attempts.
   - Delay formula:
     $$t_{\text{backoff}} = (0.05 \times 2^{\text{attempt}}) + \text{random.uniform}(0.005, 0.025) \text{ seconds}$$
6. **Zero External Side Effects Before Commit:**
   No emails, external API calls, or non-transactional state mutations may occur before `await db.commit()`.

---

## 8. Transfer and Adjustment Operational Rules (Correction 6)

### 8.1 Inter-Slot Stock Transfers
- **Batch Identity Preservation:** Produce variety, grade, customer ownership, and inward date remain unchanged.
- **Intra-Warehouse Boundary:** Source slot and destination slot must belong to the exact same warehouse (`source_slot.floor.chamber.warehouse_id == dest_slot.floor.chamber.warehouse_id`). Cross-warehouse transfers are rejected with `400 Bad Request`.
- **Distinct Slots:** Source slot and destination slot must be distinct (`source_slot_id != dest_slot_id`).
- **Atomic Mutation:**
  - Decrement source `BatchLocation.current_quantity -= Q`.
  - Upsert destination `BatchLocation.current_quantity += Q`.
  - Net batch master quantity `InventoryBatch.current_quantity` remains unchanged.
- **Single Ledger Entry:**
  Insert exactly one `StockMovement` of type `TRANSFER`:
  - `movement_type = StockMovementType.TRANSFER`
  - `source_slot_id = source_slot.id`
  - `destination_slot_id = dest_slot.id`
  - `quantity = Q`
  - `unit = batch.unit`
  - `reference_type = "TRANSFER"`
  - `performed_by_user_id = current_user.id`
  - Fully compliant with check constraint `ck_stock_movements_transfer_slots`.
- **RBAC:** `STAFF`, `WAREHOUSE_MANAGER`, and `OWNER` may perform transfers, provided mandatory operational remarks are supplied.

### 8.2 Stock Adjustments
- **Location-Specific:** Every adjustment must explicitly identify both `batch_id` and `storage_slot_id`.
- **Negative Adjustment Ceiling:**
  $|\Delta| \le \text{BatchLocation.current\_quantity}$. Negative adjustments exceeding the location's physical stock are rejected with `409 Conflict`.
- **Positive Adjustment Ceiling:**
  $\Delta \le \text{Available Capacity}(\text{destination\_slot})$. Positive adjustments exceeding slot available capacity are rejected with `409 Conflict`.
- **Single Ledger Entry:**
  Insert exactly one `StockMovement` of type `ADJUSTMENT`:
  - If $\Delta < 0$: `source_slot_id = slot.id`, `destination_slot_id = None`.
  - If $\Delta > 0$: `source_slot_id = None`, `destination_slot_id = slot.id`.
  - `quantity = abs(delta)`
  - `remarks = f"Stock Adjustment ({'+' if delta > 0 else ''}{delta} {batch.unit.value}): {reason}"`
- **RBAC:** Strictly restricted to `OWNER` and `WAREHOUSE_MANAGER`. `STAFF` is denied with `403 Forbidden`.
- **Ledger Invariant:** No direct database manipulation or untracked balance edits. Every quantity change MUST produce a `StockMovement`.

---

## 9. Proposed Database Schema Changes (Migration 007)

Migration `007_inventory_ledger_audit` introduces two dedicated tables:

### 9.1 `inventory_batch_status_logs`
```sql
CREATE TABLE inventory_batch_status_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    batch_id UUID NOT NULL,
    from_status VARCHAR(50) NOT NULL,
    to_status VARCHAR(50) NOT NULL,
    reason TEXT NOT NULL,
    changed_by_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_batch_status_logs_org_batch FOREIGN KEY (organization_id, batch_id)
        REFERENCES inventory_batches(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_batch_status_logs_org_user FOREIGN KEY (organization_id, changed_by_user_id)
        REFERENCES users(organization_id, id) ON DELETE RESTRICT
);
CREATE INDEX ix_batch_status_logs_batch_id ON inventory_batch_status_logs(batch_id);
CREATE INDEX ix_batch_status_logs_org_id ON inventory_batch_status_logs(organization_id);
```

### 9.2 `physical_stock_counts`
```sql
CREATE TABLE physical_stock_counts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    count_number VARCHAR(50) NOT NULL,
    warehouse_id UUID NOT NULL,
    storage_slot_id UUID NOT NULL,
    batch_id UUID NOT NULL,
    expected_quantity NUMERIC(12, 2) NOT NULL,
    counted_quantity NUMERIC(12, 2) NOT NULL,
    variance_quantity NUMERIC(12, 2) NOT NULL,
    unit VARCHAR(50) NOT NULL,
    status VARCHAR(50) NOT NULL DEFAULT 'DRAFT',
    discrepancy_reason TEXT,
    counted_by_user_id UUID NOT NULL,
    counted_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    approved_by_user_id UUID,
    approved_at TIMESTAMPTZ,
    posted_at TIMESTAMPTZ,
    stock_movement_id UUID,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_physical_stock_counts_org_num UNIQUE (organization_id, count_number),
    CONSTRAINT fk_physical_counts_org_wh FOREIGN KEY (organization_id, warehouse_id)
        REFERENCES warehouses(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_physical_counts_org_slot FOREIGN KEY (organization_id, storage_slot_id)
        REFERENCES storage_slots(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_physical_counts_org_batch FOREIGN KEY (organization_id, batch_id)
        REFERENCES inventory_batches(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_physical_counts_org_counter FOREIGN KEY (organization_id, counted_by_user_id)
        REFERENCES users(organization_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_physical_counts_org_approver FOREIGN KEY (organization_id, approved_by_user_id)
        REFERENCES users(organization_id, id) ON DELETE RESTRICT
);
CREATE INDEX ix_physical_counts_warehouse_id ON physical_stock_counts(warehouse_id);
CREATE INDEX ix_physical_counts_status ON physical_stock_counts(status);
```

---

## 10. Complete Test Plan (35 Scenarios)

### Group 1: Authoritative Balance & Hierarchical Aggregation
1. `test_inventory_batch_aggregate_balance_consistency`: Verify $Batch.current\_quantity \equiv \sum BatchLocation.current\_quantity$.
2. `test_detecting_or_preventing_balance_disagreement`: Service raises integrity error if batch aggregate does not equal location sum.
3. `test_inventory_summary_aggregation`: Tenant-level stock matches exact sum of active batch locations.
4. `test_inventory_hierarchy_partitioning`: Rollup across slots $\rightarrow$ floors $\rightarrow$ chambers $\rightarrow$ warehouses has zero double-counting.
5. `test_slot_inventory_details_and_capacity`: Slot details correctly return physical stock, active reservations, and unreserved capacity.
6. `test_already_over_capacity_slot_rejection`: If slot capacity is already breached, further stock-increasing operations are rejected with `409 Conflict`.
7. `test_batch_listing_and_filtering`: Filtering batches by customer, commodity, status, and warehouse.

### Group 2: Internal Stock Transfers
8. `test_transfer_stock_success`: Transfer 50 bags from Slot 1 to Slot 2. Source decrements, dest increments, one `TRANSFER` movement logged, batch aggregate unchanged.
9. `test_transfer_stock_insufficient_source_balance`: Attempt to transfer 100 bags when slot holds only 40 bags $\rightarrow$ `409 Conflict`.
10. `test_transfer_stock_exceeds_destination_capacity`: Attempt transfer into a slot with insufficient available capacity $\rightarrow$ `409 Conflict`.
11. `test_transfer_stock_cross_warehouse_rejected`: Attempt transfer across different warehouses $\rightarrow$ `400 Bad Request`.
12. `test_transfer_stock_same_source_and_destination_rejected`: Source == Destination $\rightarrow$ `400 Bad Request`.
13. `test_transfer_stock_unit_mismatch_rejected`: Transferring bags into a crates slot $\rightarrow$ `400 Bad Request`.
14. `test_transfer_stock_maintenance_slot_rejected`: Destination slot in maintenance $\rightarrow$ `400 Bad Request`.
15. `test_transfer_stock_staff_authorized`: Staff can execute transfer with remarks $\rightarrow$ `200 OK`.

### Group 3: Inventory Status Management
16. `test_batch_status_quarantine_success`: Owner marks batch `QUARANTINE` with reason. Status updates, log created, physical quantity unchanged.
17. `test_batch_level_quarantine_across_multiple_locations`: Batch stored in 3 slots; marking quarantine marks batch quarantine across all 3 slots.
18. `test_quarantine_and_damaged_stock_excluded_from_dispatch_eligibility`: Quarantined/damaged batches cannot be dispatched.
19. `test_batch_status_damaged_success`: Owner marks batch `DAMAGED` with reason.
20. `test_batch_status_restore_active_success`: Transition `QUARANTINE` back to `ACTIVE`.
21. `test_batch_status_depleted_cannot_be_altered`: Depleted batch cannot be marked quarantine or damaged $\rightarrow$ `400 Bad Request`.
22. `test_batch_status_staff_forbidden`: Staff attempting status change $\rightarrow$ `403 Forbidden`.
23. `test_status_history_immutability`: Status log records cannot be edited or deleted via API.

### Group 4: Stock Adjustments
24. `test_positive_stock_adjustment`: Adding +20 bags updates location, updates batch aggregate, logs `ADJUSTMENT` movement.
25. `test_positive_stock_adjustment_exceeding_capacity_rejected`: Adding +50 bags into 30-capacity slot $\rightarrow$ `409 Conflict`.
26. `test_negative_stock_adjustment`: Deducting -15 bags decrements location, decrements batch, logs `ADJUSTMENT` movement.
27. `test_negative_stock_adjustment_exceeding_stock_rejected`: Deducting -100 bags when location has 40 bags $\rightarrow$ `409 Conflict`.
28. `test_stock_adjustment_staff_forbidden`: Staff attempting adjustment $\rightarrow$ `403 Forbidden`.

### Group 5: Physical Stock Counts & Reconciliation
29. `test_physical_stock_count_draft_creation`: Staff records count with variance. Status is `DRAFT`, balances unchanged.
30. `test_stale_physical_stock_count_rejection`: Balance changed after snapshot $\rightarrow$ posting rejected with `409 Conflict`.
31. `test_physical_count_posting_after_successful_revalidation`: Unchanged balance posts cleanly, balance updated, movement logged, count marked `POSTED`.
32. `test_duplicate_count_line_rejection`: Competing active count on same batch and slot is rejected.
33. `test_duplicate_count_posting_prevention`: Posting an already posted count $\rightarrow$ `400 Bad Request`.
34. `test_failed_count_posting_atomic_rollback`: Atomic rollback leaves balances and ledger unchanged if posting fails midway.

### Group 6: Tenancy & Real PostgreSQL Concurrency Tests (Live DB)
35. `test_cross_tenant_inventory_isolation`: Org B cannot view, transfer, or adjust Org A's inventory (404 Not Found).
36. `test_concurrent_transfers_from_same_source_stock_live_db`: Live PostgreSQL race: two workers compete for 60 bags each from a 100-bag location. Exactly one succeeds, one fails with 409, balance never drops below zero.
37. `test_concurrent_transfers_into_same_destination_capacity_live_db`: Live PostgreSQL race: two workers compete to transfer into a slot with 50 bags remaining capacity. Exactly one succeeds, slot capacity never breached.
38. `test_safe_postgresql_deadlock_retry_behavior_live_db`: Bidirectional transfers ($A \rightarrow B$ vs $B \rightarrow A$) execute safely with ascending locks and SQLSTATE `40P01` bounded retry.
39. `test_concurrent_adjustment_and_transfer_protection_same_batch_location_live_db`: Live PostgreSQL race: simultaneous adjustment and transfer on the same location serialize correctly.

---

## 11. Final Architecture Decisions

1. **Balance Source of Truth:** `BatchLocation.current_quantity` is the physical truth. `InventoryBatch.current_quantity` is a maintained aggregate updated atomically within the same transaction. Discrepancies are treated as database corruptions.
2. **Capacity Calculation:** `Available = Capacity - (Physical + RemainingReservations)` without clamp. Negative values represent over-capacity and strictly block new stock additions with `409 Conflict`.
3. **Physical Stock Counts:** Stale counts are rejected at posting time if physical inventory changed since snapshot. A fresh count is required. Duplicate active count lines on the same batch/slot are prohibited.
4. **Batch Status:** Status is batch-level in Phase 2E. Affects all locations for that batch. Consumes physical capacity but blocks dispatch. History is stored in dedicated append-only `inventory_batch_status_logs`.
5. **Deadlock Retries:** Ascending lock ordering is strictly enforced across slots, locations, and batches. Retries are bounded (3 attempts) with jitter and strictly filter for PostgreSQL SQLSTATE `40P01`. Transactions are cleanly rolled back before retry.
6. **Ledger Immutability:** `StockMovement` records are append-only and cannot be updated or deleted through APIs. Transfers create exactly one `TRANSFER` record with source and destination slots.
7. **RBAC:** `STAFF` may view balances and perform operational inter-slot transfers (with mandatory remarks). Only `OWNER` and `WAREHOUSE_MANAGER` may execute stock adjustments, change batch statuses, or approve/post physical stock counts. `CUSTOMER` is denied all inventory endpoints.
