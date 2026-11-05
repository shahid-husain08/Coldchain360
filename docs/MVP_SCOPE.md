# MVP Scope & Technical Architecture Specification — ColdChain360

**Version:** 1.0.0-MVP  
**Status:** Implementation-Ready  
**Document:** `docs/MVP_SCOPE.md`  

---

## 1. Scope Strategy & Principles

### 1.1 Fast-to-Market MVP Philosophy
To replace the vulnerable PHP/MySQL legacy system without delay, ColdChain360 adheres to a focused, high-impact MVP scope:
- **Preserve Proven Operational Patterns:** Keep the visual chamber-floor-slot grid, weighbridge calculation flow, bag grading, and quick structure generator.
- **Fix Fundamental Architectural Flaws:** Implement multi-tenancy, batch tracking, immutable stock ledgers, separate bookings from goods receipt, and enforce non-negative capacities.
- **Omit Non-Essential Enterprise Complexity:** Defer multi-currency billing engines, IoT automated refrigeration telemetry, automated conveyor integration, and advanced AI forecasting to Post-MVP phases.

---

## 2. In-Scope vs. Out-of-Scope Matrix

| Domain | In-Scope for MVP (Phase 1) | Out-of-Scope (Post-MVP / Future Roadmap) |
| :--- | :--- | :--- |
| **Tenancy & Auth** | • Multi-tenant organization isolation (`tenant_id`)<br>• JWT Auth with access & refresh tokens<br>• 4 Core Roles: Owner, Manager, Staff, Customer<br>• User management & password resets | • SSO / SAML / OAuth2 social login<br>• Granular custom permission builders<br>• Tenant-specific custom domain white-labeling |
| **Master Data** | • Warehouse $\rightarrow$ Chamber $\rightarrow$ Floor $\rightarrow$ Slot hierarchy<br>• Bulk structure generator ($N$ floors, $M$ slots)<br>• Slot capacity limits (rated bags & weight)<br>• Slot maintenance & inactivation states | • 3D digital-twin warehouse visualization<br>• Dynamic slot re-dimensioning and CAD floorplans<br>• Multi-facility route optimization |
| **Customers** | • Customer profile & contact directory<br>• Customer status (Active / Inactive)<br>• Customer stock holding view & booking history | • Automated SMS/WhatsApp arrival alerts<br>• Customer billing, credit terms & invoicing<br>• Online payment gateway integration |
| **Bookings** | • Advance slot reservation with expected arrival<br>• Produce variety, estimated bags, and dates<br>• Booking approval / cancellation lifecycle<br>• Soft capacity reservation (no stock creation) | • Dynamic seasonal pricing engine<br>• Overbooking algorithms with predictive no-shows<br>• Customer self-service deposit checkout |
| **Goods Receiving (GRN)** | • Gate-in entry linked to optional booking<br>• Weighbridge Gross, Tare, and Net weight<br>• Bag count breakdown by grade (Full/Mini/Seed)<br>• System Batch generation & putaway to slot | • Automated license plate recognition (ALPR)<br>• Direct weighbridge hardware serial/COM integration<br>• Barcode/RFID scanner gun native mobile apps |
| **Inventory & Batch** | • Batch-level tracking (Batch #, Variety, Inward Date)<br>• Immutable `stock_movements` ledger<br>• Inter-slot transfers within warehouse<br>• Controlled manager inventory adjustments<br>• Strict non-negative inventory constraint | • Automated FIFO/FEFO expiration picking algorithms<br>• Temperature & humidity sensor IoT integration<br>• Spoilage prediction & continuous quality degradation models |
| **Dispatch / Outward** | • Outward dispatch order creation<br>• Batch selection & slot quantity deduction<br>• Weighbridge gross/tare exit verification<br>• Printable Dispatch Gate Pass & receipt | • Route planning & fleet dispatch integration<br>• Partial return / rejection gate-in workflows<br>• EDI integration with supermarket buyers |
| **Reports & Dashboard** | • Real-time visual chamber occupancy map<br>• Daily inward / outward tally summary<br>• Customer stock holding report<br>• Batch aging & expiry report<br>• CSV data export & browser print | • Executive BI dashboard with forecasting<br>• Automated scheduled email report dispatches<br>• Custom drag-and-drop report builders |

---

## 3. Target Technology Stack

```mermaid
flowchart TD
    subgraph Client["Frontend Client (SPA)"]
        UI["React 18 + TypeScript + Vite"]
        TW["Tailwind CSS + Headless UI / Lucide Icons"]
        RQ["TanStack Query (React Query) + Axios"]
        Router["React Router v6"]
    end

    subgraph Server["Backend API Service"]
        FastAPI["FastAPI (Python 3.11+)"]
        Pydantic["Pydantic v2 (Validation & Schemas)"]
        SQLA["SQLAlchemy 2.0 (Async ORM)"]
        Alembic["Alembic (Schema Migrations)"]
        Auth["JWT (python-jose) + Passlib (Argon2 / Bcrypt)"]
    end

    subgraph Storage["Data Tier"]
        PG[("PostgreSQL 16")]
    end

    UI -->|HTTPS / REST API| FastAPI
    FastAPI --> Pydantic
    FastAPI --> Auth
    FastAPI --> SQLA
    SQLA -->|Asyncpg Connection Pool| PG
    Alembic -.->|Database Migrations| PG
```

### 3.1 Technology Selection Rationale
- **FastAPI + Python 3.11+:** Exceptional developer velocity, native async support, automated OpenAPI docs, and strict typing via Pydantic v2.
- **SQLAlchemy 2.0 (Async) + Alembic:** Production-grade ORM with modern typed queries, async connection pooling (`asyncpg`), explicit unit-of-work transaction management, and rock-solid migration integrity.
- **PostgreSQL 16:** Industry standard for ACID guarantees, row-level locking (`SELECT FOR UPDATE`), foreign key integrity, JSONB support for flexible grading metadata, and generated columns.
- **React 18 + TypeScript + Vite:** Fast hot-module reloading, strict type safety shared across domain models, responsive UI performance, and tiny bundle size.
- **Tailwind CSS:** Utility-first styling for rapid, polished dashboard components, visual slot heatmaps, and zero runtime CSS overhead.
- **Docker & Docker Compose:** Predictable environments across development, staging, and production.

---

## 4. Entity Relationship Design (PostgreSQL / SQLAlchemy 2)

```mermaid
erDiagram
    TENANTS ||--o{ USERS : owns
    TENANTS ||--o{ WAREHOUSES : operates
    TENANTS ||--o{ CUSTOMERS : serves
    WAREHOUSES ||--o{ CHAMBERS : contains
    CHAMBERS ||--o{ FLOORS : contains
    FLOORS ||--o{ SLOTS : partitions
    CUSTOMERS ||--o{ BOOKINGS : places
    CUSTOMERS ||--o{ GOODS_RECEIPTS : receives
    CUSTOMERS ||--o{ BATCHES : owns
    BOOKINGS ||--o{ GOODS_RECEIPTS : references
    GOODS_RECEIPTS ||--o{ BATCHES : creates
    SLOTS ||--o{ BATCH_LOCATIONS : stores
    BATCHES ||--o{ BATCH_LOCATIONS : resides_in
    BATCHES ||--o{ STOCK_MOVEMENTS : logs
    SLOTS ||--o{ STOCK_MOVEMENTS : tracks
    CUSTOMERS ||--o{ DISPATCH_ORDERS : orders
    DISPATCH_ORDERS ||--o{ DISPATCH_ITEMS : contains
    BATCHES ||--o{ DISPATCH_ITEMS : draws_from
    DISPATCH_ITEMS ||--o{ STOCK_MOVEMENTS : triggers

    TENANTS {
        uuid id PK
        string name
        string code UK
        string subscription_plan
        boolean is_active
        timestamp created_at
    }

    USERS {
        uuid id PK
        uuid tenant_id FK
        string email UK
        string password_hash
        string full_name
        string role "OWNER, WAREHOUSE_MANAGER, STAFF, CUSTOMER"
        uuid customer_id FK "Nullable (for customer portal)"
        boolean is_active
    }

    WAREHOUSES {
        uuid id PK
        uuid tenant_id FK
        string name
        string code
        string address
        boolean is_active
    }

    CHAMBERS {
        uuid id PK
        uuid warehouse_id FK
        string name
        integer capacity_bags
        numeric capacity_metric_tons
        string status "ACTIVE, MAINTENANCE, INACTIVE"
    }

    FLOORS {
        uuid id PK
        uuid chamber_id FK
        string name
        integer floor_number
        integer capacity_bags
    }

    SLOTS {
        uuid id PK
        uuid floor_id FK
        string code "e.g. C1-F2-S14"
        integer capacity_bags
        string status "AVAILABLE, PARTIAL, OCCUPIED, MAINTENANCE"
    }

    CUSTOMERS {
        uuid id PK
        uuid tenant_id FK
        string name
        string phone
        string email
        text address
        string tax_id
        string status "ACTIVE, INACTIVE"
    }

    BOOKINGS {
        uuid id PK
        uuid tenant_id FK
        uuid customer_id FK
        uuid slot_id FK "Target Preferred Slot"
        string booking_number UK
        date expected_date
        string commodity_variety
        integer estimated_bags
        string status "CONFIRMED, PARTIALLY_RECEIVED, COMPLETED, CANCELLED"
    }

    GOODS_RECEIPTS {
        uuid id PK
        uuid tenant_id FK
        uuid booking_id FK "Nullable"
        uuid customer_id FK
        string grn_number UK
        string vehicle_number
        string weighbridge_receipt_no
        numeric gross_weight_kg
        numeric tare_weight_kg
        numeric net_weight_kg
        integer total_bags
        timestamp received_at
        uuid received_by_user_id FK
    }

    BATCHES {
        uuid id PK
        uuid tenant_id FK
        uuid goods_receipt_id FK
        uuid customer_id FK
        string batch_number UK
        string commodity
        string variety
        string marko
        integer initial_bags
        integer current_bags
        numeric net_weight_kg
        jsonb grading_attributes "e.g. {full_size: 80, mini_size: 20}"
        string status "ACTIVE, DEPLETED, DISPATCHED"
    }

    BATCH_LOCATIONS {
        uuid id PK
        uuid batch_id FK
        uuid slot_id FK
        integer allocated_bags
        timestamp placed_at
    }

    STOCK_MOVEMENTS {
        uuid id PK
        uuid tenant_id FK
        uuid batch_id FK
        uuid source_slot_id FK "Nullable for INWARD"
        uuid destination_slot_id FK "Nullable for OUTWARD"
        string movement_type "INWARD, OUTWARD, TRANSFER, ADJUSTMENT"
        integer quantity_bags
        numeric weight_kg
        string reference_type "GRN, DISPATCH, ADJUSTMENT"
        uuid reference_id
        uuid performed_by_user_id FK
        timestamp created_at
    }

    DISPATCH_ORDERS {
        uuid id PK
        uuid tenant_id FK
        uuid customer_id FK
        string dispatch_number UK
        string vehicle_number
        string driver_name
        numeric exit_gross_weight_kg
        numeric exit_tare_weight_kg
        numeric exit_net_weight_kg
        string status "DRAFT, APPROVED, DISPATCHED, CANCELLED"
        timestamp dispatched_at
    }

    DISPATCH_ITEMS {
        uuid id PK
        uuid dispatch_order_id FK
        uuid batch_id FK
        uuid slot_id FK
        integer quantity_bags
        numeric weight_kg
    }
```

---

## 5. Implementation Milestones & Delivery Roadmap

The MVP delivery is structured into 4 sequential, testable engineering phases:

```mermaid
gantt
    title ColdChain360 MVP Delivery Roadmap
    dateFormat  YYYY-MM-DD
    section Phase 1: Core Foundation
    Tenant & RBAC Auth Engine       :p1_1, 2026-03-01, 5d
    Database Migrations & Models    :p1_2, after p1_1, 4d
    Docker & CI/CD Pipeline Setup   :p1_3, after p1_2, 3d
    section Phase 2: Master & Booking
    Facility & Quick Slot Generator :p2_1, after p1_3, 4d
    Customer Management API         :p2_2, after p2_1, 3d
    Booking & Reservation System    :p2_3, after p2_2, 5d
    section Phase 3: Inventory Engine
    Weighbridge & GRN Inward Flow   :p3_1, after p2_3, 5d
    Batch & Immutable Movement Ledger:p3_2, after p3_1, 5d
    Dispatch Order & Gate Pass      :p3_3, after p3_2, 4d
    section Phase 4: Frontend & QA
    Interactive Visual Slot Grid    :p4_1, after p3_3, 6d
    Operations Dashboard & Reports  :p4_2, after p4_1, 5d
    End-to-End Testing & Hardening  :p4_3, after p4_2, 4d
```

### Milestone Details
1. **Phase 1: Foundation (Days 1–12):**
   - Multi-tenant database schema with PostgreSQL & SQLAlchemy 2.
   - JWT authentication, password hashing, and user management.
   - FastAPI project scaffolding with global error handlers, CORS, and Docker configurations.
2. **Phase 2: Master Structure & Bookings (Days 13–24):**
   - CRUD and Bulk Generator for Warehouse $\rightarrow$ Chamber $\rightarrow$ Floor $\rightarrow$ Slot.
   - Customer registry and profile management.
   - Booking reservation workflow with soft capacity reservation and conflict prevention.
3. **Phase 3: Dock Inward, Batch Inventory & Dispatch (Days 25–38):**
   - Weighbridge Gate-In and Goods Receipt Note (GRN) pipeline.
   - Batch creation and automated putaway to storage slots.
   - Immutable stock movement transaction engine (`INWARD`, `TRANSFER`, `OUTWARD`, `ADJUSTMENT`).
   - Outward dispatch orders and printable gate passes.
4. **Phase 4: Frontend UI, Reports & Production Readiness (Days 39–54):**
   - Vite + React + Tailwind frontend dashboard.
   - Interactive visual chamber slot matrix with live occupancy color tags.
   - Operational reports (Date-wise, Customer-wise, Variety-wise, Slot occupancy).
   - Pytest unit and integration test suite; Vitest component tests.

