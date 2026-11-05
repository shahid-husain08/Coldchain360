# Product Requirements Document (PRD) — ColdChain360

**Version:** 1.0.0-MVP  
**Status:** Implementation-Ready  
**Author:** Senior SaaS Product Architect & Business Analyst  
**Date:** March 2026  
**Target Platform:** Multi-Tenant Cold Storage Management SaaS  

---

## 1. Executive Summary & Vision

### 1.1 Product Vision
**ColdChain360** is a modern, cloud-native, multi-tenant Cold Storage Management Software-as-a-Service (SaaS). It transforms legacy single-warehouse PHP/MySQL operational practices into an auditable, high-performance, and batch-accurate platform.

ColdChain360 enables cold storage facility operators, warehouse managers, dock staff, and agricultural/perishable goods producers to optimize chamber occupancy, eliminate stock loss, record precision weighbridge readings, and guarantee traceability from initial booking through gate-in, grading, batch putaway, and dispatch.

### 1.2 Core Value Proposition
- **Rapid Multi-Facility Onboarding:** Templated chamber, floor, and slot generator configured in minutes.
- **Strict Decoupling of Bookings vs. Inventory:** Bookings reserve capacity; goods receipts commit inventory only upon physical physical verification.
- **Batch-Level Traceability:** Every stored unit is tagged with batch/lot attributes, variety/grading marks, weighbridge gross/tare/net metrics, and slot locations.
- **Immutable Stock Ledger:** Zero unrecorded updates. Every inward, outward, transfer, and adjustment writes an auditable transaction record.
- **Multi-Tenant Security:** Built from day one for SaaS isolation with granular Role-Based Access Control (RBAC).

---

## 2. Target Users & Personas

| Role | Persona | Key Responsibilities & Goals | Primary Interfaces |
| :--- | :--- | :--- | :--- |
| **Organization Owner** | *SaaS Tenant Executive / Owner* | Manages facility subscriptions, oversees multi-facility operations, reviews tenant-wide revenue, storage utilization, and compliance. | Admin Console, Multi-Warehouse Dashboard, Tenant Billing & Settings |
| **Warehouse Manager** | *Facility Operational Head* | Oversees daily gate-in, chamber allocations, floor capacities, slot maintenance, booking confirmations, and customer relations. | Interactive Chamber Visualizer, Booking Board, Inventory Ledger, Reports |
| **Staff Member** | *Tally Clerk / Dock Operator / Weighbridge Operator* | Enters vehicle weighbridge slips (gross/tare), conducts gate-in tallies, records crate/bag counts, executes putaway into slots, and performs physical dispatches. | Mobile/Tablet Dock Terminal, Rapid Gate-In Screen, Inward/Outward Execution |
| **Customer** | *Farmer, Producer, or Produce Trader* | Requests slot allocations, views status of stored produce (batches, bags, net weight, storage duration), and tracks withdrawal slips. | Customer Self-Service Portal (Read-only view of their own stock and booking requests) |

---

## 3. Legacy Codebase Audit & Problem Analysis

An exhaustive inspection of the existing PHP/MySQL implementation (`cold_storage`) identified key business workflows to preserve alongside critical architectural vulnerabilities that must be resolved in ColdChain360.

### 3.1 Features Worth Preserving
1. **Interactive Visual Chamber/Floor/Slot Grid:**
   The UI pattern allowing operators to view a chamber, select a floor, visualize occupancy percentages, and see color-coded slot blocks (Available, Occupied, Maintenance) provides intuitive spatial awareness.
2. **Weighbridge Gross-Tare-Net Integration:**
   Capturing vehicle registration, weight receipt numbers, gross weight, tare (empty vehicle) weight, and auto-calculating net weight directly with bag counts reflects real-world agricultural dock workflows.
3. **Produce Sizing & Grading Breakdown:**
   Categorizing bag counts by grade (e.g., Full Size, Mini Size, Seed/Table grade, Marko/stencil tags) is essential for farmers and cold storage operators.
4. **Fast Master Structure Generator:**
   The generator concept from `settings.php` that builds an entire chamber hierarchy (Chamber -> $N$ Floors -> $M$ Slots with default capacities) in a single transaction saves hours of manual entry.

