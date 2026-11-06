"""Reporting schemas and reusable pagination models for ColdChain360 Phase 3D."""
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, Generic, List, Optional, TypeVar
from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import (
    BatchStatus,
    BookingStatus,
    CapacityUnit,
    CustomerType,
    DispatchStatus,
    GatePassStatus,
    GoodsReceiptStatus,
    SlotStatus,
    StockMovementType,
)

T = TypeVar("T")


# ============================================================================
# Generic Reporting & Pagination Schemas
# ============================================================================

class UnitQuantitySummary(BaseModel):
    """Aggregate quantity breakdown grouped by produce capacity unit."""
    model_config = ConfigDict(from_attributes=True)

    unit: CapacityUnit = Field(..., description="Produce packaging unit (BAGS, CRATES, KG)")
    total_quantity: Decimal = Field(..., description="Total quantity summed in this unit")
    item_count: int = Field(0, description="Count of distinct items/batches in this unit")


class ReportPageResponse(BaseModel, Generic[T]):
    """Standard generic envelope for paginated report responses."""
    model_config = ConfigDict(from_attributes=True)

    items: List[T] = Field(default_factory=list, description="Paginated slice of report items")
    total: int = Field(..., ge=0, description="Total matching items across all pages")
    limit: int = Field(..., ge=1, le=100, description="Page size limit applied")
    offset: int = Field(..., ge=0, description="Offset index applied")
    unit_summaries: Optional[List[UnitQuantitySummary]] = Field(
        None, description="Optional unit-segregated totals for the entire filtered dataset"
    )
    extra_summary: Optional[Dict[str, Any]] = Field(
        None, description="Optional report-specific rollup metrics"
    )


# ============================================================================
# Report 1: Current Stock Schemas
# ============================================================================

class CurrentStockItem(BaseModel):
    """Itemized physical produce balance currently residing in warehouse storage."""
    model_config = ConfigDict(from_attributes=True)

    batch_id: uuid.UUID = Field(..., description="InventoryBatch identifier")
    batch_number: str = Field(..., description="Unique batch tracking number")
    customer_id: uuid.UUID = Field(..., description="Owner customer identifier")
    customer_name: str = Field(..., description="Customer legal or trading name")
    customer_code: str = Field(..., description="Unique customer code")
    warehouse_id: uuid.UUID = Field(..., description="Warehouse facility identifier")
    warehouse_name: str = Field(..., description="Warehouse facility name")

    # Internal slot topology (masked to None for customer users)
    chamber_name: Optional[str] = Field(None, description="Chamber name (internal only)")
    floor_number: Optional[int] = Field(None, description="Floor level (internal only)")
    slot_id: Optional[uuid.UUID] = Field(None, description="Storage slot identifier (internal only)")
    slot_code: Optional[str] = Field(None, description="Storage slot code (internal only)")

    commodity: str = Field(..., description="Produce commodity name")
    variety: str = Field(..., description="Produce variety name")
    grade: Optional[str] = Field(None, description="Produce quality/size grading")
    current_quantity: Decimal = Field(..., description="Physical balance in this slot")
    unit: CapacityUnit = Field(..., description="Produce measurement unit")
    received_date: date = Field(..., description="Date produce was originally received")
    days_in_storage: int = Field(..., ge=0, description="Elapsed days in storage since receipt")
    batch_status: BatchStatus = Field(..., description="Quality status of batch")


# ============================================================================
# Report 2: Warehouse Capacity & Utilization Schemas
# ============================================================================

class CapacityReportItem(BaseModel):
    """Detailed slot-level capacity and reservation audit item (internal staff only)."""
    model_config = ConfigDict(from_attributes=True)

    warehouse_id: uuid.UUID = Field(..., description="Warehouse facility identifier")
    warehouse_name: str = Field(..., description="Warehouse facility name")
    chamber_name: str = Field(..., description="Chamber name")
    floor_number: int = Field(..., description="Floor level")
    slot_id: uuid.UUID = Field(..., description="Storage slot identifier")
    slot_code: str = Field(..., description="Storage slot code")
    slot_name: str = Field(..., description="Storage slot human label")
    slot_status: SlotStatus = Field(..., description="Operational status of slot")
    nominal_capacity: Decimal = Field(..., description="Configured structural slot capacity")
    capacity_unit: CapacityUnit = Field(..., description="Capacity unit of slot")
    physical_occupied: Decimal = Field(..., description="Current physical stock in slot")
    active_reservations: Decimal = Field(..., description="Active unexpired inward reservations")
    available_capacity: Decimal = Field(
        ..., description="Available capacity (signed negative if over-capacity, clamped to 0 for MAINTENANCE/INACTIVE)"
    )
    occupancy_percentage: Optional[Decimal] = Field(
        None, description="Physical stock occupancy percentage (None if nominal capacity is 0)"
    )
    is_over_capacity: bool = Field(..., description="True if physical + reserved exceeds nominal capacity")
    stored_batches_count: int = Field(0, description="Count of distinct active batches co-located in slot")


