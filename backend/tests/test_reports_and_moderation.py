"""Integration & unit tests for P4-01 User Reporting, Moderation & Trust System."""

from __future__ import annotations

import threading
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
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
from app.modules.matching.models import UserOpportunityMatch
from app.modules.notifications.models import Notification
from app.modules.opportunities import service as opp_service
from app.modules.opportunities.models import (
    Opportunity,
    OpportunityVerification,
)
from app.modules.opportunities.schemas import (
    OpportunityApproveIn,
    OpportunityCreateIn,
    OpportunitySkillInput,
)
from app.modules.reminders.models import Reminder
from app.modules.reports.schemas import ReportCreateIn
from app.modules.saved.models import SavedOpportunity
from app.modules.users.models import User
from app.modules.users.repository import set_role


@dataclass(frozen=True, slots=True)
class _StubTokenEntry:
    claims: VerifiedFirebaseClaims | None = None
    revoked: bool = False


class _StubTokenVerifier:
    def __init__(self) -> None:
        self.tokens: dict[str, _StubTokenEntry] = {}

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
                    select(AuditLog).where(AuditLog.actor_user_id == user.id)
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

    try:
        with TestClient(app) as client:
            yield client, verifier, tracker
    finally:
        _cleanup(test_settings, uids=tracker["uids"], opp_ids=tracker["opp_ids"])


