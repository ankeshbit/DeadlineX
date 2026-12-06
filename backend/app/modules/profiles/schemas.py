"""Pydantic schemas and input normalizers for student profiles, skills, onboarding, and settings."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.time import utcnow, validate_iana_timezone
from app.modules.catalog.schemas import SkillOut

DEGREE_VALUES: tuple[str, ...] = ("btech", "be", "bca", "mca", "bsc", "msc", "mba", "other")
WORK_MODE_PREF_VALUES: tuple[str, ...] = ("remote", "onsite", "hybrid", "any")
REQUIRED_ONBOARDING_FIELDS: tuple[str, ...] = (
    "full_name",
    "college",
    "degree",
    "branch",
    "current_year",
    "graduation_year",
)
NOTIFICATION_TYPES: tuple[str, ...] = (
    "deadline_reminder",
    "deadline_changed",
    "application_reminder",
    "new_matching_opportunity",
    "weekly_digest",
    "system",
)
NOTIFICATION_CHANNELS: tuple[str, ...] = ("in_app", "email", "telegram")

DegreeLiteral = Literal["btech", "be", "bca", "mca", "bsc", "msc", "mba", "other"]
WorkModePrefLiteral = Literal["remote", "onsite", "hybrid", "any"]
NotificationTypeLiteral = Literal[
    "deadline_reminder",
    "deadline_changed",
    "application_reminder",
    "new_matching_opportunity",
    "weekly_digest",
    "system",
]
NotificationChannelLiteral = Literal["in_app", "email", "telegram"]


def _reject_bool(value: Any, field_name: str) -> Any:
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be an integer")
    return value


def _normalize_text(
    value: str | None,
    *,
    field_name: str,
    max_length: int,
    lower: bool = False,
) -> str | None:
    if value is None:
        return None
    cleaned = " ".join(value.split())
    if not cleaned:
        raise ValueError(f"{field_name} must not be empty")
    if len(cleaned) > max_length:
        raise ValueError(f"{field_name} must be at most {max_length} characters")
    return cleaned.lower() if lower else cleaned


def _normalize_string_list(
    values: list[str] | None,
    *,
    field_name: str,
    max_items: int = 30,
    max_item_length: int = 80,
) -> list[str]:
    if values is None:
        raise ValueError(f"{field_name} cannot be null")
    if len(values) > max_items:
        raise ValueError(f"{field_name} must contain at most {max_items} items")

    normalized: list[str] = []
    seen_lower: set[str] = set()
    for raw in values:
        cleaned = _normalize_text(raw, field_name=field_name, max_length=max_item_length)
        assert cleaned is not None
        lowered = cleaned.lower()
        if lowered not in seen_lower:
            seen_lower.add(lowered)
            normalized.append(cleaned)
    return normalized


def _validate_tz_value(value: str | None) -> str:
    if value is None:
        raise ValueError("timezone cannot be null")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("timezone must not be empty")
    return validate_iana_timezone(cleaned).key


class OnboardingStatusOut(BaseModel):
    """Deterministic server-side calculation of student onboarding progress."""

    is_complete: bool
    completed_required_fields: list[str]
    missing_required_fields: list[str]
    completion_percentage: int
    onboarding_step: int
    onboarding_completed_at: datetime | None


class ProfileOut(BaseModel):
    """Complete authenticated student profile and onboarding status."""

    model_config = ConfigDict(from_attributes=True)

    user_id: UUID
    full_name: str | None
    college: str | None
    degree: DegreeLiteral | None
    branch: str | None
    current_year: int | None
    graduation_year: int | None
    interests: list[str]
    preferred_category_ids: list[UUID]
    preferred_locations: list[str]
    work_mode_pref: WorkModePrefLiteral | None
    timezone: str
    profile_version: int
    onboarding_step: int
    onboarding_completed: bool
    onboarding_completed_at: datetime | None
    onboarding_status: OnboardingStatusOut
    skills: list[SkillOut]
    updated_at: datetime


class ProfilePatch(BaseModel):
    """Partial update payload for PATCH /v1/me/profile."""

    model_config = ConfigDict(extra="forbid")

    full_name: str | None = None
    college: str | None = None
    degree: str | None = None
    branch: str | None = None
    current_year: int | None = None
    graduation_year: int | None = None
    interests: list[str] | None = None
    preferred_category_ids: list[UUID] | None = None
    preferred_locations: list[str] | None = None
    work_mode_pref: str | None = None
    timezone: str | None = None
    onboarding_step: int | None = None

    @field_validator("full_name")
    @classmethod
    def _validate_full_name(cls, value: str | None) -> str | None:
        return _normalize_text(value, field_name="full_name", max_length=120)

    @field_validator("college")
    @classmethod
    def _validate_college(cls, value: str | None) -> str | None:
        return _normalize_text(value, field_name="college", max_length=200)

    @field_validator("degree")
    @classmethod
    def _validate_degree(cls, value: str | None) -> str | None:
        cleaned = _normalize_text(value, field_name="degree", max_length=32, lower=True)
        if cleaned is not None and cleaned not in DEGREE_VALUES:
            allowed = ", ".join(DEGREE_VALUES)
            raise ValueError(f"degree must be one of: {allowed}")
        return cleaned

    @field_validator("branch")
    @classmethod
    def _validate_branch(cls, value: str | None) -> str | None:
        return _normalize_text(value, field_name="branch", max_length=80, lower=True)

    @field_validator("current_year", mode="before")
    @classmethod
    def _reject_bool_current_year(cls, value: Any) -> Any:
        return _reject_bool(value, "current_year")

    @field_validator("current_year")
    @classmethod
    def _validate_current_year(cls, value: int | None) -> int | None:
        if value is not None and not (1 <= value <= 6):
            raise ValueError("current_year must be between 1 and 6")
        return value

    @field_validator("graduation_year", mode="before")
    @classmethod
    def _reject_bool_graduation_year(cls, value: Any) -> Any:
        return _reject_bool(value, "graduation_year")

    @field_validator("graduation_year")
    @classmethod
    def _validate_graduation_year(cls, value: int | None) -> int | None:
        if value is not None:
            min_year = max(2020, utcnow().year - 1)
            if not (min_year <= value <= 2040):
                raise ValueError(f"graduation_year must be between {min_year} and 2040")
        return value

    @field_validator("interests")
    @classmethod
    def _validate_interests(cls, value: list[str] | None) -> list[str]:
        return _normalize_string_list(
            value, field_name="interests", max_items=30, max_item_length=60
        )

    @field_validator("preferred_category_ids")
    @classmethod
    def _validate_preferred_category_ids(cls, value: list[UUID] | None) -> list[UUID]:
        if value is None:
            raise ValueError("preferred_category_ids cannot be null")
        if len(value) > 30:
            raise ValueError("preferred_category_ids must contain at most 30 items")
        return list(dict.fromkeys(value))

    @field_validator("preferred_locations")
    @classmethod
    def _validate_preferred_locations(cls, value: list[str] | None) -> list[str]:
        return _normalize_string_list(
            value, field_name="preferred_locations", max_items=30, max_item_length=100
        )

    @field_validator("work_mode_pref")
    @classmethod
    def _validate_work_mode_pref(cls, value: str | None) -> str | None:
        cleaned = _normalize_text(value, field_name="work_mode_pref", max_length=20, lower=True)
        if cleaned is None:
            return None
        if cleaned == "flexible":
            return "any"
        if cleaned not in WORK_MODE_PREF_VALUES:
            allowed = ", ".join(WORK_MODE_PREF_VALUES)
            raise ValueError(f"work_mode_pref must be one of: {allowed}")
        return cleaned

    @field_validator("timezone")
    @classmethod
    def _validate_timezone(cls, value: str | None) -> str:
        return _validate_tz_value(value)

    @field_validator("onboarding_step", mode="before")
    @classmethod
    def _reject_bool_onboarding_step(cls, value: Any) -> Any:
        return _reject_bool(value, "onboarding_step")

    @field_validator("onboarding_step")
    @classmethod
    def _validate_onboarding_step(cls, value: int | None) -> int:
        if value is None:
            raise ValueError("onboarding_step cannot be null")
        if not (0 <= value <= 4):
            raise ValueError("onboarding_step must be between 0 and 4")
        return value


class UserSkillsPut(BaseModel):
    """Replace the authenticated student's skill set (max 30)."""

    model_config = ConfigDict(extra="forbid")

    skill_ids: list[UUID] | None = Field(default=None, max_length=100)
    skill_names: list[str] | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def _validate_non_missing(self) -> UserSkillsPut:
        if self.skill_ids is None and self.skill_names is None:
            raise ValueError("At least one of skill_ids or skill_names must be provided")
        return self


