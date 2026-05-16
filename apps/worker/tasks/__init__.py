"""Celery task package.

Importing this module side-effects the registration of every task in the
sub-modules below — the @celery_app.task decorators only run when the file
is imported. `celery_app.autodiscover_tasks(["apps.worker"])` calls into
this __init__ once at worker startup.
"""
from __future__ import annotations

from apps.worker.tasks import apply, cv_generate, profile_import, search  # noqa: F401
