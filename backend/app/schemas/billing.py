import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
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


class SnapshotDiscrepancySchema(BaseModel):
    batch_id: str
    batch_number: str
    snapshot_date: str
    severity: str
    code: str
    message: str
    reconstructed_quantity: str
    recorded_quantity: Optional[str] = None


class SnapshotGenerationResultSchema(BaseModel):
    business_date: str
    total_batches_evaluated: int
    snapshots_created: int
    snapshots_updated: int
    snapshots_unchanged: int
    depleted_snapshots_created: int
    batches_skipped: int
    discrepancies: List[SnapshotDiscrepancySchema] = []


class SnapshotRangeResultSchema(BaseModel):
    start_date: str
    end_date: str
    days_processed: int
    total_snapshots_created: int
    total_snapshots_updated: int
    total_snapshots_unchanged: int
    total_discrepancies_count: int
    discrepancies: List[SnapshotDiscrepancySchema] = []
    daily_summaries: List[SnapshotGenerationResultSchema] = []


class DailyStorageSnapshotGenerateRequest(BaseModel):
    business_date: date
    warehouse_id: Optional[uuid.UUID] = None
    customer_id: Optional[uuid.UUID] = None
    batch_id: Optional[uuid.UUID] = None
    tz_name: str = "Asia/Kolkata"
    force_recalculate: bool = False


class DailyStorageSnapshotRangeRequest(BaseModel):
    start_date: date
    end_date: date
    warehouse_id: Optional[uuid.UUID] = None
    customer_id: Optional[uuid.UUID] = None
    tz_name: str = "Asia/Kolkata"
    force_recalculate: bool = False


class InventoryReconciliationResultSchema(BaseModel):
    evaluation_date: str
    total_batches_checked: int
    matched_count: int
    discrepancy_count: int
    discrepancies: List[Dict[str, Any]] = []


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
    subtotal: Decimal = Field(..., max_digits=12, decimal_places=2)
    tax_category: TaxCategory = TaxCategory.PENDING_CLASSIFICATION
    tax_rate: Optional[Decimal] = Field(None, ge=0, le=100, max_digits=5, decimal_places=2)
    tax_amount: Decimal = Field(Decimal("0.00"), max_digits=12, decimal_places=2)
    total_amount: Decimal = Field(..., max_digits=12, decimal_places=2)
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
    approved_by_user_id: Optional[uuid.UUID] = None
    approved_at: Optional[datetime] = None
    finalized_by_user_id: Optional[uuid.UUID] = None
    finalized_at: Optional[datetime] = None
    voided_by_user_id: Optional[uuid.UUID] = None
    voided_at: Optional[datetime] = None
    void_reason: Optional[str] = None
    zero_balance_audit: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    charge_lines: List[BillingChargeLineRead] = []

    @field_validator("subtotal", "tax_amount", "total_amount", mode="before")
    @classmethod
    def reject_float_inputs(cls, v: Any) -> Any:
        if isinstance(v, float):
            raise ValueError(
                "Float inputs are not permitted for financial fields; use Decimal, integer, or exact decimal string."
            )
        return v

    @field_validator("zero_balance_audit")
    @classmethod
    def validate_zero_balance_audit(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v != "ZERO_BALANCE_FINALIZED":
            raise ValueError(f"zero_balance_audit must be 'ZERO_BALANCE_FINALIZED', got '{v}'")
        return v


BillingRunResponse = BillingRunRead


class BillingRunList(BaseModel):
    items: List[BillingRunRead]
    total: int


class BillingRunApproveRequest(BaseModel):
    """
    Request schema for approving an eligible billing run.
    Approving user identity and timestamps are derived strictly from server-side JWT context.
    Caller-supplied protected audit or tenant fields are forbidden.
    """
    model_config = ConfigDict(extra="forbid")


class BillingRunVoidRequest(BaseModel):
    """
    Request schema for voiding an approved or calculated billing run.
    Mandatory non-whitespace reason required (3-500 characters).
    Caller-supplied audit fields (user_id, timestamp, organization_id) are strictly forbidden.
    """
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(
        ...,
        min_length=3,
        max_length=500,
        description="Mandatory business reason for voiding the billing run",
    )

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, v: str) -> str:
        stripped = v.strip()
        if len(stripped) < 3:
            raise ValueError("Void reason must contain at least 3 non-whitespace characters.")
        return stripped


