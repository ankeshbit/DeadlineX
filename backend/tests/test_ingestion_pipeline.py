"""Unit & DB tests for SSRF protection, connectors, extraction, validation, scoring, dedupe."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import patch
from uuid import UUID, uuid4

import httpcore
import httpx
import pytest
from redis import Redis
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.time import utcnow
from app.db.seed import seed_catalog
from app.ingestion.confidence import score_extracted_candidate
from app.ingestion.connectors.base import ConnectorConfigError, get_connector
from app.ingestion.deduplicator import detect_duplicate_opportunity
from app.ingestion.extractor import extract_opportunity_fields, parse_deadline_text
from app.ingestion.fetcher import (
    FetchOversizedError,
    FetchRobotsBlockedError,
    FetchTimeoutError,
    SafeFetcher,
    SSRFBlockedError,
    _SSRFPinnedHTTPTransport,
    _SSRFPinnedNetworkBackend,
    validate_public_http_url,
)
from app.ingestion.normalizer import (
    canonicalize_url,
    merge_sanitized_config,
    normalize_organization,
    sanitize_source_config,
)
from app.ingestion.pipeline import _acquire_source_run_lock, _source_lock_ttl_seconds
from app.ingestion.validator import validate_candidate
from app.modules.catalog.models import Category
from app.modules.opportunities.models import Opportunity
from app.modules.opportunities.service import compute_content_hash


def _public_dns(_host: str, _port: int) -> list[str]:
    return ["93.184.216.34"]


@pytest.mark.parametrize(
    "blocked_url",
    [
        "http://localhost/feed.xml",
        "http://127.0.0.1:8000/feed.xml",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/internal-api",
        "http://192.168.1.10/feed",
        "http://172.16.5.4/feed",
        "http://100.64.0.12/cgnat",
        "http://[::1]/feed",
        "http://[::ffff:127.0.0.1]/feed",
        "https://service.internal/feed",
        "file:///etc/passwd",
        "ftp://example.com/feed.xml",
        "https://user:secret@example.com/feed.xml",
    ],
)
def test_ssrf_blocks_private_loopback_metadata_and_unsafe_urls(blocked_url: str) -> None:
    with pytest.raises(SSRFBlockedError):
        validate_public_http_url(blocked_url, resolver=_public_dns)


def test_ssrf_blocks_private_resolved_dns_and_dns_failures() -> None:
    with pytest.raises(SSRFBlockedError):
        validate_public_http_url(
            "https://rebind.example.org/feed.xml",
            resolver=lambda _h, _p: ["10.1.2.3"],
        )

    with pytest.raises(SSRFBlockedError):
        validate_public_http_url(
            "https://nonexistent.example.invalid/feed.xml",
            resolver=lambda _h, _p: [],
        )


def test_ssrf_enforces_optional_domain_allowlist() -> None:
    validate_public_http_url(
        "https://jobs.trusted.org/rss",
        allowed_domains=["trusted.org"],
        resolver=_public_dns,
    )
    with pytest.raises(SSRFBlockedError):
        validate_public_http_url(
            "https://untrusted.org/rss",
            allowed_domains=["trusted.org"],
            resolver=_public_dns,
        )


def test_fetcher_blocks_redirect_to_private_host() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.url.host == "public.example.org":
            return httpx.Response(302, headers={"Location": "http://127.0.0.1/admin"})
        return httpx.Response(200, text="should never be reached")

    fetcher = SafeFetcher(
        resolver=lambda host, _port: ["127.0.0.1"] if host == "127.0.0.1" else ["93.184.216.34"],
        transport=httpx.MockTransport(handler),
        sleep_fn=lambda _s: None,
    )
    with pytest.raises(SSRFBlockedError):
        fetcher.fetch("https://public.example.org/feed.xml")


def test_fetcher_enforces_robots_size_cap_conditional_and_retries() -> None:
    # 1. robots.txt disallow
    def robots_disallow(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /private/\n")
        return httpx.Response(200, text="<rss/>")

    fetcher_robots = SafeFetcher(
        resolver=_public_dns,
        transport=httpx.MockTransport(robots_disallow),
        sleep_fn=lambda _s: None,
    )
    with pytest.raises(FetchRobotsBlockedError):
        fetcher_robots.fetch("https://example.org/private/feed.xml")

    # 2. Max response size cap
    def oversized(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, text="x" * 2048)

    fetcher_small = SafeFetcher(
        max_response_bytes=512,
        resolver=_public_dns,
        transport=httpx.MockTransport(oversized),
        sleep_fn=lambda _s: None,
    )
    with pytest.raises(FetchOversizedError):
        fetcher_small.fetch("https://example.org/large.xml")

    # 3. Retry bounded transient failures then succeed + ETag 304 handling
    attempts = {"count": 0}

    def flaky(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        attempts["count"] += 1
        if attempts["count"] == 1:
            return httpx.Response(503, text="busy")
        if request.headers.get("If-None-Match") == '"etag-1"':
            return httpx.Response(304)
        return httpx.Response(200, text="ok-body", headers={"ETag": '"etag-1"'})

    fetcher_flaky = SafeFetcher(
        max_retries=2,
        resolver=_public_dns,
        transport=httpx.MockTransport(flaky),
        sleep_fn=lambda _s: None,
    )
    res1 = fetcher_flaky.fetch("https://example.org/feed.xml")
    assert res1.body_text == "ok-body"
    assert res1.retry_count == 1
    assert res1.etag == '"etag-1"'

    res2 = fetcher_flaky.fetch("https://example.org/feed.xml", etag='"etag-1"')
    assert res2.not_modified is True
    assert res2.status_code == 304

    # 4. Timeout exhausts retries
    def always_timeout(_request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    fetcher_timeout = SafeFetcher(
        max_retries=1,
        resolver=_public_dns,
        transport=httpx.MockTransport(always_timeout),
        sleep_fn=lambda _s: None,
    )
    with pytest.raises(FetchTimeoutError):
        fetcher_timeout.fetch("https://example.org/slow.xml", respect_robots=False)


def test_connectors_parse_rss_json_api_and_html_safely() -> None:
    rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>Careers</title>
    <item>
      <guid>rss-101</guid>
      <title>Backend Engineering Intern</title>
      <link>https://example.org/jobs/101?utm_source=rss</link>
      <author>Acme Robotics</author>
      <category>Internship</category>
      <description><![CDATA[<p>Open to <b>B.Tech CS</b> 3rd year students.
      Apply by 2027-08-15. Remote role.</p>]]></description>
    </item>
    </channel></rss>"""
    rss_entries = get_connector("rss_generic").parse(
        body_text=rss_xml,
        base_url="https://example.org/rss.xml",
        config={},
    )
    assert len(rss_entries) == 1
    assert rss_entries[0].external_id == "rss-101"
    assert rss_entries[0].organization == "Acme Robotics"

    json_payload = json.dumps(
        {
            "meta": {"total": 1},
            "data": {
                "items": [
                    {
                        "id": "api-202",
                        "title": "Smart India AI Hackathon",
                        "company": {"name": "InnoLabs"},
                        "url": "/events/202",
                        "kind": "Hackathon",
                        "deadline": "15 Sep 2027",
                        "mode": "Hybrid",
                        "tags": ["Python", "FastAPI"],
                    }
                ]
            },
        }
    )
    api_config = {
        "items_path": "data.items",
        "fields": {
            "external_id": "id",
            "title": "title",
            "organization": "company.name",
            "source_url": "url",
            "category": "kind",
            "deadline_raw": "deadline",
            "work_mode_raw": "mode",
            "skills_raw": "tags",
        },
    }
    api_entries = get_connector("json_api_generic").parse(
        body_text=json_payload,
        base_url="https://api.example.org/v1/opportunities",
        config=api_config,
    )
    assert len(api_entries) == 1
    assert api_entries[0].source_url == "https://api.example.org/events/202"
    assert api_entries[0].skills_raw == ["Python", "FastAPI"]

    html_doc = """
    <html><body>
      <div class="listing">
        <a class="title" href="/grants/50">Merit STEM Scholarship</a>
        <span class="org">National Science Trust</span>
        <span class="dl">Deadline: 2027-10-01</span>
      </div>
    </body></html>
    """
    html_config = {
        "selectors": {
            "item": ".listing",
            "title": ".title",
            "link": ".title",
            "organization": ".org",
            "deadline": ".dl",
        }
    }
    html_entries = get_connector("html_selector").parse(
        body_text=html_doc,
        base_url="https://grants.example.org/index.html",
        config=html_config,
    )
    assert len(html_entries) == 1
    assert html_entries[0].title == "Merit STEM Scholarship"
    assert html_entries[0].source_url == "https://grants.example.org/grants/50"

    with pytest.raises(ConnectorConfigError):
        get_connector("json_api_generic").validate_config({"items_path": "items"})


