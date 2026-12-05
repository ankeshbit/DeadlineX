"""Categories and normalized skills catalog models."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sqlalchemy import Boolean, Integer, Text, text
from sqlalchemy.dialects.postgresql import ARRAY, CITEXT, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.modules.opportunities.models import Opportunity, OpportunitySkill
    from app.modules.profiles.models import UserSkill


class Skill(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Canonical skill dictionary with alias list for typeahead and extraction."""

    __tablename__ = "skills"

    name: Mapped[str] = mapped_column(CITEXT, nullable=False, unique=True)
    slug: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    aliases: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, default=list, server_default=text("'{}'")
    )

    user_skills: Mapped[list[UserSkill]] = relationship("UserSkill", back_populates="skill")
    opportunity_skills: Mapped[list[OpportunitySkill]] = relationship(
        "OpportunitySkill", back_populates="skill"
    )


class Category(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Extensible opportunity categories with optional JSON attribute schemas."""

    __tablename__ = "categories"

    slug: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    attribute_schema: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    sort_order: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )

    opportunities: Mapped[list[Opportunity]] = relationship(
        "Opportunity", back_populates="category"
    )