class BillingRunCreate(BaseModel):
    customer_id: uuid.UUID
    period_start: date
    period_end: date
    contract_id: Optional[uuid.UUID] = None
    notes: Optional[str] = None

    @model_validator(mode="after")
    def validate_dates(self) -> "BillingRunCreate":
        if self.period_start > self.period_end:
            raise ValueError(
                f"period_start ({self.period_start}) cannot be after period_end ({self.period_end})"
            )
        return self


class BillingRunFinalizeRequest(BaseModel):
    warehouse_state_code: Optional[str] = None


class CalculateOperationalChargesRequest(BaseModel):
    warehouse_id: Optional[uuid.UUID] = None
    event_types: Optional[List[BillableEventType]] = None


class RecalculateAllRequest(BaseModel):
    warehouse_id: Optional[uuid.UUID] = None


class RecalculateAllResponse(BaseModel):
    billing_run_id: uuid.UUID
    status: str
    storage_lines_count: int
    operational_lines_count: int
    subtotal: Decimal
    tax_amount: Decimal
    total_amount: Decimal


# ============================================================================
# Invoice & Invoice Line Schemas
# ============================================================================

class InvoiceLineResponse(BaseModel):
    """
    Immutable line item snapshot copied from BillingChargeLine on invoice issuance.
    Itemizes service description, SAC code, quantity, rate, and GST tax breakdowns.
    """
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    invoice_id: uuid.UUID
    charge_line_id: uuid.UUID

    line_number: int
    charge_type: TariffChargeType
    sac_code: str = "996721"
    description: str
    commodity: Optional[str] = None
    batch_number: Optional[str] = None

    quantity: Decimal = Field(..., max_digits=12, decimal_places=2)
    unit: str
    days_billed: int = Field(0, ge=0)
    unit_rate: Decimal = Field(..., max_digits=12, decimal_places=4)
    rate_basis: BillingFrequency

    subtotal: Decimal = Field(..., max_digits=12, decimal_places=2)
    tax_category: TaxCategory
    tax_rate: Optional[Decimal] = Field(None, max_digits=5, decimal_places=2)

    cgst_rate: Decimal = Field(Decimal("0.00"), max_digits=5, decimal_places=2)
    cgst_amount: Decimal = Field(Decimal("0.00"), max_digits=12, decimal_places=2)
    sgst_rate: Decimal = Field(Decimal("0.00"), max_digits=5, decimal_places=2)
    sgst_amount: Decimal = Field(Decimal("0.00"), max_digits=12, decimal_places=2)
    igst_rate: Decimal = Field(Decimal("0.00"), max_digits=5, decimal_places=2)
    igst_amount: Decimal = Field(Decimal("0.00"), max_digits=12, decimal_places=2)

    tax_amount: Decimal = Field(Decimal("0.00"), max_digits=12, decimal_places=2)
    total_amount: Decimal = Field(..., max_digits=12, decimal_places=2)

    @field_validator(
        "quantity",
        "unit_rate",
        "subtotal",
        "tax_rate",
        "cgst_rate",
        "cgst_amount",
        "sgst_rate",
        "sgst_amount",
        "igst_rate",
        "igst_amount",
        "tax_amount",
        "total_amount",
        mode="before",
    )
    @classmethod
    def reject_float_inputs(cls, v: Any) -> Any:
        if isinstance(v, float):
            raise ValueError(
                "Float inputs are not permitted for financial/quantity fields; use Decimal, integer, or exact decimal string."
            )
        return v

    @model_validator(mode="after")
    def validate_line_integrity(self) -> "InvoiceLineResponse":
        expected_tax = self.cgst_amount + self.sgst_amount + self.igst_amount
        if self.tax_amount != expected_tax:
            raise ValueError(
                f"tax_amount ({self.tax_amount}) must equal sum of CGST ({self.cgst_amount}) + "
                f"SGST ({self.sgst_amount}) + IGST ({self.igst_amount}) = {expected_tax}"
            )
        expected_total = self.subtotal + self.tax_amount
        if self.total_amount != expected_total:
            raise ValueError(
                f"total_amount ({self.total_amount}) must equal subtotal ({self.subtotal}) + "
                f"tax_amount ({self.tax_amount}) = {expected_total}"
            )
        return self


