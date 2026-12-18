"""P3-02 production readiness, SSRF pinning, rate limiting, and account deletion tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from firebase_admin import auth as firebase_auth
from redis import Redis
from sqlalchemy import delete, select

from app.core.config import Settings, validate_runtime_settings
from app.core.db import session_scope
from app.core.rate_limit import (
    _LOCAL_COUNTERS,
    _MAX_LOCAL_COUNTERS,
    _enforce_local_limit,
    reset_local_rate_limits,
    warn_unconfigured_proxy_if_detected,
)
from app.core.security import (
    AppError,
    FirebaseAccountLifecycleManager,
    TokenVerifier,
    VerifiedFirebaseClaims,
    allow_public,
    get_account_lifecycle_manager,
    get_token_verifier,
)
from app.db.seed import seed_catalog
from app.ingestion.connectors.base import ConnectorConfigError, get_connector
from app.ingestion.fetcher import (
    SafeFetcher,
    SSRFBlockedError,
    _SSRFPinnedNetworkBackend,
    validate_public_http_url,
)
from app.main import create_app
from app.modules.admin.models import AuditLog
from app.modules.catalog.models import Category
from app.modules.notifications.email_provider import get_email_provider
from app.modules.opportunities.models import Opportunity
from app.modules.saved.models import SavedOpportunity
from app.modules.sources.models import OpportunitySource, OpportunitySourceRun
from app.modules.sources.repository import get_latest_runs_for_sources
from app.modules.sources.schemas import SourceCreateIn
from app.modules.users.models import User
from app.modules.users.service import delete_my_account


class _StubVerifier(TokenVerifier):
    def __init__(self) -> None:
        self.tokens: dict[str, VerifiedFirebaseClaims] = {}
        self.revoked_tokens: set[str] = set()

    def verify_id_token(
        self, id_token: str, *, check_revoked: bool = False
    ) -> VerifiedFirebaseClaims:
        if check_revoked and id_token in self.revoked_tokens:
            from app.core.errors import UnauthorizedError

            raise UnauthorizedError("Token has been revoked", code="invalid_token")
        claims = self.tokens.get(id_token)
        if claims is None:
            from app.core.errors import UnauthorizedError

            raise UnauthorizedError("Invalid authentication token", code="invalid_token")
        return claims


class _FakeAccountManager:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.deleted_uids: list[str] = []

    def revoke_and_delete_user(self, *, firebase_uid: str) -> None:
        if self.fail:
            raise AppError(
                "Unable to complete identity provider deletion; please retry.",
                code="identity_provider_error",
                status_code=502,
            )
        self.deleted_uids.append(firebase_uid)


def test_validate_runtime_settings_rejects_insecure_staging_and_production() -> None:
    strong_secret = "a" * 40
    # Valid production config passes cleanly
    validate_runtime_settings(
        Settings(
            app_env="production",
            cors_origins="https://deadlinex.in",
            cursor_signing_secret=strong_secret,
            firebase_project_id="deadlinex-prod",
            firebase_auth_emulator_host=None,
            email_provider="resend",
            resend_api_key="re_live_example",
            db_echo=False,
        )
    )

    with pytest.raises(ValueError, match="CORS_ORIGINS"):
        validate_runtime_settings(Settings(app_env="local", cors_origins="*"))

    with pytest.raises(ValueError, match="FIREBASE_AUTH_EMULATOR_HOST"):
        validate_runtime_settings(
            Settings(
                app_env="production",
                cors_origins="https://deadlinex.in",
                cursor_signing_secret=strong_secret,
                firebase_project_id="deadlinex-prod",
                firebase_auth_emulator_host="localhost:9099",
                email_provider="smtp",
            )
        )

    with pytest.raises(ValueError, match="CURSOR_SIGNING_SECRET"):
        validate_runtime_settings(
            Settings(
                app_env="staging",
                cors_origins="https://staging.deadlinex.in",
                cursor_signing_secret="replace-with-local-dev-cursor-secret",
                firebase_project_id="deadlinex-staging",
                firebase_auth_emulator_host=None,
                email_provider="smtp",
            )
        )

    with pytest.raises(ValueError, match="RESEND_API_KEY"):
        validate_runtime_settings(
            Settings(
                app_env="production",
                cors_origins="https://deadlinex.in",
                cursor_signing_secret=strong_secret,
                firebase_project_id="deadlinex-prod",
                firebase_auth_emulator_host=None,
                email_provider="resend",
                resend_api_key=None,
            )
        )

    with pytest.raises(RuntimeError, match="RESEND_API_KEY"):
        get_email_provider(
            Settings(
                app_env="production",
                cors_origins="https://deadlinex.in",
                cursor_signing_secret=strong_secret,
                firebase_project_id="deadlinex-prod",
                firebase_auth_emulator_host=None,
                email_provider="resend",
                resend_api_key=None,
            )
        )


def test_security_headers_body_limits_request_id_and_error_sanitization(
    test_settings: Settings,
) -> None:
    tiny_settings = test_settings.model_copy(
        update={
            "app_env": "test",
            "max_request_body_bytes": 4096,
        }
    )
    app = create_app(tiny_settings)

    @app.get("/_test/boom", dependencies=[Depends(allow_public)])
    def _boom() -> dict[str, str]:
        raise RuntimeError("postgresql+psycopg://secret_user:secret_pass@db/prod SELECT * FROM x")

    client = TestClient(app, raise_server_exceptions=False)

    # Normal health check carries security headers and rejects malicious X-Request-ID
    res = client.get("/healthz", headers={"X-Request-ID": "bad\r\nid with spaces"})
    assert res.status_code == 200
    assert res.headers["X-Content-Type-Options"] == "nosniff"
    assert res.headers["X-Frame-Options"] == "DENY"
    assert res.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert "\r" not in res.headers["X-Request-ID"]
    assert " " not in res.headers["X-Request-ID"]

    # Oversized body rejected cleanly before parsing
    oversized_res = client.post("/v1/auth/sync", json={"pad": "x" * 5000})
    assert oversized_res.status_code == 413
    assert oversized_res.json()["error"]["code"] == "payload_too_large"

    # Unhandled 500 masks internal SQL/secrets/stack traces
    boom_res = client.get("/_test/boom")
    assert boom_res.status_code == 500
    assert "secret_pass" not in boom_res.text
    assert "SELECT *" not in boom_res.text
    assert boom_res.json()["error"]["code"] == "internal_error"

    # Excessive pagination / malformed query values rejected cleanly
    assert client.get("/v1/opportunities?limit=500").status_code == 422
    assert client.get("/v1/opportunities?work_mode=teleport").status_code == 422
    assert client.get("/v1/opportunities/not-a-uuid").status_code == 401 or 422


def test_ssrf_pinned_network_backend_ports_and_connector_bounds() -> None:
    with pytest.raises(SSRFBlockedError, match="Disallowed target port"):
        validate_public_http_url(
            "http://example.org:6379/info",
            resolver=lambda _h, _p: ["93.184.216.34"],
        )

    # Pinned network backend blocks a DNS-rebound private IP at socket connect time
    backend_rebound = _SSRFPinnedNetworkBackend(
        resolver=lambda _h, _p: ["169.254.169.254"],
    )
    with pytest.raises(SSRFBlockedError, match="private or prohibited"):
        backend_rebound.connect_tcp("rebound.example.org", 443)

    # Pinned network backend passes the validated IP literal (not hostname) to super().connect_tcp
    observed_hosts: list[tuple[str, int]] = []

    def _fake_super_connect(
        _self: Any,
        host: str,
        port: int,
        **_kwargs: Any,
    ) -> str:
        observed_hosts.append((host, port))
        return "mock-stream"  # type: ignore[return-value]

    backend_valid = _SSRFPinnedNetworkBackend(
        allowed_domains=["example.org"],
        resolver=lambda _h, _p: ["93.184.216.34"],
    )
    with patch("httpcore.SyncBackend.connect_tcp", _fake_super_connect):
        stream = backend_valid.connect_tcp("feeds.example.org", 443)
        assert stream == "mock-stream"
    assert observed_hosts == [("93.184.216.34", 443)]

    fetcher = SafeFetcher(
        allowed_domains=["example.org"], resolver=lambda _h, _p: ["93.184.216.34"]
    )
    with fetcher._build_client() as built_client:
        assert built_client._trust_env is False

    # Connector max_items validation & schema config size guard
    for conn_key, valid_base in (
        ("json_api_generic", {"fields": {"title": "name"}}),
        ("html_selector", {"selectors": {"item": "div", "title": "h2"}}),
    ):
        conn = get_connector(conn_key)
        with pytest.raises(ConnectorConfigError, match="max_items"):
            conn.validate_config({**valid_base, "max_items": 500})
        with pytest.raises(ConnectorConfigError, match="max_items"):
            conn.validate_config({**valid_base, "max_items": True})

    with pytest.raises(ValueError, match="nesting depth"):
        SourceCreateIn(
            name="Deep Source",
            base_url="https://example.org/feed.json",
            source_type="api",
            config={"fields": {"title": "name"}, "nested": {"a": {"b": {"c": {"d": {"e": 1}}}}}},
        )


def test_rate_limits_429_headers_account_deletion_and_admin_isolation(
    test_settings: Settings,
) -> None:
    reset_local_rate_limits()
    strict_settings = test_settings.model_copy(
        update={
            "app_env": "test",
            "rate_limit_auth_sync_max_requests": 2,
            "rate_limit_auth_sync_window_seconds": 60,
            "rate_limit_discovery_max_requests": 3,
            "rate_limit_discovery_window_seconds": 60,
        }
    )
    verifier = _StubVerifier()
    fake_mgr = _FakeAccountManager(fail=False)

    app = create_app(strict_settings)
    app.dependency_overrides[get_token_verifier] = lambda: verifier
    app.dependency_overrides[get_account_lifecycle_manager] = lambda: fake_mgr

    suffix = uuid4().hex[:8]
    uid_student = f"p302-stu-{suffix}"
    uid_other = f"p302-oth-{suffix}"
    tok_student = f"tok-stu-{suffix}"
    tok_other = f"tok-oth-{suffix}"
    tok_revoked = f"tok-rev-{suffix}"
    verifier.tokens[tok_student] = VerifiedFirebaseClaims(
        uid=uid_student,
        email=f"stu-{suffix}@example.edu.in",
        email_verified=True,
        name="Student One",
    )
    verifier.tokens[tok_other] = VerifiedFirebaseClaims(
        uid=uid_other,
        email=f"oth-{suffix}@example.edu.in",
        email_verified=True,
        name="Student Two",
    )
    verifier.revoked_tokens.add(tok_revoked)

    created_user_ids: list[UUID] = []
    created_opp_ids: list[UUID] = []

    redis_client = Redis.from_url(strict_settings.redis_url)
    try:
        with TestClient(app) as client:
            # 1) Auth sync rate limit (max=2) -> 3rd returns 429 with Retry-After header
            assert (
                client.post(
                    "/v1/auth/sync", headers={"Authorization": f"Bearer {tok_student}"}
                ).status_code
                == 200
            )
            assert (
                client.post(
                    "/v1/auth/sync", headers={"Authorization": f"Bearer {tok_student}"}
                ).status_code
                == 200
            )
            limited_sync = client.post(
                "/v1/auth/sync", headers={"Authorization": f"Bearer {tok_student}"}
            )
            assert limited_sync.status_code == 429
            assert limited_sync.json()["error"]["code"] == "rate_limited"
            assert int(limited_sync.headers["Retry-After"]) >= 1

            # Sync second student too
            sync_other = client.post(
                "/v1/auth/sync", headers={"Authorization": f"Bearer {tok_other}"}
            )
            assert sync_other.status_code == 200
            other_id = UUID(sync_other.json()["id"])
            created_user_ids.append(other_id)

            me_stu = client.get("/v1/me", headers={"Authorization": f"Bearer {tok_student}"})
            assert me_stu.status_code == 200
            student_id = UUID(me_stu.json()["id"])
            created_user_ids.append(student_id)

            # 2) Revoked token rejected cleanly everywhere
            assert (
                client.request(
                    "DELETE",
                    "/v1/me",
                    headers={"Authorization": f"Bearer {tok_revoked}"},
                    json={"confirm": "DELETE"},
                ).status_code
                == 401
            )

            # 3) Normal student cannot call admin endpoints (403)
            assert (
                client.get(
                    "/v1/admin/sources", headers={"Authorization": f"Bearer {tok_student}"}
                ).status_code
                == 403
            )
            assert (
                client.post(
                    "/v1/admin/opportunities",
                    headers={"Authorization": f"Bearer {tok_student}"},
                    json={"title": "Hack"},
                ).status_code
                == 403
            )

            # 4) Discovery rate limiting returns 429 with Retry-After
            headers_other = {"Authorization": f"Bearer {tok_other}"}
            for _ in range(3):
                assert client.get("/v1/opportunities", headers=headers_other).status_code == 200
            limited_disc = client.get("/v1/opportunities", headers=headers_other)
            assert limited_disc.status_code == 429
            assert "Retry-After" in limited_disc.headers

            # 5) Create saved item for student so we verify cascading deletion
            with session_scope(strict_settings) as db:
                cat = db.scalar(select(Category).limit(1))
                if cat is None:
                    seed_catalog(db)
                    cat = db.scalar(select(Category).limit(1))
                assert cat is not None
                opp = Opportunity(
                    category_id=cat.id,
                    title="Deletion Check Internship",
                    organization="Check Org",
                    organization_normalized="check org",
                    application_url=f"https://example.org/del-{suffix}",
                    source_url=f"https://example.org/del-{suffix}",
                    canonical_url=f"https://example.org/del-{suffix}",
                    verification_status="verified",
                    published_at=datetime.now(timezone.utc),
                    version=1,
                )
                db.add(opp)
                db.flush()
                created_opp_ids.append(opp.id)
                db.add(SavedOpportunity(user_id=student_id, opportunity_id=opp.id))

            # Wrong confirmation rejected cleanly
            assert (
                client.request(
                    "DELETE",
                    "/v1/me",
                    headers={"Authorization": f"Bearer {tok_student}"},
                    json={"confirm": "NO"},
                ).status_code
                == 422
            )

            # Partial failure (502) keeps status='deleted' so logins stay blocked & retry works
            fake_mgr.fail = True
            fail_del = client.request(
                "DELETE",
                "/v1/me",
                headers={"Authorization": f"Bearer {tok_student}"},
                json={"confirm": "DELETE"},
            )
            assert fail_del.status_code == 502
            with session_scope(strict_settings) as db:
                pending_user = db.get(User, student_id)
                assert pending_user is not None
                assert pending_user.status == "deleted"

            assert (
                client.get("/v1/me", headers={"Authorization": f"Bearer {tok_student}"}).status_code
                == 401
            )

            # Retry finishes Firebase deletion + DB hard-delete idempotently without duplicate audit
            fake_mgr.fail = False
            with session_scope(strict_settings) as db:
                delete_my_account(db, user_id=student_id, account_manager=fake_mgr)
            assert fake_mgr.deleted_uids == [uid_student]

            assert (
                client.get("/v1/me", headers={"Authorization": f"Bearer {tok_student}"}).status_code
                == 401
            )

            with session_scope(strict_settings) as db:
                assert db.get(User, student_id) is None
                assert (
                    db.scalar(
                        select(SavedOpportunity).where(SavedOpportunity.user_id == student_id)
                    )
                    is None
                )
                audits = db.scalars(
                    select(AuditLog).where(
                        AuditLog.entity_type == "user",
                        AuditLog.entity_id == student_id,
                        AuditLog.action == "account_deleted",
                    )
                ).all()
                assert len(audits) == 1
                audit = audits[0]
                assert audit.actor_user_id is None
                assert audit.ip is None
                assert audit.user_agent is None
                # Ensure no email/uid leaked in audit JSONB
                assert suffix not in str(audit.after)
    finally:
        for pattern in (
            "ratelimit:auth_sync:*",
            "ratelimit:discovery_read:*",
            "ratelimit:account_delete:*",
        ):
            keys = list(redis_client.keys(pattern))
            if keys:
                redis_client.delete(*keys)
        redis_client.close()
        with session_scope(strict_settings) as db:
            for uid in created_user_ids:
                db.execute(delete(AuditLog).where(AuditLog.entity_id == uid))
                db.execute(delete(User).where(User.id == uid))
            for oid in created_opp_ids:
                db.execute(delete(Opportunity).where(Opportunity.id == oid))


def test_firebase_lifecycle_adapter_treats_missing_user_idempotently(
    test_settings: Settings,
) -> None:
    mgr = FirebaseAccountLifecycleManager(test_settings.model_copy(update={"app_env": "test"}))
    with (
        patch("app.core.security._get_or_init_firebase_app", return_value=object()),
        patch(
            "app.core.security.firebase_auth.revoke_refresh_tokens",
            side_effect=firebase_auth.UserNotFoundError("gone"),
        ),
    ):
        mgr.revoke_and_delete_user(firebase_uid="already-gone-uid")


def test_get_latest_runs_for_sources_returns_single_latest_row_per_source(
    test_settings: Settings,
) -> None:
    suffix = uuid4().hex[:8]
    created_source_id: UUID | None = None
    try:
        with session_scope(test_settings) as db:
            now = datetime.now(timezone.utc)
            src = OpportunitySource(
                name=f"DistinctTest-{suffix}",
                base_url=f"https://example.org/rss-{suffix}.xml",
                source_type="rss",
                connector_key="rss_generic",
                config={},
                enabled=False,
            )
            db.add(src)
            db.flush()
            created_source_id = src.id

            old_run = OpportunitySourceRun(
                source_id=src.id,
                started_at=now - timedelta(hours=2),
                finished_at=now - timedelta(hours=2),
                status="failed",
            )
            new_run = OpportunitySourceRun(
                source_id=src.id,
                started_at=now - timedelta(minutes=5),
                finished_at=now - timedelta(minutes=4),
                status="completed",
            )
            db.add_all([old_run, new_run])
            db.flush()

            latest = get_latest_runs_for_sources(db, source_ids=[src.id])
            assert list(latest.keys()) == [src.id]
            assert latest[src.id].id == new_run.id
            assert latest[src.id].status == "completed"
    finally:
        if created_source_id is not None:
            with session_scope(test_settings) as db:
                db.execute(
                    delete(OpportunitySource).where(OpportunitySource.id == created_source_id)
                )


def test_local_rate_limit_prunes_expired_and_caps_memory() -> None:
    import time as _time

    reset_local_rate_limits()
    try:
        now = _time.monotonic()
        # Fill with expired entries up to the cap; next insert must prune them.
        for i in range(_MAX_LOCAL_COUNTERS):
            _LOCAL_COUNTERS[f"expired:{i}"] = (1, now - 10.0)
        _enforce_local_limit("fresh:1", scope="test", max_requests=5, window_seconds=60)
        assert len(_LOCAL_COUNTERS) == 1
        assert "fresh:1" in _LOCAL_COUNTERS

        # Fill with active entries up to the cap; earliest-expiring entry is evicted.
        now = _time.monotonic()
        for i in range(_MAX_LOCAL_COUNTERS - 1):
            _LOCAL_COUNTERS[f"active:{i}"] = (1, now + 30.0 + i)
        assert len(_LOCAL_COUNTERS) == _MAX_LOCAL_COUNTERS
        _enforce_local_limit("active:overflow", scope="test", max_requests=5, window_seconds=60)
        assert len(_LOCAL_COUNTERS) == _MAX_LOCAL_COUNTERS
        assert "fresh:1" in _LOCAL_COUNTERS or "active:overflow" in _LOCAL_COUNTERS
        assert "active:overflow" in _LOCAL_COUNTERS
    finally:
        reset_local_rate_limits()


def test_account_deletion_db_commit_failure_after_firebase_has_no_orphan(
    test_settings: Settings,
) -> None:
    suffix = uuid4().hex[:8]
    uid = f"del-commit-fail-{suffix}"
    user_id: UUID | None = None

    class _RecordingManager:
        def __init__(self) -> None:
            self.calls: list[str] = []

        def revoke_and_delete_user(self, *, firebase_uid: str) -> None:
            self.calls.append(firebase_uid)

    class _FakeVerifier:
        def verify_id_token(
            self, _token: str, *, check_revoked: bool = True
        ) -> VerifiedFirebaseClaims:
            assert check_revoked is True
            return VerifiedFirebaseClaims(
                uid=uid,
                email=f"orphan-{suffix}@example.edu",
                email_verified=True,
                name="Orphan Check",
            )

    mgr = _RecordingManager()
    try:
        with session_scope(test_settings) as db:
            user = User(firebase_uid=uid, email=f"orphan-{suffix}@example.edu", status="active")
            db.add(user)
            db.flush()
            user_id = user.id

        assert user_id is not None

        with session_scope(test_settings) as db:
            original_commit = db.commit
            commit_count = 0

            def _fail_second_commit() -> None:
                nonlocal commit_count
                commit_count += 1
                if commit_count == 2:
                    raise RuntimeError("simulated post-firebase commit failure")
                original_commit()

            with patch.object(db, "commit", side_effect=_fail_second_commit):
                with pytest.raises(RuntimeError, match="simulated post-firebase commit failure"):
                    delete_my_account(db, user_id=user_id, account_manager=mgr)

        # Firebase deleted, status='deleted' committed so logins/API fail 401 -> no active orphan!
        assert mgr.calls == [uid]
        with session_scope(test_settings) as db:
            persisted = db.get(User, user_id)
            assert persisted is not None
            assert persisted.status == "deleted"

        app = create_app(test_settings)
        app.dependency_overrides[get_token_verifier] = lambda: _FakeVerifier()
        with TestClient(app) as client:
            assert client.get("/v1/me", headers={"Authorization": "Bearer any"}).status_code == 401

        # Idempotent retry finishes DB hard-delete without duplicating PII-free audit log
        with session_scope(test_settings) as db:
            delete_my_account(db, user_id=user_id, account_manager=mgr)

        with session_scope(test_settings) as db:
            assert db.get(User, user_id) is None
            audits = db.scalars(
                select(AuditLog).where(
                    AuditLog.entity_type == "user",
                    AuditLog.entity_id == user_id,
                    AuditLog.action == "account_deleted",
                )
            ).all()
            assert len(audits) == 1
    finally:
        if user_id is not None:
            with session_scope(test_settings) as db:
                db.execute(delete(AuditLog).where(AuditLog.entity_id == user_id))
                db.execute(delete(User).where(User.id == user_id))


def test_proxy_header_warning_triggered_in_staging_when_unset(
    caplog: pytest.LogCaptureFixture,
) -> None:
    import logging

    from starlette.requests import Request as StarletteRequest

    reset_local_rate_limits()
    rate_logger = logging.getLogger("app.core.rate_limit")
    rate_logger.addHandler(caplog.handler)
    try:
        staging_unset = Settings(
            _env_file=None,
            app_env="staging",
            cors_origins="https://staging.deadlinex.in",
            cursor_signing_secret="s" * 40,
            firebase_auth_emulator_host=None,
            forwarded_allow_ips=None,
        )
        scope = {
            "type": "http",
            "method": "GET",
            "path": "/healthz",
            "headers": [(b"x-forwarded-for", b"203.0.113.10")],
        }
        req = StarletteRequest(scope)
        caplog.clear()
        with caplog.at_level("WARNING", logger="app.core.rate_limit"):
            warn_unconfigured_proxy_if_detected(req, staging_unset)
        assert any("FORWARDED_ALLOW_IPS is unset" in r.message for r in caplog.records)
    finally:
        rate_logger.removeHandler(caplog.handler)
        reset_local_rate_limits()
