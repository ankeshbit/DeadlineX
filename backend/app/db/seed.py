"""Idempotent baseline seed data for categories and curated skills."""

import logging
from typing import TypedDict

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

import app.models  # noqa: F401 - ensure all ORM mappers are registered
from app.core.db import session_scope
from app.modules.catalog.models import Category, Skill

logger = logging.getLogger(__name__)


class CategorySeed(TypedDict):
    slug: str
    name: str
    sort_order: int
    attribute_schema: dict[str, object]


class SkillSeed(TypedDict):
    slug: str
    name: str
    aliases: list[str]


DEFAULT_CATEGORIES: list[CategorySeed] = [
    {
        "slug": "internships",
        "name": "Internships",
        "sort_order": 1,
        "attribute_schema": {
            "type": "object",
            "properties": {
                "stipend": {"type": "string"},
                "duration_months": {"type": "integer", "minimum": 1},
            },
        },
    },
    {
        "slug": "hackathons",
        "name": "Hackathons",
        "sort_order": 2,
        "attribute_schema": {
            "type": "object",
            "properties": {
                "prize_pool": {"type": "string"},
                "team_size_max": {"type": "integer", "minimum": 1},
            },
        },
    },
    {
        "slug": "scholarships",
        "name": "Scholarships",
        "sort_order": 3,
        "attribute_schema": {
            "type": "object",
            "properties": {
                "award_amount": {"type": "string"},
                "renewable": {"type": "boolean"},
            },
        },
    },
]

DEFAULT_SKILLS: list[SkillSeed] = [
    {"slug": "python", "name": "Python", "aliases": ["py", "python3"]},
    {"slug": "java", "name": "Java", "aliases": ["core java"]},
    {"slug": "cpp", "name": "C++", "aliases": ["cpp", "cplusplus"]},
    {"slug": "c", "name": "C", "aliases": ["c programming"]},
    {"slug": "javascript", "name": "JavaScript", "aliases": ["js", "ecmascript"]},
    {"slug": "typescript", "name": "TypeScript", "aliases": ["ts"]},
    {"slug": "react", "name": "React", "aliases": ["reactjs", "react.js"]},
    {"slug": "nextjs", "name": "Next.js", "aliases": ["nextjs"]},
    {"slug": "nodejs", "name": "Node.js", "aliases": ["node", "nodejs"]},
    {"slug": "fastapi", "name": "FastAPI", "aliases": []},
    {"slug": "django", "name": "Django", "aliases": []},
    {"slug": "sql", "name": "SQL", "aliases": ["mysql", "rdbms"]},
    {"slug": "postgresql", "name": "PostgreSQL", "aliases": ["postgres"]},
    {"slug": "docker", "name": "Docker", "aliases": ["containers"]},
    {"slug": "kubernetes", "name": "Kubernetes", "aliases": ["k8s"]},
    {"slug": "git", "name": "Git", "aliases": ["github"]},
    {"slug": "machine-learning", "name": "Machine Learning", "aliases": ["ml"]},
    {"slug": "data-science", "name": "Data Science", "aliases": ["ds", "data analytics"]},
    {"slug": "aws", "name": "AWS", "aliases": ["amazon web services"]},
    {"slug": "go", "name": "Go", "aliases": ["golang"]},
    {"slug": "rust", "name": "Rust", "aliases": []},
    {"slug": "android", "name": "Android", "aliases": ["kotlin"]},
    {"slug": "flutter", "name": "Flutter", "aliases": ["dart"]},
    {"slug": "ui-ux-design", "name": "UI/UX Design", "aliases": ["figma", "ui/ux"]},
    {"slug": "cybersecurity", "name": "Cybersecurity", "aliases": ["infosec", "security"]},
]


def seed_catalog(session: Session) -> tuple[int, int]:
    """Insert default categories and curated skills idempotently."""
    cat_stmt = (
        pg_insert(Category)
        .values(DEFAULT_CATEGORIES)
        .on_conflict_do_nothing(index_elements=["slug"])
        .returning(Category.id)
    )
    inserted_cats = session.scalars(cat_stmt).all()

    skill_stmt = (
        pg_insert(Skill)
        .values(DEFAULT_SKILLS)
        .on_conflict_do_nothing(index_elements=["slug"])
        .returning(Skill.id)
    )
    inserted_skills = session.scalars(skill_stmt).all()

    return len(inserted_cats), len(inserted_skills)


def main() -> None:
    """CLI entrypoint for seeding baseline catalog data."""
    with session_scope() as session:
        cats, skills = seed_catalog(session)
        logger.info(
            "Catalog seed complete", extra={"categories_added": cats, "skills_added": skills}
        )


if __name__ == "__main__":
    main()
