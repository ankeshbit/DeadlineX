"""Notification delivery records and per-user channel preferences."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.modules.users.models import User


class Notification(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Per-channel notification delivery record with idempotent dedupe key."""

    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint(
            "type IN ("
            "'deadline_reminder', 'deadline_changed', 'application_reminder', "
            "'new_matching_opportunity', 'weekly_digest', 'system'"
            ")",
            name="type_valid",
        ),
        CheckConstraint("channel IN ('in_app', 'email', 'telegram')", name="channel_valid"),
        CheckConstraint(
            "status IN ('pending', 'sending', 'sent', 'failed', 'skipped', 'skipped_quota')",
            name="status_valid",
        ),
        Index("ix_notifications_user_created", "user_id", text("created_at DESC")),
        Index(
            "ix_notifications_user_unread_in_app",
            "user_id",
            postgresql_where=text("read_at IS NULL AND channel = 'in_app'"),
        ),
        Index(
            "ix_notifications_pending_retry",
            "status",
            "scheduled_for",
            postgresql_where=text("status IN ('pending', 'failed', 'skipped_quota')"),
        ),
    )

    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    type: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    data: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    channel: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        Text, nullable=False, default="pending", server_default=text("'pending'")
    )
    attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    provider_message_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dedupe_key: Mapped[str] = mapped_column(Text, nullable=False, unique=True)

    user: Mapped[User] = relationship("User", back_populates="notifications")


class NotificationPreference(TimestampMixin, Base):
    """Per-user opt-in/opt-out matrix by notification type and delivery channel."""

    __tablename__ = "notification_preferences"
    __table_args__ = (
        CheckConstraint(
            "type IN ("
            "'deadline_reminder', 'deadline_changed', 'application_reminder', "
            "'new_matching_opportunity', 'weekly_digest', 'system'"
            ")",
            name="type_valid",
        ),
        CheckConstraint("channel IN ('in_app', 'email', 'telegram')", name="channel_valid"),
    )

    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    type: Mapped[str] = mapped_column(Text, primary_key=True)
    channel: Mapped[str] = mapped_column(Text, primary_key=True)
    enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )

    user: Mapped[User] = relationship("User", back_populates="notification_preferences")


DEFAULT_NOTIFICATION_MATRIX: tuple[tuple[str, str, bool], ...] = (
    ("deadline_reminder", "in_app", True),
    ("deadline_reminder", "email", True),
    ("deadline_changed", "in_app", True),
    ("deadline_changed", "email", True),
    ("application_reminder", "in_app", True),
    ("application_reminder", "email", False),
    ("system", "in_app", True),
    ("system", "email", False),
)
