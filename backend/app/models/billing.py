import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional, TYPE_CHECKING
from sqlalchemy import (
    String, Text, Date, DateTime, Numeric, Enum, Boolean, Integer, JSON,
    ForeignKey, ForeignKeyConstraint, UniqueConstraint, CheckConstraint, Uuid, func, Index
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base, TimestampMixin
from app.models.enums import (
    BillingFrequency,
    TariffChargeType,
    TaxCategory,
    BillableEventType,
    BillableEventStatus,
    BillingRunStatus,
    ChargeLineStatus,
    LedgerEntryType,
    LedgerReferenceType,
)

if TYPE_CHECKING:
    from app.models.organization import Organization, User
    from app.models.customer import Customer
    from app.models.warehouse import Warehouse
    from app.models.inventory import InventoryBatch
    from app.models.commercial import CustomerContract, TariffRateItem


class BillableEvent(Base):
    """
    Immutable ledger of operational billable facts.
    Captures quantities, units, and timestamps directly from operational state transitions.
    Never stores calculated money or mutable tariff references.
    """
    __tablename__ = "billable_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    warehouse_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True, index=True)

    event_type: Mapped[BillableEventType] = mapped_column(
        Enum(BillableEventType, native_enum=False),
        nullable=False,
        index=True
    )
    source_entity_type: Mapped[str] = mapped_column(String(50), nullable=False)
    source_entity_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    source_line_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True, index=True)

    event_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    billing_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)

    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    unit: Mapped[str] = mapped_column(String(20), nullable=False)

    commodity: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    variety: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[BillableEventStatus] = mapped_column(
        Enum(BillableEventStatus, native_enum=False),
        default=BillableEventStatus.PENDING,
        nullable=False,
        index=True
    )

    parent_event_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True, index=True)
    metadata_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    created_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )

    # Relationships
    organization: Mapped["Organization"] = relationship("Organization")
    customer: Mapped["Customer"] = relationship("Customer", overlaps="organization")
    warehouse: Mapped[Optional["Warehouse"]] = relationship(
        "Warehouse",
        foreign_keys=[organization_id, warehouse_id],
        primaryjoin="and_(BillableEvent.organization_id == Warehouse.organization_id, BillableEvent.warehouse_id == Warehouse.id)",
        overlaps="customer,organization"
    )
    parent_event: Mapped[Optional["BillableEvent"]] = relationship(
        "BillableEvent",
        remote_side="[BillableEvent.id]",
        foreign_keys=[parent_event_id],
        backref="child_events"
    )
    created_by_user: Mapped[Optional["User"]] = relationship(
        "User",
        foreign_keys=[organization_id, created_by_user_id],
        primaryjoin="and_(BillableEvent.organization_id == User.organization_id, BillableEvent.created_by_user_id == User.id)",
        overlaps="customer,organization,warehouse"
    )
    charge_lines: Mapped[List["BillingChargeLine"]] = relationship(
        "BillingChargeLine",
        back_populates="billable_event",
        overlaps="billing_run,organization"
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "idempotency_key", name="uq_billable_events_org_idempotency"),
        UniqueConstraint("organization_id", "id", name="uq_billable_events_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "customer_id"],
            ["customers.organization_id", "customers.id"],
            ondelete="RESTRICT",
            name="fk_billable_events_org_customer"
        ),
        ForeignKeyConstraint(
            ["organization_id", "warehouse_id"],
            ["warehouses.organization_id", "warehouses.id"],
            ondelete="SET NULL",
            name="fk_billable_events_org_warehouse"
        ),
        ForeignKeyConstraint(
            ["organization_id", "parent_event_id"],
            ["billable_events.organization_id", "billable_events.id"],
            ondelete="RESTRICT",
            name="fk_billable_events_parent_event"
        ),
        ForeignKeyConstraint(
            ["organization_id", "created_by_user_id"],
            ["users.organization_id", "users.id"],
            ondelete="SET NULL",
            name="fk_billable_events_org_user"
        ),
        CheckConstraint(
            "((event_type = 'HANDLING_REVERSAL' AND quantity < 0) OR (event_type != 'HANDLING_REVERSAL' AND quantity > 0))",
            name="chk_billable_events_quantity_sign"
        ),
        Index("ix_billable_events_lookup", "organization_id", "customer_id", "status", "billing_date"),
    )

    def __repr__(self) -> str:
        return f"<BillableEvent {self.event_type.value} {self.quantity} {self.unit} ({self.billing_date}) [{self.status.value}]>"


