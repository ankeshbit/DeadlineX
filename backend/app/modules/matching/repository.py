"""PostgreSQL queries, bounded batch reads, upserts, and cursor pagination for matching."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Select, and_, case, delete, exists, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.sql.elements import ColumnElement

from app.modules.catalog.models import Category
from app.modules.matching.models import UserOpportunityMatch
from app.modules.matching.rules import ELIGIBILITY_RANK
from app.modules.opportunities.models import Opportunity, OpportunityReport, OpportunitySkill
from app.modules.profiles.models import UserProfile, UserSkill
from app.modules.users.models import User


@dataclass(frozen=True, slots=True)
class UserMatchesQuery:
    """Validated query parameters for GET /v1/me/matches."""

    user_id: UUID
    eligibility_statuses: list[str]
    min_score: int | None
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


def active_matchable_opportunity_filter(now: datetime) -> ColumnElement[bool]:
    """Match active public opportunities (excludes pending, rejected, archived, scam, expired)."""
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


def detail_matchable_opportunity_filter() -> ColumnElement[bool]:
    """Visibility filter for single-opportunity match lookup including expired detail views."""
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


def eligibility_rank_expr() -> ColumnElement[int]:
    """SQL CASE expression mapping eligibility_status to sort priority tier."""
    return case(
        (UserOpportunityMatch.eligibility_status == "eligible", ELIGIBILITY_RANK["eligible"]),
        (
            UserOpportunityMatch.eligibility_status == "possibly_eligible",
            ELIGIBILITY_RANK["possibly_eligible"],
        ),
        (UserOpportunityMatch.eligibility_status == "unknown", ELIGIBILITY_RANK["unknown"]),
        (
            UserOpportunityMatch.eligibility_status == "not_eligible",
            ELIGIBILITY_RANK["not_eligible"],
        ),
        else_=4,
    )


def get_active_category_ids(db: Session) -> set[UUID]:
    """Return all currently active Category IDs (DEC-010)."""
    return set(db.scalars(select(Category.id).where(Category.is_active.is_(True))).all())


def get_student_profile_and_skills(
    db: Session,
    *,
    user_id: UUID,
) -> tuple[UserProfile | None, set[UUID]]:
    """Fetch UserProfile and assigned Skill UUIDs strictly scoped to user_id."""
    profile = db.scalar(select(UserProfile).where(UserProfile.user_id == user_id))
    skill_ids = set(
        db.scalars(select(UserSkill.skill_id).where(UserSkill.user_id == user_id)).all()
    )
    return profile, skill_ids


def get_opportunity_for_matching(
    db: Session,
    *,
    opportunity_id: UUID,
    detail_visible_only: bool = True,
) -> Opportunity | None:
    """Fetch a single opportunity with category and skills loaded."""
    stmt = (
        select(Opportunity)
        .options(
            selectinload(Opportunity.category),
            selectinload(Opportunity.opportunity_skills).selectinload(OpportunitySkill.skill),
        )
        .where(Opportunity.id == opportunity_id)
    )
    if detail_visible_only:
        stmt = stmt.where(detail_matchable_opportunity_filter())
    return db.scalar(stmt)


def list_active_opportunities_batch(
    db: Session,
    *,
    now: datetime,
    after_id: UUID | None,
    batch_size: int,
) -> list[Opportunity]:
    """Fetch a bounded deterministic batch of active public opportunities."""
    stmt = (
        select(Opportunity)
        .options(
            selectinload(Opportunity.category),
            selectinload(Opportunity.opportunity_skills).selectinload(OpportunitySkill.skill),
        )
        .where(active_matchable_opportunity_filter(now))
        .order_by(Opportunity.id.asc())
        .limit(batch_size)
    )
    if after_id is not None:
        stmt = stmt.where(Opportunity.id > after_id)
    return list(db.scalars(stmt).all())


def list_active_profiles_batch(
    db: Session,
    *,
    after_user_id: UUID | None,
    batch_size: int,
) -> tuple[list[UserProfile], dict[UUID, set[UUID]]]:
    """Fetch a bounded batch of active users' profiles and their skill IDs."""
    stmt = (
        select(UserProfile)
        .join(User, User.id == UserProfile.user_id)
        .where(User.status == "active")
        .order_by(UserProfile.user_id.asc())
        .limit(batch_size)
    )
    if after_user_id is not None:
        stmt = stmt.where(UserProfile.user_id > after_user_id)
    profiles = list(db.scalars(stmt).all())
    if not profiles:
        return [], {}

    user_ids = [p.user_id for p in profiles]
    skills_map: dict[UUID, set[UUID]] = {uid: set() for uid in user_ids}
    rows = db.execute(
        select(UserSkill.user_id, UserSkill.skill_id).where(UserSkill.user_id.in_(user_ids))
    ).all()
    for uid, sid in rows:
        skills_map[uid].add(sid)
    return profiles, skills_map


