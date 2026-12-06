"""Business logic for student profile management, onboarding tracking, skills, and settings."""

from __future__ import annotations

from typing import cast
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.core.time import utcnow
from app.modules.catalog.schemas import SkillOut
from app.modules.catalog.service import resolve_skills, validate_active_category_ids
from app.modules.matching import service as matching_service
from app.modules.notifications.models import DEFAULT_NOTIFICATION_MATRIX
from app.modules.profiles import repository
from app.modules.profiles.models import UserProfile
from app.modules.profiles.schemas import (
    REQUIRED_ONBOARDING_FIELDS,
    DegreeLiteral,
    NotificationChannelLiteral,
    NotificationPreferenceItem,
    NotificationTypeLiteral,
    OnboardingStatusOut,
    ProfileOut,
    ProfilePatch,
    SettingsOut,
    SettingsPatch,
    UserSkillsOut,
    UserSkillsPut,
    WorkModePrefLiteral,
)
from app.modules.reminders import service as reminders_service

# Default P0 notification matrix per PRD_AUDIT.md §2 Issue 4 when user rows are absent.
_DEFAULT_NOTIFICATION_MATRIX = DEFAULT_NOTIFICATION_MATRIX


def _is_field_populated(value: object) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    return True


def compute_onboarding_status(profile: UserProfile) -> OnboardingStatusOut:
    """Deterministically compute onboarding completion from persisted required fields."""
    completed: list[str] = []
    missing: list[str] = []
    for field_name in REQUIRED_ONBOARDING_FIELDS:
        if _is_field_populated(getattr(profile, field_name)):
            completed.append(field_name)
        else:
            missing.append(field_name)

    total = len(REQUIRED_ONBOARDING_FIELDS)
    percentage = round((len(completed) * 100) / total)
    return OnboardingStatusOut(
        is_complete=len(missing) == 0,
        completed_required_fields=completed,
        missing_required_fields=missing,
        completion_percentage=percentage,
        onboarding_step=profile.onboarding_step,
        onboarding_completed_at=profile.onboarding_completed_at,
    )


def _ensure_profile(db: Session, *, user_id: UUID) -> tuple[UserProfile, bool]:
    """Return existing UserProfile or initialize one if missing; bool indicates creation."""
    profile = repository.get_profile_by_user_id(db, user_id=user_id)
    if profile is not None:
        return profile, False
    profile = repository.upsert_initial_profile(db, user_id=user_id, full_name=None)
    return profile, True


def _build_profile_out(db: Session, *, profile: UserProfile) -> ProfileOut:
    skills = repository.get_user_skills(db, user_id=profile.user_id)
    onboarding_status = compute_onboarding_status(profile)
    return ProfileOut(
        user_id=profile.user_id,
        full_name=profile.full_name,
        college=profile.college,
        degree=cast(DegreeLiteral | None, profile.degree),
        branch=profile.branch,
        current_year=profile.current_year,
        graduation_year=profile.graduation_year,
        interests=list(profile.interests),
        preferred_category_ids=list(profile.preferred_category_ids),
        preferred_locations=list(profile.preferred_locations),
        work_mode_pref=cast(WorkModePrefLiteral | None, profile.work_mode_pref),
        timezone=profile.timezone,
        profile_version=profile.profile_version,
        onboarding_step=profile.onboarding_step,
        onboarding_completed=profile.onboarding_completed_at is not None,
        onboarding_completed_at=profile.onboarding_completed_at,
        onboarding_status=onboarding_status,
        skills=[SkillOut.model_validate(skill) for skill in skills],
        updated_at=profile.updated_at,
    )


def get_profile(db: Session, *, user_id: UUID) -> ProfileOut:
    """Return the authenticated student's profile and onboarding state."""
    profile, created = _ensure_profile(db, user_id=user_id)
    if created:
        db.commit()
    return _build_profile_out(db, profile=profile)


def get_onboarding_status(db: Session, *, user_id: UUID) -> OnboardingStatusOut:
    """Return deterministic onboarding completion details for the authenticated student."""
    profile, created = _ensure_profile(db, user_id=user_id)
    if created:
        db.commit()
    return compute_onboarding_status(profile)


def patch_profile(db: Session, *, user_id: UUID, payload: ProfilePatch) -> ProfileOut:
    """Partially update the authenticated user's profile and recompute onboarding state."""
    profile, _ = _ensure_profile(db, user_id=user_id)
    fields_set = payload.model_fields_set

    if "preferred_category_ids" in fields_set:
        validated_cat_ids = validate_active_category_ids(
            db, category_ids=payload.preferred_category_ids or []
        )
        profile.preferred_category_ids = validated_cat_ids

    direct_fields = (
        "full_name",
        "college",
        "degree",
        "branch",
        "current_year",
        "graduation_year",
        "interests",
        "preferred_locations",
        "work_mode_pref",
        "timezone",
        "onboarding_step",
    )
    for field_name in direct_fields:
        if field_name in fields_set:
            setattr(profile, field_name, getattr(payload, field_name))

    status_summary = compute_onboarding_status(profile)
    if status_summary.is_complete:
        if profile.onboarding_completed_at is None:
            profile.onboarding_completed_at = utcnow()
    else:
        profile.onboarding_completed_at = None

    if fields_set:
        profile.profile_version = profile.profile_version + 1
        profile.updated_at = utcnow()

    db.flush()
    if fields_set:
        matching_service.refresh_user_matches_in_tx(db, user_id=user_id)
        if "timezone" in fields_set:
            reminders_service.reconcile_reminders_for_user(
                db, user_id=user_id, reason="Profile timezone updated"
            )
    db.commit()
    db.refresh(profile)
    return _build_profile_out(db, profile=profile)


