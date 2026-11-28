import uuid
from typing import List, Optional, TYPE_CHECKING
from sqlalchemy import String, Boolean, Text, Enum, ForeignKey, ForeignKeyConstraint, CheckConstraint, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base, TimestampMixin
from app.models.enums import OrganizationStatus, UserRole

if TYPE_CHECKING:
    from app.models.warehouse import Warehouse
    from app.models.customer import Customer
    from app.models.refresh_session import RefreshSession
    from app.models.commercial import TariffPlan, CustomerContract, CustomerTariffAssignment


class Organization(Base, TimestampMixin):
    """Multi-tenant organization account (Cold Storage business)."""
    __tablename__ = "organizations"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    code: Mapped[str] = mapped_column(String(50), nullable=False, unique=True, index=True)
    status: Mapped[OrganizationStatus] = mapped_column(
        Enum(OrganizationStatus, native_enum=False),
        default=OrganizationStatus.ACTIVE,
        nullable=False
    )

    # Commercial & GST Tax Profile
    legal_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    trade_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    gstin: Mapped[Optional[str]] = mapped_column(String(15), nullable=True, index=True)
    pan: Mapped[Optional[str]] = mapped_column(String(10), nullable=True, index=True)
    state_code: Mapped[Optional[str]] = mapped_column(String(2), nullable=True)
    registered_address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    billing_address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    bank_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    bank_account_number: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    bank_ifsc: Mapped[Optional[str]] = mapped_column(String(11), nullable=True)
    bank_branch: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    billing_contact_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    billing_contact_phone: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    # Relationships
    users: Mapped[List["User"]] = relationship(
        "User",
        back_populates="organization",
        cascade="all, delete-orphan"
    )
    warehouses: Mapped[List["Warehouse"]] = relationship(
        "Warehouse",
        back_populates="organization",
        cascade="all, delete-orphan"
    )
    customers: Mapped[List["Customer"]] = relationship(
        "Customer",
        back_populates="organization",
        cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Organization {self.name} (Code: {self.code})>"


class User(Base, TimestampMixin):
    """User account scoped to an organization with Role-Based Access Control."""
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole, native_enum=False),
        default=UserRole.STAFF,
        nullable=False
    )
    registration_id: Mapped[str] = mapped_column(
        String(32),
        unique=True,
        nullable=False,
        default=lambda: f"CC360-USR-{uuid.uuid4().hex[:6].upper()}"
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    customer_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        nullable=True,
        index=True
    )

    # Relationships
    organization: Mapped["Organization"] = relationship("Organization", back_populates="users")
    customer: Mapped[Optional["Customer"]] = relationship(
        "Customer",
        foreign_keys=[organization_id, customer_id],
        primaryjoin="and_(User.organization_id == Customer.organization_id, User.customer_id == Customer.id)",
        overlaps="organization,users"
    )
    refresh_sessions: Mapped[List["RefreshSession"]] = relationship(
        "RefreshSession",
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "email", name="uq_users_organization_email"),
        UniqueConstraint("organization_id", "id", name="uq_users_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "customer_id"],
            ["customers.organization_id", "customers.id"],
            ondelete="RESTRICT",
            name="fk_users_org_customer"
        ),
        CheckConstraint(
            "(role != 'CUSTOMER') OR (customer_id IS NOT NULL)",
            name="chk_users_customer_role_mapping"
        ),
        CheckConstraint(
            "(role != 'SUPER_ADMIN') OR (organization_id IN ('00000000-0000-0000-0000-000000000001', '00000000000000000000000000000001'))",
            name="ck_users_super_admin_org"
        ),
        CheckConstraint(
            "(organization_id NOT IN ('00000000-0000-0000-0000-000000000001', '00000000000000000000000000000001')) OR (role = 'SUPER_ADMIN')",
            name="ck_users_system_org_role"
        ),
    )

    def __repr__(self) -> str:
        return f"<User {self.email} (Role: {self.role.value})>"

