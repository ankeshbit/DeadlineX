"""PostgreSQL queries for User entities."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, selectinload

from app.core.time import utcnow
from app.modules.users.models import User


def get_by_id(db: Session, *, user_id: UUID) -> User | None:
    """Fetch a User by primary key."""
    return db.scalar(select(User).where(User.id == user_id))


def get_by_id_with_profile(db: Session, *, user_id: UUID) -> User | None:
    """Fetch a User with its 1:1 UserProfile eagerly loaded."""
    stmt = select(User).options(selectinload(User.profile)).where(User.id == user_id)
    return db.scalar(stmt)


def get_by_firebase_uid(db: Session, *, firebase_uid: str) -> User | None:
    """Fetch a User by verified Firebase UID."""
    return db.scalar(select(User).where(User.firebase_uid == firebase_uid))


def get_status_by_firebase_uid(db: Session, *, firebase_uid: str) -> str | None:
    """Fetch only a User's status by Firebase UID without hydrating an ORM instance."""
    return db.scalar(select(User.status).where(User.firebase_uid == firebase_uid))


def get_by_email(db: Session, *, email: str) -> User | None:
    """Fetch a User by email (case-insensitive via PostgreSQL CITEXT)."""
    return db.scalar(select(User).where(User.email == email.strip()))


def upsert_synced_user(
    db: Session,
    *,
    firebase_uid: str,
    email: str,
    email_verified: bool,
    age_confirmed_at: datetime | None = None,
    age_confirmed_minimum: int | None = None,
) -> User:
    """Idempotently insert or update a Firebase-authenticated user without changing role/status."""
    now = utcnow()
    insert_values: dict[str, object] = {
        "firebase_uid": firebase_uid,
        "email": email,
        "email_verified": email_verified,
        "role": "student",
        "status": "active",
        "last_login_at": now,
    }
    update_set: dict[str, object] = {
        "email": email,
        "email_verified": email_verified,
        "last_login_at": now,
        "updated_at": now,
    }
    if age_confirmed_at is not None and age_confirmed_minimum is not None:
        insert_values["age_confirmed_at"] = age_confirmed_at
        insert_values["age_confirmed_minimum"] = age_confirmed_minimum
        update_set["age_confirmed_at"] = func.coalesce(User.age_confirmed_at, age_confirmed_at)
        update_set["age_confirmed_minimum"] = func.greatest(
            func.coalesce(User.age_confirmed_minimum, 0), age_confirmed_minimum
        )

    stmt = (
        pg_insert(User)
        .values(**insert_values)
        .on_conflict_do_update(
            index_elements=[User.firebase_uid],
            set_=update_set,
        )
        .returning(User)
    )
    return db.scalars(stmt.execution_options(populate_existing=True)).one()


def set_role(db: Session, *, user: User, role: Literal["student", "admin"]) -> User:
    """Update a user's PostgreSQL role and flush."""
    user.role = role
    db.flush()
    return user
