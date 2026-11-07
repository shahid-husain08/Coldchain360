# Phase 4A — Billing & Commercial Operations Architecture Audit

**ColdChain360 — Multi-Tenant Cold Storage Management SaaS Platform**
**Audit Executed:** 2026-11-06T23:15:00+05:30
**Current Git Checkpoint:** Commit `88d48c4996b09fa0d4d8ce24f16847ed1f86a03d` (`feat(frontend): add reporting dashboard and report screens`)
**Audit Mode:** Strict READ-ONLY Architecture, Business Rules, and Statutory Audit
**Auditor:** Antigravity Senior SaaS Architect & Financial Systems Analyst

---

## 1. Executive Summary & Verdict

### Final Verdict: **APPROVED WITH DOCUMENTED LIMITATIONS**

Phase 4A establishes the architectural foundation, financial data contracts, and statutory compliance rules for **Phase 4: Billing, Invoicing & Commercial Operations**.

Cold storage billing is fundamentally distinct from general warehousing or retail SaaS billing. It involves perishable commodities, fluctuating physical inventories, multi-unit conversions (bags, crates, kilograms, quintals, metric tons), seasonal versus monthly billing models, labour handling surcharges (hamali/coolie), weighbridge operations, and complex Indian Goods and Services Tax (GST) rules where agricultural produce is exempt (Nil rated) under statutory conditions while processed produce, commercial goods, and space leases are taxable at 18%.

### Core Audit Conclusions
1. **Existing Physical Foundation is Solid:** The Phase 1–3 operational models (`GoodsReceipt`, `InventoryBatch`, `BatchLocation`, `StockMovement`, `OutwardDispatch`, `GatePass`, `Booking`) provide an immutable, audit-trail-verified physical record. These models can cleanly supply the raw billable events required for billing calculations without modifying physical warehouse workflows.
2. **Missing Billing & GST Metadata on Existing Core Entities:** Current `Organization` and `Customer` models lack formal tax fields (GSTIN, State Code, PAN, legal trade name, billing address, bank instructions, and payment credit terms). These must be added in Phase 4B before invoices can be generated.
3. **Decoupling Physical Inventory from Commercial Billing:** Physical batch quantities cannot be directly multiplied by a flat monthly rate. The billing engine must account for batch arrival dates, partial dispatches, returns-to-stock, minimum billing thresholds (e.g., minimum 15 days), free storage grace periods, and contracted capacity reservation minimums (take-or-pay holds).
4. **GST Dual Invoicing Requirement:** Because ColdChain360 supports agricultural cold storage (fresh potatoes, apples, onions) as well as commercial/processed cold storage (frozen pulps, processed dairy, pharmaceuticals), the system must support **Tax Invoices** (taxable items with CGST+SGST or IGST), **Bills of Supply** (100% exempt produce), and **Invoice-cum-Bill of Supply** (mixed invoices).
5. **Issued Invoice Immutability:** Once an invoice is issued, it becomes a legal financial document. Under no circumstances may an issued invoice be altered or deleted when source inventory or tariff plans change. All subsequent adjustments must strictly flow through **Credit Notes** or **Debit Notes** in accordance with Section 34 of the Central Goods and Services Tax (CGST) Act, 2017.

---

## 2. Existing System Inspection & Billing Source Data

### 2.1 Inspection of Existing Models

| Model | Source File | Existing Fields Relevant to Billing | Existing Constraints & Precision | Identified Billing Gaps / Missing Fields |
| :--- | :--- | :--- | :--- | :--- |
| **`Organization`** | `organization.py` | `id`, `name`, `code`, `status`, `created_at`, `updated_at` | `code` unique index | **Missing:** `gstin`, `pan`, `state_code` (2-digit GST state code), `legal_name`, `trade_name`, `registered_address`, `pincode`, `contact_email`, `contact_phone`, `bank_name`, `bank_account_number`, `bank_ifsc`, `bank_branch`, `invoice_prefix`. |
| **`Customer`** | `customer.py` | `id`, `code`, `name`, `customer_type` (`FARMER`, `TRADER`, `BUSINESS`, `OTHER`), `phone`, `email`, `address`, `district`, `state`, `pincode`, `tax_id`, `status` | Composite unique `(organization_id, code)` | **Missing:** Validated 15-character `gstin`, `pan`, 2-digit `state_code` (for Place of Supply calculation), `billing_address`, `credit_period_days` (e.g. Net 15, Net 30), default assigned tariff plan. |
| **`Warehouse`** | `warehouse.py` | `id`, `name`, `code`, `address`, `is_active` | Composite unique `(organization_id, code)` | Useful for multi-facility billing or facility-specific tariff rates. |
| **`Chamber`, `Floor`, `StorageSlot`** | `warehouse.py` | `code`, `name`, `capacity`, `capacity_unit` (`BAGS`, `KG`, `CRATES`), `status` | `capacity` is `Numeric(12, 2)` | Available for space-rental / dedicated chamber leasing contracts. |
| **`Booking`, `BookingAllocation`** | `booking.py` | `booking_number`, `booking_date`, `expected_arrival_date`, `expires_at`, `commodity`, `requested_quantity`, `received_quantity`, `capacity_unit`, `status` (`CONFIRMED`, `EXPIRED`, `CANCELLED`, etc.), `allocations.reserved_quantity` | `requested_quantity` & `reserved_quantity` are `Numeric(12, 2)` | Single source of truth for **Advance Capacity Holds**. Can bill for reservation fees, cancellation fees, or minimum capacity hold (take-or-pay contracts). |
| **`GoodsReceipt`, `GoodsReceiptLine`** | `goods_receipt.py` | `grn_number`, `received_at`, `approved_at`, `status` (`APPROVED`), `vehicle_number`, `weighbridge_slip_number`, `gross_weight`, `tare_weight`, `net_weight`, `weight_unit` ("KG"), `lines.commodity`, `lines.variety`, `lines.quantity`, `lines.unit` | Weights & quantities are `Numeric(12, 2)`. Check `gross_weight >= tare_weight`. | Primary source for **Inward Handling Charges (Hamali/Unloading)**, **Weighbridge Inward Fees**, and **Batch Inward Date**. |
| **`InventoryBatch`, `BatchLocation`** | `inventory.py` | `batch_number`, `commodity`, `variety`, `grade`, `original_quantity`, `current_quantity`, `unit`, `received_date`, `status` (`ACTIVE`, `QUARANTINE`, `DAMAGED`, `DEPLETED`), `locations.current_quantity` | Quantities are `Numeric(12, 2)` | Core entity for **Storage Days** calculations. `current_quantity` tracks remaining stock; `received_date` establishes storage origin. |
| **`StockMovement`** | `inventory.py` | `movement_type` (`INWARD`, `OUTWARD`, `TRANSFER`, `ADJUSTMENT`), `quantity`, `unit`, `created_at`, `reference_type`, `reference_id` | `quantity` is `Numeric(12, 2)` | Immutable audit ledger of all stock quantity changes. Essential for reconstructing exact daily balances across historical billing periods. |
| **`OutwardDispatch`, `OutwardDispatchItem`** | `outward.py` | `dispatch_number`, `status` (`DISPATCHED`), `dispatched_at`, `vehicle_number`, `weighbridge_slip_number`, `gross_weight`, `tare_weight`, `net_weight`, `items.dispatched_quantity`, `items.returned_quantity` | Weights & quantities are `Numeric(12, 2)` | Primary source for **Outward Handling Charges (Loading)**, **Weighbridge Outward Fees**, and **Partial Dispatch Storage Cutoffs**. |
| **`OutwardDispatchReturn`** | `outward.py` | `return_number`, `returned_quantity`, `unit`, `condition` (`GOOD`, `QUARANTINE`, `DAMAGED`), `reason`, `created_at` | `returned_quantity` is `Numeric(12, 2)` | Source for **Restocking Fees** or adjustments to gross outward dispatch quantities. |
| **`GatePass`** | `outward.py` | `gate_pass_number`, `status` (`DEPARTED`), `departed_at`, `total_quantity`, `unit`, `net_weight` | `total_quantity` is `Numeric(12, 2)` | Definitive physical security cutoff indicating goods have officially left the facility perimeter. |
| **`DocumentSequence`** | `outward.py` | `organization_id`, `document_type`, `year`, `last_number` | Atomic sequential counter table | Can be reused or mirrored for Financial Year (FY) sequential Tax Invoice, Credit Note, and Debit Note numbering. |