def replace_skills(db: Session, *, user_id: UUID, payload: UserSkillsPut) -> UserSkillsOut:
    """Replace the authenticated student's assigned skills cleanly and bump profile_version."""
    _ensure_profile(db, user_id=user_id)
    resolved = resolve_skills(
        db,
        skill_ids=payload.skill_ids or [],
        skill_names=payload.skill_names or [],
        max_skills=30,
    )
    updated_skills = repository.replace_user_skills(
        db,
        user_id=user_id,
        skill_ids=[skill.id for skill in resolved],
    )
    new_version = repository.increment_profile_version(db, user_id=user_id)
    db.flush()
    matching_service.refresh_user_matches_in_tx(db, user_id=user_id)
    db.commit()
    return UserSkillsOut(
        skills=[SkillOut.model_validate(skill) for skill in updated_skills],
        profile_version=new_version,
    )


def remove_skill(db: Session, *, user_id: UUID, skill_id: UUID) -> UserSkillsOut:
    """Remove a single owned skill assignment or raise 404 if absent."""
    _ensure_profile(db, user_id=user_id)
    deleted = repository.delete_user_skill(db, user_id=user_id, skill_id=skill_id)
    if not deleted:
        db.rollback()
        raise NotFoundError("Skill assignment not found")

    new_version = repository.increment_profile_version(db, user_id=user_id)
    remaining = repository.get_user_skills(db, user_id=user_id)
    db.flush()
    matching_service.refresh_user_matches_in_tx(db, user_id=user_id)
    db.commit()
    return UserSkillsOut(
        skills=[SkillOut.model_validate(skill) for skill in remaining],
        profile_version=new_version,
    )


def _merged_notification_preferences(
    db: Session, *, user_id: UUID
) -> list[NotificationPreferenceItem]:
    persisted = repository.get_notification_preferences(db, user_id=user_id)
    merged: dict[tuple[str, str], bool] = {
        (pref_type, channel): enabled
        for pref_type, channel, enabled in _DEFAULT_NOTIFICATION_MATRIX
    }
    for row in persisted:
        merged[(row.type, row.channel)] = row.enabled

    return [
        NotificationPreferenceItem(
            type=cast(NotificationTypeLiteral, pref_type),
            channel=cast(NotificationChannelLiteral, channel),
            enabled=enabled,
        )
        for (pref_type, channel), enabled in merged.items()
    ]


def get_settings(db: Session, *, user_id: UUID) -> SettingsOut:
    """Return timezone, reminder defaults, and notification preferences for user_id."""
    profile, created = _ensure_profile(db, user_id=user_id)
    if created:
        db.commit()
    return SettingsOut(
        timezone=profile.timezone,
        reminder_defaults=list(profile.reminder_defaults),
        reminders_enabled=profile.reminders_enabled,
        remind_saved_opportunities=profile.remind_saved_opportunities,
        remind_tracked_applications=profile.remind_tracked_applications,
        email_digest_day=profile.email_digest_day,
        notification_preferences=_merged_notification_preferences(db, user_id=user_id),
    )


def patch_settings(db: Session, *, user_id: UUID, payload: SettingsPatch) -> SettingsOut:
    """Partially update timezone, reminder defaults, digest day, or notification preferences."""
    profile, _ = _ensure_profile(db, user_id=user_id)
    fields_set = payload.model_fields_set

    if "timezone" in fields_set and payload.timezone is not None:
        profile.timezone = payload.timezone
    if "reminder_defaults" in fields_set and payload.reminder_defaults is not None:
        profile.reminder_defaults = list(payload.reminder_defaults)
    if "reminders_enabled" in fields_set and payload.reminders_enabled is not None:
        profile.reminders_enabled = payload.reminders_enabled
    if (
        "remind_saved_opportunities" in fields_set
        and payload.remind_saved_opportunities is not None
    ):
        profile.remind_saved_opportunities = payload.remind_saved_opportunities
    if (
        "remind_tracked_applications" in fields_set
        and payload.remind_tracked_applications is not None
    ):
        profile.remind_tracked_applications = payload.remind_tracked_applications
    if "email_digest_day" in fields_set:
        profile.email_digest_day = payload.email_digest_day

    if "notification_preferences" in fields_set and payload.notification_preferences is not None:
        deduped: dict[tuple[str, str], bool] = {}
        for item in payload.notification_preferences:
            deduped[(item.type, item.channel)] = item.enabled
        repository.upsert_notification_preferences(
            db,
            user_id=user_id,
            preferences=[
                (pref_type, channel, enabled) for (pref_type, channel), enabled in deduped.items()
            ],
        )

    if fields_set & {
        "timezone",
        "reminder_defaults",
        "reminders_enabled",
        "remind_saved_opportunities",
        "remind_tracked_applications",
        "email_digest_day",
    }:
        profile.updated_at = utcnow()

    db.flush()
    if fields_set & {
        "timezone",
        "reminder_defaults",
        "reminders_enabled",
        "remind_saved_opportunities",
        "remind_tracked_applications",
    }:
        reminders_service.reconcile_reminders_for_user(
            db, user_id=user_id, reason="User settings updated"
        )
    db.commit()
    db.refresh(profile)
    return SettingsOut(
        timezone=profile.timezone,
        reminder_defaults=list(profile.reminder_defaults),
        reminders_enabled=profile.reminders_enabled,
        remind_saved_opportunities=profile.remind_saved_opportunities,
        remind_tracked_applications=profile.remind_tracked_applications,
        email_digest_day=profile.email_digest_day,
        notification_preferences=_merged_notification_preferences(db, user_id=user_id),
    )
