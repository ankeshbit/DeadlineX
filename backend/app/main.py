"""FastAPI application factory for DeadlineX."""

import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app import models as _models  # noqa: F401 - register ORM mappers before serving requests
from app.core.config import Settings, get_settings
from app.core.db import dispose_app_db_state, init_app_db_state
from app.core.errors import register_exception_handlers
from app.core.health import router as health_router
from app.core.logging import configure_logging, request_id_ctx
from app.modules.admin.router import router as admin_router
from app.modules.applications.router import router as applications_router
from app.modules.auth.router import router as auth_router
from app.modules.catalog.router import router as catalog_router
from app.modules.matching.router import router as matching_router
from app.modules.notifications.router import router as notifications_router
from app.modules.opportunities.router import router as opportunities_router
from app.modules.profiles.router import router as profiles_router
from app.modules.reminders.router import router as reminders_router
from app.modules.saved.router import router as saved_router
from app.modules.sources.router import router as sources_router
from app.modules.users.router import router as users_router

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    """Manage startup/shutdown lifecycle without opening DB connections eagerly."""
    yield
    dispose_app_db_state(application)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    resolved_settings = settings or get_settings()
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

    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    )

    @application.middleware("http")
    async def request_context_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        req_id = request.headers.get("X-Request-ID") or uuid4().hex
        token = request_id_ctx.set(req_id)
        started_at = time.perf_counter()
        try:
            response = await call_next(request)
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

        response.headers["X-Request-ID"] = req_id
        return response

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
    application.include_router(admin_router)
    application.include_router(sources_router)
    return application


app = create_app()
