"""Celery task — matrix job search execution.

Implements PRD §F3.4 (lines 572-580). One ``search_runs`` row produces a
fan-out over the selected ``sites[]``; each fan-out branch opens a
Playwright BrowserContext via the per-process pool, instantiates the
site-specific scraper, iterates listings, scores each match via
``LLMGateway.score_match``, and persists rows into ``search_results``.

Progress events are streamed onto Redis channel ``search:{run_id}`` so
the WebSocket layer in ``apps/api`` can forward them to the browser.

Celery tasks are sync — the async body is wrapped in :func:`asyncio.run`.
"""
from __future__ import annotations

import asyncio
import json
from dataclasses import asdict, is_dataclass
from typing import Any, Mapping, Sequence

from sqlalchemy import select

from apps.worker.celery_app import celery_app
from apps.worker.playwright_pool import get_context, publish_progress
from packages.common.config import get_settings
from packages.common.logging import get_logger
from packages.db.models import (
    LLMConfig,
    Profile,
    SearchRun,
    SiteConfig,
    SiteCredential,
)
from packages.db.repositories.search import SearchResultRepository, SearchRunRepository
from packages.db.session import SessionLocal
from packages.llm.gateway import LLMGateway
from packages.scrapers import SearchInput, get_scraper

log = get_logger(__name__)

# Publish a progress event every N listings to avoid event-bus flood.
PROGRESS_EVERY = 5


# ---------------------------------------------------------------------------
# Profile loading helpers
# ---------------------------------------------------------------------------


async def _load_profile_dict(profile_id: str) -> dict[str, Any]:
    """Return a flat profile dict suitable for LLM prompts."""
    async with SessionLocal() as db:
        row = await db.get(Profile, profile_id)
        if row is None:
            return {}
        return {
            "id": row.id,
            "first_name": row.first_name,
            "last_name": row.last_name,
            "headline": row.headline,
            "summary": row.summary,
            "current_position": row.current_position,
            "location": row.location,
            "country": row.country,
            "email": row.email,
            "linkedin_url": row.linkedin_url,
            "github_url": row.github_url,
            "website_url": row.website_url,
        }


async def _load_default_llm_gateway(tenant_id: str) -> LLMGateway | None:
    async with SessionLocal() as db:
        stmt = (
            select(LLMConfig)
            .where(LLMConfig.tenant_id == tenant_id)
            .order_by(LLMConfig.is_default.desc())
            .limit(1)
        )
        result = await db.execute(stmt)
        row = result.scalar_one_or_none()
        if row is None:
            return None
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


async def _resolve_site_config(tenant_id: str, site_code: str) -> SiteConfig | None:
    async with SessionLocal() as db:
        stmt = select(SiteConfig).where(
            SiteConfig.tenant_id == tenant_id,
            SiteConfig.site_code == site_code,
        )
        result = await db.execute(stmt)
        return result.scalar_one_or_none()


async def _resolve_site_credential(
    tenant_id: str, owner_user_id: str, site_config_id: str
) -> SiteCredential | None:
    async with SessionLocal() as db:
        stmt = (
            select(SiteCredential)
            .where(
                SiteCredential.tenant_id == tenant_id,
                SiteCredential.owner_user_id == owner_user_id,
                SiteCredential.site_config_id == site_config_id,
            )
            .limit(1)
        )
        result = await db.execute(stmt)
        return result.scalar_one_or_none()


# ---------------------------------------------------------------------------
# Per-site scraping coroutine
# ---------------------------------------------------------------------------


def _listing_to_dict(listing: Any) -> dict[str, Any]:
    if is_dataclass(listing):
        return asdict(listing)
    if isinstance(listing, Mapping):
        return dict(listing)
    return {
        k: getattr(listing, k)
        for k in (
            "external_id",
            "url",
            "title",
            "company",
            "location",
            "posted_at",
            "salary_text",
            "brief_jd",
            "full_jd",
            "employment_type",
        )
        if hasattr(listing, k)
    }


