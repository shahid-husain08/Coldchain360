import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional, TYPE_CHECKING
from sqlalchemy import (
    String, Text, Date, DateTime, Numeric, Enum, Integer,
    ForeignKey, ForeignKeyConstraint, UniqueConstraint, CheckConstraint, Uuid, func, Index
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base, TimestampMixin
from app.models.enums import (
    CapacityUnit,
    OutwardOrderStatus,
    DispatchStatus,
    GatePassStatus,
    ReturnCondition,
)

if TYPE_CHECKING:
    from app.models.organization import Organization, User
    from app.models.customer import Customer
    from app.models.warehouse import Warehouse, StorageSlot
    from app.models.inventory import InventoryBatch


class DocumentSequence(Base):
    """
    Atomic sequential counter table scoped to organization, document type, and calendar year.
    Used for concurrency-safe sequential document generation (ORD-YYYY-XXXXX, DSP-YYYY-XXXXX, GP-YYYY-XXXXX, RET-YYYY-XXXXX).
    """
    __tablename__ = "document_sequences"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    document_type: Mapped[str] = mapped_column(String(50), nullable=False)
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    last_number: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "document_type", "year", name="uq_doc_sequences_org_type_year"),
        CheckConstraint("last_number >= 0", name="chk_doc_sequences_last_number_non_negative"),
    )

    def __repr__(self) -> str:
        return f"<DocumentSequence {self.document_type}-{self.year}: {self.last_number}>"


class OutwardOrder(Base, TimestampMixin):
    """
    Commercial request by a customer to withdraw or dispatch goods from cold storage.
    """
    __tablename__ = "outward_orders"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    order_number: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    customer_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    order_date: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    status: Mapped[OutwardOrderStatus] = mapped_column(
        Enum(OutwardOrderStatus, native_enum=False),
        default=OutwardOrderStatus.DRAFT,
        nullable=False,
        index=True
    )
    requested_dispatch_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_by_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    confirmed_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True)
    confirmed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    organization: Mapped["Organization"] = relationship("Organization")
    customer: Mapped["Customer"] = relationship(
        "Customer",
        foreign_keys=[organization_id, customer_id],
        primaryjoin="and_(OutwardOrder.organization_id == Customer.organization_id, OutwardOrder.customer_id == Customer.id)",
        overlaps="organization"
    )
    warehouse: Mapped["Warehouse"] = relationship(
        "Warehouse",
        foreign_keys=[organization_id, warehouse_id],
        primaryjoin="and_(OutwardOrder.organization_id == Warehouse.organization_id, OutwardOrder.warehouse_id == Warehouse.id)",
        overlaps="customer,organization"
    )
    created_by_user: Mapped["User"] = relationship(
        "User",
        foreign_keys=[organization_id, created_by_user_id],
        primaryjoin="and_(OutwardOrder.organization_id == User.organization_id, OutwardOrder.created_by_user_id == User.id)",
        overlaps="customer,organization,warehouse"
    )
    confirmed_by_user: Mapped[Optional["User"]] = relationship(
        "User",
        foreign_keys=[organization_id, confirmed_by_user_id],
        primaryjoin="and_(OutwardOrder.organization_id == User.organization_id, OutwardOrder.confirmed_by_user_id == User.id)",
        overlaps="created_by_user,customer,organization,warehouse"
    )
    lines: Mapped[List["OutwardOrderLine"]] = relationship(
        "OutwardOrderLine",
        back_populates="order",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="OutwardOrderLine.created_at.asc()"
    )
    dispatches: Mapped[List["OutwardDispatch"]] = relationship(
        "OutwardDispatch",
        back_populates="order"
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "order_number", name="uq_outward_orders_org_number"),
        UniqueConstraint("organization_id", "id", name="uq_outward_orders_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "customer_id"],
            ["customers.organization_id", "customers.id"],
            ondelete="RESTRICT",
            name="fk_outward_orders_org_customer"
        ),
        ForeignKeyConstraint(
            ["organization_id", "warehouse_id"],
            ["warehouses.organization_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_outward_orders_org_warehouse"
        ),
        ForeignKeyConstraint(
            ["organization_id", "created_by_user_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_outward_orders_org_created_by"
        ),
        ForeignKeyConstraint(
            ["organization_id", "confirmed_by_user_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_outward_orders_org_confirmed_by"
        ),
    )

    def __repr__(self) -> str:
        return f"<OutwardOrder {self.order_number} [{self.status.value}]>"


class OutwardOrderLine(Base, TimestampMixin):
    """
    Produce line item requested on an outward order.
    Tracks requested quantity, currently active allocation, and cumulative dispatched quantity.
    """
    __tablename__ = "outward_order_lines"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    order_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    commodity: Mapped[str] = mapped_column(String(100), nullable=False)
    variety: Mapped[str] = mapped_column(String(100), nullable=False)
    grade: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    batch_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True, index=True)

    requested_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    allocated_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    dispatched_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    unit: Mapped[CapacityUnit] = mapped_column(
        Enum(CapacityUnit, native_enum=False),
        nullable=False
    )

    # Relationships
    order: Mapped["OutwardOrder"] = relationship("OutwardOrder", back_populates="lines", overlaps="organization")
    batch: Mapped[Optional["InventoryBatch"]] = relationship(
        "InventoryBatch",
        foreign_keys=[organization_id, batch_id],
        primaryjoin="and_(OutwardOrderLine.organization_id == InventoryBatch.organization_id, OutwardOrderLine.batch_id == InventoryBatch.id)",
        overlaps="lines,order,organization"
    )
    dispatch_items: Mapped[List["OutwardDispatchItem"]] = relationship(
        "OutwardDispatchItem",
        back_populates="order_line"
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_outward_order_lines_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "order_id"],
            ["outward_orders.organization_id", "outward_orders.id"],
            ondelete="CASCADE",
            name="fk_outward_order_lines_org_order"
        ),
        ForeignKeyConstraint(
            ["organization_id", "batch_id"],
            ["inventory_batches.organization_id", "inventory_batches.id"],
            ondelete="RESTRICT",
            name="fk_outward_order_lines_org_batch"
        ),
        CheckConstraint("requested_quantity > 0", name="chk_order_lines_requested_positive"),
        CheckConstraint("allocated_quantity >= 0", name="chk_order_lines_allocated_non_negative"),
        CheckConstraint("dispatched_quantity >= 0", name="chk_order_lines_dispatched_non_negative"),
        CheckConstraint("dispatched_quantity <= requested_quantity", name="chk_order_lines_dispatched_le_requested"),
        CheckConstraint("allocated_quantity + dispatched_quantity <= requested_quantity", name="chk_order_lines_alloc_plus_disp_le_requested"),
    )

    def __repr__(self) -> str:
        return f"<OutwardOrderLine {self.commodity} ({self.dispatched_quantity}/{self.requested_quantity} {self.unit.value})>"


