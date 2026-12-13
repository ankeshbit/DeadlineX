"""Administrative HTTP endpoints for ingestion source management and candidate review."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.rate_limit import enforce_rate_limit
from app.core.security import extract_request_audit_metadata, require_admin
from app.ingestion.fetcher import DnsResolverFn, SafeFetcher, default_dns_resolver
from app.modules.sources import service
from app.modules.sources.schemas import (
    SourceCreateIn,
    SourceDetailOut,
    SourceListOut,
    SourceOut,
    SourceRunListOut,
    SourceRunOut,
    SourceTypeLiteral,
    SourceUpdateIn,
    SubmissionApproveIn,
    SubmissionDetailOut,
    SubmissionGeoScopeLiteral,
    SubmissionListOut,
    SubmissionMarkDuplicateIn,
    SubmissionRejectIn,
    SubmissionStatusLiteral,
)
from app.modules.users.models import User

router = APIRouter(prefix="/v1/admin", tags=["admin-ingestion"])


def get_ingestion_dns_resolver() -> DnsResolverFn:
    """Dependency providing DNS resolver used for SSRF validation on source URLs."""
    return default_dns_resolver


def get_ingestion_fetcher(settings: Annotated[Settings, Depends(get_settings)]) -> SafeFetcher:
    """Dependency providing bounded SSRF-safe HTTP fetcher for manual source runs."""
    return SafeFetcher(
        connect_timeout=settings.ingestion_connect_timeout_seconds,
        read_timeout=settings.ingestion_read_timeout_seconds,
        max_response_bytes=settings.ingestion_max_response_bytes,
        max_redirects=settings.ingestion_max_redirects,
        user_agent=settings.ingestion_user_agent,
        allowed_domains=settings.ingestion_allowed_domain_list or None,
    )


@router.get("/sources", response_model=SourceListOut)
def read_admin_sources(
    _admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    enabled: Annotated[bool | None, Query()] = None,
    source_type: Annotated[SourceTypeLiteral | None, Query()] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SourceListOut:
    """List configured opportunity ingestion sources with secret config fields redacted."""
    return service.list_sources(
        db,
        enabled=enabled,
        source_type=source_type,
        q=q,
        limit=limit,
        offset=offset,
    )


@router.get("/sources/{source_id}", response_model=SourceDetailOut)
def read_admin_source_detail(
    source_id: UUID,
    _admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> SourceDetailOut:
    """Retrieve a single ingestion source configuration and its recent runs."""
    return service.get_source_detail(db, source_id=source_id)


@router.post("/sources", response_model=SourceOut, status_code=status.HTTP_201_CREATED)
def create_admin_source(
    request: Request,
    payload: SourceCreateIn,
    admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    dns_resolver: Annotated[DnsResolverFn, Depends(get_ingestion_dns_resolver)],
) -> SourceOut:
    """Create an automated RSS/API/HTML ingestion source after SSRF and config validation."""
    ip, user_agent = extract_request_audit_metadata(request)
    return service.create_source(
        db,
        admin_user_id=admin_user.id,
        payload=payload,
        settings=settings,
        dns_resolver=dns_resolver,
        ip=ip,
        user_agent=user_agent,
    )


@router.patch("/sources/{source_id}", response_model=SourceOut)
def update_admin_source(
    request: Request,
    source_id: UUID,
    payload: SourceUpdateIn,
    admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    dns_resolver: Annotated[DnsResolverFn, Depends(get_ingestion_dns_resolver)],
) -> SourceOut:
    """Update a source configuration, terms review status, or enabled toggle."""
    ip, user_agent = extract_request_audit_metadata(request)
    return service.update_source(
        db,
        source_id=source_id,
        admin_user_id=admin_user.id,
        payload=payload,
        settings=settings,
        dns_resolver=dns_resolver,
        ip=ip,
        user_agent=user_agent,
    )


@router.post("/sources/{source_id}/run", response_model=SourceRunOut)
def trigger_admin_source_run(
    request: Request,
    source_id: UUID,
    admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    fetcher: Annotated[SafeFetcher, Depends(get_ingestion_fetcher)],
) -> SourceRunOut:
    """Execute a lock-protected manual ingestion run for an enabled source."""
    enforce_rate_limit(
        settings,
        scope="admin_source_run",
        subject_id=f"admin:{admin_user.id}",
        max_requests=settings.rate_limit_admin_run_max_requests,
        window_seconds=settings.rate_limit_admin_run_window_seconds,
        message="Too many manual ingestion run requests.",
    )
    ip, user_agent = extract_request_audit_metadata(request)
    return service.trigger_source_run(
        db,
        source_id=source_id,
        admin_user_id=admin_user.id,
        fetcher=fetcher,
        settings=settings,
        ip=ip,
        user_agent=user_agent,
    )


@router.get("/sources/{source_id}/runs", response_model=SourceRunListOut)
def read_admin_source_runs(
    source_id: UUID,
    _admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SourceRunListOut:
    """List paginated ingestion run history for a source."""
    return service.list_source_runs(db, source_id=source_id, limit=limit, offset=offset)


@router.get("/ingestion/submissions", response_model=SubmissionListOut)
def read_ingestion_submissions(
    _admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    status_filter: Annotated[SubmissionStatusLiteral | None, Query(alias="status")] = None,
    source_id: Annotated[UUID | None, Query()] = None,
    geographic_scope: Annotated[SubmissionGeoScopeLiteral | None, Query()] = None,
    category: Annotated[str | None, Query(max_length=64)] = None,
    missing_deadline: Annotated[bool | None, Query()] = None,
    missing_eligibility: Annotated[bool | None, Query()] = None,
    duplicate_candidates: Annotated[bool | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SubmissionListOut:
    """List staged ingestion submissions for admin verification and duplicate resolution."""
    return service.list_submissions(
        db,
        status_filter=status_filter,
        source_id=source_id,
        geographic_scope=geographic_scope,
        category=category,
        missing_deadline=missing_deadline,
        missing_eligibility=missing_eligibility,
        duplicate_candidates=duplicate_candidates,
        limit=limit,
        offset=offset,
    )


@router.get("/ingestion/submissions/{submission_id}", response_model=SubmissionDetailOut)
def read_ingestion_submission_detail(
    submission_id: UUID,
    _admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> SubmissionDetailOut:
    """Inspect a staged submission with raw provenance, extraction trace, and duplicate info."""
    return service.get_submission_detail(db, submission_id=submission_id)


@router.post("/ingestion/submissions/{submission_id}/approve", response_model=SubmissionDetailOut)
def approve_ingestion_submission(
    request: Request,
    submission_id: UUID,
    payload: SubmissionApproveIn,
    admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> SubmissionDetailOut:
    """Review, optionally edit, and publish a staged submission cleanly."""
    ip, user_agent = extract_request_audit_metadata(request)
    return service.approve_submission(
        db,
        submission_id=submission_id,
        admin_user_id=admin_user.id,
        payload=payload,
        ip=ip,
        user_agent=user_agent,
    )


@router.post("/ingestion/submissions/{submission_id}/reject", response_model=SubmissionDetailOut)
def reject_ingestion_submission(
    request: Request,
    submission_id: UUID,
    payload: SubmissionRejectIn,
    admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> SubmissionDetailOut:
    """Reject a staged submission and any linked pending opportunity."""
    ip, user_agent = extract_request_audit_metadata(request)
    return service.reject_submission(
        db,
        submission_id=submission_id,
        admin_user_id=admin_user.id,
        payload=payload,
        ip=ip,
        user_agent=user_agent,
    )


@router.post(
    "/ingestion/submissions/{submission_id}/mark-duplicate",
    response_model=SubmissionDetailOut,
)
def mark_ingestion_submission_duplicate(
    request: Request,
    submission_id: UUID,
    payload: SubmissionMarkDuplicateIn,
    admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> SubmissionDetailOut:
    """Mark an ingested submission as duplicate of an existing opportunity."""
    ip, user_agent = extract_request_audit_metadata(request)
    return service.mark_submission_duplicate(
        db,
        submission_id=submission_id,
        admin_user_id=admin_user.id,
        payload=payload,
        ip=ip,
        user_agent=user_agent,
    )
