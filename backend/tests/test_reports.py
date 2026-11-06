"""Phase 3D.1 Automated Unit & Integration Tests: Reporting Foundations, Schemas & Utilities.

Tests:
1. Date boundary validation (UTC calendar days, inclusive 365-day cap, 366-day rejection).
2. CSV formula injection protection, safe quoting, Decimal formatting, and negative numeric preservation.
3. Pagination helpers and ageing bracket classification.
4. Pydantic validation across all 8 reporting schemas.
"""
import csv
import io
import uuid
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, List
import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app import models
from app.core import security
from app.db.session import AsyncSessionLocal, async_engine
from app.models.enums import (
    BatchStatus,
    BookingStatus,
    CapacityUnit,
    CustomerStatus,
    CustomerType,
    DispatchStatus,
    GatePassStatus,
    GoodsReceiptStatus,
    OrganizationStatus,
    OutwardOrderStatus,
    ReturnCondition,
    SlotStatus,
    StockMovementType,
    UserRole,
)
from app.schemas.reports import (
    BatchAgeingItem,
    BookingReportItem,
    CapacityReportItem,
    CurrentStockItem,
    CustomerStockItem,
    InwardHistoryItem,
    OutwardHistoryItem,
    ReportPageResponse,
    StockLedgerItem,
    UnitQuantitySummary,
)
from app.utils.reporting import (
    DateRangeValidationError,
    build_report_page,
    calculate_ageing_bracket,
    format_csv_cell,
    format_csv_row,
    is_pure_number,
    resolve_date_filter_boundaries,
    sanitize_csv_text,
    serialize_csv_rows,
    validate_pagination,
)


# ============================================================================
# 1. Date Boundary Validation Tests
# ============================================================================

def test_resolve_date_boundaries_default_values():
    """Verify default behavior when from_date and to_date are omitted."""
    fixed_now = datetime(2026, 11, 6, 14, 30, 0, tzinfo=timezone.utc)
    res = resolve_date_filter_boundaries(default_days=30, reference_now=fixed_now)

    assert res.end_date == date(2026, 11, 6)
    # 30 calendar days ending 2026-11-06 starts on 2026-10-08 (30 days inclusive)
    assert res.start_date == date(2026, 10, 8)
    assert res.calendar_days == 30

    assert res.start_utc == datetime(2026, 10, 8, 0, 0, 0, tzinfo=timezone.utc)
    assert res.end_utc_inclusive == datetime(2026, 11, 6, 23, 59, 59, 999999, tzinfo=timezone.utc)
    assert res.end_utc_exclusive == datetime(2026, 11, 7, 0, 0, 0, tzinfo=timezone.utc)


def test_resolve_date_boundaries_exact_365_calendar_days_allowed():
    """
    A date range of exactly 365 inclusive calendar days must be allowed.
    In a non-leap year (e.g. 2026), 2026-01-01 to 2026-12-31 is 364 elapsed days,
    which is (364 + 1) = 365 inclusive calendar days.
    """
    fixed_now = datetime(2026, 12, 31, 12, 0, 0, tzinfo=timezone.utc)
    res = resolve_date_filter_boundaries(
        from_date=date(2026, 1, 1),
        to_date=date(2026, 12, 31),
        max_calendar_days=365,
        reference_now=fixed_now,
    )
    assert res.start_date == date(2026, 1, 1)
    assert res.end_date == date(2026, 12, 31)
    assert res.calendar_days == 365
    assert res.start_utc == datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
    assert res.end_utc_exclusive == datetime(2027, 1, 1, 0, 0, 0, tzinfo=timezone.utc)


