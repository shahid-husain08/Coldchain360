import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional, TYPE_CHECKING
from sqlalchemy import (
    String, Text, Date, DateTime, Numeric, Enum,
    ForeignKey, ForeignKeyConstraint, UniqueConstraint, CheckConstraint, Uuid, func
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base, TimestampMixin
from app.models.enums import BookingStatus, CapacityUnit

if TYPE_CHECKING:
    from app.models.organization import Organization, User
    from app.models.customer import Customer
    from app.models.warehouse import Warehouse, StorageSlot
    from app.models.goods_receipt import GoodsReceipt


class Booking(Base, TimestampMixin):
    """
    Advance capacity reservation.
    IMPORTANT: A booking is ONLY a reservation; it does NOT create physical inventory.
    Physical inventory is created only when goods physically arrive and an approved GRN is posted.
    """
    __tablename__ = "bookings"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        nullable=False,
        index=True
    )
    warehouse_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        nullable=True,
        index=True
    )
    preferred_slot_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        nullable=True,
        index=True
    )
    created_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        nullable=True,
        index=True
    )

    booking_number: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    booking_date: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    expected_arrival_date: Mapped[date] = mapped_column(Date, nullable=False)
    expires_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        index=True
    )

    commodity: Mapped[str] = mapped_column(String(100), nullable=False)
    variety: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    requested_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    received_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    capacity_unit: Mapped[CapacityUnit] = mapped_column(
        Enum(CapacityUnit, native_enum=False),
        default=CapacityUnit.BAGS,
        nullable=False
    )
    status: Mapped[BookingStatus] = mapped_column(
        Enum(BookingStatus, native_enum=False),
        default=BookingStatus.PENDING,
        nullable=False,
        index=True
    )
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Relationships
    customer: Mapped["Customer"] = relationship("Customer", back_populates="bookings")
    preferred_slot: Mapped[Optional["StorageSlot"]] = relationship(
        "StorageSlot",
        foreign_keys=[preferred_slot_id],
        overlaps="bookings,customer"
    )
    warehouse: Mapped[Optional["Warehouse"]] = relationship(
        "Warehouse",
        foreign_keys=[organization_id, warehouse_id],
        primaryjoin="and_(Booking.organization_id == Warehouse.organization_id, Booking.warehouse_id == Warehouse.id)",
        overlaps="bookings,customer"
    )
    created_by_user: Mapped[Optional["User"]] = relationship(
        "User",
        foreign_keys=[organization_id, created_by_user_id],
        primaryjoin="and_(Booking.organization_id == User.organization_id, Booking.created_by_user_id == User.id)",
        overlaps="bookings,customer,warehouse"
    )
    goods_receipts: Mapped[List["GoodsReceipt"]] = relationship(
        "GoodsReceipt",
        back_populates="booking",
        overlaps="goods_receipts,customer"
    )
    allocations: Mapped[List["BookingAllocation"]] = relationship(
        "BookingAllocation",
        back_populates="booking",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="BookingAllocation.created_at.asc()"
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "booking_number", name="uq_bookings_org_number"),
        UniqueConstraint("organization_id", "id", name="uq_bookings_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "customer_id"],
            ["customers.organization_id", "customers.id"],
            ondelete="RESTRICT",
            name="fk_bookings_org_customer"
        ),
        ForeignKeyConstraint(
            ["organization_id", "preferred_slot_id"],
            ["storage_slots.organization_id", "storage_slots.id"],
            ondelete="SET NULL",
            name="fk_bookings_org_slot"
        ),
        ForeignKeyConstraint(
            ["organization_id", "warehouse_id"],
            ["warehouses.organization_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_bookings_org_warehouse"
        ),
        ForeignKeyConstraint(
            ["organization_id", "created_by_user_id"],
            ["users.organization_id", "users.id"],
            ondelete="SET NULL",
            name="fk_bookings_org_user"
        ),
        CheckConstraint("requested_quantity > 0", name="quantity_positive"),
        CheckConstraint("received_quantity >= 0", name="booking_received_quantity_positive"),
    )

    def __repr__(self) -> str:
        return f"<Booking {self.booking_number} [{self.status.value}] ({self.requested_quantity} {self.capacity_unit.value})>"


class BookingAllocation(Base):
    """
    Capacity reservation hold on a specific StorageSlot.
    A single Booking may allocate across one or multiple storage slots.
    BookingAllocation is the single source of truth for reserved capacity.
    """
    __tablename__ = "booking_allocations"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    booking_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        nullable=False,
        index=True
    )
    storage_slot_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        nullable=False,
        index=True
    )
    reserved_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    received_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    capacity_unit: Mapped[CapacityUnit] = mapped_column(
        Enum(CapacityUnit, native_enum=False),
        default=CapacityUnit.BAGS,
        nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )

    # Relationships
    booking: Mapped["Booking"] = relationship("Booking", back_populates="allocations")
    storage_slot: Mapped["StorageSlot"] = relationship(
        "StorageSlot",
        foreign_keys=[organization_id, storage_slot_id],
        primaryjoin="and_(BookingAllocation.organization_id == StorageSlot.organization_id, BookingAllocation.storage_slot_id == StorageSlot.id)",
        overlaps="allocations,booking"
    )

    __table_args__ = (
        UniqueConstraint("booking_id", "storage_slot_id", name="uq_booking_allocations_booking_slot"),
        UniqueConstraint("organization_id", "id", name="uq_booking_allocations_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "booking_id"],
            ["bookings.organization_id", "bookings.id"],
            ondelete="CASCADE",
            name="fk_booking_allocations_org_booking"
        ),
        ForeignKeyConstraint(
            ["organization_id", "storage_slot_id"],
            ["storage_slots.organization_id", "storage_slots.id"],
            ondelete="RESTRICT",
            name="fk_booking_allocations_org_slot"
        ),
        CheckConstraint("reserved_quantity > 0", name="booking_alloc_quantity_positive"),
        CheckConstraint("received_quantity >= 0", name="booking_alloc_received_quantity_positive"),
    )

    def __repr__(self) -> str:
        return f"<BookingAllocation Booking:{self.booking_id} -> Slot:{self.storage_slot_id} ({self.reserved_quantity} {self.capacity_unit.value})>"
