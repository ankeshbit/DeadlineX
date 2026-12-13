"""Administrative HTTP endpoints for opportunity creation, editing, and publishing."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import extract_request_audit_metadata, require_admin
from app.modules.admin import analytics as admin_analytics
from app.modules.admin import audit as admin_audit
from app.modules.admin import service as admin_service
from app.modules.audit.schemas import OpportunityExpireIn, OpportunityMarkDuplicateIn
from app.modules.opportunities.schemas import (
    AdminOpportunityDetailOut,
    AdminOpportunityListOut,
    AdminOpportunityOut,
    OpportunityApproveIn,
    OpportunityCreateIn,
    OpportunityRejectIn,
    OpportunityUpdateIn,
    VerificationStatusLiteral,
)
from app.modules.users.models import User

router = APIRouter(prefix="/v1/admin/opportunities", tags=["admin"])


@router.get("", response_model=AdminOpportunityListOut)
def read_admin_opportunities(
    _admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    status_filter: Annotated[VerificationStatusLiteral | None, Query(alias="status")] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    sort: Annotated[Literal["confidence", "newest", "deadline"], Query()] = "newest",
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AdminOpportunityListOut:
    """List opportunities across verification statuses for the admin queue."""
    return admin_service.list_opportunities(
        db,
        status_filter=status_filter,
        q=q,
        sort=sort,
        limit=limit,
        offset=offset,
    )


@router.get("/{opportunity_id}", response_model=AdminOpportunityDetailOut)
def read_admin_opportunity_detail(
    opportunity_id: UUID,
    _admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminOpportunityDetailOut:
    """Inspect a single opportunity with verification history."""
    return admin_service.get_opportunity_detail(db, opportunity_id=opportunity_id)


@router.post("", response_model=AdminOpportunityOut, status_code=status.HTTP_201_CREATED)
def create_admin_opportunity(
    request: Request,
    payload: OpportunityCreateIn,
    admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminOpportunityOut:
    """Create a manual opportunity in pending_verification status."""
    ip, user_agent = extract_request_audit_metadata(request)
    return admin_service.create_opportunity(
        db,
        admin_user_id=admin_user.id,
        payload=payload,
        ip=ip,
        user_agent=user_agent,
    )


@router.patch("/{opportunity_id}", response_model=AdminOpportunityOut)
def update_admin_opportunity(
    request: Request,
    opportunity_id: UUID,
    payload: OpportunityUpdateIn,
    admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminOpportunityOut:
    """Edit an opportunity with optimistic version concurrency checks."""
    ip, user_agent = extract_request_audit_metadata(request)
    return admin_service.update_opportunity(
        db,
        opportunity_id=opportunity_id,
        admin_user_id=admin_user.id,
        payload=payload,
        ip=ip,
        user_agent=user_agent,
    )


@router.post("/{opportunity_id}/approve", response_model=AdminOpportunityOut)
def approve_admin_opportunity(
    request: Request,
    opportunity_id: UUID,
    payload: OpportunityApproveIn,
    admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminOpportunityOut:
    """Approve and publish an opportunity to verified status."""
    ip, user_agent = extract_request_audit_metadata(request)
    return admin_service.approve_opportunity(
        db,
        opportunity_id=opportunity_id,
        admin_user_id=admin_user.id,
        payload=payload,
        ip=ip,
        user_agent=user_agent,
    )


@router.post("/{opportunity_id}/reject", response_model=AdminOpportunityOut)
def reject_admin_opportunity(
    request: Request,
    opportunity_id: UUID,
    payload: OpportunityRejectIn,
    admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminOpportunityOut:
    """Reject an opportunity with a required reason."""
    ip, user_agent = extract_request_audit_metadata(request)
    return admin_service.reject_opportunity(
        db,
        opportunity_id=opportunity_id,
        admin_user_id=admin_user.id,
        payload=payload,
        ip=ip,
        user_agent=user_agent,
    )


@router.post("/{opportunity_id}/expire", response_model=AdminOpportunityOut)
def expire_admin_opportunity(
    request: Request,
    opportunity_id: UUID,
    payload: OpportunityExpireIn,
    admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminOpportunityOut:
    """Mark an opportunity expired cleanly while preserving bookmarks and application history."""
    ip, user_agent = extract_request_audit_metadata(request)
    return admin_service.expire_opportunity(
        db,
        opportunity_id=opportunity_id,
        admin_user_id=admin_user.id,
        version=payload.version,
        reason=payload.reason,
        ip=ip,
        user_agent=user_agent,
    )


@router.post("/{opportunity_id}/mark-duplicate", response_model=AdminOpportunityOut)
def mark_admin_opportunity_duplicate(
    request: Request,
    opportunity_id: UUID,
    payload: OpportunityMarkDuplicateIn,
    admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminOpportunityOut:
    """Link an opportunity as duplicate of a canonical opportunity without deleting records."""
    ip, user_agent = extract_request_audit_metadata(request)
    return admin_service.mark_opportunity_duplicate(
        db,
        opportunity_id=opportunity_id,
        admin_user_id=admin_user.id,
        version=payload.version,
        duplicate_of_opportunity_id=payload.duplicate_of_opportunity_id,
        reason=payload.reason,
        ip=ip,
        user_agent=user_agent,
    )


insights_router = APIRouter(prefix="/v1/admin", tags=["admin"])


@insights_router.get("/audit-logs", response_model=admin_audit.AdminAuditLogListOut)
def read_admin_audit_logs(
    _admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    action: Annotated[str | None, Query(max_length=120)] = None,
    actor_user_id: Annotated[UUID | None, Query()] = None,
    entity_type: Annotated[str | None, Query(max_length=80)] = None,
    entity_id: Annotated[UUID | None, Query()] = None,
    date_from: Annotated[str | None, Query(max_length=64)] = None,
    date_to: Annotated[str | None, Query(max_length=64)] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    sort: Annotated[Literal["newest", "oldest"], Query()] = "newest",
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> admin_audit.AdminAuditLogListOut:
    """List redacted immutable audit log entries with filters and pagination."""
    return admin_audit.list_audit_logs(
        db,
        action=action,
        actor_user_id=actor_user_id,
        entity_type=entity_type,
        entity_id=entity_id,
        date_from=date_from,
        date_to=date_to,
        q=q,
        sort=sort,
        limit=limit,
        offset=offset,
    )


@insights_router.get("/audit-logs/{audit_id}", response_model=admin_audit.AdminAuditLogOut)
def read_admin_audit_log_detail(
    audit_id: UUID,
    _admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> admin_audit.AdminAuditLogOut:
    """Inspect a single redacted audit log entry."""
    return admin_audit.get_audit_log_detail(db, audit_id=audit_id)


@insights_router.get(
    "/analytics/overview",
    response_model=admin_analytics.AdminAnalyticsOverviewOut,
)
def read_admin_analytics_overview(
    _admin_user: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    date_from: Annotated[str | None, Query(max_length=64)] = None,
    date_to: Annotated[str | None, Query(max_length=64)] = None,
) -> admin_analytics.AdminAnalyticsOverviewOut:
    """Return SQL-aggregated platform totals, breakdowns, ingestion health, and window trends."""
    return admin_analytics.get_analytics_overview(
        db,
        date_from=date_from,
        date_to=date_to,
    )
