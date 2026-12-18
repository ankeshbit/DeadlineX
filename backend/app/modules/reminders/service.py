"""Service orchestration for reminder reconciliation, firing, deadlines feed, and calendar."""

from __future__ import annotations

import calendar
import logging
from datetime import date, datetime, timedelta
from typing import Any, Literal, cast
from uuid import UUID

from fastapi import status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, ConflictError, NotFoundError
from app.core.time import IST_ZONE, UTC_ZONE, utcnow, validate_iana_timezone
from app.modules.applications.models import Application, ApplicationStatusHistory
from app.modules.notifications import repository as notif_repository
from app.modules.notifications import service as notif_service
from app.modules.opportunities import presenters as opp_presenters
from app.modules.opportunities.models import Opportunity
from app.modules.opportunities.schemas import (
    OpportunityCategoryOut,
    VerificationStatusLiteral,
    WorkModeLiteral,
)
from app.modules.profiles import repository as profile_repository
from app.modules.profiles.models import UserProfile
from app.modules.reminders import engine, repository
from app.modules.reminders.models import Reminder
from app.modules.reminders.schemas import (
    CalendarDayBucketOut,
    CalendarResponseOut,
    DeadlineItemOut,
    DeadlineListOut,
    DeadlineReminderSummaryOut,
    ReminderCreateIn,
    ReminderDeliveryStatusOut,
    ReminderKindLiteral,
    ReminderListOut,
    ReminderOpportunitySnippetOut,
    ReminderOut,
    ReminderPreferencesOut,
    ReminderPreferencesPatch,
    ReminderReconcileSummaryOut,
    ReminderSourceTypeLiteral,
    ReminderStatusLiteral,
    UpcomingDeadlinesSummaryOut,
)
from app.modules.saved.models import SavedOpportunity
from app.modules.users.models import User

logger = logging.getLogger(__name__)


def _format_deadline_for_message(opp: Opportunity, *, user_timezone: str) -> str:
    if opp.deadline_at is None:
        return "No fixed deadline"
    if not opp.deadline_has_time:
        return opp.deadline_at.astimezone(IST_ZONE).strftime("%d %b %Y") + " (EOD IST)"
    tz = validate_iana_timezone(user_timezone)
    return opp.deadline_at.astimezone(tz).strftime("%d %b %Y %H:%M %Z")


def _format_offset_label(offset_minutes: int | None) -> str:
    if offset_minutes is None:
        return "Custom time"
    if offset_minutes == 0:
        return "Today (deadline day)"
    if offset_minutes % 1440 == 0:
        days = offset_minutes // 1440
        return f"In {days} day{'s' if days != 1 else ''}"
    if offset_minutes % 60 == 0:
        hours = offset_minutes // 60
        return f"In {hours} hour{'s' if hours != 1 else ''}"
    return f"In {offset_minutes} minutes"


def _cancel_reminder_row(row: Reminder, *, reason: str, now: datetime) -> None:
    row.status = "cancelled"
    row.cancel_reason = reason
    row.cancelled_at = now
    row.updated_at = now