class DailyStorageSnapshot(Base):
    """
    Auditable daily closing physical quantity snapshot per batch.
    Serves as the foundation for daily pro-rata storage calculation.
    """
    __tablename__ = "daily_storage_snapshots"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    warehouse_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True, index=True)
    batch_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)

    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    closing_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    unit: Mapped[str] = mapped_column(String(20), nullable=False)
    commodity: Mapped[str] = mapped_column(String(100), nullable=False)

    reconciled_from_movements: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    metadata_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )

    # Relationships
    organization: Mapped["Organization"] = relationship("Organization")
    customer: Mapped["Customer"] = relationship("Customer", overlaps="organization")
    warehouse: Mapped[Optional["Warehouse"]] = relationship(
        "Warehouse",
        foreign_keys=[organization_id, warehouse_id],
        primaryjoin="and_(DailyStorageSnapshot.organization_id == Warehouse.organization_id, DailyStorageSnapshot.warehouse_id == Warehouse.id)",
        overlaps="customer,organization"
    )
    batch: Mapped["InventoryBatch"] = relationship(
        "InventoryBatch",
        foreign_keys=[organization_id, batch_id],
        primaryjoin="and_(DailyStorageSnapshot.organization_id == InventoryBatch.organization_id, DailyStorageSnapshot.batch_id == InventoryBatch.id)",
        overlaps="customer,organization,warehouse"
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "batch_id", "snapshot_date", name="uq_daily_storage_snapshots_org_batch_date"),
        UniqueConstraint("organization_id", "id", name="uq_daily_storage_snapshots_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "customer_id"],
            ["customers.organization_id", "customers.id"],
            ondelete="RESTRICT",
            name="fk_storage_snapshots_org_customer"
        ),
        ForeignKeyConstraint(
            ["organization_id", "warehouse_id"],
            ["warehouses.organization_id", "warehouses.id"],
            ondelete="SET NULL",
            name="fk_storage_snapshots_org_warehouse"
        ),
        ForeignKeyConstraint(
            ["organization_id", "batch_id"],
            ["inventory_batches.organization_id", "inventory_batches.id"],
            ondelete="RESTRICT",
            name="fk_storage_snapshots_org_batch"
        ),
        CheckConstraint("closing_quantity >= 0", name="chk_storage_snapshots_qty_non_negative"),
        Index("ix_storage_snapshots_lookup", "organization_id", "customer_id", "snapshot_date"),
    )

    def __repr__(self) -> str:
        return f"<DailyStorageSnapshot Batch:{self.batch_id} Date:{self.snapshot_date} Qty:{self.closing_quantity} {self.unit}>"


