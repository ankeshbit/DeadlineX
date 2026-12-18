"""Business logic for reading and deleting the authenticated user's account."""

import logging
from typing import Literal, cast
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.core.security import AccountLifecycleManager
from app.modules.admin.models import AuditLog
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
    """Safely and idempotently delete user DB state and Firebase identity.

    Order per DEC-007 & partial-failure resilience:
    1) Commit Transaction 1: mark users.status = 'deleted' (immediately blocking logins and
       API access via get_current_user) and record a PII-free 'account_deleted' audit log.
    2) Delete Firebase identity idempotently (UserNotFoundError treated as success). If Firebase
       fails, 502 is returned while the user remains in 'deleted' state for safe retry.
    3) Commit Transaction 2: hard-delete the PostgreSQL user row (cascading owned records).
       Retries on an already-'deleted' row skip duplicate audit logging and finish cleanup.
    """
    user: User | None = get_by_id(db, user_id=user_id)
    if user is None:
        raise NotFoundError("User not found")

    firebase_uid = user.firebase_uid
    target_user_id = user.id

    existing_audit_id = db.scalar(
        select(AuditLog.id)
        .where(
            AuditLog.entity_type == "user",
            AuditLog.entity_id == target_user_id,
            AuditLog.action == "account_deleted",
        )
        .limit(1)
    )
    if user.status != "deleted" or existing_audit_id is None:
        try:
            user.status = "deleted"
            if existing_audit_id is None:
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
            db.commit()
        except Exception:
            db.rollback()
            logger.warning(
                "Account deletion pre-delete status commit failed",
                extra={"user_id": str(target_user_id)},
                exc_info=True,
            )
            raise

    try:
        account_manager.revoke_and_delete_user(firebase_uid=firebase_uid)
    except Exception:
        logger.warning(
            "Firebase account deletion failed; user remains in deleted state for retry",
            extra={"user_id": str(target_user_id)},
            exc_info=True,
        )
        raise

    try:
        db.delete(user)
        db.commit()
    except Exception:
        db.rollback()
        logger.warning(
            "Account hard-delete commit failed after Firebase deletion; user remains blocked",
            extra={"user_id": str(target_user_id)},
            exc_info=True,
        )
        raise
