from enum import Enum


class UserRole(str, Enum):
    OWNER = "OWNER"
    WAREHOUSE_MANAGER = "WAREHOUSE_MANAGER"
    STAFF = "STAFF"
    CUSTOMER = "CUSTOMER"


class OrganizationStatus(str, Enum):
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    SUSPENDED = "SUSPENDED"


class CapacityUnit(str, Enum):
    BAGS = "BAGS"
    KG = "KG"
    CRATES = "CRATES"


class SlotStatus(str, Enum):
    AVAILABLE = "AVAILABLE"
    PARTIAL = "PARTIAL"
    OCCUPIED = "OCCUPIED"
    RESERVED = "RESERVED"
    MAINTENANCE = "MAINTENANCE"
    INACTIVE = "INACTIVE"


class CustomerStatus(str, Enum):
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    SUSPENDED = "SUSPENDED"


class CustomerType(str, Enum):
    FARMER = "FARMER"
    TRADER = "TRADER"
    BUSINESS = "BUSINESS"
    OTHER = "OTHER"


class BookingStatus(str, Enum):
    PENDING = "PENDING"
    CONFIRMED = "CONFIRMED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"
    PARTIALLY_RECEIVED = "PARTIALLY_RECEIVED"
    COMPLETED = "COMPLETED"


class GoodsReceiptStatus(str, Enum):
    DRAFT = "DRAFT"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"
    RECEIVED = "RECEIVED"  # Legacy compatibility alias for APPROVED


class BatchStatus(str, Enum):
    ACTIVE = "ACTIVE"
    QUARANTINE = "QUARANTINE"
    DAMAGED = "DAMAGED"
    DEPLETED = "DEPLETED"
    # Legacy compatibility aliases
    QUARANTINED = "QUARANTINE"
    CONDEMNED = "DAMAGED"


class PhysicalCountStatus(str, Enum):
    DRAFT = "DRAFT"
    SUBMITTED = "SUBMITTED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    POSTED = "POSTED"


class StockMovementType(str, Enum):
    INWARD = "INWARD"
    OUTWARD = "OUTWARD"
    TRANSFER = "TRANSFER"
    ADJUSTMENT = "ADJUSTMENT"

