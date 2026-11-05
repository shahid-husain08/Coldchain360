import uuid
from datetime import datetime
from decimal import Decimal
from typing import List, Optional, TYPE_CHECKING
from sqlalchemy import (
    String, Text, Numeric, Enum, DateTime, ForeignKey,
    ForeignKeyConstraint, UniqueConstraint, CheckConstraint, Uuid
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base, TimestampMixin
from app.models.enums import CapacityUnit, GoodsReceiptStatus

if TYPE_CHECKING:
    from app.models.customer import Customer
    from app.models.booking import Booking, BookingAllocation
    from app.models.organization import User
    from app.models.inventory import InventoryBatch
    from app.models.warehouse import Warehouse, StorageSlot


class GoodsReceipt(Base, TimestampMixin):
    """
    Goods Receipt Note (GRN) recording dock truck arrival, weighbridge weights,
    produce tally, and destination slot assignments.
    Only an approved GRN transitions into physical inventory batches and inward stock ledger movements.
    """
    __tablename__ = "goods_receipts"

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
    booking_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        nullable=True,
        index=True
    )
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        nullable=False,
        index=True
    )
    approved_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        nullable=True,
        index=True
    )

    grn_number: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    vehicle_number: Mapped[str] = mapped_column(String(50), nullable=False)
    driver_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    weighbridge_slip_number: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    gross_weight: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    tare_weight: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    net_weight: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    weight_unit: Mapped[str] = mapped_column(String(20), default="KG", nullable=False)

    status: Mapped[GoodsReceiptStatus] = mapped_column(
        Enum(GoodsReceiptStatus, native_enum=False),
        default=GoodsReceiptStatus.DRAFT,
        nullable=False,
        index=True
    )
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    customer: Mapped["Customer"] = relationship("Customer", back_populates="goods_receipts", overlaps="goods_receipts,booking")
    booking: Mapped[Optional["Booking"]] = relationship("Booking", back_populates="goods_receipts", overlaps="goods_receipts,customer")
    warehouse: Mapped[Optional["Warehouse"]] = relationship(
        "Warehouse",
        foreign_keys=[organization_id, warehouse_id],
        primaryjoin="and_(GoodsReceipt.organization_id == Warehouse.organization_id, GoodsReceipt.warehouse_id == Warehouse.id)",
        overlaps="goods_receipts,booking,customer"
    )
    created_by_user: Mapped["User"] = relationship(
        "User",
        foreign_keys=[organization_id, created_by_user_id],
        primaryjoin="and_(GoodsReceipt.organization_id == User.organization_id, GoodsReceipt.created_by_user_id == User.id)",
        overlaps="booking,customer,goods_receipts,warehouse"
    )
    approved_by_user: Mapped[Optional["User"]] = relationship(
        "User",
        foreign_keys=[organization_id, approved_by_user_id],
        primaryjoin="and_(GoodsReceipt.organization_id == User.organization_id, GoodsReceipt.approved_by_user_id == User.id)",
        overlaps="booking,customer,goods_receipts,created_by_user,warehouse"
    )
    lines: Mapped[List["GoodsReceiptLine"]] = relationship(
        "GoodsReceiptLine",
        back_populates="goods_receipt",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="GoodsReceiptLine.created_at.asc()"
    )
    batches: Mapped[List["InventoryBatch"]] = relationship("InventoryBatch", back_populates="goods_receipt", overlaps="batches,customer")

    __table_args__ = (
        UniqueConstraint("organization_id", "grn_number", name="uq_goods_receipts_org_grn"),
        UniqueConstraint("organization_id", "id", name="uq_goods_receipts_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "customer_id"],
            ["customers.organization_id", "customers.id"],
            ondelete="RESTRICT",
            name="fk_goods_receipts_org_customer"
        ),
        ForeignKeyConstraint(
            ["organization_id", "warehouse_id"],
            ["warehouses.organization_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_goods_receipts_org_warehouse"
        ),
        ForeignKeyConstraint(
            ["organization_id", "booking_id"],
            ["bookings.organization_id", "bookings.id"],
            ondelete="RESTRICT",
            name="fk_goods_receipts_org_booking"
        ),
        ForeignKeyConstraint(
            ["organization_id", "created_by_user_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_goods_receipts_org_user"
        ),
        ForeignKeyConstraint(
            ["organization_id", "approved_by_user_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_goods_receipts_org_approver"
        ),
        CheckConstraint("gross_weight >= tare_weight", name="gross_tare"),
        CheckConstraint("net_weight >= 0", name="net_weight_positive"),
    )

    def __repr__(self) -> str:
        return f"<GoodsReceipt {self.grn_number} [{self.status.value}] (Net Wt: {self.net_weight} {self.weight_unit})>"


class GoodsReceiptLine(Base, TimestampMixin):
    """Line item tally on a Goods Receipt Note detailing produce grading, destination slot, and bag counts."""
    __tablename__ = "goods_receipt_lines"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    goods_receipt_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        nullable=False,
        index=True
    )
    storage_slot_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        nullable=True,
        index=True
    )
    booking_allocation_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        nullable=True,
        index=True
    )

    commodity: Mapped[str] = mapped_column(String(100), nullable=False)
    variety: Mapped[str] = mapped_column(String(100), nullable=False)
    grade: Mapped[str] = mapped_column(String(100), nullable=False)  # e.g. Full Size, Mini, Seed
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    unit: Mapped[CapacityUnit] = mapped_column(
        Enum(CapacityUnit, native_enum=False),
        default=CapacityUnit.BAGS,
        nullable=False
    )
    remarks: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Relationships
    goods_receipt: Mapped["GoodsReceipt"] = relationship(
        "GoodsReceipt",
        back_populates="lines",
        foreign_keys=[organization_id, goods_receipt_id],
        primaryjoin="and_(GoodsReceiptLine.organization_id == GoodsReceipt.organization_id, GoodsReceiptLine.goods_receipt_id == GoodsReceipt.id)",
        overlaps="lines"
    )
    storage_slot: Mapped[Optional["StorageSlot"]] = relationship(
        "StorageSlot",
        foreign_keys=[organization_id, storage_slot_id],
        primaryjoin="and_(GoodsReceiptLine.organization_id == StorageSlot.organization_id, GoodsReceiptLine.storage_slot_id == StorageSlot.id)",
        overlaps="goods_receipt,lines,receipt_lines"
    )
    booking_allocation: Mapped[Optional["BookingAllocation"]] = relationship(
        "BookingAllocation",
        foreign_keys=[organization_id, booking_allocation_id],
        primaryjoin="and_(GoodsReceiptLine.organization_id == BookingAllocation.organization_id, GoodsReceiptLine.booking_allocation_id == BookingAllocation.id)",
        overlaps="goods_receipt,storage_slot,lines,receipt_lines"
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_goods_receipt_lines_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "goods_receipt_id"],
            ["goods_receipts.organization_id", "goods_receipts.id"],
            ondelete="CASCADE",
            name="fk_goods_receipt_lines_org_receipt"
        ),
        ForeignKeyConstraint(
            ["organization_id", "storage_slot_id"],
            ["storage_slots.organization_id", "storage_slots.id"],
            ondelete="RESTRICT",
            name="fk_goods_receipt_lines_org_slot"
        ),
        ForeignKeyConstraint(
            ["organization_id", "booking_allocation_id"],
            ["booking_allocations.organization_id", "booking_allocations.id"],
            ondelete="RESTRICT",
            name="fk_goods_receipt_lines_org_allocation"
        ),
        CheckConstraint("quantity > 0", name="quantity_positive"),
    )

    def __repr__(self) -> str:
        return f"<GoodsReceiptLine {self.commodity}-{self.variety} ({self.grade}: {self.quantity} {self.unit.value})>"
