"""Notification delivery, bounded retries, quota rate-limiting, and in-app read workflows."""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import NotFoundError, RateLimitedError
from app.core.rate_limit import enforce_rate_limit
from app.core.time import utcnow
from app.modules.notifications import repository
from app.modules.notifications.email_provider import (
    EmailProvider,
    EmailSendResult,
    get_email_provider,
)
from app.modules.notifications.models import Notification
from app.modules.notifications.schemas import (
    NotificationDispatchSummary,
    NotificationListOut,
    NotificationOut,
    UnreadCountOut,
)
from app.modules.users.models import User

logger = logging.getLogger(__name__)

# DEC-005 bounded backoff schedule in minutes: 1m -> 5m -> 30m -> 3h (after 1st..4th failure)
BACKOFF_MINUTES: tuple[int, ...] = (1, 5, 30, 180)
MAX_EMAIL_ATTEMPTS: int = 5
EMAIL_HOURLY_QUOTA: int = 20


def build_notification_dedupe_key(*parts: object) -> str:
    """Compute a deterministic SHA-256 deduplication key for a notification record."""
    joined = "|".join(str(p) for p in parts)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def _to_out(notif: Notification) -> NotificationOut:
    return NotificationOut(
        id=notif.id,
        type=notif.type,
        title=notif.title,
        body=notif.body,
        data=dict(notif.data or {}),
        channel=notif.channel,
        status=notif.status,
        attempts=notif.attempts,
        next_retry_at=notif.next_retry_at,
        provider_message_id=notif.provider_message_id,
        last_error=notif.last_error,
        scheduled_for=notif.scheduled_for,
        sent_at=notif.sent_at,
        read_at=notif.read_at,
        created_at=notif.created_at,
    )


def enqueue_reminder_notifications_in_tx(
    db: Session,
    *,
    user: User,
    reminder_id: UUID,
    opportunity_id: UUID,
    title: str,
    body: str,
    data: dict[str, Any],
    now: datetime,
) -> list[Notification]:
    """Create in-app and/or email notifications for a fired reminder respecting preferences."""
    created: list[Notification] = []
    notif_type = "deadline_reminder"

    if repository.is_channel_enabled(db, user_id=user.id, notif_type=notif_type, channel="in_app"):
        in_app_key = build_notification_dedupe_key("notif", reminder_id, "in_app")
        in_app_row = repository.insert_notification_idempotent(
            db,
            user_id=user.id,
            notif_type=notif_type,
            title=title,
            body=body,
            data={**data, "reminder_id": str(reminder_id), "opportunity_id": str(opportunity_id)},
            channel="in_app",
            status="sent",
            dedupe_key=in_app_key,
            scheduled_for=now,
            sent_at=now,
            now=now,
        )
        if in_app_row is not None:
            created.append(in_app_row)

    if repository.is_channel_enabled(db, user_id=user.id, notif_type=notif_type, channel="email"):
        email_key = build_notification_dedupe_key("notif", reminder_id, "email")
        # DEC-001: unverified emails never receive email notifications.
        email_status = "pending" if user.email_verified else "skipped"
        last_err = None if user.email_verified else "Email address is not verified"
        email_row = repository.insert_notification_idempotent(
            db,
            user_id=user.id,
            notif_type=notif_type,
            title=title,
            body=body,
            data={**data, "reminder_id": str(reminder_id), "opportunity_id": str(opportunity_id)},
            channel="email",
            status=email_status,
            dedupe_key=email_key,
            scheduled_for=now,
            sent_at=None,
            last_error=last_err,
            now=now,
        )
        if email_row is not None:
            created.append(email_row)

    return created


def enqueue_deadline_changed_notifications_in_tx(
    db: Session,
    *,
    user: User,
    opportunity_id: UUID,
    opportunity_version: int,
    title: str,
    body: str,
    data: dict[str, Any],
    now: datetime,
) -> list[Notification]:
    """Queue one deadline_changed notification per enabled channel for an opportunity update."""
    created: list[Notification] = []
    notif_type = "deadline_changed"

    if repository.is_channel_enabled(db, user_id=user.id, notif_type=notif_type, channel="in_app"):
        in_app_key = build_notification_dedupe_key(
            "dl_changed", user.id, opportunity_id, opportunity_version, "in_app"
        )
        row = repository.insert_notification_idempotent(
            db,
            user_id=user.id,
            notif_type=notif_type,
            title=title,
            body=body,
            data={**data, "opportunity_id": str(opportunity_id)},
            channel="in_app",
            status="sent",
            dedupe_key=in_app_key,
            scheduled_for=now,
            sent_at=now,
            now=now,
        )
        if row is not None:
            created.append(row)

    if repository.is_channel_enabled(db, user_id=user.id, notif_type=notif_type, channel="email"):
        email_key = build_notification_dedupe_key(
            "dl_changed", user.id, opportunity_id, opportunity_version, "email"
        )
        email_status = "pending" if user.email_verified else "skipped"
        last_err = None if user.email_verified else "Email address is not verified"
        row = repository.insert_notification_idempotent(
            db,
            user_id=user.id,
            notif_type=notif_type,
            title=title,
            body=body,
            data={**data, "opportunity_id": str(opportunity_id)},
            channel="email",
            status=email_status,
            dedupe_key=email_key,
            scheduled_for=now,
            sent_at=None,
            last_error=last_err,
            now=now,
        )
        if row is not None:
            created.append(row)

    return created


