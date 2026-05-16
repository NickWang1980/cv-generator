"""LLM configuration endpoints (provider, model, key, ping test).

See PRD §F7 (Settings) and §F5 (LLM Gateway). API keys are sealed at rest via
``packages.security.crypto.seal_with_kek``; tests round-trip a tiny ping
prompt through ``LLMGateway`` so the operator gets immediate feedback.
"""
from __future__ import annotations

import json
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.deps import require_permission
from packages.common.errors import (
    NotFoundError,
    TenantIsolationError,
    ValidationFailedError,
)
from packages.common.ids import new_id
from packages.common.time import utc_now_iso
from packages.db.models import LLMConfig, User
from packages.db.session import get_db
from packages.llm.gateway import LLMGateway
from packages.security.audit import record_audit
from packages.security.crypto import seal_with_kek


router = APIRouter(tags=["LLM"])


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------


_PROVIDER = Literal["doubao", "qwen", "openai", "anthropic", "gemini", "custom"]


class LLMConfigOut(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    tenant_id: str
    provider: str
    display_name: str
    api_base_url: Optional[str] = None
    model_name: str
    temperature: float
    max_tokens: int
    is_default: bool
    extra: Optional[dict[str, Any]] = None
    created_at: str
    updated_at: str


class CreateLLMConfigBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    provider: _PROVIDER
    display_name: str
    api_base_url: Optional[str] = None
    api_key: str
    model_name: str
    temperature: float = 0.3
    max_tokens: int = 4096
    is_default: bool = False
    extra: Optional[dict[str, Any]] = None


class UpdateLLMConfigBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    provider: Optional[_PROVIDER] = None
    display_name: Optional[str] = None
    api_base_url: Optional[str] = None
    api_key: Optional[str] = None
    model_name: Optional[str] = None
    temperature: Optional[float] = None
    max_tokens: Optional[int] = None
    is_default: Optional[bool] = None
    extra: Optional[dict[str, Any]] = None


class TestResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    success: bool
    provider: str
    model: str
    latency_ms: Optional[int] = None
    sample_text: Optional[str] = None
    error: Optional[str] = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _to_out(cfg: LLMConfig) -> LLMConfigOut:
    try:
        extra = json.loads(cfg.extra_json) if cfg.extra_json else None
    except (TypeError, ValueError):
        extra = None
    return LLMConfigOut(
        id=cfg.id,
        tenant_id=cfg.tenant_id,
        provider=cfg.provider,
        display_name=cfg.display_name,
        api_base_url=cfg.api_base_url,
        model_name=cfg.model_name,
        temperature=cfg.temperature if cfg.temperature is not None else 0.3,
        max_tokens=cfg.max_tokens if cfg.max_tokens is not None else 4096,
        is_default=bool(cfg.is_default),
        extra=extra,
        created_at=cfg.created_at,
        updated_at=cfg.updated_at,
    )


async def _load_cfg(
    db: AsyncSession, cfg_id: str, tenant_id: str
) -> LLMConfig:
    cfg = await db.get(LLMConfig, cfg_id)
    if cfg is None:
        raise NotFoundError("LLM config not found")
    if cfg.tenant_id != tenant_id:
        raise TenantIsolationError()
    return cfg


async def _clear_other_defaults(
    db: AsyncSession, tenant_id: str, except_id: Optional[str]
) -> None:
    stmt = (
        update(LLMConfig)
        .where(LLMConfig.tenant_id == tenant_id, LLMConfig.is_default == 1)
        .values(is_default=0, updated_at=utc_now_iso())
        .execution_options(synchronize_session=False)
    )
    if except_id is not None:
        stmt = stmt.where(LLMConfig.id != except_id)
    await db.execute(stmt)


def _client_addr(request: Request) -> tuple[Optional[str], Optional[str]]:
    ip = request.client.host if request.client else None
    ua = request.headers.get("user-agent")
    return ip, ua


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.get("/llm-configs", response_model=list[LLMConfigOut])
async def list_llm_configs(
    user: User = Depends(require_permission("llm.manage")),
    db: AsyncSession = Depends(get_db),
) -> list[LLMConfigOut]:
    stmt = (
        select(LLMConfig)
        .where(LLMConfig.tenant_id == user.tenant_id)
        .order_by(LLMConfig.is_default.desc(), LLMConfig.display_name.asc())
    )
    result = await db.execute(stmt)
    return [_to_out(c) for c in result.scalars().all()]


@router.post("/llm-configs", response_model=LLMConfigOut, status_code=201)
async def create_llm_config(
    body: CreateLLMConfigBody,
    request: Request,
    user: User = Depends(require_permission("llm.manage")),
    db: AsyncSession = Depends(get_db),
) -> LLMConfigOut:
    if not body.api_key:
        raise ValidationFailedError("api_key is required")
    sealed = seal_with_kek(body.api_key.encode("utf-8"))
    now = utc_now_iso()
    cfg = LLMConfig(
        id=new_id(),
        tenant_id=user.tenant_id,
        provider=body.provider,
        display_name=body.display_name,
        api_base_url=body.api_base_url,
        api_key_enc=sealed,
        model_name=body.model_name,
        temperature=body.temperature,
        max_tokens=body.max_tokens,
        is_default=1 if body.is_default else 0,
        extra_json=json.dumps(body.extra, ensure_ascii=False) if body.extra else None,
        created_at=now,
        updated_at=now,
    )
    db.add(cfg)
    await db.flush()
    if body.is_default:
        await _clear_other_defaults(db, user.tenant_id, cfg.id)

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=user.tenant_id,
        actor_user_id=user.id,
        action="llm.create",
        target_type="llm_config",
        target_id=cfg.id,
        metadata={"provider": cfg.provider, "model": cfg.model_name},
        ip=ip,
        ua=ua,
    )
    await db.commit()
    return _to_out(cfg)


