# Business Workflows & State Machines — ColdChain360

**Version:** 1.0.0-MVP  
**Status:** Implementation-Ready  
**Document:** `docs/BUSINESS_WORKFLOWS.md`  

---

## 1. High-Level Operations Overview

ColdChain360 models the complete lifecycle of cold storage operations, ensuring every physical truck arrival, weighbridge measurement, and stock movement is backed by an auditable digital state transition.

```mermaid
flowchart TD
    A["Customer Advance Booking"] -->|Soft Reservation| B["Pending Booking (Capacity Soft Hold)"]
    B --> C["Truck Gate-In & Gross Weighbridge"]
    C --> D["Physical Inspection & Tally (Bags & Quality)"]
    D --> E["Tare Weighbridge & Net Weight Calculation"]
    E --> F["Goods Receipt Note (GRN) Approved"]
    F -->|System Batch Created| G["Batch Putaway to Storage Slot"]
    G -->|Stock Movement: INWARD| H["Active Cold Storage Inventory"]
    H -->|Optional Internal Transfer| I["Slot-to-Slot Relocation"]
    H --> J["Customer Dispatch Request"]
    J --> K["Outward Order Approval & Slot Picking"]
    K --> L["Exit Gross/Tare Weighbridge Verification"]
    L -->|Stock Movement: OUTWARD| M["Gate Pass Issued & Stock Deducted"]
    M --> N["Slot Capacity Released to Available"]
```

---

## 2. Detailed Business Workflows

### 2.1 Workflow 1: Warehouse & Master Structure Onboarding
Enables an Organization Owner or Warehouse Manager to rapidly initialize physical warehouse topology.

```mermaid
sequenceDiagram
    autonumber
    actor Mgr as Warehouse Manager
    participant UI as Frontend App
    participant API as FastAPI Backend
    participant DB as PostgreSQL

    Mgr->>UI: Open "Master Setup / Fast Generator"
    Mgr->>UI: Enter Chamber Name, Rated Bag Capacity, Floor Count (F), Slots per Floor (S), Default Slot Capacity
    UI->>API: POST /api/v1/masters/chambers/generate
    Note over API: Start Atomic Transaction
    API->>DB: Check Chamber Name Uniqueness within Tenant
    API->>DB: INSERT INTO chambers
    loop For each Floor (1 to F)
        API->>DB: INSERT INTO floors
        loop For each Slot (1 to S)
            API->>DB: INSERT INTO slots (status='AVAILABLE', capacity_bags=C)
        end
    end
    API->>DB: Commit Transaction
    API-->>UI: 201 Created (Chamber hierarchy instantiated)
    UI-->>Mgr: Display visual grid of created slots
```

#### Deletion & Decommission Safety Rules:
- An attempt to delete a Chamber, Floor, or Slot triggers a referential audit.
- If any Slot in the branch has active `batch_locations` with `allocated_bags > 0` or pending `bookings`, the API rejects the request with HTTP `409 Conflict` (`ACTIVE_INVENTORY_PRESENT`).
- To decommission damaged or quarantined units, the manager toggles status to `MAINTENANCE` or `INACTIVE`, which removes the slot from booking allocation without deleting historical records.

---

### 2.2 Workflow 2: Booking & Advance Capacity Reservation
Replaces the legacy error where booking created fictitious stock. A booking in ColdChain360 creates a **capacity reservation**, not physical inventory.

```mermaid
sequenceDiagram
    autonumber
    actor Cust as Customer / Clerk
    participant UI as Web Console
    participant API as FastAPI Backend
    participant DB as PostgreSQL

    Cust->>UI: Fill Booking Form (Customer, Variety, Est. Bags, Arrival Date, Preferred Chamber/Slot)
    UI->>API: POST /api/v1/bookings
    API->>DB: SELECT slot FOR UPDATE WHERE id = slot_id
    Note over API,DB: Check slot availability and existing overlapping bookings
    alt Slot is Available & Capacity >= Est. Bags
        API->>DB: INSERT INTO bookings (status='CONFIRMED', reservation_expiry)
        API->>DB: UPDATE slots SET status='RESERVED' (if exclusive) or soft-decrement available capacity
        API-->>UI: 201 Created (Booking Reference # Generated, e.g., BK-2026-0089)
    else Slot Occupied or Over-Capacity
        API-->>UI: 422 Unprocessable Entity ("Selected location lacks required capacity")
    end
```

---

### 2.3 Workflow 3: Gate-In, Weighbridge & Goods Receiving (GRN)
Strictly separates physical receiving from bookings and integrates the weighbridge gross-tare-net calculation.

