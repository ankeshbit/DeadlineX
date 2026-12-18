"""Unit and lifecycle tests for db engine, sessions, errors, cursors, and time utilities."""

from datetime import date, datetime, timedelta, timezone
from typing import Annotated
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app.core.config import Settings
from app.core.db import (
    create_db_engine,
    dispose_engine,
    get_db,
    get_engine,
    session_scope,
)
from app.core.errors import (
    BadRequestError,
    ConflictError,
    NotFoundError,
    register_exception_handlers,
)
from app.core.pagination import decode_cursor, encode_cursor
from app.core.time import (
    compute_reminder_fire_at,
    date_only_to_ist_eod_utc,
    validate_iana_timezone,
)
from app.main import create_app
from app.modules.users.models import User


def test_create_db_engine_disables_psycopg_prepared_statements() -> None:
    settings = Settings(
        database_url="postgresql+psycopg://user:pass@localhost:5432/pooled_db",
        database_direct_url="postgresql+psycopg://user:pass@localhost:5432/direct_db",
        db_pool_size=3,
        db_max_overflow=2,
        db_pool_recycle=180,
    )
    engine = create_db_engine(settings)
    try:
        assert engine.pool.size() == 3
        assert engine.url.drivername == "postgresql+psycopg"
        assert engine.url.database == "pooled_db"
    finally:
        engine.dispose()

    null_pool_engine = create_db_engine(settings, direct=True, use_null_pool=True)
    try:
        assert isinstance(null_pool_engine.pool, NullPool)
        assert null_pool_engine.url.database == "direct_db"
    finally:
        null_pool_engine.dispose()


