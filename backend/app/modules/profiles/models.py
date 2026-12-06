"""Student profile and skill association models."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, CreatedAtMixin, TimestampMixin

if TYPE_CHECKING:
    from app.modules.catalog.models import Skill
    from app.modules.users.models import User


class UserProfile(TimestampMixin, Base):
    """1:1 academic profile, onboarding state, and notification settings per user."""

    __tablename__ = "user_profiles"
    __table_args__ = (
        CheckConstraint(
            "full_name IS NULL OR (char_length(full_name) >= 1 AND char_length(full_name) <= 120)",
            name="full_name_length",
        ),
        CheckConstraint(
            "degree IS NULL OR degree IN "
            "('btech', 'be', 'bca', 'mca', 'bsc', 'msc', 'mba', 'other')",
            name="degree_valid",
        ),
        CheckConstraint(
            "current_year IS NULL OR current_year BETWEEN 1 AND 6",
            name="current_year_range",
        ),
        CheckConstraint(
            "graduation_year IS NULL OR graduation_year BETWEEN 2020 AND 2040",
            name="graduation_year_range",
        ),
        CheckConstraint(
            "work_mode_pref IS NULL OR work_mode_pref IN ('remote', 'onsite', 'hybrid', 'any')",
            name="work_mode_pref_valid",
        ),
        CheckConstraint(
            "email_digest_day IS NULL OR email_digest_day BETWEEN 0 AND 6",
            name="email_digest_day_range",
        ),
    )

    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    full_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    college: Mapped[str | None] = mapped_column(Text, nullable=True)
    degree: Mapped[str | None] = mapped_column(Text, nullable=True)
    branch: Mapped[str | None] = mapped_column(Text, nullable=True)
    current_year: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    graduation_year: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    interests: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, default=list, server_default=text("'{}'")
    )
    preferred_category_ids: Mapped[list[UUID]] = mapped_column(
        ARRAY(PG_UUID(as_uuid=True)),
        nullable=False,
        default=list,
        server_default=text("'{}'"),
    )
    preferred_locations: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, default=list, server_default=text("'{}'")
    )
    work_mode_pref: Mapped[str | None] = mapped_column(Text, nullable=True)
    timezone: Mapped[str] = mapped_column(
        Text, nullable=False, default="Asia/Kolkata", server_default=text("'Asia/Kolkata'")
    )
    reminder_defaults: Mapped[list[int]] = mapped_column(
        JSONB,
        nullable=False,
        default=lambda: [10080, 4320, 1440, 0],
        server_default=text("'[10080, 4320, 1440, 0]'::jsonb"),
    )
    reminders_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    remind_saved_opportunities: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    remind_tracked_applications: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    email_digest_day: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    profile_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    onboarding_step: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=0, server_default=text("0")
    )
    onboarding_completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    user: Mapped[User] = relationship("User", back_populates="profile")


class UserSkill(CreatedAtMixin, Base):
    """Many-to-many join between users and normalized skills."""

    __tablename__ = "user_skills"
    __table_args__ = (Index("ix_user_skills_skill_id", "skill_id"),)

    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    skill_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("skills.id", ondelete="RESTRICT"),
        primary_key=True,
    )

    user: Mapped[User] = relationship("User", back_populates="user_skills")
    skill: Mapped[Skill] = relationship("Skill", back_populates="user_skills")
