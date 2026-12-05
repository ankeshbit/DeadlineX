"""Unit tests for core config, logging, and health/readiness endpoints."""

import json
import logging

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.health import get_postgres_checker, get_redis_checker
from app.core.logging import JsonFormatter, request_id_ctx
from app.main import create_app


def test_healthz_returns_ok_and_request_id() -> None:
    app = create_app(Settings(app_env="test"))
    client = TestClient(app)

    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "deadlinex-api",
        "env": "test",
    }
    assert "X-Request-ID" in response.headers
    assert len(response.headers["X-Request-ID"]) > 0


def test_readyz_returns_200_when_dependencies_healthy() -> None:
    app = create_app(Settings(app_env="test"))
    app.dependency_overrides[get_postgres_checker] = lambda: lambda _s: True
    app.dependency_overrides[get_redis_checker] = lambda: lambda _s: True
    client = TestClient(app)

    response = client.get("/readyz")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "checks": {"postgres": "ok", "redis": "ok"},
    }


def test_readyz_returns_503_when_postgres_unhealthy() -> None:
    app = create_app(Settings(app_env="test"))
    app.dependency_overrides[get_postgres_checker] = lambda: lambda _s: False
    app.dependency_overrides[get_redis_checker] = lambda: lambda _s: True
    client = TestClient(app)

    response = client.get("/readyz")

    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "checks": {"postgres": "error", "redis": "ok"},
    }


def test_readyz_returns_503_when_redis_unhealthy() -> None:
    app = create_app(Settings(app_env="test"))
    app.dependency_overrides[get_postgres_checker] = lambda: lambda _s: True
    app.dependency_overrides[get_redis_checker] = lambda: lambda _s: False
    client = TestClient(app)

    response = client.get("/readyz")

    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "checks": {"postgres": "ok", "redis": "error"},
    }


def test_readyz_against_live_postgres_and_redis(test_settings: Settings) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        response = client.get("/readyz")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "checks": {"postgres": "ok", "redis": "ok"},
    }


def test_apps_with_different_database_settings_do_not_share_engines(
    test_settings: Settings,
) -> None:
    good_app = create_app(test_settings)
    bad_settings = test_settings.model_copy(
        update={
            "app_env": "test",
            "db_connect_timeout": 1,
            "database_url": "postgresql+psycopg://bad:bad@127.0.0.1:59999/unreachable",
        }
    )
    # Creating an app with unreachable DB settings must not connect eagerly on startup.
    bad_app = create_app(bad_settings)
    assert good_app.state.db_engine is None
    assert bad_app.state.db_engine is None

    with TestClient(good_app) as good_client, TestClient(bad_app) as bad_client:
        good_resp = good_client.get("/readyz")
        bad_resp = bad_client.get("/readyz")

        assert good_resp.status_code == 200
        assert good_resp.json()["checks"] == {"postgres": "ok", "redis": "ok"}

        assert bad_resp.status_code == 503
        assert bad_resp.json()["checks"] == {"postgres": "error", "redis": "ok"}
        assert good_app.state.db_engine is not bad_app.state.db_engine
        assert good_app.state.db_engine_url == test_settings.database_url
        assert bad_app.state.db_engine_url == bad_settings.database_url

        # Re-querying good_app after bad_app remains unaffected.
        assert good_client.get("/readyz").status_code == 200


def test_settings_parses_cors_and_dsn() -> None:
    settings = Settings(
        cors_origins="http://localhost:5173, https://deadlinex.pages.dev ",
        database_url="postgresql+psycopg://user:pass@localhost:5432/db",
        firebase_auth_emulator_host="",
    )

    assert settings.cors_origin_list == [
        "http://localhost:5173",
        "https://deadlinex.pages.dev",
    ]
    assert settings.sqlalchemy_psycopg_dsn == "postgresql://user:pass@localhost:5432/db"
    assert settings.firebase_auth_emulator_host is None


def test_json_formatter_includes_request_id_and_extra_fields() -> None:
    formatter = JsonFormatter()
    token = request_id_ctx.set("req-123")
    try:
        record = logging.LogRecord(
            name="app.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="hello world",
            args=(),
            exc_info=None,
        )
        record.duration_ms = 4.2
        rendered = json.loads(formatter.format(record))
    finally:
        request_id_ctx.reset(token)

    assert rendered["level"] == "INFO"
    assert rendered["logger"] == "app.test"
    assert rendered["message"] == "hello world"
    assert rendered["request_id"] == "req-123"
    assert rendered["duration_ms"] == 4.2
    assert "timestamp" in rendered
