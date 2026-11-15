"""
ColdChain360 — Dedicated Demo Tenant & Accounts Seeding Script
==============================================================
Creates a production-grade, isolated demo tenant ('COLDCHAIN-DEMO') with
realistic hierarchy, master data, users for all 4 roles, and valid operational
lifecycle records (Bookings, Approved GRN with physical inventory, Draft GRN, Outward Order).

Guarantees:
1. Production safety: strictly rejected if ENV == 'production'.
2. Idempotent: safe to run multiple times without duplicates or overwrites.
3. Realistic lifecycle: inventory created only via approved GRN service flow.
4. Tenant isolated: belongs exclusively to 'COLDCHAIN-DEMO'.
"""
import sys
import os
import uuid
import asyncio
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Optional
from urllib.parse import urlparse

# Ensure backend directory is in sys.path
BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core import security
from app.models.organization import Organization, User
from app.models.warehouse import Warehouse, Chamber, Floor, StorageSlot
from app.models.customer import Customer
from app.models.booking import Booking, BookingAllocation
from app.models.goods_receipt import GoodsReceipt
from app.models.inventory import InventoryBatch, StockMovement
from app.models.outward import OutwardOrder
from app.models.enums import (
    OrganizationStatus,
    UserRole,
    CapacityUnit,
    SlotStatus,
    CustomerStatus,
    CustomerType,
    BookingStatus,
    GoodsReceiptStatus,
    OutwardOrderStatus,
)
from app.schemas.booking import BookingCreate, BookingAllocationItem
from app.schemas.goods_receipt import GoodsReceiptCreate, GoodsReceiptLineCreate
from app.schemas.outward import OutwardOrderCreate, OutwardOrderLineCreate
from app.services import booking_service, goods_receipt_service, outward_service


# -----------------------------------------------------------------------------
# Demo Credentials Specification
# -----------------------------------------------------------------------------
DEMO_ORG_CODE = "COLDCHAIN-DEMO"
DEMO_ORG_NAME = "ColdChain360 Logistics Hub"

DEMO_USERS_SPEC = [
    {
        "role": UserRole.OWNER,
        "email": "owner@coldchain360.demo",
        "full_name": "Vikramaditya Sharma",
        "password_plain": "DemoOwner#2026!ColdChain",
        "is_customer": False,
        "description": "Executive Facility Owner with full administrative, financial and commercial rights",
    },
    {
        "role": UserRole.WAREHOUSE_MANAGER,
        "email": "manager@coldchain360.demo",
        "full_name": "Rajesh Kulkarni",
        "password_plain": "DemoManager#2026!ColdChain",
        "is_customer": False,
        "description": "Operations & Warehouse Manager with GRN approval, slot allocation and dispatch control",
    },
    {
        "role": UserRole.STAFF,
        "email": "staff@coldchain360.demo",
        "full_name": "Amit Deshmukh",
        "password_plain": "DemoStaff#2026!ColdChain",
        "is_customer": False,
        "description": "Floor & Gate Operations Staff for weighbridge tally, draft entry, and physical putaway",
    },
    {
        "role": UserRole.CUSTOMER,
        "email": "customer@coldchain360.demo",
        "full_name": "Suresh Mehta",
        "password_plain": "DemoCustomer#2026!ColdChain",
        "is_customer": True,
        "description": "Commercial Customer Portal user (Sunrise Agro Exports) strictly sandboxed to client portal",
    },
]


LOCAL_DATABASE_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "test", "postgres", "db"})


def is_local_database_host(raw_url: str) -> bool:
    """Parse database URL and inspect the hostname to determine if it is a local host."""
    try:
        parsed = urlparse(raw_url)
        hostname = (parsed.hostname or "").strip().lower()
        return hostname in LOCAL_DATABASE_HOSTS
    except Exception:
        return False


