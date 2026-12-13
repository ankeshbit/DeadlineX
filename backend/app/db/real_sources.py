"""Curated, robots.txt-verified public internship sources and synchronization helpers.

All configured feeds use official, keyless, read-only public ATS developer APIs:
- Greenhouse Job Board API (https://developers.greenhouse.io/job-board.html)
- Lever Postings v0 API (https://github.com/lever/postings-api)

Sources are filtered deterministically for genuine internship roles using
word-boundary patterns and routed through the standard admin verification queue.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from sqlalchemy import delete, or_, select

import app.models  # noqa: F401 - register ORM mappers
from app.core.config import Settings, get_settings
from app.core.db import session_scope
from app.core.time import utcnow
from app.db.seed import seed_catalog
from app.ingestion.connectors.base import get_connector
from app.ingestion.fetcher import (
    DnsResolverFn,
    SafeFetcher,
    default_dns_resolver,
    validate_public_http_url,
)
from app.ingestion.pipeline import run_source_ingestion
from app.modules.catalog.models import Category
from app.modules.opportunities.models import Opportunity, OpportunitySubmission
from app.modules.sources.models import OpportunitySource

logger = logging.getLogger(__name__)

_INTERN_TITLE_REGEX = r"\b(intern|internship|internships|co-op|apprentice)\b"


@dataclass(frozen=True, slots=True)
class CuratedSourceSpec:
    """Declarative specification for an official, publicly authorized opportunity feed."""

    name: str
    base_url: str
    source_type: str
    connector_key: str
    config: dict[str, Any]
    fetch_interval_minutes: int
    rate_limit_per_minute: int
    terms_notes: str
    category_slug: str = "internships"


def _greenhouse_internship_config(*, organization: str, max_items: int = 100) -> dict[str, Any]:
    return {
        "max_items": max_items,
        "items_path": "jobs",
        "defaults": {
            "category": "internships",
            "organization": organization,
        },
        "filters": {
            "match": "any",
            "include_patterns": [
                {"field": "title", "regex": _INTERN_TITLE_REGEX},
            ],
        },
        "fields": {
            "external_id": "id",
            "title": "title",
            "source_url": "absolute_url",
            "application_url": "absolute_url",
            "location": "location.name",
            "deadline": "application_deadline",
            "published_at": "updated_at",
            "description": "content",
        },
    }


def _lever_internship_config(*, organization: str, max_items: int = 100) -> dict[str, Any]:
    return {
        "max_items": max_items,
        "defaults": {
            "category": "internships",
            "organization": organization,
        },
        "filters": {
            "match": "any",
            "include_patterns": [
                {"field": "text", "regex": _INTERN_TITLE_REGEX},
                {"field": "categories.commitment", "regex": _INTERN_TITLE_REGEX},
            ],
        },
        "fields": {
            "external_id": "id",
            "title": "text",
            "source_url": "hostedUrl",
            "application_url": "applyUrl",
            "location": "categories.location",
            "work_mode": "workplaceType",
            "published_at": "createdAt",
            "description": ["openingPlain", "descriptionBodyPlain", "additionalPlain"],
        },
    }


def _unstop_api_config(
    *,
    category_slug: str,
    max_items: int = 35,
    max_pages: int = 2,
    per_page: int = 25,
    default_country: str | None = "India",
    include_patterns: list[dict[str, str]] | None = None,
    exclude_patterns: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    defaults: dict[str, Any] = {"category": category_slug}
    if default_country:
        defaults["country"] = default_country
    filters_cfg: dict[str, Any] = {}
    if include_patterns or exclude_patterns:
        filters_cfg = {
            "match": "any",
            **({"include_patterns": include_patterns} if include_patterns else {}),
            **({"exclude_patterns": exclude_patterns} if exclude_patterns else {}),
        }
    return {
        "max_items": max_items,
        "partial_snapshot": True,
        "items_path": "data.data",
        "pagination": {
            "param": "page",
            "start": 1,
            "max_pages": max_pages,
            "per_page_param": "per_page",
            "per_page": per_page,
        },
        "defaults": defaults,
        **({"filters": filters_cfg} if filters_cfg else {}),
        "url_templates": {
            "external_id": "unstop-{value}",
            "source_url": "https://unstop.com/{value}",
            "application_url": "https://unstop.com/{value}",
        },
        "value_maps": {
            "work_mode": {
                "in_office": "onsite",
                "offline": "onsite",
                "wfh": "remote",
                "online": "remote",
                "hybrid": "hybrid",
            }
        },
        "fields": {
            "external_id": "id",
            "title": "title",
            "organization": "organisation.name",
            "source_url": "public_url",
            "application_url": "public_url",
            "description": "details",
            "deadline": "end_date",
            "published_at": "updated_at",
            "eligibility": "filters.name",
            "location": "jobDetail.locations",
            "city": "locations.city",
            "state": "locations.state",
            "country": "locations.country",
            "work_mode": "jobDetail.type" if category_slug == "internships" else "region",
            "skills": "required_skills.skill_name",
            "compensation_min": "jobDetail.min_salary",
            "compensation_max": "jobDetail.max_salary",
            "compensation_currency": "jobDetail.currency",
            "compensation_period": "jobDetail.pay_in",
        },
    }


_NON_TECH_ROLE_EXCLUDE = (
    r"\b(hr|human resources|talent acquisition|recruiter|recruitment|sales executive|"
    r"business development|telecaller|campus ambassador|digital marketing|content writer|"
    r"social media marketing|lead generation|cold calling)\b"
)
_WEBINAR_EXCLUDE = (
    r"\b(webinar|workshop|how to crack|crash course|counseling|free session|seminar)\b"
)


CURATED_REAL_SOURCES: tuple[CuratedSourceSpec, ...] = (
    CuratedSourceSpec(
        name="Groww Careers — Greenhouse Job Board API",
        base_url="https://boards-api.greenhouse.io/v1/boards/groww/jobs?content=true",
        source_type="api",
        connector_key="json_api_generic",
        config=_greenhouse_internship_config(organization="Groww"),
        fetch_interval_minutes=360,
        rate_limit_per_minute=10,
        terms_notes=(
            "Official public Greenhouse Job Board API (GET /v1/boards/groww/jobs?content=true). "
            "robots.txt permits API endpoints; attribution preserved via absolute_url."
        ),
    ),
    CuratedSourceSpec(
        name="Rubrik Careers — Greenhouse Job Board API",
        base_url="https://boards-api.greenhouse.io/v1/boards/rubrik/jobs?content=true",
        source_type="api",
        connector_key="json_api_generic",
        config=_greenhouse_internship_config(organization="Rubrik"),
        fetch_interval_minutes=360,
        rate_limit_per_minute=10,
        terms_notes=(
            "Official public Greenhouse Job Board API (GET /v1/boards/rubrik/jobs?content=true). "
            "robots.txt permits API endpoints; includes India and global internships."
        ),
    ),
    CuratedSourceSpec(
        name="Paytm Careers — Lever Postings API",
        base_url="https://api.lever.co/v0/postings/paytm?mode=json&commitment=Intern",
        source_type="api",
        connector_key="json_api_generic",
        config=_lever_internship_config(organization="Paytm"),
        fetch_interval_minutes=360,
        rate_limit_per_minute=10,
        terms_notes=(
            "Official public Lever Postings v0 API (commitment=Intern, mode=json). "
            "robots.txt permits '/' with Crawl-delay: 1; links preserve applyUrl & hostedUrl."
        ),
    ),
    CuratedSourceSpec(
        name="Figma Careers — Greenhouse Job Board API",
        base_url="https://boards-api.greenhouse.io/v1/boards/figma/jobs?content=true",
        source_type="api",
        connector_key="json_api_generic",
        config=_greenhouse_internship_config(organization="Figma"),
        fetch_interval_minutes=360,
        rate_limit_per_minute=10,
        terms_notes=(
            "Official public Greenhouse Job Board API (GET /v1/boards/figma/jobs?content=true). "
            "robots.txt permits API endpoints; student engineering & research internships."
        ),
    ),
    CuratedSourceSpec(
        name="Scale AI Careers — Greenhouse Job Board API",
        base_url="https://boards-api.greenhouse.io/v1/boards/scaleai/jobs?content=true",
        source_type="api",
        connector_key="json_api_generic",
        config=_greenhouse_internship_config(organization="Scale AI"),
        fetch_interval_minutes=360,
        rate_limit_per_minute=10,
        terms_notes=(
            "Official public Greenhouse Job Board API (GET /v1/boards/scaleai/jobs?content=true). "
            "robots.txt permits API endpoints; SWE & ML research internships."
        ),
    ),
    CuratedSourceSpec(
        name="Meesho Careers — Lever Postings API",
        base_url="https://api.lever.co/v0/postings/meesho?mode=json&commitment=Intern",
        source_type="api",
        connector_key="json_api_generic",
        config=_lever_internship_config(organization="Meesho"),
        fetch_interval_minutes=720,
        rate_limit_per_minute=10,
        terms_notes=(
            "Official public Lever Postings v0 API for Meesho (Bengaluru, India). "
            "api.lever.co/robots.txt permits '/' with Crawl-delay: 1."
        ),
    ),
    CuratedSourceSpec(
        name="MongoDB Careers — Greenhouse Job Board API",
        base_url="https://boards-api.greenhouse.io/v1/boards/mongodb/jobs?content=false",
        source_type="api",
        connector_key="json_api_generic",
        config=_greenhouse_internship_config(organization="MongoDB"),
        fetch_interval_minutes=720,
        rate_limit_per_minute=10,
        terms_notes=(
            "Official public Greenhouse Job Board API for MongoDB "
            "(content=false keeps payload compact; "
            "boards-api.greenhouse.io/robots.txt permits API endpoints)."
        ),
    ),
    CuratedSourceSpec(
        name="Unstop Software Internships — Public API",
        base_url=(
            "https://unstop.com/api/public/opportunity/search-result"
            "?opportunity=internships&oppstatus=open&searchTerm=software&per_page=25&page=1"
        ),
        source_type="api",
        connector_key="json_api_generic",
        config=_unstop_api_config(
            category_slug="internships",
            max_items=35,
            max_pages=2,
            per_page=25,
            default_country="India",
            exclude_patterns=[{"field": "title", "regex": _NON_TECH_ROLE_EXCLUDE}],
        ),
        fetch_interval_minutes=720,
        rate_limit_per_minute=6,
        terms_notes=(
            "Unstop public search API explicitly permitted in https://unstop.com/robots.txt "
            "(Allow: /api/public/*, Allow: /internship/). Filtered to open software internships."
        ),
    ),
    CuratedSourceSpec(
        name="Unstop Developer Internships — Public API",
        base_url=(
            "https://unstop.com/api/public/opportunity/search-result"
            "?opportunity=internships&oppstatus=open&searchTerm=developer&per_page=25&page=1"
        ),
        source_type="api",
        connector_key="json_api_generic",
        config=_unstop_api_config(
            category_slug="internships",
            max_items=35,
            max_pages=2,
            per_page=25,
            default_country="India",
            exclude_patterns=[{"field": "title", "regex": _NON_TECH_ROLE_EXCLUDE}],
        ),
        fetch_interval_minutes=720,
        rate_limit_per_minute=6,
        terms_notes=(
            "Unstop public search API explicitly permitted in https://unstop.com/robots.txt "
            "(Allow: /api/public/*, Allow: /internship/). Filtered to open developer internships."
        ),
    ),
    CuratedSourceSpec(
        name="Devfolio Open Hackathons — Public API",
        base_url="https://api.devfolio.co/api/hackathons?filter=application_open&page=1&limit=25",
        source_type="api",
        connector_key="json_api_generic",
        config={
            "max_items": 30,
            "partial_snapshot": True,
            "items_path": "result",
            "defaults": {
                "category": "hackathons",
                "organization": "Devfolio Community",
            },
            "url_templates": {
                "external_id": "devfolio-{value}",
                "source_url": "https://{value}.devfolio.co/",
                "application_url": "https://{value}.devfolio.co/",
            },
            "value_maps": {
                "work_mode": {
                    "true": "remote",
                    "false": "onsite",
                }
            },
            "fields": {
                "external_id": "uuid",
                "title": "name",
                "source_url": "slug",
                "application_url": "slug",
                "summary": "tagline",
                "description": ["tagline", "desc"],
                "deadline": "hackathon_setting.reg_ends_at",
                "event_starts_at": "starts_at",
                "event_ends_at": "ends_at",
                "location": "location",
                "city": "city",
                "state": "state",
                "country": "country",
                "work_mode": "is_online",
                "skills": "themes.name",
            },
        },
        fetch_interval_minutes=360,
        rate_limit_per_minute=8,
        terms_notes=(
            "Public Devfolio hackathons API (api.devfolio.co/robots.txt Disallow: empty; "
            "devfolio.co/terms-of-use has no automation ban). Preserves reg_ends_at separately."
        ),
        category_slug="hackathons",
    ),
    CuratedSourceSpec(
        name="Unstop Open Hackathons — Public API",
        base_url=(
            "https://unstop.com/api/public/opportunity/search-result"
            "?opportunity=hackathons&oppstatus=open&per_page=25&page=1"
        ),
        source_type="api",
        connector_key="json_api_generic",
        config=_unstop_api_config(
            category_slug="hackathons",
            max_items=35,
            max_pages=2,
            per_page=25,
            default_country=None,
            exclude_patterns=[{"field": "title", "regex": _WEBINAR_EXCLUDE}],
        ),
        fetch_interval_minutes=720,
        rate_limit_per_minute=6,
        terms_notes=(
            "Unstop public search API explicitly permitted in https://unstop.com/robots.txt "
            "(Allow: /api/public/*, Allow: /hackathons/)."
        ),
        category_slug="hackathons",
    ),
    CuratedSourceSpec(
        name="HackerEarth Ongoing Challenges — Public API",
        base_url="https://www.hackerearth.com/chrome-extension/events/",
        source_type="api",
        connector_key="json_api_generic",
        config={
            "max_items": 30,
            "items_path": "response",
            "defaults": {
                "category": "hackathons",
                "organization": "HackerEarth",
            },
            "filters": {
                "match": "any",
                "include_patterns": [
                    {"field": "status", "regex": r"^(ONGOING|UPCOMING)$"},
                ],
            },
            "fields": {
                "external_id": "url",
                "title": "title",
                "source_url": "url",
                "application_url": "subscribe",
                "description": "description",
                "deadline": "end_timestamp",
                "event_starts_at": "start_timestamp",
                "event_ends_at": "end_timestamp",
            },
        },
        fetch_interval_minutes=720,
        rate_limit_per_minute=10,
        terms_notes=(
            "Public HackerEarth events JSON feed; hackerearth.com/robots.txt Allow: / "
            "and ToS permits access."
        ),
        category_slug="hackathons",
    ),
    CuratedSourceSpec(
        name="GTM Hackathons — Open Contests API",
        base_url="https://gtmhackathons.com/api/events",
        source_type="api",
        connector_key="json_api_generic",
        config={
            "max_items": 30,
            "items_path": "events",
            "defaults": {
                "category": "hackathons",
                "organization": "GTM Hackathons",
            },
            "value_maps": {
                "work_mode": {
                    "online": "remote",
                    "in-person": "onsite",
                    "hybrid": "hybrid",
                }
            },
            "fields": {
                "external_id": "id",
                "title": "name",
                "organization": "organizer",
                "source_url": "url",
                "application_url": "apply_url",
                "description": "description",
                "deadline": "deadline",
                "event_starts_at": "start_date",
                "event_ends_at": "end_date",
                "eligibility": "eligibility",
                "location": "location",
                "work_mode": "format",
                "compensation_text": "prize_text",
                "skills": "tags",
            },
        },
        fetch_interval_minutes=720,
        rate_limit_per_minute=10,
        terms_notes=(
            "Public JSON directory API (gtmhackathons.com/robots.txt Allow: /); "
            "includes worldwide online AI competitions."
        ),
        category_slug="hackathons",
    ),
    CuratedSourceSpec(
        name="Foundation For Excellence (FFE) — India Scholarships API",
        base_url="https://ffe.org/wp-json/wp/v2/pages?per_page=25&search=scholarship",
        source_type="api",
        connector_key="json_api_generic",
        config={
            "max_items": 20,
            "partial_snapshot": True,
            "defaults": {
                "category": "scholarships",
                "organization": "Foundation For Excellence (FFE)",
                "location": "India",
                "country": "India",
            },
            "filters": {
                "match": "any",
                "include_patterns": [
                    {"field": "slug", "regex": r"(?:scholarship-program|-scholarship)$"},
                ],
                "exclude_patterns": [
                    {
                        "field": "slug",
                        "regex": r"^(scholarships|ffe-scholarship-for-law-students|fortis-agilus)",
                    },
                ],
            },
            "fields": {
                "external_id": "id",
                "title": "title.rendered",
                "source_url": "link",
                "application_url": "link",
                "description": "content.rendered",
                "published_at": "modified",
            },
        },
        fetch_interval_minutes=1440,
        rate_limit_per_minute=8,
        terms_notes=(
            "Public WordPress REST API on https://ffe.org/ "
            "(Foundation For Excellence India B.E./B.Tech scholarships)."
        ),
        category_slug="scholarships",
    ),
    CuratedSourceSpec(
        name="Unstop Open Scholarships — Public API",
        base_url=(
            "https://unstop.com/api/public/opportunity/search-result"
            "?opportunity=scholarships&oppstatus=open&per_page=20&page=1"
        ),
        source_type="api",
        connector_key="json_api_generic",
        config=_unstop_api_config(
            category_slug="scholarships",
            max_items=25,
            max_pages=1,
            per_page=20,
            default_country="India",
            exclude_patterns=[{"field": "title", "regex": _WEBINAR_EXCLUDE}],
        ),
        fetch_interval_minutes=720,
        rate_limit_per_minute=6,
        terms_notes=(
            "Unstop public search API explicitly permitted in https://unstop.com/robots.txt "
            "(Allow: /api/public/*); webinars/workshops filtered out."
        ),
        category_slug="scholarships",
    ),
)


def bootstrap_real_sources(
    settings: Settings | None = None,
    *,
    dns_resolver: DnsResolverFn | None = None,
    enable_sources: bool = True,
) -> dict[str, int]:
    """Idempotently register curated official public internship sources in PostgreSQL."""
    resolved = settings or get_settings()
    resolver = dns_resolver or default_dns_resolver
    now = utcnow()
    summary = {"sources_created": 0, "sources_existing": 0, "demo_sources_disabled": 0}

    with session_scope(resolved) as db:
        seed_catalog(db)
        db.flush()

        categories_by_slug = {
            cat.slug: cat
            for cat in db.scalars(select(Category).where(Category.is_active.is_(True))).all()
        }
        if "internships" not in categories_by_slug:
            raise RuntimeError("Missing 'internships' category after catalog seed.")

        # Disable any lingering fictional .invalid demo sources if present.
        demo_sources = db.scalars(
            select(OpportunitySource).where(
                OpportunitySource.base_url.like("https://demo.deadlinex.invalid/%"),
                OpportunitySource.enabled.is_(True),
            )
        ).all()
        for demo_src in demo_sources:
            demo_src.enabled = False
            demo_src.updated_at = now
            summary["demo_sources_disabled"] += 1

        for spec in CURATED_REAL_SOURCES:
            validated_url, _host, _port, _ips = validate_public_http_url(
                spec.base_url,
                allowed_domains=resolved.ingestion_allowed_domain_list or None,
                resolver=resolver,
            )
            connector = get_connector(spec.connector_key)
            connector.validate_config(spec.config)
            target_category = (
                categories_by_slug.get(spec.category_slug) or categories_by_slug["internships"]
            )

            existing = db.scalar(
                select(OpportunitySource).where(
                    or_(
                        OpportunitySource.name == spec.name,
                        OpportunitySource.base_url == validated_url,
                    )
                )
            )
            if existing is not None:
                if existing.base_url != validated_url:
                    existing.base_url = validated_url
                    existing.consecutive_failures = 0
                    existing.etag = None
                    existing.last_modified = None
                    existing.updated_at = now
                if existing.config != spec.config:
                    existing.config = dict(spec.config)
                    existing.updated_at = now
                if existing.default_category_id != target_category.id:
                    existing.default_category_id = target_category.id
                    existing.updated_at = now
                summary["sources_existing"] += 1
                continue

            db.add(
                OpportunitySource(
                    name=spec.name,
                    base_url=validated_url,
                    source_type=spec.source_type,
                    connector_key=spec.connector_key,
                    config=spec.config,
                    fetch_interval_minutes=spec.fetch_interval_minutes,
                    rate_limit_per_minute=spec.rate_limit_per_minute,
                    enabled=enable_sources,
                    terms_reviewed_at=now,
                    terms_notes=spec.terms_notes,
                    default_category_id=target_category.id,
                )
            )
            summary["sources_created"] += 1

    return summary


def sync_real_sources(
    settings: Settings | None = None,
    *,
    fetcher: SafeFetcher | None = None,
) -> list[dict[str, Any]]:
    """Run ingestion sequentially across all enabled automated sources cleanly."""
    resolved = settings or get_settings()
    results: list[dict[str, Any]] = []

    with session_scope(resolved) as db:
        source_rows = db.scalars(
            select(OpportunitySource)
            .where(
                OpportunitySource.enabled.is_(True),
                OpportunitySource.source_type.in_(("rss", "api", "html")),
            )
            .order_by(OpportunitySource.name.asc())
        ).all()
        source_pairs = [(row.id, row.name) for row in source_rows]

    for source_id, source_name in source_pairs:
        try:
            with session_scope(resolved) as db:
                run_summary = run_source_ingestion(
                    db,
                    source_id=source_id,
                    fetcher=fetcher,
                    settings=resolved,
                )
                run = run_summary.run
                results.append(
                    {
                        "source_id": str(source_id),
                        "source_name": source_name,
                        "status": run.status,
                        "http_status": run.http_status,
                        "items_found": run.items_found,
                        "items_parsed": run.items_parsed,
                        "items_new": run.items_new,
                        "items_changed": run.items_changed,
                        "duplicates_detected": run.duplicates_detected,
                        "items_rejected": run.items_rejected,
                        "error_message": run.error_message,
                    }
                )
        except Exception as exc:
            logger.exception("Sync failed for source %s (%s)", source_name, source_id)
            results.append(
                {
                    "source_id": str(source_id),
                    "source_name": source_name,
                    "status": "error",
                    "error_message": str(exc),
                }
            )

    return results


def purge_demo_records(settings: Settings | None = None) -> dict[str, int]:
    """Delete local demo seed records marked with demo.deadlinex.invalid URLs."""
    resolved = settings or get_settings()
    with session_scope(resolved) as db:
        subs_deleted = len(
            db.scalars(
                delete(OpportunitySubmission)
                .where(OpportunitySubmission.url.like("https://demo.deadlinex.invalid/%"))
                .returning(OpportunitySubmission.id)
            ).all()
        )
        opps_deleted = len(
            db.scalars(
                delete(Opportunity)
                .where(Opportunity.canonical_url.like("https://demo.deadlinex.invalid/%"))
                .returning(Opportunity.id)
            ).all()
        )
        sources_deleted = len(
            db.scalars(
                delete(OpportunitySource)
                .where(OpportunitySource.base_url.like("https://demo.deadlinex.invalid/%"))
                .returning(OpportunitySource.id)
            ).all()
        )
    return {
        "submissions_deleted": subs_deleted,
        "opportunities_deleted": opps_deleted,
        "sources_deleted": sources_deleted,
    }


def purge_orphaned_test_submissions(settings: Settings | None = None) -> int:
    """Safely delete confirmed orphaned synthetic pytest submissions (never user submissions).

    Deletes strictly rows where ALL foreign-key attribution links are NULL and the record
    matches the exact synthetic test fixture signature (`Distributed Systems Intern 2027`
    with `https://careers.example.org/jobs/dist-...` and `submission_kind='automated'`).
    """
    resolved = settings or get_settings()
    with session_scope(resolved) as db:
        deleted_ids = db.scalars(
            delete(OpportunitySubmission)
            .where(
                OpportunitySubmission.source_id.is_(None),
                OpportunitySubmission.source_run_id.is_(None),
                OpportunitySubmission.raw_item_id.is_(None),
                OpportunitySubmission.extraction_job_id.is_(None),
                OpportunitySubmission.submitted_by.is_(None),
                OpportunitySubmission.opportunity_id.is_(None),
                OpportunitySubmission.submission_kind == "automated",
                OpportunitySubmission.title == "Distributed Systems Intern 2027",
                OpportunitySubmission.url.like("https://careers.example.org/jobs/dist-%"),
            )
            .returning(OpportunitySubmission.id)
        ).all()
    return len(deleted_ids)
