import uuid
from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from app.models.enums import UserRole


class UserBase(BaseModel):
    """Common user attributes."""
    email: EmailStr
    full_name: str = Field(..., min_length=1, max_length=255)
    role: UserRole


class UserCreate(UserBase):
    """Payload to register a new user account."""
    password: str = Field(..., min_length=8, max_length=128)
    organization_id: Optional[uuid.UUID] = Field(
        None,
        description="Target tenant organization ID (required for Super Admin, defaults to own organization for Owner)"
    )
    customer_id: Optional[uuid.UUID] = Field(
        None,
        description="Mandatory customer profile association if role is CUSTOMER"
    )


class UserRead(BaseModel):
    """Sanitized user representation safe for management interfaces."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    registration_id: str
    organization_id: uuid.UUID
    email: str
    full_name: str
    role: UserRole
    is_active: bool
    customer_id: Optional[uuid.UUID] = None
    created_at: datetime


class UserStatusUpdate(BaseModel):
    """Payload to activate or deactivate a user."""
    is_active: bool


class UserListResponse(BaseModel):
    """Paginated user listing response."""
    items: List[UserRead]
    total: int
    skip: int
    limit: int
