"""Integration and security tests for P4-02 Admin Audit Logs and Analytics Overview."""

from __future__ import annotations

from collections.abc import Generator
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.db import session_scope
from app.core.errors import UnauthorizedError
from app.core.security import VerifiedFirebaseClaims, get_token_verifier
from app.db.seed import seed_catalog
from app.main import create_app
from app.modules.admin.analytics import get_analytics_overview
from app.modules.admin.models import AuditLog
from app.modules.admin.repository import create_audit_log
from app.modules.applications.models import Application
from app.modules.catalog.models import Category, Skill
from app.modules.notifications.models import Notification
from app.modules.opportunities import service as opp_service
from app.modules.opportunities.models import Opportunity, OpportunityReport
from app.modules.opportunities.schemas import OpportunityApproveIn, OpportunityCreateIn
from app.modules.reminders.models import Reminder
from app.modules.saved.models import SavedOpportunity
from app.modules.sources.models import OpportunitySource, OpportunitySourceRun
from app.modules.users.models import User
from app.modules.users.repository import set_role


@dataclass(frozen=True, slots=True)
class _StubEntry:
    claims: VerifiedFirebaseClaims | None = None
    revoked: bool = False


class _StubTokenVerifier:
    def __init__(self) -> None:
        self.tokens: dict[str, _StubEntry] = {}

    def verify_id_token(
        self, id_token: str, *, check_revoked: bool = False
    ) -> VerifiedFirebaseClaims:
        entry = self.tokens.get(id_token)
        if entry is None:
            raise UnauthorizedError("Invalid authentication token", code="invalid_token")
        if check_revoked and entry.revoked:
            raise UnauthorizedError("Invalid authentication token", code="invalid_token")
        assert entry.claims is not None
        return entry.claims


def _cleanup(
    settings: Settings,
    *,
    uids: list[str],
    opp_ids: list[UUID],
    source_ids: list[UUID],
    audit_ids: list[UUID],
) -> None:
    with session_scope(settings) as session:
        if audit_ids:
            session.execute(delete(AuditLog).where(AuditLog.id.in_(audit_ids)))
        if source_ids:
            session.execute(delete(OpportunitySource).where(OpportunitySource.id.in_(source_ids)))
        if opp_ids:
            for opp in session.scalars(
                select(Opportunity).where(Opportunity.id.in_(opp_ids))
            ).all():
                session.delete(opp)
        if uids:
            for user in session.scalars(select(User).where(User.firebase_uid.in_(uids))).all():
                session.execute(
                    delete(AuditLog).where(
                        (AuditLog.actor_user_id == user.id) | (AuditLog.entity_id == user.id)
                    )
                )
                session.delete(user)


@pytest.fixture()
def env(
    test_settings: Settings,
) -> Generator[tuple[TestClient, _StubTokenVerifier, dict[str, list]], None, None]:
    with session_scope(test_settings) as session:
        seed_catalog(session)

    tracker: dict[str, list] = {"uids": [], "opp_ids": [], "source_ids": [], "audit_ids": []}
    verifier = _StubTokenVerifier()
    app = create_app(test_settings)
    app.dependency_overrides[get_token_verifier] = lambda: verifier

    try:
        with TestClient(app) as client:
            yield client, verifier, tracker
    finally:
        _cleanup(
            test_settings,
            uids=tracker["uids"],
            opp_ids=tracker["opp_ids"],
            source_ids=tracker["source_ids"],
            audit_ids=tracker["audit_ids"],
        )


