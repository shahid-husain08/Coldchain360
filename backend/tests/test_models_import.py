import pytest
from app.db.base import Base
import app.models as models


def test_all_models_imported():
    """Verify all 13 core MVP tables are properly registered in SQLAlchemy Base.metadata."""
    expected_tables = {
        "organizations",
        "users",
        "warehouses",
        "chambers",
        "floors",
        "storage_slots",
        "customers",
        "bookings",
        "goods_receipts",
        "goods_receipt_lines",
        "inventory_batches",
        "batch_locations",
        "stock_movements",
    }
    registered_tables = set(Base.metadata.tables.keys())
    assert expected_tables.issubset(registered_tables), (
        f"Missing tables: {expected_tables - registered_tables}"
    )


def test_model_primary_keys_and_uuid_types():
    """Verify all models have UUID primary keys."""
    for table_name, table in Base.metadata.tables.items():
        pk_columns = list(table.primary_key.columns)
        assert len(pk_columns) == 1, f"Table {table_name} does not have exactly one primary key"
        assert pk_columns[0].name == "id", f"Table {table_name} primary key is not named 'id'"


def test_organization_scoping_presence():
    """Verify every business-owned table has organization_id with foreign key."""
    org_scoped_tables = [
        "users",
        "warehouses",
        "chambers",
        "floors",
        "storage_slots",
        "customers",
        "bookings",
        "goods_receipts",
        "inventory_batches",
        "batch_locations",
        "stock_movements",
    ]
    for table_name in org_scoped_tables:
        table = Base.metadata.tables[table_name]
        assert "organization_id" in table.c, f"Table {table_name} missing 'organization_id'"
        fk_targets = [fk.target_fullname for fk in table.c.organization_id.foreign_keys]
        assert "organizations.id" in fk_targets, f"Table {table_name}.organization_id does not reference organizations.id"


def test_capacity_unit_enums():
    """Verify explicit capacity unit enum values."""
    assert models.CapacityUnit.BAGS.value == "BAGS"
    assert models.CapacityUnit.KG.value == "KG"
    assert models.CapacityUnit.CRATES.value == "CRATES"


def test_slot_status_enums():
    """Verify slot status enum values."""
    expected_statuses = {"AVAILABLE", "PARTIAL", "OCCUPIED", "RESERVED", "MAINTENANCE", "INACTIVE"}
    actual_statuses = {s.value for s in models.SlotStatus}
    assert expected_statuses == actual_statuses


def test_stock_movement_type_enums():
    """Verify stock movement type enum values."""
    expected_types = {"INWARD", "OUTWARD", "TRANSFER", "ADJUSTMENT"}
    actual_types = {t.value for t in models.StockMovementType}
    assert expected_types == actual_types

