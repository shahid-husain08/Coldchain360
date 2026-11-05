import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional, TYPE_CHECKING
from sqlalchemy import (
    String, Text, Date, DateTime, Numeric, Enum,
    ForeignKey, UniqueConstraint, CheckConstraint, Uuid, func
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base, TimestampMixin
from app.models.enums import BatchStatus, CapacityUnit, StockMovementType

if TYPE_CHECKING:
    from app.models.customer import Customer
    from app.models.goods_receipt import GoodsReceipt
    from app.models.warehouse import StorageSlot
    from app.models.organization import User


class InventoryBatch(Base, TimestampMixin):
    """
    Core batch-level inventory entity.
    Represents an identifiable lot of agricultural produce received into cold storage.
    A single batch may be split across multiple storage slots via BatchLocation.
    """
    __tablename__ = "inventory_batches"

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
    goods_receipt_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("goods_receipts.id", ondelete="SET NULL"),
        nullable=True,
        index=True
    )

    batch_number: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    commodity: Mapped[str] = mapped_column(String(100), nullable=False)
    variety: Mapped[str] = mapped_column(String(100), nullable=False)
    grade: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)  # e.g. Full, Mini, Seed

    original_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    current_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    unit: Mapped[CapacityUnit] = mapped_column(
        Enum(CapacityUnit, native_enum=False),
        default=CapacityUnit.BAGS,
        nullable=False
    )
    received_date: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    status: Mapped[BatchStatus] = mapped_column(
        Enum(BatchStatus, native_enum=False),
        default=BatchStatus.ACTIVE,
        nullable=False,
        index=True
    )

    # Relationships
    customer: Mapped["Customer"] = relationship("Customer", back_populates="batches")
    goods_receipt: Mapped[Optional["GoodsReceipt"]] = relationship("GoodsReceipt", back_populates="batches")
    locations: Mapped[List["BatchLocation"]] = relationship(
        "BatchLocation",
        back_populates="batch",
        cascade="all, delete-orphan",
        passive_deletes=True
    )
    stock_movements: Mapped[List["StockMovement"]] = relationship("StockMovement", back_populates="batch")

    __table_args__ = (
        UniqueConstraint("organization_id", "batch_number", name="uq_batches_org_batch_number"),
        CheckConstraint("current_quantity >= 0", name="current_quantity_positive"),
        CheckConstraint("original_quantity > 0", name="original_quantity_positive"),
    )

    def __repr__(self) -> str:
        return f"<InventoryBatch {self.batch_number} ({self.current_quantity}/{self.original_quantity} {self.unit.value})>"


class BatchLocation(Base, TimestampMixin):
    """
    Allocation mapping between an InventoryBatch and a physical StorageSlot.
    Supports M:N mapping: one batch can reside in multiple slots; one slot can store multiple batches.
    """
    __tablename__ = "batch_locations"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    batch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("inventory_batches.id", ondelete="RESTRICT"),
        nullable=False,
        index=True
    )
    storage_slot_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("storage_slots.id", ondelete="RESTRICT"),
        nullable=False,
        index=True
    )
    current_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    unit: Mapped[CapacityUnit] = mapped_column(
        Enum(CapacityUnit, native_enum=False),
        default=CapacityUnit.BAGS,
        nullable=False
    )

    # Relationships
    batch: Mapped["InventoryBatch"] = relationship("InventoryBatch", back_populates="locations")
    storage_slot: Mapped["StorageSlot"] = relationship("StorageSlot", back_populates="batch_locations")

    __table_args__ = (
        UniqueConstraint("batch_id", "storage_slot_id", name="uq_batch_locations_batch_slot"),
        CheckConstraint("current_quantity >= 0", name="quantity_positive"),
    )

    def __repr__(self) -> str:
        return f"<BatchLocation Batch:{self.batch_id} -> Slot:{self.storage_slot_id} ({self.current_quantity} {self.unit.value})>"


class StockMovement(Base):
    """
    Append-only inventory movement ledger.
    Every physical change (inward, outward, slot transfer, adjustment) must be recorded here.
    """
    __tablename__ = "stock_movements"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    batch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("inventory_batches.id", ondelete="RESTRICT"),
        nullable=False,
        index=True
    )
    movement_type: Mapped[StockMovementType] = mapped_column(
        Enum(StockMovementType, native_enum=False),
        nullable=False,
        index=True
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    unit: Mapped[CapacityUnit] = mapped_column(
        Enum(CapacityUnit, native_enum=False),
        default=CapacityUnit.BAGS,
        nullable=False
    )
    source_slot_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("storage_slots.id", ondelete="RESTRICT"),
        nullable=True,
        index=True
    )
    destination_slot_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("storage_slots.id", ondelete="RESTRICT"),
        nullable=True,
        index=True
    )
    reference_type: Mapped[str] = mapped_column(String(50), nullable=False)
    reference_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True)
    performed_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
        index=True
    )
    remarks: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True
    )

    # Relationships
    batch: Mapped["InventoryBatch"] = relationship("InventoryBatch", back_populates="stock_movements")
    source_slot: Mapped[Optional["StorageSlot"]] = relationship(
        "StorageSlot",
        foreign_keys=[source_slot_id]
    )
    destination_slot: Mapped[Optional["StorageSlot"]] = relationship(
        "StorageSlot",
        foreign_keys=[destination_slot_id]
    )
    performed_by_user: Mapped[Optional["User"]] = relationship("User")

    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint(
            "(movement_type != 'TRANSFER') OR (source_slot_id IS NOT NULL AND destination_slot_id IS NOT NULL)",
            name="transfer_slots"
        ),
    )

    def __repr__(self) -> str:
        return f"<StockMovement {self.movement_type.value}: {self.quantity} {self.unit.value} (Batch: {self.batch_id})>"
