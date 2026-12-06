"""Application settings loaded from environment variables."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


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

    firebase_project_id: str = "deadlinex-local"
    firebase_auth_emulator_host: str | None = Field(default="localhost:9099")
    firebase_service_account_base64: str | None = None

    cursor_signing_secret: str = "replace-with-local-dev-cursor-secret"
    match_refresh_max_requests: int = Field(default=10, ge=1, le=200)
    match_refresh_window_seconds: int = Field(default=60, ge=1, le=3600)

    email_provider: Literal["smtp", "resend", "console"] = "smtp"
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    email_from: str = "noreply@deadlinex.local"
    resend_api_key: str | None = None

    ingestion_allowed_domains: str = ""
    ingestion_connect_timeout_seconds: float = Field(default=5.0, ge=0.5, le=60.0)
    ingestion_read_timeout_seconds: float = Field(default=10.0, ge=0.5, le=120.0)
    ingestion_max_response_bytes: int = Field(default=2_000_000, ge=10_000, le=10_000_000)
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

    @field_validator(
        "firebase_auth_emulator_host",
        "firebase_service_account_base64",
        "celery_broker_url",
        "celery_result_backend",
        mode="before",
    )
    @classmethod
    def _empty_str_to_none(cls, value: object) -> object:
        if isinstance(value, str) and value.strip() == "":
            return None
        return value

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