InvoiceLineRead = InvoiceLineResponse


class InvoiceSummaryResponse(BaseModel):
    """
    Summary representation of an issued commercial Invoice or Credit Note for listings.
    """
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    billing_run_id: uuid.UUID
    customer_id: uuid.UUID
    original_invoice_id: Optional[uuid.UUID] = None

    invoice_number: str
    invoice_type: InvoiceType
    status: InvoiceStatus

    invoice_date: date
    due_date: date
    currency: str = "INR"

    subtotal: Decimal = Field(..., max_digits=12, decimal_places=2)
    cgst_amount: Decimal = Field(Decimal("0.00"), max_digits=12, decimal_places=2)
    sgst_amount: Decimal = Field(Decimal("0.00"), max_digits=12, decimal_places=2)
    igst_amount: Decimal = Field(Decimal("0.00"), max_digits=12, decimal_places=2)
    total_tax_amount: Decimal = Field(Decimal("0.00"), max_digits=12, decimal_places=2)
    total_amount: Decimal = Field(..., max_digits=12, decimal_places=2)

    paid_amount: Decimal = Field(Decimal("0.00"), ge=0, max_digits=12, decimal_places=2)
    balance_due: Decimal = Field(..., max_digits=12, decimal_places=2)

    customer_legal_name: str
    customer_trade_name: Optional[str] = None
    customer_gstin: Optional[str] = None
    customer_state_code: str

    place_of_supply_state_code: str
    is_inter_state: bool

    issued_at: datetime

    @field_validator(
        "subtotal",
        "cgst_amount",
        "sgst_amount",
        "igst_amount",
        "total_tax_amount",
        "total_amount",
        "paid_amount",
        "balance_due",
        mode="before",
    )
    @classmethod
    def reject_float_inputs(cls, v: Any) -> Any:
        if isinstance(v, float):
            raise ValueError(
                "Float inputs are not permitted for financial fields; use Decimal, integer, or exact decimal string."
            )
        return v

    @model_validator(mode="after")
    def validate_financial_invariants(self) -> "InvoiceSummaryResponse":
        # 1. Component taxes equal total_tax_amount
        expected_tax = self.cgst_amount + self.sgst_amount + self.igst_amount
        if self.total_tax_amount != expected_tax:
            raise ValueError(
                f"total_tax_amount ({self.total_tax_amount}) must equal sum of CGST ({self.cgst_amount}) + "
                f"SGST ({self.sgst_amount}) + IGST ({self.igst_amount}) = {expected_tax}"
            )

        # 2. subtotal + total_tax_amount equals total_amount
        expected_total = self.subtotal + self.total_tax_amount
        if self.total_amount != expected_total:
            raise ValueError(
                f"total_amount ({self.total_amount}) must equal subtotal ({self.subtotal}) + "
                f"total_tax_amount ({self.total_tax_amount}) = {expected_total}"
            )

        # 3. balance_due equals total_amount - paid_amount
        expected_balance = self.total_amount - self.paid_amount
        if self.balance_due != expected_balance:
            raise ValueError(
                f"balance_due ({self.balance_due}) must equal total_amount ({self.total_amount}) - "
                f"paid_amount ({self.paid_amount}) = {expected_balance}"
            )

        # 4. Newly issued invoice zero-paid rule: status=ISSUED must have paid_amount = 0.00
        if self.status == InvoiceStatus.ISSUED and self.paid_amount != Decimal("0.00"):
            raise ValueError(
                f"Newly issued invoice with status '{self.status.value}' must have paid_amount equal to 0.00, "
                f"got {self.paid_amount}."
            )

        # 5. TAX_INVOICE total_amount cannot be negative (negative runs emit CREDIT_NOTE)
        if self.invoice_type == InvoiceType.TAX_INVOICE and self.total_amount < Decimal("0.00"):
            raise ValueError(
                f"TAX_INVOICE cannot have negative total_amount ({self.total_amount}). "
                f"Negative billing runs must generate a CREDIT_NOTE."
            )

        return self


