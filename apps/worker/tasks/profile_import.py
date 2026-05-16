"""Celery task — profile import from PDF / DOCX / image OCR / LinkedIn / Credly.

Dispatches by ``import_jobs.source`` and persists either a brand-new
draft profile (when ``target_profile_id`` is null) or an update to the
existing profile. Progress events are published on Redis channel
``import:{import_job_id}``.
"""
from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

from sqlalchemy import select

from apps.worker.celery_app import celery_app
from apps.worker.playwright_pool import get_context, publish_progress
from packages.common.config import get_settings
from packages.common.logging import get_logger
from packages.db.models import (
    Award,
    Certificate,
    Education,
    Experience,
    ImportJob,
    Language,
    Profile,
    Project,
    Publication,
    Recommendation,
    Skill,
    SocialLink,
    Volunteer,
)
from packages.db.repositories.base import _utcnow_iso
from packages.db.session import SessionLocal
from packages.parsers import parse_profile_file

log = get_logger(__name__)


# ---------------------------------------------------------------------------
# Persistence helpers
# ---------------------------------------------------------------------------


_CHILD_MODELS: dict[str, tuple[type, set[str]]] = {
    "experiences": (Experience, set(Experience.__table__.c.keys())),
    "educations": (Education, set(Education.__table__.c.keys())),
    "skills": (Skill, set(Skill.__table__.c.keys())),
    "languages": (Language, set(Language.__table__.c.keys())),
    "projects": (Project, set(Project.__table__.c.keys())),
    "certificates": (Certificate, set(Certificate.__table__.c.keys())),
    "publications": (Publication, set(Publication.__table__.c.keys())),
    "awards": (Award, set(Award.__table__.c.keys())),
    "volunteer": (Volunteer, set(Volunteer.__table__.c.keys())),
    "recommendations": (Recommendation, set(Recommendation.__table__.c.keys())),
    "social_links": (SocialLink, set(SocialLink.__table__.c.keys())),
}


_PROFILE_COLUMNS = set(Profile.__table__.c.keys())


async def _persist_profile_payload(
    parsed: dict[str, Any],
    *,
    tenant_id: str,
    owner_user_id: str,
    target_profile_id: str | None,
) -> str:
    """Insert / update a Profile row + replace child rows. Returns
    the profile id."""
    now = _utcnow_iso()

    profile_data = parsed.get("profile") or {}
    if not isinstance(profile_data, dict):
        profile_data = {}

    # Filter the profile dict to columns that exist on the model.
    filtered = {k: v for k, v in profile_data.items() if k in _PROFILE_COLUMNS}

    async with SessionLocal() as db:
        if target_profile_id:
            row = await db.get(Profile, target_profile_id)
            if row is None:
                raise RuntimeError(
                    f"target profile {target_profile_id} not found"
                )
            for k, v in filtered.items():
                setattr(row, k, v)
            row.updated_at = now
            profile_id = row.id
        else:
            label = filtered.get("label") or "Imported profile"
            row = Profile(
                id=str(uuid.uuid4()),
                tenant_id=tenant_id,
                owner_user_id=owner_user_id,
                label=label,
                is_default=0,
                first_name=filtered.get("first_name"),
                last_name=filtered.get("last_name"),
                headline=filtered.get("headline"),
                pronouns=filtered.get("pronouns"),
                current_position=filtered.get("current_position"),
                location=filtered.get("location"),
                country=filtered.get("country"),
                email=filtered.get("email"),
                phone=filtered.get("phone"),
                summary=filtered.get("summary"),
                profile_photo_attachment_id=None,
                banner_attachment_id=None,
                linkedin_url=filtered.get("linkedin_url"),
                github_url=filtered.get("github_url"),
                website_url=filtered.get("website_url"),
                open_to_work=int(bool(filtered.get("open_to_work"))),
                raw_source_json=json.dumps(parsed, ensure_ascii=False),
                created_at=now,
                updated_at=now,
            )
            db.add(row)
            await db.flush()
            profile_id = row.id

        # Replace child collections.
        for key, (model, cols) in _CHILD_MODELS.items():
            items = parsed.get(key)
            if not isinstance(items, list):
                continue

            if target_profile_id:
                # Wipe existing rows; cascade is on parent only so do it explicitly.
                stmt = select(model).where(model.profile_id == profile_id)
                old_rows = (await db.execute(stmt)).scalars().all()
                for existing in old_rows:
                    await db.delete(existing)

            for idx, item in enumerate(items):
                if not isinstance(item, dict):
                    continue
                kwargs = {k: v for k, v in item.items() if k in cols}
                kwargs.setdefault("id", str(uuid.uuid4()))
                kwargs["profile_id"] = profile_id
                if "display_order" in cols and "display_order" not in kwargs:
                    kwargs["display_order"] = idx
                # Serialise nested json fields if necessary.
                for jf in ("skills_json", "authors_json"):
                    if jf in kwargs and not isinstance(kwargs[jf], (str, type(None))):
                        kwargs[jf] = json.dumps(kwargs[jf], ensure_ascii=False)
                try:
                    db.add(model(**kwargs))
                except Exception as exc:  # noqa: BLE001
                    log.warning(
                        "profile_import.child_insert_failed",
                        key=key,
                        error=str(exc),
                    )

        await db.commit()
        return profile_id


