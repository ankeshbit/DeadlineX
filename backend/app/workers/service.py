"""Worker coordination helpers for polling intervals, scheduler leases, and safe recovery."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from redis import Redis
from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.time import utcnow
from app.modules.notifications import repository as notif_repository
from app.modules.sources.models import OpportunitySource, OpportunitySourceRun

logger = logging.getLogger(__name__)


def acquire_scheduler_lease(
    settings: Settings,
    *,
    lease_name: str,
    ttl_seconds: int,
) -> bool:
    """Acquire a short non-blocking Redis lease to reduce duplicate Beat tick overlaps.

    Falls back to True when Redis is unreachable so Postgres constraints remain authoritative.
    """
    client: Redis | None = None
    try:
        client = Redis.from_url(
            settings.effective_celery_broker_url,
            socket_connect_timeout=2,
            socket_timeout=2,
        )
        return bool(client.set(f"scheduler:lease:{lease_name}", "1", nx=True, ex=ttl_seconds))
    except Exception:
        logger.warning(
            "Redis scheduler lease unavailable; continuing under Postgres safeguards",
            extra={"lease_name": lease_name},
            exc_info=True,
        )
        return True
    finally:
        if client is not None:
            client.close()


def release_scheduler_lease(settings: Settings, *, lease_name: str) -> None:
    """Release a scheduler lease early (e.g. if a task raises before completing)."""
    client: Redis | None = None
    try:
        client = Redis.from_url(
            settings.effective_celery_broker_url,
            socket_connect_timeout=2,
            socket_timeout=2,
        )
        client.delete(f"scheduler:lease:{lease_name}")
    except Exception:
        logger.debug("Ignoring Redis error releasing scheduler lease", exc_info=True)
    finally:
        if client is not None:
            client.close()


def find_due_source_ids(db: Session, *, now: datetime | None = None) -> list[UUID]:
    """Return enabled automated source IDs whose configured fetch_interval_minutes is due."""
    current_now = now or utcnow()
    active_run_exists = exists(
        select(OpportunitySourceRun.id).where(
            OpportunitySourceRun.source_id == OpportunitySource.id,
            OpportunitySourceRun.status.in_(("pending", "running")),
        )
    )
    candidates = db.scalars(
        select(OpportunitySource)
        .where(
            OpportunitySource.enabled.is_(True),
            OpportunitySource.source_type.in_(("rss", "api", "html")),
            ~active_run_exists,
        )
        .order_by(
            OpportunitySource.last_attempted_at.is_(None).desc(),
            OpportunitySource.last_attempted_at.asc(),
        )
    ).all()

    due_ids: list[UUID] = []
    for src in candidates:
        if src.last_attempted_at is None:
            due_ids.append(src.id)
            continue
        next_due = src.last_attempted_at + timedelta(minutes=src.fetch_interval_minutes)
        if current_now >= next_due:
            due_ids.append(src.id)
    return due_ids


def poll_due_sources(
    db: Session,
    *,
    enqueue_source_fn: Callable[[str], Any],
    now: datetime | None = None,
) -> dict[str, int]:
    """Enqueue ingestion tasks for due enabled sources without blocking others on failure."""
    due_ids = find_due_source_ids(db, now=now)
    enqueued = 0
    failed_enqueue = 0

    for source_id in due_ids:
        try:
            enqueue_source_fn(str(source_id))
            enqueued += 1
        except Exception:
            failed_enqueue += 1
            logger.exception(
                "Failed to enqueue source ingestion task",
                extra={"source_id": str(source_id)},
            )

    return {
        "due_count": len(due_ids),
        "enqueued": enqueued,
        "failed_enqueue": failed_enqueue,
    }


def recover_stale_worker_state(
    db: Session,
    *,
    settings: Settings | None = None,
    now: datetime | None = None,
) -> dict[str, int]:
    """Safely recover stale sending notifications and hung source runs without deleting history."""
    cfg = settings or get_settings()
    current_now = now or utcnow()

    notif_cutoff = current_now - timedelta(seconds=cfg.celery_stuck_sending_timeout_seconds)
    recovered_notifications = notif_repository.reset_stuck_sending_notifications(
        db,
        older_than=notif_cutoff,
        now=current_now,
    )

    run_cutoff = current_now - timedelta(seconds=cfg.celery_stuck_run_timeout_seconds)
    stale_runs = list(
        db.scalars(
            select(OpportunitySourceRun)
            .where(
                OpportunitySourceRun.status.in_(("pending", "running")),
                OpportunitySourceRun.started_at < run_cutoff,
            )
            .with_for_update(skip_locked=True)
        ).all()
    )

    recovered_runs = 0
    for run in stale_runs:
        run.status = "failed"
        run.finished_at = current_now
        run.error_message = "Recovered stale ingestion run after worker interruption"
        run.errors = [
            *(run.errors or []),
            {"stage": "recovery", "error": "Run exceeded stale worker timeout"},
        ]
        src = db.get(OpportunitySource, run.source_id)
        if src is not None:
            src.last_failure_at = current_now
            src.consecutive_failures += 1
            if src.consecutive_failures >= 5:
                src.enabled = False
        recovered_runs += 1

    db.commit()
    return {
        "recovered_notifications": recovered_notifications,
        "recovered_runs": recovered_runs,
    }