async def _scrape_one_site(
    run_id: str,
    tenant_id: str,
    owner_user_id: str,
    profile_dict: dict[str, Any],
    site_code: str,
    query: Mapping[str, Any],
    gateway: LLMGateway | None,
    redis_url: str,
    channel: str,
) -> tuple[int, str | None]:
    """Scrape one site. Returns (count_inserted, error_message_or_none)."""
    site_config = await _resolve_site_config(tenant_id, site_code)
    if site_config is None:
        msg = f"site_config not found for {site_code}"
        log.warning("search.site_config_missing", site_code=site_code)
        await publish_progress(
            redis_url,
            channel,
            {"event": "site_skipped", "site_code": site_code, "reason": msg},
        )
        return 0, msg

    credential = await _resolve_site_credential(
        tenant_id, owner_user_id, site_config.id
    )

    inserted = 0
    try:
        scraper = get_scraper(site_code)
    except ValueError as exc:
        return 0, str(exc)

    search_input = SearchInput(
        keywords=str(query.get("keywords") or ""),
        location=query.get("location"),
        experience=query.get("experience"),
        posted_within_days=query.get("posted_within_days"),
        remote_only=bool(query.get("remote_only") or False),
        max_results=int(query.get("max_results") or 30),
    )

    await publish_progress(
        redis_url,
        channel,
        {"event": "site_started", "site_code": site_code},
    )

    # No credential -> still attempt for public sites; pool will spawn a
    # blank context if cookies_enc is empty.
    credential_id = credential.id if credential else f"anon::{site_config.id}"

    async with get_context(credential_id) as ctx:
        idx = 0
        async for listing in scraper.search(ctx, search_input):
            idx += 1
            listing_dict = _listing_to_dict(listing)
            payload: dict[str, Any] = {
                "site_config_id": site_config.id,
                "external_id": listing_dict.get("external_id"),
                "job_url": listing_dict.get("url") or listing_dict.get("job_url") or "",
                "job_title": listing_dict.get("title") or listing_dict.get("job_title") or "",
                "company": listing_dict.get("company"),
                "location": listing_dict.get("location"),
                "employment_type": listing_dict.get("employment_type"),
                "posted_at": listing_dict.get("posted_at"),
                "salary_text": listing_dict.get("salary_text"),
                "brief_jd": listing_dict.get("brief_jd"),
                "full_jd": listing_dict.get("full_jd"),
            }

            # Score against the profile if an LLM gateway is configured.
            if gateway is not None and (payload["full_jd"] or payload["brief_jd"]):
                try:
                    scored = await gateway.score_match(
                        profile_dict,
                        payload["full_jd"] or payload["brief_jd"] or "",
                    )
                    payload["match_score"] = float(scored.get("score") or 0)
                    payload["match_explain_json"] = {
                        "dimensions": scored.get("dimensions"),
                        "explanation": scored.get("explanation"),
                    }
                except Exception as exc:  # noqa: BLE001
                    log.warning(
                        "search.score_match_failed",
                        site_code=site_code,
                        error=str(exc),
                    )

            # Persist.
            async with SessionLocal() as db:
                repo = SearchResultRepository(db)
                try:
                    await repo.add_result(run_id, payload)
                    await db.commit()
                    inserted += 1
                except Exception as exc:  # noqa: BLE001
                    await db.rollback()
                    log.warning(
                        "search.add_result_failed",
                        site_code=site_code,
                        error=str(exc),
                    )

            if idx % PROGRESS_EVERY == 0:
                await publish_progress(
                    redis_url,
                    channel,
                    {
                        "event": "site_progress",
                        "site_code": site_code,
                        "count": idx,
                    },
                )

    await publish_progress(
        redis_url,
        channel,
        {"event": "site_finished", "site_code": site_code, "count": inserted},
    )
    return inserted, None


# ---------------------------------------------------------------------------
# Main async entrypoint
# ---------------------------------------------------------------------------