### 2.2 Quantity Units and Monetary Precision Analysis

1. **Physical Quantity Units (`CapacityUnit`):**
   - Currently supported: `BAGS`, `KG`, `CRATES`.
   - Commercial agricultural standards in India also frequently use **Quintals** (1 Quintal = 100 KG) and **Metric Tons** (1 MT = 1,000 KG).
   - **Recommendation:** Rather than altering the existing `CapacityUnit` enum (which would impact all existing inventory tables and reports), the billing engine should support rate definition per `BAGS`, `CRATES`, `KG`, `QUINTALS`, and `METRIC_TONS`, applying transparent mathematical conversion from `KG` (e.g. `1 Quintal = 100 KG`) during billing rate calculation.
2. **Numeric Precision:**
   - Existing models use `Numeric(12, 2)` for inventory quantities and weights.
   - For financial transactions:
     - **Currency Amounts (Taxable Value, CGST, SGST, IGST, Line Total, Invoice Total):** Must use `Numeric(12, 2)` (supporting amounts up to ₹9,999,999,999.99 / ₹1,000 Crore).
     - **Unit Tariff Rates (e.g. Daily storage rate per bag per day):** Must use `Numeric(12, 4)` (e.g. ₹0.8525 per bag per day). Using only 2 decimal places on daily unit rates causes catastrophic rounding errors when multiplied across thousands of bags over 30 days.

### 2.3 Tenant Isolation & Authorization Patterns
- The repository strictly enforces tenant isolation using `organization_id` as a foreign key on all tables and composite unique constraints (`organization_id`, `id`).
- All API endpoints authenticate via JWT, inject `current_user: User = Depends(get_current_user)`, and scope database queries to `current_user.organization_id`.
- The billing subsystem must adhere strictly to this pattern:
  - Every contract, tariff plan, billable event, invoice, payment, and ledger entry must be indexed by and scoped to `organization_id`.
  - Composite foreign keys must ensure that an invoice in Organization A can only reference customers, batches, and tariffs belonging to Organization A.

---

## 3. Billing Business Rules Specification

### 3.1 Tariff Architecture & Rate Hierarchy

The billing engine must support a 3-tier tariff resolution hierarchy:
```mermaid
flowchart TD
    A["Customer Event / Batch Evaluation"] --> B{"1. Customer-Specific Contract Tariff assigned?"}
    B -- Yes --> C["Apply Customer Contract Tariff"]
    B -- No --> D{"2. Commodity-Specific Tariff Plan exists?"}
    D -- Yes --> E["Apply Commodity Tariff Plan"]
    D -- No --> F["Apply Facility Default Tariff Plan"]
```

1. **Customer-Specific Tariff:** Custom agreed contract rates for specific high-volume traders or institutional clients.
2. **Commodity-Specific Tariff:** Standard rates for a given crop (e.g., Potato cold storage rates differ from Apple or Dry Chili rates).
3. **Facility Default Tariff:** Fallback standard schedule of charges for general walk-in farmers/traders.

### 3.2 Tariff Charge Types & Rate Structures

A Tariff Plan consists of multiple `TariffRateItem` definitions covering:

| Charge Type | Description | Unit Basis | Rate Frequency | Minimum Rule | Example Rate |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **STORAGE** | Cold storage fee for holding produce in controlled atmosphere | Per Bag / Crate / Quintal / KG | Daily, Monthly, Seasonal | Minimum Days (e.g. 15 days) | ₹30.00 / bag / month, or ₹1.00 / bag / day |
| **INWARD_HANDLING** | Unloading from truck, sorting tally, moving to dock | Per Bag / Crate / Quintal | One-time on GRN approval | Minimum Charge per GRN | ₹4.00 / bag |
| **OUTWARD_HANDLING** | Pick from slot, pallet load, truck loading | Per Bag / Crate / Quintal | One-time on Dispatch | Minimum Charge per Dispatch | ₹4.00 / bag |
| **WEIGHBRIDGE** | Vehicle gross/tare weighment slip service | Per Weighment (Vehicle) | Flat fee per slip | Flat | ₹100.00 / truck weighment |
| **RESERVATION_HOLD** | Capacity reservation without physical goods (Take-or-Pay) | Per Slot or Per Bag Reserved | Monthly / Flat | Contract minimum | ₹15.00 / bag reserved / month |
| **RESTOCKING_FEE** | Restitution handling for dispatched items returned to slot | Per Bag Returned | One-time on Return | Flat | ₹5.00 / bag |
| **ANCILLARY_SERVICE** | Fumigation, sorting/grading, re-bagging, strapping | Per Bag or Lump-sum | On-demand event | N/A | Variable / Quote basis |

### 3.3 Storage Billing Frequency Models

1. **Daily Storage Billing:**
   - **Formula:** $\text{Charge} = \sum_{\text{day}=1}^{N} (\text{Closing Batch Quantity on day}) \times \text{Daily Unit Rate}$.
   - Best for short-stay trading stock, rapid turnover, or overflow storage.
