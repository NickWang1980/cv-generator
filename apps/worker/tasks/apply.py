"""Celery task — one-click job application via RPA.

Implements PRD §F5 (lines 645-666). Picks up a ``search_result_id`` and a
``generated_cv_id``, opens the application URL inside a pooled Playwright
context with the appropriate site cookies, resolves an
:class:`packages.adapters.FormAdapter`, plans the form fill, optionally
waits for a human ``confirm`` event, then executes the plan.

Progress events are streamed on Redis channel ``apply:{job_id}`` (job_id
is the celery task_id, which the API exposes when scheduling the apply).
Special events:

* ``plan_ready``       — adapter returned a plan
* ``needs_review``     — at least one field has confidence < 0.7
* ``captcha_needed``   — adapter signalled a captcha
* ``captcha_resolved`` — the human-in-the-loop has cleared it (RX-only)
* ``finished``         — application row written
"""
from __future__ import annotations

import asyncio
import json
import uuid
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import select

from apps.worker.celery_app import celery_app
from apps.worker.playwright_pool import get_context, publish_progress
from packages.adapters import resolve_adapter
from packages.common.config import get_settings
from packages.common.logging import get_logger
from packages.db.models import (
    Application,
    Attachment,
    GeneratedCV,
    Profile,
    SearchResult,
    SiteConfig,
    SiteCredential,
)
from packages.db.repositories.applications import ApplicationRepository
from packages.db.repositories.base import _utcnow_iso
from packages.db.session import SessionLocal

log = get_logger(__name__)


CONFIRM_TIMEOUT_SECONDS = 120  # PRD §F5 — 2 min human-in-the-loop window
CAPTCHA_TIMEOUT_SECONDS = 300


# ---------------------------------------------------------------------------
# Redis-side helpers — listen for one event on a control channel
# ---------------------------------------------------------------------------


