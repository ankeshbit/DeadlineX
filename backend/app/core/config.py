"""Application settings loaded from environment variables."""

import logging
from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)


def normalize_psycopg_url(value: str) -> str:
    """Ensure Postgres DSNs use SQLAlchemy's psycopg 3 dialect."""
    cleaned = value.strip()
    if cleaned.startswith("postgres://"):
        return "postgresql+psycopg://" + cleaned[len("postgres://") :]
    if cleaned.startswith("postgresql://"):
        return "postgresql+psycopg://" + cleaned[len("postgresql://") :]
    return cleaned


class Settings(BaseSettings):
    """Typed application configuration backed by environment variables."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "DeadlineX"
    app_env: Literal["local", "test", "staging", "production"] = "local"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    database_url: str = (
        "postgresql+psycopg://deadlinex:deadlinex_dev_password@localhost:5432/deadlinex"
    )
    database_direct_url: str = (
        "postgresql+psycopg://deadlinex:deadlinex_dev_password@localhost:5432/deadlinex"
    )
    database_url_unpooled: str | None = None
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=5, ge=0, le=50)
    db_pool_recycle: int = Field(default=300, ge=30)
    db_connect_timeout: int = Field(default=5, ge=1, le=60)
    db_echo: bool = False
    redis_url: str = "redis://localhost:6379/0"

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    forwarded_allow_ips: str | None = None

    firebase_project_id: str = "deadlinex-local"
    firebase_auth_emulator_host: str | None = Field(default="localhost:9099")
    firebase_service_account_base64: str | None = None

    cursor_signing_secret: str = "replace-with-local-dev-cursor-secret"
    max_request_body_bytes: int = Field(default=1_048_576, ge=4096, le=10_485_760)
    # Disabled (None) until owner/legal confirms 17+ vs 18+ under DPDP Act 2023.
    minimum_age: int | None = None
    match_refresh_max_requests: int = Field(default=10, ge=1, le=200)
    match_refresh_window_seconds: int = Field(default=60, ge=1, le=3600)
    rate_limit_auth_sync_max_requests: int = Field(default=30, ge=1, le=1000)
    rate_limit_auth_sync_window_seconds: int = Field(default=60, ge=1, le=3600)
    rate_limit_discovery_max_requests: int = Field(default=120, ge=1, le=5000)
    rate_limit_discovery_window_seconds: int = Field(default=60, ge=1, le=3600)
    rate_limit_reminders_write_max_requests: int = Field(default=30, ge=1, le=1000)
    rate_limit_reminders_write_window_seconds: int = Field(default=60, ge=1, le=3600)
    rate_limit_admin_run_max_requests: int = Field(default=20, ge=1, le=1000)
    rate_limit_admin_run_window_seconds: int = Field(default=60, ge=1, le=3600)
    rate_limit_account_delete_max_requests: int = Field(default=5, ge=1, le=100)
    rate_limit_account_delete_window_seconds: int = Field(default=300, ge=1, le=3600)
    rate_limit_report_submit_max_requests: int = Field(default=10, ge=1, le=500)
    rate_limit_report_submit_window_seconds: int = Field(default=86400, ge=60, le=604800)
    rate_limit_data_export_max_requests: int = Field(default=5, ge=1, le=200)
    rate_limit_data_export_window_seconds: int = Field(default=3600, ge=60, le=86400)

    email_provider: Literal["smtp", "resend", "console"] = "smtp"
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    email_from: str = "noreply@deadlinex.local"
    resend_api_key: str | None = None

    ingestion_allowed_domains: str = ""
    ingestion_connect_timeout_seconds: float = Field(default=5.0, ge=0.5, le=60.0)
    ingestion_read_timeout_seconds: float = Field(default=10.0, ge=0.5, le=120.0)
    ingestion_max_response_bytes: int = Field(default=4_000_000, ge=10_000, le=10_000_000)
    ingestion_max_redirects: int = Field(default=3, ge=0, le=5)
    ingestion_user_agent: str = "DeadlineXBot/0.1 (+https://deadlinex.local)"

    celery_broker_url: str | None = None
    celery_result_backend: str | None = None
    celery_worker_concurrency: int = Field(default=2, ge=1, le=32)
    celery_worker_prefetch_multiplier: int = Field(default=1, ge=1, le=16)
    celery_task_time_limit_seconds: int = Field(default=300, ge=30, le=3600)
    celery_task_soft_time_limit_seconds: int = Field(default=240, ge=15, le=3540)
    celery_beat_ingestion_poll_seconds: int = Field(default=300, ge=30, le=86400)
    celery_beat_due_reminders_seconds: int = Field(default=60, ge=15, le=3600)
    celery_beat_email_delivery_seconds: int = Field(default=60, ge=15, le=3600)
    celery_beat_expiry_seconds: int = Field(default=900, ge=60, le=86400)
    celery_beat_recovery_seconds: int = Field(default=300, ge=60, le=86400)
    celery_stuck_sending_timeout_seconds: int = Field(default=900, ge=120, le=86400)
    celery_stuck_run_timeout_seconds: int = Field(default=1200, ge=120, le=86400)

    @field_validator("database_url", "database_direct_url", "database_url_unpooled", mode="before")
    @classmethod
    def _normalize_db_urls(cls, value: object) -> object:
        if isinstance(value, str) and value.strip():
            return normalize_psycopg_url(value)
        if isinstance(value, str) and value.strip() == "":
            return None
        return value

    @model_validator(mode="after")
    def _derive_direct_url_when_unpooled_or_pooled_only(self) -> "Settings":
        if "database_direct_url" not in self.model_fields_set:
            if self.database_url_unpooled:
                self.database_direct_url = self.database_url_unpooled
            elif "database_url" in self.model_fields_set and "-pooler." in self.database_url:
                self.database_direct_url = self.database_url.replace("-pooler.", ".", 1)
        return self

    @model_validator(mode="after")
    def _validate_celery_time_limits(self) -> "Settings":
        if self.celery_task_soft_time_limit_seconds >= self.celery_task_time_limit_seconds:
            raise ValueError(
                "CELERY_TASK_SOFT_TIME_LIMIT_SECONDS must be strictly less than "
                "CELERY_TASK_TIME_LIMIT_SECONDS"
            )
        return self

    @field_validator(
        "firebase_auth_emulator_host",
        "firebase_service_account_base64",
        "celery_broker_url",
        "celery_result_backend",
        "forwarded_allow_ips",
        mode="before",
    )
    @classmethod
    def _empty_str_to_none(cls, value: object) -> object:
        if isinstance(value, str) and value.strip() == "":
            return None
        return value

    @field_validator("minimum_age", mode="before")
    @classmethod
    def _validate_minimum_age(cls, value: object) -> int | None:
        if value is None:
            return None
        if isinstance(value, bool):
            raise ValueError("MINIMUM_AGE must be an integer between 13 and 100, or unset.")
        if isinstance(value, int):
            parsed = value
        elif isinstance(value, str):
            cleaned = value.strip()
            if not cleaned:
                return None
            if not cleaned.isdigit():
                raise ValueError(
                    "MINIMUM_AGE must be an integer between 13 and 100 (or unset until confirmed)."
                )
            parsed = int(cleaned)
        else:
            raise ValueError("MINIMUM_AGE must be an integer between 13 and 100, or unset.")

        if parsed < 13 or parsed > 100:
            raise ValueError("MINIMUM_AGE must be between 13 and 100 when configured.")
        return parsed

    @property
    def cors_origin_list(self) -> list[str]:
        """Parse comma-separated CORS origins into a clean list."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def ingestion_allowed_domain_list(self) -> list[str]:
        """Parse optional comma-separated SSRF domain allowlist into lowercase hosts."""
        return [
            host.strip().lower()
            for host in self.ingestion_allowed_domains.split(",")
            if host.strip()
        ]

    @property
    def effective_celery_broker_url(self) -> str:
        """Return configured Celery broker URL, defaulting cleanly to REDIS_URL."""
        return self.celery_broker_url or self.redis_url

    @property
    def sqlalchemy_psycopg_dsn(self) -> str:
        """Return a libpq-compatible DSN by stripping the SQLAlchemy driver suffix."""
        return self.database_url.replace("postgresql+psycopg://", "postgresql://", 1)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()


