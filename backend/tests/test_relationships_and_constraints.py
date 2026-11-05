import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from app.db.base import Base
import app.models as models


@pytest.fixture
def db_session():
    """In-memory SQLite synchronous session fixture for schema and relationship tests."""
    # Use SQLite in-memory engine with check_same_thread=False
    engine = create_engine("sqlite:///:memory:", echo=False)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    Base.metadata.drop_all(engine)


def test_organization_and_user_relationship(db_session: Session):
    org = models.Organization(
        name="Alpha Cold Storage Ltd",
        code="ORG-ALPHA",
        status=models.OrganizationStatus.ACTIVE,
    )
    db_session.add(org)
    db_session.flush()

    user_owner = models.User(
        organization_id=org.id,
        email="owner@alphacold.com",
        password_hash="argon2_hashed_secret",
        full_name="Rajesh Patel",
        role=models.UserRole.OWNER,
        is_active=True,
    )
    user_staff = models.User(
        organization_id=org.id,
        email="clerk@alphacold.com",
        password_hash="argon2_hashed_secret",
        full_name="Amit Kumar",
        role=models.UserRole.STAFF,
        is_active=True,
    )
    db_session.add_all([user_owner, user_staff])
    db_session.commit()

    # Verify bidirectional navigation
    reloaded_org = db_session.get(models.Organization, org.id)
    assert reloaded_org is not None
    assert len(reloaded_org.users) == 2
    user_roles = {u.role for u in reloaded_org.users}
    assert models.UserRole.OWNER in user_roles
    assert models.UserRole.STAFF in user_roles
    assert user_owner.organization.name == "Alpha Cold Storage Ltd"


def test_warehouse_hierarchy_relationships(db_session: Session):
    org = models.Organization(name="Beta Agro Vaults", code="ORG-BETA")
    db_session.add(org)
    db_session.flush()

    warehouse = models.Warehouse(
        organization_id=org.id,
        name="Main Hub Warehouse",
        code="WH-01",
        address="National Highway 8, Cold Zone",
    )
    db_session.add(warehouse)
    db_session.flush()

    chamber = models.Chamber(
        organization_id=org.id,
        warehouse_id=warehouse.id,
        name="Chamber A (Potato Cold Store)",
        code="C-01",
        capacity=Decimal("10000.00"),
        capacity_unit=models.CapacityUnit.BAGS,
        status="ACTIVE",
    )
    db_session.add(chamber)
    db_session.flush()

    floor = models.Floor(
        organization_id=org.id,
        chamber_id=chamber.id,
        name="Ground Deck",
        floor_number=1,
        capacity=Decimal("2500.00"),
        capacity_unit=models.CapacityUnit.BAGS,
    )
    db_session.add(floor)
    db_session.flush()

    slot = models.StorageSlot(
        organization_id=org.id,
        floor_id=floor.id,
        code="C1-F1-S01",
        name="Slot A-01",
        capacity=Decimal("250.00"),
        capacity_unit=models.CapacityUnit.BAGS,
        status=models.SlotStatus.AVAILABLE,
    )
    db_session.add(slot)
    db_session.commit()

    # Traverse entire hierarchy from Organization to Slot
    reloaded_wh = db_session.get(models.Warehouse, warehouse.id)
    assert len(reloaded_wh.chambers) == 1
    assert len(reloaded_wh.chambers[0].floors) == 1
    assert len(reloaded_wh.chambers[0].floors[0].slots) == 1

    fetched_slot = reloaded_wh.chambers[0].floors[0].slots[0]
    assert fetched_slot.code == "C1-F1-S01"
    assert fetched_slot.capacity == Decimal("250.00")
    assert fetched_slot.capacity_unit == models.CapacityUnit.BAGS
    assert fetched_slot.status == models.SlotStatus.AVAILABLE