@router.patch("/llm-configs/{cfg_id}", response_model=LLMConfigOut)
async def update_llm_config(
    cfg_id: str,
    body: UpdateLLMConfigBody,
    request: Request,
    user: User = Depends(require_permission("llm.manage")),
    db: AsyncSession = Depends(get_db),
) -> LLMConfigOut:
    cfg = await _load_cfg(db, cfg_id, user.tenant_id)

    changes: dict[str, Any] = {}
    if body.provider is not None:
        cfg.provider = body.provider
        changes["provider"] = body.provider
    if body.display_name is not None:
        cfg.display_name = body.display_name
        changes["display_name"] = body.display_name
    if body.api_base_url is not None:
        cfg.api_base_url = body.api_base_url
        changes["api_base_url"] = body.api_base_url
    if body.api_key is not None:
        if not body.api_key:
            raise ValidationFailedError("api_key must be non-empty")
        cfg.api_key_enc = seal_with_kek(body.api_key.encode("utf-8"))
        changes["api_key_changed"] = True
    if body.model_name is not None:
        cfg.model_name = body.model_name
        changes["model_name"] = body.model_name
    if body.temperature is not None:
        cfg.temperature = body.temperature
        changes["temperature"] = body.temperature
    if body.max_tokens is not None:
        cfg.max_tokens = body.max_tokens
        changes["max_tokens"] = body.max_tokens
    if body.extra is not None:
        cfg.extra_json = json.dumps(body.extra, ensure_ascii=False)
        changes["extra"] = body.extra
    if body.is_default is not None:
        cfg.is_default = 1 if body.is_default else 0
        changes["is_default"] = bool(body.is_default)
    cfg.updated_at = utc_now_iso()
    await db.flush()
    if body.is_default:
        await _clear_other_defaults(db, user.tenant_id, cfg.id)

    ip, ua = _client_addr(request)
    await record_audit(
        db,
        tenant_id=user.tenant_id,
        actor_user_id=user.id,
        action="llm.update",
        target_type="llm_config",
        target_id=cfg.id,
        metadata=changes or None,
        ip=ip,
        ua=ua,
    )
    await db.commit()
    return _to_out(cfg)


@router.post("/llm-configs/{cfg_id}/test", response_model=TestResult)
async def test_llm_config(
    cfg_id: str,
    user: User = Depends(require_permission("llm.manage")),
    db: AsyncSession = Depends(get_db),
) -> TestResult:
    cfg = await _load_cfg(db, cfg_id, user.tenant_id)

    row = {
        "provider": cfg.provider,
        "model_name": cfg.model_name,
        "api_key_enc": bytes(cfg.api_key_enc) if cfg.api_key_enc is not None else None,
        "api_base_url": cfg.api_base_url,
        "temperature": cfg.temperature or 0.3,
        "max_tokens": min(cfg.max_tokens or 64, 64),
        "extra": json.loads(cfg.extra_json) if cfg.extra_json else None,
    }

    import time

    started = time.monotonic()
    try:
        gateway = LLMGateway.from_config_row(row)
        # Direct provider ping to avoid the heavyweight structured-call pipeline.
        response = await gateway._chat(  # type: ignore[attr-defined]
            system="You are a connectivity probe. Reply with one word.",
            user="ping",
        )
        elapsed_ms = int((time.monotonic() - started) * 1000)
        return TestResult(
            success=True,
            provider=cfg.provider,
            model=cfg.model_name,
            latency_ms=elapsed_ms,
            sample_text=(response.text or "")[:200],
        )
    except Exception as exc:  # noqa: BLE001 - surface the real error
        elapsed_ms = int((time.monotonic() - started) * 1000)
        return TestResult(
            success=False,
            provider=cfg.provider,
            model=cfg.model_name,
            latency_ms=elapsed_ms,
            error=str(exc),
        )
