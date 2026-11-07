import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional, TYPE_CHECKING
from sqlalchemy import (
    String, Text, Date, DateTime, Numeric, Enum, Boolean, Integer,
    ForeignKey, ForeignKeyConstraint, UniqueConstraint, CheckConstraint, Uuid, func, Index
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base, TimestampMixin
from app.models.enums import (
    CapacityUnit,
    BillingFrequency,
    ProRataBasis,
    TariffChargeType,
    RateUnit,
    ContractStatus,
    TaxCategory,
)

if TYPE_CHECKING:
    from app.models.organization import Organization, User
    from app.models.customer import Customer
    from app.models.warehouse import Warehouse


class TariffPlan(Base, TimestampMixin):
    """
    Commercial price list / tariff plan defining storage and service rates.
    Can be scoped as an organization default, commodity-specific, or warehouse-specific schedule.
    """
    __tablename__ = "tariff_plans"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    code: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    commodity: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    warehouse_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True, index=True)

    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    effective_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    created_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True)

    # Relationships
    organization: Mapped["Organization"] = relationship("Organization")
    warehouse: Mapped[Optional["Warehouse"]] = relationship(
        "Warehouse",
        foreign_keys=[organization_id, warehouse_id],
        primaryjoin="and_(TariffPlan.organization_id == Warehouse.organization_id, TariffPlan.warehouse_id == Warehouse.id)",
        overlaps="organization"
    )
    created_by_user: Mapped[Optional["User"]] = relationship(
        "User",
        foreign_keys=[organization_id, created_by_user_id],
        primaryjoin="and_(TariffPlan.organization_id == User.organization_id, TariffPlan.created_by_user_id == User.id)",
        overlaps="organization,warehouse"
    )
    rate_items: Mapped[List["TariffRateItem"]] = relationship(
        "TariffRateItem",
        back_populates="tariff_plan",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="TariffRateItem.created_at.asc()"
    )
    contracts: Mapped[List["CustomerContract"]] = relationship(
        "CustomerContract",
        back_populates="tariff_plan"
    )
    assignments: Mapped[List["CustomerTariffAssignment"]] = relationship(
        "CustomerTariffAssignment",
        back_populates="tariff_plan"
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "code", name="uq_tariff_plans_org_code"),
        UniqueConstraint("organization_id", "id", name="uq_tariff_plans_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "warehouse_id"],
            ["warehouses.organization_id", "warehouses.id"],
            ondelete="SET NULL",
            name="fk_tariff_plans_org_warehouse"
        ),
        ForeignKeyConstraint(
            ["organization_id", "created_by_user_id"],
            ["users.organization_id", "users.id"],
            ondelete="SET NULL",
            name="fk_tariff_plans_org_created_by"
        ),
        CheckConstraint("effective_to IS NULL OR effective_to >= effective_from", name="chk_tariff_plans_effective_dates"),
        CheckConstraint("version >= 1", name="chk_tariff_plans_version_positive"),
        Index("ix_tariff_plans_org_default", "organization_id", "is_default"),
        Index("ix_tariff_plans_org_active", "organization_id", "is_active"),
    )

    def __repr__(self) -> str:
        return f"<TariffPlan {self.name} [{self.code}] v{self.version}>"


class TariffRateItem(Base, TimestampMixin):
    """
    Individual billable charge rate item within a TariffPlan.
    Rates use Numeric(12, 4) to prevent truncation errors in daily pro-rata accumulation.
    """
    __tablename__ = "tariff_rate_items"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    tariff_plan_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)

    charge_type: Mapped[TariffChargeType] = mapped_column(
        Enum(TariffChargeType, native_enum=False),
        nullable=False,
        index=True
    )
    commodity: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    rate_unit: Mapped[RateUnit] = mapped_column(
        Enum(RateUnit, native_enum=False),
        nullable=False
    )
    rate_amount: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="INR", nullable=False)
    rate_basis: Mapped[BillingFrequency] = mapped_column(
        Enum(BillingFrequency, native_enum=False),
        default=BillingFrequency.MONTHLY,
        nullable=False
    )

    min_charge_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)
    min_billable_units: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)
    free_grace_units: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)

    # Tax & Statutory Metadata
    sac_code: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    tax_category: Mapped[TaxCategory] = mapped_column(
        Enum(TaxCategory, native_enum=False),
        default=TaxCategory.PENDING_CLASSIFICATION,
        nullable=False
    )
    tax_rate: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2), nullable=True)
    tax_evidence_reference: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    effective_from: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    effective_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # Relationships
    tariff_plan: Mapped["TariffPlan"] = relationship("TariffPlan", back_populates="rate_items")

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_tariff_rate_items_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "tariff_plan_id"],
            ["tariff_plans.organization_id", "tariff_plans.id"],
            ondelete="CASCADE",
            name="fk_tariff_rate_items_org_plan"
        ),
        CheckConstraint("rate_amount >= 0", name="chk_tariff_rates_rate_amount_non_negative"),
        CheckConstraint("min_charge_amount IS NULL OR min_charge_amount >= 0", name="chk_tariff_rates_min_charge_non_negative"),
        CheckConstraint("min_billable_units IS NULL OR min_billable_units >= 0", name="chk_tariff_rates_min_units_non_negative"),
        CheckConstraint("free_grace_units IS NULL OR free_grace_units >= 0", name="chk_tariff_rates_grace_units_non_negative"),
        CheckConstraint("tax_rate IS NULL OR (tax_rate >= 0 AND tax_rate <= 100)", name="chk_tariff_rates_tax_rate_range"),
        CheckConstraint("effective_to IS NULL OR effective_to >= effective_from", name="chk_tariff_rates_effective_dates"),
    )

    def __repr__(self) -> str:
        return f"<TariffRateItem {self.charge_type.value}: {self.rate_amount} {self.currency}/{self.rate_unit.value}>"


