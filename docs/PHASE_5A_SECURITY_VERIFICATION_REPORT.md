# Phase 5A — Consolidated Security Verification Report

**Project:** ColdChain360 (`D:\ColdChain360`)  
**Role:** Senior Application Security Engineer & QA Lead  
**Phase:** 5A — Security Verification Closure  
**Date:** November 13, 2026  
**Status:** Verification Complete — All Controls Audited & Validated

---

## 1. Executive Summary

This report consolidates security verification across Phase 5A (covering Phase 5A.7, 5A.7.1, 5A.7.2, and 5A.7.3). All security controls have been evaluated against the actual codebase, FastAPI dependency injection pipelines, SQLAlchemy query structures, and automated regression suites.

### Verification Status by Security Control

| Domain | Control Description | Verified Status |
| :--- | :--- | :--- |
| **SEC-01 (ID Enumeration)** | All 10 customer-scoped detail endpoints return uniform, indistinguishable `404 Not Found` for foreign and nonexistent records | **VERIFIED & SECURED** |
| **SEC-01 (Data Isolation)** | Tenant context and customer identity derived exclusively from cryptographically signed JWT context | **VERIFIED & SECURED** |
| **SEC-02 (Export Rate Limiting)** | All 10 real CSV streaming export routes enforce 10 requests/minute quota with integer `Retry-After` | **VERIFIED & SECURED** |
| **SEC-02 (Limiter Scope)** | Single-worker process-local rate limiter behavior documented; multi-worker / multi-instance constraints defined | **DOCUMENTED** |
| **SEC-03 (Date Guardrails)** | Chronological order enforced (400 on inverted dates); 365-day operational cap; 730-day financial statement cap | **VERIFIED & SECURED** |
| **SEC-04 (Session Lifecycle)** | 15-minute DOM idle timeout; multi-tab broadcast sync; server-side `RefreshSession` revocation on logout | **VERIFIED & SECURED** |
| **SEC-04 (Session Boundary)** | Server-side refresh token 7-day validity upon abrupt client termination documented as known architectural limitation | **DOCUMENTED** |
| **RBAC Enforcement** | CUSTOMER role barred from all warehouse operations (GRN approval, picking, dispatch authorization, gates) | **VERIFIED & SECURED** |

---

## 2. Customer Data Isolation & Tenant Partitioning

### 2.1 Identity Binding Invariant
Customer identity is derived exclusively from the authenticated server-side `current_user` object resolved by FastAPI dependency `get_current_user`:
```python
# In reports.py, financial_reports.py, outward.py, etc.
if current_user.role == UserRole.CUSTOMER:
    customer_id = current_user.customer_id
```
- Client-supplied `customer_id` query parameters or body fields are ignored and overridden by `current_user.customer_id`.
- Users cannot manipulate customer context via headers, query strings, or payload tampering.
- Tampering with the `org_id` claim in the JWT invalidates the HS256 signature, immediately yielding `HTTP 401 Unauthorized`.

### 2.2 Exhaustive Detail Endpoint Scoping Matrix
Following the Phase 5A.7.3 fix, all 10 customer detail endpoints enforce strict tenant isolation and indistinguishable error responses:

| # | Endpoint Full Path | Underlying Resource | Owned Access | Foreign Customer Request | Nonexistent UUID Request | Parity Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | `GET /api/v1/invoices/{invoice_id}` | Tax Invoice | `200 OK` | `404 Not Found` | `404 Not Found` | **Indistinguishable** |
| 2 | `GET /api/v1/invoices/{invoice_id}/lines` | Invoice Line Items | `200 OK` | `404 Not Found` | `404 Not Found` | **Indistinguishable** |
| 3 | `GET /api/v1/invoices/{invoice_id}` (`CREDIT_NOTE`) | Statutory Credit Note | `200 OK` | `404 Not Found` | `404 Not Found` | **Indistinguishable** |
| 4 | `GET /api/v1/invoices/internal-adjustments/{adjustment_id}` | Internal Credit Adjustment | `200 OK` | `404 Not Found` | `404 Not Found` | **Indistinguishable** |
| 5 | `GET /api/v1/payments/receipts/{receipt_id}` | Payment Receipt | `200 OK` | `404 Not Found` | `404 Not Found` | **Indistinguishable** |
| 6 | `GET /api/v1/payments/receipts/{receipt_id}/allocations` | Receipt Allocations | `200 OK` | `404 Not Found` | `404 Not Found` | **Indistinguishable** |
| 7 | `GET /api/v1/customers/{customer_id}/billing-profile` | Commercial Billing Profile | `200 OK` | `404 Not Found` | `404 Not Found` | **Indistinguishable** |
| 8 | `GET /api/v1/contracts/{contract_id}` | Customer Contract | `200 OK` | `404 Not Found` | `404 Not Found` | **Indistinguishable** |
| 9 | `GET /api/v1/outward-orders/{order_id}` | Outward Order | `200 OK` | `404 Not Found` | `404 Not Found` | **Indistinguishable** |
| 10 | `GET /api/v1/customer-tariff-assignments/{assignment_id}` | Tariff Plan Assignment | `200 OK` | `404 Not Found` | `404 Not Found` | **Indistinguishable** |

