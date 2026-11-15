import uuid
from decimal import Decimal
from datetime import datetime, timezone
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

import app.models as models
from app.core import security
from app.main import app


def auth_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def setup_temperature_fixture(db: AsyncSession, org_code: str = "TEMPORG") -> dict:
    """Helper to set up organization, users, warehouse, and chamber for temperature testing."""
    org = models.Organization(
        name=f"Temperature Org {org_code}",
        code=org_code,
        status=models.OrganizationStatus.ACTIVE,
    )
    db.add(org)
    await db.flush()

    owner = models.User(
        organization_id=org.id,
        email=f"owner_{org_code.lower()}@test.com",
        password_hash=security.hash_password("Password123!"),
        full_name=f"Owner {org_code}",
        role=models.UserRole.OWNER,
        is_active=True,
    )
    manager = models.User(
        organization_id=org.id,
        email=f"mgr_{org_code.lower()}@test.com",
        password_hash=security.hash_password("Password123!"),
        full_name=f"Manager {org_code}",
        role=models.UserRole.WAREHOUSE_MANAGER,
        is_active=True,
    )
    staff = models.User(
        organization_id=org.id,
        email=f"staff_{org_code.lower()}@test.com",
        password_hash=security.hash_password("Password123!"),
        full_name=f"Staff {org_code}",
        role=models.UserRole.STAFF,
        is_active=True,
    )
    customer = models.Customer(
        organization_id=org.id,
        name=f"Client {org_code}",
        code=f"CLI-{org_code}",
        customer_type=models.CustomerType.FARMER,
        phone="9876543210",
        is_active=True,
        status=models.CustomerStatus.ACTIVE,
    )
    db.add(customer)
    await db.flush()

    customer_user = models.User(
        organization_id=org.id,
        customer_id=customer.id,
        email=f"cust_{org_code.lower()}@test.com",
        password_hash=security.hash_password("Password123!"),
        full_name=f"Customer {org_code}",
        role=models.UserRole.CUSTOMER,
        is_active=True,
    )
    db.add_all([owner, manager, staff, customer_user])
    await db.flush()

    wh = models.Warehouse(
        organization_id=org.id,
        name=f"Cold Facility {org_code}",
        code=f"WH-{org_code}",
        address="100 Cold Storage Road",
        is_active=True,
    )
    db.add(wh)
    await db.flush()

    chamber = models.Chamber(
        organization_id=org.id,
        warehouse_id=wh.id,
        name="Chamber 1 - Apple Storage",
        code=f"CH-01-{org_code}",
        capacity=Decimal("1000.00"),
        capacity_unit=models.CapacityUnit.BAGS,
        status="ACTIVE",
    )
    db.add(chamber)
    await db.commit()

    return {
        "org": org,
        "owner": owner,
        "manager": manager,
        "staff": staff,
        "customer": customer_user,
        "warehouse": wh,
        "chamber": chamber,
        "owner_token": security.create_access_token(
            user_id=owner.id,
            organization_id=org.id,
            role=owner.role.value,
        ),
        "manager_token": security.create_access_token(
            user_id=manager.id,
            organization_id=org.id,
            role=manager.role.value,
        ),
        "staff_token": security.create_access_token(
            user_id=staff.id,
            organization_id=org.id,
            role=staff.role.value,
        ),
        "customer_token": security.create_access_token(
            user_id=customer_user.id,
            organization_id=org.id,
            role=customer_user.role.value,
        ),
    }


@pytest.mark.asyncio
async def test_create_monitoring_location(test_db: AsyncSession, async_client: AsyncClient):
    data = await setup_temperature_fixture(test_db, "CREATE")

    # 1. Valid location creation by Manager
    payload = {
        "warehouse_id": str(data["warehouse"].id),
        "chamber_id": str(data["chamber"].id),
        "name": "Chamber 1 Cold Room Zone A",
        "code": "TMP-CH1-ZA",
        "min_temperature": "0.00",
        "max_temperature": "4.00",
        "unit": "CELSIUS",
        "description": "Primary apple storage zone",
    }
    res = await async_client.post(
        "/api/v1/temperature/locations",
        json=payload,
        headers=auth_headers(data["manager_token"]),
    )
    assert res.status_code == 201
    res_data = res.json()
    assert res_data["name"] == "Chamber 1 Cold Room Zone A"
    assert res_data["code"] == "TMP-CH1-ZA"
    assert Decimal(str(res_data["min_temperature"])) == Decimal("0.00")
    assert Decimal(str(res_data["max_temperature"])) == Decimal("4.00")
    assert res_data["warehouse_name"] == data["warehouse"].name
    assert res_data["chamber_name"] == data["chamber"].name
    assert res_data["is_active"] is True

    # 2. Reject min > max
    invalid_payload = {
        "warehouse_id": str(data["warehouse"].id),
        "name": "Invalid Threshold Location",
        "code": "TMP-INV",
        "min_temperature": "10.00",
        "max_temperature": "5.00",
        "unit": "CELSIUS",
    }
    res = await async_client.post(
        "/api/v1/temperature/locations",
        json=invalid_payload,
        headers=auth_headers(data["manager_token"]),
    )
    assert res.status_code == 400
    assert "cannot exceed" in res.json()["detail"].lower()

    # 3. Reject duplicate code
    res = await async_client.post(
        "/api/v1/temperature/locations",
        json=payload,
        headers=auth_headers(data["manager_token"]),
    )
    assert res.status_code == 409