class OutwardDispatch(Base, TimestampMixin):
    """
    Outward shipment / dispatch capturing floor picking, vehicle loading, and weighbridge weights.
    """
    __tablename__ = "outward_dispatches"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    dispatch_number: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    order_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    customer_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    status: Mapped[DispatchStatus] = mapped_column(
        Enum(DispatchStatus, native_enum=False),
        default=DispatchStatus.DRAFT,
        nullable=False,
        index=True
    )
    unit: Mapped[CapacityUnit] = mapped_column(
        Enum(CapacityUnit, native_enum=False),
        nullable=False
    )

    vehicle_number: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    driver_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    driver_phone: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    transporter_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    weighbridge_slip_number: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    gross_weight: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)
    tare_weight: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)
    net_weight: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)
    weight_unit: Mapped[str] = mapped_column(String(20), default="KG", nullable=False)

    dispatched_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    dispatched_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True)
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    remarks: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Relationships
    order: Mapped["OutwardOrder"] = relationship("OutwardOrder", back_populates="dispatches", overlaps="organization")
    customer: Mapped["Customer"] = relationship(
        "Customer",
        foreign_keys=[organization_id, customer_id],
        primaryjoin="and_(OutwardDispatch.organization_id == Customer.organization_id, OutwardDispatch.customer_id == Customer.id)",
        overlaps="dispatches,order,organization"
    )
    warehouse: Mapped["Warehouse"] = relationship(
        "Warehouse",
        foreign_keys=[organization_id, warehouse_id],
        primaryjoin="and_(OutwardDispatch.organization_id == Warehouse.organization_id, OutwardDispatch.warehouse_id == Warehouse.id)",
        overlaps="customer,dispatches,order,organization"
    )
    created_by_user: Mapped["User"] = relationship(
        "User",
        foreign_keys=[organization_id, created_by_user_id],
        primaryjoin="and_(OutwardDispatch.organization_id == User.organization_id, OutwardDispatch.created_by_user_id == User.id)",
        overlaps="customer,dispatches,order,organization,warehouse"
    )
    dispatched_by_user: Mapped[Optional["User"]] = relationship(
        "User",
        foreign_keys=[organization_id, dispatched_by_user_id],
        primaryjoin="and_(OutwardDispatch.organization_id == User.organization_id, OutwardDispatch.dispatched_by_user_id == User.id)",
        overlaps="created_by_user,customer,dispatches,order,organization,warehouse"
    )
    items: Mapped[List["OutwardDispatchItem"]] = relationship(
        "OutwardDispatchItem",
        back_populates="dispatch",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="OutwardDispatchItem.created_at.asc()",
        overlaps="dispatch_items"
    )
    returns: Mapped[List["OutwardDispatchReturn"]] = relationship(
        "OutwardDispatchReturn",
        back_populates="dispatch",
        order_by="OutwardDispatchReturn.created_at.asc()"
    )
    gate_pass: Mapped[Optional["GatePass"]] = relationship(
        "GatePass",
        back_populates="dispatch",
        uselist=False
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "dispatch_number", name="uq_outward_dispatches_org_number"),
        UniqueConstraint("organization_id", "id", name="uq_outward_dispatches_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "order_id"],
            ["outward_orders.organization_id", "outward_orders.id"],
            ondelete="RESTRICT",
            name="fk_outward_dispatches_org_order"
        ),
        ForeignKeyConstraint(
            ["organization_id", "customer_id"],
            ["customers.organization_id", "customers.id"],
            ondelete="RESTRICT",
            name="fk_outward_dispatches_org_customer"
        ),
        ForeignKeyConstraint(
            ["organization_id", "warehouse_id"],
            ["warehouses.organization_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_outward_dispatches_org_warehouse"
        ),
        ForeignKeyConstraint(
            ["organization_id", "created_by_user_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_outward_dispatches_org_created_by"
        ),
        ForeignKeyConstraint(
            ["organization_id", "dispatched_by_user_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_outward_dispatches_org_dispatched_by"
        ),
        CheckConstraint(
            "(gross_weight IS NULL OR tare_weight IS NULL) OR (gross_weight >= tare_weight)",
            name="chk_dispatches_weights"
        ),
        CheckConstraint(
            "net_weight IS NULL OR net_weight >= 0",
            name="chk_dispatches_net_weight_non_negative"
        ),
    )

    def __repr__(self) -> str:
        return f"<OutwardDispatch {self.dispatch_number} [{self.status.value}]>"


class OutwardDispatchItem(Base, TimestampMixin):
    """
    Itemized pick task and loaded dispatch line linking an order line to a physical slot and batch.
    """
    __tablename__ = "outward_dispatch_items"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    dispatch_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    order_line_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    batch_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    storage_slot_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)

    allocated_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    picked_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    dispatched_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    returned_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    unit: Mapped[CapacityUnit] = mapped_column(
        Enum(CapacityUnit, native_enum=False),
        nullable=False
    )

    # Relationships
    dispatch: Mapped["OutwardDispatch"] = relationship("OutwardDispatch", back_populates="items", overlaps="dispatch_items,organization")
    order_line: Mapped["OutwardOrderLine"] = relationship("OutwardOrderLine", back_populates="dispatch_items", overlaps="dispatch,items,organization")
    batch: Mapped["InventoryBatch"] = relationship(
        "InventoryBatch",
        foreign_keys=[organization_id, batch_id],
        primaryjoin="and_(OutwardDispatchItem.organization_id == InventoryBatch.organization_id, OutwardDispatchItem.batch_id == InventoryBatch.id)",
        overlaps="batch,dispatch,dispatch_items,items,order_line,organization"
    )
    storage_slot: Mapped["StorageSlot"] = relationship(
        "StorageSlot",
        foreign_keys=[organization_id, storage_slot_id],
        primaryjoin="and_(OutwardDispatchItem.organization_id == StorageSlot.organization_id, OutwardDispatchItem.storage_slot_id == StorageSlot.id)",
        overlaps="batch,dispatch,dispatch_items,items,order_line,organization,storage_slot"
    )
    returns: Mapped[List["OutwardDispatchReturn"]] = relationship(
        "OutwardDispatchReturn",
        back_populates="dispatch_item",
        overlaps="returns"
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_outward_dispatch_items_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "dispatch_id"],
            ["outward_dispatches.organization_id", "outward_dispatches.id"],
            ondelete="CASCADE",
            name="fk_outward_dispatch_items_org_dispatch"
        ),
        ForeignKeyConstraint(
            ["organization_id", "order_line_id"],
            ["outward_order_lines.organization_id", "outward_order_lines.id"],
            ondelete="RESTRICT",
            name="fk_outward_dispatch_items_org_order_line"
        ),
        ForeignKeyConstraint(
            ["organization_id", "batch_id"],
            ["inventory_batches.organization_id", "inventory_batches.id"],
            ondelete="RESTRICT",
            name="fk_outward_dispatch_items_org_batch"
        ),
        ForeignKeyConstraint(
            ["organization_id", "storage_slot_id"],
            ["storage_slots.organization_id", "storage_slots.id"],
            ondelete="RESTRICT",
            name="fk_outward_dispatch_items_org_slot"
        ),
        CheckConstraint("allocated_quantity > 0", name="chk_dispatch_items_allocated_positive"),
        CheckConstraint("picked_quantity >= 0", name="chk_dispatch_items_picked_non_negative"),
        CheckConstraint("dispatched_quantity >= 0", name="chk_dispatch_items_dispatched_non_negative"),
        CheckConstraint("returned_quantity >= 0", name="chk_dispatch_items_returned_non_negative"),
        CheckConstraint(
            "dispatched_quantity <= picked_quantity OR picked_quantity = 0",
            name="chk_dispatch_items_dispatched_le_picked"
        ),
        CheckConstraint(
            "returned_quantity <= dispatched_quantity",
            name="chk_dispatch_items_returned_le_dispatched"
        ),
    )

    def __repr__(self) -> str:
        return f"<OutwardDispatchItem Slot:{self.storage_slot_id} Batch:{self.batch_id} ({self.dispatched_quantity}/{self.allocated_quantity} {self.unit.value})>"


