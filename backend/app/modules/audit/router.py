"""Admin-only HTTP endpoints for opportunity quality audit dashboard & exports."""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.rate_limit import enforce_rate_limit
from app.core.security import extract_request_audit_metadata, require_admin
from app.modules.audit import service
from app.modules.audit.schemas import (
    ApplyCorrectionsIn,
    AuditLinkStatusLiteral,
    AuditOpportunityListOut,
    AuditOpportunityRowOut,
    AuditRunIn,
    AuditRunResultOut,
    AuditStatusLiteral,
    DeadlineQualityLiteral,
    RecommendedActionLiteral,
    RiskLevelLiteral,
    SourceTrustLiteral,
)
from app.modules.opportunities.schemas import VerificationStatusLiteral
from app.modules.users.models import User

router = APIRouter(prefix="/v1/admin/audit", tags=["admin-audit"])


@router.get("/opportunities", response_model=AuditOpportunityListOut)
def read_audited_opportunities(
    _admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    category: Annotated[str | None, Query(max_length=64)] = None,
    organization: Annotated[str | None, Query(max_length=160)] = None,
    source_id: Annotated[UUID | None, Query()] = None,
    geographic_scope: Annotated[str | None, Query(max_length=32)] = None,
    audit_status: Annotated[AuditStatusLiteral | None, Query()] = None,
    source_trust: Annotated[SourceTrustLiteral | None, Query()] = None,
    deadline_quality: Annotated[DeadlineQualityLiteral | None, Query()] = None,
    link_status: Annotated[AuditLinkStatusLiteral | None, Query()] = None,
    duplicate_candidates: Annotated[bool | None, Query()] = None,
    missing_deadline: Annotated[bool | None, Query()] = None,
    missing_eligibility: Annotated[bool | None, Query()] = None,
    expired_only: Annotated[bool | None, Query()] = None,
    risk_level: Annotated[RiskLevelLiteral | None, Query()] = None,
    recommended_action: Annotated[RecommendedActionLiteral | None, Query()] = None,
    verification_status: Annotated[VerificationStatusLiteral | None, Query()] = None,
    min_score: Annotated[int | None, Query(ge=0, le=100)] = None,
    max_score: Annotated[int | None, Query(ge=0, le=100)] = None,
    has_corrections: Annotated[bool | None, Query()] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    sort: Annotated[
        Literal["score_desc", "score_asc", "deadline", "updated_desc", "newest"], Query()
    ] = "score_desc",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AuditOpportunityListOut:
    """List audited opportunities with filters, score breakdown, warnings, and proposals."""
    return service.list_audited_opportunities(
        db,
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
        sort=sort,
        limit=limit,
        offset=offset,
    )


@router.get("/opportunities/{opportunity_id}", response_model=AuditOpportunityRowOut)
def read_audited_opportunity_detail(
    opportunity_id: UUID,
    _admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AuditOpportunityRowOut:
    """Return full quality audit details, evidence, and correction proposals for one opportunity."""
    return service.get_audited_opportunity_detail(db, opportunity_id=opportunity_id)


@router.post("/run", response_model=AuditRunResultOut)
def trigger_opportunity_audit_run(
    request: Request,
    payload: AuditRunIn,
    admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuditRunResultOut:
    """Recompute deterministic opportunity quality audits across all active/pending records."""
    enforce_rate_limit(
        settings,
        scope="admin_audit_run",
        subject_id=f"admin:{admin_user.id}",
        max_requests=settings.rate_limit_admin_run_max_requests,
        window_seconds=settings.rate_limit_admin_run_window_seconds,
        message="Too many audit run requests.",
    )
    ip, user_agent = extract_request_audit_metadata(request)
    return service.run_opportunity_audit(
        db,
        admin_user_id=admin_user.id,
        check_live_urls=payload.check_live_urls,
        limit_urls=payload.limit_urls,
        ip=ip,
        user_agent=user_agent,
    )


@router.post(
    "/opportunities/{opportunity_id}/apply-corrections",
    response_model=AuditOpportunityRowOut,
)
def apply_audit_corrections_endpoint(
    request: Request,
    opportunity_id: UUID,
    payload: ApplyCorrectionsIn,
    admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AuditOpportunityRowOut:
    """Apply explicitly selected audit correction proposals via the standard edit workflow."""
    ip, user_agent = extract_request_audit_metadata(request)
    return service.apply_audit_corrections(
        db,
        opportunity_id=opportunity_id,
        admin_user_id=admin_user.id,
        payload=payload,
        ip=ip,
        user_agent=user_agent,
    )


@router.get("/export.json")
def export_audits_json(
    _admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    """Download deterministic PII-free JSON inventory of all audited opportunities."""
    body = service.render_audit_export_json(db)
    return Response(
        content=body,
        media_type="application/json",
        headers={
            "Content-Disposition": 'attachment; filename="deadlinex-opportunity-audit.json"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/export.csv")
def export_audits_csv(
    _admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    """Download deterministic PII-free CSV spreadsheet of all audited opportunities."""
    body = service.render_audit_export_csv(db)
    return Response(
        content=body,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="deadlinex-opportunity-audit.csv"',
            "Cache-Control": "no-store",
        },
    )
