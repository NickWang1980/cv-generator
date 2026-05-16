"""Celery task — tailored CV generation.

Implements PRD §F4 (CV generation). Given a profile, a target JD (usually
sourced from a ``search_results`` row), and an ``llm_configs`` row, this
task drives :class:`packages.llm.gateway.LLMGateway` to produce a JSON
CV + HTML body, then persists a ``generated_cvs`` row capturing token
counts, cost, and latency.

Hooks for streaming progress over Redis pub/sub are left in place
(``cv_generate:{generated_cv_id}``) so a future iteration can stream
the LLM output incrementally; v1 simply publishes ``started`` and
``finished`` events.
"""
from __future__ import annotations

import asyncio
import json
import time
import uuid
from typing import Any

from sqlalchemy import select

from apps.worker.celery_app import celery_app
from apps.worker.playwright_pool import publish_progress
from packages.common.config import get_settings
from packages.common.logging import get_logger
from packages.db.models import (
    Award,
    Certificate,
    Education,
    Experience,
    GeneratedCV,
    LLMConfig,
    Language,
    Profile,
    Project,
    SearchResult,
    Skill,
)
from packages.db.repositories.base import _utcnow_iso
from packages.db.session import SessionLocal
from packages.llm.gateway import LLMGateway

log = get_logger(__name__)

CV_PROMPT_VERSION = "v1"


# Per-1k-token USD rates. Approximate, conservative — extend as new
# models arrive. Unknown models default to 0.0 so cost won't crash the
# task.
_RATE_TABLE: dict[str, tuple[float, float]] = {
    # (input_per_1k_usd, output_per_1k_usd)
    "gpt-4o": (0.005, 0.015),
    "gpt-4o-mini": (0.00015, 0.0006),
    "gpt-4-turbo": (0.01, 0.03),
    "gpt-3.5-turbo": (0.0005, 0.0015),
    "claude-3-5-sonnet": (0.003, 0.015),
    "claude-3-5-sonnet-latest": (0.003, 0.015),
    "claude-3-opus": (0.015, 0.075),
    "claude-3-haiku": (0.00025, 0.00125),
    "gemini-1.5-pro": (0.0035, 0.0105),
    "gemini-1.5-flash": (0.00035, 0.00105),
    "doubao-pro-32k": (0.0008, 0.002),
    "qwen-max": (0.002, 0.006),
}


def _estimate_cost(model: str, tokens_in: int, tokens_out: int) -> float:
    key = (model or "").strip().lower()
    rates = _RATE_TABLE.get(key)
    if rates is None:
        # Try a prefix match — many providers postfix dates / sizes.
        for k, v in _RATE_TABLE.items():
            if key.startswith(k):
                rates = v
                break
    if rates is None:
        return 0.0
    in_rate, out_rate = rates
    return round((tokens_in / 1000.0) * in_rate + (tokens_out / 1000.0) * out_rate, 6)


# ---------------------------------------------------------------------------
# Profile assembly
# ---------------------------------------------------------------------------


async def _build_profile_dict(profile_id: str) -> dict[str, Any]:
    """Compose the full profile + children dict consumed by the LLM."""
    async with SessionLocal() as db:
        prof = await db.get(Profile, profile_id)
        if prof is None:
            return {}

        async def _all(model):  # type: ignore[no-untyped-def]
            stmt = select(model).where(model.profile_id == profile_id)
            r = await db.execute(stmt)
            return list(r.scalars().all())

        experiences = await _all(Experience)
        educations = await _all(Education)
        skills = await _all(Skill)
        languages = await _all(Language)
        projects = await _all(Project)
        certificates = await _all(Certificate)
        awards = await _all(Award)

        def _row_to_dict(row: Any) -> dict[str, Any]:
            cols = row.__table__.c.keys()
            return {c: getattr(row, c) for c in cols}

        return {
            "profile": _row_to_dict(prof),
            "experiences": [_row_to_dict(r) for r in experiences],
            "educations": [_row_to_dict(r) for r in educations],
            "skills": [_row_to_dict(r) for r in skills],
            "languages": [_row_to_dict(r) for r in languages],
            "projects": [_row_to_dict(r) for r in projects],
            "certificates": [_row_to_dict(r) for r in certificates],
            "awards": [_row_to_dict(r) for r in awards],
        }


