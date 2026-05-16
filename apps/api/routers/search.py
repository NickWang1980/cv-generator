"""Matrix job-search endpoints — create runs, view status, browse results.

See PRD §F3 (Matrix Job Search). Run creation is fire-and-forget: the API
inserts a ``search_runs`` row with ``status='queued'`` and dispatches the
scrape/score work to Celery; clients poll ``GET /search/runs/:id`` (or
subscribe via WebSocket) for live progress.
"""
from __future__ import annotations

import json
from typing import Any, Optional

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.deps import get_current_user, require_permission
from packages.common.errors import (
    NotFoundError,
    TenantIsolationError,
    ValidationFailedError,
)
from packages.common.time import utc_now_iso
from packages.db.models import Profile, SearchResult, SearchRun, User
from packages.db.repositories.search import (
    SearchResultRepository,
    SearchRunRepository,
)
from packages.db.session import get_db
from packages.domain.models import SearchQueryRequest
from packages.security.audit import record_audit


router = APIRouter(tags=["Search"])


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------


class CreateRunBody(BaseModel):
    """POST /search/runs body. Either a flat ``query`` object or shorthand
    fields parsed by :class:`SearchQueryRequest`."""

    model_config = ConfigDict(extra="forbid")

    profile_id: str
    query: Optional[SearchQueryRequest] = None


class SearchRunOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    tenant_id: str
    owner_user_id: str
    profile_id: str
    query: dict[str, Any]
    status: str
    total_found: int
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    created_at: str


class SearchResultOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    search_run_id: str
    site_config_id: str
    external_id: Optional[str] = None
    job_url: str
    job_title: str
    company: Optional[str] = None
    location: Optional[str] = None
    employment_type: Optional[str] = None
    posted_at: Optional[str] = None
    salary_text: Optional[str] = None
    brief_jd: Optional[str] = None
    full_jd: Optional[str] = None
    key_skills: Optional[list[str]] = None
    match_score: Optional[float] = None
    match_explain: Optional[dict[str, Any]] = None
    is_hidden: bool = False
    is_starred: bool = False
    created_at: str


class ResultsPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[SearchResultOut]
    page: int
    size: int
    total: int


class ResultMutateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_hidden: Optional[bool] = None
    is_starred: Optional[bool] = None


class BulkActionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    result_ids: list[str]
    action: str  # 'hide' | 'unhide' | 'star' | 'unstar'


class BulkActionOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    updated: int


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _client_addr(request: Request) -> tuple[Optional[str], Optional[str]]:
    ip = request.client.host if request.client else None
    ua = request.headers.get("user-agent")
    return ip, ua


def _parse_json(raw: Optional[str]) -> Any:
    if not raw:
        return None
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return None


def _run_to_out(run: SearchRun) -> SearchRunOut:
    return SearchRunOut(
        id=run.id,
        tenant_id=run.tenant_id,
        owner_user_id=run.owner_user_id,
        profile_id=run.profile_id,
        query=_parse_json(run.query_json) or {},
        status=run.status,
        total_found=run.total_found or 0,
        started_at=run.started_at,
        finished_at=run.finished_at,
        created_at=run.created_at,
    )


def _result_to_out(row: SearchResult) -> SearchResultOut:
    return SearchResultOut(
        id=row.id,
        search_run_id=row.search_run_id,
        site_config_id=row.site_config_id,
        external_id=row.external_id,
        job_url=row.job_url,
        job_title=row.job_title,
        company=row.company,
        location=row.location,
        employment_type=row.employment_type,
        posted_at=row.posted_at,
        salary_text=row.salary_text,
        brief_jd=row.brief_jd,
        full_jd=row.full_jd,
        key_skills=_parse_json(row.key_skills_json),
        match_score=row.match_score,
        match_explain=_parse_json(row.match_explain_json),
        is_hidden=bool(row.is_hidden),
        is_starred=bool(row.is_starred),
        created_at=row.created_at,
    )


async def _load_run(
    db: AsyncSession, run_id: str, tenant_id: str, user_id: str
) -> SearchRun:
    run = await db.get(SearchRun, run_id)
    if run is None:
        raise NotFoundError("Search run not found")
    if run.tenant_id != tenant_id or run.owner_user_id != user_id:
        raise TenantIsolationError()
    return run


async def _load_result_via_run(
    db: AsyncSession, result_id: str, tenant_id: str, user_id: str
) -> tuple[SearchResult, SearchRun]:
    row = await db.get(SearchResult, result_id)
    if row is None:
        raise NotFoundError("Search result not found")
    run = await db.get(SearchRun, row.search_run_id)
    if run is None or run.tenant_id != tenant_id or run.owner_user_id != user_id:
        raise TenantIsolationError()
    return row, run


