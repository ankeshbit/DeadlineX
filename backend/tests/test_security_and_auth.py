"""Comprehensive tests for Firebase auth verification, sync, /v1/me, CLI, and emulator."""

import json
import os
import subprocess
import sys
import time
import urllib.request
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Annotated
from uuid import uuid4

import firebase_admin
import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from firebase_admin import auth as firebase_auth
from sqlalchemy import func, select
from sqlalchemy.engine import Engine

from app.cli import main as cli_main
from app.core.config import Settings
from app.core.db import session_scope
from app.core.errors import UnauthorizedError
from app.core.security import (
    FirebaseAdminTokenVerifier,
    VerifiedFirebaseClaims,
    get_optional_current_user,
    get_token_verifier,
    require_admin,
    require_verified,
)
from app.main import create_app
from app.modules.auth.service import sync_authenticated_user
from app.modules.profiles.models import UserProfile
from app.modules.users.models import User


class StubTokenVerifier:
    """Deterministic in-memory TokenVerifier for testing auth edge cases."""

    def __init__(self, tokens: dict[str, VerifiedFirebaseClaims | Exception]) -> None:
        self.tokens = tokens
        self.check_revoked_calls: list[bool] = []

    def verify_id_token(
        self, id_token: str, *, check_revoked: bool = False
    ) -> VerifiedFirebaseClaims:
        self.check_revoked_calls.append(check_revoked)
        outcome = self.tokens.get(id_token)
        if outcome is None:
            raise UnauthorizedError("Invalid authentication token", code="invalid_token")
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _cleanup_users_by_uids(settings: Settings, uids: list[str]) -> None:
    if not uids:
        return
    with session_scope(settings) as session:
        users = session.scalars(select(User).where(User.firebase_uid.in_(uids))).all()
        for user in users:
            session.delete(user)


@pytest.fixture()
def cleanup_uids(test_settings: Settings) -> Generator[list[str], None, None]:
    uids: list[str] = []
    try:
        yield uids
    finally:
        _cleanup_users_by_uids(test_settings, uids)


def _make_auth_test_app(settings: Settings, verifier: StubTokenVerifier):
    app = create_app(settings)
    app.dependency_overrides[get_token_verifier] = lambda: verifier

    @app.get("/_test/optional")
    def optional_route(
        user: Annotated[User | None, Depends(get_optional_current_user)],
    ) -> dict[str, str | None]:
        return {"user_id": str(user.id) if user else None}

    @app.get("/_test/verified")
    def verified_route(
        user: Annotated[User, Depends(require_verified)],
    ) -> dict[str, str]:
        return {"user_id": str(user.id)}

    @app.get("/_test/admin")
    def admin_route(
        user: Annotated[User, Depends(require_admin)],
    ) -> dict[str, str]:
        return {"admin_id": str(user.id)}

    return app


