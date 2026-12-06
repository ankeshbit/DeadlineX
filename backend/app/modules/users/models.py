"""User entity linked to Firebase identity (no passwords stored)."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, DateTime, SmallInteger, Text, text
from sqlalchemy.dialects.postgresql import CITEXT
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.modules.applications.models import Application
    from app.modules.matching.models import UserOpportunityMatch
    from app.modules.notifications.models import Notification, NotificationPreference
    from app.modules.profiles.models import UserProfile, UserSkill
    from app.modules.reminders.models import Reminder
    from app.modules.saved.models import SavedOpportunity


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Application user record keyed by Firebase UID."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('student', 'admin')", name="role_valid"),
        CheckConstraint("status IN ('active', 'suspended', 'deleted')", name="status_valid"),
        CheckConstraint(
            "(age_confirmed_at IS NULL AND age_confirmed_minimum IS NULL) "
            "OR (age_confirmed_at IS NOT NULL AND age_confirmed_minimum BETWEEN 13 AND 100)",
            name="age_confirmation_pair",
        ),
    )

    firebase_uid: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    email: Mapped[str] = mapped_column(CITEXT, nullable=False, unique=True)
    email_verified: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    role: Mapped[str] = mapped_column(
        Text, nullable=False, default="student", server_default=text("'student'")
    )
    status: Mapped[str] = mapped_column(
        Text, nullable=False, default="active", server_default=text("'active'")
    )
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    age_confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    age_confirmed_minimum: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)

    profile: Mapped[UserProfile | None] = relationship(
        "UserProfile",
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    user_skills: Mapped[list[UserSkill]] = relationship(
        "UserSkill",
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    saved_opportunities: Mapped[list[SavedOpportunity]] = relationship(
        "SavedOpportunity",
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    applications: Mapped[list[Application]] = relationship(
        "Application",
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    reminders: Mapped[list[Reminder]] = relationship(
        "Reminder",
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    notifications: Mapped[list[Notification]] = relationship(
        "Notification",
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    notification_preferences: Mapped[list[NotificationPreference]] = relationship(
        "NotificationPreference",
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    opportunity_matches: Mapped[list[UserOpportunityMatch]] = relationship(
        "UserOpportunityMatch",
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