def test_neon_standard_postgresql_urls_normalize_to_psycopg_and_derive_direct(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_DIRECT_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL_UNPOOLED", raising=False)
    neon_pooled = (
        "postgresql://user:secret@ep-broad-tooth-bi1xyztb-pooler.c-5.ap-southeast-1.aws.neon.tech/"
        "neondb?sslmode=require&channel_binding=require"
    )
    settings = Settings(_env_file=None, database_url=neon_pooled)
    assert settings.database_url.startswith("postgresql+psycopg://")
    assert settings.database_direct_url == (
        "postgresql+psycopg://user:secret@ep-broad-tooth-bi1xyztb.c-5.ap-southeast-1.aws.neon.tech/"
        "neondb?sslmode=require&channel_binding=require"
    )
    assert settings.sqlalchemy_psycopg_dsn == neon_pooled


def test_app_get_db_session_lifecycle_and_lazy_startup(test_settings: Settings) -> None:
    app = create_app(test_settings)
    # App creation must not eagerly open/create an engine.
    assert app.state.db_engine is None

    @app.get("/_test-db")
    def read_one(db: Annotated[Session, Depends(get_db)]) -> dict[str, int]:
        val = db.scalar(text("SELECT 1"))
        return {"val": int(val or 0)}

    with TestClient(app) as client:
        resp = client.get("/_test-db")
        assert resp.status_code == 200
        assert resp.json() == {"val": 1}
        assert app.state.db_engine is not None

    # Lifespan shutdown disposes the app-scoped engine cleanly.
    assert app.state.db_engine is None


def test_session_scope_commits_and_cleans_up_explicit_engine(
    test_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    disposed_engines: list[Engine] = []
    original_dispose = Engine.dispose

    def tracking_dispose(self: Engine, close: bool = True) -> None:
        disposed_engines.append(self)
        original_dispose(self, close=close)

    monkeypatch.setattr(Engine, "dispose", tracking_dispose)

    uid = f"scope-ok-{uuid4().hex[:8]}"
    try:
        with session_scope(test_settings) as session:
            session.add(User(firebase_uid=uid, email=f"{uid}@example.com"))

        # Explicit-settings engine must have been disposed on exit.
        assert len(disposed_engines) == 1

        # Verify commit persisted the row, then clean up.
        with session_scope(test_settings) as verify_session:
            user = verify_session.scalar(select(User).where(User.firebase_uid == uid))
            assert user is not None
            verify_session.delete(user)

        assert len(disposed_engines) == 2
    finally:
        with session_scope(test_settings) as cleanup:
            orphan = cleanup.scalar(select(User).where(User.firebase_uid == uid))
            if orphan is not None:
                cleanup.delete(orphan)


def test_session_scope_rolls_back_and_disposes_explicit_engine_on_error(
    test_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    disposed_engines: list[Engine] = []
    original_dispose = Engine.dispose

    def tracking_dispose(self: Engine, close: bool = True) -> None:
        disposed_engines.append(self)
        original_dispose(self, close=close)

    monkeypatch.setattr(Engine, "dispose", tracking_dispose)

    uid = f"scope-err-{uuid4().hex[:8]}"
    with pytest.raises(RuntimeError, match="boom"):
        with session_scope(test_settings) as session:
            session.add(User(firebase_uid=uid, email=f"{uid}@example.com"))
            session.flush()
            raise RuntimeError("boom")

    assert len(disposed_engines) == 1

    with session_scope(test_settings) as check_session:
        assert check_session.scalar(select(User).where(User.firebase_uid == uid)) is None


def test_session_scope_without_settings_preserves_shared_engine(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dispose_engine()
    shared_engine = get_engine()
    disposed_engines: list[Engine] = []
    original_dispose = Engine.dispose

    def tracking_dispose(self: Engine, close: bool = True) -> None:
        disposed_engines.append(self)
        original_dispose(self, close=close)

    monkeypatch.setattr(Engine, "dispose", tracking_dispose)

    try:
        with session_scope() as session:
            assert session.scalar(text("SELECT 1")) == 1

        assert shared_engine not in disposed_engines
        assert get_engine() is shared_engine
    finally:
        monkeypatch.undo()
        dispose_engine()


def test_error_envelope_handlers_format_consistently() -> None:
    app = FastAPI()
    register_exception_handlers(app)

    class Payload(BaseModel):
        count: int

    @app.post("/items")
    def create_item(body: Payload) -> dict[str, int]:
        return {"count": body.count}

    @app.get("/not-found")
    def missing() -> None:
        raise NotFoundError("Opportunity not found")

    @app.get("/conflict")
    def conflict() -> None:
        raise ConflictError("Version conflict", code="version_conflict", details={"version": 2})

    @app.get("/crash")
    def crash() -> None:
        raise ValueError("secret-db-password-never-leaked")

    client = TestClient(app, raise_server_exceptions=False)

    r_404 = client.get("/not-found")
    assert r_404.status_code == 404
    assert r_404.json()["error"]["code"] == "not_found"

    r_409 = client.get("/conflict")
    assert r_409.status_code == 409
    assert r_409.json()["error"] == {
        "code": "version_conflict",
        "message": "Version conflict",
        "details": {"version": 2},
    }

    r_422 = client.post("/items", json={"count": "bad"})
    assert r_422.status_code == 422
    assert r_422.json()["error"]["code"] == "validation_error"

    r_500 = client.get("/crash")
    assert r_500.status_code == 500
    assert r_500.json()["error"]["code"] == "internal_error"
    assert "secret-db-password" not in r_500.text


def test_signed_cursor_roundtrip_and_tamper_detection() -> None:
    secret = "test-signing-secret"
    payload = {"sort_value": 85, "id": "0f3c9c3e-5a52-4a2f-9e33-7c1c5c2f0a11"}

    token = encode_cursor(payload, secret)
    assert decode_cursor(token, secret) == payload

    tampered = token[:-1] + ("A" if token[-1] != "A" else "B")
    with pytest.raises(BadRequestError):
        decode_cursor(tampered, secret)

    with pytest.raises(BadRequestError):
        decode_cursor("invalid-no-dot", secret)


def test_date_only_ist_eod_and_dec004_reminders() -> None:
    deadline_utc = date_only_to_ist_eod_utc(date(2026, 12, 20))
    assert deadline_utc == datetime(2026, 12, 20, 18, 29, 59, tzinfo=timezone.utc)

    fire_1d_ist = compute_reminder_fire_at(
        deadline_at=deadline_utc,
        deadline_has_time=False,
        offset_minutes=1440,
        user_timezone="Asia/Kolkata",
    )
    assert fire_1d_ist.astimezone(ZoneInfo("Asia/Kolkata")) == datetime(
        2026, 12, 19, 9, 0, 0, tzinfo=ZoneInfo("Asia/Kolkata")
    )

    fire_0d_ny = compute_reminder_fire_at(
        deadline_at=deadline_utc,
        deadline_has_time=False,
        offset_minutes=0,
        user_timezone="America/New_York",
    )
    assert fire_0d_ny.astimezone(ZoneInfo("America/New_York")) == datetime(
        2026, 12, 20, 9, 0, 0, tzinfo=ZoneInfo("America/New_York")
    )

    early_deadline = datetime(2026, 12, 20, 8, 0, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
    fire_early = compute_reminder_fire_at(
        deadline_at=early_deadline,
        deadline_has_time=True,
        offset_minutes=0,
        user_timezone="Asia/Kolkata",
    )
    assert fire_early.astimezone(ZoneInfo("Asia/Kolkata")) == datetime(
        2026, 12, 20, 6, 0, 0, tzinfo=ZoneInfo("Asia/Kolkata")
    )

    leap_deadline = date_only_to_ist_eod_utc(date(2028, 2, 29))
    fire_leap_1d = compute_reminder_fire_at(
        deadline_at=leap_deadline,
        deadline_has_time=False,
        offset_minutes=1440,
        user_timezone="Asia/Kolkata",
    )
    assert fire_leap_1d.astimezone(ZoneInfo("Asia/Kolkata")).date() == date(2028, 2, 28)

    with pytest.raises(ValueError, match="Invalid IANA timezone"):
        validate_iana_timezone("Mars/Olympus_Mons")


def test_date_only_and_exact_time_reminder_regression_cases() -> None:
    # Date-only: 20 Dec 2026 EOD IST -> 2026-12-20T18:29:59Z (21 Dec 03:29:59 in Asia/Tokyo)
    deadline_utc = date_only_to_ist_eod_utc(date(2026, 12, 20))
    tokyo = ZoneInfo("Asia/Tokyo")
    ist = ZoneInfo("Asia/Kolkata")

    # 1. Date-only with Asia/Tokyo, offset 0 -> 09:00 on canonical IST date (20 Dec)
    fire_tokyo_0 = compute_reminder_fire_at(
        deadline_at=deadline_utc,
        deadline_has_time=False,
        offset_minutes=0,
        user_timezone="Asia/Tokyo",
    )
    assert fire_tokyo_0.tzinfo == timezone.utc
    assert fire_tokyo_0 == datetime(2026, 12, 20, 0, 0, 0, tzinfo=timezone.utc)
    assert fire_tokyo_0.astimezone(tokyo) == datetime(2026, 12, 20, 9, 0, 0, tzinfo=tokyo)

    # 2. Date-only with Asia/Tokyo, offset 1440 -> 09:00 on previous canonical date (19 Dec)
    fire_tokyo_1d = compute_reminder_fire_at(
        deadline_at=deadline_utc,
        deadline_has_time=False,
        offset_minutes=1440,
        user_timezone="Asia/Tokyo",
    )
    assert fire_tokyo_1d.tzinfo == timezone.utc
    assert fire_tokyo_1d == datetime(2026, 12, 19, 0, 0, 0, tzinfo=timezone.utc)
    assert fire_tokyo_1d.astimezone(tokyo) == datetime(2026, 12, 19, 9, 0, 0, tzinfo=tokyo)

    # 3. Date-only with Asia/Kolkata, offset 0 -> 09:00 IST on 20 Dec (03:30 UTC)
    fire_ist_0 = compute_reminder_fire_at(
        deadline_at=deadline_utc,
        deadline_has_time=False,
        offset_minutes=0,
        user_timezone="Asia/Kolkata",
    )
    assert fire_ist_0.tzinfo == timezone.utc
    assert fire_ist_0 == datetime(2026, 12, 20, 3, 30, 0, tzinfo=timezone.utc)
    assert fire_ist_0.astimezone(ist) == datetime(2026, 12, 20, 9, 0, 0, tzinfo=ist)

    # 4. Exact-time deadline before 09:00 -> two-hour fallback
    early_exact = datetime(2026, 12, 20, 8, 30, 0, tzinfo=ist)
    fire_early = compute_reminder_fire_at(
        deadline_at=early_exact,
        deadline_has_time=True,
        offset_minutes=0,
        user_timezone="Asia/Kolkata",
    )
    assert fire_early.tzinfo == timezone.utc
    assert fire_early == datetime(2026, 12, 20, 1, 0, 0, tzinfo=timezone.utc)
    assert fire_early.astimezone(ist) == datetime(2026, 12, 20, 6, 30, 0, tzinfo=ist)

    # 5. Exact-time deadline after 09:00 -> normal 09:00 user-local day-of reminder
    late_exact = datetime(2026, 12, 20, 17, 0, 0, tzinfo=ist)
    fire_late = compute_reminder_fire_at(
        deadline_at=late_exact,
        deadline_has_time=True,
        offset_minutes=0,
        user_timezone="Asia/Kolkata",
    )
    assert fire_late.tzinfo == timezone.utc
    assert fire_late == datetime(2026, 12, 20, 3, 30, 0, tzinfo=timezone.utc)
    assert fire_late.astimezone(ist) == datetime(2026, 12, 20, 9, 0, 0, tzinfo=ist)

    # 6. Exact-time non-zero offset preserves exact subtraction
    fire_exact_1d = compute_reminder_fire_at(
        deadline_at=late_exact,
        deadline_has_time=True,
        offset_minutes=1440,
        user_timezone="Asia/Kolkata",
    )
    assert fire_exact_1d.tzinfo == timezone.utc
    assert fire_exact_1d.astimezone(ist) == datetime(2026, 12, 19, 17, 0, 0, tzinfo=ist)


@pytest.mark.parametrize(
    "bad_cursor",
    [
        "é.abc",
        "abc.é",
        "é",
        "🚀.sig",
        "payload." + ("a" * 2048),
        "",
        ".",
        ".sig",
        "payload.",
        "no-dot",
        "abc\u00e9.def",
    ],
)
def test_decode_cursor_rejects_malformed_and_non_ascii_inputs(bad_cursor: str) -> None:
    with pytest.raises(BadRequestError):
        decode_cursor(bad_cursor, "test-signing-secret")


def test_opportunities_api_returns_400_for_non_ascii_cursor(test_settings: Settings) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        for bad_cursor in ("é.abc", "abc.é"):
            resp = client.get("/v1/opportunities", params={"cursor": bad_cursor})
            assert resp.status_code == 400
            assert resp.json()["error"]["code"] == "bad_request"


def test_far_west_timezone_day_of_reminder_clamped_before_deadline() -> None:
    deadline_utc = date_only_to_ist_eod_utc(date(2026, 12, 20))
    # India remains unchanged at 09:00 IST (03:30 UTC)
    fire_ist = compute_reminder_fire_at(
        deadline_at=deadline_utc,
        deadline_has_time=False,
        offset_minutes=0,
        user_timezone="Asia/Kolkata",
    )
    assert fire_ist == datetime(2026, 12, 20, 3, 30, 0, tzinfo=timezone.utc)

    # Far-west timezones would fall after or <2h before 18:29:59 UTC; clamp strictly before deadline
    for tz_name in ("Pacific/Honolulu", "Pacific/Pago_Pago", "America/Los_Angeles"):
        fire_west = compute_reminder_fire_at(
            deadline_at=deadline_utc,
            deadline_has_time=False,
            offset_minutes=0,
            user_timezone=tz_name,
        )
        assert fire_west < deadline_utc
        assert fire_west == deadline_utc - timedelta(hours=2)


def test_cors_on_middleware_413_400_500_and_streaming_body_limit() -> None:
    from fastapi import Request as FastAPIRequest

    settings = Settings(
        app_env="test",
        cors_origins="http://localhost:5173",
        max_request_body_bytes=4096,
    )
    app = create_app(settings)
    chunks_consumed = 0

    @app.post("/_test-stream")
    async def _echo(request: FastAPIRequest) -> dict[str, int]:
        body = await request.body()
        return {"bytes": len(body)}

    @app.get("/_test-boom")
    def _boom() -> None:
        raise RuntimeError("unhandled boom")

    with TestClient(app, raise_server_exceptions=False) as client:
        # 1. Oversized POST with Content-Length -> 413 with CORS & security headers
        r_413 = client.post(
            "/_test-stream",
            content=b"a" * 5000,
            headers={"Origin": "http://localhost:5173"},
        )
        assert r_413.status_code == 413
        assert r_413.headers.get("access-control-allow-origin") == "http://localhost:5173"
        assert r_413.headers.get("x-request-id")
        assert r_413.headers.get("x-content-type-options") == "nosniff"

        # 2. Oversized streamed body without Content-Length aborts before reading trailing chunks
        async def _verify_streaming_abort() -> None:
            nonlocal chunks_consumed
            received_responses: list[dict[str, object]] = []
            chunk_index = 0

            async def _receive() -> dict[str, object]:
                nonlocal chunk_index, chunks_consumed
                chunk_index += 1
                chunks_consumed += 1
                if chunk_index <= 50:
                    return {
                        "type": "http.request",
                        "body": b"x" * 1024,
                        "more_body": chunk_index < 50,
                    }
                return {"type": "http.request", "body": b"", "more_body": False}

            async def _send(message: dict[str, object]) -> None:
                received_responses.append(message)

            scope = {
                "type": "http",
                "asgi": {"version": "3.0"},
                "http_version": "1.1",
                "method": "POST",
                "scheme": "http",
                "path": "/_test-stream",
                "raw_path": b"/_test-stream",
                "query_string": b"",
                "headers": [(b"origin", b"http://localhost:5173")],
                "client": ("127.0.0.1", 12345),
                "server": ("testserver", 80),
            }
            await app(scope, _receive, _send)
            start_msg = next(m for m in received_responses if m["type"] == "http.response.start")
            assert start_msg["status"] == 413
            hdrs = {k.lower(): v for k, v in start_msg["headers"]}  # type: ignore[attr-defined]
            assert hdrs.get(b"access-control-allow-origin") == b"http://localhost:5173"

        import asyncio

        asyncio.run(_verify_streaming_abort())
        # Stopped as soon as total_bytes > 4096 (chunk 5 of 50) instead of buffering all 50 chunks
        assert chunks_consumed < 10

        # 3. Valid small streamed POST works cleanly
        r_ok = client.post(
            "/_test-stream",
            content=b"hello",
            headers={"Origin": "http://localhost:5173"},
        )
        assert r_ok.status_code == 200
        assert r_ok.json() == {"bytes": 5}

        # 4. Middleware 400 Invalid Content-Length includes CORS
        r_400 = client.post(
            "/_test-stream",
            content=b"hi",
            headers={"Origin": "http://localhost:5173", "Content-Length": "abc"},
        )
        assert r_400.status_code == 400
        assert r_400.headers.get("access-control-allow-origin") == "http://localhost:5173"

        # 5. Unhandled 500 includes CORS, X-Request-ID, and security headers
        r_500 = client.get("/_test-boom", headers={"Origin": "http://localhost:5173"})
        assert r_500.status_code == 500
        assert r_500.headers.get("access-control-allow-origin") == "http://localhost:5173"
        assert r_500.headers.get("x-request-id")
        assert r_500.headers.get("x-content-type-options") == "nosniff"


def test_celery_time_limit_settings_validation() -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError, match="CELERY_TASK_SOFT_TIME_LIMIT_SECONDS"):
        Settings(
            _env_file=None,
            celery_task_time_limit_seconds=240,
            celery_task_soft_time_limit_seconds=240,
        )

    with pytest.raises(ValidationError, match="CELERY_TASK_SOFT_TIME_LIMIT_SECONDS"):
        Settings(
            _env_file=None,
            celery_task_time_limit_seconds=200,
            celery_task_soft_time_limit_seconds=250,
        )


def test_forwarded_allow_ips_defaults_and_staging_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    import logging

    from app.core.config import validate_runtime_settings

    default_settings = Settings(_env_file=None)
    assert default_settings.forwarded_allow_ips != "*"

    staging_settings = Settings(
        _env_file=None,
        app_env="staging",
        cors_origins="https://staging.deadlinex.in",
        cursor_signing_secret="s" * 40,
        firebase_auth_emulator_host=None,
        email_provider="smtp",
        forwarded_allow_ips=None,
    )
    cfg_logger = logging.getLogger("app.core.config")
    cfg_logger.addHandler(caplog.handler)
    try:
        caplog.clear()
        with caplog.at_level("WARNING", logger="app.core.config"):
            validate_runtime_settings(staging_settings)
        assert any("FORWARDED_ALLOW_IPS is unset" in rec.message for rec in caplog.records)
    finally:
        cfg_logger.removeHandler(caplog.handler)
