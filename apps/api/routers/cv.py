"""CV generation and rendering endpoints.

See PRD §F4 (CV Generation) and §F5 (LLM Gateway). The generate endpoint
calls ``LLMGateway.generate_cv`` synchronously (request-scoped) and persists
the JSON + HTML; PDF/DOCX are rendered on demand via the rendering package.
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.deps import get_current_user, require_permission
from packages.common.config import get_settings
from packages.common.errors import (
    IntegrationError,
    NotFoundError,
    TenantIsolationError,
    ValidationFailedError,
)
from packages.common.ids import new_id
from packages.common.time import utc_now_iso
from packages.db.models import (
    Attachment,
    GeneratedCV,
    LLMConfig,
    Profile,
    SearchResult,
    User,
)
from packages.db.session import get_db
from packages.llm.gateway import LLMGateway
from packages.rendering.docx_renderer import render_cv_docx
from packages.rendering.html_to_pdf import render_cv_html, render_html_to_pdf
from packages.security.audit import record_audit


router = APIRouter(tags=["CV"])


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------


class GenerateBody(BaseModel):
    """POST /cv/generate body."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    profile_id: str
    search_result_id: Optional[str] = None
    jd_text: Optional[str] = None
    llm_config_id: Optional[str] = None
    template: str = "default"


class GeneratedCVOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    tenant_id: str
    profile_id: str
    search_result_id: Optional[str] = None
    llm_config_id: str
    prompt_version: str
    cv_json: dict[str, Any]
    cv_html: Optional[str] = None
    pdf_attachment_id: Optional[str] = None
    docx_attachment_id: Optional[str] = None
    tokens_in: Optional[int] = None
    tokens_out: Optional[int] = None
    cost_usd: Optional[float] = None
    duration_ms: Optional[int] = None
    created_at: str


class RegenerateBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    notes: Optional[str] = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _client_addr(request: Request) -> tuple[Optional[str], Optional[str]]:
    ip = request.client.host if request.client else None
    ua = request.headers.get("user-agent")
    return ip, ua


def _to_out(cv: GeneratedCV) -> GeneratedCVOut:
    try:
        cv_json = json.loads(cv.cv_json)
    except (TypeError, ValueError):
        cv_json = {}
    return GeneratedCVOut(
        id=cv.id,
        tenant_id=cv.tenant_id,
        profile_id=cv.profile_id,
        search_result_id=cv.search_result_id,
        llm_config_id=cv.llm_config_id,
        prompt_version=cv.prompt_version,
        cv_json=cv_json,
        cv_html=cv.cv_html,
        pdf_attachment_id=cv.cv_pdf_attachment_id,
        docx_attachment_id=cv.cv_docx_attachment_id,
        tokens_in=cv.tokens_in,
        tokens_out=cv.tokens_out,
        cost_usd=cv.cost_usd,
        duration_ms=cv.duration_ms,
        created_at=cv.created_at,
    )


async def _load_cv(
    db: AsyncSession, cv_id: str, tenant_id: str, user_id: str
) -> GeneratedCV:
    cv = await db.get(GeneratedCV, cv_id)
    if cv is None:
        raise NotFoundError("Generated CV not found")
    if cv.tenant_id != tenant_id or cv.owner_user_id != user_id:
        raise TenantIsolationError()
    return cv


async def _load_profile(
    db: AsyncSession, profile_id: str, tenant_id: str, user_id: str
) -> Profile:
    profile = await db.get(Profile, profile_id)
    if profile is None or profile.deleted_at is not None:
        raise NotFoundError("Profile not found")
    if profile.tenant_id != tenant_id or profile.owner_user_id != user_id:
        raise TenantIsolationError()
    return profile


async def _resolve_llm_config(
    db: AsyncSession, llm_config_id: Optional[str], tenant_id: str
) -> LLMConfig:
    if llm_config_id is not None:
        cfg = await db.get(LLMConfig, llm_config_id)
        if cfg is None:
            raise NotFoundError("LLM config not found")
        if cfg.tenant_id != tenant_id:
            raise TenantIsolationError()
        return cfg
    # Fall back to the tenant default.
    stmt = (
        select(LLMConfig)
        .where(LLMConfig.tenant_id == tenant_id, LLMConfig.is_default == 1)
        .limit(1)
    )
    cfg = (await db.execute(stmt)).scalar_one_or_none()
    if cfg is None:
        raise ValidationFailedError(
            "No LLM config provided and no default is configured for this tenant"
        )
    return cfg


async def _jd_for_request(
    db: AsyncSession,
    *,
    jd_text: Optional[str],
    search_result_id: Optional[str],
    tenant_id: str,
    user_id: str,
) -> str:
    if jd_text:
        return jd_text
    if search_result_id:
        from packages.db.models import SearchRun

        sr = await db.get(SearchResult, search_result_id)
        if sr is None:
            raise NotFoundError("Search result not found")
        run = await db.get(SearchRun, sr.search_run_id)
        if run is None or run.tenant_id != tenant_id or run.owner_user_id != user_id:
            raise TenantIsolationError()
        return sr.full_jd or sr.brief_jd or ""
    return ""