def test_token_verification_failures_and_header_validation(
    test_settings: Settings,
    cleanup_uids: list[str],
) -> None:
    uid = f"uid-unmapped-{uuid4().hex[:8]}"
    verifier = StubTokenVerifier(
        {
            "expired": UnauthorizedError("Authentication token has expired", code="token_expired"),
            "revoked": UnauthorizedError("Invalid authentication token", code="invalid_token"),
            "unmapped": VerifiedFirebaseClaims(
                uid=uid, email=f"{uid}@example.com", email_verified=True, name="Ghost"
            ),
        }
    )
    app = _make_auth_test_app(test_settings, verifier)

    with TestClient(app) as client:
        # Missing header
        r_missing = client.get("/v1/me")
        assert r_missing.status_code == 401
        assert r_missing.json()["error"]["code"] == "invalid_token"

        # Malformed Authorization headers
        for bad_header in ["Basic abc", "Bearer", "Bearer   ", "Bearer a b", "rawtoken"]:
            r_bad = client.get("/v1/me", headers={"Authorization": bad_header})
            assert r_bad.status_code == 401
            assert r_bad.json()["error"]["code"] == "invalid_token"

        # Invalid token
        r_invalid = client.get("/v1/me", headers={"Authorization": "Bearer unknown"})
        assert r_invalid.status_code == 401
        assert r_invalid.json()["error"]["code"] == "invalid_token"

        # Expired token
        r_expired = client.get("/v1/me", headers={"Authorization": "Bearer expired"})
        assert r_expired.status_code == 401
        assert r_expired.json()["error"]["code"] == "token_expired"

        # Revoked token
        r_revoked = client.get("/v1/me", headers={"Authorization": "Bearer revoked"})
        assert r_revoked.status_code == 401
        assert r_revoked.json()["error"]["code"] == "invalid_token"

        # Valid Firebase token whose UID is not synced to PostgreSQL must be rejected (401)
        r_unmapped = client.get("/v1/me", headers={"Authorization": "Bearer unmapped"})
        assert r_unmapped.status_code == 401
        assert r_unmapped.json()["error"]["code"] == "invalid_token"

        # Optional auth allows anonymous requests
        r_anon = client.get("/_test/optional")
        assert r_anon.status_code == 200
        assert r_anon.json() == {"user_id": None}

        # Optional auth must NOT silently downgrade invalid/malformed tokens to anonymous
        r_opt_bad = client.get("/_test/optional", headers={"Authorization": "Bearer unknown"})
        assert r_opt_bad.status_code == 401
        r_opt_malformed = client.get("/_test/optional", headers={"Authorization": "Basic abc"})
        assert r_opt_malformed.status_code == 401


def test_firebase_admin_verifier_maps_sdk_exceptions(monkeypatch: pytest.MonkeyPatch) -> None:
    verifier = FirebaseAdminTokenVerifier(Settings(app_env="test"))
    monkeypatch.setattr(verifier, "_get_app", lambda: object())

    def raise_expired(*_args: object, **_kwargs: object) -> dict[str, object]:
        raise firebase_auth.ExpiredIdTokenError("expired", cause=None)

    monkeypatch.setattr(firebase_auth, "verify_id_token", raise_expired)
    with pytest.raises(UnauthorizedError) as exc_exp:
        verifier.verify_id_token("tok")
    assert exc_exp.value.code == "token_expired"

    def raise_revoked(*_args: object, **_kwargs: object) -> dict[str, object]:
        raise firebase_auth.RevokedIdTokenError("revoked")

    monkeypatch.setattr(firebase_auth, "verify_id_token", raise_revoked)
    with pytest.raises(UnauthorizedError) as exc_rev:
        verifier.verify_id_token("tok", check_revoked=True)
    assert exc_rev.value.code == "invalid_token"

    def raise_disabled(*_args: object, **_kwargs: object) -> dict[str, object]:
        raise firebase_auth.UserDisabledError("disabled")

    monkeypatch.setattr(firebase_auth, "verify_id_token", raise_disabled)
    with pytest.raises(UnauthorizedError):
        verifier.verify_id_token("tok")


