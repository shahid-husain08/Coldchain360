import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator
from app.models.enums import BookingStatus, CapacityUnit


class BookingAllocationItem(BaseModel):
    storage_slot_id: uuid.UUID = Field(..., description="Target physical storage slot ID")
    reserved_quantity: Decimal = Field(..., gt=0, decimal_places=2, description="Quantity reserved in this slot")


class BookingAllocationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    booking_id: uuid.UUID
    storage_slot_id: uuid.UUID
    reserved_quantity: Decimal
    capacity_unit: CapacityUnit
    created_at: datetime


class BookingCreate(BaseModel):
    customer_id: uuid.UUID = Field(..., description="Customer placing the booking")
    warehouse_id: uuid.UUID = Field(..., description="Target cold storage warehouse facility")
    commodity: str = Field(..., min_length=1, max_length=100, description="Agricultural commodity (e.g. Potato)")
    variety: Optional[str] = Field(None, max_length=100, description="Variety or quality grade (e.g. Kufri Jyoti)")
    requested_quantity: Decimal = Field(..., gt=0, decimal_places=2, description="Total requested storage quantity")
    capacity_unit: CapacityUnit = Field(default=CapacityUnit.BAGS, description="Capacity measurement unit")
    expected_arrival_date: date = Field(..., description="Anticipated date of produce gate-in")
    expires_at: Optional[datetime] = Field(None, description="Optional reservation expiration timestamp in UTC")
    notes: Optional[str] = Field(None, description="Operational notes or special temperature handling preferences")
    preferred_slot_id: Optional[uuid.UUID] = Field(None, description="Optional primary preferred slot ID")
    allocations: Optional[List[BookingAllocationItem]] = Field(
        None,
        description="Explicit breakdown of reserved capacity across one or more storage slots"
    )

    @field_validator("commodity", "variety")
    @classmethod
    def strip_strings(cls, v: Optional[str]) -> Optional[str]:
        if v is not None:
            stripped = v.strip()
            return stripped if stripped else None
        return None


class BookingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    booking_number: str
    customer_id: uuid.UUID
    warehouse_id: Optional[uuid.UUID] = None
    preferred_slot_id: Optional[uuid.UUID] = None
    created_by_user_id: Optional[uuid.UUID] = None
    booking_date: date
    expected_arrival_date: date
    expires_at: Optional[datetime] = None
    commodity: str
    variety: Optional[str] = None
    requested_quantity: Decimal
    capacity_unit: CapacityUnit
    status: BookingStatus
    notes: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    allocations: List[BookingAllocationResponse] = Field(default_factory=list)


class BookingListResponse(BaseModel):
    items: List[BookingResponse]
    total: int
    limit: int
    offset: int

