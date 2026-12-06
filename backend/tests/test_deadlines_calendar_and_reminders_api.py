"""API integration tests for deadlines, calendar, reminders, preferences, and notifications."""

from __future__ import annotations

from collections.abc import Generator
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import Settings
from app.core.db import session_scope
from app.core.errors import UnauthorizedError
from app.core.security import VerifiedFirebaseClaims, get_token_verifier
from app.core.time import IST_ZONE, date_only_to_ist_eod_utc
from app.db.seed import seed_catalog
from app.main import create_app
from app.modules.admin.models import AuditLog
from app.modules.catalog.models import Category
from app.modules.opportunities.models import Opportunity
from app.modules.reminders import service as reminders_service
from app.modules.reminders.models import Reminder
from app.modules.users.models import User
from app.modules.users.repository import set_role


@dataclass(frozen=True, slots=True)
class _StubEntry:
    claims: VerifiedFirebaseClaims | None = None


class _StubVerifier:
    def __init__(self, tokens: dict[str, _StubEntry]) -> None:
        self.tokens = tokens

    def verify_id_token(
        self, id_token: str, *, check_revoked: bool = False
    ) -> VerifiedFirebaseClaims:
        entry = self.tokens.get(id_token)
        if entry is None or entry.claims is None:
            raise UnauthorizedError("Invalid token", code="invalid_token")
        return entry.claims


