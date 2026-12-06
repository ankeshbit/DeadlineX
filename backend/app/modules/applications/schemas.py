"""Pydantic v2 schemas for student application tracker and status history."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_validator

from app.modules.opportunities.schemas import (
    OpportunityCategoryOut,
    OpportunityMatchSummaryOut,
    VerificationStatusLiteral,
    WorkModeLiteral,
)

APPLICATION_STATUS_VALUES: tuple[str, ...] = (
    "interested",
    "saved",
    "preparing",
    "applied",
    "shortlisted",
    "interviewing",
    "selected",
    "rejected",
    "expired",
)

ACTIVE_APPLICATION_STATUS_VALUES: tuple[str, ...] = (
    "interested",
    "saved",
    "preparing",
    "applied",
    "shortlisted",
    "interviewing",
)

ApplicationStatusLiteral = Literal[
    "interested",
    "saved",
    "preparing",
    "applied",
    "shortlisted",
    "interviewing",
    "selected",
    "rejected",
    "expired",
]

ApplicationSortLiteral = Literal["updated_at", "applied_at", "deadline"]


def _validate_optional_http_url(value: str | None, *, field_name: str) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > 2048:
        raise ValueError(f"{field_name} must be at most 2048 characters")
    parsed = urlsplit(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"{field_name} must be a valid http:// or https:// URL")
    return cleaned


def _normalize_notes(value: str | None, *, max_length: int = 5000) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > max_length:
        raise ValueError(f"notes must be at most {max_length} characters")
    return cleaned


def _ensure_utc_datetime(value: datetime | None, *, field_name: str) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        raise ValueError(f"{field_name} must include timezone offset (UTC or ISO-8601 offset)")
    return value.astimezone(timezone.utc)


class ApplicationCreateIn(BaseModel):
    """Input payload for POST /v1/me/applications."""

    model_config = ConfigDict(extra="forbid")

    opportunity_id: UUID
    status: ApplicationStatusLiteral = "interested"
    applied_at: datetime | None = None
    notes: str | None = None
    application_url: str | None = None
    transition_note: str | None = None

    @field_validator("applied_at")
    @classmethod
    def _validate_applied_at(cls, value: datetime | None) -> datetime | None:
        return _ensure_utc_datetime(value, field_name="applied_at")

    @field_validator("notes")
    @classmethod
    def _validate_notes(cls, value: str | None) -> str | None:
        return _normalize_notes(value, max_length=5000)

    @field_validator("transition_note")
    @classmethod
    def _validate_transition_note(cls, value: str | None) -> str | None:
        return _normalize_notes(value, max_length=500)

    @field_validator("application_url")
    @classmethod
    def _validate_url(cls, value: str | None) -> str | None:
        return _validate_optional_http_url(value, field_name="application_url")


class ApplicationUpdateIn(BaseModel):
    """Partial update payload for PATCH /v1/me/applications/{application_id}."""

    model_config = ConfigDict(extra="forbid")

    status: ApplicationStatusLiteral | None = None
    applied_at: datetime | None = None
    notes: str | None = None
    application_url: str | None = None
    transition_note: str | None = None

    @field_validator("status")
    @classmethod
    def _reject_null_status(
        cls, value: ApplicationStatusLiteral | None
    ) -> ApplicationStatusLiteral:
        if value is None:
            raise ValueError("status cannot be null")
        return value

    @field_validator("applied_at")
    @classmethod
    def _validate_applied_at(cls, value: datetime | None) -> datetime | None:
        return _ensure_utc_datetime(value, field_name="applied_at")

    @field_validator("notes")
    @classmethod
    def _validate_notes(cls, value: str | None) -> str | None:
        return _normalize_notes(value, max_length=5000)

    @field_validator("transition_note")
    @classmethod
    def _validate_transition_note(cls, value: str | None) -> str | None:
        return _normalize_notes(value, max_length=500)

    @field_validator("application_url")
    @classmethod
    def _validate_url(cls, value: str | None) -> str | None:
        return _validate_optional_http_url(value, field_name="application_url")


class ApplicationStatusHistoryOut(BaseModel):
    """Single chronological status transition entry."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    application_id: UUID
    actor_user_id: UUID | None
    from_status: ApplicationStatusLiteral | None
    to_status: ApplicationStatusLiteral
    note: str | None
    changed_at: datetime


class ApplicationOpportunitySnippetOut(BaseModel):
    """Compact opportunity context embedded in tracker payloads."""

    id: UUID
    title: str
    organization: str
    category: OpportunityCategoryOut
    deadline_at: datetime | None
    deadline_has_time: bool
    days_remaining: int | None
    is_expired: bool
    is_rolling: bool
    location: str | None
    work_mode: WorkModeLiteral | None
    verification_status: VerificationStatusLiteral
    application_url: str


class ApplicationOut(BaseModel):
    """Tracked application representation returned in list and summary views."""

    id: UUID
    opportunity_id: UUID
    status: ApplicationStatusLiteral
    applied_at: datetime | None
    notes: str | None
    application_url: str | None
    effective_application_url: str
    created_at: datetime
    updated_at: datetime
    opportunity: ApplicationOpportunitySnippetOut
    match: OpportunityMatchSummaryOut | None = None


class ApplicationDetailOut(ApplicationOut):
    """Detailed application record including chronological status history."""

    history: list[ApplicationStatusHistoryOut]


class ApplicationPageOut(BaseModel):
    """Signed cursor-paginated response envelope for GET /v1/me/applications."""

    items: list[ApplicationOut]
    next_cursor: str | None


class ApplicationBriefOut(BaseModel):
    """Lightweight application status embedded inside OpportunityDetailOut."""

    id: UUID
    status: ApplicationStatusLiteral


class TrackerSummaryOut(BaseModel):
    """Compact dashboard summary of saved opportunities and tracked applications."""

    saved_count: int
    active_applications_count: int
    total_applications_count: int
    counts_by_status: dict[str, int]
    upcoming_deadlines: list[ApplicationOut]
    recently_updated: list[ApplicationOut]
