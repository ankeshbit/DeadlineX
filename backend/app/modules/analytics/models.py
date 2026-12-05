"""Lightweight product analytics events model (PRD §19.1)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import ForeignKey, Index, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, CreatedAtMixin, UUIDPrimaryKeyMixin


class Event(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Tracked behavioral and feedback events (e.g., eligibility mismatch feedback)."""

    __tablename__ = "events"
    __table_args__ = (
        Index("ix_events_name_created", "name", text("created_at DESC")),
        Index("ix_events_user_created", "user_id", text("created_at DESC")),
    )

    user_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    properties: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
