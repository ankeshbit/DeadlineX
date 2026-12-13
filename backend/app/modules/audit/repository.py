"""SQLAlchemy queries and SQL-aggregated summaries for opportunity_audits."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.sql.elements import ColumnElement

from app.core.time import utcnow
from app.modules.audit.models import OpportunityAudit
from app.modules.catalog.models import Category
from app.modules.opportunities.models import (
    Opportunity,
    OpportunitySkill,
    OpportunitySubmission,
)
from app.modules.sources.models import ExtractionJob, OpportunitySource


def _build_audit_filters(
    *,
    category: str | None = None,
    organization: str | None = None,
    source_id: UUID | None = None,
    geographic_scope: str | None = None,
    audit_status: str | None = None,
    source_trust: str | None = None,
    deadline_quality: str | None = None,
    link_status: str | None = None,
    duplicate_candidates: bool | None = None,
    missing_deadline: bool | None = None,
    missing_eligibility: bool | None = None,
    expired_only: bool | None = None,
    risk_level: str | None = None,
    recommended_action: str | None = None,
    verification_status: str | None = None,
    min_score: int | None = None,
    max_score: int | None = None,
    has_corrections: bool | None = None,
    q: str | None = None,
    now: datetime | None = None,
) -> list[ColumnElement[bool]]:
    clauses: list[ColumnElement[bool]] = [Opportunity.archived_at.is_(None)]
    if category:
        clauses.append(Category.slug == category)
    if organization:
        clauses.append(Opportunity.organization.ilike(f"%{organization}%"))
    if source_id is not None:
        clauses.append(Opportunity.primary_source_id == source_id)
    if geographic_scope:
        if geographic_scope == "unknown":
            clauses.append(Opportunity.geographic_scope.is_(None))
        elif geographic_scope == "india_or_global":
            clauses.append(Opportunity.geographic_scope.in_(("india", "global")))
        else:
            clauses.append(Opportunity.geographic_scope == geographic_scope)
    if audit_status:
        clauses.append(OpportunityAudit.audit_status == audit_status)
    if source_trust:
        clauses.append(OpportunityAudit.source_trust == source_trust)
    if deadline_quality:
        clauses.append(OpportunityAudit.deadline_quality == deadline_quality)
    if link_status:
        clauses.append(OpportunityAudit.link_status == link_status)
    if duplicate_candidates is True:
        clauses.append(
            OpportunityAudit.duplicate_status.in_(
                ("true_duplicate", "distinct_similar", "needs_review")
            )
        )
    if missing_deadline is True:
        clauses.append(Opportunity.deadline_at.is_(None))
    elif missing_deadline is False:
        clauses.append(Opportunity.deadline_at.is_not(None))
    if missing_eligibility is True:
        clauses.append(
            and_(
                Opportunity.eligibility == {},
                or_(
                    Opportunity.eligibility_text.is_(None),
                    func.btrim(Opportunity.eligibility_text) == "",
                ),
            )
        )
    elif missing_eligibility is False:
        clauses.append(
            or_(
                Opportunity.eligibility != {},
                and_(
                    Opportunity.eligibility_text.is_not(None),
                    func.btrim(Opportunity.eligibility_text) != "",
                ),
            )
        )
    if expired_only is True:
        ref_now = now or utcnow()
        clauses.append(
            or_(
                Opportunity.verification_status == "expired",
                OpportunityAudit.audit_status == "expired_or_closed",
                OpportunityAudit.opportunity_status.in_(("registration_closed", "event_completed")),
                and_(Opportunity.deadline_at.is_not(None), Opportunity.deadline_at <= ref_now),
            )
        )
    if risk_level:
        clauses.append(OpportunityAudit.risk_level == risk_level)
    if recommended_action:
        clauses.append(OpportunityAudit.recommended_action == recommended_action)
    if verification_status:
        clauses.append(Opportunity.verification_status == verification_status)
    if min_score is not None:
        clauses.append(OpportunityAudit.quality_score >= min_score)
    if max_score is not None:
        clauses.append(OpportunityAudit.quality_score <= max_score)
    if has_corrections is True:
        clauses.append(func.jsonb_array_length(OpportunityAudit.correction_proposals) > 0)
    elif has_corrections is False:
        clauses.append(func.jsonb_array_length(OpportunityAudit.correction_proposals) == 0)
    if q:
        pattern = f"%{q}%"
        clauses.append(
            or_(
                Opportunity.title.ilike(pattern),
                Opportunity.organization.ilike(pattern),
            )
        )
    return clauses


def list_audited_opportunities(
    db: Session,
    *,
    category: str | None = None,
    organization: str | None = None,
    source_id: UUID | None = None,
    geographic_scope: str | None = None,
    audit_status: str | None = None,
    source_trust: str | None = None,
    deadline_quality: str | None = None,
    link_status: str | None = None,
    duplicate_candidates: bool | None = None,
    missing_deadline: bool | None = None,
    missing_eligibility: bool | None = None,
    expired_only: bool | None = None,
    risk_level: str | None = None,
    recommended_action: str | None = None,
    verification_status: str | None = None,
    min_score: int | None = None,
    max_score: int | None = None,
    has_corrections: bool | None = None,
    q: str | None = None,
    sort: str = "score_desc",
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[OpportunityAudit], int]:
    """Return filtered paginated OpportunityAudit rows with eagerly loaded Opportunity."""
    clauses = _build_audit_filters(
        category=category,
        organization=organization,
        source_id=source_id,
        geographic_scope=geographic_scope,
        audit_status=audit_status,
        source_trust=source_trust,
        deadline_quality=deadline_quality,
        link_status=link_status,
        duplicate_candidates=duplicate_candidates,
        missing_deadline=missing_deadline,
        missing_eligibility=missing_eligibility,
        expired_only=expired_only,
        risk_level=risk_level,
        recommended_action=recommended_action,
        verification_status=verification_status,
        min_score=min_score,
        max_score=max_score,
        has_corrections=has_corrections,
        q=q,
    )
    where_expr = and_(*clauses)

    total = int(
        db.scalar(
            select(func.count(OpportunityAudit.id))
            .select_from(OpportunityAudit)
            .join(Opportunity, Opportunity.id == OpportunityAudit.opportunity_id)
            .join(Category, Category.id == Opportunity.category_id)
            .where(where_expr)
        )
        or 0
    )

    order_by: tuple[Any, ...]
    if sort == "score_asc":
        order_by = (OpportunityAudit.quality_score.asc(), Opportunity.created_at.asc())
    elif sort == "deadline":
        order_by = (
            Opportunity.deadline_at.is_(None).asc(),
            Opportunity.deadline_at.asc(),
            OpportunityAudit.quality_score.desc(),
        )
    elif sort == "updated_desc":
        order_by = (Opportunity.updated_at.desc(), Opportunity.id.asc())
    elif sort == "newest":
        order_by = (Opportunity.created_at.desc(), Opportunity.id.asc())
    else:
        order_by = (OpportunityAudit.quality_score.desc(), Opportunity.created_at.asc())

    rows = list(
        db.scalars(
            select(OpportunityAudit)
            .join(Opportunity, Opportunity.id == OpportunityAudit.opportunity_id)
            .join(Category, Category.id == Opportunity.category_id)
            .options(
                selectinload(OpportunityAudit.opportunity).selectinload(Opportunity.category),
                selectinload(OpportunityAudit.opportunity).selectinload(Opportunity.primary_source),
                selectinload(OpportunityAudit.opportunity)
                .selectinload(Opportunity.opportunity_skills)
                .selectinload(OpportunitySkill.skill),
            )
            .where(where_expr)
            .order_by(*order_by)
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return rows, total


def summarize_audited_opportunities(
    db: Session,
    *,
    category: str | None = None,
    organization: str | None = None,
    source_id: UUID | None = None,
    geographic_scope: str | None = None,
    audit_status: str | None = None,
    source_trust: str | None = None,
    deadline_quality: str | None = None,
    link_status: str | None = None,
    duplicate_candidates: bool | None = None,
    missing_deadline: bool | None = None,
    missing_eligibility: bool | None = None,
    expired_only: bool | None = None,
    risk_level: str | None = None,
    recommended_action: str | None = None,
    verification_status: str | None = None,
    min_score: int | None = None,
    max_score: int | None = None,
    has_corrections: bool | None = None,
    q: str | None = None,
) -> dict[str, object]:
    """Compute SQL bucket counts & publication breakdown for active opportunities."""
    clauses = _build_audit_filters(
        category=category,
        organization=organization,
        source_id=source_id,
        geographic_scope=geographic_scope,
        audit_status=audit_status,
        source_trust=source_trust,
        deadline_quality=deadline_quality,
        link_status=link_status,
        duplicate_candidates=duplicate_candidates,
        missing_deadline=missing_deadline,
        missing_eligibility=missing_eligibility,
        expired_only=expired_only,
        risk_level=risk_level,
        recommended_action=recommended_action,
        verification_status=verification_status,
        min_score=min_score,
        max_score=max_score,
        has_corrections=has_corrections,
        q=q,
    )
    where_expr = and_(*clauses)

    def _bucket_query(column: Any) -> dict[str, int]:
        rows = db.execute(
            select(column, func.count(OpportunityAudit.id))
            .select_from(OpportunityAudit)
            .join(Opportunity, Opportunity.id == OpportunityAudit.opportunity_id)
            .join(Category, Category.id == Opportunity.category_id)
            .where(where_expr)
            .group_by(column)
        ).all()
        return {str(k or "unknown"): int(v) for k, v in rows}

    # Global non-archived moderation breakdown from authoritative Opportunity rows
    verif_rows = db.execute(
        select(Opportunity.verification_status, func.count(Opportunity.id))
        .where(Opportunity.archived_at.is_(None))
        .group_by(Opportunity.verification_status)
    ).all()
    by_verification = {str(k): int(v) for k, v in verif_rows}
    published_count = by_verification.get("verified", 0) + by_verification.get("reported", 0)
    pending_count = by_verification.get("pending_verification", 0)

    total = int(
        db.scalar(
            select(func.count(OpportunityAudit.id))
            .select_from(OpportunityAudit)
            .join(Opportunity, Opportunity.id == OpportunityAudit.opportunity_id)
            .join(Category, Category.id == Opportunity.category_id)
            .where(where_expr)
        )
        or 0
    )
    avg_score = float(
        db.scalar(
            select(func.avg(OpportunityAudit.quality_score))
            .select_from(OpportunityAudit)
            .join(Opportunity, Opportunity.id == OpportunityAudit.opportunity_id)
            .join(Category, Category.id == Opportunity.category_id)
            .where(where_expr)
        )
        or 0.0
    )
    with_corr = int(
        db.scalar(
            select(func.count(OpportunityAudit.id))
            .select_from(OpportunityAudit)
            .join(Opportunity, Opportunity.id == OpportunityAudit.opportunity_id)
            .join(Category, Category.id == Opportunity.category_id)
            .where(where_expr, func.jsonb_array_length(OpportunityAudit.correction_proposals) > 0)
        )
        or 0
    )

    return {
        "total_audited": total,
        "by_audit_status": _bucket_query(OpportunityAudit.audit_status),
        "by_recommended_action": _bucket_query(OpportunityAudit.recommended_action),
        "by_verification_status": by_verification,
        "published_count": published_count,
        "pending_verification_count": pending_count,
        "by_risk_level": _bucket_query(OpportunityAudit.risk_level),
        "by_source_trust": _bucket_query(OpportunityAudit.source_trust),
        "by_link_status": _bucket_query(OpportunityAudit.link_status),
        "by_deadline_quality": _bucket_query(OpportunityAudit.deadline_quality),
        "by_eligibility_quality": _bucket_query(OpportunityAudit.eligibility_quality),
        "by_geographic_scope": _bucket_query(Opportunity.geographic_scope),
        "with_correction_proposals": with_corr,
        "average_quality_score": round(avg_score, 2),
    }


def get_audit_by_opportunity_id(
    db: Session,
    *,
    opportunity_id: UUID,
    include_verifications: bool = False,
) -> OpportunityAudit | None:
    """Fetch a single OpportunityAudit with eagerly loaded Opportunity."""
    opts = [
        selectinload(OpportunityAudit.opportunity).selectinload(Opportunity.category),
        selectinload(OpportunityAudit.opportunity).selectinload(Opportunity.primary_source),
        selectinload(OpportunityAudit.opportunity)
        .selectinload(Opportunity.opportunity_skills)
        .selectinload(OpportunitySkill.skill),
    ]
    if include_verifications:
        opts.append(
            selectinload(OpportunityAudit.opportunity).selectinload(Opportunity.verifications)
        )
    return db.scalar(
        select(OpportunityAudit)
        .options(*opts)
        .where(OpportunityAudit.opportunity_id == opportunity_id)
    )


def load_extraction_payloads_for_submissions(
    db: Session,
    *,
    submissions: Sequence[OpportunitySubmission],
) -> dict[UUID, dict[str, Any]]:
    """Batch-load extracted raw snapshots for submissions (zero N+1 queries)."""
    job_ids = [s.extraction_job_id for s in submissions if s.extraction_job_id is not None]
    if not job_ids:
        return {}
    jobs = {
        j.id: dict(j.extracted or {})
        for j in db.scalars(select(ExtractionJob).where(ExtractionJob.id.in_(job_ids))).all()
    }
    out: dict[UUID, dict[str, Any]] = {}
    for sub in submissions:
        if sub.opportunity_id is not None and sub.extraction_job_id in jobs:
            out[sub.opportunity_id] = jobs[sub.extraction_job_id]
    return out


def load_submissions_for_opportunities(
    db: Session,
    *,
    opportunity_ids: Sequence[UUID],
) -> dict[UUID, OpportunitySubmission]:
    """Batch-load submission metadata by opportunity_id (zero N+1 queries)."""
    if not opportunity_ids:
        return {}
    subs = db.scalars(
        select(OpportunitySubmission)
        .where(OpportunitySubmission.opportunity_id.in_(list(opportunity_ids)))
        .order_by(OpportunitySubmission.created_at.desc())
    ).all()
    out: dict[UUID, OpportunitySubmission] = {}
    for sub in subs:
        if sub.opportunity_id is not None and sub.opportunity_id not in out:
            out[sub.opportunity_id] = sub
    return out


def list_all_opportunities_for_audit(db: Session) -> list[Opportunity]:
    """Load all non-archived opportunities cleanly for deterministic catalog evaluation."""
    return list(
        db.scalars(
            select(Opportunity)
            .options(
                selectinload(Opportunity.category),
                selectinload(Opportunity.primary_source),
                selectinload(Opportunity.opportunity_skills).selectinload(OpportunitySkill.skill),
            )
            .where(Opportunity.archived_at.is_(None))
            .order_by(Opportunity.created_at.asc(), Opportunity.id.asc())
        ).all()
    )


def load_sources_map(db: Session) -> dict[UUID, OpportunitySource]:
    """Load configured ingestion sources indexed by ID."""
    return {src.id: src for src in db.scalars(select(OpportunitySource)).all()}
