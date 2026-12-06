"""Celery task definitions invoking existing DeadlineX domain services cleanly."""

from __future__ import annotations

import logging
import random
import time
from collections.abc import Callable
from typing import Any
from uuid import UUID

from celery import Task
from celery.exceptions import SoftTimeLimitExceeded
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.core.db import session_scope
from app.core.errors import AppError, ConflictError, NotFoundError
from app.ingestion.pipeline import run_source_ingestion
from app.modules.notifications.service import dispatch_pending_email_notifications
from app.modules.reminders.service import expire_due_opportunities, fire_due_reminders
from app.workers.celery_app import celery_app
from app.workers.service import (
    acquire_scheduler_lease,
    poll_due_sources,
    recover_stale_worker_state,
    release_scheduler_lease,
)

logger = logging.getLogger(__name__)

_TRANSIENT_EXCEPTIONS = (
    SQLAlchemyError,
    ConnectionError,
    TimeoutError,
    OSError,
    SoftTimeLimitExceeded,
)


def _retry_countdown(retries: int) -> int:
    base = min(15 * (2**retries), 300)
    jitter = random.randint(0, max(1, base // 4))
    return int(base + jitter)


def _execute_observed_task(
    task: Task,
    *,
    task_name: str,
    fn: Callable[[], dict[str, Any]],
) -> dict[str, Any]:
    start = time.monotonic()
    logger.info(
        "Background task started",
        extra={"task_name": task_name, "task_id": task.request.id, "retries": task.request.retries},
    )
    try:
        summary = fn()
        duration_ms = round((time.monotonic() - start) * 1000, 2)
        logger.info(
            "Background task completed",
            extra={
                "task_name": task_name,
                "task_id": task.request.id,
                "duration_ms": duration_ms,
                **summary,
            },
        )
        return summary
    except (ValueError, AppError) as perm_exc:
        duration_ms = round((time.monotonic() - start) * 1000, 2)
        logger.warning(
            "Background task rejected permanent input/state without retry",
            extra={
                "task_name": task_name,
                "task_id": task.request.id,
                "duration_ms": duration_ms,
                "error_type": type(perm_exc).__name__,
                "error": str(perm_exc),
            },
        )
        raise
    except _TRANSIENT_EXCEPTIONS as exc:
        duration_ms = round((time.monotonic() - start) * 1000, 2)
        logger.warning(
            "Background task encountered transient infrastructure failure",
            extra={
                "task_name": task_name,
                "task_id": task.request.id,
                "duration_ms": duration_ms,
                "retries": task.request.retries,
                "error_type": type(exc).__name__,
            },
            exc_info=True,
        )
        if task.request.retries < task.max_retries:
            countdown = _retry_countdown(task.request.retries)
            raise task.retry(exc=exc, countdown=countdown) from exc
        raise
    except Exception as exc:
        duration_ms = round((time.monotonic() - start) * 1000, 2)
        logger.exception(
            "Background task failed unexpectedly",
            extra={
                "task_name": task_name,
                "task_id": task.request.id,
                "duration_ms": duration_ms,
            },
        )
        raise exc


@celery_app.task(bind=True, name="deadlinex.ingestion.poll_due_sources", max_retries=3)
def poll_due_sources_task(self: Task) -> dict[str, Any]:
    """Identify enabled sources whose polling interval has elapsed and enqueue ingestion runs."""
    cfg = get_settings()

    def _run() -> dict[str, Any]:
        if not acquire_scheduler_lease(
            cfg,
            lease_name="poll_due_sources",
            ttl_seconds=10,
        ):
            return {"skipped_lease": 1, "due_count": 0, "enqueued": 0, "failed_enqueue": 0}
        try:
            with session_scope(cfg) as db:
                return poll_due_sources(
                    db,
                    enqueue_source_fn=lambda src_id: ingest_source_task.delay(src_id),
                )
        except Exception:
            release_scheduler_lease(cfg, lease_name="poll_due_sources")
            raise

    return _execute_observed_task(self, task_name="deadlinex.ingestion.poll_due_sources", fn=_run)


@celery_app.task(bind=True, name="deadlinex.ingestion.ingest_source", max_retries=2)
def ingest_source_task(self: Task, source_id: str) -> dict[str, Any]:
    """Execute bounded single-source ingestion reusing app.ingestion.pipeline cleanly."""
    parsed_id = UUID(str(source_id))
    cfg = get_settings()

    def _run() -> dict[str, Any]:
        with session_scope(cfg) as db:
            try:
                summary = run_source_ingestion(db, source_id=parsed_id, settings=cfg)
                return {
                    "source_id": str(parsed_id),
                    "run_id": str(summary.run.id),
                    "status": summary.run.status,
                    "items_found": summary.run.items_found,
                    "items_new": summary.run.items_new,
                    "duplicates_detected": summary.run.duplicates_detected,
                    "items_rejected": summary.run.items_rejected,
                }
            except (ConflictError, NotFoundError) as state_exc:
                # Active run lock held, source auto-disabled, or removed source: non-retryable.
                return {
                    "source_id": str(parsed_id),
                    "skipped": 1,
                    "reason": state_exc.code,
                }

    return _execute_observed_task(self, task_name="deadlinex.ingestion.ingest_source", fn=_run)


@celery_app.task(bind=True, name="deadlinex.reminders.fire_due", max_retries=3)
def fire_due_reminders_task(self: Task, batch_size: int = 100) -> dict[str, Any]:
    """Claim due scheduled reminders safely and enqueue in-app & email notifications."""
    if isinstance(batch_size, bool) or not (1 <= batch_size <= 500):
        raise ValueError("batch_size must be an integer between 1 and 500")
    cfg = get_settings()

    def _run() -> dict[str, Any]:
        with session_scope(cfg) as db:
            summary = fire_due_reminders(db, batch_size=batch_size)
        if summary.get("notifications_enqueued", 0) > 0:
            try:
                dispatch_pending_emails_task.delay()
            except Exception:
                logger.warning(
                    "Unable to eagerly enqueue email delivery after firing; Beat will sweep",
                    exc_info=True,
                )
        return summary

    return _execute_observed_task(self, task_name="deadlinex.reminders.fire_due", fn=_run)


@celery_app.task(bind=True, name="deadlinex.notifications.dispatch_pending_emails", max_retries=3)
def dispatch_pending_emails_task(self: Task, batch_size: int = 50) -> dict[str, Any]:
    """Claim pending/retryable email notifications and deliver via configured EmailProvider."""
    if isinstance(batch_size, bool) or not (1 <= batch_size <= 200):
        raise ValueError("batch_size must be an integer between 1 and 200")
    cfg = get_settings()

    def _run() -> dict[str, Any]:
        with session_scope(cfg) as db:
            res = dispatch_pending_email_notifications(db, settings=cfg, batch_size=batch_size)
            return {
                "claimed": res.claimed,
                "sent": res.sent,
                "failed": res.failed,
                "skipped_quota": res.skipped_quota,
                "skipped_unverified": res.skipped_unverified,
            }

    return _execute_observed_task(
        self, task_name="deadlinex.notifications.dispatch_pending_emails", fn=_run
    )


@celery_app.task(bind=True, name="deadlinex.reminders.expire_due", max_retries=3)
def expire_due_opportunities_task(self: Task) -> dict[str, Any]:
    """Expire past-deadline opportunities and cancel obsolete pending reminders idempotently."""
    cfg = get_settings()

    def _run() -> dict[str, Any]:
        if not acquire_scheduler_lease(
            cfg,
            lease_name="expire_due_opportunities",
            ttl_seconds=10,
        ):
            return {"skipped_lease": 1, "expired_count": 0}
        try:
            with session_scope(cfg) as db:
                count = expire_due_opportunities(db)
                return {"expired_count": count}
        except Exception:
            release_scheduler_lease(cfg, lease_name="expire_due_opportunities")
            raise

    return _execute_observed_task(self, task_name="deadlinex.reminders.expire_due", fn=_run)


@celery_app.task(bind=True, name="deadlinex.maintenance.recover_stale_state", max_retries=2)
def recover_stale_state_task(self: Task) -> dict[str, Any]:
    """Recover stale sending notifications and hung source runs safely."""
    cfg = get_settings()

    def _run() -> dict[str, Any]:
        if not acquire_scheduler_lease(
            cfg,
            lease_name="recover_stale_state",
            ttl_seconds=10,
        ):
            return {
                "skipped_lease": 1,
                "recovered_notifications": 0,
                "recovered_runs": 0,
            }
        try:
            with session_scope(cfg) as db:
                return recover_stale_worker_state(db, settings=cfg)
        except Exception:
            release_scheduler_lease(cfg, lease_name="recover_stale_state")
            raise

    return _execute_observed_task(
        self, task_name="deadlinex.maintenance.recover_stale_state", fn=_run
    )
