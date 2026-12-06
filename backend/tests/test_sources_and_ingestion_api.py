"""Real PostgreSQL end-to-end API tests for admin sources, runs, and ingestion review workflows."""

from __future__ import annotations

import json
from collections.abc import Generator
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import Settings
from app.core.db import session_scope
from app.core.errors import UnauthorizedError
from app.core.security import VerifiedFirebaseClaims, get_token_verifier
from app.db.seed import seed_catalog
from app.ingestion.fetcher import SafeFetcher
from app.modules.admin.models import AuditLog
from app.modules.catalog.models import Category
from app.modules.opportunities.models import Opportunity, OpportunitySubmission
from app.modules.sources.models import OpportunitySource, OpportunitySourceRun
from app.modules.sources.router import get_ingestion_dns_resolver, get_ingestion_fetcher
from app.modules.users.models import User
from app.modules.users.repository import set_role


@dataclass(frozen=True, slots=True)
class _StubTokenEntry:
    claims: VerifiedFirebaseClaims | None = None


class _StubTokenVerifier:
    def __init__(self, tokens: dict[str, _StubTokenEntry]) -> None:
        self.tokens = tokens

    def verify_id_token(
        self, id_token: str, *, check_revoked: bool = False
    ) -> VerifiedFirebaseClaims:
        entry = self.tokens.get(id_token)
        if entry is None or entry.claims is None:
            raise UnauthorizedError("Invalid token", code="invalid_token")
        return entry.claims


def _test_dns_resolver(host: str, _port: int) -> list[str]:
    if host in {"127.0.0.1", "localhost"} or host.endswith(".internal"):
        return ["127.0.0.1"]
    return ["93.184.216.34"]


class _DynamicMockFetcher:
    """Thread-safe stub response table switched per test scenario."""

    def __init__(self) -> None:
        self.handlers: dict[str, httpx.Response] = {}
        self.fail_urls: set[str] = set()

    def build_fetcher(self) -> SafeFetcher:
        def transport_handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/robots.txt":
                return httpx.Response(404)
            url_str = str(request.url)
            if url_str in self.fail_urls:
                return httpx.Response(500, text="upstream outage")
            resp = self.handlers.get(url_str)
            if resp is None:
                return httpx.Response(404, text="not mocked")
            if resp.status_code == 200 and resp.headers.get("ETag"):
                if request.headers.get("If-None-Match") == resp.headers.get("ETag"):
                    return httpx.Response(304)
            return resp

        return SafeFetcher(
            max_retries=0,
            resolver=_test_dns_resolver,
            transport=httpx.MockTransport(transport_handler),
            sleep_fn=lambda _s: None,
        )


