"""Celery application factory for the openJobsPredator worker.

See PRD §13 (worker structure, lines 1138-1142) and the queue layout in
§F3.4 / §F5. Tasks are auto-discovered from the ``apps.worker.tasks``
package and routed onto dedicated queues so that long-running scraping
or RPA jobs cannot starve faster CV-generation requests.
"""
from __future__ import annotations

from celery import Celery

from packages.common.config import get_settings
from packages.common.logging import configure_logging, get_logger

_settings = get_settings()

# Configure structured logging once at process import time so every task
# logger inherits the same JSON/console formatter.
configure_logging(level=_settings.log_level, fmt=_settings.log_format)

log = get_logger(__name__)


celery_app = Celery(
    "open_jobs_predator",
    broker=_settings.celery_broker_url,
    backend=_settings.celery_result_backend,
)


celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_routes={
        "apps.worker.tasks.search.*": {"queue": "scrape"},
        "apps.worker.tasks.cv_generate.*": {"queue": "cv"},
        "apps.worker.tasks.apply.*": {"queue": "apply"},
        "apps.worker.tasks.profile_import.*": {"queue": "default"},
    },
)


# Discover task modules under ``apps.worker.tasks``.
# autodiscover_tasks(packages=[...]) imports `<pkg>.tasks` for each entry, so
# we pass the parent package and let it import `apps.worker.tasks`. The
# submodules (profile_import, search, cv_generate, apply) are re-imported by
# `apps/worker/tasks/__init__.py` so their @celery_app.task decorators fire.
celery_app.autodiscover_tasks(["apps.worker"])


__all__ = ["celery_app"]