async def _profile_to_dict(db: AsyncSession, profile: Profile) -> dict[str, Any]:
    from apps.api.routers.profiles import _hydrate_profile

    pm = await _hydrate_profile(db, profile)
    return pm.model_dump()


async def _call_generate(
    cfg: LLMConfig, profile_dict: dict[str, Any], jd_text: str
) -> tuple[dict[str, Any], dict[str, Any]]:
    row = {
        "provider": cfg.provider,
        "model_name": cfg.model_name,
        "api_key_enc": bytes(cfg.api_key_enc) if cfg.api_key_enc is not None else None,
        "api_base_url": cfg.api_base_url,
        "temperature": cfg.temperature or 0.3,
        "max_tokens": cfg.max_tokens or 4096,
        "extra": json.loads(cfg.extra_json) if cfg.extra_json else None,
    }
    try:
        gateway = LLMGateway.from_config_row(row)
        payload = await gateway.generate_cv(profile_dict, jd_text)
    except Exception as exc:  # noqa: BLE001
        raise IntegrationError(f"LLM generation failed: {exc}") from exc
    meta = payload.pop("_meta", {}) or {}
    return payload, meta


def _attachment_path_for(tenant_id: str, cv_id: str, ext: str) -> Path:
    settings = get_settings()
    root = Path(settings.attachment_dir).resolve()
    dest = root / tenant_id / "generated_cv"
    dest.mkdir(parents=True, exist_ok=True)
    return dest / f"{cv_id}.{ext}"


async def _persist_attachment(
    db: AsyncSession,
    *,
    tenant_id: str,
    owner_user_id: str,
    kind: str,
    path: Path,
    filename: str,
    mime: str,
) -> Attachment:
    data = path.read_bytes()
    attachment = Attachment(
        id=new_id(),
        tenant_id=tenant_id,
        owner_user_id=owner_user_id,
        kind=kind,
        filename=filename,
        mime_type=mime,
        size_bytes=len(data),
        storage_path=str(path),
        sha256=hashlib.sha256(data).hexdigest(),
        created_at=utc_now_iso(),
    )
    db.add(attachment)
    await db.flush()
    return attachment


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.post("/cv/generate", response_model=GeneratedCVOut, status_code=201)
async def generate_cv(
    body: GenerateBody,
    request: Request,
    user: User = Depends(require_permission("cv.generate")),
    db: AsyncSession = Depends(get_db),
) -> GeneratedCVOut:
    profile = await _load_profile(db, body.profile_id, user.tenant_id, user.id)
    cfg = await _resolve_llm_config(db, body.llm_config_id, user.tenant_id)
    jd = await _jd_for_request(
        db,
        jd_text=body.jd_text,
        search_result_id=body.search_result_id,
        tenant_id=user.tenant_id,
        user_id=user.id,
    )
    profile_dict = await _profile_to_dict(db, profile)

    started = time.monotonic()
    payload, meta = await _call_generate(cfg, profile_dict, jd)
    duration_ms = int((time.monotonic() - started) * 1000)

    cv_html = payload.get("cv_html") or ""
    # If the model didn't return HTML, ask the template engine to assemble one.
    if not cv_html:
        cv_html = await render_cv_html(
            profile_dict, payload.get("sections"), template_name=body.template
        )

    cv = GeneratedCV(
        id=new_id(),
        tenant_id=user.tenant_id,
        owner_user_id=user.id,
        profile_id=profile.id,
        search_result_id=body.search_result_id,
        llm_config_id=cfg.id,
        prompt_version=meta.get("prompt_version", "cv_generate_v1"),
        cv_json=json.dumps(payload, ensure_ascii=False),
        cv_html=cv_html,
        tokens_in=meta.get("tokens_in"),
        tokens_out=meta.get("tokens_out"),
        cost_usd=None,
        duration_ms=duration_ms,
        created_at=utc_now_iso(),
    )
    db.add(cv)
    await db.flush()

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=user.tenant_id,
        actor_user_id=user.id,
        action="cv.generate",
        target_type="generated_cv",
        target_id=cv.id,
        metadata={
            "profile_id": profile.id,
            "search_result_id": body.search_result_id,
            "llm_config_id": cfg.id,
        },
        ip=ip,
        ua=ua,
    )
    await db.commit()
    return _to_out(cv)