def reconcile_user_opportunity_reminders(
    db: Session,
    *,
    user_id: UUID,
    opportunity_id: UUID,
    reason: str,
    now: datetime | None = None,
) -> ReminderReconcileSummaryOut:
    """Idempotently schedule, reschedule, or cancel default/custom reminders in transaction."""
    current_now = now or utcnow()
    profile = repository.lock_user_profile(db, user_id=user_id)
    if profile is None:
        return ReminderReconcileSummaryOut(created=0, updated=0, cancelled=0, skipped_past=0)

    opp = db.get(Opportunity, opportunity_id)
    saved_row = db.scalar(
        select(SavedOpportunity).where(
            SavedOpportunity.user_id == user_id,
            SavedOpportunity.opportunity_id == opportunity_id,
        )
    )
    app_row = db.scalar(
        select(Application).where(
            Application.user_id == user_id,
            Application.opportunity_id == opportunity_id,
        )
    )

    existing_rows = repository.get_reminders_for_user_opportunity(
        db, user_id=user_id, opportunity_id=opportunity_id
    )

    created = 0
    updated = 0
    cancelled = 0
    skipped_past = 0

    if opp is None:
        for row in existing_rows:
            if row.status == "scheduled":
                _cancel_reminder_row(row, reason="Opportunity no longer exists", now=current_now)
                cancelled += 1
        return ReminderReconcileSummaryOut(
            created=0, updated=0, cancelled=cancelled, skipped_past=0
        )

    elig = engine.evaluate_reminder_source_eligibility(
        archived_at=opp.archived_at,
        verification_status=opp.verification_status,
        deadline_at=opp.deadline_at,
        is_rolling=opp.is_rolling,
        reminders_enabled=profile.reminders_enabled,
        remind_saved_opportunities=profile.remind_saved_opportunities,
        remind_tracked_applications=profile.remind_tracked_applications,
        is_saved=saved_row is not None,
        application_status=app_row.status if app_row is not None else None,
        now=current_now,
    )

    # First reconcile/cancel existing scheduled reminders cleanly before inserting replacements
    # so the partial unique index uq_reminders_active_default_user_opp_offset never collides.
    offsets_configured = list(profile.reminder_defaults or [])
    for row in existing_rows:
        if row.status != "scheduled":
            continue

        if not elig.eligible:
            _cancel_reminder_row(row, reason=elig.reason, now=current_now)
            cancelled += 1
            continue

        assert opp.deadline_at is not None
        if row.kind == "custom":
            if row.deadline_snapshot != opp.deadline_at:
                if row.offset_minutes is not None:
                    new_fire = engine.calculate_default_fire_time(
                        deadline_at=opp.deadline_at,
                        deadline_has_time=opp.deadline_has_time,
                        offset_minutes=row.offset_minutes,
                        user_timezone=profile.timezone,
                    )
                    if new_fire <= current_now:
                        _cancel_reminder_row(
                            row,
                            reason="Custom reminder fire time passed after deadline update",
                            now=current_now,
                        )
                        cancelled += 1
                    else:
                        row.deadline_snapshot = opp.deadline_at
                        row.fire_at = new_fire
                        row.schedule_reason = reason
                        row.updated_at = current_now
                        updated += 1
                elif row.fire_at > opp.deadline_at:
                    _cancel_reminder_row(
                        row,
                        reason="Custom reminder fell after updated deadline",
                        now=current_now,
                    )
                    cancelled += 1
            continue

        # Default reminder: cancel if offset was removed or deadline snapshot changed
        if row.offset_minutes not in offsets_configured:
            _cancel_reminder_row(row, reason="Reminder offset disabled", now=current_now)
            cancelled += 1
            continue

        if row.deadline_snapshot != opp.deadline_at:
            _cancel_reminder_row(row, reason=reason, now=current_now)
            cancelled += 1

    db.flush()

    if not elig.eligible:
        return ReminderReconcileSummaryOut(
            created=created, updated=updated, cancelled=cancelled, skipped_past=skipped_past
        )

    assert opp.deadline_at is not None
    assert elig.source_type is not None

    for offset in offsets_configured:
        fire_at = engine.calculate_default_fire_time(
            deadline_at=opp.deadline_at,
            deadline_has_time=opp.deadline_has_time,
            offset_minutes=offset,
            user_timezone=profile.timezone,
        )
        dedupe_key = engine.build_reminder_dedupe_key(
            user_id=user_id,
            opportunity_id=opportunity_id,
            kind="default",
            offset_minutes=offset,
            deadline_snapshot=opp.deadline_at,
        )
        existing_match = repository.get_reminder_by_dedupe_key(db, dedupe_key=dedupe_key)

        if existing_match is not None:
            if existing_match.status == "fired":
                # Never recreate an already-delivered reminder for the same deadline snapshot.
                continue
            if existing_match.status == "scheduled":
                if fire_at <= current_now:
                    _cancel_reminder_row(
                        existing_match, reason="Scheduled fire time has passed", now=current_now
                    )
                    cancelled += 1
                    db.flush()
                elif (
                    existing_match.fire_at != fire_at
                    or existing_match.source_type != elig.source_type
                ):
                    existing_match.fire_at = fire_at
                    existing_match.source_type = elig.source_type
                    existing_match.schedule_reason = reason
                    existing_match.updated_at = current_now
                    updated += 1
                continue
            if existing_match.status == "cancelled":
                if existing_match.cancel_reason == "Cancelled by user":
                    # Respect explicit user cancellation on re-saves/preference syncs.
                    continue
                if fire_at > current_now:
                    existing_match.status = "scheduled"
                    existing_match.source_type = elig.source_type
                    existing_match.fire_at = fire_at
                    existing_match.cancel_reason = None
                    existing_match.cancelled_at = None
                    existing_match.schedule_reason = reason
                    existing_match.updated_at = current_now
                    created += 1
                    db.flush()
                else:
                    skipped_past += 1
                continue
            continue

        if fire_at <= current_now:
            skipped_past += 1
            continue

        new_reminder = Reminder(
            user_id=user_id,
            opportunity_id=opportunity_id,
            kind="default",
            source_type=elig.source_type,
            offset_minutes=offset,
            deadline_snapshot=opp.deadline_at,
            fire_at=fire_at,
            status="scheduled",
            schedule_reason=reason,
            dedupe_key=dedupe_key,
        )
        try:
            with db.begin_nested():
                db.add(new_reminder)
                db.flush()
            created += 1
        except IntegrityError:
            # Parallel transaction inserted first; safely treat as idempotent.
            logger.debug("Idempotent collision scheduling reminder dedupe=%s", dedupe_key)

    return ReminderReconcileSummaryOut(
        created=created, updated=updated, cancelled=cancelled, skipped_past=skipped_past
    )