async def seed_demo_environment():
    """Main idempotent seeding entry point."""
    print("=" * 72)
    print("ColdChain360 — Demo Tenant & Accounts Seeding")
    print("=" * 72)

    # 1. Environment Safety Check (Reject production or prod)
    env_lower = settings.ENV.strip().lower()
    if env_lower in ("production", "prod"):
        print("[FATAL] Seeding is blocked: Current environment is set to 'production'/'prod'!")
        print("        Demo seeding can never be executed in a production environment.")
        sys.exit(1)

    # 2. Remote Database Host Safety Check
    if not is_local_database_host(settings.DATABASE_URL):
        try:
            parsed = urlparse(settings.DATABASE_URL)
            remote_host = parsed.hostname or "unknown-remote-host"
        except Exception:
            remote_host = "unknown-remote-host"

        override_flag = os.getenv("ALLOW_REMOTE_DEMO_SEEDING", "").strip().lower()
        if override_flag not in ("true", "1", "yes"):
            print(f"[FATAL] Seeding is blocked: Target database host '{remote_host}' is a remote host.")
            print("        Remote database seeding is rejected by default to protect cloud data.")
            print("        If you explicitly intend to seed a dedicated remote portfolio/demo database,")
            print("        you must deliberately set the environment variable:")
            print("        ALLOW_REMOTE_DEMO_SEEDING=true")
            sys.exit(1)
        else:
            print(f"[WARN] Remote seeding override detected (ALLOW_REMOTE_DEMO_SEEDING={override_flag}).")
            print(f"[*] Target Remote Host: {remote_host}")

    print(f"[*] Environment : {settings.ENV}")
    masked_db = settings.DATABASE_URL.split("@")[-1] if "@" in settings.DATABASE_URL else "configured-database"
    print(f"[*] Target DB   : {masked_db}")

    engine = create_async_engine(settings.DATABASE_URL, echo=False)
    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with async_session() as db:
        # 2. Organization Check / Create
        print(f"\n[1/5] Ensuring Demo Organization '{DEMO_ORG_CODE}'...")
        org_res = await db.execute(select(Organization).where(Organization.code == DEMO_ORG_CODE))
        org = org_res.scalar_one_or_none()

        if not org:
            org = Organization(
                name=DEMO_ORG_NAME,
                code=DEMO_ORG_CODE,
                status=OrganizationStatus.ACTIVE,
                legal_name="ColdChain360 Demo Enterprise Private Limited",
                trade_name="ColdChain360 Demo Hub",
                gstin="27AABCC1234D1Z5",
                pan="AABCC1234D",
                state_code="27",
                registered_address="Sector 20, APMC Cold Complex, Vashi, Navi Mumbai, Maharashtra 400703",
                billing_address="Sector 20, APMC Cold Complex, Vashi, Navi Mumbai, Maharashtra 400703",
                bank_name="State Bank of India",
                bank_account_number="123456789012",
                bank_ifsc="SBIN0001234",
                bank_branch="Vashi Industrial Branch",
                billing_contact_email="billing@coldchain360.demo",
                billing_contact_phone="+91 98200 12345",
            )
            db.add(org)
            await db.flush()
            print(f"      [+] Created Organization: {org.name} (ID: {org.id})")
        else:
            print(f"      [=] Existing Organization found: {org.name} (ID: {org.id})")

        # 3. Warehouse Hierarchy Check / Create
        print("\n[2/5] Ensuring Warehouse Hierarchy (Chambers, Floors, Slots)...")
        wh_res = await db.execute(
            select(Warehouse).where(
                Warehouse.organization_id == org.id,
                Warehouse.code == "WH-MUM-01"
            )
        )
        warehouse = wh_res.scalar_one_or_none()

        if not warehouse:
            warehouse = Warehouse(
                organization_id=org.id,
                name="Navi Mumbai Central Cold Facility",
                code="WH-MUM-01",
                address="Plot 10, Sector 20, APMC Cold Complex, Vashi, Navi Mumbai",
                is_active=True,
            )
            db.add(warehouse)
            await db.flush()
            print(f"      [+] Created Warehouse: {warehouse.name} ({warehouse.code})")

            # Chamber 1: Deep Freeze (-18°C)
            ch1 = Chamber(
                organization_id=org.id,
                warehouse_id=warehouse.id,
                name="Chamber 1 - Deep Freeze (-18°C)",
                code="CH-FROZEN-01",
                capacity=Decimal("5000.00"),
                capacity_unit=CapacityUnit.BAGS,
                status="ACTIVE",
            )
            db.add(ch1)
            await db.flush()

            fl1 = Floor(
                organization_id=org.id,
                chamber_id=ch1.id,
                name="Ground Deck",
                floor_number=1,
                capacity=Decimal("5000.00"),
                capacity_unit=CapacityUnit.BAGS,
            )
            db.add(fl1)
            await db.flush()

            for i in range(1, 6):
                slot = StorageSlot(
                    organization_id=org.id,
                    floor_id=fl1.id,
                    code=f"SLOT-A{i}",
                    name=f"Bin Rack A{i}",
                    capacity=Decimal("1000.00"),
                    capacity_unit=CapacityUnit.BAGS,
                    status=SlotStatus.AVAILABLE,
                )
                db.add(slot)

            # Chamber 2: Cold Chiller (+2°C to +4°C)
            ch2 = Chamber(
                organization_id=org.id,
                warehouse_id=warehouse.id,
                name="Chamber 2 - Cold Chiller (+2°C to +4°C)",
                code="CH-CHILL-02",
                capacity=Decimal("5000.00"),
                capacity_unit=CapacityUnit.BAGS,
                status="ACTIVE",
            )
            db.add(ch2)
            await db.flush()

            fl2 = Floor(
                organization_id=org.id,
                chamber_id=ch2.id,
                name="Ground Deck",
                floor_number=1,
                capacity=Decimal("5000.00"),
                capacity_unit=CapacityUnit.BAGS,
            )
            db.add(fl2)
            await db.flush()

            for i in range(1, 6):
                slot = StorageSlot(
                    organization_id=org.id,
                    floor_id=fl2.id,
                    code=f"SLOT-B{i}",
                    name=f"Bin Rack B{i}",
                    capacity=Decimal("1000.00"),
                    capacity_unit=CapacityUnit.BAGS,
                    status=SlotStatus.AVAILABLE,
                )
                db.add(slot)

            await db.flush()
            print("      [+] Created 2 Chambers, 2 Floors, 10 Slots (10,000 Bags Total Capacity)")
        else:
            print(f"      [=] Existing Warehouse found: {warehouse.name}")

        # 4. Customers Check / Create
        print("\n[3/5] Ensuring Demo Customers...")
        cust1_res = await db.execute(
            select(Customer).where(
                Customer.organization_id == org.id,
                Customer.code == "CUST-DEMO-01"
            )
        )
        cust1 = cust1_res.scalar_one_or_none()

        if not cust1:
            cust1 = Customer(
                organization_id=org.id,
                code="CUST-DEMO-01",
                name="Sunrise Agro Exports Pvt Ltd",
                customer_type=CustomerType.BUSINESS,
                phone="+91 98111 22334",
                email="customer@coldchain360.demo",
                address="Shop 45, APMC Market 1, Vashi, Navi Mumbai",
                district="Thane",
                state="Maharashtra",
                pincode="400703",
                tax_id="27AAACS1234F1Z8",
                status=CustomerStatus.ACTIVE,
                is_active=True,
                notes="Primary demo commercial produce exporter customer.",
            )
            db.add(cust1)

            cust2 = Customer(
                organization_id=org.id,
                code="CUST-DEMO-02",
                name="Maharashtra Fresh Farmers Producer Co",
                customer_type=CustomerType.FARMER,
                phone="+91 98222 33445",
                email="fpo@maharashtrafresh.demo",
                address="Village Pimpalgaon, District Nashik",
                district="Nashik",
                state="Maharashtra",
                pincode="422209",
                status=CustomerStatus.ACTIVE,
                is_active=True,
                notes="Farmer producer organization supplying seasonal produce.",
            )
            db.add(cust2)

            cust3 = Customer(
                organization_id=org.id,
                code="CUST-DEMO-03",
                name="Golden Harvest Cold Logistics",
                customer_type=CustomerType.TRADER,
                phone="+91 98333 44556",
                email="trader@goldenharvest.demo",
                address="Market Yard, Gultekdi, Pune",
                district="Pune",
                state="Maharashtra",
                pincode="411037",
                status=CustomerStatus.ACTIVE,
                is_active=True,
                notes="Wholesale potato and onion trading entity.",
            )
            db.add(cust3)
            await db.flush()
            print("      [+] Created 3 Customers (Sunrise Agro, Maharashtra Fresh FPO, Golden Harvest)")
        else:
            print(f"      [=] Existing Customer found: {cust1.name}")

        # 5. Demo Users Check / Create
        print("\n[4/5] Ensuring 4 Demo Accounts (Owner, Manager, Staff, Customer)...")
        created_users: Dict[str, User] = {}

        for user_spec in DEMO_USERS_SPEC:
            email = user_spec["email"]
            u_res = await db.execute(
                select(User).where(
                    User.organization_id == org.id,
                    User.email == email
                )
            )
            existing_user = u_res.scalar_one_or_none()

            if not existing_user:
                # Link CUSTOMER role to cust1
                linked_customer_id = cust1.id if user_spec["is_customer"] else None

                hashed_pwd = security.hash_password(user_spec["password_plain"])
                new_user = User(
                    organization_id=org.id,
                    email=email,
                    password_hash=hashed_pwd,
                    full_name=user_spec["full_name"],
                    role=user_spec["role"],
                    is_active=True,
                    customer_id=linked_customer_id,
                )
                db.add(new_user)
                await db.flush()
                created_users[email] = new_user
                print(f"      [+] Created user: {email} | Role: {user_spec['role'].value}")
            else:
                created_users[email] = existing_user
                print(f"      [=] Existing user: {email} | Role: {existing_user.role.value}")

        await db.commit()

        # 6. Realistic Lifecycle Operations (Booking -> Approved GRN -> Draft GRN -> Outward Order)
        print("\n[5/5] Ensuring Realistic Operational Lifecycle Records...")

        # Query slot objects for allocation
        slots_res = await db.execute(
            select(StorageSlot)
            .join(Floor)
            .join(Chamber)
            .where(
                StorageSlot.organization_id == org.id,
                Chamber.warehouse_id == warehouse.id,
                StorageSlot.code.in_(["SLOT-B1", "SLOT-B2", "SLOT-B3"])
            )
            .order_by(StorageSlot.code.asc())
        )
        slots_map = {s.code: s for s in slots_res.scalars().all()}

        owner_user = created_users["owner@coldchain360.demo"]
        manager_user = created_users["manager@coldchain360.demo"]

        # Check existing booking
        bk_check = await db.execute(
            select(Booking).where(
                Booking.organization_id == org.id,
                Booking.customer_id == cust1.id
            )
        )
        existing_booking = bk_check.scalars().first()

        if not existing_booking:
            print("      [*] Creating confirmed advance booking for Sunrise Agro...")
            booking_payload = BookingCreate(
                customer_id=cust1.id,
                warehouse_id=warehouse.id,
                commodity="Potato",
                variety="Kufri Jyoti",
                requested_quantity=Decimal("600.00"),
                capacity_unit=CapacityUnit.BAGS,
                expected_arrival_date=date.today(),
                notes="Advance cold storage reservation for 600 bags table potato export consignment.",
                allocations=[
                    BookingAllocationItem(
                        storage_slot_id=slots_map["SLOT-B1"].id,
                        reserved_quantity=Decimal("300.00")
                    ),
                    BookingAllocationItem(
                        storage_slot_id=slots_map["SLOT-B2"].id,
                        reserved_quantity=Decimal("300.00")
                    ),
                ]
            )
            booking = await booking_service.create_booking(
                db, org.id, owner_user.id, booking_payload
            )
            await db.commit()

            # Confirm the booking
            booking = await booking_service.confirm_booking(db, booking.id, org.id)
            await db.commit()
            print(f"      [+] Created & Confirmed Booking #{booking.booking_number}")

            # Re-fetch booking allocations
            alloc_res = await db.execute(
                select(BookingAllocation).where(BookingAllocation.booking_id == booking.id)
            )
            allocations = list(alloc_res.scalars().all())

            # 7. Create & Approve Goods Receipt Note (GRN 1)
            print("      [*] Creating and Approving Goods Receipt Note (Intake of 500 Bags)...")
            grn1_payload = GoodsReceiptCreate(
                customer_id=cust1.id,
                warehouse_id=warehouse.id,
                booking_id=booking.id,
                vehicle_number="MH-43-AK-8899",
                driver_name="Ramesh Shinde",
                weighbridge_slip_number="WB-2026-9081",
                gross_weight=Decimal("26500.00"),
                tare_weight=Decimal("1500.00"),
                weight_unit="KG",
                notes="Quality checked at dock: Sound, clean, dry tubers. Approved for putaway.",
                lines=[
                    GoodsReceiptLineCreate(
                        commodity="Potato",
                        variety="Kufri Jyoti",
                        grade="Grade A (Large)",
                        quantity=Decimal("300.00"),
                        unit=CapacityUnit.BAGS,
                        storage_slot_id=slots_map["SLOT-B1"].id,
                        booking_allocation_id=allocations[0].id if allocations else None,
                        remarks="Putaway to Slot B1 complete.",
                    ),
                    GoodsReceiptLineCreate(
                        commodity="Potato",
                        variety="Kufri Jyoti",
                        grade="Grade A (Medium)",
                        quantity=Decimal("200.00"),
                        unit=CapacityUnit.BAGS,
                        storage_slot_id=slots_map["SLOT-B2"].id,
                        booking_allocation_id=allocations[1].id if len(allocations) > 1 else None,
                        remarks="Putaway to Slot B2 complete.",
                    ),
                ]
            )
            grn1 = await goods_receipt_service.create_goods_receipt(
                db, org.id, manager_user.id, grn1_payload
            )
            await db.commit()

            # Execute atomic 10-step approval
            grn1_approved = await goods_receipt_service.approve_goods_receipt(
                db, grn1.id, org.id, manager_user.id
            )
            await db.commit()
            print(f"      [+] Approved GRN #{grn1_approved.grn_number} -> Created Batches & Physical Ledger Stock!")

            # 8. Create Draft GRN (Arrival in progress)
            print("      [*] Creating Draft Goods Receipt Note (Dock Intake in Progress)...")
            grn2_payload = GoodsReceiptCreate(
                customer_id=cust1.id,
                warehouse_id=warehouse.id,
                booking_id=None,
                vehicle_number="MH-12-PQ-4455",
                driver_name="Sunil Jadhav",
                weighbridge_slip_number="WB-2026-9082",
                gross_weight=Decimal("13800.00"),
                tare_weight=Decimal("1300.00"),
                weight_unit="KG",
                notes="Second consignment arriving from cold transit. Unloading at dock 2.",
                lines=[
                    GoodsReceiptLineCreate(
                        commodity="Potato",
                        variety="Kufri Chipsona",
                        grade="Process Grade",
                        quantity=Decimal("250.00"),
                        unit=CapacityUnit.BAGS,
                        storage_slot_id=slots_map["SLOT-B3"].id,
                        remarks="Pending final sorting and moisture check.",
                    ),
                ]
            )
            grn2 = await goods_receipt_service.create_goods_receipt(
                db, org.id, created_users["staff@coldchain360.demo"].id, grn2_payload
            )
            await db.commit()
            print(f"      [+] Created Draft GRN #{grn2.grn_number} (Unapproved — 0 stock created)")

            # 9. Create Draft Outward Order
            print("      [*] Creating Sample Outward Order Request...")
            outward_payload = OutwardOrderCreate(
                customer_id=cust1.id,
                warehouse_id=warehouse.id,
                order_date=date.today(),
                requested_dispatch_date=date.today() + timedelta(days=3),
                notes="Export dispatch booking request for 100 bags to Nhava Sheva port.",
                lines=[
                    OutwardOrderLineCreate(
                        commodity="Potato",
                        variety="Kufri Jyoti",
                        grade="Grade A (Large)",
                        requested_quantity=Decimal("100.00"),
                        unit=CapacityUnit.BAGS,
                    )
                ]
            )
            outward_order = await outward_service.create_outward_order(
                db, org.id, owner_user.id, outward_payload
            )
            await db.commit()
            print(f"      [+] Created Outward Order #{outward_order.order_number}")
        else:
            print("      [=] Operational records already present for demo organization.")

    await engine.dispose()
    print("\n" + "=" * 72)
    print("Demo Seeding Completed Successfully!")
    print("=" * 72)


if __name__ == "__main__":
    asyncio.run(seed_demo_environment())