@pytest.mark.asyncio
async def test_update_monitoring_location(test_db: AsyncSession, async_client: AsyncClient):
    data = await setup_temperature_fixture(test_db, "UPDATE")

    # Create location
    create_res = await async_client.post(
        "/api/v1/temperature/locations",
        json={
            "warehouse_id": str(data["warehouse"].id),
            "name": "Chamber 2 Anteroom",
            "code": "TMP-ANTE",
            "min_temperature": "8.00",
            "max_temperature": "12.00",
            "unit": "CELSIUS",
        },
        headers=auth_headers(data["owner_token"]),
    )
    loc_id = create_res.json()["id"]

    # Update thresholds
    update_res = await async_client.put(
        f"/api/v1/temperature/locations/{loc_id}",
        json={
            "min_temperature": "7.50",
            "max_temperature": "11.50",
            "name": "Chamber 2 Anteroom & Staging",
        },
        headers=auth_headers(data["manager_token"]),
    )
    assert update_res.status_code == 200
    updated = update_res.json()
    assert updated["name"] == "Chamber 2 Anteroom & Staging"
    assert Decimal(str(updated["min_temperature"])) == Decimal("7.50")
    assert Decimal(str(updated["max_temperature"])) == Decimal("11.50")


@pytest.mark.asyncio
async def test_record_normal_and_boundary_readings(test_db: AsyncSession, async_client: AsyncClient):
    data = await setup_temperature_fixture(test_db, "NORMAL")

    # Create location: 0.00°C to 4.00°C
    loc_res = await async_client.post(
        "/api/v1/temperature/locations",
        json={
            "warehouse_id": str(data["warehouse"].id),
            "name": "Cold Room Normal Test",
            "code": "TMP-NORM",
            "min_temperature": "0.00",
            "max_temperature": "4.00",
            "unit": "CELSIUS",
        },
        headers=auth_headers(data["manager_token"]),
    )
    loc_id = loc_res.json()["id"]

    # 1. Normal reading: 2.50°C
    res1 = await async_client.post(
        "/api/v1/temperature/readings",
        json={
            "monitoring_location_id": loc_id,
            "temperature": "2.50",
            "remarks": "Standard morning log",
        },
        headers=auth_headers(data["staff_token"]),
    )
    assert res1.status_code == 201
    r1 = res1.json()
    assert r1["condition"] == "NORMAL"
    assert Decimal(str(r1["temperature"])) == Decimal("2.50")
    assert r1["recorded_by_user_name"] == data["staff"].full_name

    # 2. Lower boundary reading: exactly 0.00°C should be NORMAL
    res2 = await async_client.post(
        "/api/v1/temperature/readings",
        json={
            "monitoring_location_id": loc_id,
            "temperature": "0.00",
        },
        headers=auth_headers(data["staff_token"]),
    )
    assert res2.status_code == 201
    assert res2.json()["condition"] == "NORMAL"

    # 3. Upper boundary reading: exactly 4.00°C should be NORMAL
    res3 = await async_client.post(
        "/api/v1/temperature/readings",
        json={
            "monitoring_location_id": loc_id,
            "temperature": "4.00",
        },
        headers=auth_headers(data["staff_token"]),
    )
    assert res3.status_code == 201
    assert res3.json()["condition"] == "NORMAL"

    # Confirm no alerts were created
    alerts_res = await async_client.get(
        "/api/v1/temperature/alerts",
        headers=auth_headers(data["staff_token"]),
    )
    assert alerts_res.status_code == 200
    assert alerts_res.json()["total"] == 0


