"""Integration tests for opportunities lifecycle, admin publishing, search, filters, and cursors."""

from __future__ import annotations

import threading
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import Settings
from app.core.db import get_session_factory, session_scope
from app.core.errors import ConflictError, UnauthorizedError
from app.core.security import VerifiedFirebaseClaims, get_token_verifier
from app.db.seed import seed_catalog
from app.main import create_app
from app.modules.admin import service as admin_service
from app.modules.admin.models import AuditLog
from app.modules.admin.repository import create_audit_log
from app.modules.catalog.models import Category, Skill
from app.modules.opportunities import service as opp_service
from app.modules.opportunities.models import (
    Opportunity,
    OpportunityReport,
    OpportunityVerification,
)
from app.modules.opportunities.schemas import (
    OpportunityApproveIn,
    OpportunityCreateIn,
    OpportunityRejectIn,
    OpportunityUpdateIn,
)
from app.modules.users.models import User
from app.modules.users.repository import set_role


@dataclass(frozen=True, slots=True)
class StubTokenEntry:
    claims: VerifiedFirebaseClaims | None = None
    revoked: bool = False


class StubTokenVerifier:
    def __init__(self, tokens: dict[str, StubTokenEntry]) -> None:
        self.tokens = tokens
        self.check_revoked_calls: list[bool] = []

    def verify_id_token(
        self, id_token: str, *, check_revoked: bool = False
    ) -> VerifiedFirebaseClaims:
        self.check_revoked_calls.append(check_revoked)
        entry = self.tokens.get(id_token)
        if entry is None:
            raise UnauthorizedError("Invalid authentication token", code="invalid_token")
        if check_revoked and entry.revoked:
            raise UnauthorizedError("Invalid authentication token", code="invalid_token")
        assert entry.claims is not None
        return entry.claims


def _cleanup(settings: Settings, *, uids: list[str], opp_ids: list[UUID]) -> None:
    with session_scope(settings) as session:
        if opp_ids:
            for opp in session.scalars(
                select(Opportunity).where(Opportunity.id.in_(opp_ids))
            ).all():
                session.delete(opp)
        if uids:
            for user in session.scalars(select(User).where(User.firebase_uid.in_(uids))).all():
                for log in session.scalars(
                    select(AuditLog).where(AuditLog.actor_user_id == user.id)
                ).all():
                    session.delete(log)
                session.delete(user)


@pytest.fixture()
def env(
    test_settings: Settings,
) -> Generator[tuple[TestClient, StubTokenVerifier, dict[str, list]], None, None]:
    with session_scope(test_settings) as session:
        seed_catalog(session)

    tracker: dict[str, list] = {"uids": [], "opp_ids": []}
    verifier = StubTokenVerifier({})
    app = create_app(test_settings)
    app.dependency_overrides[get_token_verifier] = lambda: verifier

    try:
        with TestClient(app) as client:
            yield client, verifier, tracker
    finally:
        _cleanup(test_settings, uids=tracker["uids"], opp_ids=tracker["opp_ids"])