def reconcile_reminders_for_user(
    db: Session,
    *,
    user_id: UUID,
    reason: str = "Manual or preference reconciliation",
    now: datetime | None = None,
) -> ReminderReconcileSummaryOut:
    """Reconcile reminders across all saved, tracked, and scheduled opportunities for user_id."""
    current_now = now or utcnow()
    opp_ids = repository.get_user_saved_and_application_opportunity_ids(db, user_id=user_id)
    total = {"created": 0, "updated": 0, "cancelled": 0, "skipped_past": 0}
    for opp_id in opp_ids:
        res = reconcile_user_opportunity_reminders(
            db, user_id=user_id, opportunity_id=opp_id, reason=reason, now=current_now
        )
        total["created"] += res.created
        total["updated"] += res.updated
        total["cancelled"] += res.cancelled
        total["skipped_past"] += res.skipped_past
    return ReminderReconcileSummaryOut(**total)


def reconcile_reminders_for_opportunity(
    db: Session,
    *,
    opportunity_id: UUID,
    reason: str,
    notify_deadline_change: bool = False,
    now: datetime | None = None,
) -> None:
    """Reconcile all affected users' reminders when an opportunity changes (deadline/status)."""
    current_now = now or utcnow()
    opp = db.get(Opportunity, opportunity_id)
    user_ids = repository.get_affected_user_ids_for_opportunity(db, opportunity_id=opportunity_id)
    if not user_ids:
        return

    for uid in user_ids:
        reconcile_user_opportunity_reminders(
            db, user_id=uid, opportunity_id=opportunity_id, reason=reason, now=current_now
        )
        if (
            notify_deadline_change
            and opp is not None
            and opp.archived_at is None
            and opp.verification_status in ("verified", "reported")
            and opp.deadline_at is not None
        ):
            app_row = db.scalar(
                select(Application).where(
                    Application.user_id == uid, Application.opportunity_id == opportunity_id
                )
            )
            if app_row is not None and app_row.status in engine.TERMINAL_APPLICATION_STATUSES:
                continue
            user = db.get(User, uid)
            profile = db.get(UserProfile, uid)
            if user is not None and profile is not None:
                dl_str = _format_deadline_for_message(opp, user_timezone=profile.timezone)
                notif_service.enqueue_deadline_changed_notifications_in_tx(
                    db,
                    user=user,
                    opportunity_id=opp.id,
                    opportunity_version=opp.version,
                    title=f"Deadline updated: {opp.title}",
                    body=(
                        f"{opp.title} by {opp.organization} now has deadline {dl_str}. "
                        "Your active reminders have been updated."
                    ),
                    data={"deadline_at": opp.deadline_at.isoformat()},
                    now=current_now,
                )


def cancel_reminders_for_opportunity(
    db: Session,
    *,
    opportunity_id: UUID,
    reason: str,
    now: datetime | None = None,
) -> int:
    """Cancel all pending/scheduled reminders for an unavailable/expired/rejected opportunity."""
    current_now = now or utcnow()
    scheduled = repository.get_scheduled_reminders_for_opportunity(
        db, opportunity_id=opportunity_id
    )
    count = 0
    for row in scheduled:
        _cancel_reminder_row(row, reason=reason, now=current_now)
        count += 1
    db.flush()
    return count


def expire_due_opportunities(
    db: Session,
    *,
    now: datetime | None = None,
) -> int:
    """Transition past-deadline verified opportunities to expired & cancel future reminders."""
    current_now = now or utcnow()
    expired_opps = repository.find_verified_expired_opportunities(db, now=current_now)
    for opp in expired_opps:
        opp.verification_status = "expired"
        opp.version += 1
        opp.updated_at = current_now
        cancel_reminders_for_opportunity(
            db, opportunity_id=opp.id, reason="Opportunity deadline expired", now=current_now
        )
        stale_apps = repository.find_stale_non_applied_applications(db, opportunity_id=opp.id)
        for app_row in stale_apps:
            old_status = app_row.status
            app_row.status = "expired"
            app_row.updated_at = current_now
            db.add(
                ApplicationStatusHistory(
                    application_id=app_row.id,
                    actor_user_id=None,
                    from_status=old_status,
                    to_status="expired",
                    note="Opportunity deadline expired",
                    changed_at=current_now,
                )
            )
    if expired_opps:
        from app.modules.audit.service import refresh_opportunities_audit_in_tx

        refresh_opportunities_audit_in_tx(db, opportunity_ids=[opp.id for opp in expired_opps])
        db.commit()
    return len(expired_opps)