### 3.2 Critical Vulnerabilities in Legacy System
1. **Coupling Booking Directly to Inventory:**
   In legacy `includes/apis/bookings/create.php`, submitting a booking immediately increments inventory in the `stock` table. A booking is merely an intent or reservation; stock was being created before trucks ever arrived at the gate.
2. **Missing Goods Receiving (GRN) & Dispatch Workflows:**
   There was no concept of an Inward Goods Receipt Note (GRN) or an Outward Dispatch Order. Stock removal was handled either by cancelling a booking (which picked an arbitrary stock record via `ORDER BY created_at DESC LIMIT 1`) or wiping out an entire variety with `DELETE FROM stock WHERE variety = ?`.
3. **No Batch or Lot Tracking:**
   Inventory was stored only as aggregate bag counters `(variety, seed, bags, type)`. It was impossible to know which customer owned which batch, when it arrived, or which specific slots held which batch.
4. **No Transaction Ledger / Movement History:**
   Stock changes directly mutated counter columns with zero audit trail. If numbers drifted, there was no way to determine who changed what, when, or why.
5. **Destructive Master Deletions:**
   Deleting a slot or chamber in `delete_slot.php` or `generate.php` dropped database rows without verifying if active bookings or stored inventory resided there, leading to orphan records.
6. **No Foreign Keys or Multi-Tenancy:**
   All tables used raw string matching (e.g., `floors.chamber_name VARCHAR(100)` matched to `chambers.name`). All endpoints were unauthenticated and single-tenant.

---

## 4. Fundamental Business Rules

1. **Rule 1: Booking != Inventory Commitment**  
   A Booking reserves storage capacity (soft hold). Inventory is only credited upon physical Gate-In verification and completion of an approved Goods Receipt Note (GRN).
2. **Rule 2: Batch-Level Granularity**  
   Every unit of stored produce belongs to a globally unique `Batch` identifying Tenant, Customer, Commodity/Variety, Packaging Type, Inward Date, and Quality Grade.
3. **Rule 3: Immutable Movement Ledger**  
   Inventory balances cannot be directly updated. Every balance change requires an immutable `StockMovement` entry (`INWARD`, `OUTWARD`, `INTERNAL_TRANSFER`, `ADJUSTMENT`) with an actor ID and timestamp.
4. **Rule 4: Non-Negative Capacity Guarantee**  
   A slot's allocated or occupied capacity must never exceed its maximum rated capacity. Available capacity must never evaluate to $< 0$.
5. **Rule 5: Referential Deletion Guard**  
   Any Chamber, Floor, or Slot with active bookings, allocated reservations, or non-zero stock balances cannot be hard-deleted. Only decommissioned soft-status (`INACTIVE` / `MAINTENANCE`) is permitted.
6. **Rule 6: Multi-Tenant & Strict Role Isolation**  
   Every query is tenant-scoped by `tenant_id`. Customers may only view their own inventory and bookings; staff operate within assigned facilities.

---

## 5. Functional Requirements (MVP Modules)

### 5.1 Module 1: Multi-Tenancy, Authentication & RBAC
- **FR-1.1:** Secure JWT-based authentication with refresh token rotation and argon2/bcrypt password hashing.
- **FR-1.2:** Multi-tenant data segregation: Every core table contains `tenant_id` enforced at the SQLAlchemy session / query filter layer.
- **FR-1.3:** Role-Based Access Control enforcing four standard roles:
  - `OWNER`: Full administrative control across all tenant warehouses.
  - `WAREHOUSE_MANAGER`: Facility management, slot configuration, booking approval, customer management.
  - `STAFF`: Weighbridge entry, goods receipt confirmation, putaway, dispatch execution.
  - `CUSTOMER`: Read-only access to customer's own bookings, stock balances, and dispatch slips.
- **FR-1.4:** User profile and organization settings management.