class InvoiceResponse(InvoiceSummaryResponse):
    """
    Full official commercial Tax Invoice or Credit Note details including frozen
    tax snapshots, place-of-supply metadata, and itemized line snapshots.
    """
    period_start: date
    period_end: date

    # Complete frozen Customer profile snapshot
    customer_pan: Optional[str] = None
    customer_billing_address: str

    # Complete frozen Organization profile snapshot
    org_legal_name: str
    org_trade_name: Optional[str] = None
    org_gstin: str
    org_pan: Optional[str] = None
    org_state_code: str
    org_billing_address: str

    issued_by_user_id: Optional[uuid.UUID] = None
    notes: Optional[str] = None

    created_at: datetime
    updated_at: datetime

    lines: List[InvoiceLineResponse] = []

    @model_validator(mode="after")
    def validate_line_item_reconciliation(self) -> "InvoiceResponse":
        if self.lines:
            errors = []
            lines_subtotal = sum(line.subtotal for line in self.lines)
            if self.subtotal != lines_subtotal:
                errors.append(
                    f"Invoice subtotal ({self.subtotal}) does not match sum of line subtotals ({lines_subtotal})"
                )

            lines_cgst = sum(line.cgst_amount for line in self.lines)
            if self.cgst_amount != lines_cgst:
                errors.append(
                    f"Invoice CGST amount ({self.cgst_amount}) does not match sum of line CGST amounts ({lines_cgst})"
                )

            lines_sgst = sum(line.sgst_amount for line in self.lines)
            if self.sgst_amount != lines_sgst:
                errors.append(
                    f"Invoice SGST amount ({self.sgst_amount}) does not match sum of line SGST amounts ({lines_sgst})"
                )

            lines_igst = sum(line.igst_amount for line in self.lines)
            if self.igst_amount != lines_igst:
                errors.append(
                    f"Invoice IGST amount ({self.igst_amount}) does not match sum of line IGST amounts ({lines_igst})"
                )

            lines_tax = sum(line.tax_amount for line in self.lines)
            if self.total_tax_amount != lines_tax:
                errors.append(
                    f"Invoice total_tax_amount ({self.total_tax_amount}) does not match sum of line tax amounts ({lines_tax})"
                )

            lines_total = sum(line.total_amount for line in self.lines)
            if self.total_amount != lines_total:
                errors.append(
                    f"Invoice total_amount ({self.total_amount}) does not match sum of line total_amounts ({lines_total})"
                )

            if errors:
                raise ValueError("; ".join(errors))
        return self


InvoiceDetailResponse = InvoiceResponse
InvoiceRead = InvoiceResponse


class InvoiceListResponse(BaseModel):
    """
    Paginated list of invoice summaries.
    """
    items: List[InvoiceSummaryResponse]
    total: int


InvoiceList = InvoiceListResponse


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

    @field_validator("amount", "running_balance", mode="before")
    @classmethod
    def reject_float_inputs(cls, v: Any) -> Any:
        if isinstance(v, float):
            raise ValueError(
                "Float inputs are not permitted for financial fields; use Decimal, integer, or exact decimal string."
            )
        return v


class CustomerLedgerEntryRead(CustomerLedgerEntryBase):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    created_by_user_id: Optional[uuid.UUID] = None
    created_at: datetime


class CustomerLedgerEntryList(BaseModel):
    items: List[CustomerLedgerEntryRead]
    total: int


CustomerLedgerEntryResponse = CustomerLedgerEntryRead
CustomerLedgerEntryListResponse = CustomerLedgerEntryList


# ============================================================================
# Internal Credit Adjustment Schemas (AUD-3-01)
# ============================================================================

class InternalCreditAdjustmentBase(BaseModel):
    customer_id: uuid.UUID
    billing_run_id: uuid.UUID
    ledger_entry_id: Optional[uuid.UUID] = None
    adjustment_number: str
    status: InternalAdjustmentStatus = InternalAdjustmentStatus.PENDING_CA_RECONCILIATION
    amount: Decimal = Field(..., gt=Decimal("0.00"), max_digits=12, decimal_places=2)
    currency: str = "INR"
    reason: Optional[str] = None
    notes: Optional[str] = None

    @field_validator("amount", mode="before")
    @classmethod
    def reject_float_inputs(cls, v: Any) -> Any:
        if isinstance(v, float):
            raise ValueError(
                "Float inputs are not permitted for financial fields; use Decimal, integer, or exact decimal string."
            )
        return v


