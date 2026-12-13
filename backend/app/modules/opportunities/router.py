"""Public and student-facing HTTP endpoints for verified opportunity discovery."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.rate_limit import enforce_rate_limit, get_rate_limit_subject_key
from app.core.security import get_optional_current_user
from app.modules.opportunities.schemas import (
    OpportunityDetailOut,
    OpportunityPageOut,
    OpportunitySortLiteral,
)
from app.modules.opportunities.service import (
    get_public_opportunity_detail,
    list_public_opportunities,
)
from app.modules.users.models import User

router = APIRouter(prefix="/v1/opportunities", tags=["opportunities"])


def _merge_list_param(request: Request, name: str, values: list[str] | None) -> list[str] | None:
    """Support both ?key=val and ?key[]=val array query parameter formats."""
    combined = list(values or [])
    combined.extend(request.query_params.getlist(f"{name}[]"))
    return combined or None


@router.get("", response_model=OpportunityPageOut)
def read_opportunities(
    request: Request,
    _optional_user: Annotated[User | None, Depends(get_optional_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    q: Annotated[str | None, Query(max_length=200)] = None,
    category: Annotated[list[str] | None, Query()] = None,
    deadline_from: Annotated[str | None, Query(max_length=64)] = None,
    deadline_to: Annotated[str | None, Query(max_length=64)] = None,
    deadline_within_days: Annotated[int | None, Query(ge=1, le=365)] = None,
    no_deadline: Annotated[bool, Query()] = False,
    location: Annotated[str | None, Query(max_length=120)] = None,
    geographic_scope: Annotated[list[str] | None, Query()] = None,
    work_mode: Annotated[list[str] | None, Query()] = None,
    skill: Annotated[list[str] | None, Query()] = None,
    eligibility: Annotated[list[str] | None, Query()] = None,
    min_score: Annotated[int | None, Query(ge=0, le=100)] = None,
    sort: Annotated[OpportunitySortLiteral, Query()] = "newest",
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    cursor: Annotated[str | None, Query(max_length=2048)] = None,
) -> OpportunityPageOut:
    """Browse and filter verified, unexpired, non-archived opportunities."""
    enforce_rate_limit(
        settings,
        scope="discovery_read",
        subject_id=get_rate_limit_subject_key(
            request, user_id=_optional_user.id if _optional_user is not None else None
        ),
        max_requests=settings.rate_limit_discovery_max_requests,
        window_seconds=settings.rate_limit_discovery_window_seconds,
        message="Too many discovery requests.",
    )
    return list_public_opportunities(
        db,
        settings=settings,
        current_user_id=_optional_user.id if _optional_user is not None else None,
        q=q,
        categories=_merge_list_param(request, "category", category),
        deadline_from=deadline_from,
        deadline_to=deadline_to,
        deadline_within_days=deadline_within_days,
        no_deadline=no_deadline,
        location=location,
        geographic_scope=_merge_list_param(request, "geographic_scope", geographic_scope),
        work_modes=_merge_list_param(request, "work_mode", work_mode),
        skills=_merge_list_param(request, "skill", skill),
        eligibility=_merge_list_param(request, "eligibility", eligibility),
        min_score=min_score,
        sort=sort,
        limit=limit,
        cursor=cursor,
    )


@router.get("/{opportunity_id}", response_model=OpportunityDetailOut)
def read_opportunity_detail(
    opportunity_id: UUID,
    _optional_user: Annotated[User | None, Depends(get_optional_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> OpportunityDetailOut:
    """Fetch detailed information for a verified, non-scam reported, or expired opportunity."""
    return get_public_opportunity_detail(
        db,
        opportunity_id=opportunity_id,
        current_user_id=_optional_user.id if _optional_user is not None else None,
    )
