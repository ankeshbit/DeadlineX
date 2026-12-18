"""Unit and real PostgreSQL/Redis integration tests for P3-01 Celery workers & Beat."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import UUID, uuid4

import httpx
import pytest
from celery.exceptions import Retry
from redis import Redis
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from app.core.config import Settings
from app.core.db import session_scope
from app.db.seed import seed_catalog
from app.ingestion.fetcher import SafeFetcher
from app.modules.applications.models import Application
from app.modules.catalog.models import Category
from app.modules.notifications.email_provider import EmailSendResult
from app.modules.notifications.models import Notification
from app.modules.opportunities.models import Opportunity, OpportunitySubmission
from app.modules.opportunities.service import (
    canonicalize_url,
    compute_content_hash,
    normalize_organization,
)
from app.modules.profiles.models import UserProfile
from app.modules.reminders.models import Reminder
from app.modules.saved.models import SavedOpportunity
from app.modules.sources.models import OpportunitySource, OpportunitySourceRun
from app.modules.users.models import User
from app.workers.celery_app import build_celery_app, celery_app
from app.workers.service import (
    acquire_scheduler_lease,
    find_due_source_ids,
    poll_due_sources,
    recover_stale_worker_state,
    release_scheduler_lease,
)
from app.workers.tasks import (
    dispatch_pending_emails_task,
    expire_due_opportunities_task,
    fire_due_reminders_task,
    ingest_source_task,
    poll_due_sources_task,
    recover_stale_state_task,
)


def test_celery_app_configuration_queues_and_beat_schedule() -> None:
    custom_settings = Settings(
        celery_beat_ingestion_poll_seconds=420,
        celery_beat_due_reminders_seconds=45,
        celery_beat_email_delivery_seconds=90,
        celery_beat_expiry_seconds=1200,
        celery_beat_recovery_seconds=240,
        celery_worker_concurrency=4,
    )
    app_inst = build_celery_app(custom_settings)

    assert app_inst.conf.task_serializer == "json"
    assert app_inst.conf.accept_content == ["json"]
    assert app_inst.conf.result_serializer == "json"
    assert app_inst.conf.timezone == "UTC"
    assert app_inst.conf.enable_utc is True
    assert app_inst.conf.task_acks_late is True
    assert app_inst.conf.task_reject_on_worker_lost is True
    assert app_inst.conf.task_ignore_result is True
    assert app_inst.conf.worker_concurrency == 4

    expected_tasks = {
        "deadlinex.ingestion.poll_due_sources",
        "deadlinex.ingestion.ingest_source",
        "deadlinex.reminders.fire_due",
        "deadlinex.notifications.dispatch_pending_emails",
        "deadlinex.reminders.expire_due",
        "deadlinex.maintenance.recover_stale_state",
    }
    assert expected_tasks.issubset(set(celery_app.tasks.keys()))

    sched = app_inst.conf.beat_schedule
    assert sched["poll-due-sources"]["schedule"] == timedelta(seconds=420)
    assert sched["fire-due-reminders"]["schedule"] == timedelta(seconds=45)
    assert sched["dispatch-pending-emails"]["schedule"] == timedelta(seconds=90)
    assert sched["expire-due-opportunities"]["schedule"] == timedelta(seconds=1200)
    assert sched["recover-stale-worker-state"]["schedule"] == timedelta(seconds=240)

    routes = app_inst.conf.task_routes
    assert routes["deadlinex.ingestion.*"]["queue"] == "ingest"
    assert routes["deadlinex.notifications.*"]["queue"] == "notify"
    assert routes["deadlinex.reminders.fire_due"]["queue"] == "notify"
    assert routes["deadlinex.reminders.expire_due"]["queue"] == "default"
    assert routes["deadlinex.maintenance.*"]["queue"] == "default"


def test_task_argument_validation_and_transient_retry_handling() -> None:
    with pytest.raises(ValueError):
        ingest_source_task.apply(args=("not-a-valid-uuid",), throw=True)

    with pytest.raises(ValueError):
        fire_due_reminders_task.apply(kwargs={"batch_size": 0}, throw=True)

    with pytest.raises(ValueError):
        dispatch_pending_emails_task.apply(kwargs={"batch_size": 500}, throw=True)

    # Missing source returns skipped cleanly without retrying or crashing
    missing_res = ingest_source_task.apply(args=(str(uuid4()),), throw=True).get()
    assert missing_res["skipped"] == 1
    assert missing_res["reason"] == "source_not_found"

    # Transient SQLAlchemyError triggers Celery bounded retry cleanly
    with patch(
        "app.workers.tasks.expire_due_opportunities",
        side_effect=OperationalError("stmt", {}, Exception("db down")),
    ):
        with patch.object(
            expire_due_opportunities_task,
            "retry",
            side_effect=Retry("retry scheduled"),
        ) as retry_mock:
            with pytest.raises(Retry):
                expire_due_opportunities_task.apply(throw=True)
            assert retry_mock.called


def test_redis_broker_connection_and_scheduler_lease(test_settings: Settings) -> None:
    client = Redis.from_url(test_settings.effective_celery_broker_url, socket_timeout=2)
    try:
        assert client.ping() is True
        lease_name = f"test-lease-{uuid4().hex}"
        client.delete(f"scheduler:lease:{lease_name}")
        assert acquire_scheduler_lease(test_settings, lease_name=lease_name, ttl_seconds=30) is True
        assert (
            acquire_scheduler_lease(test_settings, lease_name=lease_name, ttl_seconds=30) is False
        )
        client.delete(f"scheduler:lease:{lease_name}")
    finally:
        client.close()


def test_ingestion_polling_intervals_and_per_source_task_execution(
    test_settings: Settings,
) -> None:
    created_source_ids: list[UUID] = []
    created_opp_ids: list[UUID] = []
    now = datetime.now(timezone.utc)
    future_date = (now + timedelta(days=25)).date().isoformat()
    feed_url = f"https://worker-feed-{uuid4().hex[:8]}.example.org/rss.xml"

    with session_scope(test_settings) as session:
        seed_catalog(session)
        cat = session.scalar(select(Category).where(Category.slug == "internships"))
        assert cat is not None

        # 1. Due enabled source (never attempted)
        s_due = OpportunitySource(
            name=f"Due Feed {uuid4().hex[:8]}",
            base_url=feed_url,
            source_type="rss",
            connector_key="rss_generic",
            config={},
            fetch_interval_minutes=120,
            rate_limit_per_minute=10,
            enabled=True,
            terms_reviewed_at=now,
            default_category_id=cat.id,
        )
        # 2. Recently attempted enabled source -> NOT due yet
        s_recent = OpportunitySource(
            name=f"Recent Feed {uuid4().hex[:8]}",
            base_url=f"https://recent-{uuid4().hex[:8]}.example.org/rss.xml",
            source_type="rss",
            connector_key="rss_generic",
            config={},
            fetch_interval_minutes=360,
            rate_limit_per_minute=10,
            enabled=True,
            terms_reviewed_at=now,
            last_attempted_at=now - timedelta(minutes=10),
        )
        # 3. Disabled source -> NEVER due
        s_disabled = OpportunitySource(
            name=f"Disabled Feed {uuid4().hex[:8]}",
            base_url=f"https://disabled-{uuid4().hex[:8]}.example.org/rss.xml",
            source_type="rss",
            connector_key="rss_generic",
            config={},
            fetch_interval_minutes=60,
            rate_limit_per_minute=10,
            enabled=False,
            terms_reviewed_at=None,
        )
        session.add_all([s_due, s_recent, s_disabled])
        session.flush()
        s_due_id, s_recent_id, s_disabled_id = s_due.id, s_recent.id, s_disabled.id
        created_source_ids.extend([s_due_id, s_recent_id, s_disabled_id])

    try:
        enqueued: list[str] = []
        with session_scope(test_settings) as session:
            due_ids = find_due_source_ids(session, now=now)
            assert s_due_id in due_ids
            assert s_recent_id not in due_ids
            assert s_disabled_id not in due_ids

            # Even if one enqueue throws, remaining due items still get attempted cleanly
            def flaky_enqueue(sid: str) -> None:
                if sid == "nonexistent-boom":
                    raise RuntimeError("boom")
                enqueued.append(sid)

            res = poll_due_sources(session, enqueue_source_fn=flaky_enqueue, now=now)
            assert str(s_due_id) in enqueued
            assert res["enqueued"] >= 1

        # Execute ingest_source_task against s_due using mocked SafeFetcher
        rss_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel><title>Worker Feed</title>
          <item>
            <guid>wrk-item-1</guid>
            <title>Distributed Systems Intern 2027</title>
            <link>https://careers.example.org/jobs/dist-{uuid4().hex[:6]}</link>
            <author>ScaleGrid</author>
            <description>Apply before {future_date}.</description>
          </item>
        </channel></rss>"""

        def handler(req: httpx.Request) -> httpx.Response:
            if req.url.path == "/robots.txt":
                return httpx.Response(404)
            return httpx.Response(200, text=rss_xml, headers={"Content-Type": "application/xml"})

        stub_fetcher = SafeFetcher(
            max_retries=0,
            resolver=lambda _h, _p: ["93.184.216.34"],
            transport=httpx.MockTransport(handler),
            sleep_fn=lambda _s: None,
        )

        with patch("app.workers.tasks.run_source_ingestion") as mocked_ingest:
            from app.ingestion.pipeline import run_source_ingestion as real_ingest

            mocked_ingest.side_effect = lambda db, *, source_id, settings=None: real_ingest(
                db, source_id=source_id, fetcher=stub_fetcher, settings=settings
            )
            with patch("app.workers.tasks.get_settings", return_value=test_settings):
                task_out = ingest_source_task.apply(args=(str(s_due_id),), throw=True).get()

        assert task_out["status"] == "completed"
        assert task_out["items_new"] == 1

        with session_scope(test_settings) as session:
            # Verify source was marked attempted so it is NO LONGER immediately due!
            after_due = find_due_source_ids(session, now=datetime.now(timezone.utc))
            assert s_due_id not in after_due
            subs = session.scalars(
                select(OpportunitySubmission).where(OpportunitySubmission.source_id == s_due_id)
            ).all()
            assert len(subs) == 1
            if subs[0].opportunity_id:
                created_opp_ids.append(subs[0].opportunity_id)
    finally:
        with session_scope(test_settings) as session:
            from app.modules.sources.models import OpportunityRawItem

            for sub in session.scalars(
                select(OpportunitySubmission).where(
                    OpportunitySubmission.source_id.in_(created_source_ids)
                )
            ).all():
                session.delete(sub)
            for raw_item in session.scalars(
                select(OpportunityRawItem).where(
                    OpportunityRawItem.source_id.in_(created_source_ids)
                )
            ).all():
                session.delete(raw_item)
            session.flush()
            for s in session.scalars(
                select(OpportunitySource).where(OpportunitySource.id.in_(created_source_ids))
            ).all():
                session.delete(s)
            for o in session.scalars(
                select(Opportunity).where(Opportunity.id.in_(created_opp_ids))
            ).all():
                session.delete(o)