def dispatch_pending_email_notifications(
    db: Session,
    *,
    settings: Settings | None = None,
    email_provider: EmailProvider | None = None,
    now: datetime | None = None,
    batch_size: int = 50,
    hourly_quota: int = EMAIL_HOURLY_QUOTA,
) -> NotificationDispatchSummary:
    """Claim due email notifications safely and deliver outside DB write locks."""
    resolved_settings = settings or get_settings()
    provider = email_provider or get_email_provider(resolved_settings)
    current_now = now or utcnow()

    claimed = repository.claim_due_email_notifications(
        db,
        now=current_now,
        limit=batch_size,
    )
    if not claimed:
        return NotificationDispatchSummary(
            claimed=0,
            sent=0,
            failed=0,
            skipped_quota=0,
            skipped_unverified=0,
        )

    user_ids = {row.user_id for row in claimed}
    users_by_id: dict[UUID, User] = {
        u.id: u for u in db.query(User).filter(User.id.in_(user_ids)).all()
    }
    claimed_snapshot = [
        (row.id, row.user_id, row.title, row.body, row.dedupe_key, row.attempts) for row in claimed
    ]
    # DEC-005: commit claim BEFORE external email calls so DB connections are not held open.
    db.commit()

    sent_count = 0
    failed_count = 0
    skipped_quota_count = 0
    skipped_unverified_count = 0

    for notif_id, user_id, title, body, dedupe_key, attempts in claimed_snapshot:
        user = users_by_id.get(user_id)
        if user is None or not user.email_verified or not user.email:
            notif = db.get(Notification, notif_id)
            if notif is not None:
                notif.status = "skipped"
                notif.last_error = "Email verification required"
                notif.next_retry_at = None
                notif.updated_at = utcnow()
                db.commit()
            skipped_unverified_count += 1
            continue

        # Check Redis/local hourly per-user delivery quota before invoking provider
        try:
            enforce_rate_limit(
                resolved_settings,
                scope="email_delivery",
                subject_id=str(user_id),
                max_requests=hourly_quota,
                window_seconds=3600,
            )
        except RateLimitedError:
            notif = db.get(Notification, notif_id)
            if notif is not None:
                notif.status = "skipped_quota"
                notif.next_retry_at = current_now + timedelta(hours=1)
                notif.last_error = "Hourly email delivery quota reached"
                notif.updated_at = utcnow()
                db.commit()
            skipped_quota_count += 1
            continue

        try:
            result = provider.send_email(
                to_email=user.email,
                subject=title,
                body_text=body,
                idempotency_key=dedupe_key,
            )
        except Exception as exc:
            logger.exception("Unexpected email provider exception for notification %s", notif_id)
            result = EmailSendResult(
                delivered=False,
                error=f"{type(exc).__name__}: {str(exc)[:200]}",
            )

        notif = db.get(Notification, notif_id)
        if notif is None:
            continue

        finish_now = utcnow()
        if result.delivered:
            notif.status = "sent"
            notif.sent_at = finish_now
            notif.provider_message_id = result.provider_message_id
            notif.last_error = None
            notif.next_retry_at = None
            notif.updated_at = finish_now
            sent_count += 1
        else:
            notif.status = "failed"
            notif.last_error = (result.error or "Delivery failed")[:300]
            if result.retryable and attempts < MAX_EMAIL_ATTEMPTS:
                delay_min = BACKOFF_MINUTES[min(attempts - 1, len(BACKOFF_MINUTES) - 1)]
                notif.next_retry_at = finish_now + timedelta(minutes=delay_min)
            else:
                notif.next_retry_at = None
            notif.updated_at = finish_now
            failed_count += 1
        db.commit()

    return NotificationDispatchSummary(
        claimed=len(claimed_snapshot),
        sent=sent_count,
        failed=failed_count,
        skipped_quota=skipped_quota_count,
        skipped_unverified=skipped_unverified_count,
    )


def list_my_notifications(
    db: Session,
    *,
    user_id: UUID,
    unread_only: bool = False,
    channel: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> NotificationListOut:
    """List owned notifications cleanly for user_id."""
    rows, total, unread_count = repository.list_user_notifications(
        db,
        user_id=user_id,
        unread_only=unread_only,
        channel=channel,
        limit=limit,
        offset=offset,
    )
    return NotificationListOut(
        items=[_to_out(r) for r in rows],
        total=total,
        unread_count=unread_count,
        limit=limit,
        offset=offset,
    )


def get_my_unread_count(db: Session, *, user_id: UUID) -> UnreadCountOut:
    """Return unread in-app notification count scoped to user_id."""
    return UnreadCountOut(unread_count=repository.count_unread_in_app(db, user_id=user_id))


def mark_my_notification_read(
    db: Session,
    *,
    user_id: UUID,
    notification_id: UUID,
) -> NotificationOut:
    """Mark one owned notification read; raise 404 when missing or cross-user."""
    row = repository.mark_notification_read(
        db,
        user_id=user_id,
        notification_id=notification_id,
        now=utcnow(),
    )
    if row is None:
        raise NotFoundError("Notification not found")
    db.commit()
    db.refresh(row)
    return _to_out(row)


def mark_all_my_notifications_read(db: Session, *, user_id: UUID) -> UnreadCountOut:
    """Mark all unread in-app notifications read for user_id."""
    repository.mark_all_in_app_read(db, user_id=user_id, now=utcnow())
    db.commit()
    return UnreadCountOut(unread_count=0)