def test_customer_and_booking_relationships(db_session: Session):
    org = models.Organization(name="Gamma Logistics", code="ORG-GAMMA")
    db_session.add(org)
    db_session.flush()

    customer = models.Customer(
        organization_id=org.id,
        name="Kisan Agro Producers",
        phone="+91-9876543210",
        email="kisan@example.com",
    )
    db_session.add(customer)
    db_session.flush()

    booking = models.Booking(
        organization_id=org.id,
        customer_id=customer.id,
        booking_number="BK-2026-0001",
        booking_date=date.today(),
        expected_arrival_date=date.today(),
        commodity="Potato",
        variety="Kufri Pukhraj",
        requested_quantity=Decimal("500.00"),
        capacity_unit=models.CapacityUnit.BAGS,
        status=models.BookingStatus.CONFIRMED,
        notes="Advance booking for harvest intake",
    )
    db_session.add(booking)
    db_session.commit()

    reloaded_cust = db_session.get(models.Customer, customer.id)
    assert len(reloaded_cust.bookings) == 1
    assert reloaded_cust.bookings[0].booking_number == "BK-2026-0001"
    assert reloaded_cust.bookings[0].status == models.BookingStatus.CONFIRMED


def test_batch_and_batch_location_multi_slot_allocation(db_session: Session):
    """
    Verify core inventory requirement:
    - One batch can occupy multiple slots.
    - Multiple batches can occupy one slot.
    """
    org = models.Organization(name="Delta Vaults", code="ORG-DELTA")
    db_session.add(org)
    db_session.flush()

    wh = models.Warehouse(organization_id=org.id, name="WH Delta", code="WH-D")
    db_session.add(wh)
    db_session.flush()

    ch = models.Chamber(organization_id=org.id, warehouse_id=wh.id, name="Chamber 1", code="C-01", capacity=Decimal("5000.00"))
    db_session.add(ch)
    db_session.flush()

    fl = models.Floor(organization_id=org.id, chamber_id=ch.id, name="Floor 1", floor_number=1, capacity=Decimal("2500.00"))
    db_session.add(fl)
    db_session.flush()

    slot1 = models.StorageSlot(organization_id=org.id, floor_id=fl.id, code="S-01", name="Slot 1", capacity=Decimal("300.00"))
    slot2 = models.StorageSlot(organization_id=org.id, floor_id=fl.id, code="S-02", name="Slot 2", capacity=Decimal("300.00"))
    customer = models.Customer(organization_id=org.id, name="Farmer Ramesh", phone="1234567890")
    db_session.add_all([slot1, slot2, customer])
    db_session.flush()

    # Batch 1: 500 bags total, split between Slot 1 (300 bags) and Slot 2 (200 bags)
    batch1 = models.InventoryBatch(
        organization_id=org.id,
        customer_id=customer.id,
        batch_number="BAT-2026-0001",
        commodity="Potato",
        variety="Jyoti",
        grade="Full Size",
        original_quantity=Decimal("500.00"),
        current_quantity=Decimal("500.00"),
        unit=models.CapacityUnit.BAGS,
        received_date=date.today(),
        status=models.BatchStatus.ACTIVE,
    )
    db_session.add(batch1)
    db_session.flush()

    loc1_batch1 = models.BatchLocation(
        organization_id=org.id,
        batch_id=batch1.id,
        storage_slot_id=slot1.id,
        current_quantity=Decimal("300.00"),
        unit=models.CapacityUnit.BAGS,
    )
    loc2_batch1 = models.BatchLocation(
        organization_id=org.id,
        batch_id=batch1.id,
        storage_slot_id=slot2.id,
        current_quantity=Decimal("200.00"),
        unit=models.CapacityUnit.BAGS,
    )

    # Batch 2: Another customer's batch sharing Slot 2 with 50 bags
    customer2 = models.Customer(organization_id=org.id, name="Farmer Suresh", phone="9876543210")
    db_session.add(customer2)
    db_session.flush()

    batch2 = models.InventoryBatch(
        organization_id=org.id,
        customer_id=customer2.id,
        batch_number="BAT-2026-0002",
        commodity="Potato",
        variety="Chandramukhi",
        grade="Mini",
        original_quantity=Decimal("50.00"),
        current_quantity=Decimal("50.00"),
        unit=models.CapacityUnit.BAGS,
        received_date=date.today(),
        status=models.BatchStatus.ACTIVE,
    )
    db_session.add(batch2)
    db_session.flush()

    loc1_batch2 = models.BatchLocation(
        organization_id=org.id,
        batch_id=batch2.id,
        storage_slot_id=slot2.id,
        current_quantity=Decimal("50.00"),
        unit=models.CapacityUnit.BAGS,
    )
    db_session.add_all([loc1_batch1, loc2_batch1, loc1_batch2])
    db_session.commit()

    # Verification:
    # 1. Batch 1 occupies 2 different slots (Slot 1 and Slot 2)
    reloaded_b1 = db_session.get(models.InventoryBatch, batch1.id)
    assert len(reloaded_b1.locations) == 2
    allocated_sum_b1 = sum(loc.current_quantity for loc in reloaded_b1.locations)
    assert allocated_sum_b1 == Decimal("500.00")

    # 2. Slot 2 holds allocations from 2 different batches (Batch 1 and Batch 2)
    reloaded_s2 = db_session.get(models.StorageSlot, slot2.id)
    assert len(reloaded_s2.batch_locations) == 2
    allocated_sum_s2 = sum(loc.current_quantity for loc in reloaded_s2.batch_locations)
    assert allocated_sum_s2 == Decimal("250.00")  # 200 from B1 + 50 from B2 <= 300 capacity