class InternalCreditAdjustmentRead(InternalCreditAdjustmentBase):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    created_by_user_id: Optional[uuid.UUID] = None
    created_at: datetime
    reconciled_by_user_id: Optional[uuid.UUID] = None
    reconciled_at: Optional[datetime] = None
    resolution_notes: Optional[str] = None


class InternalCreditAdjustmentList(BaseModel):
    items: List[InternalCreditAdjustmentRead]
    total: int


InternalCreditAdjustmentResponse = InternalCreditAdjustmentRead
InternalCreditAdjustmentListResponse = InternalCreditAdjustmentList


# ============================================================================
# Billing Run Finalization Composite Response
# ============================================================================

class BillingRunFinalizeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    billing_run: BillingRunRead
    invoice: Optional[InvoiceSummaryResponse] = None
    internal_credit_adjustment: Optional[InternalCreditAdjustmentRead] = None
    ledger_entry: Optional[CustomerLedgerEntryRead] = None
    zero_balance: bool = False
    pending_ca_reconciliation: bool = False


# ============================================================================
# Payment Receipt & Allocation Schemas (Phase 4C.3.4)
# ============================================================================

class PaymentReceiptCreate(BaseModel):
    customer_id: uuid.UUID
    payment_date: date
    payment_mode: PaymentMode
    reference_number: Optional[str] = Field(None, max_length=100)
    bank_name: Optional[str] = Field(None, max_length=100)
    amount: Decimal = Field(..., gt=Decimal("0.00"), max_digits=12, decimal_places=2)
    notes: Optional[str] = None

    @field_validator("amount", mode="before")
    @classmethod
    def reject_float_inputs(cls, v: Any) -> Any:
        if isinstance(v, float):
            raise ValueError("Float inputs are not permitted for financial amounts; use Decimal or string.")
        return v


class PaymentReceiptRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    customer_id: uuid.UUID
    receipt_number: str
    payment_date: date
    payment_mode: PaymentMode
    reference_number: Optional[str] = None
    bank_name: Optional[str] = None
    amount: Decimal
    unallocated_amount: Decimal
    currency: str = "INR"
    status: PaymentReceiptStatus
    notes: Optional[str] = None
    ledger_entry_id: Optional[uuid.UUID] = None
    recorded_by_user_id: Optional[uuid.UUID] = None
    created_at: datetime
    cancelled_by_user_id: Optional[uuid.UUID] = None
    cancelled_at: Optional[datetime] = None
    cancellation_reason: Optional[str] = None

    @field_validator("amount", "unallocated_amount", mode="before")
    @classmethod
    def reject_float_inputs(cls, v: Any) -> Any:
        if isinstance(v, float):
            raise ValueError("Float inputs are not permitted for financial amounts; use Decimal or string.")
        return v


class PaymentReceiptList(BaseModel):
    items: List[PaymentReceiptRead]
    total: int


class PaymentAllocationItem(BaseModel):
    invoice_id: uuid.UUID
    amount: Decimal = Field(..., gt=Decimal("0.00"), max_digits=12, decimal_places=2)

    @field_validator("amount", mode="before")
    @classmethod
    def reject_float_inputs(cls, v: Any) -> Any:
        if isinstance(v, float):
            raise ValueError("Float inputs are not permitted for financial amounts; use Decimal or string.")
        return v


class PaymentAllocationRequest(BaseModel):
    allocations: List[PaymentAllocationItem] = Field(..., min_length=1)
    notes: Optional[str] = None


class PaymentAllocationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    payment_receipt_id: uuid.UUID
    invoice_id: uuid.UUID
    allocated_amount: Decimal
    allocated_at: datetime
    allocated_by_user_id: Optional[uuid.UUID] = None
    notes: Optional[str] = None

    @field_validator("allocated_amount", mode="before")
    @classmethod
    def reject_float_inputs(cls, v: Any) -> Any:
        if isinstance(v, float):
            raise ValueError("Float inputs are not permitted for financial amounts; use Decimal or string.")
        return v


class PaymentReceiptCancelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(..., min_length=3, max_length=500)

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, v: str) -> str:
        s = v.strip()
        if len(s) < 3:
            raise ValueError("Cancellation reason must contain at least 3 non-whitespace characters.")
        return s


