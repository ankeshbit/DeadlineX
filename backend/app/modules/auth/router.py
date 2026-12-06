"""HTTP endpoints for authentication synchronization."""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.rate_limit import enforce_rate_limit
from app.core.security import VerifiedFirebaseClaims, require_firebase_claims
from app.modules.auth.schemas import AuthSyncIn, AuthSyncOut
from app.modules.auth.service import sync_authenticated_user

router = APIRouter(prefix="/v1/auth", tags=["auth"])


@router.post("/sync", response_model=AuthSyncOut, status_code=status.HTTP_200_OK)
def sync_user(
    claims: Annotated[VerifiedFirebaseClaims, Depends(require_firebase_claims)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    payload: Annotated[AuthSyncIn | None, Body()] = None,
) -> AuthSyncOut:
    """Verify Firebase token, upsert user + initial profile, and return auth state."""
    enforce_rate_limit(
        settings,
        scope="auth_sync",
        subject_id=f"uid:{claims.uid}",
        max_requests=settings.rate_limit_auth_sync_max_requests,
        window_seconds=settings.rate_limit_auth_sync_window_seconds,
        message="Too many authentication sync requests.",
    )
    return sync_authenticated_user(db, claims=claims, settings=settings, payload=payload)