2. **Monthly Calendar Billing:**
   - Billed at the end of each calendar month (e.g., 1st to 30th/31st).
   - If stock resides for the full month: $\text{Charge} = \text{Monthly Unit Rate} \times \text{Quantity}$.
   - If stock arrives or departs mid-month: Pro-rata daily calculation is applied.
3. **Seasonal Lump-Sum Billing (Agri-Cold Storage Belt Pattern):**
   - Standard practice in North/Central Indian potato belts (UP, Punjab, West Bengal, Gujarat).
   - A fixed seasonal charge per bag (e.g. ₹180 to ₹220 per 50 kg bag) covers storage for the entire season (typically March 1 to October 31).
   - Rules:
     - Full seasonal charge is levied upon deposit or in standard installments (e.g. 50% on deposit, 50% on withdrawal).
     - Early withdrawal in June does NOT reduce the seasonal lump sum.
     - Storage extending past the seasonal cutoff (e.g. after October 31) transitions to a penalty daily/monthly extension rate.

### 3.4 Pro-Rata and Partial-Month Calculations

When monthly billing applies to partial-month stays, ColdChain360 must support two distinct, configurable methods on the Tariff Plan:
- **Method 1: Actual Calendar Days (`ACTUAL_DAYS`):**
  $$\text{Daily Rate} = \frac{\text{Monthly Rate}}{\text{Days in current month (28, 29, 30, or 31)}}$$
- **Method 2: Fixed 30-Day Commercial Month (`FIXED_30`):**
  $$\text{Daily Rate} = \frac{\text{Monthly Rate}}{30}$$

### 3.5 Minimum Billing Periods & Free Storage Days

- **Minimum Storage Period:** If a customer stores goods for 4 days, but the tariff defines `min_storage_days = 15`, the customer is billed for 15 days of storage.
- **Free Storage Period (Grace Period):** If a tariff defines `free_storage_days = 3` for cross-docking:
  - If withdrawn on or before Day 3: Storage charge is ₹0.00 (handling/weighbridge still applies).
  - If withdrawn on Day 10:
    - *Policy A (Free Days Deducted):* Customer is billed for $10 - 3 = 7$ days.
    - *Policy B (Threshold Only / Grace Voided):* Customer is billed for the full 10 days.
  - The policy must be explicitly configured via a boolean flag: `deduct_free_days_from_billable_period`.

### 3.6 Physical Inventory vs Commercial Billing Quantities

Physical inventory records cannot be naively equated to billable quantities:
1. **Take-or-Pay Contracts:** A trader contracts 1,000 bags of reserved capacity. In May, they only store 600 bags.
   - Physical inventory = 600 bags.
   - Billable storage = 600 bags at standard storage rate + 400 bags at contracted unused reservation rate (or 1,000 bags at contracted storage rate).
2. **Damaged / Condemned Stock:** Stock damaged due to warehouse refrigeration failure must have storage waived and may trigger a credit liability.
3. **Pre-departure Returns:** Goods allocated and loaded onto a truck, but returned before departure, must reverse the outward handling fee if labor was aborted, or assess a restocking fee if handling labor was expended.

---

## 4. End-to-End Billing Lifecycle

```mermaid
sequenceDiagram
    autonumber
    participant Cust as Customer
    participant Ops as Operations (GRN / Dispatch)
    participant Engine as Billing Engine
    participant Inv as Invoice Subsystem
    participant Acct as Accounting / Ledger

    Cust->>Ops: Deliver Produce (GRN Approved)
    Ops->>Engine: Inward Event (Quantity, Net Wt, Weighbridge)
    Engine->>Engine: Record BillableEvent (INWARD_HANDLING, WEIGHBRIDGE)
    Note over Engine: Daily Storage Snapshot runs at 23:59:59 UTC
    Engine->>Engine: Record Daily BillableEvent (STORAGE_DAY)
    Cust->>Ops: Outward Dispatch & Gate Pass Exit
    Ops->>Engine: Outward Event (Dispatched Qty, Net Wt)
    Engine->>Engine: Record BillableEvent (OUTWARD_HANDLING, WEIGHBRIDGE)

    Note over Inv: Billing Period Close (e.g. End of Month)
    Inv->>Engine: Aggregate Unbilled BillableEvents for Customer
    Engine->>Inv: Generate Draft Invoice (Lines, GST Breakdown)
    Inv->>Inv: Manager / Owner Approves Draft Invoice
    Inv->>Inv: Issue Tax Invoice (Assign Sequential FY Number, Freeze Immutability)
    Inv->>Acct: Post Debit to Customer Ledger

    Cust->>Acct: Payment Received (NEFT / Cheque / Cash)
    Acct->>Acct: Record PaymentReceipt & Allocate to Invoice(s)
    Acct->>Acct: Post Credit to Customer Ledger & Update Balance
```

### 4.1 Detailed Lifecycle Stages

1. **Contract & Tariff Assignment:** Active agreement establishes tariff plan, billing cycle, credit terms, and GST profiles.
2. **Billable Event Generation:** Operational actions trigger immutable `BillableEvent` records:
   - GRN approved $\rightarrow$ `INWARD_HANDLING`, `WEIGHBRIDGE_INWARD`.
   - Midnight daily snapshot $\rightarrow$ `STORAGE_DAY` per active batch location.
   - Outward dispatch departed $\rightarrow$ `OUTWARD_HANDLING`, `WEIGHBRIDGE_OUTWARD`.
   - Booking expired without delivery $\rightarrow$ `CANCELLATION_FEE`.
3. **Billing Period Run:** Scheduled or manual batch job aggregates all `PENDING` billable events for a customer within the period `[period_start, period_end]`.
4. **Draft Invoice Creation:** Line items are grouped, pro-rata calculations executed, and GST calculated based on customer location and commodity SAC codes.
5. **Approval Workflow:**
   - `DRAFT` invoice reviewed by Warehouse Manager or Owner.
   - Edits allowed to draft (add promotional discount, adjust dispute items).
6. **Invoice Issuance (The Immutability Boundary):**
   - Status transitions to `ISSUED`.
   - Atomic lock consumes the next serial invoice number from `DocumentSequence` for the current Financial Year.
   - Associated `BillableEvent` records are updated to `status = 'INVOICED'`, referencing `invoice_id`.
   - **Immutable:** No field on the invoice or its line items may ever be edited or deleted.
7. **Payment Recording & Allocation:**
   - Payments recorded as `PaymentReceipt` with payment mode, UTR/cheque reference, and payment date.
   - Payment allocated to one or more issued invoices (FIFO or explicit invoice selection).
8. **Outstanding Balance & Ledger:**
   - Double-entry compliant customer ledger tracks running balance.

### 4.2 Handling Complex Real-World Edge Cases