@pytest.mark.asyncio
async def test_temperature_alerts_lifecycle_and_deduplication(test_db: AsyncSession, async_client: AsyncClient):
    data = await setup_temperature_fixture(test_db, "ALERTS")

    # Location: 1.00°C to 5.00°C
    loc_res = await async_client.post(
        "/api/v1/temperature/locations",
        json={
            "warehouse_id": str(data["warehouse"].id),
            "name": "Chamber Alert Test",
            "code": "TMP-ALERTS",
            "min_temperature": "1.00",
            "max_temperature": "5.00",
            "unit": "CELSIUS",
        },
        headers=auth_headers(data["manager_token"]),
    )
    loc_id = loc_res.json()["id"]

    # 1. Record above-maximum reading: 6.50°C -> Alert OPEN
    res_above = await async_client.post(
        "/api/v1/temperature/readings",
        json={
            "monitoring_location_id": loc_id,
            "temperature": "6.50",
            "remarks": "Chiller defrost warming",
        },
        headers=auth_headers(data["staff_token"]),
    )
    assert res_above.status_code == 201
    assert res_above.json()["condition"] == "ABOVE_MAXIMUM"

    # Check alert was created
    alerts_res = await async_client.get(
        "/api/v1/temperature/alerts",
        params={"location_id": loc_id, "status": "OPEN"},
        headers=auth_headers(data["staff_token"]),
    )
    assert alerts_res.json()["total"] == 1
    alert = alerts_res.json()["items"][0]
    assert alert["condition"] == "ABOVE_MAXIMUM"
    assert alert["status"] == "OPEN"
    assert Decimal(str(alert["trigger_temperature"])) == Decimal("6.50")
    assert alert["occurrences_count"] == 1
    alert_id = alert["id"]

    # 2. Repeated abnormal reading: 7.00°C -> Should update existing alert, occurrences = 2
    res_repeat = await async_client.post(
        "/api/v1/temperature/readings",
        json={
            "monitoring_location_id": loc_id,
            "temperature": "7.00",
            "remarks": "Temperature still rising",
        },
        headers=auth_headers(data["staff_token"]),
    )
    assert res_repeat.status_code == 201

    alerts_res2 = await async_client.get(
        "/api/v1/temperature/alerts",
        params={"location_id": loc_id, "status": "OPEN"},
        headers=auth_headers(data["staff_token"]),
    )
    assert alerts_res2.json()["total"] == 1  # Deduplicated!
    updated_alert = alerts_res2.json()["items"][0]
    assert updated_alert["occurrences_count"] == 2
    assert Decimal(str(updated_alert["latest_temperature"])) == Decimal("7.00")

    # 3. Staff acknowledges alert -> status transitions to ACKNOWLEDGED
    ack_res = await async_client.post(
        f"/api/v1/temperature/alerts/{alert_id}/acknowledge",
        headers=auth_headers(data["staff_token"]),
    )
    assert ack_res.status_code == 200
    assert ack_res.json()["status"] == "ACKNOWLEDGED"
    assert ack_res.json()["acknowledged_by_user_name"] == data["staff"].full_name

    # 4. Normal reading arrives (3.00°C) -> Automatically resolves the alert!
    res_norm = await async_client.post(
        "/api/v1/temperature/readings",
        json={
            "monitoring_location_id": loc_id,
            "temperature": "3.00",
            "remarks": "Compressor restored, temperature nominal",
        },
        headers=auth_headers(data["staff_token"]),
    )
    assert res_norm.status_code == 201
    assert res_norm.json()["condition"] == "NORMAL"

    # Verify alert is now RESOLVED
    resolved_alerts_res = await async_client.get(
        "/api/v1/temperature/alerts",
        params={"location_id": loc_id, "status": "RESOLVED"},
        headers=auth_headers(data["staff_token"]),
    )
    assert resolved_alerts_res.json()["total"] == 1
    res_alert = resolved_alerts_res.json()["items"][0]
    assert res_alert["status"] == "RESOLVED"
    assert "auto-resolved" in res_alert["resolution_notes"].lower()


@pytest.mark.asyncio
async def test_manual_alert_resolution_by_manager(test_db: AsyncSession, async_client: AsyncClient):
    data = await setup_temperature_fixture(test_db, "MANUALRES")

    loc_res = await async_client.post(
        "/api/v1/temperature/locations",
        json={
            "warehouse_id": str(data["warehouse"].id),
            "name": "Deep Freeze Alert Test",
            "code": "TMP-DF1",
            "min_temperature": "-22.00",
            "max_temperature": "-18.00",
            "unit": "CELSIUS",
        },
        headers=auth_headers(data["owner_token"]),
    )
    loc_id = loc_res.json()["id"]

    # Reading below minimum (-25.00°C)
    await async_client.post(
        "/api/v1/temperature/readings",
        json={
            "monitoring_location_id": loc_id,
            "temperature": "-25.00",
        },
        headers=auth_headers(data["staff_token"]),
    )

    alerts = (
        await async_client.get("/api/v1/temperature/alerts", headers=auth_headers(data["staff_token"]))
    ).json()["items"]
    alert_id = alerts[0]["id"]

    # Staff cannot resolve alert (Manager only)
    staff_resolve_res = await async_client.post(
        f"/api/v1/temperature/alerts/{alert_id}/resolve",
        json={"resolution_notes": "Checked thermocouple"},
        headers=auth_headers(data["staff_token"]),
    )
    assert staff_resolve_res.status_code == 403

    # Manager resolves alert
    mgr_resolve_res = await async_client.post(
        f"/api/v1/temperature/alerts/{alert_id}/resolve",
        json={"resolution_notes": "Thermocouple calibrated and cooling valve adjusted."},
        headers=auth_headers(data["manager_token"]),
    )
    assert mgr_resolve_res.status_code == 200
    assert mgr_resolve_res.json()["status"] == "RESOLVED"
    assert mgr_resolve_res.json()["resolution_notes"] == "Thermocouple calibrated and cooling valve adjusted."


