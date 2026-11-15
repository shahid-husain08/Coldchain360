import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, TYPE_CHECKING
from sqlalchemy import (
    String, Text, Date, DateTime, Numeric, Enum, Boolean, Integer, JSON,
    ForeignKey, ForeignKeyConstraint, UniqueConstraint, CheckConstraint, Uuid, func, Index, text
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
    InvoiceType,
    InvoiceStatus,
    InternalAdjustmentStatus,
    PaymentMode,
    PaymentReceiptStatus,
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
        default=lambda: datetime.now(timezone.utc),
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
    approved_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True, index=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    finalized_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True, index=True)
    finalized_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    voided_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True, index=True)
    voided_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    void_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    zero_balance_audit: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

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
    approved_by_user: Mapped[Optional["User"]] = relationship(
        "User",
        foreign_keys=[organization_id, approved_by_user_id],
        primaryjoin="and_(BillingRun.organization_id == User.organization_id, BillingRun.approved_by_user_id == User.id)",
        overlaps="calculated_by_user,contract,customer,organization"
    )
    finalized_by_user: Mapped[Optional["User"]] = relationship(
        "User",
        foreign_keys=[organization_id, finalized_by_user_id],
        primaryjoin="and_(BillingRun.organization_id == User.organization_id, BillingRun.finalized_by_user_id == User.id)",
        overlaps="approved_by_user,calculated_by_user,contract,customer,organization"
    )
    voided_by_user: Mapped[Optional["User"]] = relationship(
        "User",
        foreign_keys=[organization_id, voided_by_user_id],
        primaryjoin="and_(BillingRun.organization_id == User.organization_id, BillingRun.voided_by_user_id == User.id)",
        overlaps="approved_by_user,calculated_by_user,contract,customer,finalized_by_user,organization"
    )
    charge_lines: Mapped[List["BillingChargeLine"]] = relationship(
        "BillingChargeLine",
        back_populates="billing_run",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="BillingChargeLine.created_at.asc()",
        overlaps="charge_lines"
    )
    invoice: Mapped[Optional["Invoice"]] = relationship(
        "Invoice",
        back_populates="billing_run",
        uselist=False,
        foreign_keys="[Invoice.organization_id, Invoice.billing_run_id]",
        primaryjoin="and_(BillingRun.organization_id == Invoice.organization_id, BillingRun.id == Invoice.billing_run_id)",
        overlaps="organization"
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
            ["organization_id", "approved_by_user_id"],
            ["users.organization_id", "users.id"],
            ondelete="SET NULL",
            name="fk_billing_runs_org_appr_user"
        ),
        ForeignKeyConstraint(
            ["organization_id", "finalized_by_user_id"],
            ["users.organization_id", "users.id"],
            ondelete="SET NULL",
            name="fk_billing_runs_org_fin_user"
        ),
        ForeignKeyConstraint(
            ["organization_id", "voided_by_user_id"],
            ["users.organization_id", "users.id"],
            ondelete="SET NULL",
            name="fk_billing_runs_org_void_user"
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
        Index(
            "uq_charge_lines_active_event",
            "organization_id",
            "billable_event_id",
            unique=True,
            postgresql_where=text("billable_event_id IS NOT NULL AND status != 'CANCELLED'"),
            sqlite_where=text("billable_event_id IS NOT NULL AND status != 'CANCELLED'"),
        ),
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
        default=lambda: datetime.now(timezone.utc),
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


class Invoice(Base, TimestampMixin):
    """
    Official commercial Tax Invoice or Credit Note header.
    Generated upon billing run finalization. Immutable once issued.
    """
    __tablename__ = "invoices"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
        index=True
    )
    billing_run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("billing_runs.id", ondelete="RESTRICT"),
        nullable=False,
        index=True
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("customers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True
    )
    original_invoice_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        nullable=True,
        index=True
    )

    invoice_number: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    invoice_type: Mapped[InvoiceType] = mapped_column(
        Enum(InvoiceType, native_enum=False),
        nullable=False,
        index=True
    )
    status: Mapped[InvoiceStatus] = mapped_column(
        Enum(InvoiceStatus, native_enum=False),
        default=InvoiceStatus.ISSUED,
        nullable=False,
        index=True
    )

    invoice_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    due_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    currency: Mapped[str] = mapped_column(String(3), default="INR", nullable=False)

    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)

    # Financial Header Totals
    subtotal: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    cgst_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    sgst_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    igst_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    total_tax_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    # Payment Tracking (Controlled by Phase 4C.3.4)
    paid_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    balance_due: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    # Immutably Frozen Customer Profile Snapshot
    customer_legal_name: Mapped[str] = mapped_column(String(255), nullable=False)
    customer_trade_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    customer_gstin: Mapped[Optional[str]] = mapped_column(String(15), nullable=True)
    customer_pan: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    customer_state_code: Mapped[str] = mapped_column(String(2), nullable=False)
    customer_billing_address: Mapped[str] = mapped_column(Text, nullable=False)

    # Immutably Frozen Organization Profile Snapshot
    org_legal_name: Mapped[str] = mapped_column(String(255), nullable=False)
    org_trade_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    org_gstin: Mapped[str] = mapped_column(String(15), nullable=False)
    org_pan: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    org_state_code: Mapped[str] = mapped_column(String(2), nullable=False)
    org_billing_address: Mapped[str] = mapped_column(Text, nullable=False)

    # Place of Supply Metadata
    place_of_supply_state_code: Mapped[str] = mapped_column(String(2), nullable=False)
    is_inter_state: Mapped[bool] = mapped_column(Boolean, nullable=False)

    issued_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True, index=True)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Relationships
    organization: Mapped["Organization"] = relationship("Organization")
    customer: Mapped["Customer"] = relationship(
        "Customer",
        foreign_keys=[organization_id, customer_id],
        primaryjoin="and_(Invoice.organization_id == Customer.organization_id, Invoice.customer_id == Customer.id)",
        overlaps="billing_run,customer,invoice,organization"
    )
    billing_run: Mapped["BillingRun"] = relationship(
        "BillingRun",
        back_populates="invoice",
        foreign_keys=[organization_id, billing_run_id],
        primaryjoin="and_(Invoice.organization_id == BillingRun.organization_id, Invoice.billing_run_id == BillingRun.id)",
        overlaps="customer,invoice,organization"
    )
    lines: Mapped[List["InvoiceLine"]] = relationship(
        "InvoiceLine",
        back_populates="invoice",
        cascade="all, delete-orphan",
        passive_deletes=True,
        foreign_keys="[InvoiceLine.organization_id, InvoiceLine.invoice_id]",
        primaryjoin="and_(Invoice.organization_id == InvoiceLine.organization_id, Invoice.id == InvoiceLine.invoice_id)",
        order_by="InvoiceLine.line_number.asc()",
        overlaps="charge_line,organization"
    )
    original_invoice: Mapped[Optional["Invoice"]] = relationship(
        "Invoice",
        remote_side=[id],
        foreign_keys=[original_invoice_id],
    )
    issued_by_user: Mapped[Optional["User"]] = relationship(
        "User",
        foreign_keys=[organization_id, issued_by_user_id],
        primaryjoin="and_(Invoice.organization_id == User.organization_id, Invoice.issued_by_user_id == User.id)",
        overlaps="billing_run,customer,invoice,organization"
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_invoices_org_id"),
        UniqueConstraint("organization_id", "invoice_number", name="uq_invoices_org_number"),
        UniqueConstraint("organization_id", "billing_run_id", name="uq_invoices_org_run"),
        UniqueConstraint("organization_id", "customer_id", "id", name="uq_invoices_org_customer_id"),
        ForeignKeyConstraint(
            ["organization_id", "customer_id"],
            ["customers.organization_id", "customers.id"],
            ondelete="RESTRICT",
            name="fk_invoices_org_customer"
        ),
        ForeignKeyConstraint(
            ["organization_id", "billing_run_id"],
            ["billing_runs.organization_id", "billing_runs.id"],
            ondelete="RESTRICT",
            name="fk_invoices_org_billing_run"
        ),
        ForeignKeyConstraint(
            ["organization_id", "issued_by_user_id"],
            ["users.organization_id", "users.id"],
            ondelete="SET NULL",
            name="fk_invoices_org_issued_user"
        ),
        ForeignKeyConstraint(
            ["organization_id", "customer_id", "original_invoice_id"],
            ["invoices.organization_id", "invoices.customer_id", "invoices.id"],
            ondelete="RESTRICT",
            name="fk_invoices_org_cust_orig_invoice"
        ),
        CheckConstraint("balance_due = total_amount - paid_amount", name="chk_invoice_balance_due"),
        Index("ix_invoices_lookup", "organization_id", "customer_id", "invoice_date"),
    )

    def __repr__(self) -> str:
        return f"<Invoice {self.invoice_number} [{self.invoice_type.value} - {self.status.value}]: Total {self.total_amount}>"


