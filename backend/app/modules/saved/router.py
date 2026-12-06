"""Authenticated HTTP endpoints for saving and listing bookmarked opportunities."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.security import get_current_user
from app.modules.saved import service
from app.modules.saved.schemas import (
    SavedOpportunityPageOut,
    SavedSortLiteral,
    SavedStatusOut,
)
from app.modules.users.models import User

router = APIRouter(tags=["saved"])


def _merge_list_param(request: Request, name: str, values: list[str] | None) -> list[str] | None:
    """Support both ?key=val and ?key[]=val array query parameter conventions."""
    combined = list(values or [])
    combined.extend(request.query_params.getlist(f"{name}[]"))
    return combined or None


@router.post("/v1/me/saved-opportunities/{opportunity_id}", response_model=SavedStatusOut)
def save_my_opportunity(
    opportunity_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> SavedStatusOut:
    """Bookmark an active public opportunity idempotently for the authenticated student."""
    return service.save_opportunity(
        db,
        user_id=current_user.id,
        opportunity_id=opportunity_id,
    )


@router.delete(
    "/v1/me/saved-opportunities/{opportunity_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def unsave_my_opportunity(
    opportunity_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    """Remove an owned saved bookmark idempotently without modifying tracker applications."""
    service.unsave_opportunity(
        db,
        user_id=current_user.id,
        opportunity_id=opportunity_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/v1/me/saved-opportunities", response_model=SavedOpportunityPageOut)
def list_my_saved_opportunities(
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    q: Annotated[str | None, Query(max_length=200)] = None,
    category: Annotated[list[str] | None, Query()] = None,
    deadline_from: Annotated[str | None, Query(max_length=64)] = None,
    deadline_to: Annotated[str | None, Query(max_length=64)] = None,
    deadline_within_days: Annotated[int | None, Query(ge=1, le=365)] = None,
    no_deadline: Annotated[bool, Query()] = False,
    sort: Annotated[SavedSortLiteral, Query()] = "saved_at",
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    cursor: Annotated[str | None, Query(max_length=2048)] = None,
) -> SavedOpportunityPageOut:
    """List saved opportunities scoped strictly to the authenticated student."""
    return service.list_saved_opportunities(
        db,
        settings=settings,
        user_id=current_user.id,
        q=q,
        categories=_merge_list_param(request, "category", category),
        deadline_from=deadline_from,
        deadline_to=deadline_to,
        deadline_within_days=deadline_within_days,
        no_deadline=no_deadline,
        sort=sort,
        limit=limit,
        cursor=cursor,
    )


# PRD §14.2 backward-compatible route aliases for /v1/me/saved
@router.put("/v1/me/saved/{opportunity_id}", response_model=SavedStatusOut)
def save_my_opportunity_alias(
    opportunity_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> SavedStatusOut:
    """Idempotent alias matching PRD §14.2 for bookmarking an opportunity."""
    return service.save_opportunity(
        db,
        user_id=current_user.id,
        opportunity_id=opportunity_id,
    )


@router.delete(
    "/v1/me/saved/{opportunity_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def unsave_my_opportunity_alias(
    opportunity_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    """Idempotent alias matching PRD §14.2 for unsaving an opportunity."""
    service.unsave_opportunity(
        db,
        user_id=current_user.id,
        opportunity_id=opportunity_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/v1/me/saved", response_model=SavedOpportunityPageOut)
def list_my_saved_opportunities_alias(
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    q: Annotated[str | None, Query(max_length=200)] = None,
    category: Annotated[list[str] | None, Query()] = None,
    deadline_from: Annotated[str | None, Query(max_length=64)] = None,
    deadline_to: Annotated[str | None, Query(max_length=64)] = None,
    deadline_within_days: Annotated[int | None, Query(ge=1, le=365)] = None,
    no_deadline: Annotated[bool, Query()] = False,
    sort: Annotated[SavedSortLiteral, Query()] = "saved_at",
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    cursor: Annotated[str | None, Query(max_length=2048)] = None,
) -> SavedOpportunityPageOut:
    """Alias matching PRD §14.2 for listing saved opportunities."""
    return service.list_saved_opportunities(
        db,
        settings=settings,
        user_id=current_user.id,
        q=q,
        categories=_merge_list_param(request, "category", category),
        deadline_from=deadline_from,
        deadline_to=deadline_to,
        deadline_within_days=deadline_within_days,
        no_deadline=no_deadline,
        sort=sort,
        limit=limit,
        cursor=cursor,
    )
