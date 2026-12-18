"""Tests for Indian opportunity coverage, connectors, dedupe, and admin review."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.core.config import Settings
from app.core.db import session_scope
from app.core.security import get_current_user
from app.db.real_sources import CURATED_REAL_SOURCES, bootstrap_real_sources
from app.db.seed import seed_catalog
from app.ingestion.connectors.base import RawEntry, get_connector
from app.ingestion.deduplicator import detect_duplicate_opportunity, locations_compatible
from app.ingestion.extractor import (
    extract_eligibility_rules,
    extract_opportunity_fields,
    parse_deadline_text,
)
from app.ingestion.fetcher import SafeFetcher
from app.ingestion.normalizer import classify_and_normalize_geography
from app.ingestion.pipeline import run_source_ingestion
from app.main import app
from app.modules.catalog.models import Category
from app.modules.opportunities.models import Opportunity, OpportunitySubmission
from app.modules.opportunities.service import (
    canonicalize_url,
    compute_content_hash,
    normalize_organization,
)
from app.modules.sources.models import OpportunitySource
from app.modules.users.models import User


def _public_dns(_host: str, _port: int) -> list[str]:
    return ["93.184.216.34"]


def test_geography_normalization_india_global_international() -> None:
    bengaluru = classify_and_normalize_geography(location="Bangalore, Karnataka, India")
    assert bengaluru.country == "India"
    assert bengaluru.city == "Bengaluru"
    assert bengaluru.state == "Karnataka"
    assert bengaluru.geographic_scope == "india"
    assert bengaluru.is_india is True
    assert bengaluru.location == "Bengaluru, Karnataka, India"

    gurugram = classify_and_normalize_geography(location="Gurgaon, Haryana")
    assert gurugram.country == "India"
    assert gurugram.city == "Gurugram"
    assert gurugram.geographic_scope == "india"
    assert gurugram.location == "Gurugram, Haryana"

    india_remote = classify_and_normalize_geography(
        location=None, work_mode="remote", raw_country="India"
    )
    assert india_remote.country == "India"
    assert india_remote.geographic_scope == "india"
    assert india_remote.location == "Remote, India"

    global_online = classify_and_normalize_geography(
        location="Online",
        work_mode="remote",
        context_text="Open to worldwide student teams in any country",
    )
    assert global_online.geographic_scope == "global"
    assert global_online.country == "Global"
    assert global_online.is_india is False

    us_onsite = classify_and_normalize_geography(location="Austin, TX, United States")
    assert us_onsite.geographic_scope == "international"
    assert us_onsite.country == "United States"
    assert us_onsite.is_india is False


def test_parse_deadline_handles_ist_and_pst_and_eligibility_ignores_false_tokens() -> None:
    ist_parsed = parse_deadline_text("Dec 20, 2026 11:59 PM IST (Asia/Kolkata)")
    assert ist_parsed.deadline_at is not None
    assert ist_parsed.deadline_has_time is True
    # 2026-12-20 23:59 +05:30 == 2026-12-20 18:29 UTC
    assert ist_parsed.deadline_at == datetime(2026, 12, 20, 18, 29, tzinfo=timezone.utc)

    pst_parsed = parse_deadline_text("Jan 17, 2027 09:30 AM PST (Canada/Pacific)")
    assert pst_parsed.deadline_at == datetime(2027, 1, 17, 17, 30, tzinfo=timezone.utc)

    prose = (
        "This internship will be a great place to help me and my peers grow our communication. "
        "We also study engineering ethics."
    )
    assert extract_eligibility_rules(prose) == {}

    strict = extract_eligibility_rules(
        "Eligible for B.E./B.Tech students in CS or AI/ML (2027 batch)."
    )
    assert "be" in strict["degrees"]
    assert "btech" in strict["degrees"]
    assert "cse" in strict["branches"]
    assert "ai_ml" in strict["branches"]
    assert 2027 in strict["graduation_years"]


def test_connectors_parse_unstop_devfolio_and_ffe_shapes() -> None:
    connector = get_connector("json_api_generic")

    # 1. Unstop-style payload with list-of-dicts skills/locations/filters & compensation range
    unstop_spec = next(
        s for s in CURATED_REAL_SOURCES if s.name == "Unstop Software Internships — Public API"
    )
    unstop_payload = json.dumps(
        {
            "data": {
                "data": [
                    {
                        "id": 991001,
                        "public_url": "internships/software-engineer-intern-acme-991001",
                        "title": "Software Engineer Internship",
                        "organisation": {"name": "Acme India Pvt Ltd"},
                        "details": "<p>Build Python &amp; FastAPI APIs for B.Tech students.</p>",
                        "end_date": "2027-01-20T00:00:00+05:30",
                        "updated_at": "2026-12-12T10:00:00+05:30",
                        "region": "online",
                        "filters": [{"name": "Engineering Students"}, {"name": "Undergraduate"}],
                        "required_skills": [{"skill_name": "Python"}, {"skill_name": "PostgreSQL"}],
                        "locations": [
                            {"city": "Bangalore", "state": "Karnataka", "country": "India"}
                        ],
                        "jobDetail": {
                            "type": "in_office",
                            "min_salary": 20000,
                            "max_salary": 30000,
                            "currency": "fa-rupee",
                            "pay_in": "monthly",
                            "locations": ["Bangalore"],
                        },
                    },
                    {
                        "id": 991002,
                        "public_url": "internships/hr-intern-991002",
                        "title": "HR Recruitment Internship",
                        "organisation": {"name": "Acme India Pvt Ltd"},
                    },
                ]
            }
        }
    )
    unstop_entries = connector.parse(
        body_text=unstop_payload,
        base_url=unstop_spec.base_url,
        config=unstop_spec.config,
    )
    assert len(unstop_entries) == 1
    entry = unstop_entries[0]
    assert entry.external_id == "unstop-991001"
    assert entry.source_url == "https://unstop.com/internships/software-engineer-intern-acme-991001"
    assert entry.compensation_text == "₹20,000 - ₹30,000/month"
    assert entry.work_mode_raw == "onsite"
    assert entry.city_raw == "Bangalore"
    assert entry.country_raw == "India"
    assert "Python" in entry.skills_raw

    extracted = extract_opportunity_fields(
        entry, default_category_slug="internships", source_name=unstop_spec.name
    )
    assert extracted.location == "Bengaluru"
    assert extracted.country == "India"
    assert extracted.geographic_scope == "india"
    assert extracted.deadline_at == datetime(2027, 1, 19, 18, 30, tzinfo=timezone.utc)

    # 2. Devfolio-style payload preserving reg_ends_at separately from starts_at/ends_at
    devfolio_spec = next(
        s for s in CURATED_REAL_SOURCES if s.name == "Devfolio Open Hackathons — Public API"
    )
    devfolio_payload = json.dumps(
        {
            "result": [
                {
                    "uuid": "df-hack-1",
                    "name": "Chennai Campus Hack",
                    "slug": "chennai-campus-hack",
                    "tagline": "36-hour student buildathon in Chennai.",
                    "desc": "Open to B.Tech / B.E. college students across India.",
                    "starts_at": "2027-02-01T03:30:00.000Z",
                    "ends_at": "2027-02-02T12:00:00.000Z",
                    "city": "Chennai",
                    "state": "Tamil Nadu",
                    "country": "India",
                    "location": "VIT Chennai, Tamil Nadu, India",
                    "is_online": False,
                    "hackathon_setting": {"reg_ends_at": "2027-01-25T18:29:00.000Z"},
                    "themes": [{"name": "AI/ML"}, {"name": "Web3"}],
                }
            ]
        }
    )
    df_entries = connector.parse(
        body_text=devfolio_payload,
        base_url=devfolio_spec.base_url,
        config=devfolio_spec.config,
    )
    assert len(df_entries) == 1
    df_ext = extract_opportunity_fields(
        df_entries[0], default_category_slug="hackathons", source_name=devfolio_spec.name
    )
    assert df_ext.application_url == "https://chennai-campus-hack.devfolio.co/"
    assert df_ext.deadline_at == datetime(2027, 1, 25, 18, 29, tzinfo=timezone.utc)
    assert df_ext.event_starts_at_raw == "2027-02-01T03:30:00.000Z"
    assert df_ext.geographic_scope == "india"
    assert df_ext.work_mode == "onsite"

    # 3. FFE WP JSON title unescaping & India classification without inventing deadline
    ffe_spec = next(
        s
        for s in CURATED_REAL_SOURCES
        if s.name == "Foundation For Excellence (FFE) — India Scholarships API"
    )
    ffe_payload = json.dumps(
        [
            {
                "id": 16250,
                "slug": "ffe-info-edge-scholarship-program",
                "link": "https://ffe.org/ffe-info-edge-scholarship-program/",
                "modified": "2026-07-27T13:58:42",
                "title": {"rendered": "FFE &#8211; Info Edge Scholarship Program"},
                "content": {
                    "rendered": "<p>For first-year B.E./B.Tech engineering students in India.</p>"
                },
            },
            {
                "id": 99999,
                "slug": "scholarships",
                "link": "https://ffe.org/scholarships/",
                "title": {"rendered": "Scholarships Overview"},
                "content": {"rendered": "<p>Overview</p>"},
            },
        ]
    )
    ffe_entries = connector.parse(
        body_text=ffe_payload,
        base_url=ffe_spec.base_url,
        config=ffe_spec.config,
    )
    assert len(ffe_entries) == 1
    ffe_ext = extract_opportunity_fields(
        ffe_entries[0], default_category_slug="scholarships", source_name=ffe_spec.name
    )
    assert ffe_ext.title == "FFE – Info Edge Scholarship Program"
    assert ffe_ext.country == "India"
    assert ffe_ext.geographic_scope == "india"
    assert ffe_ext.deadline_at is None
    assert "be" in ffe_ext.eligibility.get("degrees", [])


def test_location_and_category_aware_deduplication(db_session) -> None:
    seed_catalog(db_session)
    db_session.flush()
    intern_cat = db_session.scalar(select(Category).where(Category.slug == "internships"))
    hack_cat = db_session.scalar(select(Category).where(Category.slug == "hackathons"))
    assert intern_cat and hack_cat

    tag = uuid4().hex[:8]
    existing_us = Opportunity(
        category_id=intern_cat.id,
        title="Sales Engineering Intern",
        organization=f"CloudLab {tag}",
        organization_normalized=normalize_organization(f"CloudLab {tag}"),
        location="Austin, TX, United States",
        country="United States",
        geographic_scope="international",
        application_url=f"https://example.org/jobs/{tag}-us",
        source_url=f"https://example.org/jobs/{tag}-us",
        canonical_url=canonicalize_url(f"https://example.org/jobs/{tag}-us"),
        content_hash=compute_content_hash(
            title="Sales Engineering Intern",
            organization_normalized=normalize_organization(f"CloudLab {tag}"),
            canonical_url=canonicalize_url(f"https://example.org/jobs/{tag}-us"),
        ),
        verification_status="pending_verification",
    )
    existing_in = Opportunity(
        category_id=intern_cat.id,
        title="Software Engineering Intern",
        organization=f"FinTech {tag}",
        organization_normalized=normalize_organization(f"FinTech {tag}"),
        location="Bengaluru, Karnataka, India",
        country="India",
        geographic_scope="india",
        application_url=f"https://example.org/jobs/{tag}-in",
        source_url=f"https://example.org/jobs/{tag}-in",
        canonical_url=canonicalize_url(f"https://example.org/jobs/{tag}-in"),
        content_hash=compute_content_hash(
            title="Software Engineering Intern",
            organization_normalized=normalize_organization(f"FinTech {tag}"),
            canonical_url=canonicalize_url(f"https://example.org/jobs/{tag}-in"),
        ),
        verification_status="pending_verification",
    )
    db_session.add_all([existing_us, existing_in])
    db_session.flush()

    assert not locations_compatible(
        "London, United Kingdom", "United Kingdom", existing_us.location, existing_us.country
    )

    # Distinct country/city must NOT flag false fuzzy duplicate
    london_res = detect_duplicate_opportunity(
        db_session,
        title="Sales Engineering Intern",
        organization_normalized=normalize_organization(f"CloudLab {tag}"),
        canonical_url=canonicalize_url(f"https://example.org/jobs/{tag}-uk"),
        source_url=f"https://example.org/jobs/{tag}-uk",
        content_hash="hash-uk",
        deadline_at=None,
        location="London, United Kingdom",
        country="United Kingdom",
        category_slug="internships",
    )
    assert london_res.match_type == "none"

    # Same org + distinct category must NOT merge
    hack_res = detect_duplicate_opportunity(
        db_session,
        title="Software Engineering Intern",
        organization_normalized=normalize_organization(f"FinTech {tag}"),
        canonical_url=canonicalize_url(f"https://example.org/hack/{tag}-in"),
        source_url=f"https://example.org/hack/{tag}-in",
        content_hash="hash-hack",
        deadline_at=None,
        location="Bengaluru, Karnataka, India",
        country="India",
        category_slug="hackathons",
    )
    assert hack_res.match_type == "none"

    # Same org + same city + same category + near title MUST detect fuzzy duplicate
    same_res = detect_duplicate_opportunity(
        db_session,
        title="Software Engineering Intern - Backend",
        organization_normalized=normalize_organization(f"FinTech {tag}"),
        canonical_url=canonicalize_url(f"https://example.org/jobs/{tag}-in-dup"),
        source_url=f"https://example.org/jobs/{tag}-in-dup",
        content_hash="hash-in-dup",
        deadline_at=None,
        location="Bangalore, India",
        country="India",
        category_slug="internships",
    )
    assert same_res.match_type == "fuzzy"
    assert same_res.candidate_opportunity_id == existing_in.id


def test_paginated_ingestion_and_snapshot_completeness_guard(test_settings: Settings) -> None:
    tag = uuid4().hex[:8]
    base_url = f"https://mock-india-jobs-{tag}.example.org/api/list"
    state: dict[str, str] = {"mode": "page_capped"}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /\n")
        if state["mode"] == "forbidden":
            return httpx.Response(403, text="Forbidden")
        page = request.url.params.get("page", "1")
        if state["mode"] == "page_capped":
            if page == "1":
                return httpx.Response(
                    200,
                    json={
                        "items": [
                            {
                                "id": f"p1-{tag}",
                                "title": "Python Intern",
                                "url": f"https://mock-india-jobs-{tag}.example.org/1",
                                "loc": "Bengaluru, India",
                            }
                        ]
                    },
                    headers={"content-type": "application/json"},
                )
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "id": f"p2-{tag}",
                            "title": "AI Intern",
                            "url": f"https://mock-india-jobs-{tag}.example.org/2",
                            "loc": "Hyderabad, India",
                        }
                    ]
                },
                headers={"content-type": "application/json"},
            )
        # Only page 1 has item (simulated truncated partial list where page 2 dropped out, OR empty)
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "id": f"p1-{tag}",
                        "title": "Python Intern",
                        "url": f"https://mock-india-jobs-{tag}.example.org/1",
                        "loc": "Bengaluru, India",
                    }
                ]
            },
            headers={"content-type": "application/json"},
        )

    fetcher = SafeFetcher(
        transport=httpx.MockTransport(handler),
        resolver=_public_dns,
        max_retries=0,
        sleep_fn=lambda _s: None,
    )

    created_source_id = None
    created_opp_ids: list = []
    try:
        with session_scope(test_settings) as db:
            seed_catalog(db)
            cat = db.scalar(select(Category).where(Category.slug == "internships"))
            assert cat is not None
            src = OpportunitySource(
                name=f"Paginated India Source {tag}",
                base_url=base_url,
                source_type="api",
                connector_key="json_api_generic",
                config={
                    "max_items": 20,
                    "partial_snapshot": True,
                    "items_path": "items",
                    "pagination": {
                        "param": "page",
                        "start": 1,
                        "max_pages": 2,
                        "per_page_param": "per_page",
                        "per_page": 1,
                    },
                    "defaults": {"category": "internships", "organization": f"MockOrg {tag}"},
                    "fields": {
                        "external_id": "id",
                        "title": "title",
                        "source_url": "url",
                        "location": "loc",
                    },
                },
                fetch_interval_minutes=360,
                rate_limit_per_minute=60,
                enabled=True,
                terms_reviewed_at=datetime.now(timezone.utc),
                default_category_id=cat.id,
            )
            db.add(src)
            db.flush()
            created_source_id = src.id

        with session_scope(test_settings) as db:
            res = run_source_ingestion(
                db, source_id=created_source_id, fetcher=fetcher, settings=test_settings
            )
            assert res.run.items_found == 2
            assert res.run.items_new == 2
            opps = db.scalars(
                select(Opportunity).where(Opportunity.primary_source_id == created_source_id)
            ).all()
            created_opp_ids = [o.id for o in opps]
            assert len(opps) == 2
            assert {o.geographic_scope for o in opps} == {"india"}

        # Partial snapshot missing p2 MUST NOT expire p2!
        state["mode"] = "missing_p2"
        with session_scope(test_settings) as db:
            run_source_ingestion(
                db, source_id=created_source_id, fetcher=fetcher, settings=test_settings
            )
            opps = db.scalars(
                select(Opportunity).where(Opportunity.primary_source_id == created_source_id)
            ).all()
            assert all(o.verification_status == "pending_verification" for o in opps)

        # HTTP 403 MUST track failure cleanly and MUST NOT expire any existing opportunity
        state["mode"] = "forbidden"
        with session_scope(test_settings) as db:
            res_403 = run_source_ingestion(
                db, source_id=created_source_id, fetcher=fetcher, settings=test_settings
            )
            assert res_403.run.http_status == 403
            assert res_403.run.status == "failed"
            src_row = db.get(OpportunitySource, created_source_id)
            assert src_row is not None and src_row.consecutive_failures == 1
            opps = db.scalars(
                select(Opportunity).where(Opportunity.primary_source_id == created_source_id)
            ).all()
            assert all(o.verification_status == "pending_verification" for o in opps)
    finally:
        with session_scope(test_settings) as db:
            if created_opp_ids:
                db.execute(
                    delete(OpportunitySubmission).where(
                        OpportunitySubmission.opportunity_id.in_(created_opp_ids)
                    )
                )
                db.execute(delete(Opportunity).where(Opportunity.id.in_(created_opp_ids)))
            if created_source_id:
                db.execute(
                    delete(OpportunitySource).where(OpportunitySource.id == created_source_id)
                )


def test_public_geographic_filter_and_admin_review_filters(test_settings: Settings) -> None:
    tag = uuid4().hex[:8]
    created_ids: list = []
    sub_ids: list = []
    admin_uid = None
    student_uid = None

    with session_scope(test_settings) as db:
        seed_catalog(db)
        intern_cat = db.scalar(select(Category).where(Category.slug == "internships"))
        hack_cat = db.scalar(select(Category).where(Category.slug == "hackathons"))
        assert intern_cat and hack_cat

        admin_u = User(
            firebase_uid=f"adm-ind-{tag}",
            email=f"adm-ind-{tag}@deadlinex.test",
            email_verified=True,
            role="admin",
            status="active",
        )
        stud_u = User(
            firebase_uid=f"stu-ind-{tag}",
            email=f"stu-ind-{tag}@deadlinex.test",
            email_verified=True,
            role="student",
            status="active",
        )
        db.add_all([admin_u, stud_u])
        db.flush()
        admin_uid, student_uid = admin_u.id, stud_u.id

        now = datetime.now(timezone.utc)
        opp_in = Opportunity(
            category_id=intern_cat.id,
            title=f"India Verified SWE Intern {tag}",
            organization=f"IndiaCorp {tag}",
            organization_normalized=normalize_organization(f"IndiaCorp {tag}"),
            location="Bengaluru, Karnataka, India",
            country="India",
            geographic_scope="india",
            deadline_at=now + timedelta(days=10),
            published_at=now,
            verification_status="verified",
            application_url=f"https://example.org/in/{tag}",
            source_url=f"https://example.org/in/{tag}",
            canonical_url=canonicalize_url(f"https://example.org/in/{tag}"),
            content_hash=f"hash-in-{tag}",
        )
        opp_global = Opportunity(
            category_id=hack_cat.id,
            title=f"Global Verified AI Hack {tag}",
            organization=f"WorldHack {tag}",
            organization_normalized=normalize_organization(f"WorldHack {tag}"),
            location="Online (Global)",
            country="Global",
            geographic_scope="global",
            deadline_at=now + timedelta(days=12),
            published_at=now,
            verification_status="verified",
            application_url=f"https://example.org/gl/{tag}",
            source_url=f"https://example.org/gl/{tag}",
            canonical_url=canonicalize_url(f"https://example.org/gl/{tag}"),
            content_hash=f"hash-gl-{tag}",
        )
        opp_us = Opportunity(
            category_id=intern_cat.id,
            title=f"US Verified Intern {tag}",
            organization=f"USCorp {tag}",
            organization_normalized=normalize_organization(f"USCorp {tag}"),
            location="San Francisco, CA, United States",
            country="United States",
            geographic_scope="international",
            deadline_at=None,
            published_at=now,
            verification_status="pending_verification",
            application_url=f"https://example.org/us/{tag}",
            source_url=f"https://example.org/us/{tag}",
            canonical_url=canonicalize_url(f"https://example.org/us/{tag}"),
            content_hash=f"hash-us-{tag}",
        )
        db.add_all([opp_in, opp_global, opp_us])
        db.flush()
        created_ids.extend([opp_in.id, opp_global.id, opp_us.id])

        sub_pending = OpportunitySubmission(
            submission_kind="automated",
            opportunity_id=opp_us.id,
            url=opp_us.application_url,
            title=opp_us.title,
            status="pending",
        )
        db.add(sub_pending)
        db.flush()
        sub_ids.append(sub_pending.id)

    client = TestClient(app)
    try:
        # Public India filter returns India opp, excludes global/US
        resp_in = client.get("/v1/opportunities", params={"geographic_scope": "india", "q": tag})
        assert resp_in.status_code == 200
        titles_in = [i["title"] for i in resp_in.json()["items"]]
        assert f"India Verified SWE Intern {tag}" in titles_in
        assert f"Global Verified AI Hack {tag}" not in titles_in

        # India & Global returns both
        resp_ig = client.get(
            "/v1/opportunities", params={"geographic_scope": "india_or_global", "q": tag}
        )
        assert resp_ig.status_code == 200
        titles_ig = [i["title"] for i in resp_ig.json()["items"]]
        assert f"India Verified SWE Intern {tag}" in titles_ig
        assert f"Global Verified AI Hack {tag}" in titles_ig

        # Invalid geographic_scope rejected with 422
        resp_bad = client.get("/v1/opportunities", params={"geographic_scope": "mars"})
        assert resp_bad.status_code == 422

        # Student cannot access admin submission filters
        with session_scope(test_settings) as db:
            stud_model = db.get(User, student_uid)
            assert stud_model is not None
        app.dependency_overrides[get_current_user] = lambda: stud_model
        resp_403 = client.get("/v1/admin/ingestion/submissions")
        assert resp_403.status_code == 403

        # Admin can filter international + missing_deadline and see summary counts
        with session_scope(test_settings) as db:
            admin_model = db.get(User, admin_uid)
            assert admin_model is not None
        app.dependency_overrides[get_current_user] = lambda: admin_model

        resp_admin = client.get(
            "/v1/admin/ingestion/submissions",
            params={
                "status": "pending",
                "geographic_scope": "international",
                "missing_deadline": "true",
            },
        )
        assert resp_admin.status_code == 200
        payload = resp_admin.json()
        assert any(item["title"] == f"US Verified Intern {tag}" for item in payload["items"])
        assert payload["summary"]["missing_deadline_count"] >= 1
        assert payload["summary"]["by_geographic_scope"].get("international", 0) >= 1

        # Admin analytics includes geographic distribution and missing deadline count
        resp_ana = client.get("/v1/admin/analytics/overview")
        assert resp_ana.status_code == 200
        ana = resp_ana.json()
        assert "missing_deadlines_count" in ana["opportunities"]
        assert len(ana["opportunities"]["by_geographic_scope"]) >= 3
    finally:
        app.dependency_overrides.clear()
        with session_scope(test_settings) as db:
            if sub_ids:
                db.execute(
                    delete(OpportunitySubmission).where(OpportunitySubmission.id.in_(sub_ids))
                )
            if created_ids:
                db.execute(delete(Opportunity).where(Opportunity.id.in_(created_ids)))
            for uid in (admin_uid, student_uid):
                if uid is not None:
                    db.execute(delete(User).where(User.id == uid))


def test_bootstrap_real_sources_includes_india_categories_idempotently(
    test_settings: Settings,
) -> None:
    curated_names = [spec.name for spec in CURATED_REAL_SOURCES]
    with session_scope(test_settings) as db:
        preexisting = set(
            db.scalars(
                select(OpportunitySource.name).where(OpportunitySource.name.in_(curated_names))
            ).all()
        )
    try:
        res = bootstrap_real_sources(test_settings, dns_resolver=_public_dns, enable_sources=True)
        assert res["sources_created"] + res["sources_existing"] >= 15
        with session_scope(test_settings) as db:
            names = {s.name for s in db.scalars(select(OpportunitySource)).all()}
            assert "Devfolio Open Hackathons — Public API" in names
            assert "Foundation For Excellence (FFE) — India Scholarships API" in names
            assert "Unstop Software Internships — Public API" in names
    finally:
        to_remove = [name for name in curated_names if name not in preexisting]
        if to_remove:
            with session_scope(test_settings) as db:
                db.execute(delete(OpportunitySource).where(OpportunitySource.name.in_(to_remove)))


def test_extractor_skips_negated_study_years_and_family_income_caps() -> None:
    entry = RawEntry(
        external_id="ffe-wsp-guard",
        source_url="https://ffe.org/ffe-wsp-scholarship-program/",
        title="FFE WSP Scholarship Program",
        raw_payload="{}",
        category="scholarships",
        organization="Foundation For Excellence (FFE)",
        description=(
            "Students pursuing B.E./B.Tech courses are eligible. Only 1st year applicants are "
            "eligible; applicants already in their 2nd year or above are not eligible. "
            "Combined gross annual family income should be INR 4,00,000 or less."
        ),
        application_url="https://ffe.org/ffe-wsp-scholarship-program/",
    )
    extracted = extract_opportunity_fields(entry, default_category_slug="scholarships")
    assert extracted.compensation_text is None
    assert extracted.eligibility.get("current_years") == [1]
