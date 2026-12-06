"""Tests for P4-04 MINIMUM_AGE configuration safety, validation, persistence, and export."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError as PydanticValidationError
from sqlalchemy import delete

from app.core.config import Settings, get_settings
from app.core.db import session_scope
from app.core.rate_limit import reset_local_rate_limits
from app.core.security import (
    TokenVerifier,
    VerifiedFirebaseClaims,
    get_account_lifecycle_manager,
    get_token_verifier,
)
from app.main import create_app
from app.modules.admin.models import AuditLog
from app.modules.users.models import User


class _StubVerifier(TokenVerifier):
    def __init__(self, claims_by_token: dict[str, VerifiedFirebaseClaims]) -> None:
        self._claims = claims_by_token

    def verify_id_token(
        self, id_token: str, *, check_revoked: bool = False
    ) -> VerifiedFirebaseClaims:
        return self._claims[id_token]


class _NoopLifecycleManager:
    def revoke_and_delete_user(self, *, firebase_uid: str) -> None:
        return None


def test_minimum_age_defaults_to_none_and_rejects_invalid_thresholds() -> None:
    default_settings = Settings()
    assert default_settings.minimum_age is None
    assert Settings(minimum_age="").minimum_age is None  # type: ignore[arg-type]
    assert Settings(minimum_age="   ").minimum_age is None  # type: ignore[arg-type]

    for invalid in ("unknown", "TBD", "17.5", "0", "-5", "12", "101", 12, 101, True):
        with pytest.raises(PydanticValidationError):
            Settings(minimum_age=invalid)  # type: ignore[arg-type]

    assert Settings(minimum_age="17").minimum_age == 17  # type: ignore[arg-type]
    assert Settings(minimum_age=18).minimum_age == 18


def test_auth_sync_when_minimum_age_unset_does_not_activate_arbitrary_threshold(
    test_settings: Settings,
) -> None:
    reset_local_rate_limits()
    disabled_settings = test_settings.model_copy(update={"minimum_age": None})
    tag = uuid4().hex[:8]
    uid = f"age-disabled-{tag}"
    email = f"age-disabled-{tag}@example.edu.in"
    token = f"tok-{tag}"
    verifier = _StubVerifier(
        {
            token: VerifiedFirebaseClaims(
                uid=uid,
                email=email,
                email_verified=True,
                name="Disabled Age Test",
            )
        }
    )

    app = create_app(disabled_settings)
    app.dependency_overrides[get_settings] = lambda: disabled_settings
    app.dependency_overrides[get_token_verifier] = lambda: verifier
    app.dependency_overrides[get_account_lifecycle_manager] = lambda: _NoopLifecycleManager()

    created_user_id: UUID | None = None
    try:
        with TestClient(app) as client:
            # Even if age_confirmed=True is sent while MINIMUM_AGE is unconfirmed,
            # backend must not invent or persist an arbitrary minimum age.
            sync_res = client.post(
                "/v1/auth/sync",
                headers={"Authorization": f"Bearer {token}"},
                json={"age_confirmed": True},
            )
            assert sync_res.status_code == 200
            body = sync_res.json()
            created_user_id = UUID(body["id"])
            assert body["age_confirmed_at"] is None
            assert body["age_confirmed_minimum"] is None

            me_res = client.get("/v1/me", headers={"Authorization": f"Bearer {token}"})
            assert me_res.status_code == 200
            assert me_res.json()["age_confirmed_at"] is None
            assert me_res.json()["age_confirmed_minimum"] is None
    finally:
        if created_user_id is not None:
            with session_scope(disabled_settings) as session:
                session.execute(
                    delete(AuditLog).where(
                        (AuditLog.actor_user_id == created_user_id)
                        | (AuditLog.entity_id == created_user_id)
                    )
                )
                row = session.get(User, created_user_id)
                if row is not None:
                    session.delete(row)


def test_auth_sync_enforces_and_persists_minimum_age_when_configured(
    test_settings: Settings,
) -> None:
    reset_local_rate_limits()
    configured_settings = test_settings.model_copy(update={"minimum_age": 18})
    tag = uuid4().hex[:8]
    uid = f"age-enabled-{tag}"
    email = f"age-enabled-{tag}@example.edu.in"
    token = f"tok-en-{tag}"
    verifier = _StubVerifier(
        {
            token: VerifiedFirebaseClaims(
                uid=uid,
                email=email,
                email_verified=True,
                name="Age Confirmed Student",
            )
        }
    )

    app = create_app(configured_settings)
    app.dependency_overrides[get_settings] = lambda: configured_settings
    app.dependency_overrides[get_token_verifier] = lambda: verifier
    app.dependency_overrides[get_account_lifecycle_manager] = lambda: _NoopLifecycleManager()

    created_user_id: UUID | None = None
    try:
        with TestClient(app) as client:
            # Missing or false confirmation is rejected cleanly before creating a DB record.
            rejected_empty = client.post(
                "/v1/auth/sync",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert rejected_empty.status_code == 422
            assert rejected_empty.json()["error"]["code"] == "age_confirmation_required"

            rejected_false = client.post(
                "/v1/auth/sync",
                headers={"Authorization": f"Bearer {token}"},
                json={"age_confirmed": False},
            )
            assert rejected_false.status_code == 422
            assert rejected_false.json()["error"]["code"] == "age_confirmation_required"

            # Confirming succeeds and records minimum threshold + timestamp (never DOB).
            accepted = client.post(
                "/v1/auth/sync",
                headers={"Authorization": f"Bearer {token}"},
                json={"age_confirmed": True},
            )
            assert accepted.status_code == 200
            data = accepted.json()
            created_user_id = UUID(data["id"])
            assert data["age_confirmed_minimum"] == 18
            confirmed_ts = datetime.fromisoformat(data["age_confirmed_at"].replace("Z", "+00:00"))
            assert confirmed_ts.tzinfo == timezone.utc

            # Subsequent login sync without body succeeds cleanly while keeping confirmation intact.
            relogin = client.post(
                "/v1/auth/sync",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert relogin.status_code == 200
            assert relogin.json()["age_confirmed_minimum"] == 18

            # Data export surfaces minimal confirmation metadata and excludes DOB.
            export_res = client.get(
                "/v1/me/export",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert export_res.status_code == 200
            exported_user = export_res.json()["user"]
            assert exported_user["age_confirmed_minimum"] == 18
            assert exported_user["age_confirmed_at"] is not None
            assert "date_of_birth" not in exported_user

            # Account deletion erases user row cleanly.
            del_res = client.request(
                "DELETE",
                "/v1/me",
                headers={"Authorization": f"Bearer {token}"},
                json={"confirm": "DELETE"},
            )
            assert del_res.status_code == 204
    finally:
        if created_user_id is not None:
            with session_scope(configured_settings) as session:
                session.execute(
                    delete(AuditLog).where(
                        (AuditLog.actor_user_id == created_user_id)
                        | (AuditLog.entity_id == created_user_id)
                    )
                )
                row = session.get(User, created_user_id)
                if row is not None:
                    session.delete(row)
