from typing import Any, List, Optional, Union
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse
from pydantic import AnyHttpUrl, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
import json

KNOWN_INSECURE_DEV_JWT_SECRET = "coldchain360-dev-insecure-secret-key-change-in-production-1234567890"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore"
    )

    PROJECT_NAME: str = "ColdChain360 API"
    VERSION: str = "0.1.0"
    ENV: str = "development"
    DEBUG: bool = True
    API_V1_PREFIX: str = "/api/v1"

    # CORS Configuration
    BACKEND_CORS_ORIGINS: Union[List[str], str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]

    @field_validator("BACKEND_CORS_ORIGINS", mode="before")
    @classmethod
    def assemble_cors_origins(cls, v: Any) -> List[str]:
        if isinstance(v, str):
            if v.startswith("[") and v.endswith("]"):
                try:
                    return json.loads(v)
                except Exception:
                    pass
            return [i.strip() for i in v.split(",") if i.strip()]
        elif isinstance(v, list):
            return [str(i) for i in v]
        return []

    # Database Configuration
    POSTGRES_SERVER: str = "127.0.0.1"
    POSTGRES_PORT: int = 5433
    POSTGRES_USER: str = "postgres"
    POSTGRES_PASSWORD: str = "shahid25"
    POSTGRES_DB: str = "coldchain360_db"

    DATABASE_URL: str = "postgresql+asyncpg://postgres:shahid25@127.0.0.1:5433/coldchain360_db"
    DATABASE_URL_UNPOOLED: Optional[str] = None
    DATABASE_URL_SYNC: str = "postgresql+psycopg2://postgres:shahid25@127.0.0.1:5433/coldchain360_db"

    @field_validator("DATABASE_URL", "DATABASE_URL_UNPOOLED", mode="after")
    @classmethod
    def normalize_asyncpg_url(cls, v: Optional[str]) -> Optional[str]:
        if not v:
            return v
        raw = v.strip().strip("'\"")
        if raw.startswith("postgresql://"):
            raw = "postgresql+asyncpg://" + raw[len("postgresql://"):]
        elif raw.startswith("postgres://"):
            raw = "postgresql+asyncpg://" + raw[len("postgres://"):]

        parsed = urlparse(raw)
        query_params = parse_qs(parsed.query)

        # asyncpg does not accept channel_binding
        query_params.pop("channel_binding", None)

        # Map sslmode to ssl for asyncpg
        if "sslmode" in query_params:
            ssl_val = query_params.pop("sslmode")[0]
            if "ssl" not in query_params:
                query_params["ssl"] = [ssl_val]

        new_query = urlencode(query_params, doseq=True)
        return urlunparse((parsed.scheme, parsed.netloc, parsed.path, parsed.params, new_query, parsed.fragment))

    @field_validator("DATABASE_URL_SYNC", mode="after")
    @classmethod
    def normalize_sync_url(cls, v: Optional[str]) -> Optional[str]:
        if not v:
            return v
        raw = v.strip().strip("'\"")
        if raw.startswith("postgresql://"):
            raw = "postgresql+psycopg2://" + raw[len("postgresql://"):]
        elif raw.startswith("postgres://"):
            raw = "postgresql+psycopg2://" + raw[len("postgres://"):]
        return raw

    # Authentication & Security
    JWT_SECRET_KEY: str = "coldchain360-dev-insecure-secret-key-change-in-production-1234567890"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # Cookie Security Settings
    COOKIE_SECURE: bool = False
    COOKIE_SAMESITE: str = "lax"
    REFRESH_COOKIE_NAME: str = "cc360_refresh_token"
    REFRESH_COOKIE_PATH: str = "/api/v1/auth"

    # Export & Reporting Security Guardrails (Phase 5A.7)
    EXPORT_RATE_LIMIT_PER_MINUTE: int = 10
    MAX_OPERATIONAL_REPORT_DAYS: int = 365
    MAX_FINANCIAL_STATEMENT_DAYS: int = 730

    @model_validator(mode="after")
    def validate_production_security(self) -> "Settings":
        is_prod = self.ENV.strip().lower() in ("production", "prod")

        # Task 1: JWT Production Safety
        if is_prod:
            if not self.JWT_SECRET_KEY or not self.JWT_SECRET_KEY.strip():
                raise ValueError(
                    "JWT_SECRET_KEY must be set in production/prod environment. "
                    "Application startup aborted to prevent insecure authentication."
                )
            if self.JWT_SECRET_KEY == KNOWN_INSECURE_DEV_JWT_SECRET:
                raise ValueError(
                    "Known insecure development JWT_SECRET_KEY cannot be used in production/prod environment. "
                    "Provide a strong, randomly generated secret key (minimum 32 characters)."
                )
            if len(self.JWT_SECRET_KEY) < 32:
                raise ValueError(
                    "JWT_SECRET_KEY in production/prod must be at least 32 characters in length."
                )

        # Task 3: Cookie and CORS Configuration
        if is_prod:
            if not self.COOKIE_SECURE:
                raise ValueError(
                    "COOKIE_SECURE must be True in production/prod environment to ensure "
                    "session cookies are transmitted only over HTTPS."
                )

        # Validate SameSite value
        samesite_lower = (self.COOKIE_SAMESITE or "").strip().lower()
        if samesite_lower not in ("lax", "strict", "none"):
            raise ValueError("COOKIE_SAMESITE must be one of 'lax', 'strict', or 'none'.")
        if samesite_lower == "none" and not self.COOKIE_SECURE:
            raise ValueError("COOKIE_SAMESITE='none' requires COOKIE_SECURE=True.")

        # Validate CORS origins: Never allow wildcard '*' with credentials
        cors_origins = self.BACKEND_CORS_ORIGINS
        if isinstance(cors_origins, list):
            if any(str(o).strip() == "*" for o in cors_origins):
                raise ValueError(
                    "Wildcard origin '*' is not allowed in BACKEND_CORS_ORIGINS when credentialed "
                    "requests (cookies/authorization headers) are supported. Specify explicit origin domains."
                )
        elif isinstance(cors_origins, str):
            if cors_origins.strip() == "*":
                raise ValueError(
                    "Wildcard origin '*' is not allowed in BACKEND_CORS_ORIGINS when credentialed "
                    "requests (cookies/authorization headers) are supported. Specify explicit origin domains."
                )

        return self


settings = Settings()