def test_auth_sync_idempotency_updates_and_profile_init(
    test_settings: Settings,
    cleanup_uids: list[str],
) -> None:
    uid_1 = f"uid-sync1-{uuid4().hex[:8]}"
    uid_2 = f"uid-sync2-{uuid4().hex[:8]}"
    cleanup_uids.extend([uid_1, uid_2])

    verifier = StubTokenVerifier(
        {
            "t1-initial": VerifiedFirebaseClaims(
                uid=uid_1,
                email=f"{uid_1}@college.ac.in",
                email_verified=False,
                name="Aarav Sharma",
            ),
            "t1-verified": VerifiedFirebaseClaims(
                uid=uid_1,
                email=f"{uid_1}@college.ac.in",
                email_verified=True,
                name="Should Not Overwrite",
            ),
            "t2-noname": VerifiedFirebaseClaims(
                uid=uid_2,
                email=f"{uid_2}@college.ac.in",
                email_verified=False,
                name=None,
            ),
        }
    )
    app = _make_auth_test_app(test_settings, verifier)

    with TestClient(app) as client:
        # First-time unverified user sync creates user + profile
        r1 = client.post("/v1/auth/sync", headers={"Authorization": "Bearer t1-initial"})
        assert r1.status_code == 200
        body1 = r1.json()
        assert body1["email"] == f"{uid_1}@college.ac.in"
        assert body1["email_verified"] is False
        assert body1["role"] == "student"
        assert body1["onboarding_completed"] is False

        # Repeat call is idempotent (same ID)
        r1_repeat = client.post("/v1/auth/sync", headers={"Authorization": "Bearer t1-initial"})
        assert r1_repeat.status_code == 200
        assert r1_repeat.json()["id"] == body1["id"]

        # Subsequent sync updates email_verified without overwriting existing profile name
        r1_upd = client.post("/v1/auth/sync", headers={"Authorization": "Bearer t1-verified"})
        assert r1_upd.status_code == 200
        assert r1_upd.json()["id"] == body1["id"]
        assert r1_upd.json()["email_verified"] is True

        r_me = client.get("/v1/me", headers={"Authorization": "Bearer t1-verified"})
        assert r_me.status_code == 200
        assert r_me.json()["profile"]["full_name"] == "Aarav Sharma"

        # Missing display name is allowed per DEC-002
        r2 = client.post("/v1/auth/sync", headers={"Authorization": "Bearer t2-noname"})
        assert r2.status_code == 200
        r2_me = client.get("/v1/me", headers={"Authorization": "Bearer t2-noname"})
        assert r2_me.status_code == 200
        assert r2_me.json()["profile"]["full_name"] is None


def test_authorization_verified_admin_and_user_isolation(
    test_settings: Settings,
    cleanup_uids: list[str],
) -> None:
    uid_unverified = f"uid-unver-{uuid4().hex[:8]}"
    uid_student = f"uid-stud-{uuid4().hex[:8]}"
    uid_admin = f"uid-adm-{uuid4().hex[:8]}"
    cleanup_uids.extend([uid_unverified, uid_student, uid_admin])

    verifier = StubTokenVerifier(
        {
            "tok-unver": VerifiedFirebaseClaims(
                uid=uid_unverified, email=f"{uid_unverified}@edu.in", email_verified=False, name="U"
            ),
            "tok-stud": VerifiedFirebaseClaims(
                uid=uid_student, email=f"{uid_student}@edu.in", email_verified=True, name="S"
            ),
            "tok-adm": VerifiedFirebaseClaims(
                uid=uid_admin, email=f"{uid_admin}@edu.in", email_verified=True, name="A"
            ),
        }
    )
    app = _make_auth_test_app(test_settings, verifier)

    with TestClient(app) as client:
        for tok in ("tok-unver", "tok-stud", "tok-adm"):
            assert (
                client.post("/v1/auth/sync", headers={"Authorization": f"Bearer {tok}"}).status_code
                == 200
            )

        # Unverified user can access /v1/me and optional route, blocked from require_verified
        assert (
            client.get("/v1/me", headers={"Authorization": "Bearer tok-unver"}).status_code == 200
        )
        assert (
            client.get("/_test/optional", headers={"Authorization": "Bearer tok-unver"}).status_code
            == 200
        )
        r_ver_fail = client.get("/_test/verified", headers={"Authorization": "Bearer tok-unver"})
        assert r_ver_fail.status_code == 403
        assert r_ver_fail.json()["error"]["code"] == "email_not_verified"

        # Verified student passes require_verified, blocked from require_admin
        assert (
            client.get("/_test/verified", headers={"Authorization": "Bearer tok-stud"}).status_code
            == 200
        )
        r_adm_fail = client.get("/_test/admin", headers={"Authorization": "Bearer tok-stud"})
        assert r_adm_fail.status_code == 403
        assert r_adm_fail.json()["error"]["code"] == "forbidden"

        # Promote uid_admin in DB via CLI, verify admin route passes & check_revoked=True used
        assert cli_main(["promote-admin", f"{uid_admin}@edu.in"], settings=test_settings) == 0
        verifier.check_revoked_calls.clear()
        r_adm_ok = client.get("/_test/admin", headers={"Authorization": "Bearer tok-adm"})
        assert r_adm_ok.status_code == 200
        assert verifier.check_revoked_calls == [True]

        # User cannot spoof another user via query/header; /v1/me strictly uses verified token
        me_stud = client.get(
            f"/v1/me?user_id={uid_admin}",
            headers={"Authorization": "Bearer tok-stud", "X-User-Id": uid_admin},
        )
        assert me_stud.status_code == 200
        assert me_stud.json()["email"] == f"{uid_student}@edu.in"

        # Suspended user is blocked even with a valid token
        with session_scope(test_settings) as s:
            stud_row = s.scalar(select(User).where(User.firebase_uid == uid_student))
            assert stud_row is not None
            stud_row.status = "suspended"

        assert client.get("/v1/me", headers={"Authorization": "Bearer tok-stud"}).status_code == 401
        assert (
            client.post("/v1/auth/sync", headers={"Authorization": "Bearer tok-stud"}).status_code
            == 401
        )


