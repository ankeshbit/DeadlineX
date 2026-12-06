"""Versioned, read-only user data export builder and privacy-preserving serializer."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal, cast
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.errors import NotFoundError
from app.core.time import utcnow
from app.modules.admin.repository import create_audit_log
from app.modules.applications.models import Application, ApplicationStatusHistory
from app.modules.catalog.models import Category
from app.modules.notifications.models import (
    DEFAULT_NOTIFICATION_MATRIX,
    Notification,
    NotificationPreference,
)
from app.modules.opportunities.models import Opportunity, OpportunityReport
from app.modules.profiles.models import UserProfile, UserSkill
from app.modules.reminders.models import Reminder
from app.modules.saved.models import SavedOpportunity
from app.modules.users.models import User

USER_DATA_EXPORT_SCHEMA_VERSION: Literal["1.0.0"] = "1.0.0"


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _as_utc_opt(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return _as_utc(value)


class ExportCategoryOut(BaseModel):
    """Minimal public category metadata attached to exported items."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    slug: str
    name: str


class ExportOpportunityRefOut(BaseModel):
    """Safe, non-internal identifying opportunity fields for user-owned records."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    title: str
    organization: str
    category: ExportCategoryOut | None = None
    application_url: str
    source_url: str
    deadline_at: datetime | None = None
    deadline_has_time: bool
    is_rolling: bool
    location: str | None = None
    work_mode: str | None = None
    verification_status: str


class ExportUserOut(BaseModel):
    """User account fields safe for personal export (no Firebase UID or tokens)."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    email: str
    email_verified: bool
    role: Literal["student", "admin"]
    status: Literal["active", "suspended", "deleted"]
    age_confirmed_at: datetime | None = None
    age_confirmed_minimum: int | None = None
    last_login_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ExportProfileOut(BaseModel):
    """Academic profile, optional fields, and onboarding progression."""

    model_config = ConfigDict(extra="forbid")

    full_name: str | None = None
    college: str | None = None
    degree: str | None = None
    branch: str | None = None
    current_year: int | None = None
    graduation_year: int | None = None
    interests: list[str] = Field(default_factory=list)
    preferred_locations: list[str] = Field(default_factory=list)
    work_mode_pref: str | None = None
    preferred_categories: list[ExportCategoryOut] = Field(default_factory=list)
    onboarding_step: int
    onboarding_completed: bool
    onboarding_completed_at: datetime | None = None
    profile_version: int
    created_at: datetime
    updated_at: datetime


class ExportNotificationPreferenceOut(BaseModel):
    """Effective notification opt-in/opt-out setting by type and channel."""

    model_config = ConfigDict(extra="forbid")

    type: str
    channel: str
    enabled: bool


class ExportPreferencesOut(BaseModel):
    """User reminder and notification preferences."""

    model_config = ConfigDict(extra="forbid")

    timezone: str | None = None
    reminder_defaults: list[int] | None = None
    reminders_enabled: bool | None = None
    remind_saved_opportunities: bool | None = None
    remind_tracked_applications: bool | None = None
    email_digest_day: int | None = None
    notification_preferences: list[ExportNotificationPreferenceOut] = Field(default_factory=list)


class ExportSkillOut(BaseModel):
    """User-selected skill record."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    name: str
    slug: str
    added_at: datetime


class ExportSavedOpportunityOut(BaseModel):
    """Saved bookmark belonging strictly to the requesting user."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    opportunity_id: UUID
    saved_at: datetime
    opportunity: ExportOpportunityRefOut | None = None


class ExportApplicationHistoryOut(BaseModel):
    """Application status transition entry belonging to the requesting user."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    from_status: str | None = None
    to_status: str
    note: str | None = None
    changed_at: datetime


class ExportApplicationOut(BaseModel):
    """Application tracker entry with its chronological status history."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    opportunity_id: UUID
    status: str
    applied_at: datetime | None = None
    notes: str | None = None
    application_url: str | None = None
    created_at: datetime
    updated_at: datetime
    opportunity: ExportOpportunityRefOut | None = None
    status_history: list[ExportApplicationHistoryOut] = Field(default_factory=list)


