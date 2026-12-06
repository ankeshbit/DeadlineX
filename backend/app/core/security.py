"""Firebase ID token verification and FastAPI authorization dependencies."""

from __future__ import annotations

import base64
import ipaddress
import json
import os
import threading
from dataclasses import dataclass
from typing import Annotated, Any, Protocol

import firebase_admin
from fastapi import Depends, Header, Request
from firebase_admin import auth as firebase_auth
from firebase_admin import credentials
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.errors import AppError, ForbiddenError, UnauthorizedError
from app.modules.users.models import User
from app.modules.users.repository import get_by_firebase_uid

_FIREBASE_APP_LOCK = threading.Lock()
_CLOCK_SKEW_SECONDS = 10


@dataclass(frozen=True, slots=True)
class VerifiedFirebaseClaims:
    """Trusted identity claims extracted from a verified Firebase ID token."""

    uid: str
    email: str
    email_verified: bool
    name: str | None


class TokenVerifier(Protocol):
    """Protocol for verifying Firebase ID tokens (implemented by FirebaseAdminTokenVerifier)."""

    def verify_id_token(
        self, id_token: str, *, check_revoked: bool = False
    ) -> VerifiedFirebaseClaims:
        """Verify an ID token and return normalized claims or raise UnauthorizedError."""
        ...


def _normalize_display_name(raw_name: object) -> str | None:
    if not isinstance(raw_name, str):
        return None
    cleaned = raw_name.strip()
    if not cleaned:
        return None
    return cleaned[:120]


def _get_or_init_firebase_app(settings: Settings) -> firebase_admin.App:
    """Initialize or reuse a named Firebase Admin App without global duplicate-app errors."""
    if settings.firebase_auth_emulator_host:
        if settings.app_env in ("staging", "production"):
            raise RuntimeError("Firebase Auth Emulator must never be enabled in staging/production")
        os.environ["FIREBASE_AUTH_EMULATOR_HOST"] = settings.firebase_auth_emulator_host

    mode = "emulator" if settings.firebase_auth_emulator_host else "prod"
    app_name = f"deadlinex-{mode}-{settings.firebase_project_id}"

    with _FIREBASE_APP_LOCK:
        try:
            return firebase_admin.get_app(app_name)
        except ValueError:
            pass

        options: dict[str, Any] = {"projectId": settings.firebase_project_id}
        if settings.firebase_auth_emulator_host:
            return firebase_admin.initialize_app(options=options, name=app_name)

        if settings.firebase_service_account_base64:
            try:
                raw_json = base64.b64decode(settings.firebase_service_account_base64).decode(
                    "utf-8"
                )
                service_account_info = json.loads(raw_json)
                cred = credentials.Certificate(service_account_info)
            except Exception as exc:
                raise RuntimeError("Invalid FIREBASE_SERVICE_ACCOUNT_BASE64 configuration") from exc
            return firebase_admin.initialize_app(credential=cred, options=options, name=app_name)

        cred = credentials.ApplicationDefault()
        return firebase_admin.initialize_app(credential=cred, options=options, name=app_name)


class FirebaseAdminTokenVerifier:
    """Firebase Admin SDK verifier supporting both Auth Emulator and production credentials."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._firebase_app: firebase_admin.App | None = None

    def _get_app(self) -> firebase_admin.App:
        if self._firebase_app is None:
            self._firebase_app = _get_or_init_firebase_app(self._settings)
        return self._firebase_app

    def verify_id_token(
        self, id_token: str, *, check_revoked: bool = False
    ) -> VerifiedFirebaseClaims:
        try:
            fb_app = self._get_app()
            decoded = firebase_auth.verify_id_token(
                id_token,
                app=fb_app,
                check_revoked=check_revoked,
                clock_skew_seconds=_CLOCK_SKEW_SECONDS,
            )
        except firebase_auth.ExpiredIdTokenError as exc:
            raise UnauthorizedError(
                "Authentication token has expired",
                code="token_expired",
            ) from exc
        except (
            firebase_auth.RevokedIdTokenError,
            firebase_auth.UserDisabledError,
            firebase_auth.InvalidIdTokenError,
            firebase_auth.CertificateFetchError,
            ValueError,
        ) as exc:
            raise UnauthorizedError(
                "Invalid authentication token",
                code="invalid_token",
            ) from exc
        except Exception as exc:
            raise UnauthorizedError(
                "Authentication verification failed",
                code="invalid_token",
            ) from exc

        uid = decoded.get("uid") or decoded.get("sub")
        email = decoded.get("email")
        if not isinstance(uid, str) or not uid.strip():
            raise UnauthorizedError("Invalid authentication token", code="invalid_token")
        if not isinstance(email, str) or not email.strip():
            raise UnauthorizedError("Invalid authentication token", code="invalid_token")

        return VerifiedFirebaseClaims(
            uid=uid.strip(),
            email=email.strip(),
            email_verified=bool(decoded.get("email_verified", False)),
            name=_normalize_display_name(decoded.get("name")),
        )


def allow_public() -> None:
    """Explicit security marker dependency for intentionally unauthenticated routes."""
    return None


def get_token_verifier(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
) -> TokenVerifier:
    """Return an app-scoped Firebase ID token verifier matching the app's Settings."""
    config_key = (
        settings.firebase_project_id,
        settings.firebase_auth_emulator_host,
        settings.firebase_service_account_base64,
    )
    existing: TokenVerifier | None = getattr(request.app.state, "token_verifier", None)
    existing_key = getattr(request.app.state, "token_verifier_key", None)

    if existing is not None and existing_key == config_key:
        return existing

    verifier = FirebaseAdminTokenVerifier(settings)
    request.app.state.token_verifier = verifier
    request.app.state.token_verifier_key = config_key
    return verifier


