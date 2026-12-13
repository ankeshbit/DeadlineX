"""Phase 3 end-to-end backend tests for the real-internship ingestion-to-student workflow."""

from __future__ import annotations

import json
from collections.abc import Generator
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.core.config import Settings
from app.core.db import session_scope
from app.core.errors import UnauthorizedError
from app.core.security import VerifiedFirebaseClaims, get_token_verifier
from app.db.real_sources import CURATED_REAL_SOURCES
from app.db.seed import seed_catalog
from app.ingestion.fetcher import SafeFetcher
from app.modules.admin.models import AuditLog
from app.modules.catalog.models import Category
from app.modules.opportunities.models import Opportunity, OpportunitySubmission
from app.modules.reminders.models import Reminder
from app.modules.sources.models import OpportunitySource
from app.modules.sources.router import get_ingestion_dns_resolver, get_ingestion_fetcher
from app.modules.users.models import User
from app.modules.users.repository import set_role


@dataclass(frozen=True, slots=True)
class _TokenEntry:
    claims: VerifiedFirebaseClaims | None = None


class _StubVerifier:
    def __init__(self, tokens: dict[str, _TokenEntry]) -> None:
        self.tokens = tokens

    def verify_id_token(
        self, id_token: str, *, check_revoked: bool = False
    ) -> VerifiedFirebaseClaims:
        entry = self.tokens.get(id_token)
        if entry is None or entry.claims is None:
            raise UnauthorizedError("Invalid token", code="invalid_token")
        return entry.claims


def _public_dns(_host: str, _port: int) -> list[str]:
    return ["93.184.216.34"]


class _MockBoardTransport:
    def __init__(self) -> None:
        self.payloads: dict[str, str] = {}

    def build_fetcher(self) -> SafeFetcher:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nDisallow: /embed/\n")
            raw = self.payloads.get(str(request.url))
            if raw is None:
                return httpx.Response(404, text="not mocked")
            return httpx.Response(200, text=raw, headers={"Content-Type": "application/json"})

        return SafeFetcher(
            max_retries=0,
            resolver=_public_dns,
            transport=httpx.MockTransport(handler),
            sleep_fn=lambda _s: None,
        )


def _sync_user(
    client: TestClient,
    verifier: _StubVerifier,
    tracker: dict[str, list],
    *,
    role: str = "student",
) -> tuple[str, UUID]:
    tok = f"p3-tok-{uuid4()}"
    uid = f"p3-uid-{uuid4()}"
    verifier.tokens[tok] = _TokenEntry(
        claims=VerifiedFirebaseClaims(
            uid=uid,
            email=f"{role}-{uuid4().hex[:8]}@example.edu",
            email_verified=True,
            name=f"P3 {role.title()}",
        )
    )
    tracker["uids"].append(uid)
    res = client.post("/v1/auth/sync", headers={"Authorization": f"Bearer {tok}"})
    assert res.status_code == 200
    return tok, UUID(res.json()["id"])


@pytest.fixture()
def lifecycle_env(
    test_settings: Settings,
) -> Generator[
    tuple[TestClient, _StubVerifier, _MockBoardTransport, dict[str, list]],
    None,
    None,
]:
    with session_scope(test_settings) as db:
        seed_catalog(db)

    tracker: dict[str, list] = {"uids": [], "source_ids": [], "opp_ids": []}
    verifier = _StubVerifier({})
    mock_board = _MockBoardTransport()

    from app.main import create_app

    app = create_app(test_settings)
    app.dependency_overrides[get_token_verifier] = lambda: verifier
    app.dependency_overrides[get_ingestion_dns_resolver] = lambda: _public_dns
    app.dependency_overrides[get_ingestion_fetcher] = lambda: mock_board.build_fetcher()

    try:
        with TestClient(app) as client:
            yield client, verifier, mock_board, tracker
    finally:
        with session_scope(test_settings) as db:
            for src_id in tracker["source_ids"]:
                db.execute(
                    delete(OpportunitySubmission).where(OpportunitySubmission.source_id == src_id)
                )
                db.execute(delete(OpportunitySource).where(OpportunitySource.id == src_id))
            for opp_id in tracker["opp_ids"]:
                db.execute(delete(Reminder).where(Reminder.opportunity_id == opp_id))
                db.execute(delete(Opportunity).where(Opportunity.id == opp_id))
            for uid in tracker["uids"]:
                user = db.scalar(select(User).where(User.firebase_uid == uid))
                if user is not None:
                    db.execute(delete(AuditLog).where(AuditLog.actor_user_id == user.id))
                    db.delete(user)


