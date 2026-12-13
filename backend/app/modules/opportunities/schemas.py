"""Pydantic schemas for public and administrative opportunity domain contracts."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.time import date_only_to_ist_eod_utc

WORK_MODE_VALUES: tuple[str, ...] = ("remote", "onsite", "hybrid")
GEOGRAPHIC_SCOPE_VALUES: tuple[str, ...] = ("india", "global", "international")
VERIFICATION_STATUS_VALUES: tuple[str, ...] = (
    "pending_verification",
    "verified",
    "rejected",
    "expired",
    "reported",
)
OPPORTUNITY_SORT_VALUES: tuple[str, ...] = ("newest", "deadline", "relevance")

WorkModeLiteral = Literal["remote", "onsite", "hybrid"]
GeographicScopeLiteral = Literal["india", "global", "international"]
VerificationStatusLiteral = Literal[
    "pending_verification",
    "verified",
    "rejected",
    "expired",
    "reported",
]
OpportunitySortLiteral = Literal["newest", "deadline", "relevance"]


def _normalize_optional_text(
    value: str | None,
    *,
    field_name: str,
    max_length: int,
    preserve_newlines: bool = False,
) -> str | None:
    if value is None:
        return None
    cleaned = value.strip() if preserve_newlines else " ".join(value.split())
    if not cleaned:
        raise ValueError(f"{field_name} must not be empty")
    if len(cleaned) > max_length:
        raise ValueError(f"{field_name} must be at most {max_length} characters")
    return cleaned


def _normalize_required_text(value: str, *, field_name: str, max_length: int) -> str:
    cleaned = " ".join(value.split())
    if not cleaned:
        raise ValueError(f"{field_name} must not be empty")
    if len(cleaned) > max_length:
        raise ValueError(f"{field_name} must be at most {max_length} characters")
    return cleaned


def _validate_http_url(value: str, *, field_name: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} must not be empty")
    if len(cleaned) > 2048:
        raise ValueError(f"{field_name} must be at most 2048 characters")
    parsed = urlsplit(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"{field_name} must be a valid http:// or https:// URL")
    return cleaned


def _ensure_utc_datetime(value: datetime | None, *, field_name: str) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        raise ValueError(f"{field_name} must include timezone offset (UTC or ISO-8601 offset)")
    return value.astimezone(timezone.utc)


class OpportunityCategoryOut(BaseModel):
    """Category summary embedded inside opportunity payloads."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    slug: str
    name: str


class OpportunitySkillInput(BaseModel):
    """Skill assignment input for creating or updating an opportunity."""

    model_config = ConfigDict(extra="forbid")

    skill_id: UUID
    is_required: bool = True


class OpportunitySkillOut(BaseModel):
    """Skill metadata returned on opportunity payloads."""

    id: UUID
    name: str
    slug: str
    is_required: bool


