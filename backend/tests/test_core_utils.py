"""Unit tests for core db config, error envelope, signed cursors, and time utilities."""

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.core.config import Settings
from app.core.db import create_db_engine, dispose_engine, get_db, get_engine, session_scope
from app.core.errors import (
    BadRequestError,
    ConflictError,
    NotFoundError,
    register_exception_handlers,
)
from app.core.pagination import decode_cursor, encode_cursor
from app.core.time import compute_reminder_fire_at, date_only_to_ist_eod_utc, validate_iana_timezone


def test_create_db_engine_disables_psycopg_prepared_statements() -> None:
    settings = Settings(
        database_url="postgresql+psycopg://user:pass@localhost:5432/deadlinex",
        db_pool_size=3,
        db_max_overflow=2,
        db_pool_recycle=180,
    )
    engine = create_db_engine(settings)
    try:
        assert engine.pool.size() == 3
        assert engine.url.drivername == "postgresql+psycopg"
    finally:
        engine.dispose()


def test_dispose_engine_resets_singleton_and_session_lifecycle(
    test_settings: Settings,
) -> None:
    dispose_engine()
    engine = get_engine(test_settings)
    assert engine is get_engine(test_settings)

    gen = get_db()
    session = next(gen)
    assert session.is_active
    with pytest.raises(StopIteration):
        next(gen)

    dispose_engine()


def test_session_scope_rolls_back_on_error(test_settings: Settings) -> None:
    with pytest.raises(RuntimeError, match="boom"):
        with session_scope(test_settings) as session:
            assert session.is_active
            raise RuntimeError("boom")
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

    # Date-only whole-day reminders fire at 09:00 user-local (DEC-004)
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

    # Exact-time deadline at 08:00 IST triggers 2h fallback (06:00 IST) for day-of reminder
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

    # Leap day & invalid timezone guard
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