@pytest.mark.asyncio
async def test_temperature_overview_kpis(test_db: AsyncSession, async_client: AsyncClient):
    data = await setup_temperature_fixture(test_db, "OVERVIEW")

    # Create 2 locations
    l1 = (
        await async_client.post(
            "/api/v1/temperature/locations",
            json={
                "warehouse_id": str(data["warehouse"].id),
                "name": "Location 1",
                "code": "TMP-L1",
                "min_temperature": "0.00",
                "max_temperature": "4.00",
            },
            headers=auth_headers(data["manager_token"]),
        )
    ).json()["id"]

    l2 = (
        await async_client.post(
            "/api/v1/temperature/locations",
            json={
                "warehouse_id": str(data["warehouse"].id),
                "name": "Location 2",
                "code": "TMP-L2",
                "min_temperature": "2.00",
                "max_temperature": "6.00",
            },
            headers=auth_headers(data["manager_token"]),
        )
    ).json()["id"]

    # Reading 1: Normal on Location 1
    await async_client.post(
        "/api/v1/temperature/readings",
        json={"monitoring_location_id": l1, "temperature": "2.00"},
        headers=auth_headers(data["staff_token"]),
    )

    # Reading 2: Abnormal on Location 2
    await async_client.post(
        "/api/v1/temperature/readings",
        json={"monitoring_location_id": l2, "temperature": "8.50"},
        headers=auth_headers(data["staff_token"]),
    )

    overview_res = await async_client.get(
        "/api/v1/temperature/overview",
        headers=auth_headers(data["staff_token"]),
    )
    assert overview_res.status_code == 200
    ov = overview_res.json()
    assert ov["total_locations"] == 2
    assert ov["active_locations"] == 2
    assert ov["normal_locations"] == 1
    assert ov["abnormal_locations"] == 1
    assert ov["open_alerts_count"] == 1
    assert ov["total_readings_today"] >= 2


@pytest.mark.asyncio
async def test_customer_role_forbidden(test_db: AsyncSession, async_client: AsyncClient):
    data = await setup_temperature_fixture(test_db, "FORBID")

    # CUSTOMER is rejected on all endpoints
    r1 = await async_client.get("/api/v1/temperature/locations", headers=auth_headers(data["customer_token"]))
    assert r1.status_code == 403

    r2 = await async_client.get("/api/v1/temperature/readings", headers=auth_headers(data["customer_token"]))
    assert r2.status_code == 403

    r3 = await async_client.get("/api/v1/temperature/alerts", headers=auth_headers(data["customer_token"]))
    assert r3.status_code == 403

    r4 = await async_client.get("/api/v1/temperature/overview", headers=auth_headers(data["customer_token"]))
    assert r4.status_code == 403


@pytest.mark.asyncio
async def test_cross_tenant_isolation(test_db: AsyncSession, async_client: AsyncClient):
    data_a = await setup_temperature_fixture(test_db, "ORGA")
    data_b = await setup_temperature_fixture(test_db, "ORGB")

    # Org A creates location
    loc_a = (
        await async_client.post(
            "/api/v1/temperature/locations",
            json={
                "warehouse_id": str(data_a["warehouse"].id),
                "name": "Org A Location",
                "code": "TMP-A1",
                "min_temperature": "0.00",
                "max_temperature": "5.00",
            },
            headers=auth_headers(data_a["manager_token"]),
        )
    ).json()["id"]

    # Org B attempts to record reading on Org A's location -> 404
    b_res = await async_client.post(
        "/api/v1/temperature/readings",
        json={
            "monitoring_location_id": loc_a,
            "temperature": "2.00",
        },
        headers=auth_headers(data_b["staff_token"]),
    )
    assert b_res.status_code == 404

    # Org B cannot see Org A's location in list
    b_list = (
        await async_client.get("/api/v1/temperature/locations", headers=auth_headers(data_b["manager_token"]))
    ).json()["items"]
    assert not any(l["id"] == loc_a for l in b_list)