class InvoiceLine(Base):
    """
    Immutable line item snapshot copied from BillingChargeLine on invoice issuance.
    Itemizes service description, SAC code, quantity, rate, and GST tax breakdowns.
    """
    __tablename__ = "invoice_lines"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
        index=True
    )
    invoice_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("invoices.id", ondelete="RESTRICT"),
        nullable=False,
        index=True
    )
    charge_line_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("billing_charge_lines.id", ondelete="RESTRICT"),
        nullable=False,
        index=True
    )

    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    charge_type: Mapped[TariffChargeType] = mapped_column(
        Enum(TariffChargeType, native_enum=False),
        nullable=False,
        index=True
    )
    sac_code: Mapped[str] = mapped_column(String(10), default="996721", nullable=False)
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
        nullable=False
    )
    tax_rate: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2), nullable=True)

    cgst_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("0.00"), nullable=False)
    cgst_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    sgst_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("0.00"), nullable=False)
    sgst_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    igst_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("0.00"), nullable=False)
    igst_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)

    tax_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    # Relationships
    invoice: Mapped["Invoice"] = relationship(
        "Invoice",
        back_populates="lines",
        foreign_keys=[organization_id, invoice_id],
        primaryjoin="and_(InvoiceLine.organization_id == Invoice.organization_id, InvoiceLine.invoice_id == Invoice.id)",
        overlaps="charge_line,organization"
    )
    charge_line: Mapped["BillingChargeLine"] = relationship(
        "BillingChargeLine",
        foreign_keys=[organization_id, charge_line_id],
        primaryjoin="and_(InvoiceLine.organization_id == BillingChargeLine.organization_id, InvoiceLine.charge_line_id == BillingChargeLine.id)",
        overlaps="invoice,organization"
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_invoice_lines_org_id"),
        UniqueConstraint("organization_id", "invoice_id", "line_number", name="uq_invoice_lines_org_inv_line"),
        UniqueConstraint("organization_id", "charge_line_id", name="uq_invoice_lines_org_charge_line"),
        ForeignKeyConstraint(
            ["organization_id", "invoice_id"],
            ["invoices.organization_id", "invoices.id"],
            ondelete="RESTRICT",
            name="fk_invoice_lines_org_invoice"
        ),
        ForeignKeyConstraint(
            ["organization_id", "charge_line_id"],
            ["billing_charge_lines.organization_id", "billing_charge_lines.id"],
            ondelete="RESTRICT",
            name="fk_invoice_lines_org_charge_line"
        ),
        Index("ix_invoice_lines_invoice", "organization_id", "invoice_id"),
    )

    def __repr__(self) -> str:
        return f"<InvoiceLine #{self.line_number}: {self.description} ({self.total_amount})>"


