import uuid
from datetime import datetime
from decimal import Decimal
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from app.models.enums import CapacityUnit, GoodsReceiptStatus


class GoodsReceiptLineCreate(BaseModel):
    commodity: str = Field(..., min_length=1, max_length=100, description="Agricultural commodity name")
    variety: str = Field(..., min_length=1, max_length=100, description="Produce variety")
    grade: str = Field(..., min_length=1, max_length=100, description="Produce quality/size grade (e.g. Full, Mini, Seed)")
    quantity: Decimal = Field(..., gt=0, decimal_places=2, description="Physical produce container count")
    unit: CapacityUnit = Field(default=CapacityUnit.BAGS, description="Produce capacity unit")
    storage_slot_id: uuid.UUID = Field(..., description="Target storage slot for putaway")
    booking_allocation_id: Optional[uuid.UUID] = Field(None, description="Optional booking allocation being fulfilled")
    remarks: Optional[str] = Field(None, max_length=500, description="Optional tally or quality notes")

    @field_validator("commodity", "variety", "grade", "remarks")
    @classmethod
    def clean_strings(cls, v: Optional[str]) -> Optional[str]:
        if v is not None:
            s = v.strip()
            return s if s else None
        return None


class GoodsReceiptLineResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    goods_receipt_id: uuid.UUID
    storage_slot_id: Optional[uuid.UUID] = None
    booking_allocation_id: Optional[uuid.UUID] = None
    commodity: str
    variety: str
    grade: str
    quantity: Decimal
    unit: CapacityUnit
    remarks: Optional[str] = None
    created_at: datetime


class GoodsReceiptCreate(BaseModel):
    customer_id: uuid.UUID = Field(..., description="Delivering customer ID")
    warehouse_id: uuid.UUID = Field(..., description="Destination warehouse facility ID")
    booking_id: Optional[uuid.UUID] = Field(None, description="Optional booking reference ID being fulfilled")
    vehicle_number: str = Field(..., min_length=1, max_length=50, description="Transport vehicle registration number")
    driver_name: Optional[str] = Field(None, max_length=100, description="Optional driver name")
    weighbridge_slip_number: Optional[str] = Field(None, max_length=50, description="Physical weighbridge slip reference")
    gross_weight: Decimal = Field(..., ge=0, decimal_places=2, description="Vehicle gross weight at entry")
    tare_weight: Decimal = Field(..., ge=0, decimal_places=2, description="Vehicle empty/tare weight at exit")
    weight_unit: str = Field(default="KG", min_length=1, max_length=20, description="Weighbridge weight measurement unit")
    notes: Optional[str] = Field(None, description="Operational dock receiving notes")
    received_at: Optional[datetime] = Field(None, description="Physical arrival timestamp in UTC")
    lines: List[GoodsReceiptLineCreate] = Field(..., min_length=1, description="One or more commodity tally lines")

    @field_validator("vehicle_number", "driver_name", "weighbridge_slip_number", "weight_unit", "notes")
    @classmethod
    def clean_strings(cls, v: Optional[str]) -> Optional[str]:
        if v is not None:
            s = v.strip()
            return s if s else None
        return None

    @model_validator(mode="after")
    def validate_weights(self) -> "GoodsReceiptCreate":
        if self.gross_weight < self.tare_weight:
            raise ValueError(
                f"Gross weight ({self.gross_weight}) must be greater than or equal to tare weight ({self.tare_weight})."
            )
        return self


class GoodsReceiptUpdate(BaseModel):
    vehicle_number: Optional[str] = Field(None, min_length=1, max_length=50)
    driver_name: Optional[str] = Field(None, max_length=100)
    weighbridge_slip_number: Optional[str] = Field(None, max_length=50)
    gross_weight: Optional[Decimal] = Field(None, ge=0, decimal_places=2)
    tare_weight: Optional[Decimal] = Field(None, ge=0, decimal_places=2)
    notes: Optional[str] = None
    lines: Optional[List[GoodsReceiptLineCreate]] = Field(None, min_length=1)

    @field_validator("vehicle_number", "driver_name", "weighbridge_slip_number", "notes")
    @classmethod
    def clean_strings(cls, v: Optional[str]) -> Optional[str]:
        if v is not None:
            s = v.strip()
            return s if s else None
        return None


class GoodsReceiptResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    customer_id: uuid.UUID
    warehouse_id: Optional[uuid.UUID] = None
    booking_id: Optional[uuid.UUID] = None
    created_by_user_id: uuid.UUID
    approved_by_user_id: Optional[uuid.UUID] = None
    grn_number: str
    vehicle_number: str
    driver_name: Optional[str] = None
    weighbridge_slip_number: Optional[str] = None
    gross_weight: Decimal
    tare_weight: Decimal
    net_weight: Decimal
    weight_unit: str
    status: GoodsReceiptStatus
    notes: Optional[str] = None
    received_at: datetime
    approved_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
    lines: List[GoodsReceiptLineResponse] = []


class GoodsReceiptListResponse(BaseModel):
    items: List[GoodsReceiptResponse]
    total: int
    limit: int
    offset: int
