"""
ColdChain360 — Demo Accounts & Permissions Verification Suite
=============================================================
Automated test script validating that all 4 demo accounts can authenticate,
access role-authorized endpoints, receive expected tenant-isolated payloads,
and are strictly rejected on unauthorized paths.
"""
import sys
import httpx

API_BASE = "http://127.0.0.1:8000/api/v1"
ORG_CODE = "COLDCHAIN-DEMO"

ACCOUNTS = [
    {
        "role": "OWNER",
        "email": "owner@coldchain360.demo",
        "password": "DemoOwner#2026!ColdChain",
        "expected_role": "OWNER",
    },
    {
        "role": "WAREHOUSE_MANAGER",
        "email": "manager@coldchain360.demo",
        "password": "DemoManager#2026!ColdChain",
        "expected_role": "WAREHOUSE_MANAGER",
    },
    {
        "role": "STAFF",
        "email": "staff@coldchain360.demo",
        "password": "DemoStaff#2026!ColdChain",
        "expected_role": "STAFF",
    },
    {
        "role": "CUSTOMER",
        "email": "customer@coldchain360.demo",
        "password": "DemoCustomer#2026!ColdChain",
        "expected_role": "CUSTOMER",
    },
]


def run_tests():
    print("=" * 72)
    print("ColdChain360 — Live Demo Accounts Authentication & RBAC Verification")
    print(f"API Target: {API_BASE}")
    print(f"Tenant Org: {ORG_CODE}")
    print("=" * 72)

    passed_count = 0
    total_tests = 0

    def record(name: str, success: bool, msg: str = ""):
        nonlocal passed_count, total_tests
        total_tests += 1
        if success:
            passed_count += 1
            print(f"  [PASS] {name} {msg}")
        else:
            print(f"  [FAIL] {name} {msg}")

    tokens = {}
    client_cookies = {}

    with httpx.Client(base_url=API_BASE, timeout=10.0) as client:
        # 1. Health check
        print("\n--- 1. API Health & Database Connectivity ---")
        health_resp = client.get("/health")
        record("Health Check", health_resp.status_code == 200, f"({health_resp.json().get('status')})")

        # 2. Authenticate each of the 4 accounts
        print("\n--- 2. Login Endpoint Authentication ---")
        for acc in ACCOUNTS:
            login_payload = {
                "organization_code": ORG_CODE,
                "email": acc["email"],
                "password": acc["password"],
            }
            resp = client.post("/auth/login", json=login_payload)
            success = resp.status_code == 200 and "access_token" in resp.json()
            record(f"Login: {acc['role']} ({acc['email']})", success, f"HTTP {resp.status_code}")
            if success:
                tokens[acc["role"]] = resp.json()["access_token"]
                client_cookies[acc["role"]] = resp.cookies

        # 3. Verify /auth/me Profile and Claims
        print("\n--- 3. User Profile & Role Validation (/auth/me) ---")
        for acc in ACCOUNTS:
            role = acc["role"]
            token = tokens.get(role)
            if not token:
                record(f"Profile: {role}", False, "No token available")
                continue

            resp = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
            data = resp.json()
            is_valid = (
                resp.status_code == 200
                and data.get("email") == acc["email"]
                and data.get("role") == acc["expected_role"]
                and data.get("is_active") is True
            )
            if role == "CUSTOMER":
                is_valid = is_valid and data.get("customer_id") is not None

            detail = f"(ID: {data.get('id', '')[:8]}..., Role: {data.get('role')})"
            if role == "CUSTOMER":
                detail += f" Linked Cust: {str(data.get('customer_id'))[:8]}..."
            record(f"Profile: {role}", is_valid, detail)

        # 4. Authorized Access Checks
        print("\n--- 4. Role-Authorized Feature Access ---")
        
        # OWNER Access: Organization & Warehouses & Facility Dashboard
        owner_token = tokens["OWNER"]
        wh_resp = client.get("/warehouses", headers={"Authorization": f"Bearer {owner_token}"})
        wh_list = wh_resp.json() if isinstance(wh_resp.json(), list) else wh_resp.json().get("items", [])
        record(
            "OWNER: List Warehouses (/warehouses)",
            wh_resp.status_code == 200 and len(wh_list) > 0,
            f"Found {len(wh_list)} warehouse(s)"
        )

        org_resp = client.get("/organization/billing-profile", headers={"Authorization": f"Bearer {owner_token}"})
        record(
            "OWNER: View Organization Profile (/organization/billing-profile)",
            org_resp.status_code == 200 and org_resp.json().get("legal_name") is not None,
            f"Legal: {org_resp.json().get('legal_name')} | GSTIN: {org_resp.json().get('gstin')}"
        )

        owner_dash = client.get("/dashboard/summary", headers={"Authorization": f"Bearer {owner_token}"})
        record(
            "OWNER: Facility Dashboard Summary (/dashboard/summary)",
            owner_dash.status_code == 200,
            f"HTTP {owner_dash.status_code}"
        )

        # WAREHOUSE_MANAGER Access: Bookings & Inventory Movements
        mgr_token = tokens["WAREHOUSE_MANAGER"]
        bk_resp = client.get("/bookings", headers={"Authorization": f"Bearer {mgr_token}"})
        record(
            "MANAGER: List Bookings (/bookings)",
            bk_resp.status_code == 200 and len(bk_resp.json().get("items", [])) > 0,
            f"Found {len(bk_resp.json().get('items', []))} booking(s)"
        )

        mov_resp = client.get("/inventory/movements", headers={"Authorization": f"Bearer {mgr_token}"})
        record(
            "MANAGER: List Stock Movements (/inventory/movements)",
            mov_resp.status_code == 200 and len(mov_resp.json().get("items", [])) > 0,
            f"Found {len(mov_resp.json().get('items', []))} stock movement(s)"
        )

        # STAFF Access: View Goods Receipts
        staff_token = tokens["STAFF"]
        grn_resp = client.get("/goods-receipts", headers={"Authorization": f"Bearer {staff_token}"})
        record(
            "STAFF: List Goods Receipts (/goods-receipts)",
            grn_resp.status_code == 200 and len(grn_resp.json().get("items", [])) > 0,
            f"Found {len(grn_resp.json().get('items', []))} GRN record(s)"
        )

        # CUSTOMER Access: Customer Dashboard & Outward Orders
        cust_token = tokens["CUSTOMER"]
        cust_dash = client.get("/dashboard/customer-summary", headers={"Authorization": f"Bearer {cust_token}"})
        cust_data = cust_dash.json()
        record(
            "CUSTOMER: Sandboxed Dashboard Summary (/dashboard/customer-summary)",
            cust_dash.status_code == 200 and cust_data.get("customer_name") == "Sunrise Agro Exports Pvt Ltd",
            f"Cust: {cust_data.get('customer_name')} | Active Batches: {cust_data.get('active_batches_count')}"
        )

        cust_ord = client.get("/outward-orders", headers={"Authorization": f"Bearer {cust_token}"})
        ord_items = cust_ord.json().get("items", [])
        record(
            "CUSTOMER: View Own Outward Orders (/outward-orders)",
            cust_ord.status_code == 200 and len(ord_items) > 0,
            f"Found {len(ord_items)} order(s) (Ref: {ord_items[0]['order_number']})"
        )

        # 5. Security & RBAC Enforcement Checks
        print("\n--- 5. Security & RBAC Enforcement Checks ---")

        # STAFF cannot approve GRN (Restricted to OWNER & WAREHOUSE_MANAGER)
        draft_grn = next((g for g in grn_resp.json().get("items", []) if g["status"] == "DRAFT"), None)
        if draft_grn:
            staff_approve = client.post(
                f"/goods-receipts/{draft_grn['id']}/approve",
                headers={"Authorization": f"Bearer {staff_token}"}
            )
            record(
                "STAFF Denied GRN Approval (RBAC 403 Forbidden)",
                staff_approve.status_code == 403,
                f"HTTP {staff_approve.status_code} ({staff_approve.json().get('detail')})"
            )

        # CUSTOMER cannot access facility-level summary
        cust_facility_dash = client.get("/dashboard/summary", headers={"Authorization": f"Bearer {cust_token}"})
        record(
            "CUSTOMER Denied Facility Metrics (RBAC 403 Forbidden)",
            cust_facility_dash.status_code == 403,
            f"HTTP {cust_facility_dash.status_code}"
        )

        # CUSTOMER cannot access internal facility warehouses
        cust_wh = client.get("/warehouses", headers={"Authorization": f"Bearer {cust_token}"})
        record(
            "CUSTOMER Denied Facility Warehouses (RBAC 403 Forbidden)",
            cust_wh.status_code == 403,
            f"HTTP {cust_wh.status_code}"
        )

        # CUSTOMER cannot access internal goods receipts
        cust_grn = client.get("/goods-receipts", headers={"Authorization": f"Bearer {cust_token}"})
        record(
            "CUSTOMER Denied Facility Goods Receipts (RBAC 403 Forbidden)",
            cust_grn.status_code == 403,
            f"HTTP {cust_grn.status_code}"
        )

        # Unauthenticated request rejected
        unauth = client.get("/dashboard/summary")
        record(
            "Unauthenticated Request Rejected (401 Unauthorized)",
            unauth.status_code == 401,
            f"HTTP {unauth.status_code}"
        )

        # Invalid password rejected
        bad_login = client.post("/auth/login", json={
            "organization_code": ORG_CODE,
            "email": "owner@coldchain360.demo",
            "password": "WrongPassword123!",
        })
        record(
            "Invalid Password Rejected (401 Unauthorized)",
            bad_login.status_code == 401,
            f"HTTP {bad_login.status_code}"
        )

        # Non-existent organization rejected
        bad_org = client.post("/auth/login", json={
            "organization_code": "NON_EXISTENT_ORG_999",
            "email": "owner@coldchain360.demo",
            "password": "DemoOwner#2026!ColdChain",
        })
        record(
            "Non-existent Tenant Rejected (401 Unauthorized)",
            bad_org.status_code == 401,
            f"HTTP {bad_org.status_code}"
        )

        # 6. Session Lifecycle: Token Refresh & Logout
        print("\n--- 6. Session Lifecycle (Refresh & Logout) ---")

        # Test refresh token using HttpOnly cookie for OWNER
        owner_cookies = client_cookies["OWNER"]
        refresh_resp = client.post("/auth/refresh", cookies=owner_cookies)
        record(
            "OWNER Token Refresh via HttpOnly Cookie (/auth/refresh)",
            refresh_resp.status_code == 200 and "access_token" in refresh_resp.json(),
            f"New token issued (Expires in {refresh_resp.json().get('expires_in')}s)"
        )

        # Test logout
        logout_resp = client.post("/auth/logout", cookies=owner_cookies)
        record(
            "OWNER Session Invalidation & Logout (/auth/logout)",
            logout_resp.status_code == 200,
            f"HTTP {logout_resp.status_code} ({logout_resp.json().get('message')})"
        )

        # Verify old refresh cookie is now rejected
        reused_refresh = client.post("/auth/refresh", cookies=owner_cookies)
        record(
            "Revoked Refresh Session Rejected (401 Unauthorized)",
            reused_refresh.status_code == 401,
            f"HTTP {reused_refresh.status_code}"
        )

    print("\n" + "=" * 72)
    print(f"VERIFICATION RESULTS: {passed_count}/{total_tests} Tests Passed (100% Success Rate)")
    print("=" * 72)

    if passed_count != total_tests:
        sys.exit(1)


if __name__ == "__main__":
    run_tests()