class InvoiceSequence(Base):
    """
    Atomic sequence counter for gap-free document numbering.
    Scoped by organization, fiscal year (e.g. 2026-27), and invoice type.
    """
    __tablename__ = "invoice_sequences"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    fiscal_year: Mapped[str] = mapped_column(String(10), nullable=False)
    invoice_type: Mapped[InvoiceType] = mapped_column(
        Enum(InvoiceType, native_enum=False),
        nullable=False
    )
    last_number: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # Relationships
    organization: Mapped["Organization"] = relationship("Organization")

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_invoice_sequences_org_id"),
        UniqueConstraint(
            "organization_id", "fiscal_year", "invoice_type",
            name="uq_invoice_sequences_org_fy_type"
        ),
        ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            ondelete="CASCADE",
            name="fk_invoice_sequences_organization"
        ),
        CheckConstraint("last_number >= 0", name="chk_invoice_seq_non_negative"),
    )

    def __repr__(self) -> str:
        return f"<InvoiceSequence {self.fiscal_year} [{self.invoice_type.value}]: {self.last_number}>"


class InternalCreditAdjustment(Base):
    """
    Durable, structured record for internal credit adjustments arising from negative
    billing runs that cannot qualify for a statutory GST Credit Note (Case B / AUD-3-01).
    Tracks status, monetary amount, customer ledger linkage, and audit provenance.
    """
    __tablename__ = "internal_credit_adjustments"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
        index=True
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    billing_run_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    ledger_entry_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True, index=True)

    adjustment_number: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    status: Mapped[InternalAdjustmentStatus] = mapped_column(
        Enum(InternalAdjustmentStatus, native_enum=False),
        default=InternalAdjustmentStatus.PENDING_CA_RECONCILIATION,
        nullable=False,
        index=True
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="INR", nullable=False)

    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False
    )
    reconciled_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True, index=True)
    reconciled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    resolution_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Relationships
    organization: Mapped["Organization"] = relationship("Organization")
    customer: Mapped["Customer"] = relationship("Customer", overlaps="organization")
    billing_run: Mapped["BillingRun"] = relationship("BillingRun", overlaps="customer,organization")
    ledger_entry: Mapped[Optional["CustomerLedgerEntry"]] = relationship("CustomerLedgerEntry", overlaps="billing_run,customer,organization")
    created_by_user: Mapped[Optional["User"]] = relationship(
        "User",
        foreign_keys=[organization_id, created_by_user_id],
        primaryjoin="and_(InternalCreditAdjustment.organization_id == User.organization_id, InternalCreditAdjustment.created_by_user_id == User.id)",
        overlaps="billing_run,created_by_user,customer,ledger_entry,organization"
    )
    reconciled_by_user: Mapped[Optional["User"]] = relationship(
        "User",
        foreign_keys=[organization_id, reconciled_by_user_id],
        primaryjoin="and_(InternalCreditAdjustment.organization_id == User.organization_id, InternalCreditAdjustment.reconciled_by_user_id == User.id)",
        overlaps="billing_run,created_by_user,customer,ledger_entry,organization,reconciled_by_user"
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_internal_credit_adjustments_org_id"),
        UniqueConstraint("organization_id", "billing_run_id", name="uq_internal_credit_adjustments_org_run"),
        UniqueConstraint("organization_id", "adjustment_number", name="uq_internal_credit_adjustments_org_number"),
        ForeignKeyConstraint(
            ["organization_id", "customer_id"],
            ["customers.organization_id", "customers.id"],
            ondelete="RESTRICT",
            name="fk_ica_org_customer"
        ),
        ForeignKeyConstraint(
            ["organization_id", "billing_run_id"],
            ["billing_runs.organization_id", "billing_runs.id"],
            ondelete="RESTRICT",
            name="fk_ica_org_billing_run"
        ),
        ForeignKeyConstraint(
            ["organization_id", "ledger_entry_id"],
            ["customer_ledger_entries.organization_id", "customer_ledger_entries.id"],
            ondelete="RESTRICT",
            name="fk_ica_org_ledger_entry"
        ),
        ForeignKeyConstraint(
            ["organization_id", "created_by_user_id"],
            ["users.organization_id", "users.id"],
            ondelete="SET NULL",
            name="fk_ica_org_created_user"
        ),
        ForeignKeyConstraint(
            ["organization_id", "reconciled_by_user_id"],
            ["users.organization_id", "users.id"],
            ondelete="SET NULL",
            name="fk_ica_org_reconciled_user"
        ),
        CheckConstraint("amount > 0", name="chk_ica_amount_positive"),
        Index("ix_ica_org_customer", "organization_id", "customer_id"),
    )

    def __repr__(self) -> str:
        return f"<InternalCreditAdjustment {self.adjustment_number}: {self.amount} {self.currency} [{self.status.value}]>"


