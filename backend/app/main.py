"""FastAPI application factory for DeadlineX."""

import logging
import re
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware

from app import models as _models  # noqa: F401 - register ORM mappers before serving requests
from app.core.config import Settings, get_settings, validate_runtime_settings
from app.core.db import dispose_app_db_state, init_app_db_state
from app.core.errors import _envelope_response, register_exception_handlers
from app.core.health import router as health_router
from app.core.logging import configure_logging, request_id_ctx
from app.core.rate_limit import warn_unconfigured_proxy_if_detected
from app.modules.admin.router import insights_router as admin_insights_router
from app.modules.admin.router import router as admin_router
from app.modules.applications.router import router as applications_router
from app.modules.audit.router import router as audit_router
from app.modules.auth.router import router as auth_router
from app.modules.catalog.router import router as catalog_router
from app.modules.matching.router import router as matching_router
from app.modules.notifications.router import router as notifications_router
from app.modules.opportunities.router import router as opportunities_router
from app.modules.profiles.router import router as profiles_router
from app.modules.reminders.router import router as reminders_router
from app.modules.reports.router import router as reports_router
from app.modules.saved.router import router as saved_router
from app.modules.sources.router import router as sources_router
from app.modules.users.router import router as users_router

logger = logging.getLogger(__name__)
_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    """Manage startup/shutdown lifecycle without opening DB connections eagerly."""
    yield
    dispose_app_db_state(application)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    resolved_settings = settings or get_settings()
    validate_runtime_settings(resolved_settings)
    configure_logging(resolved_settings.log_level)

    application = FastAPI(
        title=resolved_settings.app_name,
        version="0.1.0",
        docs_url="/docs" if resolved_settings.app_env != "production" else None,
        redoc_url="/redoc" if resolved_settings.app_env != "production" else None,
        lifespan=lifespan,
    )

    init_app_db_state(application)

    if settings is not None:
        application.dependency_overrides[get_settings] = lambda: resolved_settings

    register_exception_handlers(application)

    @application.middleware("http")
    async def request_context_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        raw_req_id = (request.headers.get("X-Request-ID") or "").strip()
        req_id = raw_req_id if _REQUEST_ID_PATTERN.fullmatch(raw_req_id) else uuid4().hex
        token = request_id_ctx.set(req_id)
        started_at = time.perf_counter()

        def _attach_headers(resp: Response) -> Response:
            resp.headers["X-Request-ID"] = req_id
            resp.headers["X-Content-Type-Options"] = "nosniff"
            resp.headers["X-Frame-Options"] = "DENY"
            resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
            resp.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
            if request.url.path.startswith(("/v1/auth", "/v1/me", "/v1/admin")):
                resp.headers.setdefault("Cache-Control", "no-store")
            if resolved_settings.app_env in ("staging", "production"):
                resp.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
            return resp

        try:
            warn_unconfigured_proxy_if_detected(request, resolved_settings)
            max_bytes = resolved_settings.max_request_body_bytes
            raw_content_length = request.headers.get("Content-Length")
            if raw_content_length is not None:
                try:
                    content_length = int(raw_content_length)
                except ValueError:
                    return _attach_headers(
                        _envelope_response(
                            status.HTTP_400_BAD_REQUEST,
                            "bad_request",
                            "Invalid Content-Length header",
                        )
                    )
                if content_length > max_bytes:
                    return _attach_headers(
                        _envelope_response(
                            status.HTTP_413_CONTENT_TOO_LARGE,
                            "payload_too_large",
                            f"Request body exceeds maximum allowed size of {max_bytes} bytes",
                        )
                    )

            if request.method in ("POST", "PUT", "PATCH", "DELETE"):
                chunks: list[bytes] = []
                total_bytes = 0
                async for chunk in request.stream():
                    total_bytes += len(chunk)
                    if total_bytes > max_bytes:
                        return _attach_headers(
                            _envelope_response(
                                status.HTTP_413_CONTENT_TOO_LARGE,
                                "payload_too_large",
                                f"Request body exceeds maximum allowed size of {max_bytes} bytes",
                            )
                        )
                    chunks.append(chunk)
                request._body = b"".join(chunks)

            try:
                response = await call_next(request)
            except Exception as exc:
                logger.exception("Unhandled application error", exc_info=exc)
                response = _envelope_response(
                    status.HTTP_500_INTERNAL_SERVER_ERROR,
                    "internal_error",
                    "An unexpected internal error occurred",
                )
        finally:
            duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
            logger.info(
                "HTTP request completed",
                extra={
                    "method": request.method,
                    "path": request.url.path,
                    "duration_ms": duration_ms,
                },
            )
            request_id_ctx.reset(token)

        return _attach_headers(response)

    # Register CORSMiddleware outermost (last added) so 400/413/500 responses receive CORS headers.
    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        expose_headers=["Content-Disposition", "Retry-After", "X-Request-ID"],
    )

    application.include_router(health_router)
    application.include_router(auth_router)
    application.include_router(users_router)
    application.include_router(profiles_router)
    application.include_router(catalog_router)
    application.include_router(opportunities_router)
    application.include_router(matching_router)
    application.include_router(saved_router)
    application.include_router(applications_router)
    application.include_router(reminders_router)
    application.include_router(notifications_router)
    application.include_router(reports_router)
    application.include_router(admin_router)
    application.include_router(admin_insights_router)
    application.include_router(audit_router)
    application.include_router(sources_router)
    return application


app = create_app()