async def _run_search_async(run_id: str) -> dict[str, Any]:
    settings = get_settings()
    redis_url = settings.redis_url
    channel = f"search:{run_id}"

    # 1. Load the run row.
    async with SessionLocal() as db:
        run = await db.get(SearchRun, run_id)
        if run is None:
            log.error("search.run_not_found", run_id=run_id)
            return {"status": "failed", "reason": "run_not_found"}

        tenant_id = run.tenant_id
        owner_user_id = run.owner_user_id
        profile_id = run.profile_id
        try:
            query = json.loads(run.query_json or "{}")
        except Exception:  # noqa: BLE001
            query = {}

        # Mark as running.
        repo = SearchRunRepository(db)
        await repo.update_status(run_id, "running")
        await db.commit()

    sites: Sequence[str] = list(query.get("sites") or [])
    if not sites:
        log.warning("search.no_sites_selected", run_id=run_id)
        async with SessionLocal() as db:
            repo = SearchRunRepository(db)
            await repo.update_status(run_id, "failed", totals={"total_found": 0})
            await db.commit()
        await publish_progress(
            redis_url, channel, {"event": "failed", "reason": "no_sites"}
        )
        return {"status": "failed", "reason": "no_sites"}

    profile_dict = await _load_profile_dict(profile_id)
    gateway = await _load_default_llm_gateway(tenant_id)

    await publish_progress(
        redis_url,
        channel,
        {"event": "started", "run_id": run_id, "sites": list(sites)},
    )

    # 2. Fan out over sites in parallel.
    tasks = [
        _scrape_one_site(
            run_id=run_id,
            tenant_id=tenant_id,
            owner_user_id=owner_user_id,
            profile_dict=profile_dict,
            site_code=site_code,
            query=query,
            gateway=gateway,
            redis_url=redis_url,
            channel=channel,
        )
        for site_code in sites
    ]
    outcomes = await asyncio.gather(*tasks, return_exceptions=True)

    # 3. Aggregate.
    total = 0
    errors: list[str] = []
    for site_code, outcome in zip(sites, outcomes):
        if isinstance(outcome, Exception):
            errors.append(f"{site_code}: {outcome}")
            log.exception(
                "search.site_task_exception",
                site_code=site_code,
                error=str(outcome),
            )
            continue
        count, err = outcome  # type: ignore[misc]
        total += count
        if err:
            errors.append(f"{site_code}: {err}")

    if errors and total == 0:
        final_status = "failed"
    elif errors:
        final_status = "partial"
    else:
        final_status = "succeeded"

    async with SessionLocal() as db:
        repo = SearchRunRepository(db)
        await repo.update_status(
            run_id, final_status, totals={"total_found": total}
        )
        await db.commit()

    await publish_progress(
        redis_url,
        channel,
        {
            "event": "finished",
            "run_id": run_id,
            "status": final_status,
            "total_found": total,
            "errors": errors,
        },
    )

    return {"status": final_status, "total_found": total, "errors": errors}


# ---------------------------------------------------------------------------
# Celery task
# ---------------------------------------------------------------------------


@celery_app.task(name="apps.worker.tasks.search.run_search", bind=True)
def run_search(self, run_id: str) -> dict[str, Any]:  # noqa: ARG001
    """Synchronous Celery entrypoint — delegates to the async coroutine."""
    log.info("search.run_search.start", run_id=run_id)
    try:
        return asyncio.run(_run_search_async(run_id))
    except Exception as exc:  # noqa: BLE001
        log.exception("search.run_search.fatal", run_id=run_id, error=str(exc))
        # Best-effort: flip status to failed.
        try:
            asyncio.run(_mark_failed(run_id, str(exc)))
        except Exception:  # noqa: BLE001
            pass
        raise


async def _mark_failed(run_id: str, reason: str) -> None:
    async with SessionLocal() as db:
        repo = SearchRunRepository(db)
        await repo.update_status(run_id, "failed", totals={"total_found": 0})
        await db.commit()
    settings = get_settings()
    await publish_progress(
        settings.redis_url,
        f"search:{run_id}",
        {"event": "failed", "reason": reason},
    )
