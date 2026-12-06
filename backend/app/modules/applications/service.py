"""Service layer for student application tracker, status history, and dashboard summary."""

from __future__ import annotations

from datetime import datetime
from typing import Any, cast
from uuid import UUID

from fastapi import status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError, BadRequestError, ConflictError, NotFoundError
from app.core.pagination import decode_cursor, encode_cursor
from app.core.time import utcnow
from app.modules.applications import repository
from app.modules.applications.models import Application
from app.modules.applications.schemas import (
    ACTIVE_APPLICATION_STATUS_VALUES,
    APPLICATION_STATUS_VALUES,
    ApplicationBriefOut,
    ApplicationCreateIn,
    ApplicationDetailOut,
    ApplicationOpportunitySnippetOut,
    ApplicationOut,
    ApplicationPageOut,
    ApplicationSortLiteral,
    ApplicationStatusHistoryOut,
    ApplicationStatusLiteral,
    ApplicationUpdateIn,
    TrackerSummaryOut,
)
from app.modules.matching import service as matching_service
from app.modules.matching.models import UserOpportunityMatch
from app.modules.opportunities import presenters as opp_presenters
from app.modules.opportunities.models import Opportunity
from app.modules.opportunities.schemas import (
    OpportunityCategoryOut,
    VerificationStatusLiteral,
    WorkModeLiteral,
)
from app.modules.reminders import service as reminders_service

_VALID_STATUSES = frozenset(APPLICATION_STATUS_VALUES)
_AUTO_APPLIED_AT_STATUSES = frozenset({"applied", "shortlisted", "interviewing", "selected"})


def _serialize_application_out(
    app_row: Application,
    opp_row: Opportunity,
    match_row: UserOpportunityMatch | None,
    *,
    now: datetime,
    current_profile_version: int,
) -> ApplicationOut:
    days_remaining, is_expired = opp_presenters.compute_days_remaining(opp_row.deadline_at, now)
    if opp_row.verification_status == "expired":
        is_expired = True

    snippet = ApplicationOpportunitySnippetOut(
        id=opp_row.id,
        title=opp_row.title,
        organization=opp_row.organization,
        category=OpportunityCategoryOut.model_validate(opp_row.category),
        deadline_at=opp_row.deadline_at,
        deadline_has_time=opp_row.deadline_has_time,
        days_remaining=days_remaining,
        is_expired=is_expired,
        is_rolling=opp_row.is_rolling,
        location=opp_row.location,
        work_mode=cast(WorkModeLiteral | None, opp_row.work_mode),
        verification_status=cast(VerificationStatusLiteral, opp_row.verification_status),
        application_url=opp_row.application_url,
    )
    match_summary = opp_presenters.build_match_summary(
        opp_row, match_row, current_profile_version=current_profile_version
    )
    return ApplicationOut(
        id=app_row.id,
        opportunity_id=app_row.opportunity_id,
        status=cast(ApplicationStatusLiteral, app_row.status),
        applied_at=app_row.applied_at,
        notes=app_row.notes,
        application_url=app_row.application_url,
        effective_application_url=app_row.application_url or opp_row.application_url,
        created_at=app_row.created_at,
        updated_at=app_row.updated_at,
        opportunity=snippet,
        match=match_summary,
    )