def _sync_user(
    client: TestClient,
    verifier: _StubVerifier,
    tracker: dict[str, list],
    *,
    prefix: str = "stu",
    email_verified: bool = True,
) -> tuple[str, UUID]:
    token = f"tok-{uuid4()}"
    uid = f"p110-{prefix}-{uuid4()}"
    verifier.tokens[token] = _StubEntry(
        claims=VerifiedFirebaseClaims(
            uid=uid,
            email=f"{prefix}-{uuid4().hex[:8]}@example.edu",
            email_verified=email_verified,
            name=f"{prefix.title()} User",
        )
    )
    tracker["uids"].append(uid)
    res = client.post("/v1/auth/sync", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200
    return token, UUID(res.json()["id"])


@pytest.fixture()
def api_env(
    test_settings: Settings,
) -> Generator[tuple[TestClient, _StubVerifier, dict[str, list]], None, None]:
    with session_scope(test_settings) as session:
        seed_catalog(session)

    tracker: dict[str, list] = {"uids": [], "opp_ids": []}
    verifier = _StubVerifier({})
    app = create_app(test_settings)
    app.dependency_overrides[get_token_verifier] = lambda: verifier

    try:
        with TestClient(app) as client:
            yield client, verifier, tracker
    finally:
        with session_scope(test_settings) as session:
            for opp in session.scalars(
                select(Opportunity).where(Opportunity.id.in_(tracker["opp_ids"]))
            ).all():
                session.delete(opp)
            for user in session.scalars(
                select(User).where(User.firebase_uid.in_(tracker["uids"]))
            ).all():
                for log in session.scalars(
                    select(AuditLog).where(AuditLog.actor_user_id == user.id)
                ).all():
                    session.delete(log)
                session.delete(user)


def test_deadlines_calendar_reminders_and_ownership_isolation(
    api_env: tuple[TestClient, _StubVerifier, dict[str, list]],
    test_settings: Settings,
) -> None:
    client, verifier, tracker = api_env
    tok_a, user_a_id = _sync_user(client, verifier, tracker, prefix="a")
    tok_b, _user_b_id = _sync_user(client, verifier, tracker, prefix="b")
    tok_admin, admin_id = _sync_user(client, verifier, tracker, prefix="admin")

    with session_scope(test_settings) as session:
        admin_user = session.get(User, admin_id)
        assert admin_user is not None
        set_role(session, user=admin_user, role="admin")
        cats = {c.slug: str(c.id) for c in session.scalars(select(Category)).all()}

    headers_a = {"Authorization": f"Bearer {tok_a}"}
    headers_b = {"Authorization": f"Bearer {tok_b}"}
    headers_admin = {"Authorization": f"Bearer {tok_admin}"}

    # Unauthenticated access rejected cleanly
    assert client.get("/v1/me/deadlines").status_code == 401
    assert client.get("/v1/me/calendar").status_code == 401
    assert client.get("/v1/me/reminders").status_code == 401
    assert client.get("/v1/me/notifications").status_code == 401

    # Admin creates two verified opportunities:
    # 1) Date-only internship in 20 days
    # 2) Exact-time hackathon in 10 days
    target_date_1 = (datetime.now(IST_ZONE).date() + timedelta(days=20)).isoformat()
    target_dt_2 = (datetime.now(timezone.utc) + timedelta(days=10)).replace(
        hour=14, minute=0, second=0, microsecond=0
    )

    c1 = client.post(
        "/v1/admin/opportunities",
        headers=headers_admin,
        json={
            "category_id": cats["internships"],
            "title": "DateOnly Cloud Internship",
            "organization": "Nimbus Tech",
            "deadline_date": target_date_1,
            "application_url": f"https://nimbus.example.org/apply/{uuid4().hex}",
        },
    )
    assert c1.status_code == 201, c1.text
    opp1_id = c1.json()["id"]
    tracker["opp_ids"].append(UUID(opp1_id))
    assert (
        client.post(
            f"/v1/admin/opportunities/{opp1_id}/approve",
            headers=headers_admin,
            json={"version": 1},
        ).status_code
        == 200
    )

    c2 = client.post(
        "/v1/admin/opportunities",
        headers=headers_admin,
        json={
            "category_id": cats["hackathons"],
            "title": "ExactTime AI Hack",
            "organization": "BuildSprint",
            "deadline_at": target_dt_2.isoformat(),
            "deadline_has_time": True,
            "application_url": f"https://buildsprint.example.org/apply/{uuid4().hex}",
        },
    )
    assert c2.status_code == 201, c2.text
    opp2_id = c2.json()["id"]
    tracker["opp_ids"].append(UUID(opp2_id))
    assert (
        client.post(
            f"/v1/admin/opportunities/{opp2_id}/approve",
            headers=headers_admin,
            json={"version": 1},
        ).status_code
        == 200
    )

    # User A saves opp1 and tracks opp2 -> auto-schedules reminders for both
    assert (
        client.post(f"/v1/me/saved-opportunities/{opp1_id}", headers=headers_a).status_code == 200
    )
    assert (
        client.post(
            "/v1/me/applications",
            headers=headers_a,
            json={"opportunity_id": opp2_id, "status": "preparing", "notes": "User A secret note"},
        ).status_code
        == 201
    )

    # Deadlines list, filters, pagination, nearest-first sort, and upcoming summary
    dl_all = client.get("/v1/me/deadlines?limit=1&offset=0", headers=headers_a)
    assert dl_all.status_code == 200
    assert dl_all.json()["total"] == 2
    assert (
        dl_all.json()["items"][0]["opportunity_id"] == opp2_id
    )  # nearest deadline first (10d < 20d)

    dl_cat = client.get("/v1/me/deadlines?category=internships", headers=headers_a)
    assert dl_cat.json()["total"] == 1
    assert dl_cat.json()["items"][0]["deadline_has_time"] is False

    upcoming = client.get("/v1/me/deadlines/upcoming?days=30", headers=headers_a)
    assert upcoming.status_code == 200
    assert upcoming.json()["total_upcoming_count"] == 2
    assert upcoming.json()["scheduled_reminders_count"] == 8

    # Set User A timezone to America/New_York -> date-only opp1 MUST retain canonical IST date!
    pref_patch = client.patch(
        "/v1/me/reminders/preferences",
        headers=headers_a,
        json={
            "timezone": "America/New_York",
            "reminder_defaults": [10080, 1440, 0],
            "email_enabled": True,
            "in_app_enabled": True,
        },
    )
    assert pref_patch.status_code == 200
    assert pref_patch.json()["timezone"] == "America/New_York"

    # Invalid timezone & client status injection rejected cleanly
    assert (
        client.patch(
            "/v1/me/reminders/preferences",
            headers=headers_a,
            json={"timezone": "Mars/Phobos"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/v1/me/reminders",
            headers=headers_a,
            json={"opportunity_id": opp1_id, "offset_minutes": 60, "status": "fired"},
        ).status_code
        == 422
    )

    month_str = target_date_1[:7]
    cal = client.get(f"/v1/me/calendar?month={month_str}", headers=headers_a)
    assert cal.status_code == 200
    opp1_cal = next(i for i in cal.json()["items"] if i["opportunity_id"] == opp1_id)
    assert opp1_cal["canonical_date"] == target_date_1
    assert opp1_cal["local_date"] == target_date_1

    # Reminders list shows 3 offsets per opp = 6 active scheduled
    rem_list = client.get("/v1/me/reminders?status=scheduled&limit=50", headers=headers_a)
    assert rem_list.status_code == 200
    assert rem_list.json()["total"] == 6
    rem_id = rem_list.json()["items"][0]["id"]

    # Cross-user isolation: User B cannot view, cancel, or read User A's deadlines/reminders
    assert client.get("/v1/me/deadlines", headers=headers_b).json()["total"] == 0
    assert client.get("/v1/me/reminders", headers=headers_b).json()["total"] == 0
    assert client.post(f"/v1/me/reminders/{rem_id}/cancel", headers=headers_b).status_code == 404

    # User A cancels one reminder cleanly
    cancel_res = client.post(
        f"/v1/me/reminders/{rem_id}/cancel",
        headers=headers_a,
        json={"reason": "Not needed"},
    )
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "cancelled"

    # Custom reminder creation
    custom_res = client.post(
        "/v1/me/reminders",
        headers=headers_a,
        json={"opportunity_id": opp1_id, "offset_minutes": 180},
    )
    assert custom_res.status_code == 201
    assert custom_res.json()["kind"] == "custom"

    # Simulate firing a due reminder -> creates in-app notification visible on /v1/me/notifications
    custom_rem_id = UUID(custom_res.json()["id"])
    with session_scope(test_settings) as session:
        db_rem = session.get(Reminder, custom_rem_id)
        assert db_rem is not None
        db_rem.fire_at = datetime.now(timezone.utc) - timedelta(seconds=30)
    with session_scope(test_settings) as session:
        summary = reminders_service.fire_due_reminders(session)
        assert summary["fired"] == 1

    unread = client.get("/v1/me/notifications/unread-count", headers=headers_a)
    assert unread.status_code == 200
    assert unread.json()["unread_count"] >= 1
    notifs = client.get("/v1/me/notifications?channel=in_app", headers=headers_a)
    assert notifs.json()["total"] >= 1
    notif_id = notifs.json()["items"][0]["id"]
    # User B cannot mark User A notification read
    assert (
        client.post(f"/v1/me/notifications/{notif_id}/read", headers=headers_b).status_code == 404
    )
    assert (
        client.post(f"/v1/me/notifications/{notif_id}/read", headers=headers_a).status_code == 200
    )
    assert client.post("/v1/me/notifications/read-all", headers=headers_a).status_code == 200
    assert (
        client.get("/v1/me/notifications/unread-count", headers=headers_a).json()["unread_count"]
        == 0
    )


def test_admin_deadline_update_reject_and_expiration_reconciliation(
    api_env: tuple[TestClient, _StubVerifier, dict[str, list]],
    test_settings: Settings,
) -> None:
    client, verifier, tracker = api_env
    tok_stu, user_id = _sync_user(client, verifier, tracker, prefix="stu2")
    tok_adm, admin_id = _sync_user(client, verifier, tracker, prefix="adm2")

    with session_scope(test_settings) as session:
        admin_user = session.get(User, admin_id)
        assert admin_user is not None
        set_role(session, user=admin_user, role="admin")
        cat = session.scalar(select(Category).where(Category.slug == "internships"))
        assert cat is not None
        cat_id = str(cat.id)

    h_stu = {"Authorization": f"Bearer {tok_stu}"}
    h_adm = {"Authorization": f"Bearer {tok_adm}"}

    old_date = (datetime.now(IST_ZONE).date() + timedelta(days=12)).isoformat()
    new_date = (datetime.now(IST_ZONE).date() + timedelta(days=25)).isoformat()

    c = client.post(
        "/v1/admin/opportunities",
        headers=h_adm,
        json={
            "category_id": cat_id,
            "title": "Dynamic Deadline Intern",
            "organization": "ShiftCorp",
            "deadline_date": old_date,
            "application_url": f"https://shift.example.org/{uuid4().hex}",
        },
    )
    opp_id = c.json()["id"]
    tracker["opp_ids"].append(UUID(opp_id))
    assert (
        client.post(
            f"/v1/admin/opportunities/{opp_id}/approve",
            headers=h_adm,
            json={"version": 1},
        ).status_code
        == 200
    )

    assert client.post(f"/v1/me/saved-opportunities/{opp_id}", headers=h_stu).status_code == 200
    before_rems = client.get(
        f"/v1/me/reminders?status=scheduled&opportunity_id={opp_id}", headers=h_stu
    ).json()["items"]
    assert len(before_rems) == 4

    # Admin shifts deadline later -> old scheduled reminders cancelled, new scheduled created,
    # and ONE deadline_changed notification created!
    upd = client.patch(
        f"/v1/admin/opportunities/{opp_id}",
        headers=h_adm,
        json={"version": 2, "deadline_date": new_date},
    )
    assert upd.status_code == 200, upd.text
    after_scheduled = client.get(
        f"/v1/me/reminders?status=scheduled&opportunity_id={opp_id}", headers=h_stu
    ).json()["items"]
    assert len(after_scheduled) == 4
    expected_new_snap = date_only_to_ist_eod_utc(datetime.fromisoformat(new_date).date())
    assert all(
        datetime.fromisoformat(r["deadline_snapshot"].replace("Z", "+00:00")) == expected_new_snap
        for r in after_scheduled
    )

    dl_notifs = [
        n
        for n in client.get("/v1/me/notifications", headers=h_stu).json()["items"]
        if n["type"] == "deadline_changed" and n["channel"] == "in_app"
    ]
    assert len(dl_notifs) == 1

    # Manual reconcile endpoint is idempotent
    rec = client.post("/v1/me/reminders/reconcile", headers=h_stu)
    assert rec.status_code == 200
    assert rec.json()["created"] == 0

    # Simulate listing reported and rejected by admin -> cancels all pending reminders!
    with session_scope(test_settings) as session:
        opp_obj = session.get(Opportunity, UUID(opp_id))
        assert opp_obj is not None
        opp_obj.verification_status = "reported"

    rej = client.post(
        f"/v1/admin/opportunities/{opp_id}/reject",
        headers=h_adm,
        json={"version": 3, "reason": "Withdrawn by employer"},
    )
    assert rej.status_code == 200, rej.text
    assert (
        client.get(
            f"/v1/me/reminders?status=scheduled&opportunity_id={opp_id}", headers=h_stu
        ).json()["total"]
        == 0
    )

    # Admin creates an opp whose deadline then passes -> expire_due_opportunities cancels pending
    # reminders & marks interested applications expired
    past_c = client.post(
        "/v1/admin/opportunities",
        headers=h_adm,
        json={
            "category_id": cat_id,
            "title": "Soon Expiring Opp",
            "organization": "ClockWork",
            "deadline_at": (datetime.now(timezone.utc) + timedelta(days=5)).isoformat(),
            "deadline_has_time": True,
            "application_url": f"https://clockwork.example.org/{uuid4().hex}",
        },
    )
    exp_opp_id = past_c.json()["id"]
    tracker["opp_ids"].append(UUID(exp_opp_id))
    assert (
        client.post(
            f"/v1/admin/opportunities/{exp_opp_id}/approve",
            headers=h_adm,
            json={"version": 1},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/v1/me/applications",
            headers=h_stu,
            json={"opportunity_id": exp_opp_id, "status": "interested"},
        ).status_code
        == 201
    )

    with session_scope(test_settings) as session:
        exp_opp = session.get(Opportunity, UUID(exp_opp_id))
        assert exp_opp is not None
        exp_opp.deadline_at = datetime.now(timezone.utc) - timedelta(hours=1)
    with session_scope(test_settings) as session:
        expired_count = reminders_service.expire_due_opportunities(session)
        assert expired_count >= 1

    assert (
        client.get(
            f"/v1/me/reminders?status=scheduled&opportunity_id={exp_opp_id}", headers=h_stu
        ).json()["total"]
        == 0
    )
    apps = client.get("/v1/me/applications", headers=h_stu).json()["items"]
    exp_app = next(a for a in apps if a["opportunity_id"] == exp_opp_id)
    assert exp_app["status"] == "expired"
