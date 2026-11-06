# ColdChain360 — Phase 2F Architecture Audit: Outward Dispatch, Pick Lists, Gate Passes & Order Fulfillment (Final Approved)

**Status:** Architecture Blueprint & Audit (Final Approval Gate)  
**Author:** Senior SaaS Architect & Warehouse Management Systems Specialist  
**Target Phase:** Phase 2F  
**Repository State:** `D:\ColdChain360` (Commit `e0348eb`, Alembic revision `007_inventory_ledger_audit`)  
**Previous Passing Tests:** 146 passed (0 failures, 0 skipped)  

---

## 1. Executive Summary & Existing Codebase Audit

### 1.1 Phase 2E Verification Points Accepted
In accordance with the review directives, a source-code inspection of the actual Phase 2E implementation was conducted prior to designing Phase 2F:

1. **Retry Scope Verification:**
   - **Inspection File:** [`backend/app/services/inventory_service.py`](file:///d:/ColdChain360/backend/app/services/inventory_service.py#L60-L72).
   - **Source Code Verification:**
     ```python
     def is_deadlock_error(exc: Exception) -> bool:
         """Detect PostgreSQL SQLSTATE 40P01 (deadlock_detected) or driver deadlock message."""
         orig = getattr(exc, "orig", None)
         if orig is not None:
             sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
             if sqlstate == "40P01":
                 return True
             msg = str(orig).lower()
             if "deadlock detected" in msg:
                 return True
         msg = str(exc).lower()
         return "deadlock detected" in msg or "40p01" in msg
     ```
   - **Finding:** The retry mechanism is **strictly confined to PostgreSQL SQLSTATE `40P01` (deadlock detected)**. Serialization failures (`SQLSTATE 40001`) are **not** caught or retried; any serialization collision raises immediately.
   - **Transaction Isolation:** In every service method (`execute_stock_transfer`, `update_batch_status`, `execute_stock_adjustment`, `post_physical_stock_count`), `await db.rollback()` is executed immediately in the exception handler prior to backoff sleep, completely clearing the aborted transaction before attempting the next retry loop.

2. **Physical Count Lock Hierarchy Verification:**
   - **Inspection File:** [`backend/app/services/inventory_service.py`](file:///d:/ColdChain360/backend/app/services/inventory_service.py#L891-L935).
   - **Source Code Verification:**
     - The command record `PhysicalStockCount` is locked first to verify status eligibility (`DRAFT` / `SUBMITTED`).
     - Level 1: `StorageSlot` is locked via `lock_storage_slots_deterministic` (`SELECT FOR UPDATE ... ORDER BY id ASC`).
     - Level 2: `BatchLocation` is locked via `lock_batch_locations_deterministic` (`SELECT FOR UPDATE ... ORDER BY id ASC`).
     - Level 3: `InventoryBatch` is locked via `lock_inventory_batches_deterministic` (`SELECT FOR UPDATE ... ORDER BY id ASC`).
     - Stale snapshot guard: `if location.current_quantity != count.expected_quantity: raise 409 Conflict`.
   - **Finding:** Physical stock count reconciliation strictly follows the established 3-level ascending lock hierarchy:
     $$\text{StorageSlot (ordered by ID ASC)} \longrightarrow \text{BatchLocation (ordered by ID ASC)} \longrightarrow \text{InventoryBatch (ordered by ID ASC)}$$

3. **Current Invariants & Constraints:**
   - Database head: `007_inventory_ledger_audit` (live PostgreSQL container `coldchain360_db` healthy).
   - Inbound `Booking` represents inward storage reservations only; it must not be overloaded or reused for outbound sales orders.
   - `BatchLocation.current_quantity` is the atomic source of truth for physical location inventory.
   - `InventoryBatch.current_quantity` is a maintained aggregate synchronized in the same database transaction.
   - Every physical balance mutation requires an immutable `StockMovement` entry (`CheckConstraint("quantity > 0")`).

---

## 2. Outbound Business Workflows & Entity Evaluation

### 2.1 The Outward Fulfillment Problem in Cold Storage
In a commercial cold chain warehouse (potatoes, apples, pharmaceutical vaccines, dairy, frozen perishables), goods stored on behalf of a customer must be released upon customer request.

Key operational characteristics of cold chain outbound dispatch:
1. **Commercial Intent vs. Physical Movement:** A customer places an Outward Order to withdraw 1,000 bags of produce. That request is commercial intent. It does not mean all 1,000 bags leave at once; they may be dispatched in two separate trucks of 500 bags each across two days.
2. **Floor Picking & Staging:** Floor workers must be given clear instructions: which chambers, floors, and storage slots to retrieve bags from, and which specific produce lots/batches to pull.
3. **Quality & Grade Verification:** While picking, staff inspect bag condition (rejecting damaged produce, reporting short-picks, or picking from alternate assigned slots).
4. **Dock Staging, Loading & Weighbridge:** Produce is brought to the loading dock, loaded into a transport vehicle, and weighed at the weighbridge (tare and gross weights).
5. **Physical Custody Transfer (Dispatch Authorization):** The warehouse manager approves the dispatch. At this exact moment, physical inventory is deducted from the warehouse ledger.
6. **Perimeter Security Clearance (Gate Pass):** A security gate pass is issued to allow the vehicle to exit the facility gates. Security guards record the exit timestamp.

---

### 2.2 Entity Modeling: The 3-Header WMS Architecture

```
[OutwardOrder] ──< [OutwardOrderLine]
       │
       ▼
[OutwardDispatch] ──< [OutwardDispatchItem]  (Encapsulates Pick List & Dispatch Tally)
       │                        │
       │                        ▼
       │              [OutwardDispatchReturn] (Item-Level Partial/Full Returns & Lineage)
       ▼
   [GatePass]
```

#### Detailed Comparison

| Criteria | 4 Separate Headers (`Order`, `PickList`, `Dispatch`, `GatePass`) | 3 Headers (`Order`, `Dispatch` with Pick Lifecycle, `GatePass`) — **APPROVED** |
|---|---|---|
| **Domain Purity** | High theoretical separation between pick planning and loading. | High practical separation between commercial order, physical execution, and gate security. |
| **Line Item Redundancy** | **Severe duplication:** `PickListLine` and `DispatchLine` record the exact same columns (`slot_id`, `batch_id`, `quantity`, `unit`). In 98% of cold storage releases, the picked items are the dispatched items. | **Zero duplication:** `OutwardDispatchItem` tracks `allocated_quantity` (planned pick), `picked_quantity` (actual pulled), `dispatched_quantity` (loaded), and `returned_quantity` (restored). |
| **State Synchronization** | High bug risk: Keeping 3 separate line tables in sync during partial picks, item swaps, or quantity amendments requires complex distributed multi-table cascades. | Clean state machine: Single line item progresses through pick confirmation to dispatch authorization within one transactional root. |
| **Partial Dispatches** | Supported (multiple pick lists & dispatches per order). | Supported (multiple dispatches per order). |
| **Security Separation** | Gate pass is a separate entity. | Gate pass is a separate entity (dedicated security guard portal/API). |
| **Database Overhead** | 7 new tables (4 headers + 3 line tables). | 5 core operational tables + 1 audit return table + 1 sequence table. |

---

### 2.3 End-to-End Outbound State Machine

```mermaid
stateDiagram-v2
    [*] --> DRAFT : Customer / Staff creates OutwardOrder
    DRAFT --> CONFIRMED : Order confirmed (Quantities locked)
    DRAFT --> CANCELLED : Cancelled before confirmation
    
    state CONFIRMED {
        [*] --> IDLE : Ready for dispatch creation
        IDLE --> CREATING_DISPATCH : Create OutwardDispatch
        CREATING_DISPATCH --> PARTIALLY_DISPATCHED : Some lines dispatched
        PARTIALLY_DISPATCHED --> COMPLETED : All lines fully dispatched
        PARTIALLY_DISPATCHED --> CONFIRMED : Pre-departure return restores remaining balance
    }

    CONFIRMED --> CANCELLED : Cancel order (if zero active dispatches)
    COMPLETED --> [*]
    CANCELLED --> [*]

    state "OutwardDispatch Lifecycle" as DispatchFlow {
        [*] --> DISPATCH_DRAFT : Allocate stock (Strict 3-Level Locks Acquired)
        DISPATCH_DRAFT --> PICKING : Assign pickers / Generate Pick Sheet
        PICKING --> PICKED : Confirm & verify picked tallies (Short-picks released!)
        PICKED --> DISPATCHED : Manager authorizes (Stock deducted, GatePass issued)
        DISPATCH_DRAFT --> DISPATCH_CANCELLED : Release reservations
        PICKING --> DISPATCH_CANCELLED : Release reservations
        PICKED --> DISPATCHED_CANCELLED : Release reservations
        DISPATCHED --> PARTIALLY_RETURNED : Item-level return (Some goods returned to stock)
        DISPATCHED --> RETURNED_TO_STOCK : Full return (All goods returned to stock)
        PARTIALLY_RETURNED --> RETURNED_TO_STOCK : Subsequent return of remaining goods
    }

    state "GatePass Lifecycle" as GatePassFlow {
        [*] --> ISSUED : Generated upon Dispatch Authorization
        ISSUED --> DEPARTED : Security guard records truck departure (Terminal)
        ISSUED --> CANCELLED_AT_GATE : Truck breakdown/full return at gate
        ISSUED --> ISSUED : Quantity amended on partial return
        DEPARTED --> [*]
    }
```

---

## 3. Resolution of Critical Business Rules & Invariants

### 3.1 Strict Locking Hierarchy for Reservation Creation & Short-Pick Confirmation

Application-level pre-checks without database locks are vulnerable to race conditions under concurrent access. To guarantee deterministic serialization and prevent phantom inventory reservations:

#### Strict Lock Hierarchy Applied to All Reservation Mutations
Every operation that reads, creates, modifies, or releases outward reservations MUST acquire row locks in deterministic ascending order:
$$\text{StorageSlot (sorted ascending by slot ID)}$$
$$\longrightarrow \text{BatchLocation (sorted ascending by ID)}$$
$$\longrightarrow \text{InventoryBatch (sorted ascending by batch ID)}$$

#### Operations Governed by This Locking Discipline
1. **`POST /api/v1/dispatches` (Dispatch Creation & Stock Allocation):**
   - Locks candidate `StorageSlot`, `BatchLocation`, and `InventoryBatch` rows in ascending ID order before evaluating stock.
   - Inside the transaction *after* acquiring locks, recalculates:
     $$\text{AvailableToPick}(B, S) = \text{BatchLocation}(B, S).\text{current\_quantity} - \sum_{\text{active items}} \text{ItemReservation}(B, S)$$
   - If $\text{AvailableToPick} < \text{requested\_allocation}$, the transaction aborts with HTTP 409 Conflict.
2. **`POST /api/v1/dispatches/{id}/confirm-pick` (Pick Confirmation & Short-Pick Release):**
   - Locks affected slots, locations, and batches in ascending ID order.
   - Validates $0 \le \text{picked\_quantity} \le \text{allocated\_quantity}$.
   - If $\text{picked\_quantity} < \text{allocated\_quantity}$ (short-pick), immediately releases the unpicked quantity ($\Delta_{\text{unpicked}} = \text{allocated} - \text{picked}$) under lock, freeing it in $\text{AvailableToPick}$ for competing allocations.
3. **`POST /api/v1/dispatches/{id}/cancel` (Dispatch Cancellation):**
   - Locks slots, locations, and batches in ascending ID order.
   - Drops all active soft reservations atomically.
4. **`POST /api/v1/dispatches/{id}/authorize` (Dispatch Authorization):**
   - Locks slots, locations, and batches in ascending ID order.
   - Atomically deducts physical stock and commits the `OUTWARD` ledger entry.

#### Concurrency Serialization Guarantee
When two concurrent requests attempt to allocate stock from the same location (e.g. 100 bags available, Dispatch A requests 70, Dispatch B requests 70):
1. Both requests attempt to lock the same `StorageSlot` and `BatchLocation`.
2. PostgreSQL serializes the lock requests. Dispatch A acquires the locks first.
3. Dispatch A recalculates $\text{AvailableToPick} = 100$, creates the reservation for 70 ($\text{AvailableToPick}$ becomes 30), and commits.
4. Dispatch B wakes up, acquires the locks, recalculates $\text{AvailableToPick} = 30$, detects that $70 > 30$, and fails with HTTP 409 Conflict:
   `"Insufficient available-to-pick stock in slot 'SLOT-A01' for batch 'BATCH-001'. Requested: 70, Available to pick: 30 (Physical: 100, Active Reservations: 70)."`

---

### 3.2 Short-Picking Reservation Release

When warehouse floor staff encounter produce quality defects or physical damage during picking, unpicked quantities must not remain locked in reservation.

#### State-Aware Item Reservation Formula
$$\text{ItemReservation} = \begin{cases} 
\text{allocated\_quantity} & \text{if dispatch.status} \in \{\text{DRAFT}, \text{PICKING}\} \\
\text{picked\_quantity} & \text{if dispatch.status} = \text{PICKED} \\
0.00 & \text{if dispatch.status} \in \{\text{DISPATCHED}, \text{CANCELLED}, \text{RETURNED\_TO\_STOCK}, \text{PARTIALLY\_RETURNED}\}
\end{cases}$$

#### Execution on Pick Confirmation (`POST /api/v1/dispatches/{id}/confirm-pick`)
1. User records verified `picked_quantity` for each dispatch item under row locks.
2. If `picked_quantity < allocated_quantity` (e.g., allocated 100 bags, picked 85 bags):
   - $\Delta_{\text{unpicked}} = 100 - 85 = 15\text{ bags}$.
   - `OutwardOrderLine.allocated_quantity` is immediately decremented by 15.
   - The 15 unpicked bags are **immediately freed** in $\text{AvailableToPick}(B, S)$ for the source slot and batch.
   - The 15 unfulfilled bags automatically return to the order line's unallocated remaining demand ($\text{Remaining} - \text{Allocated}$), allowing the operator to immediately create another dispatch allocating the 15 bags from another slot.
3. Transition `OutwardDispatch.status` from `PICKING` to `PICKED`.

---

### 3.3 Order Line Quantity Semantics

`OutwardOrderLine.allocated_quantity` is defined strictly as **currently active unfulfilled allocation**, not a cumulative historical counter:

$$\text{Remaining} = \text{requested\_quantity} - \text{dispatched\_quantity}$$
$$\text{Active Allocated Quantity} = \sum_{\text{active dispatches}} \text{ItemReservation}$$
$$\text{Unallocated Available} = \text{Remaining} - \text{allocated\_quantity}$$

#### Invariants & Constraints on `outward_order_lines`
- `CheckConstraint("requested_quantity > 0")`
- `CheckConstraint("allocated_quantity >= 0")`
- `CheckConstraint("dispatched_quantity >= 0")`
- `CheckConstraint("dispatched_quantity <= requested_quantity")`
- `CheckConstraint("allocated_quantity + dispatched_quantity <= requested_quantity")`

#### Transactional Accounting Matrix
- **Create Dispatch:** `line.allocated_quantity += new_alloc`
- **Short-Pick Confirmation:** `line.allocated_quantity -= (allocated - picked)`
- **Cancel Dispatch:** `line.allocated_quantity -= current_alloc`
- **Authorize Dispatch:** `line.allocated_quantity -= picked`, `line.dispatched_quantity += picked`
- **Return to Stock:** `line.dispatched_quantity -= returned_qty`

---

### 3.4 Unit-Safe Return-to-Stock & Produce Quality Workflow

The return-to-stock system supports **item-level partial returns**, condition tracking, and strict quality separation without unit contamination.

#### 1. Unit Safety Rules
1. Every `OutwardDispatchItem` retains its own unit (`CapacityUnit`).
2. An `OutwardDispatch` enforces a uniform produce unit: `unit: Mapped[CapacityUnit]` where all lines in the dispatch must have matching `item.unit == dispatch.unit`.
3. Every `OutwardDispatchReturn` records its `unit`, which **must strictly match** its source dispatch item's unit.
4. Returnable quantity is calculated independently for each dispatch item:
   $$\text{Remaining Returnable} = \text{dispatched\_quantity} - \text{returned\_quantity}$$
   Evaluated strictly in the item's own unit.
5. **Full vs. Partial Return Determination:**
   - A dispatch is fully returned if and only if **every single item** in the dispatch has:
     $$\text{item.remaining\_returnable} == 0.00$$
   - Quantities are **never** summed across different units to determine completion.
6. **GatePass Quantity Semantics:**
   - `GatePass` has `total_quantity` (scalar in `dispatch.unit`), `unit` (`dispatch.unit`), and `net_weight` (in `KG` from weighbridge).
   - In API responses, `GatePass` provides both the aggregate `total_quantity` + `unit` and an itemized breakdown `items: List[GatePassItemTally]` (with commodity, variety, loaded quantity, unit) derived from `outward_dispatch_items`.
   - On partial return, `GatePass.total_quantity -= returned_qty` operates safely within the uniform `dispatch.unit`.

#### 2. Quality Condition & Explicit Batch Lineage Rules
- **Condition `GOOD`:**
  - Produce is sound and intact.
  - Receiving batch is the original batch (`receiving_batch_id = original_batch_id`).
  - Restores physical inventory:
    `BatchLocation.current_quantity += returned_qty`
    `InventoryBatch.current_quantity += returned_qty`
  - If the original batch was previously `DEPLETED` (current quantity was 0), it is reactivated to `ACTIVE`, and the reactivation is recorded in `inventory_batch_status_logs`.
  - Invariant assertion holds: $\text{Batch.current\_quantity} \equiv \sum \text{Locations}$.
- **Condition `QUARANTINE` or `DAMAGED`:**
  - Produce is suspected of degradation, pests, or physical damage.
  - **Must NEVER contaminate active available stock!**
  - If parent batch is currently `ACTIVE` (other stock remains in warehouse):
    - System automatically creates a child sub-batch on `inventory_batches`:
      - `batch_number = f"{original_batch.batch_number}-Q{seq:03d}"` (or `-D{seq:03d}`)
      - `parent_batch_id = original_batch.id` (explicit lineage!)
      - `status = BatchStatus.QUARANTINE` (or `DAMAGED`)
      - `current_quantity = returned_quantity`
    - Creates a `BatchLocation` in destination slot under this new sub-batch.
    - Sets `receiving_batch_id = sub_batch.id`.
    - Original batch's `current_quantity` and locations are **untouched**!
    - Both batches independently satisfy $\text{current\_quantity} \equiv \sum \text{locations}$.
  - If parent batch was `DEPLETED` (0 stock in warehouse):
    - Reactivates original batch directly with `status = BatchStatus.QUARANTINE` or `DAMAGED` (NEVER `ACTIVE`).
    - Sets `receiving_batch_id = original_batch.id`.
    - Status transition logged in `inventory_batch_status_logs`.
  - Excluded from Available-to-Pick (Rule 3).

#### 3. Persistent Return Audit Table: `outward_dispatch_returns`
To support multiple partial returns idempotently and provide complete traceability:
- `id`: UUID (PK)
- `organization_id`: UUID (FK $\rightarrow$ `organizations.id` `[CASCADE]`)
- `return_number`: VARCHAR(50) (e.g. `RET-YYYY-XXXXX`, allocated via `document_sequences`)
- `dispatch_id`: UUID (FK $\rightarrow$ `outward_dispatches.id` `[RESTRICT]`)
- `dispatch_item_id`: UUID (FK $\rightarrow$ `outward_dispatch_items.id` `[RESTRICT]`)
- `original_batch_id`: UUID (FK $\rightarrow$ `inventory_batches.id` `[RESTRICT]`) — original batch picked.
- `receiving_batch_id`: UUID (FK $\rightarrow$ `inventory_batches.id` `[RESTRICT]`) — actual batch receiving physical stock.
- `destination_slot_id`: UUID (FK $\rightarrow$ `storage_slots.id` `[RESTRICT]`)
- `returned_quantity`: NUMERIC(12, 2) (Check `> 0`)
- `unit`: VARCHAR(20) (`CapacityUnit`, matching `dispatch_item.unit`)
- `condition`: VARCHAR(20) (`GOOD`, `QUARANTINE`, `DAMAGED`)
- `reason`: TEXT (Mandatory, min 10 chars)
- `returned_by_user_id`: UUID (FK $\rightarrow$ `users.id` `[RESTRICT]`)
- `created_at`: TIMESTAMPTZ

#### 4. Compensating Stock Movement & Invariant
- The compensating `INWARD` `StockMovement` records:
  - `batch_id = receiving_batch_id` (the actual batch receiving the stock!).
  - `movement_type = StockMovementType.INWARD`
  - `quantity = returned_quantity`
  - `unit = item.unit`
  - `source_slot_id = None` (dock return)
  - `destination_slot_id = destination_slot.id`
  - `reference_type = 'DISPATCH_RETURN'`
  - `reference_id = return_record.id`
  - `remarks = f"Return {return_number} ({condition.value}, Original Batch: {original_batch.batch_number}): {reason}"`
- Original `OUTWARD` movement remains 100% immutable.

#### 5. Return Locking Sequence (Zero Lock-Inversion Guarantee)
1. Lock `OutwardDispatch` and `GatePass` (`SELECT FOR UPDATE`).
2. Lock `OutwardOrder` and `OutwardOrderLine` (`ORDER BY id ASC`).
3. **Level 1 Lock:** `StorageSlot` for all destination slots (`ORDER BY id ASC`).
4. **Level 2 Lock:** `BatchLocation` for existing `(destination_slot_id, original_batch_id)` pairs (`ORDER BY id ASC`).
5. **Level 3 Lock:** `InventoryBatch` for original batch (`SELECT FOR UPDATE`).
6. If creating a new sub-batch for quarantine/damaged:
   - The sub-batch is generated *inside* this transaction via `db.add(sub_batch)`.
   - Because it is a newly inserted row, it is completely private to this transaction and cannot produce lock contention or deadlock with any concurrent transaction.
   - The new `BatchLocation` is also newly inserted in the already-locked `StorageSlot`.
   - Lock hierarchy is strictly preserved with zero risk of inversion.

---

### 3.5 Safe Migration Plan for Existing CUSTOMER Accounts (Migration 008)

Migration 008 adds `users.customer_id` and enforces:
`CONSTRAINT chk_users_customer_role_mapping CHECK ((role != 'CUSTOMER') OR (customer_id IS NOT NULL))`

#### Live Database Audit Finding
An inspection of `coldchain360_db` revealed 22 test customer user accounts created in past concurrency test runs. Automated guessing of customer ownership is strictly prohibited.

#### Pre-flight Audit & Migration Safety Protocol
1. **Step 1: Add Column as Nullable:**
   `op.add_column('users', sa.Column('customer_id', sa.Uuid(), nullable=True))`
2. **Step 2: Exact Normalized Email Match Only:**
   Backfill occurs only when an exact normalized email match produces **exactly one** Customer record within the exact same organization:
   ```sql
   UPDATE users u
   SET customer_id = c.id
   FROM customers c
   WHERE u.role = 'CUSTOMER'
     AND u.customer_id IS NULL
     AND u.organization_id = c.organization_id
     AND LOWER(TRIM(u.email)) = LOWER(TRIM(c.email))
     AND (
         SELECT count(*) 
         FROM customers c2 
         WHERE c2.organization_id = u.organization_id 
           AND LOWER(TRIM(c2.email)) = LOWER(TRIM(u.email))
     ) = 1;
   ```
3. **Step 3: Strict Unmapped Account Guard (Zero Guessing!):**
   Execute pre-flight check:
   ```sql
   SELECT id, email, organization_id FROM users WHERE role = 'CUSTOMER' AND customer_id IS NULL;
   ```
   - **If zero unmapped accounts:** Proceed to Step 4.
   - **If unmapped accounts exist:**
     - **Do NOT guess** customer ownership from names or phone numbers.
     - **Do NOT assign** an arbitrary first customer (`LIMIT 1`).
     - **Do NOT assign** a customer belonging to another organization.
     - **Do NOT silently delete** production accounts.
     - For confirmed disposable test accounts (e.g. `cust_conc_...` from test fixtures), a documented pre-migration cleanup script (`scripts/cleanup_test_customer_users.py`) must be executed prior to running Alembic migrations.
     - **Migration Haulting Guard:** If any unmapped customer account remains when Migration 008 executes, the migration **aborts immediately** with an actionable exception:
       ```python
       raise RuntimeError(
           f"Migration 008 halted: Found {len(unmapped)} user(s) with role='CUSTOMER' "
           f"lacking a verified Customer mapping. Unmapped IDs: {[str(u.id) for u in unmapped]}. "
           f"Automatic guessing is prohibited to protect multi-tenant integrity. "
           f"Action Required: Map accounts via admin script or clean test data before migrating."
       )
       ```
4. **Step 4: Create Constraints & Index:**
   - Composite foreign key:
     `ForeignKeyConstraint(["organization_id", "customer_id"], ["customers.organization_id", "customers.id"], ondelete="RESTRICT")`
   - Check constraint:
     `CheckConstraint("(role != 'CUSTOMER') OR (customer_id IS NOT NULL)", name="chk_users_customer_role_mapping")`
   - Index: `Index("ix_users_org_customer_id", "organization_id", "customer_id")`
5. **Step 5: Downgrade Safety:**
   In `downgrade()`: drops check constraint, composite foreign key, index, and column. Non-customer users (`OWNER`, `WAREHOUSE_MANAGER`, `STAFF`) are completely unaffected.

---

## 4. Complete Database Architecture (Migration 008)

Migration `008_outward_dispatch_fulfillment.py` introduces 7 tables and enhances 2 existing tables:

```
┌─────────────────────────────────┐       ┌──────────────────────────────────────┐
│         outward_orders          │       │         outward_order_lines          │
├─────────────────────────────────┤       ├──────────────────────────────────────┤
│ id (PK)                         │1     *│ id (PK)                              │
│ organization_id (FK)            ├───────┤ organization_id (FK)                 │
│ order_number (UQ)               │       │ order_id (FK)                        │
│ customer_id (FK)                │       │ commodity, variety, grade            │
│ warehouse_id (FK)               │       │ batch_id (FK, optional)              │
│ order_date                      │       │ requested_quantity                   │
│ status [DRAFT..COMPLETED]       │       │ allocated_quantity                   │
└────────────────┬────────────────┘       │ dispatched_quantity                  │
                 │1                       │ unit [BAGS, KG, CRATES]              │
                 │                        └──────────────────┬───────────────────┘
                 │                                           │1
                 │*                                          │*
┌────────────────┴────────────────┐       ┌──────────────────┴───────────────────┐
│       outward_dispatches        │       │        outward_dispatch_items        │
├─────────────────────────────────┤       ├──────────────────────────────────────┤
│ id (PK)                         │1     *│ id (PK)                              │
│ organization_id (FK)            ├───────┤ organization_id (FK)                 │
│ dispatch_number (UQ)            │       │ dispatch_id (FK)                     │
│ order_id (FK)                   │       │ order_line_id (FK)                   │
│ customer_id (FK)                │       │ batch_id (FK)                        │
│ warehouse_id (FK)               │       │ storage_slot_id (FK)                 │
│ vehicle_number, driver_name     │       │ allocated_quantity                   │
│ gross_weight, tare_weight       │       │ picked_quantity                      │
│ status [DRAFT..RETURNED]        │       │ dispatched_quantity                  │
│ unit [BAGS, KG, CRATES]         │       │ returned_quantity                    │
└────────────────┬────────────────┘       │ unit                                 │
                 │1                       └──────────────────┬───────────────────┘
                 │                                           │1
                 │1                                          │*
┌────────────────┴────────────────┐       ┌──────────────────┴───────────────────┐
│           gate_passes           │       │       outward_dispatch_returns       │
├─────────────────────────────────┤       ├──────────────────────────────────────┤
│ id (PK)                         │       │ id (PK)                              │
│ organization_id (FK)            │       │ organization_id (FK)                 │
│ gate_pass_number (UQ)           │       │ return_number (UQ)                   │
│ dispatch_id (FK, UQ)            │       │ dispatch_id (FK)                     │
│ vehicle_number, driver_name     │       │ dispatch_item_id (FK)                │
│ total_quantity, unit, net_weight│       │ original_batch_id (FK)               │
│ status [ISSUED..CANCELLED]      │       │ receiving_batch_id (FK)              │
│ issued_at, departed_at          │       │ destination_slot_id (FK)             │
└─────────────────────────────────┘       │ returned_quantity, unit              │
                                          │ condition [GOOD, QUARANTINE, DAMAGED]│
┌─────────────────────────────────┐       │ reason, returned_by_user_id          │
│       document_sequences        │       └──────────────────────────────────────┘
├─────────────────────────────────┤
│ id (PK)                         │
│ organization_id (FK)            │
│ document_type (UQ)              │
│ year (UQ)                       │
│ last_number                     │
│ updated_at                      │
└─────────────────────────────────┘
```

---

## 5. API Design & RBAC Matrix

| Endpoint | Method | Allowed Roles | Description |
|---|---|---|---|
| **`/api/v1/outward-orders`** | `POST` | `OWNER`, `MANAGER`, `STAFF`, `CUSTOMER` | Create draft withdrawal request (CUSTOMER auto-bound to self). |
| **`/api/v1/outward-orders`** | `GET` | `OWNER`, `MANAGER`, `STAFF`, `CUSTOMER` | List orders (CUSTOMER restricted to own records). |
| **`/api/v1/outward-orders/{id}`** | `GET` | `OWNER`, `MANAGER`, `STAFF`, `CUSTOMER` | Order detail with lines and dispatches (404 for other customers). |
| **`/api/v1/outward-orders/{id}/confirm`**| `POST` | `OWNER`, `MANAGER` | Confirm commercial quantities. |
| **`/api/v1/outward-orders/{id}/cancel`** | `POST` | `OWNER`, `MANAGER` | Cancel order (only if zero active dispatches). |
| **`/api/v1/dispatches`** | `POST` | `OWNER`, `MANAGER`, `STAFF` | Create dispatch shipment; creates soft reservations under strict 3-level locks. |
| **`/api/v1/dispatches`** | `GET` | `OWNER`, `MANAGER`, `STAFF` | List dispatches. |
| **`/api/v1/dispatches/{id}`** | `GET` | `OWNER`, `MANAGER`, `STAFF` | Dispatch detail with pick items, weights, gate pass, and return history. |
| **`/api/v1/dispatches/{id}/pick-sheet`** | `GET` | `OWNER`, `MANAGER`, `STAFF` | Structured pick instructions ordered by chamber, floor, and slot. |
| **`/api/v1/dispatches/{id}/confirm-pick`**| `POST` | `OWNER`, `MANAGER`, `STAFF` | **Confirm pick tallies (Short-picks release unpicked balance under locks).** |
| **`/api/v1/dispatches/{id}/logistics`** | `PATCH` | `OWNER`, `MANAGER`, `STAFF` | Update truck registration and weighbridge scale weights. |
| **`/api/v1/dispatches/{id}/authorize`** | `POST` | `OWNER`, `MANAGER` | **Authorize dispatch, drop stock, write OUTWARD ledger, issue gate pass.** |
| **`/api/v1/dispatches/{id}/cancel`** | `POST` | `OWNER`, `MANAGER` | Cancel draft/picking dispatch; releases reservations under locks. |
| **`/api/v1/dispatches/{id}/return-to-stock`**| `POST` | `OWNER`, `MANAGER` | **Item-level partial/full return: restitute stock, audit condition, write INWARD ledger.** |
| **`/api/v1/gate-passes`** | `GET` | `OWNER`, `MANAGER`, `STAFF` | List security gate passes. |
| **`/api/v1/gate-passes/{id}`** | `GET` | `OWNER`, `MANAGER`, `STAFF` | Security gate pass printable verification slip. |
| **`/api/v1/gate-passes/{id}/record-exit`**| `POST` | `OWNER`, `MANAGER`, `STAFF` | Record vehicle departure at security gate (`DEPARTED`). |

---

## 6. Comprehensive Testing Strategy (44 Scenarios)

The automated test suite (`tests/test_outward_dispatch.py`) will cover 44 distinct scenarios across 7 functional areas:

### Area 1: Outward Order Commercial Lifecycle (Scenarios 1–6)
1. `test_create_outward_order_draft`: Verify draft order creation with sequence number `ORD-2026-00001`.
2. `test_confirm_outward_order`: Verifies quantities are locked; transitions to `CONFIRMED`.
3. `test_customer_ownership_isolation`: Customer X cannot view, list, or submit orders for Customer Y within the same organization.
4. `test_customer_auto_binding`: Creating an order as a `CUSTOMER` ignores payload `customer_id` and binds to authenticated customer record.
5. `test_cancel_order_with_zero_dispatches`: Successful order cancellation when no active dispatches exist.
6. `test_cancel_order_blocked_when_dispatches_active`: Order cancellation rejected with HTTP 400 if active dispatches exist.

### Area 2: Pick Allocation & Available-to-Pick Logic (Scenarios 7–13)
7. `test_fifo_auto_allocation`: Verifies oldest active batches are allocated first (`received_date ASC, created_at ASC`).
8. `test_manual_batch_selection`: When order line specifies `batch_id`, allocation strictly allocates from that batch.
9. `test_allocation_exceeding_available_to_pick_blocked`: Allocation rejected with HTTP 409 Conflict if requested quantity exceeds $\text{AvailableToPick}$.
10. `test_allocation_rejects_quarantine_damaged_depleted`: Allocation strictly excludes non-`ACTIVE` batches.
11. `test_multi_slot_multi_batch_allocation`: Order line split across multiple slots and batches creates distinct dispatch items.
12. `test_cross_warehouse_dispatch_blocked`: Dispatch rejected with HTTP 400 if slot does not belong to dispatch warehouse.
13. `test_unit_mismatch_blocked`: Allocation rejected with HTTP 400 if requested unit differs from batch unit.

### Area 3: Pick Execution & Short-Pick Reservation Release (Scenarios 14–18)
14. `test_generate_structured_pick_sheet`: Retrieves pick instructions ordered by chamber, floor, and slot code.
15. `test_confirm_pick_exact_match`: Confirming exact pick (`picked == allocated`) transitions status to `PICKED`.
16. `test_short_pick_reservation_release`: Allocated 100, picked 85 $\rightarrow$ exactly 85 remains reserved, 15 unpicked bags immediately released to $\text{AvailableToPick}$.
17. `test_short_pick_unpicked_available_to_other_dispatch`: A second dispatch can immediately allocate the 15 freed bags.
18. `test_over_pick_rejected`: Submitting `picked_quantity > allocated_quantity` rejected with HTTP 400.

### Area 4: Dispatch Authorization & Stock Movement Ledger (Scenarios 19–26)
19. `test_authorize_dispatch_atomic_stock_drop`: Decrements `BatchLocation.current_quantity` and `InventoryBatch.current_quantity`.
20. `test_authorize_dispatch_outward_movement_appended`: Writes immutable `StockMovement` (type `OUTWARD`, `dest_slot_id = NULL`).
21. `test_authorize_dispatch_asserts_authoritative_invariant`: Asserts `InventoryBatch.current_quantity == sum(locations)`.
22. `test_authorize_dispatch_auto_depleted_transition`: Batch current quantity reaching 0.00 transitions to `DEPLETED` with status log.
23. `test_authorize_dispatch_order_fulfillment_transition`: Order line `dispatched_quantity` updated; order transitions to `PARTIALLY_DISPATCHED` or `COMPLETED`.
24. `test_duplicate_dispatch_authorization_blocked`: Calling authorize on already `DISPATCHED` shipment rejected with HTTP 400.
25. `test_authorize_dispatch_requires_logistics`: Rejects authorization if `vehicle_number` or `driver_name` is missing.
26. `test_authorize_dispatch_weighbridge_check`: Rejects authorization if `gross_weight < tare_weight`.

### Area 5: Gate Pass Issuance & Security Clearance (Scenarios 27–30)
27. `test_gate_pass_issued_on_dispatch_authorization`: Gate pass created in `ISSUED` status with unique sequential `GP-YYYY-XXXXX`.
28. `test_record_security_gate_exit`: Security guard records exit $\rightarrow$ `GatePass.status = DEPARTED` with `departed_at`.
29. `test_departed_gate_pass_immutable`: Calling cancel or modify on departed gate pass is rejected with HTTP 400.
30. `test_customer_forbidden_from_gate_passes`: `CUSTOMER` role blocked with HTTP 403.

### Area 6: Item-Level Partial Return-to-Stock & Quality Lineage (Scenarios 31–38)
31. `test_cancel_draft_dispatch_releases_reservations`: Cancelling `DRAFT` or `PICKED` dispatch drops all reservations with zero stock change.
32. `test_partial_return_followed_by_second_return`: Item dispatched with 100 bags $\rightarrow$ Return 40 $\rightarrow$ Remaining returnable is 60 $\rightarrow$ Return 60 $\rightarrow$ Remaining returnable is 0; dispatch transitions from `PARTIALLY_RETURNED` to `RETURNED_TO_STOCK`.
33. `test_cumulative_over_return_rejected`: Attempting to return more than remaining unreturned dispatched quantity fails with HTTP 400.
34. `test_good_condition_return_restores_original_batch`: Returning produce under `GOOD` condition reactivates depleted batch to `ACTIVE` and restores physical inventory.
35. `test_quarantine_return_creates_sub_batch_with_lineage`: Returning produce under `QUARANTINE` condition creates a child sub-batch with `parent_batch_id`; `StockMovement.batch_id` records sub-batch ID; parent batch remains active and uncontaminated.
36. `test_damaged_return_creates_damaged_sub_batch`: Returning produce under `DAMAGED` condition creates child sub-batch; excluded from Available-to-Pick.
37. `test_return_to_stock_blocked_after_departure`: Return-to-stock rejected with HTTP 400 if `GatePass.status == DEPARTED`.
38. `test_return_destination_capacity_exceeded_blocked`: Return rejected with HTTP 409 Conflict if target slot lacks available capacity.

### Area 7: Live PostgreSQL 16 Concurrency Tests (Scenarios 39–44)
39. `test_concurrency_safe_document_sequences`: 10 parallel coroutines generating numbers receive strictly sequential, unique numbers without collision.
40. `test_concurrent_dispatches_competing_available_to_pick`: 2 concurrent dispatches attempting to allocate 70 bags from a 100-bag slot $\rightarrow$ exactly one succeeds (201 Created), second fails with 409 Conflict under row locks.
41. `test_concurrent_short_pick_and_reallocation`: Picker confirms short-pick while competing worker allocates freed stock $\rightarrow$ both commit cleanly without over-allocation.
42. `test_concurrent_inward_and_outward_same_slot`: Inward GRN receipt and Outward dispatch executing simultaneously on same slot execute serially without deadlock.
43. `test_concurrent_internal_transfer_and_outward_dispatch`: Simultaneous transfer and dispatch execute serially with zero inventory balance corruption.
44. `test_atomic_rollback_on_authorization_failure`: Mid-transaction database failure during dispatch authorization cleanly rolls back all tables (zero orphan stock movements, zero inventory drift).

---

## 7. Explicitly Deferred Functionality (Scope Fence)

1. **Deferred: Post-Departure Customer Returns:** Once a truck departs the gate (`GatePass.status = DEPARTED`), customer returns cannot be handled by cancelling a gate pass. They require an inward receiving inspection process (Return GRN) and are explicitly deferred to Phase 3.
2. **Deferred: Digital Recipient Proof of Delivery (POD):** Remote receiver mobile app sign-off and GPS proof of delivery are deferred to Phase 3.
3. **Deferred: Carrier Marketplace & Billing Invoicing:** Freight bidding, carrier settlement, and billing integration are deferred to subsequent phases.

---

## 8. Final Architecture Gate — Three Corrections

### 8.1 Correction 1: Safe CUSTOMER User Migration Backfill
- **Final Business Rule:** Existing `CUSTOMER` users must only be linked to a `Customer` record within the identical organization when an exact normalized email match exists uniquely. Automated guessing of customer ownership (including `LIMIT 1` tenant fallbacks) is strictly prohibited. Unmapped customer accounts abort the migration.
- **Database/Model Implications:** `users.customer_id` is added as nullable, composite FK `(organization_id, customer_id) -> customers(organization_id, id)` with `ON DELETE RESTRICT`, and check constraint `(role != 'CUSTOMER') OR (customer_id IS NOT NULL)`.
- **Transaction & Locking Behavior:** Pre-flight query in `upgrade()` audits unmapped customer rows. If unmapped rows exist after deterministic email matching, migration raises a `RuntimeError` and aborts transactionally before creating constraints.
- **API Validation:** `current_user.customer_id` is strictly enforced for all customer-scoped operations.
- **Test Coverage:** Covered by migration upgrade/downgrade tests and pre-flight validation tests.
- **Remaining Limitations:** Unmapped test accounts created in prior test runs must be cleaned up via `scripts/cleanup_test_customer_users.py` prior to running migration.

### 8.2 Correction 2: Unit-Safe Return and Gate Pass Accounting
- **Final Business Rule:** Dispatches operate in a uniform produce `CapacityUnit`. Every return records its unit, which must match the source dispatch item. Full return is evaluated per item ($\text{remaining\_returnable} == 0$), never by summing across mixed units. Gate pass quantities amend within the uniform unit.
- **Database/Model Implications:** Added `unit` to `outward_dispatches` and `outward_dispatch_returns`, with check constraints enforcing unit matching.
- **Transaction & Locking Behavior:** Returns recalculate remaining returnable quantity per item under row locks.
- **API Validation:** Item unit mismatch or cumulative over-return fails with HTTP 400 Bad Request.
- **Test Coverage:** Tested via Scenarios 13, 32, 33.
- **Remaining Limitations:** A customer order requesting multiple lines with different packaging types (e.g. BAGS and CRATES) must be dispatched as two separate dispatches/trucks.

### 8.3 Correction 3: Explicit Inventory Batch Lineage for Returned Produce
- **Final Business Rule:** Produce returned under `GOOD` condition restores the original batch. Produce returned under `QUARANTINE` or `DAMAGED` condition when parent batch is active creates a child sub-batch with explicit `parent_batch_id` lineage. `StockMovement.batch_id` records the actual receiving batch.
- **Database/Model Implications:** Added `parent_batch_id` to `inventory_batches`. Added `original_batch_id` and `receiving_batch_id` to `outward_dispatch_returns`.
- **Transaction & Locking Behavior:** Locks `StorageSlot` $\rightarrow$ `BatchLocation` $\rightarrow$ `InventoryBatch` (original). Sub-batches are newly inserted inside the transaction (zero lock-inversion risk).
- **API Validation:** Mandatory return condition (`GOOD`, `QUARANTINE`, `DAMAGED`) and destination slot validation.
- **Test Coverage:** Tested via Scenarios 34, 35, 36.
- **Remaining Limitations:** Laboratory clearance of quarantined sub-batches requires Phase 2E status transition APIs.

---

## 9. Final Implementation Readiness Verdict

**Verdict:** **APPROVED FOR IMPLEMENTATION (PHASE 2F READY)**

All three final review corrections are fully resolved, mutually consistent, and documented in [`docs/PHASE_2F_AUDIT.md`](file:///d:/ColdChain360/docs/PHASE_2F_AUDIT.md):
1. **Safe CUSTOMER migration backfill:** Prohibits automated guessing (`LIMIT 1`), enforces deterministic email matching, and aborts safely if unmapped accounts exist.
2. **Unit-safe return and gate pass accounting:** Enforces uniform dispatch units, per-item returnability tracking, and itemized gate pass tally semantics.
3. **Explicit batch lineage:** Models `parent_batch_id` on sub-batches, records `receiving_batch_id` on `StockMovement` and return records, preserves active stock purity, and adheres strictly to the 3-level lock hierarchy without lock inversion.
