"""Business logic for reading authenticated user state."""

from typing import Literal, cast
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.modules.users.repository import get_by_id_with_profile
from app.modules.users.schemas import MeOut, UserProfileSummaryOut


def get_me(db: Session, *, user_id: UUID) -> MeOut:
    """Return the authenticated user's account summary and profile."""
    user = get_by_id_with_profile(db, user_id=user_id)
    if user is None:
        raise NotFoundError("User not found")

    profile_summary = (
        UserProfileSummaryOut.model_validate(user.profile) if user.profile is not None else None
    )
    onboarding_completed = (
        user.profile is not None and user.profile.onboarding_completed_at is not None
    )

    return MeOut(
        id=user.id,
        email=user.email,
        email_verified=user.email_verified,
        role=cast(Literal["student", "admin"], user.role),
        status=cast(Literal["active", "suspended", "deleted"], user.status),
        onboarding_completed=onboarding_completed,
        profile=profile_summary,
    )
