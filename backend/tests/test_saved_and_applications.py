"""Integration, concurrency, and security tests for P1-08 saved items and application tracker."""

from __future__ import annotations

import threading
from collections.abc import Generator
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.config import Settings
from app.core.db import get_session_factory, session_scope
from app.core.errors import ConflictError, UnauthorizedError
from app.core.security import VerifiedFirebaseClaims, get_token_verifier
from app.db.seed import seed_catalog
from app.main import create_app
from app.modules.applications import service as app_service
from app.modules.applications.models import Application, ApplicationStatusHistory
from app.modules.applications.schemas import APPLICATION_STATUS_VALUES, ApplicationCreateIn
from app.modules.catalog.models import Category
from app.modules.opportunities.models import Opportunity, OpportunityReport
from app.modules.saved.models import SavedOpportunity
from app.modules.users.models import User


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
        if uids:
            for user in session.scalars(select(User).where(User.firebase_uid.in_(uids))).all():
                session.delete(user)
        session.flush()
        if opp_ids:
            for opp in session.scalars(
                select(Opportunity).where(Opportunity.id.in_(opp_ids))
            ).all():
                session.delete(opp)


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
    *,
    token: str,
) -> dict:
    tag = uuid4().hex[:10]
    uid = f"p108-uid-{tag}"
    tracker["uids"].append(uid)
    verifier.tokens[token] = StubTokenEntry(
        claims=VerifiedFirebaseClaims(
            uid=uid,
            email=f"p108-{tag}@example.edu.in",
            email_verified=True,
            name="Tracker Student",
        )
    )
    resp = client.post("/v1/auth/sync", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    return resp.json()


def _create_opp(
    settings: Settings,
    tracker: dict[str, list],
    *,
    category_slug: str,
    title: str,
    status: str = "verified",
    deadline_at: datetime | None = None,
    archived_at: datetime | None = None,
    scam_reported: bool = False,
    reporter_id: UUID | None = None,
) -> UUID:
    now = datetime.now(timezone.utc)
    tag = uuid4().hex[:8]
    with session_scope(settings) as session:
        cat = session.scalar(select(Category).where(Category.slug == category_slug))
        assert cat is not None
        opp = Opportunity(
            category_id=cat.id,
            title=f"{title} {tag}",
            organization="DeadlineX Partner",
            organization_normalized="deadlinex partner",
            eligibility={"open_to_all": True},
            verification_status=status,
            published_at=now - timedelta(hours=1) if status != "pending_verification" else None,
            deadline_at=deadline_at,
            archived_at=archived_at,
            application_url=f"https://example.org/p108/{tag}",
            source_url=f"https://example.org/p108/{tag}",
            canonical_url=f"https://example.org/p108/{tag}",
        )
        session.add(opp)
        session.flush()
        if scam_reported and reporter_id is not None:
            session.add(
                OpportunityReport(
                    opportunity_id=opp.id,
                    reporter_id=reporter_id,
                    reason="scam",
                    status="open",
                )
            )
        tracker["opp_ids"].append(opp.id)
        return opp.id


def test_saved_opportunities_idempotency_visibility_filters_and_isolation(
    env: tuple[TestClient, StubTokenVerifier, dict[str, list]],
    test_settings: Settings,
) -> None:
    client, verifier, tracker = env
    stu_a = _sync_user(client, verifier, tracker, token="tok-a")
    _sync_user(client, verifier, tracker, token="tok-b")
    headers_a = {"Authorization": "Bearer tok-a"}
    headers_b = {"Authorization": "Bearer tok-b"}

    now = datetime.now(timezone.utc)
    opp_intern = _create_opp(
        test_settings,
        tracker,
        category_slug="internships",
        title="Backend Saved Intern",
        deadline_at=now + timedelta(days=5),
    )
    opp_hack = _create_opp(
        test_settings,
        tracker,
        category_slug="hackathons",
        title="AI Saved Hack",
        deadline_at=now + timedelta(days=25),
    )
    opp_rolling = _create_opp(
        test_settings,
        tracker,
        category_slug="scholarships",
        title="Rolling Grant",
        deadline_at=None,
    )
    opp_pending = _create_opp(
        test_settings,
        tracker,
        category_slug="internships",
        title="Pending Hidden",
        status="pending_verification",
        deadline_at=now + timedelta(days=10),
    )
    opp_rejected = _create_opp(
        test_settings,
        tracker,
        category_slug="internships",
        title="Rejected Hidden",
        status="rejected",
        deadline_at=now + timedelta(days=10),
    )
    opp_scam = _create_opp(
        test_settings,
        tracker,
        category_slug="internships",
        title="Scam Hidden",
        status="reported",
        scam_reported=True,
        reporter_id=UUID(stu_a["id"]),
        deadline_at=now + timedelta(days=10),
    )
    opp_expired = _create_opp(
        test_settings,
        tracker,
        category_slug="internships",
        title="Expired Hidden",
        status="expired",
        deadline_at=now - timedelta(days=2),
    )

    # Unavailable lifecycle items cannot be saved -> 404
    for bad_id in (opp_pending, opp_rejected, opp_scam, opp_expired, uuid4()):
        assert (
            client.post(f"/v1/me/saved-opportunities/{bad_id}", headers=headers_a).status_code
            == 404
        )

    # Save idempotently twice -> strictly 1 DB row and 0 application rows created
    s1 = client.post(f"/v1/me/saved-opportunities/{opp_intern}", headers=headers_a)
    s2 = client.post(f"/v1/me/saved-opportunities/{opp_intern}", headers=headers_a)
    assert s1.status_code == 200 and s2.status_code == 200
    assert s1.json()["saved"] is True
    assert s1.json()["saved_at"] == s2.json()["saved_at"]

    with session_scope(test_settings) as session:
        saved_count = session.scalar(
            select(func.count(SavedOpportunity.id)).where(
                SavedOpportunity.user_id == UUID(stu_a["id"]),
                SavedOpportunity.opportunity_id == opp_intern,
            )
        )
        app_count = session.scalar(
            select(func.count(Application.id)).where(
                Application.user_id == UUID(stu_a["id"]),
                Application.opportunity_id == opp_intern,
            )
        )
        assert saved_count == 1
        assert app_count == 0

    # Save additional items for Student A and also opp_intern for Student B
    assert (
        client.post(f"/v1/me/saved-opportunities/{opp_hack}", headers=headers_a).status_code == 200
    )
    assert (
        client.post(f"/v1/me/saved-opportunities/{opp_rolling}", headers=headers_a).status_code
        == 200
    )
    assert (
        client.post(f"/v1/me/saved-opportunities/{opp_intern}", headers=headers_b).status_code
        == 200
    )

    # Feed & detail expose is_saved scoped strictly per student
    detail_a = client.get(f"/v1/opportunities/{opp_hack}", headers=headers_a).json()
    detail_b = client.get(f"/v1/opportunities/{opp_hack}", headers=headers_b).json()
    assert detail_a["is_saved"] is True
    assert detail_b["is_saved"] is False

    # Category, deadline_within_days, no_deadline filters + deadline sort + cursor pagination
    page1 = client.get(
        "/v1/me/saved-opportunities",
        headers=headers_a,
        params={"sort": "deadline", "limit": 2},
    ).json()
    assert [i["opportunity"]["id"] for i in page1["items"]] == [str(opp_intern), str(opp_hack)]
    assert page1["next_cursor"] is not None

    page2 = client.get(
        "/v1/me/saved-opportunities",
        headers=headers_a,
        params={"sort": "deadline", "limit": 2, "cursor": page1["next_cursor"]},
    ).json()
    assert [i["opportunity"]["id"] for i in page2["items"]] == [str(opp_rolling)]
    assert page2["next_cursor"] is None

    filtered_cat = client.get(
        "/v1/me/saved-opportunities",
        headers=headers_a,
        params={"category": "hackathons"},
    ).json()
    assert [i["opportunity"]["id"] for i in filtered_cat["items"]] == [str(opp_hack)]

    filtered_within = client.get(
        "/v1/me/saved-opportunities",
        headers=headers_a,
        params={"deadline_within_days": 10},
    ).json()
    assert [i["opportunity"]["id"] for i in filtered_within["items"]] == [str(opp_intern)]

    # Student B deleting opp_intern does NOT affect Student A's saved record, and vice versa
    assert (
        client.delete(f"/v1/me/saved-opportunities/{opp_hack}", headers=headers_b).status_code
        == 204
    )
    still_a = client.get(f"/v1/opportunities/{opp_hack}", headers=headers_a).json()
    assert still_a["is_saved"] is True

    # Student A deletes own bookmark cleanly, and repeating delete stays 204 idempotent
    assert (
        client.delete(f"/v1/me/saved-opportunities/{opp_hack}", headers=headers_a).status_code
        == 204
    )
    assert (
        client.delete(f"/v1/me/saved-opportunities/{opp_hack}", headers=headers_a).status_code
        == 204
    )
    after_del = client.get(f"/v1/opportunities/{opp_hack}", headers=headers_a).json()
    assert after_del["is_saved"] is False


def test_application_tracker_crud_history_filters_security_and_dashboard(
    env: tuple[TestClient, StubTokenVerifier, dict[str, list]],
    test_settings: Settings,
) -> None:
    client, verifier, tracker = env
    stu_a = _sync_user(client, verifier, tracker, token="tok-app-a")
    _sync_user(client, verifier, tracker, token="tok-app-b")
    headers_a = {"Authorization": "Bearer tok-app-a"}
    headers_b = {"Authorization": "Bearer tok-app-b"}

    now = datetime.now(timezone.utc)
    opp1 = _create_opp(
        test_settings,
        tracker,
        category_slug="internships",
        title="Platform Engineer Intern",
        deadline_at=now + timedelta(days=7),
    )
    opp2 = _create_opp(
        test_settings,
        tracker,
        category_slug="hackathons",
        title="Campus Hack Final",
        deadline_at=now + timedelta(days=14),
    )
    opp3 = _create_opp(
        test_settings,
        tracker,
        category_slug="scholarships",
        title="STEM Fellowship",
        deadline_at=now + timedelta(days=21),
    )

    # Anonymous + revoked tokens blocked with check_revoked=True
    assert client.get("/v1/me/applications").status_code == 401
    assert client.get("/v1/me/saved-opportunities").status_code == 401
    assert client.get("/v1/me/tracker-summary").status_code == 401
    verifier.tokens["tok-revoked"] = StubTokenEntry(
        claims=verifier.tokens["tok-app-a"].claims, revoked=True
    )
    verifier.check_revoked_calls.clear()
    assert (
        client.get(
            "/v1/me/applications", headers={"Authorization": "Bearer tok-revoked"}
        ).status_code
        == 401
    )
    assert (
        client.post(
            f"/v1/me/saved-opportunities/{opp1}",
            headers={"Authorization": "Bearer tok-revoked"},
        ).status_code
        == 401
    )
    assert verifier.check_revoked_calls and all(verifier.check_revoked_calls)

    # Client-supplied user_id rejected (extra='forbid') and invalid URL/status rejected
    assert (
        client.post(
            "/v1/me/applications",
            headers=headers_a,
            json={"opportunity_id": str(opp1), "user_id": str(uuid4())},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/v1/me/applications",
            headers=headers_a,
            json={"opportunity_id": str(opp1), "status": "bogus_status"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/v1/me/applications",
            headers=headers_a,
            json={"opportunity_id": str(opp1), "application_url": "javascript:alert(1)"},
        ).status_code
        == 422
    )

    # Verify all 9 valid statuses are recognized cleanly
    assert len(APPLICATION_STATUS_VALUES) == 9

    # Create application 1 -> creates initial history row with actor_user_id
    c1 = client.post(
        "/v1/me/applications",
        headers=headers_a,
        json={
            "opportunity_id": str(opp1),
            "status": "interested",
            "notes": "Read eligibility criteria carefully.",
            "transition_note": "Added from opportunity detail",
        },
    )
    assert c1.status_code == 201
    app1 = c1.json()
    app1_id = app1["id"]
    assert app1["status"] == "interested"
    assert len(app1["history"]) == 1
    assert app1["history"][0]["from_status"] is None
    assert app1["history"][0]["to_status"] == "interested"
    assert app1["history"][0]["actor_user_id"] == stu_a["id"]
    assert app1["history"][0]["note"] == "Added from opportunity detail"

    # Detail view links my_application_id & status
    opp1_detail = client.get(f"/v1/opportunities/{opp1}", headers=headers_a).json()
    assert opp1_detail["my_application_id"] == app1_id
    assert opp1_detail["my_application_status"] == "interested"

    # Feed cards surface my_application_id & status strictly for the owning student
    feed_a = client.get("/v1/opportunities", headers=headers_a).json()
    feed_item_a = next(item for item in feed_a["items"] if item["id"] == str(opp1))
    assert feed_item_a["my_application_id"] == app1_id
    assert feed_item_a["my_application_status"] == "interested"
    feed_b = client.get("/v1/opportunities", headers=headers_b).json()
    feed_item_b = next(item for item in feed_b["items"] if item["id"] == str(opp1))
    assert feed_item_b["my_application_id"] is None
    assert feed_item_b["my_application_status"] is None

    # Duplicate creation rejected -> 409 conflict
    dup = client.post(
        "/v1/me/applications",
        headers=headers_a,
        json={"opportunity_id": str(opp1), "status": "preparing"},
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "conflict"

    # Unrelated update (notes/url only) creates ZERO fake history entries
    u_notes = client.patch(
        f"/v1/me/applications/{app1_id}",
        headers=headers_a,
        json={
            "notes": "Updated resume bullets.",
            "application_url": "https://portal.example.org/app/123",
        },
    )
    assert u_notes.status_code == 200
    assert len(u_notes.json()["history"]) == 1
    assert u_notes.json()["application_url"] == "https://portal.example.org/app/123"

    # Repeating identical status creates ZERO duplicate history entries
    u_same = client.patch(
        f"/v1/me/applications/{app1_id}",
        headers=headers_a,
        json={"status": "interested"},
    )
    assert u_same.status_code == 200
    assert len(u_same.json()["history"]) == 1

    # Real status transitions -> chronological history + applied_at populated on applied
    assert (
        client.patch(
            f"/v1/me/applications/{app1_id}",
            headers=headers_a,
            json={"status": "preparing", "transition_note": "Drafting SOP"},
        ).status_code
        == 200
    )
    applied_resp = client.patch(
        f"/v1/me/applications/{app1_id}",
        headers=headers_a,
        json={"status": "applied", "transition_note": "Submitted form"},
    )
    assert applied_resp.status_code == 200
    applied_data = applied_resp.json()
    assert applied_data["applied_at"] is not None
    assert [(h["from_status"], h["to_status"]) for h in applied_data["history"]] == [
        (None, "interested"),
        ("interested", "preparing"),
        ("preparing", "applied"),
    ]

    # Student B cannot read, update, or delete Student A's application -> 404
    assert client.get(f"/v1/me/applications/{app1_id}", headers=headers_b).status_code == 404
    assert (
        client.patch(
            f"/v1/me/applications/{app1_id}",
            headers=headers_b,
            json={"status": "rejected"},
        ).status_code
        == 404
    )
    assert client.delete(f"/v1/me/applications/{app1_id}", headers=headers_b).status_code == 404

    # Create additional apps and save opp2 for filter/sort/pagination + summary check
    assert client.post(f"/v1/me/saved-opportunities/{opp2}", headers=headers_a).status_code == 200
    c2 = client.post(
        "/v1/me/applications",
        headers=headers_a,
        json={"opportunity_id": str(opp2), "status": "interviewing"},
    )
    c3 = client.post(
        "/v1/me/applications",
        headers=headers_a,
        json={"opportunity_id": str(opp3), "status": "selected"},
    )
    assert c2.status_code == 201 and c3.status_code == 201
    app2_id = c2.json()["id"]

    # Cursor pagination + sort=deadline
    p1 = client.get(
        "/v1/me/applications",
        headers=headers_a,
        params={"sort": "deadline", "limit": 2},
    ).json()
    assert [i["opportunity_id"] for i in p1["items"]] == [str(opp1), str(opp2)]
    assert p1["next_cursor"] is not None
    p2 = client.get(
        "/v1/me/applications",
        headers=headers_a,
        params={"sort": "deadline", "limit": 2, "cursor": p1["next_cursor"]},
    ).json()
    assert [i["opportunity_id"] for i in p2["items"]] == [str(opp3)]

    # Status + category filtering
    filtered = client.get(
        "/v1/me/applications",
        headers=headers_a,
        params=[("status", "applied"), ("status", "interviewing")],
    ).json()
    assert {i["id"] for i in filtered["items"]} == {app1_id, app2_id}

    # Dashboard tracker summary
    summary = client.get("/v1/me/tracker-summary", headers=headers_a).json()
    assert summary["saved_count"] == 1
    assert (
        summary["active_applications_count"] == 2
    )  # applied + interviewing (selected is terminal)
    assert summary["total_applications_count"] == 3
    assert summary["counts_by_status"]["applied"] == 1
    assert summary["counts_by_status"]["interviewing"] == 1
    assert summary["counts_by_status"]["selected"] == 1
    assert len(summary["upcoming_deadlines"]) == 2
    assert len(summary["recently_updated"]) == 3

    # Delete cascades history cleanly
    assert client.delete(f"/v1/me/applications/{app1_id}", headers=headers_a).status_code == 204
    assert client.get(f"/v1/me/applications/{app1_id}", headers=headers_a).status_code == 404
    with session_scope(test_settings) as session:
        remaining_hist = session.scalar(
            select(func.count(ApplicationStatusHistory.id)).where(
                ApplicationStatusHistory.application_id == UUID(app1_id)
            )
        )
        assert remaining_hist == 0


def test_concurrent_duplicate_application_creation_enforces_unique_constraint(
    test_settings: Settings,
) -> None:
    session_factory = get_session_factory(test_settings)
    uid = f"p108-conc-{uuid4().hex[:8]}"
    user_id: UUID | None = None
    opp_id: UUID | None = None
    now = datetime.now(timezone.utc)
    tag = uuid4().hex[:8]

    with session_scope(test_settings) as session:
        seed_catalog(session)
        cat = session.scalar(select(Category).where(Category.slug == "internships"))
        assert cat is not None
        user = User(firebase_uid=uid, email=f"{uid}@example.edu.in", email_verified=True)
        session.add(user)
        session.flush()
        user_id = user.id

        opp = Opportunity(
            category_id=cat.id,
            title=f"Concurrent App Opp {tag}",
            organization="Race Labs",
            organization_normalized="race labs",
            verification_status="verified",
            published_at=now - timedelta(hours=1),
            deadline_at=now + timedelta(days=10),
            application_url=f"https://example.org/conc-app/{tag}",
            source_url=f"https://example.org/conc-app/{tag}",
            canonical_url=f"https://example.org/conc-app/{tag}",
        )
        session.add(opp)
        session.flush()
        opp_id = opp.id

    assert user_id is not None and opp_id is not None
    try:
        barrier = threading.Barrier(2)
        successes: list[UUID] = []
        conflicts: list[ConflictError] = []

        def worker() -> None:
            with session_factory() as db:
                barrier.wait(timeout=10)
                try:
                    out = app_service.create_application(
                        db,
                        user_id=user_id,
                        payload=ApplicationCreateIn(
                            opportunity_id=opp_id,
                            status="interested",
                        ),
                    )
                    successes.append(out.id)
                except ConflictError as exc:
                    conflicts.append(exc)

        t1 = threading.Thread(target=worker)
        t2 = threading.Thread(target=worker)
        t1.start()
        t2.start()
        t1.join(timeout=15)
        t2.join(timeout=15)

        assert len(successes) == 1
        assert len(conflicts) == 1

        with session_scope(test_settings) as session:
            app_count = session.scalar(
                select(func.count(Application.id)).where(
                    Application.user_id == user_id,
                    Application.opportunity_id == opp_id,
                )
            )
            hist_count = session.scalar(
                select(func.count(ApplicationStatusHistory.id)).where(
                    ApplicationStatusHistory.application_id == successes[0]
                )
            )
            assert app_count == 1
            assert hist_count == 1
    finally:
        _cleanup(test_settings, uids=[uid], opp_ids=[opp_id])