- **Stock Remaining Across Billing Periods:**
  - A batch received January 10 remains in storage through March.
  - January Invoice bills: Inward Handling + Weighbridge + Storage Jan 10–31.
  - February Invoice bills: Storage Feb 1–28 (opening balance carried).
  - March Invoice bills: Storage Mar 1–31.
  - Zero duplication: each day's storage event has a distinct date and can only be linked to one invoice.
- **Mid-Period Rate Changes:**
  - If a customer tariff rate changes on March 15, billable storage events from March 1–14 evaluate under Tariff Rate A, and events from March 15–31 evaluate under Tariff Rate B. The draft invoice displays two separate storage lines with distinct date ranges and rates.
- **Post-Issuance Corrections:**
  - If an issued invoice overbilled a customer (e.g. incorrect bag count acknowledged after issuance):
    - **Prohibited:** Editing the issued invoice.
    - **Required:** Issue a **Credit Note** under Section 34(1) of the CGST Act, referencing the original invoice number, adjusting taxable value and GST.
  - If an issued invoice underbilled a customer:
    - **Required:** Issue a **Debit Note** under Section 34(3) of the CGST Act.
- **Duplicate Billing Prevention:**
  - Database composite unique constraint: `uq_billable_events_org_source_period` on `(organization_id, charge_type, source_reference_id, event_date)`.
  - An invoice generation run wraps event aggregation in an ACID transaction with `SELECT ... FOR UPDATE` locking to prevent duplicate invoices during concurrent runs.

---

## 5. Indian GST & Financial Statutory Requirements

### 5.1 Statutory References & Legal Framework

1. **Agricultural Produce Storage Exemption:**
   - **Statutory Authority:** Entry 54(e) of Notification No. 12/2017-Central Tax (Rate), dated 28 June 2017 (Heading 9986 / SAC 9967):
     > *"Services relating to cultivation of plants and rearing of all life forms of animals... by way of loading, unloading, packing, storage or warehousing of agricultural produce."*
   - **Rate of Tax:** **NIL (0% GST / Exempt)**.
   - **Definition of Agricultural Produce (Clause 2(d) of Notification 12/2017-CT(R)):**
     > *"Any produce out of cultivation of plants and rearing of all life forms of animals... on which either no further processing is done or such processing is done by a cultivator or producer which does not alter its essential characteristics but makes it marketable for primary market."*
   - **Applicable Commodities:** Fresh, raw agricultural goods such as fresh potatoes, apples, onions, garlic, carrots, citrus fruits, and unprocessed grains.
2. **Taxable Cold Storage Services:**
   - **Statutory Authority:** Notification No. 11/2017-Central Tax (Rate), Heading 9967.
   - **Rate of Tax:** **18% GST** (9% CGST + 9% SGST for intra-state; 18% IGST for inter-state).
   - **Applicable Services & Goods:**
     - Storage of processed agricultural products (e.g. frozen french fries, processed fruit pulp, canned fruit, frozen vegetables).
     - Storage of dairy products (ice cream, processed cheese, butter), frozen meat, poultry, seafood.
     - Storage of non-agricultural goods (pharmaceuticals, vaccines, chemicals, biological reagents).
     - Renting/leasing of dedicated storage space/chambers (SAC 997212) where customer exercises independent control.
     - Weighbridge charges (SAC 996799) when billed as an independent commercial service.

### 5.2 Place of Supply (POS) Determination

Under the Integrated Goods and Services Tax (IGST) Act, 2017:
- **Case 1: Standard Warehousing / Bailment Services (SAC 9967):**
  - Evaluated under **Section 12(2) of the IGST Act**:
    - For B2B recipients (registered with GSTIN): **Location of the recipient**.
    - For B2C recipients (unregistered): Location of the recipient on record, or location of the supplier if address not on record.
- **Case 2: Renting / Leasing of Immovable Property (SAC 9972):**
  - Evaluated under **Section 12(3)(a) of the IGST Act**:
    - Location where the immovable property (cold storage warehouse) is situated.

### 5.3 Tax Invoicing Rules & Financial Year Sequential Numbering

Under **Rule 46 of the CGST Rules, 2017**, every Tax Invoice must contain:
1. Name, address, and GSTIN of the supplier (Cold Storage Organization).
2. Consecutive serial number, not exceeding **16 characters**, in one or multiple series, containing alphabets, numerals, and special characters (hyphen `-` and slash `/`), unique for a Financial Year (April 1 to March 31).
3. Date of its issue.
4. Name, address, and GSTIN or UIN of the recipient (if registered).
5. Address of delivery and name of State/State code (if recipient is unregistered and invoice value $\ge$ ₹50,000).
6. HSN/SAC code of services (SAC 9967 for storage and warehousing).
7. Description of services.
8. Total value of supply of services.
9. Taxable value of supply of services taking into account discount or abatement.
10. Rate of tax (Central tax, State tax, Integrated tax, Cess).
11. Amount of tax charged in respect of taxable services (CGST, SGST, IGST shown separately).
12. Place of supply along with the name of the State and its code.
13. Signature or digital signature of the supplier or authorized representative.

### 5.4 Statutory Rounding Off Rules

Under **Section 170 of the CGST Act, 2017**:
- The amount of tax, interest, penalty, fine, or any other sum payable, and the amount of refund due, must be rounded off to the nearest rupee:
  - Any part of a rupee consisting of **50 paise or more** shall be increased to **one rupee**.
  - Any part of a rupee consisting of **less than 50 paise** shall be disregarded.
- **Implementation in ColdChain360:** Line items compute tax with exact decimal precision (`Numeric(12, 2)`). The final invoice computes a dedicated `round_off_amount` so that `total_amount = subtotal + tax_amount + round_off_amount` is an exact integer in Rupees.

---

## 6. Proposed Database Architecture

The proposed Phase 4 database schema is modular, avoids duplicating existing inventory entities, and strictly enforces multi-tenant isolation.

```mermaid
erDiagram
    ORGANIZATIONS ||--o{ CUSTOMER_CONTRACTS : owns
    ORGANIZATIONS ||--o{ TARIFF_PLANS : owns
    ORGANIZATIONS ||--o{ INVOICES : issues
    ORGANIZATIONS ||--o{ PAYMENT_RECEIPTS : records
    CUSTOMERS ||--o{ CUSTOMER_CONTRACTS : enters
    CUSTOMERS ||--o{ INVOICES : billed_to
    CUSTOMERS ||--o{ PAYMENT_RECEIPTS : pays
    CUSTOMERS ||--o{ CUSTOMER_LEDGER_ENTRIES : tracks
    TARIFF_PLANS ||--o{ TARIFF_RATE_ITEMS : contains
    CUSTOMER_CONTRACTS ||--o{ TARIFF_PLANS : assigns
    BILLING_PERIODS ||--o{ BILLABLE_EVENTS : spans
    BILLABLE_EVENTS }o--|| INVOICE_LINE_ITEMS : converts_to
    INVOICES ||--o{ INVOICE_LINE_ITEMS : details
    INVOICES ||--o{ CREDIT_DEBIT_NOTES : adjusts
    INVOICES ||--o{ PAYMENT_ALLOCATIONS : settled_by
    PAYMENT_RECEIPTS ||--o{ PAYMENT_ALLOCATIONS : allocates
```