# ============================================================================
# Report 3: Customer Stock Schemas
# ============================================================================

class CustomerStockItem(BaseModel):
    """Produce stock balance item for customer balance statements."""
    model_config = ConfigDict(from_attributes=True)

    customer_id: uuid.UUID = Field(..., description="Customer identifier")
    customer_name: str = Field(..., description="Customer name")
    customer_code: str = Field(..., description="Customer code")
    customer_type: CustomerType = Field(..., description="Customer business classification")
    batch_id: uuid.UUID = Field(..., description="Batch identifier")
    batch_number: str = Field(..., description="Batch tracking number")
    commodity: str = Field(..., description="Produce commodity name")
    variety: str = Field(..., description="Produce variety name")
    grade: Optional[str] = Field(None, description="Quality or size grading")
    warehouse_name: str = Field(..., description="Warehouse where produce is stored")

    # Internal slot distribution (masked to None for customer users)
    slot_codes: Optional[List[str]] = Field(None, description="Slot codes storing this batch (internal only)")

    original_quantity: Decimal = Field(..., description="Initial quantity received")
    current_quantity: Decimal = Field(..., description="Remaining balance")
    unit: CapacityUnit = Field(..., description="Produce packaging unit")
    received_date: date = Field(..., description="Original receipt date")
    days_in_storage: int = Field(..., ge=0, description="Elapsed storage days")
    status: BatchStatus = Field(..., description="Batch quality classification")


# ============================================================================
# Report 4: Inward / GRN History Schemas
# ============================================================================

class InwardHistoryItem(BaseModel):
    """Historical record of produce arrival, weighbridge weights, and tally lines."""
    model_config = ConfigDict(from_attributes=True)

    grn_id: uuid.UUID = Field(..., description="Goods receipt identifier")
    grn_number: str = Field(..., description="Goods Receipt Note number")
    status: GoodsReceiptStatus = Field(..., description="Status of receipt note")
    received_at: datetime = Field(..., description="Timestamp truck arrived at dock (UTC)")
    approved_at: Optional[datetime] = Field(None, description="Timestamp receipt was approved (UTC)")
    customer_id: uuid.UUID = Field(..., description="Customer identifier")
    customer_name: str = Field(..., description="Customer name")
    customer_code: str = Field(..., description="Customer code")
    warehouse_id: Optional[uuid.UUID] = Field(None, description="Warehouse facility identifier")
    warehouse_name: Optional[str] = Field(None, description="Warehouse facility name")
    booking_id: Optional[uuid.UUID] = Field(None, description="Associated advance booking identifier")
    booking_number: Optional[str] = Field(None, description="Associated advance booking number")

    vehicle_number: str = Field(..., description="Transport vehicle registration")
    driver_name: Optional[str] = Field(None, description="Driver name")
    weighbridge_slip_number: Optional[str] = Field(None, description="Weighbridge docket reference")
    gross_weight: Decimal = Field(..., description="Weighbridge gross weight")
    tare_weight: Decimal = Field(..., description="Weighbridge tare weight")
    net_weight: Decimal = Field(..., description="Net produce weight (gross - tare)")
    weight_unit: str = Field("KG", description="Weighbridge weight unit")

    total_produce_quantity: Decimal = Field(..., description="Cumulative produce count across lines")
    produce_unit: CapacityUnit = Field(..., description="Packaging unit of received produce")
    lines_count: int = Field(..., description="Count of tally lines on this receipt")

    # Audit fields (masked for customer users)
    created_by_user_name: Optional[str] = Field(None, description="Staff creator name (internal only)")
    approved_by_user_name: Optional[str] = Field(None, description="Manager approver name (internal only)")
    notes: Optional[str] = Field(None, description="Operational receipt remarks")