def upsert_match_rows(db: Session, *, rows: list[dict[str, Any]]) -> None:
    """Idempotently upsert match rows using PostgreSQL ON CONFLICT (user_id, opportunity_id)."""
    if not rows:
        return
    stmt = pg_insert(UserOpportunityMatch).values(rows)
    upsert_stmt = stmt.on_conflict_do_update(
        index_elements=[UserOpportunityMatch.user_id, UserOpportunityMatch.opportunity_id],
        set_={
            "eligibility_status": stmt.excluded.eligibility_status,
            "score": stmt.excluded.score,
            "reasons": stmt.excluded.reasons,
            "score_breakdown": stmt.excluded.score_breakdown,
            "missing_info": stmt.excluded.missing_info,
            "algorithm_version": stmt.excluded.algorithm_version,
            "profile_version": stmt.excluded.profile_version,
            "opportunity_version": stmt.excluded.opportunity_version,
            "computed_at": stmt.excluded.computed_at,
        },
    )
    db.execute(upsert_stmt)


def delete_inactive_matches_for_user(
    db: Session,
    *,
    user_id: UUID,
    now: datetime,
) -> int:
    """Delete persisted matches for a user when opportunities are no longer active-visible."""
    active_ids = select(Opportunity.id).where(active_matchable_opportunity_filter(now))
    stmt = (
        delete(UserOpportunityMatch)
        .where(
            UserOpportunityMatch.user_id == user_id,
            UserOpportunityMatch.opportunity_id.notin_(active_ids),
        )
        .returning(UserOpportunityMatch.opportunity_id)
    )
    return len(db.scalars(stmt).all())


def delete_matches_for_opportunity(db: Session, *, opportunity_id: UUID) -> int:
    """Delete all persisted matches for an opportunity (used on rejection/archival/scam)."""
    stmt = (
        delete(UserOpportunityMatch)
        .where(UserOpportunityMatch.opportunity_id == opportunity_id)
        .returning(UserOpportunityMatch.user_id)
    )
    return len(db.scalars(stmt).all())


def get_persisted_match(
    db: Session,
    *,
    user_id: UUID,
    opportunity_id: UUID,
) -> UserOpportunityMatch | None:
    """Fetch a single persisted UserOpportunityMatch scoped to user_id."""
    return db.scalar(
        select(UserOpportunityMatch).where(
            UserOpportunityMatch.user_id == user_id,
            UserOpportunityMatch.opportunity_id == opportunity_id,
        )
    )


def _apply_user_matches_filters(
    stmt: Select[tuple[UserOpportunityMatch, Opportunity]],
    *,
    query: UserMatchesQuery,
    now: datetime,
) -> Select[tuple[UserOpportunityMatch, Opportunity]]:
    conditions: list[ColumnElement[bool]] = [
        UserOpportunityMatch.user_id == query.user_id,
        active_matchable_opportunity_filter(now),
    ]
    if query.eligibility_statuses:
        conditions.append(UserOpportunityMatch.eligibility_status.in_(query.eligibility_statuses))
    if query.min_score is not None:
        conditions.append(UserOpportunityMatch.score >= query.min_score)
    return stmt.where(*conditions)


