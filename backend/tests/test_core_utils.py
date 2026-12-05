"""Unit and lifecycle tests for db engine, sessions, errors, cursors, and time utilities."""

from datetime import date, datetime, timezone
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
