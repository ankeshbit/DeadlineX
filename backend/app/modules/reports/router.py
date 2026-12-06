"""HTTP endpoints for student opportunity reporting and administrative moderation."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.rate_limit import enforce_rate_limit
from app.core.security import (
    extract_request_audit_metadata,
    get_current_user,
    require_admin,
    require_verified,
)
from app.modules.reports import service
from app.modules.reports.schemas import (
    AdminReportDetailOut,
    AdminReportDismissIn,
    AdminReportListOut,
    AdminReportOut,
    AdminReportResolveIn,
    AdminReportStatusIn,
    AdminReportSummaryOut,
    ReportCreateIn,
    ReportListOut,
    ReportOut,
    ReportReasonLiteral,
    ReportSortLiteral,
    ReportStatusLiteral,
)
from app.modules.users.models import User

router = APIRouter(tags=["reports"])


def _handle_report_submission(
    *,
    request: Request,
    opportunity_id: UUID,
    payload: ReportCreateIn,
    verified_user: User,
    db: Session,
    settings: Settings,
) -> ReportOut:
    enforce_rate_limit(
        settings,
        scope="report_submit",
        subject_id=f"user:{verified_user.id}",
        max_requests=settings.rate_limit_report_submit_max_requests,
        window_seconds=settings.rate_limit_report_submit_window_seconds,
        message="Daily report submission limit reached.",
    )
    ip, user_agent = extract_request_audit_metadata(request)
    return service.submit_opportunity_report(
        db,
        opportunity_id=opportunity_id,
        reporter_user_id=verified_user.id,
        payload=payload,
        ip=ip,
        user_agent=user_agent,
    )


@router.post(
    "/v1/opportunities/{opportunity_id}/reports",
    response_model=ReportOut,
    status_code=status.HTTP_201_CREATED,
)
def submit_report(
    request: Request,
    opportunity_id: UUID,
    payload: ReportCreateIn,
    verified_user: Annotated[User, Depends(require_verified)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ReportOut:
    """Submit a verified student report against an existing public opportunity."""
    return _handle_report_submission(
        request=request,
        opportunity_id=opportunity_id,
        payload=payload,
        verified_user=verified_user,
        db=db,
        settings=settings,
    )


@router.post(
    "/v1/opportunities/{opportunity_id}/report",
    response_model=ReportOut,
    status_code=status.HTTP_201_CREATED,
)
def submit_report_alias(
    request: Request,
    opportunity_id: UUID,
    payload: ReportCreateIn,
    verified_user: Annotated[User, Depends(require_verified)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ReportOut:
    """Backward-compatible PRD §14.2 singular alias for report submission."""
    return _handle_report_submission(
        request=request,
        opportunity_id=opportunity_id,
        payload=payload,
        verified_user=verified_user,
        db=db,
        settings=settings,
    )


@router.get("/v1/me/reports", response_model=ReportListOut)
def read_my_reports(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    status_filter: Annotated[ReportStatusLiteral | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ReportListOut:
    """List reports submitted by the authenticated student without admin notes or others' PII."""
    return service.list_my_reports(
        db,
        user_id=current_user.id,
        status_filter=status_filter,
        limit=limit,
        offset=offset,
    )


@router.get("/v1/admin/reports/summary", response_model=AdminReportSummaryOut)
def read_admin_reports_summary(
    _admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminReportSummaryOut:
    """Return aggregate queue metrics for the admin moderation dashboard."""
    return service.get_admin_report_summary(db)


@router.get("/v1/admin/reports", response_model=AdminReportListOut)
def read_admin_reports(
    _admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    status_filter: Annotated[ReportStatusLiteral | None, Query(alias="status")] = None,
    reason: Annotated[ReportReasonLiteral | None, Query()] = None,
    date_from: Annotated[str | None, Query(max_length=64)] = None,
    date_to: Annotated[str | None, Query(max_length=64)] = None,
    opportunity_id: Annotated[UUID | None, Query()] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    sort: Annotated[ReportSortLiteral, Query()] = "priority",
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AdminReportListOut:
    """List filtered and priority-sorted reports for administrative investigation."""
    return service.list_admin_reports(
        db,
        status_filter=status_filter,
        reason=reason,
        date_from=date_from,
        date_to=date_to,
        opportunity_id=opportunity_id,
        q=q,
        sort=sort,
        limit=limit,
        offset=offset,
    )


@router.get("/v1/admin/reports/{report_id}", response_model=AdminReportDetailOut)
def read_admin_report_detail(
    report_id: UUID,
    _admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminReportDetailOut:
    """Inspect a report alongside full opportunity verification history and sibling reports."""
    return service.get_admin_report_detail(db, report_id=report_id)


@router.patch("/v1/admin/reports/{report_id}/status", response_model=AdminReportOut)
def patch_admin_report_status(
    request: Request,
    report_id: UUID,
    payload: AdminReportStatusIn,
    admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminReportOut:
    """Mark a report open or under_review and update moderation notes."""
    ip, user_agent = extract_request_audit_metadata(request)
    return service.update_admin_report_status(
        db,
        report_id=report_id,
        admin_user_id=admin_user.id,
        payload=payload,
        ip=ip,
        user_agent=user_agent,
    )


@router.post("/v1/admin/reports/{report_id}/resolve", response_model=AdminReportDetailOut)
def resolve_admin_report_endpoint(
    request: Request,
    report_id: UUID,
    payload: AdminReportResolveIn,
    admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminReportDetailOut:
    """Resolve an active report cleanly with optional opportunity correction/expiry/hiding."""
    ip, user_agent = extract_request_audit_metadata(request)
    return service.resolve_admin_report(
        db,
        report_id=report_id,
        admin_user_id=admin_user.id,
        payload=payload,
        ip=ip,
        user_agent=user_agent,
    )


@router.post("/v1/admin/reports/{report_id}/dismiss", response_model=AdminReportDetailOut)
def dismiss_admin_report_endpoint(
    request: Request,
    report_id: UUID,
    payload: AdminReportDismissIn,
    admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminReportDetailOut:
    """Dismiss a report cleanly and restore opportunity visibility if below threshold."""
    ip, user_agent = extract_request_audit_metadata(request)
    return service.dismiss_admin_report(
        db,
        report_id=report_id,
        admin_user_id=admin_user.id,
        payload=payload,
        ip=ip,
        user_agent=user_agent,
    )