```mermaid
sequenceDiagram
    autonumber
    actor Driver as Truck Driver
    actor Scale as Weighbridge Operator
    actor Tally as Dock Tally Clerk
    participant UI as Dock Terminal
    participant API as FastAPI Backend
    participant DB as PostgreSQL

    Driver->>Scale: Truck arrives at Cold Storage Gate
    Scale->>UI: Enter Vehicle Reg #, Weight Receipt #, Customer, Booking Ref (Optional)
    Scale->>UI: Record Gross Weight (e.g. 18,450 kg)
    Driver->>Tally: Truck moves to Unloading Dock
    Tally->>UI: Perform Bag Count & Grading (Full Size: 220, Mini: 80, Marko: "K-PUNJAB")
    Driver->>Scale: Empty truck returns to Weighbridge
    Scale->>UI: Record Tare (Empty) Weight (e.g. 5,200 kg)
    UI->>UI: Auto-calculate Net Weight (18,450 - 5,200 = 13,250 kg)
    Scale->>UI: Confirm Inward Goods Receipt
    UI->>API: POST /api/v1/goods-receipts
    Note over API: Execute Atomic Inward Transaction
    API->>DB: INSERT INTO goods_receipts (gross, tare, net, total_bags)
    API->>DB: Generate Unique Batch: BAT-2026-XXXXX
    API->>DB: INSERT INTO batches (batch_number, current_bags=300, net_weight=13250)
    API->>DB: INSERT INTO batch_locations (batch_id, slot_id, allocated_bags=300)
    API->>DB: INSERT INTO stock_movements (type='INWARD', qty=300, net_wt=13250)
    API->>DB: UPDATE slots SET status='OCCUPIED'
    opt If linked to Booking
        API->>DB: UPDATE bookings SET status='COMPLETED'
    end
    API->>DB: Commit Transaction
    API-->>UI: 201 Created (GRN & Batch Slip ready to print)
    UI-->>Scale: Print Official Inward Receipt for Customer/Driver
```

---

### 2.4 Workflow 4: Internal Putaway & Slot-to-Slot Transfer
Enables warehouse staff to reorganize chambers or consolidate stock without losing batch identity.

```mermaid
sequenceDiagram
    autonumber
    actor Staff as Warehouse Staff
    participant UI as Mobile/Tablet UI
    participant API as FastAPI Backend
    participant DB as PostgreSQL

    Staff->>UI: Select Source Slot (e.g., C1-F1-S05) & Target Batch
    Staff->>UI: Specify Quantity to Move (e.g., 50 bags) & Destination Slot (e.g., C1-F2-S12)
    UI->>API: POST /api/v1/inventory/transfers
    Note over API: Atomic Transaction with Row Locks
    API->>DB: SELECT source_slot, dest_slot FOR UPDATE
    API->>DB: Validate Source has >= 50 bags of Batch
    API->>DB: Validate Dest has capacity for 50 bags
    API->>DB: Decrement batch_locations at Source Slot
    API->>DB: Increment/Insert batch_locations at Dest Slot
    API->>DB: INSERT INTO stock_movements (type='TRANSFER', src=S05, dst=S12, qty=50)
    API->>DB: Recompute Status for Source & Destination Slots
    API->>DB: Commit Transaction
    API-->>UI: 200 OK (Transfer Logged)
    UI-->>Staff: Visual matrix reflects new slot distribution
```

---

### 2.5 Workflow 5: Stock Outward, Dispatch Order & Slot Release
Eliminates arbitrary stock deletions by implementing a verified delivery order workflow.

```mermaid
sequenceDiagram
    autonumber
    actor Cust as Customer / Buyer
    actor Mgr as Warehouse Manager
    actor Staff as Dock Dispatcher
    participant UI as Web App
    participant API as FastAPI Backend
    participant DB as PostgreSQL

    Cust->>Mgr: Request stock withdrawal (Variety, Bags to release)
    Mgr->>UI: Create Dispatch Order (Customer, Select Active Batch, Enter Bags)
    UI->>API: POST /api/v1/dispatches
    API->>DB: Check Batch Current Balance >= Requested Bags
    API->>DB: INSERT INTO dispatch_orders (status='APPROVED')
    API-->>UI: Dispatch Order Created (DO-2026-0045)
    Staff->>UI: Select DO-2026-0045 & Initiate Loading
    Staff->>UI: Pick designated bags from Slot
    Staff->>UI: Enter Exit Vehicle Reg #, Gross Weight, Tare Weight
    Staff->>UI: Confirm Final Dispatch Release
    UI->>API: POST /api/v1/dispatches/{id}/complete
    Note over API: Atomic Outward Transaction
    API->>DB: SELECT batch, slot FOR UPDATE
    API->>DB: UPDATE batches SET current_bags = current_bags - qty
    API->>DB: UPDATE batch_locations SET allocated_bags = allocated_bags - qty
    API->>DB: INSERT INTO stock_movements (type='OUTWARD', qty=qty, dest=NULL)
    alt Remaining bags in Slot == 0
        API->>DB: UPDATE slots SET status='AVAILABLE'
    else Remaining bags > 0
        API->>DB: UPDATE slots SET status='PARTIAL'
    end
    API->>DB: UPDATE dispatch_orders SET status='DISPATCHED'
    API->>DB: Commit Transaction
    API-->>UI: 200 OK (Gate Pass Released)
    UI-->>Staff: Print Delivery Gate Pass for Truck Exit
```