def _extract_bearer_token(authorization: str | None, *, required: bool) -> str | None:
    if authorization is None:
        if required:
            raise UnauthorizedError("Missing authentication token", code="invalid_token")
        return None

    parts = authorization.split(" ")
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise UnauthorizedError("Invalid authorization header", code="invalid_token")

    return parts[1].strip()


def _verify_request_token(
    request: Request,
    verifier: TokenVerifier,
    token: str,
) -> VerifiedFirebaseClaims:
    """Verify a Firebase ID token with check_revoked=True, cached per HTTP request."""
    cache: dict[tuple[int, str], VerifiedFirebaseClaims] | None = getattr(
        request.state, "_verified_firebase_claims", None
    )
    cache_key = (id(verifier), token)
    if cache is not None and cache_key in cache:
        return cache[cache_key]

    claims = verifier.verify_id_token(token, check_revoked=True)
    if cache is None:
        cache = {}
        request.state._verified_firebase_claims = cache
    cache[cache_key] = claims
    return claims


def require_firebase_claims(
    request: Request,
    verifier: Annotated[TokenVerifier, Depends(get_token_verifier)],
    authorization: Annotated[str | None, Header()] = None,
) -> VerifiedFirebaseClaims:
    """Verify a required Firebase Bearer token (with revocation check) before DB lookup."""
    token = _extract_bearer_token(authorization, required=True)
    assert token is not None
    return _verify_request_token(request, verifier, token)


def _resolve_active_db_user(
    db: Session,
    claims: VerifiedFirebaseClaims,
) -> User:
    user = get_by_firebase_uid(db, firebase_uid=claims.uid)
    if user is None or user.status != "active":
        raise UnauthorizedError("Invalid authentication credentials", code="invalid_token")
    return user


def get_current_user(
    claims: Annotated[VerifiedFirebaseClaims, Depends(require_firebase_claims)],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    """Authenticate via Firebase ID token and return the active PostgreSQL User."""
    return _resolve_active_db_user(db, claims)


def get_optional_current_user(
    request: Request,
    verifier: Annotated[TokenVerifier, Depends(get_token_verifier)],
    db: Annotated[Session, Depends(get_db)],
    authorization: Annotated[str | None, Header()] = None,
) -> User | None:
    """Allow anonymous requests; validate Bearer token (with revocation check) when provided."""
    token = _extract_bearer_token(authorization, required=False)
    if token is None:
        return None

    claims = _verify_request_token(request, verifier, token)
    return _resolve_active_db_user(db, claims)


def require_verified(
    user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Enforce verified email status per DEC-001."""
    if not user.email_verified:
        raise ForbiddenError(
            "Email verification is required for this action",
            code="email_not_verified",
        )
    return user


def require_admin(
    user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Enforce administrator authorization against PostgreSQL users.role."""
    if user.role != "admin":
        raise ForbiddenError("Administrator privileges required", code="forbidden")
    return user


def extract_request_audit_metadata(request: Request) -> tuple[str | None, str | None]:
    """Extract validated client IP and safely bounded User-Agent for audit logs."""
    raw_host = request.client.host if request.client else None
    client_ip: str | None = None
    if raw_host:
        try:
            client_ip = str(ipaddress.ip_address(raw_host))
        except ValueError:
            client_ip = None

    raw_ua = request.headers.get("User-Agent")
    if isinstance(raw_ua, str) and raw_ua.strip():
        user_agent: str | None = " ".join(raw_ua.split())[:512] or None
    else:
        user_agent = None
    return client_ip, user_agent


class AccountLifecycleManager(Protocol):
    """Protocol for identity-provider token revocation and user deletion."""

    def revoke_and_delete_user(self, *, firebase_uid: str) -> None:
        """Revoke tokens and remove the identity user idempotently."""
        ...


class FirebaseAccountLifecycleManager:
    """Firebase Admin SDK account revocation and deletion adapter."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def revoke_and_delete_user(self, *, firebase_uid: str) -> None:
        try:
            fb_app = _get_or_init_firebase_app(self._settings)
            try:
                firebase_auth.revoke_refresh_tokens(firebase_uid, app=fb_app)
            except firebase_auth.UserNotFoundError:
                return
            try:
                firebase_auth.delete_user(firebase_uid, app=fb_app)
            except firebase_auth.UserNotFoundError:
                return
        except Exception as exc:
            raise AppError(
                "Unable to complete identity provider deletion; please retry.",
                code="identity_provider_error",
                status_code=502,
            ) from exc


def get_account_lifecycle_manager(
    settings: Annotated[Settings, Depends(get_settings)],
) -> AccountLifecycleManager:
    """Dependency returning the Firebase account revocation/deletion manager."""
    return FirebaseAccountLifecycleManager(settings)
