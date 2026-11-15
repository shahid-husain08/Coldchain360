import uuid
from datetime import datetime
from decimal import Decimal
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field
from app.models.enums import CapacityUnit, StockMovementType, CustomerType


class UnitQuantityBreakdown(BaseModel):
    """Produce quantity grouped by measurement unit."""
    model_config = ConfigDict(from_attributes=True)

    unit: CapacityUnit
    quantity: Decimal
    batch_count: Optional[int] = None


class UnitCapacityBreakdown(BaseModel):
    """Storage capacity and utilization accounting segregated by produce unit."""
    model_config = ConfigDict(from_attributes=True)

    unit: CapacityUnit
    nominal_capacity: Decimal
    physical_stock: Decimal
    active_reservations: Decimal
    available_capacity: Decimal
    occupancy_percentage: Optional[Decimal] = None


class SlotStatusBreakdown(BaseModel):
    """Categorized storage slot operational status counts."""
    model_config = ConfigDict(from_attributes=True)

    total_slots: int = 0
    available_slots: int = 0
    partial_slots: int = 0
    occupied_slots: int = 0
    reserved_slots: int = 0
    maintenance_slots: int = 0
    inactive_slots: int = 0


class ThroughputBreakdown(BaseModel):
    """Inward or outward throughput metrics."""
    model_config = ConfigDict(from_attributes=True)

    count: int = 0
    quantities: List[UnitQuantityBreakdown] = Field(default_factory=list)
    total_weight_kg: Decimal = Decimal("0.00")


class ThroughputSummary(BaseModel):
    """Current day throughput metrics showing inward, gross outward, returns, and net outward."""
    model_config = ConfigDict(from_attributes=True)

    inward: ThroughputBreakdown
    gross_outward: ThroughputBreakdown
    returns: ThroughputBreakdown
    net_outward: ThroughputBreakdown


class OperationalQueues(BaseModel):
    """Real-time operational bottleneck counters for warehouse workflows."""
    model_config = ConfigDict(from_attributes=True)

    pending_bookings_count: int = 0
    confirmed_bookings_awaiting_receipt_count: int = 0
    draft_grns_count: int = 0
    confirmed_orders_awaiting_dispatch_count: int = 0
    dispatches_picking_count: int = 0
    vehicles_at_gate_count: int = 0
    quarantined_batches_count: int = 0
    damaged_batches_count: int = 0
    pending_stock_counts_count: int = 0
    approved_stock_counts_count: int = 0
    open_temperature_alerts_count: int = 0
    acknowledged_temperature_alerts_count: int = 0


class RecentStockMovementItem(BaseModel):
    """Item in the live stock movement audit feed."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    timestamp: datetime
    movement_type: StockMovementType
    batch_number: str
    commodity: str
    variety: Optional[str] = None
    quantity: Decimal
    unit: CapacityUnit
    source_slot_code: Optional[str] = None
    destination_slot_code: Optional[str] = None
    reference_type: str
    reference_id: Optional[uuid.UUID] = None
    performed_by_name: Optional[str] = None


class DashboardSummaryResponse(BaseModel):
    """Comprehensive organization-level dashboard summary."""
    model_config = ConfigDict(from_attributes=True)

    organization_id: uuid.UUID
    as_of: datetime
    slot_statuses: SlotStatusBreakdown
    physical_stock: List[UnitQuantityBreakdown]
    capacity: List[UnitCapacityBreakdown]
    over_capacity_slots_count: int
    throughput_today: ThroughputSummary
    operational_queues: OperationalQueues
    recent_movements: List[RecentStockMovementItem]


class WarehouseOverviewItem(BaseModel):
    """Warehouse-level summary rollup with slot-first capacity accounting."""
    model_config = ConfigDict(from_attributes=True)

    warehouse_id: uuid.UUID
    warehouse_name: str
    warehouse_code: str
    is_active: bool
    total_chambers: int
    total_floors: int
    slot_statuses: SlotStatusBreakdown
    capacity: List[UnitCapacityBreakdown]
    over_capacity_slots_count: int
    throughput_today: ThroughputSummary


class WarehouseOverviewResponse(BaseModel):
    """Rollup of all warehouses in the organization."""
    model_config = ConfigDict(from_attributes=True)

    organization_id: uuid.UUID
    as_of: datetime
    warehouses: List[WarehouseOverviewItem]


class CustomerBookingCounts(BaseModel):
    """Booking breakdown by status for a customer."""
    model_config = ConfigDict(from_attributes=True)

    pending: int = 0
    confirmed: int = 0
    partially_received: int = 0
    completed: int = 0
    cancelled: int = 0


class CustomerRecentActivityItem(BaseModel):
    """Customer-facing activity feed item."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    activity_type: str
    reference_number: str
    timestamp: datetime
    commodity: str
    quantity: Decimal
    unit: CapacityUnit
    status: str


class CustomerDashboardResponse(BaseModel):
    """Customer-specific dashboard summary with sandboxed visibility."""
    model_config = ConfigDict(from_attributes=True)

    customer_id: uuid.UUID
    customer_name: str
    customer_code: str
    customer_type: CustomerType
    as_of: datetime
    physical_stock: List[UnitQuantityBreakdown]
    active_batches_count: int
    booking_counts: CustomerBookingCounts
    recent_activity: List[CustomerRecentActivityItem]

