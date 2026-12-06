"""Business logic for atomic Firebase-to-PostgreSQL user synchronization."""

from datetime import datetime
from typing import Literal, cast

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AppError, ConflictError, UnauthorizedError
from app.core.security import VerifiedFirebaseClaims
from app.core.time import utcnow
from app.modules.auth.schemas import AuthSyncIn, AuthSyncOut
from app.modules.profiles.repository import upsert_initial_profile
from app.modules.users.repository import (
    get_by_firebase_uid,
    upsert_synced_user,
)


def sync_authenticated_user(
    db: Session,
    *,
    claims: VerifiedFirebaseClaims,
    settings: Settings | None = None,
    payload: AuthSyncIn | None = None,
) -> AuthSyncOut:
    """Atomically synchronize a Firebase user and initial UserProfile into PostgreSQL."""
    resolved_settings = settings or get_settings()
    existing_user = get_by_firebase_uid(db, firebase_uid=claims.uid)
    if existing_user is not None and existing_user.status != "active":
        raise UnauthorizedError("Account is not active", code="invalid_token")

    confirmed_at: datetime | None = None
    confirmed_min: int | None = None
    if resolved_settings.minimum_age is not None:
        required_age = resolved_settings.minimum_age
        already_confirmed = (
            existing_user is not None
            and existing_user.age_confirmed_at is not None
            and (existing_user.age_confirmed_minimum or 0) >= required_age
        )
        if not already_confirmed:
            if payload is None or not payload.age_confirmed:
                raise AppError(
                    f"Confirmation that you are at least {required_age} years old is required.",
                    code="age_confirmation_required",
                    status_code=422,
                )
            confirmed_at = utcnow()
            confirmed_min = required_age

    try:
        user = upsert_synced_user(
            db,
            firebase_uid=claims.uid,
            email=claims.email,
            email_verified=claims.email_verified,
            age_confirmed_at=confirmed_at,
            age_confirmed_minimum=confirmed_min,
        )
        if user.status != "active":
            db.rollback()
            raise UnauthorizedError("Account is not active", code="invalid_token")

        profile = upsert_initial_profile(
            db,
            user_id=user.id,
            full_name=claims.name,
        )
        db.commit()
    except (UnauthorizedError, AppError):
        raise
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(
            "An account with this email already exists",
            code="conflict",
        ) from exc
    except Exception:
        db.rollback()
        raise

    return AuthSyncOut(
        id=user.id,
        email=user.email,
        email_verified=user.email_verified,
        role=cast(Literal["student", "admin"], user.role),
        onboarding_completed=profile.onboarding_completed_at is not None,
        age_confirmed_at=user.age_confirmed_at,
        age_confirmed_minimum=user.age_confirmed_minimum,
    )
