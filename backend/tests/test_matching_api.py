"""Integration tests for persisted matching, refresh triggers, feed sorting, and security."""

from __future__ import annotations

import threading
from collections.abc import Generator
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.core.config import Settings
from app.core.db import get_session_factory, session_scope
from app.core.errors import UnauthorizedError
from app.core.rate_limit import reset_local_rate_limits
from app.core.security import VerifiedFirebaseClaims, get_token_verifier
from app.db.seed import seed_catalog
from app.main import create_app
from app.modules.admin.models import AuditLog
from app.modules.catalog.models import Category, Skill
from app.modules.matching import service as matching_service
from app.modules.matching.models import UserOpportunityMatch
from app.modules.opportunities.models import Opportunity, OpportunityReport, OpportunitySkill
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
    reset_local_rate_limits()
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
    uid = f"p107-uid-{tag}"
    tracker["uids"].append(uid)
    verifier.tokens[token] = StubTokenEntry(
        claims=VerifiedFirebaseClaims(
            uid=uid,
            email=f"p107-{tag}@example.edu.in",
            email_verified=True,
            name="Admin" if admin else "Student",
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


def test_matching_api_auth_isolation_revocation_and_rate_limit(
    test_settings: Settings,
) -> None:
    reset_local_rate_limits()
    rate_settings = test_settings.model_copy(
        update={
            "match_refresh_max_requests": 2,
            "match_refresh_window_seconds": 60,
        }
    )
    verifier = StubTokenVerifier({})
    app = create_app(rate_settings)
    app.dependency_overrides[get_token_verifier] = lambda: verifier
    tracker: dict[str, list] = {"uids": [], "opp_ids": []}

    with session_scope(test_settings) as session:
        seed_catalog(session)
    cats, skills = _catalog_refs(test_settings)

    try:
        with TestClient(app) as client:
            admin = _sync_user(
                client, verifier, tracker, test_settings, token="tok-adm", admin=True
            )
            student_a = _sync_user(client, verifier, tracker, test_settings, token="tok-a")
            student_b = _sync_user(client, verifier, tracker, test_settings, token="tok-b")

            # Complete distinct profiles for A (B.Tech CSE) and B (BCA CS)
            assert (
                client.patch(
                    "/v1/me/profile",
                    headers={"Authorization": "Bearer tok-a"},
                    json={
                        "full_name": "Alice CSE",
                        "college": "NITK",
                        "degree": "btech",
                        "branch": "cse",
                        "current_year": 3,
                        "graduation_year": 2027,
                    },
                ).status_code
                == 200
            )
            assert (
                client.patch(
                    "/v1/me/profile",
                    headers={"Authorization": "Bearer tok-b"},
                    json={
                        "full_name": "Bob BCA",
                        "college": "DU",
                        "degree": "bca",
                        "branch": "it",
                        "current_year": 2,
                        "graduation_year": 2028,
                    },
                ).status_code
                == 200
            )

            # Create and publish an opportunity for B.Tech CSE only
            tag = uuid4().hex[:8]
            future = (datetime.now(timezone.utc) + timedelta(days=15)).date().isoformat()
            create_r = client.post(
                "/v1/admin/opportunities",
                headers={"Authorization": "Bearer tok-adm"},
                json={
                    "category_id": str(cats["internships"]),
                    "title": f"CSE Systems Intern {tag}",
                    "organization": "Acme Core",
                    "eligibility": {"allowed_degrees": ["btech"], "allowed_branches": ["cse"]},
                    "deadline_date": future,
                    "application_url": f"https://example.org/p107/{tag}",
                    "skills": [{"skill_id": str(skills["python"]), "is_required": True}],
                },
            )
            assert create_r.status_code == 201
            opp_id = create_r.json()["id"]
            tracker["opp_ids"].append(UUID(opp_id))
            assert (
                client.post(
                    f"/v1/admin/opportunities/{opp_id}/approve",
                    headers={"Authorization": "Bearer tok-adm"},
                    json={"version": 1},
                ).status_code
                == 200
            )

            # Anonymous blocked from match routes and personalized feed filters
            assert client.get("/v1/me/matches").status_code == 401
            assert client.post("/v1/me/matches/refresh").status_code == 401
            assert client.get(f"/v1/opportunities/{opp_id}/match").status_code == 401
            assert (
                client.get("/v1/opportunities", params={"eligibility": "eligible"}).status_code
                == 401
            )

            # Revoked token rejected with check_revoked=True
            verifier.tokens["tok-revoked"] = StubTokenEntry(
                claims=verifier.tokens["tok-a"].claims, revoked=True
            )
            verifier.check_revoked_calls.clear()
            assert (
                client.get(
                    "/v1/me/matches", headers={"Authorization": "Bearer tok-revoked"}
                ).status_code
                == 401
            )
            assert (
                client.get(
                    f"/v1/opportunities/{opp_id}/match",
                    headers={"Authorization": "Bearer tok-revoked"},
                ).status_code
                == 401
            )
            assert (
                client.post(
                    "/v1/me/matches/refresh",
                    headers={"Authorization": "Bearer tok-revoked"},
                ).status_code
                == 401
            )
            assert verifier.check_revoked_calls and all(verifier.check_revoked_calls)

            # Student A sees eligible; Student B sees not_eligible; injecting user_id is ignored
            a_match = client.get(
                f"/v1/opportunities/{opp_id}/match",
                headers={"Authorization": "Bearer tok-a"},
                params={"user_id": student_b["id"]},
            )
            assert a_match.status_code == 200
            assert a_match.json()["eligibility_status"] == "eligible"

            b_match = client.get(
                f"/v1/opportunities/{opp_id}/match",
                headers={"Authorization": "Bearer tok-b"},
                params={"user_id": student_a["id"]},
            )
            assert b_match.status_code == 200
            assert b_match.json()["eligibility_status"] == "not_eligible"

            a_list = client.get(
                "/v1/me/matches",
                headers={"Authorization": "Bearer tok-a"},
                params={"eligibility_status": "eligible", "user_id": student_b["id"]},
            )
            assert a_list.status_code == 200
            a_items = [i for i in a_list.json()["items"] if i["opportunity_id"] == opp_id]
            assert len(a_items) == 1
            assert a_items[0]["eligibility_status"] == "eligible"

            # Rate limiting protects POST /v1/me/matches/refresh after max_requests=2
            r1 = client.post("/v1/me/matches/refresh", headers={"Authorization": "Bearer tok-a"})
            r2 = client.post("/v1/me/matches/refresh", headers={"Authorization": "Bearer tok-a"})
            r3 = client.post("/v1/me/matches/refresh", headers={"Authorization": "Bearer tok-a"})
            assert r1.status_code == 200
            assert r2.status_code == 200
            assert r3.status_code == 429
            assert r3.json()["error"]["code"] == "rate_limited"
            _ = admin
    finally:
        _cleanup(test_settings, uids=tracker["uids"], opp_ids=tracker["opp_ids"])


def test_profile_skill_and_admin_lifecycle_refresh_and_visibility(
    env: tuple[TestClient, StubTokenVerifier, dict[str, list]],
    test_settings: Settings,
) -> None:
    client, verifier, tracker = env
    _sync_user(client, verifier, tracker, test_settings, token="tok-admin", admin=True)
    student = _sync_user(client, verifier, tracker, test_settings, token="tok-stu")
    cats, skills = _catalog_refs(test_settings)
    tag = uuid4().hex[:8]
    future = (datetime.now(timezone.utc) + timedelta(days=14)).date().isoformat()

    # Setup profile missing skills initially
    assert (
        client.patch(
            "/v1/me/profile",
            headers={"Authorization": "Bearer tok-stu"},
            json={
                "full_name": "Neha",
                "college": "IIIT Hyderabad",
                "degree": "btech",
                "branch": "cse",
                "current_year": 3,
                "graduation_year": 2027,
                "preferred_category_ids": [str(cats["internships"])],
            },
        ).status_code
        == 200
    )

    # Create pending opportunity (unpublished -> NO match row generated)
    create_r = client.post(
        "/v1/admin/opportunities",
        headers={"Authorization": "Bearer tok-admin"},
        json={
            "category_id": str(cats["internships"]),
            "title": f"Python ML Intern {tag}",
            "organization": "Vector Labs",
            "eligibility": {"allowed_degrees": ["btech"], "allowed_branches": ["cse"]},
            "deadline_date": future,
            "application_url": f"https://example.org/life/{tag}",
            "skills": [{"skill_id": str(skills["python"]), "is_required": True}],
        },
    )
    assert create_r.status_code == 201
    opp_id = UUID(create_r.json()["id"])
    tracker["opp_ids"].append(opp_id)
    assert (
        client.get(
            f"/v1/opportunities/{opp_id}/match", headers={"Authorization": "Bearer tok-stu"}
        ).status_code
        == 404
    )

    with session_scope(test_settings) as session:
        assert (
            session.scalar(
                select(UserOpportunityMatch).where(
                    UserOpportunityMatch.user_id == UUID(student["id"]),
                    UserOpportunityMatch.opportunity_id == opp_id,
                )
            )
            is None
        )

    # Approve -> synchronously populates matches
    assert (
        client.post(
            f"/v1/admin/opportunities/{opp_id}/approve",
            headers={"Authorization": "Bearer tok-admin"},
            json={"version": 1},
        ).status_code
        == 200
    )
    m_before = client.get(
        f"/v1/opportunities/{opp_id}/match",
        headers={"Authorization": "Bearer tok-stu"},
    ).json()
    assert m_before["eligibility_status"] == "eligible"
    score_before = m_before["match_score"]
    assert "Python" in m_before["score_breakdown"]["missing_required_skills"]

    # Adding Python skill synchronously boosts persisted score & bumps profile_version
    put_skills = client.put(
        "/v1/me/skills",
        headers={"Authorization": "Bearer tok-stu"},
        json={"skill_ids": [str(skills["python"])]},
    )
    assert put_skills.status_code == 200
    m_after_skill = client.get(
        f"/v1/opportunities/{opp_id}/match",
        headers={"Authorization": "Bearer tok-stu"},
    ).json()
    assert m_after_skill["match_score"] > score_before
    assert "Python" in m_after_skill["score_breakdown"]["matched_skills"]

    # Admin updates eligibility to exclude CSE -> match synchronously flips to not_eligible!
    patch_opp = client.patch(
        f"/v1/admin/opportunities/{opp_id}",
        headers={"Authorization": "Bearer tok-admin"},
        json={"version": 2, "eligibility": {"allowed_branches": ["ece"]}},
    )
    assert patch_opp.status_code == 200
    m_after_edit = client.get(
        f"/v1/opportunities/{opp_id}/match",
        headers={"Authorization": "Bearer tok-stu"},
    ).json()
    assert m_after_edit["eligibility_status"] == "not_eligible"

    # Rejecting / scam-reporting / archiving removes active visibility & persisted recommendations
    rej_tag = uuid4().hex[:8]
    r2 = client.post(
        "/v1/admin/opportunities",
        headers={"Authorization": "Bearer tok-admin"},
        json={
            "category_id": str(cats["internships"]),
            "title": f"Reject Target {rej_tag}",
            "organization": "Shady Labs",
            "application_url": f"https://example.org/rej/{rej_tag}",
        },
    ).json()
    rej_id = UUID(r2["id"])
    tracker["opp_ids"].append(rej_id)
    assert (
        client.post(
            f"/v1/admin/opportunities/{rej_id}/reject",
            headers={"Authorization": "Bearer tok-admin"},
            json={"version": 1, "reason": "Unverified posting"},
        ).status_code
        == 200
    )
    matches_resp = client.get("/v1/me/matches", headers={"Authorization": "Bearer tok-stu"}).json()
    assert all(UUID(item["opportunity_id"]) != rej_id for item in matches_resp["items"])

    # Scam report hides from /v1/me/matches and /v1/opportunities/{id}/match
    with session_scope(test_settings) as session:
        session.add(
            OpportunityReport(
                opportunity_id=opp_id,
                reporter_id=UUID(student["id"]),
                reason="scam",
                status="open",
            )
        )
        opp_row = session.scalar(select(Opportunity).where(Opportunity.id == opp_id))
        assert opp_row is not None
        opp_row.verification_status = "reported"

    assert (
        client.get(
            f"/v1/opportunities/{opp_id}/match",
            headers={"Authorization": "Bearer tok-stu"},
        ).status_code
        == 404
    )
    after_scam = client.get("/v1/me/matches", headers={"Authorization": "Bearer tok-stu"}).json()
    assert all(UUID(item["opportunity_id"]) != opp_id for item in after_scam["items"])

    # Expired non-archived opportunity stays inspectable on /match without active recommendation
    with session_scope(test_settings) as session:
        exp_opp = Opportunity(
            category_id=cats["scholarships"],
            title=f"Expired Detail {tag}",
            organization="Trust Foundation",
            organization_normalized="trust foundation",
            eligibility={"allowed_degrees": ["btech"]},
            application_url=f"https://example.org/exp/{tag}",
            source_url=f"https://example.org/exp/{tag}",
            canonical_url=f"https://example.org/exp/{tag}",
            verification_status="expired",
            published_at=datetime.now(timezone.utc) - timedelta(days=20),
            deadline_at=datetime.now(timezone.utc) - timedelta(days=1),
        )
        session.add(exp_opp)
        session.flush()
        exp_id = exp_opp.id
        tracker["opp_ids"].append(exp_id)

    exp_match = client.get(
        f"/v1/opportunities/{exp_id}/match",
        headers={"Authorization": "Bearer tok-stu"},
    )
    assert exp_match.status_code == 200
    assert exp_match.json()["eligibility_status"] == "eligible"
    exp_list = client.get("/v1/me/matches", headers={"Authorization": "Bearer tok-stu"}).json()
    assert all(UUID(item["opportunity_id"]) != exp_id for item in exp_list["items"])


def test_feed_relevance_sort_cursor_pagination_and_unmatched_fallback(
    env: tuple[TestClient, StubTokenVerifier, dict[str, list]],
    test_settings: Settings,
) -> None:
    client, verifier, tracker = env
    admin = _sync_user(client, verifier, tracker, test_settings, token="tok-feed-adm", admin=True)
    student = _sync_user(client, verifier, tracker, test_settings, token="tok-feed-stu")
    cats, skills = _catalog_refs(test_settings)
    now = datetime.now(timezone.utc)
    tag = uuid4().hex[:8]

    assert (
        client.patch(
            "/v1/me/profile",
            headers={"Authorization": "Bearer tok-feed-stu"},
            json={
                "full_name": "Kiran",
                "college": "NITK",
                "degree": "btech",
                "branch": "cse",
                "current_year": 3,
                "graduation_year": 2027,
                "preferred_category_ids": [str(cats["internships"])],
                "work_mode_pref": "remote",
            },
        ).status_code
        == 200
    )
    assert (
        client.put(
            "/v1/me/skills",
            headers={"Authorization": "Bearer tok-feed-stu"},
            json={"skill_ids": [str(skills["python"]), str(skills["sql"])]},
        ).status_code
        == 200
    )

    with session_scope(test_settings) as session:
        # 1) Eligible with fewer matching prefs/skills (lower numerical score, highest tier)
        opp_elig = Opportunity(
            category_id=cats["hackathons"],
            title=f"Elig Lower Score {tag}",
            organization="Open Labs",
            organization_normalized="open labs",
            eligibility={"allowed_degrees": ["btech"], "allowed_branches": ["cse"]},
            work_mode="onsite",
            location="Chennai",
            application_url=f"https://example.org/feed/{tag}-1",
            source_url=f"https://example.org/feed/{tag}-1",
            canonical_url=f"https://example.org/feed/{tag}-1",
            verification_status="verified",
            published_at=now - timedelta(hours=3),
            deadline_at=now + timedelta(days=12),
            created_by=UUID(admin["id"]),
        )
        # 2) Possibly eligible (missing CGPA)
        opp_poss = Opportunity(
            category_id=cats["internships"],
            title=f"Possibly Elig {tag}",
            organization="Beta Labs",
            organization_normalized="beta labs",
            eligibility={"allowed_degrees": ["btech"], "min_cgpa": 8.0},
            work_mode="remote",
            application_url=f"https://example.org/feed/{tag}-2",
            source_url=f"https://example.org/feed/{tag}-2",
            canonical_url=f"https://example.org/feed/{tag}-2",
            verification_status="verified",
            published_at=now - timedelta(hours=2),
            deadline_at=now + timedelta(days=8),
            created_by=UUID(admin["id"]),
        )
        # 3) Unknown eligibility
        opp_unk = Opportunity(
            category_id=cats["internships"],
            title=f"Unknown Elig {tag}",
            organization="Gamma Labs",
            organization_normalized="gamma labs",
            eligibility={},
            work_mode="remote",
            application_url=f"https://example.org/feed/{tag}-3",
            source_url=f"https://example.org/feed/{tag}-3",
            canonical_url=f"https://example.org/feed/{tag}-3",
            verification_status="verified",
            published_at=now - timedelta(hours=1),
            deadline_at=now + timedelta(days=6),
            created_by=UUID(admin["id"]),
        )
        # 4) Not eligible (ECE branch conflict) BUT has 100% skill + category + remote match score!
        opp_not = Opportunity(
            category_id=cats["internships"],
            title=f"Not Elig High Skills {tag}",
            organization="Delta Labs",
            organization_normalized="delta labs",
            eligibility={"allowed_branches": ["ece"]},
            work_mode="remote",
            application_url=f"https://example.org/feed/{tag}-4",
            source_url=f"https://example.org/feed/{tag}-4",
            canonical_url=f"https://example.org/feed/{tag}-4",
            verification_status="verified",
            published_at=now,
            deadline_at=now + timedelta(days=4),
            created_by=UUID(admin["id"]),
        )
        session.add_all([opp_elig, opp_poss, opp_unk, opp_not])
        session.flush()
        session.add_all(
            [
                OpportunitySkill(
                    opportunity_id=opp_not.id, skill_id=skills["python"], is_required=True
                ),
                OpportunitySkill(
                    opportunity_id=opp_not.id, skill_id=skills["sql"], is_required=True
                ),
            ]
        )
        ids_by_role = {
            "elig": str(opp_elig.id),
            "poss": str(opp_poss.id),
            "unk": str(opp_unk.id),
            "not": str(opp_not.id),
        }
        tracker["opp_ids"].extend([opp_elig.id, opp_poss.id, opp_unk.id, opp_not.id])

    assert (
        client.post(
            "/v1/me/matches/refresh",
            headers={"Authorization": "Bearer tok-feed-stu"},
        ).status_code
        == 200
    )

    # Paginate 2 at a time with sort=relevance
    p1 = client.get(
        "/v1/opportunities",
        headers={"Authorization": "Bearer tok-feed-stu"},
        params={"q": tag, "sort": "relevance", "limit": 2},
    )
    assert p1.status_code == 200
    p1_data = p1.json()
    assert len(p1_data["items"]) == 2
    assert p1_data["next_cursor"] is not None

    p2 = client.get(
        "/v1/opportunities",
        headers={"Authorization": "Bearer tok-feed-stu"},
        params={"q": tag, "sort": "relevance", "limit": 2, "cursor": p1_data["next_cursor"]},
    )
    assert p2.status_code == 200
    p2_data = p2.json()
    assert len(p2_data["items"]) == 2
    assert p2_data["next_cursor"] is None

    combined = p1_data["items"] + p2_data["items"]
    assert [item["id"] for item in combined] == [
        ids_by_role["elig"],
        ids_by_role["poss"],
        ids_by_role["unk"],
        ids_by_role["not"],
    ]
    # Verify hard conflict stays not_eligible even with higher numerical score than eligible item
    assert combined[0]["match"]["eligibility_status"] == "eligible"
    assert combined[3]["match"]["eligibility_status"] == "not_eligible"
    assert combined[3]["match"]["match_score"] > combined[0]["match"]["match_score"]
    assert combined[0]["is_matched"] is True

    # Filter feed by eligibility=eligible,possibly_eligible
    filtered = client.get(
        "/v1/opportunities",
        headers={"Authorization": "Bearer tok-feed-stu"},
        params=[
            ("q", tag),
            ("eligibility", "eligible"),
            ("eligibility", "possibly_eligible"),
        ],
    ).json()
    assert {item["id"] for item in filtered["items"]} == {
        ids_by_role["elig"],
        ids_by_role["poss"],
    }

    # /v1/me/matches cursor pagination + sort=score
    m1 = client.get(
        "/v1/me/matches",
        headers={"Authorization": "Bearer tok-feed-stu"},
        params={"sort": "score", "limit": 2},
    ).json()
    assert len(m1["items"]) == 2
    assert m1["next_cursor"] is not None
    m2 = client.get(
        "/v1/me/matches",
        headers={"Authorization": "Bearer tok-feed-stu"},
        params={"sort": "score", "limit": 2, "cursor": m1["next_cursor"]},
    ).json()
    assert len(m2["items"]) == 2
    all_scores = [item["match_score"] for item in m1["items"] + m2["items"]]
    assert all_scores == sorted(all_scores, reverse=True)

    # Anonymous relevance sort gracefully falls back to newest without exposing matches
    anon_feed = client.get("/v1/opportunities", params={"q": tag, "sort": "relevance"})
    assert anon_feed.status_code == 200
    assert [i["id"] for i in anon_feed.json()["items"]] == [
        ids_by_role["not"],
        ids_by_role["unk"],
        ids_by_role["poss"],
        ids_by_role["elig"],
    ]
    assert all(i["match"] is None and i["is_matched"] is False for i in anon_feed.json()["items"])

    # Authenticated user without calculated matches deterministically falls back without error
    with session_scope(test_settings) as session:
        session.execute(
            delete(UserOpportunityMatch).where(UserOpportunityMatch.user_id == UUID(student["id"]))
        )
    no_match_feed = client.get(
        "/v1/opportunities",
        headers={"Authorization": "Bearer tok-feed-stu"},
        params={"q": tag, "sort": "relevance"},
    ).json()
    assert len(no_match_feed["items"]) == 4
    assert all(i["match"] is None and i["is_matched"] is False for i in no_match_feed["items"])


def test_concurrent_postgres_refresh_upsert_and_bounded_batching(
    test_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session_factory = get_session_factory(test_settings)
    uid = f"p107-conc-{uuid4().hex[:8]}"
    user_id: UUID | None = None
    opp_ids: list[UUID] = []

    with session_scope(test_settings) as session:
        seed_catalog(session)
        cats, _ = _catalog_refs(test_settings)
        user = User(firebase_uid=uid, email=f"{uid}@example.edu.in", email_verified=True)
        session.add(user)
        session.flush()
        user_id = user.id
        now = datetime.now(timezone.utc)
        for idx in range(5):
            tag = f"{uuid4().hex[:6]}-{idx}"
            opp = Opportunity(
                category_id=cats["hackathons"],
                title=f"Batch Opp {tag}",
                organization="Batch Co",
                organization_normalized="batch co",
                eligibility={"open_to_all": True},
                application_url=f"https://example.org/conc/{tag}",
                source_url=f"https://example.org/conc/{tag}",
                canonical_url=f"https://example.org/conc/{tag}",
                verification_status="verified",
                published_at=now - timedelta(minutes=idx),
                deadline_at=now + timedelta(days=10),
            )
            session.add(opp)
            session.flush()
            opp_ids.append(opp.id)

    assert user_id is not None
    monkeypatch.setattr(matching_service, "MATCH_BATCH_SIZE", 2)

    try:
        barrier = threading.Barrier(2)
        errors: list[Exception] = []
        counts: list[int] = []

        def worker() -> None:
            try:
                with session_factory() as db:
                    barrier.wait(timeout=10)
                    res = matching_service.refresh_user_matches_in_tx(db, user_id=user_id)
                    db.commit()
                    counts.append(res.evaluated_count)
            except Exception as exc:  # pragma: no cover - surfaced in assertion
                errors.append(exc)

        t1 = threading.Thread(target=worker)
        t2 = threading.Thread(target=worker)
        t1.start()
        t2.start()
        t1.join(timeout=15)
        t2.join(timeout=15)

        assert errors == []
        assert len(counts) == 2 and all(c >= 5 for c in counts)

        with session_scope(test_settings) as session:
            persisted = session.scalars(
                select(UserOpportunityMatch).where(
                    UserOpportunityMatch.user_id == user_id,
                    UserOpportunityMatch.opportunity_id.in_(opp_ids),
                )
            ).all()
            assert len(persisted) == 5
    finally:
        _cleanup(test_settings, uids=[uid], opp_ids=opp_ids)
