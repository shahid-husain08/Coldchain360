import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional, TYPE_CHECKING
from sqlalchemy import (
    String, Text, Date, DateTime, Numeric, Enum,
    ForeignKey, ForeignKeyConstraint, UniqueConstraint, CheckConstraint, Uuid, func, Index, text
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base, TimestampMixin
from app.models.enums import BatchStatus, CapacityUnit, PhysicalCountStatus, StockMovementType

if TYPE_CHECKING:
    from app.models.customer import Customer
    from app.models.goods_receipt import GoodsReceipt
    from app.models.warehouse import StorageSlot, Warehouse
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
        nullable=False,
        index=True
    )
    goods_receipt_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        nullable=True,
        index=True
    )
    parent_batch_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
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
    goods_receipt: Mapped[Optional["GoodsReceipt"]] = relationship(
        "GoodsReceipt",
        back_populates="batches",
        overlaps="batches,customer"
    )
    locations: Mapped[List["BatchLocation"]] = relationship(
        "BatchLocation",
        back_populates="batch",
        cascade="all, delete-orphan",
        passive_deletes=True,
        overlaps="batch_locations,storage_slot"
    )
    stock_movements: Mapped[List["StockMovement"]] = relationship("StockMovement", back_populates="batch")
    status_logs: Mapped[List["InventoryBatchStatusLog"]] = relationship(
        "InventoryBatchStatusLog",
        back_populates="batch",
        cascade="all, delete-orphan",
        passive_deletes=True
    )
    stock_counts: Mapped[List["PhysicalStockCount"]] = relationship(
        "PhysicalStockCount",
        back_populates="batch",
        cascade="all, delete-orphan",
        passive_deletes=True
    )
    parent_batch: Mapped[Optional["InventoryBatch"]] = relationship(
        "InventoryBatch",
        remote_side="[InventoryBatch.id]",
        foreign_keys=[parent_batch_id],
        backref="sub_batches"
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "batch_number", name="uq_batches_org_batch_number"),
        UniqueConstraint("organization_id", "id", name="uq_inventory_batches_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "customer_id"],
            ["customers.organization_id", "customers.id"],
            ondelete="RESTRICT",
            name="fk_inventory_batches_org_customer"
        ),
        ForeignKeyConstraint(
            ["organization_id", "goods_receipt_id"],
            ["goods_receipts.organization_id", "goods_receipts.id"],
            ondelete="RESTRICT",
            name="fk_inventory_batches_org_receipt"
        ),
        ForeignKeyConstraint(
            ["organization_id", "parent_batch_id"],
            ["inventory_batches.organization_id", "inventory_batches.id"],
            ondelete="RESTRICT",
            name="fk_batches_org_parent_batch"
        ),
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
        nullable=False,
        index=True
    )
    storage_slot_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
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
    batch: Mapped["InventoryBatch"] = relationship(
        "InventoryBatch",
        back_populates="locations",
        overlaps="batch_locations,storage_slot"
    )
    storage_slot: Mapped["StorageSlot"] = relationship(
        "StorageSlot",
        back_populates="batch_locations",
        overlaps="batch,locations"
    )

    __table_args__ = (
        UniqueConstraint("batch_id", "storage_slot_id", name="uq_batch_locations_batch_slot"),
        ForeignKeyConstraint(
            ["organization_id", "batch_id"],
            ["inventory_batches.organization_id", "inventory_batches.id"],
            ondelete="RESTRICT",
            name="fk_batch_locations_org_batch"
        ),
        ForeignKeyConstraint(
            ["organization_id", "storage_slot_id"],
            ["storage_slots.organization_id", "storage_slots.id"],
            ondelete="RESTRICT",
            name="fk_batch_locations_org_slot"
        ),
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
        nullable=True,
        index=True
    )
    destination_slot_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        nullable=True,
        index=True
    )
    reference_type: Mapped[str] = mapped_column(String(50), nullable=False)
    reference_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True)
    performed_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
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
        foreign_keys=[organization_id, source_slot_id],
        primaryjoin="and_(StockMovement.organization_id == StorageSlot.organization_id, StockMovement.source_slot_id == StorageSlot.id)",
        overlaps="batch,stock_movements"
    )
    destination_slot: Mapped[Optional["StorageSlot"]] = relationship(
        "StorageSlot",
        foreign_keys=[organization_id, destination_slot_id],
        primaryjoin="and_(StockMovement.organization_id == StorageSlot.organization_id, StockMovement.destination_slot_id == StorageSlot.id)",
        overlaps="batch,source_slot,stock_movements"
    )
    performed_by_user: Mapped[Optional["User"]] = relationship(
        "User",
        foreign_keys=[organization_id, performed_by_user_id],
        primaryjoin="and_(StockMovement.organization_id == User.organization_id, StockMovement.performed_by_user_id == User.id)",
        overlaps="batch,destination_slot,source_slot,stock_movements"
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_stock_movements_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "batch_id"],
            ["inventory_batches.organization_id", "inventory_batches.id"],
            ondelete="RESTRICT",
            name="fk_stock_movements_org_batch"
        ),
        ForeignKeyConstraint(
            ["organization_id", "source_slot_id"],
            ["storage_slots.organization_id", "storage_slots.id"],
            ondelete="RESTRICT",
            name="fk_stock_movements_org_source_slot"
        ),
        ForeignKeyConstraint(
            ["organization_id", "destination_slot_id"],
            ["storage_slots.organization_id", "storage_slots.id"],
            ondelete="RESTRICT",
            name="fk_stock_movements_org_dest_slot"
        ),
        ForeignKeyConstraint(
            ["organization_id", "performed_by_user_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_stock_movements_org_user"
        ),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint(
            "(movement_type != 'TRANSFER') OR (source_slot_id IS NOT NULL AND destination_slot_id IS NOT NULL)",
            name="transfer_slots"
        ),
    )

    def __repr__(self) -> str:
        return f"<StockMovement {self.movement_type.value}: {self.quantity} {self.unit.value} (Batch: {self.batch_id})>"


