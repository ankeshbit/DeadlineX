"""Redis-backed fixed-window rate limiting helpers for abuse protection."""

from __future__ import annotations

import ipaddress
import logging
import time
from threading import Lock
from typing import Any, cast
from uuid import UUID

from fastapi import Request
from redis import Redis

from app.core.config import Settings
from app.core.errors import RateLimitedError

logger = logging.getLogger(__name__)

# Atomic fixed-window increment + initial TTL assignment script.
_ATOMIC_RATE_LIMIT_LUA = """
local count = redis.call('INCR', KEYS[1])
local ttl = redis.call('TTL', KEYS[1])
if count == 1 or ttl < 0 then
    redis.call('EXPIRE', KEYS[1], tonumber(ARGV[1]))
    ttl = tonumber(ARGV[1])
end
return {count, ttl}
"""

_CLIENT_LOCK = Lock()
_REDIS_CLIENTS: dict[str, Redis] = {}

# Fallback in-memory counter used only when Redis is unreachable.
# Limitation: process-local state does not synchronize across multiple worker
# processes or containers; keys are expired-pruned and capped at _MAX_LOCAL_COUNTERS.
_LOCAL_LOCK = Lock()
_MAX_LOCAL_COUNTERS = 10_000
_LOCAL_COUNTERS: dict[str, tuple[int, float]] = {}
_PROXY_WARNING_EMITTED = False


def _get_redis_client(redis_url: str) -> Redis:
    with _CLIENT_LOCK:
        client = _REDIS_CLIENTS.get(redis_url)
        if client is None:
            client = Redis.from_url(
                redis_url,
                socket_connect_timeout=2,
                socket_timeout=2,
            )
            _REDIS_CLIENTS[redis_url] = client
        return client


def get_rate_limit_subject_key(request: Request, *, user_id: UUID | None = None) -> str:
    """Derive a stable rate-limit subject identifier from authenticated user_id or client IP."""
    if user_id is not None:
        return f"user:{user_id}"
    raw_host = request.client.host if request.client else None
    if raw_host:
        try:
            return f"ip:{ipaddress.ip_address(raw_host)}"
        except ValueError:
            pass
    return "ip:unknown"


def _format_limit_message(message: str | None, retry_after: int) -> str:
    if message:
        return f"{message} Please retry after {retry_after} seconds."
    return f"Too many requests. Please retry after {retry_after} seconds."


def _enforce_local_limit(
    key: str,
    *,
    scope: str,
    max_requests: int,
    window_seconds: int,
    message: str | None = None,
) -> None:
    """Enforce a bounded process-local fixed-window limit when Redis is unavailable."""
    now = time.monotonic()
    with _LOCAL_LOCK:
        if len(_LOCAL_COUNTERS) >= _MAX_LOCAL_COUNTERS:
            expired_keys = [
                k for k, (_, expires_at) in _LOCAL_COUNTERS.items() if now >= expires_at
            ]
            for k in expired_keys:
                del _LOCAL_COUNTERS[k]
            # Evict earliest-expiring keys if active entries still reach the cap.
            while len(_LOCAL_COUNTERS) >= _MAX_LOCAL_COUNTERS:
                oldest_key = min(_LOCAL_COUNTERS, key=lambda k: _LOCAL_COUNTERS[k][1])
                del _LOCAL_COUNTERS[oldest_key]

        count, reset_at = _LOCAL_COUNTERS.get(key, (0, now + window_seconds))
        if now >= reset_at:
            count = 0
            reset_at = now + window_seconds
        count += 1
        _LOCAL_COUNTERS[key] = (count, reset_at)
        if count > max_requests:
            retry_after = max(1, int(reset_at - now))
            raise RateLimitedError(
                _format_limit_message(message, retry_after),
                details={"retry_after_seconds": retry_after, "scope": scope},
            )


def warn_unconfigured_proxy_if_detected(request: Request, settings: Settings) -> None:
    """Warn once per process when forwarded proxy headers arrive without FORWARDED_ALLOW_IPS."""
    global _PROXY_WARNING_EMITTED
    if (
        _PROXY_WARNING_EMITTED
        or settings.app_env not in ("staging", "production")
        or bool(settings.forwarded_allow_ips)
    ):
        return
    if "x-forwarded-for" in request.headers or "forwarded" in request.headers:
        _PROXY_WARNING_EMITTED = True
        logger.warning(
            "Proxy headers received in %s while FORWARDED_ALLOW_IPS is unset; client IP "
            "rate limiting will fall back to immediate peer IP until configured.",
            settings.app_env,
        )


def reset_local_rate_limits() -> None:
    """Clear fallback in-memory rate-limit counters (intended for tests)."""
    global _PROXY_WARNING_EMITTED
    with _LOCAL_LOCK:
        _LOCAL_COUNTERS.clear()
        _PROXY_WARNING_EMITTED = False


def enforce_rate_limit(
    settings: Settings,
    *,
    scope: str,
    subject_id: str,
    max_requests: int,
    window_seconds: int,
    message: str | None = None,
) -> None:
    """Increment fixed-window counter in Redis atomically and raise 429 when exceeded."""
    redis_key = f"ratelimit:{scope}:{subject_id}"
    try:
        client = _get_redis_client(settings.redis_url)
        raw_res = cast(
            list[Any],
            client.eval(_ATOMIC_RATE_LIMIT_LUA, 1, redis_key, str(window_seconds)),
        )
        count = int(raw_res[0])
        ttl = int(raw_res[1])
        if count > max_requests:
            retry_after = max(1, ttl)
            raise RateLimitedError(
                _format_limit_message(message, retry_after),
                details={"retry_after_seconds": retry_after, "scope": scope},
            )
    except RateLimitedError:
        raise
    except Exception:
        logger.warning(
            "Redis rate limiter unavailable; using process-local fallback",
            extra={"scope": scope, "app_env": settings.app_env},
            exc_info=True,
        )
        _enforce_local_limit(
            redis_key,
            scope=scope,
            max_requests=max_requests,
            window_seconds=window_seconds,
            message=message,
        )