@router.get("/cv/{cv_id}", response_model=GeneratedCVOut)
async def get_cv(
    cv_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> GeneratedCVOut:
    cv = await _load_cv(db, cv_id, user.tenant_id, user.id)
    return _to_out(cv)


@router.get("/cv/{cv_id}/pdf")
async def get_cv_pdf(
    cv_id: str,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    cv = await _load_cv(db, cv_id, user.tenant_id, user.id)
    html = cv.cv_html or ""
    if not html:
        raise ValidationFailedError("Generated CV has no HTML to render")

    # Reuse a cached attachment if one already exists; otherwise render once.
    if cv.cv_pdf_attachment_id is not None:
        attachment = await db.get(Attachment, cv.cv_pdf_attachment_id)
        if attachment is not None and Path(attachment.storage_path).exists():
            return FileResponse(
                attachment.storage_path,
                media_type="application/pdf",
                filename=attachment.filename,
            )

    pdf_path = _attachment_path_for(user.tenant_id, cv.id, "pdf")
    try:
        await render_html_to_pdf(html, str(pdf_path))
    except Exception as exc:  # noqa: BLE001
        raise IntegrationError(f"PDF rendering failed: {exc}") from exc

    attachment = await _persist_attachment(
        db,
        tenant_id=user.tenant_id,
        owner_user_id=user.id,
        kind="generated_cv",
        path=pdf_path,
        filename=f"cv-{cv.id}.pdf",
        mime="application/pdf",
    )
    cv.cv_pdf_attachment_id = attachment.id
    await db.flush()
    await db.commit()
    return FileResponse(
        str(pdf_path),
        media_type="application/pdf",
        filename=attachment.filename,
    )


@router.get("/cv/{cv_id}/docx")
async def get_cv_docx(
    cv_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    cv = await _load_cv(db, cv_id, user.tenant_id, user.id)

    if cv.cv_docx_attachment_id is not None:
        attachment = await db.get(Attachment, cv.cv_docx_attachment_id)
        if attachment is not None and Path(attachment.storage_path).exists():
            return FileResponse(
                attachment.storage_path,
                media_type=(
                    "application/vnd.openxmlformats-officedocument."
                    "wordprocessingml.document"
                ),
                filename=attachment.filename,
            )

    profile = await db.get(Profile, cv.profile_id)
    if profile is None:
        raise NotFoundError("Source profile no longer exists")
    profile_dict = await _profile_to_dict(db, profile)

    try:
        payload = json.loads(cv.cv_json) if cv.cv_json else {}
    except (TypeError, ValueError):
        payload = {}
    sections = payload.get("sections")

    docx_path = _attachment_path_for(user.tenant_id, cv.id, "docx")
    try:
        render_cv_docx(profile_dict, sections, str(docx_path))
    except Exception as exc:  # noqa: BLE001
        raise IntegrationError(f"DOCX rendering failed: {exc}") from exc

    attachment = await _persist_attachment(
        db,
        tenant_id=user.tenant_id,
        owner_user_id=user.id,
        kind="generated_cv",
        path=docx_path,
        filename=f"cv-{cv.id}.docx",
        mime=(
            "application/vnd.openxmlformats-officedocument."
            "wordprocessingml.document"
        ),
    )
    cv.cv_docx_attachment_id = attachment.id
    await db.flush()
    await db.commit()
    return FileResponse(
        str(docx_path),
        media_type=(
            "application/vnd.openxmlformats-officedocument."
            "wordprocessingml.document"
        ),
        filename=attachment.filename,
    )


@router.post("/cv/{cv_id}/regenerate", response_model=GeneratedCVOut, status_code=201)
async def regenerate_cv(
    cv_id: str,
    body: RegenerateBody,
    request: Request,
    user: User = Depends(require_permission("cv.generate")),
    db: AsyncSession = Depends(get_db),
) -> GeneratedCVOut:
    """Generate a fresh CV using the same profile/JD/LLM config as ``cv_id``,
    optionally appending ``notes`` to the JD to nudge the model."""
    src = await _load_cv(db, cv_id, user.tenant_id, user.id)

    profile = await _load_profile(db, src.profile_id, user.tenant_id, user.id)
    cfg = await _resolve_llm_config(db, src.llm_config_id, user.tenant_id)
    base_jd = await _jd_for_request(
        db,
        jd_text=None,
        search_result_id=src.search_result_id,
        tenant_id=user.tenant_id,
        user_id=user.id,
    )
    jd = base_jd
    if body.notes:
        jd = f"{base_jd}\n\n[Reviewer notes]\n{body.notes}".strip()

    profile_dict = await _profile_to_dict(db, profile)

    started = time.monotonic()
    payload, meta = await _call_generate(cfg, profile_dict, jd)
    duration_ms = int((time.monotonic() - started) * 1000)

    cv_html = payload.get("cv_html") or await render_cv_html(
        profile_dict, payload.get("sections")
    )
    cv = GeneratedCV(
        id=new_id(),
        tenant_id=user.tenant_id,
        owner_user_id=user.id,
        profile_id=profile.id,
        search_result_id=src.search_result_id,
        llm_config_id=cfg.id,
        prompt_version=meta.get("prompt_version", "cv_generate_v1"),
        cv_json=json.dumps(payload, ensure_ascii=False),
        cv_html=cv_html,
        tokens_in=meta.get("tokens_in"),
        tokens_out=meta.get("tokens_out"),
        cost_usd=None,
        duration_ms=duration_ms,
        created_at=utc_now_iso(),
    )
    db.add(cv)
    await db.flush()

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=user.tenant_id,
        actor_user_id=user.id,
        action="cv.regenerate",
        target_type="generated_cv",
        target_id=cv.id,
        metadata={"source_cv_id": src.id, "notes": body.notes},
        ip=ip,
        ua=ua,
    )
    await db.commit()
    return _to_out(cv)
