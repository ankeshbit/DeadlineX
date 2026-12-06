"""HTTP endpoints for the current authenticated user."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.rate_limit import enforce_rate_limit
from app.core.security import (
    AccountLifecycleManager,
    get_account_lifecycle_manager,
    get_current_user,
)
from app.modules.users.models import User
from app.modules.users.schemas import AccountDeleteIn, MeOut
from app.modules.users.service import delete_my_account, get_me

router = APIRouter(prefix="/v1", tags=["users"])


@router.get("/me", response_model=MeOut)
def read_me(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> MeOut:
    """Return the authenticated user's account and profile summary."""
    return get_me(db, user_id=current_user.id)


@router.delete(
    "/me",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def delete_me(
    _payload: AccountDeleteIn,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    account_manager: Annotated[AccountLifecycleManager, Depends(get_account_lifecycle_manager)],
) -> Response:
    """Immediately hard-delete the authenticated account after explicit DELETE confirmation."""
    enforce_rate_limit(
        settings,
        scope="account_delete",
        subject_id=f"user:{current_user.id}",
        max_requests=settings.rate_limit_account_delete_max_requests,
        window_seconds=settings.rate_limit_account_delete_window_seconds,
        message="Too many account deletion requests.",
    )
    delete_my_account(
        db,
        user_id=current_user.id,
        account_manager=account_manager,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