class ExportReminderOut(BaseModel):
    """User-owned deadline reminder entry."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    opportunity_id: UUID
    kind: str
    source_type: str
    offset_minutes: int | None = None
    deadline_snapshot: datetime
    fire_at: datetime
    status: str
    schedule_reason: str | None = None
    cancel_reason: str | None = None
    cancelled_at: datetime | None = None
    fired_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    opportunity: ExportOpportunityRefOut | None = None


class ExportNotificationOut(BaseModel):
    """In-app notification history entry belonging strictly to the requesting user."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    type: str
    channel: str
    title: str
    body: str
    data: dict[str, Any] = Field(default_factory=dict)
    status: str
    scheduled_for: datetime | None = None
    sent_at: datetime | None = None
    read_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ExportReportOut(BaseModel):
    """Report submitted by the requesting user (no admin notes or other users' data)."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    opportunity_id: UUID
    reason: str
    description: str | None = None
    evidence_url: str | None = None
    status: str
    resolution: str | None = None
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None = None
    opportunity: ExportOpportunityRefOut | None = None


class UserDataExportOut(BaseModel):
    """Top-level versioned JSON document returned by GET /v1/me/export."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0.0"] = USER_DATA_EXPORT_SCHEMA_VERSION
    generated_at: datetime
    user: ExportUserOut
    profile: ExportProfileOut | None
    preferences: ExportPreferencesOut
    skills: list[ExportSkillOut]
    saved_opportunities: list[ExportSavedOpportunityOut]
    applications: list[ExportApplicationOut]
    reminders: list[ExportReminderOut]
    notifications: list[ExportNotificationOut]
    reports: list[ExportReportOut]


def _to_opportunity_ref(opp: Opportunity | None) -> ExportOpportunityRefOut | None:
    if opp is None:
        return None
    cat = (
        ExportCategoryOut(
            id=opp.category.id,
            slug=opp.category.slug,
            name=opp.category.name,
        )
        if opp.category is not None
        else None
    )
    return ExportOpportunityRefOut(
        id=opp.id,
        title=opp.title,
        organization=opp.organization,
        category=cat,
        application_url=opp.application_url,
        source_url=opp.source_url,
        deadline_at=_as_utc_opt(opp.deadline_at),
        deadline_has_time=opp.deadline_has_time,
        is_rolling=opp.is_rolling,
        location=opp.location,
        work_mode=opp.work_mode,
        verification_status=opp.verification_status,
    )


def _build_notification_prefs(
    persisted: list[NotificationPreference],
) -> list[ExportNotificationPreferenceOut]:
    merged: dict[tuple[str, str], bool] = {
        (pref_type, channel): enabled for pref_type, channel, enabled in DEFAULT_NOTIFICATION_MATRIX
    }
    for row in persisted:
        merged[(row.type, row.channel)] = row.enabled

    return [
        ExportNotificationPreferenceOut(type=pref_type, channel=channel, enabled=enabled)
        for (pref_type, channel), enabled in merged.items()
    ]


def _build_profile_section(
    db: Session,
    *,
    profile: UserProfile | None,
) -> ExportProfileOut | None:
    if profile is None:
        return None

    cat_map: dict[UUID, Category] = {}
    if profile.preferred_category_ids:
        cats = db.scalars(
            select(Category).where(Category.id.in_(list(profile.preferred_category_ids)))
        ).all()
        cat_map = {cat.id: cat for cat in cats}

    preferred_categories = [
        ExportCategoryOut(id=cat_map[cid].id, slug=cat_map[cid].slug, name=cat_map[cid].name)
        for cid in profile.preferred_category_ids
        if cid in cat_map
    ]

    return ExportProfileOut(
        full_name=profile.full_name,
        college=profile.college,
        degree=profile.degree,
        branch=profile.branch,
        current_year=profile.current_year,
        graduation_year=profile.graduation_year,
        interests=list(profile.interests),
        preferred_locations=list(profile.preferred_locations),
        work_mode_pref=profile.work_mode_pref,
        preferred_categories=preferred_categories,
        onboarding_step=profile.onboarding_step,
        onboarding_completed=profile.onboarding_completed_at is not None,
        onboarding_completed_at=_as_utc_opt(profile.onboarding_completed_at),
        profile_version=profile.profile_version,
        created_at=_as_utc(profile.created_at),
        updated_at=_as_utc(profile.updated_at),
    )


