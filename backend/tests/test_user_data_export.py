"""Integration and security tests for P4-03 User Data Export (GET /v1/me/export)."""

from __future__ import annotations

import logging
from collections.abc import Generator
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from redis import Redis
from sqlalchemy import select

from app.core.config import Settings
from app.core.db import session_scope
from app.core.errors import UnauthorizedError
from app.core.rate_limit import reset_local_rate_limits
from app.core.security import VerifiedFirebaseClaims, get_token_verifier
from app.db.seed import seed_catalog
from app.main import create_app
from app.modules.admin.models import AuditLog
from app.modules.applications.models import Application
from app.modules.catalog.models import Category, Skill
from app.modules.notifications.models import Notification
from app.modules.notifications.repository import insert_notification_idempotent
from app.modules.notifications.service import build_notification_dedupe_key
from app.modules.opportunities import service as opp_service
from app.modules.opportunities.models import Opportunity
from app.modules.opportunities.schemas import (
    OpportunityApproveIn,
    OpportunityCreateIn,
    OpportunitySkillInput,
)
from app.modules.reminders.models import Reminder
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
                    select(AuditLog).where(
                        (AuditLog.actor_user_id == user.id) | (AuditLog.entity_id == user.id)
                    )
                ).all():
                    session.delete(log)
                session.delete(user)


@pytest.fixture()
def env(
    test_settings: Settings,
) -> Generator[tuple[TestClient, _StubTokenVerifier, dict[str, list]], None, None]:
    with session_scope(test_settings) as session:
        seed_catalog(session)

    tracker: dict[str, list] = {"uids": [], "opp_ids": []}
    verifier = _StubTokenVerifier()
    app = create_app(test_settings)
    app.dependency_overrides[get_token_verifier] = lambda: verifier

    redis_client = Redis.from_url(test_settings.redis_url)
    try:
        reset_local_rate_limits()
        for key in redis_client.scan_iter("deadlinex:rl:data_export:*"):
            redis_client.delete(key)
        with TestClient(app) as client:
            yield client, verifier, tracker
    finally:
        for key in redis_client.scan_iter("deadlinex:rl:data_export:*"):
            redis_client.delete(key)
        redis_client.close()
        _cleanup(test_settings, uids=tracker["uids"], opp_ids=tracker["opp_ids"])


