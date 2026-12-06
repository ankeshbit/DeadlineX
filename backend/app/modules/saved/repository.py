"""PostgreSQL queries for student saved opportunities scoped strictly by user_id."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Select, and_, delete, exists, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.sql.elements import ColumnElement

from app.modules.catalog.models import Category
from app.modules.matching.models import UserOpportunityMatch
from app.modules.opportunities.models import Opportunity, OpportunityReport, OpportunitySkill
from app.modules.saved.models import SavedOpportunity


@dataclass(frozen=True, slots=True)
class SavedFeedQuery:
    """Validated query parameters for listing saved opportunities."""

    user_id: UUID
    q: str | None
    category_slugs: list[str]
    deadline_from: datetime | None
    deadline_to: datetime | None
    no_deadline: bool
    sort: str
    limit: int
    cursor_data: dict[str, Any] | None


def _open_scam_report_exists() -> ColumnElement[bool]:
    return exists(
        select(OpportunityReport.id).where(
            OpportunityReport.opportunity_id == Opportunity.id,
            OpportunityReport.status == "open",
            OpportunityReport.reason == "scam",
        )
    )


def active_saveable_opportunity_filter(now: datetime) -> ColumnElement[bool]:
    """Allow bookmarking only active, verified/non-scam reported, non-archived, unexpired items."""
    return and_(
        Opportunity.archived_at.is_(None),
        or_(Opportunity.deadline_at.is_(None), Opportunity.deadline_at > now),
        or_(
            Opportunity.verification_status == "verified",
            and_(
                Opportunity.verification_status == "reported",
                ~_open_scam_report_exists(),
            ),
        ),
    )


def saved_list_visibility_filter() -> ColumnElement[bool]:
    """Hide archived, pending, rejected, and open scam-reported opportunities from saved lists."""
    return and_(
        Opportunity.archived_at.is_(None),
        or_(
            Opportunity.verification_status.in_(("verified", "expired")),
            and_(
                Opportunity.verification_status == "reported",
                ~_open_scam_report_exists(),
            ),
        ),
    )


def get_saveable_opportunity(
    db: Session, *, opportunity_id: UUID, now: datetime
) -> Opportunity | None:
    """Return opportunity only if it satisfies active public lifecycle visibility rules."""
    return db.scalar(
        select(Opportunity).where(
            Opportunity.id == opportunity_id,
            active_saveable_opportunity_filter(now),
        )
    )


def upsert_saved_opportunity(
    db: Session,
    *,
    user_id: UUID,
    opportunity_id: UUID,
    now: datetime,
) -> SavedOpportunity:
    """Insert saved opportunity idempotently without duplicate rows or application records."""
    stmt = (
        pg_insert(SavedOpportunity)
        .values(
            user_id=user_id,
            opportunity_id=opportunity_id,
            created_at=now,
        )
        .on_conflict_do_nothing(index_elements=["user_id", "opportunity_id"])
        .returning(SavedOpportunity)
    )
    inserted = db.scalars(stmt).first()
    if inserted is not None:
        return inserted

    existing = db.scalar(
        select(SavedOpportunity).where(
            SavedOpportunity.user_id == user_id,
            SavedOpportunity.opportunity_id == opportunity_id,
        )
    )
    assert existing is not None
    return existing


def delete_saved_opportunity(db: Session, *, user_id: UUID, opportunity_id: UUID) -> bool:
    """Delete an owned saved opportunity row strictly scoped to user_id."""
    deleted_id = db.scalar(
        delete(SavedOpportunity)
        .where(
            SavedOpportunity.user_id == user_id,
            SavedOpportunity.opportunity_id == opportunity_id,
        )
        .returning(SavedOpportunity.id)
    )
    return deleted_id is not None


def get_saved_opportunity_ids_map(
    db: Session,
    *,
    user_id: UUID,
    opportunity_ids: list[UUID],
) -> set[UUID]:
    """Return the subset of opportunity_ids currently bookmarked by user_id."""
    if not opportunity_ids:
        return set()
    rows = db.scalars(
        select(SavedOpportunity.opportunity_id).where(
            SavedOpportunity.user_id == user_id,
            SavedOpportunity.opportunity_id.in_(opportunity_ids),
        )
    ).all()
    return set(rows)


def count_saved_opportunities(db: Session, *, user_id: UUID) -> int:
    """Count visible non-archived saved opportunities for user_id."""
    stmt = (
        select(func.count(SavedOpportunity.id))
        .join(Opportunity, Opportunity.id == SavedOpportunity.opportunity_id)
        .where(
            SavedOpportunity.user_id == user_id,
            saved_list_visibility_filter(),
        )
    )
    return int(db.scalar(stmt) or 0)


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _apply_saved_filters(
    stmt: Select[Any],
    *,
    query: SavedFeedQuery,
) -> Select[Any]:
    conditions: list[ColumnElement[bool]] = [
        SavedOpportunity.user_id == query.user_id,
        saved_list_visibility_filter(),
    ]

    if query.q:
        like_pat = f"%{_escape_like(query.q)}%"
        conditions.append(
            or_(
                Opportunity.title.ilike(like_pat, escape="\\"),
                Opportunity.organization.ilike(like_pat, escape="\\"),
            )
        )

    if query.category_slugs:
        conditions.append(
            Opportunity.category_id.in_(
                select(Category.id).where(
                    Category.is_active.is_(True),
                    Category.slug.in_(query.category_slugs),
                )
            )
        )

    if query.no_deadline:
        conditions.append(Opportunity.deadline_at.is_(None))
    else:
        if query.deadline_from is not None:
            conditions.append(Opportunity.deadline_at.is_not(None))
            conditions.append(Opportunity.deadline_at >= query.deadline_from)
        if query.deadline_to is not None:
            conditions.append(Opportunity.deadline_at.is_not(None))
            conditions.append(Opportunity.deadline_at <= query.deadline_to)

    return stmt.where(*conditions)


def list_saved_opportunities(
    db: Session,
    *,
    query: SavedFeedQuery,
) -> tuple[list[tuple[SavedOpportunity, Opportunity, UserOpportunityMatch | None]], bool]:
    """List paginated saved opportunities for user_id with optional match summary."""
    stmt = (
        select(SavedOpportunity, Opportunity, UserOpportunityMatch)
        .join(Opportunity, Opportunity.id == SavedOpportunity.opportunity_id)
        .outerjoin(
            UserOpportunityMatch,
            and_(
                UserOpportunityMatch.opportunity_id == Opportunity.id,
                UserOpportunityMatch.user_id == query.user_id,
            ),
        )
        .options(
            selectinload(Opportunity.category),
            selectinload(Opportunity.opportunity_skills).selectinload(OpportunitySkill.skill),
        )
    )
    stmt = _apply_saved_filters(stmt, query=query)

    if query.sort == "deadline":
        if query.cursor_data is not None:
            is_null = bool(query.cursor_data["is_null"])
            cursor_saved_id = UUID(str(query.cursor_data["saved_id"]))
            if is_null:
                stmt = stmt.where(
                    Opportunity.deadline_at.is_(None),
                    SavedOpportunity.id > cursor_saved_id,
                )
            else:
                c_deadline = datetime.fromisoformat(str(query.cursor_data["deadline_at"]))
                stmt = stmt.where(
                    or_(
                        Opportunity.deadline_at.is_(None),
                        Opportunity.deadline_at > c_deadline,
                        and_(
                            Opportunity.deadline_at == c_deadline,
                            SavedOpportunity.id > cursor_saved_id,
                        ),
                    )
                )
        stmt = stmt.order_by(
            Opportunity.deadline_at.is_(None).asc(),
            Opportunity.deadline_at.asc(),
            SavedOpportunity.id.asc(),
        )
    else:
        if query.cursor_data is not None:
            c_created = datetime.fromisoformat(str(query.cursor_data["saved_at"]))
            cursor_saved_id = UUID(str(query.cursor_data["saved_id"]))
            stmt = stmt.where(
                or_(
                    SavedOpportunity.created_at < c_created,
                    and_(
                        SavedOpportunity.created_at == c_created,
                        SavedOpportunity.id < cursor_saved_id,
                    ),
                )
            )
        stmt = stmt.order_by(SavedOpportunity.created_at.desc(), SavedOpportunity.id.desc())

    rows = [(s, o, m) for s, o, m in db.execute(stmt.limit(query.limit + 1)).all()]
    has_more = len(rows) > query.limit
    return rows[: query.limit], has_more
