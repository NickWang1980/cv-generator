"""Auto-apply RPA endpoints.

See PRD §F6 (Apply / RPA Engine). Submitting an application enqueues a Celery
task and returns a ``job_id`` that clients use to subscribe via WebSocket or
poll via ``GET /apply/:job_id``. The actual RPA flow lives in
``apps.worker.tasks.apply.run_apply`` (created by a sibling agent).
"""
from __future__ import annotations

import json
from typing import Any, Optional

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.deps import get_current_user, require_permission
from packages.common.errors import (
    NotFoundError,
    TenantIsolationError,
    ValidationFailedError,
)
from packages.common.ids import new_id
from packages.common.time import utc_now_iso
from packages.db.models import (
    Application,
    GeneratedCV,
    SearchResult,
    SearchRun,
    User,
)
from packages.db.session import get_db
from packages.security.audit import record_audit


router = APIRouter(tags=["Apply"])


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------


class ApplyBody(BaseModel):
    """POST /apply body."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    search_result_id: str
    generated_cv_id: str
    confirm: bool = False
    cover_letter: Optional[str] = None
    dry_run: bool = False


class JobOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    job_id: str
    status: str
    progress: int = 0
    message: Optional[str] = None
    application_id: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    payload: Optional[dict[str, Any]] = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


# Apply jobs are tracked in their own light-weight table — they're not part of
# the canonical schema because the RPA worker is the only consumer.
_ENSURE_APPLY_JOBS_SQL = text(
    """
    CREATE TABLE IF NOT EXISTS apply_jobs (
        id TEXT PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        owner_user_id TEXT NOT NULL,
        search_result_id TEXT NOT NULL,
        generated_cv_id TEXT NOT NULL,
        application_id TEXT,
        status TEXT NOT NULL,
        progress INTEGER NOT NULL DEFAULT 0,
        message TEXT,
        payload_json TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """
)

_INSERT_APPLY_JOB_SQL = text(
    """
    INSERT INTO apply_jobs (
        id, tenant_id, owner_user_id, search_result_id, generated_cv_id,
        status, progress, payload_json, created_at, updated_at
    ) VALUES (
        :id, :tenant_id, :owner_user_id, :search_result_id, :generated_cv_id,
        :status, :progress, :payload_json, :created_at, :updated_at
    )
    """
)

_SELECT_APPLY_JOB_SQL = text(
    "SELECT * FROM apply_jobs WHERE id = :id LIMIT 1"
)


def _client_addr(request: Request) -> tuple[Optional[str], Optional[str]]:
    ip = request.client.host if request.client else None
    ua = request.headers.get("user-agent")
    return ip, ua


def _enqueue_task(name: str, args: list[Any], queue: str) -> None:
    try:
        from apps.worker.celery_app import celery_app  # type: ignore[import-not-found]
    except Exception:  # pragma: no cover
        return
    celery_app.send_task(name, args=args, queue=queue)


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.post("/apply", response_model=JobOut, status_code=202)
async def submit_apply(
    body: ApplyBody,
    request: Request,
    user: User = Depends(require_permission("apply.run")),
    db: AsyncSession = Depends(get_db),
) -> JobOut:
    if not body.confirm and not body.dry_run:
        raise ValidationFailedError(
            "confirm=true is required (or pass dry_run=true to preview)"
        )

    sr = await db.get(SearchResult, body.search_result_id)
    if sr is None:
        raise NotFoundError("Search result not found")
    run = await db.get(SearchRun, sr.search_run_id)
    if run is None or run.tenant_id != user.tenant_id or run.owner_user_id != user.id:
        raise TenantIsolationError()

    cv = await db.get(GeneratedCV, body.generated_cv_id)
    if cv is None:
        raise NotFoundError("Generated CV not found")
    if cv.tenant_id != user.tenant_id or cv.owner_user_id != user.id:
        raise TenantIsolationError()

    await db.execute(_ENSURE_APPLY_JOBS_SQL)
    job_id = new_id()
    now = utc_now_iso()
    payload = {
        "cover_letter": body.cover_letter,
        "dry_run": body.dry_run,
    }
    await db.execute(
        _INSERT_APPLY_JOB_SQL,
        {
            "id": job_id,
            "tenant_id": user.tenant_id,
            "owner_user_id": user.id,
            "search_result_id": body.search_result_id,
            "generated_cv_id": body.generated_cv_id,
            "status": "queued",
            "progress": 0,
            "payload_json": json.dumps(payload, ensure_ascii=False),
            "created_at": now,
            "updated_at": now,
        },
    )

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=user.tenant_id,
        actor_user_id=user.id,
        action="apply.submit",
        target_type="apply_job",
        target_id=job_id,
        metadata={
            "search_result_id": body.search_result_id,
            "generated_cv_id": body.generated_cv_id,
            "dry_run": body.dry_run,
        },
        ip=ip,
        ua=ua,
    )
    await db.commit()

    _enqueue_task(
        "apps.worker.tasks.apply.run_apply",
        [job_id],
        "apply",
    )
    return JobOut(
        job_id=job_id,
        status="queued",
        progress=0,
        created_at=now,
        updated_at=now,
        payload=payload,
    )


@router.get("/apply/{job_id}", response_model=JobOut)
async def get_apply_status(
    job_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> JobOut:
    await db.execute(_ENSURE_APPLY_JOBS_SQL)
    result = await db.execute(_SELECT_APPLY_JOB_SQL, {"id": job_id})
    row = result.mappings().first()
    if row is None:
        raise NotFoundError("Apply job not found")
    if row["tenant_id"] != user.tenant_id or row["owner_user_id"] != user.id:
        raise TenantIsolationError()

    try:
        payload = json.loads(row["payload_json"]) if row.get("payload_json") else None
    except (TypeError, ValueError):
        payload = None
    return JobOut(
        job_id=row["id"],
        status=row["status"],
        progress=row.get("progress", 0) or 0,
        message=row.get("message"),
        application_id=row.get("application_id"),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        payload=payload,
    )