async def _wait_for_event(
    redis_url: str,
    channel: str,
    event_name: str,
    timeout_seconds: int,
) -> dict[str, Any] | None:
    """Block until a JSON message with ``event == event_name`` arrives on
    ``channel`` or until the timeout elapses. Returns ``None`` on timeout.
    """
    try:
        import redis.asyncio as aioredis  # type: ignore[import-not-found]
    except ImportError:  # pragma: no cover
        log.warning("apply.wait_for_event.redis_missing")
        return None

    client = aioredis.from_url(redis_url)
    pubsub = client.pubsub()
    try:
        await pubsub.subscribe(channel)
        deadline = asyncio.get_event_loop().time() + timeout_seconds
        while True:
            remaining = deadline - asyncio.get_event_loop().time()
            if remaining <= 0:
                return None
            try:
                msg = await asyncio.wait_for(
                    pubsub.get_message(ignore_subscribe_messages=True),
                    timeout=remaining,
                )
            except asyncio.TimeoutError:
                return None
            if msg is None:
                continue
            data = msg.get("data")
            if isinstance(data, bytes):
                data = data.decode("utf-8", errors="replace")
            if not isinstance(data, str):
                continue
            try:
                payload = json.loads(data)
            except Exception:  # noqa: BLE001
                continue
            if payload.get("event") == event_name:
                return payload
    finally:
        try:
            await pubsub.unsubscribe(channel)
            await pubsub.aclose()
        except Exception:  # noqa: BLE001
            pass
        try:
            await client.aclose()
        except AttributeError:
            try:
                await client.close()
            except Exception:  # noqa: BLE001
                pass


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _plan_to_jsonable(plan: list[Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for f in plan:
        if is_dataclass(f):
            out.append(asdict(f))
        elif isinstance(f, dict):
            out.append(f)
        else:
            out.append(
                {
                    k: getattr(f, k, None)
                    for k in ("locator", "value", "field_type", "label", "confidence")
                }
            )
    return out


async def _load_profile_dict(profile_id: str) -> dict[str, Any]:
    async with SessionLocal() as db:
        prof = await db.get(Profile, profile_id)
        if prof is None:
            return {}
        return {c: getattr(prof, c) for c in prof.__table__.c.keys()}


async def _load_cv_path(generated_cv_id: str) -> tuple[str, str | None]:
    """Return (cv_path, profile_id). The cv_path is best-effort —
    we use the PDF attachment if present, otherwise the inlined HTML
    written to a tmp file.
    """
    settings = get_settings()
    async with SessionLocal() as db:
        cv = await db.get(GeneratedCV, generated_cv_id)
        if cv is None:
            return "", None

        if cv.cv_pdf_attachment_id:
            att = await db.get(Attachment, cv.cv_pdf_attachment_id)
            if att and att.storage_path:
                return att.storage_path, cv.profile_id

        # Fallback: dump the HTML alongside attachments dir.
        attach_dir = Path(settings.attachment_dir)
        attach_dir.mkdir(parents=True, exist_ok=True)
        path = attach_dir / f"generated_cv_{generated_cv_id}.html"
        if cv.cv_html:
            path.write_text(cv.cv_html, encoding="utf-8")
            return str(path), cv.profile_id
        return "", cv.profile_id


async def _resolve_credential_for_url(
    tenant_id: str, owner_user_id: str, url: str
) -> str:
    """Match the URL host to a configured SiteConfig.base_url and return
    a credential id usable by the Playwright pool. Falls back to an
    anonymous key when no credential is found.
    """
    from urllib.parse import urlparse

    host = (urlparse(url).hostname or "").lower()
    if not host:
        return f"anon::no-url::{uuid.uuid4()}"

    async with SessionLocal() as db:
        stmt = select(SiteConfig).where(SiteConfig.tenant_id == tenant_id)
        result = await db.execute(stmt)
        rows = list(result.scalars().all())

    chosen: SiteConfig | None = None
    for cfg in rows:
        try:
            cfg_host = (urlparse(cfg.base_url).hostname or "").lower()
        except Exception:  # noqa: BLE001
            cfg_host = ""
        if cfg_host and (host == cfg_host or host.endswith("." + cfg_host)):
            chosen = cfg
            break

    if chosen is None:
        return f"anon::{host}"

    async with SessionLocal() as db:
        stmt = (
            select(SiteCredential)
            .where(
                SiteCredential.tenant_id == tenant_id,
                SiteCredential.owner_user_id == owner_user_id,
                SiteCredential.site_config_id == chosen.id,
            )
            .limit(1)
        )
        result = await db.execute(stmt)
        cred = result.scalar_one_or_none()
        if cred is None:
            return f"anon::{chosen.id}"
        return cred.id


# ---------------------------------------------------------------------------
# Async core
# ---------------------------------------------------------------------------


async def _run_apply_async(
    search_result_id: str,
    generated_cv_id: str,
    confirm: bool,
    user_id: str,
    tenant_id: str,
    job_id: str,
) -> str:
    settings = get_settings()
    channel = f"apply:{job_id}"

    # 1. Resolve URL + metadata from the search_result row.
    async with SessionLocal() as db:
        sr = await db.get(SearchResult, search_result_id)
        if sr is None:
            log.error("apply.search_result_missing", search_result_id=search_result_id)
            await publish_progress(
                settings.redis_url,
                channel,
                {"event": "failed", "reason": "search_result_missing"},
            )
            raise RuntimeError("search_result not found")
        job_url = sr.job_url
        company = sr.company or ""
        job_title = sr.job_title or ""

    cv_path, profile_id = await _load_cv_path(generated_cv_id)
    if not profile_id:
        raise RuntimeError("generated_cv missing profile_id")
    profile_dict = await _load_profile_dict(profile_id)

    credential_id = await _resolve_credential_for_url(tenant_id, user_id, job_url)

    await publish_progress(
        settings.redis_url,
        channel,
        {
            "event": "started",
            "job_id": job_id,
            "job_url": job_url,
            "company": company,
            "job_title": job_title,
        },
    )

    submitted = False
    confirmation_url: str | None = None
    screenshots: list[str] = []
    error_note: str | None = None

    async with get_context(credential_id) as ctx:
        page = await ctx.new_page()
        try:
            await page.goto(job_url, wait_until="domcontentloaded")
        except Exception as exc:  # noqa: BLE001
            error_note = f"navigation_failed: {exc}"
            log.warning("apply.goto_failed", error=str(exc))

        adapter = await resolve_adapter(page)

        try:
            plan = await adapter.plan(page, profile_dict, cv_path)
        except Exception as exc:  # noqa: BLE001
            error_note = f"plan_failed: {exc}"
            log.exception("apply.plan_failed", error=str(exc))
            plan = []

        plan_json = _plan_to_jsonable(plan)
        await publish_progress(
            settings.redis_url,
            channel,
            {
                "event": "plan_ready",
                "job_id": job_id,
                "adapter": getattr(adapter, "name", "unknown"),
                "plan": plan_json,
            },
        )

        # If any field is low-confidence and the caller asked us to confirm
        # automatically, surface a needs_review event and wait briefly for
        # a human ``confirm`` reply. v1 falls back to draft-only when no
        # confirmation arrives.
        low_conf = [f for f in plan_json if (f.get("confidence") or 1.0) < 0.7]
        wait_for_confirm = bool(confirm) and low_conf

        if wait_for_confirm:
            await publish_progress(
                settings.redis_url,
                channel,
                {
                    "event": "needs_review",
                    "job_id": job_id,
                    "low_confidence_fields": low_conf,
                },
            )
            ack = await _wait_for_event(
                settings.redis_url,
                f"apply:{job_id}:control",
                "confirm",
                CONFIRM_TIMEOUT_SECONDS,
            )
            if ack is None:
                log.info("apply.confirm_timeout", job_id=job_id)
                # Proceed but do not auto-submit.
                confirm = False

        # CAPTCHA detection — adapters may signal via page content. v1
        # heuristic: look for common CAPTCHA iframe before executing.
        try:
            if await page.locator("iframe[src*='captcha']").count() > 0:
                await publish_progress(
                    settings.redis_url,
                    channel,
                    {"event": "captcha_needed", "job_id": job_id},
                )
                await _wait_for_event(
                    settings.redis_url,
                    f"apply:{job_id}:control",
                    "captcha_resolved",
                    CAPTCHA_TIMEOUT_SECONDS,
                )
        except Exception:  # noqa: BLE001
            pass

        # Execute the plan.
        try:
            result = await adapter.execute(
                page, plan, confirm_before_submit=not confirm
            )
            submitted = bool(result.submitted)
            confirmation_url = result.confirmation_url
            screenshots = list(result.screenshots or [])
            if not result.success and result.error:
                error_note = result.error
        except Exception as exc:  # noqa: BLE001
            error_note = f"execute_failed: {exc}"
            log.exception("apply.execute_failed", error=str(exc))

    # 2. Persist application row + artifacts.
    application_id = str(uuid.uuid4())
    now = _utcnow_iso()
    async with SessionLocal() as db:
        app_row = Application(
            id=application_id,
            tenant_id=tenant_id,
            owner_user_id=user_id,
            profile_id=profile_id,
            search_result_id=search_result_id,
            generated_cv_id=generated_cv_id,
            company=company or "Unknown",
            job_title=job_title or "Unknown",
            job_url=job_url,
            application_url=confirmation_url,
            status="submitted" if submitted else "draft",
            applied_at=now if submitted else None,
            source="rpa",
            notes=error_note,
            follow_up_at=None,
            created_at=now,
            updated_at=now,
        )
        db.add(app_row)
        await db.flush()

        repo = ApplicationRepository(db)
        for shot_path in screenshots:
            try:
                # Lightweight: register a screenshot Attachment + artifact.
                p = Path(shot_path)
                attach = Attachment(
                    id=str(uuid.uuid4()),
                    tenant_id=tenant_id,
                    owner_user_id=user_id,
                    kind="screenshot",
                    filename=p.name,
                    mime_type="image/png",
                    size_bytes=p.stat().st_size if p.exists() else None,
                    storage_path=str(p),
                    sha256="",
                    created_at=now,
                )
                db.add(attach)
                await db.flush()
                await repo.attach_artifact(application_id, attach.id, "screenshot")
            except Exception as exc:  # noqa: BLE001
                log.warning("apply.screenshot_persist_failed", error=str(exc))

        await repo.add_event(
            application_id,
            "submitted" if submitted else "draft",
            {"job_id": job_id, "error": error_note},
        )
        await db.commit()

    await publish_progress(
        settings.redis_url,
        channel,
        {
            "event": "finished",
            "job_id": job_id,
            "application_id": application_id,
            "status": "submitted" if submitted else "draft",
            "error": error_note,
        },
    )

    return application_id


# ---------------------------------------------------------------------------
# Celery task
# ---------------------------------------------------------------------------


@celery_app.task(name="apps.worker.tasks.apply.run_apply", bind=True)
def run_apply(
    self,
    search_result_id: str,
    generated_cv_id: str,
    confirm: bool,
    user_id: str,
    tenant_id: str,
) -> str:
    """Synchronous Celery wrapper. Returns the new ``applications.id``."""
    job_id = self.request.id or str(uuid.uuid4())
    log.info(
        "apply.run_apply.start",
        job_id=job_id,
        search_result_id=search_result_id,
        generated_cv_id=generated_cv_id,
        confirm=confirm,
    )
    return asyncio.run(
        _run_apply_async(
            search_result_id=search_result_id,
            generated_cv_id=generated_cv_id,
            confirm=confirm,
            user_id=user_id,
            tenant_id=tenant_id,
            job_id=job_id,
        )
    )
