from __future__ import annotations

import logging
import re
from functools import cached_property
from pathlib import Path
from email.utils import parseaddr
from urllib.parse import urlsplit
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration loaded from environment variables or a local .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "WorkWise-X"
    app_version: str = "3.0.4"
    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    public_base_url: str | None = None

    storage_backend: Literal["local", "firestore"] = "local"
    local_db_path: str = "/tmp/ai-advantage-navigator.sqlite3"
    google_cloud_project: str | None = None

    session_secret: str = "change-me-for-production"
    # Retain the canonical __session name so browser cookies remain stable across
    # deployment targets and prior public releases.
    session_cookie_name: str = "__session"
    legacy_session_cookie_name: str = "ai_advantage_session"
    session_max_age_seconds: int = Field(default=60 * 60 * 24 * 30, ge=300, le=60 * 60 * 24 * 365)
    # Retained only so /api/session can remove the obsolete double-submit cookie.
    csrf_cookie_name: str = "ai_advantage_csrf"
    auth_token_ttl_seconds: int = Field(default=60 * 60, ge=300, le=60 * 60 * 24 * 7)
    email_verification_ttl_seconds: int = Field(default=60 * 60 * 24, ge=300, le=60 * 60 * 24 * 30)
    require_email_verification: bool = False
    consent_version: str = "2026-07-26"
    privacy_version: str = "2026-07-26"
    admin_emails: str = ""

    email_delivery_mode: Literal["console", "smtp", "disabled"] = "console"
    email_from: str = "WorkWise-X <no-reply@example.com>"
    smtp_host: str | None = None
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str | None = None
    smtp_password: str | None = Field(default=None, repr=False)
    smtp_starttls: bool = True

    ai_enabled: bool = True
    openai_api_key: str | None = Field(default=None, repr=False)
    openai_model: str = "gpt-5.6-luna"
    openai_reasoning_effort: Literal["none", "low", "medium", "high"] = "low"
    openai_timeout_seconds: float = Field(default=75.0, ge=1.0, le=300.0)
    openai_max_retries: int = Field(default=2, ge=0, le=10)
    max_ai_concurrency: int = Field(default=4, ge=1, le=100)

    realtime_enabled: bool = True
    realtime_model: str = "gpt-realtime-2.1-mini"
    realtime_voice: str = "marin"
    realtime_timeout_seconds: float = Field(default=30.0, ge=1.0, le=120.0)

    enable_api_docs: bool = False
    max_request_bytes: int = Field(default=1_000_000, ge=10_000, le=100_000_000)
    assessment_rate_limit: int = Field(default=8, ge=0, le=100_000)
    assessment_rate_window_seconds: int = Field(default=3600, ge=1, le=2_592_000)
    consult_rate_limit: int = Field(default=40, ge=0, le=100_000)
    consult_rate_window_seconds: int = Field(default=3600, ge=1, le=2_592_000)
    realtime_rate_limit: int = Field(default=12, ge=0, le=100_000)
    realtime_rate_window_seconds: int = Field(default=3600, ge=1, le=2_592_000)
    auth_rate_limit: int = Field(default=15, ge=0, le=100_000)
    auth_rate_window_seconds: int = Field(default=900, ge=1, le=2_592_000)

    monthly_assessment_quota: int = Field(default=20, ge=0, le=1_000_000)
    monthly_consult_quota: int = Field(default=250, ge=0, le=10_000_000)
    monthly_realtime_session_quota: int = Field(default=40, ge=0, le=1_000_000)
    daily_global_ai_operation_limit: int = Field(default=2000, ge=0, le=100_000_000)
    minimum_org_aggregate_members: int = Field(default=3, ge=2, le=100_000)
    public_passport_enabled: bool = True
    intelligence_default_expiry_days: int = Field(default=180, ge=1, le=3650)
    cron_secret: str | None = Field(default=None, repr=False)

    @field_validator("public_base_url")
    @classmethod
    def validate_public_base_url(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        normalized = value.strip().rstrip("/")
        parsed = urlsplit(normalized)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.netloc
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("PUBLIC_BASE_URL must be an http(s) origin without credentials, a path, query or fragment")
        return normalized


    @field_validator("smtp_host", "smtp_username", mode="before")
    @classmethod
    def strip_optional_email_setting(cls, value: object) -> object:
        if value is None:
            return None
        normalized = str(value).strip()
        return normalized or None

    @field_validator("email_from")
    @classmethod
    def validate_email_from(cls, value: str) -> str:
        normalized = value.strip()
        if "\r" in normalized or "\n" in normalized:
            raise ValueError("EMAIL_FROM cannot contain line breaks")
        _, address = parseaddr(normalized)
        if not address or "@" not in address:
            raise ValueError("EMAIL_FROM must contain a valid sender address")
        return normalized

    @field_validator("session_secret")
    @classmethod
    def validate_session_secret(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("SESSION_SECRET cannot be empty")
        return value.strip()

    @field_validator("realtime_voice")
    @classmethod
    def validate_voice(cls, value: str) -> str:
        value = value.strip().lower()
        if not value:
            raise ValueError("REALTIME_VOICE cannot be empty")
        return value

    @cached_property
    def project_root(self) -> Path:
        return Path(__file__).resolve().parent.parent

    @cached_property
    def static_dir(self) -> Path:
        return Path(__file__).resolve().parent / "static"

    @cached_property
    def data_dir(self) -> Path:
        return Path(__file__).resolve().parent / "data"

    @cached_property
    def public_site_dir(self) -> Path:
        return self.project_root / "public-site"

    @property
    def secure_cookies(self) -> bool:
        return self.environment == "production"

    @property
    def effective_ai_enabled(self) -> bool:
        return self.ai_enabled and bool(self.openai_api_key)

    @property
    def effective_realtime_enabled(self) -> bool:
        return self.realtime_enabled and self.effective_ai_enabled

    @property
    def admin_email_set(self) -> set[str]:
        return {
            item.strip().casefold()
            for item in re.split(r"[;,]", self.admin_emails)
            if item.strip()
        }

    @property
    def effective_email_delivery_mode(self) -> str:
        if self.email_delivery_mode == "console" and self.environment == "production":
            return "disabled"
        if self.email_delivery_mode == "smtp":
            if not self.smtp_host or not self.email_from:
                return "disabled"
            if self.smtp_username and not self.smtp_password:
                return "disabled"
        return self.email_delivery_mode

    @property
    def password_reset_enabled(self) -> bool:
        return self.effective_email_delivery_mode in {"smtp", "console"}

    def validate_for_startup(self) -> None:
        if self.environment == "production" and self.session_secret == "change-me-for-production":
            raise RuntimeError(
                "SESSION_SECRET must be supplied from Secret Manager in production."
            )
        if self.storage_backend == "firestore" and not self.google_cloud_project:
            logging.getLogger(__name__).warning(
                "GOOGLE_CLOUD_PROJECT is not set; Firestore will try Application Default Credentials."
            )
        if self.ai_enabled and not self.openai_api_key:
            logging.getLogger(__name__).warning(
                "AI_ENABLED is true but OPENAI_API_KEY is absent. The app will use deterministic fallback reports."
            )
        if self.require_email_verification and self.effective_email_delivery_mode == "disabled":
            raise RuntimeError(
                "REQUIRE_EMAIL_VERIFICATION requires EMAIL_DELIVERY_MODE=console or smtp."
            )
        if self.environment == "production" and not self.public_base_url:
            logging.getLogger(__name__).warning(
                "PUBLIC_BASE_URL is not set; account links will use the request host. Set the final App Engine or custom-domain origin for public deployment."
            )
        if self.environment == "production" and self.email_delivery_mode == "console":
            logging.getLogger(__name__).warning(
                "EMAIL_DELIVERY_MODE=console is disabled in production. Configure SMTP for email verification and password recovery."
            )
        if self.environment == "production" and self.email_delivery_mode == "smtp" and not self.password_reset_enabled:
            raise RuntimeError(
                "EMAIL_DELIVERY_MODE=smtp requires SMTP_HOST, EMAIL_FROM, and SMTP_PASSWORD when SMTP_USERNAME is set."
            )


def configure_logging(settings: Settings) -> None:
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
