import uuid
from decimal import Decimal
from datetime import datetime
from typing import Optional, TYPE_CHECKING
from sqlalchemy import (
    String,
    Boolean,
    Text,
    Integer,
    Numeric,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    UniqueConstraint,
    CheckConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base, TimestampMixin
from app.models.enums import (
    TemperatureUnit,
    TemperatureCondition,
    TemperatureAlertStatus,
    TemperatureAlertSeverity,
)

if TYPE_CHECKING:
    from app.models.organization import Organization, User
    from app.models.warehouse import Warehouse, Chamber


class TemperatureMonitoringLocation(Base, TimestampMixin):
    """
    Physical monitoring point or sensor zone in a cold storage facility.
    Bound to a warehouse and optionally to a specific refrigerated chamber.
    """
    __tablename__ = "temperature_monitoring_locations"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("warehouses.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    chamber_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("chambers.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    code: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    min_temperature: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    max_temperature: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    unit: Mapped[TemperatureUnit] = mapped_column(
        Enum(TemperatureUnit, native_enum=False),
        default=TemperatureUnit.CELSIUS,
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Denormalized latest condition snapshots for rapid querying
    last_reading_value: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2), nullable=True)
    last_reading_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_condition: Mapped[Optional[TemperatureCondition]] = mapped_column(
        Enum(TemperatureCondition, native_enum=False),
        nullable=True,
    )

    # Relationships
    organization: Mapped["Organization"] = relationship("Organization")
    warehouse: Mapped["Warehouse"] = relationship("Warehouse", foreign_keys=[warehouse_id])
    chamber: Mapped[Optional["Chamber"]] = relationship("Chamber", foreign_keys=[chamber_id])

    __table_args__ = (
        UniqueConstraint("organization_id", "code", name="uq_temp_loc_org_code"),
        CheckConstraint("min_temperature <= max_temperature", name="chk_temp_loc_min_le_max"),
        ForeignKeyConstraint(
            ["organization_id", "warehouse_id"],
            ["warehouses.organization_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_temp_loc_org_warehouse",
        ),
    )

    def __repr__(self) -> str:
        return f"<TemperatureMonitoringLocation {self.name} [{self.code}] ({self.min_temperature}° to {self.max_temperature} {self.unit.value})>"


class TemperatureReading(Base, TimestampMixin):
    """
    Immutable log of physical temperature readings recorded manually by warehouse operators.
    Snapshots the configured thresholds at the time the observation occurred.
    """
    __tablename__ = "temperature_readings"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    monitoring_location_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("temperature_monitoring_locations.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        nullable=False,
        index=True,
    )
    chamber_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("chambers.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    temperature: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    unit: Mapped[TemperatureUnit] = mapped_column(
        Enum(TemperatureUnit, native_enum=False),
        nullable=False,
    )
    condition: Mapped[TemperatureCondition] = mapped_column(
        Enum(TemperatureCondition, native_enum=False),
        nullable=False,
        index=True,
    )
    min_threshold_snapshot: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    max_threshold_snapshot: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    recorded_by_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    remarks: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Relationships
    monitoring_location: Mapped["TemperatureMonitoringLocation"] = relationship("TemperatureMonitoringLocation")
    recorded_by_user: Mapped["User"] = relationship("User")

    def __repr__(self) -> str:
        return f"<TemperatureReading {self.temperature} {self.unit.value} [{self.condition.value}] at {self.recorded_at}>"


class TemperatureAlert(Base, TimestampMixin):
    """
    Operational alert triggered when a temperature reading exceeds acceptable thresholds.
    Implements a strict lifecycle (OPEN -> ACKNOWLEDGED -> RESOLVED) and groups repeated abnormal readings.
    """
    __tablename__ = "temperature_alerts"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    monitoring_location_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("temperature_monitoring_locations.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        nullable=False,
        index=True,
    )
    chamber_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("chambers.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    condition: Mapped[TemperatureCondition] = mapped_column(
        Enum(TemperatureCondition, native_enum=False),
        nullable=False,
    )
    severity: Mapped[TemperatureAlertSeverity] = mapped_column(
        Enum(TemperatureAlertSeverity, native_enum=False),
        default=TemperatureAlertSeverity.WARNING,
        nullable=False,
    )
    status: Mapped[TemperatureAlertStatus] = mapped_column(
        Enum(TemperatureAlertStatus, native_enum=False),
        default=TemperatureAlertStatus.OPEN,
        nullable=False,
        index=True,
    )
    initial_reading_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("temperature_readings.id", ondelete="RESTRICT"),
        nullable=False,
    )
    latest_reading_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("temperature_readings.id", ondelete="RESTRICT"),
        nullable=False,
    )
    trigger_temperature: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    latest_temperature: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    min_threshold: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    max_threshold: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    unit: Mapped[TemperatureUnit] = mapped_column(
        Enum(TemperatureUnit, native_enum=False),
        nullable=False,
    )
    occurrences_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    triggered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    # Resolution & Acknowledgement
    acknowledged_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    acknowledged_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    resolution_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Relationships
    monitoring_location: Mapped["TemperatureMonitoringLocation"] = relationship("TemperatureMonitoringLocation")
    acknowledged_by_user: Mapped[Optional["User"]] = relationship("User", foreign_keys=[acknowledged_by_user_id])
    resolved_by_user: Mapped[Optional["User"]] = relationship("User", foreign_keys=[resolved_by_user_id])

    def __repr__(self) -> str:
        return f"<TemperatureAlert {self.status.value} [{self.condition.value}] on {self.monitoring_location_id} (Latest: {self.latest_temperature} {self.unit.value})>"
