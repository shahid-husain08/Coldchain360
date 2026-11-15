import uuid
from decimal import Decimal
from datetime import datetime, timezone, timedelta
from typing import Optional, List
from fastapi import HTTPException, status
from sqlalchemy import select, func, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.organization import User
from app.models.warehouse import Warehouse, Chamber
from app.models.temperature import (
    TemperatureMonitoringLocation,
    TemperatureReading,
    TemperatureAlert,
)
from app.models.enums import (
    TemperatureCondition,
    TemperatureAlertStatus,
    TemperatureAlertSeverity,
)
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
    TemperatureOverviewResponse,
)


async def get_monitoring_locations(
    db: AsyncSession,
    org_id: uuid.UUID,
    warehouse_id: Optional[uuid.UUID] = None,
    is_active: Optional[bool] = None,
    limit: int = 50,
    offset: int = 0,
) -> MonitoringLocationListResponse:
    """List temperature monitoring locations with warehouse and chamber details."""
    query = (
        select(
            TemperatureMonitoringLocation,
            Warehouse.name.label("warehouse_name"),
            Warehouse.code.label("warehouse_code"),
            Chamber.name.label("chamber_name"),
        )
        .join(Warehouse, Warehouse.id == TemperatureMonitoringLocation.warehouse_id)
        .outerjoin(Chamber, Chamber.id == TemperatureMonitoringLocation.chamber_id)
        .where(TemperatureMonitoringLocation.organization_id == org_id)
    )

    count_query = select(func.count()).select_from(TemperatureMonitoringLocation).where(
        TemperatureMonitoringLocation.organization_id == org_id
    )

    if warehouse_id:
        query = query.where(TemperatureMonitoringLocation.warehouse_id == warehouse_id)
        count_query = count_query.where(TemperatureMonitoringLocation.warehouse_id == warehouse_id)

    if is_active is not None:
        query = query.where(TemperatureMonitoringLocation.is_active == is_active)
        count_query = count_query.where(TemperatureMonitoringLocation.is_active == is_active)

    total = (await db.execute(count_query)).scalar() or 0
    query = query.order_by(TemperatureMonitoringLocation.name.asc()).limit(limit).offset(offset)
    results = (await db.execute(query)).all()

    items: List[MonitoringLocationResponse] = []
    for loc, wh_name, wh_code, ch_name in results:
        items.append(
            MonitoringLocationResponse(
                id=loc.id,
                organization_id=loc.organization_id,
                warehouse_id=loc.warehouse_id,
                warehouse_name=wh_name,
                warehouse_code=wh_code,
                chamber_id=loc.chamber_id,
                chamber_name=ch_name,
                name=loc.name,
                code=loc.code,
                min_temperature=loc.min_temperature,
                max_temperature=loc.max_temperature,
                unit=loc.unit,
                is_active=loc.is_active,
                description=loc.description,
                last_reading_value=loc.last_reading_value,
                last_reading_at=loc.last_reading_at,
                last_condition=loc.last_condition,
                created_at=loc.created_at,
                updated_at=loc.updated_at,
            )
        )

    return MonitoringLocationListResponse(items=items, total=total, limit=limit, offset=offset)


