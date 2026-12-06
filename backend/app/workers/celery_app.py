"""Centralized Celery application configuration, multi-queue routing, and Beat schedule."""

from __future__ import annotations

from datetime import timedelta

from celery import Celery
from celery.signals import worker_process_init, worker_process_shutdown
from kombu.entity import Queue

from app.core.config import Settings, get_settings
from app.core.db import dispose_engine
from app.core.logging import configure_logging


def build_celery_app(settings: Settings | None = None) -> Celery:
    """Instantiate and configure the DeadlineX Celery application from Settings."""
    cfg = settings or get_settings()

    application = Celery(
        "deadlinex",
        broker=cfg.effective_celery_broker_url,
        backend=cfg.celery_result_backend,
        include=["app.workers.tasks"],
    )

    application.conf.update(
        task_serializer="json",
        accept_content=["json"],
        result_serializer="json",
        timezone="UTC",
        enable_utc=True,
        task_acks_late=True,
        task_reject_on_worker_lost=True,
        worker_prefetch_multiplier=cfg.celery_worker_prefetch_multiplier,
        worker_concurrency=cfg.celery_worker_concurrency,
        task_time_limit=cfg.celery_task_time_limit_seconds,
        task_soft_time_limit=cfg.celery_task_soft_time_limit_seconds,
        task_ignore_result=cfg.celery_result_backend is None,
        broker_connection_retry_on_startup=True,
        task_default_queue="default",
        task_queues=(
            Queue("notify"),
            Queue("default"),
            Queue("ingest"),
        ),
        task_routes={
            "deadlinex.notifications.*": {"queue": "notify"},
            "deadlinex.reminders.fire_due": {"queue": "notify"},
            "deadlinex.ingestion.*": {"queue": "ingest"},
            "deadlinex.reminders.expire_due": {"queue": "default"},
            "deadlinex.maintenance.*": {"queue": "default"},
        },
        beat_schedule={
            "poll-due-sources": {
                "task": "deadlinex.ingestion.poll_due_sources",
                "schedule": timedelta(seconds=cfg.celery_beat_ingestion_poll_seconds),
            },
            "fire-due-reminders": {
                "task": "deadlinex.reminders.fire_due",
                "schedule": timedelta(seconds=cfg.celery_beat_due_reminders_seconds),
            },
            "dispatch-pending-emails": {
                "task": "deadlinex.notifications.dispatch_pending_emails",
                "schedule": timedelta(seconds=cfg.celery_beat_email_delivery_seconds),
            },
            "expire-due-opportunities": {
                "task": "deadlinex.reminders.expire_due",
                "schedule": timedelta(seconds=cfg.celery_beat_expiry_seconds),
            },
            "recover-stale-worker-state": {
                "task": "deadlinex.maintenance.recover_stale_state",
                "schedule": timedelta(seconds=cfg.celery_beat_recovery_seconds),
            },
        },
    )
    return application


@worker_process_init.connect
def _on_worker_process_init(**_kwargs: object) -> None:
    """Initialize structured JSON logging and reset pooled DB engines after prefork."""
    cfg = get_settings()
    configure_logging(cfg.log_level)
    dispose_engine()


@worker_process_shutdown.connect
def _on_worker_process_shutdown(**_kwargs: object) -> None:
    """Dispose SQLAlchemy connection pools gracefully on worker shutdown."""
    dispose_engine()


celery_app = build_celery_app()
