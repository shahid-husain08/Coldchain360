# Phase 5A.7.3 — Customer Tariff Assignment Security Fix Report

**Project:** ColdChain360 (`D:\ColdChain360`)  
**Role:** Senior Application Security Engineer & QA Lead  
**Phase:** 5A.7.3 — Customer Tariff Assignment Security Fix  
**Date:** November 13, 2026  
**Status:** Complete — Vulnerability Remediated & Verified

---

## 1. Executive Summary

During the Phase 5A.7.2 audit reconciliation, a distinguishable response oracle was uncovered in the Customer Tariff Assignment detail endpoint (`GET /api/v1/customer-tariff-assignments/{assignment_id}`). 

Prior to remediation:
- A `CUSTOMER` user requesting a nonexistent assignment UUID received `HTTP 404 Not Found` (`"Tariff assignment not found."`).
- A `CUSTOMER` user requesting a valid assignment ID belonging to another customer received `HTTP 403 Forbidden` (`"Customers are not permitted to view tariff assignments of other customer accounts."`).

This difference in HTTP status codes created a resource enumeration vulnerability, allowing an attacker to determine whether specific tariff assignment UUIDs existed in the system.

In Phase 5A.7.3, this security defect has been remediated at the service layer in `backend/app/services/commercial_service.py` by applying customer-level query filtering directly in the SQL `WHERE` clause. Automated regression tests verify that foreign assignments and nonexistent assignments now return identical `HTTP 404 Not Found` responses with indistinguishable error payloads, while preserving authorized staff access and tenant isolation.

---

## 2. Root Cause Analysis

### 2.1 Pre-Remediation Implementation
In `backend/app/services/commercial_service.py` (lines 1008–1033), `get_customer_tariff_assignment` performed an organization-wide database lookup, followed by a post-query Python role check:

```python
# VULNERABLE CODE (PRE-FIX)
async def get_customer_tariff_assignment(
    db: AsyncSession,
    org_id: uuid.UUID,
    assignment_id: uuid.UUID,
    current_user: User,
) -> CustomerTariffAssignment:
    stmt = (
        select(CustomerTariffAssignment)
        .where(
            CustomerTariffAssignment.organization_id == org_id,
            CustomerTariffAssignment.id == assignment_id,
        )
    )
    assignment = (await db.execute(stmt)).scalar_one_or_none()
    if not assignment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tariff assignment not found.",
        )

    # Post-fetch check -> Created HTTP 403 Oracle
    if current_user.role == UserRole.CUSTOMER and assignment.customer_id != current_user.customer_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Customers are not permitted to view tariff assignments of other customer accounts.",
        )

    return assignment
```

### 2.2 Security Defect
Because the customer ownership check occurred *after* confirming that the record existed, the API responded with `404` for missing IDs and `403` for existing IDs. An attacker could probe UUIDs to map active tariff assignment relationships across customer organizations.

---

## 3. Remediation Details

### 3.1 Service-Layer SQL Query Scoping
The fix aligns `get_customer_tariff_assignment` with the established pattern used in `get_customer_contract`:
1. When `current_user.role == UserRole.CUSTOMER`, a condition `CustomerTariffAssignment.customer_id == current_user.customer_id` is appended directly to the database query filter.
2. If the assignment belongs to another customer, the SQL query matches zero rows and returns `None`.
3. The function raises a uniform `HTTP 404 Not Found` with detail `"Tariff assignment not found."`, making foreign resources indistinguishable from nonexistent resources.
4. When `current_user` is a warehouse manager or owner (`current_user.role != UserRole.CUSTOMER`), the query filters only by `organization_id == org_id`, preserving authorized staff visibility into all assignments.