# ============================================================================
# Report 5: Outward / Dispatch History Schemas
# ============================================================================

class OutwardHistoryItem(BaseModel):
    """Historical fulfillment record of sales dispatches, gate passes, and returns."""
    model_config = ConfigDict(from_attributes=True)

    dispatch_id: uuid.UUID = Field(..., description="OutwardDispatch identifier")
    dispatch_number: str = Field(..., description="Unique dispatch tracking number")
    order_id: uuid.UUID = Field(..., description="OutwardOrder identifier")
    order_number: str = Field(..., description="Customer order reference number")
    order_date: date = Field(..., description="Date customer order was placed")
    customer_id: uuid.UUID = Field(..., description="Customer identifier")
    customer_name: str = Field(..., description="Customer name")
    customer_code: str = Field(..., description="Customer code")
    warehouse_id: uuid.UUID = Field(..., description="Warehouse identifier")
    warehouse_name: str = Field(..., description="Warehouse name")
    status: DispatchStatus = Field(..., description="Dispatch fulfillment status")
    unit: CapacityUnit = Field(..., description="Produce capacity unit for shipment")

    vehicle_number: Optional[str] = Field(None, description="Transport vehicle registration")
    driver_name: Optional[str] = Field(None, description="Driver full name")
    transporter_name: Optional[str] = Field(None, description="Transporter or carrier company")
    weighbridge_slip_number: Optional[str] = Field(None, description="Outward weighbridge ticket")
    gross_weight: Optional[Decimal] = Field(None, description="Outward gross weight")
    tare_weight: Optional[Decimal] = Field(None, description="Outward tare weight")
    net_weight: Optional[Decimal] = Field(None, description="Outward net weight")
    weight_unit: str = Field("KG", description="Weighbridge weight unit")

    dispatched_at: Optional[datetime] = Field(None, description="Authorization timestamp (UTC)")
    gate_pass_id: Optional[uuid.UUID] = Field(None, description="Gate pass identifier")
    gate_pass_number: Optional[str] = Field(None, description="Gate pass clearance number")
    gate_pass_status: Optional[GatePassStatus] = Field(None, description="Gate pass security status")
    departed_at: Optional[datetime] = Field(None, description="Gate departure timestamp (UTC)")

    # Produce quantity disaggregation
    gross_dispatched_quantity: Decimal = Field(..., description="Total produce loaded on vehicle")
    returned_quantity: Decimal = Field(..., description="Produce returned before departure")
    net_dispatched_quantity: Decimal = Field(..., description="Net departed produce (gross - returned)")
    returns_count: int = Field(0, description="Count of return records associated with dispatch")

    # Staff audit (masked for customer users)
    dispatched_by_user_name: Optional[str] = Field(None, description="Authorizing staff name (internal only)")


# ============================================================================
# Report 6: Bookings & Reservations Schemas
# ============================================================================

class BookingReportItem(BaseModel):
    """Advance capacity booking and allocation fulfillment audit record."""
    model_config = ConfigDict(from_attributes=True)

    booking_id: uuid.UUID = Field(..., description="Booking identifier")
    booking_number: str = Field(..., description="Advance booking tracking number")
    booking_date: date = Field(..., description="Date booking was logged")
    expected_arrival_date: date = Field(..., description="Scheduled arrival date")
    expires_at: Optional[datetime] = Field(None, description="Expiration deadline timestamp (UTC)")
    status: BookingStatus = Field(..., description="Current booking lifecycle status")
    customer_id: uuid.UUID = Field(..., description="Customer identifier")
    customer_name: str = Field(..., description="Customer name")
    customer_code: str = Field(..., description="Customer code")
    warehouse_id: Optional[uuid.UUID] = Field(None, description="Target warehouse identifier")
    warehouse_name: Optional[str] = Field(None, description="Target warehouse name")
    commodity: str = Field(..., description="Produce commodity name")
    variety: Optional[str] = Field(None, description="Produce variety name")

    # Commercial booking requested / received quantities
    requested_quantity: Decimal = Field(..., description="Commercial requested quantity on booking")
    received_quantity: Decimal = Field(..., description="Quantity received against this booking")

    # Authoritative allocation-level reserved quantities (consistent with slot capacity accounting)
    allocated_reserved_quantity: Decimal = Field(
        ..., description="Sum of reserved_quantity across booking_allocations"
    )
    allocated_received_quantity: Decimal = Field(
        ..., description="Sum of received_quantity across booking_allocations"
    )
    allocated_remaining_reserved_quantity: Decimal = Field(
        ..., description="Active remaining inward reservation hold (sum of max(0, reserved - received) if active)"
    )
    capacity_unit: CapacityUnit = Field(..., description="Produce capacity unit")

    # Internal slot details (masked for customer users)
    allocated_slots_count: int = Field(..., description="Number of storage slots allocated (internal only)")
    is_active_reservation: bool = Field(
        ..., description="True if status in PENDING/CONFIRMED/PARTIALLY_RECEIVED and unexpired"
    )


