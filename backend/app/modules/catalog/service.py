"""Business logic for catalog queries and skill/category resolution."""

from __future__ import annotations

from typing import Literal, cast
from uuid import UUID

from fastapi import status
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.time import utcnow
from app.modules.catalog import repository
from app.modules.catalog.models import Skill
from app.modules.catalog.schemas import (
    CategoryListOut,
    CategoryOut,
    FilterCategoryCountOut,
    FilterMetaOut,
    FilterSkillCountOut,
    FilterWorkModeCountOut,
    SkillListOut,
    SkillOut,
)


def list_skills_typeahead(
    db: Session,
    *,
    q: str | None = None,
    limit: int = 10,
    offset: int = 0,
) -> SkillListOut:
    """List matching skills ordered cleanly for typeahead search."""
    items, total = repository.search_skills(db, q=q, limit=limit, offset=offset)
    return SkillListOut(
        items=[SkillOut.model_validate(skill) for skill in items],
        total=total,
        limit=limit,
        offset=offset,
    )


def list_active_categories(db: Session) -> CategoryListOut:
    """Return all active opportunity categories."""
    categories = repository.list_active_categories(db)
    return CategoryListOut(
        items=[CategoryOut.model_validate(category) for category in categories],
    )


def get_filters_meta(db: Session) -> FilterMetaOut:
    """Return active category, work mode, and top skill counts for verified opportunities."""
    now = utcnow()
    cat_counts = repository.get_category_opportunity_counts(db, now=now)
    mode_counts = repository.get_work_mode_opportunity_counts(db, now=now)
    skill_counts = repository.get_top_skill_opportunity_counts(db, now=now, limit=20)

    return FilterMetaOut(
        categories=[
            FilterCategoryCountOut(
                id=category.id,
                slug=category.slug,
                name=category.name,
                count=count,
            )
            for category, count in cat_counts
        ],
        work_modes=[
            FilterWorkModeCountOut(
                work_mode=cast(Literal["remote", "onsite", "hybrid"], mode),
                count=mode_counts[mode],
            )
            for mode in ("remote", "onsite", "hybrid")
        ],
        top_skills=[
            FilterSkillCountOut(
                id=skill.id,
                name=skill.name,
                slug=skill.slug,
                count=count,
            )
            for skill, count in skill_counts
        ],
    )


def validate_active_category_ids(db: Session, *, category_ids: list[UUID]) -> list[UUID]:
    """Deduplicate and verify all category UUIDs reference active categories (DEC-010)."""
    deduped = list(dict.fromkeys(category_ids))
    if not deduped:
        return []

    active = repository.get_active_categories_by_ids(db, category_ids=deduped)
    active_ids = {cat.id for cat in active}
    invalid_ids = [str(cat_id) for cat_id in deduped if cat_id not in active_ids]
    if invalid_ids:
        raise AppError(
            "One or more category IDs are unknown or inactive",
            code="validation_error",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            details=[
                {
                    "field": "preferred_category_ids",
                    "issue": f"unknown or inactive category_id: {cat_id}",
                }
                for cat_id in invalid_ids
            ],
        )
    return deduped


def resolve_skills(
    db: Session,
    *,
    skill_ids: list[UUID],
    skill_names: list[str],
    max_skills: int = 30,
) -> list[Skill]:
    """Validate and deduplicate skills supplied by ID and/or case-insensitive name."""
    deduped_ids = list(dict.fromkeys(skill_ids))
    resolved_by_id: dict[UUID, Skill] = {}

    if deduped_ids:
        found_by_id = repository.get_skills_by_ids(db, skill_ids=deduped_ids)
        found_map = {skill.id: skill for skill in found_by_id}
        missing_ids = [str(skill_id) for skill_id in deduped_ids if skill_id not in found_map]
        if missing_ids:
            raise AppError(
                "One or more skill IDs do not exist",
                code="validation_error",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                details=[
                    {"field": "skill_ids", "issue": f"unknown skill_id: {sid}"}
                    for sid in missing_ids
                ],
            )
        for skill_id in deduped_ids:
            resolved_by_id[skill_id] = found_map[skill_id]

    if skill_names:
        normalized_names: list[str] = []
        seen_lower: set[str] = set()
        for raw in skill_names:
            cleaned = " ".join(raw.split())
            if not cleaned:
                raise AppError(
                    "Skill names must not be empty",
                    code="validation_error",
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    details=[{"field": "skill_names", "issue": "must not be blank"}],
                )
            lowered = cleaned.lower()
            if lowered not in seen_lower:
                seen_lower.add(lowered)
                normalized_names.append(cleaned)

        found_by_name = repository.get_skills_by_names_ci(db, names=normalized_names)
        name_map = {skill.name.lower(): skill for skill in found_by_name}
        missing_names = [name for name in normalized_names if name.lower() not in name_map]
        if missing_names:
            raise AppError(
                "One or more skill names do not exist",
                code="validation_error",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                details=[
                    {"field": "skill_names", "issue": f"unknown skill name: {name}"}
                    for name in missing_names
                ],
            )
        for name in normalized_names:
            skill = name_map[name.lower()]
            resolved_by_id[skill.id] = skill

    resolved = list(resolved_by_id.values())
    if len(resolved) > max_skills:
        raise AppError(
            f"At most {max_skills} skills may be assigned",
            code="validation_error",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            details=[{"field": "skills", "issue": f"must contain at most {max_skills} items"}],
        )
    return resolved
