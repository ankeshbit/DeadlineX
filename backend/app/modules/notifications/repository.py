"""PostgreSQL queries and atomic claim primitives for notification delivery."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import and_, func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.modules.notifications.models import (
    DEFAULT_NOTIFICATION_MATRIX,
    Notification,
    NotificationPreference,
)


def is_channel_enabled(
    db: Session,
    *,
    user_id: UUID,
    notif_type: str,
    channel: str,
) -> bool:
    """Resolve user notification preference with DEC-001/PRD_AUDIT defaults fallback."""
    row = db.scalar(
        select(NotificationPreference).where(
            NotificationPreference.user_id == user_id,
            NotificationPreference.type == notif_type,
            NotificationPreference.channel == channel,
        )
    )
    if row is not None:
        return bool(row.enabled)
    for def_type, def_chan, def_enabled in DEFAULT_NOTIFICATION_MATRIX:
        if def_type == notif_type and def_chan == channel:
            return def_enabled
    return False


def insert_notification_idempotent(
    db: Session,
    *,
    user_id: UUID,
    notif_type: str,
    title: str,
    body: str,
    data: dict[str, Any],
    channel: str,
    status: str,
    dedupe_key: str,
    scheduled_for: datetime | None = None,
    sent_at: datetime | None = None,
    last_error: str | None = None,
    now: datetime,
) -> Notification | None:
    """Insert notification respecting dedupe_key uniqueness; returns row if newly inserted."""
    stmt = (
        pg_insert(Notification)
        .values(
            user_id=user_id,
            type=notif_type,
            title=title,
            body=body,
            data=data,
            channel=channel,
            status=status,
            attempts=0,
            last_error=last_error,
            scheduled_for=scheduled_for,
            sent_at=sent_at,
            dedupe_key=dedupe_key,
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_nothing(index_elements=[Notification.dedupe_key])
        .returning(Notification.id)
    )
    new_id = db.scalar(stmt)
    if new_id is None:
        return None
    return db.get(Notification, new_id)


def claim_due_email_notifications(
    db: Session,
    *,
    now: datetime,
    limit: int = 50,
) -> list[Notification]:
    """Atomically claim due pending/retryable email notifications under SKIP LOCKED."""
    due_ids_subquery = (
        select(Notification.id)
        .where(
            Notification.channel == "email",
            Notification.status.in_(("pending", "failed", "skipped_quota")),
            or_(Notification.next_retry_at.is_(None), Notification.next_retry_at <= now),
            # Skip permanently exhausted retries (status='failed' with next_retry_at IS NULL).
            or_(
                Notification.status != "failed",
                Notification.next_retry_at.is_not(None),
            ),
            or_(Notification.scheduled_for.is_(None), Notification.scheduled_for <= now),
        )
        .order_by(Notification.created_at.asc(), Notification.id.asc())
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    claimed_ids = list(db.scalars(due_ids_subquery).all())
    if not claimed_ids:
        return []

    db.execute(
        update(Notification)
        .where(Notification.id.in_(claimed_ids))
        .values(
            status="sending",
            attempts=Notification.attempts + 1,
            updated_at=now,
        )
    )
    db.flush()
    return list(
        db.scalars(
            select(Notification)
            .where(Notification.id.in_(claimed_ids))
            .order_by(Notification.created_at.asc(), Notification.id.asc())
        ).all()
    )


def list_user_notifications(
    db: Session,
    *,
    user_id: UUID,
    unread_only: bool = False,
    channel: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[Notification], int, int]:
    """List paginated owned notifications with unread count."""
    conditions = [Notification.user_id == user_id]
    if unread_only:
        conditions.append(Notification.read_at.is_(None))
        conditions.append(Notification.channel == "in_app")
    if channel:
        conditions.append(Notification.channel == channel)

    total = int(db.scalar(select(func.count(Notification.id)).where(and_(*conditions))) or 0)
    unread_count = count_unread_in_app(db, user_id=user_id)
    rows = list(
        db.scalars(
            select(Notification)
            .where(and_(*conditions))
            .order_by(Notification.created_at.desc(), Notification.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return rows, total, unread_count


def count_unread_in_app(db: Session, *, user_id: UUID) -> int:
    """Count unread in-app notifications strictly for user_id."""
    return int(
        db.scalar(
            select(func.count(Notification.id)).where(
                Notification.user_id == user_id,
                Notification.channel == "in_app",
                Notification.read_at.is_(None),
                Notification.status == "sent",
            )
        )
        or 0
    )


def mark_notification_read(
    db: Session,
    *,
    user_id: UUID,
    notification_id: UUID,
    now: datetime,
) -> Notification | None:
    """Mark one owned in-app notification as read if found."""
    notif = db.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == user_id,
        )
    )
    if notif is None:
        return None
    if notif.read_at is None:
        notif.read_at = now
        notif.updated_at = now
        db.flush()
    return notif


def mark_all_in_app_read(
    db: Session,
    *,
    user_id: UUID,
    now: datetime,
) -> int:
    """Mark all unread in-app notifications read for user_id; returns updated count."""
    result = db.execute(
        update(Notification)
        .where(
            Notification.user_id == user_id,
            Notification.channel == "in_app",
            Notification.read_at.is_(None),
            Notification.status == "sent",
        )
        .values(read_at=now, updated_at=now)
    )
    rowcount = getattr(result, "rowcount", 0)
    return int(rowcount or 0)


def reset_stuck_sending_notifications(db: Session, *, older_than: datetime, now: datetime) -> int:
    """Recover notifications left in 'sending' after an unexpected worker crash."""
    result = db.execute(
        update(Notification)
        .where(
            Notification.status == "sending",
            Notification.updated_at < older_than,
        )
        .values(
            status="failed",
            next_retry_at=now,
            last_error="Recovered stale sending claim",
            updated_at=now,
        )
    )
    return int(getattr(result, "rowcount", 0) or 0)


def get_delivery_map_for_reminders(
    db: Session,
    *,
    user_id: UUID,
    reminder_ids: list[UUID],
) -> dict[UUID, dict[str, Notification]]:
    """Return latest per-channel Notification keyed by reminder_id from data->>'reminder_id'."""
    if not reminder_ids:
        return {}
    str_ids = [str(rid) for rid in reminder_ids]
    rows = db.scalars(
        select(Notification).where(
            Notification.user_id == user_id,
            text("data->>'reminder_id' = ANY(:rids)").bindparams(rids=str_ids),
        )
    ).all()
    mapped: dict[UUID, dict[str, Notification]] = {}
    for row in rows:
        raw_rid = (row.data or {}).get("reminder_id")
        if raw_rid:
            try:
                rid = UUID(str(raw_rid))
                mapped.setdefault(rid, {})[row.channel] = row
            except ValueError:
                continue
    return mapped