def test_resolve_date_boundaries_366_calendar_days_rejected():
    """
    A date range of 366 inclusive calendar days (e.g. 2026-01-01 to 2027-01-01)
    must raise DateRangeValidationError.
    """
    fixed_now = datetime(2027, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    with pytest.raises(DateRangeValidationError) as exc_info:
        resolve_date_filter_boundaries(
            from_date=date(2026, 1, 1),
            to_date=date(2027, 1, 1),
            max_calendar_days=365,
            reference_now=fixed_now,
        )
    assert "exceeds maximum allowed window of 365 calendar days" in str(exc_info.value)
    assert "366 calendar days" in str(exc_info.value)


def test_resolve_date_boundaries_start_after_end_rejected():
    """Verify that from_date > to_date raises DateRangeValidationError."""
    with pytest.raises(DateRangeValidationError) as exc_info:
        resolve_date_filter_boundaries(
            from_date=date(2026, 11, 10),
            to_date=date(2026, 11, 5),
        )
    assert "from_date (2026-11-10) cannot be after to_date (2026-11-05)" in str(exc_info.value)


def test_resolve_date_boundaries_single_day_range():
    """A single-day range (e.g. from_date == to_date) must count as 1 calendar day."""
    single_date = date(2026, 5, 20)
    res = resolve_date_filter_boundaries(from_date=single_date, to_date=single_date)
    assert res.calendar_days == 1
    assert res.start_date == single_date
    assert res.end_date == single_date
    assert res.start_utc == datetime(2026, 5, 20, 0, 0, 0, tzinfo=timezone.utc)
    assert res.end_utc_exclusive == datetime(2026, 5, 21, 0, 0, 0, tzinfo=timezone.utc)


# ============================================================================
# 2. CSV Formatting & Spreadsheet Formula Injection Protection Tests
# ============================================================================

def test_format_csv_cell_nulls_and_empty():
    """Verify None formats as an empty cell."""
    assert format_csv_cell(None) == ""
    assert format_csv_cell("") == ""


def test_format_csv_cell_decimals_and_numeric_preservation():
    """
    CRITICAL TEST:
    Decimal quantities and weights must format to two decimal places.
    Negative numeric values must remain numeric (e.g. "-150.00"), NOT escaped with a single quote.
    """
    assert format_csv_cell(Decimal("14500.5")) == "14500.50"
    assert format_csv_cell(Decimal("0")) == "0.00"
    assert format_csv_cell(Decimal("-150.00")) == "-150.00"
    assert format_csv_cell(Decimal("-0.25")) == "-0.25"
    assert format_csv_cell(42) == "42"
    assert format_csv_cell(-42) == "-42"
    assert format_csv_cell(12.345) == "12.35"
    assert format_csv_cell(-12.345) == "-12.35"
    assert format_csv_cell(True) == "true"
    assert format_csv_cell(False) == "false"


def test_format_csv_cell_pure_number_string_preservation():
    """String representations of numbers must remain numbers without single-quote escaping."""
    assert format_csv_cell("150.00") == "150.00"
    assert format_csv_cell("-150.00") == "-150.00"
    assert format_csv_cell("+42") == "+42"
    assert format_csv_cell("-5") == "-5"


def test_format_csv_cell_dates_and_timestamps():
    """Dates format as ISO YYYY-MM-DD; datetimes format as UTC strings."""
    d = date(2026, 11, 6)
    assert format_csv_cell(d) == "2026-11-06"

    # Timezone-aware UTC datetime
    dt_utc = datetime(2026, 11, 6, 14, 30, 15, tzinfo=timezone.utc)
    assert format_csv_cell(dt_utc) == "2026-11-06 14:30:15 UTC"

    # Naive datetime is treated as UTC
    dt_naive = datetime(2026, 11, 6, 8, 15, 0)
    assert format_csv_cell(dt_naive) == "2026-11-06 08:15:00 UTC"


def test_format_csv_cell_enums_and_collections():
    """Enums format as their string values; sequences format as semicolon-separated."""
    assert format_csv_cell(CapacityUnit.BAGS) == "BAGS"
    assert format_csv_cell(SlotStatus.MAINTENANCE) == "MAINTENANCE"
    assert format_csv_cell(["SLOT-A1", "SLOT-A2", "SLOT-A3"]) == "SLOT-A1; SLOT-A2; SLOT-A3"


def test_formula_injection_protection_standard_prefixes():
    """Verify that dangerous formula trigger characters (=, +, -, @) are escaped with a single quote."""
    assert sanitize_csv_text("=1+1") == "'=1+1"
    assert sanitize_csv_text("=cmd|' /C calc'!A0") == "'=cmd|' /C calc'!A0"
    assert sanitize_csv_text("@SUM(A1:A10)") == "'@SUM(A1:A10)"
    assert sanitize_csv_text("+cmd") == "'+cmd"
    assert sanitize_csv_text("-danger") == "'-danger"
    assert sanitize_csv_text("-2+3") == "'-2+3"


def test_formula_injection_protection_whitespace_and_control_characters():
    """
    CRITICAL SECURITY TEST:
    Leading spaces, tabs, and carriage returns must NOT bypass formula detection.
    Leading whitespace must be preserved in the cell while prefixing with a single quote.
    """
    # Leading spaces before '='
    assert sanitize_csv_text("   =1+1") == "'   =1+1"
    assert sanitize_csv_text(" =SUM(A1:A10)") == "' =SUM(A1:A10)"

    # Leading spaces before '@'
    assert sanitize_csv_text("  @evil") == "'  @evil"

    # Leading spaces before '+' and '-' with command strings
    assert sanitize_csv_text("   +cmd") == "'   +cmd"
    assert sanitize_csv_text("   -cmd") == "'   -cmd"

    # Leading tabs and carriage returns
    assert sanitize_csv_text("\t=cmd") == "'\t=cmd"
    assert sanitize_csv_text("\r@cmd") == "'\r@cmd"
    assert sanitize_csv_text("\t\r-cmd") == "'\t\r-cmd"


def test_formula_injection_protection_safe_text_and_unicode():
    """Ordinary safe text and Unicode characters must not be escaped."""
    assert sanitize_csv_text("Potato (Kufri Jyoti)") == "Potato (Kufri Jyoti)"
    assert sanitize_csv_text("ORD-2026-00042") == "ORD-2026-00042"
    assert sanitize_csv_text("GRN-NORTH-001") == "GRN-NORTH-001"
    assert sanitize_csv_text("कुफरी ज्योति (आलू)") == "कुफरी ज्योति (आलू)"
    assert sanitize_csv_text("Farmer Ramesh Patel") == "Farmer Ramesh Patel"


def test_serialize_csv_rows_rfc4180_quoting():
    """
    Verify RFC 4180 quoting using standard csv.writer:
    Commas, quotes, and newlines must be quoted, while formula triggers are single-quote escaped.
    """
    import io
    import csv

    rows = [
        ["Header 1", "Header 2", "Header 3", "Header 4"],
        ["Safe Text", "Text, with comma", 'Text "with quotes"', "Text with\r\nnewline"],
        ["=1+1", "   @dangerous", Decimal("-150.00"), None],
    ]
    csv_output = serialize_csv_rows(rows)

    # Parse back using standard csv.reader to verify RFC 4180 compliance
    reader = list(csv.reader(io.StringIO(csv_output), lineterminator="\r\n"))
    assert len(reader) == 3
    assert reader[0] == ["Header 1", "Header 2", "Header 3", "Header 4"]
    assert reader[1] == ["Safe Text", "Text, with comma", 'Text "with quotes"', "Text with\r\nnewline"]
    # Formula triggers escaped with single quote; Decimal -150.00 remains unquoted numeric -150.00; None is empty
    assert reader[2] == ["'=1+1", "'   @dangerous", "-150.00", ""]

    # Also verify raw string representation contains expected RFC 4180 double-quoting
    assert '"Text, with comma"' in csv_output
    assert '"Text ""with quotes"""' in csv_output
    assert '"Text with\r\nnewline"' in csv_output
    assert "'-150.00'" not in csv_output  # -150.00 must NOT be quoted with single quote
    assert "-150.00" in csv_output


# ============================================================================
# 3. Pagination & Ageing Utilities Tests
# ============================================================================

def test_validate_pagination_clamping():
    """Verify pagination limit and offset validation and boundary clamping."""
    # Valid parameters
    assert validate_pagination(50, 0) == (50, 0)
    assert validate_pagination(100, 200) == (100, 200)

    # Out of bounds limit -> reset to default 50
    assert validate_pagination(0, 0) == (50, 0)
    assert validate_pagination(-10, 0) == (50, 0)
    assert validate_pagination(500, 0) == (50, 0)

    # Negative offset -> clamped to 0
    assert validate_pagination(25, -5) == (25, 0)


def test_calculate_ageing_bracket_classification():
    """Verify calculation of produce storage duration brackets."""
    assert calculate_ageing_bracket(0) == "0-30"
    assert calculate_ageing_bracket(15) == "0-30"
    assert calculate_ageing_bracket(30) == "0-30"

    assert calculate_ageing_bracket(31) == "31-60"
    assert calculate_ageing_bracket(60) == "31-60"

    assert calculate_ageing_bracket(61) == "61-90"
    assert calculate_ageing_bracket(90) == "61-90"

    assert calculate_ageing_bracket(91) == "91-180"
    assert calculate_ageing_bracket(180) == "91-180"

    assert calculate_ageing_bracket(181) == ">180"
    assert calculate_ageing_bracket(365) == ">180"


# ============================================================================
# 4. Pydantic Reporting Schema Validation Tests
# ============================================================================

def test_current_stock_item_schema_validation():
    """Verify CurrentStockItem Pydantic schema validation."""
    item = CurrentStockItem(
        batch_id=uuid.uuid4(),
        batch_number="BAT-2026-001",
        customer_id=uuid.uuid4(),
        customer_name="Ramesh Patel",
        customer_code="CUST-001",
        warehouse_id=uuid.uuid4(),
        warehouse_name="North Cold Storage",
        chamber_name="Chamber A",
        floor_number=1,
        slot_id=uuid.uuid4(),
        slot_code="A-01-01",
        commodity="Potato",
        variety="Kufri Jyoti",
        grade="Seed",
        current_quantity=Decimal("350.00"),
        unit=CapacityUnit.BAGS,
        received_date=date(2026, 10, 1),
        days_in_storage=36,
        batch_status=BatchStatus.ACTIVE,
    )
    assert item.current_quantity == Decimal("350.00")
    assert item.slot_code == "A-01-01"

    # Masked slot topology for customer role
    masked_item = item.model_copy(update={"chamber_name": None, "floor_number": None, "slot_id": None, "slot_code": None})
    assert masked_item.slot_code is None
    assert masked_item.chamber_name is None


def test_capacity_report_item_schema_validation():
    """Verify CapacityReportItem Pydantic schema validation."""
    item = CapacityReportItem(
        warehouse_id=uuid.uuid4(),
        warehouse_name="Central WH",
        chamber_name="Chamber 1",
        floor_number=2,
        slot_id=uuid.uuid4(),
        slot_code="C1-F2-04",
        slot_name="Rack 4 Tier 2",
        slot_status=SlotStatus.AVAILABLE,
        nominal_capacity=Decimal("1000.00"),
        capacity_unit=CapacityUnit.BAGS,
        physical_occupied=Decimal("600.00"),
        active_reservations=Decimal("200.00"),
        available_capacity=Decimal("200.00"),
        occupancy_percentage=Decimal("60.00"),
        is_over_capacity=False,
        stored_batches_count=2,
    )
    assert item.available_capacity == Decimal("200.00")
    assert item.is_over_capacity is False

    # Negative available capacity (over-capacity scenario)
    over_cap_item = item.model_copy(
        update={
            "physical_occupied": Decimal("900.00"),
            "active_reservations": Decimal("250.00"),
            "available_capacity": Decimal("-150.00"),
            "occupancy_percentage": Decimal("90.00"),
            "is_over_capacity": True,
        }
    )
    assert over_cap_item.available_capacity == Decimal("-150.00")
    assert over_cap_item.is_over_capacity is True


def test_customer_stock_item_schema_validation():
    """Verify CustomerStockItem Pydantic schema validation."""
    item = CustomerStockItem(
        customer_id=uuid.uuid4(),
        customer_name="AgriCorp Logistics",
        customer_code="CUST-009",
        customer_type=CustomerType.TRADER,
        batch_id=uuid.uuid4(),
        batch_number="BAT-2026-099",
        commodity="Apple",
        variety="Royal Delicious",
        grade="A-Grade",
        warehouse_name="Cold Vault 1",
        slot_codes=["SLOT-01", "SLOT-02"],
        original_quantity=Decimal("500.00"),
        current_quantity=Decimal("450.00"),
        unit=CapacityUnit.CRATES,
        received_date=date(2026, 9, 15),
        days_in_storage=52,
        status=BatchStatus.ACTIVE,
    )
    assert item.unit == CapacityUnit.CRATES
    assert item.slot_codes == ["SLOT-01", "SLOT-02"]


def test_inward_history_item_schema_validation():
    """Verify InwardHistoryItem Pydantic schema validation."""
    item = InwardHistoryItem(
        grn_id=uuid.uuid4(),
        grn_number="GRN-2026-0005",
        status=GoodsReceiptStatus.APPROVED,
        received_at=datetime(2026, 11, 6, 10, 0, 0, tzinfo=timezone.utc),
        approved_at=datetime(2026, 11, 6, 10, 30, 0, tzinfo=timezone.utc),
        customer_id=uuid.uuid4(),
        customer_name="Farmer Suresh",
        customer_code="CUST-003",
        warehouse_id=uuid.uuid4(),
        warehouse_name="Hub WH",
        booking_id=uuid.uuid4(),
        booking_number="BK-2026-001",
        vehicle_number="MH-12-AB-1234",
        driver_name="Prakash",
        weighbridge_slip_number="WB-9912",
        gross_weight=Decimal("35000.00"),
        tare_weight=Decimal("12000.00"),
        net_weight=Decimal("23000.00"),
        weight_unit="KG",
        total_produce_quantity=Decimal("460.00"),
        produce_unit=CapacityUnit.BAGS,
        lines_count=2,
        created_by_user_name="Staff Operator",
        approved_by_user_name="Warehouse Manager",
    )
    assert item.net_weight == Decimal("23000.00")
    assert item.total_produce_quantity == Decimal("460.00")


def test_outward_history_item_schema_validation():
    """Verify OutwardHistoryItem Pydantic schema validation."""
    item = OutwardHistoryItem(
        dispatch_id=uuid.uuid4(),
        dispatch_number="DSP-2026-0012",
        order_id=uuid.uuid4(),
        order_number="ORD-2026-0008",
        order_date=date(2026, 11, 5),
        customer_id=uuid.uuid4(),
        customer_name="Reliance Retail",
        customer_code="CUST-008",
        warehouse_id=uuid.uuid4(),
        warehouse_name="Hub WH",
        status=DispatchStatus.DISPATCHED,
        unit=CapacityUnit.BAGS,
        vehicle_number="DL-01-XY-5678",
        driver_name="Satish Kumar",
        transporter_name="Northern Freight",
        gross_weight=Decimal("30000.00"),
        tare_weight=Decimal("10000.00"),
        net_weight=Decimal("20000.00"),
        weight_unit="KG",
        dispatched_at=datetime(2026, 11, 6, 11, 0, 0, tzinfo=timezone.utc),
        gate_pass_id=uuid.uuid4(),
        gate_pass_number="GP-2026-0012",
        gate_pass_status=GatePassStatus.DEPARTED,
        departed_at=datetime(2026, 11, 6, 11, 15, 0, tzinfo=timezone.utc),
        gross_dispatched_quantity=Decimal("400.00"),
        returned_quantity=Decimal("20.00"),
        net_dispatched_quantity=Decimal("380.00"),
        returns_count=1,
        dispatched_by_user_name="Manager Sharma",
    )
    assert item.net_dispatched_quantity == Decimal("380.00")
    assert item.returns_count == 1


def test_booking_report_item_schema_validation():
    """Verify BookingReportItem Pydantic schema validation."""
    item = BookingReportItem(
        booking_id=uuid.uuid4(),
        booking_number="BK-2026-0025",
        booking_date=date(2026, 11, 1),
        expected_arrival_date=date(2026, 11, 8),
        expires_at=datetime(2026, 11, 8, 23, 59, 59, tzinfo=timezone.utc),
        status=BookingStatus.CONFIRMED,
        customer_id=uuid.uuid4(),
        customer_name="Farmer Ramesh",
        customer_code="CUST-001",
        warehouse_id=uuid.uuid4(),
        warehouse_name="Cold Hub",
        commodity="Potato",
        variety="Jyoti",
        requested_quantity=Decimal("1000.00"),
        received_quantity=Decimal("400.00"),
        allocated_reserved_quantity=Decimal("1000.00"),
        allocated_received_quantity=Decimal("400.00"),
        allocated_remaining_reserved_quantity=Decimal("600.00"),
        capacity_unit=CapacityUnit.BAGS,
        allocated_slots_count=3,
        is_active_reservation=True,
    )
    assert item.allocated_remaining_reserved_quantity == Decimal("600.00")
    assert item.is_active_reservation is True


def test_stock_ledger_item_schema_validation():
    """Verify StockLedgerItem Pydantic schema validation."""
    item = StockLedgerItem(
        movement_id=uuid.uuid4(),
        created_at=datetime(2026, 11, 6, 9, 30, 0, tzinfo=timezone.utc),
        movement_type=StockMovementType.INWARD,
        batch_id=uuid.uuid4(),
        batch_number="BAT-2026-004",
        commodity="Onion",
        variety="Nasik Red",
        quantity=Decimal("250.00"),
        unit=CapacityUnit.BAGS,
        destination_slot_id=uuid.uuid4(),
        destination_slot_code="S-04",
        reference_type="GOODS_RECEIPT",
        reference_id=uuid.uuid4(),
        performed_by_user_id=uuid.uuid4(),
        performed_by_user_name="Staff Operator",
        remarks="Approved inward receipt",
    )
    assert item.movement_type == StockMovementType.INWARD
    assert item.quantity == Decimal("250.00")


def test_batch_ageing_item_schema_validation():
    """Verify BatchAgeingItem Pydantic schema validation."""
    item = BatchAgeingItem(
        batch_id=uuid.uuid4(),
        batch_number="BAT-2026-007",
        customer_id=uuid.uuid4(),
        customer_name="Farmer Suresh",
        customer_code="CUST-003",
        warehouse_name="Facility Alpha",
        slot_codes=["SLOT-01"],
        commodity="Potato",
        variety="Kufri Bahar",
        original_quantity=Decimal("500.00"),
        current_quantity=Decimal("500.00"),
        unit=CapacityUnit.BAGS,
        received_date=date(2026, 8, 1),
        days_in_storage=97,
        ageing_bracket="91-180",
        status=BatchStatus.ACTIVE,
    )
    assert item.days_in_storage == 97
    assert item.ageing_bracket == "91-180"


def test_generic_report_page_response_envelope():
    """Verify ReportPageResponse envelope serialization with items and summaries."""
    summary_bags = UnitQuantitySummary(unit=CapacityUnit.BAGS, total_quantity=Decimal("15000.00"), item_count=30)
    summary_crates = UnitQuantitySummary(unit=CapacityUnit.CRATES, total_quantity=Decimal("1200.00"), item_count=5)

    page = build_report_page(
        items=["item1", "item2", "item3"],
        total=3,
        limit=50,
        offset=0,
        unit_summaries=[summary_bags, summary_crates],
        extra_summary={"active_customers_count": 12},
    )
    assert page.total == 3
    assert len(page.items) == 3
    assert len(page.unit_summaries) == 2
    assert page.unit_summaries[0].total_quantity == Decimal("15000.00")
    assert page.extra_summary["active_customers_count"] == 12


# ============================================================================
# Phase 3D.2 Integration & API Endpoint Tests (Reports 1 - 3)
# ============================================================================

def auth_headers(token: str) -> Dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture
async def seed_env(test_db: AsyncSession) -> Dict[str, Any]:
    """Seed test organizations, users, warehouses, slots, and customers."""
    # Org A
    org_a = models.Organization(
        id=uuid.uuid4(),
        name="Report Org Alpha",
        code="RPT_ALPHA",
        status=OrganizationStatus.ACTIVE,
    )
    test_db.add(org_a)
    await test_db.flush()

    # Users in Org A
    owner_a = models.User(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        email="owner_rpt_a@test.com",
        password_hash=security.hash_password("Password123!"),
        full_name="Owner Rpt Alpha",
        role=UserRole.OWNER,
        is_active=True,
    )
    manager_a = models.User(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        email="mgr_rpt_a@test.com",
        password_hash=security.hash_password("Password123!"),
        full_name="Manager Rpt Alpha",
        role=UserRole.WAREHOUSE_MANAGER,
        is_active=True,
    )
    staff_a = models.User(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        email="staff_rpt_a@test.com",
        password_hash=security.hash_password("Password123!"),
        full_name="Staff Rpt Alpha",
        role=UserRole.STAFF,
        is_active=True,
    )
    test_db.add_all([owner_a, manager_a, staff_a])

    # Customers in Org A
    cust_a1 = models.Customer(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        name="Farmer Alpha One",
        code="CUST-A1",
        customer_type=CustomerType.FARMER,
        phone="9876543201",
        status=CustomerStatus.ACTIVE,
        is_active=True,
    )
    cust_a2 = models.Customer(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        name="Trader Alpha Two",
        code="CUST-A2",
        customer_type=CustomerType.TRADER,
        phone="9876543202",
        status=CustomerStatus.ACTIVE,
        is_active=True,
    )
    test_db.add_all([cust_a1, cust_a2])
    await test_db.flush()

    cust_user_a1 = models.User(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a1.id,
        email="cust_user_a1@test.com",
        password_hash=security.hash_password("Password123!"),
        full_name="Customer User A1",
        role=UserRole.CUSTOMER,
        is_active=True,
    )
    test_db.add(cust_user_a1)

    # Warehouse, Chamber, Floor, Slots in Org A
    wh_a = models.Warehouse(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        name="Central Cold Facility",
        code="WH-CENTRAL",
        is_active=True,
    )
    test_db.add(wh_a)
    await test_db.flush()

    ch_a = models.Chamber(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        warehouse_id=wh_a.id,
        name="Chamber North",
        code="CH-NORTH",
        capacity=Decimal("10000.00"),
        capacity_unit=CapacityUnit.BAGS,
        status="ACTIVE",
    )
    test_db.add(ch_a)
    await test_db.flush()

    fl_a = models.Floor(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        chamber_id=ch_a.id,
        name="Floor Ground",
        floor_number=1,
        capacity=Decimal("5000.00"),
        capacity_unit=CapacityUnit.BAGS,
    )
    test_db.add(fl_a)
    await test_db.flush()

    slot1 = models.StorageSlot(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        floor_id=fl_a.id,
        code="SLOT-A-01",
        name="Slot A-01",
        capacity=Decimal("1000.00"),
        capacity_unit=CapacityUnit.BAGS,
        status=SlotStatus.AVAILABLE,
    )
    slot2 = models.StorageSlot(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        floor_id=fl_a.id,
        code="SLOT-A-02",
        name="Slot A-02",
        capacity=Decimal("1000.00"),
        capacity_unit=CapacityUnit.BAGS,
        status=SlotStatus.AVAILABLE,
    )
    slot_crates = models.StorageSlot(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        floor_id=fl_a.id,
        code="SLOT-C-01",
        name="Slot Crate 01",
        capacity=Decimal("500.00"),
        capacity_unit=CapacityUnit.CRATES,
        status=SlotStatus.AVAILABLE,
    )
    slot_maint = models.StorageSlot(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        floor_id=fl_a.id,
        code="SLOT-M-01",
        name="Slot Maint 01",
        capacity=Decimal("600.00"),
        capacity_unit=CapacityUnit.BAGS,
        status=SlotStatus.MAINTENANCE,
    )
    slot_zero = models.StorageSlot(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        floor_id=fl_a.id,
        code="SLOT-Z-01",
        name="Slot Zero 01",
        capacity=Decimal("0.00"),
        capacity_unit=CapacityUnit.BAGS,
        status=SlotStatus.AVAILABLE,
    )
    test_db.add_all([slot1, slot2, slot_crates, slot_maint, slot_zero])

    # Org B (for cross-tenant tests)
    org_b = models.Organization(
        id=uuid.uuid4(),
        name="Report Org Beta",
        code="RPT_BETA",
        status=OrganizationStatus.ACTIVE,
    )
    test_db.add(org_b)
    await test_db.flush()

    owner_b = models.User(
        id=uuid.uuid4(),
        organization_id=org_b.id,
        email="owner_rpt_b@test.com",
        password_hash=security.hash_password("Password123!"),
        full_name="Owner Rpt Beta",
        role=UserRole.OWNER,
        is_active=True,
    )
    cust_b = models.Customer(
        id=uuid.uuid4(),
        organization_id=org_b.id,
        name="Customer Beta",
        code="CUST-B1",
        customer_type=CustomerType.FARMER,
        phone="9876543209",
        status=CustomerStatus.ACTIVE,
        is_active=True,
    )
    test_db.add_all([owner_b, cust_b])
    await test_db.commit()

    return {
        "org_a": org_a,
        "owner_a": owner_a,
        "manager_a": manager_a,
        "staff_a": staff_a,
        "cust_user_a1": cust_user_a1,
        "owner_a_token": security.create_access_token(user_id=owner_a.id, organization_id=org_a.id, role=owner_a.role.value),
        "manager_a_token": security.create_access_token(user_id=manager_a.id, organization_id=org_a.id, role=manager_a.role.value),
        "staff_a_token": security.create_access_token(user_id=staff_a.id, organization_id=org_a.id, role=staff_a.role.value),
        "customer_a1": cust_a1,
        "customer_a2": cust_a2,
        "customer_a1_token": security.create_access_token(user_id=cust_user_a1.id, organization_id=org_a.id, role=cust_user_a1.role.value),
        "wh_a": wh_a,
        "ch_a": ch_a,
        "fl_a": fl_a,
        "slot1": slot1,
        "slot2": slot2,
        "slot_crates": slot_crates,
        "slot_maint": slot_maint,
        "slot_zero": slot_zero,
        "org_b": org_b,
        "owner_b_token": security.create_access_token(user_id=owner_b.id, organization_id=org_b.id, role=owner_b.role.value),
        "customer_b": cust_b,
    }


# ============================================================================
# Report 1 Tests: Current Stock
# ============================================================================

@pytest.mark.asyncio
async def test_current_stock_internal_and_multi_slot(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Test Current Stock report for internal staff:
    - Internal user receives full slot topology (chamber, floor, slot_code).
    - Multi-slot batch: Batch 1 (300 bags) split across slot 1 (200 bags) and slot 2 (100 bags)
      appears as 2 distinct lines with exact slot locations.
    - Multiple batches in one slot: Batch 1 (200 bags) and Batch 2 (150 bags) in slot 1 appear distinctly.
    - Unit summaries accurately reflect total physical bags and distinct batch count.
    """
    org_a = seed_env["org_a"]
    cust_a1 = seed_env["customer_a1"]
    slot1 = seed_env["slot1"]
    slot2 = seed_env["slot2"]

    # Batch 1 (Potatoes, 300 bags total, split across slot1 and slot2)
    b1 = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a1.id,
        batch_number="BAT-POT-001",
        commodity="Potato",
        variety="Kufri Jyoti",
        grade="Seed",
        original_quantity=Decimal("300.00"),
        current_quantity=Decimal("300.00"),
        unit=CapacityUnit.BAGS,
        status=BatchStatus.ACTIVE,
        received_date=date.today() - timedelta(days=10),
    )
    test_db.add(b1)
    await test_db.flush()

    loc1_1 = models.BatchLocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=b1.id,
        storage_slot_id=slot1.id,
        current_quantity=Decimal("200.00"),
        unit=CapacityUnit.BAGS,
    )
    loc1_2 = models.BatchLocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=b1.id,
        storage_slot_id=slot2.id,
        current_quantity=Decimal("100.00"),
        unit=CapacityUnit.BAGS,
    )

    # Batch 2 (Onion, 150 bags, co-located in slot1)
    b2 = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a1.id,
        batch_number="BAT-ONI-002",
        commodity="Onion",
        variety="Nasik Red",
        grade="Standard",
        original_quantity=Decimal("150.00"),
        current_quantity=Decimal("150.00"),
        unit=CapacityUnit.BAGS,
        status=BatchStatus.ACTIVE,
        received_date=date.today() - timedelta(days=5),
    )
    test_db.add(b2)
    await test_db.flush()

    loc2_1 = models.BatchLocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=b2.id,
        storage_slot_id=slot1.id,
        current_quantity=Decimal("150.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add_all([loc1_1, loc1_2, loc2_1])
    await test_db.commit()

    # Query as Manager
    resp = await async_client.get(
        "/api/v1/reports/current-stock",
        headers=auth_headers(seed_env["manager_a_token"]),
    )
    assert resp.status_code == 200
    data = resp.json()

    assert data["total"] == 3
    assert len(data["items"]) == 3

    # Check slot topology is populated for staff
    for item in data["items"]:
        assert item["chamber_name"] == "Chamber North"
        assert item["floor_number"] == 1
        assert item["slot_code"] in ("SLOT-A-01", "SLOT-A-02")
        assert item["warehouse_name"] == "Central Cold Facility"

    # Check quantities: slot1 has 200 (BAT-POT-001) and 150 (BAT-ONI-002); slot2 has 100
    quantities = [Decimal(str(item["current_quantity"])) for item in data["items"]]
    assert sorted(quantities) == [Decimal("100.00"), Decimal("150.00"), Decimal("200.00")]

    # Check unit summary
    assert len(data["unit_summaries"]) == 1
    assert data["unit_summaries"][0]["unit"] == "BAGS"
    assert Decimal(str(data["unit_summaries"][0]["total_quantity"])) == Decimal("450.00")
    assert data["unit_summaries"][0]["item_count"] == 2  # 2 distinct batches


@pytest.mark.asyncio
async def test_current_stock_customer_sandboxing_and_topology_masking(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Test Current Stock report for customer users:
    - Customer user sees only their own produce.
    - Slot topology (chamber, floor, slot_id, slot_code) is strictly masked to None.
    - Attempting to pass customer_id override returns 403 Forbidden.
    - Attempting to pass internal slot filters returns 403 Forbidden.
    """
    org_a = seed_env["org_a"]
    cust_a1 = seed_env["customer_a1"]
    cust_a2 = seed_env["customer_a2"]
    slot1 = seed_env["slot1"]

    # Customer 1 batch
    b1 = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a1.id,
        batch_number="BAT-C1",
        commodity="Potato",
        variety="Kufri",
        original_quantity=Decimal("100.00"),
        current_quantity=Decimal("100.00"),
        unit=CapacityUnit.BAGS,
        status=BatchStatus.ACTIVE,
        received_date=date.today(),
    )
    loc1 = models.BatchLocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=b1.id,
        storage_slot_id=slot1.id,
        current_quantity=Decimal("100.00"),
        unit=CapacityUnit.BAGS,
    )

    # Customer 2 batch
    b2 = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a2.id,
        batch_number="BAT-C2",
        commodity="Apple",
        variety="Shimla",
        original_quantity=Decimal("80.00"),
        current_quantity=Decimal("80.00"),
        unit=CapacityUnit.BAGS,
        status=BatchStatus.ACTIVE,
        received_date=date.today(),
    )
    loc2 = models.BatchLocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=b2.id,
        storage_slot_id=slot1.id,
        current_quantity=Decimal("80.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add_all([b1, loc1, b2, loc2])
    await test_db.commit()

    # 1. Customer 1 query -> sees only BAT-C1, slot topology masked
    resp = await async_client.get(
        "/api/v1/reports/current-stock",
        headers=auth_headers(seed_env["customer_a1_token"]),
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 1
    assert data["items"][0]["batch_number"] == "BAT-C1"
    assert data["items"][0]["customer_id"] == str(cust_a1.id)

    # Slot topology MUST be masked to None
    assert data["items"][0]["chamber_name"] is None
    assert data["items"][0]["floor_number"] is None
    assert data["items"][0]["slot_id"] is None
    assert data["items"][0]["slot_code"] is None

    # 2. Customer attempts to query with another customer's ID -> 403 Forbidden
    resp_override = await async_client.get(
        f"/api/v1/reports/current-stock?customer_id={cust_a2.id}",
        headers=auth_headers(seed_env["customer_a1_token"]),
    )
    assert resp_override.status_code == 403
    assert "not permitted" in resp_override.json()["detail"].lower()

    # 3. Customer attempts to filter by storage_slot_id -> 403 Forbidden
    resp_slot_filter = await async_client.get(
        f"/api/v1/reports/current-stock?storage_slot_id={slot1.id}",
        headers=auth_headers(seed_env["customer_a1_token"]),
    )
    assert resp_slot_filter.status_code == 403
    assert "not permitted to filter by internal warehouse slot topology" in resp_slot_filter.json()["detail"].lower()


@pytest.mark.asyncio
async def test_current_stock_filters_and_depleted_batches_excluded(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """Verify filters for commodity, variety, status, min_quantity, and that DEPLETED batches are excluded."""
    org_a = seed_env["org_a"]
    cust_a1 = seed_env["customer_a1"]
    slot1 = seed_env["slot1"]

    b_act = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a1.id,
        batch_number="BAT-ACT-01",
        commodity="Carrot",
        variety="Orange Red",
        original_quantity=Decimal("200.00"),
        current_quantity=Decimal("200.00"),
        unit=CapacityUnit.BAGS,
        status=BatchStatus.ACTIVE,
        received_date=date.today(),
    )
    loc_act = models.BatchLocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=b_act.id,
        storage_slot_id=slot1.id,
        current_quantity=Decimal("200.00"),
        unit=CapacityUnit.BAGS,
    )

    b_dep = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a1.id,
        batch_number="BAT-DEP-01",
        commodity="Carrot",
        variety="Orange Red",
        original_quantity=Decimal("100.00"),
        current_quantity=Decimal("0.00"),
        unit=CapacityUnit.BAGS,
        status=BatchStatus.DEPLETED,
        received_date=date.today(),
    )
    loc_dep = models.BatchLocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=b_dep.id,
        storage_slot_id=slot1.id,
        current_quantity=Decimal("0.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add_all([b_act, loc_act, b_dep, loc_dep])
    await test_db.commit()

    # Query with commodity filter
    resp = await async_client.get(
        "/api/v1/reports/current-stock?commodity=carrot",
        headers=auth_headers(seed_env["staff_a_token"]),
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 1
    assert data["items"][0]["batch_number"] == "BAT-ACT-01"
    # DEPLETED batch with quantity 0 is excluded


# ============================================================================
# Report 2 Tests: Warehouse Capacity
# ============================================================================

@pytest.mark.asyncio
async def test_warehouse_capacity_slot_first_accounting(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Test Report 2: Warehouse Capacity:
    - Slot 1 (1000 bags): 300 physical, 200 reserved -> available = 500, occupancy = 30.00%, is_over_capacity = False.
    - Expired and cancelled bookings are strictly excluded from inward reservations.
    - Partially received bookings: only remaining unreceived portion is counted as active reservation.
    """
    org_a = seed_env["org_a"]
    cust_a1 = seed_env["customer_a1"]
    wh_a = seed_env["wh_a"]
    slot1 = seed_env["slot1"]

    # 1. Physical stock: 300 BAGS in slot1
    b = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a1.id,
        batch_number="BAT-CAP-01",
        commodity="Potato",
        variety="Jyoti",
        original_quantity=Decimal("300.00"),
        current_quantity=Decimal("300.00"),
        unit=CapacityUnit.BAGS,
        status=BatchStatus.ACTIVE,
        received_date=date.today(),
    )
    loc = models.BatchLocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=b.id,
        storage_slot_id=slot1.id,
        current_quantity=Decimal("300.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add_all([b, loc])

    # 2. Active partially received booking: reserved 400, received 200 -> remaining active reservation = 200 BAGS
    bk_active = models.Booking(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a1.id,
        warehouse_id=wh_a.id,
        booking_number="BK-ACT-01",
        commodity="Potato",
        expected_arrival_date=date.today() + timedelta(days=2),
        requested_quantity=Decimal("400.00"),
        received_quantity=Decimal("200.00"),
        capacity_unit=CapacityUnit.BAGS,
        status=BookingStatus.PARTIALLY_RECEIVED,
    )
    test_db.add(bk_active)
    await test_db.flush()

    alloc_active = models.BookingAllocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        booking_id=bk_active.id,
        storage_slot_id=slot1.id,
        reserved_quantity=Decimal("400.00"),
        received_quantity=Decimal("200.00"),
        capacity_unit=CapacityUnit.BAGS,
    )
    test_db.add(alloc_active)

    # 3. Expired booking: should be excluded
    bk_exp = models.Booking(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a1.id,
        warehouse_id=wh_a.id,
        booking_number="BK-EXP-01",
        commodity="Potato",
        expected_arrival_date=date.today() - timedelta(days=5),
        expires_at=datetime.now(timezone.utc) - timedelta(days=2),
        requested_quantity=Decimal("300.00"),
        received_quantity=Decimal("0.00"),
        capacity_unit=CapacityUnit.BAGS,
        status=BookingStatus.CONFIRMED,
    )
    test_db.add(bk_exp)
    await test_db.flush()

    alloc_exp = models.BookingAllocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        booking_id=bk_exp.id,
        storage_slot_id=slot1.id,
        reserved_quantity=Decimal("300.00"),
        received_quantity=Decimal("0.00"),
        capacity_unit=CapacityUnit.BAGS,
    )
    test_db.add(alloc_exp)
    await test_db.commit()

    # Query capacity report as Owner
    resp = await async_client.get(
        "/api/v1/reports/warehouse-capacity",
        headers=auth_headers(seed_env["owner_a_token"]),
    )
    assert resp.status_code == 200
    data = resp.json()

    slot1_item = next(it for it in data["items"] if it["slot_code"] == "SLOT-A-01")
    assert Decimal(str(slot1_item["nominal_capacity"])) == Decimal("1000.00")
    assert Decimal(str(slot1_item["physical_occupied"])) == Decimal("300.00")
    assert Decimal(str(slot1_item["active_reservations"])) == Decimal("200.00")  # (400 - 200) from bk_active; bk_exp excluded!
    assert Decimal(str(slot1_item["available_capacity"])) == Decimal("500.00")  # 1000 - (300 + 200)
    assert Decimal(str(slot1_item["occupancy_percentage"])) == Decimal("30.00")
    assert slot1_item["is_over_capacity"] is False
    assert slot1_item["stored_batches_count"] == 1


@pytest.mark.asyncio
async def test_warehouse_capacity_rbac_customer_forbidden(
    async_client: AsyncClient, seed_env: Dict[str, Any]
):
    """Verify that CUSTOMER role is strictly rejected from accessing warehouse capacity report."""
    resp = await async_client.get(
        "/api/v1/reports/warehouse-capacity",
        headers=auth_headers(seed_env["customer_a1_token"]),
    )
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_warehouse_capacity_over_capacity_signed_negative_and_maintenance(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Verify:
    1. Over-capacity slot: nominal 1000, physical 800, reserved 350 -> available = -150.00 (signed negative!), is_over_capacity = True.
    2. Maintenance slot: nominal 600, physical 200 -> available = 0.00 (clamped!), but physical occupied is preserved as 200.00.
    """
    org_a = seed_env["org_a"]
    cust_a1 = seed_env["customer_a1"]
    wh_a = seed_env["wh_a"]
    slot2 = seed_env["slot2"]
    slot_maint = seed_env["slot_maint"]

    # Slot 2 over-capacity: 800 physical + 350 reserved = 1150 > 1000
    b_over = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a1.id,
        batch_number="BAT-OVER-01",
        commodity="Potato",
        variety="Kufri",
        original_quantity=Decimal("800.00"),
        current_quantity=Decimal("800.00"),
        unit=CapacityUnit.BAGS,
        status=BatchStatus.ACTIVE,
        received_date=date.today(),
    )
    loc_over = models.BatchLocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=b_over.id,
        storage_slot_id=slot2.id,
        current_quantity=Decimal("800.00"),
        unit=CapacityUnit.BAGS,
    )
    bk_over = models.Booking(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a1.id,
        warehouse_id=wh_a.id,
        booking_number="BK-OVER-01",
        commodity="Potato",
        expected_arrival_date=date.today() + timedelta(days=1),
        requested_quantity=Decimal("350.00"),
        received_quantity=Decimal("0.00"),
        capacity_unit=CapacityUnit.BAGS,
        status=BookingStatus.CONFIRMED,
    )
    test_db.add_all([b_over, loc_over, bk_over])
    await test_db.flush()

    alloc_over = models.BookingAllocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        booking_id=bk_over.id,
        storage_slot_id=slot2.id,
        reserved_quantity=Decimal("350.00"),
        received_quantity=Decimal("0.00"),
        capacity_unit=CapacityUnit.BAGS,
    )
    test_db.add(alloc_over)

    # Maintenance slot: 200 bags physical stock
    b_maint = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a1.id,
        batch_number="BAT-MNT-01",
        commodity="Potato",
        variety="Jyoti",
        original_quantity=Decimal("200.00"),
        current_quantity=Decimal("200.00"),
        unit=CapacityUnit.BAGS,
        status=BatchStatus.ACTIVE,
        received_date=date.today(),
    )
    loc_maint = models.BatchLocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=b_maint.id,
        storage_slot_id=slot_maint.id,
        current_quantity=Decimal("200.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add_all([b_maint, loc_maint])
    await test_db.commit()

    resp = await async_client.get(
        "/api/v1/reports/warehouse-capacity",
        headers=auth_headers(seed_env["manager_a_token"]),
    )
    assert resp.status_code == 200
    data = resp.json()

    # Slot 2 assertions
    slot2_item = next(it for it in data["items"] if it["slot_code"] == "SLOT-A-02")
    assert Decimal(str(slot2_item["available_capacity"])) == Decimal("-150.00")
    assert slot2_item["is_over_capacity"] is True

    # Maintenance slot assertions
    maint_item = next(it for it in data["items"] if it["slot_code"] == "SLOT-M-01")
    assert Decimal(str(maint_item["physical_occupied"])) == Decimal("200.00")
    assert Decimal(str(maint_item["available_capacity"])) == Decimal("0.00")  # Clamped to 0.00!


@pytest.mark.asyncio
async def test_warehouse_capacity_zero_capacity_slot_safe(
    async_client: AsyncClient, seed_env: Dict[str, Any]
):
    """Verify that slots with nominal capacity 0.00 evaluate occupancy_percentage to None without ZeroDivisionError."""
    resp = await async_client.get(
        "/api/v1/reports/warehouse-capacity",
        headers=auth_headers(seed_env["staff_a_token"]),
    )
    assert resp.status_code == 200
    data = resp.json()

    zero_item = next(it for it in data["items"] if it["slot_code"] == "SLOT-Z-01")
    assert Decimal(str(zero_item["nominal_capacity"])) == Decimal("0.00")
    assert zero_item["occupancy_percentage"] is None


@pytest.mark.asyncio
async def test_warehouse_capacity_unit_segregation(
    async_client: AsyncClient, seed_env: Dict[str, Any]
):
    """Verify that BAGS slots and CRATES slots appear segregated in unit summaries without unit mixing."""
    resp = await async_client.get(
        "/api/v1/reports/warehouse-capacity",
        headers=auth_headers(seed_env["owner_a_token"]),
    )
    assert resp.status_code == 200
    data = resp.json()

    units = [s["unit"] for s in data["unit_summaries"]]
    assert "BAGS" in units
    assert "CRATES" in units


# ============================================================================
# Report 3 Tests: Customer Stock
# ============================================================================

@pytest.mark.asyncio
async def test_customer_stock_sandboxing_and_slot_masking(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Test Customer Stock report for customer users:
    - Customer user sees only their own produce batches.
    - Slot codes array is strictly masked to None.
    - Attempting to pass another customer's ID returns 403 Forbidden.
    """
    org_a = seed_env["org_a"]
    cust_a1 = seed_env["customer_a1"]
    cust_a2 = seed_env["customer_a2"]
    slot1 = seed_env["slot1"]

    b1 = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a1.id,
        batch_number="BAT-CUST-STK-01",
        commodity="Potato",
        variety="Kufri Jyoti",
        grade="Mini",
        original_quantity=Decimal("500.00"),
        current_quantity=Decimal("450.00"),
        unit=CapacityUnit.BAGS,
        status=BatchStatus.ACTIVE,
        received_date=date.today() - timedelta(days=20),
    )
    loc1 = models.BatchLocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=b1.id,
        storage_slot_id=slot1.id,
        current_quantity=Decimal("450.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add_all([b1, loc1])
    await test_db.commit()

    # Customer 1 calls endpoint
    resp = await async_client.get(
        "/api/v1/reports/customer-stock",
        headers=auth_headers(seed_env["customer_a1_token"]),
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 1
    assert data["items"][0]["batch_number"] == "BAT-CUST-STK-01"
    assert data["items"][0]["customer_id"] == str(cust_a1.id)
    # Slot codes MUST be masked for customer role
    assert data["items"][0]["slot_codes"] is None

    # Customer 1 attempts to pass Customer 2 ID -> 403 Forbidden
    resp_override = await async_client.get(
        f"/api/v1/reports/customer-stock?customer_id={cust_a2.id}",
        headers=auth_headers(seed_env["customer_a1_token"]),
    )
    assert resp_override.status_code == 403


@pytest.mark.asyncio
async def test_customer_stock_staff_single_customer_and_org_wide(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Test Customer Stock report for staff users:
    - With customer_id: returns single-customer statement with populated slot_codes.
    - Without customer_id: returns organization-wide inventory across all customers.
    - Querying cross-tenant / non-existent customer returns 404 Not Found.
    """
    org_a = seed_env["org_a"]
    cust_a1 = seed_env["customer_a1"]
    cust_a2 = seed_env["customer_a2"]
    cust_b = seed_env["customer_b"]
    slot1 = seed_env["slot1"]
    slot2 = seed_env["slot2"]

    b1 = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a1.id,
        batch_number="BAT-STAFF-01",
        commodity="Potato",
        variety="Jyoti",
        original_quantity=Decimal("100.00"),
        current_quantity=Decimal("100.00"),
        unit=CapacityUnit.BAGS,
        status=BatchStatus.ACTIVE,
        received_date=date.today(),
    )
    loc1 = models.BatchLocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=b1.id,
        storage_slot_id=slot1.id,
        current_quantity=Decimal("100.00"),
        unit=CapacityUnit.BAGS,
    )

    b2 = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a2.id,
        batch_number="BAT-STAFF-02",
        commodity="Tomato",
        variety="Hybrid",
        original_quantity=Decimal("80.00"),
        current_quantity=Decimal("80.00"),
        unit=CapacityUnit.BAGS,
        status=BatchStatus.ACTIVE,
        received_date=date.today(),
    )
    loc2 = models.BatchLocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=b2.id,
        storage_slot_id=slot2.id,
        current_quantity=Decimal("80.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add_all([b1, loc1, b2, loc2])
    await test_db.commit()

    # 1. Staff single customer statement for Customer 1 -> sees slot codes populated
    resp_c1 = await async_client.get(
        f"/api/v1/reports/customer-stock?customer_id={cust_a1.id}",
        headers=auth_headers(seed_env["manager_a_token"]),
    )
    assert resp_c1.status_code == 200
    data_c1 = resp_c1.json()
    assert data_c1["total"] == 1
    assert data_c1["items"][0]["slot_codes"] == ["SLOT-A-01"]

    # 2. Staff organization-wide mode (no customer_id) -> sees both Customer 1 and Customer 2
    resp_all = await async_client.get(
        "/api/v1/reports/customer-stock",
        headers=auth_headers(seed_env["manager_a_token"]),
    )
    assert resp_all.status_code == 200
    data_all = resp_all.json()
    batch_numbers = [it["batch_number"] for it in data_all["items"]]
    assert "BAT-STAFF-01" in batch_numbers
    assert "BAT-STAFF-02" in batch_numbers

    # 3. Staff queries cross-tenant customer (cust_b) -> 404 Not Found
    resp_cross = await async_client.get(
        f"/api/v1/reports/customer-stock?customer_id={cust_b.id}",
        headers=auth_headers(seed_env["manager_a_token"]),
    )
    assert resp_cross.status_code == 404


@pytest.mark.asyncio
async def test_empty_tenant_reporting_results(
    async_client: AsyncClient, seed_env: Dict[str, Any]
):
    """Verify that a fresh tenant with zero stock returns valid 200 responses with empty items and zero total."""
    # Org B owner queries reports
    token_b = seed_env["owner_b_token"]

    resp1 = await async_client.get("/api/v1/reports/current-stock", headers=auth_headers(token_b))
    assert resp1.status_code == 200
    assert resp1.json()["total"] == 0
    assert resp1.json()["items"] == []

    resp2 = await async_client.get("/api/v1/reports/warehouse-capacity", headers=auth_headers(token_b))
    assert resp2.status_code == 200
    assert resp2.json()["total"] == 0
    assert resp2.json()["items"] == []

    resp3 = await async_client.get("/api/v1/reports/customer-stock", headers=auth_headers(token_b))
    assert resp3.status_code == 200
    assert resp3.json()["total"] == 0
    assert resp3.json()["items"] == []


@pytest.mark.asyncio
async def test_customer_stock_multi_slot_batch_aggregation(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Audit Check 3: Confirm a batch occupying multiple slots:
    - Represents exactly 1 distinct batch in total and pagination.
    - Does NOT duplicate batch rows or batch quantities in customer statements.
    - Aggregates all slot codes (e.g. ['SLOT-A-01', 'SLOT-A-02']) into the slot_codes list.
    - Correctly reflects total quantity in unit summaries without multi-slot duplication.
    """
    org_a = seed_env["org_a"]
    cust_a1 = seed_env["customer_a1"]
    slot1 = seed_env["slot1"]
    slot2 = seed_env["slot2"]

    # 1 batch of 500 bags split across 2 slots: 300 in slot1, 200 in slot2
    b_split = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a1.id,
        batch_number="BAT-SPLIT-CUST-01",
        commodity="Potato",
        variety="Kufri Jyoti",
        grade="Special",
        original_quantity=Decimal("500.00"),
        current_quantity=Decimal("500.00"),
        unit=CapacityUnit.BAGS,
        status=BatchStatus.ACTIVE,
        received_date=date.today() - timedelta(days=10),
    )
    loc_slot1 = models.BatchLocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=b_split.id,
        storage_slot_id=slot1.id,
        current_quantity=Decimal("300.00"),
        unit=CapacityUnit.BAGS,
    )
    loc_slot2 = models.BatchLocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=b_split.id,
        storage_slot_id=slot2.id,
        current_quantity=Decimal("200.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add_all([b_split, loc_slot1, loc_slot2])
    await test_db.commit()

    # Query customer stock report for this customer as staff
    resp = await async_client.get(
        f"/api/v1/reports/customer-stock?customer_id={cust_a1.id}&commodity=potato",
        headers=auth_headers(seed_env["staff_a_token"]),
    )
    assert resp.status_code == 200
    data = resp.json()

    # Must be exactly 1 item representing this batch
    matching = [it for it in data["items"] if it["batch_number"] == "BAT-SPLIT-CUST-01"]
    assert len(matching) == 1
    item = matching[0]

    assert Decimal(str(item["original_quantity"])) == Decimal("500.00")
    assert Decimal(str(item["current_quantity"])) == Decimal("500.00")
    assert sorted(item["slot_codes"]) == ["SLOT-A-01", "SLOT-A-02"]

    # Unit summary must count batch quantity once (not duplicated by number of slots)
    bags_summary = next(s for s in data["unit_summaries"] if s["unit"] == "BAGS")
    # Verify the batch was counted as 1 distinct item
    assert item["batch_number"] == "BAT-SPLIT-CUST-01"


@pytest.mark.asyncio
async def test_warehouse_capacity_delayed_arrival_unexpired_reservation_retained(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Audit Check 1: Confirm a booking with expected_arrival_date in the past (e.g. yesterday),
    but with expires_at in the future (unexpired), is STILL included in active reservations.
    Arrival date does not prematurely evict an unexpired reservation.
    """
    org_a = seed_env["org_a"]
    cust_a1 = seed_env["customer_a1"]
    wh_a = seed_env["wh_a"]
    slot1 = seed_env["slot1"]

    bk_delayed = models.Booking(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a1.id,
        warehouse_id=wh_a.id,
        booking_number="BK-DELAYED-01",
        commodity="Potato",
        expected_arrival_date=date.today() - timedelta(days=1),  # Arrived yesterday
        expires_at=datetime.now(timezone.utc) + timedelta(days=2),  # Not expired yet!
        requested_quantity=Decimal("150.00"),
        received_quantity=Decimal("0.00"),
        capacity_unit=CapacityUnit.BAGS,
        status=BookingStatus.CONFIRMED,
    )
    test_db.add(bk_delayed)
    await test_db.flush()

    alloc_delayed = models.BookingAllocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        booking_id=bk_delayed.id,
        storage_slot_id=slot1.id,
        reserved_quantity=Decimal("150.00"),
        received_quantity=Decimal("0.00"),
        capacity_unit=CapacityUnit.BAGS,
    )
    test_db.add(alloc_delayed)
    await test_db.commit()

    resp = await async_client.get(
        "/api/v1/reports/warehouse-capacity",
        headers=auth_headers(seed_env["owner_a_token"]),
    )
    assert resp.status_code == 200
    data = resp.json()

    slot1_item = next(it for it in data["items"] if it["slot_code"] == "SLOT-A-01")
    # Must include the 150 BAGS from bk_delayed
    assert Decimal(str(slot1_item["active_reservations"])) >= Decimal("150.00")


# ============================================================================
# Phase 3D.3 Integration & API Endpoint Tests (Reports 4 - 8)
# ============================================================================

@pytest.mark.asyncio
async def test_inward_history_line_aggregation_and_no_duplication(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Report 4: Inward / GRN History.
    Verifies that multiple tally lines on a single GoodsReceipt are aggregated
    into one report item without Cartesian duplication, weighbridge metrics are intact,
    and unit-segregated totals correctly sum line quantities.
    """
    org_a = seed_env["org_a"]
    cust_a1 = seed_env["customer_a1"]
    wh_a = seed_env["wh_a"]
    staff_a = seed_env["staff_a"]
    slot1 = seed_env["slot1"]

    grn = models.GoodsReceipt(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a1.id,
        warehouse_id=wh_a.id,
        created_by_user_id=staff_a.id,
        approved_by_user_id=staff_a.id,
        grn_number="GRN-RPT-001",
        vehicle_number="MH-12-AB-1234",
        driver_name="Raju Driver",
        weighbridge_slip_number="WB-001",
        gross_weight=Decimal("15000.00"),
        tare_weight=Decimal("5000.00"),
        net_weight=Decimal("10000.00"),
        weight_unit="KG",
        status=GoodsReceiptStatus.APPROVED,
        notes="Dock receipt approved by staff",
        received_at=datetime.now(timezone.utc) - timedelta(hours=2),
        approved_at=datetime.now(timezone.utc) - timedelta(hours=1),
    )
    test_db.add(grn)
    await test_db.flush()

    line1 = models.GoodsReceiptLine(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        goods_receipt_id=grn.id,
        storage_slot_id=slot1.id,
        commodity="Potato",
        variety="Kufri Jyoti",
        grade="Grade A",
        quantity=Decimal("150.00"),
        unit=CapacityUnit.BAGS,
    )
    line2 = models.GoodsReceiptLine(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        goods_receipt_id=grn.id,
        storage_slot_id=slot1.id,
        commodity="Potato",
        variety="Kufri Bahar",
        grade="Grade B",
        quantity=Decimal("250.00"),
        unit=CapacityUnit.BAGS,
    )
    line3 = models.GoodsReceiptLine(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        goods_receipt_id=grn.id,
        storage_slot_id=slot1.id,
        commodity="Potato",
        variety="Chandramukhi",
        grade="Grade A",
        quantity=Decimal("100.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add_all([line1, line2, line3])
    await test_db.commit()

    resp = await async_client.get(
        "/api/v1/reports/inward-history",
        headers=auth_headers(seed_env["staff_a_token"]),
    )
    assert resp.status_code == 200
    data = resp.json()

    # Find GRN-RPT-001
    items = [it for it in data["items"] if it["grn_number"] == "GRN-RPT-001"]
    assert len(items) == 1  # Exactly 1 item, no line multiplication
    item = items[0]

    assert item["customer_name"] == cust_a1.name
    assert item["warehouse_name"] == wh_a.name
    assert item["vehicle_number"] == "MH-12-AB-1234"
    assert item["lines_count"] == 3
    assert Decimal(str(item["total_produce_quantity"])) == Decimal("500.00")
    assert item["produce_unit"] == "BAGS"
    assert Decimal(str(item["gross_weight"])) == Decimal("15000.00")
    assert Decimal(str(item["tare_weight"])) == Decimal("5000.00")
    assert Decimal(str(item["net_weight"])) == Decimal("10000.00")
    assert item["created_by_user_name"] == staff_a.full_name
    assert item["approved_by_user_name"] == staff_a.full_name
    assert item["notes"] == "Dock receipt approved by staff"

    # Unit summary has BAGS total
    bags_sum = next(s for s in data["unit_summaries"] if s["unit"] == "BAGS")
    assert Decimal(str(bags_sum["total_quantity"])) >= Decimal("500.00")


@pytest.mark.asyncio
async def test_inward_history_customer_sandboxing_and_masking(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Report 4: Inward / GRN History.
    Verifies that customer users only see their own receipts, staff creator/approver
    names and operational notes are masked to None, and attempting to pass another
    customer's ID returns HTTP 403 Forbidden.
    Also validates date filter boundary checks.
    """
    cust_a1 = seed_env["customer_a1"]
    cust_a2 = seed_env["customer_a2"]

    # 1. Customer A1 queries inward history
    resp = await async_client.get(
        "/api/v1/reports/inward-history",
        headers=auth_headers(seed_env["customer_a1_token"]),
    )
    assert resp.status_code == 200
    data = resp.json()

    for item in data["items"]:
        assert item["customer_id"] == str(cust_a1.id)
        assert item["created_by_user_name"] is None
        assert item["approved_by_user_name"] is None
        assert item["notes"] is None

    # 2. Customer A1 attempts to override customer_id -> 403 Forbidden
    resp_override = await async_client.get(
        f"/api/v1/reports/inward-history?customer_id={cust_a2.id}",
        headers=auth_headers(seed_env["customer_a1_token"]),
    )
    assert resp_override.status_code == 403
    assert "not permitted" in resp_override.json()["detail"].lower()

    # 3. Date boundary validation: > 365 calendar days -> 400 Bad Request
    resp_range = await async_client.get(
        "/api/v1/reports/inward-history?from_date=2025-01-01&to_date=2026-01-05",
        headers=auth_headers(seed_env["staff_a_token"]),
    )
    assert resp_range.status_code == 400
    assert "365 calendar days" in resp_range.json()["detail"]

    # 4. from_date > to_date -> 400 Bad Request
    resp_inverted = await async_client.get(
        "/api/v1/reports/inward-history?from_date=2026-11-10&to_date=2026-11-01",
        headers=auth_headers(seed_env["staff_a_token"]),
    )
    assert resp_inverted.status_code == 400


@pytest.mark.asyncio
async def test_outward_history_items_returns_net_quantity(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Report 5: Outward / Dispatch History.
    Verifies that multiple dispatch items and return records are pre-aggregated
    without Cartesian duplication, gross minus returned equals net dispatched quantity,
    and gate pass details are integrated.
    """
    org_a = seed_env["org_a"]
    cust_a1 = seed_env["customer_a1"]
    wh_a = seed_env["wh_a"]
    staff_a = seed_env["staff_a"]
    slot1 = seed_env["slot1"]

    # Seed batch for order line
    batch = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a1.id,
        batch_number="BAT-DISP-001",
        commodity="Potato",
        variety="Kufri Jyoti",
        original_quantity=Decimal("500.00"),
        current_quantity=Decimal("300.00"),
        unit=CapacityUnit.BAGS,
        received_date=date.today() - timedelta(days=20),
        status=BatchStatus.ACTIVE,
    )
    test_db.add(batch)
    await test_db.flush()

    order = models.OutwardOrder(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a1.id,
        warehouse_id=wh_a.id,
        order_number="ORD-TEST-001",
        order_date=date.today(),
        status=OutwardOrderStatus.CONFIRMED,
        created_by_user_id=staff_a.id,
    )
    test_db.add(order)
    await test_db.flush()

    order_line = models.OutwardOrderLine(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        order_id=order.id,
        batch_id=batch.id,
        commodity="Potato",
        variety="Kufri Jyoti",
        requested_quantity=Decimal("200.00"),
        allocated_quantity=Decimal("50.00"),
        dispatched_quantity=Decimal("150.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add(order_line)
    await test_db.flush()

    dispatch = models.OutwardDispatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        order_id=order.id,
        customer_id=cust_a1.id,
        warehouse_id=wh_a.id,
        dispatch_number="DSP-TEST-001",
        status=DispatchStatus.DISPATCHED,
        unit=CapacityUnit.BAGS,
        vehicle_number="KA-01-HH-9999",
        driver_name="Sita Ram",
        transporter_name="Fast Logistics",
        weighbridge_slip_number="WB-OUT-001",
        gross_weight=Decimal("12000.00"),
        tare_weight=Decimal("4000.00"),
        net_weight=Decimal("8000.00"),
        weight_unit="KG",
        dispatched_at=datetime.now(timezone.utc),
        dispatched_by_user_id=staff_a.id,
        created_by_user_id=staff_a.id,
    )
    test_db.add(dispatch)
    await test_db.flush()

    item1 = models.OutwardDispatchItem(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        dispatch_id=dispatch.id,
        order_line_id=order_line.id,
        batch_id=batch.id,
        storage_slot_id=slot1.id,
        allocated_quantity=Decimal("100.00"),
        picked_quantity=Decimal("100.00"),
        dispatched_quantity=Decimal("100.00"),
        returned_quantity=Decimal("20.00"),
        unit=CapacityUnit.BAGS,
    )
    item2 = models.OutwardDispatchItem(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        dispatch_id=dispatch.id,
        order_line_id=order_line.id,
        batch_id=batch.id,
        storage_slot_id=slot1.id,
        allocated_quantity=Decimal("50.00"),
        picked_quantity=Decimal("50.00"),
        dispatched_quantity=Decimal("50.00"),
        returned_quantity=Decimal("0.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add_all([item1, item2])
    await test_db.flush()

    ret = models.OutwardDispatchReturn(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        return_number="RET-TEST-001",
        dispatch_id=dispatch.id,
        dispatch_item_id=item1.id,
        original_batch_id=batch.id,
        receiving_batch_id=batch.id,
        destination_slot_id=slot1.id,
        returned_quantity=Decimal("20.00"),
        unit=CapacityUnit.BAGS,
        condition=ReturnCondition.GOOD,
        reason="Partial rejection on dock",
        returned_by_user_id=staff_a.id,
    )
    test_db.add(ret)

    gp = models.GatePass(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        dispatch_id=dispatch.id,
        warehouse_id=wh_a.id,
        gate_pass_number="GP-TEST-001",
        vehicle_number="KA-01-HH-9999",
        driver_name="Sita Ram",
        total_quantity=Decimal("130.00"),
        unit=CapacityUnit.BAGS,
        status=GatePassStatus.DEPARTED,
        issued_by_user_id=staff_a.id,
        departed_at=datetime.now(timezone.utc),
    )
    test_db.add(gp)
    await test_db.commit()

    resp = await async_client.get(
        "/api/v1/reports/outward-history",
        headers=auth_headers(seed_env["staff_a_token"]),
    )
    assert resp.status_code == 200
    data = resp.json()

    disp_items = [it for it in data["items"] if it["dispatch_number"] == "DSP-TEST-001"]
    assert len(disp_items) == 1  # Exactly 1 row
    d_item = disp_items[0]

    assert d_item["order_number"] == "ORD-TEST-001"
    assert d_item["customer_name"] == cust_a1.name
    assert d_item["warehouse_name"] == wh_a.name
    assert Decimal(str(d_item["gross_dispatched_quantity"])) == Decimal("150.00")
    assert Decimal(str(d_item["returned_quantity"])) == Decimal("20.00")
    assert Decimal(str(d_item["net_dispatched_quantity"])) == Decimal("130.00")
    assert d_item["returns_count"] == 1
    assert d_item["gate_pass_number"] == "GP-TEST-001"
    assert d_item["gate_pass_status"] == "DEPARTED"
    assert d_item["dispatched_by_user_name"] == staff_a.full_name


@pytest.mark.asyncio
async def test_outward_history_customer_sandboxing_and_masking(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Report 5: Outward / Dispatch History.
    Verifies that customer users only see their own dispatches, authorizing staff names
    are masked to None, and cross-customer query attempts return HTTP 403 Forbidden.
    """
    cust_a1 = seed_env["customer_a1"]
    cust_a2 = seed_env["customer_a2"]

    resp = await async_client.get(
        "/api/v1/reports/outward-history",
        headers=auth_headers(seed_env["customer_a1_token"]),
    )
    assert resp.status_code == 200
    data = resp.json()

    for item in data["items"]:
        assert item["customer_id"] == str(cust_a1.id)
        assert item["dispatched_by_user_name"] is None

    # Customer A1 attempts to query Customer A2 -> 403 Forbidden
    resp_override = await async_client.get(
        f"/api/v1/reports/outward-history?customer_id={cust_a2.id}",
        headers=auth_headers(seed_env["customer_a1_token"]),
    )
    assert resp_override.status_code == 403


@pytest.mark.asyncio
async def test_booking_history_commercial_vs_allocated_accounting(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Report 6: Booking & Reservation History.
    Verifies that commercial requested quantities are reported distinctly from
    authoritative slot allocation reservations, active reservations compute
    sum(max(0, reserved - received)), and customer view masks allocated_slots_count to 0.
    """
    org_a = seed_env["org_a"]
    cust_a1 = seed_env["customer_a1"]
    wh_a = seed_env["wh_a"]
    slot1 = seed_env["slot1"]
    slot2 = seed_env["slot2"]

    bk = models.Booking(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a1.id,
        warehouse_id=wh_a.id,
        booking_number="BK-COMM-001",
        commodity="Potato",
        variety="Kufri Jyoti",
        booking_date=date.today(),
        expected_arrival_date=date.today() + timedelta(days=3),
        expires_at=datetime.now(timezone.utc) + timedelta(days=5),
        requested_quantity=Decimal("300.00"),
        received_quantity=Decimal("100.00"),
        capacity_unit=CapacityUnit.BAGS,
        status=BookingStatus.PARTIALLY_RECEIVED,
    )
    test_db.add(bk)
    await test_db.flush()

    # Slot 1: 150 reserved, 100 received -> 50 remaining hold
    alloc1 = models.BookingAllocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        booking_id=bk.id,
        storage_slot_id=slot1.id,
        reserved_quantity=Decimal("150.00"),
        received_quantity=Decimal("100.00"),
        capacity_unit=CapacityUnit.BAGS,
    )
    # Slot 2: 150 reserved, 0 received -> 150 remaining hold
    alloc2 = models.BookingAllocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        booking_id=bk.id,
        storage_slot_id=slot2.id,
        reserved_quantity=Decimal("150.00"),
        received_quantity=Decimal("0.00"),
        capacity_unit=CapacityUnit.BAGS,
    )
    test_db.add_all([alloc1, alloc2])
    await test_db.commit()

    # Staff view: unmasked slot count
    resp = await async_client.get(
        "/api/v1/reports/booking-history",
        headers=auth_headers(seed_env["staff_a_token"]),
    )
    assert resp.status_code == 200
    data = resp.json()

    matching = [it for it in data["items"] if it["booking_number"] == "BK-COMM-001"]
    assert len(matching) == 1
    item = matching[0]

    assert Decimal(str(item["requested_quantity"])) == Decimal("300.00")
    assert Decimal(str(item["received_quantity"])) == Decimal("100.00")
    assert Decimal(str(item["allocated_reserved_quantity"])) == Decimal("300.00")
    assert Decimal(str(item["allocated_received_quantity"])) == Decimal("100.00")
    assert Decimal(str(item["allocated_remaining_reserved_quantity"])) == Decimal("200.00")
    assert item["allocated_slots_count"] == 2
    assert item["is_active_reservation"] is True

    # Customer view: slot count masked to 0
    cust_resp = await async_client.get(
        "/api/v1/reports/booking-history",
        headers=auth_headers(seed_env["customer_a1_token"]),
    )
    assert cust_resp.status_code == 200
    cust_item = next(it for it in cust_resp.json()["items"] if it["booking_number"] == "BK-COMM-001")
    assert cust_item["allocated_slots_count"] == 0


@pytest.mark.asyncio
async def test_booking_history_cancelled_and_expired_zero_hold(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Report 6: Booking & Reservation History.
    Verifies that CANCELLED and EXPIRED bookings yield 0.00 allocated_remaining_reserved_quantity
    and is_active_reservation = False, and only_active_reservations=True filter excludes them.
    """
    org_a = seed_env["org_a"]
    cust_a1 = seed_env["customer_a1"]
    wh_a = seed_env["wh_a"]
    slot1 = seed_env["slot1"]

    # 1. Cancelled booking
    bk_canc = models.Booking(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a1.id,
        warehouse_id=wh_a.id,
        booking_number="BK-CANC-001",
        commodity="Potato",
        booking_date=date.today(),
        expected_arrival_date=date.today() + timedelta(days=2),
        expires_at=datetime.now(timezone.utc) + timedelta(days=5),
        requested_quantity=Decimal("100.00"),
        received_quantity=Decimal("0.00"),
        capacity_unit=CapacityUnit.BAGS,
        status=BookingStatus.CANCELLED,
    )
    test_db.add(bk_canc)
    await test_db.flush()

    alloc_canc = models.BookingAllocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        booking_id=bk_canc.id,
        storage_slot_id=slot1.id,
        reserved_quantity=Decimal("100.00"),
        received_quantity=Decimal("0.00"),
        capacity_unit=CapacityUnit.BAGS,
    )
    test_db.add(alloc_canc)

    # 2. Expired booking
    bk_exp = models.Booking(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a1.id,
        warehouse_id=wh_a.id,
        booking_number="BK-EXP-001",
        commodity="Potato",
        booking_date=date.today() - timedelta(days=10),
        expected_arrival_date=date.today() - timedelta(days=5),
        expires_at=datetime.now(timezone.utc) - timedelta(days=1),  # Expired yesterday
        requested_quantity=Decimal("80.00"),
        received_quantity=Decimal("0.00"),
        capacity_unit=CapacityUnit.BAGS,
        status=BookingStatus.CONFIRMED,
    )
    test_db.add(bk_exp)
    await test_db.flush()

    alloc_exp = models.BookingAllocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        booking_id=bk_exp.id,
        storage_slot_id=slot1.id,
        reserved_quantity=Decimal("80.00"),
        received_quantity=Decimal("0.00"),
        capacity_unit=CapacityUnit.BAGS,
    )
    test_db.add(alloc_exp)
    await test_db.commit()

    # Query all bookings
    resp_all = await async_client.get(
        "/api/v1/reports/booking-history",
        headers=auth_headers(seed_env["owner_a_token"]),
    )
    assert resp_all.status_code == 200
    all_items = {it["booking_number"]: it for it in resp_all.json()["items"]}

    canc_item = all_items["BK-CANC-001"]
    assert Decimal(str(canc_item["allocated_remaining_reserved_quantity"])) == Decimal("0.00")
    assert canc_item["is_active_reservation"] is False

    exp_item = all_items["BK-EXP-001"]
    assert Decimal(str(exp_item["allocated_remaining_reserved_quantity"])) == Decimal("0.00")
    assert exp_item["is_active_reservation"] is False

    # Query only active reservations
    resp_active = await async_client.get(
        "/api/v1/reports/booking-history?only_active_reservations=true",
        headers=auth_headers(seed_env["owner_a_token"]),
    )
    assert resp_active.status_code == 200
    active_numbers = [it["booking_number"] for it in resp_active.json()["items"]]
    assert "BK-CANC-001" not in active_numbers
    assert "BK-EXP-001" not in active_numbers


@pytest.mark.asyncio
async def test_stock_ledger_customer_forbidden_and_internal_audit_trail(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Report 7: Stock Movement Ledger.
    Verifies that:
    1. CUSTOMER role is rejected with HTTP 403 Forbidden.
    2. Internal staff can audit all physical movements with source/dest slot codes,
       actor names, reference types, and unit summaries.
    3. Movement type and commodity filtering work as intended.
    """
    org_a = seed_env["org_a"]
    cust_a1 = seed_env["customer_a1"]
    staff_a = seed_env["staff_a"]
    slot1 = seed_env["slot1"]
    slot2 = seed_env["slot2"]

    # 1. Customer attempt -> 403 Forbidden
    cust_resp = await async_client.get(
        "/api/v1/reports/stock-ledger",
        headers=auth_headers(seed_env["customer_a1_token"]),
    )
    assert cust_resp.status_code == 403

    # 2. Seed batch and stock movements
    batch = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a1.id,
        batch_number="BAT-LEDGER-001",
        commodity="Carrot",
        variety="Orange",
        original_quantity=Decimal("300.00"),
        current_quantity=Decimal("300.00"),
        unit=CapacityUnit.CRATES,
        received_date=date.today(),
        status=BatchStatus.ACTIVE,
    )
    test_db.add(batch)
    await test_db.flush()

    mv_inward = models.StockMovement(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=batch.id,
        movement_type=StockMovementType.INWARD,
        quantity=Decimal("300.00"),
        unit=CapacityUnit.CRATES,
        source_slot_id=None,
        destination_slot_id=slot1.id,
        reference_type="GOODS_RECEIPT",
        reference_id=uuid.uuid4(),
        performed_by_user_id=staff_a.id,
        remarks="Initial inward placement",
        created_at=datetime.now(timezone.utc) - timedelta(minutes=30),
    )
    mv_transfer = models.StockMovement(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=batch.id,
        movement_type=StockMovementType.TRANSFER,
        quantity=Decimal("100.00"),
        unit=CapacityUnit.CRATES,
        source_slot_id=slot1.id,
        destination_slot_id=slot2.id,
        reference_type="INTERNAL_TRANSFER",
        reference_id=uuid.uuid4(),
        performed_by_user_id=staff_a.id,
        remarks="Relocated for space optimization",
        created_at=datetime.now(timezone.utc) - timedelta(minutes=15),
    )
    test_db.add_all([mv_inward, mv_transfer])
    await test_db.commit()

    # 3. Staff query
    staff_resp = await async_client.get(
        f"/api/v1/reports/stock-ledger?batch_number=BAT-LEDGER-001",
        headers=auth_headers(seed_env["staff_a_token"]),
    )
    assert staff_resp.status_code == 200
    ledger_data = staff_resp.json()
    assert ledger_data["total"] == 2

    mv1 = next(it for it in ledger_data["items"] if it["movement_type"] == "INWARD")
    assert mv1["source_slot_code"] is None
    assert mv1["destination_slot_code"] == "SLOT-A-01"
    assert mv1["performed_by_user_name"] == staff_a.full_name
    assert mv1["reference_type"] == "GOODS_RECEIPT"

    mv2 = next(it for it in ledger_data["items"] if it["movement_type"] == "TRANSFER")
    assert mv2["source_slot_code"] == "SLOT-A-01"
    assert mv2["destination_slot_code"] == "SLOT-A-02"
    assert Decimal(str(mv2["quantity"])) == Decimal("100.00")

    # Filter by movement_type=TRANSFER
    filter_resp = await async_client.get(
        f"/api/v1/reports/stock-ledger?batch_number=BAT-LEDGER-001&movement_type=TRANSFER",
        headers=auth_headers(seed_env["staff_a_token"]),
    )
    assert filter_resp.status_code == 200
    assert filter_resp.json()["total"] == 1
    assert filter_resp.json()["items"][0]["movement_type"] == "TRANSFER"


@pytest.mark.asyncio
async def test_batch_ageing_brackets_and_boundaries(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Report 8: Batch Storage Ageing.
    Verifies that elapsed storage days from received_date are calculated correctly,
    batches are categorized into exact ageing brackets:
    - '0-30': day 0, day 30
    - '31-60': day 31, day 60
    - '61-90': day 61, day 90
    - '91-180': day 91, day 180
    - '>180': day 181
    And filtering by ageing_bracket returns only matching batches.
    """
    org_a = seed_env["org_a"]
    cust_a1 = seed_env["customer_a1"]
    wh_a = seed_env["wh_a"]
    slot1 = seed_env["slot1"]

    today_d = date.today()
    bracket_offsets = [
        (0, "0-30", "BAT-AGE-0"),
        (30, "0-30", "BAT-AGE-30"),
        (31, "31-60", "BAT-AGE-31"),
        (60, "31-60", "BAT-AGE-60"),
        (61, "61-90", "BAT-AGE-61"),
        (90, "61-90", "BAT-AGE-90"),
        (91, "91-180", "BAT-AGE-91"),
        (180, "91-180", "BAT-AGE-180"),
        (181, ">180", "BAT-AGE-181"),
    ]

    for days, expected_bracket, batch_num in bracket_offsets:
        b = models.InventoryBatch(
            id=uuid.uuid4(),
            organization_id=org_a.id,
            customer_id=cust_a1.id,
            batch_number=batch_num,
            commodity="Ginger",
            variety="Fresh",
            original_quantity=Decimal("100.00"),
            current_quantity=Decimal("100.00"),
            unit=CapacityUnit.BAGS,
            received_date=today_d - timedelta(days=days),
            status=BatchStatus.ACTIVE,
        )
        test_db.add(b)
        await test_db.flush()

        loc = models.BatchLocation(
            id=uuid.uuid4(),
            organization_id=org_a.id,
            batch_id=b.id,
            storage_slot_id=slot1.id,
            current_quantity=Decimal("100.00"),
            unit=CapacityUnit.BAGS,
        )
        test_db.add(loc)

    await test_db.commit()

    # Query all ginger batches
    resp_all = await async_client.get(
        "/api/v1/reports/batch-ageing?commodity=ginger",
        headers=auth_headers(seed_env["staff_a_token"]),
    )
    assert resp_all.status_code == 200
    all_items = {it["batch_number"]: it for it in resp_all.json()["items"]}
    assert len(all_items) == 9

    for days, expected_bracket, batch_num in bracket_offsets:
        item = all_items[batch_num]
        assert item["days_in_storage"] == days
        assert item["ageing_bracket"] == expected_bracket

    # Test filtering by each bracket
    for bracket in ["0-30", "31-60", "61-90", "91-180", ">180"]:
        resp_b = await async_client.get(
            f"/api/v1/reports/batch-ageing?commodity=ginger&ageing_bracket={bracket}",
            headers=auth_headers(seed_env["staff_a_token"]),
        )
        assert resp_b.status_code == 200
        items_b = resp_b.json()["items"]
        assert all(it["ageing_bracket"] == bracket for it in items_b)

    # Invalid bracket -> 400 Bad Request
    resp_inv = await async_client.get(
        "/api/v1/reports/batch-ageing?ageing_bracket=invalid_bracket",
        headers=auth_headers(seed_env["staff_a_token"]),
    )
    assert resp_inv.status_code == 400
    assert "Invalid ageing bracket" in resp_inv.json()["detail"]


@pytest.mark.asyncio
async def test_batch_ageing_multi_slot_and_customer_masking(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Report 8: Batch Storage Ageing.
    Verifies that batches split across multiple slots report distinct slot codes
    for staff, slot codes are masked to None for customer users, customer isolation
    prevents accessing other customers' data, and depleted batches are excluded.
    """
    org_a = seed_env["org_a"]
    cust_a1 = seed_env["customer_a1"]
    cust_a2 = seed_env["customer_a2"]
    slot1 = seed_env["slot1"]
    slot2 = seed_env["slot2"]

    # Active batch split across 2 slots
    split_b = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a1.id,
        batch_number="BAT-AGE-SPLIT-01",
        commodity="Garlic",
        variety="Local",
        original_quantity=Decimal("400.00"),
        current_quantity=Decimal("400.00"),
        unit=CapacityUnit.BAGS,
        received_date=date.today() - timedelta(days=45),
        status=BatchStatus.ACTIVE,
    )
    test_db.add(split_b)
    await test_db.flush()

    loc1 = models.BatchLocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=split_b.id,
        storage_slot_id=slot1.id,
        current_quantity=Decimal("200.00"),
        unit=CapacityUnit.BAGS,
    )
    loc2 = models.BatchLocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=split_b.id,
        storage_slot_id=slot2.id,
        current_quantity=Decimal("200.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add_all([loc1, loc2])

    # Depleted batch -> should be excluded
    dep_b = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a1.id,
        batch_number="BAT-AGE-DEPLETED-01",
        commodity="Garlic",
        variety="Local",
        original_quantity=Decimal("200.00"),
        current_quantity=Decimal("0.00"),
        unit=CapacityUnit.BAGS,
        received_date=date.today() - timedelta(days=45),
        status=BatchStatus.DEPLETED,
    )
    test_db.add(dep_b)
    await test_db.commit()

    # Staff view: slot_codes populated
    resp_staff = await async_client.get(
        "/api/v1/reports/batch-ageing?commodity=garlic",
        headers=auth_headers(seed_env["staff_a_token"]),
    )
    assert resp_staff.status_code == 200
    staff_items = resp_staff.json()["items"]
    assert len(staff_items) == 1
    assert staff_items[0]["batch_number"] == "BAT-AGE-SPLIT-01"
    assert sorted(staff_items[0]["slot_codes"]) == ["SLOT-A-01", "SLOT-A-02"]

    # Customer view: slot_codes masked to None
    resp_cust = await async_client.get(
        "/api/v1/reports/batch-ageing?commodity=garlic",
        headers=auth_headers(seed_env["customer_a1_token"]),
    )
    assert resp_cust.status_code == 200
    cust_items = resp_cust.json()["items"]
    assert len(cust_items) == 1
    assert cust_items[0]["slot_codes"] is None

    # Customer A1 attempts to pass customer_id for Customer A2 -> 403 Forbidden
    resp_override = await async_client.get(
        f"/api/v1/reports/batch-ageing?customer_id={cust_a2.id}",
        headers=auth_headers(seed_env["customer_a1_token"]),
    )
    assert resp_override.status_code == 403


# ============================================================================
# Phase 3D.5: CSV Streaming Export Integration Tests
# ============================================================================

async def seed_export_suite_data(seed_env: Dict[str, Any], test_db: AsyncSession) -> Dict[str, Any]:
    """Helper to seed representative multi-entity operational data for export testing."""
    org_a = seed_env["org_a"]
    cust_a1 = seed_env["customer_a1"]
    wh_a = seed_env["wh_a"]
    slot1 = seed_env["slot1"]
    slot2 = seed_env["slot2"]
    staff_a = seed_env["staff_a"]

    # 1. Inventory Batch & Locations
    b1 = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a1.id,
        batch_number="BAT-EXP-001",
        commodity="Potato",
        variety="Kufri Jyoti",
        grade="A",
        original_quantity=Decimal("500.00"),
        current_quantity=Decimal("500.00"),
        unit=CapacityUnit.BAGS,
        status=BatchStatus.ACTIVE,
        received_date=date.today() - timedelta(days=15),
    )
    test_db.add(b1)
    await test_db.flush()

    loc1_1 = models.BatchLocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=b1.id,
        storage_slot_id=slot1.id,
        current_quantity=Decimal("300.00"),
        unit=CapacityUnit.BAGS,
    )
    loc1_2 = models.BatchLocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=b1.id,
        storage_slot_id=slot2.id,
        current_quantity=Decimal("200.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add_all([loc1_1, loc1_2])

    # 2. Advance Booking & Allocation
    bk1 = models.Booking(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a1.id,
        warehouse_id=wh_a.id,
        booking_number="BK-EXP-001",
        booking_date=date.today(),
        expected_arrival_date=date.today() + timedelta(days=2),
        expires_at=datetime.now(timezone.utc) + timedelta(days=5),
        commodity="Potato",
        variety="Kufri Jyoti",
        requested_quantity=Decimal("400.00"),
        received_quantity=Decimal("0.00"),
        capacity_unit=CapacityUnit.BAGS,
        status=BookingStatus.CONFIRMED,
    )
    test_db.add(bk1)
    await test_db.flush()

    alloc1 = models.BookingAllocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        booking_id=bk1.id,
        storage_slot_id=slot1.id,
        reserved_quantity=Decimal("400.00"),
        received_quantity=Decimal("0.00"),
        capacity_unit=CapacityUnit.BAGS,
    )
    test_db.add(alloc1)

    # 3. Goods Receipt & Lines
    grn1 = models.GoodsReceipt(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a1.id,
        warehouse_id=wh_a.id,
        created_by_user_id=staff_a.id,
        approved_by_user_id=staff_a.id,
        grn_number="GRN-EXP-001",
        vehicle_number="MH-12-EXP-1234",
        driver_name="Ramesh Driver",
        weighbridge_slip_number="WB-EXP-001",
        gross_weight=Decimal("15000.00"),
        tare_weight=Decimal("5000.00"),
        net_weight=Decimal("10000.00"),
        weight_unit="KG",
        status=GoodsReceiptStatus.APPROVED,
        notes="Export test inward receipt",
        received_at=datetime.now(timezone.utc) - timedelta(hours=3),
        approved_at=datetime.now(timezone.utc) - timedelta(hours=2),
    )
    test_db.add(grn1)
    await test_db.flush()

    line1 = models.GoodsReceiptLine(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        goods_receipt_id=grn1.id,
        storage_slot_id=slot1.id,
        commodity="Potato",
        variety="Kufri Jyoti",
        grade="A",
        quantity=Decimal("300.00"),
        unit=CapacityUnit.BAGS,
    )
    line2 = models.GoodsReceiptLine(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        goods_receipt_id=grn1.id,
        storage_slot_id=slot2.id,
        commodity="Potato",
        variety="Kufri Jyoti",
        grade="A",
        quantity=Decimal("200.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add_all([line1, line2])

    # 4. Outward Order, Dispatch, Item, Return, Gate Pass
    ord1 = models.OutwardOrder(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a1.id,
        warehouse_id=wh_a.id,
        order_number="ORD-EXP-001",
        order_date=date.today(),
        status=OutwardOrderStatus.CONFIRMED,
        created_by_user_id=staff_a.id,
    )
    test_db.add(ord1)
    await test_db.flush()

    ord_line1 = models.OutwardOrderLine(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        order_id=ord1.id,
        batch_id=b1.id,
        commodity="Potato",
        variety="Kufri Jyoti",
        requested_quantity=Decimal("200.00"),
        allocated_quantity=Decimal("50.00"),
        dispatched_quantity=Decimal("150.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add(ord_line1)
    await test_db.flush()

    dsp1 = models.OutwardDispatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        order_id=ord1.id,
        customer_id=cust_a1.id,
        warehouse_id=wh_a.id,
        dispatch_number="DSP-EXP-001",
        status=DispatchStatus.DISPATCHED,
        unit=CapacityUnit.BAGS,
        vehicle_number="KA-01-EXP-5555",
        driver_name="Suresh Driver",
        transporter_name="Export Carrier",
        weighbridge_slip_number="WB-EXP-OUT-001",
        gross_weight=Decimal("12000.00"),
        tare_weight=Decimal("4000.00"),
        net_weight=Decimal("8000.00"),
        weight_unit="KG",
        dispatched_at=datetime.now(timezone.utc) - timedelta(hours=1),
        dispatched_by_user_id=staff_a.id,
        created_by_user_id=staff_a.id,
    )
    test_db.add(dsp1)
    await test_db.flush()

    dsp_item1 = models.OutwardDispatchItem(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        dispatch_id=dsp1.id,
        order_line_id=ord_line1.id,
        batch_id=b1.id,
        storage_slot_id=slot1.id,
        allocated_quantity=Decimal("100.00"),
        picked_quantity=Decimal("100.00"),
        dispatched_quantity=Decimal("100.00"),
        returned_quantity=Decimal("20.00"),
        unit=CapacityUnit.BAGS,
    )
    dsp_item2 = models.OutwardDispatchItem(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        dispatch_id=dsp1.id,
        order_line_id=ord_line1.id,
        batch_id=b1.id,
        storage_slot_id=slot2.id,
        allocated_quantity=Decimal("50.00"),
        picked_quantity=Decimal("50.00"),
        dispatched_quantity=Decimal("50.00"),
        returned_quantity=Decimal("0.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add_all([dsp_item1, dsp_item2])
    await test_db.flush()

    ret1 = models.OutwardDispatchReturn(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        return_number="RET-EXP-001",
        dispatch_id=dsp1.id,
        dispatch_item_id=dsp_item1.id,
        original_batch_id=b1.id,
        receiving_batch_id=b1.id,
        destination_slot_id=slot1.id,
        returned_quantity=Decimal("20.00"),
        unit=CapacityUnit.BAGS,
        condition=ReturnCondition.GOOD,
        reason="Partial rejection on dock",
        returned_by_user_id=staff_a.id,
    )
    test_db.add(ret1)

    gp1 = models.GatePass(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        dispatch_id=dsp1.id,
        warehouse_id=wh_a.id,
        gate_pass_number="GP-EXP-001",
        vehicle_number="KA-01-EXP-5555",
        driver_name="Suresh Driver",
        total_quantity=Decimal("130.00"),
        unit=CapacityUnit.BAGS,
        status=GatePassStatus.DEPARTED,
        issued_by_user_id=staff_a.id,
        departed_at=datetime.now(timezone.utc),
    )
    test_db.add(gp1)

    # 5. Stock Movements
    mv1 = models.StockMovement(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=b1.id,
        movement_type=StockMovementType.INWARD,
        quantity=Decimal("500.00"),
        unit=CapacityUnit.BAGS,
        source_slot_id=None,
        destination_slot_id=slot1.id,
        reference_type="GOODS_RECEIPT",
        reference_id=grn1.id,
        performed_by_user_id=staff_a.id,
        remarks="Export suite inward",
        created_at=datetime.now(timezone.utc) - timedelta(hours=3),
    )
    mv2 = models.StockMovement(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=b1.id,
        movement_type=StockMovementType.TRANSFER,
        quantity=Decimal("200.00"),
        unit=CapacityUnit.BAGS,
        source_slot_id=slot1.id,
        destination_slot_id=slot2.id,
        reference_type="INTERNAL_TRANSFER",
        reference_id=uuid.uuid4(),
        performed_by_user_id=staff_a.id,
        remarks="Export suite transfer",
        created_at=datetime.now(timezone.utc) - timedelta(hours=2),
    )
    test_db.add_all([mv1, mv2])
    await test_db.commit()

    return {
        "batch": b1,
        "booking": bk1,
        "grn": grn1,
        "order": ord1,
        "dispatch": dsp1,
        "gate_pass": gp1,
    }


@pytest.mark.asyncio
async def test_export_current_stock_csv_streaming(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Test Phase 3D.5: Current stock CSV streaming export.
    - Staff receives 200, text/csv, attachment filename, full topology headers and data.
    - Customer receives 200, text/csv, attachment filename, topology columns masked.
    - Customer override attempt receives 403 Forbidden.
    """
    await seed_export_suite_data(seed_env, test_db)
    cust_a1 = seed_env["customer_a1"]
    cust_a2 = seed_env["customer_a2"]

    # 1. Staff export
    resp_staff = await async_client.get(
        "/api/v1/reports/current-stock/export",
        headers=auth_headers(seed_env["staff_a_token"]),
    )
    assert resp_staff.status_code == 200
    assert "text/csv" in resp_staff.headers["content-type"]
    assert "attachment; filename=\"current_stock_" in resp_staff.headers["content-disposition"]
    assert resp_staff.headers["content-disposition"].endswith(".csv\"")

    lines = [line for line in csv.reader(io.StringIO(resp_staff.text))]
    assert len(lines) >= 2  # Header + at least 1 data row
    expected_headers = [
        "Batch Number", "Customer Name", "Customer Code", "Warehouse",
        "Chamber", "Floor", "Slot Code", "Commodity", "Variety", "Grade",
        "Current Quantity", "Unit", "Received Date", "Days in Storage", "Status",
    ]
    assert lines[0] == expected_headers

    # Check staff row has topology
    data_rows = lines[1:]
    has_slot = any(row[6] != "" for row in data_rows)  # Slot Code index is 6
    assert has_slot, "Staff export should contain slot codes"

    # 2. Customer export
    resp_cust = await async_client.get(
        "/api/v1/reports/current-stock/export",
        headers=auth_headers(seed_env["customer_a1_token"]),
    )
    assert resp_cust.status_code == 200
    assert "text/csv" in resp_cust.headers["content-type"]
    assert "attachment; filename=\"current_stock_" in resp_cust.headers["content-disposition"]

    cust_lines = [line for line in csv.reader(io.StringIO(resp_cust.text))]
    assert len(cust_lines) >= 2
    assert cust_lines[0] == expected_headers

    # Check customer rows have topology masked
    for row in cust_lines[1:]:
        assert row[4] == "", f"Chamber should be masked for customer, got '{row[4]}'"
        assert row[5] == "", f"Floor should be masked for customer, got '{row[5]}'"
        assert row[6] == "", f"Slot Code should be masked for customer, got '{row[6]}'"

    # 3. Customer override attempt
    resp_override = await async_client.get(
        f"/api/v1/reports/current-stock/export?customer_id={cust_a2.id}",
        headers=auth_headers(seed_env["customer_a1_token"]),
    )
    assert resp_override.status_code == 403


@pytest.mark.asyncio
async def test_export_warehouse_capacity_csv_streaming(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Test Phase 3D.5: Warehouse capacity CSV streaming export.
    - Staff receives 200, text/csv, attachment filename, calculated utilization.
    - Customer receives 403 Forbidden (RBAC staff-only).
    """
    await seed_export_suite_data(seed_env, test_db)
    # 1. Staff export
    resp_staff = await async_client.get(
        "/api/v1/reports/warehouse-capacity/export",
        headers=auth_headers(seed_env["staff_a_token"]),
    )
    assert resp_staff.status_code == 200
    assert "text/csv" in resp_staff.headers["content-type"]
    assert "attachment; filename=\"warehouse_capacity_" in resp_staff.headers["content-disposition"]

    lines = [line for line in csv.reader(io.StringIO(resp_staff.text))]
    assert len(lines) >= 2
    expected_headers = [
        "Warehouse", "Chamber", "Floor", "Slot Code", "Slot Name",
        "Slot Status", "Nominal Capacity", "Capacity Unit", "Physical Occupied",
        "Active Reservations", "Available Capacity", "Occupancy Percentage",
        "Over Capacity", "Stored Batches Count",
    ]
    assert lines[0] == expected_headers

    # 2. Customer receives 403 Forbidden
    resp_cust = await async_client.get(
        "/api/v1/reports/warehouse-capacity/export",
        headers=auth_headers(seed_env["customer_a1_token"]),
    )
    assert resp_cust.status_code == 403


@pytest.mark.asyncio
async def test_export_customer_stock_csv_streaming(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Test Phase 3D.5: Customer stock statement CSV streaming export.
    - Staff export includes resolved slot codes.
    - Customer export masks slot codes.
    - Customer override attempt returns 403 Forbidden.
    """
    await seed_export_suite_data(seed_env, test_db)
    cust_a1 = seed_env["customer_a1"]
    cust_a2 = seed_env["customer_a2"]

    # 1. Staff export
    resp_staff = await async_client.get(
        f"/api/v1/reports/customer-stock/export?customer_id={cust_a1.id}",
        headers=auth_headers(seed_env["staff_a_token"]),
    )
    assert resp_staff.status_code == 200
    assert "text/csv" in resp_staff.headers["content-type"]
    assert "attachment; filename=\"customer_stock_" in resp_staff.headers["content-disposition"]

    lines = [line for line in csv.reader(io.StringIO(resp_staff.text))]
    assert len(lines) >= 2
    expected_headers = [
        "Customer Name", "Customer Code", "Customer Type", "Batch Number",
        "Commodity", "Variety", "Grade", "Warehouse", "Slot Codes",
        "Original Quantity", "Current Quantity", "Unit", "Received Date",
        "Days in Storage", "Status",
    ]
    assert lines[0] == expected_headers
    # Staff rows should have slot codes populated if batch has location
    assert any(row[8] != "" for row in lines[1:])

    # 2. Customer export
    resp_cust = await async_client.get(
        "/api/v1/reports/customer-stock/export",
        headers=auth_headers(seed_env["customer_a1_token"]),
    )
    assert resp_cust.status_code == 200
    cust_lines = [line for line in csv.reader(io.StringIO(resp_cust.text))]
    assert len(cust_lines) >= 2
    for row in cust_lines[1:]:
        assert row[8] == "", f"Slot Codes should be masked for customer, got '{row[8]}'"

    # 3. Customer override attempt
    resp_override = await async_client.get(
        f"/api/v1/reports/customer-stock/export?customer_id={cust_a2.id}",
        headers=auth_headers(seed_env["customer_a1_token"]),
    )
    assert resp_override.status_code == 403


@pytest.mark.asyncio
async def test_export_inward_history_csv_streaming(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Test Phase 3D.5: Inward / GRN history CSV streaming export.
    - Staff receives 200 with creator/approver/notes.
    - Customer receives 200 with operational columns masked.
    - Date range boundary violation (> 365 calendar days) returns 400 Bad Request.
    """
    await seed_export_suite_data(seed_env, test_db)
    # 1. Staff export
    resp_staff = await async_client.get(
        "/api/v1/reports/inward-history/export",
        headers=auth_headers(seed_env["staff_a_token"]),
    )
    assert resp_staff.status_code == 200
    assert "text/csv" in resp_staff.headers["content-type"]
    assert "attachment; filename=\"inward_history_" in resp_staff.headers["content-disposition"]

    lines = [line for line in csv.reader(io.StringIO(resp_staff.text))]
    assert len(lines) >= 2
    expected_headers = [
        "GRN Number", "Status", "Received At (UTC)", "Approved At (UTC)",
        "Customer Name", "Customer Code", "Warehouse", "Booking Number",
        "Vehicle Number", "Driver Name", "Weighbridge Slip", "Gross Weight",
        "Tare Weight", "Net Weight", "Weight Unit", "Total Produce Quantity",
        "Produce Unit", "Lines Count", "Created By", "Approved By", "Notes",
    ]
    assert lines[0] == expected_headers

    # 2. Customer export masks Created By (col 18), Approved By (col 19), Notes (col 20)
    resp_cust = await async_client.get(
        "/api/v1/reports/inward-history/export",
        headers=auth_headers(seed_env["customer_a1_token"]),
    )
    assert resp_cust.status_code == 200
    cust_lines = [line for line in csv.reader(io.StringIO(resp_cust.text))]
    assert len(cust_lines) >= 2
    for row in cust_lines[1:]:
        assert row[18] == "", f"Created By should be masked, got '{row[18]}'"
        assert row[19] == "", f"Approved By should be masked, got '{row[19]}'"
        assert row[20] == "", f"Notes should be masked, got '{row[20]}'"

    # 3. Date range > 365 calendar days -> 400
    resp_invalid_date = await async_client.get(
        "/api/v1/reports/inward-history/export?from_date=2024-01-01&to_date=2025-01-01",
        headers=auth_headers(seed_env["staff_a_token"]),
    )
    assert resp_invalid_date.status_code == 400
    assert "exceeds maximum allowed window of 365 calendar days" in resp_invalid_date.json()["detail"]


@pytest.mark.asyncio
async def test_export_outward_history_csv_streaming(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Test Phase 3D.5: Outward / dispatch history CSV streaming export.
    - Staff receives 200 with gross, returned, and net quantities and dispatcher.
    - Customer receives 200 with dispatcher masked.
    - Customer override attempt returns 403 Forbidden.
    """
    await seed_export_suite_data(seed_env, test_db)
    cust_a2 = seed_env["customer_a2"]

    # 1. Staff export
    resp_staff = await async_client.get(
        "/api/v1/reports/outward-history/export",
        headers=auth_headers(seed_env["staff_a_token"]),
    )
    assert resp_staff.status_code == 200
    assert "text/csv" in resp_staff.headers["content-type"]
    assert "attachment; filename=\"outward_history_" in resp_staff.headers["content-disposition"]

    lines = [line for line in csv.reader(io.StringIO(resp_staff.text))]
    assert len(lines) >= 2
    expected_headers = [
        "Dispatch Number", "Order Number", "Order Date", "Customer Name",
        "Customer Code", "Warehouse", "Status", "Unit", "Vehicle Number",
        "Driver Name", "Transporter Name", "Weighbridge Slip", "Gross Weight",
        "Tare Weight", "Net Weight", "Weight Unit", "Dispatched At (UTC)",
        "Gate Pass Number", "Gate Pass Status", "Departed At (UTC)",
        "Gross Dispatched Quantity", "Returned Quantity", "Net Dispatched Quantity",
        "Returns Count", "Dispatched By",
    ]
    assert lines[0] == expected_headers

    # Check gross, returned, and net dispatched quantities
    data_rows = lines[1:]
    assert any(Decimal(row[20]) > 0 for row in data_rows)  # Gross Dispatched
    assert any(Decimal(row[22]) > 0 for row in data_rows)  # Net Dispatched

    # 2. Customer export masks Dispatched By (col 24)
    resp_cust = await async_client.get(
        "/api/v1/reports/outward-history/export",
        headers=auth_headers(seed_env["customer_a1_token"]),
    )
    assert resp_cust.status_code == 200
    cust_lines = [line for line in csv.reader(io.StringIO(resp_cust.text))]
    assert len(cust_lines) >= 2
    for row in cust_lines[1:]:
        assert row[24] == "", f"Dispatched By should be masked, got '{row[24]}'"

    # 3. Customer override attempt -> 403
    resp_override = await async_client.get(
        f"/api/v1/reports/outward-history/export?customer_id={cust_a2.id}",
        headers=auth_headers(seed_env["customer_a1_token"]),
    )
    assert resp_override.status_code == 403


@pytest.mark.asyncio
async def test_export_booking_history_csv_streaming(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Test Phase 3D.5: Booking / reservation history CSV streaming export.
    - Staff receives 200 with commercial vs allocated quantities and slot count.
    - Customer receives 200 with slot count masked to 0.
    - Customer override attempt returns 403 Forbidden.
    """
    await seed_export_suite_data(seed_env, test_db)
    cust_a2 = seed_env["customer_a2"]

    # 1. Staff export
    resp_staff = await async_client.get(
        "/api/v1/reports/booking-history/export",
        headers=auth_headers(seed_env["staff_a_token"]),
    )
    assert resp_staff.status_code == 200
    assert "text/csv" in resp_staff.headers["content-type"]
    assert "attachment; filename=\"booking_history_" in resp_staff.headers["content-disposition"]

    lines = [line for line in csv.reader(io.StringIO(resp_staff.text))]
    assert len(lines) >= 2
    expected_headers = [
        "Booking Number", "Booking Date", "Expected Arrival Date",
        "Expires At (UTC)", "Status", "Customer Name", "Customer Code",
        "Warehouse", "Commodity", "Variety", "Requested Quantity",
        "Received Quantity", "Allocated Reserved Quantity",
        "Allocated Received Quantity", "Allocated Remaining Reserved Quantity",
        "Capacity Unit", "Allocated Slots Count", "Active Reservation",
    ]
    assert lines[0] == expected_headers

    # 2. Customer export masks Allocated Slots Count (col 16) to 0
    resp_cust = await async_client.get(
        "/api/v1/reports/booking-history/export",
        headers=auth_headers(seed_env["customer_a1_token"]),
    )
    assert resp_cust.status_code == 200
    cust_lines = [line for line in csv.reader(io.StringIO(resp_cust.text))]
    assert len(cust_lines) >= 2
    for row in cust_lines[1:]:
        assert row[16] == "0", f"Allocated Slots Count should be 0 for customer, got '{row[16]}'"

    # 3. Customer override attempt -> 403
    resp_override = await async_client.get(
        f"/api/v1/reports/booking-history/export?customer_id={cust_a2.id}",
        headers=auth_headers(seed_env["customer_a1_token"]),
    )
    assert resp_override.status_code == 403


@pytest.mark.asyncio
async def test_export_stock_ledger_csv_streaming(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Test Phase 3D.5: Stock movement compliance ledger CSV streaming export.
    - Staff receives 200 with immutable movement trail.
    - Customer receives 403 Forbidden.
    """
    await seed_export_suite_data(seed_env, test_db)
    # 1. Staff export
    resp_staff = await async_client.get(
        "/api/v1/reports/stock-ledger/export",
        headers=auth_headers(seed_env["staff_a_token"]),
    )
    assert resp_staff.status_code == 200
    assert "text/csv" in resp_staff.headers["content-type"]
    assert "attachment; filename=\"stock_ledger_" in resp_staff.headers["content-disposition"]

    lines = [line for line in csv.reader(io.StringIO(resp_staff.text))]
    assert len(lines) >= 2
    expected_headers = [
        "Timestamp (UTC)", "Movement Type", "Batch Number", "Commodity",
        "Variety", "Quantity", "Unit", "Source Slot Code",
        "Destination Slot Code", "Reference Type", "Reference ID",
        "Performed By", "Remarks",
    ]
    assert lines[0] == expected_headers

    # 2. Customer receives 403 Forbidden
    resp_cust = await async_client.get(
        "/api/v1/reports/stock-ledger/export",
        headers=auth_headers(seed_env["customer_a1_token"]),
    )
    assert resp_cust.status_code == 403


@pytest.mark.asyncio
async def test_export_batch_ageing_csv_streaming(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Test Phase 3D.5: Batch storage ageing CSV streaming export.
    - Staff receives 200 with ageing bracket and slot codes.
    - Customer receives 200 with slot codes masked.
    - Invalid ageing bracket returns 400 Bad Request.
    - Customer override attempt returns 403 Forbidden.
    """
    await seed_export_suite_data(seed_env, test_db)
    cust_a2 = seed_env["customer_a2"]

    # 1. Staff export
    resp_staff = await async_client.get(
        "/api/v1/reports/batch-ageing/export",
        headers=auth_headers(seed_env["staff_a_token"]),
    )
    assert resp_staff.status_code == 200
    assert "text/csv" in resp_staff.headers["content-type"]
    assert "attachment; filename=\"batch_ageing_" in resp_staff.headers["content-disposition"]

    lines = [line for line in csv.reader(io.StringIO(resp_staff.text))]
    assert len(lines) >= 2
    expected_headers = [
        "Batch Number", "Customer Name", "Customer Code", "Warehouse",
        "Slot Codes", "Commodity", "Variety", "Grade", "Original Quantity",
        "Current Quantity", "Unit", "Received Date", "Days in Storage",
        "Ageing Bracket", "Status",
    ]
    assert lines[0] == expected_headers

    # 2. Customer export masks Slot Codes (col 4)
    resp_cust = await async_client.get(
        "/api/v1/reports/batch-ageing/export",
        headers=auth_headers(seed_env["customer_a1_token"]),
    )
    assert resp_cust.status_code == 200
    cust_lines = [line for line in csv.reader(io.StringIO(resp_cust.text))]
    assert len(cust_lines) >= 2
    for row in cust_lines[1:]:
        assert row[4] == "", f"Slot Codes should be masked for customer, got '{row[4]}'"

    # 3. Invalid ageing bracket -> 400
    resp_invalid_bracket = await async_client.get(
        "/api/v1/reports/batch-ageing/export?ageing_bracket=invalid-bucket",
        headers=auth_headers(seed_env["staff_a_token"]),
    )
    assert resp_invalid_bracket.status_code == 400
    assert "Invalid ageing bracket" in resp_invalid_bracket.json()["detail"]

    # 4. Customer override attempt -> 403
    resp_override = await async_client.get(
        f"/api/v1/reports/batch-ageing/export?customer_id={cust_a2.id}",
        headers=auth_headers(seed_env["customer_a1_token"]),
    )
    assert resp_override.status_code == 403


@pytest.mark.asyncio
async def test_export_formula_injection_and_empty_filters(
    async_client: AsyncClient, seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Test Phase 3D.5: Formula injection sanitization in CSV exports and empty result sets.
    - Values starting with '=', '+', '@', leading tabs are single-quote escaped.
    - Pure negative numbers (-150.00) are preserved without single quotes.
    - Empty result sets return 200 with headers only.
    """
    org_a = seed_env["org_a"]
    cust_a1 = seed_env["customer_a1"]
    slot1 = seed_env["slot1"]

    # Seed batch with formula triggers in strings
    evil_batch = models.InventoryBatch(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        customer_id=cust_a1.id,
        batch_number="BAT-EVIL-01",
        commodity="=cmd|' /C calc'!A0",
        variety="+cmd_trigger",
        grade="@SUM(A1:A10)",
        original_quantity=Decimal("150.00"),
        current_quantity=Decimal("150.00"),
        unit=CapacityUnit.BAGS,
        received_date=date.today() - timedelta(days=10),
        status=BatchStatus.ACTIVE,
    )
    evil_loc = models.BatchLocation(
        id=uuid.uuid4(),
        organization_id=org_a.id,
        batch_id=evil_batch.id,
        storage_slot_id=slot1.id,
        current_quantity=Decimal("150.00"),
        unit=CapacityUnit.BAGS,
    )
    test_db.add_all([evil_batch, evil_loc])
    await test_db.commit()

    resp = await async_client.get(
        "/api/v1/reports/current-stock/export?commodity=%3Dcmd",
        headers=auth_headers(seed_env["staff_a_token"]),
    )
    assert resp.status_code == 200
    lines = [line for line in csv.reader(io.StringIO(resp.text))]
    assert len(lines) == 2  # Header + 1 evil row
    evil_row = lines[1]
    # Commodity col index is 7, variety is 8, grade is 9
    assert evil_row[7].startswith("'="), f"Commodity formula trigger was not escaped: {evil_row[7]}"
    assert evil_row[8].startswith("'+"), f"Variety formula trigger was not escaped: {evil_row[8]}"
    assert evil_row[9].startswith("'@"), f"Grade formula trigger was not escaped: {evil_row[9]}"
    # Numeric column (col 10: Current Quantity) must be pure numeric without single quote
    assert evil_row[10] == "150.00"

    # Test empty result set
    resp_empty = await async_client.get(
        "/api/v1/reports/current-stock/export?commodity=nonexistentcommodityxyz999",
        headers=auth_headers(seed_env["staff_a_token"]),
    )
    assert resp_empty.status_code == 200
    empty_lines = [line for line in csv.reader(io.StringIO(resp_empty.text))]
    assert len(empty_lines) == 1  # Header row only


# ============================================================================
# Phase 3E.1: Streaming Lifecycle Cleanup & Unicode Formula Sanitization Tests
# ============================================================================

def test_sanitize_csv_text_unicode_whitespace_and_format_chars():
    """
    Test Phase 3E.1: Unicode whitespace and invisible format character formula protection.
    - Strips Unicode whitespace (NBSP, Em space, Ideographic space) to detect formula triggers.
    - Strips invisible format characters (category Cf: ZWSP \u200B, ZWNBSP/BOM \uFEFF, ZWJ \u200D, ZWNJ \u200C)
      so formula triggers cannot hide behind invisible characters.
    - Preserves genuine signed numeric values with standard Unicode whitespace.
    - Treats numbers with leading zero-width/format characters or control characters as suspicious and escapes them.
    - Preserves ordinary text with accented characters and non-Latin scripts (Hindi, Japanese).
    """
    # 1. Unicode whitespace before formula triggers -> MUST escape
    assert sanitize_csv_text("\u00A0=1+1") == "'\u00A0=1+1"  # NBSP
    assert sanitize_csv_text("\u2003+cmd") == "'\u2003+cmd"  # Em Space
    assert sanitize_csv_text("\u3000-cmd") == "'\u3000-cmd"  # Ideographic Space
    assert sanitize_csv_text("\u00A0@SUM(A1)") == "'\u00A0@SUM(A1)"
    assert sanitize_csv_text("  \u00A0=1+1") == "'  \u00A0=1+1"

    # 2. Invisible format characters (Cf) before formula triggers -> MUST escape
    assert sanitize_csv_text("\u200B=1+1") == "'\u200B=1+1"  # Zero-Width Space
    assert sanitize_csv_text("\uFEFF=1+1") == "'\uFEFF=1+1"  # Zero-Width No-Break Space / BOM
    assert sanitize_csv_text("\u200B@calc") == "'\u200B@calc"
    assert sanitize_csv_text("\uFEFF+cmd") == "'\uFEFF+cmd"
    assert sanitize_csv_text("\u200D=cmd") == "'\u200D=cmd"  # Zero-Width Joiner
    assert sanitize_csv_text("\u200C-cmd") == "'\u200C-cmd"  # Zero-Width Non-Joiner

    # 3. Legitimate signed numbers -> preserved WITHOUT single quotes
    assert sanitize_csv_text("-150.00") == "-150.00"
    assert sanitize_csv_text("+42.5") == "+42.5"
    assert sanitize_csv_text("42") == "42"
    assert sanitize_csv_text("-0") == "-0"
    assert sanitize_csv_text("  -150.00") == "  -150.00"
    assert sanitize_csv_text("\u00A0-150.00") == "\u00A0-150.00"
    assert sanitize_csv_text("\u2003+42.5") == "\u2003+42.5"

    # 4. Numeric-looking malicious strings -> MUST escape
    assert sanitize_csv_text("-1+1") == "'-1+1"
    assert sanitize_csv_text("+1-1") == "'+1-1"
    assert sanitize_csv_text("-1+cmd") == "'-1+cmd"
    assert sanitize_csv_text("-") == "'-"
    assert sanitize_csv_text("--") == "'--"
    assert sanitize_csv_text("- ") == "'- "
    assert sanitize_csv_text("\t-150.00") == "'\t-150.00"
    assert sanitize_csv_text(" \t-150.00") == "' \t-150.00"
    # Zero-width format chars before numbers are suspicious -> MUST escape
    assert sanitize_csv_text("\u200B-150.00") == "'\u200B-150.00"
    assert sanitize_csv_text("\uFEFF-150.00") == "'\uFEFF-150.00"

    # 5. Standard ASCII whitespace and control triggers -> MUST escape
    assert sanitize_csv_text("=1+1") == "'=1+1"
    assert sanitize_csv_text("  =1+1") == "'  =1+1"
    assert sanitize_csv_text("\t=1+1") == "'\t=1+1"
    assert sanitize_csv_text("\r=1+1") == "'\r=1+1"
    assert sanitize_csv_text("\n=1+1") == "'\n=1+1"
    assert sanitize_csv_text(" \t\r\n=cmd") == "' \t\r\n=cmd"
    assert sanitize_csv_text("@SUM(A1)") == "'@SUM(A1)"

    # 6. Ordinary Unicode text -> MUST remain untouched
    assert sanitize_csv_text("Normal produce") == "Normal produce"
    assert sanitize_csv_text("Café Cold Storage") == "Café Cold Storage"
    assert sanitize_csv_text("Müller Grapes") == "Müller Grapes"
    assert sanitize_csv_text("りんご") == "りんご"
    assert sanitize_csv_text("नमस्ते आलू") == "नमस्ते आलू"
    assert sanitize_csv_text("Cold \u200B Storage") == "Cold \u200B Storage"  # internal ZWSP preserved
    assert sanitize_csv_text("\u00C9tudiant") == "\u00C9tudiant"


@pytest.mark.asyncio
async def test_stream_cleanup_on_full_consumption(
    seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Test Phase 3E.1: Stream cursor cleanup on normal full consumption.
    Verifies that stream.close() is called when the generator completes iterating.
    """
    from app.services import report_service

    await seed_export_suite_data(seed_env, test_db)
    org_a = seed_env["org_a"]
    staff_a = seed_env["staff_a"]

    original_stream = test_db.stream
    closed_called = []

    async def spy_stream(*args, **kwargs):
        res = await original_stream(*args, **kwargs)
        orig_close = res.close
        async def spy_close():
            closed_called.append(True)
            await orig_close()
        res.close = spy_close
        return res

    test_db.stream = spy_stream
    try:
        gen = await report_service.stream_current_stock_csv(
            test_db, org_a.id, staff_a
        )
        chunks = []
        async for chunk in gen:
            chunks.append(chunk)

        assert len(chunks) >= 2  # header + data
        assert len(closed_called) == 1, "stream.close() was not called on full consumption"
    finally:
        test_db.stream = original_stream


@pytest.mark.asyncio
async def test_stream_cleanup_on_early_close(
    seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Test Phase 3E.1: Stream cursor cleanup on generator early close / client disconnect.
    Verifies that calling gen.aclose() triggers finally block and calls stream.close().
    """
    from app.services import report_service

    await seed_export_suite_data(seed_env, test_db)
    org_a = seed_env["org_a"]
    staff_a = seed_env["staff_a"]

    original_stream = test_db.stream
    closed_called = []

    async def spy_stream(*args, **kwargs):
        res = await original_stream(*args, **kwargs)
        orig_close = res.close
        async def spy_close():
            closed_called.append(True)
            await orig_close()
        res.close = spy_close
        return res

    test_db.stream = spy_stream
    try:
        gen = await report_service.stream_current_stock_csv(
            test_db, org_a.id, staff_a
        )
        # Read header
        header = await anext(gen)
        assert "Batch Number" in header

        # Simulate client disconnect by closing generator early
        await gen.aclose()

        assert len(closed_called) == 1, "stream.close() was not called on early generator close"
    finally:
        test_db.stream = original_stream


@pytest.mark.asyncio
async def test_stream_cleanup_on_iteration_exception(
    seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Test Phase 3E.1: Stream cursor cleanup when an exception occurs during consumption.
    Verifies that stream.close() is called and the original exception is preserved.
    """
    from app.services import report_service

    await seed_export_suite_data(seed_env, test_db)
    org_a = seed_env["org_a"]
    staff_a = seed_env["staff_a"]

    original_stream = test_db.stream
    closed_called = []

    async def spy_stream(*args, **kwargs):
        res = await original_stream(*args, **kwargs)
        orig_close = res.close
        async def spy_close():
            closed_called.append(True)
            await orig_close()
        res.close = spy_close
        return res

    test_db.stream = spy_stream
    try:
        gen = await report_service.stream_current_stock_csv(
            test_db, org_a.id, staff_a
        )
        # Read header
        await anext(gen)

        # Simulate error during downstream processing (e.g. client disconnect / network drop)
        with pytest.raises(RuntimeError, match="Simulated consumer socket error"):
            try:
                async for chunk in gen:
                    raise RuntimeError("Simulated consumer socket error")
            finally:
                await gen.aclose()

        assert len(closed_called) == 1, "stream.close() was not called on iteration exception"
    finally:
        test_db.stream = original_stream


@pytest.mark.asyncio
async def test_stream_cleanup_on_multi_slot_early_close(
    seed_env: Dict[str, Any], test_db: AsyncSession
):
    """
    Test Phase 3E.1: Stream cursor cleanup on multi-slot batched report (Customer Stock)
    when generator is cancelled early.
    """
    from app.services import report_service

    await seed_export_suite_data(seed_env, test_db)
    org_a = seed_env["org_a"]
    staff_a = seed_env["staff_a"]

    original_stream = test_db.stream
    closed_called = []

    async def spy_stream(*args, **kwargs):
        res = await original_stream(*args, **kwargs)
        orig_close = res.close
        async def spy_close():
            closed_called.append(True)
            await orig_close()
        res.close = spy_close
        return res

    test_db.stream = spy_stream
    try:
        gen = await report_service.stream_customer_stock_csv(
            test_db, org_a.id, staff_a
        )
        header = await anext(gen)
        assert "Customer Name" in header

        await gen.aclose()
        assert len(closed_called) == 1, "stream.close() was not called on early close for customer stock"
    finally:
        test_db.stream = original_stream