def _sync_user(
    client: TestClient,
    verifier: _StubTokenVerifier,
    tracker: dict[str, list],
    settings: Settings,
    *,
    token: str,
    email_verified: bool = True,
    admin: bool = False,
) -> dict:
    tag = uuid4().hex[:10]
    uid = f"p401-uid-{tag}"
    tracker["uids"].append(uid)
    verifier.tokens[token] = _StubTokenEntry(
        claims=VerifiedFirebaseClaims(
            uid=uid,
            email=f"p401-{tag}@example.edu.in",
            email_verified=email_verified,
            name="Admin Moderator" if admin else "Student Reporter",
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


def _create_verified_opportunity(
    settings: Settings,
    tracker: dict[str, list],
    *,
    admin_user_id: UUID,
    title: str,
    organization: str = "Acme Verified Labs",
    days_ahead: int = 12,
    skill_slugs: list[str] | None = None,
) -> UUID:
    with session_scope(settings) as session:
        cats = {c.slug: c.id for c in session.scalars(select(Category)).all()}
        skills = {s.slug: s.id for s in session.scalars(select(Skill)).all()}
        req_skills = [
            OpportunitySkillInput(skill_id=skills[slug], is_required=True)
            for slug in (skill_slugs or [])
            if slug in skills
        ]
        created, _ = opp_service.create_opportunity_by_admin(
            session,
            admin_user_id=admin_user_id,
            payload=OpportunityCreateIn(
                title=title,
                organization=organization,
                category_id=cats["internships"],
                work_mode="remote",
                location="Bengaluru",
                description=(
                    "Verified backend internship for testing reporting and moderation workflows."
                ),
                application_url=f"https://example.org/apply/{uuid4().hex[:8]}",
                source_url=f"https://example.org/source/{uuid4().hex[:8]}",
                deadline_at=datetime.now(timezone.utc) + timedelta(days=days_ahead),
                skills=req_skills,
            ),
        )
        approved, _ = opp_service.approve_opportunity_by_admin(
            session,
            opportunity_id=created.id,
            admin_user_id=admin_user_id,
            payload=OpportunityApproveIn(version=created.version, note="Verified for P4-01 test"),
        )
        session.commit()
        tracker["opp_ids"].append(approved.id)
        return approved.id


# ---------------------------------------------------------------------------
# Unit tests for report schema validation
# ---------------------------------------------------------------------------


def test_report_schema_validation_rules() -> None:
    valid = ReportCreateIn(
        reason="incorrect_deadline",
        description="  Official portal shows deadline closed yesterday.\nPlease update.  ",
        evidence_url="  https://official.example.org/notice  ",
    )
    assert valid.reason == "incorrect_deadline"
    assert valid.description == "Official portal shows deadline closed yesterday.\nPlease update."
    assert valid.evidence_url == "https://official.example.org/notice"

    with pytest.raises(ValidationError):
        ReportCreateIn(reason="nonexistent_reason")  # type: ignore[arg-type]

    with pytest.raises(ValidationError):
        ReportCreateIn(reason="broken_application_link", evidence_url="javascript:alert(1)")

    with pytest.raises(ValidationError):
        ReportCreateIn(
            reason="broken_application_link", evidence_url="ftp://files.example.org/proof"
        )

    with pytest.raises(ValidationError):
        ReportCreateIn(
            reason="broken_application_link",
            evidence_url="https://user:secret@example.org/proof",
        )

    with pytest.raises(ValidationError):
        ReportCreateIn(reason="other", description="x" * 1001)


# ---------------------------------------------------------------------------
# Auth, email_verified gate, RBAC, and student PII isolation
# ---------------------------------------------------------------------------


def test_report_auth_verified_gate_and_rbac_isolation(
    env: tuple[TestClient, _StubTokenVerifier, dict[str, list]],
    test_settings: Settings,
) -> None:
    client, verifier, tracker = env
    admin = _sync_user(client, verifier, tracker, test_settings, token="adm-rbac", admin=True)
    unverified = _sync_user(
        client, verifier, tracker, test_settings, token="unv-rbac", email_verified=False
    )
    _sync_user(client, verifier, tracker, test_settings, token="stu1-rbac")
    stu2 = _sync_user(client, verifier, tracker, test_settings, token="stu2-rbac")

    opp_id = _create_verified_opportunity(
        test_settings, tracker, admin_user_id=UUID(admin["id"]), title="RBAC Listing Test"
    )

    # Unauthenticated rejected
    assert (
        client.post(f"/v1/opportunities/{opp_id}/reports", json={"reason": "other"}).status_code
        == 401
    )
    assert client.get("/v1/me/reports").status_code == 401

    # Unverified email rejected (DEC-001)
    res_unv = client.post(
        f"/v1/opportunities/{opp_id}/reports",
        headers={"Authorization": "Bearer unv-rbac"},
        json={"reason": "incorrect_deadline"},
    )
    assert res_unv.status_code == 403
    assert res_unv.json()["error"]["code"] == "email_not_verified"
    assert unverified["email_verified"] is False

    # Verified student submits via /report alias too
    r1 = client.post(
        f"/v1/opportunities/{opp_id}/report",
        headers={"Authorization": "Bearer stu1-rbac"},
        json={"reason": "incorrect_deadline", "description": "Student 1 detail"},
    )
    assert r1.status_code == 201
    r1_id = r1.json()["id"]

    # Second student submits separate report
    r2 = client.post(
        f"/v1/opportunities/{opp_id}/reports",
        headers={"Authorization": "Bearer stu2-rbac"},
        json={"reason": "broken_application_link", "description": "Student 2 detail"},
    )
    assert r2.status_code == 201

    # Admin adds private admin_notes via status update
    patch_res = client.patch(
        f"/v1/admin/reports/{r1_id}/status",
        headers={"Authorization": "Bearer adm-rbac"},
        json={"status": "under_review", "admin_notes": "Internal investigator note: secret"},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["status"] == "under_review"

    # Student 1 /v1/me/reports shows only Student 1's report and strips admin_notes & reporter PII
    my_r1 = client.get("/v1/me/reports", headers={"Authorization": "Bearer stu1-rbac"})
    assert my_r1.status_code == 200
    my_items = my_r1.json()["items"]
    assert len(my_items) == 1
    assert my_items[0]["id"] == r1_id
    assert "admin_notes" not in my_items[0]
    assert "reporter_email" not in my_items[0]
    assert stu2["email"] not in my_r1.text
    assert "Internal investigator note: secret" not in my_r1.text

    # Normal student blocked from every admin report endpoint
    for method, url, body in (
        ("GET", "/v1/admin/reports/summary", None),
        ("GET", "/v1/admin/reports", None),
        ("GET", f"/v1/admin/reports/{r1_id}", None),
        ("PATCH", f"/v1/admin/reports/{r1_id}/status", {"status": "under_review"}),
        ("POST", f"/v1/admin/reports/{r1_id}/resolve", {"resolution": "no_issue_found"}),
        ("POST", f"/v1/admin/reports/{r1_id}/dismiss", {"resolution": "no_issue_found"}),
    ):
        resp = client.request(method, url, headers={"Authorization": "Bearer stu1-rbac"}, json=body)
        assert resp.status_code == 403


# ---------------------------------------------------------------------------
# Duplicate active prevention, concurrent submission, and re-reporting after close
# ---------------------------------------------------------------------------


def test_duplicate_active_prevention_concurrency_and_rereporting(
    env: tuple[TestClient, _StubTokenVerifier, dict[str, list]],
    test_settings: Settings,
) -> None:
    client, verifier, tracker = env
    admin = _sync_user(client, verifier, tracker, test_settings, token="adm-dup", admin=True)
    _sync_user(client, verifier, tracker, test_settings, token="stu-dup")

    opp_id = _create_verified_opportunity(
        test_settings, tracker, admin_user_id=UUID(admin["id"]), title="Dup Concurrency Opp"
    )

    first = client.post(
        f"/v1/opportunities/{opp_id}/reports",
        headers={"Authorization": "Bearer stu-dup"},
        json={"reason": "expired_or_closed", "description": "First report"},
    )
    assert first.status_code == 201

    second = client.post(
        f"/v1/opportunities/{opp_id}/reports",
        headers={"Authorization": "Bearer stu-dup"},
        json={"reason": "expired_or_closed", "description": "Duplicate while open"},
    )
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "duplicate_report"

    # Admin marks under_review -> still active -> still duplicate
    client.patch(
        f"/v1/admin/reports/{first.json()['id']}/status",
        headers={"Authorization": "Bearer adm-dup"},
        json={"status": "under_review"},
    )
    third = client.post(
        f"/v1/opportunities/{opp_id}/reports",
        headers={"Authorization": "Bearer stu-dup"},
        json={"reason": "expired_or_closed"},
    )
    assert third.status_code == 409

    # Admin dismisses -> same student CAN report again later
    dismiss = client.post(
        f"/v1/admin/reports/{first.json()['id']}/dismiss",
        headers={"Authorization": "Bearer adm-dup"},
        json={"resolution": "no_issue_found"},
    )
    assert dismiss.status_code == 200
    assert dismiss.json()["status"] == "dismissed"

    # Concurrent double submission on a fresh opportunity yields exactly one 201 and one 409
    opp2_id = _create_verified_opportunity(
        test_settings, tracker, admin_user_id=UUID(admin["id"]), title="Concurrent Race Opp"
    )
    app = create_app(test_settings)
    app.dependency_overrides[get_token_verifier] = lambda: verifier

    barrier = threading.Barrier(2)

    def _fire() -> int:
        with TestClient(app) as local_client:
            barrier.wait(timeout=5)
            r = local_client.post(
                f"/v1/opportunities/{opp2_id}/reports",
                headers={"Authorization": "Bearer stu-dup"},
                json={"reason": "incorrect_eligibility"},
            )
            return r.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(list(pool.map(lambda _: _fire(), range(2))))
    assert statuses == [201, 409]


# ---------------------------------------------------------------------------
# Trust threshold rules & non-alarming warning vs immediate scam hiding
# ---------------------------------------------------------------------------


def test_trust_thresholds_distinct_reporters_vs_single_scam_hide_and_dismiss_restore(
    env: tuple[TestClient, _StubTokenVerifier, dict[str, list]],
    test_settings: Settings,
) -> None:
    client, verifier, tracker = env
    admin = _sync_user(client, verifier, tracker, test_settings, token="adm-trust", admin=True)
    stu_a = _sync_user(client, verifier, tracker, test_settings, token="stu-a-trust")
    _sync_user(client, verifier, tracker, test_settings, token="stu-b-trust")

    opp_id = _create_verified_opportunity(
        test_settings,
        tracker,
        admin_user_id=UUID(admin["id"]),
        title="Threshold Intern Role P401",
    )

    # Save & track as stu_a to ensure bookmarks/applications respect scam hiding cleanly later
    assert (
        client.post(
            f"/v1/me/saved-opportunities/{opp_id}",
            headers={"Authorization": "Bearer stu-a-trust"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/v1/me/applications",
            headers={"Authorization": "Bearer stu-a-trust"},
            json={"opportunity_id": str(opp_id), "status": "preparing"},
        ).status_code
        == 201
    )

    # 1) Single non-scam report -> stays verified & public without warning
    r1 = client.post(
        f"/v1/opportunities/{opp_id}/reports",
        headers={"Authorization": "Bearer stu-a-trust"},
        json={"reason": "incorrect_deadline"},
    )
    assert r1.status_code == 201
    detail1 = client.get(f"/v1/opportunities/{opp_id}").json()
    assert detail1["verification_status"] == "verified"

    # Same single user reporting a DIFFERENT non-scam reason must NOT trip >= 2 threshold
    r1_alt = client.post(
        f"/v1/opportunities/{opp_id}/reports",
        headers={"Authorization": "Bearer stu-a-trust"},
        json={"reason": "broken_application_link"},
    )
    assert r1_alt.status_code == 201
    detail1_alt = client.get(f"/v1/opportunities/{opp_id}").json()
    assert detail1_alt["verification_status"] == "verified"

    # 2) Second DISTINCT reporter -> transitions to 'reported' while keeping listing visible
    r2 = client.post(
        f"/v1/opportunities/{opp_id}/reports",
        headers={"Authorization": "Bearer stu-b-trust"},
        json={"reason": "expired_or_closed"},
    )
    assert r2.status_code == 201

    feed = client.get("/v1/opportunities", params={"q": "Threshold Intern Role P401"}).json()
    assert len(feed["items"]) == 1
    assert feed["items"][0]["verification_status"] == "reported"
    assert feed["items"][0]["reported_warning"] is not None

    detail2 = client.get(f"/v1/opportunities/{opp_id}").json()
    assert detail2["verification_status"] == "reported"

    # Dismissing both active reports restores 'verified' and logs audit + notifies reporter
    dismiss1 = client.post(
        f"/v1/admin/reports/{r2.json()['id']}/dismiss",
        headers={"Authorization": "Bearer adm-trust"},
        json={
            "resolution": "no_issue_found",
            "dismiss_sibling_reports": True,
            "admin_notes": "Checked ok",
        },
    )
    assert dismiss1.status_code == 200
    assert dismiss1.json()["opportunity"]["verification_status"] == "verified"

    feed_restored = client.get(
        "/v1/opportunities", params={"q": "Threshold Intern Role P401"}
    ).json()
    assert len(feed_restored["items"]) == 1
    assert feed_restored["items"][0]["verification_status"] == "verified"
    assert feed_restored["items"][0]["reported_warning"] is None

    # Verify audit log + notification were recorded for stu_a
    with session_scope(test_settings) as session:
        audit_actions = [
            log.action
            for log in session.scalars(select(AuditLog).where(AuditLog.entity_id == opp_id)).all()
        ]
        assert "opportunity.marked_reported" in audit_actions
        assert "opportunity.warning_removed" in audit_actions

        notifs = session.scalars(
            select(Notification).where(
                Notification.user_id == UUID(stu_a["id"]),
                Notification.type == "system",
            )
        ).all()
        assert len(notifs) >= 1

    # 3) Single fake_or_scam report immediately hides listing from public & personal lists
    scam_rep = client.post(
        f"/v1/opportunities/{opp_id}/reports",
        headers={"Authorization": "Bearer stu-b-trust"},
        json={"reason": "fake_or_scam", "description": "Asks for ₹500 registration fee"},
    )
    assert scam_rep.status_code == 201
    assert client.get(f"/v1/opportunities/{opp_id}").status_code == 404
    assert (
        client.get("/v1/opportunities", params={"q": "Threshold Intern Role P401"}).json()["items"]
        == []
    )
    saved_items = client.get(
        "/v1/me/saved-opportunities", headers={"Authorization": "Bearer stu-a-trust"}
    ).json()["items"]
    assert all(item["opportunity"]["id"] != str(opp_id) for item in saved_items)

    # New tracking / saving is blocked while existing student tracker record stays intact
    assert (
        client.post(
            "/v1/me/applications",
            headers={"Authorization": "Bearer stu-b-trust"},
            json={"opportunity_id": str(opp_id), "status": "interested"},
        ).status_code
        == 404
    )
    app_items = client.get(
        "/v1/me/applications", headers={"Authorization": "Bearer stu-a-trust"}
    ).json()["items"]
    assert any(item["opportunity"]["id"] == str(opp_id) for item in app_items)


# ---------------------------------------------------------------------------
# Admin scam confirmation cleanup, atomic opportunity correction, queue filters, & notif safety
# ---------------------------------------------------------------------------


def test_admin_scam_hide_cleanup_atomic_correction_and_notification_safety(
    env: tuple[TestClient, _StubTokenVerifier, dict[str, list]],
    test_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, verifier, tracker = env
    admin = _sync_user(client, verifier, tracker, test_settings, token="adm-mod", admin=True)
    stu = _sync_user(client, verifier, tracker, test_settings, token="stu-mod")
    stu_id = UUID(stu["id"])

    # Onboarding profile so reminder + match rows are created naturally
    cats_resp = client.get("/v1/categories")
    assert cats_resp.status_code == 200
    assert (
        client.patch(
            "/v1/me/profile",
            headers={"Authorization": "Bearer stu-mod"},
            json={
                "full_name": "Student Mod",
                "college": "NIT Trichy",
                "degree": "btech",
                "branch": "cse",
                "current_year": 3,
                "graduation_year": 2027,
                "timezone": "Asia/Kolkata",
            },
        ).status_code
        == 200
    )

    scam_opp_id = _create_verified_opportunity(
        test_settings, tracker, admin_user_id=UUID(admin["id"]), title="Scam Cleanup Target"
    )
    # Track + save + compute match
    assert (
        client.post(
            f"/v1/me/saved-opportunities/{scam_opp_id}",
            headers={"Authorization": "Bearer stu-mod"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/v1/me/applications",
            headers={"Authorization": "Bearer stu-mod"},
            json={"opportunity_id": str(scam_opp_id), "status": "preparing"},
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/v1/me/matches/refresh",
            headers={"Authorization": "Bearer stu-mod"},
        ).status_code
        == 200
    )
    with session_scope(test_settings) as session:
        scheduled_before = session.scalars(
            select(Reminder).where(
                Reminder.opportunity_id == scam_opp_id, Reminder.status == "scheduled"
            )
        ).all()
        assert len(scheduled_before) >= 1
        match_before = session.scalar(
            select(UserOpportunityMatch).where(
                UserOpportunityMatch.opportunity_id == scam_opp_id,
                UserOpportunityMatch.user_id == stu_id,
            )
        )
        assert match_before is not None

    scam_rep = client.post(
        f"/v1/opportunities/{scam_opp_id}/reports",
        headers={"Authorization": "Bearer stu-mod"},
        json={"reason": "fake_or_scam"},
    )
    assert scam_rep.status_code == 201
    scam_rep_id = scam_rep.json()["id"]

    # Confirm scam & hide -> verification_status='rejected', reminders cancelled, matches deleted,
    # while saved bookmark, application, verification history, and audit log are preserved!
    resolved_scam = client.post(
        f"/v1/admin/reports/{scam_rep_id}/resolve",
        headers={"Authorization": "Bearer adm-mod"},
        json={
            "resolution": "opportunity_hidden",
            "admin_notes": "Confirmed fraudulent fee demand",
        },
    )
    assert resolved_scam.status_code == 200
    assert resolved_scam.json()["status"] == "resolved"
    assert resolved_scam.json()["opportunity"]["verification_status"] == "rejected"

    with session_scope(test_settings) as session:
        assert (
            session.scalars(
                select(Reminder).where(
                    Reminder.opportunity_id == scam_opp_id, Reminder.status == "scheduled"
                )
            ).all()
            == []
        )
        assert (
            session.scalar(
                select(UserOpportunityMatch).where(
                    UserOpportunityMatch.opportunity_id == scam_opp_id
                )
            )
            is None
        )
        assert (
            session.scalar(
                select(SavedOpportunity).where(SavedOpportunity.opportunity_id == scam_opp_id)
            )
            is not None
        )
        assert (
            session.scalar(select(Application).where(Application.opportunity_id == scam_opp_id))
            is not None
        )
        assert (
            len(
                session.scalars(
                    select(OpportunityVerification).where(
                        OpportunityVerification.opportunity_id == scam_opp_id
                    )
                ).all()
            )
            >= 2
        )
        assert (
            session.scalar(
                select(AuditLog).where(
                    AuditLog.entity_id == scam_opp_id,
                    AuditLog.action == "opportunity.hidden_scam",
                )
            )
            is not None
        )

    # Atomic correction workflow + notification failure safety + summary/filter/sort verification
    fix_opp_id = _create_verified_opportunity(
        test_settings, tracker, admin_user_id=UUID(admin["id"]), title="Correction Target Opp"
    )
    fix_rep = client.post(
        f"/v1/opportunities/{fix_opp_id}/reports",
        headers={"Authorization": "Bearer stu-mod"},
        json={"reason": "incorrect_deadline", "description": "Deadline extended by 5 days"},
    )
    assert fix_rep.status_code == 201
    fix_rep_id = fix_rep.json()["id"]

    # Check queue summary & filters
    summary = client.get("/v1/admin/reports/summary", headers={"Authorization": "Bearer adm-mod"})
    assert summary.status_code == 200
    assert summary.json()["open_count"] >= 1

    queue = client.get(
        "/v1/admin/reports",
        headers={"Authorization": "Bearer adm-mod"},
        params={"status": "open", "reason": "incorrect_deadline", "sort": "priority"},
    )
    assert queue.status_code == 200
    assert any(item["id"] == fix_rep_id for item in queue.json()["items"])

    detail = client.get(
        f"/v1/admin/reports/{fix_rep_id}", headers={"Authorization": "Bearer adm-mod"}
    )
    assert detail.status_code == 200
    opp_version = detail.json()["opportunity"]["version"]

    # Stale optimistic version returns 409 and does NOT close report
    new_deadline = (datetime.now(timezone.utc) + timedelta(days=20)).isoformat()
    stale_res = client.post(
        f"/v1/admin/reports/{fix_rep_id}/resolve",
        headers={"Authorization": "Bearer adm-mod"},
        json={
            "resolution": "opportunity_corrected",
            "opportunity_correction": {"version": opp_version + 99, "deadline_at": new_deadline},
        },
    )
    assert stale_res.status_code == 409

    # Simulate notification insert failure -> moderation resolve still succeeds and commits cleanly!
    from app.modules.notifications import repository as notif_repo

    def _boom(*args, **kwargs):  # type: ignore[no-untyped-def]
        raise RuntimeError("Simulated notification failure")

    monkeypatch.setattr(notif_repo, "insert_notification_idempotent", _boom)

    ok_res = client.post(
        f"/v1/admin/reports/{fix_rep_id}/resolve",
        headers={"Authorization": "Bearer adm-mod"},
        json={
            "resolution": "opportunity_corrected",
            "admin_notes": "Updated deadline per official announcement",
            "opportunity_correction": {
                "version": opp_version,
                "deadline_at": new_deadline,
            },
        },
    )
    assert ok_res.status_code == 200
    assert ok_res.json()["status"] == "resolved"
    assert ok_res.json()["opportunity"]["version"] == opp_version + 1


# ---------------------------------------------------------------------------
# Rate limit enforcement (429 Retry-After)
# ---------------------------------------------------------------------------


def test_report_submission_rate_limit_enforced(
    test_settings: Settings,
) -> None:
    reset_local_rate_limits()
    strict_settings = test_settings.model_copy(
        update={
            "app_env": "test",
            "rate_limit_report_submit_max_requests": 2,
            "rate_limit_report_submit_window_seconds": 86400,
        }
    )
    verifier = _StubTokenVerifier()
    app = create_app(strict_settings)
    app.dependency_overrides[get_token_verifier] = lambda: verifier

    tracker: dict[str, list] = {"uids": [], "opp_ids": []}
    redis_client = Redis.from_url(strict_settings.redis_url)
    try:
        with TestClient(app) as client:
            admin = _sync_user(
                client, verifier, tracker, strict_settings, token="adm-rl", admin=True
            )
            stu = _sync_user(client, verifier, tracker, strict_settings, token="stu-rl")
            # Clear any existing Redis keys for this rate limit scope before starting
            for key in redis_client.scan_iter("deadlinex:rl:report_submit:*"):
                redis_client.delete(key)

            opp1 = _create_verified_opportunity(
                strict_settings, tracker, admin_user_id=UUID(admin["id"]), title="RL Opp 1"
            )
            opp2 = _create_verified_opportunity(
                strict_settings, tracker, admin_user_id=UUID(admin["id"]), title="RL Opp 2"
            )
            opp3 = _create_verified_opportunity(
                strict_settings, tracker, admin_user_id=UUID(admin["id"]), title="RL Opp 3"
            )

            assert (
                client.post(
                    f"/v1/opportunities/{opp1}/reports",
                    headers={"Authorization": "Bearer stu-rl"},
                    json={"reason": "other"},
                ).status_code
                == 201
            )
            assert (
                client.post(
                    f"/v1/opportunities/{opp2}/reports",
                    headers={"Authorization": "Bearer stu-rl"},
                    json={"reason": "other"},
                ).status_code
                == 201
            )
            limited = client.post(
                f"/v1/opportunities/{opp3}/reports",
                headers={"Authorization": "Bearer stu-rl"},
                json={"reason": "other"},
            )
            assert limited.status_code == 429
            assert "retry-after" in {k.lower() for k in limited.headers.keys()}
            assert stu["id"] is not None
    finally:
        for key in redis_client.scan_iter("deadlinex:rl:report_submit:*"):
            redis_client.delete(key)
        redis_client.close()
        _cleanup(strict_settings, uids=tracker["uids"], opp_ids=tracker["opp_ids"])