def _sync_user(
    client: TestClient,
    verifier: _StubTokenVerifier,
    tracker: dict[str, list],
    settings: Settings,
    *,
    token: str,
    email: str | None = None,
    name: str | None = None,
    admin: bool = False,
) -> tuple[dict, str]:
    tag = uuid4().hex[:10]
    uid = f"p403-uid-{tag}"
    tracker["uids"].append(uid)
    resolved_email = email or f"p403-{tag}@example.edu.in"
    verifier.tokens[token] = _StubEntry(
        claims=VerifiedFirebaseClaims(
            uid=uid,
            email=resolved_email,
            email_verified=True,
            name=name,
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
    return data, uid


def _create_verified_opportunity(
    settings: Settings,
    tracker: dict[str, list],
    *,
    admin_user_id: UUID,
    title: str,
) -> tuple[UUID, UUID, UUID]:
    with session_scope(settings) as session:
        cats = {c.slug: c.id for c in session.scalars(select(Category)).all()}
        skills = {s.slug: s.id for s in session.scalars(select(Skill)).all()}
        python_id = skills["python"]
        cat_id = cats["internships"]
        created, _ = opp_service.create_opportunity_by_admin(
            session,
            admin_user_id=admin_user_id,
            payload=OpportunityCreateIn(
                title=title,
                organization="Export Test Org",
                category_id=cat_id,
                work_mode="remote",
                location="Bengaluru",
                description="Export verification opportunity description.",
                application_url=f"https://example.org/apply/{uuid4().hex[:8]}",
                source_url=f"https://example.org/source/{uuid4().hex[:8]}",
                deadline_at=datetime.now(timezone.utc) + timedelta(days=10),
                skills=[OpportunitySkillInput(skill_id=python_id, is_required=True)],
            ),
        )
        approved, _ = opp_service.approve_opportunity_by_admin(
            session,
            opportunity_id=created.id,
            admin_user_id=admin_user_id,
            payload=OpportunityApproveIn(version=created.version, note="Approved for export test"),
        )
        session.commit()
        tracker["opp_ids"].append(approved.id)
        return approved.id, cat_id, python_id


def _assert_iso8601_with_tz(ts: str) -> None:
    parsed = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    assert parsed.tzinfo is not None


def test_export_requires_authentication_and_rejects_revoked_tokens(
    env: tuple[TestClient, _StubTokenVerifier, dict[str, list]],
    test_settings: Settings,
) -> None:
    client, verifier, tracker = env
    assert client.get("/v1/me/export").status_code == 401

    _sync_user(client, verifier, tracker, test_settings, token="revoked-tok")
    verifier.tokens["revoked-tok"] = _StubEntry(claims=None, revoked=True)
    assert (
        client.get("/v1/me/export", headers={"Authorization": "Bearer revoked-tok"}).status_code
        == 401
    )


def test_export_empty_collections_and_explicit_null_missing_fields(
    env: tuple[TestClient, _StubTokenVerifier, dict[str, list]],
    test_settings: Settings,
) -> None:
    client, verifier, tracker = env
    user_data, fb_uid = _sync_user(
        client,
        verifier,
        tracker,
        test_settings,
        token="empty-tok",
        email="empty-export@example.edu.in",
        name=None,
    )

    resp = client.get("/v1/me/export", headers={"Authorization": "Bearer empty-tok"})
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/json")
    assert resp.headers["cache-control"] == "no-store"
    disposition = resp.headers["content-disposition"]
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    expected_prefix = f'attachment; filename="deadlinex-data-export-{today_str}.json"'
    assert disposition == expected_prefix

    payload = resp.json()
    assert payload["schema_version"] == "1.0.0"
    _assert_iso8601_with_tz(payload["generated_at"])

    assert payload["user"]["id"] == user_data["id"]
    assert payload["user"]["email"] == "empty-export@example.edu.in"
    assert fb_uid not in resp.text
    assert "firebase_uid" not in payload["user"]

    # Missing optional profile & preference values are explicit JSON null
    assert payload["profile"]["full_name"] is None
    assert payload["profile"]["college"] is None
    assert payload["profile"]["degree"] is None
    assert payload["profile"]["branch"] is None
    assert payload["profile"]["current_year"] is None
    assert payload["profile"]["graduation_year"] is None
    assert payload["profile"]["work_mode_pref"] is None
    assert payload["profile"]["onboarding_completed"] is False
    assert payload["profile"]["onboarding_completed_at"] is None
    assert payload["preferences"]["email_digest_day"] is None

    assert payload["skills"] == []
    assert payload["saved_opportunities"] == []
    assert payload["applications"] == []
    assert payload["reminders"] == []
    assert payload["notifications"] == []
    assert payload["reports"] == []


def test_export_full_data_ownership_isolation_privacy_and_non_mutation(
    env: tuple[TestClient, _StubTokenVerifier, dict[str, list]],
    test_settings: Settings,
    caplog: pytest.LogCaptureFixture,
) -> None:
    client, verifier, tracker = env
    caplog.set_level(logging.DEBUG)

    admin, admin_uid = _sync_user(
        client, verifier, tracker, test_settings, token="adm-exp", admin=True
    )
    stu_a, uid_a = _sync_user(
        client,
        verifier,
        tracker,
        test_settings,
        token="stu-a-exp",
        email="ananya.export@college.edu.in",
        name="Ananya Sharma",
    )
    stu_b, uid_b = _sync_user(
        client,
        verifier,
        tracker,
        test_settings,
        token="stu-b-exp",
        email="rohan.secret@college.edu.in",
        name="Rohan Secret",
    )
    user_a_id = UUID(stu_a["id"])
    user_b_id = UUID(stu_b["id"])

    opp_id, cat_id, skill_id = _create_verified_opportunity(
        test_settings, tracker, admin_user_id=UUID(admin["id"]), title="P4-03 Export Role"
    )

    # Populate Student A's profile, skills, settings, save, application+history, reminder,
    # in-app + email notifications, and a report with admin_notes.
    assert (
        client.patch(
            "/v1/me/profile",
            headers={"Authorization": "Bearer stu-a-exp"},
            json={
                "full_name": "Ananya Sharma",
                "college": "IIIT Hyderabad",
                "degree": "btech",
                "branch": "cse",
                "current_year": 3,
                "graduation_year": 2027,
                "interests": ["distributed systems", "ml"],
                "preferred_locations": ["Hyderabad", "Remote"],
                "preferred_category_ids": [str(cat_id)],
                "work_mode_pref": "remote",
            },
        ).status_code
        == 200
    )
    assert (
        client.put(
            "/v1/me/skills",
            headers={"Authorization": "Bearer stu-a-exp"},
            json={"skill_ids": [str(skill_id)]},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            "/v1/me/settings",
            headers={"Authorization": "Bearer stu-a-exp"},
            json={
                "timezone": "Asia/Kolkata",
                "reminder_defaults": [1440, 0],
                "email_digest_day": 3,
                "notification_preferences": [
                    {"type": "deadline_reminder", "channel": "email", "enabled": False}
                ],
            },
        ).status_code
        == 200
    )

    assert (
        client.post(
            f"/v1/me/saved-opportunities/{opp_id}",
            headers={"Authorization": "Bearer stu-a-exp"},
        ).status_code
        == 200
    )
    app_create = client.post(
        "/v1/me/applications",
        headers={"Authorization": "Bearer stu-a-exp"},
        json={
            "opportunity_id": str(opp_id),
            "status": "preparing",
            "notes": "Ananya private prep note",
            "application_url": "https://portal.example.org/ananya-form",
        },
    )
    assert app_create.status_code == 201
    app_id = app_create.json()["id"]
    assert (
        client.patch(
            f"/v1/me/applications/{app_id}",
            headers={"Authorization": "Bearer stu-a-exp"},
            json={"status": "applied", "transition_note": "Submitted resume & GitHub"},
        ).status_code
        == 200
    )

    custom_fire = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    rem_resp = client.post(
        "/v1/me/reminders",
        headers={"Authorization": "Bearer stu-a-exp"},
        json={"opportunity_id": str(opp_id), "fire_at": custom_fire},
    )
    assert rem_resp.status_code == 201

    rep_a = client.post(
        f"/v1/opportunities/{opp_id}/reports",
        headers={"Authorization": "Bearer stu-a-exp"},
        json={
            "reason": "incorrect_deadline",
            "description": "Ananya noticed wrong cutoff hour",
            "evidence_url": "https://official.example.org/ananya-proof",
        },
    )
    assert rep_a.status_code == 201
    rep_a_id = rep_a.json()["id"]

    # Populate Student B on the SAME opportunity with separate private notes & report
    assert (
        client.post(
            f"/v1/me/saved-opportunities/{opp_id}",
            headers={"Authorization": "Bearer stu-b-exp"},
        ).status_code
        == 200
    )
    app_b = client.post(
        "/v1/me/applications",
        headers={"Authorization": "Bearer stu-b-exp"},
        json={"opportunity_id": str(opp_id), "status": "interested", "notes": "Rohan secret note"},
    )
    assert app_b.status_code == 201
    rep_b = client.post(
        f"/v1/opportunities/{opp_id}/reports",
        headers={"Authorization": "Bearer stu-b-exp"},
        json={
            "reason": "broken_application_link",
            "description": "Rohan broken link report",
            "evidence_url": "https://rohan-private.example.org/img",
        },
    )
    assert rep_b.status_code == 201

    # Admin writes private moderation admin_notes onto Student A's report
    assert (
        client.patch(
            f"/v1/admin/reports/{rep_a_id}/status",
            headers={"Authorization": "Bearer adm-exp"},
            json={"status": "under_review", "admin_notes": "PRIVATE_MODERATOR_NOTE_DO_NOT_EXPORT"},
        ).status_code
        == 200
    )

    # Seed one in-app notification + one email diagnostic notification directly for Student A
    now = datetime.now(timezone.utc)
    with session_scope(test_settings) as session:
        insert_notification_idempotent(
            session,
            user_id=user_a_id,
            notif_type="deadline_reminder",
            title="Upcoming deadline alert",
            body="Your P4-03 Export Role closes soon.",
            data={"opportunity_id": str(opp_id)},
            channel="in_app",
            status="sent",
            dedupe_key=build_notification_dedupe_key("p403-inapp", user_a_id, opp_id),
            scheduled_for=now,
            sent_at=now,
            now=now,
        )
        insert_notification_idempotent(
            session,
            user_id=user_a_id,
            notif_type="deadline_reminder",
            title="Email delivery diagnostic",
            body="Internal SMTP body",
            data={"opportunity_id": str(opp_id)},
            channel="email",
            status="failed",
            dedupe_key=build_notification_dedupe_key("p403-email", user_a_id, opp_id),
            scheduled_for=now,
            sent_at=None,
            now=now,
            last_error="SECRET_SMTP_DIAGNOSTIC_TRACE",
        )
        session.commit()

        app_before = session.get(Application, UUID(app_id))
        assert app_before is not None
        app_state_before = (app_before.status, app_before.updated_at)
        rem_before = [
            (r.id, r.status, r.fire_at, r.updated_at)
            for r in session.scalars(
                select(Reminder).where(Reminder.user_id == user_a_id).order_by(Reminder.id)
            ).all()
        ]
        notif_before = [
            (n.id, n.status, n.read_at, n.updated_at)
            for n in session.scalars(
                select(Notification)
                .where(Notification.user_id == user_a_id)
                .order_by(Notification.id)
            ).all()
        ]

    # Attempt query-param spoofing (?user_id=<student_b>) -> must STILL export strictly Student A
    caplog.clear()
    export_resp = client.get(
        "/v1/me/export",
        headers={"Authorization": "Bearer stu-a-exp"},
        params={"user_id": str(user_b_id)},
    )
    assert export_resp.status_code == 200
    raw_text = export_resp.text
    doc = export_resp.json()

    # Check top-level fields & timestamps
    assert doc["schema_version"] == "1.0.0"
    _assert_iso8601_with_tz(doc["generated_at"])
    assert doc["user"]["id"] == str(user_a_id)
    assert doc["user"]["email"] == "ananya.export@college.edu.in"

    # Profile & preferences
    assert doc["profile"]["college"] == "IIIT Hyderabad"
    assert doc["profile"]["preferred_categories"][0]["slug"] == "internships"
    assert doc["preferences"]["timezone"] == "Asia/Kolkata"
    assert doc["preferences"]["reminder_defaults"] == [1440, 0]
    assert doc["preferences"]["email_digest_day"] == 3
    email_pref = next(
        p
        for p in doc["preferences"]["notification_preferences"]
        if p["type"] == "deadline_reminder" and p["channel"] == "email"
    )
    assert email_pref["enabled"] is False

    # Skills
    assert len(doc["skills"]) == 1
    assert doc["skills"][0]["slug"] == "python"
    _assert_iso8601_with_tz(doc["skills"][0]["added_at"])

    # Saved opportunities & opportunity ref
    assert len(doc["saved_opportunities"]) == 1
    saved_entry = doc["saved_opportunities"][0]
    assert saved_entry["opportunity_id"] == str(opp_id)
    assert saved_entry["opportunity"]["title"] == "P4-03 Export Role"
    assert saved_entry["opportunity"]["category"]["slug"] == "internships"
    assert "confidence_score" not in saved_entry["opportunity"]

    # Applications + status history
    assert len(doc["applications"]) == 1
    app_entry = doc["applications"][0]
    assert app_entry["status"] == "applied"
    assert app_entry["notes"] == "Ananya private prep note"
    assert [h["to_status"] for h in app_entry["status_history"]] == ["preparing", "applied"]
    assert "actor_user_id" not in app_entry["status_history"][0]

    # Reminders
    assert len(doc["reminders"]) >= 1
    assert all("dedupe_key" not in r for r in doc["reminders"])

    # In-app notifications ONLY (no email internal diagnostics)
    assert len(doc["notifications"]) == 1
    assert doc["notifications"][0]["channel"] == "in_app"
    assert doc["notifications"][0]["title"] == "Upcoming deadline alert"
    assert "SECRET_SMTP_DIAGNOSTIC_TRACE" not in raw_text
    assert "last_error" not in doc["notifications"][0]

    # Reports strictly scoped to Student A, no admin_notes & no Student B PII
    assert len(doc["reports"]) == 1
    rep_entry = doc["reports"][0]
    assert rep_entry["id"] == rep_a_id
    assert rep_entry["description"] == "Ananya noticed wrong cutoff hour"
    assert rep_entry["evidence_url"] == "https://official.example.org/ananya-proof"
    assert "admin_notes" not in rep_entry

    # Global secrecy & cross-user isolation invariants
    for forbidden in (
        uid_a,
        uid_b,
        admin_uid,
        str(user_b_id),
        "rohan.secret@college.edu.in",
        "Rohan Secret",
        "Rohan secret note",
        "Rohan broken link report",
        "rohan-private.example.org",
        "PRIVATE_MODERATOR_NOTE_DO_NOT_EXPORT",
    ):
        assert forbidden not in raw_text

    # No exported personal data written to application logs
    joined_logs = "\n".join(rec.getMessage() for rec in caplog.records)
    for sensitive in (
        "Ananya Sharma",
        "ananya.export@college.edu.in",
        "IIIT Hyderabad",
        "Ananya private prep note",
        "Ananya noticed wrong cutoff hour",
    ):
        assert sensitive not in joined_logs

    # Database state remains completely unmutated & minimal PII-free audit entry exists
    with session_scope(test_settings) as session:
        app_after = session.get(Application, UUID(app_id))
        assert app_after is not None
        assert (app_after.status, app_after.updated_at) == app_state_before

        rem_after = [
            (r.id, r.status, r.fire_at, r.updated_at)
            for r in session.scalars(
                select(Reminder).where(Reminder.user_id == user_a_id).order_by(Reminder.id)
            ).all()
        ]
        assert rem_after == rem_before

        notif_after = [
            (n.id, n.status, n.read_at, n.updated_at)
            for n in session.scalars(
                select(Notification)
                .where(Notification.user_id == user_a_id)
                .order_by(Notification.id)
            ).all()
        ]
        assert notif_after == notif_before

        audit = session.scalar(
            select(AuditLog).where(
                AuditLog.actor_user_id == user_a_id,
                AuditLog.entity_type == "user",
                AuditLog.entity_id == user_a_id,
                AuditLog.action == "user.data_exported",
            )
        )
        assert audit is not None
        assert audit.after == {"schema_version": "1.0.0"}
        audit_text = f"{audit.before} {audit.after}"
        assert "ananya.export@college.edu.in" not in audit_text
        assert "IIIT Hyderabad" not in audit_text


def test_export_rate_limit_enforced(test_settings: Settings) -> None:
    reset_local_rate_limits()
    strict_settings = test_settings.model_copy(
        update={
            "app_env": "test",
            "rate_limit_data_export_max_requests": 2,
            "rate_limit_data_export_window_seconds": 3600,
        }
    )
    verifier = _StubTokenVerifier()
    app = create_app(strict_settings)
    app.dependency_overrides[get_token_verifier] = lambda: verifier

    tracker: dict[str, list] = {"uids": [], "opp_ids": []}
    redis_client = Redis.from_url(strict_settings.redis_url)
    try:
        for key in redis_client.scan_iter("deadlinex:rl:data_export:*"):
            redis_client.delete(key)

        with TestClient(app) as client:
            _sync_user(client, verifier, tracker, strict_settings, token="rl-exp-tok")
            assert (
                client.get(
                    "/v1/me/export", headers={"Authorization": "Bearer rl-exp-tok"}
                ).status_code
                == 200
            )
            assert (
                client.get(
                    "/v1/me/export", headers={"Authorization": "Bearer rl-exp-tok"}
                ).status_code
                == 200
            )
            limited = client.get("/v1/me/export", headers={"Authorization": "Bearer rl-exp-tok"})
            assert limited.status_code == 429
            assert "retry-after" in {k.lower() for k in limited.headers.keys()}
    finally:
        for key in redis_client.scan_iter("deadlinex:rl:data_export:*"):
            redis_client.delete(key)
        redis_client.close()
        _cleanup(strict_settings, uids=tracker["uids"], opp_ids=tracker["opp_ids"])
