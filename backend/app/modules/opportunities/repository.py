"""PostgreSQL queries for opportunities, filters, search, keyset pagination, and history."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Select, and_, case, delete, exists, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.sql.elements import ColumnElement

from app.core.time import utcnow
from app.modules.catalog.models import Category, Skill
from app.modules.matching.models import UserOpportunityMatch
from app.modules.matching.rules import ELIGIBILITY_RANK
from app.modules.opportunities.models import (
    Opportunity,
    OpportunityReport,
    OpportunitySkill,
    OpportunityVerification,
)


@dataclass(frozen=True, slots=True)
class OpportunityFeedQuery:
    """Validated query parameters for GET /v1/opportunities."""

    q: str | None
    normalized_q: str | None
    category_slugs: list[str]
    deadline_from: datetime | None
    deadline_to: datetime | None
    no_deadline: bool
    location: str | None
    work_modes: list[str]
    skill_filters: list[str]
    eligibility_statuses: list[str]
    min_score: int | None
    user_id: UUID | None
    sort: str
    effective_sort: str
    limit: int
    cursor_data: dict[str, Any] | None


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _open_scam_report_exists() -> ColumnElement[bool]:
    return exists(
        select(OpportunityReport.id).where(
            OpportunityReport.opportunity_id == Opportunity.id,
            OpportunityReport.status == "open",
            OpportunityReport.reason == "scam",
        )
    )


def _public_feed_visibility_filter(now: datetime) -> ColumnElement[bool]:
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


def _public_detail_visibility_filter() -> ColumnElement[bool]:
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


def _apply_feed_filters(
    stmt: Select[Any],
    *,
    query: OpportunityFeedQuery,
    now: datetime,
) -> Select[Any]:
    conditions: list[ColumnElement[bool]] = [_public_feed_visibility_filter(now)]

    if query.q:
        escaped = _escape_like(query.q)
        like_pattern = f"%{escaped}%"
        skill_match = exists(
            select(OpportunitySkill.skill_id)
            .join(Skill, Skill.id == OpportunitySkill.skill_id)
            .where(
                OpportunitySkill.opportunity_id == Opportunity.id,
                or_(
                    Skill.name.ilike(like_pattern, escape="\\"),
                    Skill.slug.ilike(like_pattern, escape="\\"),
                ),
            )
        )
        search_terms: list[ColumnElement[bool]] = [
            Opportunity.search_vector.op("@@")(func.websearch_to_tsquery("english", query.q)),
            Opportunity.title.ilike(like_pattern, escape="\\"),
            Opportunity.organization.ilike(like_pattern, escape="\\"),
            func.word_similarity(query.q, Opportunity.title) >= 0.5,
            skill_match,
        ]
        if query.normalized_q:
            search_terms.append(
                func.word_similarity(query.normalized_q, Opportunity.organization_normalized) >= 0.5
            )
        conditions.append(or_(*search_terms))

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

    if query.location:
        loc_pattern = f"%{_escape_like(query.location)}%"
        conditions.append(
            and_(
                Opportunity.location.is_not(None),
                Opportunity.location.ilike(loc_pattern, escape="\\"),
            )
        )

    if query.work_modes:
        conditions.append(Opportunity.work_mode.in_(query.work_modes))

    if query.skill_filters:
        lowered_skills = [item.lower() for item in query.skill_filters]
        uuid_skills: list[UUID] = []
        for item in query.skill_filters:
            try:
                uuid_skills.append(UUID(item))
            except ValueError:
                pass
        skill_predicates: list[ColumnElement[bool]] = [
            Skill.slug.in_(lowered_skills),
            func.lower(Skill.name).in_(lowered_skills),
        ]
        if uuid_skills:
            skill_predicates.append(Skill.id.in_(uuid_skills))
        conditions.append(
            exists(
                select(OpportunitySkill.skill_id)
                .join(Skill, Skill.id == OpportunitySkill.skill_id)
                .where(
                    OpportunitySkill.opportunity_id == Opportunity.id,
                    or_(*skill_predicates),
                )
            )
        )

    if query.user_id is not None:
        if query.eligibility_statuses:
            conditions.append(
                UserOpportunityMatch.eligibility_status.in_(query.eligibility_statuses)
            )
        if query.min_score is not None:
            conditions.append(UserOpportunityMatch.score >= query.min_score)

    return stmt.where(*conditions)


def _match_tier_expr() -> ColumnElement[int]:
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


def _relevance_deadline_tiebreak_filter(cursor_data: dict[str, Any]) -> ColumnElement[bool]:
    cursor_is_null = bool(cursor_data["is_null"])
    cursor_id = UUID(str(cursor_data["id"]))
    cursor_published = datetime.fromisoformat(str(cursor_data["published_at"]))
    same_deadline_after = or_(
        Opportunity.published_at < cursor_published,
        and_(Opportunity.published_at == cursor_published, Opportunity.id < cursor_id),
    )
    if cursor_is_null:
        return and_(Opportunity.deadline_at.is_(None), same_deadline_after)

    cursor_deadline = datetime.fromisoformat(str(cursor_data["deadline_at"]))
    return or_(
        Opportunity.deadline_at.is_(None),
        Opportunity.deadline_at > cursor_deadline,
        and_(Opportunity.deadline_at == cursor_deadline, same_deadline_after),
    )


def list_public_opportunities(
    db: Session,
    *,
    query: OpportunityFeedQuery,
    now: datetime,
) -> tuple[list[tuple[Opportunity, UserOpportunityMatch | None]], bool]:
    """Fetch one keyset-paginated slice of public opportunities with optional user matches."""
    if query.user_id is not None:
        stmt: Select[Any] = (
            select(Opportunity, UserOpportunityMatch)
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
    else:
        stmt = select(Opportunity).options(
            selectinload(Opportunity.category),
            selectinload(Opportunity.opportunity_skills).selectinload(OpportunitySkill.skill),
        )

    stmt = _apply_feed_filters(stmt, query=query, now=now)

    effective_sort = query.effective_sort

    if effective_sort == "relevance" and query.user_id is not None:
        tier_expr = _match_tier_expr()
        score_expr = func.coalesce(UserOpportunityMatch.score, -1)
        if query.cursor_data is not None:
            c_tier = int(query.cursor_data["tier"])
            c_score = int(query.cursor_data["score"])
            stmt = stmt.where(
                or_(
                    tier_expr > c_tier,
                    and_(tier_expr == c_tier, score_expr < c_score),
                    and_(
                        tier_expr == c_tier,
                        score_expr == c_score,
                        _relevance_deadline_tiebreak_filter(query.cursor_data),
                    ),
                )
            )
        stmt = stmt.order_by(
            tier_expr.asc(),
            score_expr.desc(),
            Opportunity.deadline_at.is_(None).asc(),
            Opportunity.deadline_at.asc(),
            Opportunity.published_at.desc(),
            Opportunity.id.desc(),
        )
    elif effective_sort == "deadline":
        if query.cursor_data is not None:
            cursor_is_null = bool(query.cursor_data["is_null"])
            cursor_id = UUID(str(query.cursor_data["id"]))
            if cursor_is_null:
                stmt = stmt.where(
                    Opportunity.deadline_at.is_(None),
                    Opportunity.id > cursor_id,
                )
            else:
                cursor_deadline = datetime.fromisoformat(str(query.cursor_data["deadline_at"]))
                stmt = stmt.where(
                    or_(
                        Opportunity.deadline_at.is_(None),
                        Opportunity.deadline_at > cursor_deadline,
                        and_(
                            Opportunity.deadline_at == cursor_deadline,
                            Opportunity.id > cursor_id,
                        ),
                    )
                )
        stmt = stmt.order_by(
            Opportunity.deadline_at.is_(None).asc(),
            Opportunity.deadline_at.asc(),
            Opportunity.id.asc(),
        )
    else:
        if query.cursor_data is not None:
            cursor_published = datetime.fromisoformat(str(query.cursor_data["published_at"]))
            cursor_id = UUID(str(query.cursor_data["id"]))
            stmt = stmt.where(
                or_(
                    Opportunity.published_at < cursor_published,
                    and_(
                        Opportunity.published_at == cursor_published,
                        Opportunity.id < cursor_id,
                    ),
                )
            )
        stmt = stmt.order_by(Opportunity.published_at.desc(), Opportunity.id.desc())

    if query.user_id is not None:
        raw_pairs = list(db.execute(stmt.limit(query.limit + 1)).all())
        paired = [(row[0], row[1]) for row in raw_pairs]
    else:
        raw_opps = list(db.scalars(stmt.limit(query.limit + 1)).all())
        paired = [(opp, None) for opp in raw_opps]

    has_more = len(paired) > query.limit
    return paired[: query.limit], has_more


def get_public_opportunity_by_id(db: Session, *, opportunity_id: UUID) -> Opportunity | None:
    """Return an opportunity visible on the public detail endpoint, or None."""
    stmt = (
        select(Opportunity)
        .options(
            selectinload(Opportunity.category),
            selectinload(Opportunity.opportunity_skills).selectinload(OpportunitySkill.skill),
        )
        .where(
            Opportunity.id == opportunity_id,
            _public_detail_visibility_filter(),
        )
    )
    return db.scalar(stmt)


def get_opportunity_by_id_for_admin(
    db: Session,
    *,
    opportunity_id: UUID,
    include_verifications: bool = False,
    for_update: bool = False,
) -> Opportunity | None:
    """Return an opportunity by primary key for admin workflows, optionally row-locked."""
    options = [
        selectinload(Opportunity.category),
        selectinload(Opportunity.opportunity_skills).selectinload(OpportunitySkill.skill),
    ]
    if include_verifications:
        options.append(selectinload(Opportunity.verifications))
    stmt = select(Opportunity).options(*options).where(Opportunity.id == opportunity_id)
    if for_update:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    return db.scalar(stmt)


def list_admin_opportunities(
    db: Session,
    *,
    status_filter: str | None,
    q: str | None,
    sort: str,
    limit: int,
    offset: int,
) -> tuple[list[Opportunity], int]:
    """List opportunities for the administrative queue/management views."""
    conditions: list[ColumnElement[bool]] = [Opportunity.archived_at.is_(None)]
    if status_filter:
        conditions.append(Opportunity.verification_status == status_filter)
    if q:
        escaped = _escape_like(q)
        pattern = f"%{escaped}%"
        conditions.append(
            or_(
                Opportunity.title.ilike(pattern, escape="\\"),
                Opportunity.organization.ilike(pattern, escape="\\"),
            )
        )

    total = int(db.scalar(select(func.count()).select_from(Opportunity).where(*conditions)) or 0)

    stmt = (
        select(Opportunity)
        .options(
            selectinload(Opportunity.category),
            selectinload(Opportunity.opportunity_skills).selectinload(OpportunitySkill.skill),
        )
        .where(*conditions)
    )
    if sort == "confidence":
        stmt = stmt.order_by(
            Opportunity.confidence_score.is_(None).asc(),
            Opportunity.confidence_score.asc(),
            Opportunity.created_at.desc(),
            Opportunity.id.desc(),
        )
    elif sort == "deadline":
        stmt = stmt.order_by(
            Opportunity.deadline_at.is_(None).asc(),
            Opportunity.deadline_at.asc(),
            Opportunity.id.asc(),
        )
    else:
        stmt = stmt.order_by(Opportunity.created_at.desc(), Opportunity.id.desc())

    items = list(db.scalars(stmt.offset(offset).limit(limit)).all())
    return items, total


def replace_opportunity_skills(
    db: Session,
    *,
    opportunity_id: UUID,
    assignments: list[tuple[UUID, bool]],
) -> None:
    """Replace opportunity_skills join rows atomically."""
    db.execute(delete(OpportunitySkill).where(OpportunitySkill.opportunity_id == opportunity_id))
    if assignments:
        now = utcnow()
        rows = [
            {
                "opportunity_id": opportunity_id,
                "skill_id": skill_id,
                "is_required": is_required,
                "created_at": now,
            }
            for skill_id, is_required in assignments
        ]
        db.execute(
            pg_insert(OpportunitySkill)
            .values(rows)
            .on_conflict_do_nothing(index_elements=["opportunity_id", "skill_id"])
        )
    db.flush()


def add_verification_entry(
    db: Session,
    *,
    opportunity_id: UUID,
    actor_user_id: UUID | None,
    action: str,
    from_status: str | None,
    to_status: str | None,
    changes: dict[str, Any] | None = None,
    reason: str | None = None,
) -> OpportunityVerification:
    """Append an immutable opportunity_verifications record."""
    entry = OpportunityVerification(
        opportunity_id=opportunity_id,
        actor_user_id=actor_user_id,
        action=action,
        from_status=from_status,
        to_status=to_status,
        changes=changes,
        reason=reason,
    )
    db.add(entry)
    db.flush()
    return entry
