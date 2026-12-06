"""End-to-end backend student & admin journey tests using real Postgres, Redis, and Emulator."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from redis import Redis
from sqlalchemy import delete, select

from app.core.config import Settings
from app.core.db import session_scope
from app.core.rate_limit import reset_local_rate_limits
from app.db.seed import seed_catalog
from app.main import create_app
from app.modules.admin.models import AuditLog
from app.modules.applications.models import Application
from app.modules.catalog.models import Category, Skill
from app.modules.notifications.email_provider import (
    EmailSendResult,
    SmtpEmailProvider,
    get_email_provider,
)
from app.modules.notifications.models import Notification
from app.modules.notifications.service import dispatch_pending_email_notifications
from app.modules.opportunities import service as opp_service
from app.modules.opportunities.models import Opportunity
from app.modules.opportunities.schemas import (
    OpportunityApproveIn,
    OpportunityCreateIn,
    OpportunitySkillInput,
)
from app.modules.reminders.models import Reminder
from app.modules.reminders.service import fire_due_reminders
from app.modules.users.models import User
from app.modules.users.repository import set_role


def _emulator_signup(
    emulator_host: str, *, email: str, password: str, name: str
) -> tuple[str, str]:
    req = urllib.request.Request(
        f"http://{emulator_host}/identitytoolkit.googleapis.com/v1/accounts:signUp?key=demo-api-key",
        data=json.dumps(
            {
                "email": email,
                "password": password,
                "displayName": name,
                "returnSecureToken": True,
            }
        ).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    resp = json.loads(urllib.request.urlopen(req, timeout=5).read())
    return str(resp["idToken"]), str(resp["localId"])


def _emulator_signin(emulator_host: str, *, email: str, password: str) -> str:
    req = urllib.request.Request(
        f"http://{emulator_host}/identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key=demo-api-key",
        data=json.dumps({"email": email, "password": password, "returnSecureToken": True}).encode(
            "utf-8"
        ),
        headers={"Content-Type": "application/json"},
    )
    resp = json.loads(urllib.request.urlopen(req, timeout=5).read())
    return str(resp["idToken"])


def _emulator_verify_email(
    emulator_host: str, *, project_id: str, id_token: str, email: str
) -> None:
    send_req = urllib.request.Request(
        f"http://{emulator_host}/identitytoolkit.googleapis.com/v1/accounts:sendOobCode?key=demo-api-key",
        data=json.dumps({"requestType": "VERIFY_EMAIL", "idToken": id_token}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    urllib.request.urlopen(send_req, timeout=5).read()

    oobs = json.loads(
        urllib.request.urlopen(
            f"http://{emulator_host}/emulator/v1/projects/{project_id}/oobCodes", timeout=5
        ).read()
    )
    matching = [
        item
        for item in oobs.get("oobCodes", [])
        if item.get("email") == email and item.get("requestType") == "VERIFY_EMAIL"
    ]
    assert matching, f"Expected VERIFY_EMAIL oobCode in emulator for {email}"
    oob_code = matching[-1]["oobCode"]

    apply_req = urllib.request.Request(
        f"http://{emulator_host}/identitytoolkit.googleapis.com/v1/accounts:update?key=demo-api-key",
        data=json.dumps({"oobCode": oob_code}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    urllib.request.urlopen(apply_req, timeout=5).read()


class _RetryThenRealSmtpProvider:
    """Fails once with retryable error to verify retry backoff, then delegates to SMTP/console."""

    def __init__(self, inner: SmtpEmailProvider | None) -> None:
        self.calls = 0
        self.inner = inner

    def send_email(
        self,
        *,
        to_email: str,
        subject: str,
        body_text: str,
        idempotency_key: str,
    ) -> EmailSendResult:
        self.calls += 1
        if self.calls == 1:
            return EmailSendResult(
                delivered=False,
                error="Transient provider timeout",
                retryable=True,
            )
        if self.inner is not None:
            return self.inner.send_email(
                to_email=to_email,
                subject=subject,
                body_text=body_text,
                idempotency_key=idempotency_key,
            )
        return EmailSendResult(delivered=True, provider_message_id=f"mock-{uuid4().hex[:8]}")


def test_complete_end_to_end_student_and_moderation_journey(test_settings: Settings) -> None:
    emulator_host = test_settings.firebase_auth_emulator_host or "localhost:9099"
    os.environ["FIREBASE_AUTH_EMULATOR_HOST"] = emulator_host

    try:
        urllib.request.urlopen(f"http://{emulator_host}/", timeout=2).read()
    except Exception:
        pytest.skip(f"Firebase Auth Emulator not reachable at {emulator_host}")

    mailpit_available = False
    try:
        urllib.request.urlopen("http://127.0.0.1:8025/api/v1/info", timeout=1).read()
        mailpit_available = True
    except Exception:
        mailpit_available = False

    e2e_settings = test_settings.model_copy(
        update={
            "app_env": "local",
            "firebase_auth_emulator_host": emulator_host,
            "email_provider": "smtp" if mailpit_available else "console",
            "smtp_host": "127.0.0.1",
            "smtp_port": 1025,
        }
    )

    with session_scope(e2e_settings) as session:
        seed_catalog(session)

    created_opp_ids: list[UUID] = []
    created_uids: list[str] = []
    created_user_ids: list[UUID] = []
    reset_local_rate_limits()
    redis_client = Redis.from_url(e2e_settings.redis_url)
    for pattern in ("deadlinex:rl:email_delivery:*", "deadlinex:rl:data_export:*"):
        for key in redis_client.scan_iter(pattern):
            redis_client.delete(key)

    app = create_app(e2e_settings)
    tag = uuid4().hex[:8]
    student_email = f"e2e-stu-{tag}@example.edu.in"
    peer_email = f"e2e-peer-{tag}@example.edu.in"
    admin_email = f"e2e-adm-{tag}@example.edu.in"
    password = "StrongPassword123!"

    try:
        with TestClient(app) as client:
            # 1. Firebase Auth Emulator signup -> sign in -> email verification -> onboarding
            stu_token, stu_uid = _emulator_signup(
                emulator_host, email=student_email, password=password, name="E2E Student"
            )
            created_uids.append(stu_uid)
            peer_token, peer_uid = _emulator_signup(
                emulator_host, email=peer_email, password=password, name="E2E Peer"
            )
            created_uids.append(peer_uid)
            adm_token, adm_uid = _emulator_signup(
                emulator_host, email=admin_email, password=password, name="E2E Admin"
            )
            created_uids.append(adm_uid)

            # Verify admin + peer immediately; verify primary student via OOB code flow
            _emulator_verify_email(
                emulator_host,
                project_id=e2e_settings.firebase_project_id,
                id_token=adm_token,
                email=admin_email,
            )
            _emulator_verify_email(
                emulator_host,
                project_id=e2e_settings.firebase_project_id,
                id_token=peer_token,
                email=peer_email,
            )
            adm_token = _emulator_signin(emulator_host, email=admin_email, password=password)
            peer_token = _emulator_signin(emulator_host, email=peer_email, password=password)

            # Initial sync before email verification succeeds per DEC-001 (email_verified=False)
            sync_unv = client.post(
                "/v1/auth/sync", headers={"Authorization": f"Bearer {stu_token}"}
            )
            assert sync_unv.status_code == 200
            assert sync_unv.json()["email_verified"] is False
            stu_user_id = UUID(sync_unv.json()["id"])
            created_user_ids.append(stu_user_id)

            # Complete email verification in Emulator, sign in again, re-sync -> email_verified=True
            _emulator_verify_email(
                emulator_host,
                project_id=e2e_settings.firebase_project_id,
                id_token=stu_token,
                email=student_email,
            )
            stu_token = _emulator_signin(emulator_host, email=student_email, password=password)
            sync_ver = client.post(
                "/v1/auth/sync", headers={"Authorization": f"Bearer {stu_token}"}
            )
            assert sync_ver.status_code == 200
            assert sync_ver.json()["email_verified"] is True

            # Sync & promote admin + peer
            adm_sync = client.post(
                "/v1/auth/sync", headers={"Authorization": f"Bearer {adm_token}"}
            )
            assert adm_sync.status_code == 200
            adm_user_id = UUID(adm_sync.json()["id"])
            created_user_ids.append(adm_user_id)
            peer_sync = client.post(
                "/v1/auth/sync", headers={"Authorization": f"Bearer {peer_token}"}
            )
            assert peer_sync.status_code == 200
            created_user_ids.append(UUID(peer_sync.json()["id"]))

            with session_scope(e2e_settings) as session:
                adm_row = session.get(User, adm_user_id)
                assert adm_row is not None
                set_role(session, user=adm_row, role="admin")
                cats = {c.slug: c.id for c in session.scalars(select(Category)).all()}
                skills = {s.slug: s.id for s in session.scalars(select(Skill)).all()}

                # Create active opportunity and expired opportunity directly as admin
                opp_active, _ = opp_service.create_opportunity_by_admin(
                    session,
                    admin_user_id=adm_user_id,
                    payload=OpportunityCreateIn(
                        title=f"E2E Cloud Intern {tag}",
                        organization="ScaleX Systems",
                        category_id=cats["internships"],
                        work_mode="remote",
                        location="Bengaluru",
                        description="Full-stack Python/FastAPI internship.",
                        application_url=f"https://example.org/e2e-apply/{tag}",
                        source_url=f"https://example.org/e2e-src/{tag}",
                        deadline_at=datetime.now(timezone.utc) + timedelta(days=9),
                        skills=[OpportunitySkillInput(skill_id=skills["python"], is_required=True)],
                    ),
                )
                opp_service.approve_opportunity_by_admin(
                    session,
                    opportunity_id=opp_active.id,
                    admin_user_id=adm_user_id,
                    payload=OpportunityApproveIn(version=opp_active.version, note="E2E verify"),
                )
                created_opp_ids.append(opp_active.id)

                opp_expired, _ = opp_service.create_opportunity_by_admin(
                    session,
                    admin_user_id=adm_user_id,
                    payload=OpportunityCreateIn(
                        title=f"E2E Expired Hackathon {tag}",
                        organization="Past Council",
                        category_id=cats["hackathons"],
                        application_url=f"https://example.org/e2e-exp/{tag}",
                        deadline_at=datetime.now(timezone.utc) + timedelta(days=2),
                    ),
                )
                opp_service.approve_opportunity_by_admin(
                    session,
                    opportunity_id=opp_expired.id,
                    admin_user_id=adm_user_id,
                    payload=OpportunityApproveIn(version=opp_expired.version, note="E2E exp"),
                )
                opp_row = session.get(Opportunity, opp_expired.id)
                assert opp_row is not None
                opp_row.verification_status = "expired"
                opp_row.deadline_at = datetime.now(timezone.utc) - timedelta(days=1)
                session.commit()
                created_opp_ids.append(opp_expired.id)

                python_skill_id = skills["python"]
                internships_cat_id = cats["internships"]

            # Complete all 6 onboarding fields + skills + preferences
            assert client.get("/v1/me/profile").status_code == 401
            onb_resp = client.patch(
                "/v1/me/profile",
                headers={"Authorization": f"Bearer {stu_token}"},
                json={
                    "full_name": "E2E Student",
                    "college": "IIT Madras",
                    "degree": "btech",
                    "branch": "cse",
                    "current_year": 3,
                    "graduation_year": 2027,
                    "preferred_category_ids": [str(internships_cat_id)],
                    "work_mode_pref": "remote",
                },
            )
            assert onb_resp.status_code == 200
            assert onb_resp.json()["onboarding_completed"] is True
            assert (
                client.put(
                    "/v1/me/skills",
                    headers={"Authorization": f"Bearer {stu_token}"},
                    json={"skill_ids": [str(python_skill_id)]},
                ).status_code
                == 200
            )
            assert (
                client.patch(
                    "/v1/me/settings",
                    headers={"Authorization": f"Bearer {stu_token}"},
                    json={"timezone": "Asia/Kolkata", "reminder_defaults": [1440, 0]},
                ).status_code
                == 200
            )

            # 2. Opportunity discovery, match explanation, save/unsave, and expired/reported checks
            feed = client.get(
                "/v1/opportunities",
                headers={"Authorization": f"Bearer {stu_token}"},
                params={"q": tag, "category": ["internships"]},
            )
            assert feed.status_code == 200
            assert len(feed.json()["items"]) == 1
            assert feed.json()["items"][0]["id"] == str(opp_active.id)

            # Expired opp excluded from public feed, but readable on detail with expired status
            exp_detail = client.get(
                f"/v1/opportunities/{opp_expired.id}",
                headers={"Authorization": f"Bearer {stu_token}"},
            )
            assert exp_detail.status_code == 200
            assert exp_detail.json()["verification_status"] == "expired"

            match_detail = client.get(
                f"/v1/opportunities/{opp_active.id}/match",
                headers={"Authorization": f"Bearer {stu_token}"},
            )
            assert match_detail.status_code == 200
            assert match_detail.json()["score"] > 0
            assert len(match_detail.json()["reasons"]) >= 1

            assert (
                client.post(
                    f"/v1/me/saved-opportunities/{opp_active.id}",
                    headers={"Authorization": f"Bearer {stu_token}"},
                ).status_code
                == 200
            )
            assert (
                client.delete(
                    f"/v1/me/saved-opportunities/{opp_active.id}",
                    headers={"Authorization": f"Bearer {stu_token}"},
                ).status_code
                == 204
            )
            assert (
                client.post(
                    f"/v1/me/saved-opportunities/{opp_active.id}",
                    headers={"Authorization": f"Bearer {stu_token}"},
                ).status_code
                == 200
            )

            # 3. Application tracking + status history + tracker summary + calendar
            app_res = client.post(
                "/v1/me/applications",
                headers={"Authorization": f"Bearer {stu_token}"},
                json={
                    "opportunity_id": str(opp_active.id),
                    "status": "preparing",
                    "notes": "Drafting SOP and updating GitHub portfolio.",
                },
            )
            assert app_res.status_code == 201
            app_id = app_res.json()["id"]

            applied_ts = datetime.now(timezone.utc).isoformat()
            upd_res = client.patch(
                f"/v1/me/applications/{app_id}",
                headers={"Authorization": f"Bearer {stu_token}"},
                json={
                    "status": "applied",
                    "applied_at": applied_ts,
                    "transition_note": "Submitted final application.",
                },
            )
            assert upd_res.status_code == 200
            assert [h["to_status"] for h in upd_res.json()["history"]] == ["preparing", "applied"]

            summary_res = client.get(
                "/v1/me/tracker-summary", headers={"Authorization": f"Bearer {stu_token}"}
            )
            assert summary_res.status_code == 200
            assert summary_res.json()["counts_by_status"]["applied"] == 1

            # 4. Reminders & notifications (fire -> retry once -> Mailpit/SMTP delivery -> dedupe)
            due_fire = (datetime.now(timezone.utc) + timedelta(minutes=2)).isoformat()
            rem_res = client.post(
                "/v1/me/reminders",
                headers={"Authorization": f"Bearer {stu_token}"},
                json={"opportunity_id": str(opp_active.id), "fire_at": due_fire},
            )
            assert rem_res.status_code == 201
            rem_id = UUID(rem_res.json()["id"])

            future_now = datetime.now(timezone.utc) + timedelta(minutes=5)
            with session_scope(e2e_settings) as session:
                fired_summary = fire_due_reminders(session, now=future_now)
                assert fired_summary["fired"] >= 1
                # Running again immediately is idempotent and does not duplicate
                assert fire_due_reminders(session, now=future_now)["fired"] == 0

            notifs_res = client.get(
                "/v1/me/notifications", headers={"Authorization": f"Bearer {stu_token}"}
            )
            assert notifs_res.status_code == 200
            assert notifs_res.json()["unread_count"] >= 1

            smtp_inner = (
                SmtpEmailProvider(
                    host="127.0.0.1",
                    port=1025,
                    from_email=e2e_settings.email_from,
                )
                if mailpit_available
                else None
            )
            flaky_provider = _RetryThenRealSmtpProvider(smtp_inner)
            with session_scope(e2e_settings) as session:
                first_try = dispatch_pending_email_notifications(
                    session, settings=e2e_settings, email_provider=flaky_provider, now=future_now
                )
                assert first_try.failed >= 1
            with session_scope(e2e_settings) as session:
                # Advance past backoff so retry delivers to Mailpit/provider
                email_row = session.scalar(
                    select(Notification).where(
                        Notification.user_id == stu_user_id, Notification.channel == "email"
                    )
                )
                assert email_row is not None
                retry_now = max(
                    email_row.next_retry_at or future_now,
                    email_row.scheduled_for or future_now,
                    future_now,
                ) + timedelta(seconds=5)
                second_try = dispatch_pending_email_notifications(
                    session, settings=e2e_settings, email_provider=flaky_provider, now=retry_now
                )
                assert second_try.sent >= 1
                # Duplicate dispatch pass sends 0 more
                assert (
                    dispatch_pending_email_notifications(
                        session, settings=e2e_settings, email_provider=flaky_provider, now=retry_now
                    ).sent
                    == 0
                )

            if mailpit_available:
                messages = json.loads(
                    urllib.request.urlopen(
                        f"http://127.0.0.1:8025/api/v1/search?query={student_email}", timeout=5
                    ).read()
                )
                assert messages.get("messages_count", 0) >= 1

            assert rem_id is not None

            # 5. Reporting & moderation: 2 distinct non-scam reporters -> reported -> dismiss
            r1 = client.post(
                f"/v1/opportunities/{opp_active.id}/reports",
                headers={"Authorization": f"Bearer {stu_token}"},
                json={"reason": "incorrect_deadline"},
            )
            assert r1.status_code == 201
            r2 = client.post(
                f"/v1/opportunities/{opp_active.id}/reports",
                headers={"Authorization": f"Bearer {peer_token}"},
                json={"reason": "broken_application_link"},
            )
            assert r2.status_code == 201

            reported_feed = client.get("/v1/opportunities", params={"q": tag}).json()
            assert reported_feed["items"][0]["verification_status"] == "reported"
            assert reported_feed["items"][0]["reported_warning"] is not None

            queue_res = client.get(
                "/v1/admin/reports",
                headers={"Authorization": f"Bearer {adm_token}"},
                params={"status": "open"},
            )
            assert queue_res.status_code == 200
            assert any(item["id"] == r2.json()["id"] for item in queue_res.json()["items"])

            dismiss_res = client.post(
                f"/v1/admin/reports/{r2.json()['id']}/dismiss",
                headers={"Authorization": f"Bearer {adm_token}"},
                json={"resolution": "no_issue_found", "dismiss_sibling_reports": True},
            )
            assert dismiss_res.status_code == 200
            assert dismiss_res.json()["opportunity"]["verification_status"] == "verified"

            # 6. Data export + disposable account deletion
            exp_res = client.get("/v1/me/export", headers={"Authorization": f"Bearer {stu_token}"})
            assert exp_res.status_code == 200
            exp_doc = exp_res.json()
            assert exp_doc["user"]["email"] == student_email
            assert len(exp_doc["applications"]) == 1
            assert len(exp_doc["reports"]) == 1
            assert peer_email not in exp_res.text

            del_res = client.request(
                "DELETE",
                "/v1/me",
                headers={"Authorization": f"Bearer {stu_token}"},
                json={"confirm": "DELETE"},
            )
            assert del_res.status_code == 204
            assert (
                client.get("/v1/me", headers={"Authorization": f"Bearer {stu_token}"}).status_code
                == 401
            )
            with pytest.raises(urllib.error.HTTPError):
                _emulator_signin(emulator_host, email=student_email, password=password)

            with session_scope(e2e_settings) as session:
                assert session.get(User, stu_user_id) is None
                assert (
                    session.scalar(select(Application).where(Application.user_id == stu_user_id))
                    is None
                )
                assert (
                    session.scalar(select(Reminder).where(Reminder.user_id == stu_user_id)) is None
                )
                assert (
                    session.scalar(
                        select(AuditLog).where(
                            AuditLog.entity_type == "user",
                            AuditLog.entity_id == stu_user_id,
                            AuditLog.action == "account_deleted",
                        )
                    )
                    is not None
                )
    finally:
        for pattern in ("deadlinex:rl:email_delivery:*", "deadlinex:rl:data_export:*"):
            for key in redis_client.scan_iter(pattern):
                redis_client.delete(key)
        redis_client.close()
        _ = get_email_provider(e2e_settings)
        with session_scope(e2e_settings) as session:
            for uid in created_user_ids:
                session.execute(
                    delete(AuditLog).where(
                        (AuditLog.actor_user_id == uid) | (AuditLog.entity_id == uid)
                    )
                )
                u = session.get(User, uid)
                if u is not None:
                    session.delete(u)
            for oid in created_opp_ids:
                o = session.get(Opportunity, oid)
                if o is not None:
                    session.delete(o)