def test_extraction_validation_redaction_and_confidence_scoring() -> None:
    # Secret redaction & echo preservation
    sanitized = sanitize_source_config({"headers": {"Authorization": "Bearer abc"}, "timeout": 10})
    assert sanitized["headers"]["Authorization"] == "***REDACTED***"
    assert sanitized["timeout"] == 10
    merged = merge_sanitized_config(
        {"headers": {"Authorization": "Bearer abc"}, "timeout": 10},
        {"headers": {"Authorization": "***REDACTED***"}, "timeout": 20},
    )
    assert merged == {"headers": {"Authorization": "Bearer abc"}, "timeout": 20}

    # Deadlines: relative kept NULL, ambiguous slash flagged, rolling set
    rel = parse_deadline_text("in 5 days")
    assert rel.deadline_at is None
    assert rel.warnings

    amb = parse_deadline_text("05/06/2027")
    assert amb.deadline_at is not None
    assert amb.ambiguous is True

    rolling = parse_deadline_text("Rolling basis until filled")
    assert rolling.is_rolling is True
    assert rolling.deadline_at is None

    # Extraction without invented fields + scam warning
    entries = get_connector("rss_generic").parse(
        body_text="""<rss version="2.0"><channel><item>
          <guid>s-1</guid>
          <title>Data Science Fellowship</title>
          <link>https://bit.ly/ds-fellowship</link>
          <description>
            Open to B.Tech CS 4th year batch 2027. Note: registration fee Rs 500.
          </description>
        </item></channel></rss>""",
        base_url="https://example.org/rss.xml",
        config={},
    )
    extracted = extract_opportunity_fields(
        entries[0], default_category_slug="scholarships", source_name="TestFeed"
    )
    assert extracted.organization is None  # never invented!
    assert "btech" in extracted.eligibility.get("degrees", [])
    assert 2027 in extracted.eligibility.get("graduation_years", [])

    now = utcnow()
    val = validate_candidate(
        title=extracted.title,
        organization=extracted.organization,
        category_slug=extracted.category_slug,
        valid_category_slugs={"internships", "hackathons", "scholarships"},
        source_url=extracted.source_url,
        application_url=extracted.application_url,
        description=extracted.description,
        deadline_at=extracted.deadline_at,
        deadline_ambiguous=extracted.deadline_ambiguous,
        extraction_warnings=extracted.extraction_warnings,
        now=now,
    )
    assert val.is_valid is True  # missing org is warning, shortener & scam fee are warnings
    assert any("Organization" in w for w in val.warnings)
    assert any("shortener" in w for w in val.warnings)
    assert any("registration fee" in w for w in val.warnings)

    conf = score_extracted_candidate(
        title=extracted.title,
        organization=extracted.organization,
        description=extracted.description,
        application_url=extracted.application_url or extracted.source_url,
        deadline_present=False,
        deadline_ambiguous=False,
        is_rolling=False,
        eligibility=extracted.eligibility,
        eligibility_text=extracted.eligibility_text,
        source_reliability=Decimal("0.800"),
        validation=val,
    )
    assert Decimal("0.000") <= conf.score <= Decimal("1.000")
    assert conf.reasons