### 6.1 Database Models Specification

#### 1. `CustomerContract` (`customer_contracts`)
Captures commercial agreements, validity periods, and default billing terms.
- `id`: UUID (PK)
- `organization_id`: UUID (FK `organizations.id`, CASCADE, Index)
- `customer_id`: UUID (FK `customers.id`, RESTRICT, Index)
- `contract_number`: String(50), Unique per org
- `start_date`: Date, NOT NULL
- `end_date`: Optional[Date]
- `tariff_plan_id`: UUID (FK `tariff_plans.id`, RESTRICT)
- `billing_frequency`: Enum (`MONTHLY`, `SEASONAL`, `DAILY`)
- `pro_rata_basis`: Enum (`ACTUAL_DAYS`, `FIXED_30`)
- `credit_period_days`: Integer, default 15
- `take_or_pay_minimum_quantity`: Optional[Decimal(12, 2)]
- `take_or_pay_unit`: Optional[Enum(`CapacityUnit`)]
- `is_active`: Boolean, default True
- `terms_and_conditions`: Optional[Text]
- `created_at`, `updated_at`: TimestampMixin
- *Constraints:* `uq_customer_contracts_org_number`, `uq_customer_contracts_org_id`, Check `end_date IS NULL OR end_date >= start_date`.

#### 2. `TariffPlan` (`tariff_plans`) & `TariffRateItem` (`tariff_rate_items`)
Defines reusable price lists and specific line rates.
- **`TariffPlan`:**
  - `id`: UUID (PK)
  - `organization_id`: UUID (FK `organizations.id`, CASCADE, Index)
  - `name`: String(100), NOT NULL
  - `code`: String(50), NOT NULL
  - `description`: Optional[Text]
  - `is_default`: Boolean, default False
  - `is_active`: Boolean, default True
- **`TariffRateItem`:**
  - `id`: UUID (PK)
  - `organization_id`: UUID (FK `organizations.id`, CASCADE, Index)
  - `tariff_plan_id`: UUID (FK `tariff_plans.id`, CASCADE, Index)
  - `charge_type`: Enum (`STORAGE`, `INWARD_HANDLING`, `OUTWARD_HANDLING`, `WEIGHBRIDGE`, `RESERVATION_HOLD`, `RESTOCKING_FEE`, `ANCILLARY`)
  - `commodity`: Optional[String(100)] (NULL means applies to all commodities)
  - `unit`: Enum(`CapacityUnit`, or extended rate units: `BAGS`, `KG`, `CRATES`, `QUINTALS`, `METRIC_TONS`, `VEHICLE_SLIP`)
  - `unit_rate`: Numeric(12, 4), NOT NULL (e.g. ₹0.8500 / bag / day)
  - `rate_basis`: Enum (`PER_DAY`, `PER_MONTH`, `PER_SEASON`, `FLAT_PER_EVENT`)
  - `min_billable_units`: Optional[Numeric(12, 2)] (e.g. minimum 15 days)
  - `free_grace_units`: Optional[Numeric(12, 2)] (e.g. 3 free days)
  - `sac_code`: String(10), default "996721"
  - `is_gst_exempt`: Boolean, default True (for agricultural produce)
  - `gst_rate`: Numeric(5, 2), default 0.00 (e.g. 18.00 if taxable)
- *Constraints:* Check `unit_rate >= 0`, `gst_rate >= 0`.

#### 3. `BillingPeriod` (`billing_periods`)
Controls accounting calendar windows.
- `id`: UUID (PK)
- `organization_id`: UUID (FK `organizations.id`, CASCADE, Index)
- `period_code`: String(20), NOT NULL (e.g. `2026-M04`, `2026-SEASON-POTATO`)
- `start_date`: Date, NOT NULL
- `end_date`: Date, NOT NULL
- `status`: Enum (`OPEN`, `PROCESSING`, `CLOSED`)
- `closed_at`: Optional[DateTime(timezone=True)]
- `closed_by_user_id`: Optional[UUID]
- *Constraints:* `uq_billing_periods_org_code`, Check `end_date >= start_date`.

#### 4. `BillableEvent` (`billable_events`)
Pre-billing calculation ledger capturing operational source charges.
- `id`: UUID (PK)
- `organization_id`: UUID (FK `organizations.id`, CASCADE, Index)
- `customer_id`: UUID (FK `customers.id`, RESTRICT, Index)
- `billing_period_id`: Optional[UUID] (FK `billing_periods.id`, SET NULL, Index)
- `charge_type`: Enum (`STORAGE`, `INWARD_HANDLING`, `OUTWARD_HANDLING`, `WEIGHBRIDGE`, etc.)
- `source_entity_type`: String(50) (e.g. `GOODS_RECEIPT`, `OUTWARD_DISPATCH`, `INVENTORY_BATCH`, `BOOKING`)
- `source_entity_id`: UUID, NOT NULL, Index
- `event_date`: Date, NOT NULL, Index
- `description`: String(255), NOT NULL
- `quantity`: Numeric(12, 2), NOT NULL
- `unit`: String(20), NOT NULL
- `unit_rate`: Numeric(12, 4), NOT NULL
- `net_amount`: Numeric(12, 2), NOT NULL
- `sac_code`: String(10), NOT NULL
- `is_gst_exempt`: Boolean, NOT NULL
- `gst_rate`: Numeric(5, 2), NOT NULL
- `status`: Enum (`PENDING`, `INVOICED`, `CANCELLED`)
- `invoice_id`: Optional[UUID] (Index)
- *Constraints:* Unique idempotency constraint `uq_billable_events_dedup` on `(organization_id, charge_type, source_entity_type, source_entity_id, event_date)`.