def _build_preferences_section(
    profile: UserProfile | None,
    persisted_prefs: list[NotificationPreference],
) -> ExportPreferencesOut:
    notif_prefs = _build_notification_prefs(persisted_prefs)
    if profile is None:
        return ExportPreferencesOut(
            timezone=None,
            reminder_defaults=None,
            reminders_enabled=None,
            remind_saved_opportunities=None,
            remind_tracked_applications=None,
            email_digest_day=None,
            notification_preferences=notif_prefs,
        )
    return ExportPreferencesOut(
        timezone=profile.timezone,
        reminder_defaults=list(profile.reminder_defaults),
        reminders_enabled=profile.reminders_enabled,
        remind_saved_opportunities=profile.remind_saved_opportunities,
        remind_tracked_applications=profile.remind_tracked_applications,
        email_digest_day=profile.email_digest_day,
        notification_preferences=notif_prefs,
    )


def _serialize_history(items: list[ApplicationStatusHistory]) -> list[ExportApplicationHistoryOut]:
    ordered = sorted(items, key=lambda item: (item.changed_at, str(item.id)))
    return [
        ExportApplicationHistoryOut(
            id=item.id,
            from_status=item.from_status,
            to_status=item.to_status,
            note=item.note,
            changed_at=_as_utc(item.changed_at),
        )
        for item in ordered
    ]