def test_deduplication_exact_and_fuzzy_without_false_positives(db_session: Session) -> None:
    seed_catalog(db_session)
    internship_cat = db_session.query(Category).filter(Category.slug == "internships").one()
    future_dl = datetime.now(timezone.utc) + timedelta(days=30)

    org = "Alpha Cloud Systems"
    org_norm = normalize_organization(org)
    canon = canonicalize_url("https://alphacloud.example.org/careers/swe-intern?utm_source=x")
    c_hash = compute_content_hash(
        title="Software Engineering Intern Summer 2027",
        organization_normalized=org_norm,
        canonical_url=canon,
    )

    existing = Opportunity(
        category_id=internship_cat.id,
        title="Software Engineering Intern Summer 2027",
        organization=org,
        organization_normalized=org_norm,
        deadline_at=future_dl,
        application_url="https://alphacloud.example.org/careers/swe-intern",
        source_url="https://alphacloud.example.org/feed/1",
        canonical_url=canon,
        content_hash=c_hash,
        verification_status="verified",
        published_at=utcnow(),
        version=1,
    )
    db_session.add(existing)
    db_session.flush()

    # 1. Exact canonical URL duplicate
    exact_res = detect_duplicate_opportunity(
        db_session,
        title="Software Engineering Intern Summer 2027",
        organization_normalized=org_norm,
        canonical_url=canon,
        source_url="https://mirror.example.org/1",
        content_hash="different-hash",
        deadline_at=future_dl,
    )
    assert exact_res.exact_opportunity_id == existing.id
    assert exact_res.match_type == "exact_canonical_url"

    # 2. Fuzzy duplicate (same org + close deadline + similar title, different URL/hash)
    fuzzy_res = detect_duplicate_opportunity(
        db_session,
        title="Software Engineering Intern Summer 2027 Program",
        organization_normalized=org_norm,
        canonical_url="https://aggregator.example.org/jobs/alpha-swe",
        source_url="https://aggregator.example.org/jobs/alpha-swe",
        content_hash=f"hash-{uuid4()}",
        deadline_at=future_dl + timedelta(days=1),
    )
    assert fuzzy_res.exact_opportunity_id is None
    assert fuzzy_res.candidate_opportunity_id == existing.id
    assert fuzzy_res.match_type == "fuzzy"

    # 3. Different organization with identical generic title -> NOT flagged as duplicate
    non_dup = detect_duplicate_opportunity(
        db_session,
        title="Software Engineering Intern Summer 2027",
        organization_normalized=normalize_organization("Beta FinTech Pvt Ltd"),
        canonical_url="https://betafintech.example.org/careers/swe-intern",
        source_url="https://betafintech.example.org/careers/swe-intern",
        content_hash=f"hash-{uuid4()}",
        deadline_at=future_dl,
    )
    assert non_dup.exact_opportunity_id is None
    assert non_dup.candidate_opportunity_id is None
    assert non_dup.match_type == "none"