# ============================================================================
# Report 7: Stock Movement Ledger Schemas
# ============================================================================

class StockLedgerItem(BaseModel):
    """Immutable compliance ledger auditing physical inventory displacements (internal staff only)."""
    model_config = ConfigDict(from_attributes=True)

    movement_id: uuid.UUID = Field(..., description="StockMovement identifier")
    created_at: datetime = Field(..., description="Ledger recording timestamp (UTC)")
    movement_type: StockMovementType = Field(..., description="Type of movement (INWARD, OUTWARD, TRANSFER, ADJUSTMENT)")
    batch_id: uuid.UUID = Field(..., description="InventoryBatch identifier")
    batch_number: str = Field(..., description="Batch tracking number")
    commodity: str = Field(..., description="Produce commodity name")
    variety: str = Field(..., description="Produce variety name")
    quantity: Decimal = Field(..., description="Physical quantity moved")
    unit: CapacityUnit = Field(..., description="Produce packaging unit")
    source_slot_id: Optional[uuid.UUID] = Field(None, description="Source storage slot identifier")
    source_slot_code: Optional[str] = Field(None, description="Source storage slot code")
    destination_slot_id: Optional[uuid.UUID] = Field(None, description="Destination storage slot identifier")
    destination_slot_code: Optional[str] = Field(None, description="Destination storage slot code")
    reference_type: str = Field(..., description="Source transaction type (GOODS_RECEIPT, OUTWARD_DISPATCH, etc.)")
    reference_id: Optional[uuid.UUID] = Field(None, description="Source transaction identifier")
    performed_by_user_id: Optional[uuid.UUID] = Field(None, description="Staff user identifier")
    performed_by_user_name: Optional[str] = Field(None, description="Staff user full name")
    remarks: Optional[str] = Field(None, description="Operational notes or reason")


# ============================================================================
# Report 8: Batch Storage Ageing Schemas
# ============================================================================

class BatchAgeingItem(BaseModel):
    """Produce inventory storage ageing analysis by elapsed storage duration."""
    model_config = ConfigDict(from_attributes=True)

    batch_id: uuid.UUID = Field(..., description="InventoryBatch identifier")
    batch_number: str = Field(..., description="Batch tracking number")
    customer_id: uuid.UUID = Field(..., description="Customer identifier")
    customer_name: str = Field(..., description="Customer name")
    customer_code: str = Field(..., description="Customer code")
    warehouse_name: str = Field(..., description="Warehouse facility name")

    # Internal slot distribution (masked for customer users)
    slot_codes: Optional[List[str]] = Field(None, description="Slot codes storing this batch (internal only)")

    commodity: str = Field(..., description="Produce commodity name")
    variety: str = Field(..., description="Produce variety name")
    grade: Optional[str] = Field(None, description="Quality or size grading")
    original_quantity: Decimal = Field(..., description="Initial quantity received")
    current_quantity: Decimal = Field(..., description="Current remaining balance")
    unit: CapacityUnit = Field(..., description="Produce packaging unit")
    received_date: date = Field(..., description="Date batch was received")
    days_in_storage: int = Field(..., ge=0, description="Elapsed storage days (CURRENT_DATE - received_date)")
    ageing_bracket: str = Field(
        ..., description="Storage ageing bucket ('0-30', '31-60', '61-90', '91-180', '>180')"
    )
    status: BatchStatus = Field(..., description="Quality status of batch")