class BillingRun(Base, TimestampMixin):
    """
    Billing evaluation run header for a customer across a defined billing period.
    Encapsulates calculation status, totals, and audit metadata.
    """
    __tablename__ = "billing_runs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    run_number: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    customer_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    contract_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True, index=True)

    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)

    status: Mapped[BillingRunStatus] = mapped_column(
        Enum(BillingRunStatus, native_enum=False),
        default=BillingRunStatus.DRAFT,
        nullable=False,
        index=True
    )
    calculation_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    subtotal: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)

    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    calculated_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True, index=True)
    calculated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    finalized_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True, index=True)
    finalized_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    organization: Mapped["Organization"] = relationship("Organization")
    customer: Mapped["Customer"] = relationship("Customer", overlaps="organization")
    contract: Mapped[Optional["CustomerContract"]] = relationship(
        "CustomerContract",
        foreign_keys=[organization_id, contract_id],
        primaryjoin="and_(BillingRun.organization_id == CustomerContract.organization_id, BillingRun.contract_id == CustomerContract.id)",
        overlaps="customer,organization"
    )
    calculated_by_user: Mapped[Optional["User"]] = relationship(
        "User",
        foreign_keys=[organization_id, calculated_by_user_id],
        primaryjoin="and_(BillingRun.organization_id == User.organization_id, BillingRun.calculated_by_user_id == User.id)",
        overlaps="contract,customer,organization"
    )
    finalized_by_user: Mapped[Optional["User"]] = relationship(
        "User",
        foreign_keys=[organization_id, finalized_by_user_id],
        primaryjoin="and_(BillingRun.organization_id == User.organization_id, BillingRun.finalized_by_user_id == User.id)",
        overlaps="calculated_by_user,contract,customer,organization"
    )
    charge_lines: Mapped[List["BillingChargeLine"]] = relationship(
        "BillingChargeLine",
        back_populates="billing_run",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="BillingChargeLine.created_at.asc()",
        overlaps="charge_lines"
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "run_number", name="uq_billing_runs_org_run_number"),
        UniqueConstraint("organization_id", "id", name="uq_billing_runs_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "customer_id"],
            ["customers.organization_id", "customers.id"],
            ondelete="RESTRICT",
            name="fk_billing_runs_org_customer"
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["customer_contracts.organization_id", "customer_contracts.id"],
            ondelete="SET NULL",
            name="fk_billing_runs_org_contract"
        ),
        ForeignKeyConstraint(
            ["organization_id", "calculated_by_user_id"],
            ["users.organization_id", "users.id"],
            ondelete="SET NULL",
            name="fk_billing_runs_org_calc_user"
        ),
        ForeignKeyConstraint(
            ["organization_id", "finalized_by_user_id"],
            ["users.organization_id", "users.id"],
            ondelete="SET NULL",
            name="fk_billing_runs_org_fin_user"
        ),
        CheckConstraint("period_end >= period_start", name="chk_billing_runs_dates"),
        CheckConstraint("calculation_version >= 1", name="chk_billing_runs_version_positive"),
        Index("ix_billing_runs_lookup", "organization_id", "customer_id", "status", "period_start", "period_end"),
    )

    def __repr__(self) -> str:
        return f"<BillingRun {self.run_number} [{self.status.value}] ({self.period_start} to {self.period_end}): Total {self.total_amount}>"


