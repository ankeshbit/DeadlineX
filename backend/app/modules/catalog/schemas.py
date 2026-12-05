"""Pydantic schemas for catalog categories, skills, and filter metadata."""

from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class SkillOut(BaseModel):
    """Canonical skill item returned by typeahead and profile endpoints."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str
    aliases: list[str]


class SkillListOut(BaseModel):
    """Paginated response payload for GET /v1/skills."""

    items: list[SkillOut]
    total: int
    limit: int
    offset: int


class CategoryOut(BaseModel):
    """Active opportunity category returned by GET /v1/categories."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    slug: str
    name: str
    sort_order: int
    attribute_schema: dict[str, Any] | None = None


class CategoryListOut(BaseModel):
    """Response payload for GET /v1/categories."""

    items: list[CategoryOut]


class FilterCategoryCountOut(BaseModel):
    """Active category option with verified non-expired opportunity count."""

    id: UUID
    slug: str
    name: str
    count: int


class FilterWorkModeCountOut(BaseModel):
    """Work mode option with verified non-expired opportunity count."""

    work_mode: Literal["remote", "onsite", "hybrid"]
    count: int


class FilterSkillCountOut(BaseModel):
    """Skill option with verified non-expired opportunity count."""

    id: UUID
    name: str
    slug: str
    count: int


class FilterMetaOut(BaseModel):
    """Response payload for GET /v1/filters/meta."""

    categories: list[FilterCategoryCountOut]
    work_modes: list[FilterWorkModeCountOut]
    top_skills: list[FilterSkillCountOut]
