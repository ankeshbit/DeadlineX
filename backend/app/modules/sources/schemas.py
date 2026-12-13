"""Pydantic schemas for admin opportunity sources, ingestion runs, and review submissions."""

from __future__ import annotations

import json
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.ingestion.normalizer import clean_plain_text, sanitize_source_config
from app.modules.opportunities.schemas import (
    AdminOpportunityOut,
    OpportunityCreateIn,
    OpportunityUpdateIn,
)

SourceTypeLiteral = Literal["rss", "api", "html"]
ConnectorKeyLiteral = Literal["rss_generic", "json_api_generic", "html_selector"]
SubmissionStatusLiteral = Literal["pending", "accepted", "rejected", "duplicate"]
SubmissionGeoScopeLiteral = Literal["india", "global", "international", "india_or_global"]

_DEFAULT_CONNECTOR_BY_TYPE: dict[str, str] = {
    "rss": "rss_generic",
    "api": "json_api_generic",
    "html": "html_selector",
}


def _validate_bounded_config(config: dict[str, Any]) -> dict[str, Any]:
    def _check_depth(obj: Any, depth: int) -> None:
        if depth > 6:
            raise ValueError("config nesting depth must not exceed 6 levels")
        if isinstance(obj, dict):
            if len(obj) > 50:
                raise ValueError("config objects must not exceed 50 keys")
            for v in obj.values():
                _check_depth(v, depth + 1)
        elif isinstance(obj, list):
            if len(obj) > 100:
                raise ValueError("config lists must not exceed 100 items")
            for item in obj:
                _check_depth(item, depth + 1)

    _check_depth(config, 1)
    if len(json.dumps(config, default=str).encode("utf-8")) > 16384:
        raise ValueError("config payload must not exceed 16384 bytes")
    return config