def test_complete_real_internship_lifecycle_http_end_to_end(
    lifecycle_env: tuple[TestClient, _StubVerifier, _MockBoardTransport, dict[str, list]],
    test_settings: Settings,
) -> None:
    client, verifier, mock_board, tracker = lifecycle_env
    student_tok, _student_id = _sync_user(client, verifier, tracker, role="student")
    admin_tok, admin_id = _sync_user(client, verifier, tracker, role="admin")
    with session_scope(test_settings) as db:
        admin_user = db.get(User, admin_id)
        assert admin_user is not None
        set_role(db, user=admin_user, role="admin")
        cat = db.scalar(select(Category).where(Category.slug == "internships"))
        assert cat is not None
        internship_cat_id = cat.id

    student_headers = {"Authorization": f"Bearer {student_tok}"}
    admin_headers = {"Authorization": f"Bearer {admin_tok}"}

    # 1. Onboard student with B.Tech CSE and React/TypeScript skills
    onboard_res = client.patch(
        "/v1/me/profile",
        headers=student_headers,
        json={
            "full_name": "Aarav Verma",
            "college": "IIT Kanpur",
            "degree": "btech",
            "branch": "cse",
            "current_year": 3,
            "graduation_year": 2027,
            "preferred_locations": ["Bengaluru"],
            "work_mode_pref": "any",
        },
    )
    assert onboard_res.status_code == 200, onboard_res.text
    assert client.get("/v1/me/onboarding", headers=student_headers).json()["is_complete"] is True
    skills_res = client.get("/v1/skills?q=react", headers=student_headers)
    react_id = next(s["id"] for s in skills_res.json()["items"] if s["slug"] == "react")
    assert (
        client.put(
            "/v1/me/skills",
            headers=student_headers,
            json={"skill_ids": [react_id]},
        ).status_code
        == 200
    )

    # 2. Mock realistic Greenhouse feed (1 missing deadline, 1 future deadline, 1 reject)
    suffix = uuid4().hex[:8]
    future_date = (datetime.now(timezone.utc) + timedelta(days=12)).date().isoformat()
    board_url = f"https://boards-api.greenhouse.io/v1/boards/mockreal-{suffix}/jobs?content=true"
    gh_cfg = next(s.config for s in CURATED_REAL_SOURCES if "Rubrik" in s.name)
    mock_board.payloads[board_url] = json.dumps(
        {
            "jobs": [
                {
                    "id": 9001,
                    "title": f"Frontend Winter Intern {suffix}",
                    "company_name": "Rubrik",
                    "location": {"name": "Bengaluru, India"},
                    "absolute_url": f"https://www.rubrik.com/careers/job.{suffix}1",
                    "updated_at": "2026-12-08T10:00:00Z",
                    "application_deadline": None,
                    "content": (
                        "&lt;p&gt;Build React and TypeScript interfaces. B.Tech CSE 2027.&lt;/p&gt;"
                    ),
                },
                {
                    "id": 9002,
                    "title": f"Cloud Systems Intern {suffix}",
                    "company_name": "Rubrik",
                    "location": {"name": "Hyderabad, India"},
                    "absolute_url": f"https://www.rubrik.com/careers/job.{suffix}2",
                    "updated_at": "2026-12-09T10:00:00Z",
                    "application_deadline": future_date,
                    "content": "&lt;p&gt;Python and Docker microservices.&lt;/p&gt;",
                },
                {
                    "id": 9003,
                    "title": f"Duplicate Noise Intern {suffix}",
                    "company_name": "Rubrik",
                    "location": {"name": "Pune"},
                    "absolute_url": f"https://www.rubrik.com/careers/job.{suffix}3",
                    "updated_at": "2026-12-07T10:00:00Z",
                    "application_deadline": None,
                    "content": "&lt;p&gt;Role scheduled for rejection.&lt;/p&gt;",
                },
            ]
        }
    )

    # Students cannot create or trigger sources (403)
    assert client.post("/v1/admin/sources", headers=student_headers, json={}).status_code in {
        403,
        422,
    }

    src_resp = client.post(
        "/v1/admin/sources",
        headers=admin_headers,
        json={
            "name": f"Mocked Rubrik Greenhouse {suffix}",
            "base_url": board_url,
            "source_type": "api",
            "config": gh_cfg,
            "enabled": True,
            "terms_reviewed": True,
            "default_category_id": str(internship_cat_id),
        },
    )
    assert src_resp.status_code == 201, src_resp.text
    source_id = src_resp.json()["id"]
    tracker["source_ids"].append(UUID(source_id))

    # 3. Run ingestion -> stages 3 pending submissions; ZERO exposed to students!
    run1 = client.post(f"/v1/admin/sources/{source_id}/run", headers=admin_headers)
    assert run1.status_code == 200
    assert run1.json()["items_found"] == 3
    assert run1.json()["items_new"] == 3

    # Unauthorized submission endpoints blocked for student
    assert client.get("/v1/admin/ingestion/submissions", headers=student_headers).status_code == 403

    subs_resp = client.get(
        f"/v1/admin/ingestion/submissions?source_id={source_id}&status=pending",
        headers=admin_headers,
    )
    assert subs_resp.status_code == 200
    subs = subs_resp.json()["items"]
    assert len(subs) == 3
    for s in subs:
        if s["opportunity_id"]:
            tracker["opp_ids"].append(UUID(s["opportunity_id"]))

    sub_no_dl = next(s for s in subs if f"Frontend Winter Intern {suffix}" in (s["title"] or ""))
    sub_with_dl = next(s for s in subs if f"Cloud Systems Intern {suffix}" in (s["title"] or ""))
    sub_reject = next(s for s in subs if f"Duplicate Noise Intern {suffix}" in (s["title"] or ""))

    opp_no_dl_id = sub_no_dl["opportunity_id"]
    opp_with_dl_id = sub_with_dl["opportunity_id"]
    opp_reject_id = sub_reject["opportunity_id"]

    # Pending opportunities must NOT be accessible via public endpoints or reminders
    assert client.get(f"/v1/opportunities?q={suffix}").json()["items"] == []
    assert (
        client.get(f"/v1/opportunities/{opp_no_dl_id}", headers=student_headers).status_code == 404
    )
    assert (
        client.get(f"/v1/opportunities/{opp_no_dl_id}/match", headers=student_headers).status_code
        == 404
    )
    assert (
        client.post(
            f"/v1/me/saved-opportunities/{opp_no_dl_id}", headers=student_headers
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/v1/me/reminders",
            headers=student_headers,
            json={"opportunity_id": opp_no_dl_id, "offset_minutes": 1440},
        ).status_code
        == 404
    )

    # 4. Reject third submission with validation + confirm permanently hidden
    assert (
        client.post(
            f"/v1/admin/ingestion/submissions/{sub_reject['id']}/reject",
            headers=admin_headers,
            json={"reason": "no"},
        ).status_code
        == 422
    )
    rej_res = client.post(
        f"/v1/admin/ingestion/submissions/{sub_reject['id']}/reject",
        headers=admin_headers,
        json={"reason": "Superseded or redundant listing"},
    )
    assert rej_res.status_code == 200
    assert rej_res.json()["status"] == "rejected"
    assert (
        client.get(f"/v1/opportunities/{opp_reject_id}", headers=student_headers).status_code == 404
    )

    # 5. Approve submission #1 (missing deadline stays NULL) and submission #2 (explicit deadline)
    assert (
        client.post(
            f"/v1/admin/ingestion/submissions/{sub_no_dl['id']}/approve",
            headers=admin_headers,
            json={"note": "Verified official listing"},
        ).status_code
        == 200
    )
    # Double approval must return 409 Conflict cleanly
    assert (
        client.post(
            f"/v1/admin/ingestion/submissions/{sub_no_dl['id']}/approve",
            headers=admin_headers,
            json={},
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/v1/admin/ingestion/submissions/{sub_with_dl['id']}/approve",
            headers=admin_headers,
            json={"note": "Verified official cloud intern"},
        ).status_code
        == 200
    )

    # 6. Student discovery, search, skill filter, location filter, sort, detail & attribution
    feed_all = client.get(f"/v1/opportunities?q={suffix}&sort=deadline", headers=student_headers)
    assert feed_all.status_code == 200
    items = feed_all.json()["items"]
    assert len(items) == 2
    # Deadline sort places dated opportunity first ahead of NULL deadline
    assert items[0]["id"] == opp_with_dl_id
    assert items[1]["id"] == opp_no_dl_id
    assert items[1]["match"] is not None
    assert items[1]["match"]["score"] > 0

    by_location = client.get(
        f"/v1/opportunities?q={suffix}&location=Bengaluru", headers=student_headers
    ).json()["items"]
    assert [it["id"] for it in by_location] == [opp_no_dl_id]

    by_skill = client.get(
        f"/v1/opportunities?q={suffix}&skill=python", headers=student_headers
    ).json()["items"]
    assert [it["id"] for it in by_skill] == [opp_with_dl_id]

    detail = client.get(f"/v1/opportunities/{opp_no_dl_id}", headers=student_headers).json()
    assert detail["application_url"] == f"https://www.rubrik.com/careers/job.{suffix}1"
    assert detail["source_name"] == f"Mocked Rubrik Greenhouse {suffix}"
    assert detail["deadline_at"] is None

    # 7. Missing deadline NEVER creates reminders; saving dated opportunity DOES schedule reminders
    assert (
        client.post(
            f"/v1/me/saved-opportunities/{opp_no_dl_id}", headers=student_headers
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/v1/me/reminders",
            headers=student_headers,
            json={"opportunity_id": opp_no_dl_id, "offset_minutes": 1440},
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/v1/me/saved-opportunities/{opp_with_dl_id}", headers=student_headers
        ).status_code
        == 200
    )
    rems = client.get("/v1/me/reminders", headers=student_headers).json()["items"]
    assert all(r["opportunity_id"] != opp_no_dl_id for r in rems)
    assert any(r["opportunity_id"] == opp_with_dl_id for r in rems)

    # Admin updates deadline on first opportunity -> reconciles reminders immediately
    extended_date = (datetime.now(timezone.utc) + timedelta(days=14)).date().isoformat()
    detail_v = client.get(f"/v1/admin/opportunities/{opp_no_dl_id}", headers=admin_headers).json()[
        "version"
    ]
    upd_res = client.patch(
        f"/v1/admin/opportunities/{opp_no_dl_id}",
        headers=admin_headers,
        json={"version": detail_v, "deadline_date": extended_date},
    )
    assert upd_res.status_code == 200
    rems_after = client.get("/v1/me/reminders", headers=student_headers).json()["items"]
    assert any(
        r["opportunity_id"] == opp_no_dl_id and r["status"] == "scheduled" for r in rems_after
    )

    # 8. Re-running same ingestion source creates 0 duplicate submissions
    run2 = client.post(f"/v1/admin/sources/{source_id}/run", headers=admin_headers)
    assert run2.status_code == 200
    assert run2.json()["items_new"] == 0
    assert run2.json()["duplicates_detected"] == 3
