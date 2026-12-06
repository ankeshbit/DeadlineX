"""Database queries for opportunity sources, ingestion runs, and review submissions."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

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
    """Batch-load the most recent run per source without N+1 queries."""
    if not source_ids:
        return {}
    runs = db.scalars(
        select(OpportunitySourceRun)
        .where(OpportunitySourceRun.source_id.in_(source_ids))
        .order_by(OpportunitySourceRun.source_id, OpportunitySourceRun.started_at.desc())
    ).all()
    latest: dict[UUID, OpportunitySourceRun] = {}
    for run in runs:
        if run.source_id not in latest:
            latest[run.source_id] = run
    return latest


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


def list_submissions(
    db: Session,
    *,
    status_filter: str | None = None,
    source_id: UUID | None = None,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[OpportunitySubmission], int]:
    """Return paginated ingestion submissions ordered newest first."""
    stmt = select(OpportunitySubmission)
    count_stmt = select(func.count(OpportunitySubmission.id))

    if status_filter is not None:
        stmt = stmt.where(OpportunitySubmission.status == status_filter)
        count_stmt = count_stmt.where(OpportunitySubmission.status == status_filter)

    if source_id is not None:
        stmt = stmt.where(OpportunitySubmission.source_id == source_id)
        count_stmt = count_stmt.where(OpportunitySubmission.source_id == source_id)

    total = int(db.scalar(count_stmt) or 0)
    rows = list(
        db.scalars(
            stmt.order_by(OpportunitySubmission.created_at.desc()).limit(limit).offset(offset)
        ).all()
    )
    return rows, total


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