async def _resolve_jd_text(search_result_id: str | None, fallback: str | None) -> str:
    if fallback:
        return fallback
    if not search_result_id:
        return ""
    async with SessionLocal() as db:
        row = await db.get(SearchResult, search_result_id)
        if row is None:
            return ""
        return row.full_jd or row.brief_jd or ""


async def _load_gateway(llm_config_id: str) -> LLMGateway:
    async with SessionLocal() as db:
        row = await db.get(LLMConfig, llm_config_id)
        if row is None:
            raise RuntimeError(f"llm_config {llm_config_id} not found")
        return LLMGateway.from_config_row(
            {
                "provider": row.provider,
                "model_name": row.model_name,
                "api_key_enc": bytes(row.api_key_enc),
                "api_base_url": row.api_base_url,
                "temperature": row.temperature or 0.3,
                "max_tokens": row.max_tokens or 4096,
                "extra": json.loads(row.extra_json) if row.extra_json else {},
            }
        )


# ---------------------------------------------------------------------------
# Async core
# ---------------------------------------------------------------------------


async def _generate_cv_async(
    profile_id: str,
    search_result_id: str | None,
    jd_text: str | None,
    llm_config_id: str,
    user_id: str,
    tenant_id: str,
) -> str:
    settings = get_settings()
    new_id = str(uuid.uuid4())
    channel = f"cv_generate:{new_id}"

    await publish_progress(
        settings.redis_url,
        channel,
        {"event": "started", "generated_cv_id": new_id, "profile_id": profile_id},
    )

    profile_dict = await _build_profile_dict(profile_id)
    jd = await _resolve_jd_text(search_result_id, jd_text)
    gateway = await _load_gateway(llm_config_id)

    started = time.perf_counter()
    payload = await gateway.generate_cv(profile_dict, jd)
    duration_ms = int((time.perf_counter() - started) * 1000)

    meta: dict[str, Any] = payload.pop("_meta", {}) if isinstance(payload, dict) else {}
    tokens_in = int(meta.get("tokens_in") or 0)
    tokens_out = int(meta.get("tokens_out") or 0)
    model_name = str(meta.get("model") or gateway.model)
    cost_usd = _estimate_cost(model_name, tokens_in, tokens_out)

    cv_html = ""
    cv_json_for_db = payload
    if isinstance(payload, dict):
        cv_html = payload.get("cv_html") or ""

    # Persist.
    async with SessionLocal() as db:
        row = GeneratedCV(
            id=new_id,
            tenant_id=tenant_id,
            owner_user_id=user_id,
            profile_id=profile_id,
            search_result_id=search_result_id,
            llm_config_id=llm_config_id,
            prompt_version=CV_PROMPT_VERSION,
            cv_json=json.dumps(cv_json_for_db, ensure_ascii=False),
            cv_html=cv_html or None,
            cv_pdf_attachment_id=None,
            cv_docx_attachment_id=None,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cost_usd=cost_usd,
            duration_ms=duration_ms,
            created_at=_utcnow_iso(),
        )
        db.add(row)
        await db.commit()

    await publish_progress(
        settings.redis_url,
        channel,
        {
            "event": "finished",
            "generated_cv_id": new_id,
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "duration_ms": duration_ms,
            "cost_usd": cost_usd,
        },
    )
    return new_id


# ---------------------------------------------------------------------------
# Celery task
# ---------------------------------------------------------------------------


@celery_app.task(name="apps.worker.tasks.cv_generate.generate_cv", bind=True)
def generate_cv(
    self,  # noqa: ARG001
    profile_id: str,
    search_result_id: str | None,
    jd_text: str | None,
    llm_config_id: str,
    user_id: str,
    tenant_id: str,
) -> str:
    """Synchronous Celery wrapper — returns the new ``generated_cvs.id``."""
    log.info(
        "cv_generate.start",
        profile_id=profile_id,
        search_result_id=search_result_id,
        llm_config_id=llm_config_id,
    )
    return asyncio.run(
        _generate_cv_async(
            profile_id=profile_id,
            search_result_id=search_result_id,
            jd_text=jd_text,
            llm_config_id=llm_config_id,
            user_id=user_id,
            tenant_id=tenant_id,
        )
    )
