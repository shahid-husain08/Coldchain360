import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.models.enums import (
    CapacityUnit,
    BillingFrequency,
    ProRataBasis,
    TariffChargeType,
    RateUnit,
    ContractStatus,
    TaxCategory,
)
from app.utils.tax import (
    TaxValidationError,
    derive_and_validate_tax_profile,
    normalize_gstin,
    normalize_pan,
    normalize_state_code,
    normalize_ifsc,
)


# ============================================================================
# Organization Billing Profile Schemas
# ============================================================================

class OrganizationBillingProfileRead(BaseModel):
    id: uuid.UUID
    name: str
    code: str
    legal_name: Optional[str] = None
    trade_name: Optional[str] = None
    gstin: Optional[str] = None
    pan: Optional[str] = None
    state_code: Optional[str] = None
    registered_address: Optional[str] = None
    billing_address: Optional[str] = None
    bank_name: Optional[str] = None
    bank_account_number: Optional[str] = None
    bank_ifsc: Optional[str] = None
    bank_branch: Optional[str] = None
    billing_contact_email: Optional[str] = None
    billing_contact_phone: Optional[str] = None
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class OrganizationBillingProfileUpdate(BaseModel):
    legal_name: Optional[str] = Field(None, max_length=255)
    trade_name: Optional[str] = Field(None, max_length=255)
    gstin: Optional[str] = Field(None, max_length=15)
    pan: Optional[str] = Field(None, max_length=10)
    state_code: Optional[str] = Field(None, max_length=2)
    registered_address: Optional[str] = None
    billing_address: Optional[str] = None
    bank_name: Optional[str] = Field(None, max_length=100)
    bank_account_number: Optional[str] = Field(None, max_length=50)
    bank_ifsc: Optional[str] = Field(None, max_length=11)
    bank_branch: Optional[str] = Field(None, max_length=100)
    billing_contact_email: Optional[EmailStr] = None
    billing_contact_phone: Optional[str] = Field(None, max_length=50)

    @field_validator("bank_ifsc")
    @classmethod
    def clean_ifsc(cls, v: Optional[str]) -> Optional[str]:
        return normalize_ifsc(v)

    @field_validator("gstin")
    @classmethod
    def clean_gstin(cls, v: Optional[str]) -> Optional[str]:
        return normalize_gstin(v)

    @field_validator("pan")
    @classmethod
    def clean_pan(cls, v: Optional[str]) -> Optional[str]:
        return normalize_pan(v)

    @field_validator("state_code")
    @classmethod
    def clean_state_code(cls, v: Optional[str]) -> Optional[str]:
        return normalize_state_code(v)


# ============================================================================
# Customer Billing Profile Schemas
# ============================================================================

class CustomerBillingProfileRead(BaseModel):
    id: uuid.UUID
    customer_id: uuid.UUID = Field(alias="id")
    name: str
    code: str
    customer_type: str
    legal_name: Optional[str] = None
    trade_name: Optional[str] = None
    gstin: Optional[str] = None
    pan: Optional[str] = None
    state_code: Optional[str] = None
    billing_address: Optional[str] = None
    billing_contact_name: Optional[str] = None
    billing_contact_phone: Optional[str] = None
    billing_contact_email: Optional[str] = None
    credit_period_days: int
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class CustomerBillingProfileUpdate(BaseModel):
    legal_name: Optional[str] = Field(None, max_length=255)
    trade_name: Optional[str] = Field(None, max_length=255)
    gstin: Optional[str] = Field(None, max_length=15)
    pan: Optional[str] = Field(None, max_length=10)
    state_code: Optional[str] = Field(None, max_length=2)
    billing_address: Optional[str] = None
    billing_contact_name: Optional[str] = Field(None, max_length=255)
    billing_contact_phone: Optional[str] = Field(None, max_length=50)
    billing_contact_email: Optional[EmailStr] = None
    credit_period_days: Optional[int] = Field(None, ge=0)

    @field_validator("gstin")
    @classmethod
    def clean_gstin(cls, v: Optional[str]) -> Optional[str]:
        return normalize_gstin(v)

    @field_validator("pan")
    @classmethod
    def clean_pan(cls, v: Optional[str]) -> Optional[str]:
        return normalize_pan(v)

    @field_validator("state_code")
    @classmethod
    def clean_state_code(cls, v: Optional[str]) -> Optional[str]:
        return normalize_state_code(v)