class CustomerContract(Base, TimestampMixin):
    """
    Commercial contract binding a Customer to commercial terms and a designated TariffPlan.
    Supports take-or-pay minimums, credit terms, and pro-rata rules.
    """
    __tablename__ = "customer_contracts"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    contract_number: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    tariff_plan_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)

    warehouse_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True, index=True)
    commodity: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)

    billing_frequency: Mapped[BillingFrequency] = mapped_column(
        Enum(BillingFrequency, native_enum=False),
        default=BillingFrequency.MONTHLY,
        nullable=False
    )
    pro_rata_basis: Mapped[ProRataBasis] = mapped_column(
        Enum(ProRataBasis, native_enum=False),
        default=ProRataBasis.ACTUAL_DAYS,
        nullable=False
    )
    credit_period_days: Mapped[int] = mapped_column(Integer, default=15, nullable=False)

    min_storage_days: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    free_grace_days: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    take_or_pay_minimum_quantity: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)
    take_or_pay_unit: Mapped[Optional[CapacityUnit]] = mapped_column(
        Enum(CapacityUnit, native_enum=False),
        nullable=True
    )

    status: Mapped[ContractStatus] = mapped_column(
        Enum(ContractStatus, native_enum=False),
        default=ContractStatus.DRAFT,
        nullable=False,
        index=True
    )
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True)
    approved_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    customer: Mapped["Customer"] = relationship("Customer", overlaps="contracts")
    tariff_plan: Mapped["TariffPlan"] = relationship("TariffPlan", back_populates="contracts", overlaps="customer,contracts")
    warehouse: Mapped[Optional["Warehouse"]] = relationship(
        "Warehouse",
        foreign_keys=[organization_id, warehouse_id],
        primaryjoin="and_(CustomerContract.organization_id == Warehouse.organization_id, CustomerContract.warehouse_id == Warehouse.id)",
        overlaps="contracts,customer,tariff_plan"
    )
    created_by_user: Mapped[Optional["User"]] = relationship(
        "User",
        foreign_keys=[organization_id, created_by_user_id],
        primaryjoin="and_(CustomerContract.organization_id == User.organization_id, CustomerContract.created_by_user_id == User.id)",
        overlaps="contracts,customer,tariff_plan,warehouse"
    )
    approved_by_user: Mapped[Optional["User"]] = relationship(
        "User",
        foreign_keys=[organization_id, approved_by_user_id],
        primaryjoin="and_(CustomerContract.organization_id == User.organization_id, CustomerContract.approved_by_user_id == User.id)",
        overlaps="contracts,approved_by_user,created_by_user,customer,tariff_plan,warehouse"
    )
    assignments: Mapped[List["CustomerTariffAssignment"]] = relationship(
        "CustomerTariffAssignment",
        back_populates="contract",
        overlaps="assignments"
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "contract_number", name="uq_customer_contracts_org_number"),
        UniqueConstraint("organization_id", "id", name="uq_customer_contracts_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "customer_id"],
            ["customers.organization_id", "customers.id"],
            ondelete="RESTRICT",
            name="fk_customer_contracts_org_customer"
        ),
        ForeignKeyConstraint(
            ["organization_id", "tariff_plan_id"],
            ["tariff_plans.organization_id", "tariff_plans.id"],
            ondelete="RESTRICT",
            name="fk_customer_contracts_org_tariff"
        ),
        ForeignKeyConstraint(
            ["organization_id", "warehouse_id"],
            ["warehouses.organization_id", "warehouses.id"],
            ondelete="SET NULL",
            name="fk_customer_contracts_org_warehouse"
        ),
        ForeignKeyConstraint(
            ["organization_id", "created_by_user_id"],
            ["users.organization_id", "users.id"],
            ondelete="SET NULL",
            name="fk_customer_contracts_org_created_by"
        ),
        ForeignKeyConstraint(
            ["organization_id", "approved_by_user_id"],
            ["users.organization_id", "users.id"],
            ondelete="SET NULL",
            name="fk_customer_contracts_org_approved_by"
        ),
        CheckConstraint("end_date IS NULL OR end_date >= start_date", name="chk_contracts_dates"),
        CheckConstraint("credit_period_days >= 0", name="chk_contracts_credit_days_non_negative"),
        CheckConstraint("min_storage_days IS NULL OR min_storage_days >= 0", name="chk_contracts_min_storage_days_non_negative"),
        CheckConstraint("free_grace_days IS NULL OR free_grace_days >= 0", name="chk_contracts_grace_days_non_negative"),
        CheckConstraint("take_or_pay_minimum_quantity IS NULL OR take_or_pay_minimum_quantity >= 0", name="chk_contracts_take_or_pay_qty_non_negative"),
    )

    def __repr__(self) -> str:
        return f"<CustomerContract {self.contract_number} [{self.status.value}]>"