async def create_monitoring_location(
    db: AsyncSession,
    org_id: uuid.UUID,
    payload: MonitoringLocationCreate,
) -> MonitoringLocationResponse:
    """Create a new temperature monitoring location."""
    # 1. Validate min <= max
    if payload.min_temperature > payload.max_temperature:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Minimum temperature threshold cannot exceed maximum temperature threshold.",
        )

    # 2. Validate warehouse belongs to organization
    wh = (
        await db.execute(
            select(Warehouse).where(
                Warehouse.id == payload.warehouse_id,
                Warehouse.organization_id == org_id,
            )
        )
    ).scalar_one_or_none()
    if not wh:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Referenced warehouse not found in organization.",
        )

    # 3. Validate chamber if provided
    ch_name: Optional[str] = None
    if payload.chamber_id:
        ch = (
            await db.execute(
                select(Chamber).where(
                    Chamber.id == payload.chamber_id,
                    Chamber.organization_id == org_id,
                    Chamber.warehouse_id == payload.warehouse_id,
                )
            )
        ).scalar_one_or_none()
        if not ch:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Referenced chamber not found or does not belong to specified warehouse.",
            )
        ch_name = ch.name

    # 4. Check unique code per organization
    existing_code = (
        await db.execute(
            select(TemperatureMonitoringLocation).where(
                TemperatureMonitoringLocation.organization_id == org_id,
                TemperatureMonitoringLocation.code == payload.code.strip(),
            )
        )
    ).scalar_one_or_none()
    if existing_code:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Monitoring location with code '{payload.code.strip()}' already exists.",
        )

    loc = TemperatureMonitoringLocation(
        organization_id=org_id,
        warehouse_id=payload.warehouse_id,
        chamber_id=payload.chamber_id,
        name=payload.name.strip(),
        code=payload.code.strip(),
        min_temperature=payload.min_temperature,
        max_temperature=payload.max_temperature,
        unit=payload.unit,
        description=payload.description.strip() if payload.description else None,
        is_active=True,
    )
    db.add(loc)
    await db.commit()
    await db.refresh(loc)

    return MonitoringLocationResponse(
        id=loc.id,
        organization_id=loc.organization_id,
        warehouse_id=loc.warehouse_id,
        warehouse_name=wh.name,
        warehouse_code=wh.code,
        chamber_id=loc.chamber_id,
        chamber_name=ch_name,
        name=loc.name,
        code=loc.code,
        min_temperature=loc.min_temperature,
        max_temperature=loc.max_temperature,
        unit=loc.unit,
        is_active=loc.is_active,
        description=loc.description,
        last_reading_value=loc.last_reading_value,
        last_reading_at=loc.last_reading_at,
        last_condition=loc.last_condition,
        created_at=loc.created_at,
        updated_at=loc.updated_at,
    )


async def update_monitoring_location(
    db: AsyncSession,
    org_id: uuid.UUID,
    location_id: uuid.UUID,
    payload: MonitoringLocationUpdate,
) -> MonitoringLocationResponse:
    """Update temperature monitoring location configuration."""
    query = (
        select(
            TemperatureMonitoringLocation,
            Warehouse.name.label("warehouse_name"),
            Warehouse.code.label("warehouse_code"),
            Chamber.name.label("chamber_name"),
        )
        .join(Warehouse, Warehouse.id == TemperatureMonitoringLocation.warehouse_id)
        .outerjoin(Chamber, Chamber.id == TemperatureMonitoringLocation.chamber_id)
        .where(
            TemperatureMonitoringLocation.id == location_id,
            TemperatureMonitoringLocation.organization_id == org_id,
        )
    )
    res = (await db.execute(query)).first()
    if not res:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Monitoring location not found.",
        )

    loc, wh_name, wh_code, ch_name = res

    # Validate min <= max if either updated
    new_min = payload.min_temperature if payload.min_temperature is not None else loc.min_temperature
    new_max = payload.max_temperature if payload.max_temperature is not None else loc.max_temperature
    if new_min > new_max:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Minimum temperature threshold cannot exceed maximum temperature threshold.",
        )

    if payload.name is not None:
        loc.name = payload.name.strip()
    if payload.min_temperature is not None:
        loc.min_temperature = payload.min_temperature
    if payload.max_temperature is not None:
        loc.max_temperature = payload.max_temperature
    if payload.unit is not None:
        loc.unit = payload.unit
    if payload.is_active is not None:
        loc.is_active = payload.is_active
    if payload.description is not None:
        loc.description = payload.description.strip() if payload.description else None

    await db.commit()
    await db.refresh(loc)

    return MonitoringLocationResponse(
        id=loc.id,
        organization_id=loc.organization_id,
        warehouse_id=loc.warehouse_id,
        warehouse_name=wh_name,
        warehouse_code=wh_code,
        chamber_id=loc.chamber_id,
        chamber_name=ch_name,
        name=loc.name,
        code=loc.code,
        min_temperature=loc.min_temperature,
        max_temperature=loc.max_temperature,
        unit=loc.unit,
        is_active=loc.is_active,
        description=loc.description,
        last_reading_value=loc.last_reading_value,
        last_reading_at=loc.last_reading_at,
        last_condition=loc.last_condition,
        created_at=loc.created_at,
        updated_at=loc.updated_at,
    )


