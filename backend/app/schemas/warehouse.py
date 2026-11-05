import uuid
from datetime import datetime
from decimal import Decimal
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator
from app.models.enums import CapacityUnit, SlotStatus

MANUAL_ALLOWED_SLOT_STATUSES = {
    SlotStatus.AVAILABLE,
    SlotStatus.MAINTENANCE,
    SlotStatus.INACTIVE,
}


# ============================================================================
# Storage Slot Schemas
# ============================================================================

class StorageSlotBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    code: str = Field(..., min_length=1, max_length=50)
    capacity: Decimal = Field(..., gt=0, decimal_places=2)
    capacity_unit: Optional[CapacityUnit] = None
    status: SlotStatus = SlotStatus.AVAILABLE

    @field_validator("status")
    @classmethod
    def validate_manual_status(cls, v: SlotStatus) -> SlotStatus:
        if v not in MANUAL_ALLOWED_SLOT_STATUSES:
            raise ValueError(
                f"Status '{v.value}' cannot be manually assigned. "
                f"Allowed manual statuses: {[s.value for s in MANUAL_ALLOWED_SLOT_STATUSES]}"
            )
        return v


class StorageSlotCreate(StorageSlotBase):
    pass


class StorageSlotUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    code: Optional[str] = Field(None, min_length=1, max_length=50)
    capacity: Optional[Decimal] = Field(None, gt=0, decimal_places=2)
    capacity_unit: Optional[CapacityUnit] = None
    status: Optional[SlotStatus] = None

    @field_validator("status")
    @classmethod
    def validate_manual_status(cls, v: Optional[SlotStatus]) -> Optional[SlotStatus]:
        if v is not None and v not in MANUAL_ALLOWED_SLOT_STATUSES:
            raise ValueError(
                f"Status '{v.value}' cannot be manually assigned. "
                f"Allowed manual statuses: {[s.value for s in MANUAL_ALLOWED_SLOT_STATUSES]}"
            )
        return v


class StorageSlotResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    floor_id: uuid.UUID
    name: str
    code: str
    capacity: Decimal
    capacity_unit: CapacityUnit
    status: SlotStatus
    created_at: datetime
    updated_at: datetime


# ============================================================================
# Floor Schemas
# ============================================================================

class FloorBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    floor_number: int = Field(..., ge=0)
    capacity: Decimal = Field(..., gt=0, decimal_places=2)
    capacity_unit: Optional[CapacityUnit] = None


class FloorCreate(FloorBase):
    pass


class FloorUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    floor_number: Optional[int] = Field(None, ge=0)
    capacity: Optional[Decimal] = Field(None, gt=0, decimal_places=2)
    capacity_unit: Optional[CapacityUnit] = None


class FloorResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    chamber_id: uuid.UUID
    name: str
    floor_number: int
    capacity: Decimal
    capacity_unit: CapacityUnit
    created_at: datetime
    updated_at: datetime


# ============================================================================
# Chamber Schemas
# ============================================================================

class ChamberBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    code: str = Field(..., min_length=1, max_length=50)
    capacity: Decimal = Field(..., gt=0, decimal_places=2)
    capacity_unit: CapacityUnit = CapacityUnit.BAGS
    status: str = Field(default="ACTIVE", max_length=50)


class ChamberCreate(ChamberBase):
    pass


class ChamberUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    code: Optional[str] = Field(None, min_length=1, max_length=50)
    capacity: Optional[Decimal] = Field(None, gt=0, decimal_places=2)
    capacity_unit: Optional[CapacityUnit] = None
    status: Optional[str] = Field(None, max_length=50)


class ChamberResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    warehouse_id: uuid.UUID
    name: str
    code: str
    capacity: Decimal
    capacity_unit: CapacityUnit
    status: str
    created_at: datetime
    updated_at: datetime


# ============================================================================
# Warehouse Schemas
# ============================================================================

class WarehouseBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    code: str = Field(..., min_length=1, max_length=50)
    address: Optional[str] = None
    is_active: bool = True


class WarehouseCreate(WarehouseBase):
    pass


class WarehouseUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    code: Optional[str] = Field(None, min_length=1, max_length=50)
    address: Optional[str] = None
    is_active: Optional[bool] = None


class WarehouseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    name: str
    code: str
    address: Optional[str]
    is_active: bool
    created_at: datetime
    updated_at: datetime


# ============================================================================
# Warehouse Tree Hierarchy Schemas
# ============================================================================

class StorageSlotTree(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    code: str
    capacity: Decimal
    capacity_unit: CapacityUnit
    status: SlotStatus


class FloorTree(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    floor_number: int
    capacity: Decimal
    capacity_unit: CapacityUnit
    slots: List[StorageSlotTree] = Field(default_factory=list)


class ChamberTree(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    code: str
    capacity: Decimal
    capacity_unit: CapacityUnit
    status: str
    floors: List[FloorTree] = Field(default_factory=list)


class WarehouseTreeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    name: str
    code: str
    address: Optional[str]
    is_active: bool
    chambers: List[ChamberTree] = Field(default_factory=list)

