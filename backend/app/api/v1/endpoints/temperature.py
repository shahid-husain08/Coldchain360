import uuid
from typing import Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_roles, get_db
from app.models.enums import (
    UserRole,
    TemperatureCondition,
    TemperatureAlertStatus,
)
from app.models.organization import User
from app.schemas.temperature import (
    MonitoringLocationCreate,
    MonitoringLocationUpdate,
    MonitoringLocationResponse,
    MonitoringLocationListResponse,
    TemperatureReadingCreate,
    TemperatureReadingResponse,
    TemperatureReadingListResponse,
    TemperatureAlertResponse,
    TemperatureAlertListResponse,
    TemperatureAlertResolveRequest,
    TemperatureOverviewResponse,
)
from app.services import temperature_service

router = APIRouter()

READ_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER, UserRole.STAFF)
STAFF_OP_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER, UserRole.STAFF)
MANAGER_ROLES = require_roles(UserRole.OWNER, UserRole.WAREHOUSE_MANAGER)


# ============================================================================
# Overview KPI & Monitoring Summary
# ============================================================================

@router.get(
    "/overview",
    response_model=TemperatureOverviewResponse,
    summary="Get temperature overview metrics",
    description="Retrieve operational KPI summary including active monitoring points, open alerts, and readings count.",
)
async def get_temperature_overview_endpoint(
    current_user: User = Depends(READ_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Retrieve operational temperature summary metrics."""
    return await temperature_service.get_temperature_overview(db, current_user.organization_id)


# ============================================================================
# Monitoring Location Configuration
# ============================================================================

@router.get(
    "/locations",
    response_model=MonitoringLocationListResponse,
    summary="List temperature monitoring locations",
    description="Retrieve paginated list of monitoring locations filterable by warehouse and active status.",
)
async def list_monitoring_locations_endpoint(
    warehouse_id: Optional[uuid.UUID] = Query(None, description="Filter by warehouse ID"),
    is_active: Optional[bool] = Query(None, description="Filter by active status"),
    limit: int = Query(50, ge=1, le=200, description="Items per page"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
    current_user: User = Depends(READ_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """List monitoring locations."""
    return await temperature_service.get_monitoring_locations(
        db,
        current_user.organization_id,
        warehouse_id=warehouse_id,
        is_active=is_active,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/locations",
    response_model=MonitoringLocationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create monitoring location",
    description="Configure a new physical temperature monitoring point or sensor zone (Manager/Owner only).",
)
async def create_monitoring_location_endpoint(
    payload: MonitoringLocationCreate,
    current_user: User = Depends(MANAGER_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Create a new monitoring location."""
    return await temperature_service.create_monitoring_location(
        db,
        current_user.organization_id,
        payload,
    )


@router.put(
    "/locations/{location_id}",
    response_model=MonitoringLocationResponse,
    summary="Update monitoring location configuration",
    description="Update temperature thresholds, unit, name, or active status (Manager/Owner only).",
)
async def update_monitoring_location_endpoint(
    location_id: uuid.UUID,
    payload: MonitoringLocationUpdate,
    current_user: User = Depends(MANAGER_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Update monitoring location configuration."""
    return await temperature_service.update_monitoring_location(
        db,
        current_user.organization_id,
        location_id,
        payload,
    )


# ============================================================================
# Manual Temperature Readings
# ============================================================================

@router.get(
    "/readings",
    response_model=TemperatureReadingListResponse,
    summary="List temperature readings",
    description="Retrieve historical temperature readings log with location, threshold snapshots, and operator details.",
)
async def list_temperature_readings_endpoint(
    location_id: Optional[uuid.UUID] = Query(None, description="Filter by monitoring location ID"),
    warehouse_id: Optional[uuid.UUID] = Query(None, description="Filter by warehouse ID"),
    condition: Optional[TemperatureCondition] = Query(None, description="Filter by condition (NORMAL, BELOW_MINIMUM, ABOVE_MAXIMUM)"),
    limit: int = Query(50, ge=1, le=200, description="Items per page"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
    current_user: User = Depends(READ_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """List historical temperature readings."""
    return await temperature_service.get_temperature_readings(
        db,
        current_user.organization_id,
        location_id=location_id,
        warehouse_id=warehouse_id,
        condition=condition,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/readings",
    response_model=TemperatureReadingResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record manual temperature reading",
    description="Record an authoritative manual temperature reading for a location. Automatically manages alert lifecycle.",
)
async def record_temperature_reading_endpoint(
    payload: TemperatureReadingCreate,
    current_user: User = Depends(STAFF_OP_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Record manual temperature reading."""
    return await temperature_service.record_temperature_reading(
        db,
        current_user.organization_id,
        current_user.id,
        payload,
    )


# ============================================================================
# Temperature Alerts & Lifecycle
# ============================================================================

@router.get(
    "/alerts",
    response_model=TemperatureAlertListResponse,
    summary="List temperature alerts",
    description="Retrieve temperature alerts log filterable by location, warehouse, and status (OPEN, ACKNOWLEDGED, RESOLVED).",
)
async def list_temperature_alerts_endpoint(
    location_id: Optional[uuid.UUID] = Query(None, description="Filter by monitoring location ID"),
    warehouse_id: Optional[uuid.UUID] = Query(None, description="Filter by warehouse ID"),
    status: Optional[TemperatureAlertStatus] = Query(None, description="Filter by alert status"),
    limit: int = Query(50, ge=1, le=200, description="Items per page"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
    current_user: User = Depends(READ_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """List temperature alerts."""
    return await temperature_service.get_temperature_alerts(
        db,
        current_user.organization_id,
        location_id=location_id,
        warehouse_id=warehouse_id,
        status_filter=status,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/alerts/{alert_id}/acknowledge",
    response_model=TemperatureAlertResponse,
    summary="Acknowledge temperature alert",
    description="Mark an open temperature alert as acknowledged by the operator.",
)
async def acknowledge_temperature_alert_endpoint(
    alert_id: uuid.UUID,
    current_user: User = Depends(STAFF_OP_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Acknowledge a temperature alert."""
    return await temperature_service.acknowledge_alert(
        db,
        current_user.organization_id,
        current_user.id,
        alert_id,
    )


@router.post(
    "/alerts/{alert_id}/resolve",
    response_model=TemperatureAlertResponse,
    summary="Resolve temperature alert",
    description="Resolve a temperature alert with mandatory corrective action notes (Manager/Owner only).",
)
async def resolve_temperature_alert_endpoint(
    alert_id: uuid.UUID,
    payload: TemperatureAlertResolveRequest,
    current_user: User = Depends(MANAGER_ROLES),
    db: AsyncSession = Depends(get_db),
):
    """Resolve a temperature alert."""
    return await temperature_service.resolve_alert(
        db,
        current_user.organization_id,
        current_user.id,
        alert_id,
        payload.resolution_notes,
    )

