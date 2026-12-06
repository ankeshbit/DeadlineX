"""Local-only repeatable demo seed dataset for founder testing.

Safety: Fails closed unless APP_ENV == "local" AND DATABASE_URL targets a local
PostgreSQL host ("localhost", "127.0.0.1", "postgres"). Never overwrites existing
user-created data or impersonates live recruitment links.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import TypedDict
from urllib.parse import urlsplit
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

import app.models  # noqa: F401 - register all ORM mappers
from app.core.config import Settings, get_settings
from app.core.db import session_scope
from app.core.time import date_only_to_ist_eod_utc, utcnow
from app.db.seed import seed_catalog
from app.modules.catalog.models import Category, Skill
from app.modules.opportunities.models import (
    Opportunity,
    OpportunitySkill,
    OpportunitySubmission,
)
from app.modules.sources.models import OpportunitySource, OpportunitySourceRun

logger = logging.getLogger(__name__)

_LOCAL_DB_HOSTS = frozenset({"localhost", "127.0.0.1", "postgres", "::1"})


class _DemoOpportunitySpec(TypedDict):
    canonical_url: str
    title: str
    organization: str
    category_slug: str
    summary: str
    description: str
    eligibility_text: str | None
    eligibility: dict[str, object]
    deadline_at: datetime | None
    deadline_has_time: bool
    is_rolling: bool
    location: str | None
    work_mode: str | None
    compensation_text: str | None
    attributes: dict[str, object]
    verification_status: str
    skills: list[tuple[str, bool]]


class _DemoSubmissionSpec(TypedDict):
    url: str
    title: str
    notes: str
    opportunity_id: UUID | None
    confidence_score: Decimal
    confidence_reasons: list[dict[str, object]]
    validation_warnings: list[str]


def assert_local_demo_seed_allowed(settings: Settings) -> None:
    """Refuse to run demo seeding outside local Docker/localhost PostgreSQL."""
    if settings.app_env != "local":
        raise RuntimeError(
            f"Refusing demo-seed in APP_ENV={settings.app_env!r}; only APP_ENV='local' is allowed."
        )
    host = (urlsplit(settings.database_url).hostname or "").strip().lower()
    if host not in _LOCAL_DB_HOSTS:
        raise RuntimeError(
            f"Refusing demo-seed against non-local database host {host!r}. "
            "Point DATABASE_URL at localhost/127.0.0.1/postgres before running demo-seed."
        )


def _ensure_opportunity(
    session: Session,
    *,
    canonical_url: str,
    title: str,
    organization: str,
    category_id: UUID,
    summary: str,
    description: str,
    eligibility_text: str | None,
    eligibility: dict[str, object],
    deadline_at: datetime | None,
    deadline_has_time: bool,
    is_rolling: bool,
    location: str | None,
    work_mode: str | None,
    compensation_text: str | None,
    attributes: dict[str, object],
    verification_status: str,
    skill_map: dict[str, Skill],
    skills: list[tuple[str, bool]],
    now: datetime,
) -> bool:
    """Insert a demo opportunity idempotently by canonical_url; returns True if created."""
    existing = session.scalar(select(Opportunity).where(Opportunity.canonical_url == canonical_url))
    if existing is not None:
        return False

    opp = Opportunity(
        title=title,
        organization=organization,
        organization_normalized=organization.strip().lower(),
        category_id=category_id,
        summary=summary,
        description=description,
        eligibility_text=eligibility_text,
        eligibility=eligibility,
        opens_at=now - timedelta(days=3),
        deadline_at=deadline_at,
        deadline_has_time=deadline_has_time,
        is_rolling=is_rolling,
        location=location,
        work_mode=work_mode,
        compensation_text=compensation_text,
        attributes=attributes,
        application_url=canonical_url,
        source_url=canonical_url,
        canonical_url=canonical_url,
        verification_status=verification_status,
        confidence_score=Decimal("0.920"),
        link_status="ok",
        published_at=now if verification_status in ("verified", "expired") else None,
        last_checked_at=now,
    )
    session.add(opp)
    session.flush()

    for slug, is_required in skills:
        skill = skill_map.get(slug)
        if skill is not None:
            session.add(
                OpportunitySkill(
                    opportunity_id=opp.id,
                    skill_id=skill.id,
                    is_required=is_required,
                )
            )
    return True


def seed_demo_data(settings: Settings | None = None) -> dict[str, int]:
    """Seed idempotent fictional demo opportunities, sources, runs, and submissions locally."""
    resolved = settings or get_settings()
    assert_local_demo_seed_allowed(resolved)

    now = utcnow()
    today_ist = now.astimezone(timezone(timedelta(hours=5, minutes=30))).date()

    counts = {
        "categories_added": 0,
        "skills_added": 0,
        "opportunities_added": 0,
        "sources_added": 0,
        "submissions_added": 0,
    }

    with session_scope(resolved) as session:
        cats_added, skills_added = seed_catalog(session)
        counts["categories_added"] = cats_added
        counts["skills_added"] = skills_added
        session.flush()

        cat_map = {c.slug: c for c in session.scalars(select(Category)).all()}
        skill_map = {s.slug: s for s in session.scalars(select(Skill)).all()}

        demo_opportunities: list[_DemoOpportunitySpec] = [
            {
                "canonical_url": "https://demo.deadlinex.invalid/opps/swe-cloud-intern",
                "title": "Software Engineering Intern — Cloud Platform [DEMO]",
                "organization": "Kaveri Cloud Labs (Fictional Demo)",
                "category_slug": "internships",
                "summary": "Backend/API internship using Python, FastAPI, and PostgreSQL.",
                "description": (
                    "Fictional demo listing for local founder testing. Build microservices, "
                    "write integration tests, and optimize query latency with mentors."
                ),
                "eligibility_text": (
                    "B.Tech / B.E. / BCA / MCA in CSE, IT, or ECE (2nd/3rd year)."
                ),
                "eligibility": {
                    "degrees": ["btech", "be", "bca", "mca"],
                    "branches": ["cse", "it", "ece"],
                    "years": [2, 3],
                    "graduation_years": [2027, 2028],
                },
                "deadline_at": now + timedelta(days=9),
                "deadline_has_time": True,
                "is_rolling": False,
                "location": "Remote (India)",
                "work_mode": "remote",
                "compensation_text": "INR 45,000 / month (Demo)",
                "attributes": {"stipend": "INR 45,000/month", "duration_months": 6},
                "verification_status": "verified",
                "skills": [
                    ("python", True),
                    ("fastapi", True),
                    ("postgresql", False),
                    ("git", False),
                ],
            },
            {
                "canonical_url": "https://demo.deadlinex.invalid/opps/swe-fullstack-onsite",
                "title": "Full-Stack Product Engineering Intern [DEMO]",
                "organization": "Deccan Fintech Studio (Fictional Demo)",
                "category_slug": "internships",
                "summary": "On-site TypeScript & React engineering internship in Bengaluru.",
                "description": (
                    "Fictional demo listing for local testing. Build student dashboards "
                    "and APIs alongside designers and product engineers."
                ),
                "eligibility_text": ("B.Tech / B.E. CSE or IT pre-final and final-year students."),
                "eligibility": {
                    "degrees": ["btech", "be"],
                    "branches": ["cse", "it"],
                    "years": [3, 4],
                    "graduation_years": [2026, 2027],
                },
                "deadline_at": date_only_to_ist_eod_utc(today_ist + timedelta(days=5)),
                "deadline_has_time": False,
                "is_rolling": False,
                "location": "Bengaluru",
                "work_mode": "onsite",
                "compensation_text": "INR 50,000 / month (Demo)",
                "attributes": {"stipend": "INR 50,000/month", "duration_months": 3},
                "verification_status": "verified",
                "skills": [
                    ("react", True),
                    ("typescript", True),
                    ("nodejs", False),
                    ("sql", False),
                ],
            },
            {
                "canonical_url": "https://demo.deadlinex.invalid/opps/aiml-research-intern",
                "title": "Applied AI & Machine Learning Intern [DEMO]",
                "organization": "Saraswati AI Research (Fictional Demo)",
                "category_slug": "internships",
                "summary": "Train and evaluate document extraction models in Hyderabad.",
                "description": (
                    "Fictional demo listing. Join an applied research cohort developing "
                    "benchmarks and retrieval pipelines for Indian educational datasets."
                ),
                "eligibility_text": (
                    "B.Tech / B.E. / M.Sc. in CSE, AI, Data Science, or IT (3rd/4th year)."
                ),
                "eligibility": {
                    "degrees": ["btech", "be", "msc"],
                    "branches": ["cse", "ai", "ds", "it"],
                    "years": [3, 4],
                    "graduation_years": [2026, 2027],
                },
                "deadline_at": now + timedelta(days=14),
                "deadline_has_time": True,
                "is_rolling": False,
                "location": "Hyderabad",
                "work_mode": "hybrid",
                "compensation_text": "INR 55,000 / month (Demo)",
                "attributes": {"stipend": "INR 55,000/month", "duration_months": 6},
                "verification_status": "verified",
                "skills": [
                    ("python", True),
                    ("machine-learning", True),
                    ("data-science", False),
                ],
            },
            {
                "canonical_url": "https://demo.deadlinex.invalid/opps/data-science-fellow",
                "title": "Data Science & Analytics Fellow (CGPA Criteria) [DEMO]",
                "organization": "Indus Compute Collective (Fictional Demo)",
                "category_slug": "internships",
                "summary": "Remote data science track with unmapped minimum CGPA check.",
                "description": (
                    "Fictional demo listing demonstrating incomplete eligibility criteria "
                    "(minimum CGPA cannot be verified, yielding Possibly Eligible)."
                ),
                "eligibility_text": (
                    "B.Tech / B.Sc. / M.Sc. CSE/ECE/DS; minimum 7.5 CGPA required."
                ),
                "eligibility": {
                    "degrees": ["btech", "bsc", "msc"],
                    "branches": ["cse", "ece", "ds"],
                    "years": [2, 3, 4],
                    "min_cgpa": 7.5,
                },
                "deadline_at": now + timedelta(days=17),
                "deadline_has_time": True,
                "is_rolling": False,
                "location": "Remote",
                "work_mode": "remote",
                "compensation_text": "INR 35,000 / month (Demo)",
                "attributes": {"stipend": "INR 35,000/month", "duration_months": 4},
                "verification_status": "verified",
                "skills": [("python", True), ("sql", True), ("data-science", False)],
            },
            {
                "canonical_url": "https://demo.deadlinex.invalid/opps/ee-embedded-firmware",
                "title": "Electrical Engineering & Embedded Firmware Intern [DEMO]",
                "organization": "Vidyut Drives & Robotics (Fictional Demo)",
                "category_slug": "internships",
                "summary": "On-site EV motor-controller firmware & PCB bring-up in Pune.",
                "description": (
                    "Fictional demo listing for Electrical & Electronics Engineering students "
                    "covering C/C++ RTOS drivers, CAN telemetry, and lab hardware testing."
                ),
                "eligibility_text": ("B.Tech / B.E. students in EEE, EE, or ECE (3rd/4th year)."),
                "eligibility": {
                    "degrees": ["btech", "be"],
                    "branches": ["eee", "ee", "ece"],
                    "years": [3, 4],
                    "graduation_years": [2026, 2027],
                },
                "deadline_at": date_only_to_ist_eod_utc(today_ist + timedelta(days=12)),
                "deadline_has_time": False,
                "is_rolling": False,
                "location": "Pune",
                "work_mode": "onsite",
                "compensation_text": "INR 32,000 / month (Demo)",
                "attributes": {"stipend": "INR 32,000/month", "duration_months": 6},
                "verification_status": "verified",
                "skills": [("c", True), ("cpp", True), ("python", False)],
            },
            {
                "canonical_url": "https://demo.deadlinex.invalid/opps/ee-vlsi-verification",
                "title": "VLSI Verification & Digital Systems Intern [DEMO]",
                "organization": "Narmada Silicon Systems (Fictional Demo)",
                "category_slug": "internships",
                "summary": "Hybrid hardware verification & scripting role for ECE/EEE.",
                "description": (
                    "Fictional demo listing for electrical/hardware branches exploring RTL "
                    "simulation, Python verification automation, and timing analysis."
                ),
                "eligibility_text": (
                    "B.Tech / B.E. in ECE or EEE (2nd/3rd year, 2027-2028 batch)."
                ),
                "eligibility": {
                    "degrees": ["btech", "be"],
                    "branches": ["ece", "eee"],
                    "years": [2, 3],
                    "graduation_years": [2027, 2028],
                },
                "deadline_at": now + timedelta(days=21),
                "deadline_has_time": True,
                "is_rolling": False,
                "location": "Bengaluru",
                "work_mode": "hybrid",
                "compensation_text": "INR 40,000 / month (Demo)",
                "attributes": {"stipend": "INR 40,000/month", "duration_months": 3},
                "verification_status": "verified",
                "skills": [("c", True), ("cpp", False), ("python", False)],
            },
            {
                "canonical_url": "https://demo.deadlinex.invalid/opps/civicstack-hackathon",
                "title": "Campus Systems & CivicTech Hackathon 2026 [DEMO]",
                "organization": "CivicStack India Foundation (Fictional Demo)",
                "category_slug": "hackathons",
                "summary": "48-hour hybrid campus hackathon with INR 3L demo prize pool.",
                "description": (
                    "Fictional demo hackathon listing exercising urgent countdown badges, "
                    "team-size attributes, and short-window deadline reminders."
                ),
                "eligibility_text": (
                    "Open to all college students across degrees and branches (years 1-4)."
                ),
                "eligibility": {"open_to_all": True, "years": [1, 2, 3, 4]},
                "deadline_at": date_only_to_ist_eod_utc(today_ist + timedelta(days=2)),
                "deadline_has_time": False,
                "is_rolling": False,
                "location": "Chennai / Hybrid",
                "work_mode": "hybrid",
                "compensation_text": "INR 3,00,000 Prize Pool (Demo)",
                "attributes": {"prize_pool": "INR 3,00,000", "team_size_max": 4},
                "verification_status": "verified",
                "skills": [("react", False), ("python", False), ("docker", False)],
            },
            {
                "canonical_url": "https://demo.deadlinex.invalid/opps/fintech-rolling-jam",
                "title": "Payments & Open API Builder Jam (Rolling) [DEMO]",
                "organization": "Pragati Sandbox Network (Fictional Demo)",
                "category_slug": "hackathons",
                "summary": "Remote rolling hackathon with unspecified eligibility criteria.",
                "description": (
                    "Fictional demo hackathon leaving eligibility unspecified and deadline "
                    "rolling to exercise Unknown eligibility and rolling badges."
                ),
                "eligibility_text": None,
                "eligibility": {},
                "deadline_at": None,
                "deadline_has_time": False,
                "is_rolling": True,
                "location": "Remote",
                "work_mode": "remote",
                "compensation_text": "Cloud Credits & Mentorship (Demo)",
                "attributes": {"prize_pool": "Cloud Credits", "team_size_max": 3},
                "verification_status": "verified",
                "skills": [("javascript", False), ("fastapi", False)],
            },
            {
                "canonical_url": "https://demo.deadlinex.invalid/opps/ganga-stem-scholarship",
                "title": "Undergraduate STEM Merit & Research Scholarship [DEMO]",
                "organization": "Ganga Academic Trust (Fictional Demo)",
                "category_slug": "scholarships",
                "summary": "Tuition grant with percentage, income, and citizenship rules.",
                "description": (
                    "Fictional demo scholarship demonstrating partial eligibility checks "
                    "requiring manual verification of income & citizenship criteria."
                ),
                "eligibility_text": (
                    "1st/2nd year B.Tech/B.E./B.Sc. Indian nationals with >=80% marks "
                    "and family income under INR 8 LPA."
                ),
                "eligibility": {
                    "degrees": ["btech", "be", "bsc"],
                    "years": [1, 2],
                    "graduation_years": [2028, 2029],
                    "min_percentage": 80,
                    "income_limit": "INR 8 LPA",
                    "citizenship": "Indian National",
                },
                "deadline_at": date_only_to_ist_eod_utc(today_ist + timedelta(days=25)),
                "deadline_has_time": False,
                "is_rolling": False,
                "location": "Pan India (Remote)",
                "work_mode": "remote",
                "compensation_text": "INR 1,20,000 / year (Demo)",
                "attributes": {"award_amount": "INR 1,20,000/year", "renewable": True},
                "verification_status": "verified",
                "skills": [],
            },
            {
                "canonical_url": "https://demo.deadlinex.invalid/opps/vindhya-pg-grant",
                "title": "Postgraduate Systems & Computing Grant [DEMO]",
                "organization": "Vindhya Tech Endowment (Fictional Demo)",
                "category_slug": "scholarships",
                "summary": "Merit fellowship exclusively for MCA and M.Sc. students.",
                "description": (
                    "Fictional demo scholarship targeting PG degrees so B.Tech profiles "
                    "can verify clear Not Eligible explanations."
                ),
                "eligibility_text": "Open to full-time MCA and M.Sc. students (1st/2nd year).",
                "eligibility": {"degrees": ["mca", "msc"], "years": [1, 2]},
                "deadline_at": now + timedelta(days=18),
                "deadline_has_time": True,
                "is_rolling": False,
                "location": "Remote",
                "work_mode": "remote",
                "compensation_text": "INR 90,000 Grant (Demo)",
                "attributes": {"award_amount": "INR 90,000", "renewable": False},
                "verification_status": "verified",
                "skills": [("python", False), ("postgresql", False)],
            },
            {
                "canonical_url": "https://demo.deadlinex.invalid/opps/pending-robotics-intern",
                "title": "Autonomous Controls & Robotics Intern [DEMO Pending]",
                "organization": "Satpura Mechatronics Lab (Fictional Demo)",
                "category_slug": "internships",
                "summary": "Pending-verification listing in Admin Opportunities Queue.",
                "description": (
                    "Fictional listing seeded in pending_verification state so you can test "
                    "admin edit, approve, or reject flows in /admin."
                ),
                "eligibility_text": "B.Tech ECE / EEE / CSE (3rd/4th year).",
                "eligibility": {
                    "degrees": ["btech", "be"],
                    "branches": ["ece", "eee", "cse"],
                    "years": [3, 4],
                },
                "deadline_at": now + timedelta(days=16),
                "deadline_has_time": True,
                "is_rolling": False,
                "location": "Pune",
                "work_mode": "onsite",
                "compensation_text": "INR 30,000 / month (Demo)",
                "attributes": {"stipend": "INR 30,000/month", "duration_months": 6},
                "verification_status": "pending_verification",
                "skills": [("cpp", True), ("python", True)],
            },
            {
                "canonical_url": "https://demo.deadlinex.invalid/opps/expired-security-sprint",
                "title": "Campus AppSec & Cloud CTF Sprint [DEMO Expired]",
                "organization": "Aravalli Cyber Guild (Fictional Demo)",
                "category_slug": "hackathons",
                "summary": "Past-deadline listing excluded from active discovery feed.",
                "description": (
                    "Fictional expired listing excluded from public discovery feeds while "
                    "accessible on direct URL to inspect expired badges."
                ),
                "eligibility_text": "Open to all students.",
                "eligibility": {"open_to_all": True},
                "deadline_at": now - timedelta(days=3),
                "deadline_has_time": True,
                "is_rolling": False,
                "location": "Remote",
                "work_mode": "remote",
                "compensation_text": "INR 50,000 Prize (Demo)",
                "attributes": {"prize_pool": "INR 50,000", "team_size_max": 3},
                "verification_status": "expired",
                "skills": [("cybersecurity", True)],
            },
        ]

        for item in demo_opportunities:
            cat = cat_map[item["category_slug"]]
            created = _ensure_opportunity(
                session,
                canonical_url=item["canonical_url"],
                title=item["title"],
                organization=item["organization"],
                category_id=cat.id,
                summary=item["summary"],
                description=item["description"],
                eligibility_text=item["eligibility_text"],
                eligibility=dict(item["eligibility"]),
                deadline_at=item["deadline_at"],
                deadline_has_time=item["deadline_has_time"],
                is_rolling=item["is_rolling"],
                location=item["location"],
                work_mode=item["work_mode"],
                compensation_text=item["compensation_text"],
                attributes=dict(item["attributes"]),
                verification_status=item["verification_status"],
                skill_map=skill_map,
                skills=list(item["skills"]),
                now=now,
            )
            if created:
                counts["opportunities_added"] += 1

        # Demo sources remain enabled=False so local Beat never polls .invalid external domains.
        healthy_source = session.scalar(
            select(OpportunitySource).where(
                OpportunitySource.name == "Campus Opportunities Demo Feed [DEMO]"
            )
        )
        if healthy_source is None:
            healthy_source = OpportunitySource(
                name="Campus Opportunities Demo Feed [DEMO]",
                base_url="https://demo.deadlinex.invalid/feeds/opportunities.xml",
                source_type="rss",
                connector_key="rss_generic",
                config={"demo": True},
                fetch_interval_minutes=360,
                rate_limit_per_minute=10,
                enabled=False,
                robots_checked_at=now - timedelta(hours=4),
                terms_reviewed_at=now - timedelta(hours=4),
                terms_notes="Fictional local demo RSS source (paused locally).",
                default_category_id=cat_map["internships"].id,
                reliability_score=Decimal("0.980"),
                last_attempted_at=now - timedelta(hours=2),
                last_success_at=now - timedelta(hours=2),
                consecutive_failures=0,
            )
            session.add(healthy_source)
            session.flush()
            session.add(
                OpportunitySourceRun(
                    source_id=healthy_source.id,
                    status="completed",
                    started_at=now - timedelta(hours=2, minutes=1),
                    finished_at=now - timedelta(hours=2),
                    items_found=2,
                    items_parsed=2,
                    items_new=2,
                    duplicates_detected=0,
                    items_rejected=0,
                    http_status=200,
                )
            )
            counts["sources_added"] += 1

        failing_source = session.scalar(
            select(OpportunitySource).where(
                OpportunitySource.name == "Partner Grants Demo JSON API [DEMO Failing]"
            )
        )
        if failing_source is None:
            failing_source = OpportunitySource(
                name="Partner Grants Demo JSON API [DEMO Failing]",
                base_url="https://demo.deadlinex.invalid/api/grants.json",
                source_type="api",
                connector_key="json_api_generic",
                config={"demo": True, "items_path": "data"},
                fetch_interval_minutes=360,
                rate_limit_per_minute=10,
                enabled=False,
                robots_checked_at=now - timedelta(days=1),
                terms_reviewed_at=now - timedelta(days=1),
                terms_notes="Fictional failing source demonstrating Admin error diagnostics.",
                default_category_id=cat_map["scholarships"].id,
                reliability_score=Decimal("0.250"),
                last_attempted_at=now - timedelta(minutes=45),
                last_failure_at=now - timedelta(minutes=45),
                consecutive_failures=3,
            )
            session.add(failing_source)
            session.flush()
            session.add(
                OpportunitySourceRun(
                    source_id=failing_source.id,
                    status="failed",
                    started_at=now - timedelta(minutes=46),
                    finished_at=now - timedelta(minutes=45),
                    items_found=0,
                    items_parsed=0,
                    items_new=0,
                    items_rejected=0,
                    retry_count=2,
                    http_status=503,
                    error_message="HTTP 503 Service Unavailable (Simulated Demo Ingestion Failure)",
                )
            )
            counts["sources_added"] += 1

        # Seed pending OpportunitySubmissions for /admin/ingestion review tests.
        sub_opp_url = "https://demo.deadlinex.invalid/submissions/backend-dev-fellow"
        _ensure_opportunity(
            session,
            canonical_url=sub_opp_url,
            title="Distributed Systems Intern — Horizon Demo Corp [DEMO Submission]",
            organization="Horizon Demo Corp (Fictional Demo)",
            category_id=cat_map["internships"].id,
            summary="Staged demo candidate for Admin Ingestion Review approval or rejection.",
            description=(
                "Fictional staged candidate linked to an OpportunitySubmission row for "
                "testing approval, edits, and rejection in /admin/ingestion."
            ),
            eligibility_text="B.Tech / B.E. CSE / IT (3rd year, 2027 batch).",
            eligibility={"degrees": ["btech", "be"], "branches": ["cse", "it"], "years": [3]},
            deadline_at=now + timedelta(days=15),
            deadline_has_time=True,
            is_rolling=False,
            location="Remote",
            work_mode="remote",
            compensation_text="INR 42,000 / month (Demo)",
            attributes={"stipend": "INR 42,000/month", "duration_months": 6},
            verification_status="pending_verification",
            skill_map=skill_map,
            skills=[("python", True), ("docker", False)],
            now=now,
        )
        session.flush()
        sub_opp = session.scalar(
            select(Opportunity).where(Opportunity.canonical_url == sub_opp_url)
        )

        demo_submissions: list[_DemoSubmissionSpec] = [
            {
                "url": sub_opp_url,
                "title": "Distributed Systems Intern — Horizon Demo Corp [DEMO Submission]",
                "notes": "Fictional candidate from Demo RSS Feed for Admin Ingestion review.",
                "opportunity_id": sub_opp.id if sub_opp is not None else None,
                "confidence_score": Decimal("0.880"),
                "confidence_reasons": [
                    {"signal": "organization_present", "points": 0.25},
                    {"signal": "deadline_parsed", "points": 0.30},
                    {"signal": "category_matched", "points": 0.33},
                ],
                "validation_warnings": [
                    "Verify IST vs UTC timezone suffix on official announcement page."
                ],
            },
            {
                "url": "https://demo.deadlinex.invalid/submissions/low-confidence-workshop",
                "title": "AI Hardware Summer Workshop — Low-Confidence Candidate [DEMO Submission]",
                "notes": "Fictional candidate showing confidence warnings & missing organization.",
                "opportunity_id": None,
                "confidence_score": Decimal("0.610"),
                "confidence_reasons": [
                    {"signal": "title_present", "points": 0.31},
                    {"signal": "url_valid_http", "points": 0.30},
                ],
                "validation_warnings": [
                    "Missing organization name — supply organization before approving",
                    "Eligibility text mentions CGPA constraint without structured key",
                ],
            },
        ]

        for sub_item in demo_submissions:
            exists_sub = session.scalar(
                select(OpportunitySubmission).where(OpportunitySubmission.url == sub_item["url"])
            )
            if exists_sub is None:
                session.add(
                    OpportunitySubmission(
                        source_id=healthy_source.id,
                        submission_kind="automated",
                        url=sub_item["url"],
                        title=sub_item["title"],
                        notes=sub_item["notes"],
                        opportunity_id=sub_item["opportunity_id"],
                        status="pending",
                        confidence_score=sub_item["confidence_score"],
                        confidence_reasons=list(sub_item["confidence_reasons"]),
                        validation_warnings=list(sub_item["validation_warnings"]),
                        validation_errors=[],
                    )
                )
                counts["submissions_added"] += 1

    logger.info("Local demo seed complete", extra=counts)
    return counts


def main() -> None:
    """CLI entrypoint for seeding local demo data."""
    counts = seed_demo_data()
    print(
        f"Demo seed complete: {counts['opportunities_added']} opportunities added, "
        f"{counts['sources_added']} sources added, {counts['submissions_added']} submissions added "
        f"(categories+{counts['categories_added']}, skills+{counts['skills_added']})."
    )


if __name__ == "__main__":
    main()
