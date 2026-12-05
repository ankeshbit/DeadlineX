"""PostgreSQL queries for catalog categories, skills, and public filter metadata."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from app.modules.catalog.models import Category, Skill
from app.modules.opportunities.models import Opportunity, OpportunitySkill

_WORK_MODES: tuple[str, ...] = ("remote", "onsite", "hybrid")


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def search_skills(
    db: Session,
    *,
    q: str | None,
    limit: int,
    offset: int,
) -> tuple[list[Skill], int]:
    """Search skills case-insensitively by name, slug, or aliases with deterministic ordering."""
    cleaned = q.strip() if q else ""
    filters = []
    if cleaned:
        escaped = _escape_like(cleaned)
        contains_pattern = f"%{escaped}%"
        filters.append(
            or_(
                Skill.name.ilike(contains_pattern, escape="\\"),
                Skill.slug.ilike(contains_pattern, escape="\\"),
                func.array_to_string(Skill.aliases, "\n").ilike(contains_pattern, escape="\\"),
            )
        )

    count_stmt = select(func.count()).select_from(Skill)
    if filters:
        count_stmt = count_stmt.where(*filters)
    total = int(db.scalar(count_stmt) or 0)

    stmt = select(Skill)
    if filters:
        prefix_pattern = f"{_escape_like(cleaned)}%"
        rank_expr = case(
            (func.lower(Skill.name) == cleaned.lower(), 0),
            (Skill.name.ilike(prefix_pattern, escape="\\"), 1),
            (Skill.name.ilike(f"%{_escape_like(cleaned)}%", escape="\\"), 2),
            else_=3,
        )
        stmt = stmt.where(*filters).order_by(rank_expr.asc(), Skill.name.asc())
    else:
        stmt = stmt.order_by(Skill.name.asc())

    stmt = stmt.offset(offset).limit(limit)
    items = list(db.scalars(stmt).all())
    return items, total


def get_skills_by_ids(db: Session, *, skill_ids: list[UUID]) -> list[Skill]:
    """Fetch Skill rows matching the provided UUIDs."""
    if not skill_ids:
        return []
    return list(db.scalars(select(Skill).where(Skill.id.in_(skill_ids))).all())


def get_skills_by_names_ci(db: Session, *, names: list[str]) -> list[Skill]:
    """Fetch Skill rows matching normalized names case-insensitively."""
    lowered = [name.strip().lower() for name in names if name.strip()]
    if not lowered:
        return []
    stmt = select(Skill).where(func.lower(Skill.name).in_(lowered))
    return list(db.scalars(stmt).all())


def list_active_categories(db: Session) -> list[Category]:
    """Return all active categories ordered by sort_order then name."""
    stmt = (
        select(Category)
        .where(Category.is_active.is_(True))
        .order_by(Category.sort_order.asc(), Category.name.asc())
    )
    return list(db.scalars(stmt).all())


def get_active_categories_by_ids(db: Session, *, category_ids: list[UUID]) -> list[Category]:
    """Fetch active Category rows matching the provided UUIDs."""
    if not category_ids:
        return []
    stmt = select(Category).where(
        Category.id.in_(category_ids),
        Category.is_active.is_(True),
    )
    return list(db.scalars(stmt).all())


def _active_public_opportunity_filter(now: datetime) -> ColumnElement[bool]:
    return and_(
        Opportunity.verification_status == "verified",
        Opportunity.archived_at.is_(None),
        or_(Opportunity.deadline_at.is_(None), Opportunity.deadline_at > now),
    )


def get_category_opportunity_counts(
    db: Session,
    *,
    now: datetime,
) -> list[tuple[Category, int]]:
    """Return active categories with counts of verified, non-archived, non-expired items."""
    opp_filter = _active_public_opportunity_filter(now)
    stmt = (
        select(Category, func.count(Opportunity.id))
        .outerjoin(
            Opportunity,
            and_(Opportunity.category_id == Category.id, opp_filter),
        )
        .where(Category.is_active.is_(True))
        .group_by(Category.id)
        .order_by(Category.sort_order.asc(), Category.name.asc())
    )
    return [(row[0], int(row[1])) for row in db.execute(stmt).all()]


def get_work_mode_opportunity_counts(db: Session, *, now: datetime) -> dict[str, int]:
    """Return counts of verified, non-archived, non-expired items per work mode."""
    opp_filter = _active_public_opportunity_filter(now)
    stmt = (
        select(Opportunity.work_mode, func.count(Opportunity.id))
        .where(opp_filter, Opportunity.work_mode.in_(_WORK_MODES))
        .group_by(Opportunity.work_mode)
    )
    counts = {mode: 0 for mode in _WORK_MODES}
    for work_mode, count in db.execute(stmt).all():
        if work_mode in counts:
            counts[work_mode] = int(count)
    return counts


def get_top_skill_opportunity_counts(
    db: Session,
    *,
    now: datetime,
    limit: int = 20,
) -> list[tuple[Skill, int]]:
    """Return top skills ordered by active verified opportunity count then name."""
    opp_filter = _active_public_opportunity_filter(now)
    count_col = func.count(func.distinct(Opportunity.id))
    stmt = (
        select(Skill, count_col)
        .join(OpportunitySkill, OpportunitySkill.skill_id == Skill.id)
        .join(Opportunity, and_(Opportunity.id == OpportunitySkill.opportunity_id, opp_filter))
        .group_by(Skill.id)
        .order_by(count_col.desc(), Skill.name.asc())
        .limit(limit)
    )
    return [(row[0], int(row[1])) for row in db.execute(stmt).all()]