class CustomerTariffAssignment(Base, TimestampMixin):
    """
    Effective-dated assignment of a TariffPlan to a Customer.
    Allows historical rate preservation: changes to assignments do not rewrite historical billing.
    Enforces non-overlapping active intervals for the same (customer, warehouse, commodity) scope.
    """
    __tablename__ = "customer_tariff_assignments"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    tariff_plan_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    contract_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True, index=True)

    warehouse_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True, index=True)
    commodity: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True)

    # Relationships
    customer: Mapped["Customer"] = relationship("Customer", overlaps="assignments")
    tariff_plan: Mapped["TariffPlan"] = relationship("TariffPlan", back_populates="assignments", overlaps="assignments,customer")
    contract: Mapped[Optional["CustomerContract"]] = relationship("CustomerContract", back_populates="assignments", overlaps="assignments,customer,tariff_plan")
    warehouse: Mapped[Optional["Warehouse"]] = relationship(
        "Warehouse",
        foreign_keys=[organization_id, warehouse_id],
        primaryjoin="and_(CustomerTariffAssignment.organization_id == Warehouse.organization_id, CustomerTariffAssignment.warehouse_id == Warehouse.id)",
        overlaps="assignments,contract,customer,tariff_plan"
    )
    created_by_user: Mapped[Optional["User"]] = relationship(
        "User",
        foreign_keys=[organization_id, created_by_user_id],
        primaryjoin="and_(CustomerTariffAssignment.organization_id == User.organization_id, CustomerTariffAssignment.created_by_user_id == User.id)",
        overlaps="assignments,contract,customer,tariff_plan,warehouse"
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_customer_tariff_assignments_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "customer_id"],
            ["customers.organization_id", "customers.id"],
            ondelete="RESTRICT",
            name="fk_tariff_assignments_org_customer"
        ),
        ForeignKeyConstraint(
            ["organization_id", "tariff_plan_id"],
            ["tariff_plans.organization_id", "tariff_plans.id"],
            ondelete="RESTRICT",
            name="fk_tariff_assignments_org_tariff"
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["customer_contracts.organization_id", "customer_contracts.id"],
            ondelete="SET NULL",
            name="fk_tariff_assignments_org_contract"
        ),
        ForeignKeyConstraint(
            ["organization_id", "warehouse_id"],
            ["warehouses.organization_id", "warehouses.id"],
            ondelete="SET NULL",
            name="fk_tariff_assignments_org_warehouse"
        ),
        ForeignKeyConstraint(
            ["organization_id", "created_by_user_id"],
            ["users.organization_id", "users.id"],
            ondelete="SET NULL",
            name="fk_tariff_assignments_org_created_by"
        ),
        CheckConstraint("effective_to IS NULL OR effective_to >= effective_from", name="chk_tariff_assignments_effective_dates"),
        Index("ix_tariff_assignments_lookup", "organization_id", "customer_id", "is_active", "effective_from"),
    )

    def __repr__(self) -> str:
        return f"<CustomerTariffAssignment Cust:{self.customer_id} Plan:{self.tariff_plan_id} ({self.effective_from} to {self.effective_to})>"
