"""Liveness and readiness endpoints."""

import logging
from collections.abc import Callable
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel
from redis import Redis
from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.core.config import Settings, get_settings
from app.core.db import create_db_engine, get_app_db_engine
from app.core.security import allow_public

logger = logging.getLogger(__name__)
router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    """Response payload for /healthz."""

    status: Literal["ok"]
    service: str
    env: str


class ReadinessChecks(BaseModel):
    """Per-dependency readiness status."""

    postgres: Literal["ok", "error"]
    redis: Literal["ok", "error"]


class ReadinessResponse(BaseModel):
    """Response payload for /readyz."""

    status: Literal["ready", "not_ready"]
    checks: ReadinessChecks


def check_postgres_engine(engine: Engine) -> bool:
    """Verify PostgreSQL connectivity via an existing SQLAlchemy Engine."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        logger.warning("Readiness check failed for postgres", exc_info=True)
        return False


def check_postgres(settings: Settings) -> bool:
    """Verify PostgreSQL connectivity for standalone callers without leaking pools."""
    engine = create_db_engine(settings, use_null_pool=True)
    try:
        return check_postgres_engine(engine)
    finally:
        engine.dispose()


def check_redis(settings: Settings) -> bool:
    """Verify Redis connectivity via PING."""
    client: Redis | None = None
    try:
        client = Redis.from_url(
            settings.redis_url,
            socket_connect_timeout=3,
            socket_timeout=3,
        )
        return bool(client.ping())
    except Exception:
        logger.warning("Readiness check failed for redis", exc_info=True)
        return False
    finally:
        if client is not None:
            client.close()


def get_postgres_checker(
    engine: Annotated[Engine, Depends(get_app_db_engine)],
) -> Callable[[Settings], bool]:
    """Dependency provider returning an app-scoped Postgres health checker."""
    return lambda _settings: check_postgres_engine(engine)


def get_redis_checker() -> Callable[[Settings], bool]:
    """Dependency provider for the Redis health checker."""
    return check_redis


@router.get(
    "/",
    include_in_schema=False,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(allow_public)],
)
def api_root(settings: Annotated[Settings, Depends(get_settings)]) -> dict[str, str | None]:
    """Minimal root endpoint so visiting the API base URL returns helpful status."""
    return {
        "status": "ok",
        "service": "deadlinex-api",
        "health": "/healthz",
        "docs": "/docs" if settings.app_env != "production" else None,
    }


@router.get(
    "/healthz",
    response_model=HealthResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(allow_public)],
)
def healthz(settings: Annotated[Settings, Depends(get_settings)]) -> HealthResponse:
    """Liveness probe: confirms the API process is responsive without external I/O."""
    return HealthResponse(
        status="ok",
        service="deadlinex-api",
        env=settings.app_env,
    )


@router.get(
    "/readyz",
    response_model=ReadinessResponse,
    dependencies=[Depends(allow_public)],
)
def readyz(
    response: Response,
    settings: Annotated[Settings, Depends(get_settings)],
    pg_checker: Annotated[Callable[[Settings], bool], Depends(get_postgres_checker)],
    redis_checker: Annotated[Callable[[Settings], bool], Depends(get_redis_checker)],
) -> ReadinessResponse:
    """Readiness probe: confirms PostgreSQL and Redis are reachable."""
    pg_ok = pg_checker(settings)
    redis_ok = redis_checker(settings)

    all_ok = pg_ok and redis_ok
    response.status_code = status.HTTP_200_OK if all_ok else status.HTTP_503_SERVICE_UNAVAILABLE

    return ReadinessResponse(
        status="ready" if all_ok else "not_ready",
        checks=ReadinessChecks(
            postgres="ok" if pg_ok else "error",
            redis="ok" if redis_ok else "error",
        ),
    )
