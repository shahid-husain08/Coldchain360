import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field
from app.models.enums import BatchStatus, CapacityUnit, PhysicalCountStatus, SlotStatus, StockMovementType


# ---------------------------------------------------------
# Batch Location & Batch Schemas
# ---------------------------------------------------------

class BatchLocationDetailResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    batch_id: Optional[uuid.UUID] = None
    batch_number: Optional[str] = None
    commodity: Optional[str] = None
    variety: Optional[str] = None
    grade: Optional[str] = None
    storage_slot_id: uuid.UUID
    storage_slot_code: Optional[str] = None
    floor_id: Optional[uuid.UUID] = None
    floor_name: Optional[str] = None
    chamber_id: Optional[uuid.UUID] = None
    chamber_name: Optional[str] = None
    warehouse_id: Optional[uuid.UUID] = None
    warehouse_name: Optional[str] = None
    current_quantity: Decimal
    unit: CapacityUnit


class BatchResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    batch_number: str
    commodity: str
    variety: str
    grade: Optional[str] = None
    original_quantity: Decimal
    current_quantity: Decimal
    unit: CapacityUnit
    received_date: date
    status: BatchStatus
    customer_id: uuid.UUID
    customer_name: Optional[str] = None
    goods_receipt_id: Optional[uuid.UUID] = None
    goods_receipt_number: Optional[str] = None
    locations: List[BatchLocationDetailResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class BatchListResponse(BaseModel):
    items: List[BatchResponse]
    total: int
    limit: int
    offset: int


# ---------------------------------------------------------
# Batch Status & Audit Log Schemas
# ---------------------------------------------------------

class BatchStatusUpdate(BaseModel):
    status: BatchStatus
    reason: str = Field(..., min_length=10, description="Mandatory operational or inspection reason for status change (min 10 characters)")


class BatchStatusLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    batch_id: uuid.UUID
    from_status: str
    to_status: str
    reason: str
    changed_by_user_id: uuid.UUID
    changed_by_user_name: Optional[str] = None
    created_at: datetime


class BatchStatusHistoryResponse(BaseModel):
    batch_id: uuid.UUID
    batch_number: str
    current_status: BatchStatus
    history: List[BatchStatusLogResponse] = Field(default_factory=list)


# ---------------------------------------------------------
# Stock Movement & Ledger Schemas
# ---------------------------------------------------------

class StockMovementResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    movement_type: StockMovementType
    quantity: Decimal
    unit: CapacityUnit
    batch_id: uuid.UUID
    batch_number: Optional[str] = None
    commodity: Optional[str] = None
    variety: Optional[str] = None
    source_slot_id: Optional[uuid.UUID] = None
    source_slot_code: Optional[str] = None
    destination_slot_id: Optional[uuid.UUID] = None
    destination_slot_code: Optional[str] = None
    reference_type: str
    reference_id: Optional[uuid.UUID] = None
    performed_by_user_id: Optional[uuid.UUID] = None
    performed_by_user_name: Optional[str] = None
    remarks: Optional[str] = None
    created_at: datetime


class StockMovementListResponse(BaseModel):
    items: List[StockMovementResponse]
    total: int
    limit: int
    offset: int


# ---------------------------------------------------------
# Stock Transfer Schemas
# ---------------------------------------------------------

class StockTransferCreate(BaseModel):
    batch_id: uuid.UUID
    source_slot_id: uuid.UUID
    destination_slot_id: uuid.UUID
    quantity: Decimal = Field(..., gt=0, description="Quantity to transfer (must be positive)")
    remarks: str = Field(..., min_length=3, description="Operational transfer remarks")


class StockTransferResponse(BaseModel):
    movement_id: uuid.UUID
    batch_id: uuid.UUID
    batch_number: str
    source_slot_id: uuid.UUID
    source_slot_code: str
    destination_slot_id: uuid.UUID
    destination_slot_code: str
    quantity: Decimal
    unit: CapacityUnit
    performed_by_user_id: uuid.UUID
    remarks: Optional[str] = None
    created_at: datetime


# ---------------------------------------------------------
# Stock Adjustment Schemas
# ---------------------------------------------------------

class StockAdjustmentCreate(BaseModel):
    batch_id: uuid.UUID
    storage_slot_id: uuid.UUID
    adjustment_quantity: Decimal = Field(..., description="Quantity delta: positive for surplus, negative for write-off/shrinkage")
    reason: str = Field(..., min_length=5, description="Audited business justification for the adjustment")


class StockAdjustmentResponse(BaseModel):
    movement_id: uuid.UUID
    batch_id: uuid.UUID
    batch_number: str
    storage_slot_id: uuid.UUID
    storage_slot_code: str
    previous_slot_quantity: Decimal
    new_slot_quantity: Decimal
    previous_batch_quantity: Decimal
    new_batch_quantity: Decimal
    adjustment_quantity: Decimal
    unit: CapacityUnit
    reason: str
    performed_by_user_id: uuid.UUID
    created_at: datetime


# ---------------------------------------------------------
# Physical Stock Count Schemas
# ---------------------------------------------------------

class PhysicalStockCountCreate(BaseModel):
    warehouse_id: uuid.UUID
    storage_slot_id: uuid.UUID
    batch_id: uuid.UUID
    counted_quantity: Decimal = Field(..., ge=0, description="Physical count observed during audit")
    discrepancy_reason: Optional[str] = Field(None, description="Explanation if variance observed")


class PhysicalStockCountResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    count_number: str
    warehouse_id: uuid.UUID
    warehouse_name: Optional[str] = None
    storage_slot_id: uuid.UUID
    storage_slot_code: Optional[str] = None
    batch_id: uuid.UUID
    batch_number: Optional[str] = None
    commodity: Optional[str] = None
    variety: Optional[str] = None
    expected_quantity: Decimal
    counted_quantity: Decimal
    variance_quantity: Decimal
    unit: CapacityUnit
    status: PhysicalCountStatus
    discrepancy_reason: Optional[str] = None
    counted_by_user_id: uuid.UUID
    counted_by_user_name: Optional[str] = None
    counted_at: datetime
    approved_by_user_id: Optional[uuid.UUID] = None
    approved_by_user_name: Optional[str] = None
    approved_at: Optional[datetime] = None
    posted_at: Optional[datetime] = None
    stock_movement_id: Optional[uuid.UUID] = None
    created_at: datetime
    updated_at: datetime


class PhysicalStockCountListResponse(BaseModel):
    items: List[PhysicalStockCountResponse]
    total: int
    limit: int
    offset: int


# ---------------------------------------------------------
# Hierarchical Aggregation & Capacity Schemas
# ---------------------------------------------------------

class SlotInventoryResponse(BaseModel):
    slot_id: uuid.UUID
    slot_code: str
    slot_name: str
    status: SlotStatus
    capacity: Decimal
    unit: CapacityUnit
    physical_inventory: Decimal
    active_reservations: Decimal
    available_capacity: Decimal
    is_over_capacity: bool
    over_capacity_quantity: Decimal
    effective_available_capacity: Decimal
    batches: List[BatchLocationDetailResponse] = Field(default_factory=list)


class FloorInventoryResponse(BaseModel):
    floor_id: uuid.UUID
    floor_number: int
    floor_name: str
    capacity: Decimal
    physical_inventory: Decimal
    active_reservations: Decimal
    available_capacity: Decimal
    unit: CapacityUnit
    slots: List[SlotInventoryResponse] = Field(default_factory=list)


class ChamberInventoryResponse(BaseModel):
    chamber_id: uuid.UUID
    chamber_name: str
    capacity: Decimal
    physical_inventory: Decimal
    active_reservations: Decimal
    available_capacity: Decimal
    unit: CapacityUnit
    floors: List[FloorInventoryResponse] = Field(default_factory=list)


class WarehouseInventorySummaryResponse(BaseModel):
    warehouse_id: uuid.UUID
    warehouse_name: str
    warehouse_code: str
    total_capacity: Decimal
    total_physical_inventory: Decimal
    total_active_reservations: Decimal
    total_available_capacity: Decimal
    unit: CapacityUnit
    chambers: List[ChamberInventoryResponse] = Field(default_factory=list)


class InventorySummaryResponse(BaseModel):
    organization_id: uuid.UUID
    total_batches: int
    active_batches: int
    quarantined_batches: int
    damaged_batches: int
    depleted_batches: int
    total_physical_quantity: Decimal
    total_capacity: Decimal
    total_active_reservations: Decimal
    total_available_capacity: Decimal
    unit: CapacityUnit
    warehouses: List[WarehouseInventorySummaryResponse] = Field(default_factory=list)