def _enqueue_task(name: str, args: list[Any], queue: str) -> None:
    try:
        from apps.worker.celery_app import celery_app  # type: ignore[import-not-found]
    except Exception:  # pragma: no cover
        return
    celery_app.send_task(name, args=args, queue=queue)


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.post("/search/runs", response_model=SearchRunOut, status_code=202)
async def create_search_run(
    body: CreateRunBody,
    request: Request,
    user: User = Depends(require_permission("search.run")),
    db: AsyncSession = Depends(get_db),
) -> SearchRunOut:
    # Ensure profile belongs to user.
    profile = await db.get(Profile, body.profile_id)
    if profile is None or profile.deleted_at is not None:
        raise NotFoundError("Profile not found")
    if profile.tenant_id != user.tenant_id or profile.owner_user_id != user.id:
        raise TenantIsolationError()

    query_data = body.query.model_dump() if body.query is not None else {"profile_id": body.profile_id}

    repo = SearchRunRepository(db)
    run = await repo.create_run(
        tenant_id=user.tenant_id,
        owner_user_id=user.id,
        profile_id=body.profile_id,
        query_json=query_data,
    )

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=user.tenant_id,
        actor_user_id=user.id,
        action="search.create_run",
        target_type="search_run",
        target_id=run.id,
        metadata={"profile_id": body.profile_id},
        ip=ip,
        ua=ua,
    )
    await db.commit()

    _enqueue_task(
        "apps.worker.tasks.search.run_search",
        [run.id],
        "scrape",
    )
    return _run_to_out(run)


@router.get("/search/runs/{run_id}", response_model=SearchRunOut)
async def get_search_run(
    run_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SearchRunOut:
    run = await _load_run(db, run_id, user.tenant_id, user.id)
    return _run_to_out(run)


@router.get("/search/runs/{run_id}/results", response_model=ResultsPage)
async def list_search_results(
    run_id: str,
    sort: str = Query(default="match_score"),
    site_config_id: Optional[str] = Query(default=None),
    is_hidden: Optional[bool] = Query(default=None),
    is_starred: Optional[bool] = Query(default=None),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ResultsPage:
    run = await _load_run(db, run_id, user.tenant_id, user.id)

    filters: dict[str, Any] = {}
    if site_config_id is not None:
        filters["site_config_id"] = site_config_id
    if is_hidden is not None:
        filters["is_hidden"] = 1 if is_hidden else 0
    if is_starred is not None:
        filters["is_starred"] = 1 if is_starred else 0

    repo = SearchResultRepository(db)
    rows = list(await repo.list_results(run.id, sort=sort, filters=filters))
    total = len(rows)
    offset = (page - 1) * size
    page_rows = rows[offset : offset + size]
    return ResultsPage(
        items=[_result_to_out(r) for r in page_rows],
        page=page,
        size=size,
        total=total,
    )


@router.patch("/search/results/{result_id}", response_model=SearchResultOut)
async def patch_search_result(
    result_id: str,
    body: ResultMutateBody,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SearchResultOut:
    row, _ = await _load_result_via_run(db, result_id, user.tenant_id, user.id)
    if body.is_hidden is not None:
        row.is_hidden = 1 if body.is_hidden else 0
    if body.is_starred is not None:
        row.is_starred = 1 if body.is_starred else 0
    await db.flush()

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=user.tenant_id,
        actor_user_id=user.id,
        action="search.result.patch",
        target_type="search_result",
        target_id=row.id,
        metadata=body.model_dump(exclude_unset=True),
        ip=ip,
        ua=ua,
    )
    await db.commit()
    return _result_to_out(row)


@router.post("/search/results/bulk", response_model=BulkActionOut)
async def bulk_action(
    body: BulkActionBody,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> BulkActionOut:
    if not body.result_ids:
        return BulkActionOut(updated=0)

    action = body.action.lower().strip()
    field: str
    value: int
    if action == "hide":
        field, value = "is_hidden", 1
    elif action == "unhide":
        field, value = "is_hidden", 0
    elif action == "star":
        field, value = "is_starred", 1
    elif action == "unstar":
        field, value = "is_starred", 0
    else:
        raise ValidationFailedError(f"Unsupported action: {body.action}")

    # Tenant-scope check: limit updates to results in this user's runs.
    stmt = (
        select(SearchResult.id)
        .join(SearchRun, SearchRun.id == SearchResult.search_run_id)
        .where(
            SearchRun.tenant_id == user.tenant_id,
            SearchRun.owner_user_id == user.id,
            SearchResult.id.in_(body.result_ids),
        )
    )
    allowed_ids = [r[0] for r in (await db.execute(stmt)).all()]
    if not allowed_ids:
        return BulkActionOut(updated=0)

    upd = (
        update(SearchResult)
        .where(SearchResult.id.in_(allowed_ids))
        .values({field: value})
        .execution_options(synchronize_session=False)
    )
    await db.execute(upd)

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=user.tenant_id,
        actor_user_id=user.id,
        action=f"search.result.bulk_{action}",
        target_type="search_result",
        target_id=None,
        metadata={"result_ids": allowed_ids},
        ip=ip,
        ua=ua,
    )
    await db.commit()
    return BulkActionOut(updated=len(allowed_ids))