class OutwardDispatchReturn(Base):
    """
    Immutable audit record of an item-level partial or full pre-departure return-to-stock.
    Preserves produce condition, receiving batch lineage, and restitution slot.
    """
    __tablename__ = "outward_dispatch_returns"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    return_number: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    dispatch_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    dispatch_item_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    original_batch_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    receiving_batch_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    destination_slot_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)

    returned_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    unit: Mapped[CapacityUnit] = mapped_column(
        Enum(CapacityUnit, native_enum=False),
        nullable=False
    )
    condition: Mapped[ReturnCondition] = mapped_column(
        Enum(ReturnCondition, native_enum=False),
        nullable=False
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    returned_by_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )

    # Relationships
    dispatch: Mapped["OutwardDispatch"] = relationship("OutwardDispatch", back_populates="returns", overlaps="dispatch_item,organization,returns")
    dispatch_item: Mapped["OutwardDispatchItem"] = relationship("OutwardDispatchItem", back_populates="returns", overlaps="dispatch,organization,returns")
    original_batch: Mapped["InventoryBatch"] = relationship(
        "InventoryBatch",
        foreign_keys=[organization_id, original_batch_id],
        primaryjoin="and_(OutwardDispatchReturn.organization_id == InventoryBatch.organization_id, OutwardDispatchReturn.original_batch_id == InventoryBatch.id)",
        overlaps="dispatch,dispatch_item,organization,returns"
    )
    receiving_batch: Mapped["InventoryBatch"] = relationship(
        "InventoryBatch",
        foreign_keys=[organization_id, receiving_batch_id],
        primaryjoin="and_(OutwardDispatchReturn.organization_id == InventoryBatch.organization_id, OutwardDispatchReturn.receiving_batch_id == InventoryBatch.id)",
        overlaps="dispatch,dispatch_item,original_batch,organization,returns"
    )
    destination_slot: Mapped["StorageSlot"] = relationship(
        "StorageSlot",
        foreign_keys=[organization_id, destination_slot_id],
        primaryjoin="and_(OutwardDispatchReturn.organization_id == StorageSlot.organization_id, OutwardDispatchReturn.destination_slot_id == StorageSlot.id)",
        overlaps="destination_slot,dispatch,dispatch_item,original_batch,receiving_batch,organization,returns"
    )
    returned_by_user: Mapped["User"] = relationship(
        "User",
        foreign_keys=[organization_id, returned_by_user_id],
        primaryjoin="and_(OutwardDispatchReturn.organization_id == User.organization_id, OutwardDispatchReturn.returned_by_user_id == User.id)",
        overlaps="destination_slot,dispatch,dispatch_item,original_batch,receiving_batch,organization,returns"
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "return_number", name="uq_dispatch_returns_org_number"),
        UniqueConstraint("organization_id", "id", name="uq_dispatch_returns_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "dispatch_id"],
            ["outward_dispatches.organization_id", "outward_dispatches.id"],
            ondelete="RESTRICT",
            name="fk_dispatch_returns_org_dispatch"
        ),
        ForeignKeyConstraint(
            ["organization_id", "dispatch_item_id"],
            ["outward_dispatch_items.organization_id", "outward_dispatch_items.id"],
            ondelete="RESTRICT",
            name="fk_dispatch_returns_org_dispatch_item"
        ),
        ForeignKeyConstraint(
            ["organization_id", "original_batch_id"],
            ["inventory_batches.organization_id", "inventory_batches.id"],
            ondelete="RESTRICT",
            name="fk_dispatch_returns_org_orig_batch"
        ),
        ForeignKeyConstraint(
            ["organization_id", "receiving_batch_id"],
            ["inventory_batches.organization_id", "inventory_batches.id"],
            ondelete="RESTRICT",
            name="fk_dispatch_returns_org_recv_batch"
        ),
        ForeignKeyConstraint(
            ["organization_id", "destination_slot_id"],
            ["storage_slots.organization_id", "storage_slots.id"],
            ondelete="RESTRICT",
            name="fk_dispatch_returns_org_slot"
        ),
        ForeignKeyConstraint(
            ["organization_id", "returned_by_user_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_dispatch_returns_org_user"
        ),
        CheckConstraint("returned_quantity > 0", name="chk_dispatch_returns_qty_positive"),
    )

    def __repr__(self) -> str:
        return f"<OutwardDispatchReturn {self.return_number}: {self.returned_quantity} {self.unit.value} ({self.condition.value})>"


