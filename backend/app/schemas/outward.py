import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from app.models.enums import (
    CapacityUnit,
    OutwardOrderStatus,
    DispatchStatus,
    GatePassStatus,
    ReturnCondition,
)


# ============================================================================
# Outward Order Line Schemas
# ============================================================================

class OutwardOrderLineCreate(BaseModel):
    commodity: str = Field(..., min_length=1, max_length=100, description="Produce commodity name (e.g. Potato)")
    variety: str = Field(..., min_length=1, max_length=100, description="Produce variety (e.g. Jyoti)")
    grade: Optional[str] = Field(None, max_length=100, description="Optional quality or size grade (e.g. Full, Mini, Seed)")
    batch_id: Optional[uuid.UUID] = Field(None, description="Optional customer lot/batch preference")
    requested_quantity: Decimal = Field(..., gt=0, decimal_places=2, description="Requested withdrawal quantity")
    unit: CapacityUnit = Field(default=CapacityUnit.BAGS, description="Produce packaging unit")

    @field_validator("commodity", "variety", "grade")
    @classmethod
    def clean_strings(cls, v: Optional[str]) -> Optional[str]:
        if v is not None:
            s = v.strip()
            return s if s else None
        return None


class OutwardOrderLineResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    order_id: uuid.UUID
    commodity: str
    variety: str
    grade: Optional[str] = None
    batch_id: Optional[uuid.UUID] = None
    requested_quantity: Decimal
    allocated_quantity: Decimal
    dispatched_quantity: Decimal
    unit: CapacityUnit
    created_at: datetime
    updated_at: datetime


# ============================================================================
# Outward Order Schemas
# ============================================================================

class OutwardOrderCreate(BaseModel):
    customer_id: uuid.UUID = Field(..., description="Customer requesting the withdrawal")
    warehouse_id: uuid.UUID = Field(..., description="Fulfillment warehouse facility")
    order_date: Optional[date] = Field(None, description="Commercial order date (defaults to today)")
    requested_dispatch_date: Optional[date] = Field(None, description="Requested pickup date")
    notes: Optional[str] = Field(None, description="Commercial or delivery instructions")
    lines: List[OutwardOrderLineCreate] = Field(..., min_length=1, description="One or more produce request lines")


class OutwardOrderUpdate(BaseModel):
    requested_dispatch_date: Optional[date] = None
    notes: Optional[str] = None
    lines: Optional[List[OutwardOrderLineCreate]] = None


class OutwardOrderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    order_number: str
    customer_id: uuid.UUID
    warehouse_id: uuid.UUID
    order_date: date
    status: OutwardOrderStatus
    requested_dispatch_date: Optional[date] = None
    notes: Optional[str] = None
    created_by_user_id: uuid.UUID
    confirmed_by_user_id: Optional[uuid.UUID] = None
    confirmed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
    lines: List[OutwardOrderLineResponse] = Field(default_factory=list)


class OutwardOrderListResponse(BaseModel):
    items: List[OutwardOrderResponse]
    total: int
    limit: int
    offset: int


# ============================================================================
# Outward Dispatch Item Schemas
# ============================================================================

class OutwardDispatchItemCreate(BaseModel):
    order_line_id: uuid.UUID = Field(..., description="Order line being fulfilled")
    batch_id: uuid.UUID = Field(..., description="Source inventory batch")
    storage_slot_id: uuid.UUID = Field(..., description="Source storage slot")
    allocated_quantity: Decimal = Field(..., gt=0, decimal_places=2, description="Planned pick quantity")


class OutwardDispatchItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    dispatch_id: uuid.UUID
    order_line_id: uuid.UUID
    batch_id: uuid.UUID
    batch_number: Optional[str] = None
    commodity: Optional[str] = None
    variety: Optional[str] = None
    storage_slot_id: uuid.UUID
    storage_slot_code: Optional[str] = None
    allocated_quantity: Decimal
    picked_quantity: Decimal
    dispatched_quantity: Decimal
    returned_quantity: Decimal
    remaining_returnable: Optional[Decimal] = None
    unit: CapacityUnit
    created_at: datetime
    updated_at: datetime


