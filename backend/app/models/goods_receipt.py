import uuid
from datetime import datetime
from decimal import Decimal
from typing import List, Optional, TYPE_CHECKING
from sqlalchemy import String, Numeric, Enum, DateTime, ForeignKey, ForeignKeyConstraint, UniqueConstraint, CheckConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base, TimestampMixin
from app.models.enums import CapacityUnit, GoodsReceiptStatus

if TYPE_CHECKING:
    from app.models.customer import Customer
    from app.models.booking import Booking
    from app.models.organization import User
    from app.models.inventory import InventoryBatch


class GoodsReceipt(Base, TimestampMixin):
    """
    Goods Receipt Note (GRN) recording dock truck arrival, weighbridge weights,
    and physical inspection. Only an approved GRN transitions into inventory batches.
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

    grn_number: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    vehicle_number: Mapped[str] = mapped_column(String(50), nullable=False)
    weighbridge_slip_number: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    gross_weight: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    tare_weight: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    net_weight: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    status: Mapped[GoodsReceiptStatus] = mapped_column(
        Enum(GoodsReceiptStatus, native_enum=False),
        default=GoodsReceiptStatus.DRAFT,
        nullable=False,
        index=True
    )
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    # Relationships
    customer: Mapped["Customer"] = relationship("Customer", back_populates="goods_receipts", overlaps="goods_receipts,booking")
    booking: Mapped[Optional["Booking"]] = relationship("Booking", back_populates="goods_receipts", overlaps="goods_receipts,customer")
    created_by_user: Mapped["User"] = relationship("User", overlaps="booking,customer,goods_receipts")
    lines: Mapped[List["GoodsReceiptLine"]] = relationship(
        "GoodsReceiptLine",
        back_populates="goods_receipt",
        cascade="all, delete-orphan",
        passive_deletes=True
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
            ["organization_id", "booking_id"],
            ["bookings.organization_id", "bookings.id"],
            ondelete="SET NULL",
            name="fk_goods_receipts_org_booking"
        ),
        ForeignKeyConstraint(
            ["organization_id", "created_by_user_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_goods_receipts_org_user"
        ),
        CheckConstraint("gross_weight >= tare_weight", name="gross_tare"),
        CheckConstraint("net_weight >= 0", name="net_weight_positive"),
    )

    def __repr__(self) -> str:
        return f"<GoodsReceipt {self.grn_number} [{self.status.value}] (Net Wt: {self.net_weight} kg)>"


class GoodsReceiptLine(Base, TimestampMixin):
    """Line item tally on a Goods Receipt Note detailing produce grading and bag counts."""
    __tablename__ = "goods_receipt_lines"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    goods_receipt_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("goods_receipts.id", ondelete="CASCADE"),
        nullable=False,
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

    # Relationships
    goods_receipt: Mapped["GoodsReceipt"] = relationship("GoodsReceipt", back_populates="lines")

    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
    )

    def __repr__(self) -> str:
        return f"<GoodsReceiptLine {self.commodity}-{self.variety} ({self.grade}: {self.quantity} {self.unit.value})>"