class GatePass(Base, TimestampMixin):
    """
    Independent facility security clearance pass authorizing a loaded vehicle to exit the perimeter gate.
    """
    __tablename__ = "gate_passes"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    gate_pass_number: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    dispatch_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, unique=True, index=True)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)

    vehicle_number: Mapped[str] = mapped_column(String(50), nullable=False)
    driver_name: Mapped[str] = mapped_column(String(100), nullable=False)
    driver_phone: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)

    total_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    unit: Mapped[CapacityUnit] = mapped_column(
        Enum(CapacityUnit, native_enum=False),
        nullable=False
    )
    net_weight: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)
    status: Mapped[GatePassStatus] = mapped_column(
        Enum(GatePassStatus, native_enum=False),
        default=GatePassStatus.ISSUED,
        nullable=False,
        index=True
    )

    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    issued_by_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    departed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    verified_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True)
    gate_remarks: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    cancellation_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Relationships
    dispatch: Mapped["OutwardDispatch"] = relationship("OutwardDispatch", back_populates="gate_pass", overlaps="organization")
    warehouse: Mapped["Warehouse"] = relationship(
        "Warehouse",
        foreign_keys=[organization_id, warehouse_id],
        primaryjoin="and_(GatePass.organization_id == Warehouse.organization_id, GatePass.warehouse_id == Warehouse.id)",
        overlaps="dispatch,gate_pass,organization"
    )
    issued_by_user: Mapped["User"] = relationship(
        "User",
        foreign_keys=[organization_id, issued_by_user_id],
        primaryjoin="and_(GatePass.organization_id == User.organization_id, GatePass.issued_by_user_id == User.id)",
        overlaps="dispatch,gate_pass,organization,warehouse"
    )
    verified_by_user: Mapped[Optional["User"]] = relationship(
        "User",
        foreign_keys=[organization_id, verified_by_user_id],
        primaryjoin="and_(GatePass.organization_id == User.organization_id, GatePass.verified_by_user_id == User.id)",
        overlaps="dispatch,gate_pass,issued_by_user,organization,warehouse"
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "gate_pass_number", name="uq_gate_passes_org_number"),
        UniqueConstraint("organization_id", "dispatch_id", name="uq_gate_passes_org_dispatch"),
        UniqueConstraint("organization_id", "id", name="uq_gate_passes_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "dispatch_id"],
            ["outward_dispatches.organization_id", "outward_dispatches.id"],
            ondelete="RESTRICT",
            name="fk_gate_passes_org_dispatch"
        ),
        ForeignKeyConstraint(
            ["organization_id", "warehouse_id"],
            ["warehouses.organization_id", "warehouses.id"],
            ondelete="RESTRICT",
            name="fk_gate_passes_org_warehouse"
        ),
        ForeignKeyConstraint(
            ["organization_id", "issued_by_user_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_gate_passes_org_issued_by"
        ),
        ForeignKeyConstraint(
            ["organization_id", "verified_by_user_id"],
            ["users.organization_id", "users.id"],
            ondelete="RESTRICT",
            name="fk_gate_passes_org_verified_by"
        ),
        CheckConstraint("total_quantity >= 0", name="chk_gate_passes_total_qty_non_negative"),
    )

    def __repr__(self) -> str:
        return f"<GatePass {self.gate_pass_number} [{self.status.value}] ({self.total_quantity} {self.unit.value})>"
