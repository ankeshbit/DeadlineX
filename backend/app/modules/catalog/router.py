"""HTTP endpoints for catalog categories, skills typeahead, and public filter metadata."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.rate_limit import enforce_rate_limit
from app.core.security import allow_public, get_current_user
from app.modules.catalog.schemas import CategoryListOut, FilterMetaOut, SkillListOut
from app.modules.catalog.service import (
    get_filters_meta,
    list_active_categories,
    list_skills_typeahead,
)
from app.modules.users.models import User

router = APIRouter(prefix="/v1", tags=["catalog"])


@router.get("/skills", response_model=SkillListOut)
def read_skills(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    q: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SkillListOut:
    """Search active skills with case-insensitive typeahead matching and pagination."""
    enforce_rate_limit(
        settings,
        scope="discovery_read",
        subject_id=f"user:{current_user.id}",
        max_requests=settings.rate_limit_discovery_max_requests,
        window_seconds=settings.rate_limit_discovery_window_seconds,
        message="Too many skill search requests.",
    )
    return list_skills_typeahead(db, q=q, limit=limit, offset=offset)


@router.get("/categories", response_model=CategoryListOut)
def read_categories(
    _public: Annotated[None, Depends(allow_public)],
    db: Annotated[Session, Depends(get_db)],
) -> CategoryListOut:
    """List active opportunity categories."""
    return list_active_categories(db)


@router.get("/filters/meta", response_model=FilterMetaOut)
def read_filters_meta(
    _public: Annotated[None, Depends(allow_public)],
    db: Annotated[Session, Depends(get_db)],
) -> FilterMetaOut:
    """Return active filter option counts for categories, work modes, and top skills."""
    return get_filters_meta(db)
