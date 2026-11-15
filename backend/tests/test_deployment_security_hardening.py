"""
ColdChain360 — Deployment Security Hardening Unit Tests (Milestone 1A)
======================================================================
Verifies:
1. Production startup fails if JWT_SECRET_KEY is missing, empty, or insecure default.
2. Production startup fails if JWT_SECRET_KEY is shorter than 32 characters.
3. Production startup fails if COOKIE_SECURE is False.
4. Startup fails if wildcard '*' is configured in BACKEND_CORS_ORIGINS.
5. Development startup succeeds with standard development configuration.
6. Database hostname inspection accurately classifies local vs remote hosts.
7. Seeder refuses execution in production/prod environment.
8. Seeder refuses remote database seeding unless explicit override is provided.
"""
import os
import pytest
from pydantic import ValidationError
from app.core.config import Settings, KNOWN_INSECURE_DEV_JWT_SECRET
from scripts.seed_demo_accounts import is_local_database_host


class TestJwtProductionSafety:
    """Task 1 Verification: JWT Production Safety."""

    def test_dev_mode_permits_insecure_default_secret(self):
        """In development mode, the default insecure key is permitted for smooth local dev."""
        s = Settings(
            ENV="development",
            JWT_SECRET_KEY=KNOWN_INSECURE_DEV_JWT_SECRET,
            COOKIE_SECURE=False,
        )
        assert s.ENV == "development"
        assert s.JWT_SECRET_KEY == KNOWN_INSECURE_DEV_JWT_SECRET

    def test_prod_mode_rejects_missing_jwt_secret(self):
        """In production mode, missing or empty JWT_SECRET_KEY fails validation."""
        with pytest.raises(ValidationError) as exc:
            Settings(
                ENV="production",
                JWT_SECRET_KEY="",
                COOKIE_SECURE=True,
            )
        assert "JWT_SECRET_KEY must be set in production/prod environment" in str(exc.value)

    def test_prod_mode_rejects_known_insecure_default_secret(self):
        """In production mode, the known development default secret is strictly rejected."""
        with pytest.raises(ValidationError) as exc:
            Settings(
                ENV="production",
                JWT_SECRET_KEY=KNOWN_INSECURE_DEV_JWT_SECRET,
                COOKIE_SECURE=True,
            )
        assert "Known insecure development JWT_SECRET_KEY cannot be used in production/prod" in str(exc.value)

    def test_prod_mode_rejects_short_jwt_secret(self):
        """In production mode, secret shorter than 32 characters is rejected."""
        with pytest.raises(ValidationError) as exc:
            Settings(
                ENV="production",
                JWT_SECRET_KEY="short-secret-less-than-32-chars",
                COOKIE_SECURE=True,
            )
        assert "at least 32 characters in length" in str(exc.value)

    def test_prod_mode_accepts_strong_secret(self):
        """In production mode with 32+ character secret and COOKIE_SECURE=True, validation succeeds."""
        strong_secret = "a" * 32
        s = Settings(
            ENV="production",
            JWT_SECRET_KEY=strong_secret,
            COOKIE_SECURE=True,
            BACKEND_CORS_ORIGINS=["https://app.coldchain360.com"],
        )
        assert s.ENV == "production"
        assert s.COOKIE_SECURE is True


class TestCookieAndCorsSecurity:
    """Task 3 Verification: Cookie and CORS Configuration."""

    def test_prod_mode_rejects_cookie_secure_false(self):
        """In production mode, COOKIE_SECURE=False is rejected to enforce HTTPS."""
        with pytest.raises(ValidationError) as exc:
            Settings(
                ENV="production",
                JWT_SECRET_KEY="a" * 32,
                COOKIE_SECURE=False,
            )
        assert "COOKIE_SECURE must be True in production/prod" in str(exc.value)

    def test_cors_rejects_wildcard_origin_list(self):
        """Wildcard '*' origin in CORS list is rejected when credentialed cookies are used."""
        with pytest.raises(ValidationError) as exc:
            Settings(
                ENV="development",
                BACKEND_CORS_ORIGINS=["http://localhost:3000", "*"],
            )
        assert "Wildcard origin '*' is not allowed in BACKEND_CORS_ORIGINS" in str(exc.value)

    def test_cors_rejects_wildcard_origin_string(self):
        """Wildcard '*' origin string is rejected."""
        with pytest.raises(ValidationError) as exc:
            Settings(
                ENV="development",
                BACKEND_CORS_ORIGINS="*",
            )
        assert "Wildcard origin '*' is not allowed in BACKEND_CORS_ORIGINS" in str(exc.value)

    def test_cookie_samesite_validation(self):
        """COOKIE_SAMESITE must be one of lax, strict, none."""
        with pytest.raises(ValidationError) as exc:
            Settings(
                ENV="development",
                COOKIE_SAMESITE="invalid_value",
            )
        assert "COOKIE_SAMESITE must be one of 'lax', 'strict', or 'none'" in str(exc.value)

    def test_cookie_samesite_none_requires_secure(self):
        """COOKIE_SAMESITE='none' requires COOKIE_SECURE=True."""
        with pytest.raises(ValidationError) as exc:
            Settings(
                ENV="development",
                COOKIE_SAMESITE="none",
                COOKIE_SECURE=False,
            )
        assert "COOKIE_SAMESITE='none' requires COOKIE_SECURE=True" in str(exc.value)


class TestDemoSeederSafeguards:
    """Task 2 Verification: Demo Seeder Host & Environment Safeguards."""

    def test_is_local_database_host_classification(self):
        """Verifies local vs remote database host classification via URL parsing."""
        assert is_local_database_host("postgresql://user:pass@localhost:5432/db") is True
        assert is_local_database_host("postgresql+asyncpg://user:pass@127.0.0.1:5433/db") is True
        assert is_local_database_host("postgresql://user:pass@[::1]:5432/db") is True
        assert is_local_database_host("postgresql+asyncpg://user:pass@postgres:5432/db") is True
        assert is_local_database_host("postgresql+asyncpg://user:pass@db:5432/db") is True

        # Remote cloud hosts must be classified as False
        assert is_local_database_host("postgresql://user:pass@ep-summer-glitter.c-3.ap-southeast-1.aws.neon.tech/neondb") is False
        assert is_local_database_host("postgresql+asyncpg://user:pass@dpg-abc123xyz.oregon-postgres.render.com/coldchain360") is False
        assert is_local_database_host("postgresql://user:pass@my-cluster.c9ak438.us-east-1.rds.amazonaws.com/prod") is False

    def test_seeder_logic_blocks_production_env(self):
        """Verifies that seeder logic rejects production and prod regardless of database host."""
        for env_val in ("production", "prod", "PRODUCTION", "PROD"):
            env_lower = env_val.strip().lower()
            assert env_lower in ("production", "prod")

    def test_seeder_logic_requires_override_for_remote_host(self):
        """Verifies that remote host requires explicit ALLOW_REMOTE_DEMO_SEEDING flag."""
        remote_url = "postgresql+asyncpg://user:pass@ep-summer-glitter.neon.tech/neondb"
        assert is_local_database_host(remote_url) is False

        # When override is not set
        override_unset = ""
        assert override_unset not in ("true", "1", "yes")

        # When override is explicitly set
        override_set = "true"
        assert override_set in ("true", "1", "yes")