#### 5. `Invoice` (`invoices`) & `InvoiceLineItem` (`invoice_line_items`)
Authoritative, immutable financial billing documents.
- **`Invoice`:**
  - `id`: UUID (PK)
  - `organization_id`: UUID (FK `organizations.id`, CASCADE, Index)
  - `customer_id`: UUID (FK `customers.id`, RESTRICT, Index)
  - `billing_period_id`: Optional[UUID] (FK `billing_periods.id`, RESTRICT)
  - `invoice_number`: String(16), NOT NULL, Index (Max 16 chars per Rule 46 of CGST Rules)
  - `financial_year`: String(10), NOT NULL (e.g. `2026-2027`)
  - `invoice_type`: Enum (`TAX_INVOICE`, `BILL_OF_SUPPLY`, `INVOICE_CUM_BILL`)
  - `invoice_date`: Date, NOT NULL
  - `due_date`: Date, NOT NULL
  - `status`: Enum (`DRAFT`, `APPROVED`, `ISSUED`, `PAID`, `PARTIALLY_PAID`, `OVERDUE`, `CANCELLED`)
  - `supplier_name`: String(255), NOT NULL
  - `supplier_gstin`: Optional[String(15)]
  - `supplier_state_code`: String(2), NOT NULL
  - `customer_name`: String(255), NOT NULL
  - `customer_gstin`: Optional[String(15)]
  - `customer_billing_address`: Text, NOT NULL
  - `place_of_supply_state_code`: String(2), NOT NULL
  - `is_inter_state`: Boolean, NOT NULL
  - `taxable_subtotal`: Numeric(12, 2), default 0.00
  - `exempt_subtotal`: Numeric(12, 2), default 0.00
  - `cgst_amount`: Numeric(12, 2), default 0.00
  - `sgst_amount`: Numeric(12, 2), default 0.00
  - `igst_amount`: Numeric(12, 2), default 0.00
  - `total_tax_amount`: Numeric(12, 2), default 0.00
  - `round_off_amount`: Numeric(12, 2), default 0.00
  - `total_amount`: Numeric(12, 2), NOT NULL (Integer Rupees)
  - `paid_amount`: Numeric(12, 2), default 0.00
  - `balance_amount`: Numeric(12, 2), NOT NULL
  - `created_by_user_id`: UUID, NOT NULL
  - `approved_by_user_id`: Optional[UUID]
  - `approved_at`: Optional[DateTime(timezone=True)]
  - `issued_at`: Optional[DateTime(timezone=True)]
  - `notes`: Optional[Text]
- **`InvoiceLineItem`:**
  - `id`: UUID (PK)
  - `organization_id`: UUID (FK `organizations.id`, CASCADE, Index)
  - `invoice_id`: UUID (FK `invoices.id`, CASCADE, Index)
  - `line_number`: Integer, NOT NULL
  - `charge_type`: String(50), NOT NULL
  - `description`: String(255), NOT NULL
  - `sac_code`: String(10), NOT NULL
  - `quantity`: Numeric(12, 2), NOT NULL
  - `unit`: String(20), NOT NULL
  - `unit_rate`: Numeric(12, 4), NOT NULL
  - `taxable_amount`: Numeric(12, 2), NOT NULL
  - `is_gst_exempt`: Boolean, default True
  - `gst_rate`: Numeric(5, 2), default 0.00
  - `cgst_amount`: Numeric(12, 2), default 0.00
  - `sgst_amount`: Numeric(12, 2), default 0.00
  - `igst_amount`: Numeric(12, 2), default 0.00
  - `total_amount`: Numeric(12, 2), NOT NULL
- *Constraints:* `uq_invoices_org_number_fy` on `(organization_id, invoice_number, financial_year)`. Check `total_amount >= 0`, `balance_amount >= 0`.

#### 6. `CreditDebitNote` (`credit_debit_notes`)
Statutory adjustments to issued invoices.
- `id`: UUID (PK)
- `organization_id`: UUID (FK `organizations.id`, CASCADE, Index)
- `customer_id`: UUID (FK `customers.id`, RESTRICT, Index)
- `original_invoice_id`: UUID (FK `invoices.id`, RESTRICT, Index)
- `note_number`: String(16), NOT NULL, Unique per org and FY
- `financial_year`: String(10), NOT NULL
- `note_type`: Enum (`CREDIT`, `DEBIT`)
- `note_date`: Date, NOT NULL
- `reason`: Enum (`DISCOUNT`, `OVERBILLING_CORRECTION`, `DAMAGED_GOODS_WAIVER`, `DEFICIENCY_IN_SERVICE`, `PRICE_REVISION`, `OTHER`)
- `reason_description`: Text, NOT NULL
- `taxable_amount`: Numeric(12, 2), NOT NULL
- `cgst_amount`: Numeric(12, 2), default 0.00
- `sgst_amount`: Numeric(12, 2), default 0.00
- `igst_amount`: Numeric(12, 2), default 0.00
- `total_amount`: Numeric(12, 2), NOT NULL
- `issued_by_user_id`: UUID, NOT NULL
- `created_at`: DateTime(timezone=True)

#### 7. `PaymentReceipt` (`payment_receipts`) & `PaymentAllocation` (`payment_allocations`)
Cash and banking receipts with invoice settlement mappings.
- **`PaymentReceipt`:**
  - `id`: UUID (PK)
  - `organization_id`: UUID (FK `organizations.id`, CASCADE, Index)
  - `customer_id`: UUID (FK `customers.id`, RESTRICT, Index)
  - `receipt_number`: String(50), NOT NULL, Unique per org
  - `payment_date`: Date, NOT NULL
  - `payment_mode`: Enum (`NEFT`, `RTGS`, `IMPS`, `UPI`, `CHEQUE`, `CASH`, `BANK_TRANSFER`)
  - `reference_number`: Optional[String(100)] (UTR / Cheque number)
  - `bank_name`: Optional[String(100)]
  - `amount`: Numeric(12, 2), NOT NULL
  - `unallocated_amount`: Numeric(12, 2), NOT NULL
  - `recorded_by_user_id`: UUID, NOT NULL
  - `status`: Enum (`RECORDED`, `CLEARED`, `BOUNCED`, `CANCELLED`)
- **`PaymentAllocation`:**
  - `id`: UUID (PK)
  - `organization_id`: UUID (FK `organizations.id`, CASCADE, Index)
  - `payment_receipt_id`: UUID (FK `payment_receipts.id`, CASCADE, Index)
  - `invoice_id`: UUID (FK `invoices.id`, RESTRICT, Index)
  - `allocated_amount`: Numeric(12, 2), NOT NULL
  - `allocated_at`: DateTime(timezone=True), server_default=now()
- *Constraints:* Check `amount > 0`, `allocated_amount > 0`, `unallocated_amount >= 0`.

#### 8. `CustomerLedgerEntry` (`customer_ledger_entries`)
Append-only double-entry financial ledger for real-time customer balances.
- `id`: UUID (PK)
- `organization_id`: UUID (FK `organizations.id`, CASCADE, Index)
- `customer_id`: UUID (FK `customers.id`, RESTRICT, Index)
- `entry_date`: Date, NOT NULL, Index
- `entry_type`: Enum (`INVOICE`, `PAYMENT`, `CREDIT_NOTE`, `DEBIT_NOTE`, `OPENING_BALANCE`)
- `reference_id`: UUID, NOT NULL (ID of invoice, payment, or credit/debit note)
- `reference_number`: String(50), NOT NULL (e.g. `INV/26-27/00142`)
- `description`: String(255), NOT NULL
- `debit_amount`: Numeric(12, 2), default 0.00 (increases customer liability)
- `credit_amount`: Numeric(12, 2), default 0.00 (decreases customer liability)
- `running_balance`: Numeric(12, 2), NOT NULL (Net outstanding balance)
- `created_at`: DateTime(timezone=True), server_default=now()

