"""Authenticated HTTP endpoints for reading and marking user notifications."""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import get_current_user
from app.modules.notifications import service
from app.modules.notifications.schemas import (
    NotificationListOut,
    NotificationOut,
    UnreadCountOut,
)
from app.modules.users.models import User

router = APIRouter(prefix="/v1/me/notifications", tags=["notifications"])


@router.get("", response_model=NotificationListOut)
def list_notifications(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    unread_only: Annotated[bool, Query()] = False,
    channel: Annotated[Literal["in_app", "email"] | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> NotificationListOut:
    """List owned in-app and email notifications with unread counts."""
    return service.list_my_notifications(
        db,
        user_id=user.id,
        unread_only=unread_only,
        channel=channel,
        limit=limit,
        offset=offset,
    )


@router.get("/unread-count", response_model=UnreadCountOut)
def get_unread_count(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> UnreadCountOut:
    """Return unread in-app notification count for the current user."""
    return service.get_my_unread_count(db, user_id=user.id)


@router.post("/read-all", response_model=UnreadCountOut)
def read_all_notifications(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> UnreadCountOut:
    """Mark all unread in-app notifications read for the current user."""
    return service.mark_all_my_notifications_read(db, user_id=user.id)


@router.post("/{notification_id}/read", response_model=NotificationOut)
def read_notification(
    notification_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> NotificationOut:
    """Mark one owned notification as read."""
    return service.mark_my_notification_read(
        db,
        user_id=user.id,
        notification_id=notification_id,
    )
