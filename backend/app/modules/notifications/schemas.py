"""Pydantic schemas for notification delivery history and unread counters."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel


class NotificationOut(BaseModel):
    """Serialized notification record owned by the authenticated student."""

    id: UUID
    type: str
    title: str
    body: str
    data: dict[str, Any]
    channel: str
    status: str
    attempts: int
    next_retry_at: datetime | None
    provider_message_id: str | None
    last_error: str | None
    scheduled_for: datetime | None
    sent_at: datetime | None
    read_at: datetime | None
    created_at: datetime


class NotificationListOut(BaseModel):
    """Paginated response for GET /v1/me/notifications."""

    items: list[NotificationOut]
    total: int
    unread_count: int
    limit: int
    offset: int


class UnreadCountOut(BaseModel):
    """Unread in-app notification count response."""

    unread_count: int


class NotificationDispatchSummary(BaseModel):
    """Summary returned by notification delivery runs (future worker entrypoint)."""

    claimed: int
    sent: int
    failed: int
    skipped_quota: int
    skipped_unverified: int
