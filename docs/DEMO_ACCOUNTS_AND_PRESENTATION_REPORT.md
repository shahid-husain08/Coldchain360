# ColdChain360 — Demo Accounts & Presentation Master Report

**Project:** ColdChain360  
**Environment:** Development & Presentation (`development`)  
**Backend API:** `http://127.0.0.1:8000/api/v1`  
**Frontend Application:** `http://localhost:5173`  
**Target Organization:** `COLDCHAIN-DEMO`  
**Database:** PostgreSQL 16 Alpine (`coldchain360_db` on `127.0.0.1:5433`)  
**Date:** March 2026  

---

## 1. Executive Summary

A dedicated, isolated, and production-safe demo environment (`COLDCHAIN-DEMO`) has been provisioned for client presentations and user role demonstrations.

### Key Highlights
- **Real Multi-Tenant Isolation:** All demo users, warehouses, storage slots, customers, bookings, goods receipts, and outward orders are strictly partitioned under the `COLDCHAIN-DEMO` tenant.
- **Argon2 Password Security:** Passwords are fully hashed using Argon2id (`time_cost=2`, `memory_cost=65536`, `parallelism=2`). Zero plaintext passwords exist in the database.
- **Real Operational Ledger:** Physical inventory was generated strictly through the application's atomic 10-step Goods Receipt approval service. No direct SQL insertions were used to fabricate stock balances.
- **Idempotency Guarantee:** The seeding script [`backend/scripts/seed_demo_accounts.py`](file:///d:/ColdChain360/backend/scripts/seed_demo_accounts.py) is completely idempotent and safe to re-execute at any time without creating duplicate entities or corrupting existing records.
- **Zero Production Risk:** Safety checks ensure the seed script refuses execution if `ENV == "production"`. Existing non-demo users and data in `coldchain360_db` remain completely unmodified.

---

## 2. Demo Organization Profile

| Attribute | Value |
| :--- | :--- |
| **Organization Code** | `COLDCHAIN-DEMO` *(Required on login screen)* |
| **Organization Name** | `ColdChain360 Logistics Hub` |
| **Legal Entity Name** | `ColdChain360 Demo Enterprise Private Limited` |
| **Trade Name** | `ColdChain360 Demo Hub` |
| **GSTIN** | `27AABCC1234D1Z5` |
| **PAN** | `AABCC1234D` |
| **State Code** | `27` (Maharashtra) |
| **Registered Address** | `Sector 20, APMC Cold Complex, Vashi, Navi Mumbai, Maharashtra 400703` |
| **Billing Address** | `Sector 20, APMC Cold Complex, Vashi, Navi Mumbai, Maharashtra 400703` |
| **Bank Name** | `State Bank of India` |
| **Account Number** | `123456789012` |
| **IFSC Code** | `SBIN0001234` |
| **Branch** | `Vashi Industrial Branch` |
| **Contact Email** | `billing@coldchain360.demo` |
| **Contact Phone** | `+91 98200 12345` |

---

## 3. Demo Accounts & Credentials Matrix

To log in, navigate to **`http://localhost:5173/login`** and provide the **Organization Code** along with the role's credentials:

| Role | Email | Generated Password | Default Route | Key Responsibilities & Capabilities |
| :--- | :--- | :--- | :--- | :--- |
| **OWNER** | `owner@coldchain360.demo` | `DemoOwner#2026!ColdChain` | `/dashboard` | Executive oversight, financial billing profiles, warehouse setup, contract management, full system governance. |
| **WAREHOUSE_MANAGER** | `manager@coldchain360.demo` | `DemoManager#2026!ColdChain` | `/dashboard` | Operational approval authority, GRN approval, slot allocations, stock transfers, physical count reconciliations. |
| **STAFF** | `staff@coldchain360.demo` | `DemoStaff#2026!ColdChain` | `/dashboard` | Gate entry, weighbridge tallying, draft GRN creation, stock movements viewing. *Cannot approve GRNs or edit org settings.* |
| **CUSTOMER** | `customer@coldchain360.demo` | `customer@coldchain360.demo` | `/portal` | Sandboxed customer portal (*Sunrise Agro Exports*). Can create withdrawal requests, inspect owned inventory batches, and view booking progress. *Denied access to internal facility screens.* |

---

## 4. Realistic Demo Data Topology

### 4.1 Physical Storage Facility (`WH-MUM-01`)
- **Warehouse:** `Navi Mumbai Central Cold Facility` (`WH-MUM-01`)
- **Chamber 1 — Deep Freeze (`CH-FROZEN-01`):**
  - Temperature: `-18°C` | Capacity: `5,000.00 BAGS`
  - Floor 1: 5 Storage Slots (`SLOT-A1` through `SLOT-A5`), 1,000 BAGS each.
- **Chamber 2 — Cold Chiller (`CH-CHILL-02`):**
  - Temperature: `+2°C to +4°C` | Capacity: `5,000.00 BAGS`
  - Floor 1: 5 Storage Slots (`SLOT-B1` through `SLOT-B5`), 1,000 BAGS each.
- **Total Storage Capacity:** `10,000.00 BAGS`

### 4.2 Customer Master Records
1. **`CUST-DEMO-01` — Sunrise Agro Exports Pvt Ltd (`BUSINESS`):**
   - Linked directly to portal user `customer@coldchain360.demo`.
   - Contact: Suresh Mehta | Phone: `+91 98111 22334` | GSTIN: `27AAACS1234F1Z8`
2. **`CUST-DEMO-02` — Maharashtra Fresh Farmers Producer Co (`FARMER`):**
   - Seasonal produce FPO from Nashik.
   - Contact: `+91 98222 33445`
3. **`CUST-DEMO-03` — Golden Harvest Cold Logistics (`TRADER`):**
   - Wholesale agricultural commodity merchant from Pune.
   - Contact: `+91 98333 44556`

### 4.3 Operational Lifecycle Journey (Ready for Presentation)

```
[Booking #BK-2026-0001]
   - Customer: Sunrise Agro Exports
   - 600 Bags Potato (Kufri Jyoti) reserved across SLOT-B1 (300) & SLOT-B2 (300)
   - Status: CONFIRMED (Capacity reserved; 0 physical stock)
            │
            ▼
[Approved Intake GRN #GRN-2026-00001]
   - Vehicle: MH-43-AK-8899 | Driver: Ramesh Shinde | Weighbridge Net: 25,000 kg
   - Line 1: 300 Bags Grade A (Large) -> Putaway to SLOT-B1 -> Batch BAT-2026-00001
   - Line 2: 200 Bags Grade A (Medium) -> Putaway to SLOT-B2 -> Batch BAT-2026-00002
   - Status: APPROVED (Atomic 10-step sequence posted physical stock & ledger movements)
            │
            ├──────────────────────────────────────────┐
            ▼                                          ▼
[Draft Intake GRN #GRN-2026-00002]       [Outward Order #ORD-2026-00001]
   - Vehicle: MH-12-PQ-4455                 - Requested by: Sunrise Agro Exports
   - 250 Bags Potato (Kufri Chipsona)       - Withdrawal: 100 Bags Potato Grade A
   - Target Slot: SLOT-B3                   - Destination: Nhava Sheva Export Terminal
   - Status: DRAFT (Pending inspection;     - Status: DRAFT (Awaiting picking/dispatch)
     zero inventory added to ledger)
```

---

## 5. Automated Verification & Test Results

The demo authentication and role-based authorization test suite was executed against the live FastAPI instance using [`backend/tests/verify_demo_accounts.py`](file:///d:/ColdChain360/backend/tests/verify_demo_accounts.py).

**Summary:** `27/27 Tests Passed (100% Success Rate)`

```text
========================================================================
ColdChain360 — Live Demo Accounts Authentication & RBAC Verification
API Target: http://127.0.0.1:8000/api/v1
Tenant Org: COLDCHAIN-DEMO
========================================================================

--- 1. API Health & Database Connectivity ---
  [PASS] Health Check (healthy)

--- 2. Login Endpoint Authentication ---
  [PASS] Login: OWNER (owner@coldchain360.demo) HTTP 200
  [PASS] Login: WAREHOUSE_MANAGER (manager@coldchain360.demo) HTTP 200
  [PASS] Login: STAFF (staff@coldchain360.demo) HTTP 200
  [PASS] Login: CUSTOMER (customer@coldchain360.demo) HTTP 200

--- 3. User Profile & Role Validation (/auth/me) ---
  [PASS] Profile: OWNER (ID: 39b26940..., Role: OWNER)
  [PASS] Profile: WAREHOUSE_MANAGER (ID: 856d3308..., Role: WAREHOUSE_MANAGER)
  [PASS] Profile: STAFF (ID: af01ff6d..., Role: STAFF)
  [PASS] Profile: CUSTOMER (ID: b6a7deae..., Role: CUSTOMER Linked Cust: 4708eccd...)

--- 4. Role-Authorized Feature Access ---
  [PASS] OWNER: List Warehouses (/warehouses) Found 1 warehouse(s)
  [PASS] OWNER: View Organization Profile (/organization/billing-profile) Legal: ColdChain360 Demo Enterprise Private Limited | GSTIN: 27AABCC1234D1Z5
  [PASS] OWNER: Facility Dashboard Summary (/dashboard/summary) HTTP 200
  [PASS] MANAGER: List Bookings (/bookings) Found 1 booking(s)
  [PASS] MANAGER: List Stock Movements (/inventory/movements) Found 2 stock movement(s)
  [PASS] STAFF: List Goods Receipts (/goods-receipts) Found 2 GRN record(s)
  [PASS] CUSTOMER: Sandboxed Dashboard Summary (/dashboard/customer-summary) Cust: Sunrise Agro Exports Pvt Ltd | Active Batches: 2
  [PASS] CUSTOMER: View Own Outward Orders (/outward-orders) Found 1 order(s) (Ref: ORD-2026-00001)

--- 5. Security & RBAC Enforcement Checks ---
  [PASS] STAFF Denied GRN Approval (RBAC 403 Forbidden) HTTP 403 (You do not have permission to perform this action.)
  [PASS] CUSTOMER Denied Facility Metrics (RBAC 403 Forbidden) HTTP 403
  [PASS] CUSTOMER Denied Facility Warehouses (RBAC 403 Forbidden) HTTP 403
  [PASS] CUSTOMER Denied Facility Goods Receipts (RBAC 403 Forbidden) HTTP 403
  [PASS] Unauthenticated Request Rejected (401 Unauthorized) HTTP 401
  [PASS] Invalid Password Rejected (401 Unauthorized) HTTP 401
  [PASS] Non-existent Tenant Rejected (401 Unauthorized) HTTP 401

--- 6. Session Lifecycle (Refresh & Logout) ---
  [PASS] OWNER Token Refresh via HttpOnly Cookie (/auth/refresh) New token issued (Expires in 900s)
  [PASS] OWNER Session Invalidation & Logout (/auth/logout) HTTP 200 (Successfully logged out.)
  [PASS] Revoked Refresh Session Rejected (401 Unauthorized) HTTP 401

========================================================================
VERIFICATION RESULTS: 27/27 Tests Passed (100% Success Rate)
========================================================================
```

---

## 6. Commands to Seed, Reseed or Verify Demo Data

### 6.1 Run the Seeding Script
To seed or refresh demo records from the command line:
```powershell
$env:PYTHONPATH="d:\ColdChain360\backend"
& "d:\ColdChain360\backend\.venv\Scripts\python.exe" "d:\ColdChain360\backend\scripts\seed_demo_accounts.py"
```

### 6.2 Run the Live Verification Suite
To verify all logins and RBAC boundaries:
```powershell
$env:PYTHONPATH="d:\ColdChain360\backend"
& "d:\ColdChain360\backend\.venv\Scripts\python.exe" "d:\ColdChain360\backend\tests\verify_demo_accounts.py"
```

---

## 7. Presentation Guide: Recommended Demonstration Walkthrough

When presenting ColdChain360 to stakeholders, follow this recommended 4-step role journey:

### Step 1: Login as Facility Owner (`owner@coldchain360.demo`)
1. Open `http://localhost:5173/login`.
2. Enter Org Code: `COLDCHAIN-DEMO`, Email: `owner@coldchain360.demo`, Password: `DemoOwner#2026!ColdChain`.
3. Demonstrates:
   - **Main Facility Dashboard:** Shows warehouse utilization (500/10,000 bags occupied in Slot B1/B2, 600 bags reserved).
   - **Warehouse Topology:** Browse `WH-MUM-01`, show 2 temperature zones (-18°C Deep Freeze and Chiller), slot occupancy tags.
   - **Customer Master:** Show the 3 registered customers with GSTIN and tax configurations.

### Step 2: Login as Operations Staff (`staff@coldchain360.demo`)
1. Open an incognito window or log out and log in with `staff@coldchain360.demo` / `DemoStaff#2026!ColdChain`.
2. Demonstrates:
   - **Inward Dock Receipts (GRN):** Show the draft GRN (`GRN-2026-00002`) for vehicle `MH-12-PQ-4455` at the gate.
   - **Role Restriction:** Show that the Staff user can enter dock receipts, but the **Approve** button is disabled or forbidden.

### Step 3: Login as Warehouse Manager (`manager@coldchain360.demo`)
1. Log in with `manager@coldchain360.demo` / `DemoManager#2026!ColdChain`.
2. Demonstrates:
   - **GRN Approval:** Manager reviews the draft GRN and can approve it, demonstrating atomic putaway and batch creation.
   - **Inventory Audit & Stock Movements:** View the immutable stock movements table showing timestamped inward movements.

### Step 4: Login as Customer (`customer@coldchain360.demo`)
1. Log in with `customer@coldchain360.demo` / `DemoCustomer#2026!ColdChain`.
2. Demonstrates:
   - **Automatic Redirection:** Immediately lands on the sandboxed `/portal` route.
   - **Client Isolation:** Customer only sees their own 500 bags of potatoes across batches `BAT-2026-00001` and `BAT-2026-00002`.
   - **Outward Order Request:** Show the pending export withdrawal order `ORD-2026-00001`.
   - **Security Proof:** Customer cannot access facility management screens, pricing rules, or other customers' inventory.

