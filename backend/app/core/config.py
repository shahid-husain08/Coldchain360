from typing import Any, List, Union
from pydantic import AnyHttpUrl, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
import json


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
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
    DATABASE_URL_SYNC: str = "postgresql+psycopg2://postgres:shahid25@127.0.0.1:5433/coldchain360_db"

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


settings = Settings()

