"""Deadline reminder schedule model."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, Text, text
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.modules.opportunities.models import Opportunity
    from app.modules.users.models import User


class Reminder(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Scheduled default or custom deadline reminder per user and opportunity."""

    __tablename__ = "reminders"
    __table_args__ = (
        CheckConstraint("kind IN ('default', 'custom')", name="kind_valid"),
        CheckConstraint(
            "status IN ('scheduled', 'fired', 'cancelled', 'skipped')",
            name="status_valid",
        ),
        Index(
            "ix_reminders_scheduled_fire_at",
            "fire_at",
            postgresql_where=text("status = 'scheduled'"),
        ),
        Index(
            "uq_reminders_default_user_opp_offset",
            "user_id",
            "opportunity_id",
            "kind",
            "offset_minutes",
            unique=True,
            postgresql_where=text("kind = 'default' AND offset_minutes IS NOT NULL"),
        ),
    )

    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    opportunity_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("opportunities.id", ondelete="CASCADE"),
        nullable=False,
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    offset_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    deadline_snapshot: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    fire_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(
        Text, nullable=False, default="scheduled", server_default=text("'scheduled'")
    )
    dedupe_key: Mapped[str] = mapped_column(Text, nullable=False, unique=True)

    user: Mapped[User] = relationship("User", back_populates="reminders")
    opportunity: Mapped[Opportunity] = relationship("Opportunity", back_populates="reminders")