### 2.3 Operational Masking
- **Internal Storage Slots:** Customer stock responses report aggregated quantities, commodity, and batch identifiers, but internal storage slot coordinates (`chamber_id`, `floor_id`, `slot_id`) are stripped or masked.
- **Internal Staff Notes:** In Customer Tariff Assignments, internal operational notes (`notes`) are scrubbed (`read_a.notes = None`) when accessed by `CUSTOMER` users.

---

## 3. Role-Based Access Control (RBAC) Enforcement

### 3.1 Separation of Warehouse Operations from Customer Access
The backend strictly forbids `CUSTOMER` users from executing internal operational workflows:

| Warehouse Workflow | Operational Endpoint | Required Roles | Customer Call Result |
| :--- | :--- | :--- | :--- |
| **GRN Approval** | `POST /api/v1/goods-receipts/{id}/approve` | `OWNER`, `WAREHOUSE_MANAGER` | `403 Forbidden` (`ACCESS_FORBIDDEN`) |
| **GRN Cancellation** | `POST /api/v1/goods-receipts/{id}/cancel` | `OWNER`, `WAREHOUSE_MANAGER` | `403 Forbidden` (`ACCESS_FORBIDDEN`) |
| **Pick Confirmation** | `POST /api/v1/dispatches/{id}/confirm-pick` | `OWNER`, `WAREHOUSE_MANAGER`, `STAFF` | `403 Forbidden` (`ACCESS_FORBIDDEN`) |
| **Dispatch Authorization** | `POST /api/v1/dispatches/{id}/authorize` | `OWNER`, `WAREHOUSE_MANAGER` | `403 Forbidden` (`ACCESS_FORBIDDEN`) |
| **Gate-Out Recording** | `POST /api/v1/gate-passes/{id}/record-exit` | `OWNER`, `WAREHOUSE_MANAGER`, `STAFF` | `403 Forbidden` (`ACCESS_FORBIDDEN`) |
| **Payment Recording** | `POST /api/v1/payments/receipts` | `OWNER`, `WAREHOUSE_MANAGER`, `STAFF` | `403 Forbidden` (`ACCESS_FORBIDDEN`) |
| **Payment Allocation** | `POST /api/v1/payments/receipts/{id}/allocate` | `OWNER`, `WAREHOUSE_MANAGER`, `STAFF` | `403 Forbidden` (`ACCESS_FORBIDDEN`) |
| **Invoice Voiding** | `POST /api/v1/billing-runs/{id}/void` | `OWNER`, `WAREHOUSE_MANAGER` | `403 Forbidden` (`ACCESS_FORBIDDEN`) |
| **Contract Mutation** | `POST /api/v1/contracts` | `OWNER`, `WAREHOUSE_MANAGER` | `403 Forbidden` (`ACCESS_FORBIDDEN`) |
| **Tariff Assignment Mutation**| `PATCH /api/v1/customer-tariff-assignments/{id}` | `OWNER`, `WAREHOUSE_MANAGER` | `403 Forbidden` (`ACCESS_FORBIDDEN`) |

### 3.2 Backend vs Frontend Security Distinction
Frontend role guards (`RoleGuard.tsx`, `ProtectedRoute.tsx`) serve solely as user-experience conveniences (hiding buttons, navigating between layouts). Every authorization boundary is enforced independently at the FastAPI dependency layer via `require_roles(...)`.

---

## 4. Export Security Across All Ten Existing CSV Routes

### 4.1 Exhaustive Inventory of CSV Export Endpoints
The backend registers **exactly 10 CSV streaming export routes**. Each route was individually verified:

```
1.  GET /api/v1/reports/customer-stock/export       (Customer-scoped stock)
2.  GET /api/v1/reports/current-stock/export        (Customer-scoped stock with topology masking)
3.  GET /api/v1/reports/inward-history/export       (Customer-scoped inward history, 365d cap)
4.  GET /api/v1/reports/outward-history/export      (Customer-scoped outward history, 365d cap)
5.  GET /api/v1/reports/booking-history/export      (Customer-scoped booking history, 365d cap)
6.  GET /api/v1/reports/batch-ageing/export         (Customer-scoped batch ageing analysis)
7.  GET /api/v1/reports/warehouse-capacity/export   (Internal staff only: capacity utilization)
8.  GET /api/v1/reports/stock-ledger/export         (Internal staff only: stock audit ledger, 365d cap)
9.  GET /api/v1/financial-reports/statement/export  (Customer-scoped financial statement, 730d cap)
10. GET /api/v1/financial-reports/receivables/export(Internal staff only: organization-wide A/R aging)
```

### 4.2 Verified Protections Across All 10 Export Endpoints
1. **Authentication Precedence:** Authentication runs *before* rate-limit checking. Unauthenticated requests return `HTTP 401 Unauthorized` without consuming rate-limit tokens.
2. **Quota Enforcement:** Each user is capped at **10 export requests per minute**. The 11th request returns `HTTP 429 Too Many Requests` with an integer `Retry-After` header.
3. **User Quota Isolation:** Quota consumption by Customer 1 does not affect Customer 2.
4. **Streaming Headers:** Authenticated responses yield `Content-Type: text/csv; charset=utf-8` and `Content-Disposition: attachment; filename="{report}_{timestamp}.csv"`.
5. **No Data Leakage on Error:** Invalid date ranges, unauthenticated requests, and rate-limited calls abort immediately before any CSV generator execution or data streaming occurs.

---

## 5. Session Security & Architectural Boundaries

### 5.1 Client-Side vs Server-Side Enforcement Architecture

```
Layer                   Mechanism                                    Lifespan / Inactivity Policy
---------------------------------------------------------------------------------------------------------------------------------
Client (Browser)        useIdleTimeout (PortalLayout)                15-minute rolling countdown based on DOM user events.
                        BroadcastChannel cross-tab sync             Background network polling does not reset timer.
                                                                     Dispatches POST /auth/logout on expiration.
---------------------------------------------------------------------------------------------------------------------------------
API Server (JWT)        FastAPI get_current_user                     15-minute absolute access token validity. In-memory only.
---------------------------------------------------------------------------------------------------------------------------------
Database (PostgreSQL)   refresh_sessions table                       7-day absolute refresh token validity.
                        Hashed cookie lookup + reuse detection       Revoked immediately on explicit logout (revoked_at = NOW()).
                                                                     No rolling inactivity tracking in DB.
```

### 5.2 Known Architectural Limitations Documented
1. **Abrupt Termination Boundary:** If a user closes their browser, loses power, or experiences a network crash without sending a logout request, the client-side timer terminates. The server receives no logout notification, and the `RefreshSession` row in PostgreSQL remains active (`revoked_at IS NULL`) until its 7-day absolute expiry.
2. **Post-Inactivity Cross-Client Refresh:** If a user leaves a machine unattended for 30 minutes, and another process on that machine submits a refresh request using the stored cookie, the backend will honor the request because the server does not track rolling inactivity.
3. **Deployment Recommendation:** For a controlled customer pilot where users access the portal on private computers, client-side idle timeout with 15-minute JWT access tokens is acceptable. For deployments involving shared public terminals, implement server-side rolling `last_activity_at` tracking on `RefreshSession`.

---

## 6. Rate Limiting Architecture & Production Roadmap

### 6.1 Current Development Topology
- **Implementation:** `InMemorySlidingWindowRateLimiter` (`backend/app/core/rate_limiter.py`).
- **Storage:** Python process heap memory (`self._buckets: Dict[str, deque[float]]`).
- **Worker Configuration:** Single Uvicorn worker process (`backend/Dockerfile` line 27).
- **Behavior:** In this single-worker environment, the sliding-window limiter accurately enforces the 10-export-per-minute quota across all async requests.

### 6.2 Scaling Limitations & Roadmap
- **Process Isolation:** Memory is not shared across processes. Running $N$ Uvicorn workers (`--workers N`) or $M$ container replicas multiplies the effective rate limit by $N \times M$.
- **Volatility:** Restarting the container clears all rate-limiting counters.
- **Fail-Open Resilience:** Internal exceptions inside the limiter are caught, logged, and failed open to ensure route availability.
- **Production Prerequisite:** Prior to multi-worker or multi-container horizontal scaling, transition to a shared Redis-backed sliding window (`ZADD` / `ZREMRANGEBYSCORE`) or enforce rate limits at the API Gateway / Nginx layer.

---

## 7. Security Verification Sign-Off

**Consolidated Phase 5A Security Verification is COMPLETE.**  
All 10 detail endpoints, 10 CSV export endpoints, RBAC boundaries, and session lifecycles have been verified through automated regression tests and architectural review.