def test_concurrent_auth_sync_creates_single_user_and_profile(
    test_settings: Settings,
    cleanup_uids: list[str],
) -> None:
    uid = f"uid-conc-{uuid4().hex[:8]}"
    cleanup_uids.append(uid)
    claims = VerifiedFirebaseClaims(
        uid=uid,
        email=f"{uid}@college.ac.in",
        email_verified=True,
        name="Concurrent Student",
    )

    def worker() -> str:
        with session_scope(test_settings) as session:
            result = sync_authenticated_user(session, claims=claims)
            return str(result.id)

    with ThreadPoolExecutor(max_workers=5) as pool:
        returned_ids = list(pool.map(lambda _i: worker(), range(5)))

    assert len(set(returned_ids)) == 1
    with session_scope(test_settings) as session:
        user_count = session.scalar(
            select(func.count()).select_from(User).where(User.firebase_uid == uid)
        )
        profile_count = session.scalar(
            select(func.count())
            .select_from(UserProfile)
            .where(UserProfile.user_id == returned_ids[0])
        )
        assert user_count == 1
        assert profile_count == 1


def test_auth_sync_rolls_back_user_if_profile_init_fails(
    test_settings: Settings,
    cleanup_uids: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    uid = f"uid-rb-{uuid4().hex[:8]}"
    cleanup_uids.append(uid)
    claims = VerifiedFirebaseClaims(
        uid=uid, email=f"{uid}@college.ac.in", email_verified=True, name="Rollback"
    )

    def boom(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("profile insert failed")

    monkeypatch.setattr("app.modules.auth.service.upsert_initial_profile", boom)

    with pytest.raises(RuntimeError, match="profile insert failed"):
        with session_scope(test_settings) as session:
            sync_authenticated_user(session, claims=claims)

    with session_scope(test_settings) as session:
        assert session.scalar(select(User).where(User.firebase_uid == uid)) is None


def test_cli_promote_admin_behavior_and_engine_disposal(
    test_settings: Settings,
    cleanup_uids: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    uid = f"uid-cli-{uuid4().hex[:8]}"
    email = f"CLI-{uid}@College.ac.in"
    cleanup_uids.append(uid)

    with session_scope(test_settings) as session:
        sync_authenticated_user(
            session,
            claims=VerifiedFirebaseClaims(uid=uid, email=email, email_verified=True, name="CLI"),
        )

    disposed: list[Engine] = []
    orig_dispose = Engine.dispose

    def spy_dispose(self: Engine, close: bool = True) -> None:
        disposed.append(self)
        orig_dispose(self, close=close)

    monkeypatch.setattr(Engine, "dispose", spy_dispose)

    # Nonexistent email fails cleanly
    rc_missing = cli_main(["promote-admin", "nobody@example.com"], settings=test_settings)
    assert rc_missing == 1
    assert "No user found" in capsys.readouterr().err

    # Promote via lowercase email (CITEXT match)
    rc_ok = cli_main(["promote-admin", email.lower()], settings=test_settings)
    assert rc_ok == 0
    assert "Promoted user to admin" in capsys.readouterr().out

    # Repeated promotion is idempotent
    rc_repeat = cli_main(["promote-admin", email.lower()], settings=test_settings)
    assert rc_repeat == 0
    assert "already an admin" in capsys.readouterr().out

    # Every CLI call disposed its DB engine cleanly
    assert len(disposed) == 3

    # Also verify fresh-process execution via `python -m app.cli promote-admin`
    proc = subprocess.run(
        [sys.executable, "-m", "app.cli", "promote-admin", email.lower()],
        cwd=str(Path(__file__).resolve().parents[1]),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert "already an admin" in proc.stdout


def test_firebase_auth_emulator_end_to_end_sync_and_revocation(
    test_settings: Settings,
    cleanup_uids: list[str],
) -> None:
    emulator_host = test_settings.firebase_auth_emulator_host or "localhost:9099"
    os.environ["FIREBASE_AUTH_EMULATOR_HOST"] = emulator_host

    # Skip gracefully only if emulator is unreachable (e.g. offline unit environment);
    # in local Docker and CI with emulator running, this executes real emulator token verification.
    try:
        urllib.request.urlopen(f"http://{emulator_host}/", timeout=2).read()
    except Exception:
        pytest.skip(f"Firebase Auth Emulator not reachable at {emulator_host}")

    email = f"emu-{uuid4().hex[:8]}@example.edu.in"
    signup_req = urllib.request.Request(
        f"http://{emulator_host}/identitytoolkit.googleapis.com/v1/accounts:signUp?key=demo-api-key",
        data=json.dumps(
            {
                "email": email,
                "password": "StrongPassword123!",
                "displayName": "Emulator Tester",
                "returnSecureToken": True,
            }
        ).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    signup_resp = json.loads(urllib.request.urlopen(signup_req, timeout=5).read())
    id_token = signup_resp["idToken"]
    uid = signup_resp["localId"]
    cleanup_uids.append(uid)

    app = create_app(test_settings)

    @app.get("/_test/emu-admin")
    def emu_admin(user: Annotated[User, Depends(require_admin)]) -> dict[str, str]:
        return {"id": str(user.id)}

    with TestClient(app) as client:
        r_sync = client.post("/v1/auth/sync", headers={"Authorization": f"Bearer {id_token}"})
        assert r_sync.status_code == 200
        assert r_sync.json()["email"] == email
        assert r_sync.json()["email_verified"] is False
        assert r_sync.json()["role"] == "student"

        r_me = client.get("/v1/me", headers={"Authorization": f"Bearer {id_token}"})
        assert r_me.status_code == 200
        assert r_me.json()["profile"]["full_name"] == "Emulator Tester"

        # Promote and test check_revoked=True via real Firebase Admin SDK + Emulator
        assert cli_main(["promote-admin", email], settings=test_settings) == 0
        assert (
            client.get(
                "/_test/emu-admin", headers={"Authorization": f"Bearer {id_token}"}
            ).status_code
            == 200
        )

        # Revoke refresh tokens in emulator on the next second so auth_time < valid_since
        time.sleep(1.1)
        fb_app = firebase_admin.get_app(f"deadlinex-emulator-{test_settings.firebase_project_id}")
        firebase_auth.revoke_refresh_tokens(uid, app=fb_app)
        r_after_revoke = client.get(
            "/_test/emu-admin", headers={"Authorization": f"Bearer {id_token}"}
        )
        assert r_after_revoke.status_code == 401
        assert r_after_revoke.json()["error"]["code"] == "invalid_token"
