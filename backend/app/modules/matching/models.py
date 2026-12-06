"""Persisted per-(user, opportunity) eligibility match results (DEC-006)."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, CreatedAtMixin

if TYPE_CHECKING:
    from app.modules.opportunities.models import Opportunity
    from app.modules.users.models import User


class UserOpportunityMatch(CreatedAtMixin, Base):
    """Cached rule-based eligibility status, score, and explanation per user & opportunity."""

    __tablename__ = "user_opportunity_matches"
    __table_args__ = (
        CheckConstraint(
            "eligibility_status IN ('eligible', 'possibly_eligible', 'not_eligible', 'unknown')",
            name="eligibility_status_valid",
        ),
        CheckConstraint("score BETWEEN 0 AND 100", name="score_range"),
        Index(
            "ix_user_opportunity_matches_ranking",
            "user_id",
            "eligibility_status",
            text("score DESC"),
        ),
        Index(
            "ix_user_opportunity_matches_user_score",
            "user_id",
            text("score DESC"),
        ),
        Index(
            "ix_user_opportunity_matches_opportunity_id",
            "opportunity_id",
        ),
    )

    user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    opportunity_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("opportunities.id", ondelete="CASCADE"),
        primary_key=True,
    )
    eligibility_status: Mapped[str] = mapped_column(Text, nullable=False)
    score: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    reasons: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    score_breakdown: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    missing_info: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    algorithm_version: Mapped[str] = mapped_column(
        Text, nullable=False, default="1.0.0", server_default=text("'1.0.0'")
    )
    profile_version: Mapped[int] = mapped_column(Integer, nullable=False)
    opportunity_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    user: Mapped[User] = relationship("User", back_populates="opportunity_matches")
    opportunity: Mapped[Opportunity] = relationship("Opportunity", back_populates="user_matches")