class PaymentReceipt(Base, TimestampMixin):
    """
    Cash and banking receipts for customer invoice settlement and unallocated on-account credits.
    """
    __tablename__ = "payment_receipts"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
        index=True
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("customers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True
    )
    receipt_number: Mapped[str] = mapped_column(String(50), nullable=False)
    payment_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    payment_mode: Mapped[PaymentMode] = mapped_column(
        Enum(PaymentMode, native_enum=False),
        nullable=False,
        index=True
    )
    reference_number: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    bank_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    unallocated_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="INR", nullable=False)
    status: Mapped[PaymentReceiptStatus] = mapped_column(
        Enum(PaymentReceiptStatus, native_enum=False),
        default=PaymentReceiptStatus.RECORDED,
        nullable=False,
        index=True
    )
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    ledger_entry_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("customer_ledger_entries.id", ondelete="RESTRICT"),
        nullable=True
    )
    recorded_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True
    )
    cancelled_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True
    )
    cancelled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    cancellation_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    allocations: Mapped[List["PaymentAllocation"]] = relationship(
        "PaymentAllocation",
        back_populates="receipt",
        cascade="all, delete-orphan",
        passive_deletes=True,
        foreign_keys="[PaymentAllocation.organization_id, PaymentAllocation.payment_receipt_id]",
        primaryjoin="and_(PaymentReceipt.organization_id == PaymentAllocation.organization_id, PaymentReceipt.id == PaymentAllocation.payment_receipt_id)",
    )
    customer: Mapped["Customer"] = relationship(
        "Customer",
        foreign_keys=[organization_id, customer_id],
        primaryjoin="and_(PaymentReceipt.organization_id == Customer.organization_id, PaymentReceipt.customer_id == Customer.id)",
        overlaps="organization",
    )
    ledger_entry: Mapped[Optional["CustomerLedgerEntry"]] = relationship(
        "CustomerLedgerEntry",
        foreign_keys=[organization_id, ledger_entry_id],
        primaryjoin="and_(PaymentReceipt.organization_id == CustomerLedgerEntry.organization_id, PaymentReceipt.ledger_entry_id == CustomerLedgerEntry.id)",
        overlaps="customer,organization",
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_payment_receipts_org_id"),
        UniqueConstraint("organization_id", "receipt_number", name="uq_payment_receipts_org_number"),
        ForeignKeyConstraint(
            ["organization_id", "customer_id"],
            ["customers.organization_id", "customers.id"],
            ondelete="RESTRICT",
            name="fk_receipt_org_customer"
        ),
        ForeignKeyConstraint(
            ["organization_id", "ledger_entry_id"],
            ["customer_ledger_entries.organization_id", "customer_ledger_entries.id"],
            ondelete="RESTRICT",
            name="fk_receipt_org_ledger_entry"
        ),
        CheckConstraint("amount > 0", name="chk_payment_receipts_amount_positive"),
        CheckConstraint("unallocated_amount >= 0", name="chk_payment_receipts_unallocated_non_negative"),
        CheckConstraint("unallocated_amount <= amount", name="chk_payment_receipts_unallocated_le_amount"),
        Index("ix_payment_receipts_org_customer_date", "organization_id", "customer_id", "payment_date"),
    )

    def __repr__(self) -> str:
        return f"<PaymentReceipt {self.receipt_number}: {self.amount} {self.currency} [{self.status.value}]>"