def fire_due_reminders(
    db: Session,
    *,
    now: datetime | None = None,
    batch_size: int = 100,
) -> dict[str, int]:
    """Claim due scheduled reminders atomically, validate, fire, and enqueue notifications."""
    current_now = now or utcnow()
    due_rows = repository.claim_due_reminders(db, now=current_now, limit=batch_size)
    fired = 0
    cancelled = 0
    notifications_enqueued = 0

    for row in due_rows:
        opp = row.opportunity
        user = row.user
        profile = db.get(UserProfile, row.user_id)

        if (
            opp is None
            or opp.archived_at is not None
            or opp.verification_status not in ("verified", "reported")
            or opp.deadline_at is None
            or opp.deadline_at <= current_now
            or user is None
            or profile is None
            or not profile.reminders_enabled
        ):
            reason = (
                "Opportunity deadline passed before reminder dispatch"
                if opp is not None
                and opp.deadline_at is not None
                and opp.deadline_at <= current_now
                else "Opportunity or user preference no longer eligible"
            )
            _cancel_reminder_row(row, reason=reason, now=current_now)
            cancelled += 1
            continue

        if row.kind == "default":
            saved_row = db.scalar(
                select(SavedOpportunity).where(
                    SavedOpportunity.user_id == row.user_id,
                    SavedOpportunity.opportunity_id == row.opportunity_id,
                )
            )
            app_row = db.scalar(
                select(Application).where(
                    Application.user_id == row.user_id,
                    Application.opportunity_id == row.opportunity_id,
                )
            )
            elig = engine.evaluate_reminder_source_eligibility(
                archived_at=opp.archived_at,
                verification_status=opp.verification_status,
                deadline_at=opp.deadline_at,
                is_rolling=opp.is_rolling,
                reminders_enabled=profile.reminders_enabled,
                remind_saved_opportunities=profile.remind_saved_opportunities,
                remind_tracked_applications=profile.remind_tracked_applications,
                is_saved=saved_row is not None,
                application_status=app_row.status if app_row is not None else None,
                now=current_now,
            )
            if not elig.eligible:
                _cancel_reminder_row(row, reason=elig.reason, now=current_now)
                cancelled += 1
                continue

        dl_str = _format_deadline_for_message(opp, user_timezone=profile.timezone)
        offset_str = _format_offset_label(row.offset_minutes)
        title = f"Reminder ({offset_str}): {opp.title}"
        body = (
            f"{opp.title} at {opp.organization} closes on {dl_str}. "
            f"Apply here: {opp.application_url}"
        )

        row.status = "fired"
        row.fired_at = current_now
        row.updated_at = current_now
        fired += 1

        created_notifs = notif_service.enqueue_reminder_notifications_in_tx(
            db,
            user=user,
            reminder_id=row.id,
            opportunity_id=opp.id,
            title=title,
            body=body,
            data={
                "offset_minutes": row.offset_minutes,
                "deadline_at": opp.deadline_at.isoformat(),
                "deadline_has_time": opp.deadline_has_time,
                "source_type": row.source_type,
            },
            now=current_now,
        )
        notifications_enqueued += len(created_notifs)

    db.commit()
    return {
        "claimed": len(due_rows),
        "fired": fired,
        "cancelled": cancelled,
        "notifications_enqueued": notifications_enqueued,
    }


