"""Business logic for atomic Firebase-to-PostgreSQL user synchronization."""

from typing import Literal, cast

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, UnauthorizedError
from app.core.security import VerifiedFirebaseClaims
from app.modules.auth.schemas import AuthSyncOut
from app.modules.profiles.repository import upsert_initial_profile
from app.modules.users.repository import get_status_by_firebase_uid, upsert_synced_user


def sync_authenticated_user(db: Session, *, claims: VerifiedFirebaseClaims) -> AuthSyncOut:
    """Atomically synchronize a Firebase user and initial UserProfile into PostgreSQL."""
    existing_status = get_status_by_firebase_uid(db, firebase_uid=claims.uid)
    if existing_status is not None and existing_status != "active":
        raise UnauthorizedError("Account is not active", code="invalid_token")

    try:
        user = upsert_synced_user(
            db,
            firebase_uid=claims.uid,
            email=claims.email,
            email_verified=claims.email_verified,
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
    except UnauthorizedError:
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
    )