def create_application(
    db: Session,
    *,
    user_id: UUID,
    payload: ApplicationCreateIn,
) -> ApplicationDetailOut:
    """Create a tracked application and its initial chronological history row atomically."""
    now = utcnow()
    opp = repository.get_trackable_opportunity(
        db,
        opportunity_id=payload.opportunity_id,
        now=now,
    )
    if opp is None:
        raise NotFoundError("Opportunity not found")

    effective_applied_at = payload.applied_at
    if payload.status in _AUTO_APPLIED_AT_STATUSES and effective_applied_at is None:
        effective_applied_at = now

    try:
        created = repository.add_application_and_initial_history(
            db,
            user_id=user_id,
            opportunity_id=payload.opportunity_id,
            status_value=payload.status,
            applied_at=effective_applied_at,
            notes=payload.notes,
            application_url=payload.application_url,
            transition_note=payload.transition_note,
            now=now,
        )
        db.flush()
        reminders_service.reconcile_user_opportunity_reminders(
            db,
            user_id=user_id,
            opportunity_id=payload.opportunity_id,
            reason=f"Application created ({payload.status})",
            now=now,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        existing = repository.get_owned_application_by_opportunity(
            db, user_id=user_id, opportunity_id=payload.opportunity_id
        )
        details = {"application_id": str(existing.id)} if existing is not None else None
        raise ConflictError(
            "An application already exists for this opportunity",
            code="conflict",
            details=details,
        ) from exc

    return get_application_detail(db, user_id=user_id, application_id=created.id)


def get_application_detail(
    db: Session,
    *,
    user_id: UUID,
    application_id: UUID,
) -> ApplicationDetailOut:
    """Return owned application details and chronological status transition history."""
    now = utcnow()
    loaded = repository.get_owned_application_with_details(
        db,
        user_id=user_id,
        application_id=application_id,
        for_update=False,
    )
    if loaded is None:
        raise NotFoundError("Application not found")

    app_row, opp_row, match_row = loaded
    history_rows = repository.get_chronological_history(db, application_id=app_row.id)
    profile_version = matching_service.get_user_profile_version(db, user_id=user_id)
    base = _serialize_application_out(
        app_row,
        opp_row,
        match_row,
        now=now,
        current_profile_version=profile_version,
    )
    return ApplicationDetailOut(
        **base.model_dump(),
        history=[ApplicationStatusHistoryOut.model_validate(h) for h in history_rows],
    )


def update_application(
    db: Session,
    *,
    user_id: UUID,
    application_id: UUID,
    payload: ApplicationUpdateIn,
) -> ApplicationDetailOut:
    """Update status, applied_at, notes, or application_url atomically with history tracking."""
    now = utcnow()
    loaded = repository.get_owned_application_with_details(
        db,
        user_id=user_id,
        application_id=application_id,
        for_update=True,
    )
    if loaded is None:
        raise NotFoundError("Application not found")

    app_row, _, _ = loaded
    fields_set = payload.model_fields_set
    mutated = False

    status_changed = False
    old_status = app_row.status
    if "status" in fields_set and payload.status is not None and payload.status != old_status:
        new_status = payload.status
        app_row.status = new_status
        status_changed = True
        mutated = True
        if new_status in _AUTO_APPLIED_AT_STATUSES and "applied_at" not in fields_set:
            if app_row.applied_at is None:
                app_row.applied_at = now
        repository.add_status_history_entry(
            db,
            application_id=app_row.id,
            actor_user_id=user_id,
            from_status=old_status,
            to_status=new_status,
            note=payload.transition_note,
            changed_at=now,
        )

    if "applied_at" in fields_set and app_row.applied_at != payload.applied_at:
        app_row.applied_at = payload.applied_at
        mutated = True

    if "notes" in fields_set and app_row.notes != payload.notes:
        app_row.notes = payload.notes
        mutated = True

    if "application_url" in fields_set and app_row.application_url != payload.application_url:
        app_row.application_url = payload.application_url
        mutated = True

    if mutated:
        app_row.updated_at = now
        db.flush()
        if status_changed:
            reminders_service.reconcile_user_opportunity_reminders(
                db,
                user_id=user_id,
                opportunity_id=app_row.opportunity_id,
                reason=f"Application status changed to {app_row.status}",
                now=now,
            )
        db.commit()
    else:
        db.rollback()

    return get_application_detail(db, user_id=user_id, application_id=application_id)


def delete_application(
    db: Session,
    *,
    user_id: UUID,
    application_id: UUID,
) -> None:
    """Delete an owned application (cascades status history via schema FK)."""
    existing = repository.get_owned_application_with_details(
        db,
        user_id=user_id,
        application_id=application_id,
        for_update=True,
    )
    if existing is None:
        db.rollback()
        raise NotFoundError("Application not found")
    opp_id = existing[0].opportunity_id
    deleted = repository.delete_owned_application(
        db, user_id=user_id, application_id=application_id
    )
    if not deleted:
        db.rollback()
        raise NotFoundError("Application not found")
    db.flush()
    reminders_service.reconcile_user_opportunity_reminders(
        db,
        user_id=user_id,
        opportunity_id=opp_id,
        reason="Application deleted",
    )
    db.commit()


def get_application_brief_for_user_opportunity(
    db: Session,
    *,
    user_id: UUID,
    opportunity_id: UUID,
) -> ApplicationBriefOut | None:
    """Return owned application ID and status for an opportunity, or None."""
    row = repository.get_owned_application_by_opportunity(
        db, user_id=user_id, opportunity_id=opportunity_id
    )
    if row is None:
        return None
    return ApplicationBriefOut(
        id=row.id,
        status=cast(ApplicationStatusLiteral, row.status),
    )


def get_application_briefs_for_user_opportunities(
    db: Session,
    *,
    user_id: UUID,
    opportunity_ids: list[UUID],
) -> dict[UUID, ApplicationBriefOut]:
    """Batch-fetch owned ApplicationBriefOut summaries keyed by opportunity_id."""
    raw_map = repository.get_owned_applications_map_for_opportunities(
        db,
        user_id=user_id,
        opportunity_ids=opportunity_ids,
    )
    return {
        opp_id: ApplicationBriefOut(
            id=app_id,
            status=cast(ApplicationStatusLiteral, status_val),
        )
        for opp_id, (app_id, status_val) in raw_map.items()
    }


def _validate_and_decode_app_cursor(
    cursor: str | None,
    *,
    sort: str,
    secret: str,
) -> dict[str, Any] | None:
    if cursor is None:
        return None
    data = decode_cursor(cursor, secret)
    if data.get("sort") != sort:
        raise BadRequestError("Cursor does not match current sort parameter", code="bad_request")
    try:
        UUID(str(data["id"]))
        if sort == "deadline":
            is_null = data.get("is_null")
            if not isinstance(is_null, bool):
                raise ValueError("is_null must be boolean")
            if not is_null:
                datetime.fromisoformat(str(data["deadline_at"]))
        elif sort == "applied_at":
            is_null = data.get("is_null")
            if not isinstance(is_null, bool):
                raise ValueError("is_null must be boolean")
            if not is_null:
                datetime.fromisoformat(str(data["applied_at"]))
        else:
            datetime.fromisoformat(str(data["updated_at"]))
    except Exception as exc:
        raise BadRequestError("Invalid pagination cursor contents", code="bad_request") from exc
    return data


def _build_app_cursor(
    app_row: Application,
    opp_row: Opportunity,
    *,
    sort: str,
    secret: str,
) -> str:
    if sort == "deadline":
        payload: dict[str, Any] = {
            "sort": "deadline",
            "is_null": opp_row.deadline_at is None,
            "deadline_at": opp_row.deadline_at.isoformat() if opp_row.deadline_at else None,
            "id": str(app_row.id),
        }
    elif sort == "applied_at":
        payload = {
            "sort": "applied_at",
            "is_null": app_row.applied_at is None,
            "applied_at": app_row.applied_at.isoformat() if app_row.applied_at else None,
            "id": str(app_row.id),
        }
    else:
        payload = {
            "sort": "updated_at",
            "updated_at": app_row.updated_at.isoformat(),
            "id": str(app_row.id),
        }
    return encode_cursor(payload, secret)


def list_applications(
    db: Session,
    *,
    settings: Settings,
    user_id: UUID,
    statuses: list[str] | None = None,
    categories: list[str] | None = None,
    q: str | None = None,
    sort: ApplicationSortLiteral = "updated_at",
    limit: int = 20,
    cursor: str | None = None,
) -> ApplicationPageOut:
    """List paginated tracked applications for user_id with filters and sorting."""
    now = utcnow()
    cleaned_statuses = [item.strip().lower() for item in (statuses or []) if item.strip()]
    invalid_statuses = [s for s in cleaned_statuses if s not in _VALID_STATUSES]
    if invalid_statuses:
        raise AppError(
            "Invalid application status filter value",
            code="validation_error",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            details=[
                {"field": "status", "issue": f"unsupported value: {val}"}
                for val in invalid_statuses
            ],
        )

    cleaned_q = " ".join(q.split()) if q and q.strip() else None
    cursor_data = _validate_and_decode_app_cursor(
        cursor,
        sort=sort,
        secret=settings.cursor_signing_secret,
    )

    query = repository.ApplicationListQuery(
        user_id=user_id,
        statuses=list(dict.fromkeys(cleaned_statuses)),
        category_slugs=[c.strip().lower() for c in (categories or []) if c.strip()],
        q=cleaned_q,
        sort=sort,
        limit=limit,
        cursor_data=cursor_data,
    )

    profile_version = matching_service.get_user_profile_version(db, user_id=user_id)
    rows, has_more = repository.list_owned_applications(db, query=query)
    next_cursor = (
        _build_app_cursor(
            rows[-1][0],
            rows[-1][1],
            sort=sort,
            secret=settings.cursor_signing_secret,
        )
        if has_more and rows
        else None
    )
    items = [
        _serialize_application_out(
            app_row,
            opp_row,
            match_row,
            now=now,
            current_profile_version=profile_version,
        )
        for app_row, opp_row, match_row in rows
    ]
    return ApplicationPageOut(items=items, next_cursor=next_cursor)


def get_tracker_summary(db: Session, *, user_id: UUID) -> TrackerSummaryOut:
    """Return compact dashboard summary of saved count and tracked applications."""
    from app.modules.saved import service as saved_service

    now = utcnow()
    saved_count = saved_service.count_saved_opportunities_for_user(db, user_id=user_id)
    counts = repository.get_status_counts(db, user_id=user_id)
    active_count = sum(counts.get(st, 0) for st in ACTIVE_APPLICATION_STATUS_VALUES)
    total_count = sum(counts.values())

    profile_version = matching_service.get_user_profile_version(db, user_id=user_id)
    upcoming_rows = repository.list_upcoming_tracked_deadlines(db, user_id=user_id, now=now)
    recent_rows = repository.list_recently_updated_applications(db, user_id=user_id)

    return TrackerSummaryOut(
        saved_count=saved_count,
        active_applications_count=active_count,
        total_applications_count=total_count,
        counts_by_status=counts,
        upcoming_deadlines=[
            _serialize_application_out(a, o, m, now=now, current_profile_version=profile_version)
            for a, o, m in upcoming_rows
        ],
        recently_updated=[
            _serialize_application_out(a, o, m, now=now, current_profile_version=profile_version)
            for a, o, m in recent_rows
        ],
    )
