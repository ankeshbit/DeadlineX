"""HTTP endpoints for student profile, onboarding status, skills, and notification settings."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import get_current_user
from app.modules.profiles.schemas import (
    OnboardingStatusOut,
    ProfileOut,
    ProfilePatch,
    SettingsOut,
    SettingsPatch,
    UserSkillsOut,
    UserSkillsPut,
)
from app.modules.profiles.service import (
    get_onboarding_status,
    get_profile,
    get_settings,
    patch_profile,
    patch_settings,
    remove_skill,
    replace_skills,
)
from app.modules.users.models import User

router = APIRouter(prefix="/v1/me", tags=["profiles"])


@router.get("/profile", response_model=ProfileOut)
def read_profile(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ProfileOut:
    """Read the authenticated student's profile and onboarding state."""
    return get_profile(db, user_id=current_user.id)


@router.patch("/profile", response_model=ProfileOut)
def update_profile(
    payload: ProfilePatch,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ProfileOut:
    """Partially update academic details, preferences, or onboarding step."""
    return patch_profile(db, user_id=current_user.id, payload=payload)


@router.get("/onboarding", response_model=OnboardingStatusOut)
def read_onboarding_status(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> OnboardingStatusOut:
    """Return server-computed onboarding completion status and missing required fields."""
    return get_onboarding_status(db, user_id=current_user.id)


@router.put("/skills", response_model=UserSkillsOut)
def replace_my_skills(
    payload: UserSkillsPut,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> UserSkillsOut:
    """Replace the authenticated student's skill set (max 30 unique skills)."""
    return replace_skills(db, user_id=current_user.id, payload=payload)


@router.delete("/skills/{skill_id}", response_model=UserSkillsOut)
def remove_my_skill(
    skill_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> UserSkillsOut:
    """Remove a single skill assignment from the authenticated student's profile."""
    return remove_skill(db, user_id=current_user.id, skill_id=skill_id)


@router.get("/settings", response_model=SettingsOut)
def read_settings(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> SettingsOut:
    """Read timezone, reminder defaults, and notification channel preferences."""
    return get_settings(db, user_id=current_user.id)


@router.patch("/settings", response_model=SettingsOut)
def update_settings(
    payload: SettingsPatch,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> SettingsOut:
    """Partially update timezone, reminder defaults, or notification preferences."""
    return patch_settings(db, user_id=current_user.id, payload=payload)
