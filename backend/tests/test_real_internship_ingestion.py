"""Tests for real internship API ingestion, filtering, entity unescaping, updates, and bootstrap."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import delete, select

from app.core.config import Settings
from app.core.db import session_scope
from app.db.real_sources import CURATED_REAL_SOURCES, bootstrap_real_sources
from app.db.seed import seed_catalog
from app.ingestion.connectors.base import ConnectorConfigError, get_connector
from app.ingestion.extractor import extract_opportunity_fields
from app.ingestion.fetcher import SafeFetcher
from app.ingestion.normalizer import strip_html_to_text
from app.ingestion.pipeline import run_source_ingestion
from app.modules.catalog.models import Category
from app.modules.matching import service as matching_service
from app.modules.opportunities.models import Opportunity, OpportunitySubmission
from app.modules.profiles.models import UserProfile
from app.modules.reminders import service as reminders_service
from app.modules.reminders.models import Reminder
from app.modules.saved.models import SavedOpportunity
from app.modules.sources.models import OpportunitySource, OpportunitySourceRun
from app.modules.sources.schemas import SubmissionApproveIn
from app.modules.sources.service import approve_submission
from app.modules.users.models import User


def _public_dns(_host: str, _port: int) -> list[str]:
    return ["93.184.216.34"]


def test_strip_html_to_text_decodes_entity_escaped_html() -> None:
    escaped = (
        "&lt;div&gt;&lt;strong&gt;About Groww:&lt;/strong&gt;&lt;/div&gt;"
        "&lt;script&gt;alert(1)&lt;/script&gt;"
        "&lt;p&gt;Build React &amp;amp; TypeScript apps in Bengaluru.&lt;/p&gt;"
    )
    cleaned = strip_html_to_text(escaped)
    assert cleaned is not None
    assert "<div>" not in cleaned
    assert "<script>" not in cleaned
    assert "alert(1)" not in cleaned
    assert "About Groww:" in cleaned
    assert "Build React & TypeScript apps in Bengaluru." in cleaned


def test_json_api_connector_filters_defaults_and_multipath_schemas() -> None:
    connector = get_connector("json_api_generic")

    # Reject unsafe filter regex and invalid defaults key
    with pytest.raises(ConnectorConfigError):
        connector.validate_config(
            {
                "items_path": "jobs",
                "fields": {"title": "title"},
                "filters": {"include_patterns": [{"field": "title", "regex": "[unclosed"}]},
            }
        )
    with pytest.raises(ConnectorConfigError):
        connector.validate_config(
            {
                "items_path": "jobs",
                "fields": {"title": "title"},
                "defaults": {"bad_key": "value"},
            }
        )

    # 1. Greenhouse payload: filters out Internal Audit Manager, retains genuine interns
    gh_payload = json.dumps(
        {
            "jobs": [
                {
                    "id": 1001,
                    "title": "Internal Audit Manager",
                    "location": {"name": "Bengaluru"},
                    "absolute_url": "https://boards.greenhouse.io/rubrik/jobs/1001",
                    "updated_at": "2026-12-01T10:00:00Z",
                    "content": "&lt;p&gt;Finance audit role.&lt;/p&gt;",
                },
                {
                    "id": 1002,
                    "title": "Software Engineer (UI) - Winter Intern",
                    "location": {"name": "Bangalore"},
                    "absolute_url": "https://boards.greenhouse.io/rubrik/jobs/1002",
                    "updated_at": "2026-12-02T10:00:00Z",
                    "application_deadline": None,
                    "content": "&lt;p&gt;Work on React, TypeScript, and Python systems.&lt;/p&gt;",
                },
            ]
        }
    )
    gh_cfg = next(s.config for s in CURATED_REAL_SOURCES if "Rubrik" in s.name)
    gh_entries = connector.parse(
        body_text=gh_payload,
        base_url="https://boards-api.greenhouse.io/v1/boards/rubrik/jobs?content=true",
        config=gh_cfg,
    )
    assert len(gh_entries) == 1
    assert gh_entries[0].title == "Software Engineer (UI) - Winter Intern"
    assert gh_entries[0].organization == "Rubrik"
    assert gh_entries[0].category == "internships"
    assert gh_entries[0].location == "Bangalore"

    extracted = extract_opportunity_fields(gh_entries[0], source_name="Rubrik Greenhouse")
    assert extracted.deadline_at is None  # missing deadline stays NULL
    assert extracted.description is not None
    assert "React" in extracted.skills_raw
    assert "TypeScript" in extracted.skills_raw
    assert "Python" in extracted.skills_raw

    # 2. Lever payload: commitment filter, epoch ms conversion, multi-path description
    lever_payload = json.dumps(
        [
            {
                "id": "lev-1",
                "text": "Product Design Intern",
                "hostedUrl": "https://jobs.lever.co/paytm/lev-1",
                "applyUrl": "https://jobs.lever.co/paytm/lev-1/apply",
                "workplaceType": "onsite",
                "createdAt": 1791377927596,
                "categories": {"commitment": "Intern", "location": "Noida, Uttar Pradesh"},
                "openingPlain": "Join Paytm Product Design.",
                "descriptionBodyPlain": "Use Figma to design user flows.",
                "additionalPlain": "Open to B.Tech and B.Des final year students.",
            },
            {
                "id": "lev-2",
                "text": "Staff Accountant",
                "hostedUrl": "https://jobs.lever.co/paytm/lev-2",
                "categories": {"commitment": "Full-time", "location": "Noida"},
            },
        ]
    )
    lever_cfg = next(s.config for s in CURATED_REAL_SOURCES if "Paytm" in s.name)
    lever_entries = connector.parse(
        body_text=lever_payload,
        base_url="https://api.lever.co/v0/postings/paytm?mode=json&commitment=Intern",
        config=lever_cfg,
    )
    assert len(lever_entries) == 1
    assert lever_entries[0].organization == "Paytm"
    assert lever_entries[0].application_url == "https://jobs.lever.co/paytm/lev-1/apply"
    assert lever_entries[0].published_at_raw is not None
    assert lever_entries[0].published_at_raw.startswith("2026-")
    lever_ext = extract_opportunity_fields(lever_entries[0], source_name="Paytm Lever")
    assert lever_ext.work_mode == "onsite"
    assert "UI/UX Design" in lever_ext.skills_raw


def test_real_source_pipeline_updates_matching_reminders_and_error_isolation(
    test_settings: Settings,
) -> None:
    suffix = uuid4().hex[:8]
    created_source_ids: list[UUID] = []
    created_opp_ids: list[UUID] = []
    created_user_ids: list[UUID] = []

    with session_scope(test_settings) as db:
        seed_catalog(db)
        internship_cat = db.scalar(select(Category).where(Category.slug == "internships"))
        assert internship_cat is not None
        cat_id = internship_cat.id

        admin_user = User(
            firebase_uid=f"real-adm-{suffix}",
            email=f"real-adm-{suffix}@example.edu",
            email_verified=True,
            role="admin",
        )
        student_user = User(
            firebase_uid=f"real-stu-{suffix}",
            email=f"real-stu-{suffix}@example.edu",
            email_verified=True,
            role="student",
        )
        db.add_all([admin_user, student_user])
        db.flush()
        db.add(
            UserProfile(
                user_id=student_user.id,
                full_name="Test Student",
                college="IIT Delhi",
                degree="btech",
                branch="cse",
                current_year=3,
                graduation_year=2027,
                timezone="Asia/Kolkata",
                reminder_defaults=[1440, 0],
                onboarding_completed_at=datetime.now(timezone.utc),
            )
        )
        admin_id = admin_user.id
        student_id = student_user.id
        created_user_ids.extend([admin_id, student_id])

    feed_url = f"https://boards-api.greenhouse.io/v1/boards/testorg-{suffix}/jobs?content=true"
    gh_cfg = next(s.config for s in CURATED_REAL_SOURCES if "Rubrik" in s.name)
    state: dict[str, object] = {"mode": "v1"}

    def transport_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /embed/\n")
        mode = state["mode"]
        if mode == "error":
            return httpx.Response(503, text="upstream temporarily unavailable")
        if mode == "v1":
            body = {
                "jobs": [
                    {
                        "id": f"gh-{suffix}",
                        "title": "Software Engineer Intern",
                        "company_name": "Rubrik",
                        "location": {"name": "Bengaluru, India"},
                        "absolute_url": f"https://jobs.example.org/{suffix}/swe-intern",
                        "updated_at": "2026-12-08T10:00:00Z",
                        "application_deadline": None,
                        "content": "&lt;p&gt;Looking for Python and PostgreSQL intern.&lt;/p&gt;",
                    }
                ]
            }
            return httpx.Response(200, text=json.dumps(body))
        future_deadline = (datetime.now(timezone.utc) + timedelta(days=10)).date().isoformat()
        body = {
            "jobs": [
                {
                    "id": f"gh-{suffix}",
                    "title": "Software Engineer Intern (Updated)",
                    "company_name": "Rubrik",
                    "location": {"name": "Bengaluru, Remote"},
                    "absolute_url": f"https://jobs.example.org/{suffix}/swe-intern",
                    "updated_at": "2026-12-09T10:00:00Z",
                    "application_deadline": future_deadline,
                    "content": (
                        "&lt;p&gt;Looking for Python, PostgreSQL, and Docker intern.&lt;/p&gt;"
                    ),
                }
            ]
        }
        return httpx.Response(200, text=json.dumps(body))

    fetcher = SafeFetcher(
        max_retries=0,
        resolver=_public_dns,
        transport=httpx.MockTransport(transport_handler),
        sleep_fn=lambda _s: None,
    )

    try:
        with session_scope(test_settings) as db:
            src = OpportunitySource(
                name=f"RealFeed-{suffix}",
                base_url=feed_url,
                source_type="api",
                connector_key="json_api_generic",
                config=gh_cfg,
                enabled=True,
                terms_reviewed_at=datetime.now(timezone.utc),
                default_category_id=cat_id,
            )
            db.add(src)
            db.flush()
            source_id = src.id
            created_source_ids.append(source_id)

        # 1. Initial sync creates 1 pending submission; NOT auto-published
        with session_scope(test_settings) as db:
            run1 = run_source_ingestion(
                db, source_id=source_id, fetcher=fetcher, settings=test_settings
            )
            assert run1.run.status == "completed"
            assert run1.run.items_found == 1
            assert run1.run.items_new == 1
            sub = db.scalar(
                select(OpportunitySubmission).where(OpportunitySubmission.source_id == source_id)
            )
            assert sub is not None and sub.opportunity_id is not None
            opp_id = sub.opportunity_id
            sub_id = sub.id
            created_opp_ids.append(opp_id)

            # Approve submission through admin workflow
            approve_submission(
                db,
                submission_id=sub_id,
                admin_user_id=admin_id,
                payload=SubmissionApproveIn(note="Verified from live Greenhouse test feed"),
            )
            match_res = matching_service.refresh_user_matches_in_tx(db, user_id=student_id)
            assert match_res.evaluated_count >= 1
            db.add(SavedOpportunity(user_id=student_id, opportunity_id=opp_id))
            db.flush()
            rem_none = reminders_service.reconcile_user_opportunity_reminders(
                db,
                user_id=student_id,
                opportunity_id=opp_id,
                reason="Saved listing without deadline",
            )
            assert rem_none.created == 0  # never invent reminders for missing deadline

        # 2. Unchanged sync updates last_checked_at without duplicating
        with session_scope(test_settings) as db:
            opp_before = db.get(Opportunity, opp_id)
            assert opp_before is not None
            first_checked = opp_before.last_checked_at
            run2 = run_source_ingestion(
                db, source_id=source_id, fetcher=fetcher, settings=test_settings
            )
            assert run2.run.status == "completed"
            assert run2.run.duplicates_detected == 1
            opp_after_same = db.get(Opportunity, opp_id)
            assert opp_after_same is not None
            assert opp_after_same.last_checked_at is not None
            assert first_checked is None or opp_after_same.last_checked_at >= first_checked
            assert opp_after_same.version == opp_before.version

        # 3. Upstream changed (adds genuine deadline + skill): same opportunity updates in place
        state["mode"] = "v2"
        with session_scope(test_settings) as db:
            run3 = run_source_ingestion(
                db, source_id=source_id, fetcher=fetcher, settings=test_settings
            )
            assert run3.run.status == "completed"
            assert run3.run.items_changed == 1
            opp_updated = db.get(Opportunity, opp_id)
            assert opp_updated is not None
            assert opp_updated.title == "Software Engineer Intern (Updated)"
            assert opp_updated.deadline_at is not None
            assert opp_updated.version >= 3
            skill_names = {link.skill.name for link in opp_updated.opportunity_skills}
            assert {"Python", "PostgreSQL", "Docker"}.issubset(skill_names)
            rems = db.scalars(
                select(Reminder).where(
                    Reminder.user_id == student_id,
                    Reminder.opportunity_id == opp_id,
                    Reminder.status == "scheduled",
                )
            ).all()
            assert len(rems) >= 1  # real deadline triggered automatic reminders cleanly

        # 4. Upstream HTTP failure leaves verified opportunity intact and records failure metadata
        state["mode"] = "error"
        with session_scope(test_settings) as db:
            run4 = run_source_ingestion(
                db, source_id=source_id, fetcher=fetcher, settings=test_settings
            )
            assert run4.run.status == "failed"
            src_row = db.get(OpportunitySource, source_id)
            assert src_row is not None
            assert src_row.consecutive_failures >= 1
            assert src_row.last_failure_at is not None
            opp_intact = db.get(Opportunity, opp_id)
            assert opp_intact is not None
            assert opp_intact.verification_status == "verified"
    finally:
        with session_scope(test_settings) as db:
            for sid in created_source_ids:
                db.execute(
                    delete(OpportunitySubmission).where(OpportunitySubmission.source_id == sid)
                )
                db.execute(
                    delete(OpportunitySourceRun).where(OpportunitySourceRun.source_id == sid)
                )
                db.execute(delete(OpportunitySource).where(OpportunitySource.id == sid))
            for oid in created_opp_ids:
                db.execute(delete(Reminder).where(Reminder.opportunity_id == oid))
                db.execute(delete(SavedOpportunity).where(SavedOpportunity.opportunity_id == oid))
                db.execute(delete(Opportunity).where(Opportunity.id == oid))
            for uid in created_user_ids:
                db.execute(delete(User).where(User.id == uid))


def test_bootstrap_real_sources_is_idempotent_without_demo_data(test_settings: Settings) -> None:
    curated_names = [spec.name for spec in CURATED_REAL_SOURCES]
    with session_scope(test_settings) as db:
        preexisting = set(
            db.scalars(
                select(OpportunitySource.name).where(OpportunitySource.name.in_(curated_names))
            ).all()
        )

    try:
        first = bootstrap_real_sources(test_settings, dns_resolver=_public_dns)
        assert first["sources_created"] + first["sources_existing"] >= len(CURATED_REAL_SOURCES)

        second = bootstrap_real_sources(test_settings, dns_resolver=_public_dns)
        assert second["sources_created"] == 0
        assert second["sources_existing"] >= len(CURATED_REAL_SOURCES)

        with session_scope(test_settings) as db:
            rows = db.scalars(
                select(OpportunitySource).where(OpportunitySource.name.in_(curated_names))
            ).all()
            assert len(rows) == len(CURATED_REAL_SOURCES)
            assert all(row.enabled and row.terms_reviewed_at is not None for row in rows)
            for row in rows:
                assert "demo.deadlinex.invalid" not in row.base_url
    finally:
        to_remove = [name for name in curated_names if name not in preexisting]
        if to_remove:
            with session_scope(test_settings) as db:
                db.execute(delete(OpportunitySource).where(OpportunitySource.name.in_(to_remove)))


def test_eligibility_extraction_rejects_english_prose_false_positives() -> None:
    from app.ingestion.extractor import extract_eligibility_rules

    # Generic prose with "will be", "help me", "Scale AI", "AI tools", "it" must stay empty.
    prose = (
        "Scale AI is building the future. You will be working on content and Design tools "
        "powered by AI to help me improve the platform. It is an exciting team."
    )
    assert extract_eligibility_rules(prose) == {}

    # Explicit academic criteria must still match accurately.
    explicit = "Open to B.E./B.Tech students in CS, CSE or AI/ML graduating batch 2027."
    rules = extract_eligibility_rules(explicit)
    assert set(rules.get("degrees", [])) == {"be", "btech"}
    assert set(rules.get("branches", [])) == {"ai_ml", "cse"}
    assert rules.get("graduation_years") == [2027]

    # Rubrik Greenhouse config omits company_name override so "Rubrik Job Board" uses "Rubrik".
    rubrik_cfg = next(s.config for s in CURATED_REAL_SOURCES if "Rubrik" in s.name)
    entries = get_connector("json_api_generic").parse(
        body_text=json.dumps(
            {
                "jobs": [
                    {
                        "id": 9999,
                        "title": "Software Engineer - Winter Intern",
                        "company_name": "Rubrik Job Board",
                        "absolute_url": "https://www.rubrik.com/company/careers/departments/job.9999",
                        "location": {"name": "Bangalore"},
                        "content": "<p>You will be working on AI security tooling.</p>",
                    }
                ]
            }
        ),
        base_url="https://boards-api.greenhouse.io/v1/boards/rubrik/jobs?content=true",
        config=rubrik_cfg,
    )
    assert len(entries) == 1
    assert entries[0].organization == "Rubrik"
    extracted = extract_opportunity_fields(entries[0], source_name="Rubrik")
    assert extracted.eligibility == {}


def test_source_removal_retires_listings_preserves_admin_edits_and_enforces_rate_limit(
    test_settings: Settings,
) -> None:
    from app.db.real_sources import purge_orphaned_test_submissions
    from app.modules.applications.models import Application

    suffix = uuid4().hex[:8]
    created_source_ids: list[UUID] = []
    created_opp_ids: list[UUID] = []
    created_user_ids: list[UUID] = []
    feed_state: dict[str, object] = {"mode": "initial"}

    with session_scope(test_settings) as db:
        seed_catalog(db)
        cat = db.scalar(select(Category).where(Category.slug == "internships"))
        assert cat is not None
        admin = User(
            firebase_uid=f"p4-adm-{suffix}",
            email=f"p4-adm-{suffix}@example.edu",
            email_verified=True,
            role="admin",
        )
        student = User(
            firebase_uid=f"p4-stu-{suffix}",
            email=f"p4-stu-{suffix}@example.edu",
            email_verified=True,
            role="student",
        )
        db.add_all([admin, student])
        db.flush()
        created_user_ids.extend([admin.id, student.id])
        admin_id, student_id, cat_id = admin.id, student.id, cat.id

    feed_url = f"https://boards-api.greenhouse.io/v1/boards/p4test-{suffix}/jobs?content=true"
    gh_cfg = next(s.config for s in CURATED_REAL_SOURCES if "Rubrik" in s.name)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        mode = feed_state["mode"]
        if mode == "error":
            return httpx.Response(503, text="upstream down")
        if mode == "initial":
            jobs = [
                {
                    "id": f"keep-{suffix}",
                    "title": "Backend Engineering Intern",
                    "location": {"name": "Bangalore"},
                    "absolute_url": f"https://jobs.example.org/{suffix}/keep",
                    "content": "<p>Build distributed Python APIs cleanly.</p>",
                },
                {
                    "id": f"drop-{suffix}",
                    "title": "Frontend Engineering Intern",
                    "location": {"name": "Remote"},
                    "absolute_url": f"https://jobs.example.org/{suffix}/drop",
                    "content": "<p>Build React interfaces cleanly.</p>",
                },
            ]
        elif mode == "edited_sync":
            jobs = [
                {
                    "id": f"keep-{suffix}",
                    "title": "Upstream Overwritten Intern Title",
                    "location": {"name": "Palo Alto"},
                    "absolute_url": f"https://jobs.example.org/{suffix}/keep",
                    "application_deadline": (datetime.now(timezone.utc) + timedelta(days=20))
                    .date()
                    .isoformat(),
                    "content": "<p>Build distributed Python APIs and PostgreSQL cleanly.</p>",
                },
                {
                    "id": f"drop-{suffix}",
                    "title": "Frontend Engineering Intern",
                    "location": {"name": "Remote"},
                    "absolute_url": f"https://jobs.example.org/{suffix}/drop",
                    "content": "<p>Build React interfaces cleanly.</p>",
                },
            ]
        else:
            # drop-{suffix} removed from upstream board cleanly (HTTP 200, len < max_items)
            jobs = [
                {
                    "id": f"keep-{suffix}",
                    "title": "Upstream Overwritten Intern Title",
                    "location": {"name": "Palo Alto"},
                    "absolute_url": f"https://jobs.example.org/{suffix}/keep",
                    "application_deadline": (datetime.now(timezone.utc) + timedelta(days=20))
                    .date()
                    .isoformat(),
                    "content": "<p>Build distributed Python APIs and PostgreSQL cleanly.</p>",
                },
            ]
        return httpx.Response(200, text=json.dumps({"jobs": jobs}))

    fetcher = SafeFetcher(
        max_retries=0,
        resolver=_public_dns,
        transport=httpx.MockTransport(handler),
        sleep_fn=lambda _s: None,
    )

    try:
        with session_scope(test_settings) as db:
            src = OpportunitySource(
                name=f"P4Source-{suffix}",
                base_url=feed_url,
                source_type="api",
                connector_key="json_api_generic",
                config=gh_cfg,
                rate_limit_per_minute=4,
                enabled=True,
                terms_reviewed_at=datetime.now(timezone.utc),
                default_category_id=cat_id,
            )
            db.add(src)
            db.flush()
            source_id = src.id
            created_source_ids.append(source_id)

        # 1. Initial sync -> 2 staged opps; approve keep, track app on drop after approve
        with session_scope(test_settings) as db:
            run_source_ingestion(db, source_id=source_id, fetcher=fetcher, settings=test_settings)
            subs = db.scalars(
                select(OpportunitySubmission).where(OpportunitySubmission.source_id == source_id)
            ).all()
            assert len(subs) == 2
            sub_keep = next(s for s in subs if "Backend" in (s.title or ""))
            sub_drop = next(s for s in subs if "Frontend" in (s.title or ""))
            assert sub_keep.opportunity_id and sub_drop.opportunity_id
            keep_id, drop_id = sub_keep.opportunity_id, sub_drop.opportunity_id
            created_opp_ids.extend([keep_id, drop_id])

            # Admin approves keep WITH manual edits (sets updated_by = admin_id)
            approve_submission(
                db,
                submission_id=sub_keep.id,
                admin_user_id=admin_id,
                payload=SubmissionApproveIn(
                    edits={
                        "version": 1,
                        "title": "Curated Backend Intern (India)",
                        "location": "Bengaluru",
                    }
                ),
            )
            approve_submission(
                db,
                submission_id=sub_drop.id,
                admin_user_id=admin_id,
                payload=SubmissionApproveIn(note="Approved frontend role"),
            )
            db.add(
                Application(
                    user_id=student_id,
                    opportunity_id=drop_id,
                    status="applied",
                )
            )
            db.flush()

        # 2. Upstream updates keep -> admin title & location stay intact, deadline backfills!
        feed_state["mode"] = "edited_sync"
        with session_scope(test_settings) as db:
            run_source_ingestion(db, source_id=source_id, fetcher=fetcher, settings=test_settings)
            keep_opp = db.get(Opportunity, keep_id)
            assert keep_opp is not None
            assert keep_opp.title == "Curated Backend Intern (India)"
            assert keep_opp.location == "Bengaluru"
            assert keep_opp.deadline_at is not None  # missing field safely backfilled

        # 3. Temporary HTTP 503 failure MUST NOT mark drop as expired
        feed_state["mode"] = "error"
        with session_scope(test_settings) as db:
            run_err = run_source_ingestion(
                db, source_id=source_id, fetcher=fetcher, settings=test_settings
            )
            assert run_err.run.status == "failed"
            drop_opp = db.get(Opportunity, drop_id)
            assert drop_opp is not None and drop_opp.verification_status == "verified"

        # 4. Clean removal in HTTP 200 expires drop without deleting historical Application
        feed_state["mode"] = "removed"
        with session_scope(test_settings) as db:
            run_rm = run_source_ingestion(
                db, source_id=source_id, fetcher=fetcher, settings=test_settings
            )
            assert run_rm.run.status == "completed"
            drop_opp = db.get(Opportunity, drop_id)
            assert drop_opp is not None and drop_opp.verification_status == "expired"
            assert drop_opp.link_status == "broken"
            app_row = db.scalar(
                select(Application).where(
                    Application.user_id == student_id, Application.opportunity_id == drop_id
                )
            )
            assert app_row is not None  # historical application preserved!

        # 5. Exceeding rate_limit_per_minute (4) records 'rate_limited' without disabling source
        with session_scope(test_settings) as db:
            run_rl = run_source_ingestion(
                db, source_id=source_id, fetcher=fetcher, settings=test_settings
            )
            assert run_rl.run.status == "rate_limited"
            assert run_rl.run.http_status == 429
            src_check = db.get(OpportunitySource, source_id)
            assert src_check is not None and src_check.enabled is True

        # 6. Orphan test submission cleanup only deletes synthetic orphan rows
        with session_scope(test_settings) as db:
            syn_sub = OpportunitySubmission(
                submitted_by=None,
                source_id=None,
                submission_kind="automated",
                url=f"https://careers.example.org/jobs/dist-{suffix[:6]}",
                title="Distributed Systems Intern 2027",
                status="pending",
            )
            user_sub = OpportunitySubmission(
                submitted_by=student_id,
                source_id=None,
                submission_kind="user",
                url=f"https://example.edu/real-user-sub-{suffix}",
                title="Legit User Submission",
                status="pending",
            )
            db.add_all([syn_sub, user_sub])
            db.flush()
            user_sub_id = user_sub.id

        deleted_count = purge_orphaned_test_submissions(test_settings)
        assert deleted_count >= 1
        with session_scope(test_settings) as db:
            assert db.get(OpportunitySubmission, user_sub_id) is not None
            db.execute(delete(OpportunitySubmission).where(OpportunitySubmission.id == user_sub_id))
    finally:
        with session_scope(test_settings) as db:
            for sid in created_source_ids:
                db.execute(
                    delete(OpportunitySubmission).where(OpportunitySubmission.source_id == sid)
                )
                db.execute(
                    delete(OpportunitySourceRun).where(OpportunitySourceRun.source_id == sid)
                )
                db.execute(delete(OpportunitySource).where(OpportunitySource.id == sid))
            for oid in created_opp_ids:
                db.execute(delete(Application).where(Application.opportunity_id == oid))
                db.execute(delete(Reminder).where(Reminder.opportunity_id == oid))
                db.execute(delete(SavedOpportunity).where(SavedOpportunity.opportunity_id == oid))
                db.execute(delete(Opportunity).where(Opportunity.id == oid))
            for uid in created_user_ids:
                db.execute(delete(User).where(User.id == uid))
