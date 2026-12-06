"""Authenticated HTTP endpoints for personalized eligibility matching and recommendations."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.security import get_current_user
from app.modules.matching import service
from app.modules.matching.schemas import (
    MatchRefreshOut,
    MatchResultOut,
    MatchSortLiteral,
    UserMatchesPageOut,
)
from app.modules.users.models import User

router = APIRouter(tags=["matching"])


def _merge_list_param(request: Request, name: str, values: list[str] | None) -> list[str] | None:
    """Support both ?key=val and ?key[]=val array query parameter conventions."""
    combined = list(values or [])
    combined.extend(request.query_params.getlist(f"{name}[]"))
    return combined or None


@router.get("/v1/me/matches", response_model=UserMatchesPageOut)
def read_my_matches(
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    eligibility_status: Annotated[list[str] | None, Query()] = None,
    min_score: Annotated[int | None, Query(ge=0, le=100)] = None,
    sort: Annotated[MatchSortLiteral, Query()] = "score",
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    cursor: Annotated[str | None, Query(max_length=2048)] = None,
) -> UserMatchesPageOut:
    """List persisted match results for the student with filters and cursor pagination."""
    return service.list_user_matches(
        db,
        settings=settings,
        user_id=current_user.id,
        eligibility_statuses=_merge_list_param(request, "eligibility_status", eligibility_status),
        min_score=min_score,
        sort=sort,
        limit=limit,
        cursor=cursor,
    )


@router.post("/v1/me/matches/refresh", response_model=MatchRefreshOut)
def refresh_my_matches(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> MatchRefreshOut:
    """Recalculate persisted matches for the authenticated student."""
    return service.refresh_user_matches_for_endpoint(
        db,
        settings=settings,
        user_id=current_user.id,
    )


@router.get("/v1/me/matches/{opportunity_id}", response_model=MatchResultOut)
def read_my_match_for_opportunity_me_route(
    opportunity_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> MatchResultOut:
    """Return full match explanation for one opportunity scoped to the authenticated student."""
    return service.get_opportunity_match_for_user(
        db,
        user_id=current_user.id,
        opportunity_id=opportunity_id,
    )


@router.get("/v1/opportunities/{opportunity_id}/match", response_model=MatchResultOut)
def read_opportunity_match(
    opportunity_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> MatchResultOut:
    """Return full match explanation for the current student on an opportunity."""
    return service.get_opportunity_match_for_user(
        db,
        user_id=current_user.id,
        opportunity_id=opportunity_id,
    )
