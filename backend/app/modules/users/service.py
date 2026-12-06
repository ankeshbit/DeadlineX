"""Business logic for reading and deleting the authenticated user's account."""

import logging
from typing import Literal, cast
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.core.security import AccountLifecycleManager
from app.modules.admin.repository import create_audit_log
from app.modules.users.models import User
from app.modules.users.repository import get_by_id, get_by_id_with_profile
from app.modules.users.schemas import MeOut, UserProfileSummaryOut

logger = logging.getLogger(__name__)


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
        age_confirmed_at=user.age_confirmed_at,
        age_confirmed_minimum=user.age_confirmed_minimum,
        profile=profile_summary,
    )


def delete_my_account(
    db: Session,
    *,
    user_id: UUID,
    account_manager: AccountLifecycleManager,
) -> None:
    """Immediately hard-delete the user, cascading owned data and erasing Firebase identity.

    Order per DEC-007 & partial-failure resilience:
    1) Stage PII-free 'account_deleted' audit log and cascade DB deletion inside uncommitted tx.
    2) Revoke tokens + delete Firebase user idempotently (UserNotFoundError treated as success).
       Any Firebase failure rolls back the DB transaction and returns 502 so retry remains possible.
    3) Commit the PostgreSQL deletion.
    """
    user: User | None = get_by_id(db, user_id=user_id)
    if user is None:
        raise NotFoundError("User not found")

    firebase_uid = user.firebase_uid
    target_user_id = user.id

    try:
        create_audit_log(
            db,
            actor_user_id=None,
            action="account_deleted",
            entity_type="user",
            entity_id=target_user_id,
            before=None,
            after={"deletion_mode": "immediate_hard_delete"},
            ip=None,
            user_agent=None,
        )
        db.delete(user)
        db.flush()

        account_manager.revoke_and_delete_user(firebase_uid=firebase_uid)
        db.commit()
    except Exception:
        db.rollback()
        logger.warning(
            "Account deletion failed and rolled back cleanly",
            extra={"user_id": str(target_user_id)},
            exc_info=True,
        )
        raise
