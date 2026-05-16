"""Applications CRUD + timeline events + CSV export.

See PRD §F7 (Applications). Provides filterable list, kanban view, manual
event capture, artifact listing, and a CSV export endpoint for offline use.
"""
from __future__ import annotations

import csv
import io
import json
from collections import defaultdict
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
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
    ApplicationArtifact,
    ApplicationEvent,
    User,
)
from packages.db.repositories.applications import ApplicationRepository
from packages.db.session import get_db
from packages.domain.models import ApplicationRequest, ApplicationStatusUpdate
from packages.security.audit import record_audit


router = APIRouter(tags=["Applications"])


_STATUSES = (
    "draft",
    "submitted",
    "viewed",
    "responded",
    "interview",
    "offer",
    "rejected",
    "withdrawn",
)


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------


class ApplicationOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    tenant_id: str
    owner_user_id: str
    profile_id: str
    search_result_id: Optional[str] = None
    generated_cv_id: Optional[str] = None
    company: str
    job_title: str
    job_url: Optional[str] = None
    application_url: Optional[str] = None
    status: str
    applied_at: Optional[str] = None
    source: Optional[str] = None
    notes: Optional[str] = None
    follow_up_at: Optional[str] = None
    created_at: str
    updated_at: str


class KanbanColumn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str
    items: list[ApplicationOut]


class KanbanView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    columns: list[KanbanColumn]


class EventBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    event_type: str
    payload: Optional[dict[str, Any]] = None


class EventOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    application_id: str
    event_type: str
    payload: Optional[dict[str, Any]] = None
    created_at: str


class ArtifactOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    application_id: str
    attachment_id: str
    kind: str


class DeletedOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deleted: bool = True


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _client_addr(request: Request) -> tuple[Optional[str], Optional[str]]:
    ip = request.client.host if request.client else None
    ua = request.headers.get("user-agent")
    return ip, ua


def _to_out(a: Application) -> ApplicationOut:
    return ApplicationOut(
        id=a.id,
        tenant_id=a.tenant_id,
        owner_user_id=a.owner_user_id,
        profile_id=a.profile_id,
        search_result_id=a.search_result_id,
        generated_cv_id=a.generated_cv_id,
        company=a.company,
        job_title=a.job_title,
        job_url=a.job_url,
        application_url=a.application_url,
        status=a.status,
        applied_at=a.applied_at,
        source=a.source,
        notes=a.notes,
        follow_up_at=a.follow_up_at,
        created_at=a.created_at,
        updated_at=a.updated_at,
    )


def _event_to_out(e: ApplicationEvent) -> EventOut:
    try:
        payload = json.loads(e.payload_json) if e.payload_json else None
    except (TypeError, ValueError):
        payload = None
    return EventOut(
        id=e.id,
        application_id=e.application_id,
        event_type=e.event_type,
        payload=payload,
        created_at=e.created_at,
    )


def _artifact_to_out(a: ApplicationArtifact) -> ArtifactOut:
    return ArtifactOut(
        id=a.id,
        application_id=a.application_id,
        attachment_id=a.attachment_id,
        kind=a.kind,
    )


async def _load_app(
    db: AsyncSession, app_id: str, tenant_id: str, user_id: str
) -> Application:
    a = await db.get(Application, app_id)
    if a is None or a.deleted_at is not None:
        raise NotFoundError("Application not found")
    if a.tenant_id != tenant_id or a.owner_user_id != user_id:
        raise TenantIsolationError()
    return a


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


# CSV export is registered first so its literal path wins matching over the
# generic ``/applications/{app_id}`` route below (FastAPI matches routes in
# declaration order).


@router.get("/applications/export.csv")
async def export_applications_csv(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    stmt = select(Application).where(
        Application.tenant_id == user.tenant_id,
        Application.owner_user_id == user.id,
        Application.deleted_at.is_(None),
    ).order_by(Application.created_at.desc())
    result = await db.execute(stmt)
    rows = result.scalars().all()

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "id",
            "company",
            "job_title",
            "status",
            "applied_at",
            "source",
            "job_url",
            "application_url",
            "profile_id",
            "search_result_id",
            "generated_cv_id",
            "notes",
            "follow_up_at",
            "created_at",
            "updated_at",
        ]
    )
    for a in rows:
        writer.writerow(
            [
                a.id,
                a.company,
                a.job_title,
                a.status,
                a.applied_at or "",
                a.source or "",
                a.job_url or "",
                a.application_url or "",
                a.profile_id,
                a.search_result_id or "",
                a.generated_cv_id or "",
                (a.notes or "").replace("\n", " "),
                a.follow_up_at or "",
                a.created_at,
                a.updated_at,
            ]
        )

    buffer.seek(0)
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv",
        headers={
            "Content-Disposition": 'attachment; filename="applications.csv"',
        },
    )