---

### 2.6 Workflow 6: Stock Adjustment & Inventory Audit
Handles shrinkage, natural dehydration weight loss, or physical audit discrepancies under strict manager permissions.

```mermaid
sequenceDiagram
    autonumber
    actor Mgr as Warehouse Manager
    participant UI as Management Screen
    participant API as FastAPI Backend
    participant DB as PostgreSQL

    Mgr->>UI: Initiate Stock Audit on Batch BAT-2026-0012
    Mgr->>UI: Enter Physical Count (e.g., Book: 200 bags, Physical: 198 bags, Diff: -2 bags)
    Mgr->>UI: Select Reason Code: "STORAGE_SHRINKAGE / DRYING_LOSS" + Mandatory Note
    UI->>API: POST /api/v1/inventory/adjustments
    Note over API: Manager Role Required (RBAC Enforced)
    API->>DB: SELECT batch FOR UPDATE
    API->>DB: UPDATE batches SET current_bags = current_bags + (-2)
    API->>DB: UPDATE batch_locations SET allocated_bags = allocated_bags + (-2)
    API->>DB: INSERT INTO stock_movements (type='ADJUSTMENT', qty=-2, reason="DRYING_LOSS", user_id=mgr_id)
    API->>DB: Commit Transaction
    API-->>UI: 200 OK (Adjustment Posted to Ledger)
```

---

## 3. State Transition Models

### 3.1 Booking Lifecycle State Machine

```mermaid
stateDiagram-v2
    [*] --> DRAFT: Customer draft created
    DRAFT --> CONFIRMED: Manager approves / Slot capacity reserved
    DRAFT --> CANCELLED: Abandoned by customer
    CONFIRMED --> PARTIALLY_RECEIVED: First truck arrives & partial GRN created
    CONFIRMED --> COMPLETED: Goods fully received via GRN
    CONFIRMED --> CANCELLED: Cancelled before arrival (Slot released)
    PARTIALLY_RECEIVED --> COMPLETED: Final delivery received
    COMPLETED --> [*]
    CANCELLED --> [*]
```

### 3.2 Goods Receipt Note (GRN) Lifecycle State Machine

```mermaid
stateDiagram-v2
    [*] --> GATE_IN: Truck entered gate, Gross weight recorded
    GATE_IN --> UNLOADING: Goods offloaded to dock, physical tally taken
    UNLOADING --> WEIGHED_TARE: Truck tared, Net weight verified
    WEIGHED_TARE --> APPROVED: Manager signs off, Batch created, Putaway executed
    GATE_IN --> REJECTED: Pest infestation, spoiled produce, or rejected load
    APPROVED --> [*]
    REJECTED --> [*]
```

### 3.3 Storage Slot Capacity & Status State Machine

```mermaid
stateDiagram-v2
    [*] --> AVAILABLE: Slot generated (0% Occupancy)
    AVAILABLE --> RESERVED: Advance booking soft hold placed
    RESERVED --> OCCUPIED: GRN putaway fills slot (100% rated capacity)
    RESERVED --> PARTIALLY_OCCUPIED: GRN putaway fills slot (<100% capacity)
    RESERVED --> AVAILABLE: Booking cancelled or reservation expired
    AVAILABLE --> OCCUPIED: Direct GRN putaway fills slot
    AVAILABLE --> PARTIALLY_OCCUPIED: Direct GRN putaway fills slot
    PARTIALLY_OCCUPIED --> OCCUPIED: Additional batch putaway tops off slot
    OCCUPIED --> PARTIALLY_OCCUPIED: Partial dispatch order releases bags
    PARTIALLY_OCCUPIED --> AVAILABLE: Final dispatch order releases all bags
    AVAILABLE --> MAINTENANCE: Slot cordoned off for repairs/sanitization
    MAINTENANCE --> AVAILABLE: Repairs complete and inspection signed off
```

### 3.4 Batch Lifecycle State Machine

```mermaid
stateDiagram-v2
    [*] --> ACTIVE: Created on GRN approval (initial_bags = current_bags)
    ACTIVE --> ACTIVE: Internal transfers / partial outward dispatches
    ACTIVE --> DEPLETED: All bags dispatched (current_bags == 0)
    ACTIVE --> QUARANTINED: Quality or temperature defect flagged
    QUARANTINED --> ACTIVE: Quality clearance after inspection
    QUARANTINED --> CONDEMNED: Spoilage confirmed, written off via adjustment
    DEPLETED --> [*]
    CONDEMNED --> [*]
```