def _serialize_reminder(
    row: Reminder,
    *,
    delivery_map: dict[str, Any],
) -> ReminderOut:
    opp = row.opportunity
    opp_snippet: ReminderOpportunitySnippetOut | None = None
    if opp is not None:
        opp_snippet = ReminderOpportunitySnippetOut(
            id=opp.id,
            title=opp.title,
            organization=opp.organization,
            category=OpportunityCategoryOut.model_validate(opp.category),
            deadline_at=opp.deadline_at,
            deadline_has_time=opp.deadline_has_time,
            is_rolling=opp.is_rolling,
            verification_status=cast(VerificationStatusLiteral, opp.verification_status),
            application_url=opp.application_url,
        )
    deliveries = [
        ReminderDeliveryStatusOut(
            channel=cast(Literal["in_app", "email"], ch),
            status=notif.status,
            attempts=notif.attempts,
            sent_at=notif.sent_at,
            last_error=notif.last_error,
        )
        for ch, notif in sorted(delivery_map.items())
        if ch in {"in_app", "email"}
    ]
    return ReminderOut(
        id=row.id,
        opportunity_id=row.opportunity_id,
        kind=cast(ReminderKindLiteral, row.kind),
        source_type=cast(ReminderSourceTypeLiteral, row.source_type),
        offset_minutes=row.offset_minutes,
        deadline_snapshot=row.deadline_snapshot,
        fire_at=row.fire_at,
        status=cast(ReminderStatusLiteral, row.status),
        schedule_reason=row.schedule_reason,
        cancel_reason=row.cancel_reason,
        cancelled_at=row.cancelled_at,
        fired_at=row.fired_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
        opportunity=opp_snippet,
        deliveries=deliveries,
    )