class OpportunityVerificationOut(BaseModel):
    """Append-only verification/edit history entry returned in admin views."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    actor_user_id: UUID | None
    action: str
    from_status: str | None
    to_status: str | None
    changes: dict[str, Any] | None
    reason: str | None
    created_at: datetime


class OpportunityMatchSummaryOut(BaseModel):
    """Summary of persisted student eligibility match shown on opportunity cards."""

    status: Literal["eligible", "possibly_eligible", "not_eligible", "unknown"]
    eligibility_status: Literal["eligible", "possibly_eligible", "not_eligible", "unknown"]
    score: int
    match_score: int
    summary_reason: str | None = None
    missing_info: list[dict[str, Any]] = Field(default_factory=list)
    is_stale: bool = False


class OpportunityCardOut(BaseModel):
    """Public feed card representation matching PRD §14.3."""

    id: UUID
    title: str
    organization: str
    category: OpportunityCategoryOut
    summary: str | None
    deadline_at: datetime | None
    deadline_has_time: bool
    days_remaining: int | None
    is_expired: bool
    is_rolling: bool
    location: str | None
    country: str | None = None
    geographic_scope: GeographicScopeLiteral | None = None
    work_mode: WorkModeLiteral | None
    eligibility_summary: str | None
    verification_status: VerificationStatusLiteral
    reported_warning: str | None = None
    last_verified_at: datetime | None
    published_at: datetime | None
    skills: list[OpportunitySkillOut]
    match: OpportunityMatchSummaryOut | None = None
    is_matched: bool = False
    is_saved: bool = False
    my_application_id: UUID | None = None
    my_application_status: str | None = None


class OpportunityPageOut(BaseModel):
    """Keyset-paginated response envelope for GET /v1/opportunities."""

    items: list[OpportunityCardOut]
    next_cursor: str | None


class OpportunityDetailOut(OpportunityCardOut):
    """Detailed opportunity response matching PRD §14.2/§14.3."""

    description: str | None
    eligibility: dict[str, Any]
    opens_at: datetime | None
    compensation_text: str | None
    attributes: dict[str, Any]
    application_url: str
    source_url: str
    source_name: str | None = None
    last_checked_at: datetime | None = None
    link_status: Literal["ok", "broken", "unchecked"]
    version: int
    created_at: datetime
    updated_at: datetime


class AdminOpportunityOut(BaseModel):
    """Administrative representation of an opportunity across all lifecycle states."""

    id: UUID
    title: str
    organization: str
    organization_normalized: str
    category: OpportunityCategoryOut
    summary: str | None
    description: str | None
    eligibility_text: str | None
    eligibility: dict[str, Any]
    opens_at: datetime | None
    deadline_at: datetime | None
    deadline_has_time: bool
    is_rolling: bool
    location: str | None
    country: str | None = None
    geographic_scope: GeographicScopeLiteral | None = None
    work_mode: WorkModeLiteral | None
    compensation_text: str | None
    attributes: dict[str, Any]
    application_url: str
    source_url: str
    canonical_url: str | None
    verification_status: VerificationStatusLiteral
    confidence_score: Decimal | None
    link_status: Literal["ok", "broken", "unchecked"]
    published_at: datetime | None
    last_checked_at: datetime | None
    archived_at: datetime | None
    duplicate_of_id: UUID | None
    version: int
    created_by: UUID | None
    updated_by: UUID | None
    created_at: datetime
    updated_at: datetime
    skills: list[OpportunitySkillOut]


class AdminOpportunityDetailOut(AdminOpportunityOut):
    """Detailed admin opportunity view including verification history."""

    verifications: list[OpportunityVerificationOut]


class AdminOpportunityListOut(BaseModel):
    """Response payload for GET /v1/admin/opportunities."""

    items: list[AdminOpportunityOut]
    total: int
    limit: int
    offset: int


class OpportunityCreateIn(BaseModel):
    """Payload for POST /v1/admin/opportunities (creates in pending_verification)."""

    model_config = ConfigDict(extra="forbid")

    category_id: UUID
    title: str
    organization: str
    description: str | None = None
    summary: str | None = None
    eligibility_text: str | None = None
    eligibility: dict[str, Any] = Field(default_factory=dict)
    opens_at: datetime | None = None
    deadline_at: datetime | None = None
    deadline_date: date | None = None
    deadline_has_time: bool = False
    is_rolling: bool = False
    location: str | None = None
    work_mode: WorkModeLiteral | None = None
    compensation_text: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)
    application_url: str
    source_url: str | None = None
    skills: list[OpportunitySkillInput] = Field(default_factory=list, max_length=30)

    @field_validator("title")
    @classmethod
    def _validate_title(cls, value: str) -> str:
        return _normalize_required_text(value, field_name="title", max_length=240)

    @field_validator("organization")
    @classmethod
    def _validate_org(cls, value: str) -> str:
        return _normalize_required_text(value, field_name="organization", max_length=160)

    @field_validator("description")
    @classmethod
    def _validate_description(cls, value: str | None) -> str | None:
        return _normalize_optional_text(
            value, field_name="description", max_length=20000, preserve_newlines=True
        )

    @field_validator("summary")
    @classmethod
    def _validate_summary(cls, value: str | None) -> str | None:
        return _normalize_optional_text(value, field_name="summary", max_length=280)

    @field_validator("eligibility_text")
    @classmethod
    def _validate_eligibility_text(cls, value: str | None) -> str | None:
        return _normalize_optional_text(value, field_name="eligibility_text", max_length=2000)

    @field_validator("location")
    @classmethod
    def _validate_location(cls, value: str | None) -> str | None:
        return _normalize_optional_text(value, field_name="location", max_length=160)

    @field_validator("compensation_text")
    @classmethod
    def _validate_compensation_text(cls, value: str | None) -> str | None:
        return _normalize_optional_text(value, field_name="compensation_text", max_length=200)

    @field_validator("application_url")
    @classmethod
    def _validate_application_url(cls, value: str) -> str:
        return _validate_http_url(value, field_name="application_url")

    @field_validator("source_url")
    @classmethod
    def _validate_source_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _validate_http_url(value, field_name="source_url")

    @field_validator("opens_at", "deadline_at")
    @classmethod
    def _validate_datetimes(cls, value: datetime | None, info: Any) -> datetime | None:
        return _ensure_utc_datetime(value, field_name=str(info.field_name))

    @model_validator(mode="after")
    def _validate_dates(self) -> OpportunityCreateIn:
        if self.deadline_date is not None and self.deadline_at is not None:
            raise ValueError("Provide either deadline_at or deadline_date, not both")
        if self.deadline_date is not None:
            self.deadline_at = date_only_to_ist_eod_utc(self.deadline_date)
            self.deadline_has_time = False
        if self.deadline_at is not None and self.opens_at is not None:
            if self.deadline_at < self.opens_at:
                raise ValueError("deadline_at must be greater than or equal to opens_at")
        return self


class OpportunityUpdateIn(BaseModel):
    """Optimistic-locked partial update payload for PATCH /v1/admin/opportunities/{id}."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    category_id: UUID | None = None
    title: str | None = None
    organization: str | None = None
    description: str | None = None
    summary: str | None = None
    eligibility_text: str | None = None
    eligibility: dict[str, Any] | None = None
    opens_at: datetime | None = None
    deadline_at: datetime | None = None
    deadline_date: date | None = None
    deadline_has_time: bool | None = None
    is_rolling: bool | None = None
    location: str | None = None
    country: str | None = None
    geographic_scope: GeographicScopeLiteral | None = None
    work_mode: WorkModeLiteral | None = None
    compensation_text: str | None = None
    attributes: dict[str, Any] | None = None
    application_url: str | None = None
    source_url: str | None = None
    skills: list[OpportunitySkillInput] | None = Field(default=None, max_length=30)

    @field_validator("title")
    @classmethod
    def _validate_title(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("title cannot be null")
        return _normalize_required_text(value, field_name="title", max_length=240)

    @field_validator("organization")
    @classmethod
    def _validate_org(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("organization cannot be null")
        return _normalize_required_text(value, field_name="organization", max_length=160)

    @field_validator("category_id")
    @classmethod
    def _validate_category_not_null(cls, value: UUID | None) -> UUID:
        if value is None:
            raise ValueError("category_id cannot be null")
        return value

    @field_validator("eligibility", "attributes")
    @classmethod
    def _validate_dict_not_null(cls, value: dict[str, Any] | None, info: Any) -> dict[str, Any]:
        if value is None:
            raise ValueError(f"{info.field_name} cannot be null")
        return value

    @field_validator("is_rolling", "deadline_has_time")
    @classmethod
    def _validate_bool_not_null(cls, value: bool | None, info: Any) -> bool:
        if value is None:
            raise ValueError(f"{info.field_name} cannot be null")
        return value

    @field_validator("description")
    @classmethod
    def _validate_description(cls, value: str | None) -> str | None:
        return _normalize_optional_text(
            value, field_name="description", max_length=20000, preserve_newlines=True
        )

    @field_validator("summary")
    @classmethod
    def _validate_summary(cls, value: str | None) -> str | None:
        return _normalize_optional_text(value, field_name="summary", max_length=280)

    @field_validator("eligibility_text")
    @classmethod
    def _validate_eligibility_text(cls, value: str | None) -> str | None:
        return _normalize_optional_text(value, field_name="eligibility_text", max_length=2000)

    @field_validator("location")
    @classmethod
    def _validate_location(cls, value: str | None) -> str | None:
        return _normalize_optional_text(value, field_name="location", max_length=160)

    @field_validator("country")
    @classmethod
    def _validate_country(cls, value: str | None) -> str | None:
        return _normalize_optional_text(value, field_name="country", max_length=80)

    @field_validator("compensation_text")
    @classmethod
    def _validate_compensation_text(cls, value: str | None) -> str | None:
        return _normalize_optional_text(value, field_name="compensation_text", max_length=200)

    @field_validator("application_url", "source_url")
    @classmethod
    def _validate_url_not_null(cls, value: str | None, info: Any) -> str:
        if value is None:
            raise ValueError(f"{info.field_name} cannot be null")
        return _validate_http_url(value, field_name=str(info.field_name))

    @field_validator("opens_at", "deadline_at")
    @classmethod
    def _validate_datetimes(cls, value: datetime | None, info: Any) -> datetime | None:
        return _ensure_utc_datetime(value, field_name=str(info.field_name))

    @model_validator(mode="after")
    def _validate_dates(self) -> OpportunityUpdateIn:
        if "deadline_date" in self.model_fields_set and "deadline_at" in self.model_fields_set:
            raise ValueError("Provide either deadline_at or deadline_date, not both")
        if self.deadline_date is not None:
            self.deadline_at = date_only_to_ist_eod_utc(self.deadline_date)
            self.deadline_has_time = False
            self.model_fields_set.add("deadline_at")
            self.model_fields_set.add("deadline_has_time")
        elif "deadline_date" in self.model_fields_set:
            self.deadline_at = None
            self.deadline_has_time = False
            self.model_fields_set.add("deadline_at")
            self.model_fields_set.add("deadline_has_time")
        return self


class OpportunityApproveIn(BaseModel):
    """Payload for POST /v1/admin/opportunities/{id}/approve."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    note: str | None = None

    @field_validator("note")
    @classmethod
    def _validate_note(cls, value: str | None) -> str | None:
        return _normalize_optional_text(value, field_name="note", max_length=500)


class OpportunityRejectIn(BaseModel):
    """Payload for POST /v1/admin/opportunities/{id}/reject (reason required)."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    reason: str

    @field_validator("reason")
    @classmethod
    def _validate_reason(cls, value: str) -> str:
        return _normalize_required_text(value, field_name="reason", max_length=500)