---

## 7. Proposed API & RBAC Design

### 7.1 Role-Based Access Control Matrix

| Endpoint Group | Action | OWNER | WAREHOUSE_MANAGER | STAFF | CUSTOMER |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **Tariff Plans** | Create / Edit / Delete Tariffs | **ALLOW** | **ALLOW** | DENY (403) | DENY (403) |
| **Tariff Plans** | View Tariffs & Rate Cards | **ALLOW** | **ALLOW** | **ALLOW** | DENY (403) |
| **Customer Contracts** | Create / Amend Contracts | **ALLOW** | **ALLOW** | DENY (403) | DENY (403) |
| **Customer Contracts** | View Customer Contract | **ALLOW** | **ALLOW** | **ALLOW** | Sandboxed to own contract |
| **Billing Period** | Open / Close Billing Period | **ALLOW** | **ALLOW** | DENY (403) | DENY (403) |
| **Billing Runs** | Trigger Billing Run / Preview | **ALLOW** | **ALLOW** | DENY (403) | DENY (403) |
| **Draft Invoices** | Review / Adjust Drafts | **ALLOW** | **ALLOW** | DENY (403) | DENY (403) |
| **Invoices** | Approve Draft / Issue Invoice | **ALLOW** | **ALLOW** | DENY (403) | DENY (403) |
| **Invoices** | View Issued Invoices & PDFs | **ALLOW** | **ALLOW** | **ALLOW** | Sandboxed to own invoices |
| **Credit / Debit Notes** | Issue Credit / Debit Note | **ALLOW** | **ALLOW** | DENY (403) | DENY (403) |
| **Payments** | Record / Allocate Payment | **ALLOW** | **ALLOW** | **ALLOW** | DENY (403) |
| **Customer Ledger** | View Customer Statement | **ALLOW** | **ALLOW** | **ALLOW** | Sandboxed to own statement |

### 7.2 REST API Endpoint Specifications

#### Tariffs & Contracts (`/api/v1/tariffs`, `/api/v1/contracts`)
- `GET /api/v1/tariffs`: List tariff plans for organization.
- `POST /api/v1/tariffs`: Create a new tariff plan with rate items.
- `GET /api/v1/tariffs/{id}`: Get tariff plan details.
- `PUT /api/v1/tariffs/{id}`: Update tariff plan rates (effective-dated).
- `GET /api/v1/contracts`: List customer commercial contracts.
- `POST /api/v1/contracts`: Create customer contract with assigned tariff plan.
- `GET /api/v1/contracts/customer/{customer_id}`: Get active contract for a customer.

#### Billing Operations (`/api/v1/billing`)
- `POST /api/v1/billing/periods`: Create/open a new billing period.
- `POST /api/v1/billing/preview`: Calculate simulated unbilled charges for customer/period without persisting invoices.
- `POST /api/v1/billing/run`: Execute batch billing run to generate `DRAFT` invoices for a period.

#### Invoices (`/api/v1/invoices`)
- `GET /api/v1/invoices`: List paginated invoices with filter by customer, status, date range, overdue flag.
- `GET /api/v1/invoices/{id}`: Get full invoice details, line items, and payment allocations.
- `PUT /api/v1/invoices/{id}/approve`: Transition invoice from `DRAFT` to `APPROVED`.
- `POST /api/v1/invoices/{id}/issue`: Issue approved invoice, consuming atomic FY serial number.
- `GET /api/v1/invoices/{id}/pdf`: Generate / download GST-compliant Tax Invoice PDF.

#### Credit & Debit Notes (`/api/v1/credit-notes`, `/api/v1/debit-notes`)
- `POST /api/v1/credit-notes`: Issue a Credit Note against an issued invoice.
- `POST /api/v1/debit-notes`: Issue a Debit Note against an issued invoice.
- `GET /api/v1/credit-notes/{id}`: Get credit note details.

#### Payments & Collections (`/api/v1/payments`)
- `POST /api/v1/payments`: Record a new payment receipt from customer.
- `POST /api/v1/payments/{id}/allocate`: Allocate payment receipt to one or more outstanding invoices.
- `GET /api/v1/payments/customer/{customer_id}`: List payment history for customer.

#### Financial Statements (`/api/v1/statements`)
- `GET /api/v1/statements/customer/{customer_id}`: Retrieve customer ledger running balance statement.
- `GET /api/v1/statements/aging`: Retrieve Accounts Receivable (AR) aging summary (Current, 1–30, 31–60, 61–90, 90+ days).

---

## 8. Financial Integrity Risks & Mitigation

| # | Financial Integrity Risk | Impact | Architectural Mitigation |
| :-: | :--- | :--- | :--- |
| **1** | **Mutating Historical Invoices:** Operational updates (e.g. late GRN weight correction or tariff amendment) altering previously issued invoices. | Severe statutory violation under CGST Act; tax discrepancy during GST audits. | **Statutory Immutability:** Strict database and service-level rules: once `status == 'ISSUED'`, invoices and lines are read-only. All corrections require Credit/Debit Notes. |
| **2** | **Duplicate Billing on Retries:** A billing batch run times out or is re-triggered, creating multiple charges for the same storage period. | Overbilling customer; duplicate revenue inflation. | **Composite Idempotency Keys:** `BillableEvent` records enforce unique constraints on `(org_id, charge_type, source_id, event_date)`. Billing runs transition events to `INVOICED` inside an ACID transaction. |
| **3** | **Daily Rate Truncation Error:** Storing daily storage rates with 2 decimal places (e.g. ₹0.85 instead of ₹0.8525). | Cumulative error of ₹250.00 per 1,000 bags per month across thousands of bags. | **`Numeric(12, 4)` Precision:** Unit tariff rates must use 4 decimal places. Final line amounts use 2 decimal places. |
| **4** | **Race Condition on Invoice Numbering:** Concurrent users issuing invoices in parallel getting duplicate or gapped invoice numbers. | Breach of Rule 46(b) of CGST Rules (must be consecutive without gaps). | **Atomic Document Sequencing:** Extend `DocumentSequence` using PostgreSQL `SELECT ... FOR UPDATE` row-level locks on `(org_id, 'INVOICE', financial_year)`. |
| **5** | **Misclassification of Agricultural vs Processed Produce:** Invoicing processed food or space leases as exempt agricultural storage. | Tax liability penalty of 18% GST + 18% per annum interest under Section 50 of CGST Act. | **Dual Tax Configuration:** Commodity-level and Tariff-level explicit `is_gst_exempt` and `gst_rate` flags with clear audit documentation. |
| **6** | **Unallocated Payments Discrepancy:** Customer pays ₹1,00,000 via NEFT, but allocations to specific invoices do not sum to total. | Inaccurate outstanding balance; cash discrepancy. | **Double-Entry Ledger:** `PaymentReceipt.unallocated_amount` tracked; `CustomerLedgerEntry` records single credit for payment; invoice balance updated via allocation transaction. |

