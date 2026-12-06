"""Redis-backed fixed-window rate limiting helpers for abuse protection."""

from __future__ import annotations

import logging
import time
from threading import Lock

from redis import Redis

from app.core.config import Settings
from app.core.errors import RateLimitedError

logger = logging.getLogger(__name__)

# Fallback in-memory counter used only when Redis is unreachable in isolated unit environments.
_LOCAL_LOCK = Lock()
_LOCAL_COUNTERS: dict[str, tuple[int, float]] = {}


def _enforce_local_limit(key: str, *, max_requests: int, window_seconds: int) -> None:
    now = time.monotonic()
    with _LOCAL_LOCK:
        count, reset_at = _LOCAL_COUNTERS.get(key, (0, now + window_seconds))
        if now >= reset_at:
            count = 0
            reset_at = now + window_seconds
        count += 1
        _LOCAL_COUNTERS[key] = (count, reset_at)
        if count > max_requests:
            retry_after = max(1, int(reset_at - now))
            raise RateLimitedError(
                f"Too many refresh requests. Please retry after {retry_after} seconds.",
                details={"retry_after_seconds": retry_after},
            )


def reset_local_rate_limits() -> None:
    """Clear fallback in-memory rate-limit counters (intended for tests)."""
    with _LOCAL_LOCK:
        _LOCAL_COUNTERS.clear()


def enforce_rate_limit(
    settings: Settings,
    *,
    scope: str,
    subject_id: str,
    max_requests: int,
    window_seconds: int,
) -> None:
    """Increment fixed-window counter in Redis and raise RateLimitedError (429) when exceeded."""
    redis_key = f"ratelimit:{scope}:{subject_id}"
    client: Redis | None = None
    try:
        client = Redis.from_url(
            settings.redis_url,
            socket_connect_timeout=2,
            socket_timeout=2,
        )
        pipe = client.pipeline(transaction=True)
        pipe.incr(redis_key)
        pipe.ttl(redis_key)
        raw_count, raw_ttl = pipe.execute()
        count = int(raw_count)
        ttl = int(raw_ttl)
        if count == 1 or ttl < 0:
            client.expire(redis_key, window_seconds)
            ttl = window_seconds
        if count > max_requests:
            retry_after = max(1, ttl)
            raise RateLimitedError(
                f"Too many refresh requests. Please retry after {retry_after} seconds.",
                details={"retry_after_seconds": retry_after},
            )
    except RateLimitedError:
        raise
    except Exception:
        logger.warning(
            "Redis rate limiter unavailable; using process-local fallback",
            extra={"scope": scope},
            exc_info=True,
        )
        _enforce_local_limit(redis_key, max_requests=max_requests, window_seconds=window_seconds)
    finally:
        if client is not None:
            client.close()
