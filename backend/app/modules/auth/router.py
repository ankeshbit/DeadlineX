"""HTTP endpoints for authentication synchronization."""

from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import VerifiedFirebaseClaims, require_firebase_claims
from app.modules.auth.schemas import AuthSyncOut
from app.modules.auth.service import sync_authenticated_user

router = APIRouter(prefix="/v1/auth", tags=["auth"])


@router.post("/sync", response_model=AuthSyncOut, status_code=status.HTTP_200_OK)
def sync_user(
    claims: Annotated[VerifiedFirebaseClaims, Depends(require_firebase_claims)],
    db: Annotated[Session, Depends(get_db)],
) -> AuthSyncOut:
    """Verify Firebase token, upsert user + initial profile, and return auth state."""
    return sync_authenticated_user(db, claims=claims)