def _deadline_sort_cursor_filter(
    cursor_data: dict[str, Any], *, include_published_tie: bool
) -> ColumnElement[bool]:
    cursor_is_null = bool(cursor_data["is_null"])
    cursor_id = UUID(str(cursor_data["id"]))

    if include_published_tie:
        cursor_pub = datetime.fromisoformat(str(cursor_data["published_at"]))
        same_deadline_after = or_(
            Opportunity.published_at < cursor_pub,
            and_(Opportunity.published_at == cursor_pub, Opportunity.id < cursor_id),
        )
    else:
        same_deadline_after = Opportunity.id > cursor_id

    if cursor_is_null:
        return and_(Opportunity.deadline_at.is_(None), same_deadline_after)

    cursor_deadline = datetime.fromisoformat(str(cursor_data["deadline_at"]))
    return or_(
        Opportunity.deadline_at.is_(None),
        Opportunity.deadline_at > cursor_deadline,
        and_(Opportunity.deadline_at == cursor_deadline, same_deadline_after),
    )


def list_user_matches(
    db: Session,
    *,
    query: UserMatchesQuery,
    now: datetime,
) -> tuple[list[tuple[UserOpportunityMatch, Opportunity]], bool]:
    """List persisted active matches for user_id with filtering and keyset pagination."""
    stmt = (
        select(UserOpportunityMatch, Opportunity)
        .join(Opportunity, Opportunity.id == UserOpportunityMatch.opportunity_id)
        .options(selectinload(Opportunity.category))
    )
    stmt = _apply_user_matches_filters(stmt, query=query, now=now)

    tier_expr = eligibility_rank_expr()

    if query.sort == "relevance":
        if query.cursor_data is not None:
            c_tier = int(query.cursor_data["tier"])
            c_score = int(query.cursor_data["score"])
            stmt = stmt.where(
                or_(
                    tier_expr > c_tier,
                    and_(tier_expr == c_tier, UserOpportunityMatch.score < c_score),
                    and_(
                        tier_expr == c_tier,
                        UserOpportunityMatch.score == c_score,
                        _deadline_sort_cursor_filter(query.cursor_data, include_published_tie=True),
                    ),
                )
            )
        stmt = stmt.order_by(
            tier_expr.asc(),
            UserOpportunityMatch.score.desc(),
            Opportunity.deadline_at.is_(None).asc(),
            Opportunity.deadline_at.asc(),
            Opportunity.published_at.desc(),
            Opportunity.id.desc(),
        )
    elif query.sort == "newest":
        if query.cursor_data is not None:
            c_pub = datetime.fromisoformat(str(query.cursor_data["published_at"]))
            c_id = UUID(str(query.cursor_data["id"]))
            stmt = stmt.where(
                or_(
                    Opportunity.published_at < c_pub,
                    and_(Opportunity.published_at == c_pub, Opportunity.id < c_id),
                )
            )
        stmt = stmt.order_by(Opportunity.published_at.desc(), Opportunity.id.desc())
    elif query.sort == "deadline":
        if query.cursor_data is not None:
            stmt = stmt.where(
                _deadline_sort_cursor_filter(query.cursor_data, include_published_tie=False)
            )
        stmt = stmt.order_by(
            Opportunity.deadline_at.is_(None).asc(),
            Opportunity.deadline_at.asc(),
            Opportunity.id.asc(),
        )
    else:
        # sort == "score"
        if query.cursor_data is not None:
            c_score = int(query.cursor_data["score"])
            c_tier = int(query.cursor_data["tier"])
            c_pub = datetime.fromisoformat(str(query.cursor_data["published_at"]))
            c_id = UUID(str(query.cursor_data["id"]))
            stmt = stmt.where(
                or_(
                    UserOpportunityMatch.score < c_score,
                    and_(UserOpportunityMatch.score == c_score, tier_expr > c_tier),
                    and_(
                        UserOpportunityMatch.score == c_score,
                        tier_expr == c_tier,
                        or_(
                            Opportunity.published_at < c_pub,
                            and_(Opportunity.published_at == c_pub, Opportunity.id < c_id),
                        ),
                    ),
                )
            )
        stmt = stmt.order_by(
            UserOpportunityMatch.score.desc(),
            tier_expr.asc(),
            Opportunity.published_at.desc(),
            Opportunity.id.desc(),
        )

    rows = list(db.execute(stmt.limit(query.limit + 1)).all())
    typed_rows = [(match_row, opp_row) for match_row, opp_row in rows]
    has_more = len(typed_rows) > query.limit
    return typed_rows[: query.limit], has_more