async def record_temperature_reading(
    db: AsyncSession,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: TemperatureReadingCreate,
) -> TemperatureReadingResponse:
    """
    Record an authoritative manual temperature reading.
    Evaluates condition, updates location snapshot, and manages the alert lifecycle.
    """
    loc = (
        await db.execute(
            select(TemperatureMonitoringLocation).where(
                TemperatureMonitoringLocation.id == payload.monitoring_location_id,
                TemperatureMonitoringLocation.organization_id == org_id,
            )
        )
    ).scalar_one_or_none()
    if not loc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Monitoring location not found.",
        )

    if not loc.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot record temperature for an inactive monitoring location.",
        )

    # 1. Condition evaluation (boundary equal to min or max is NORMAL)
    obs_temp = payload.temperature
    if obs_temp < loc.min_temperature:
        condition = TemperatureCondition.BELOW_MINIMUM
    elif obs_temp > loc.max_temperature:
        condition = TemperatureCondition.ABOVE_MAXIMUM
    else:
        condition = TemperatureCondition.NORMAL

    obs_time = payload.recorded_at or datetime.now(timezone.utc)

    # 2. Insert Temperature Reading
    reading = TemperatureReading(
        organization_id=org_id,
        monitoring_location_id=loc.id,
        warehouse_id=loc.warehouse_id,
        chamber_id=loc.chamber_id,
        temperature=obs_temp,
        unit=loc.unit,
        condition=condition,
        min_threshold_snapshot=loc.min_temperature,
        max_threshold_snapshot=loc.max_temperature,
        recorded_at=obs_time,
        recorded_by_user_id=user_id,
        remarks=payload.remarks.strip() if payload.remarks else None,
    )
    db.add(reading)
    await db.flush()

    # 3. Update location last reading snapshot
    loc.last_reading_value = obs_temp
    loc.last_reading_at = obs_time
    loc.last_condition = condition

    # 4. Alert Lifecycle Management
    if condition != TemperatureCondition.NORMAL:
        # Check if an active alert already exists for this location
        active_alert_query = (
            select(TemperatureAlert)
            .where(
                TemperatureAlert.organization_id == org_id,
                TemperatureAlert.monitoring_location_id == loc.id,
                TemperatureAlert.status.in_(
                    [TemperatureAlertStatus.OPEN, TemperatureAlertStatus.ACKNOWLEDGED]
                ),
            )
            .order_by(TemperatureAlert.triggered_at.desc())
        )
        existing_alert = (await db.execute(active_alert_query)).scalars().first()

        if existing_alert:
            # Update existing alert (deduplication)
            existing_alert.latest_reading_id = reading.id
            existing_alert.latest_temperature = obs_temp
            existing_alert.occurrences_count += 1
            existing_alert.last_observed_at = obs_time
            # Escalate severity if deviation expands significantly
            delta = abs(obs_temp - (loc.min_temperature if condition == TemperatureCondition.BELOW_MINIMUM else loc.max_temperature))
            if delta >= Decimal("3.00"):
                existing_alert.severity = TemperatureAlertSeverity.CRITICAL
        else:
            # Create new open alert
            delta = abs(obs_temp - (loc.min_temperature if condition == TemperatureCondition.BELOW_MINIMUM else loc.max_temperature))
            severity = TemperatureAlertSeverity.CRITICAL if delta >= Decimal("3.00") else TemperatureAlertSeverity.WARNING

            new_alert = TemperatureAlert(
                organization_id=org_id,
                monitoring_location_id=loc.id,
                warehouse_id=loc.warehouse_id,
                chamber_id=loc.chamber_id,
                condition=condition,
                severity=severity,
                status=TemperatureAlertStatus.OPEN,
                initial_reading_id=reading.id,
                latest_reading_id=reading.id,
                trigger_temperature=obs_temp,
                latest_temperature=obs_temp,
                min_threshold=loc.min_temperature,
                max_threshold=loc.max_temperature,
                unit=loc.unit,
                occurrences_count=1,
                triggered_at=obs_time,
                last_observed_at=obs_time,
            )
            db.add(new_alert)

    elif condition == TemperatureCondition.NORMAL:
        # If an active alert exists, auto-resolve it since temperature normalized
        active_alerts_query = (
            select(TemperatureAlert)
            .where(
                TemperatureAlert.organization_id == org_id,
                TemperatureAlert.monitoring_location_id == loc.id,
                TemperatureAlert.status.in_(
                    [TemperatureAlertStatus.OPEN, TemperatureAlertStatus.ACKNOWLEDGED]
                ),
            )
        )
        active_alerts = (await db.execute(active_alerts_query)).scalars().all()
        for alert in active_alerts:
            alert.status = TemperatureAlertStatus.RESOLVED
            alert.resolved_at = obs_time
            alert.resolved_by_user_id = user_id
            alert.resolution_notes = "Auto-resolved: Temperature returned to normal range."

    await db.commit()
    await db.refresh(reading)

    # Fetch names for response
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    wh = (await db.execute(select(Warehouse).where(Warehouse.id == loc.warehouse_id))).scalar_one_or_none()
    ch_name: Optional[str] = None
    if loc.chamber_id:
        ch = (await db.execute(select(Chamber).where(Chamber.id == loc.chamber_id))).scalar_one_or_none()
        ch_name = ch.name if ch else None

    return TemperatureReadingResponse(
        id=reading.id,
        organization_id=reading.organization_id,
        monitoring_location_id=reading.monitoring_location_id,
        location_name=loc.name,
        location_code=loc.code,
        warehouse_id=reading.warehouse_id,
        warehouse_name=wh.name if wh else None,
        chamber_id=reading.chamber_id,
        chamber_name=ch_name,
        temperature=reading.temperature,
        unit=reading.unit,
        condition=reading.condition,
        min_threshold_snapshot=reading.min_threshold_snapshot,
        max_threshold_snapshot=reading.max_threshold_snapshot,
        recorded_at=reading.recorded_at,
        recorded_by_user_id=reading.recorded_by_user_id,
        recorded_by_user_name=user.full_name if user else None,
        remarks=reading.remarks,
        created_at=reading.created_at,
    )


