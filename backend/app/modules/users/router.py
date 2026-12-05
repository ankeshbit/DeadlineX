"""HTTP endpoints for the current authenticated user."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import get_current_user
from app.modules.users.models import User
from app.modules.users.schemas import MeOut
from app.modules.users.service import get_me

router = APIRouter(prefix="/v1", tags=["users"])


@router.get("/me", response_model=MeOut)
def read_me(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> MeOut:
    """Return the authenticated user's account and profile summary."""
    return get_me(db, user_id=current_user.id)