def _sync_user(
    client: TestClient,
    verifier: StubTokenVerifier,
    tracker: dict[str, list],
    settings: Settings,
    *,
    token: str,
    admin: bool = False,
) -> dict:
    tag = uuid4().hex[:10]
    uid = f"p106-uid-{tag}"
    tracker["uids"].append(uid)
    verifier.tokens[token] = StubTokenEntry(
        claims=VerifiedFirebaseClaims(
            uid=uid,
            email=f"user-{tag}@example.edu.in",
            email_verified=True,
            name="Admin User" if admin else "Student User",
        )
    )
    resp = client.post("/v1/auth/sync", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    data = resp.json()
    if admin:
        with session_scope(settings) as session:
            user = session.scalar(select(User).where(User.id == UUID(data["id"])))
            assert user is not None
            set_role(session, user=user, role="admin")
    return data


def _catalog_refs(settings: Settings) -> tuple[dict[str, UUID], dict[str, UUID]]:
    with session_scope(settings) as session:
        cats = {c.slug: c.id for c in session.scalars(select(Category)).all()}
        skills = {s.slug: s.id for s in session.scalars(select(Skill)).all()}
    return cats, skills


def test_admin_create_edit_approve_reject_and_concurrency(
    env: tuple[TestClient, StubTokenVerifier, dict[str, list]],
    test_settings: Settings,
) -> None:
    client, verifier, tracker = env
    admin = _sync_user(client, verifier, tracker, test_settings, token="tok-admin", admin=True)
    _sync_user(client, verifier, tracker, test_settings, token="tok-student", admin=False)
    admin_headers = {"Authorization": "Bearer tok-admin"}
    student_headers = {"Authorization": "Bearer tok-student"}
    cats, skills = _catalog_refs(test_settings)

    future_date = (datetime.now(timezone.utc) + timedelta(days=15)).date().isoformat()
    unique_tag = uuid4().hex[:8]

    # Admin creates item in pending_verification; hidden from public feed & detail.
    create_resp = client.post(
        "/v1/admin/opportunities",
        headers=admin_headers,
        json={
            "category_id": str(cats["internships"]),
            "title": f"Distributed Systems Intern {unique_tag}",
            "organization": "Acme Cloud Labs!",
            "summary": "Build high-throughput services in Python.",
            "description": "Work on distributed indexing pipelines using FastAPI and PostgreSQL.",
            "eligibility_text": "Open to 3rd year CSE/IT students",
            "deadline_date": future_date,
            "location": "Bengaluru",
            "work_mode": "hybrid",
            "application_url": f"https://example.org/jobs/{unique_tag}?utm_source=test",
            "skills": [{"skill_id": str(skills["python"]), "is_required": True}],
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    opp_id = created["id"]
    tracker["opp_ids"].append(UUID(opp_id))
    assert created["verification_status"] == "pending_verification"
    assert created["version"] == 1
    assert created["deadline_has_time"] is False
    assert created["deadline_at"] is not None
    assert created["canonical_url"] == f"https://example.org/jobs/{unique_tag}"
    assert created["source_url"] == f"https://example.org/jobs/{unique_tag}?utm_source=test"

    # Must NOT appear in public feed or detail before approval.
    assert client.get(f"/v1/opportunities/{opp_id}").status_code == 404
    feed_before = client.get("/v1/opportunities", params={"q": unique_tag}).json()
    assert feed_before["items"] == []

    # Admin edits with version=1 -> version becomes 2.
    edit_resp = client.patch(
        f"/v1/admin/opportunities/{opp_id}",
        headers=admin_headers,
        json={
            "version": 1,
            "work_mode": "remote",
            "skills": [
                {"skill_id": str(skills["python"]), "is_required": True},
                {"skill_id": str(skills["postgresql"]), "is_required": False},
            ],
        },
    )
    assert edit_resp.status_code == 200
    edited = edit_resp.json()
    assert edited["version"] == 2
    assert edited["work_mode"] == "remote"
    assert len(edited["skills"]) == 2

    # Stale version edit -> 409 version_conflict with current_version=2.
    stale_edit = client.patch(
        f"/v1/admin/opportunities/{opp_id}",
        headers=admin_headers,
        json={"version": 1, "title": "Stale Overwrite"},
    )
    assert stale_edit.status_code == 409
    assert stale_edit.json()["error"]["code"] == "version_conflict"
    assert stale_edit.json()["error"]["details"]["current_version"] == 2

    # Approve with stale version -> 409 version_conflict; version=2 -> verified.
    stale_approve = client.post(
        f"/v1/admin/opportunities/{opp_id}/approve",
        headers=admin_headers,
        json={"version": 1},
    )
    assert stale_approve.status_code == 409

    approve_resp = client.post(
        f"/v1/admin/opportunities/{opp_id}/approve",
        headers=admin_headers,
        json={"version": 2, "note": "Verified on company careers portal"},
    )
    assert approve_resp.status_code == 200
    approved = approve_resp.json()
    assert approved["verification_status"] == "verified"
    assert approved["published_at"] is not None
    assert approved["version"] == 3

    # Approving an already-verified item is an invalid transition -> 409.
    reapprove = client.post(
        f"/v1/admin/opportunities/{opp_id}/approve",
        headers=admin_headers,
        json={"version": 3},
    )
    assert reapprove.status_code == 409
    assert reapprove.json()["error"]["code"] == "invalid_transition"

    # Now visible in public feed and detail!
    feed_after = client.get("/v1/opportunities", params={"q": unique_tag})
    assert feed_after.status_code == 200
    assert [item["id"] for item in feed_after.json()["items"]] == [opp_id]

    detail_resp = client.get(f"/v1/opportunities/{opp_id}", headers=student_headers)
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["verification_status"] == "verified"
    assert detail["work_mode"] == "remote"
    assert detail["application_url"] == f"https://example.org/jobs/{unique_tag}?utm_source=test"

    # Second opportunity: create -> reject (empty reason blocked, valid -> hidden).
    reject_tag = uuid4().hex[:8]
    second_resp = client.post(
        "/v1/admin/opportunities",
        headers=admin_headers,
        json={
            "category_id": str(cats["hackathons"]),
            "title": f"Spam Hackathon {reject_tag}",
            "organization": "Shady Co",
            "application_url": f"https://example.org/hack/{reject_tag}",
        },
    )
    assert second_resp.status_code == 201
    second_id = second_resp.json()["id"]
    tracker["opp_ids"].append(UUID(second_id))

    assert (
        client.post(
            f"/v1/admin/opportunities/{second_id}/reject",
            headers=admin_headers,
            json={"version": 1, "reason": "   "},
        ).status_code
        == 422
    )
    rejected_resp = client.post(
        f"/v1/admin/opportunities/{second_id}/reject",
        headers=admin_headers,
        json={"version": 1, "reason": "Unverified misleading domain"},
    )
    assert rejected_resp.status_code == 200
    assert rejected_resp.json()["verification_status"] == "rejected"
    assert rejected_resp.json()["version"] == 2

    # Rejected items cannot be approved directly and stay invisible publicly.
    assert (
        client.post(
            f"/v1/admin/opportunities/{second_id}/approve",
            headers=admin_headers,
            json={"version": 2},
        ).status_code
        == 409
    )
    assert client.get(f"/v1/opportunities/{second_id}").status_code == 404
    assert client.get("/v1/opportunities", params={"q": reject_tag}).json()["items"] == []

    # Admin detail includes full verification history & audit logs recorded in DB.
    admin_detail = client.get(f"/v1/admin/opportunities/{opp_id}", headers=admin_headers)
    assert admin_detail.status_code == 200
    actions = [entry["action"] for entry in admin_detail.json()["verifications"]]
    assert set(actions) == {"created", "edited", "approved"}

    with session_scope(test_settings) as session:
        verifs = session.scalars(
            select(OpportunityVerification).where(
                OpportunityVerification.opportunity_id == UUID(opp_id)
            )
        ).all()
        assert len(verifs) == 3
        logs = session.scalars(
            select(AuditLog).where(AuditLog.actor_user_id == UUID(admin["id"]))
        ).all()
        assert len(logs) >= 5


def test_public_visibility_expired_archived_and_scam_reported(
    env: tuple[TestClient, StubTokenVerifier, dict[str, list]],
    test_settings: Settings,
) -> None:
    client, verifier, tracker = env
    admin = _sync_user(client, verifier, tracker, test_settings, token="tok-vis-admin", admin=True)
    cats, _ = _catalog_refs(test_settings)
    now = datetime.now(timezone.utc)
    tag = uuid4().hex[:8]

    with session_scope(test_settings) as session:
        expired_status_opp = Opportunity(
            category_id=cats["scholarships"],
            title=f"Expired Status {tag}",
            organization="Gov Trust",
            organization_normalized="gov trust",
            application_url=f"https://example.org/vis/{tag}-1",
            source_url=f"https://example.org/vis/{tag}-1",
            canonical_url=f"https://example.org/vis/{tag}-1",
            verification_status="expired",
            published_at=now - timedelta(days=20),
            deadline_at=now - timedelta(days=2),
            created_by=UUID(admin["id"]),
        )
        past_deadline_verified = Opportunity(
            category_id=cats["scholarships"],
            title=f"Past Deadline Verified {tag}",
            organization="Gov Trust",
            organization_normalized="gov trust",
            application_url=f"https://example.org/vis/{tag}-2",
            source_url=f"https://example.org/vis/{tag}-2",
            canonical_url=f"https://example.org/vis/{tag}-2",
            verification_status="verified",
            published_at=now - timedelta(days=10),
            deadline_at=now - timedelta(hours=2),
            created_by=UUID(admin["id"]),
        )
        archived_opp = Opportunity(
            category_id=cats["scholarships"],
            title=f"Archived Verified {tag}",
            organization="Gov Trust",
            organization_normalized="gov trust",
            application_url=f"https://example.org/vis/{tag}-3",
            source_url=f"https://example.org/vis/{tag}-3",
            canonical_url=f"https://example.org/vis/{tag}-3",
            verification_status="verified",
            published_at=now - timedelta(days=5),
            archived_at=now,
            deadline_at=now + timedelta(days=10),
            created_by=UUID(admin["id"]),
        )
        scam_opp = Opportunity(
            category_id=cats["scholarships"],
            title=f"Scam Reported {tag}",
            organization="Bad Trust",
            organization_normalized="bad trust",
            application_url=f"https://example.org/vis/{tag}-4",
            source_url=f"https://example.org/vis/{tag}-4",
            canonical_url=f"https://example.org/vis/{tag}-4",
            verification_status="reported",
            published_at=now - timedelta(days=2),
            deadline_at=now + timedelta(days=10),
            created_by=UUID(admin["id"]),
        )
        non_scam_reported = Opportunity(
            category_id=cats["scholarships"],
            title=f"Minor Reported {tag}",
            organization="Good Trust",
            organization_normalized="good trust",
            application_url=f"https://example.org/vis/{tag}-5",
            source_url=f"https://example.org/vis/{tag}-5",
            canonical_url=f"https://example.org/vis/{tag}-5",
            verification_status="reported",
            published_at=now - timedelta(days=1),
            deadline_at=now + timedelta(days=10),
            created_by=UUID(admin["id"]),
        )
        session.add_all(
            [
                expired_status_opp,
                past_deadline_verified,
                archived_opp,
                scam_opp,
                non_scam_reported,
            ]
        )
        session.flush()
        session.add_all(
            [
                OpportunityReport(
                    opportunity_id=scam_opp.id,
                    reporter_id=UUID(admin["id"]),
                    reason="scam",
                    status="open",
                ),
                OpportunityReport(
                    opportunity_id=non_scam_reported.id,
                    reporter_id=UUID(admin["id"]),
                    reason="wrong_deadline",
                    status="open",
                ),
            ]
        )
        for opp in (
            expired_status_opp,
            past_deadline_verified,
            archived_opp,
            scam_opp,
            non_scam_reported,
        ):
            tracker["opp_ids"].append(opp.id)
        exp_id = expired_status_opp.id
        past_id = past_deadline_verified.id
        arch_id = archived_opp.id
        scam_id = scam_opp.id
        ok_rep_id = non_scam_reported.id

    # Feed only shows non-scam reported active listing.
    feed = client.get("/v1/opportunities", params={"q": tag}).json()
    assert [item["id"] for item in feed["items"]] == [str(ok_rep_id)]

    # Detail shows expired non-archived listings with is_expired=True; hides archived/scam.
    exp_detail = client.get(f"/v1/opportunities/{exp_id}")
    assert exp_detail.status_code == 200
    assert exp_detail.json()["is_expired"] is True

    past_detail = client.get(f"/v1/opportunities/{past_id}")
    assert past_detail.status_code == 200
    assert past_detail.json()["is_expired"] is True

    assert client.get(f"/v1/opportunities/{arch_id}").status_code == 404
    assert client.get(f"/v1/opportunities/{scam_id}").status_code == 404


def test_search_filters_and_signed_keyset_pagination(
    env: tuple[TestClient, StubTokenVerifier, dict[str, list]],
    test_settings: Settings,
) -> None:
    client, verifier, tracker = env
    admin = _sync_user(
        client, verifier, tracker, test_settings, token="tok-search-admin", admin=True
    )
    cats, skills = _catalog_refs(test_settings)
    now = datetime.now(timezone.utc)
    tag = uuid4().hex[:8]
    same_pub = now - timedelta(hours=1)

    with session_scope(test_settings) as session:
        opp1 = Opportunity(
            category_id=cats["hackathons"],
            title=f"Global Hackathon Challenge {tag}",
            organization="OpenTech Labs",
            organization_normalized="opentech labs",
            description="Build distributed AI tools.",
            location="Bengaluru, Karnataka",
            work_mode="remote",
            application_url=f"https://example.org/s/{tag}-1",
            source_url=f"https://example.org/s/{tag}-1",
            canonical_url=f"https://example.org/s/{tag}-1",
            verification_status="verified",
            published_at=same_pub,
            deadline_at=now + timedelta(days=5),
            created_by=UUID(admin["id"]),
        )
        opp2 = Opportunity(
            category_id=cats["hackathons"],
            title=f"Campus Sprint {tag}",
            organization="DevFest India",
            organization_normalized="devfest india",
            description="Weekend onsite coding sprint.",
            location="Hyderabad",
            work_mode="onsite",
            application_url=f"https://example.org/s/{tag}-2",
            source_url=f"https://example.org/s/{tag}-2",
            canonical_url=f"https://example.org/s/{tag}-2",
            verification_status="verified",
            published_at=same_pub,
            deadline_at=now + timedelta(days=5),
            created_by=UUID(admin["id"]),
        )
        opp3 = Opportunity(
            category_id=cats["internships"],
            title=f"Rolling Research Fellow {tag}",
            organization="OpenTech Labs",
            organization_normalized="opentech labs",
            description="Ongoing rolling admissions.",
            location="Mumbai",
            work_mode="hybrid",
            is_rolling=True,
            application_url=f"https://example.org/s/{tag}-3",
            source_url=f"https://example.org/s/{tag}-3",
            canonical_url=f"https://example.org/s/{tag}-3",
            verification_status="verified",
            published_at=now - timedelta(hours=2),
            deadline_at=None,
            created_by=UUID(admin["id"]),
        )
        session.add_all([opp1, opp2, opp3])
        session.flush()
        from app.modules.opportunities.models import OpportunitySkill

        session.add(
            OpportunitySkill(opportunity_id=opp1.id, skill_id=skills["python"], is_required=True)
        )
        for o in (opp1, opp2, opp3):
            tracker["opp_ids"].append(o.id)
        opp1_id, opp2_id, opp3_id = str(opp1.id), str(opp2.id), str(opp3.id)

    # Full-text search + pg_trgm typo tolerance ("hackthon" matches "Hackathon").
    fts_res = client.get("/v1/opportunities", params={"q": f"distributed {tag}"}).json()
    assert [i["id"] for i in fts_res["items"]] == [opp1_id]

    trgm_res = client.get(
        "/v1/opportunities", params={"q": "Hackthon", "category": ["hackathons"]}
    ).json()
    assert any(i["id"] == opp1_id for i in trgm_res["items"])

    # Filters: category, work_mode, location, skill, deadline_within_days, no_deadline.
    assert [
        i["id"]
        for i in client.get(
            "/v1/opportunities",
            params={
                "q": tag,
                "location": "bengaluru",
                "work_mode": ["remote"],
                "skill": ["python"],
            },
        ).json()["items"]
    ] == [opp1_id]

    assert [
        i["id"]
        for i in client.get("/v1/opportunities", params={"q": tag, "no_deadline": "true"}).json()[
            "items"
        ]
    ] == [opp3_id]

    assert {
        i["id"]
        for i in client.get(
            "/v1/opportunities", params={"q": tag, "deadline_within_days": 10}
        ).json()["items"]
    } == {opp1_id, opp2_id}

    # Invalid filter validation -> 422.
    assert client.get("/v1/opportunities", params={"work_mode": ["bogus"]}).status_code == 422
    assert (
        client.get(
            "/v1/opportunities",
            params={"deadline_from": "2026-12-20", "deadline_to": "2026-12-01"},
        ).status_code
        == 422
    )
    assert (
        client.get(
            "/v1/opportunities", params={"no_deadline": "true", "deadline_within_days": 7}
        ).status_code
        == 422
    )

    # Keyset pagination stability across tied timestamps (newest) and deadline + NULLs.
    for sort_mode in ("newest", "deadline"):
        collected: list[str] = []
        cursor: str | None = None
        for _ in range(5):
            params: dict[str, object] = {"q": tag, "sort": sort_mode, "limit": 1}
            if cursor:
                params["cursor"] = cursor
            page = client.get("/v1/opportunities", params=params).json()
            collected.extend(item["id"] for item in page["items"])
            cursor = page["next_cursor"]
            if cursor is None:
                break
        assert len(collected) == 3
        assert set(collected) == {opp1_id, opp2_id, opp3_id}
        if sort_mode == "deadline":
            assert collected[-1] == opp3_id

    # Tampered, malformed, and sort-mismatched cursors -> 400.
    first_page = client.get(
        "/v1/opportunities", params={"q": tag, "sort": "newest", "limit": 1}
    ).json()
    valid_cursor = first_page["next_cursor"]
    assert valid_cursor is not None
    tampered_cursor = valid_cursor[:-4] + "0000"
    assert (
        client.get("/v1/opportunities", params={"q": tag, "cursor": tampered_cursor}).status_code
        == 400
    )
    assert (
        client.get("/v1/opportunities", params={"q": tag, "cursor": "not-a-cursor"}).status_code
        == 400
    )
    assert (
        client.get(
            "/v1/opportunities",
            params={"q": tag, "sort": "deadline", "cursor": valid_cursor},
        ).status_code
        == 400
    )


def test_admin_rbac_and_revocation_security(
    env: tuple[TestClient, StubTokenVerifier, dict[str, list]],
    test_settings: Settings,
) -> None:
    client, verifier, tracker = env
    _sync_user(client, verifier, tracker, test_settings, token="tok-sec-student", admin=False)
    _sync_user(client, verifier, tracker, test_settings, token="tok-sec-admin", admin=True)
    cats, _ = _catalog_refs(test_settings)

    sample_id = str(uuid4())
    admin_routes = (
        ("GET", "/v1/admin/opportunities", None),
        ("GET", f"/v1/admin/opportunities/{sample_id}", None),
        (
            "POST",
            "/v1/admin/opportunities",
            {
                "category_id": str(cats["internships"]),
                "title": "Unauth",
                "organization": "Org",
                "application_url": "https://example.org/x",
            },
        ),
        ("PATCH", f"/v1/admin/opportunities/{sample_id}", {"version": 1, "title": "Hack"}),
        ("POST", f"/v1/admin/opportunities/{sample_id}/approve", {"version": 1}),
        ("POST", f"/v1/admin/opportunities/{sample_id}/reject", {"version": 1, "reason": "No"}),
    )

    # Unauthenticated -> 401; student -> 403.
    for method, path, body in admin_routes:
        assert client.request(method, path, json=body).status_code == 401
        assert (
            client.request(
                method, path, headers={"Authorization": "Bearer tok-sec-student"}, json=body
            ).status_code
            == 403
        )

    # Client cannot inject forbidden status/role/creator fields on creation.
    bad_payload = client.post(
        "/v1/admin/opportunities",
        headers={"Authorization": "Bearer tok-sec-admin"},
        json={
            "category_id": str(cats["internships"]),
            "title": "Inject Test",
            "organization": "Org",
            "application_url": "https://example.org/inject",
            "verification_status": "verified",
        },
    )
    assert bad_payload.status_code == 422

    # Revoked admin token rejected with 401.
    verifier.tokens["tok-sec-admin"] = StubTokenEntry(
        claims=verifier.tokens["tok-sec-admin"].claims,
        revoked=True,
    )
    assert (
        client.get(
            "/v1/admin/opportunities", headers={"Authorization": "Bearer tok-sec-admin"}
        ).status_code
        == 401
    )
    assert all(flag is True for flag in verifier.check_revoked_calls)


def test_concurrent_postgres_edit_race_enforces_row_lock(
    env: tuple[TestClient, StubTokenVerifier, dict[str, list]],
    test_settings: Settings,
) -> None:
    client, verifier, tracker = env
    admin = _sync_user(client, verifier, tracker, test_settings, token="tok-lock-edit", admin=True)
    admin_id = UUID(admin["id"])
    cats, _ = _catalog_refs(test_settings)
    factory = get_session_factory(test_settings)

    with session_scope(test_settings) as s:
        created = admin_service.create_opportunity(
            s,
            admin_user_id=admin_id,
            payload=OpportunityCreateIn(
                category_id=cats["internships"],
                title=f"Race Edit Base {uuid4().hex[:6]}",
                organization="LockCo",
                application_url=f"https://example.org/lock-edit-{uuid4().hex[:8]}",
            ),
        )
    opp_id = created.id
    tracker["opp_ids"].append(opp_id)

    # 1) Deterministically prove Session 2 blocks on PostgreSQL FOR UPDATE until Session 1 commits.
    s1 = factory()
    t2_started = threading.Event()
    t2_result: list[object] = []

    def run_competing_edit() -> None:
        s2 = factory()
        try:
            t2_started.set()
            res = admin_service.update_opportunity(
                s2,
                opportunity_id=opp_id,
                admin_user_id=admin_id,
                payload=OpportunityUpdateIn(version=1, title="Losing Blocked Edit"),
            )
            t2_result.append(res)
        except Exception as exc:  # noqa: BLE001
            t2_result.append(exc)
        finally:
            s2.close()

    try:
        out1, changes1 = opp_service.update_opportunity_by_admin(
            s1,
            opportunity_id=opp_id,
            admin_user_id=admin_id,
            payload=OpportunityUpdateIn(version=1, title="Winning Locked Edit"),
        )
        assert out1.version == 2
        create_audit_log(
            s1,
            actor_user_id=admin_id,
            action="opportunity.edited",
            entity_type="opportunity",
            entity_id=opp_id,
            before={k: v["old"] for k, v in changes1.items()},
            after={k: v["new"] for k, v in changes1.items()},
        )

        thread2 = threading.Thread(target=run_competing_edit)
        thread2.start()
        assert t2_started.wait(timeout=2.0)
        # While Session 1 still holds the FOR UPDATE row lock, Session 2 must remain blocked.
        thread2.join(timeout=0.25)
        assert thread2.is_alive() is True

        s1.commit()
        thread2.join(timeout=5.0)
        assert not thread2.is_alive()
    finally:
        s1.close()

    assert len(t2_result) == 1
    assert isinstance(t2_result[0], ConflictError)
    assert t2_result[0].code == "version_conflict"
    assert t2_result[0].details == {"current_version": 2}

    # 2) Simultaneous Barrier(2) race on version=2 -> strictly 1 succeeds, 1 conflicts.
    barrier = threading.Barrier(2)

    def race_edit(label: str):
        session = factory()
        try:
            barrier.wait(timeout=5.0)
            return admin_service.update_opportunity(
                session,
                opportunity_id=opp_id,
                admin_user_id=admin_id,
                payload=OpportunityUpdateIn(version=2, title=label),
            )
        finally:
            session.close()

    wins: list[str] = []
    conflicts: list[ConflictError] = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        futs = [
            pool.submit(race_edit, "Concurrent Winner A"),
            pool.submit(race_edit, "Concurrent Winner B"),
        ]
        for fut in futs:
            try:
                res = fut.result()
                wins.append(res.title)
            except ConflictError as exc:
                conflicts.append(exc)

    assert len(wins) == 1
    assert len(conflicts) == 1
    assert conflicts[0].code == "version_conflict"
    assert conflicts[0].details == {"current_version": 3}

    with session_scope(test_settings) as check_session:
        opp_row = check_session.scalar(select(Opportunity).where(Opportunity.id == opp_id))
        assert opp_row is not None
        assert opp_row.version == 3
        assert opp_row.title == wins[0]
        verifs = check_session.scalars(
            select(OpportunityVerification).where(OpportunityVerification.opportunity_id == opp_id)
        ).all()
        assert [v.action for v in sorted(verifs, key=lambda x: x.created_at)] == [
            "created",
            "edited",
            "edited",
        ]
        logs = check_session.scalars(select(AuditLog).where(AuditLog.entity_id == opp_id)).all()
        assert len(logs) == 3


def test_concurrent_postgres_approve_vs_reject_race(
    env: tuple[TestClient, StubTokenVerifier, dict[str, list]],
    test_settings: Settings,
) -> None:
    client, verifier, tracker = env
    admin = _sync_user(client, verifier, tracker, test_settings, token="tok-lock-dec", admin=True)
    admin_id = UUID(admin["id"])
    cats, _ = _catalog_refs(test_settings)
    factory = get_session_factory(test_settings)
    future_date = (datetime.now(timezone.utc) + timedelta(days=10)).date()

    with session_scope(test_settings) as s:
        created = admin_service.create_opportunity(
            s,
            admin_user_id=admin_id,
            payload=OpportunityCreateIn(
                category_id=cats["hackathons"],
                title=f"Race Decision Opp {uuid4().hex[:6]}",
                organization="DecisionCo",
                deadline_date=future_date,
                application_url=f"https://example.org/lock-dec-{uuid4().hex[:8]}",
            ),
        )
    opp_id = created.id
    tracker["opp_ids"].append(opp_id)

    barrier = threading.Barrier(2)

    def run_approve():
        session = factory()
        try:
            barrier.wait(timeout=5.0)
            return admin_service.approve_opportunity(
                session,
                opportunity_id=opp_id,
                admin_user_id=admin_id,
                payload=OpportunityApproveIn(version=1, note="Approve wins"),
            )
        finally:
            session.close()

    def run_reject():
        session = factory()
        try:
            barrier.wait(timeout=5.0)
            return admin_service.reject_opportunity(
                session,
                opportunity_id=opp_id,
                admin_user_id=admin_id,
                payload=OpportunityRejectIn(version=1, reason="Reject wins"),
            )
        finally:
            session.close()

    winner_status: list[str] = []
    conflicts: list[ConflictError] = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        for fut in (pool.submit(run_approve), pool.submit(run_reject)):
            try:
                res = fut.result()
                winner_status.append(res.verification_status)
            except ConflictError as exc:
                conflicts.append(exc)

    assert len(winner_status) == 1
    assert winner_status[0] in {"verified", "rejected"}
    assert len(conflicts) == 1
    assert conflicts[0].code == "version_conflict"
    assert conflicts[0].details == {"current_version": 2}

    with session_scope(test_settings) as check_session:
        opp_row = check_session.scalar(select(Opportunity).where(Opportunity.id == opp_id))
        assert opp_row is not None
        assert opp_row.version == 2
        assert opp_row.verification_status == winner_status[0]

        verifs = check_session.scalars(
            select(OpportunityVerification).where(OpportunityVerification.opportunity_id == opp_id)
        ).all()
        expected_action = "approved" if winner_status[0] == "verified" else "rejected"
        assert sorted(v.action for v in verifs) == sorted(["created", expected_action])

        logs = check_session.scalars(select(AuditLog).where(AuditLog.entity_id == opp_id)).all()
        expected_log = (
            "opportunity.approved" if expected_action == "approved" else "opportunity.rejected"
        )
        assert sorted(log.action for log in logs) == sorted(["opportunity.created", expected_log])
