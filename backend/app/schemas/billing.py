import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field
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


# ============================================================================
# Billable Event Schemas
# ============================================================================

class BillableEventBase(BaseModel):
    customer_id: uuid.UUID
    warehouse_id: Optional[uuid.UUID] = None
    event_type: BillableEventType
    source_entity_type: str
    source_entity_id: uuid.UUID
    source_line_id: Optional[uuid.UUID] = None
    event_timestamp: datetime
    billing_date: date
    quantity: Decimal = Field(..., max_digits=12, decimal_places=2)
    unit: str
    commodity: Optional[str] = None
    variety: Optional[str] = None
    idempotency_key: str
    status: BillableEventStatus = BillableEventStatus.PENDING
    parent_event_id: Optional[uuid.UUID] = None
    metadata_json: Optional[Dict[str, Any]] = None


class BillableEventRead(BillableEventBase):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    created_by_user_id: Optional[uuid.UUID] = None
    created_at: datetime


class BillableEventList(BaseModel):
    items: List[BillableEventRead]
    total: int


# ============================================================================
# Daily Storage Snapshot Schemas
# ============================================================================

class DailyStorageSnapshotBase(BaseModel):
    customer_id: uuid.UUID
    warehouse_id: Optional[uuid.UUID] = None
    batch_id: uuid.UUID
    snapshot_date: date
    closing_quantity: Decimal = Field(..., ge=0, max_digits=12, decimal_places=2)
    unit: str
    commodity: str
    reconciled_from_movements: bool = True
    metadata_json: Optional[Dict[str, Any]] = None


class DailyStorageSnapshotRead(DailyStorageSnapshotBase):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    created_at: datetime


class DailyStorageSnapshotList(BaseModel):
    items: List[DailyStorageSnapshotRead]
    total: int


# ============================================================================
# Billing Run & Charge Line Schemas
# ============================================================================

class BillingChargeLineBase(BaseModel):
    billable_event_id: Optional[uuid.UUID] = None
    batch_id: Optional[uuid.UUID] = None
    charge_type: TariffChargeType
    status: ChargeLineStatus = ChargeLineStatus.DRAFT
    description: str
    commodity: Optional[str] = None
    batch_number: Optional[str] = None
    quantity: Decimal = Field(..., max_digits=12, decimal_places=2)
    unit: str
    days_billed: int = Field(0, ge=0)
    unit_rate: Decimal = Field(..., ge=0, max_digits=12, decimal_places=4)
    rate_basis: BillingFrequency
    subtotal: Decimal = Field(..., ge=0, max_digits=12, decimal_places=2)
    tax_category: TaxCategory = TaxCategory.PENDING_CLASSIFICATION
    tax_rate: Optional[Decimal] = Field(None, ge=0, le=100, max_digits=5, decimal_places=2)
    tax_amount: Decimal = Field(Decimal("0.00"), ge=0, max_digits=12, decimal_places=2)
    total_amount: Decimal = Field(..., ge=0, max_digits=12, decimal_places=2)
    tariff_rate_item_id: Optional[uuid.UUID] = None
    rate_snapshot: Optional[Dict[str, Any]] = None


class BillingChargeLineRead(BillingChargeLineBase):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    billing_run_id: uuid.UUID
    created_at: datetime


class BillingRunBase(BaseModel):
    customer_id: uuid.UUID
    contract_id: Optional[uuid.UUID] = None
    period_start: date
    period_end: date
    notes: Optional[str] = None


class BillingRunRead(BillingRunBase):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    run_number: str
    status: BillingRunStatus
    calculation_version: int
    subtotal: Decimal
    tax_amount: Decimal
    total_amount: Decimal
    calculated_by_user_id: Optional[uuid.UUID] = None
    calculated_at: Optional[datetime] = None
    finalized_by_user_id: Optional[uuid.UUID] = None
    finalized_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
    charge_lines: List[BillingChargeLineRead] = []


class BillingRunList(BaseModel):
    items: List[BillingRunRead]
    total: int


# ============================================================================
# Customer Ledger Entry Schemas
# ============================================================================

class CustomerLedgerEntryBase(BaseModel):
    customer_id: uuid.UUID
    entry_date: date
    entry_type: LedgerEntryType
    reference_type: LedgerReferenceType
    reference_id: Optional[uuid.UUID] = None
    amount: Decimal = Field(..., gt=0, max_digits=12, decimal_places=2)
    running_balance: Decimal = Field(..., max_digits=12, decimal_places=2)
    description: str


class CustomerLedgerEntryRead(CustomerLedgerEntryBase):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    created_by_user_id: Optional[uuid.UUID] = None
    created_at: datetime


class CustomerLedgerEntryList(BaseModel):
    items: List[CustomerLedgerEntryRead]
    total: int