---

## 9. Comprehensive Testing Strategy

To ensure absolute financial and statutory correctness, Phase 4 must incorporate tests across all operational edge cases:

1. **Tariff Assignment & Effective Dates:**
   - Verify fallback hierarchy: Customer Contract $\rightarrow$ Commodity Tariff $\rightarrow$ Default Tariff.
   - Verify rate change mid-month splits billing periods accurately into pre- and post-effective date intervals.
2. **Storage Calculations & Pro-Rata:**
   - Full month stay: 100 bags stored Jan 1–Jan 31 bills exactly 1 monthly rate.
   - Partial month: 100 bags stored Jan 10–Jan 31 evaluated under both `ACTUAL_DAYS` (22/31) and `FIXED_30` (22/30).
   - Partial dispatches: 400 bags opening; 100 bags dispatched on day 15; verify remaining 300 bags billed for day 16–end.
   - Returns to stock: 10 bags returned to stock; verify storage charges resume on restitution slot.
3. **Handling & Weighbridge Calculations:**
   - Verify GRN approval generates 1 inward handling charge and 1 weighbridge charge.
   - Verify gate pass departure generates outward handling charge.
4. **GST Logic (Intra vs Inter-State & Exemption):**
   - Intra-state taxable supply (e.g. MH to MH): 9% CGST + 9% SGST calculated.
   - Inter-state taxable supply (e.g. MH to GJ): 18% IGST calculated.
   - Agricultural produce (e.g. Potato, Apple): 0% GST (Exempt), classified under Bill of Supply / Exempt line items.
   - Invoice with mixed items (exempt potato storage + taxable weighbridge): verify CGST/SGST applied only to weighbridge taxable value.
5. **Invoice Immutability & Numbering:**
   - Attempt to update or delete an `ISSUED` invoice $\rightarrow$ must raise HTTP 403 / IntegrityError.
   - Verify consecutive serial numbering with zero gaps under concurrent invoice issuance.
   - Verify format does not exceed 16 characters (`INV/26-27/XXXXX`).
6. **Credit / Debit Notes:**
   - Issue Credit Note for ₹5,000 against a ₹20,000 invoice. Verify customer outstanding balance drops to ₹15,000 and original invoice reflects credit.
7. **Payment Recording & Allocation:**
   - Record ₹50,000 payment; allocate ₹30,000 to Inv 1, ₹20,000 to Inv 2. Verify both invoices marked `PAID` and `unallocated_amount = 0`.
   - Partial payment: Record ₹10,000 on a ₹25,000 invoice; invoice transitions to `PARTIALLY_PAID` with balance ₹15,000.
8. **Tenant Isolation:**
   - Verify Organization B user cannot view, allocate payments to, or draft invoices for Organization A.
   - Verify Customer role cannot access invoices of other customers or internal draft billing previews.

---

## 10. Recommended Phase 4 Implementation Plan

To ensure manageable, test-driven execution with clean Git checkpoints, Phase 4 should be divided into the following sequential sub-phases:

```
Phase 4A: Architecture & Business Rules Audit (Current Phase — Complete)
   │
   ▼
Phase 4B: Customer Tariff Plans & Commercial Contracts
   - Add GST/financial fields to Organization and Customer models
   - Implement TariffPlan, TariffRateItem, and CustomerContract models & migrations
   - Build Tariff & Contract CRUD endpoints and RBAC tests
   │
   ▼
Phase 4C: Billable Event Engine & Storage Billing Calculations
   - Implement BillableEvent model and automated event generation hooks (GRN, Dispatch, Daily Snapshot)
   - Implement billing cycle calculators (Daily, Monthly, Seasonal, Pro-Rata, Min Days, Free Days)
   - Implement Billing Preview API
   │
   ▼
Phase 4D: Invoice Generation, GST Invoicing & Credit/Debit Notes
   - Implement Invoice, InvoiceLineItem, and CreditDebitNote models & migrations
   - Implement sequential FY invoice numbering (`DocumentSequence`)
   - Implement Draft -> Approval -> Issue lifecycle with Rule 46 compliance & immutability locks
   │
   ▼
Phase 4E: Payment Receipts, Invoice Allocation & Customer Ledgers
   - Implement PaymentReceipt, PaymentAllocation, and CustomerLedgerEntry models
   - Implement FIFO and explicit invoice allocation logic
   - Implement running balance calculation and accounts receivable tracking
   │
   ▼
Phase 4F: Commercial Dashboards, Reports & Customer Billing Statements
   - Implement Accounts Receivable Aging Report (0–30, 31–60, 61–90, 90+ days)
   - Implement Customer Financial Statement API and CSV export
   - Implement Frontend Commercial & Billing Screens (Invoices, Payments, Tariffs)
   - Perform end-to-end integration and statutory correctness audit
```

---

## 11. Explicit Limitations & Documented Assumptions

1. **Tax Professional Consultation Requirement:**
   - While statutory citations (Notification 12/2017-CT(R), Notification 11/2017-CT(R), Section 12 IGST Act) are authoritative, cold storage operators must confirm with their qualified Chartered Accountant / Tax Advisor whether their specific operations qualify as warehousing (bailment) versus space leasing.
2. **E-Invoicing and E-Way Bill Integration:**
   - For businesses with aggregate annual turnover exceeding ₹5 Crore, Section 48(4) of the CGST Rules mandates reporting B2B invoices to the Invoice Registration Portal (IRP) for generating an Invoice Reference Number (IRN) and signed QR code.
   - For Phase 4 MVP, the database includes fields for `irn` and `qr_code_data`, but direct live API integration with the NIC / IRP portal is deferred to an Enterprise Integration phase.
3. **Payment Gateway Integration:**
   - Phase 4 focuses on recording and allocating real-world B2B offline payments (NEFT, RTGS, IMPS, UPI, Cheques). Integration with third-party merchant payment gateways (e.g. Razorpay, Cashfree) for customer portal online checkout will be scoped as an add-on module.

---

### Audit Sign-Off
- **Phase 4A Architecture Audit Status:** **APPROVED WITH DOCUMENTED LIMITATIONS**
- **Git Checkpoint:** Clean, preserved at `88d48c4`
- **Ready to proceed to Phase 4B upon user review and approval.**
