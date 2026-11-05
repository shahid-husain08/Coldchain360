import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Tuple
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, VerificationError
import jwt
from app.core.config import settings

# Initialize Argon2 password hasher with standard secure parameters
pwd_hasher = PasswordHasher(
    time_cost=2,
    memory_cost=65536,
    parallelism=2,
    hash_len=32,
    salt_len=16
)


def validate_password_complexity(password: str) -> None:
    """
    Validate password length and basic complexity.
    Prevents silent truncation, denial-of-service via huge strings, or trivial passwords.
    """
    if not password or len(password.strip()) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    if len(password) > 128:
        raise ValueError("Password cannot exceed 128 characters.")


def hash_password(password: str) -> str:
    """Hash password using Argon2id algorithm."""
    validate_password_complexity(password)
    return pwd_hasher.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify plain password against stored Argon2 hash."""
    if not plain_password or not hashed_password:
        return False
    try:
        return pwd_hasher.verify(hashed_password, plain_password)
    except (VerifyMismatchError, VerificationError):
        return False
    except Exception:
        return False


def create_access_token(
    user_id: uuid.UUID,
    organization_id: uuid.UUID,
    role: str,
    expires_delta: timedelta | None = None
) -> str:
    """
    Generate short-lived JWT access token containing trusted claims:
    - sub: User UUID
    - org_id: Organization UUID
    - role: User Role
    - jti: Unique Token ID
    - type: 'access'
    """
    now = datetime.now(timezone.utc)
    if expires_delta:
        expire = now + expires_delta
    else:
        expire = now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)

    payload: Dict[str, Any] = {
        "sub": str(user_id),
        "org_id": str(organization_id),
        "role": str(role),
        "jti": str(uuid.uuid4()),
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }

    return jwt.encode(
        payload,
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM
    )


def decode_access_token(token: str) -> Dict[str, Any]:
    """
    Decode and validate a JWT access token.
    Enforces signature verification, expiration check, and token type validation.
    """
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
            options={"require": ["sub", "org_id", "role", "exp", "iat", "type"]}
        )
        if payload.get("type") != "access":
            raise jwt.InvalidTokenError("Invalid token type; expected access token.")
        return payload
    except jwt.PyJWTError as e:
        raise e


def generate_opaque_refresh_token() -> Tuple[str, str]:
    """
    Generate a cryptographically secure random opaque token.
    Returns (raw_token, sha256_hash). Only the hash is ever stored in the database.
    """
    raw_token = secrets.token_urlsafe(48)
    token_hash = hash_token(raw_token)
    return raw_token, token_hash


def hash_token(raw_token: str) -> str:
    """Compute SHA-256 hash of an opaque token string."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
