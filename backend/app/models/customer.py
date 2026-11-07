import uuid
from typing import List, Optional, TYPE_CHECKING
from sqlalchemy import String, Boolean, Text, Integer, Enum, ForeignKey, Index, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base, TimestampMixin
from app.models.enums import CustomerStatus, CustomerType

if TYPE_CHECKING:
    from app.models.organization import Organization
    from app.models.booking import Booking
    from app.models.goods_receipt import GoodsReceipt
    from app.models.inventory import InventoryBatch
    from app.models.commercial import CustomerContract, CustomerTariffAssignment


class Customer(Base, TimestampMixin):
    """Customer account (farmer, produce trader, commercial business)."""
    __tablename__ = "customers"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    code: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        default=lambda: f"CUST-{uuid.uuid4().hex[:8].upper()}"
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    customer_type: Mapped[CustomerType] = mapped_column(
        Enum(CustomerType, native_enum=False),
        default=CustomerType.FARMER,
        nullable=False
    )
    phone: Mapped[str] = mapped_column(String(50), nullable=False)
    alternate_phone: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    village: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    taluka: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    district: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    state: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    pincode: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    tax_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Commercial & GST Tax Profile
    legal_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    trade_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    gstin: Mapped[Optional[str]] = mapped_column(String(15), nullable=True, index=True)
    pan: Mapped[Optional[str]] = mapped_column(String(10), nullable=True, index=True)
    state_code: Mapped[Optional[str]] = mapped_column(String(2), nullable=True)
    billing_address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    billing_contact_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    billing_contact_phone: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    billing_contact_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    credit_period_days: Mapped[int] = mapped_column(Integer, default=15, nullable=False)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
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
        UniqueConstraint("organization_id", "code", name="uq_customers_org_code"),
        Index("ix_customers_org_name", "organization_id", "name"),
        Index("ix_customers_org_code", "organization_id", "code"),
        Index("ix_customers_org_phone", "organization_id", "phone"),
        Index("ix_customers_org_type", "organization_id", "customer_type"),
    )

    def __repr__(self) -> str:
        return f"<Customer {self.name} (Code: {self.code}, Type: {self.customer_type.value}, Phone: {self.phone})>"