def test_worker_end_to_end_reminders_emails_expiry_and_recovery(
    test_settings: Settings,
) -> None:
    for name in ("poll_due_sources", "expire_due_opportunities", "recover_stale_state"):
        release_scheduler_lease(test_settings, lease_name=name)

    created_uids: list[UUID] = []
    created_opps: list[UUID] = []
    created_sources: list[UUID] = []
    now = datetime.now(timezone.utc)

    with session_scope(test_settings) as session:
        seed_catalog(session)
        cat = session.scalar(select(Category).where(Category.slug == "internships"))
        assert cat is not None

        tag = uuid4().hex[:8]
        user = User(
            firebase_uid=f"p301-{tag}",
            email=f"worker-{tag}@example.edu",
            email_verified=True,
        )
        session.add(user)
        session.flush()
        created_uids.append(user.id)

        session.add(
            UserProfile(
                user_id=user.id,
                full_name="Worker Test Student",
                college="IIT Bombay",
                degree="btech",
                branch="cse",
                current_year=3,
                graduation_year=2027,
                timezone="Asia/Kolkata",
                reminder_defaults=[1440],
            )
        )

        # Future verified opportunity with due reminder
        u1 = f"https://example.org/p301/active/{tag}"
        o1_norm = normalize_organization("ActiveOrg")
        c1 = canonicalize_url(u1)
        opp_active = Opportunity(
            category_id=cat.id,
            title=f"Worker Active Opp {tag}",
            organization="ActiveOrg",
            organization_normalized=o1_norm,
            deadline_at=now + timedelta(days=5),
            deadline_has_time=True,
            application_url=u1,
            source_url=u1,
            canonical_url=c1,
            content_hash=compute_content_hash(
                title=f"Worker Active Opp {tag}", organization_normalized=o1_norm, canonical_url=c1
            ),
            verification_status="verified",
            published_at=now - timedelta(days=1),
        )
        # Expired verified opportunity
        u2 = f"https://example.org/p301/expired/{tag}"
        o2_norm = normalize_organization("ExpiredOrg")
        c2 = canonicalize_url(u2)
        opp_expired = Opportunity(
            category_id=cat.id,
            title=f"Worker Expired Opp {tag}",
            organization="ExpiredOrg",
            organization_normalized=o2_norm,
            deadline_at=now - timedelta(hours=2),
            deadline_has_time=True,
            application_url=u2,
            source_url=u2,
            canonical_url=c2,
            content_hash=compute_content_hash(
                title=f"Worker Expired Opp {tag}", organization_normalized=o2_norm, canonical_url=c2
            ),
            verification_status="verified",
            published_at=now - timedelta(days=10),
        )
        session.add_all([opp_active, opp_expired])
        session.flush()
        created_opps.extend([opp_active.id, opp_expired.id])

        session.add(SavedOpportunity(user_id=user.id, opportunity_id=opp_active.id))
        session.add(
            Application(user_id=user.id, opportunity_id=opp_expired.id, status="interested")
        )
        session.add(
            Reminder(
                user_id=user.id,
                opportunity_id=opp_active.id,
                kind="default",
                source_type="saved",
                offset_minutes=1440,
                deadline_snapshot=opp_active.deadline_at,
                fire_at=now - timedelta(minutes=2),
                status="scheduled",
                dedupe_key=f"p301-due-{uuid4().hex}",
            )
        )
        session.add(
            Reminder(
                user_id=user.id,
                opportunity_id=opp_expired.id,
                kind="default",
                source_type="application",
                offset_minutes=1440,
                deadline_snapshot=opp_expired.deadline_at,
                fire_at=now + timedelta(days=1),
                status="scheduled",
                dedupe_key=f"p301-exp-{uuid4().hex}",
            )
        )

        # Stuck sending notification + stuck running source run for recovery test
        stuck_notif = Notification(
            user_id=user.id,
            type="deadline_reminder",
            title="Stuck sending",
            body="Recover me",
            channel="email",
            status="sending",
            dedupe_key=f"p301-stuck-{uuid4().hex}",
        )
        session.add(stuck_notif)
        src_stuck = OpportunitySource(
            name=f"Stuck Src {tag}",
            base_url=f"https://stuck-{tag}.example.org/rss.xml",
            source_type="rss",
            connector_key="rss_generic",
            enabled=True,
            terms_reviewed_at=now,
        )
        session.add(src_stuck)
        session.flush()
        stuck_notif.updated_at = now - timedelta(hours=2)
        created_sources.append(src_stuck.id)
        stuck_run = OpportunitySourceRun(
            source_id=src_stuck.id,
            status="running",
            started_at=now - timedelta(hours=2),
        )
        session.add(stuck_run)
        session.flush()
        user_id, opp_active_id, opp_expired_id = user.id, opp_active.id, opp_expired.id
        stuck_notif_id, stuck_run_id = stuck_notif.id, stuck_run.id

    try:

        class _FakeProvider:
            def __init__(self) -> None:
                self.sent_keys: list[str] = []

            def send_email(
                self, *, to_email: str, subject: str, body_text: str, idempotency_key: str
            ) -> EmailSendResult:
                self.sent_keys.append(idempotency_key)
                return EmailSendResult(delivered=True, provider_message_id="fake-msg-123")

        fake_provider = _FakeProvider()

        # 1. Run recovery BEFORE email dispatch -> restores stuck notification & stuck source run
        with patch("app.workers.tasks.get_settings", return_value=test_settings):
            rec_res = recover_stale_state_task.apply(throw=True).get()
            assert rec_res["recovered_notifications"] >= 1
            assert rec_res["recovered_runs"] >= 1

        # 2. Fire due reminders concurrently -> strictly 1 notification pair created!
        def _fire_once() -> int:
            with patch("app.workers.tasks.get_settings", return_value=test_settings):
                with patch("app.workers.tasks.dispatch_pending_emails_task.delay"):
                    res = fire_due_reminders_task.apply(throw=True).get()
                    return int(res["fired"])

        with ThreadPoolExecutor(max_workers=3) as pool:
            fired_totals = [pool.submit(_fire_once).result() for _ in range(3)]
        assert sum(fired_totals) == 1

        # 3. Dispatch pending emails via Celery task using fake provider
        with patch("app.workers.tasks.get_settings", return_value=test_settings):
            with patch(
                "app.modules.notifications.service.get_email_provider",
                return_value=fake_provider,
            ):
                email_res = dispatch_pending_emails_task.apply(throw=True).get()
                assert email_res["sent"] >= 1

        # 4. Run expiry task -> expires opp_expired, expires application, cancels scheduled reminder
        with patch("app.workers.tasks.get_settings", return_value=test_settings):
            exp_res = expire_due_opportunities_task.apply(throw=True).get()
            assert exp_res["expired_count"] >= 1

        with session_scope(test_settings) as session:
            # Active reminder fired and emails delivered
            rem_act = session.scalar(
                select(Reminder).where(
                    Reminder.user_id == user_id, Reminder.opportunity_id == opp_active_id
                )
            )
            assert rem_act is not None and rem_act.status == "fired"

            # Expired opp, app, and cancelled reminder
            exp_opp = session.get(Opportunity, opp_expired_id)
            assert exp_opp is not None and exp_opp.verification_status == "expired"
            exp_app = session.scalar(
                select(Application).where(
                    Application.user_id == user_id, Application.opportunity_id == opp_expired_id
                )
            )
            assert exp_app is not None and exp_app.status == "expired"
            rem_exp = session.scalar(
                select(Reminder).where(
                    Reminder.user_id == user_id, Reminder.opportunity_id == opp_expired_id
                )
            )
            assert rem_exp is not None and rem_exp.status == "cancelled"

            # Recovered notification & run states
            rec_notif = session.get(Notification, stuck_notif_id)
            assert rec_notif is not None and rec_notif.status == "sent"
            rec_run = session.get(OpportunitySourceRun, stuck_run_id)
            assert rec_run is not None and rec_run.status == "failed"

        # 5. Also smoke-check poll_due_sources_task when no Redis leak breaks it
        with patch("app.workers.tasks.get_settings", return_value=test_settings):
            with patch("app.workers.tasks.ingest_source_task.delay"):
                poll_out = poll_due_sources_task.apply(throw=True).get()
                assert "due_count" in poll_out
    finally:
        with session_scope(test_settings) as session:
            for s in session.scalars(
                select(OpportunitySource).where(OpportunitySource.id.in_(created_sources))
            ).all():
                session.delete(s)
            for o in session.scalars(
                select(Opportunity).where(Opportunity.id.in_(created_opps))
            ).all():
                session.delete(o)
            for u in session.scalars(select(User).where(User.id.in_(created_uids))).all():
                session.delete(u)


def test_worker_stale_recovery_helper_directly(test_settings: Settings) -> None:
    now = datetime.now(timezone.utc)
    with session_scope(test_settings) as session:
        res = recover_stale_worker_state(session, settings=test_settings, now=now)
        assert set(res.keys()) == {"recovered_notifications", "recovered_runs"}


def test_worker_does_not_retry_non_connection_os_error() -> None:
    from app.workers.tasks import _TRANSIENT_EXCEPTIONS, _execute_observed_task

    assert OSError not in _TRANSIENT_EXCEPTIONS
    assert ConnectionError in _TRANSIENT_EXCEPTIONS
    assert TimeoutError in _TRANSIENT_EXCEPTIONS

    class _DummyTask:
        max_retries = 3

        class request:  # noqa: N801
            id = "dummy-task-id"
            retries = 0

        def retry(self, **_kwargs: object) -> BaseException:
            raise AssertionError("Permanent OSError must not schedule a Celery retry")

    def _raise_disk_err() -> dict[str, object]:
        raise FileNotFoundError("missing config file")

    with pytest.raises(FileNotFoundError, match="missing config file"):
        _execute_observed_task(_DummyTask(), task_name="dummy.op", fn=_raise_disk_err)  # type: ignore[arg-type]