def test_robots_503_not_cached_as_allow_all_and_redirect_hops_checked() -> None:
    # 1. MockTransport returning 503 then 200 "Disallow: /" -> second check must be False
    calls = {"robots": 0}

    def robots_503_then_disallow(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            calls["robots"] += 1
            if calls["robots"] == 1:
                return httpx.Response(503, text="unavailable")
            return httpx.Response(200, text="User-agent: *\nDisallow: /\n")
        return httpx.Response(200, text="ok")

    fetcher = SafeFetcher(
        resolver=_public_dns,
        transport=httpx.MockTransport(robots_503_then_disallow),
        sleep_fn=lambda _s: None,
    )
    assert fetcher.check_robots_allowed("https://example.org/a") is False
    assert fetcher.check_robots_allowed("https://example.org/b") is False
    assert calls["robots"] == 2

    # 2. Timeout fails closed without caching, then 404 or 200 Allow recovers
    timeout_calls = {"robots": 0}

    def robots_timeout_then_allow(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            timeout_calls["robots"] += 1
            if timeout_calls["robots"] == 1:
                raise httpx.ReadTimeout("robots timeout")
            return httpx.Response(200, text="User-agent: *\nAllow: /\n")
        return httpx.Response(200, text="ok")

    fetcher_to = SafeFetcher(
        resolver=_public_dns,
        transport=httpx.MockTransport(robots_timeout_then_allow),
        sleep_fn=lambda _s: None,
    )
    assert fetcher_to.check_robots_allowed("https://example.org/a") is False
    assert fetcher_to.check_robots_allowed("https://example.org/b") is True

    # 3. Redirect hop origin/path enforces robots.txt cleanly
    hop_secret_fetched = {"hit": False}

    def redirect_to_disallowed_origin(request: httpx.Request) -> httpx.Response:
        if request.url.host == "origin-a.example.org" and request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.url.host == "origin-a.example.org" and request.url.path == "/start":
            return httpx.Response(
                302, headers={"Location": "https://origin-b.example.org/secret/feed.xml"}
            )
        if request.url.host == "origin-b.example.org" and request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /secret/\n")
        hop_secret_fetched["hit"] = True
        return httpx.Response(200, text="should-not-fetch")

    fetcher_redir = SafeFetcher(
        resolver=_public_dns,
        transport=httpx.MockTransport(redirect_to_disallowed_origin),
        sleep_fn=lambda _s: None,
    )
    with pytest.raises(FetchRobotsBlockedError):
        fetcher_redir.fetch("https://origin-a.example.org/start", respect_robots=True)
    assert hop_secret_fetched["hit"] is False


def test_real_safefetcher_installs_ssrf_backend_and_fails_closed_on_failure() -> None:
    real_fetcher = SafeFetcher(
        allowed_domains=["example.org"],
        resolver=_public_dns,
    )
    with real_fetcher._build_client() as built_client:
        assert isinstance(built_client._transport, _SSRFPinnedHTTPTransport)
        assert isinstance(
            built_client._transport._pool._network_backend,
            _SSRFPinnedNetworkBackend,
        )

    # Simulate pool ignoring network_backend -> must fail closed with RuntimeError
    class _UnpinnedPool(httpcore.ConnectionPool):
        def __init__(self, *args: object, **kwargs: object) -> None:
            kwargs.pop("network_backend", None)
            super().__init__(*args, **kwargs)  # type: ignore[arg-type]

    with patch("app.ingestion.fetcher.httpcore.ConnectionPool", _UnpinnedPool):
        with pytest.raises(RuntimeError, match="_SSRFPinnedNetworkBackend"):
            real_fetcher._build_client()


def test_source_run_lock_uses_token_lua_release_and_settings_ttl(
    test_settings: Settings,
) -> None:
    source_id = uuid4()
    lock_key = f"ingestion:source_lock:{source_id}"
    custom_settings = test_settings.model_copy(
        update={
            "celery_task_time_limit_seconds": 180,
            "celery_task_soft_time_limit_seconds": 120,
        }
    )
    expected_ttl = _source_lock_ttl_seconds(custom_settings)
    assert expected_ttl == 300

    redis_client = Redis.from_url(custom_settings.redis_url)
    redis_client.delete(lock_key)
    try:
        cm1 = _acquire_source_run_lock(custom_settings, source_id)
        lease1 = cm1.__enter__()
        token1_raw = redis_client.get(lock_key)
        assert token1_raw is not None
        token1 = token1_raw.decode("utf-8") if isinstance(token1_raw, bytes) else str(token1_raw)
        assert str(UUID(token1)) == token1

        ttl = int(redis_client.ttl(lock_key))
        assert 200 <= ttl <= expected_ttl

        # Extend works while owned
        assert lease1.extend(force=True) is True

        # Simulate lock 1 expiring and acquirer 2 taking the lock
        redis_client.delete(lock_key)
        cm2 = _acquire_source_run_lock(custom_settings, source_id)
        lease2 = cm2.__enter__()
        token2_raw = redis_client.get(lock_key)
        assert token2_raw is not None
        token2 = token2_raw.decode("utf-8") if isinstance(token2_raw, bytes) else str(token2_raw)
        assert token2 != token1

        # Acquirer 1 exiting or calling extend MUST NOT touch acquirer 2's lock
        assert lease1.extend(force=True) is False
        cm1.__exit__(None, None, None)
        assert redis_client.get(lock_key) == token2_raw
        assert lease2.extend(force=True) is True

        # Only acquirer 2's release frees lock 2
        cm2.__exit__(None, None, None)
        assert redis_client.get(lock_key) is None
    finally:
        redis_client.delete(lock_key)
        redis_client.close()