### 5.2 Module 2: Warehouse, Chamber, Floor & Slot Master
- **FR-2.1:** Hierarchical physical structure: `Warehouse` $\rightarrow$ `Chamber` $\rightarrow$ `Floor` $\rightarrow$ `Slot`.
- **FR-2.2:** Master Structure Quick Generator: Wizard to generate Chambers with $N$ Floors and $M$ Slots specifying standard dimensions and rated bag/weight capacity.
- **FR-2.3:** Slot states: `AVAILABLE`, `PARTIALLY_OCCUPIED`, `OCCUPIED`, `RESERVED`, `MAINTENANCE`, `INACTIVE`.
- **FR-2.4:** Safe modification rules: Deletion blocked if active inventory or pending bookings exist on any child node.

### 5.3 Module 3: Customer Management
- **FR-3.1:** Customer directory with Business/Farmer Name, Contact Person, Phone, Email, National ID/Tax ID, Billing Address, and Status (`ACTIVE`, `SUSPENDED`).
- **FR-3.2:** Customer ledger view displaying all historical bookings, current active batches, total bags in storage, and dispatch history.

### 5.4 Module 4: Booking & Reservation Management
- **FR-4.1:** Advance booking creation capturing Customer, Target Warehouse/Chamber/Floor/Slot, Expected Arrival Date, Commodity/Variety, Estimated Bags, and Notes.
- **FR-4.2:** Slot soft-reservation mechanism preventing conflicting bookings on the same storage location for overlapping windows.
- **FR-4.3:** Booking lifecycle management: `DRAFT` $\rightarrow$ `CONFIRMED` $\rightarrow$ `PARTIALLY_RECEIVED` $\rightarrow$ `COMPLETED` $\rightarrow$ `CANCELLED`.
- **FR-4.4:** Cancellation releases soft-reserved capacity immediately without affecting inventory balances.

### 5.5 Module 5: Goods Receiving & Inward (GRN)
- **FR-5.1:** Gate-In & Weighbridge record: Captures Inward Slip #, Vehicle Registration #, Driver Name/Phone, Gross Weight, Tare Weight, and auto-calculates Net Weight.
- **FR-5.2:** Physical tally verification: Counts bags by grade (e.g. Full Size, Mini Size, Seed/Marko) and links to an optional Booking ID.
- **FR-5.3:** Batch Generation: Generates a system-unique `Batch Number` (e.g., `BAT-2026-00142`) encapsulating ownership, inward timestamp, and produce variety.
- **FR-5.4:** Inward Completion (GRN): Atomically creates the `Batch`, registers the initial `StockMovement` (type `INWARD`), and updates target Slot capacity to `OCCUPIED` or `PARTIALLY_OCCUPIED`.

### 5.6 Module 6: Batch Inventory & Slot Putaway
- **FR-6.1:** Real-time stock visibility by Batch, Customer, Commodity/Variety, Chamber, and Slot.
- **FR-6.2:** Internal Transfer: Capability to move a batch (or portion of a batch) from Slot A to Slot B within a chamber or across floors, writing an auditable `TRANSFER` stock movement.
- **FR-6.3:** Stock Adjustment: Authorized adjustment (Manager role only) for shrinkage, drying loss, or tally correction with mandatory reason codes.

### 5.7 Module 7: Stock Outward & Dispatch
- **FR-7.1:** Outward Dispatch Order creation: Selection of Customer, Batch, specific Slot, requested quantity (bags) and gross/tare weighbridge release check.
- **FR-7.2:** Inventory reduction: Atomically decrements batch balance, posts `OUTWARD` stock movement, and updates Slot status (reverting to `AVAILABLE` if remaining slot balance equals 0).
- **FR-7.3:** Dispatch Gate Pass / Outward Delivery Note generation with printable receipt.

### 5.8 Module 8: Dashboard & Operational Reports
- **FR-8.1:** Interactive Visual Matrix: Real-time visual chamber floor map with color-coded slots, occupancy percentage gauges, and slot inspect drawers.
- **FR-8.2:** Key Operational Metrics: Total Bags Stored, Available vs. Occupied Capacity %, Today's Inward vs. Outward, Active Customers, Pending Bookings.
- **FR-8.3:** Standard Reports:
  - Date-Wise Inward / Outward Report
  - Customer-Wise Stock Holding Report
  - Chamber & Floor Utilization Report
  - Batch Expiry & Aging Summary Report
