"""Database queries for opportunity sources, ingestion runs, and review submissions."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.modules.catalog.models import Category
from app.modules.opportunities.models import (
    Opportunity,
    OpportunitySkill,
    OpportunitySubmission,
)
from app.modules.sources.models import (
    ExtractionJob,
    OpportunityRawItem,
    OpportunitySource,
    OpportunitySourceRun,
)


def list_sources(
    db: Session,
    *,
    enabled: bool | None = None,
    source_type: str | None = None,
    q: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[OpportunitySource], int]:
    """Return filtered paginated OpportunitySource rows and total count."""
    stmt = select(OpportunitySource)
    count_stmt = select(func.count(OpportunitySource.id))

    if enabled is not None:
        stmt = stmt.where(OpportunitySource.enabled.is_(enabled))
        count_stmt = count_stmt.where(OpportunitySource.enabled.is_(enabled))

    if source_type is not None:
        stmt = stmt.where(OpportunitySource.source_type == source_type)
        count_stmt = count_stmt.where(OpportunitySource.source_type == source_type)

    if q is not None:
        pattern = f"%{q}%"
        search_filter = or_(
            OpportunitySource.name.ilike(pattern),
            OpportunitySource.base_url.ilike(pattern),
        )
        stmt = stmt.where(search_filter)
        count_stmt = count_stmt.where(search_filter)

    total = int(db.scalar(count_stmt) or 0)
    rows = list(
        db.scalars(
            stmt.order_by(OpportunitySource.created_at.desc()).limit(limit).offset(offset)
        ).all()
    )
    return rows, total


def get_source_by_id(db: Session, *, source_id: UUID) -> OpportunitySource | None:
    """Return a single source row by ID."""
    return db.scalar(select(OpportunitySource).where(OpportunitySource.id == source_id))


def get_latest_runs_for_sources(
    db: Session, *, source_ids: list[UUID]
) -> dict[UUID, OpportunitySourceRun]:
    """Batch-load strictly the latest run per source via Postgres DISTINCT ON."""
    if not source_ids:
        return {}
    runs = db.scalars(
        select(OpportunitySourceRun)
        .distinct(OpportunitySourceRun.source_id)
        .where(OpportunitySourceRun.source_id.in_(source_ids))
        .order_by(OpportunitySourceRun.source_id, OpportunitySourceRun.started_at.desc())
    ).all()
    return {run.source_id: run for run in runs}


def list_source_runs(
    db: Session,
    *,
    source_id: UUID,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[OpportunitySourceRun], int]:
    """Return paginated run history for a single source."""
    total = int(
        db.scalar(
            select(func.count(OpportunitySourceRun.id)).where(
                OpportunitySourceRun.source_id == source_id
            )
        )
        or 0
    )
    rows = list(
        db.scalars(
            select(OpportunitySourceRun)
            .where(OpportunitySourceRun.source_id == source_id)
            .order_by(OpportunitySourceRun.started_at.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return rows, total


def _build_submission_filter_conditions(
    *,
    status_filter: str | None = None,
    source_id: UUID | None = None,
    geographic_scope: str | None = None,
    category_slug: str | None = None,
    missing_deadline: bool | None = None,
    missing_eligibility: bool | None = None,
    duplicate_candidates: bool | None = None,
) -> list[Any]:
    conditions: list[Any] = []
    if status_filter is not None:
        conditions.append(OpportunitySubmission.status == status_filter)
    if source_id is not None:
        conditions.append(OpportunitySubmission.source_id == source_id)
    if geographic_scope is not None:
        if geographic_scope == "india_or_global":
            conditions.append(Opportunity.geographic_scope.in_(("india", "global")))
        else:
            conditions.append(Opportunity.geographic_scope == geographic_scope)
    if category_slug is not None:
        conditions.append(Category.slug == category_slug)
    if missing_deadline is True:
        conditions.append(
            or_(
                OpportunitySubmission.opportunity_id.is_(None),
                Opportunity.deadline_at.is_(None),
            )
        )
    elif missing_deadline is False:
        conditions.append(Opportunity.deadline_at.is_not(None))
    if missing_eligibility is True:
        conditions.append(
            or_(
                OpportunitySubmission.opportunity_id.is_(None),
                and_(
                    Opportunity.eligibility_text.is_(None),
                    Opportunity.eligibility == {},
                ),
            )
        )
    elif missing_eligibility is False:
        conditions.append(
            or_(
                Opportunity.eligibility_text.is_not(None),
                Opportunity.eligibility != {},
            )
        )
    if duplicate_candidates is True:
        conditions.append(OpportunitySubmission.duplicate_candidate_id.is_not(None))
    elif duplicate_candidates is False:
        conditions.append(OpportunitySubmission.duplicate_candidate_id.is_(None))
    return conditions


def list_submissions(
    db: Session,
    *,
    status_filter: str | None = None,
    source_id: UUID | None = None,
    geographic_scope: str | None = None,
    category_slug: str | None = None,
    missing_deadline: bool | None = None,
    missing_eligibility: bool | None = None,
    duplicate_candidates: bool | None = None,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[OpportunitySubmission], int, dict[str, Any]]:
    """Return paginated ingestion submissions ordered newest first plus SQL summary counts."""
    conditions = _build_submission_filter_conditions(
        status_filter=status_filter,
        source_id=source_id,
        geographic_scope=geographic_scope,
        category_slug=category_slug,
        missing_deadline=missing_deadline,
        missing_eligibility=missing_eligibility,
        duplicate_candidates=duplicate_candidates,
    )
    stmt = (
        select(OpportunitySubmission)
        .outerjoin(Opportunity, Opportunity.id == OpportunitySubmission.opportunity_id)
        .outerjoin(Category, Category.id == Opportunity.category_id)
    )
    count_stmt = (
        select(func.count(OpportunitySubmission.id))
        .select_from(OpportunitySubmission)
        .outerjoin(Opportunity, Opportunity.id == OpportunitySubmission.opportunity_id)
        .outerjoin(Category, Category.id == Opportunity.category_id)
    )
    if conditions:
        stmt = stmt.where(*conditions)
        count_stmt = count_stmt.where(*conditions)

    total = int(db.scalar(count_stmt) or 0)
    rows = list(
        db.scalars(
            stmt.order_by(OpportunitySubmission.created_at.desc()).limit(limit).offset(offset)
        ).all()
    )

    missing_dl_count = int(
        db.scalar(
            select(func.count(OpportunitySubmission.id))
            .select_from(OpportunitySubmission)
            .outerjoin(Opportunity, Opportunity.id == OpportunitySubmission.opportunity_id)
            .outerjoin(Category, Category.id == Opportunity.category_id)
            .where(
                *conditions,
                or_(
                    OpportunitySubmission.opportunity_id.is_(None),
                    Opportunity.deadline_at.is_(None),
                ),
            )
        )
        or 0
    )
    missing_elig_count = int(
        db.scalar(
            select(func.count(OpportunitySubmission.id))
            .select_from(OpportunitySubmission)
            .outerjoin(Opportunity, Opportunity.id == OpportunitySubmission.opportunity_id)
            .outerjoin(Category, Category.id == Opportunity.category_id)
            .where(
                *conditions,
                or_(
                    OpportunitySubmission.opportunity_id.is_(None),
                    and_(
                        Opportunity.eligibility_text.is_(None),
                        Opportunity.eligibility == {},
                    ),
                ),
            )
        )
        or 0
    )
    dup_count = int(
        db.scalar(
            select(func.count(OpportunitySubmission.id))
            .select_from(OpportunitySubmission)
            .outerjoin(Opportunity, Opportunity.id == OpportunitySubmission.opportunity_id)
            .outerjoin(Category, Category.id == Opportunity.category_id)
            .where(*conditions, OpportunitySubmission.duplicate_candidate_id.is_not(None))
        )
        or 0
    )
    geo_rows = db.execute(
        select(
            Opportunity.geographic_scope,
            func.count(OpportunitySubmission.id),
        )
        .select_from(OpportunitySubmission)
        .outerjoin(Opportunity, Opportunity.id == OpportunitySubmission.opportunity_id)
        .outerjoin(Category, Category.id == Opportunity.category_id)
        .where(*conditions)
        .group_by(Opportunity.geographic_scope)
    ).all()
    cat_rows = db.execute(
        select(
            Category.slug,
            func.count(OpportunitySubmission.id),
        )
        .select_from(OpportunitySubmission)
        .outerjoin(Opportunity, Opportunity.id == OpportunitySubmission.opportunity_id)
        .outerjoin(Category, Category.id == Opportunity.category_id)
        .where(*conditions)
        .group_by(Category.slug)
    ).all()

    by_geo_scope: dict[str, int] = {}
    for scope_val, cnt in geo_rows:
        bucket = str(scope_val) if scope_val else "unknown"
        by_geo_scope[bucket] = by_geo_scope.get(bucket, 0) + int(cnt or 0)

    by_cat: dict[str, int] = {}
    for cat_val, cnt in cat_rows:
        bucket = str(cat_val) if cat_val else "uncategorized"
        by_cat[bucket] = by_cat.get(bucket, 0) + int(cnt or 0)

    summary_data: dict[str, Any] = {
        "missing_deadline_count": missing_dl_count,
        "missing_eligibility_count": missing_elig_count,
        "duplicate_candidate_count": dup_count,
        "by_geographic_scope": by_geo_scope,
        "by_category": by_cat,
    }
    return rows, total, summary_data


def get_submission_by_id(
    db: Session, *, submission_id: UUID, for_update: bool = False
) -> OpportunitySubmission | None:
    """Return a single OpportunitySubmission row with optional row lock."""
    stmt = select(OpportunitySubmission).where(OpportunitySubmission.id == submission_id)
    if for_update:
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def batch_load_submission_context(
    db: Session,
    *,
    submissions: list[OpportunitySubmission],
) -> tuple[
    dict[UUID, OpportunitySource],
    dict[UUID, Opportunity],
    dict[UUID, ExtractionJob],
    dict[UUID, OpportunityRawItem],
]:
    """Batch-load related sources, opportunities, extraction jobs, and raw items."""
    source_ids = {s.source_id for s in submissions if s.source_id is not None}
    opp_ids = {s.opportunity_id for s in submissions if s.opportunity_id is not None} | {
        s.duplicate_candidate_id for s in submissions if s.duplicate_candidate_id is not None
    }
    job_ids = {s.extraction_job_id for s in submissions if s.extraction_job_id is not None}
    raw_ids = {s.raw_item_id for s in submissions if s.raw_item_id is not None}

    sources_map: dict[UUID, OpportunitySource] = {}
    if source_ids:
        for src in db.scalars(
            select(OpportunitySource).where(OpportunitySource.id.in_(source_ids))
        ):
            sources_map[src.id] = src

    opps_map: dict[UUID, Opportunity] = {}
    if opp_ids:
        for opp in db.scalars(
            select(Opportunity)
            .options(
                selectinload(Opportunity.category),
                selectinload(Opportunity.opportunity_skills).selectinload(OpportunitySkill.skill),
            )
            .where(Opportunity.id.in_(opp_ids))
        ):
            opps_map[opp.id] = opp

    jobs_map: dict[UUID, ExtractionJob] = {}
    if job_ids:
        for job in db.scalars(select(ExtractionJob).where(ExtractionJob.id.in_(job_ids))):
            jobs_map[job.id] = job

    raws_map: dict[UUID, OpportunityRawItem] = {}
    if raw_ids:
        for raw in db.scalars(select(OpportunityRawItem).where(OpportunityRawItem.id.in_(raw_ids))):
            raws_map[raw.id] = raw

    return sources_map, opps_map, jobs_map, raws_map
