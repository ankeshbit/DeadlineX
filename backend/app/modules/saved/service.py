"""Business logic for student saved opportunities (bookmarks)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from fastapi import status
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError, BadRequestError, NotFoundError
from app.core.pagination import decode_cursor, encode_cursor
from app.core.time import utcnow
from app.modules.applications import service as applications_service
from app.modules.matching import service as matching_service
from app.modules.opportunities import presenters as opp_presenters
from app.modules.reminders import service as reminders_service
from app.modules.saved import repository
from app.modules.saved.models import SavedOpportunity
from app.modules.saved.schemas import (
    SavedOpportunityItemOut,
    SavedOpportunityPageOut,
    SavedSortLiteral,
    SavedStatusOut,
)


def save_opportunity(
    db: Session,
    *,
    user_id: UUID,
    opportunity_id: UUID,
) -> SavedStatusOut:
    """Bookmark an active visible opportunity idempotently for user_id."""
    now = utcnow()
    opp = repository.get_saveable_opportunity(db, opportunity_id=opportunity_id, now=now)
    if opp is None:
        raise NotFoundError("Opportunity not found")

    saved_row = repository.upsert_saved_opportunity(
        db,
        user_id=user_id,
        opportunity_id=opportunity_id,
        now=now,
    )
    db.flush()
    reminders_service.reconcile_user_opportunity_reminders(
        db,
        user_id=user_id,
        opportunity_id=opportunity_id,
        reason="Opportunity saved",
        now=now,
    )
    db.commit()
    return SavedStatusOut(
        opportunity_id=opportunity_id,
        saved=True,
        saved_at=saved_row.created_at,
    )


def unsave_opportunity(
    db: Session,
    *,
    user_id: UUID,
    opportunity_id: UUID,
) -> None:
    """Remove an owned saved bookmark idempotently without affecting applications."""
    now = utcnow()
    repository.delete_saved_opportunity(db, user_id=user_id, opportunity_id=opportunity_id)
    db.flush()
    reminders_service.reconcile_user_opportunity_reminders(
        db,
        user_id=user_id,
        opportunity_id=opportunity_id,
        reason="Opportunity unsaved",
        now=now,
    )
    db.commit()


def get_saved_ids_for_user(
    db: Session,
    *,
    user_id: UUID,
    opportunity_ids: list[UUID],
) -> set[UUID]:
    """Service helper returning saved opportunity IDs owned by user_id."""
    return repository.get_saved_opportunity_ids_map(
        db, user_id=user_id, opportunity_ids=opportunity_ids
    )


def count_saved_opportunities_for_user(db: Session, *, user_id: UUID) -> int:
    """Return total visible saved opportunities count strictly scoped to user_id."""
    return repository.count_saved_opportunities(db, user_id=user_id)


def _validate_and_decode_saved_cursor(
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
        UUID(str(data["saved_id"]))
        if sort == "deadline":
            is_null = data.get("is_null")
            if not isinstance(is_null, bool):
                raise ValueError("is_null must be boolean")
            if not is_null:
                datetime.fromisoformat(str(data["deadline_at"]))
        else:
            datetime.fromisoformat(str(data["saved_at"]))
    except Exception as exc:
        raise BadRequestError("Invalid pagination cursor contents", code="bad_request") from exc
    return data


def _build_saved_cursor(
    saved: SavedOpportunity,
    *,
    deadline_at: datetime | None,
    sort: str,
    secret: str,
) -> str:
    if sort == "deadline":
        payload: dict[str, Any] = {
            "sort": "deadline",
            "is_null": deadline_at is None,
            "deadline_at": deadline_at.isoformat() if deadline_at else None,
            "saved_id": str(saved.id),
        }
    else:
        payload = {
            "sort": "saved_at",
            "saved_at": saved.created_at.isoformat(),
            "saved_id": str(saved.id),
        }
    return encode_cursor(payload, secret)


def list_saved_opportunities(
    db: Session,
    *,
    settings: Settings,
    user_id: UUID,
    q: str | None = None,
    categories: list[str] | None = None,
    deadline_from: str | None = None,
    deadline_to: str | None = None,
    deadline_within_days: int | None = None,
    no_deadline: bool = False,
    sort: SavedSortLiteral = "saved_at",
    limit: int = 20,
    cursor: str | None = None,
) -> SavedOpportunityPageOut:
    """List saved opportunities owned by user_id with category, deadline, and cursor pagination."""
    now = utcnow()
    cleaned_q = " ".join(q.split()) if q and q.strip() else None

    parsed_from = opp_presenters.parse_filter_boundary(
        deadline_from, end_of_day=False, field_name="deadline_from"
    )
    parsed_to = opp_presenters.parse_filter_boundary(
        deadline_to, end_of_day=True, field_name="deadline_to"
    )
    if deadline_within_days is not None:
        if no_deadline:
            raise AppError(
                "Cannot combine no_deadline=true with deadline_within_days",
                code="validation_error",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                details=[{"field": "deadline_within_days", "issue": "conflicts with no_deadline"}],
            )
        parsed_from = max(parsed_from, now) if parsed_from is not None else now
        within_to = now + timedelta(days=deadline_within_days)
        parsed_to = min(parsed_to, within_to) if parsed_to is not None else within_to

    if no_deadline and (parsed_from is not None or parsed_to is not None):
        raise AppError(
            "Cannot combine no_deadline=true with deadline_from/deadline_to",
            code="validation_error",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            details=[{"field": "no_deadline", "issue": "conflicts with date range filters"}],
        )

    if parsed_from is not None and parsed_to is not None and parsed_from > parsed_to:
        raise AppError(
            "deadline_from must be less than or equal to deadline_to",
            code="validation_error",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            details=[{"field": "deadline_from", "issue": "must be <= deadline_to"}],
        )

    cursor_data = _validate_and_decode_saved_cursor(
        cursor, sort=sort, secret=settings.cursor_signing_secret
    )

    feed_query = repository.SavedFeedQuery(
        user_id=user_id,
        q=cleaned_q,
        category_slugs=[c.strip().lower() for c in (categories or []) if c.strip()],
        deadline_from=parsed_from,
        deadline_to=parsed_to,
        no_deadline=no_deadline,
        sort=sort,
        limit=limit,
        cursor_data=cursor_data,
    )

    current_profile_version = matching_service.get_user_profile_version(db, user_id=user_id)
    rows, has_more = repository.list_saved_opportunities(db, query=feed_query)
    application_briefs = (
        applications_service.get_application_briefs_for_user_opportunities(
            db,
            user_id=user_id,
            opportunity_ids=[opp_row.id for _, opp_row, _ in rows],
        )
        if rows
        else {}
    )
    next_cursor = (
        _build_saved_cursor(
            rows[-1][0],
            deadline_at=rows[-1][1].deadline_at,
            sort=sort,
            secret=settings.cursor_signing_secret,
        )
        if has_more and rows
        else None
    )

    items = [
        SavedOpportunityItemOut(
            saved_id=saved_row.id,
            saved_at=saved_row.created_at,
            opportunity=opp_presenters.build_opportunity_card_out(
                opp_row,
                now=now,
                match=match_row,
                current_profile_version=current_profile_version,
                is_saved=True,
                my_application_id=(
                    application_briefs[opp_row.id].id if opp_row.id in application_briefs else None
                ),
                my_application_status=(
                    application_briefs[opp_row.id].status
                    if opp_row.id in application_briefs
                    else None
                ),
            ),
        )
        for saved_row, opp_row, match_row in rows
    ]
    return SavedOpportunityPageOut(items=items, next_cursor=next_cursor)
