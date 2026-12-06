"""PostgreSQL queries for student opportunity reporting and admin moderation."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.sql.elements import ColumnElement

from app.modules.opportunities.models import (
    ACTIVE_REPORT_STATUSES,
    SCAM_REPORT_REASONS,
    Opportunity,
    OpportunityReport,
)
from app.modules.opportunities.repository import _escape_like
from app.modules.users.models import User


def get_reportable_opportunity(
    db: Session,
    *,
    opportunity_id: UUID,
    for_update: bool = False,
) -> Opportunity | None:
    """Return a non-archived public/reportable opportunity, optionally row-locked."""
    stmt = (
        select(Opportunity)
        .options(selectinload(Opportunity.category))
        .where(
            Opportunity.id == opportunity_id,
            Opportunity.archived_at.is_(None),
            Opportunity.verification_status.in_(("verified", "reported", "expired")),
        )
    )
    if for_update:
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def get_active_report_counts_for_opportunity(
    db: Session,
    *,
    opportunity_id: UUID,
) -> tuple[bool, int]:
    """Return (has_active_scam, distinct_active_non_scam_reporters) for an opportunity."""
    scam_exists = bool(
        db.scalar(
            select(OpportunityReport.id)
            .where(
                OpportunityReport.opportunity_id == opportunity_id,
                OpportunityReport.status.in_(ACTIVE_REPORT_STATUSES),
                OpportunityReport.reason.in_(SCAM_REPORT_REASONS),
            )
            .limit(1)
        )
    )
    distinct_non_scam = int(
        db.scalar(
            select(func.count(func.distinct(OpportunityReport.reporter_id))).where(
                OpportunityReport.opportunity_id == opportunity_id,
                OpportunityReport.status.in_(ACTIVE_REPORT_STATUSES),
                OpportunityReport.reason.notin_(SCAM_REPORT_REASONS),
                OpportunityReport.reporter_id.is_not(None),
            )
        )
        or 0
    )
    return scam_exists, distinct_non_scam


def list_reports_for_user(
    db: Session,
    *,
    user_id: UUID,
    status_filter: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[tuple[OpportunityReport, Opportunity]], int]:
    """List reports submitted strictly by user_id."""
    conditions: list[ColumnElement[bool]] = [OpportunityReport.reporter_id == user_id]
    if status_filter is not None:
        conditions.append(OpportunityReport.status == status_filter)

    total = int(db.scalar(select(func.count(OpportunityReport.id)).where(and_(*conditions))) or 0)
    rows = db.execute(
        select(OpportunityReport, Opportunity)
        .join(Opportunity, Opportunity.id == OpportunityReport.opportunity_id)
        .where(and_(*conditions))
        .order_by(OpportunityReport.created_at.desc(), OpportunityReport.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return [(row[0], row[1]) for row in rows], total


def get_active_reporter_counts_map(
    db: Session,
    *,
    opportunity_ids: list[UUID],
) -> dict[UUID, int]:
    """Batch-load distinct active reporter counts keyed by opportunity_id."""
    if not opportunity_ids:
        return {}
    rows = db.execute(
        select(
            OpportunityReport.opportunity_id,
            func.count(func.distinct(OpportunityReport.reporter_id)),
        )
        .where(
            OpportunityReport.opportunity_id.in_(opportunity_ids),
            OpportunityReport.status.in_(ACTIVE_REPORT_STATUSES),
            OpportunityReport.reporter_id.is_not(None),
        )
        .group_by(OpportunityReport.opportunity_id)
    ).all()
    return {row[0]: int(row[1]) for row in rows}


def get_report_summary_metrics(db: Session) -> dict[str, int]:
    """Return aggregate moderation queue counts for /admin/reports."""
    status_rows = db.execute(
        select(OpportunityReport.status, func.count(OpportunityReport.id)).group_by(
            OpportunityReport.status
        )
    ).all()
    by_status = {row[0]: int(row[1]) for row in status_rows}

    multi_reported_subq = (
        select(OpportunityReport.opportunity_id)
        .where(
            OpportunityReport.status.in_(ACTIVE_REPORT_STATUSES),
            OpportunityReport.reporter_id.is_not(None),
        )
        .group_by(OpportunityReport.opportunity_id)
        .having(func.count(func.distinct(OpportunityReport.reporter_id)) >= 2)
    ).subquery()
    multi_count = int(db.scalar(select(func.count()).select_from(multi_reported_subq)) or 0)

    open_scam_count = int(
        db.scalar(
            select(func.count(OpportunityReport.id)).where(
                OpportunityReport.status.in_(ACTIVE_REPORT_STATUSES),
                OpportunityReport.reason.in_(SCAM_REPORT_REASONS),
            )
        )
        or 0
    )
    return {
        "open_count": by_status.get("open", 0),
        "under_review_count": by_status.get("under_review", 0),
        "resolved_count": by_status.get("resolved", 0) + by_status.get("confirmed", 0),
        "dismissed_count": by_status.get("dismissed", 0),
        "multi_reported_opportunities_count": multi_count,
        "open_scam_count": open_scam_count,
    }


def list_admin_reports(
    db: Session,
    *,
    status_filter: str | None = None,
    reason: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    opportunity_id: UUID | None = None,
    q: str | None = None,
    sort: str = "priority",
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[tuple[OpportunityReport, Opportunity, str | None]], int]:
    """Filter, sort, and paginate reports with joined Opportunity and reporter email."""
    conditions: list[ColumnElement[bool]] = []
    if status_filter is not None:
        conditions.append(OpportunityReport.status == status_filter)
    if reason is not None:
        conditions.append(OpportunityReport.reason == reason)
    if date_from is not None:
        conditions.append(OpportunityReport.created_at >= date_from)
    if date_to is not None:
        conditions.append(OpportunityReport.created_at <= date_to)
    if opportunity_id is not None:
        conditions.append(OpportunityReport.opportunity_id == opportunity_id)
    if q is not None and q.strip():
        pattern = f"%{_escape_like(' '.join(q.split()))}%"
        conditions.append(
            or_(
                Opportunity.title.ilike(pattern, escape="\\"),
                Opportunity.organization.ilike(pattern, escape="\\"),
            )
        )

    count_stmt = select(func.count(OpportunityReport.id)).join(
        Opportunity, Opportunity.id == OpportunityReport.opportunity_id
    )
    stmt = (
        select(OpportunityReport, Opportunity, User.email)
        .join(Opportunity, Opportunity.id == OpportunityReport.opportunity_id)
        .outerjoin(User, User.id == OpportunityReport.reporter_id)
    )
    if conditions:
        where_expr = and_(*conditions)
        count_stmt = count_stmt.where(where_expr)
        stmt = stmt.where(where_expr)

    total = int(db.scalar(count_stmt) or 0)

    if sort == "oldest":
        stmt = stmt.order_by(OpportunityReport.created_at.asc(), OpportunityReport.id.asc())
    elif sort == "newest":
        stmt = stmt.order_by(OpportunityReport.created_at.desc(), OpportunityReport.id.desc())
    else:
        status_rank = case(
            (OpportunityReport.status == "open", 0),
            (OpportunityReport.status == "under_review", 1),
            else_=2,
        )
        scam_rank = case(
            (OpportunityReport.reason.in_(SCAM_REPORT_REASONS), 0),
            else_=1,
        )
        stmt = stmt.order_by(
            status_rank.asc(),
            scam_rank.asc(),
            OpportunityReport.created_at.desc(),
            OpportunityReport.id.desc(),
        )

    rows = db.execute(stmt.limit(limit).offset(offset)).all()
    return [(row[0], row[1], row[2]) for row in rows], total


def get_admin_report_by_id(
    db: Session,
    *,
    report_id: UUID,
    for_update: bool = False,
) -> tuple[OpportunityReport, Opportunity, str | None] | None:
    """Return one report joined with Opportunity and reporter email."""
    stmt = (
        select(OpportunityReport, Opportunity, User.email)
        .join(Opportunity, Opportunity.id == OpportunityReport.opportunity_id)
        .outerjoin(User, User.id == OpportunityReport.reporter_id)
        .where(OpportunityReport.id == report_id)
    )
    if for_update:
        stmt = stmt.with_for_update(of=OpportunityReport)
    row = db.execute(stmt).first()
    if row is None:
        return None
    return row[0], row[1], row[2]


def list_active_sibling_reports(
    db: Session,
    *,
    opportunity_id: UUID,
    exclude_report_id: UUID | None = None,
) -> list[tuple[OpportunityReport, Opportunity, str | None]]:
    """Return all open/under_review reports for an opportunity (optionally excluding one)."""
    conditions: list[ColumnElement[bool]] = [
        OpportunityReport.opportunity_id == opportunity_id,
        OpportunityReport.status.in_(ACTIVE_REPORT_STATUSES),
    ]
    if exclude_report_id is not None:
        conditions.append(OpportunityReport.id != exclude_report_id)

    rows = db.execute(
        select(OpportunityReport, Opportunity, User.email)
        .join(Opportunity, Opportunity.id == OpportunityReport.opportunity_id)
        .outerjoin(User, User.id == OpportunityReport.reporter_id)
        .where(and_(*conditions))
        .order_by(OpportunityReport.created_at.asc())
    ).all()
    return [(row[0], row[1], row[2]) for row in rows]
