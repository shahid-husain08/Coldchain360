import re
import uuid
from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from app.models.enums import CustomerType


def normalize_phone_number(v: Optional[str]) -> Optional[str]:
    """Normalize phone/mobile string by stripping whitespace and non-digit formatting."""
    if not v:
        return None
    cleaned = v.strip()
    # Retain leading + if present for international formatting, otherwise digits only
    is_plus = cleaned.startswith("+")
    digits = re.sub(r"[^\d]", "", cleaned)
    if not digits:
        raise ValueError("Phone number must contain numeric digits.")
    if len(digits) < 7 or len(digits) > 15:
        raise ValueError("Phone number must contain between 7 and 15 digits.")
    return f"+{digits}" if is_plus else digits


class CustomerBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=255, description="Full name or registered business name")
    customer_type: CustomerType = Field(default=CustomerType.FARMER, description="Customer classification category")
    phone: str = Field(..., min_length=7, max_length=50, description="Primary mobile contact number")
    alternate_phone: Optional[str] = Field(None, max_length=50, description="Secondary or emergency phone number")
    email: Optional[EmailStr] = Field(None, description="Optional email address")
    address: Optional[str] = Field(None, description="Full physical or billing street address")
    village: Optional[str] = Field(None, max_length=100, description="Village or local hamlet name")
    taluka: Optional[str] = Field(None, max_length=100, description="Taluka, Tehsil, or Sub-district")
    district: Optional[str] = Field(None, max_length=100, description="Administrative District")
    state: Optional[str] = Field(None, max_length=100, description="Province or State")
    pincode: Optional[str] = Field(None, max_length=20, description="Postal / PIN Code")
    tax_id: Optional[str] = Field(None, max_length=100, description="PAN / GSTIN / Farmer ID")
    notes: Optional[str] = Field(None, description="Operational notes or special handling preferences")

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        norm = normalize_phone_number(v)
        if not norm:
            raise ValueError("Primary phone number is required.")
        return norm

    @field_validator("alternate_phone")
    @classmethod
    def validate_alt_phone(cls, v: Optional[str]) -> Optional[str]:
        return normalize_phone_number(v)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: Optional[EmailStr]) -> Optional[str]:
        if v:
            return str(v).strip().lower()
        return None

    @field_validator("name", "village", "taluka", "district", "state", "pincode", "tax_id")
    @classmethod
    def strip_strings(cls, v: Optional[str]) -> Optional[str]:
        if v is not None:
            stripped = v.strip()
            return stripped if stripped else None
        return None


class CustomerCreate(CustomerBase):
    code: Optional[str] = Field(
        None,
        min_length=1,
        max_length=50,
        description="Unique customer code within tenant organization (auto-generated if omitted)"
    )

    @field_validator("code")
    @classmethod
    def clean_code(cls, v: Optional[str]) -> Optional[str]:
        if v is not None:
            cleaned = v.strip().upper()
            return cleaned if cleaned else None
        return None


class CustomerUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    code: Optional[str] = Field(None, min_length=1, max_length=50)
    customer_type: Optional[CustomerType] = None
    phone: Optional[str] = Field(None, min_length=7, max_length=50)
    alternate_phone: Optional[str] = Field(None, max_length=50)
    email: Optional[EmailStr] = None
    address: Optional[str] = None
    village: Optional[str] = Field(None, max_length=100)
    taluka: Optional[str] = Field(None, max_length=100)
    district: Optional[str] = Field(None, max_length=100)
    state: Optional[str] = Field(None, max_length=100)
    pincode: Optional[str] = Field(None, max_length=20)
    tax_id: Optional[str] = Field(None, max_length=100)
    notes: Optional[str] = None
    is_active: Optional[bool] = None

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: Optional[str]) -> Optional[str]:
        return normalize_phone_number(v)

    @field_validator("alternate_phone")
    @classmethod
    def validate_alt_phone(cls, v: Optional[str]) -> Optional[str]:
        return normalize_phone_number(v)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: Optional[EmailStr]) -> Optional[str]:
        if v:
            return str(v).strip().lower()
        return None

    @field_validator("code")
    @classmethod
    def clean_code(cls, v: Optional[str]) -> Optional[str]:
        if v is not None:
            cleaned = v.strip().upper()
            return cleaned if cleaned else None
        return None

    @field_validator("name", "village", "taluka", "district", "state", "pincode", "tax_id")
    @classmethod
    def strip_strings(cls, v: Optional[str]) -> Optional[str]:
        if v is not None:
            stripped = v.strip()
            return stripped if stripped else None
        return None


class CustomerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    code: str
    name: str
    customer_type: CustomerType
    phone: str
    alternate_phone: Optional[str] = None
    email: Optional[str] = None
    address: Optional[str] = None
    village: Optional[str] = None
    taluka: Optional[str] = None
    district: Optional[str] = None
    state: Optional[str] = None
    pincode: Optional[str] = None
    tax_id: Optional[str] = None
    notes: Optional[str] = None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class CustomerListResponse(BaseModel):
    items: List[CustomerResponse]
    total: int
    limit: int
    offset: int
