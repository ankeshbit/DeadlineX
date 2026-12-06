"""Authenticated HTTP endpoints for upcoming deadlines, calendar, reminders, and preferences."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.rate_limit import enforce_rate_limit
from app.core.security import get_current_user
from app.modules.reminders import service
from app.modules.reminders.schemas import (
    CalendarResponseOut,
    DeadlineListOut,
    ReminderCancelIn,
    ReminderCreateIn,
    ReminderKindLiteral,
    ReminderListOut,
    ReminderOut,
    ReminderPreferencesOut,
    ReminderPreferencesPatch,
    ReminderReconcileSummaryOut,
    ReminderStatusLiteral,
    UpcomingDeadlinesSummaryOut,
)
from app.modules.users.models import User

router = APIRouter(prefix="/v1/me", tags=["reminders"])


@router.get("/deadlines", response_model=DeadlineListOut)
def read_my_deadlines(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    category: Annotated[list[str] | None, Query()] = None,
    application_status: Annotated[list[str] | None, Query()] = None,
    source: Annotated[Literal["all", "saved", "tracked"], Query()] = "all",
    include_expired: Annotated[bool, Query()] = False,
    from_date: Annotated[date | None, Query()] = None,
    to_date: Annotated[date | None, Query()] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DeadlineListOut:
    """List nearest-first deadlines across owned saved and tracked opportunities."""
    return service.list_my_deadlines(
        db,
        user_id=user.id,
        categories=category,
        application_statuses=application_status,
        source_filter=source,
        include_expired=include_expired,
        from_date=from_date,
        to_date=to_date,
        q=q,
        limit=limit,
        offset=offset,
    )


@router.get("/deadlines/upcoming", response_model=UpcomingDeadlinesSummaryOut)
def read_upcoming_deadlines(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    days: Annotated[int, Query(ge=1, le=365)] = 30,
    category: Annotated[list[str] | None, Query()] = None,
    application_status: Annotated[list[str] | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> UpcomingDeadlinesSummaryOut:
    """Return dashboard upcoming deadline rollup and nearest items."""
    return service.get_upcoming_deadlines_summary(
        db,
        user_id=user.id,
        days=days,
        categories=category,
        application_statuses=application_status,
        limit=limit,
    )


@router.get("/calendar", response_model=CalendarResponseOut)
def read_my_calendar(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    month: Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}$")] = None,
    category: Annotated[list[str] | None, Query()] = None,
    application_status: Annotated[list[str] | None, Query()] = None,
) -> CalendarResponseOut:
    """Return calendar deadlines grouped according to DEC-004 date semantics."""
    return service.get_calendar_view(
        db,
        user_id=user.id,
        month=month,
        categories=category,
        application_statuses=application_status,
    )


@router.get("/reminders", response_model=ReminderListOut)
def read_my_reminders(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    status_filter: Annotated[ReminderStatusLiteral | None, Query(alias="status")] = None,
    opportunity_id: Annotated[UUID | None, Query()] = None,
    kind: Annotated[ReminderKindLiteral | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ReminderListOut:
    """List scheduled and historical reminders with channel delivery status."""
    return service.list_my_reminders(
        db,
        user_id=user.id,
        status_filter=status_filter,
        opportunity_id=opportunity_id,
        kind=kind,
        limit=limit,
        offset=offset,
    )


def _enforce_reminder_write_limit(settings: Settings, user_id: UUID) -> None:
    enforce_rate_limit(
        settings,
        scope="reminders_write",
        subject_id=f"user:{user_id}",
        max_requests=settings.rate_limit_reminders_write_max_requests,
        window_seconds=settings.rate_limit_reminders_write_window_seconds,
        message="Too many reminder modifications.",
    )


@router.post("/reminders", response_model=ReminderOut, status_code=status.HTTP_201_CREATED)
def create_my_reminder(
    payload: ReminderCreateIn,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ReminderOut:
    """Create a custom reminder for an eligible active opportunity."""
    _enforce_reminder_write_limit(settings, user.id)
    return service.create_custom_reminder(db, user_id=user.id, payload=payload)


@router.get("/reminders/preferences", response_model=ReminderPreferencesOut)
def read_reminder_preferences(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ReminderPreferencesOut:
    """Return current global, channel, source-scope, offset, and timezone preferences."""
    return service.get_reminder_preferences(db, user_id=user.id)


@router.patch("/reminders/preferences", response_model=ReminderPreferencesOut)
def patch_reminder_preferences(
    payload: ReminderPreferencesPatch,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ReminderPreferencesOut:
    """Update reminder preferences server-side and reconcile user schedules."""
    _enforce_reminder_write_limit(settings, user.id)
    return service.update_reminder_preferences(db, user_id=user.id, payload=payload)


@router.post("/reminders/reconcile", response_model=ReminderReconcileSummaryOut)
def reconcile_my_reminders(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ReminderReconcileSummaryOut:
    """Reconcile all saved and tracked opportunity reminders for the authenticated user."""
    _enforce_reminder_write_limit(settings, user.id)
    summary = service.reconcile_reminders_for_user(
        db,
        user_id=user.id,
        reason="Manual user reconciliation",
    )
    db.commit()
    return summary


@router.post("/reminders/{reminder_id}/cancel", response_model=ReminderOut)
def cancel_my_reminder(
    reminder_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    payload: Annotated[ReminderCancelIn | None, Body()] = None,
) -> ReminderOut:
    """Cancel an eligible scheduled reminder belonging to the authenticated user."""
    _enforce_reminder_write_limit(settings, user.id)
    return service.cancel_my_reminder(
        db,
        user_id=user.id,
        reminder_id=reminder_id,
        reason=payload.reason if payload is not None else None,
    )


@router.delete("/reminders/{reminder_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_my_reminder(
    reminder_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> Response:
    """Cancel/delete a scheduled reminder cleanly."""
    _enforce_reminder_write_limit(settings, user.id)
    service.cancel_my_reminder(
        db,
        user_id=user.id,
        reminder_id=reminder_id,
        reason="Cancelled by user",
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