class BillingChargeLine(Base):
    """
    Itemized calculated charge line within a BillingRun.
    Preserves an immutable snapshot of applied tariff rates (rate_snapshot JSON).
    """
    __tablename__ = "billing_charge_lines"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    billing_run_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    billable_event_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True, index=True)
    batch_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True, index=True)

    charge_type: Mapped[TariffChargeType] = mapped_column(
        Enum(TariffChargeType, native_enum=False),
        nullable=False,
        index=True
    )
    status: Mapped[ChargeLineStatus] = mapped_column(
        Enum(ChargeLineStatus, native_enum=False),
        default=ChargeLineStatus.DRAFT,
        nullable=False,
        index=True
    )

    description: Mapped[str] = mapped_column(String(255), nullable=False)
    commodity: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    batch_number: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    unit: Mapped[str] = mapped_column(String(20), nullable=False)

    days_billed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    unit_rate: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    rate_basis: Mapped[BillingFrequency] = mapped_column(
        Enum(BillingFrequency, native_enum=False),
        nullable=False
    )

    subtotal: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    tax_category: Mapped[TaxCategory] = mapped_column(
        Enum(TaxCategory, native_enum=False),
        default=TaxCategory.PENDING_CLASSIFICATION,
        nullable=False
    )
    tax_rate: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2), nullable=True)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    tariff_rate_item_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True, index=True)
    rate_snapshot: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )

    # Relationships
    billing_run: Mapped["BillingRun"] = relationship("BillingRun", back_populates="charge_lines", overlaps="organization")
    billable_event: Mapped[Optional["BillableEvent"]] = relationship("BillableEvent", back_populates="charge_lines", overlaps="billing_run,charge_lines,organization")
    batch: Mapped[Optional["InventoryBatch"]] = relationship(
        "InventoryBatch",
        foreign_keys=[organization_id, batch_id],
        primaryjoin="and_(BillingChargeLine.organization_id == InventoryBatch.organization_id, BillingChargeLine.batch_id == InventoryBatch.id)",
        overlaps="billable_event,billing_run,charge_lines,organization"
    )
    tariff_rate_item: Mapped[Optional["TariffRateItem"]] = relationship(
        "TariffRateItem",
        foreign_keys=[organization_id, tariff_rate_item_id],
        primaryjoin="and_(BillingChargeLine.organization_id == TariffRateItem.organization_id, BillingChargeLine.tariff_rate_item_id == TariffRateItem.id)",
        overlaps="batch,billable_event,billing_run,charge_lines,organization"
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_billing_charge_lines_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "billing_run_id"],
            ["billing_runs.organization_id", "billing_runs.id"],
            ondelete="CASCADE",
            name="fk_charge_lines_org_run"
        ),
        ForeignKeyConstraint(
            ["organization_id", "billable_event_id"],
            ["billable_events.organization_id", "billable_events.id"],
            ondelete="SET NULL",
            name="fk_charge_lines_org_event"
        ),
        ForeignKeyConstraint(
            ["organization_id", "batch_id"],
            ["inventory_batches.organization_id", "inventory_batches.id"],
            ondelete="SET NULL",
            name="fk_charge_lines_org_batch"
        ),
        ForeignKeyConstraint(
            ["organization_id", "tariff_rate_item_id"],
            ["tariff_rate_items.organization_id", "tariff_rate_items.id"],
            ondelete="SET NULL",
            name="fk_charge_lines_org_rate_item"
        ),
        CheckConstraint("unit_rate >= 0", name="chk_charge_lines_rate_non_negative"),
        CheckConstraint("days_billed >= 0", name="chk_charge_lines_days_non_negative"),
        Index("ix_charge_lines_run", "organization_id", "billing_run_id"),
    )

    def __repr__(self) -> str:
        return f"<BillingChargeLine {self.charge_type.value}: {self.quantity} {self.unit} @ {self.unit_rate} = {self.total_amount}>"


class CustomerLedgerEntry(Base):
    """
    Append-only commercial customer ledger entry.
    Tracks monetary debits, credits, and running account balances.
    No updates or deletes permitted once written.
    """
    __tablename__ = "customer_ledger_entries"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)

    entry_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    entry_type: Mapped[LedgerEntryType] = mapped_column(
        Enum(LedgerEntryType, native_enum=False),
        nullable=False,
        index=True
    )
    reference_type: Mapped[LedgerReferenceType] = mapped_column(
        Enum(LedgerReferenceType, native_enum=False),
        nullable=False,
        index=True
    )
    reference_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True, index=True)

    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    running_balance: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    description: Mapped[str] = mapped_column(String(255), nullable=False)
    created_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )

    # Relationships
    organization: Mapped["Organization"] = relationship("Organization")
    customer: Mapped["Customer"] = relationship("Customer", overlaps="organization")
    created_by_user: Mapped[Optional["User"]] = relationship(
        "User",
        foreign_keys=[organization_id, created_by_user_id],
        primaryjoin="and_(CustomerLedgerEntry.organization_id == User.organization_id, CustomerLedgerEntry.created_by_user_id == User.id)",
        overlaps="customer,organization"
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_customer_ledger_entries_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "customer_id"],
            ["customers.organization_id", "customers.id"],
            ondelete="RESTRICT",
            name="fk_ledger_entries_org_customer"
        ),
        ForeignKeyConstraint(
            ["organization_id", "created_by_user_id"],
            ["users.organization_id", "users.id"],
            ondelete="SET NULL",
            name="fk_ledger_entries_org_user"
        ),
        CheckConstraint("amount > 0", name="chk_ledger_amount_positive"),
        Index("ix_customer_ledger_lookup", "organization_id", "customer_id", "entry_date", "created_at"),
    )

    def __repr__(self) -> str:
        return f"<CustomerLedgerEntry {self.entry_type.value}: {self.amount} (Balance: {self.running_balance}) [{self.reference_type.value}]>"