@router.get("/applications")
async def list_applications(
    status: Optional[str] = Query(default=None),
    profile_id: Optional[str] = Query(default=None),
    view: Optional[Literal["kanban"]] = Query(default=None),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Any:
    stmt = select(Application).where(
        Application.tenant_id == user.tenant_id,
        Application.owner_user_id == user.id,
        Application.deleted_at.is_(None),
    )
    if status is not None:
        if status not in _STATUSES:
            raise ValidationFailedError(f"Invalid status: {status}")
        stmt = stmt.where(Application.status == status)
    if profile_id is not None:
        stmt = stmt.where(Application.profile_id == profile_id)
    stmt = stmt.order_by(Application.updated_at.desc())

    result = await db.execute(stmt)
    rows = list(result.scalars().all())

    if view == "kanban":
        grouped: dict[str, list[ApplicationOut]] = defaultdict(list)
        for row in rows:
            grouped[row.status].append(_to_out(row))
        return KanbanView(
            columns=[
                KanbanColumn(status=s, items=grouped.get(s, [])) for s in _STATUSES
            ]
        )

    offset = (page - 1) * size
    page_rows = rows[offset : offset + size]
    return {
        "items": [_to_out(r) for r in page_rows],
        "page": page,
        "size": size,
        "total": len(rows),
    }


@router.post("/applications", response_model=ApplicationOut, status_code=201)
async def create_application(
    body: ApplicationRequest,
    request: Request,
    user: User = Depends(require_permission("application.manage")),
    db: AsyncSession = Depends(get_db),
) -> ApplicationOut:
    now = utc_now_iso()
    app = Application(
        id=new_id(),
        tenant_id=user.tenant_id,
        owner_user_id=user.id,
        profile_id=body.profile_id,
        search_result_id=body.search_result_id,
        generated_cv_id=body.generated_cv_id,
        company=body.company,
        job_title=body.job_title,
        job_url=body.job_url,
        application_url=body.application_url,
        status=body.status,
        applied_at=body.applied_at,
        source=body.source,
        notes=body.notes,
        follow_up_at=body.follow_up_at,
        created_at=now,
        updated_at=now,
    )
    db.add(app)
    await db.flush()

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=user.tenant_id,
        actor_user_id=user.id,
        action="application.create",
        target_type="application",
        target_id=app.id,
        metadata={"company": app.company, "job_title": app.job_title},
        ip=ip,
        ua=ua,
    )
    await db.commit()
    return _to_out(app)


@router.get("/applications/{app_id}", response_model=ApplicationOut)
async def get_application(
    app_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ApplicationOut:
    a = await _load_app(db, app_id, user.tenant_id, user.id)
    return _to_out(a)


@router.patch("/applications/{app_id}", response_model=ApplicationOut)
async def update_application(
    app_id: str,
    body: ApplicationStatusUpdate,
    request: Request,
    user: User = Depends(require_permission("application.manage")),
    db: AsyncSession = Depends(get_db),
) -> ApplicationOut:
    a = await _load_app(db, app_id, user.tenant_id, user.id)

    changes: dict[str, Any] = {}
    if body.status != a.status:
        changes["status"] = body.status
        a.status = body.status
        # Auto-record timeline event for the transition.
        repo = ApplicationRepository(db)
        await repo.add_event(
            a.id, "status_change", {"from": a.status, "to": body.status}
        )
    if body.notes is not None:
        a.notes = body.notes
        changes["notes"] = body.notes
    if body.follow_up_at is not None:
        a.follow_up_at = body.follow_up_at
        changes["follow_up_at"] = body.follow_up_at
    if body.applied_at is not None:
        a.applied_at = body.applied_at
        changes["applied_at"] = body.applied_at
    a.updated_at = utc_now_iso()
    await db.flush()

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=user.tenant_id,
        actor_user_id=user.id,
        action="application.update",
        target_type="application",
        target_id=a.id,
        metadata=changes or None,
        ip=ip,
        ua=ua,
    )
    await db.commit()
    return _to_out(a)


@router.delete("/applications/{app_id}", response_model=DeletedOut)
async def delete_application(
    app_id: str,
    request: Request,
    user: User = Depends(require_permission("application.manage")),
    db: AsyncSession = Depends(get_db),
) -> DeletedOut:
    a = await _load_app(db, app_id, user.tenant_id, user.id)
    now = utc_now_iso()
    a.deleted_at = now
    a.updated_at = now
    await db.flush()

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=user.tenant_id,
        actor_user_id=user.id,
        action="application.delete",
        target_type="application",
        target_id=a.id,
        ip=ip,
        ua=ua,
    )
    await db.commit()
    return DeletedOut()


@router.get("/applications/{app_id}/artifacts", response_model=list[ArtifactOut])
async def list_artifacts(
    app_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ArtifactOut]:
    a = await _load_app(db, app_id, user.tenant_id, user.id)
    stmt = select(ApplicationArtifact).where(
        ApplicationArtifact.application_id == a.id
    )
    result = await db.execute(stmt)
    return [_artifact_to_out(x) for x in result.scalars().all()]


@router.post("/applications/{app_id}/events", response_model=EventOut, status_code=201)
async def add_event(
    app_id: str,
    body: EventBody,
    request: Request,
    user: User = Depends(require_permission("application.manage")),
    db: AsyncSession = Depends(get_db),
) -> EventOut:
    a = await _load_app(db, app_id, user.tenant_id, user.id)
    repo = ApplicationRepository(db)
    event = await repo.add_event(a.id, body.event_type, body.payload or None)
    a.updated_at = utc_now_iso()
    await db.flush()

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=user.tenant_id,
        actor_user_id=user.id,
        action="application.event",
        target_type="application_event",
        target_id=event.id,
        metadata={
            "application_id": a.id,
            "event_type": body.event_type,
        },
        ip=ip,
        ua=ua,
    )
    await db.commit()
    return _event_to_out(event)