def test_stock_movement_ledger_relationships(db_session: Session):
    org = models.Organization(name="Epsilon Storage", code="ORG-EPSILON")
    db_session.add(org)
    db_session.flush()

    wh = models.Warehouse(organization_id=org.id, name="WH Epsilon", code="WH-E")
    db_session.add(wh)
    db_session.flush()

    ch = models.Chamber(organization_id=org.id, warehouse_id=wh.id, name="Ch 1", code="C-01", capacity=Decimal("1000.00"))
    db_session.add(ch)
    db_session.flush()

    fl = models.Floor(organization_id=org.id, chamber_id=ch.id, name="F 1", floor_number=1, capacity=Decimal("500.00"))
    db_session.add(fl)
    db_session.flush()

    slot_src = models.StorageSlot(organization_id=org.id, floor_id=fl.id, code="S-SRC", name="Source Slot", capacity=Decimal("200.00"))
    slot_dst = models.StorageSlot(organization_id=org.id, floor_id=fl.id, code="S-DST", name="Dest Slot", capacity=Decimal("200.00"))
    customer = models.Customer(organization_id=org.id, name="Agro Trader", phone="5551234567")
    user = models.User(organization_id=org.id, email="staff@epsilon.com", password_hash="pwd", full_name="Operator 1")
    db_session.add_all([slot_src, slot_dst, customer, user])
    db_session.flush()

    batch = models.InventoryBatch(
        organization_id=org.id,
        customer_id=customer.id,
        batch_number="BAT-TRANSFER-01",
        commodity="Potato",
        variety="Kufri Chipsona",
        original_quantity=Decimal("100.00"),
        current_quantity=Decimal("100.00"),
        unit=models.CapacityUnit.BAGS,
        received_date=date.today(),
    )
    db_session.add(batch)
    db_session.flush()

    movement = models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=models.StockMovementType.TRANSFER,
        quantity=Decimal("25.00"),
        unit=models.CapacityUnit.BAGS,
        source_slot_id=slot_src.id,
        destination_slot_id=slot_dst.id,
        reference_type="SLOT_TRANSFER",
        reference_id=uuid.uuid4(),
        performed_by_user_id=user.id,
        remarks="Relocated for refrigeration balancing",
    )
    db_session.add(movement)
    db_session.commit()

    reloaded_mov = db_session.get(models.StockMovement, movement.id)
    assert reloaded_mov.batch.batch_number == "BAT-TRANSFER-01"
    assert reloaded_mov.source_slot.code == "S-SRC"
    assert reloaded_mov.destination_slot.code == "S-DST"
    assert reloaded_mov.performed_by_user.email == "staff@epsilon.com"
    assert reloaded_mov.movement_type == models.StockMovementType.TRANSFER


def test_database_check_constraints_declared():
    """Verify check constraints are declared on the SQLAlchemy Table definitions."""
    metadata = Base.metadata

    def get_check_constraint_names(table_name: str) -> set:
        table = metadata.tables[table_name]
        return {
            c.name for c in table.constraints if c.__class__.__name__ == "CheckConstraint"
        }

    assert "ck_chambers_capacity_positive" in get_check_constraint_names("chambers")
    assert "ck_floors_capacity_positive" in get_check_constraint_names("floors")
    assert "ck_storage_slots_capacity_positive" in get_check_constraint_names("storage_slots")
    assert "ck_bookings_quantity_positive" in get_check_constraint_names("bookings")
    assert "ck_goods_receipts_gross_tare" in get_check_constraint_names("goods_receipts")
    assert "ck_goods_receipts_net_weight_positive" in get_check_constraint_names("goods_receipts")
    assert "ck_goods_receipt_lines_quantity_positive" in get_check_constraint_names("goods_receipt_lines")
    assert "ck_inventory_batches_current_quantity_positive" in get_check_constraint_names("inventory_batches")
    assert "ck_inventory_batches_original_quantity_positive" in get_check_constraint_names("inventory_batches")
    assert "ck_batch_locations_quantity_positive" in get_check_constraint_names("batch_locations")
    assert "ck_stock_movements_quantity_positive" in get_check_constraint_names("stock_movements")
    assert "ck_stock_movements_transfer_slots" in get_check_constraint_names("stock_movements")


