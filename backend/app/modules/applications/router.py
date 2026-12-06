"""Authenticated HTTP endpoints for the student application tracker and dashboard summary."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.security import get_current_user
from app.modules.applications import service
from app.modules.applications.schemas import (
    ApplicationCreateIn,
    ApplicationDetailOut,
    ApplicationPageOut,
    ApplicationSortLiteral,
    ApplicationUpdateIn,
    TrackerSummaryOut,
)
from app.modules.users.models import User

router = APIRouter(tags=["applications"])


def _merge_list_param(request: Request, name: str, values: list[str] | None) -> list[str] | None:
    """Support both ?key=val and ?key[]=val array query parameter conventions."""
    combined = list(values or [])
    combined.extend(request.query_params.getlist(f"{name}[]"))
    return combined or None


@router.get("/v1/me/tracker-summary", response_model=TrackerSummaryOut)
def read_my_tracker_summary(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> TrackerSummaryOut:
    """Return dashboard counts, upcoming tracked deadlines, and recent updates for the student."""
    return service.get_tracker_summary(db, user_id=current_user.id)


@router.post(
    "/v1/me/applications",
    response_model=ApplicationDetailOut,
    status_code=status.HTTP_201_CREATED,
)
def create_my_application(
    payload: ApplicationCreateIn,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ApplicationDetailOut:
    """Start tracking an active public opportunity with an initial status history entry."""
    return service.create_application(
        db,
        user_id=current_user.id,
        payload=payload,
    )


@router.get("/v1/me/applications", response_model=ApplicationPageOut)
def list_my_applications(
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    status_filter: Annotated[list[str] | None, Query(alias="status")] = None,
    category: Annotated[list[str] | None, Query()] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    sort: Annotated[ApplicationSortLiteral, Query()] = "updated_at",
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    cursor: Annotated[str | None, Query(max_length=2048)] = None,
) -> ApplicationPageOut:
    """List tracked applications owned by the authenticated student."""
    return service.list_applications(
        db,
        settings=settings,
        user_id=current_user.id,
        statuses=_merge_list_param(request, "status", status_filter),
        categories=_merge_list_param(request, "category", category),
        q=q,
        sort=sort,
        limit=limit,
        cursor=cursor,
    )


@router.get("/v1/me/applications/{application_id}", response_model=ApplicationDetailOut)
def read_my_application_detail(
    application_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ApplicationDetailOut:
    """Fetch an owned application record along with its chronological status history."""
    return service.get_application_detail(
        db,
        user_id=current_user.id,
        application_id=application_id,
    )


@router.patch("/v1/me/applications/{application_id}", response_model=ApplicationDetailOut)
def update_my_application(
    application_id: UUID,
    payload: ApplicationUpdateIn,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ApplicationDetailOut:
    """Update status, applied date, notes, or personal application URL for an owned entry."""
    return service.update_application(
        db,
        user_id=current_user.id,
        application_id=application_id,
        payload=payload,
    )


@router.delete(
    "/v1/me/applications/{application_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def delete_my_application(
    application_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    """Stop tracking and delete an owned application record."""
    service.delete_application(
        db,
        user_id=current_user.id,
        application_id=application_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
