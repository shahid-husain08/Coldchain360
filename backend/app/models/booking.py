import uuid
from datetime import date
from decimal import Decimal
from typing import List, Optional, TYPE_CHECKING
from sqlalchemy import String, Text, Date, Numeric, Enum, ForeignKey, UniqueConstraint, CheckConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base, TimestampMixin
from app.models.enums import BookingStatus, CapacityUnit

if TYPE_CHECKING:
    from app.models.organization import Organization
    from app.models.customer import Customer
    from app.models.warehouse import StorageSlot
    from app.models.goods_receipt import GoodsReceipt


class Booking(Base, TimestampMixin):
    """
    Advance capacity reservation.
    IMPORTANT: A booking is ONLY a reservation; it does NOT create physical inventory.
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
        ForeignKey("customers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True
    )
    preferred_slot_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("storage_slots.id", ondelete="SET NULL"),
        nullable=True,
        index=True
    )

    booking_number: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    booking_date: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    expected_arrival_date: Mapped[date] = mapped_column(Date, nullable=False)
    commodity: Mapped[str] = mapped_column(String(100), nullable=False)
    variety: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    requested_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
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
    preferred_slot: Mapped[Optional["StorageSlot"]] = relationship("StorageSlot")
    goods_receipts: Mapped[List["GoodsReceipt"]] = relationship("GoodsReceipt", back_populates="booking")

    __table_args__ = (
        UniqueConstraint("organization_id", "booking_number", name="uq_bookings_org_number"),
        CheckConstraint("requested_quantity > 0", name="quantity_positive"),
    )

    def __repr__(self) -> str:
        return f"<Booking {self.booking_number} [{self.status.value}] ({self.requested_quantity} {self.capacity_unit.value})>"
