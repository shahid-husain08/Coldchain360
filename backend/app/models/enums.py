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


class OutwardOrderStatus(str, Enum):
    DRAFT = "DRAFT"
    CONFIRMED = "CONFIRMED"
    PARTIALLY_DISPATCHED = "PARTIALLY_DISPATCHED"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class DispatchStatus(str, Enum):
    DRAFT = "DRAFT"
    PICKING = "PICKING"
    PICKED = "PICKED"
    DISPATCHED = "DISPATCHED"
    PARTIALLY_RETURNED = "PARTIALLY_RETURNED"
    RETURNED_TO_STOCK = "RETURNED_TO_STOCK"
    CANCELLED = "CANCELLED"


class GatePassStatus(str, Enum):
    ISSUED = "ISSUED"
    DEPARTED = "DEPARTED"
    CANCELLED_AT_GATE = "CANCELLED_AT_GATE"


class ReturnCondition(str, Enum):
    GOOD = "GOOD"
    QUARANTINE = "QUARANTINE"
    DAMAGED = "DAMAGED"


class BillingFrequency(str, Enum):
    DAILY = "DAILY"
    WEEKLY = "WEEKLY"
    MONTHLY = "MONTHLY"
    SEASONAL = "SEASONAL"


class ProRataBasis(str, Enum):
    ACTUAL_DAYS = "ACTUAL_DAYS"
    FIXED_30 = "FIXED_30"


class TariffChargeType(str, Enum):
    STORAGE = "STORAGE"
    INWARD_HANDLING = "INWARD_HANDLING"
    OUTWARD_HANDLING = "OUTWARD_HANDLING"
    LOADING = "LOADING"
    UNLOADING = "UNLOADING"
    WEIGHBRIDGE = "WEIGHBRIDGE"
    PACKING = "PACKING"
    RESERVATION_HOLD = "RESERVATION_HOLD"
    RESTOCKING_FEE = "RESTOCKING_FEE"
    OTHER = "OTHER"


class RateUnit(str, Enum):
    BAG = "BAG"
    CRATE = "CRATE"
    KG = "KG"
    QUINTAL = "QUINTAL"
    TONNE = "TONNE"
    DAY = "DAY"
    MONTH = "MONTH"
    SEASON = "SEASON"
    VEHICLE = "VEHICLE"
    SLOT = "SLOT"
    FIXED = "FIXED"


class ContractStatus(str, Enum):
    DRAFT = "DRAFT"
    ACTIVE = "ACTIVE"
    EXPIRED = "EXPIRED"
    TERMINATED = "TERMINATED"


class TaxCategory(str, Enum):
    EXEMPT = "EXEMPT"
    TAXABLE = "TAXABLE"
    NIL_RATED = "NIL_RATED"
    NON_GST = "NON_GST"
    PENDING_CLASSIFICATION = "PENDING_CLASSIFICATION"
