import uuid
from decimal import Decimal
from typing import List, Optional, TYPE_CHECKING
from sqlalchemy import String, Boolean, Text, Integer, Numeric, Enum, ForeignKey, ForeignKeyConstraint, UniqueConstraint, CheckConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base, TimestampMixin
from app.models.enums import CapacityUnit, SlotStatus

if TYPE_CHECKING:
    from app.models.organization import Organization
    from app.models.inventory import BatchLocation


class Warehouse(Base, TimestampMixin):
    """Warehouse facility owned by an organization."""
    __tablename__ = "warehouses"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # Relationships
    organization: Mapped["Organization"] = relationship("Organization", back_populates="warehouses")
    chambers: Mapped[List["Chamber"]] = relationship(
        "Chamber",
        back_populates="warehouse",
        cascade="all, delete-orphan",
        passive_deletes=True
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "code", name="uq_warehouses_org_code"),
        UniqueConstraint("organization_id", "id", name="uq_warehouses_org_id"),
    )

    def __repr__(self) -> str:
        return f"<Warehouse {self.name} (Code: {self.code})>"


class Chamber(Base, TimestampMixin):
    """Cold storage chamber within a warehouse with defined temperature/atmosphere capacity."""
    __tablename__ = "chambers"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        nullable=False,
        index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    capacity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    capacity_unit: Mapped[CapacityUnit] = mapped_column(
        Enum(CapacityUnit, native_enum=False),
        default=CapacityUnit.BAGS,
        nullable=False
    )
    status: Mapped[str] = mapped_column(String(50), default="ACTIVE", nullable=False)

    # Relationships
    warehouse: Mapped["Warehouse"] = relationship("Warehouse", back_populates="chambers")
    floors: Mapped[List["Floor"]] = relationship(
        "Floor",
        back_populates="chamber",
        cascade="all, delete-orphan",
        passive_deletes=True
    )

    __table_args__ = (
        UniqueConstraint("warehouse_id", "code", name="uq_chambers_warehouse_code"),
        UniqueConstraint("organization_id", "id", name="uq_chambers_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "warehouse_id"],
            ["warehouses.organization_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_chambers_org_warehouse"
        ),
        CheckConstraint("capacity >= 0", name="capacity_positive"),
    )

    def __repr__(self) -> str:
        return f"<Chamber {self.name} (Capacity: {self.capacity} {self.capacity_unit.value})>"


class Floor(Base, TimestampMixin):
    """Vertical floor or deck level inside a cold storage chamber."""
    __tablename__ = "floors"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    chamber_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        nullable=False,
        index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    floor_number: Mapped[int] = mapped_column(Integer, nullable=False)
    capacity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    capacity_unit: Mapped[CapacityUnit] = mapped_column(
        Enum(CapacityUnit, native_enum=False),
        default=CapacityUnit.BAGS,
        nullable=False
    )

    # Relationships
    chamber: Mapped["Chamber"] = relationship("Chamber", back_populates="floors")
    slots: Mapped[List["StorageSlot"]] = relationship(
        "StorageSlot",
        back_populates="floor",
        cascade="all, delete-orphan",
        passive_deletes=True
    )

    __table_args__ = (
        UniqueConstraint("chamber_id", "floor_number", name="uq_floors_chamber_floor_num"),
        UniqueConstraint("organization_id", "id", name="uq_floors_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "chamber_id"],
            ["chambers.organization_id", "chambers.id"],
            ondelete="RESTRICT",
            name="fk_floors_org_chamber"
        ),
        CheckConstraint("capacity >= 0", name="capacity_positive"),
    )

    def __repr__(self) -> str:
        return f"<Floor {self.name} #{self.floor_number} (Chamber: {self.chamber_id})>"


class StorageSlot(Base, TimestampMixin):
    """Individual physical storage bin / rack / location on a floor."""
    __tablename__ = "storage_slots"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    floor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        nullable=False,
        index=True
    )
    code: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    capacity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    capacity_unit: Mapped[CapacityUnit] = mapped_column(
        Enum(CapacityUnit, native_enum=False),
        default=CapacityUnit.BAGS,
        nullable=False
    )
    status: Mapped[SlotStatus] = mapped_column(
        Enum(SlotStatus, native_enum=False),
        default=SlotStatus.AVAILABLE,
        nullable=False,
        index=True
    )

    # Relationships
    floor: Mapped["Floor"] = relationship("Floor", back_populates="slots")
    batch_locations: Mapped[List["BatchLocation"]] = relationship(
        "BatchLocation",
        back_populates="storage_slot"
    )

    __table_args__ = (
        UniqueConstraint("floor_id", "code", name="uq_storage_slots_floor_code"),
        UniqueConstraint("organization_id", "id", name="uq_storage_slots_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "floor_id"],
            ["floors.organization_id", "floors.id"],
            ondelete="RESTRICT",
            name="fk_storage_slots_org_floor"
        ),
        CheckConstraint("capacity >= 0", name="capacity_positive"),
    )

    def __repr__(self) -> str:
        return f"<StorageSlot {self.code} [{self.status.value}] ({self.capacity} {self.capacity_unit.value})>"