# ============================================================================
# Financial Reporting & Reconciliation Schemas (Phase 4C.3.4 & Stage D)
# ============================================================================

class CustomerStatementItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    entry_date: date
    entry_type: LedgerEntryType
    reference_type: LedgerReferenceType
    reference_id: Optional[uuid.UUID] = None
    reference_number: Optional[str] = None
    description: str
    debit_amount: Decimal = Decimal("0.00")
    credit_amount: Decimal = Decimal("0.00")
    running_balance: Decimal
    created_at: datetime

    @field_validator("debit_amount", "credit_amount", "running_balance", mode="before")
    @classmethod
    def reject_float_inputs(cls, v: Any) -> Any:
        if isinstance(v, float):
            raise ValueError("Float inputs are not permitted for financial amounts; use Decimal or string.")
        return v


class CustomerStatementResponse(BaseModel):
    customer_id: uuid.UUID
    customer_name: str
    from_date: date
    to_date: date
    opening_balance: Decimal
    total_debits: Decimal
    total_credits: Decimal
    closing_balance: Decimal
    currency: str = "INR"
    transactions: List[CustomerStatementItem]

    @field_validator("opening_balance", "total_debits", "total_credits", "closing_balance", mode="before")
    @classmethod
    def reject_float_inputs(cls, v: Any) -> Any:
        if isinstance(v, float):
            raise ValueError("Float inputs are not permitted for financial amounts; use Decimal or string.")
        return v


class ReceivableAgingItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    invoice_id: uuid.UUID
    invoice_number: str
    invoice_date: date
    due_date: date
    total_amount: Decimal
    paid_amount: Decimal
    balance_due: Decimal
    days_past_due: int
    aging_bucket: str

    @field_validator("total_amount", "paid_amount", "balance_due", mode="before")
    @classmethod
    def reject_float_inputs(cls, v: Any) -> Any:
        if isinstance(v, float):
            raise ValueError("Float inputs are not permitted for financial amounts; use Decimal or string.")
        return v


class CustomerReceivablesResponse(BaseModel):
    customer_id: uuid.UUID
    customer_name: str
    as_of_date: date
    total_outstanding: Decimal
    total_unallocated_payments: Decimal
    net_receivable: Decimal
    bucket_current: Decimal
    bucket_1_30: Decimal
    bucket_31_60: Decimal
    bucket_61_90: Decimal
    bucket_90_plus: Decimal
    currency: str = "INR"
    invoices: List[ReceivableAgingItem]

    @field_validator(
        "total_outstanding",
        "total_unallocated_payments",
        "net_receivable",
        "bucket_current",
        "bucket_1_30",
        "bucket_31_60",
        "bucket_61_90",
        "bucket_90_plus",
        mode="before",
    )
    @classmethod
    def reject_float_inputs(cls, v: Any) -> Any:
        if isinstance(v, float):
            raise ValueError("Float inputs are not permitted for financial amounts; use Decimal or string.")
        return v


class OrganizationReceivablesSummary(BaseModel):
    as_of_date: date
    total_outstanding: Decimal
    total_unallocated_payments: Decimal
    net_receivable: Decimal
    bucket_current: Decimal
    bucket_1_30: Decimal
    bucket_31_60: Decimal
    bucket_61_90: Decimal
    bucket_90_plus: Decimal
    customers_count: int
    customer_summaries: List[CustomerReceivablesResponse]

    @field_validator(
        "total_outstanding",
        "total_unallocated_payments",
        "net_receivable",
        "bucket_current",
        "bucket_1_30",
        "bucket_31_60",
        "bucket_61_90",
        "bucket_90_plus",
        mode="before",
    )
    @classmethod
    def reject_float_inputs(cls, v: Any) -> Any:
        if isinstance(v, float):
            raise ValueError("Float inputs are not permitted for financial amounts; use Decimal or string.")
        return v


class FinancialReconciliationReport(BaseModel):
    organization_id: uuid.UUID
    reconciled_at: datetime
    status: str
    total_invoices_checked: int
    total_ledger_entries_checked: int
    total_receipts_checked: int
    total_allocations_checked: int
    ledger_integrity_passed: bool
    invoice_tax_reconciliation_passed: bool
    receipt_allocation_passed: bool
    discrepancies: List[str]