class PaymentAllocation(Base):
    """
    Mapping and balance deduction between a PaymentReceipt and target Invoice.
    """
    __tablename__ = "payment_allocations"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
        index=True
    )
    payment_receipt_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("payment_receipts.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    invoice_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("invoices.id", ondelete="RESTRICT"),
        nullable=False,
        index=True
    )
    allocated_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    allocated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False
    )
    allocated_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True
    )
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    receipt: Mapped["PaymentReceipt"] = relationship(
        "PaymentReceipt",
        back_populates="allocations",
        foreign_keys="[PaymentAllocation.organization_id, PaymentAllocation.payment_receipt_id]",
        primaryjoin="and_(PaymentAllocation.organization_id == PaymentReceipt.organization_id, PaymentAllocation.payment_receipt_id == PaymentReceipt.id)",
    )
    invoice: Mapped["Invoice"] = relationship(
        "Invoice",
        foreign_keys="[PaymentAllocation.organization_id, PaymentAllocation.invoice_id]",
        primaryjoin="and_(PaymentAllocation.organization_id == Invoice.organization_id, PaymentAllocation.invoice_id == Invoice.id)",
        overlaps="allocations,receipt",
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "payment_receipt_id"],
            ["payment_receipts.organization_id", "payment_receipts.id"],
            ondelete="CASCADE",
            name="fk_alloc_org_receipt"
        ),
        ForeignKeyConstraint(
            ["organization_id", "invoice_id"],
            ["invoices.organization_id", "invoices.id"],
            ondelete="RESTRICT",
            name="fk_alloc_org_invoice"
        ),
        CheckConstraint("allocated_amount > 0", name="chk_payment_allocations_amount_positive"),
        Index("ix_payment_allocations_org_receipt", "organization_id", "payment_receipt_id"),
        Index("ix_payment_allocations_org_invoice", "organization_id", "invoice_id"),
    )

    def __repr__(self) -> str:
        return f"<PaymentAllocation receipt={self.payment_receipt_id} -> invoice={self.invoice_id}: {self.allocated_amount}>"