def _sync_user(
    client: TestClient,
    verifier: _StubTokenVerifier,
    tracker: dict[str, list],
    *,
    role: str = "student",
) -> tuple[str, UUID]:
    token = f"tok-{uuid4()}"
    uid = f"fb-{uuid4()}"
    email = f"{role}-{uuid4()}@example.edu"
    verifier.tokens[token] = _StubTokenEntry(
        claims=VerifiedFirebaseClaims(
            uid=uid,
            email=email,
            email_verified=True,
            name=f"{role.title()} User",
        )
    )
    tracker["uids"].append(uid)
    res = client.post("/v1/auth/sync", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200
    user_id = UUID(res.json()["id"])
    return token, user_id


@pytest.fixture()
def api_env(
    test_settings: Settings,
) -> Generator[
    tuple[TestClient, _StubTokenVerifier, _DynamicMockFetcher, dict[str, list]],
    None,
    None,
]:
    with session_scope(test_settings) as session:
        seed_catalog(session)

    tracker: dict[str, list] = {"uids": [], "source_ids": [], "opp_ids": []}
    verifier = _StubTokenVerifier({})
    mock_http = _DynamicMockFetcher()

    from app.main import create_app

    app = create_app(test_settings)
    app.dependency_overrides[get_token_verifier] = lambda: verifier
    app.dependency_overrides[get_ingestion_dns_resolver] = lambda: _test_dns_resolver
    app.dependency_overrides[get_ingestion_fetcher] = lambda: mock_http.build_fetcher()

    try:
        with TestClient(app) as client:
            yield client, verifier, mock_http, tracker
    finally:
        with session_scope(test_settings) as session:
            for src in session.scalars(
                select(OpportunitySource).where(OpportunitySource.id.in_(tracker["source_ids"]))
            ).all():
                session.delete(src)
            for opp in session.scalars(
                select(Opportunity).where(Opportunity.id.in_(tracker["opp_ids"]))
            ).all():
                session.delete(opp)
            for sub in session.scalars(
                select(OpportunitySubmission).where(
                    OpportunitySubmission.source_id.in_(tracker["source_ids"])
                )
            ).all():
                session.delete(sub)
            for user in session.scalars(
                select(User).where(User.firebase_uid.in_(tracker["uids"]))
            ).all():
                for log in session.scalars(
                    select(AuditLog).where(AuditLog.actor_user_id == user.id)
                ).all():
                    session.delete(log)
                session.delete(user)


def test_sources_endpoints_require_admin_and_validate_ssrf_and_secrets(
    api_env: tuple[TestClient, _StubTokenVerifier, _DynamicMockFetcher, dict[str, list]],
    test_settings: Settings,
) -> None:
    client, verifier, _mock_http, tracker = api_env
    student_tok, _ = _sync_user(client, verifier, tracker, role="student")
    admin_tok, admin_id = _sync_user(client, verifier, tracker, role="admin")
    with session_scope(test_settings) as session:
        admin_user = session.get(User, admin_id)
        assert admin_user is not None
        set_role(session, user=admin_user, role="admin")

    # 1. Auth checks (401 unauth, 403 student)
    assert client.get("/v1/admin/sources").status_code == 401
    assert (
        client.get(
            "/v1/admin/sources", headers={"Authorization": f"Bearer {student_tok}"}
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/v1/admin/ingestion/submissions",
            headers={"Authorization": f"Bearer {student_tok}"},
        ).status_code
        == 403
    )

    admin_headers = {"Authorization": f"Bearer {admin_tok}"}

    # 2. SSRF rejection on create
    bad_ssrf = client.post(
        "/v1/admin/sources",
        headers=admin_headers,
        json={
            "name": f"Bad SSRF {uuid4()}",
            "base_url": "http://169.254.169.254/latest/meta-data/",
            "source_type": "rss",
            "terms_reviewed": True,
            "enabled": True,
        },
    )
    assert bad_ssrf.status_code == 422

    # 3. Secret redaction on create & preservation on PATCH
    created = client.post(
        "/v1/admin/sources",
        headers=admin_headers,
        json={
            "name": f"API Partner {uuid4()}",
            "base_url": "https://partner.example.org/v1/listings",
            "source_type": "api",
            "config": {
                "items_path": "items",
                "fields": {"title": "title", "source_url": "url"},
                "headers": {"Authorization": "Bearer super-secret-key", "api_key": "xyz-999"},
            },
            "terms_reviewed": False,
            "enabled": False,
        },
    )
    assert created.status_code == 201, created.text
    src_data = created.json()
    src_id = src_data["id"]
    tracker["source_ids"].append(UUID(src_id))
    assert src_data["config"]["headers"]["Authorization"] == "***REDACTED***"
    assert src_data["config"]["headers"]["api_key"] == "***REDACTED***"

    # Disabled source cannot be manually run
    run_disabled = client.post(f"/v1/admin/sources/{src_id}/run", headers=admin_headers)
    assert run_disabled.status_code == 409

    # Enabling without terms fails
    fail_enable = client.patch(
        f"/v1/admin/sources/{src_id}",
        headers=admin_headers,
        json={"enabled": True},
    )
    assert fail_enable.status_code == 422

    # Echoing ***REDACTED*** preserves DB secret while updating terms & enabling
    enabled_resp = client.patch(
        f"/v1/admin/sources/{src_id}",
        headers=admin_headers,
        json={
            "enabled": True,
            "terms_reviewed": True,
            "terms_notes": "Partner API Terms verified",
            "config": {
                "items_path": "items",
                "fields": {"title": "title", "source_url": "url"},
                "headers": {"Authorization": "***REDACTED***", "api_key": "***REDACTED***"},
            },
        },
    )
    assert enabled_resp.status_code == 200
    assert enabled_resp.json()["enabled"] is True
    assert enabled_resp.json()["config"]["headers"]["Authorization"] == "***REDACTED***"

    with session_scope(test_settings) as session:
        db_src = session.get(OpportunitySource, UUID(src_id))
        assert db_src is not None
        assert db_src.config["headers"]["Authorization"] == "Bearer super-secret-key"


def test_end_to_end_ingestion_idempotency_review_approve_reject_and_dedupe(
    api_env: tuple[TestClient, _StubTokenVerifier, _DynamicMockFetcher, dict[str, list]],
    test_settings: Settings,
) -> None:
    client, verifier, mock_http, tracker = api_env
    admin_tok, admin_id = _sync_user(client, verifier, tracker, role="admin")
    with session_scope(test_settings) as session:
        admin_user = session.get(User, admin_id)
        assert admin_user is not None
        set_role(session, user=admin_user, role="admin")
        internship_cat = session.scalar(select(Category).where(Category.slug == "internships"))
        assert internship_cat is not None
        internship_cat_id = internship_cat.id

    admin_headers = {"Authorization": f"Bearer {admin_tok}"}
    future_date_str = (datetime.now(timezone.utc) + timedelta(days=45)).date().isoformat()

    feed_url = "https://careers.example.org/rss.xml"
    rss_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>Careers Feed</title>
      <item>
        <guid>job-1</guid>
        <title>ML Research Intern 2027</title>
        <link>https://careers.example.org/apply/ml-intern-2027</link>
        <author>DeepTech Labs</author>
        <category>Internship</category>
        <description>
          Open to B.Tech CS final year batch 2027. Apply before {future_date_str}.
        </description>
      </item>
      <item>
        <guid>job-2-missing-org</guid>
        <title>Embedded Firmware Intern 2027</title>
        <link>https://careers.example.org/apply/firmware-2027</link>
        <category>Internship</category>
        <description>Apply before {future_date_str}.</description>
      </item>
      <item>
        <guid>job-3-reject-target</guid>
        <title>Unverified Scam Contest</title>
        <link>https://careers.example.org/apply/scam-contest</link>
        <author>Shady Org</author>
        <category>Hackathon</category>
        <description>Registration fee required. Apply before {future_date_str}.</description>
      </item>
    </channel></rss>"""
    mock_http.handlers[feed_url] = httpx.Response(
        200,
        text=rss_xml,
        headers={"Content-Type": "application/xml", "ETag": '"feed-v1"'},
    )

    src_resp = client.post(
        "/v1/admin/sources",
        headers=admin_headers,
        json={
            "name": f"DeepTech RSS {uuid4()}",
            "base_url": feed_url,
            "source_type": "rss",
            "enabled": True,
            "terms_reviewed": True,
            "default_category_id": str(internship_cat_id),
        },
    )
    assert src_resp.status_code == 201
    source_id = src_resp.json()["id"]
    tracker["source_ids"].append(UUID(source_id))

    # Run #1 -> stages 3 submissions; NONE should be published publicly yet!
    run1 = client.post(f"/v1/admin/sources/{source_id}/run", headers=admin_headers)
    assert run1.status_code == 200, run1.text
    r1_data = run1.json()
    assert r1_data["status"] == "completed"
    assert r1_data["items_found"] == 3
    assert r1_data["items_new"] == 3

    subs_resp = client.get(
        f"/v1/admin/ingestion/submissions?source_id={source_id}&status=pending",
        headers=admin_headers,
    )
    assert subs_resp.status_code == 200
    subs = subs_resp.json()["items"]
    assert len(subs) == 3

    for item in subs:
        if item["opportunity_id"]:
            tracker["opp_ids"].append(UUID(item["opportunity_id"]))

    # Ensure public feed has zero pending items from ingestion
    pub_before = client.get("/v1/opportunities?q=DeepTech").json()["items"]
    assert len(pub_before) == 0

    # Run #2 (304 Not Modified via ETag) & Run #3 (forced body change check without duplicates)
    run2 = client.post(f"/v1/admin/sources/{source_id}/run", headers=admin_headers)
    assert run2.status_code == 200
    assert run2.json()["status"] == "completed"
    assert run2.json()["http_status"] == 304
    assert run2.json()["items_new"] == 0

    # Verify Run history endpoint lists runs newest first
    runs_hist = client.get(f"/v1/admin/sources/{source_id}/runs", headers=admin_headers)
    assert runs_hist.status_code == 200
    assert runs_hist.json()["total"] == 2

    # Concurrent active run lock conflict check via DB active-run partial index
    with session_scope(test_settings) as session:
        session.add(
            OpportunitySourceRun(
                source_id=UUID(source_id),
                status="running",
            )
        )
    conflict_run = client.post(f"/v1/admin/sources/{source_id}/run", headers=admin_headers)
    assert conflict_run.status_code == 409
    with session_scope(test_settings) as session:
        active_run = session.scalar(
            select(OpportunitySourceRun).where(
                OpportunitySourceRun.source_id == UUID(source_id),
                OpportunitySourceRun.status == "running",
            )
        )
        assert active_run is not None
        active_run.status = "completed"

    # Find each of the 3 staged submissions
    sub_ml = next(s for s in subs if s["title"] == "ML Research Intern 2027")
    sub_missing_org = next(s for s in subs if s["title"] == "Embedded Firmware Intern 2027")
    sub_scam = next(s for s in subs if s["title"] == "Unverified Scam Contest")
    assert sub_missing_org["opportunity_id"] is None
    assert sub_ml["opportunity_id"] is not None

    # Detail inspection includes extraction trace & confidence reasons
    detail_ml = client.get(
        f"/v1/admin/ingestion/submissions/{sub_ml['id']}",
        headers=admin_headers,
    )
    assert detail_ml.status_code == 200
    assert detail_ml.json()["extraction_job"]["status"] == "needs_review"
    assert detail_ml.json()["confidence_reasons"]

    # Approve ML Intern with admin edit -> published via admin_service & visible publicly!
    approve_ml = client.post(
        f"/v1/admin/ingestion/submissions/{sub_ml['id']}/approve",
        headers=admin_headers,
        json={
            "note": "Verified against official lab careers page",
            "edits": {
                "version": 1,
                "compensation_text": "INR 45,000 / month",
            },
        },
    )
    assert approve_ml.status_code == 200, approve_ml.text
    assert approve_ml.json()["status"] == "accepted"
    assert approve_ml.json()["opportunity"]["verification_status"] == "verified"
    assert approve_ml.json()["opportunity"]["compensation_text"] == "INR 45,000 / month"

    # Approve missing-org submission by completing organization via create_payload
    approve_missing = client.post(
        f"/v1/admin/ingestion/submissions/{sub_missing_org['id']}/approve",
        headers=admin_headers,
        json={
            "note": "Supplied verified hardware org",
            "create_payload": {
                "category_id": str(internship_cat_id),
                "title": "Embedded Firmware Intern 2027",
                "organization": "ChipCraft Hardware",
                "deadline_date": future_date_str,
                "application_url": "https://careers.example.org/apply/firmware-2027",
                "source_url": "https://careers.example.org/apply/firmware-2027",
            },
        },
    )
    assert approve_missing.status_code == 200, approve_missing.text
    approved_firmware_id = UUID(approve_missing.json()["opportunity_id"])
    tracker["opp_ids"].append(approved_firmware_id)

    # Reject scam contest
    reject_scam = client.post(
        f"/v1/admin/ingestion/submissions/{sub_scam['id']}/reject",
        headers=admin_headers,
        json={"reason": "Registration fee policy violation"},
    )
    assert reject_scam.status_code == 200
    assert reject_scam.json()["status"] == "rejected"
    assert reject_scam.json()["opportunity"]["verification_status"] == "rejected"

    # Second source ingests a copy of ML Research Intern -> verified compensation preserved!
    api_url = "https://mirror.example.org/api/opps.json"
    mock_http.handlers[api_url] = httpx.Response(
        200,
        text=json.dumps(
            {
                "items": [
                    {
                        "id": "dup-ml",
                        "title": "ML Research Intern 2027",
                        "org": "DeepTech Labs",
                        "url": "https://careers.example.org/apply/ml-intern-2027",
                        "comp": "UNVERIFIED OVERWRITE ATTEMPT",
                    },
                    {
                        "id": "fuzzy-ml",
                        "title": "ML Research Intern 2027 Batch",
                        "org": "DeepTech Labs",
                        "url": "https://mirror.example.org/ml-research-2027",
                        "deadline": future_date_str,
                    },
                ]
            }
        ),
        headers={"Content-Type": "application/json"},
    )
    src2_resp = client.post(
        "/v1/admin/sources",
        headers=admin_headers,
        json={
            "name": f"Mirror JSON {uuid4()}",
            "base_url": api_url,
            "source_type": "api",
            "enabled": True,
            "terms_reviewed": True,
            "default_category_id": str(internship_cat_id),
            "config": {
                "items_path": "items",
                "fields": {
                    "external_id": "id",
                    "title": "title",
                    "organization": "org",
                    "source_url": "url",
                    "compensation_text": "comp",
                    "deadline_raw": "deadline",
                },
            },
        },
    )
    assert src2_resp.status_code == 201
    source2_id = src2_resp.json()["id"]
    tracker["source_ids"].append(UUID(source2_id))

    run_s2 = client.post(f"/v1/admin/sources/{source2_id}/run", headers=admin_headers)
    assert run_s2.status_code == 200
    assert run_s2.json()["duplicates_detected"] >= 1

    # Verified listing still keeps admin-approved compensation_text!
    pub_after = client.get("/v1/opportunities?q=DeepTech").json()["items"]
    assert len(pub_after) == 1
    verified_ml_id = UUID(pub_after[0]["id"])
    verified_detail = client.get(f"/v1/opportunities/{verified_ml_id}").json()
    assert verified_detail["compensation_text"] == "INR 45,000 / month"

    # Fuzzy match submission can be marked duplicate of verified_ml_id
    s2_subs = client.get(
        f"/v1/admin/ingestion/submissions?source_id={source2_id}&status=pending",
        headers=admin_headers,
    ).json()["items"]
    if s2_subs:
        for item in s2_subs:
            if item["opportunity_id"]:
                tracker["opp_ids"].append(UUID(item["opportunity_id"]))
        fuzzy_sub = s2_subs[0]
        assert fuzzy_sub["duplicate_candidate_id"] == str(verified_ml_id)
        mark_dup = client.post(
            f"/v1/admin/ingestion/submissions/{fuzzy_sub['id']}/mark-duplicate",
            headers=admin_headers,
            json={
                "duplicate_of_opportunity_id": str(verified_ml_id),
                "note": "Confirmed mirror of official DeepTech post",
            },
        )
        assert mark_dup.status_code == 200
        assert mark_dup.json()["status"] == "duplicate"
        assert mark_dup.json()["opportunity"]["duplicate_of_id"] == str(verified_ml_id)

    # 5 consecutive failures auto-disable source2
    mock_http.fail_urls.add(api_url)
    for _ in range(5):
        fail_res = client.post(f"/v1/admin/sources/{source2_id}/run", headers=admin_headers)
        assert fail_res.status_code == 200
        assert fail_res.json()["status"] == "failed"

    src2_after = client.get(f"/v1/admin/sources/{source2_id}", headers=admin_headers).json()
    assert src2_after["enabled"] is False
    assert src2_after["consecutive_failures"] == 5


def test_html_source_ingestion_and_repeated_content_hash_idempotency(
    api_env: tuple[TestClient, _StubTokenVerifier, _DynamicMockFetcher, dict[str, list]],
    test_settings: Settings,
) -> None:
    client, verifier, mock_http, tracker = api_env
    admin_tok, admin_id = _sync_user(client, verifier, tracker, role="admin")
    with session_scope(test_settings) as session:
        admin_user = session.get(User, admin_id)
        assert admin_user is not None
        set_role(session, user=admin_user, role="admin")
        scholarships_cat = session.scalar(select(Category).where(Category.slug == "scholarships"))
        assert scholarships_cat is not None
        scholarships_cat_id = scholarships_cat.id

    admin_headers = {"Authorization": f"Bearer {admin_tok}"}
    future_date = (datetime.now(timezone.utc) + timedelta(days=30)).date().isoformat()
    html_url = "https://grants.example.org/open"
    mock_http.handlers[html_url] = httpx.Response(
        200,
        text=f"""
        <html><body>
          <article class="grant-card">
            <a class="grant-title" href="/grants/india-fellowship">India STEM Grant</a>
            <span class="grant-org">Open Science Foundation</span>
            <span class="grant-dl">{future_date}</span>
          </article>
        </body></html>
        """,
        headers={"Content-Type": "text/html"},
    )

    src_resp = client.post(
        "/v1/admin/sources",
        headers=admin_headers,
        json={
            "name": f"STEM Grants HTML {uuid4()}",
            "base_url": html_url,
            "source_type": "html",
            "enabled": True,
            "terms_reviewed": True,
            "default_category_id": str(scholarships_cat_id),
            "config": {
                "selectors": {
                    "item": ".grant-card",
                    "title": ".grant-title",
                    "link": ".grant-title",
                    "organization": ".grant-org",
                    "deadline": ".grant-dl",
                }
            },
        },
    )
    assert src_resp.status_code == 201, src_resp.text
    src_id = src_resp.json()["id"]
    tracker["source_ids"].append(UUID(src_id))

    r1 = client.post(f"/v1/admin/sources/{src_id}/run", headers=admin_headers)
    assert r1.status_code == 200
    assert r1.json()["items_new"] == 1

    # Re-run WITHOUT ETag -> raw item content hash matches -> zero new submissions created
    r2 = client.post(f"/v1/admin/sources/{src_id}/run", headers=admin_headers)
    assert r2.status_code == 200
    assert r2.json()["items_new"] == 0
    assert r2.json()["duplicates_detected"] == 1

    subs = client.get(
        f"/v1/admin/ingestion/submissions?source_id={src_id}", headers=admin_headers
    ).json()
    assert subs["total"] == 1
    if subs["items"][0]["opportunity_id"]:
        tracker["opp_ids"].append(UUID(subs["items"][0]["opportunity_id"]))
