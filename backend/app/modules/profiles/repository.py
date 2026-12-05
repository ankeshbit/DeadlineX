"""PostgreSQL queries for UserProfile records."""

from uuid import UUID

from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.modules.profiles.models import UserProfile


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