def _sync_user(
    client: TestClient,
    verifier: _StubTokenVerifier,
    tracker: dict[str, list],
    settings: Settings,
    *,
    token: str,
    email_verified: bool = True,
    admin: bool = False,
    email_prefix: str = "p402",
) -> dict:
    tag = uuid4().hex[:10]
    uid = f"p402-uid-{tag}"
    tracker["uids"].append(uid)
    verifier.tokens[token] = _StubEntry(
        claims=VerifiedFirebaseClaims(
            uid=uid,
            email=f"{email_prefix}-{tag}@college.edu.in",
            email_verified=email_verified,
            name="Admin Mod" if admin else "Student User",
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


def test_audit_and_analytics_require_admin_and_audit_is_immutable(
    env: tuple[TestClient, _StubTokenVerifier, dict[str, list]],
    test_settings: Settings,
) -> None:
    client, verifier, tracker = env
    _sync_user(client, verifier, tracker, test_settings, token="stu-402")
    admin = _sync_user(client, verifier, tracker, test_settings, token="adm-402", admin=True)

    dummy_id = str(uuid4())
    for url in (
        "/v1/admin/audit-logs",
        f"/v1/admin/audit-logs/{dummy_id}",
        "/v1/admin/analytics/overview",
    ):
        assert client.get(url).status_code == 401
        assert client.get(url, headers={"Authorization": "Bearer stu-402"}).status_code == 403

    assert (
        client.get("/v1/admin/audit-logs", headers={"Authorization": "Bearer adm-402"}).status_code
        == 200
    )
    assert (
        client.get(
            "/v1/admin/analytics/overview", headers={"Authorization": "Bearer adm-402"}
        ).status_code
        == 200
    )

    # Audit log mutations/deletions are disallowed via API
    with session_scope(test_settings) as session:
        row = create_audit_log(
            session,
            actor_user_id=UUID(admin["id"]),
            action="test.immutable_probe",
            entity_type="opportunity",
            entity_id=UUID(dummy_id),
        )
        session.commit()
        tracker["audit_ids"].append(row.id)
        row_id = str(row.id)

    for method in ("POST", "PATCH", "PUT", "DELETE"):
        assert (
            client.request(
                method,
                f"/v1/admin/audit-logs/{row_id}",
                headers={"Authorization": "Bearer adm-402"},
            ).status_code
            == 405
        )
    assert (
        client.post("/v1/admin/audit-logs", headers={"Authorization": "Bearer adm-402"}).status_code
        == 405
    )


def test_audit_log_filters_pagination_date_validation_and_redaction(
    env: tuple[TestClient, _StubTokenVerifier, dict[str, list]],
    test_settings: Settings,
) -> None:
    client, verifier, tracker = env
    admin = _sync_user(
        client,
        verifier,
        tracker,
        test_settings,
        token="adm-red",
        admin=True,
        email_prefix="superadmin",
    )
    admin_id = UUID(admin["id"])
    target_entity_a = uuid4()
    target_entity_b = uuid4()
    now = datetime.now(timezone.utc)

    with session_scope(test_settings) as session:
        secret_row = create_audit_log(
            session,
            actor_user_id=admin_id,
            action="test.secret_redaction_case",
            entity_type="opportunity_source",
            entity_id=target_entity_a,
            before={
                "password": "my-db-password",
                "firebase_uid": "raw-fb-uid-123",
                "nested": {"api_key": "sk_live_secret_value", "title": "Safe Source Title"},
                "note": "Authorization: Bearer super_secret_bearer_tok",
                "url": "https://user:topsecretpass@feed.example.org/rss.xml",
            },
            after={
                "reporter_email": "student.private@iitb.ac.in",
                "config": {"token": "tok_999", "interval": 360},
            },
            ip="203.0.113.45",
            user_agent="PrivateInvestigatorAgent/2.0",
        )
        secret_row.created_at = now - timedelta(days=1)

        older_row = create_audit_log(
            session,
            actor_user_id=None,
            action="account_deleted",
            entity_type="user",
            entity_id=target_entity_b,
            before=None,
            after={"deletion_mode": "immediate_hard_delete"},
            ip="198.51.100.7",
            user_agent="DeletedUA/1.0",
        )
        older_row.created_at = now - timedelta(days=10)
        session.commit()
        tracker["audit_ids"].extend([secret_row.id, older_row.id])
        secret_id = secret_row.id

    # Invalid date ranges rejected cleanly (422)
    assert (
        client.get(
            "/v1/admin/audit-logs",
            headers={"Authorization": "Bearer adm-red"},
            params={"date_from": "not-a-date"},
        ).status_code
        == 422
    )
    assert (
        client.get(
            "/v1/admin/audit-logs",
            headers={"Authorization": "Bearer adm-red"},
            params={"date_from": "2026-12-10", "date_to": "2026-12-01"},
        ).status_code
        == 422
    )

    # Filter by action, actor, entity_type, entity_id, and window
    filtered = client.get(
        "/v1/admin/audit-logs",
        headers={"Authorization": "Bearer adm-red"},
        params={
            "action": "test.secret_redaction_case",
            "actor_user_id": str(admin_id),
            "entity_type": "opportunity_source",
            "entity_id": str(target_entity_a),
            "date_from": (now - timedelta(days=2)).strftime("%Y-%m-%d"),
            "date_to": now.strftime("%Y-%m-%d"),
            "sort": "oldest",
            "limit": 10,
            "offset": 0,
        },
    )
    assert filtered.status_code == 200
    body = filtered.json()
    assert body["total"] == 1
    assert len(body["items"]) == 1
    item = body["items"][0]
    assert item["id"] == str(secret_id)
    assert item["actor_label"].startswith("su***@college.edu.in")
    assert admin["email"] not in filtered.text

    # Pagination check with limit=1
    page_res = client.get(
        "/v1/admin/audit-logs",
        headers={"Authorization": "Bearer adm-red"},
        params={"q": "account_deleted", "limit": 1, "offset": 0},
    )
    assert page_res.status_code == 200
    assert page_res.json()["total"] >= 1
    assert len(page_res.json()["items"]) == 1
    assert page_res.json()["items"][0]["actor_label"] == "System / Deleted account"

    # Detail view enforces strict redaction and drops raw IP & user agent
    detail = client.get(
        f"/v1/admin/audit-logs/{secret_id}", headers={"Authorization": "Bearer adm-red"}
    )
    assert detail.status_code == 200
    detail_json = detail.json()
    assert "ip" not in detail_json
    assert "user_agent" not in detail_json
    assert detail_json["before"]["password"] == "[REDACTED]"
    assert detail_json["before"]["firebase_uid"] == "[REDACTED]"
    assert detail_json["before"]["nested"]["api_key"] == "[REDACTED]"
    assert detail_json["before"]["nested"]["title"] == "Safe Source Title"
    assert detail_json["after"]["reporter_email"] == "[REDACTED]"
    assert detail_json["after"]["config"]["token"] == "[REDACTED]"
    assert detail_json["after"]["config"]["interval"] == 360

    for forbidden in (
        "my-db-password",
        "raw-fb-uid-123",
        "sk_live_secret_value",
        "super_secret_bearer_tok",
        "topsecretpass",
        "student.private@iitb.ac.in",
        "tok_999",
        "203.0.113.45",
        "PrivateInvestigatorAgent",
    ):
        assert forbidden not in detail.text
        assert forbidden not in filtered.text


def test_analytics_empty_database_returns_clean_zeroes(db_session: Session) -> None:
    """Verify SQL aggregates handle completely empty tables inside an isolated rollback tx."""
    db_session.execute(delete(AuditLog))
    db_session.execute(delete(OpportunityReport))
    db_session.execute(delete(Reminder))
    db_session.execute(delete(Notification))
    db_session.execute(delete(Application))
    db_session.execute(delete(SavedOpportunity))
    db_session.execute(delete(Opportunity))
    db_session.execute(delete(OpportunitySourceRun))
    db_session.execute(delete(OpportunitySource))
    db_session.execute(delete(User))
    db_session.execute(delete(Category))
    db_session.execute(delete(Skill))
    db_session.flush()

    overview = get_analytics_overview(db_session)
    assert overview.users.total_users == 0
    assert overview.users.verified_users == 0
    assert overview.users.onboarded_users == 0
    assert overview.opportunities.total_opportunities == 0
    assert overview.opportunities.active_opportunities == 0
    assert overview.opportunities.expired_opportunities == 0
    assert overview.opportunities.by_category == []
    assert overview.engagement.total_saved_opportunities == 0
    assert overview.engagement.total_applications == 0
    assert overview.moderation.open_reports_count == 0
    assert overview.moderation.open_scam_reports_count == 0
    assert overview.ingestion.total_sources == 0
    assert overview.ingestion.failing_sources == 0
    assert overview.activity_in_window.new_users == 0
    assert overview.activity_in_window.registration_trend == []


def test_analytics_aggregates_match_seeded_data_and_date_window(
    env: tuple[TestClient, _StubTokenVerifier, dict[str, list]],
    test_settings: Settings,
) -> None:
    client, verifier, tracker = env
    admin = _sync_user(client, verifier, tracker, test_settings, token="adm-ana", admin=True)
    stu_onb = _sync_user(
        client, verifier, tracker, test_settings, token="stu-ana-1", email_verified=True
    )
    _sync_user(client, verifier, tracker, test_settings, token="stu-ana-2", email_verified=False)
    admin_id = UUID(admin["id"])

    # Complete onboarding for stu_onb
    assert (
        client.patch(
            "/v1/me/profile",
            headers={"Authorization": "Bearer stu-ana-1"},
            json={
                "full_name": "Analytics Student",
                "college": "IIT Roorkee",
                "degree": "btech",
                "branch": "ece",
                "current_year": 4,
                "graduation_year": 2027,
            },
        ).status_code
        == 200
    )

    now = datetime.now(timezone.utc)
    with session_scope(test_settings) as session:
        cats = {c.slug: c.id for c in session.scalars(select(Category)).all()}
        created_pending, _ = opp_service.create_opportunity_by_admin(
            session,
            admin_user_id=admin_id,
            payload=OpportunityCreateIn(
                title="Analytics Pending Role",
                organization="Org P",
                category_id=cats["internships"],
                application_url="https://example.org/p402-pending",
                deadline_at=now + timedelta(days=5),
            ),
        )
        created_verified, _ = opp_service.create_opportunity_by_admin(
            session,
            admin_user_id=admin_id,
            payload=OpportunityCreateIn(
                title="Analytics Verified Hackathon",
                organization="Org V",
                category_id=cats["hackathons"],
                application_url="https://example.org/p402-verified",
                deadline_at=now + timedelta(days=8),
            ),
        )
        opp_service.approve_opportunity_by_admin(
            session,
            opportunity_id=created_verified.id,
            admin_user_id=admin_id,
            payload=OpportunityApproveIn(version=created_verified.version, note="Ok"),
        )
        tracker["opp_ids"].extend([created_pending.id, created_verified.id])

        src = OpportunitySource(
            name=f"AnalyticsFailingSrc-{uuid4().hex[:6]}",
            base_url="https://example.org/analytics-src.xml",
            source_type="rss",
            connector_key="rss_generic",
            enabled=False,
            consecutive_failures=3,
            last_failure_at=now,
        )
        session.add(src)
        session.flush()
        tracker["source_ids"].append(src.id)

        run_fail = OpportunitySourceRun(
            source_id=src.id,
            started_at=now - timedelta(hours=1),
            finished_at=now,
            status="failed",
            error_message="Connection timeout",
        )
        session.add(run_fail)
        session.commit()
        verified_opp_id = created_verified.id
        src_name = src.name

    assert (
        client.post(
            f"/v1/me/saved-opportunities/{verified_opp_id}",
            headers={"Authorization": "Bearer stu-ana-1"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/v1/me/applications",
            headers={"Authorization": "Bearer stu-ana-1"},
            json={"opportunity_id": str(verified_opp_id), "status": "applied"},
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/v1/opportunities/{verified_opp_id}/reports",
            headers={"Authorization": "Bearer stu-ana-1"},
            json={"reason": "incorrect_deadline"},
        ).status_code
        == 201
    )

    today = now.strftime("%Y-%m-%d")
    res = client.get(
        "/v1/admin/analytics/overview",
        headers={"Authorization": "Bearer adm-ana"},
        params={"date_from": today, "date_to": today},
    )
    assert res.status_code == 200
    data = res.json()

    assert data["users"]["total_users"] >= 3
    assert data["users"]["verified_users"] >= 2
    assert data["users"]["onboarded_users"] >= 1
    assert data["opportunities"]["total_opportunities"] >= 2
    assert data["opportunities"]["active_opportunities"] >= 1
    cat_map = {c["slug"]: c["count"] for c in data["opportunities"]["by_category"]}
    assert cat_map["hackathons"] >= 1
    assert cat_map["internships"] >= 1

    app_map = {b["key"]: b["count"] for b in data["engagement"]["applications_by_status"]}
    assert app_map["applied"] >= 1
    assert data["engagement"]["total_saved_opportunities"] >= 1
    assert data["moderation"]["open_reports_count"] >= 1
    assert data["ingestion"]["failing_sources"] >= 1
    run_map = {b["key"]: b["count"] for b in data["ingestion"]["runs_in_window_by_status"]}
    assert run_map["failed"] >= 1
    assert any(s["name"] == src_name for s in data["ingestion"]["sources"])

    # In-window counts match today's inserts; private student email never leaks
    assert data["activity_in_window"]["new_users"] >= 3
    assert data["activity_in_window"]["new_reports"] >= 1
    assert any(
        pt["date"] == today and pt["count"] >= 3
        for pt in data["activity_in_window"]["registration_trend"]
    )
    assert stu_onb["email"] not in res.text

    # Future single date_from rejected cleanly (422)
    future_day = (now + timedelta(days=5)).strftime("%Y-%m-%d")
    assert (
        client.get(
            "/v1/admin/analytics/overview",
            headers={"Authorization": "Bearer adm-ana"},
            params={"date_from": future_day},
        ).status_code
        == 422
    )

    # Scam-reported opportunity must immediately drop out of active_opportunities
    before_active = data["opportunities"]["active_opportunities"]
    assert (
        client.post(
            f"/v1/opportunities/{verified_opp_id}/reports",
            headers={"Authorization": "Bearer stu-ana-1"},
            json={"reason": "fake_or_scam", "description": "Testing scam exclusion"},
        ).status_code
        == 201
    )
    after_res = client.get(
        "/v1/admin/analytics/overview",
        headers={"Authorization": "Bearer adm-ana"},
        params={"date_from": today, "date_to": today},
    )
    assert after_res.status_code == 200
    assert after_res.json()["opportunities"]["active_opportunities"] == before_active - 1
