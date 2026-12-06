"""Student application tracker and status transition history models."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.modules.opportunities.models import Opportunity
    from app.modules.users.models import User


class Application(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Per-user application tracking record for an opportunity."""

    __tablename__ = "applications"
    __table_args__ = (
        CheckConstraint(
            "status IN ("
            "'interested', 'saved', 'preparing', 'applied', "
            "'shortlisted', 'interviewing', 'selected', 'rejected', 'expired'"
            ")",
            name="status_valid",
        ),
        CheckConstraint(
            "notes IS NULL OR char_length(notes) <= 5000",
            name="notes_max_len",
        ),
        UniqueConstraint("user_id", "opportunity_id", name="uq_applications_user_opp"),
        Index("ix_applications_user_status", "user_id", "status"),
        Index("ix_applications_user_updated", "user_id", text("updated_at DESC")),
        Index("ix_applications_user_applied", "user_id", text("applied_at DESC")),
        Index("ix_applications_opportunity_id", "opportunity_id"),
    )

    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    opportunity_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("opportunities.id", ondelete="RESTRICT"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        Text, nullable=False, default="interested", server_default=text("'interested'")
    )
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    application_url: Mapped[str | None] = mapped_column(Text, nullable=True)

    user: Mapped[User] = relationship("User", back_populates="applications")
    opportunity: Mapped[Opportunity] = relationship("Opportunity", back_populates="applications")
    history: Mapped[list[ApplicationStatusHistory]] = relationship(
        "ApplicationStatusHistory",
        back_populates="application",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class ApplicationStatusHistory(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Append-only status change timeline for an application."""

    __tablename__ = "application_status_history"
    __table_args__ = (
        Index("ix_application_status_history_app_changed", "application_id", "changed_at"),
        Index("ix_application_status_history_actor_user_id", "actor_user_id"),
    )

    application_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("applications.id", ondelete="CASCADE"),
        nullable=False,
    )
    actor_user_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    from_status: Mapped[str | None] = mapped_column(Text, nullable=True)
    to_status: Mapped[str] = mapped_column(Text, nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    application: Mapped[Application] = relationship("Application", back_populates="history")
