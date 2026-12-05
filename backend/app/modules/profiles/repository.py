"""PostgreSQL queries for UserProfile, UserSkill, and NotificationPreference records."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.modules.catalog.models import Skill
from app.modules.notifications.models import NotificationPreference
from app.modules.profiles.models import UserProfile, UserSkill


def upsert_initial_profile(
    db: Session,
    *,
    user_id: UUID,
    full_name: str | None,
) -> UserProfile:
    """Ensure a 1:1 user_profiles row exists, initializing full_name only when unset."""
    now = utcnow()
    stmt = (
        pg_insert(UserProfile)
        .values(
            user_id=user_id,
            full_name=full_name,
        )
        .on_conflict_do_update(
            index_elements=[UserProfile.user_id],
            set_={
                "full_name": func.coalesce(UserProfile.full_name, full_name),
                "updated_at": now,
            },
        )
        .returning(UserProfile)
    )
    return db.scalars(stmt.execution_options(populate_existing=True)).one()


def get_profile_by_user_id(db: Session, *, user_id: UUID) -> UserProfile | None:
    """Fetch a UserProfile strictly scoped to user_id."""
    return db.scalar(select(UserProfile).where(UserProfile.user_id == user_id))


def get_user_skills(db: Session, *, user_id: UUID) -> list[Skill]:
    """Fetch all Skill records assigned to user_id ordered alphabetically by name."""
    stmt = (
        select(Skill)
        .join(UserSkill, UserSkill.skill_id == Skill.id)
        .where(UserSkill.user_id == user_id)
        .order_by(Skill.name.asc())
    )
    return list(db.scalars(stmt).all())


def replace_user_skills(
    db: Session,
    *,
    user_id: UUID,
    skill_ids: list[UUID],
) -> list[Skill]:
    """Atomically replace user_id's assigned skills without duplicates."""
    if not skill_ids:
        db.execute(delete(UserSkill).where(UserSkill.user_id == user_id))
    else:
        db.execute(
            delete(UserSkill).where(
                UserSkill.user_id == user_id,
                UserSkill.skill_id.notin_(skill_ids),
            )
        )
        now = utcnow()
        rows = [
            {"user_id": user_id, "skill_id": skill_id, "created_at": now} for skill_id in skill_ids
        ]
        db.execute(
            pg_insert(UserSkill)
            .values(rows)
            .on_conflict_do_nothing(index_elements=["user_id", "skill_id"])
        )

    db.flush()
    return get_user_skills(db, user_id=user_id)


def delete_user_skill(db: Session, *, user_id: UUID, skill_id: UUID) -> bool:
    """Delete a single user-owned skill assignment; return True if a row was removed."""
    deleted_id = db.scalar(
        delete(UserSkill)
        .where(
            UserSkill.user_id == user_id,
            UserSkill.skill_id == skill_id,
        )
        .returning(UserSkill.skill_id)
    )
    return deleted_id is not None


def increment_profile_version(db: Session, *, user_id: UUID) -> int:
    """Increment user_profiles.profile_version and return the new version."""
    stmt = (
        update(UserProfile)
        .where(UserProfile.user_id == user_id)
        .values(
            profile_version=UserProfile.profile_version + 1,
            updated_at=utcnow(),
        )
        .returning(UserProfile.profile_version)
    )
    return int(db.scalar(stmt) or 1)


def get_notification_preferences(db: Session, *, user_id: UUID) -> list[NotificationPreference]:
    """Fetch persisted notification preferences for user_id."""
    stmt = (
        select(NotificationPreference)
        .where(NotificationPreference.user_id == user_id)
        .order_by(NotificationPreference.type.asc(), NotificationPreference.channel.asc())
    )
    return list(db.scalars(stmt).all())


def upsert_notification_preferences(
    db: Session,
    *,
    user_id: UUID,
    preferences: list[tuple[str, str, bool]],
) -> None:
    """Upsert notification preference rows for user_id."""
    if not preferences:
        return
    now = utcnow()
    rows = [
        {
            "user_id": user_id,
            "type": pref_type,
            "channel": channel,
            "enabled": enabled,
            "created_at": now,
            "updated_at": now,
        }
        for pref_type, channel, enabled in preferences
    ]
    insert_stmt = pg_insert(NotificationPreference).values(rows)
    upsert_stmt = insert_stmt.on_conflict_do_update(
        index_elements=["user_id", "type", "channel"],
        set_={
            "enabled": insert_stmt.excluded.enabled,
            "updated_at": now,
        },
    )
    db.execute(upsert_stmt)
    db.flush()