async def get_temperature_readings(
    db: AsyncSession,
    org_id: uuid.UUID,
    location_id: Optional[uuid.UUID] = None,
    warehouse_id: Optional[uuid.UUID] = None,
    condition: Optional[TemperatureCondition] = None,
    limit: int = 50,
    offset: int = 0,
) -> TemperatureReadingListResponse:
    """List historical temperature readings with rich location and operator metadata."""
    query = (
        select(
            TemperatureReading,
            TemperatureMonitoringLocation.name.label("location_name"),
            TemperatureMonitoringLocation.code.label("location_code"),
            Warehouse.name.label("warehouse_name"),
            Chamber.name.label("chamber_name"),
            User.full_name.label("recorded_by_user_name"),
        )
        .join(
            TemperatureMonitoringLocation,
            TemperatureMonitoringLocation.id == TemperatureReading.monitoring_location_id,
        )
        .join(Warehouse, Warehouse.id == TemperatureReading.warehouse_id)
        .outerjoin(Chamber, Chamber.id == TemperatureReading.chamber_id)
        .join(User, User.id == TemperatureReading.recorded_by_user_id)
        .where(TemperatureReading.organization_id == org_id)
    )

    count_query = select(func.count()).select_from(TemperatureReading).where(
        TemperatureReading.organization_id == org_id
    )

    if location_id:
        query = query.where(TemperatureReading.monitoring_location_id == location_id)
        count_query = count_query.where(TemperatureReading.monitoring_location_id == location_id)

    if warehouse_id:
        query = query.where(TemperatureReading.warehouse_id == warehouse_id)
        count_query = count_query.where(TemperatureReading.warehouse_id == warehouse_id)

    if condition:
        query = query.where(TemperatureReading.condition == condition)
        count_query = count_query.where(TemperatureReading.condition == condition)

    total = (await db.execute(count_query)).scalar() or 0
    query = query.order_by(TemperatureReading.recorded_at.desc()).limit(limit).offset(offset)
    results = (await db.execute(query)).all()

    items: List[TemperatureReadingResponse] = []
    for r, loc_name, loc_code, wh_name, ch_name, user_name in results:
        items.append(
            TemperatureReadingResponse(
                id=r.id,
                organization_id=r.organization_id,
                monitoring_location_id=r.monitoring_location_id,
                location_name=loc_name,
                location_code=loc_code,
                warehouse_id=r.warehouse_id,
                warehouse_name=wh_name,
                chamber_id=r.chamber_id,
                chamber_name=ch_name,
                temperature=r.temperature,
                unit=r.unit,
                condition=r.condition,
                min_threshold_snapshot=r.min_threshold_snapshot,
                max_threshold_snapshot=r.max_threshold_snapshot,
                recorded_at=r.recorded_at,
                recorded_by_user_id=r.recorded_by_user_id,
                recorded_by_user_name=user_name,
                remarks=r.remarks,
                created_at=r.created_at,
            )
        )

    return TemperatureReadingListResponse(items=items, total=total, limit=limit, offset=offset)


