"""PostgreSQL queries for student applications and status history scoped by user_id."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Select, and_, delete, exists, func, or_, select
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.sql.elements import ColumnElement

from app.modules.applications.models import Application, ApplicationStatusHistory
from app.modules.applications.schemas import ACTIVE_APPLICATION_STATUS_VALUES
from app.modules.catalog.models import Category
from app.modules.matching.models import UserOpportunityMatch
from app.modules.opportunities.models import Opportunity, OpportunityReport


@dataclass(frozen=True, slots=True)
class ApplicationListQuery:
    """Validated query parameters for GET /v1/me/applications."""

    user_id: UUID
    statuses: list[str]
    category_slugs: list[str]
    q: str | None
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


def active_trackable_opportunity_filter(now: datetime) -> ColumnElement[bool]:
    """Allow creating tracker records only for active public opportunities."""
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


def get_trackable_opportunity(
    db: Session,
    *,
    opportunity_id: UUID,
    now: datetime,
) -> Opportunity | None:
    """Fetch an active visible opportunity eligible for new application tracking."""
    return db.scalar(
        select(Opportunity)
        .options(selectinload(Opportunity.category))
        .where(
            Opportunity.id == opportunity_id,
            active_trackable_opportunity_filter(now),
        )
    )


def add_application_and_initial_history(
    db: Session,
    *,
    user_id: UUID,
    opportunity_id: UUID,
    status_value: str,
    applied_at: datetime | None,
    notes: str | None,
    application_url: str | None,
    transition_note: str | None,
    now: datetime,
) -> Application:
    """Insert Application and initial ApplicationStatusHistory atomically inside caller tx."""
    app_row = Application(
        user_id=user_id,
        opportunity_id=opportunity_id,
        status=status_value,
        applied_at=applied_at,
        notes=notes,
        application_url=application_url,
        created_at=now,
        updated_at=now,
    )
    db.add(app_row)
    db.flush()

    history_row = ApplicationStatusHistory(
        application_id=app_row.id,
        actor_user_id=user_id,
        from_status=None,
        to_status=status_value,
        note=transition_note,
        changed_at=now,
        created_at=now,
    )
    db.add(history_row)
    db.flush()
    return app_row


def add_status_history_entry(
    db: Session,
    *,
    application_id: UUID,
    actor_user_id: UUID,
    from_status: str,
    to_status: str,
    note: str | None,
    changed_at: datetime,
) -> ApplicationStatusHistory:
    """Append a real status transition record to application_status_history."""
    entry = ApplicationStatusHistory(
        application_id=application_id,
        actor_user_id=actor_user_id,
        from_status=from_status,
        to_status=to_status,
        note=note,
        changed_at=changed_at,
        created_at=changed_at,
    )
    db.add(entry)
    db.flush()
    return entry


def get_owned_application_with_details(
    db: Session,
    *,
    user_id: UUID,
    application_id: UUID,
    for_update: bool = False,
) -> tuple[Application, Opportunity, UserOpportunityMatch | None] | None:
    """Fetch a single owned Application joined with Opportunity and Match, strictly by user_id."""
    stmt = (
        select(Application, Opportunity, UserOpportunityMatch)
        .join(Opportunity, Opportunity.id == Application.opportunity_id)
        .outerjoin(
            UserOpportunityMatch,
            and_(
                UserOpportunityMatch.opportunity_id == Opportunity.id,
                UserOpportunityMatch.user_id == user_id,
            ),
        )
        .options(
            selectinload(Opportunity.category),
            selectinload(Application.history),
        )
        .where(
            Application.id == application_id,
            Application.user_id == user_id,
        )
    )
    if for_update:
        stmt = stmt.with_for_update(of=Application).execution_options(populate_existing=True)

    row = db.execute(stmt).first()
    if row is None:
        return None
    return row[0], row[1], row[2]


def get_owned_application_by_opportunity(
    db: Session,
    *,
    user_id: UUID,
    opportunity_id: UUID,
) -> Application | None:
    """Return owned Application for opportunity_id if tracked by user_id."""
    return db.scalar(
        select(Application).where(
            Application.user_id == user_id,
            Application.opportunity_id == opportunity_id,
        )
    )


def get_owned_applications_map_for_opportunities(
    db: Session,
    *,
    user_id: UUID,
    opportunity_ids: list[UUID],
) -> dict[UUID, tuple[UUID, str]]:
    """Batch-fetch owned application (id, status) pairs keyed by opportunity_id."""
    if not opportunity_ids:
        return {}
    stmt = select(Application.opportunity_id, Application.id, Application.status).where(
        Application.user_id == user_id,
        Application.opportunity_id.in_(opportunity_ids),
    )
    rows = db.execute(stmt).all()
    return {opp_id: (app_id, status_val) for opp_id, app_id, status_val in rows}


def get_chronological_history(
    db: Session,
    *,
    application_id: UUID,
) -> list[ApplicationStatusHistory]:
    """Fetch chronological status transition history for an owned application."""
    stmt = (
        select(ApplicationStatusHistory)
        .where(ApplicationStatusHistory.application_id == application_id)
        .order_by(
            ApplicationStatusHistory.changed_at.asc(),
            ApplicationStatusHistory.created_at.asc(),
            ApplicationStatusHistory.id.asc(),
        )
    )
    return list(db.scalars(stmt).all())


def delete_owned_application(
    db: Session,
    *,
    user_id: UUID,
    application_id: UUID,
) -> bool:
    """Delete an Application strictly scoped to user_id; history cascades in Postgres."""
    deleted_id = db.scalar(
        delete(Application)
        .where(
            Application.id == application_id,
            Application.user_id == user_id,
        )
        .returning(Application.id)
    )
    return deleted_id is not None


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _apply_list_filters(
    stmt: Select[Any],
    *,
    query: ApplicationListQuery,
) -> Select[Any]:
    conditions: list[ColumnElement[bool]] = [Application.user_id == query.user_id]

    if query.statuses:
        conditions.append(Application.status.in_(query.statuses))

    if query.category_slugs:
        conditions.append(
            Opportunity.category_id.in_(
                select(Category.id).where(
                    Category.is_active.is_(True),
                    Category.slug.in_(query.category_slugs),
                )
            )
        )

    if query.q:
        like_pat = f"%{_escape_like(query.q)}%"
        conditions.append(
            or_(
                Opportunity.title.ilike(like_pat, escape="\\"),
                Opportunity.organization.ilike(like_pat, escape="\\"),
                Application.notes.ilike(like_pat, escape="\\"),
            )
        )

    return stmt.where(*conditions)


def list_owned_applications(
    db: Session,
    *,
    query: ApplicationListQuery,
) -> tuple[list[tuple[Application, Opportunity, UserOpportunityMatch | None]], bool]:
    """List paginated tracked applications for user_id with filtering and signed cursors."""
    stmt = (
        select(Application, Opportunity, UserOpportunityMatch)
        .join(Opportunity, Opportunity.id == Application.opportunity_id)
        .outerjoin(
            UserOpportunityMatch,
            and_(
                UserOpportunityMatch.opportunity_id == Opportunity.id,
                UserOpportunityMatch.user_id == query.user_id,
            ),
        )
        .options(selectinload(Opportunity.category))
    )
    stmt = _apply_list_filters(stmt, query=query)

    if query.sort == "deadline":
        if query.cursor_data is not None:
            is_null = bool(query.cursor_data["is_null"])
            cursor_id = UUID(str(query.cursor_data["id"]))
            if is_null:
                stmt = stmt.where(Opportunity.deadline_at.is_(None), Application.id > cursor_id)
            else:
                c_dl = datetime.fromisoformat(str(query.cursor_data["deadline_at"]))
                stmt = stmt.where(
                    or_(
                        Opportunity.deadline_at.is_(None),
                        Opportunity.deadline_at > c_dl,
                        and_(Opportunity.deadline_at == c_dl, Application.id > cursor_id),
                    )
                )
        stmt = stmt.order_by(
            Opportunity.deadline_at.is_(None).asc(),
            Opportunity.deadline_at.asc(),
            Application.id.asc(),
        )
    elif query.sort == "applied_at":
        if query.cursor_data is not None:
            is_null = bool(query.cursor_data["is_null"])
            cursor_id = UUID(str(query.cursor_data["id"]))
            if is_null:
                stmt = stmt.where(Application.applied_at.is_(None), Application.id < cursor_id)
            else:
                c_app_at = datetime.fromisoformat(str(query.cursor_data["applied_at"]))
                stmt = stmt.where(
                    or_(
                        Application.applied_at.is_(None),
                        Application.applied_at < c_app_at,
                        and_(Application.applied_at == c_app_at, Application.id < cursor_id),
                    )
                )
        stmt = stmt.order_by(
            Application.applied_at.is_(None).asc(),
            Application.applied_at.desc(),
            Application.id.desc(),
        )
    else:
        # sort == "updated_at"
        if query.cursor_data is not None:
            c_upd = datetime.fromisoformat(str(query.cursor_data["updated_at"]))
            cursor_id = UUID(str(query.cursor_data["id"]))
            stmt = stmt.where(
                or_(
                    Application.updated_at < c_upd,
                    and_(Application.updated_at == c_upd, Application.id < cursor_id),
                )
            )
        stmt = stmt.order_by(Application.updated_at.desc(), Application.id.desc())

    rows = [(a, o, m) for a, o, m in db.execute(stmt.limit(query.limit + 1)).all()]
    has_more = len(rows) > query.limit
    return rows[: query.limit], has_more


def get_status_counts(db: Session, *, user_id: UUID) -> dict[str, int]:
    """Return tracked application counts grouped by status for user_id."""
    rows = db.execute(
        select(Application.status, func.count(Application.id))
        .where(Application.user_id == user_id)
        .group_by(Application.status)
    ).all()
    return {str(status_key): int(count) for status_key, count in rows}


def list_upcoming_tracked_deadlines(
    db: Session,
    *,
    user_id: UUID,
    now: datetime,
    limit: int = 5,
) -> list[tuple[Application, Opportunity, UserOpportunityMatch | None]]:
    """Return active non-expired tracked applications with nearest upcoming deadlines."""
    stmt = (
        select(Application, Opportunity, UserOpportunityMatch)
        .join(Opportunity, Opportunity.id == Application.opportunity_id)
        .outerjoin(
            UserOpportunityMatch,
            and_(
                UserOpportunityMatch.opportunity_id == Opportunity.id,
                UserOpportunityMatch.user_id == user_id,
            ),
        )
        .options(selectinload(Opportunity.category))
        .where(
            Application.user_id == user_id,
            Application.status.in_(ACTIVE_APPLICATION_STATUS_VALUES),
            Opportunity.archived_at.is_(None),
            Opportunity.deadline_at.is_not(None),
            Opportunity.deadline_at > now,
        )
        .order_by(Opportunity.deadline_at.asc(), Application.id.asc())
        .limit(limit)
    )
    return [(a, o, m) for a, o, m in db.execute(stmt).all()]


def list_recently_updated_applications(
    db: Session,
    *,
    user_id: UUID,
    limit: int = 5,
) -> list[tuple[Application, Opportunity, UserOpportunityMatch | None]]:
    """Return most recently updated tracked applications owned by user_id."""
    stmt = (
        select(Application, Opportunity, UserOpportunityMatch)
        .join(Opportunity, Opportunity.id == Application.opportunity_id)
        .outerjoin(
            UserOpportunityMatch,
            and_(
                UserOpportunityMatch.opportunity_id == Opportunity.id,
                UserOpportunityMatch.user_id == user_id,
            ),
        )
        .options(selectinload(Opportunity.category))
        .where(Application.user_id == user_id)
        .order_by(Application.updated_at.desc(), Application.id.desc())
        .limit(limit)
    )
    return [(a, o, m) for a, o, m in db.execute(stmt).all()]
