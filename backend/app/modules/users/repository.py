"""PostgreSQL queries for User entities."""

from typing import Literal
from uuid import UUID

from sqlalchemy import select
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
) -> User:
    """Idempotently insert or update a Firebase-authenticated user without changing role/status."""
    now = utcnow()
    stmt = (
        pg_insert(User)
        .values(
            firebase_uid=firebase_uid,
            email=email,
            email_verified=email_verified,
            role="student",
            status="active",
            last_login_at=now,
        )
        .on_conflict_do_update(
            index_elements=[User.firebase_uid],
            set_={
                "email": email,
                "email_verified": email_verified,
                "last_login_at": now,
                "updated_at": now,
            },
        )
        .returning(User)
    )
    return db.scalars(stmt.execution_options(populate_existing=True)).one()


def set_role(db: Session, *, user: User, role: Literal["student", "admin"]) -> User:
    """Update a user's PostgreSQL role and flush."""
    user.role = role
    db.flush()
    return user