async def get_temperature_alerts(
    db: AsyncSession,
    org_id: uuid.UUID,
    location_id: Optional[uuid.UUID] = None,
    warehouse_id: Optional[uuid.UUID] = None,
    status_filter: Optional[TemperatureAlertStatus] = None,
    limit: int = 50,
    offset: int = 0,
) -> TemperatureAlertListResponse:
    """List temperature alerts with location, threshold and acknowledgement details."""
    ack_user = User.__table__.alias("ack_user")
    res_user = User.__table__.alias("res_user")

    query = (
        select(
            TemperatureAlert,
            TemperatureMonitoringLocation.name.label("location_name"),
            TemperatureMonitoringLocation.code.label("location_code"),
            Warehouse.name.label("warehouse_name"),
            Chamber.name.label("chamber_name"),
            ack_user.c.full_name.label("ack_user_name"),
            res_user.c.full_name.label("res_user_name"),
        )
        .join(
            TemperatureMonitoringLocation,
            TemperatureMonitoringLocation.id == TemperatureAlert.monitoring_location_id,
        )
        .join(Warehouse, Warehouse.id == TemperatureAlert.warehouse_id)
        .outerjoin(Chamber, Chamber.id == TemperatureAlert.chamber_id)
        .outerjoin(ack_user, ack_user.c.id == TemperatureAlert.acknowledged_by_user_id)
        .outerjoin(res_user, res_user.c.id == TemperatureAlert.resolved_by_user_id)
        .where(TemperatureAlert.organization_id == org_id)
    )

    count_query = select(func.count()).select_from(TemperatureAlert).where(
        TemperatureAlert.organization_id == org_id
    )

    if location_id:
        query = query.where(TemperatureAlert.monitoring_location_id == location_id)
        count_query = count_query.where(TemperatureAlert.monitoring_location_id == location_id)

    if warehouse_id:
        query = query.where(TemperatureAlert.warehouse_id == warehouse_id)
        count_query = count_query.where(TemperatureAlert.warehouse_id == warehouse_id)

    if status_filter:
        query = query.where(TemperatureAlert.status == status_filter)
        count_query = count_query.where(TemperatureAlert.status == status_filter)

    total = (await db.execute(count_query)).scalar() or 0
    query = query.order_by(TemperatureAlert.last_observed_at.desc()).limit(limit).offset(offset)
    results = (await db.execute(query)).all()

    items: List[TemperatureAlertResponse] = []
    for a, loc_name, loc_code, wh_name, ch_name, ack_name, res_name in results:
        items.append(
            TemperatureAlertResponse(
                id=a.id,
                organization_id=a.organization_id,
                monitoring_location_id=a.monitoring_location_id,
                location_name=loc_name,
                location_code=loc_code,
                warehouse_id=a.warehouse_id,
                warehouse_name=wh_name,
                chamber_id=a.chamber_id,
                chamber_name=ch_name,
                condition=a.condition,
                severity=a.severity,
                status=a.status,
                initial_reading_id=a.initial_reading_id,
                latest_reading_id=a.latest_reading_id,
                trigger_temperature=a.trigger_temperature,
                latest_temperature=a.latest_temperature,
                min_threshold=a.min_threshold,
                max_threshold=a.max_threshold,
                unit=a.unit,
                occurrences_count=a.occurrences_count,
                triggered_at=a.triggered_at,
                last_observed_at=a.last_observed_at,
                acknowledged_at=a.acknowledged_at,
                acknowledged_by_user_id=a.acknowledged_by_user_id,
                acknowledged_by_user_name=ack_name,
                resolved_at=a.resolved_at,
                resolved_by_user_id=a.resolved_by_user_id,
                resolved_by_user_name=res_name,
                resolution_notes=a.resolution_notes,
                created_at=a.created_at,
                updated_at=a.updated_at,
            )
        )

    return TemperatureAlertListResponse(items=items, total=total, limit=limit, offset=offset)