class UserSkillsOut(BaseModel):
    """Response payload for student skill assignment updates."""

    skills: list[SkillOut]
    profile_version: int


class NotificationPreferenceItem(BaseModel):
    """Single notification preference entry for a type and delivery channel."""

    model_config = ConfigDict(extra="forbid")

    type: NotificationTypeLiteral
    channel: NotificationChannelLiteral
    enabled: bool


class SettingsOut(BaseModel):
    """Response payload for GET/PATCH /v1/me/settings."""

    timezone: str
    reminder_defaults: list[int]
    reminders_enabled: bool = True
    remind_saved_opportunities: bool = True
    remind_tracked_applications: bool = True
    email_digest_day: int | None
    notification_preferences: list[NotificationPreferenceItem]


class SettingsPatch(BaseModel):
    """Partial update payload for PATCH /v1/me/settings."""

    model_config = ConfigDict(extra="forbid")

    timezone: str | None = None
    reminder_defaults: list[int] | None = None
    reminders_enabled: bool | None = None
    remind_saved_opportunities: bool | None = None
    remind_tracked_applications: bool | None = None
    email_digest_day: int | None = None
    notification_preferences: list[NotificationPreferenceItem] | None = None

    @field_validator("timezone")
    @classmethod
    def _validate_timezone(cls, value: str | None) -> str:
        return _validate_tz_value(value)

    @field_validator("reminder_defaults", mode="before")
    @classmethod
    def _reject_bool_reminder_defaults(cls, value: Any) -> Any:
        if isinstance(value, list):
            for entry in value:
                _reject_bool(entry, "reminder_defaults entry")
        return value

    @field_validator("reminder_defaults")
    @classmethod
    def _validate_reminder_defaults(cls, value: list[int] | None) -> list[int]:
        if value is None:
            raise ValueError("reminder_defaults cannot be null")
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

    @field_validator("email_digest_day", mode="before")
    @classmethod
    def _reject_bool_digest_day(cls, value: Any) -> Any:
        return _reject_bool(value, "email_digest_day")

    @field_validator("email_digest_day")
    @classmethod
    def _validate_email_digest_day(cls, value: int | None) -> int | None:
        if value is not None and not (0 <= value <= 6):
            raise ValueError("email_digest_day must be between 0 and 6")
        return value

    @field_validator("notification_preferences")
    @classmethod
    def _validate_notification_preferences(
        cls, value: list[NotificationPreferenceItem] | None
    ) -> list[NotificationPreferenceItem]:
        if value is None:
            raise ValueError("notification_preferences cannot be null")
        return value