def validate_runtime_settings(settings: Settings) -> None:
    """Fail closed when staging/production runs with insecure development defaults."""
    origins = settings.cors_origin_list
    if any(origin == "*" for origin in origins):
        raise ValueError("CORS_ORIGINS cannot contain wildcard '*' when credentials are enabled")

    if settings.app_env not in ("staging", "production"):
        return

    if not settings.forwarded_allow_ips:
        logger.warning(
            "FORWARDED_ALLOW_IPS is unset in %s; if running behind a reverse proxy, set "
            "FORWARDED_ALLOW_IPS to trusted proxy IPs/CIDRs (never '*') so client IPs and rate "
            "limits are accurate.",
            settings.app_env,
        )
    elif settings.forwarded_allow_ips.strip() == "*":
        logger.warning(
            "FORWARDED_ALLOW_IPS is set to '*' in %s; restrict it to trusted proxy IPs/CIDRs.",
            settings.app_env,
        )

    if not origins:
        raise ValueError("CORS_ORIGINS must declare at least one trusted origin in staging/prod")

    if settings.firebase_auth_emulator_host:
        raise ValueError(
            "FIREBASE_AUTH_EMULATOR_HOST must be unset/empty in staging and production"
        )

    if (
        settings.cursor_signing_secret == "replace-with-local-dev-cursor-secret"
        or len(settings.cursor_signing_secret.strip()) < 32
    ):
        raise ValueError(
            "CURSOR_SIGNING_SECRET must be a strong secret (>= 32 chars) in staging/production"
        )

    if settings.email_provider == "resend" and not (
        settings.resend_api_key and settings.resend_api_key.strip()
    ):
        raise ValueError("RESEND_API_KEY is required when EMAIL_PROVIDER=resend in staging/prod")

    if settings.app_env == "production":
        if settings.db_echo:
            raise ValueError("DB_ECHO must be false in production")
        if settings.firebase_project_id.strip() == "deadlinex-local":
            raise ValueError(
                "FIREBASE_PROJECT_ID must not use local emulator default in production"
            )
        if any(origin.startswith(("http://localhost", "http://127.0.0.1")) for origin in origins):
            raise ValueError("CORS_ORIGINS cannot allow localhost origins in production")