# ---------------------------------------------------------------------------
# Source-specific runners
# ---------------------------------------------------------------------------


async def _import_file(
    input_ref: str,
    source: str,
    *,
    tenant_id: str | None = None,
    progress_channel: str | None = None,
) -> dict[str, Any]:
    """Use the packages.parsers dispatcher for pdf / docx / image_ocr.

    ``input_ref`` is the Attachment id written by ``POST /profiles/import/file``
    (see apps/api/routers/profiles.py:712). We resolve it to the on-disk path
    here so the parser stays unaware of attachment storage.

    When ``tenant_id`` is provided, we look up the tenant's default LLM
    config and pass a built gateway to the parser so the stage-2 LLM
    structuring runs (otherwise the parser returns the heuristic skeleton).
    """
    from packages.db.models import Attachment

    async with SessionLocal() as db:
        attachment = await db.get(Attachment, input_ref)
        if attachment is None:
            raise RuntimeError(f"attachment {input_ref!r} not found")
        path = attachment.storage_path

    gateway, model = await _maybe_load_default_gateway(tenant_id, progress_channel)

    kind = "image_ocr" if source == "image_ocr" else source
    return await parse_profile_file(path, kind, gateway=gateway, model=model)


async def _maybe_load_default_gateway(
    tenant_id: str | None,
    progress_channel: str | None,
) -> tuple[Any | None, str | None]:
    """Resolve the tenant's default LLM config into an LLMGateway + model.

    Returns ``(None, None)`` (and publishes a 'no_llm' event) if no enabled
    config exists — callers fall back to the heuristic-only parser path.
    """
    if not tenant_id:
        return None, None

    from packages.db.models import LLMConfig
    from packages.llm.gateway import LLMGateway

    settings = get_settings()
    async with SessionLocal() as db:
        # Prefer the tenant's default; fall back to any config for the tenant.
        stmt = (
            select(LLMConfig)
            .where(LLMConfig.tenant_id == tenant_id)
            .order_by(LLMConfig.is_default.desc())
            .limit(1)
        )
        row = (await db.execute(stmt)).scalar_one_or_none()

    if row is None or not row.api_key_enc:
        if progress_channel:
            await publish_progress(
                settings.redis_url,
                progress_channel,
                {
                    "event": "no_llm",
                    "note": (
                        "no LLM config for tenant — structured extraction "
                        "will be skipped. Configure one under Settings → LLM "
                        "Providers."
                    ),
                },
            )
        return None, None

    try:
        gateway = LLMGateway.from_config_row(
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
    except Exception as exc:  # noqa: BLE001
        log.exception("profile_import.gateway_build_failed", error=str(exc))
        if progress_channel:
            await publish_progress(
                settings.redis_url,
                progress_channel,
                {"event": "llm_unavailable", "error": str(exc)},
            )
        return None, None

    if progress_channel:
        await publish_progress(
            settings.redis_url,
            progress_channel,
            {
                "event": "llm_selected",
                "provider": row.provider,
                "model": row.model_name,
                "config_id": row.id,
            },
        )
    return gateway, row.model_name


async def _import_linkedin(
    input_ref: str,
    tenant_id: str,
    owner_user_id: str,
    *,
    progress_channel: str | None = None,
) -> dict[str, Any]:
    from packages.scrapers.linkedin_profile import LinkedInProfileScraper

    settings = get_settings()

    site_credential_id = await _find_credential_for_site(
        tenant_id, owner_user_id, site_code="linkedin"
    )

    # First-time setup: no cookies yet — pop a headed browser and let the
    # user complete LinkedIn login. We persist storage_state on success so
    # subsequent imports / scrapes skip this step.
    if not site_credential_id:
        if progress_channel:
            await publish_progress(
                settings.redis_url,
                progress_channel,
                {"event": "needs_login", "site": "linkedin"},
            )
        site_credential_id = await _acquire_linkedin_cookies(
            tenant_id, owner_user_id
        )
        if progress_channel:
            await publish_progress(
                settings.redis_url,
                progress_channel,
                {"event": "logged_in", "site": "linkedin"},
            )

    async with get_context(site_credential_id) as ctx:
        return await LinkedInProfileScraper().scrape(ctx, input_ref)


async def _acquire_linkedin_cookies(
    tenant_id: str, owner_user_id: str, *, login_timeout_s: int = 600
) -> str:
    """Open a HEADED Chromium window pointed at LinkedIn login, wait for the
    user to complete sign-in (detected via the ``li_at`` session cookie),
    then persist the resulting storage_state encrypted on a new
    ``site_credentials`` row. Returns the new credential id.
    """
    from packages.db.models import SiteConfig, SiteCredential
    from packages.security.crypto import seal_with_kek
    from playwright.async_api import async_playwright

    settings = get_settings()

    # Look up the linkedin site_config (seeded by scripts/seed_sites.py).
    async with SessionLocal() as db:
        stmt = select(SiteConfig).where(
            SiteConfig.tenant_id == tenant_id,
            SiteConfig.site_code == "linkedin",
        )
        cfg = (await db.execute(stmt)).scalar_one_or_none()
        if cfg is None:
            raise RuntimeError(
                "linkedin SiteConfig is missing — run scripts/seed_sites.py"
            )
        site_config_id = cfg.id

    log.info("linkedin_login.opening_browser", owner_user_id=owner_user_id)

    pw = await async_playwright().start()
    try:
        # Headed, regardless of PLAYWRIGHT_HEADLESS — the user needs to see it.
        browser = await pw.chromium.launch(headless=False)
        context = await browser.new_context(
            user_agent=settings.rpa_user_agent
            or (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/127.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1366, "height": 900},
        )
        page = await context.new_page()
        await page.goto("https://www.linkedin.com/login", wait_until="domcontentloaded")

        # Poll for the auth cookie. LinkedIn sets `li_at` once the session is
        # established (covers email/2FA/SMS flows uniformly).
        deadline = asyncio.get_event_loop().time() + login_timeout_s
        storage_state: dict[str, Any] | None = None
        while asyncio.get_event_loop().time() < deadline:
            cookies = await context.cookies("https://www.linkedin.com")
            if any(c.get("name") == "li_at" and c.get("value") for c in cookies):
                storage_state = await context.storage_state()
                break
            await asyncio.sleep(1.5)

        try:
            await context.close()
            await browser.close()
        except Exception:  # noqa: BLE001
            pass

        if storage_state is None:
            raise RuntimeError(
                "LinkedIn login was not completed within "
                f"{login_timeout_s}s — please retry."
            )
    finally:
        try:
            await pw.stop()
        except Exception:  # noqa: BLE001
            pass

    # Encrypt and persist the cookies.
    blob = seal_with_kek(json.dumps(storage_state, ensure_ascii=False).encode("utf-8"))
    now = _utcnow_iso()

    async with SessionLocal() as db:
        cred = SiteCredential(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            owner_user_id=owner_user_id,
            site_config_id=site_config_id,
            cookies_enc=blob,
            last_login_at=now,
            last_validated_at=now,
            status="connected",
        )
        db.add(cred)
        await db.commit()
        log.info("linkedin_login.cookies_saved", site_credential_id=cred.id)
        return cred.id


async def _import_credly(input_ref: str, tenant_id: str, owner_user_id: str) -> dict[str, Any]:
    from packages.scrapers.credly import CredlyScraper

    site_credential_id = await _find_credential_for_site(
        tenant_id, owner_user_id, site_code="credly"
    )
    cred_key = site_credential_id or f"anon::credly::{owner_user_id}"

    async with get_context(cred_key) as ctx:
        badges = await CredlyScraper().fetch_badges(ctx, input_ref)
        # Project Credly badges into the parser's canonical certificate
        # shape so :func:`_persist_profile_payload` can pick them up.
        return {
            "profile": {},
            "certificates": [
                {
                    "name": b.get("name") or "",
                    "issuing_organization": b.get("issuer") or "Credly",
                    "issue_date": b.get("issue_date"),
                    "credential_url": b.get("badge_url") or b.get("url"),
                    "credly_badge_id": b.get("credly_badge_id"),
                    "source": "credly",
                    "skills_json": json.dumps(b.get("skills") or []),
                    "verification_status": "verified",
                }
                for b in badges
            ],
        }


async def _find_credential_for_site(
    tenant_id: str, owner_user_id: str, *, site_code: str
) -> str | None:
    from packages.db.models import SiteConfig, SiteCredential

    async with SessionLocal() as db:
        stmt = select(SiteConfig).where(
            SiteConfig.tenant_id == tenant_id,
            SiteConfig.site_code == site_code,
        )
        result = await db.execute(stmt)
        cfg = result.scalar_one_or_none()
        if cfg is None:
            return None
        stmt = (
            select(SiteCredential)
            .where(
                SiteCredential.tenant_id == tenant_id,
                SiteCredential.owner_user_id == owner_user_id,
                SiteCredential.site_config_id == cfg.id,
            )
            .limit(1)
        )
        result = await db.execute(stmt)
        cred = result.scalar_one_or_none()
        return cred.id if cred else None


# ---------------------------------------------------------------------------
# Async core
# ---------------------------------------------------------------------------


async def _run_import_async(import_job_id: str) -> dict[str, Any]:
    settings = get_settings()
    channel = f"import:{import_job_id}"

    # 1. Load and mark running.
    async with SessionLocal() as db:
        job = await db.get(ImportJob, import_job_id)
        if job is None:
            log.error("profile_import.job_missing", import_job_id=import_job_id)
            return {"status": "failed", "reason": "job_missing"}
        job.status = "running"
        job.progress = 5
        job.updated_at = _utcnow_iso()
        await db.commit()

        tenant_id = job.tenant_id
        owner_user_id = job.owner_user_id
        target_profile_id = job.target_profile_id
        source = job.source
        input_ref = job.input_ref

    await publish_progress(
        settings.redis_url,
        channel,
        {"event": "started", "import_job_id": import_job_id, "source": source},
    )

    parsed: dict[str, Any]
    error_message: str | None = None
    try:
        await publish_progress(
            settings.redis_url,
            channel,
            {"event": "parsing", "source": source, "input_ref": input_ref},
        )
        if source in {"pdf", "docx", "image_ocr"}:
            parsed = await _import_file(
                input_ref,
                source,
                tenant_id=tenant_id,
                progress_channel=channel,
            )
        elif source == "linkedin_url":
            parsed = await _import_linkedin(
                input_ref,
                tenant_id,
                owner_user_id,
                progress_channel=channel,
            )
        elif source == "credly":
            parsed = await _import_credly(input_ref, tenant_id, owner_user_id)
        else:
            raise ValueError(f"unsupported source: {source}")
    except Exception as exc:  # noqa: BLE001
        log.exception("profile_import.parse_failed", error=str(exc))
        error_message = str(exc)
        parsed = {}

    # Surface section-level shape so the UI can show what was extracted.
    sections_summary = {
        k: (len(v) if isinstance(v, list) else (1 if v else 0))
        for k, v in (parsed or {}).items()
        if k != "profile"
    }
    await publish_progress(
        settings.redis_url,
        channel,
        {
            "event": "parsed",
            "import_job_id": import_job_id,
            "ok": error_message is None,
            "sections": sections_summary,
            "summary_chars": len(((parsed or {}).get("profile") or {}).get("summary") or ""),
        },
    )

    profile_id: str | None = None
    if error_message is None and parsed:
        try:
            await publish_progress(
                settings.redis_url,
                channel,
                {"event": "persisting"},
            )
            profile_id = await _persist_profile_payload(
                parsed,
                tenant_id=tenant_id,
                owner_user_id=owner_user_id,
                target_profile_id=target_profile_id,
            )
            await publish_progress(
                settings.redis_url,
                channel,
                {"event": "persisted", "profile_id": profile_id},
            )
        except Exception as exc:  # noqa: BLE001
            log.exception("profile_import.persist_failed", error=str(exc))
            error_message = f"persist_failed: {exc}"

    # 2. Mark final status.
    final_status = "succeeded" if error_message is None else "failed"
    async with SessionLocal() as db:
        job = await db.get(ImportJob, import_job_id)
        if job is not None:
            job.status = final_status
            job.progress = 100 if final_status == "succeeded" else job.progress
            job.error_message = error_message
            job.result_json = json.dumps(
                {"profile_id": profile_id, "source": source},
                ensure_ascii=False,
            )
            job.updated_at = _utcnow_iso()
            if profile_id and not job.target_profile_id:
                job.target_profile_id = profile_id
            await db.commit()

    await publish_progress(
        settings.redis_url,
        channel,
        {
            "event": "finished",
            "import_job_id": import_job_id,
            "status": final_status,
            "profile_id": profile_id,
            "error": error_message,
        },
    )

    return {
        "status": final_status,
        "profile_id": profile_id,
        "error": error_message,
    }


# ---------------------------------------------------------------------------
# Celery task
# ---------------------------------------------------------------------------


@celery_app.task(name="apps.worker.tasks.profile_import.run_import", bind=True)
def run_import(self, import_job_id: str) -> dict[str, Any]:  # noqa: ARG001
    log.info("profile_import.start", import_job_id=import_job_id)
    return asyncio.run(_run_import_async(import_job_id))
