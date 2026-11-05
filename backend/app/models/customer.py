import uuid
from typing import List, Optional, TYPE_CHECKING
from sqlalchemy import String, Text, Enum, ForeignKey, Index, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base, TimestampMixin
from app.models.enums import CustomerStatus

if TYPE_CHECKING:
    from app.models.organization import Organization
    from app.models.booking import Booking
    from app.models.goods_receipt import GoodsReceipt
    from app.models.inventory import InventoryBatch


class Customer(Base, TimestampMixin):
    """Customer account (farmer, produce trader, commercial partner)."""
    __tablename__ = "customers"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    phone: Mapped[str] = mapped_column(String(50), nullable=False)
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    tax_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    status: Mapped[CustomerStatus] = mapped_column(
        Enum(CustomerStatus, native_enum=False),
        default=CustomerStatus.ACTIVE,
        nullable=False
    )

    # Relationships
    organization: Mapped["Organization"] = relationship("Organization", back_populates="customers")
    bookings: Mapped[List["Booking"]] = relationship("Booking", back_populates="customer")
    goods_receipts: Mapped[List["GoodsReceipt"]] = relationship("GoodsReceipt", back_populates="customer")
    batches: Mapped[List["InventoryBatch"]] = relationship("InventoryBatch", back_populates="customer")

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_customers_org_id"),
        Index("ix_customers_org_name", "organization_id", "name"),
        Index("ix_customers_org_phone", "organization_id", "phone"),
    )

    def __repr__(self) -> str:
        return f"<Customer {self.name} (Phone: {self.phone})>"

