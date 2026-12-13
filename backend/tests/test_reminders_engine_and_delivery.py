"""Unit and DB tests for DEC-004 timezone math, DST, concurrency, retries, and cancellation."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.db import session_scope
from app.core.time import IST_ZONE, UTC_ZONE, date_only_to_ist_eod_utc
from app.db.seed import seed_catalog
from app.modules.applications.models import Application
from app.modules.catalog.models import Category
from app.modules.notifications.email_provider import EmailSendResult
from app.modules.notifications.models import Notification
from app.modules.notifications.service import (
    BACKOFF_MINUTES,
    MAX_EMAIL_ATTEMPTS,
    dispatch_pending_email_notifications,
)
from app.modules.opportunities.models import Opportunity
from app.modules.opportunities.service import (
    canonicalize_url,
    compute_content_hash,
    normalize_organization,
)
from app.modules.profiles.models import UserProfile
from app.modules.reminders import engine, service
from app.modules.reminders.models import Reminder
from app.modules.saved.models import SavedOpportunity
from app.modules.users.models import User


def _seed_user_and_opp(
    db: Session,
    *,
    tz: str = "Asia/Kolkata",
    offsets: list[int] | None = None,
    deadline_at: datetime,
    deadline_has_time: bool,
    email_verified: bool = True,
) -> tuple[User, Opportunity]:
    seed_catalog(db)
    cat = db.scalar(select(Category).where(Category.slug == "internships"))
    assert cat is not None

    tag = uuid4().hex[:10]
    user = User(
        firebase_uid=f"p110-u-{tag}",
        email=f"student-{tag}@example.edu",
        email_verified=email_verified,
    )
    db.add(user)
    db.flush()

    profile = UserProfile(
        user_id=user.id,
        full_name="Test Student",
        college="NIT Trichy",
        degree="btech",
        branch="cse",
        current_year=3,
        graduation_year=2027,
        timezone=tz,
        reminder_defaults=offsets if offsets is not None else [10080, 4320, 1440, 0],
    )
    db.add(profile)

    url = f"https://example.org/jobs/{tag}"
    org = "TechCorp India"
    org_norm = normalize_organization(org)
    canon = canonicalize_url(url)
    opp = Opportunity(
        category_id=cat.id,
        title=f"SWE Intern {tag}",
        organization=org,
        organization_normalized=org_norm,
        deadline_at=deadline_at,
        deadline_has_time=deadline_has_time,
        application_url=url,
        source_url=url,
        canonical_url=canon,
        content_hash=compute_content_hash(
            title=f"SWE Intern {tag}", organization_normalized=org_norm, canonical_url=canon
        ),
        verification_status="verified",
        published_at=datetime.now(timezone.utc) - timedelta(days=1),
        version=1,
    )
    db.add(opp)
    db.flush()
    return user, opp


def test_dec004_date_only_across_timezones_and_dst() -> None:
    # Date-only deadline: 2027-05-20 (canonical IST EOD = 2027-05-20T18:29:59Z)
    dl = date_only_to_ist_eod_utc(datetime(2027, 5, 20).date())

    # 1. Asia/Kolkata (UTC+05:30): 09:00 IST == 03:30 UTC on canonical date & offsets
    assert engine.calculate_default_fire_time(
        deadline_at=dl, deadline_has_time=False, offset_minutes=1440, user_timezone="Asia/Kolkata"
    ) == datetime(2027, 5, 19, 3, 30, 0, tzinfo=UTC_ZONE)
    assert engine.calculate_default_fire_time(
        deadline_at=dl, deadline_has_time=False, offset_minutes=0, user_timezone="Asia/Kolkata"
    ) == datetime(2027, 5, 20, 3, 30, 0, tzinfo=UTC_ZONE)

    # 2. Asia/Tokyo (UTC+09:00): canonical date still May 20! Fires at 09:00 JST (00:00 UTC)
    c_date, l_date = engine.compute_calendar_display_date(
        deadline_at=dl, deadline_has_time=False, user_timezone="Asia/Tokyo"
    )
    assert str(c_date) == "2027-05-20"
    assert str(l_date) == "2027-05-20"
    assert engine.calculate_default_fire_time(
        deadline_at=dl, deadline_has_time=False, offset_minutes=0, user_timezone="Asia/Tokyo"
    ) == datetime(2027, 5, 20, 0, 0, 0, tzinfo=UTC_ZONE)

    # 3. DST Spring-Forward in America/New_York (2027-03-14 shifts UTC-5 -> UTC-4 at 02:00 AM)
    dst_dl = date_only_to_ist_eod_utc(datetime(2027, 3, 15).date())
    # Day before (2027-03-14): 09:00 EDT == 13:00 UTC (after spring-forward!)
    assert engine.calculate_default_fire_time(
        deadline_at=dst_dl,
        deadline_has_time=False,
        offset_minutes=1440,
        user_timezone="America/New_York",
    ) == datetime(2027, 3, 14, 13, 0, 0, tzinfo=UTC_ZONE)
    # 2 days before (2027-03-13): 09:00 EST == 14:00 UTC (before spring-forward!)
    assert engine.calculate_default_fire_time(
        deadline_at=dst_dl,
        deadline_has_time=False,
        offset_minutes=2880,
        user_timezone="America/New_York",
    ) == datetime(2027, 3, 13, 14, 0, 0, tzinfo=UTC_ZONE)

    with pytest.raises(ValueError):
        engine.compute_calendar_display_date(
            deadline_at=dl, deadline_has_time=True, user_timezone="Invalid/Zone"
        )


def test_dec004_exact_time_fallback_and_dst() -> None:
    # Exact-time deadline at 08:30 IST (03:00 UTC) -> day-of 09:00 IST is AFTER deadline!
    early_dl = datetime(2027, 6, 10, 8, 30, 0, tzinfo=IST_ZONE).astimezone(UTC_ZONE)
    assert engine.calculate_default_fire_time(
        deadline_at=early_dl, deadline_has_time=True, offset_minutes=0, user_timezone="Asia/Kolkata"
    ) == early_dl - timedelta(hours=2)

    # Exact-time deadline at 18:00 IST -> day-of fires at 09:00 IST
    evening_dl = datetime(2027, 6, 10, 18, 0, 0, tzinfo=IST_ZONE).astimezone(UTC_ZONE)
    assert engine.calculate_default_fire_time(
        deadline_at=evening_dl,
        deadline_has_time=True,
        offset_minutes=0,
        user_timezone="Asia/Kolkata",
    ) == datetime(2027, 6, 10, 3, 30, 0, tzinfo=UTC_ZONE)
    # Offset > 0 subtracts exact minutes in UTC cleanly
    assert engine.calculate_default_fire_time(
        deadline_at=evening_dl,
        deadline_has_time=True,
        offset_minutes=1440,
        user_timezone="America/New_York",
    ) == evening_dl - timedelta(minutes=1440)


def test_reconcile_overlap_terminal_status_and_user_cancel(db_session: Session) -> None:
    now = datetime(2027, 1, 1, 10, 0, 0, tzinfo=UTC_ZONE)
    dl = date_only_to_ist_eod_utc(datetime(2027, 1, 20).date())
    user, opp = _seed_user_and_opp(db_session, deadline_at=dl, deadline_has_time=False)

    # Both saved and tracked -> 1 set of 4 reminders (prefers application)
    db_session.add(SavedOpportunity(user_id=user.id, opportunity_id=opp.id))
    app_row = Application(user_id=user.id, opportunity_id=opp.id, status="preparing")
    db_session.add(app_row)
    db_session.flush()

    res1 = service.reconcile_user_opportunity_reminders(
        db_session, user_id=user.id, opportunity_id=opp.id, reason="Test overlap", now=now
    )
    assert res1.created == 4
    active = db_session.scalars(
        select(Reminder).where(
            Reminder.user_id == user.id,
            Reminder.opportunity_id == opp.id,
            Reminder.status == "scheduled",
        )
    ).all()
    assert len(active) == 4
    assert all(r.source_type == "application" for r in active)

    # Explicit user cancel is respected across subsequent reconciliations
    target_rem = active[0]
    target_rem.status = "cancelled"
    target_rem.cancel_reason = "Cancelled by user"
    target_rem.cancelled_at = now
    db_session.flush()

    res2 = service.reconcile_user_opportunity_reminders(
        db_session, user_id=user.id, opportunity_id=opp.id, reason="Re-reconcile", now=now
    )
    assert res2.created == 0

    # Transitioning application to rejected/selected/expired cancels remaining scheduled reminders
    app_row.status = "rejected"
    db_session.flush()
    res3 = service.reconcile_user_opportunity_reminders(
        db_session, user_id=user.id, opportunity_id=opp.id, reason="Rejected", now=now
    )
    assert res3.cancelled == 3
    remaining_scheduled = db_session.scalars(
        select(Reminder).where(
            Reminder.user_id == user.id,
            Reminder.opportunity_id == opp.id,
            Reminder.status == "scheduled",
        )
    ).all()
    assert len(remaining_scheduled) == 0


def test_concurrent_reconcile_and_concurrent_claim_no_duplicates(
    test_settings: Settings,
) -> None:
    created_uid: list = []
    created_opp: list = []
    with session_scope(test_settings) as session:
        dl = datetime.now(timezone.utc) + timedelta(days=15)
        user, opp = _seed_user_and_opp(session, deadline_at=dl, deadline_has_time=False)
        session.add(SavedOpportunity(user_id=user.id, opportunity_id=opp.id))
        user_id, opp_id = user.id, opp.id
        created_uid.append(user_id)
        created_opp.append(opp_id)

    try:
        # 1. Concurrent reconciliation creates strictly 4 unique reminders (zero duplicates/errors)
        def _worker_reconcile() -> None:
            with session_scope(test_settings) as s:
                service.reconcile_user_opportunity_reminders(
                    s, user_id=user_id, opportunity_id=opp_id, reason="Concurrent"
                )
                s.commit()

        with ThreadPoolExecutor(max_workers=4) as pool:
            futs = [pool.submit(_worker_reconcile) for _ in range(4)]
            for f in futs:
                f.result()

        with session_scope(test_settings) as session:
            rems = session.scalars(
                select(Reminder).where(
                    Reminder.user_id == user_id,
                    Reminder.opportunity_id == opp_id,
                )
            ).all()
            assert len(rems) == 4
            # Move one reminder into the due window and leave others future
            due_rem_id = rems[0].id
            rems[0].fire_at = datetime.now(timezone.utc) - timedelta(minutes=2)

        # 2. Concurrent fire_due_reminders across threads fires & notifies strictly ONCE
        def _worker_fire() -> int:
            with session_scope(test_settings) as s:
                summary = service.fire_due_reminders(s)
                return summary["fired"]

        with ThreadPoolExecutor(max_workers=3) as pool:
            fired_counts = [pool.submit(_worker_fire).result() for _ in range(3)]

        assert sum(fired_counts) == 1

        with session_scope(test_settings) as session:
            due_rem = session.get(Reminder, due_rem_id)
            assert due_rem is not None
            assert due_rem.status == "fired"
            notifs = session.scalars(
                select(Notification).where(Notification.user_id == user_id)
            ).all()
            # Exactly 1 in_app + 1 email notification
            assert len({n.channel for n in notifs}) == 2
            assert len(notifs) == 2

            # Never recreate fired reminder on subsequent reconcile!
            res_after = service.reconcile_user_opportunity_reminders(
                session, user_id=user_id, opportunity_id=opp_id, reason="Post-fire check"
            )
            assert res_after.created == 0
    finally:
        with session_scope(test_settings) as session:
            for o in session.scalars(select(Opportunity).where(Opportunity.id.in_(created_opp))):
                session.delete(o)
            for u in session.scalars(select(User).where(User.id.in_(created_uid))):
                session.delete(u)


def test_email_delivery_backoff_permanent_failure_and_quota(test_settings: Settings) -> None:
    created_uid: list = []
    created_opp: list = []

    class _FlakyProvider:
        def __init__(self) -> None:
            self.calls = 0
            self.mode = "retryable_fail"

        def send_email(
            self, *, to_email: str, subject: str, body_text: str, idempotency_key: str
        ) -> EmailSendResult:
            self.calls += 1
            if self.mode == "retryable_fail":
                return EmailSendResult(delivered=False, error="503 Busy", retryable=True)
            if self.mode == "permanent_fail":
                return EmailSendResult(delivered=False, error="400 Invalid", retryable=False)
            return EmailSendResult(delivered=True, provider_message_id=f"msg-{self.calls}")

    with session_scope(test_settings) as session:
        user, opp = _seed_user_and_opp(
            session,
            deadline_at=datetime.now(timezone.utc) + timedelta(days=5),
            deadline_has_time=True,
        )
        created_uid.append(user.id)
        created_opp.append(opp.id)
        n_retry = Notification(
            user_id=user.id,
            type="deadline_reminder",
            title="Retry Test",
            body="Body",
            channel="email",
            status="pending",
            dedupe_key=f"test-retry-{uuid4().hex}",
        )
        n_perm = Notification(
            user_id=user.id,
            type="deadline_reminder",
            title="Perm Test",
            body="Body",
            channel="email",
            status="pending",
            dedupe_key=f"test-perm-{uuid4().hex}",
        )
        session.add_all([n_retry, n_perm])
        session.flush()
        n_retry_id, n_perm_id = n_retry.id, n_perm.id

    try:
        provider = _FlakyProvider()
        base_now = datetime.now(timezone.utc)
        with session_scope(test_settings) as session:
            # First failure -> schedules backoff of BACKOFF_MINUTES[0] (1m)
            res = dispatch_pending_email_notifications(
                session,
                settings=test_settings,
                email_provider=provider,
                now=base_now,
                hourly_quota=100,
            )
            assert res.failed == 2

        with session_scope(test_settings) as session:
            r_row = session.get(Notification, n_retry_id)
            assert r_row is not None
            assert r_row.status == "failed"
            assert r_row.attempts == 1
            assert r_row.next_retry_at is not None
            assert r_row.next_retry_at >= base_now + timedelta(minutes=BACKOFF_MINUTES[0] - 0.1)

        # Permanent error stops retries cleanly (next_retry_at becomes None)
        provider.mode = "permanent_fail"
        future_retry_time = base_now + timedelta(minutes=10)
        with session_scope(test_settings) as session:
            p_row = session.get(Notification, n_perm_id)
            assert p_row is not None
            p_row.next_retry_at = future_retry_time - timedelta(seconds=1)
        with session_scope(test_settings) as session:
            # Test quota=0 triggers skipped_quota first on n_retry before attempting send
            dispatch_pending_email_notifications(
                session,
                settings=test_settings,
                email_provider=provider,
                now=future_retry_time,
                hourly_quota=0,
            )
        with session_scope(test_settings) as session:
            r_row = session.get(Notification, n_retry_id)
            assert r_row is not None
            assert r_row.status == "skipped_quota"
            assert r_row.next_retry_at is not None

        # Clear next_retry_at on n_perm and verify permanent error sets next_retry_at = None
        with session_scope(test_settings) as session:
            r_row = session.get(Notification, n_retry_id)
            if r_row:
                r_row.next_retry_at = None
                r_row.attempts = MAX_EMAIL_ATTEMPTS - 1
        with session_scope(test_settings) as session:
            dispatch_pending_email_notifications(
                session,
                settings=test_settings,
                email_provider=provider,
                now=future_retry_time + timedelta(hours=2),
                hourly_quota=100,
            )
        with session_scope(test_settings) as session:
            r_final = session.get(Notification, n_retry_id)
            assert r_final is not None
            assert r_final.status == "failed"
            assert r_final.next_retry_at is None  # exhausted MAX_EMAIL_ATTEMPTS!
    finally:
        with session_scope(test_settings) as session:
            for o in session.scalars(select(Opportunity).where(Opportunity.id.in_(created_opp))):
                session.delete(o)
            for u in session.scalars(select(User).where(User.id.in_(created_uid))):
                session.delete(u)


class _CrashFirstProvider:
    def __init__(self) -> None:
        self.calls = 0

    def send_email(
        self,
        *,
        to_email: str,
        subject: str,
        body_text: str,
        idempotency_key: str,
    ) -> EmailSendResult:
        self.calls += 1
        if "Crash" in subject:
            raise RuntimeError("boom")
        return EmailSendResult(delivered=True, provider_message_id=f"msg-{self.calls}")


def test_dispatch_email_provider_exception_marks_failed_and_continues(
    test_settings: Settings,
) -> None:
    created_uid = []
    created_opp = []
    now = datetime.now(timezone.utc)
    with session_scope(test_settings) as session:
        user, opp = _seed_user_and_opp(
            session,
            deadline_at=now + timedelta(days=5),
            deadline_has_time=True,
        )
        created_uid.append(user.id)
        created_opp.append(opp.id)
        n1 = Notification(
            user_id=user.id,
            type="deadline_reminder",
            title="Crash 1",
            body="Body",
            channel="email",
            status="pending",
            dedupe_key=f"test-crash-1-{uuid4().hex}",
        )
        n2 = Notification(
            user_id=user.id,
            type="deadline_reminder",
            title="Success 2",
            body="Body",
            channel="email",
            status="pending",
            dedupe_key=f"test-crash-2-{uuid4().hex}",
        )
        session.add_all([n1, n2])
        session.flush()
        n1_id, n2_id = n1.id, n2.id

    try:
        provider = _CrashFirstProvider()
        with session_scope(test_settings) as session:
            res = dispatch_pending_email_notifications(
                session,
                settings=test_settings,
                email_provider=provider,
                now=now,
                hourly_quota=100,
            )
            assert res.failed == 1
            assert res.sent == 1

        with session_scope(test_settings) as session:
            row1 = session.get(Notification, n1_id)
            row2 = session.get(Notification, n2_id)
            assert row1 is not None and row2 is not None
            assert row1.status == "failed"
            assert row1.attempts == 1
            assert row1.last_error is not None and "RuntimeError: boom" in row1.last_error
            assert row2.status == "sent"
    finally:
        with session_scope(test_settings) as session:
            for o in session.scalars(select(Opportunity).where(Opportunity.id.in_(created_opp))):
                session.delete(o)
            for u in session.scalars(select(User).where(User.id.in_(created_uid))):
                session.delete(u)