class InventoryBatchStatusLog(Base):
    """
    Append-only audit trail for batch status changes.
    Tracks state transitions (ACTIVE, QUARANTINE, DAMAGED, DEPLETED) with mandatory justification.
    """
    __tablename__ = "inventory_batch_status_logs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    batch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        nullable=False,
        index=True
    )
    from_status: Mapped[str] = mapped_column(String(50), nullable=False)
    to_status: Mapped[str] = mapped_column(String(50), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    changed_by_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        nullable=False,
        index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True
    )

    # Relationships
    batch: Mapped["InventoryBatch"] = relationship("InventoryBatch", back_populates="status_logs")
    changed_by_user: Mapped["User"] = relationship(
        "User",
        foreign_keys=[organization_id, changed_by_user_id],
        primaryjoin="and_(InventoryBatchStatusLog.organization_id == User.organization_id, InventoryBatchStatusLog.changed_by_user_id == User.id)",
        overlaps="batch,status_logs"
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_batch_status_logs_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "batch_id"],
            ["inventory_batches.organization_id", "inventory_batches.id"],
            ondelete="RESTRICT",
            name="fk_batch_status_logs_org_batch"
        ),
        ForeignKeyConstraint(
            ["organization_id", "changed_by_user_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_batch_status_logs_org_user"
        ),
    )

    def __repr__(self) -> str:
        return f"<InventoryBatchStatusLog Batch:{self.batch_id} ({self.from_status} -> {self.to_status})>"


class PhysicalStockCount(Base, TimestampMixin):
    """
    Physical inventory verification and discrepancy reconciliation record.
    Tracks snapshot expected balance, counted physical balance, variance, and resolution.
    """
    __tablename__ = "physical_stock_counts"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    count_number: Mapped[str] = mapped_column(String(50), nullable=False)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    storage_slot_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    batch_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    expected_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    counted_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    variance_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    unit: Mapped[CapacityUnit] = mapped_column(
        Enum(CapacityUnit, native_enum=False),
        default=CapacityUnit.BAGS,
        nullable=False
    )
    status: Mapped[PhysicalCountStatus] = mapped_column(
        Enum(PhysicalCountStatus, native_enum=False),
        default=PhysicalCountStatus.DRAFT,
        nullable=False,
        index=True
    )
    discrepancy_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    counted_by_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    counted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )
    approved_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    posted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    stock_movement_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True)

    # Relationships
    warehouse: Mapped["Warehouse"] = relationship("Warehouse", overlaps="stock_counts")
    storage_slot: Mapped["StorageSlot"] = relationship("StorageSlot", overlaps="stock_counts,warehouse")
    batch: Mapped["InventoryBatch"] = relationship("InventoryBatch", back_populates="stock_counts", overlaps="stock_counts,storage_slot,warehouse")
    counted_by_user: Mapped["User"] = relationship(
        "User",
        foreign_keys=[organization_id, counted_by_user_id],
        primaryjoin="and_(PhysicalStockCount.organization_id == User.organization_id, PhysicalStockCount.counted_by_user_id == User.id)",
        overlaps="batch,stock_counts,storage_slot,warehouse"
    )
    approved_by_user: Mapped[Optional["User"]] = relationship(
        "User",
        foreign_keys=[organization_id, approved_by_user_id],
        primaryjoin="and_(PhysicalStockCount.organization_id == User.organization_id, PhysicalStockCount.approved_by_user_id == User.id)",
        overlaps="batch,counted_by_user,stock_counts,storage_slot,warehouse"
    )
    stock_movement: Mapped[Optional["StockMovement"]] = relationship("StockMovement")

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_physical_stock_counts_org_id"),
        UniqueConstraint("organization_id", "count_number", name="uq_physical_stock_counts_org_num"),
        ForeignKeyConstraint(
            ["organization_id", "warehouse_id"],
            ["warehouses.organization_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_physical_counts_org_wh"
        ),
        ForeignKeyConstraint(
            ["organization_id", "storage_slot_id"],
            ["storage_slots.organization_id", "storage_slots.id"],
            ondelete="RESTRICT",
            name="fk_physical_counts_org_slot"
        ),
        ForeignKeyConstraint(
            ["organization_id", "batch_id"],
            ["inventory_batches.organization_id", "inventory_batches.id"],
            ondelete="RESTRICT",
            name="fk_physical_counts_org_batch"
        ),
        ForeignKeyConstraint(
            ["organization_id", "counted_by_user_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_physical_counts_org_counter"
        ),
        ForeignKeyConstraint(
            ["organization_id", "approved_by_user_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_physical_counts_org_approver"
        ),
        ForeignKeyConstraint(
            ["stock_movement_id"],
            ["stock_movements.id"],
            ondelete="RESTRICT",
            name="fk_physical_counts_movement"
        ),
        Index(
            "uq_active_count_slot_batch",
            "organization_id", "storage_slot_id", "batch_id",
            unique=True,
            postgresql_where=text("status IN ('DRAFT', 'SUBMITTED')"),
            sqlite_where=text("status IN ('DRAFT', 'SUBMITTED')")
        ),
    )

    def __repr__(self) -> str:
        return f"<PhysicalStockCount {self.count_number} [{self.status.value}] (Batch:{self.batch_id} Slot:{self.storage_slot_id})>"