- **FR-8.4:** Data export in CSV and print-optimized PDF formats.

---

## 6. Non-Functional Requirements (NFRs)

### 6.1 Performance
- **NFR-1.1 Response Times:** API p95 response time $< 200\text{ ms}$ for standard CRUD operations; $< 500\text{ ms}$ for visual floor matrix loading.
- **NFR-1.2 Client-Side Rendering:** Interactive slot grid must render up to 2,000 slots per chamber smoothly at 60 fps using virtualized rendering where needed.
- **NFR-1.3 Database Query Efficiency:** All tenant-scoped list views must support cursor or keyset/offset pagination with indexed foreign keys.

### 6.2 Security & Compliance
- **NFR-2.1 Transport Security:** All traffic encrypted in transit via TLS 1.3.
- **NFR-2.2 Authentication & Passwords:** Passwords hashed using bcrypt/argon2 with appropriate work factors.
- **NFR-2.3 API Protection:** Rate limiting on sensitive endpoints (login, password reset, structure generation) and CSRF protection.
- **NFR-2.4 Multi-Tenant Segregation:** Enforce hard tenant isolation in database queries to prevent horizontal privilege escalation.

### 6.3 Concurrency & Data Integrity
- **NFR-3.1 ACID Compliance:** All stock-altering workflows (Inward GRN, Outward Dispatch, Internal Putaway) execute inside isolated PostgreSQL transactions.
- **NFR-3.2 Race Condition Prevention:** Slot booking and stock deduction operations utilize pessimistic locking (`SELECT ... FOR UPDATE`) or optimistic version checks to prevent double-booking or negative inventory.
- **NFR-3.3 Referential Constraints:** Foreign keys strictly enforced with `ON DELETE RESTRICT` on historical financial, batch, and inventory records.

### 6.4 Maintainability & Developer Ergonomics
- **NFR-4.1 Clean Architecture:** Strict decoupling between API routers, service/domain layer, and data repositories.
- **NFR-4.2 Automated Migrations:** Schema changes versioned and executed cleanly using Alembic.
- **NFR-4.3 Containerization:** Complete environment orchestratable via Docker Compose for rapid onboarding and deployment.

---

## 7. Key System Risks & Mitigations

| Risk Domain | Risk Scenario | Architectural Mitigation |
| :--- | :--- | :--- |
| **Inventory Accuracy** | Bags added or removed without formal documentation, causing physical vs. book stock variance. | Strict transactional ledger model. No direct updates to quantity counters. Every delta requires an authenticated `StockMovement` row with type, quantity, user ID, and timestamp. |
| **Booking Conflicts** | Two operators assign the same slot to two different customers arriving on the same day. | Database-level unique constraints and pessimistic row locks (`SELECT FOR UPDATE`) on target slots during booking submission, coupled with real-time UI state updates. |
| **Premature Stock Entry** | Clerks enter bookings and mistakenly count them as available inventory. | Domain model separation: `Bookings` live in a reservation state machine. Inventory exists only in `Batches` and `StockMovements`. Bookings cannot be queried as available stock. |
| **Data Integrity Deletions** | Deleting a chamber or floor deletes associated slots, bookings, and customer records. | PostgreSQL foreign key constraints configured with `RESTRICT`. Service layer checks active slot inventory before allowing state changes to `INACTIVE`. |
| **Cross-Tenant Leakage** | A user from Tenant A crafts a request to inspect Tenant B's customers or inventory. | FastAPI dependency injection injects the authenticated `current_tenant_id` into every database repository query. Automated tenant isolation tests verify cross-tenant 403/404 responses. |

---

## 8. Summary of Product Success Metrics

1. **Zero Unaccounted Inventory Deltas:** 100% of physical stock movements match ledger transaction logs.
2. **Sub-Second Dock Turnaround:** Staff can complete a weighbridge gate-in and tally slip entry in under 90 seconds.
3. **Zero Slot Allocation Collisions:** Zero double-allocation incidents during peak harvest intake seasons.
4. **Instant Audit Compliance:** Generation of customer inventory balances and historical inward/outward slips in under 3 seconds.