# ============================================================================
# Outward Dispatch Schemas
# ============================================================================

class OutwardDispatchCreate(BaseModel):
    order_id: uuid.UUID = Field(..., description="Confirmed outward order ID to fulfill")
    unit: CapacityUnit = Field(default=CapacityUnit.BAGS, description="Uniform produce capacity unit for this shipment")
    vehicle_number: Optional[str] = Field(None, max_length=50, description="Transport vehicle registration")
    driver_name: Optional[str] = Field(None, max_length=100, description="Driver full name")
    driver_phone: Optional[str] = Field(None, max_length=20, description="Driver phone number")
    transporter_name: Optional[str] = Field(None, max_length=100, description="Transport company name")
    remarks: Optional[str] = Field(None, description="Operational notes")
    auto_allocate_fifo: bool = Field(default=True, description="Automatically allocate batches and slots using FIFO")
    manual_items: Optional[List[OutwardDispatchItemCreate]] = Field(
        None, description="Explicit manual slot and batch allocations (required if auto_allocate_fifo is False)"
    )


class ConfirmPickItem(BaseModel):
    item_id: uuid.UUID = Field(..., description="Dispatch item ID")
    picked_quantity: Decimal = Field(..., ge=0, decimal_places=2, description="Actual verified quantity pulled")


class ConfirmPickRequest(BaseModel):
    items: List[ConfirmPickItem] = Field(..., min_length=1, description="Verified pick quantities per item")


class DispatchLogisticsUpdate(BaseModel):
    vehicle_number: str = Field(..., min_length=1, max_length=50, description="Vehicle registration number")
    driver_name: str = Field(..., min_length=1, max_length=100, description="Driver full name")
    driver_phone: Optional[str] = Field(None, max_length=20, description="Driver contact phone")
    transporter_name: Optional[str] = Field(None, max_length=100, description="Transport company")
    weighbridge_slip_number: Optional[str] = Field(None, max_length=50, description="Weighbridge slip reference")
    gross_weight: Optional[Decimal] = Field(None, ge=0, decimal_places=2, description="Gross scale weight at dock")
    tare_weight: Optional[Decimal] = Field(None, ge=0, decimal_places=2, description="Tare scale weight at dock")
    weight_unit: str = Field(default="KG", min_length=1, max_length=20, description="Weighbridge unit")
    remarks: Optional[str] = None

    @model_validator(mode="after")
    def validate_weights(self):
        if self.gross_weight is not None and self.tare_weight is not None:
            if self.gross_weight < self.tare_weight:
                raise ValueError("gross_weight must be greater than or equal to tare_weight")
        return self


class PickSheetTaskResponse(BaseModel):
    item_id: uuid.UUID
    order_line_id: uuid.UUID
    chamber_id: Optional[uuid.UUID] = None
    chamber_name: Optional[str] = None
    floor_id: Optional[uuid.UUID] = None
    floor_number: Optional[int] = None
    storage_slot_id: uuid.UUID
    storage_slot_code: str
    batch_id: uuid.UUID
    batch_number: str
    commodity: str
    variety: str
    grade: Optional[str] = None
    allocated_quantity: Decimal
    unit: CapacityUnit


class PickSheetResponse(BaseModel):
    dispatch_id: uuid.UUID
    dispatch_number: str
    order_number: str
    warehouse_id: uuid.UUID
    warehouse_name: str
    customer_id: uuid.UUID
    customer_name: str
    status: DispatchStatus
    unit: CapacityUnit
    tasks: List[PickSheetTaskResponse] = Field(default_factory=list)


class OutwardDispatchResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    dispatch_number: str
    order_id: uuid.UUID
    customer_id: uuid.UUID
    warehouse_id: uuid.UUID
    status: DispatchStatus
    unit: CapacityUnit
    vehicle_number: Optional[str] = None
    driver_name: Optional[str] = None
    driver_phone: Optional[str] = None
    transporter_name: Optional[str] = None
    weighbridge_slip_number: Optional[str] = None
    gross_weight: Optional[Decimal] = None
    tare_weight: Optional[Decimal] = None
    net_weight: Optional[Decimal] = None
    weight_unit: str
    dispatched_at: Optional[datetime] = None
    dispatched_by_user_id: Optional[uuid.UUID] = None
    created_by_user_id: uuid.UUID
    remarks: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    items: List[OutwardDispatchItemResponse] = Field(default_factory=list)
    gate_pass_id: Optional[uuid.UUID] = None
    gate_pass_number: Optional[str] = None


class OutwardDispatchListResponse(BaseModel):
    items: List[OutwardDispatchResponse]
    total: int
    limit: int
    offset: int


# ============================================================================
# Return to Stock Schemas
# ============================================================================

class ReturnItemRequest(BaseModel):
    dispatch_item_id: uuid.UUID = Field(..., description="Dispatch item ID being returned")
    returned_quantity: Decimal = Field(..., gt=0, decimal_places=2, description="Produce quantity returned to warehouse")
    condition: ReturnCondition = Field(..., description="Condition of returned produce (GOOD, QUARANTINE, DAMAGED)")
    destination_slot_id: Optional[uuid.UUID] = Field(None, description="Target slot (defaults to original slot if omitted)")


class DispatchReturnCreate(BaseModel):
    reason: str = Field(..., min_length=10, description="Mandatory detailed reason for return to stock")
    items: List[ReturnItemRequest] = Field(..., min_length=1, description="One or more items being returned")


class OutwardDispatchReturnResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    return_number: str
    dispatch_id: uuid.UUID
    dispatch_item_id: uuid.UUID
    original_batch_id: uuid.UUID
    original_batch_number: Optional[str] = None
    receiving_batch_id: uuid.UUID
    receiving_batch_number: Optional[str] = None
    destination_slot_id: uuid.UUID
    destination_slot_code: Optional[str] = None
    returned_quantity: Decimal
    unit: CapacityUnit
    condition: ReturnCondition
    reason: str
    returned_by_user_id: uuid.UUID
    created_at: datetime


class OutwardDispatchReturnListResponse(BaseModel):
    items: List[OutwardDispatchReturnResponse]
    total: int


# ============================================================================
# Gate Pass Schemas
# ============================================================================

class GatePassItemTally(BaseModel):
    commodity: str
    variety: str
    grade: Optional[str] = None
    loaded_quantity: Decimal
    unit: CapacityUnit


class GatePassResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    gate_pass_number: str
    dispatch_id: uuid.UUID
    dispatch_number: Optional[str] = None
    warehouse_id: uuid.UUID
    warehouse_name: Optional[str] = None
    vehicle_number: str
    driver_name: str
    driver_phone: Optional[str] = None
    total_quantity: Decimal
    unit: CapacityUnit
    net_weight: Optional[Decimal] = None
    status: GatePassStatus
    issued_at: datetime
    issued_by_user_id: uuid.UUID
    departed_at: Optional[datetime] = None
    verified_by_user_id: Optional[uuid.UUID] = None
    gate_remarks: Optional[str] = None
    cancellation_reason: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    tallies: List[GatePassItemTally] = Field(default_factory=list)


class GatePassListResponse(BaseModel):
    items: List[GatePassResponse]
    total: int
    limit: int
    offset: int


class GatePassExitRequest(BaseModel):
    gate_remarks: Optional[str] = Field(None, max_length=500, description="Security guard exit observations")


class GatePassCancelRequest(BaseModel):
    cancellation_reason: str = Field(..., min_length=10, description="Mandatory reason for voiding gate pass")