# ============================================================================
# Tariff Rate Item Schemas
# ============================================================================

class TariffRateItemBase(BaseModel):
    charge_type: TariffChargeType
    commodity: Optional[str] = Field(None, max_length=100)
    rate_unit: RateUnit
    rate_amount: Decimal = Field(..., ge=0, description="Rate per unit using 4 decimal precision")
    currency: str = Field(default="INR", min_length=3, max_length=3)
    rate_basis: BillingFrequency = Field(default=BillingFrequency.MONTHLY)

    min_charge_amount: Optional[Decimal] = Field(None, ge=0)
    min_billable_units: Optional[Decimal] = Field(None, ge=0)
    free_grace_units: Optional[Decimal] = Field(None, ge=0)

    sac_code: Optional[str] = Field(None, max_length=10)
    tax_category: TaxCategory = Field(default=TaxCategory.PENDING_CLASSIFICATION)
    tax_rate: Optional[Decimal] = Field(None, ge=0, le=100)
    tax_evidence_reference: Optional[str] = Field(None, max_length=255)

    effective_from: date = Field(default_factory=date.today)
    effective_to: Optional[date] = None
    is_active: bool = True

    @field_validator("currency")
    @classmethod
    def clean_currency(cls, v: str) -> str:
        return v.strip().upper()

    @model_validator(mode="after")
    def validate_dates(self):
        if self.effective_to and self.effective_to < self.effective_from:
            raise ValueError(f"effective_to ({self.effective_to}) cannot be earlier than effective_from ({self.effective_from}).")
        return self


class TariffRateItemCreate(TariffRateItemBase):
    pass


class TariffRateItemUpdate(BaseModel):
    charge_type: Optional[TariffChargeType] = None
    commodity: Optional[str] = Field(None, max_length=100)
    rate_unit: Optional[RateUnit] = None
    rate_amount: Optional[Decimal] = Field(None, ge=0)
    currency: Optional[str] = Field(None, min_length=3, max_length=3)
    rate_basis: Optional[BillingFrequency] = None
    min_charge_amount: Optional[Decimal] = Field(None, ge=0)
    min_billable_units: Optional[Decimal] = Field(None, ge=0)
    free_grace_units: Optional[Decimal] = Field(None, ge=0)
    sac_code: Optional[str] = Field(None, max_length=10)
    tax_category: Optional[TaxCategory] = None
    tax_rate: Optional[Decimal] = Field(None, ge=0, le=100)
    tax_evidence_reference: Optional[str] = Field(None, max_length=255)
    effective_from: Optional[date] = None
    effective_to: Optional[date] = None
    is_active: Optional[bool] = None

    @model_validator(mode="after")
    def validate_dates(self):
        if self.effective_from and self.effective_to and self.effective_to < self.effective_from:
            raise ValueError(f"effective_to ({self.effective_to}) cannot be earlier than effective_from ({self.effective_from}).")
        return self


class TariffRateItemRead(TariffRateItemBase):
    id: uuid.UUID
    organization_id: uuid.UUID
    tariff_plan_id: uuid.UUID
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ============================================================================
# Tariff Plan Schemas
# ============================================================================

class TariffPlanBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=150)
    code: str = Field(..., min_length=1, max_length=50)
    description: Optional[str] = None
    commodity: Optional[str] = Field(None, max_length=100)
    warehouse_id: Optional[uuid.UUID] = None
    is_default: bool = False
    is_active: bool = True
    effective_from: date = Field(default_factory=date.today)
    effective_to: Optional[date] = None
    version: int = Field(default=1, ge=1)

    @field_validator("code")
    @classmethod
    def clean_code(cls, v: str) -> str:
        return v.strip().upper()

    @model_validator(mode="after")
    def validate_dates(self):
        if self.effective_to and self.effective_to < self.effective_from:
            raise ValueError(f"effective_to ({self.effective_to}) cannot be earlier than effective_from ({self.effective_from}).")
        return self


class TariffPlanCreate(TariffPlanBase):
    rate_items: Optional[List[TariffRateItemCreate]] = None


class TariffPlanUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=150)
    code: Optional[str] = Field(None, min_length=1, max_length=50)
    description: Optional[str] = None
    commodity: Optional[str] = Field(None, max_length=100)
    warehouse_id: Optional[uuid.UUID] = None
    is_default: Optional[bool] = None
    is_active: Optional[bool] = None
    effective_from: Optional[date] = None
    effective_to: Optional[date] = None
    version: Optional[int] = Field(None, ge=1)

    @field_validator("code")
    @classmethod
    def clean_code(cls, v: Optional[str]) -> Optional[str]:
        if v:
            return v.strip().upper()
        return None

    @model_validator(mode="after")
    def validate_dates(self):
        if self.effective_from and self.effective_to and self.effective_to < self.effective_from:
            raise ValueError(f"effective_to ({self.effective_to}) cannot be earlier than effective_from ({self.effective_from}).")
        return self


class TariffPlanRead(TariffPlanBase):
    id: uuid.UUID
    organization_id: uuid.UUID
    created_by_user_id: Optional[uuid.UUID] = None
    rate_items: List[TariffRateItemRead] = []
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class TariffPlanList(BaseModel):
    items: List[TariffPlanRead]
    total: int
    limit: int
    offset: int


# ============================================================================
# Customer Contract Schemas
# ============================================================================

class CustomerContractBase(BaseModel):
    customer_id: uuid.UUID
    contract_number: str = Field(..., min_length=1, max_length=50)
    tariff_plan_id: uuid.UUID
    warehouse_id: Optional[uuid.UUID] = None
    commodity: Optional[str] = Field(None, max_length=100)

    start_date: date
    end_date: Optional[date] = None

    billing_frequency: BillingFrequency = Field(default=BillingFrequency.MONTHLY)
    pro_rata_basis: ProRataBasis = Field(default=ProRataBasis.ACTUAL_DAYS)
    credit_period_days: int = Field(default=15, ge=0)

    min_storage_days: Optional[int] = Field(None, ge=0)
    free_grace_days: Optional[int] = Field(None, ge=0)

    take_or_pay_minimum_quantity: Optional[Decimal] = Field(None, ge=0)
    take_or_pay_unit: Optional[CapacityUnit] = None

    status: ContractStatus = Field(default=ContractStatus.DRAFT)
    notes: Optional[str] = None

    @field_validator("contract_number")
    @classmethod
    def clean_contract_number(cls, v: str) -> str:
        return v.strip().upper()

    @model_validator(mode="after")
    def validate_contract_dates(self):
        if self.end_date and self.end_date < self.start_date:
            raise ValueError(f"end_date ({self.end_date}) cannot be earlier than start_date ({self.start_date}).")
        return self

    @model_validator(mode="after")
    def validate_take_or_pay(self):
        qty = self.take_or_pay_minimum_quantity
        unit = self.take_or_pay_unit
        if (qty is not None and unit is None) or (qty is None and unit is not None):
            raise ValueError(
                "take_or_pay_minimum_quantity and take_or_pay_unit must either both be provided or both be omitted."
            )
        return self


class CustomerContractCreate(CustomerContractBase):
    pass