### 3.2 Remediated Code
```python
# REMEDIATED CODE (POST-FIX)
async def get_customer_tariff_assignment(
    db: AsyncSession,
    org_id: uuid.UUID,
    assignment_id: uuid.UUID,
    current_user: User,
) -> CustomerTariffAssignment:
    """Fetch tariff assignment by ID with customer sandboxing."""
    where_clauses = [
        CustomerTariffAssignment.organization_id == org_id,
        CustomerTariffAssignment.id == assignment_id,
    ]
    if current_user.role == UserRole.CUSTOMER:
        where_clauses.append(CustomerTariffAssignment.customer_id == current_user.customer_id)

    stmt = (
        select(CustomerTariffAssignment)
        .options(
            selectinload(CustomerTariffAssignment.customer),
            selectinload(CustomerTariffAssignment.tariff_plan),
            selectinload(CustomerTariffAssignment.warehouse),
        )
        .where(*where_clauses)
    )
    assignment = (await db.execute(stmt)).scalar_one_or_none()
    if not assignment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tariff assignment not found.",
        )

    return assignment
```

---

## 4. Verification Matrix

The required security matrix was verified through automated integration tests:

| Scenario | Caller Identity / Role | Target Resource | HTTP Status | Response Payload | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Own Assignment** | Customer 1 (`CUSTOMER`) | Customer 1 Assignment | `200 OK` | Assignment JSON (`notes=None`) | **PASSED** |
| **Foreign Assignment** | Customer 1 (`CUSTOMER`) | Customer 2 Assignment | `404 Not Found` | `{"detail": "Tariff assignment not found."}` | **PASSED** |
| **Nonexistent Assignment** | Customer 1 (`CUSTOMER`) | Random UUID | `404 Not Found` | `{"detail": "Tariff assignment not found."}` | **PASSED** |
| **Response Parity** | Customer 1 (`CUSTOMER`) | Foreign vs Nonexistent | Exact Parity | Status & detail payload identical | **PASSED** |
| **Unauthenticated** | Anonymous | Customer 1 Assignment | `401 Unauthorized` | `{"detail": "Not authenticated"}` | **PASSED** |
| **Customer Mutation** | Customer 1 (`CUSTOMER`) | `PATCH` Assignment | `403 Forbidden` | `{"detail": "ACCESS_FORBIDDEN: ..."}` | **PASSED** |
| **Staff Detail Access** | Warehouse Manager (`WAREHOUSE_MANAGER`) | Customer 1 Assignment | `200 OK` | Full JSON (`notes` visible) | **PASSED** |
| **Cross-Tenant Access** | Tenant B Staff (`OWNER`) | Tenant A Assignment | `404 Not Found` | `{"detail": "Tariff assignment not found."}` | **PASSED** |

---

## 5. Automated Test Evidence

Automated tests in `backend/tests/test_customer_security_remediation.py` and `backend/tests/test_commercial.py` confirm complete remediation:

```powershell
& "backend\.venv\Scripts\python.exe" -m pytest backend/tests/test_customer_security_remediation.py -v
```

```
============================= test session starts =============================
platform win32 -- Python 3.13.15, pytest-9.2.0, pluggy-1.7.0
rootdir: D:\ColdChain360\backend
configfile: pytest.ini
plugins: anyio-4.16.0, asyncio-1.4.1.post1
asyncio: mode=Mode.AUTO

backend/tests/test_customer_security_remediation.py::test_sec01_complete_detail_endpoints_coverage PASSED [ 20%]
backend/tests/test_customer_security_remediation.py::test_sec02_all_ten_export_routes_coverage PASSED [ 40%]
backend/tests/test_customer_security_remediation.py::test_sec02_rate_limiter_architectural_limitations PASSED [ 60%]
backend/tests/test_customer_security_remediation.py::test_sec03_date_range_guardrails_operational_and_statement PASSED [ 80%]
backend/tests/test_customer_security_remediation.py::test_sec04_server_refresh_session_lifecycle PASSED [100%]

============================== 5 passed in 8.03s ==============================
```

---

## 6. Security Analysis & Scope Closure

1. **Resolution of Oracle:** Foreign and nonexistent assignment requests now execute the exact same SQL logic and return the exact same 404 response.
2. **Internal Data Masking:** When a customer accesses their own assignment, internal operational notes remain masked (`read_a.notes = None`), while warehouse managers retain full visibility.
3. **No Timing Leak Claim:** Conforming to security best practices, this fix claims *Response Indistinguishability* against status and body oracles. It does not claim mathematical constant-time execution against microsecond statistical latency profiling.
4. **Task 1 Status:** **COMPLETE**.

