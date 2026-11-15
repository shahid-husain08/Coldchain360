import uuid
from decimal import Decimal
from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, ConfigDict, Field
from app.models.enums import (
    TemperatureUnit,
    TemperatureCondition,
    TemperatureAlertStatus,
    TemperatureAlertSeverity,
)


class MonitoringLocationCreate(BaseModel):
    warehouse_id: uuid.UUID
    chamber_id: Optional[uuid.UUID] = None
    name: str = Field(..., min_length=2, max_length=100)
    code: str = Field(..., min_length=2, max_length=50)
    min_temperature: Decimal = Field(..., description="Minimum acceptable temperature threshold")
    max_temperature: Decimal = Field(..., description="Maximum acceptable temperature threshold")
    unit: TemperatureUnit = Field(default=TemperatureUnit.CELSIUS)
    description: Optional[str] = None


class MonitoringLocationUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=100)
    min_temperature: Optional[Decimal] = None
    max_temperature: Optional[Decimal] = None
    unit: Optional[TemperatureUnit] = None
    is_active: Optional[bool] = None
    description: Optional[str] = None


class MonitoringLocationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    warehouse_id: uuid.UUID
    warehouse_name: Optional[str] = None
    warehouse_code: Optional[str] = None
    chamber_id: Optional[uuid.UUID] = None
    chamber_name: Optional[str] = None
    name: str
    code: str
    min_temperature: Decimal
    max_temperature: Decimal
    unit: TemperatureUnit
    is_active: bool
    description: Optional[str] = None
    last_reading_value: Optional[Decimal] = None
    last_reading_at: Optional[datetime] = None
    last_condition: Optional[TemperatureCondition] = None
    created_at: datetime
    updated_at: datetime


class MonitoringLocationListResponse(BaseModel):
    items: List[MonitoringLocationResponse]
    total: int
    limit: int
    offset: int


class TemperatureReadingCreate(BaseModel):
    monitoring_location_id: uuid.UUID
    temperature: Decimal = Field(..., description="Observed temperature reading")
    recorded_at: Optional[datetime] = Field(
        None, description="Optional observation timestamp (defaults to current server UTC)"
    )
    remarks: Optional[str] = Field(None, description="Optional operator remarks or notes")


class TemperatureReadingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    monitoring_location_id: uuid.UUID
    location_name: Optional[str] = None
    location_code: Optional[str] = None
    warehouse_id: uuid.UUID
    warehouse_name: Optional[str] = None
    chamber_id: Optional[uuid.UUID] = None
    chamber_name: Optional[str] = None
    temperature: Decimal
    unit: TemperatureUnit
    condition: TemperatureCondition
    min_threshold_snapshot: Decimal
    max_threshold_snapshot: Decimal
    recorded_at: datetime
    recorded_by_user_id: uuid.UUID
    recorded_by_user_name: Optional[str] = None
    remarks: Optional[str] = None
    created_at: datetime


class TemperatureReadingListResponse(BaseModel):
    items: List[TemperatureReadingResponse]
    total: int
    limit: int
    offset: int


class TemperatureAlertResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    monitoring_location_id: uuid.UUID
    location_name: Optional[str] = None
    location_code: Optional[str] = None
    warehouse_id: uuid.UUID
    warehouse_name: Optional[str] = None
    chamber_id: Optional[uuid.UUID] = None
    chamber_name: Optional[str] = None
    condition: TemperatureCondition
    severity: TemperatureAlertSeverity
    status: TemperatureAlertStatus
    initial_reading_id: uuid.UUID
    latest_reading_id: uuid.UUID
    trigger_temperature: Decimal
    latest_temperature: Decimal
    min_threshold: Decimal
    max_threshold: Decimal
    unit: TemperatureUnit
    occurrences_count: int
    triggered_at: datetime
    last_observed_at: datetime
    acknowledged_at: Optional[datetime] = None
    acknowledged_by_user_id: Optional[uuid.UUID] = None
    acknowledged_by_user_name: Optional[str] = None
    resolved_at: Optional[datetime] = None
    resolved_by_user_id: Optional[uuid.UUID] = None
    resolved_by_user_name: Optional[str] = None
    resolution_notes: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class TemperatureAlertListResponse(BaseModel):
    items: List[TemperatureAlertResponse]
    total: int
    limit: int
    offset: int


class TemperatureAlertResolveRequest(BaseModel):
    resolution_notes: str = Field(..., min_length=3, description="Mandatory notes on how the alert was resolved")


class TemperatureOverviewResponse(BaseModel):
    total_locations: int
    active_locations: int
    normal_locations: int
    abnormal_locations: int
    open_alerts_count: int
    acknowledged_alerts_count: int
    total_readings_today: int
    latest_reading_at: Optional[datetime] = None

