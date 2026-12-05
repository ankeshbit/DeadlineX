"""Liveness and readiness endpoints."""

import logging
from collections.abc import Callable
from typing import Annotated, Literal

import psycopg
from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel
from redis import Redis

from app.core.config import Settings, get_settings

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


def check_postgres(settings: Settings) -> bool:
    """Verify PostgreSQL connectivity via a lightweight SELECT 1 query."""
    try:
        with psycopg.connect(settings.sqlalchemy_psycopg_dsn, connect_timeout=3) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
        return True
    except Exception:
        logger.warning("Readiness check failed for postgres", exc_info=True)
        return False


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


def get_postgres_checker() -> Callable[[Settings], bool]:
    """Dependency provider for the Postgres health checker."""
    return check_postgres


def get_redis_checker() -> Callable[[Settings], bool]:
    """Dependency provider for the Redis health checker."""
    return check_redis


@router.get("/healthz", response_model=HealthResponse, status_code=status.HTTP_200_OK)
def healthz(settings: Annotated[Settings, Depends(get_settings)]) -> HealthResponse:
    """Liveness probe: confirms the API process is responsive without external I/O."""
    return HealthResponse(
        status="ok",
        service="deadlinex-api",
        env=settings.app_env,
    )


@router.get("/readyz", response_model=ReadinessResponse)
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
