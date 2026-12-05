"""Administrative HTTP endpoints for opportunity creation, editing, and publishing."""

import ipaddress
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import require_admin
from app.modules.admin import service as admin_service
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


def _request_metadata(request: Request) -> tuple[str | None, str | None]:
    raw_host = request.client.host if request.client else None
    client_ip: str | None = None
    if raw_host:
        try:
            client_ip = str(ipaddress.ip_address(raw_host))
        except ValueError:
            client_ip = None
    user_agent = request.headers.get("User-Agent")
    return client_ip, user_agent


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
    ip, user_agent = _request_metadata(request)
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
    ip, user_agent = _request_metadata(request)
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
    ip, user_agent = _request_metadata(request)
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
    ip, user_agent = _request_metadata(request)
    return admin_service.reject_opportunity(
        db,
        opportunity_id=opportunity_id,
        admin_user_id=admin_user.id,
        payload=payload,
        ip=ip,
        user_agent=user_agent,
    )