def test_runtime_negative_capacity_constraint(db_session: Session):
    """Verify database check constraint prevents negative slot capacity."""
    org = models.Organization(name="Constraint Org", code="ORG-CONST")
    db_session.add(org)
    db_session.flush()

    wh = models.Warehouse(organization_id=org.id, name="WH Const", code="WH-C")
    db_session.add(wh)
    db_session.flush()

    ch = models.Chamber(organization_id=org.id, warehouse_id=wh.id, name="Ch 1", code="C-01", capacity=Decimal("1000.00"))
    db_session.add(ch)
    db_session.flush()

    fl = models.Floor(organization_id=org.id, chamber_id=ch.id, name="F 1", floor_number=1, capacity=Decimal("500.00"))
    db_session.add(fl)
    db_session.flush()

    slot_invalid = models.StorageSlot(
        organization_id=org.id,
        floor_id=fl.id,
        code="INVALID-SLOT",
        name="Invalid Negative Capacity",
        capacity=Decimal("-50.00"),  # Violates ck_storage_slots_capacity_positive
        capacity_unit=models.CapacityUnit.BAGS,
    )
    db_session.add(slot_invalid)
    with pytest.raises(Exception):
        db_session.commit()
    db_session.rollback()


def test_runtime_goods_receipt_gross_tare_constraint(db_session: Session):
    """Verify check constraint enforces gross_weight >= tare_weight."""
    org = models.Organization(name="Weight Org", code="ORG-WEIGHT")
    db_session.add(org)
    db_session.flush()

    customer = models.Customer(organization_id=org.id, name="Farmer W", phone="1112223334")
    user = models.User(organization_id=org.id, email="scale@weight.com", password_hash="pwd", full_name="Scale Operator")
    db_session.add_all([customer, user])
    db_session.flush()

    invalid_receipt = models.GoodsReceipt(
        organization_id=org.id,
        customer_id=customer.id,
        created_by_user_id=user.id,
        grn_number="GRN-FAIL-01",
        vehicle_number="XX-01-YY-0000",
        gross_weight=Decimal("5000.00"),
        tare_weight=Decimal("6000.00"),  # Tare > Gross: VIOLATION
        net_weight=Decimal("-1000.00"),
        received_at=datetime.now(timezone.utc),
    )
    db_session.add(invalid_receipt)
    with pytest.raises(Exception):
        db_session.commit()
    db_session.rollback()


def test_runtime_transfer_slots_mandatory_constraint(db_session: Session):
    """Verify check constraint enforces source and destination slot presence on TRANSFER."""
    org = models.Organization(name="Transfer Org", code="ORG-XFER")
    db_session.add(org)
    db_session.flush()

    customer = models.Customer(organization_id=org.id, name="Trader T", phone="9998887776")
    db_session.add(customer)
    db_session.flush()

    batch = models.InventoryBatch(
        organization_id=org.id,
        customer_id=customer.id,
        batch_number="BAT-XFER-FAIL",
        commodity="Potato",
        variety="Jyoti",
        original_quantity=Decimal("100.00"),
        current_quantity=Decimal("100.00"),
        unit=models.CapacityUnit.BAGS,
        received_date=date.today(),
    )
    db_session.add(batch)
    db_session.flush()

    # Invalid TRANSFER missing destination_slot_id
    invalid_transfer = models.StockMovement(
        organization_id=org.id,
        batch_id=batch.id,
        movement_type=models.StockMovementType.TRANSFER,
        quantity=Decimal("10.00"),
        unit=models.CapacityUnit.BAGS,
        source_slot_id=uuid.uuid4(),
        destination_slot_id=None,  # Missing destination slot!
        reference_type="SLOT_TRANSFER",
    )
    db_session.add(invalid_transfer)
    with pytest.raises(Exception):
        db_session.commit()
    db_session.rollback()