async def acknowledge_alert(
    db: AsyncSession,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    alert_id: uuid.UUID,
) -> TemperatureAlertResponse:
    """Acknowledge an open temperature alert."""
    alert = (
        await db.execute(
            select(TemperatureAlert).where(
                TemperatureAlert.id == alert_id,
                TemperatureAlert.organization_id == org_id,
            )
        )
    ).scalar_one_or_none()
    if not alert:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Temperature alert not found.",
        )

    if alert.status != TemperatureAlertStatus.OPEN:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot acknowledge alert in '{alert.status.value}' status.",
        )

    now_utc = datetime.now(timezone.utc)
    alert.status = TemperatureAlertStatus.ACKNOWLEDGED
    alert.acknowledged_at = now_utc
    alert.acknowledged_by_user_id = user_id

    await db.commit()
    await db.refresh(alert)

    # Return refreshed response
    list_res = await get_temperature_alerts(db, org_id, limit=1)
    # Find matching
    for item in list_res.items:
        if item.id == alert_id:
            return item

    # Fallback direct construction
    return TemperatureAlertResponse.model_validate(alert)


async def resolve_alert(
    db: AsyncSession,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    alert_id: uuid.UUID,
    resolution_notes: str,
) -> TemperatureAlertResponse:
    """Resolve an open or acknowledged temperature alert (Manager/Owner only)."""
    alert = (
        await db.execute(
            select(TemperatureAlert).where(
                TemperatureAlert.id == alert_id,
                TemperatureAlert.organization_id == org_id,
            )
        )
    ).scalar_one_or_none()
    if not alert:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Temperature alert not found.",
        )

    if alert.status == TemperatureAlertStatus.RESOLVED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Alert is already resolved.",
        )

    now_utc = datetime.now(timezone.utc)
    alert.status = TemperatureAlertStatus.RESOLVED
    alert.resolved_at = now_utc
    alert.resolved_by_user_id = user_id
    alert.resolution_notes = resolution_notes.strip()

    await db.commit()
    await db.refresh(alert)

    list_res = await get_temperature_alerts(db, org_id, limit=1)
    for item in list_res.items:
        if item.id == alert_id:
            return item

    return TemperatureAlertResponse.model_validate(alert)


async def get_temperature_overview(
    db: AsyncSession,
    org_id: uuid.UUID,
) -> TemperatureOverviewResponse:
    """Retrieve operational KPI summary of temperature condition across facilities."""
    # 1. Total and active locations
    locs = (
        await db.execute(
            select(
                TemperatureMonitoringLocation.is_active,
                TemperatureMonitoringLocation.last_condition,
                TemperatureMonitoringLocation.last_reading_at,
            ).where(TemperatureMonitoringLocation.organization_id == org_id)
        )
    ).all()

    total_locations = len(locs)
    active_locations = sum(1 for l in locs if l.is_active)
    normal_locations = sum(1 for l in locs if l.is_active and l.last_condition == TemperatureCondition.NORMAL)
    abnormal_locations = sum(
        1
        for l in locs
        if l.is_active and l.last_condition in [TemperatureCondition.BELOW_MINIMUM, TemperatureCondition.ABOVE_MAXIMUM]
    )

    # 2. Alerts counts
    open_alerts_count = (
        await db.execute(
            select(func.count()).select_from(TemperatureAlert).where(
                TemperatureAlert.organization_id == org_id,
                TemperatureAlert.status == TemperatureAlertStatus.OPEN,
            )
        )
    ).scalar() or 0

    acknowledged_alerts_count = (
        await db.execute(
            select(func.count()).select_from(TemperatureAlert).where(
                TemperatureAlert.organization_id == org_id,
                TemperatureAlert.status == TemperatureAlertStatus.ACKNOWLEDGED,
            )
        )
    ).scalar() or 0

    # 3. Readings today
    today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    readings_today = (
        await db.execute(
            select(func.count()).select_from(TemperatureReading).where(
                TemperatureReading.organization_id == org_id,
                TemperatureReading.recorded_at >= today_start,
            )
        )
    ).scalar() or 0

    # 4. Latest reading timestamp
    latest_reading_at = (
        await db.execute(
            select(func.max(TemperatureReading.recorded_at)).where(
                TemperatureReading.organization_id == org_id
            )
        )
    ).scalar()

    return TemperatureOverviewResponse(
        total_locations=total_locations,
        active_locations=active_locations,
        normal_locations=normal_locations,
        abnormal_locations=abnormal_locations,
        open_alerts_count=open_alerts_count,
        acknowledged_alerts_count=acknowledged_alerts_count,
        total_readings_today=readings_today,
        latest_reading_at=latest_reading_at,
    )