def export_my_data(
    db: Session,
    *,
    user_id: UUID,
    ip: str | None = None,
    user_agent: str | None = None,
) -> UserDataExportOut:
    """Build a strictly user-scoped, read-only JSON export and record a PII-free audit event."""
    now = utcnow()
    user = db.scalar(select(User).options(selectinload(User.profile)).where(User.id == user_id))
    if user is None:
        raise NotFoundError("User not found")

    persisted_prefs = list(
        db.scalars(
            select(NotificationPreference).where(NotificationPreference.user_id == user_id)
        ).all()
    )
    skill_rows = list(
        db.scalars(
            select(UserSkill)
            .options(joinedload(UserSkill.skill))
            .where(UserSkill.user_id == user_id)
            .order_by(UserSkill.created_at.asc(), UserSkill.skill_id.asc())
        ).all()
    )
    saved_rows = list(
        db.scalars(
            select(SavedOpportunity)
            .options(joinedload(SavedOpportunity.opportunity).joinedload(Opportunity.category))
            .where(SavedOpportunity.user_id == user_id)
            .order_by(SavedOpportunity.created_at.desc(), SavedOpportunity.id.desc())
        ).all()
    )
    app_rows = list(
        db.scalars(
            select(Application)
            .options(
                joinedload(Application.opportunity).joinedload(Opportunity.category),
                selectinload(Application.history),
            )
            .where(Application.user_id == user_id)
            .order_by(Application.updated_at.desc(), Application.id.desc())
        ).all()
    )
    reminder_rows = list(
        db.scalars(
            select(Reminder)
            .options(joinedload(Reminder.opportunity).joinedload(Opportunity.category))
            .where(Reminder.user_id == user_id)
            .order_by(Reminder.fire_at.asc(), Reminder.id.asc())
        ).all()
    )
    notification_rows = list(
        db.scalars(
            select(Notification)
            .where(
                Notification.user_id == user_id,
                Notification.channel == "in_app",
            )
            .order_by(Notification.created_at.desc(), Notification.id.desc())
        ).all()
    )
    report_rows = list(
        db.scalars(
            select(OpportunityReport)
            .options(joinedload(OpportunityReport.opportunity).joinedload(Opportunity.category))
            .where(OpportunityReport.reporter_id == user_id)
            .order_by(OpportunityReport.created_at.desc(), OpportunityReport.id.desc())
        ).all()
    )

    payload = UserDataExportOut(
        schema_version=USER_DATA_EXPORT_SCHEMA_VERSION,
        generated_at=_as_utc(now),
        user=ExportUserOut(
            id=user.id,
            email=user.email,
            email_verified=user.email_verified,
            role=cast(Literal["student", "admin"], user.role),
            status=cast(Literal["active", "suspended", "deleted"], user.status),
            age_confirmed_at=_as_utc_opt(user.age_confirmed_at),
            age_confirmed_minimum=user.age_confirmed_minimum,
            last_login_at=_as_utc_opt(user.last_login_at),
            created_at=_as_utc(user.created_at),
            updated_at=_as_utc(user.updated_at),
        ),
        profile=_build_profile_section(db, profile=user.profile),
        preferences=_build_preferences_section(user.profile, persisted_prefs),
        skills=[
            ExportSkillOut(
                id=row.skill.id,
                name=row.skill.name,
                slug=row.skill.slug,
                added_at=_as_utc(row.created_at),
            )
            for row in skill_rows
            if row.skill is not None
        ],
        saved_opportunities=[
            ExportSavedOpportunityOut(
                id=row.id,
                opportunity_id=row.opportunity_id,
                saved_at=_as_utc(row.created_at),
                opportunity=_to_opportunity_ref(row.opportunity),
            )
            for row in saved_rows
        ],
        applications=[
            ExportApplicationOut(
                id=row.id,
                opportunity_id=row.opportunity_id,
                status=row.status,
                applied_at=_as_utc_opt(row.applied_at),
                notes=row.notes,
                application_url=row.application_url,
                created_at=_as_utc(row.created_at),
                updated_at=_as_utc(row.updated_at),
                opportunity=_to_opportunity_ref(row.opportunity),
                status_history=_serialize_history(list(row.history)),
            )
            for row in app_rows
        ],
        reminders=[
            ExportReminderOut(
                id=row.id,
                opportunity_id=row.opportunity_id,
                kind=row.kind,
                source_type=row.source_type,
                offset_minutes=row.offset_minutes,
                deadline_snapshot=_as_utc(row.deadline_snapshot),
                fire_at=_as_utc(row.fire_at),
                status=row.status,
                schedule_reason=row.schedule_reason,
                cancel_reason=row.cancel_reason,
                cancelled_at=_as_utc_opt(row.cancelled_at),
                fired_at=_as_utc_opt(row.fired_at),
                created_at=_as_utc(row.created_at),
                updated_at=_as_utc(row.updated_at),
                opportunity=_to_opportunity_ref(row.opportunity),
            )
            for row in reminder_rows
        ],
        notifications=[
            ExportNotificationOut(
                id=row.id,
                type=row.type,
                channel=row.channel,
                title=row.title,
                body=row.body,
                data=dict(row.data or {}),
                status=row.status,
                scheduled_for=_as_utc_opt(row.scheduled_for),
                sent_at=_as_utc_opt(row.sent_at),
                read_at=_as_utc_opt(row.read_at),
                created_at=_as_utc(row.created_at),
                updated_at=_as_utc(row.updated_at),
            )
            for row in notification_rows
        ],
        reports=[
            ExportReportOut(
                id=row.id,
                opportunity_id=row.opportunity_id,
                reason=row.reason,
                description=row.details,
                evidence_url=row.evidence_url,
                status=row.status,
                resolution=row.resolution,
                created_at=_as_utc(row.created_at),
                updated_at=_as_utc(row.updated_at),
                resolved_at=_as_utc_opt(row.resolved_at),
                opportunity=_to_opportunity_ref(row.opportunity),
            )
            for row in report_rows
        ],
    )

    create_audit_log(
        db,
        actor_user_id=user.id,
        action="user.data_exported",
        entity_type="user",
        entity_id=user.id,
        before=None,
        after={"schema_version": USER_DATA_EXPORT_SCHEMA_VERSION},
        ip=ip,
        user_agent=user_agent,
    )
    db.commit()
    return payload