class CustomerContractUpdate(BaseModel):
    tariff_plan_id: Optional[uuid.UUID] = None
    warehouse_id: Optional[uuid.UUID] = None
    commodity: Optional[str] = Field(None, max_length=100)
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    billing_frequency: Optional[BillingFrequency] = None
    pro_rata_basis: Optional[ProRataBasis] = None
    credit_period_days: Optional[int] = Field(None, ge=0)
    min_storage_days: Optional[int] = Field(None, ge=0)
    free_grace_days: Optional[int] = Field(None, ge=0)
    take_or_pay_minimum_quantity: Optional[Decimal] = Field(None, ge=0)
    take_or_pay_unit: Optional[CapacityUnit] = None
    status: Optional[ContractStatus] = None
    notes: Optional[str] = None

    @model_validator(mode="after")
    def validate_contract_dates(self):
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError(f"end_date ({self.end_date}) cannot be earlier than start_date ({self.start_date}).")
        return self

    @model_validator(mode="after")
    def validate_take_or_pay_update(self):
        qty = self.take_or_pay_minimum_quantity
        unit = self.take_or_pay_unit
        if "take_or_pay_minimum_quantity" in self.model_fields_set and "take_or_pay_unit" in self.model_fields_set:
            if (qty is not None and unit is None) or (qty is None and unit is not None):
                raise ValueError(
                    "take_or_pay_minimum_quantity and take_or_pay_unit must either both be provided or both be omitted."
                )
        return self


class CustomerContractRead(CustomerContractBase):
    id: uuid.UUID
    organization_id: uuid.UUID
    created_by_user_id: Optional[uuid.UUID] = None
    approved_by_user_id: Optional[uuid.UUID] = None
    approved_at: Optional[datetime] = None
    customer_name: Optional[str] = None
    customer_code: Optional[str] = None
    tariff_plan_name: Optional[str] = None
    warehouse_name: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CustomerContractList(BaseModel):
    items: List[CustomerContractRead]
    total: int
    limit: int
    offset: int


# ============================================================================
# Customer Tariff Assignment Schemas
# ============================================================================

class CustomerTariffAssignmentBase(BaseModel):
    customer_id: uuid.UUID
    tariff_plan_id: uuid.UUID
    contract_id: Optional[uuid.UUID] = None
    warehouse_id: Optional[uuid.UUID] = None
    commodity: Optional[str] = Field(None, max_length=100)

    effective_from: date
    effective_to: Optional[date] = None
    is_active: bool = True
    notes: Optional[str] = None

    @model_validator(mode="after")
    def validate_assignment_dates(self):
        if self.effective_to and self.effective_to < self.effective_from:
            raise ValueError(f"effective_to ({self.effective_to}) cannot be earlier than effective_from ({self.effective_from}).")
        return self


class CustomerTariffAssignmentCreate(CustomerTariffAssignmentBase):
    pass


class CustomerTariffAssignmentUpdate(BaseModel):
    tariff_plan_id: Optional[uuid.UUID] = None
    contract_id: Optional[uuid.UUID] = None
    warehouse_id: Optional[uuid.UUID] = None
    commodity: Optional[str] = Field(None, max_length=100)
    effective_from: Optional[date] = None
    effective_to: Optional[date] = None
    is_active: Optional[bool] = None
    notes: Optional[str] = None

    @model_validator(mode="after")
    def validate_assignment_dates(self):
        if self.effective_from and self.effective_to and self.effective_to < self.effective_from:
            raise ValueError(f"effective_to ({self.effective_to}) cannot be earlier than effective_from ({self.effective_from}).")
        return self


class CustomerTariffAssignmentRead(CustomerTariffAssignmentBase):
    id: uuid.UUID
    organization_id: uuid.UUID
    created_by_user_id: Optional[uuid.UUID] = None
    customer_name: Optional[str] = None
    customer_code: Optional[str] = None
    tariff_plan_name: Optional[str] = None
    tariff_plan_code: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CustomerTariffAssignmentList(BaseModel):
    items: List[CustomerTariffAssignmentRead]
    total: int
    limit: int
    offset: int