def list_my_reminders(
    db: Session,
    *,
    user_id: UUID,
    status_filter: str | None = None,
    opportunity_id: UUID | None = None,
    kind: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> ReminderListOut:
    """List reminders strictly owned by user_id with linked delivery state."""
    rows, total = repository.list_user_reminders(
        db,
        user_id=user_id,
        status_filter=status_filter,
        opportunity_id=opportunity_id,
        kind=kind,
        limit=limit,
        offset=offset,
    )
    delivery_by_reminder = notif_repository.get_delivery_map_for_reminders(
        db,
        user_id=user_id,
        reminder_ids=[r.id for r in rows],
    )
    return ReminderListOut(
        items=[
            _serialize_reminder(r, delivery_map=delivery_by_reminder.get(r.id, {})) for r in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


def create_custom_reminder(
    db: Session,
    *,
    user_id: UUID,
    payload: ReminderCreateIn,
) -> ReminderOut:
    """Create a custom reminder for an active opportunity respecting DEC-004 and ownership."""
    now = utcnow()
    opp = db.get(Opportunity, payload.opportunity_id)
    if (
        opp is None
        or opp.archived_at is not None
        or opp.verification_status not in ("verified", "reported")
    ):
        raise NotFoundError("Opportunity not found")
    if opp.is_rolling or opp.deadline_at is None:
        raise AppError(
            "Cannot schedule a deadline reminder for an opportunity without a fixed deadline",
            code="validation_error",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    if opp.deadline_at <= now:
        raise AppError(
            "Cannot schedule a reminder for an expired deadline",
            code="validation_error",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    profile = db.get(UserProfile, user_id)
    tz_name = profile.timezone if profile is not None else "Asia/Kolkata"

    if payload.offset_minutes is not None:
        fire_at = engine.calculate_default_fire_time(
            deadline_at=opp.deadline_at,
            deadline_has_time=opp.deadline_has_time,
            offset_minutes=payload.offset_minutes,
            user_timezone=tz_name,
        )
    else:
        assert payload.fire_at is not None
        fire_at = payload.fire_at

    if fire_at <= now:
        raise AppError(
            "Reminder fire time must be in the future",
            code="validation_error",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    if fire_at > opp.deadline_at:
        raise AppError(
            "Reminder fire time cannot be after the opportunity deadline",
            code="validation_error",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    custom_tag = str(
        payload.offset_minutes if payload.offset_minutes is not None else fire_at.isoformat()
    )
    dedupe_key = engine.build_reminder_dedupe_key(
        user_id=user_id,
        opportunity_id=opp.id,
        kind="custom",
        offset_minutes=payload.offset_minutes,
        deadline_snapshot=opp.deadline_at,
        custom_tag=custom_tag,
    )
    existing = repository.get_reminder_by_dedupe_key(db, dedupe_key=dedupe_key)
    if existing is not None and existing.status == "scheduled":
        loaded = repository.get_owned_reminder(db, user_id=user_id, reminder_id=existing.id)
        assert loaded is not None
        return _serialize_reminder(loaded, delivery_map={})

    row = Reminder(
        user_id=user_id,
        opportunity_id=opp.id,
        kind="custom",
        source_type="custom",
        offset_minutes=payload.offset_minutes,
        deadline_snapshot=opp.deadline_at,
        fire_at=fire_at,
        status="scheduled",
        schedule_reason="Custom user reminder",
        dedupe_key=dedupe_key,
    )
    try:
        db.add(row)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("Duplicate custom reminder already scheduled", code="conflict") from exc

    loaded = repository.get_owned_reminder(db, user_id=user_id, reminder_id=row.id)
    assert loaded is not None
    return _serialize_reminder(loaded, delivery_map={})


def cancel_my_reminder(
    db: Session,
    *,
    user_id: UUID,
    reminder_id: UUID,
    reason: str | None = None,
) -> ReminderOut:
    """Cancel an owned scheduled reminder cleanly without mutating fired/other-user rows."""
    now = utcnow()
    row = repository.get_owned_reminder(
        db, user_id=user_id, reminder_id=reminder_id, for_update=True
    )
    if row is None:
        raise NotFoundError("Reminder not found")
    if row.status == "cancelled":
        delivery_map = notif_repository.get_delivery_map_for_reminders(
            db, user_id=user_id, reminder_ids=[row.id]
        )
        return _serialize_reminder(row, delivery_map=delivery_map.get(row.id, {}))
    if row.status != "scheduled":
        raise ConflictError(
            f"Cannot cancel a reminder already in '{row.status}' status",
            code="invalid_transition",
        )

    _cancel_reminder_row(row, reason=reason or "Cancelled by user", now=now)
    db.commit()
    loaded = repository.get_owned_reminder(db, user_id=user_id, reminder_id=row.id)
    assert loaded is not None
    return _serialize_reminder(loaded, delivery_map={})


def get_reminder_preferences(db: Session, *, user_id: UUID) -> ReminderPreferencesOut:
    """Return merged global, channel, source-scope, offset, and timezone preferences."""
    profile = db.get(UserProfile, user_id)
    if profile is None:
        raise NotFoundError("User profile not found")
    return ReminderPreferencesOut(
        reminders_enabled=profile.reminders_enabled,
        email_enabled=notif_repository.is_channel_enabled(
            db, user_id=user_id, notif_type="deadline_reminder", channel="email"
        ),
        in_app_enabled=notif_repository.is_channel_enabled(
            db, user_id=user_id, notif_type="deadline_reminder", channel="in_app"
        ),
        deadline_changed_email_enabled=notif_repository.is_channel_enabled(
            db, user_id=user_id, notif_type="deadline_changed", channel="email"
        ),
        deadline_changed_in_app_enabled=notif_repository.is_channel_enabled(
            db, user_id=user_id, notif_type="deadline_changed", channel="in_app"
        ),
        timezone=profile.timezone,
        reminder_defaults=list(profile.reminder_defaults),
        remind_saved_opportunities=profile.remind_saved_opportunities,
        remind_tracked_applications=profile.remind_tracked_applications,
    )


def update_reminder_preferences(
    db: Session,
    *,
    user_id: UUID,
    payload: ReminderPreferencesPatch,
) -> ReminderPreferencesOut:
    """Update reminder preferences server-side and immediately reconcile user reminders."""
    now = utcnow()
    profile = repository.lock_user_profile(db, user_id=user_id)
    if profile is None:
        raise NotFoundError("User profile not found")

    fields_set = payload.model_fields_set
    reconcile_needed = False

    if "reminders_enabled" in fields_set and payload.reminders_enabled is not None:
        profile.reminders_enabled = payload.reminders_enabled
        reconcile_needed = True
    if (
        "remind_saved_opportunities" in fields_set
        and payload.remind_saved_opportunities is not None
    ):
        profile.remind_saved_opportunities = payload.remind_saved_opportunities
        reconcile_needed = True
    if (
        "remind_tracked_applications" in fields_set
        and payload.remind_tracked_applications is not None
    ):
        profile.remind_tracked_applications = payload.remind_tracked_applications
        reconcile_needed = True
    if "timezone" in fields_set and payload.timezone is not None:
        profile.timezone = payload.timezone
        reconcile_needed = True
    if "reminder_defaults" in fields_set and payload.reminder_defaults is not None:
        profile.reminder_defaults = list(payload.reminder_defaults)
        reconcile_needed = True

    pref_updates: list[tuple[str, str, bool]] = []
    if "email_enabled" in fields_set and payload.email_enabled is not None:
        pref_updates.append(("deadline_reminder", "email", payload.email_enabled))
    if "in_app_enabled" in fields_set and payload.in_app_enabled is not None:
        pref_updates.append(("deadline_reminder", "in_app", payload.in_app_enabled))
    if (
        "deadline_changed_email_enabled" in fields_set
        and payload.deadline_changed_email_enabled is not None
    ):
        pref_updates.append(("deadline_changed", "email", payload.deadline_changed_email_enabled))
    if (
        "deadline_changed_in_app_enabled" in fields_set
        and payload.deadline_changed_in_app_enabled is not None
    ):
        pref_updates.append(("deadline_changed", "in_app", payload.deadline_changed_in_app_enabled))
    if pref_updates:
        profile_repository.upsert_notification_preferences(
            db, user_id=user_id, preferences=pref_updates
        )

    if reconcile_needed:
        profile.updated_at = now
        db.flush()
        reconcile_reminders_for_user(
            db,
            user_id=user_id,
            reason="Reminder preferences updated",
            now=now,
        )

    db.commit()
    return get_reminder_preferences(db, user_id=user_id)


def _build_deadline_items(
    db: Session,
    *,
    user_id: UUID,
    user_timezone: str,
    now: datetime,
    categories: list[str] | None = None,
    application_statuses: list[str] | None = None,
    source_filter: Literal["all", "saved", "tracked"] = "all",
    include_expired: bool = False,
) -> list[DeadlineItemOut]:
    saved_map, app_map, opps_map = repository.get_user_saved_and_tracked_entries(
        db, user_id=user_id
    )
    reminders_by_opp = repository.get_reminder_rollup_by_opportunity(
        db, user_id=user_id, opportunity_ids=set(opps_map.keys())
    )

    cat_filter = {c.strip().lower() for c in (categories or []) if c.strip()}
    status_filter = {s.strip().lower() for s in (application_statuses or []) if s.strip()}

    items: list[DeadlineItemOut] = []
    for opp_id, opp in opps_map.items():
        if opp.deadline_at is None or opp.is_rolling:
            continue
        is_saved = opp_id in saved_map
        app_row = app_map.get(opp_id)
        if source_filter == "saved" and not is_saved:
            continue
        if source_filter == "tracked" and app_row is None:
            continue
        if cat_filter and opp.category.slug.lower() not in cat_filter:
            continue
        if status_filter and (app_row is None or app_row.status.lower() not in status_filter):
            continue

        days_remaining, is_expired = opp_presenters.compute_days_remaining(opp.deadline_at, now)
        if opp.verification_status == "expired":
            is_expired = True
        if not include_expired and is_expired:
            continue

        seconds_remaining = int((opp.deadline_at - now).total_seconds())
        canonical_date, local_date = engine.compute_calendar_display_date(
            deadline_at=opp.deadline_at,
            deadline_has_time=opp.deadline_has_time,
            user_timezone=user_timezone,
        )

        rem_rows = reminders_by_opp.get(opp_id, [])
        scheduled_rows = [r for r in rem_rows if r.status == "scheduled"]
        fired_rows = [r for r in rem_rows if r.status == "fired"]
        cancelled_rows = [r for r in rem_rows if r.status == "cancelled"]
        rem_status: Literal["scheduled", "fired", "none"] = (
            "scheduled" if scheduled_rows else ("fired" if fired_rows else "none")
        )

        items.append(
            DeadlineItemOut(
                opportunity_id=opp.id,
                title=opp.title,
                organization=opp.organization,
                category=OpportunityCategoryOut.model_validate(opp.category),
                deadline_at=opp.deadline_at,
                deadline_has_time=opp.deadline_has_time,
                canonical_date=canonical_date,
                local_date=local_date,
                is_rolling=opp.is_rolling,
                is_expired=is_expired,
                days_remaining=days_remaining,
                seconds_remaining=seconds_remaining,
                location=opp.location,
                work_mode=cast(WorkModeLiteral | None, opp.work_mode),
                verification_status=cast(VerificationStatusLiteral, opp.verification_status),
                is_saved=is_saved,
                application_id=app_row.id if app_row is not None else None,
                application_status=app_row.status if app_row is not None else None,
                application_url=(
                    app_row.application_url
                    if app_row and app_row.application_url
                    else opp.application_url
                ),
                reminder_summary=DeadlineReminderSummaryOut(
                    scheduled_count=len(scheduled_rows),
                    fired_count=len(fired_rows),
                    cancelled_count=len(cancelled_rows),
                    next_fire_at=scheduled_rows[0].fire_at if scheduled_rows else None,
                    status=rem_status,
                ),
            )
        )

    items.sort(
        key=lambda x: (
            x.deadline_at or datetime.max.replace(tzinfo=UTC_ZONE),
            str(x.opportunity_id),
        )
    )
    return items


def list_my_deadlines(
    db: Session,
    *,
    user_id: UUID,
    categories: list[str] | None = None,
    application_statuses: list[str] | None = None,
    source_filter: Literal["all", "saved", "tracked"] = "all",
    include_expired: bool = False,
    from_date: date | None = None,
    to_date: date | None = None,
    q: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> DeadlineListOut:
    """List nearest-first upcoming deadlines across user's saved and tracked opportunities."""
    now = utcnow()
    profile = db.get(UserProfile, user_id)
    tz_name = profile.timezone if profile is not None else "Asia/Kolkata"

    all_items = _build_deadline_items(
        db,
        user_id=user_id,
        user_timezone=tz_name,
        now=now,
        categories=categories,
        application_statuses=application_statuses,
        source_filter=source_filter,
        include_expired=include_expired,
    )

    if from_date is not None:
        all_items = [
            it for it in all_items if it.local_date is not None and it.local_date >= from_date
        ]
    if to_date is not None:
        all_items = [
            it for it in all_items if it.local_date is not None and it.local_date <= to_date
        ]
    if q and q.strip():
        needle = q.strip().lower()
        all_items = [
            it
            for it in all_items
            if needle in it.title.lower() or needle in it.organization.lower()
        ]

    total = len(all_items)
    sliced = all_items[offset : offset + limit]
    return DeadlineListOut(
        items=sliced,
        total=total,
        limit=limit,
        offset=offset,
        timezone=tz_name,
    )


def get_upcoming_deadlines_summary(
    db: Session,
    *,
    user_id: UUID,
    days: int = 30,
    categories: list[str] | None = None,
    application_statuses: list[str] | None = None,
    limit: int = 10,
) -> UpcomingDeadlinesSummaryOut:
    """Dashboard rollup of upcoming deadlines (due today, 7d, total) and next items."""
    now = utcnow()
    profile = db.get(UserProfile, user_id)
    tz_name = profile.timezone if profile is not None else "Asia/Kolkata"
    user_tz = validate_iana_timezone(tz_name)
    today_local = now.astimezone(user_tz).date()

    items = _build_deadline_items(
        db,
        user_id=user_id,
        user_timezone=tz_name,
        now=now,
        categories=categories,
        application_statuses=application_statuses,
        source_filter="all",
        include_expired=False,
    )
    window_items = [
        it
        for it in items
        if it.deadline_at is not None and it.deadline_at <= now + timedelta(days=days)
    ]

    due_today = sum(1 for it in items if it.local_date == today_local)
    due_in_7 = sum(
        1
        for it in items
        if it.deadline_at is not None and it.deadline_at <= now + timedelta(days=7)
    )
    scheduled_count = sum(it.reminder_summary.scheduled_count for it in items)

    return UpcomingDeadlinesSummaryOut(
        due_today_count=due_today,
        due_in_7_days_count=due_in_7,
        total_upcoming_count=len(items),
        scheduled_reminders_count=scheduled_count,
        timezone=tz_name,
        items=window_items[:limit],
    )


def get_calendar_view(
    db: Session,
    *,
    user_id: UUID,
    month: str | None = None,
    categories: list[str] | None = None,
    application_statuses: list[str] | None = None,
) -> CalendarResponseOut:
    """Return deadlines grouped by calendar date adhering to DEC-004 date-only vs exact-time."""
    now = utcnow()
    profile = db.get(UserProfile, user_id)
    tz_name = profile.timezone if profile is not None else "Asia/Kolkata"
    user_tz = validate_iana_timezone(tz_name)

    if month:
        try:
            parts = month.strip().split("-")
            if len(parts) != 2:
                raise ValueError("invalid month format")
            year_val, month_val = int(parts[0]), int(parts[1])
            last_day = calendar.monthrange(year_val, month_val)[1]
            from_date = date(year_val, month_val, 1)
            to_date = date(year_val, month_val, last_day)
            resolved_month = f"{year_val:04d}-{month_val:02d}"
        except ValueError as exc:
            raise AppError(
                "month must use YYYY-MM format",
                code="validation_error",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            ) from exc
    else:
        today_local = now.astimezone(user_tz).date()
        last_day = calendar.monthrange(today_local.year, today_local.month)[1]
        from_date = date(today_local.year, today_local.month, 1)
        to_date = date(today_local.year, today_local.month, last_day)
        resolved_month = f"{today_local.year:04d}-{today_local.month:02d}"

    all_items = _build_deadline_items(
        db,
        user_id=user_id,
        user_timezone=tz_name,
        now=now,
        categories=categories,
        application_statuses=application_statuses,
        source_filter="all",
        include_expired=True,
    )
    in_range = [
        it
        for it in all_items
        if it.local_date is not None and from_date <= it.local_date <= to_date
    ]

    grouped: dict[date, list[DeadlineItemOut]] = {}
    for item in in_range:
        assert item.local_date is not None
        grouped.setdefault(item.local_date, []).append(item)

    days_list = [
        CalendarDayBucketOut(date=d, items=day_items)
        for d, day_items in sorted(grouped.items(), key=lambda pair: pair[0])
    ]

    return CalendarResponseOut(
        month=resolved_month,
        from_date=from_date,
        to_date=to_date,
        timezone=tz_name,
        days=days_list,
        items=in_range,
    )
