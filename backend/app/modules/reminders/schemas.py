"""Pydantic schemas for deadlines, calendar grid, reminders, and reminder preferences."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.time import UTC_ZONE, validate_iana_timezone
from app.modules.opportunities.schemas import (
    OpportunityCategoryOut,
    VerificationStatusLiteral,
    WorkModeLiteral,
)

ReminderKindLiteral = Literal["default", "custom"]
ReminderStatusLiteral = Literal["scheduled", "fired", "cancelled", "skipped"]
ReminderSourceTypeLiteral = Literal["auto", "saved", "application", "custom"]

SUPPORTED_OFFSET_PRESETS: tuple[int, ...] = (10080, 4320, 1440, 0)


def _reject_bool(value: Any, field_name: str) -> Any:
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be an integer, not boolean")
    return value


class ReminderDeliveryStatusOut(BaseModel):
    """Summary of per-channel delivery records attached to a reminder."""

    channel: Literal["in_app", "email"]
    status: str
    attempts: int
    sent_at: datetime | None
    last_error: str | None


class ReminderOpportunitySnippetOut(BaseModel):
    """Minimal opportunity context rendered in reminder lists."""

    id: UUID
    title: str
    organization: str
    category: OpportunityCategoryOut
    deadline_at: datetime | None
    deadline_has_time: bool
    is_rolling: bool
    verification_status: VerificationStatusLiteral
    application_url: str


class ReminderOut(BaseModel):
    """Serialized scheduled or historical reminder owned by the student."""

    id: UUID
    opportunity_id: UUID
    kind: ReminderKindLiteral
    source_type: ReminderSourceTypeLiteral
    offset_minutes: int | None
    deadline_snapshot: datetime
    fire_at: datetime
    status: ReminderStatusLiteral
    schedule_reason: str | None
    cancel_reason: str | None
    cancelled_at: datetime | None
    fired_at: datetime | None
    created_at: datetime
    updated_at: datetime
    opportunity: ReminderOpportunitySnippetOut | None = None
    deliveries: list[ReminderDeliveryStatusOut] = Field(default_factory=list)


class ReminderListOut(BaseModel):
    """Paginated list of user reminders."""

    items: list[ReminderOut]
    total: int
    limit: int
    offset: int


class ReminderCreateIn(BaseModel):
    """Create a custom reminder via offset_minutes or explicit UTC/tz-aware fire_at."""

    model_config = ConfigDict(extra="forbid")

    opportunity_id: UUID
    offset_minutes: int | None = Field(default=None, ge=0, le=43200)
    fire_at: datetime | None = None

    @field_validator("offset_minutes", mode="before")
    @classmethod
    def _reject_bool_offset(cls, value: Any) -> Any:
        if value is not None:
            _reject_bool(value, "offset_minutes")
        return value

    @field_validator("fire_at")
    @classmethod
    def _ensure_tz(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("fire_at must include timezone offset or Z")
        return value.astimezone(UTC_ZONE)

    @model_validator(mode="after")
    def _validate_mode(self) -> ReminderCreateIn:
        if self.offset_minutes is None and self.fire_at is None:
            raise ValueError("Provide either offset_minutes or fire_at")
        if self.offset_minutes is not None and self.fire_at is not None:
            raise ValueError("Provide either offset_minutes or fire_at, not both")
        return self


class ReminderCancelIn(BaseModel):
    """Optional cancellation note when cancelling a pending reminder."""

    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, max_length=200)


class ReminderPreferencesOut(BaseModel):
    """Unified reminder preferences for the authenticated user."""

    reminders_enabled: bool
    email_enabled: bool
    in_app_enabled: bool
    deadline_changed_email_enabled: bool
    deadline_changed_in_app_enabled: bool
    timezone: str
    reminder_defaults: list[int]
    remind_saved_opportunities: bool
    remind_tracked_applications: bool


class ReminderPreferencesPatch(BaseModel):
    """Partial update payload for PATCH /v1/me/reminders/preferences."""

    model_config = ConfigDict(extra="forbid")

    reminders_enabled: bool | None = None
    email_enabled: bool | None = None
    in_app_enabled: bool | None = None
    deadline_changed_email_enabled: bool | None = None
    deadline_changed_in_app_enabled: bool | None = None
    timezone: str | None = None
    reminder_defaults: list[int] | None = None
    remind_saved_opportunities: bool | None = None
    remind_tracked_applications: bool | None = None

    @field_validator("timezone")
    @classmethod
    def _validate_tz(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        validate_iana_timezone(cleaned)
        return cleaned

    @field_validator("reminder_defaults", mode="before")
    @classmethod
    def _reject_bool_list(cls, value: Any) -> Any:
        if isinstance(value, list):
            for entry in value:
                _reject_bool(entry, "reminder_defaults entry")
        return value

    @field_validator("reminder_defaults")
    @classmethod
    def _validate_offsets(cls, value: list[int] | None) -> list[int] | None:
        if value is None:
            return None
        if len(value) > 6:
            raise ValueError("reminder_defaults must contain at most 6 entries")
        deduped: list[int] = []
        seen: set[int] = set()
        for minutes in value:
            if not (0 <= minutes <= 43200):
                raise ValueError("reminder_defaults entries must be between 0 and 43200 minutes")
            if minutes not in seen:
                seen.add(minutes)
                deduped.append(minutes)
        return deduped


class ReminderReconcileSummaryOut(BaseModel):
    """Summary counts from reconciling user reminders."""

    created: int
    updated: int
    cancelled: int
    skipped_past: int


class DeadlineReminderSummaryOut(BaseModel):
    """Aggregated reminder status badge data attached to deadline items."""

    scheduled_count: int
    fired_count: int
    cancelled_count: int
    next_fire_at: datetime | None
    status: Literal["scheduled", "fired", "none"]


class DeadlineItemOut(BaseModel):
    """Single saved or tracked opportunity deadline entry."""

    opportunity_id: UUID
    title: str
    organization: str
    category: OpportunityCategoryOut
    deadline_at: datetime | None
    deadline_has_time: bool
    canonical_date: date | None
    local_date: date | None
    is_rolling: bool
    is_expired: bool
    days_remaining: int | None
    seconds_remaining: int | None
    location: str | None
    work_mode: WorkModeLiteral | None
    verification_status: VerificationStatusLiteral
    is_saved: bool
    application_id: UUID | None
    application_status: str | None
    application_url: str
    reminder_summary: DeadlineReminderSummaryOut


class DeadlineListOut(BaseModel):
    """Paginated response for GET /v1/me/deadlines."""

    items: list[DeadlineItemOut]
    total: int
    limit: int
    offset: int
    timezone: str


class UpcomingDeadlinesSummaryOut(BaseModel):
    """Dashboard rollup + upcoming deadline list."""

    due_today_count: int
    due_in_7_days_count: int
    total_upcoming_count: int
    scheduled_reminders_count: int
    timezone: str
    items: list[DeadlineItemOut]


class CalendarDayBucketOut(BaseModel):
    """Grouped calendar day entries adhering to DEC-004 date semantics."""

    date: date
    items: list[DeadlineItemOut]


class CalendarResponseOut(BaseModel):
    """Calendar month/range response for GET /v1/me/calendar."""

    month: str
    from_date: date
    to_date: date
    timezone: str
    days: list[CalendarDayBucketOut]
    items: list[DeadlineItemOut]
