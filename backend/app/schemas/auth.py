import uuid
from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from app.models.enums import UserRole


class LoginRequest(BaseModel):
    """Credentials required to authenticate against a specific tenant organization."""
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)
    organization_code: str = Field(..., min_length=1, max_length=50)


class TokenResponse(BaseModel):
    """Access token payload returned to authenticated clients."""
    access_token: str
    token_type: str = "bearer"
    expires_in: int = 900  # 15 minutes in seconds


class UserSafeProfile(BaseModel):
    """Sanitized user profile safe for client consumption (zero hashes)."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    registration_id: str = ""
    organization_id: uuid.UUID
    email: str
    full_name: str
    role: UserRole
    is_active: bool
    customer_id: Optional[uuid.UUID] = None
    created_at: datetime


class MessageResponse(BaseModel):
    """Generic status response."""
    message: str