class SourceCreateIn(BaseModel):
    """Payload for POST /v1/admin/sources."""

    model_config = ConfigDict(extra="forbid")

    name: str
    base_url: str
    source_type: SourceTypeLiteral
    connector_key: ConnectorKeyLiteral | None = None
    config: dict[str, Any] = Field(default_factory=dict)
    fetch_interval_minutes: int = Field(default=360, ge=60, le=10080)
    rate_limit_per_minute: int = Field(default=10, ge=1, le=120)
    enabled: bool = False
    terms_reviewed: bool = False
    terms_notes: str | None = None
    default_category_id: UUID | None = None

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        cleaned = clean_plain_text(value, max_length=160)
        if not cleaned or len(cleaned) < 2:
            raise ValueError("name must be at least 2 characters")
        return cleaned

    @field_validator("base_url")
    @classmethod
    def _validate_base_url(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned or len(cleaned) > 2048:
            raise ValueError("base_url must be between 1 and 2048 characters")
        return cleaned

    @field_validator("config")
    @classmethod
    def _validate_config_bounds(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _validate_bounded_config(value)

    @field_validator("terms_notes")
    @classmethod
    def _validate_terms_notes(cls, value: str | None) -> str | None:
        return clean_plain_text(value, max_length=1000)

    @model_validator(mode="after")
    def _validate_connector_and_terms(self) -> SourceCreateIn:
        if self.connector_key is None:
            self.connector_key = _DEFAULT_CONNECTOR_BY_TYPE[self.source_type]  # type: ignore[assignment]
        expected_connector = _DEFAULT_CONNECTOR_BY_TYPE[self.source_type]
        if self.connector_key != expected_connector:
            raise ValueError(
                f"source_type '{self.source_type}' requires connector_key '{expected_connector}'"
            )
        if self.enabled and not self.terms_reviewed:
            raise ValueError("terms_reviewed must be true before enabling a source")
        return self


class SourceUpdateIn(BaseModel):
    """Partial update payload for PATCH /v1/admin/sources/{source_id}."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    base_url: str | None = None
    connector_key: ConnectorKeyLiteral | None = None
    config: dict[str, Any] | None = None
    fetch_interval_minutes: int | None = Field(default=None, ge=60, le=10080)
    rate_limit_per_minute: int | None = Field(default=None, ge=1, le=120)
    enabled: bool | None = None
    terms_reviewed: bool | None = None
    terms_notes: str | None = None
    default_category_id: UUID | None = None

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = clean_plain_text(value, max_length=160)
        if not cleaned or len(cleaned) < 2:
            raise ValueError("name must be at least 2 characters")
        return cleaned

    @field_validator("base_url")
    @classmethod
    def _validate_base_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned or len(cleaned) > 2048:
            raise ValueError("base_url must be between 1 and 2048 characters")
        return cleaned

    @field_validator("config")
    @classmethod
    def _validate_config_bounds(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        if value is None:
            return None
        return _validate_bounded_config(value)

    @field_validator("terms_notes")
    @classmethod
    def _validate_terms_notes(cls, value: str | None) -> str | None:
        return clean_plain_text(value, max_length=1000)


class SourceRunOut(BaseModel):
    """Serialized ingestion run history item."""

    id: UUID
    source_id: UUID
    started_at: datetime
    finished_at: datetime | None
    status: str
    items_found: int
    items_parsed: int
    items_new: int
    items_changed: int
    items_rejected: int
    duplicates_detected: int
    retry_count: int
    http_status: int | None
    error_message: str | None
    errors: list[dict[str, Any]] | None
    created_at: datetime


class SourceRunListOut(BaseModel):
    """Paginated response for GET /v1/admin/sources/{source_id}/runs."""

    items: list[SourceRunOut]
    total: int
    limit: int
    offset: int


class SourceOut(BaseModel):
    """Sanitized source response (secret config fields redacted)."""

    id: UUID
    name: str
    base_url: str
    source_type: str
    connector_key: str
    config: dict[str, Any]
    fetch_interval_minutes: int
    rate_limit_per_minute: int
    enabled: bool
    robots_checked_at: datetime | None
    terms_reviewed_at: datetime | None
    terms_notes: str | None
    default_category_id: UUID | None
    reliability_score: Decimal | None
    last_attempted_at: datetime | None
    last_success_at: datetime | None
    last_failure_at: datetime | None
    consecutive_failures: int
    etag: str | None
    last_modified: str | None
    created_at: datetime
    updated_at: datetime
    latest_run: SourceRunOut | None = None

    @field_validator("config", mode="before")
    @classmethod
    def _redact_config(cls, value: dict[str, Any] | None) -> dict[str, Any]:
        return sanitize_source_config(value or {})


class SourceDetailOut(SourceOut):
    """Detailed source view including recent runs."""

    recent_runs: list[SourceRunOut] = Field(default_factory=list)


class SourceListOut(BaseModel):
    """Paginated response for GET /v1/admin/sources."""

    items: list[SourceOut]
    total: int
    limit: int
    offset: int


class RawItemSummaryOut(BaseModel):
    """Compact provenance metadata for a staged submission."""

    id: UUID
    external_id: str | None
    source_url: str
    fetched_at: datetime
    content_type: str | None
    content_hash: str
    opportunity_id: UUID | None


class ExtractionJobSummaryOut(BaseModel):
    """Extraction pipeline trace attached to a staged submission."""

    id: UUID
    status: str
    stage: str
    extracted: dict[str, Any] | None
    errors: dict[str, Any] | list[Any] | None
    attempts: int
    started_at: datetime | None
    finished_at: datetime | None


class SubmissionOut(BaseModel):
    """Summary card / row for GET /v1/admin/ingestion/submissions."""

    id: UUID
    submission_kind: str
    source_id: UUID | None
    source_name: str | None
    source_run_id: UUID | None
    raw_item_id: UUID | None
    extraction_job_id: UUID | None
    duplicate_candidate_id: UUID | None
    opportunity_id: UUID | None
    url: str
    title: str | None
    notes: str | None
    status: SubmissionStatusLiteral
    confidence_score: Decimal | None
    confidence_reasons: list[dict[str, Any]]
    validation_warnings: list[str]
    validation_errors: list[str]
    reviewed_by: UUID | None
    reviewed_at: datetime | None
    created_at: datetime
    updated_at: datetime
    opportunity: AdminOpportunityOut | None = None
    duplicate_candidate: AdminOpportunityOut | None = None
    extracted: dict[str, Any] | None = None


class SubmissionDetailOut(SubmissionOut):
    """Detailed submission inspection payload including raw provenance and extraction history."""

    raw_item: RawItemSummaryOut | None = None
    extraction_job: ExtractionJobSummaryOut | None = None


class SubmissionSummaryOut(BaseModel):
    """SQL-aggregated counts for the current submission filter set."""

    missing_deadline_count: int = 0
    missing_eligibility_count: int = 0
    duplicate_candidate_count: int = 0
    by_geographic_scope: dict[str, int] = Field(default_factory=dict)
    by_category: dict[str, int] = Field(default_factory=dict)


class SubmissionListOut(BaseModel):
    """Paginated response for GET /v1/admin/ingestion/submissions."""

    items: list[SubmissionOut]
    total: int
    limit: int
    offset: int
    summary: SubmissionSummaryOut = Field(default_factory=SubmissionSummaryOut)


class SubmissionApproveIn(BaseModel):
    """Payload for POST /v1/admin/ingestion/submissions/{submission_id}/approve."""

    model_config = ConfigDict(extra="forbid")

    note: str | None = Field(default=None, max_length=500)
    opportunity_version: int | None = Field(default=None, ge=1)
    edits: OpportunityUpdateIn | None = None
    create_payload: OpportunityCreateIn | None = None

    @field_validator("note")
    @classmethod
    def _clean_note(cls, value: str | None) -> str | None:
        return clean_plain_text(value, max_length=500)


class SubmissionRejectIn(BaseModel):
    """Payload for POST /v1/admin/ingestion/submissions/{submission_id}/reject."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=3, max_length=500)
    opportunity_version: int | None = Field(default=None, ge=1)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, value: str) -> str:
        cleaned = clean_plain_text(value, max_length=500)
        if not cleaned or len(cleaned) < 3:
            raise ValueError("reason must be at least 3 characters")
        return cleaned


class SubmissionMarkDuplicateIn(BaseModel):
    """Payload for POST /v1/admin/ingestion/submissions/{submission_id}/mark-duplicate."""

    model_config = ConfigDict(extra="forbid")

    duplicate_of_opportunity_id: UUID
    note: str | None = Field(default=None, max_length=500)

    @field_validator("note")
    @classmethod
    def _clean_note(cls, value: str | None) -> str | None:
        return clean_plain_text(value, max_length=500)
