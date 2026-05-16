"""Per-process Playwright BrowserContext pool keyed by ``site_credential_id``.

The pool caches up to ``MAX_POOL_SIZE`` live BrowserContexts and evicts the
least-recently-used entry when the cache is full. Each entry is built by
loading the encrypted ``cookies_enc`` blob from the ``site_credentials``
row, decrypting it via :func:`packages.security.crypto.open_with_kek` and
passing the resulting Playwright storage_state into
:func:`packages.scrapers.base.open_browser_context`.

Usage
-----

    async with get_context(site_credential_id) as ctx:
        page = await ctx.new_page()
        await page.goto("https://...")

A small ``publish_progress(redis_url, channel, payload)`` helper is also
exported so tasks can stream JSON progress events onto a Redis pub/sub
channel that the API's WebSocket layer fans out to browsers.
"""
from __future__ import annotations

import asyncio
import json
from collections import OrderedDict
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Mapping, Optional

from playwright.async_api import BrowserContext, async_playwright

from packages.common.config import get_settings
from packages.common.logging import get_logger
from packages.db.models import SiteCredential
from packages.db.session import SessionLocal
from packages.security.crypto import open_with_kek

log = get_logger(__name__)

MAX_POOL_SIZE = 5


class _PoolEntry:
    """Holds a live Playwright stack tied to one site_credential_id."""

    __slots__ = ("playwright", "browser", "context", "lock")

    def __init__(
        self,
        playwright: Any,
        browser: Any,
        context: BrowserContext,
    ) -> None:
        self.playwright = playwright
        self.browser = browser
        self.context = context
        # Serialise concurrent task access to a single shared context.
        self.lock = asyncio.Lock()

    async def close(self) -> None:
        try:
            await self.context.close()
        except Exception as exc:  # noqa: BLE001
            log.warning("playwright_pool.context_close_failed", error=str(exc))
        try:
            await self.browser.close()
        except Exception as exc:  # noqa: BLE001
            log.warning("playwright_pool.browser_close_failed", error=str(exc))
        try:
            await self.playwright.stop()
        except Exception as exc:  # noqa: BLE001
            log.warning("playwright_pool.playwright_stop_failed", error=str(exc))


# LRU pool keyed by site_credential_id. OrderedDict.move_to_end gives O(1) LRU.
_pool: "OrderedDict[str, _PoolEntry]" = OrderedDict()
_pool_lock = asyncio.Lock()


async def _load_storage_state(site_credential_id: str) -> Optional[dict[str, Any]]:
    """Fetch and decrypt the storage_state JSON for a given site_credential.

    Returns ``None`` if no cookies are stored — Playwright will then start
    with a blank profile (still useful for public pages).
    """
    async with SessionLocal() as db:
        row = await db.get(SiteCredential, site_credential_id)
        if row is None:
            log.warning(
                "playwright_pool.site_credential_missing",
                site_credential_id=site_credential_id,
            )
            return None
        if not row.cookies_enc:
            return None
        try:
            raw = open_with_kek(bytes(row.cookies_enc))
        except Exception as exc:  # noqa: BLE001
            log.error(
                "playwright_pool.cookie_decrypt_failed",
                site_credential_id=site_credential_id,
                error=str(exc),
            )
            return None
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            log.error(
                "playwright_pool.cookie_json_decode_failed",
                site_credential_id=site_credential_id,
                error=str(exc),
            )
            return None


async def _build_entry(site_credential_id: str) -> _PoolEntry:
    """Spin up Playwright + browser + context for one credential."""
    settings = get_settings()
    storage_state = await _load_storage_state(site_credential_id)

    playwright = await async_playwright().start()
    browser = await playwright.chromium.launch(headless=settings.playwright_headless)
    context = await browser.new_context(
        storage_state=storage_state or None,
        user_agent=settings.rpa_user_agent
        or (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/127.0.0.0 Safari/537.36"
        ),
        viewport={"width": 1366, "height": 900},
    )
    log.info(
        "playwright_pool.context_opened",
        site_credential_id=site_credential_id,
        had_cookies=bool(storage_state),
    )
    return _PoolEntry(playwright=playwright, browser=browser, context=context)


async def _acquire(site_credential_id: str) -> _PoolEntry:
    """Return a pool entry for ``site_credential_id``, creating it if needed.

    LRU eviction kicks in once the pool exceeds :data:`MAX_POOL_SIZE`.
    """
    async with _pool_lock:
        entry = _pool.get(site_credential_id)
        if entry is not None:
            _pool.move_to_end(site_credential_id)
            return entry

        # Evict LRU if we are full.
        while len(_pool) >= MAX_POOL_SIZE:
            oldest_key, oldest_entry = _pool.popitem(last=False)
            log.info("playwright_pool.evict", site_credential_id=oldest_key)
            # Best-effort async close — don't await under the lock for long
            # operations; schedule and move on.
            asyncio.create_task(oldest_entry.close())

        entry = await _build_entry(site_credential_id)
        _pool[site_credential_id] = entry
        return entry


@asynccontextmanager
async def get_context(site_credential_id: str) -> AsyncIterator[BrowserContext]:
    """Async context manager yielding a shared Playwright BrowserContext.

    The BrowserContext is reused across tasks for the same
    ``site_credential_id``; a per-entry asyncio.Lock guarantees mutual
    exclusion so concurrent callers don't trample each other's pages.

    The context itself is NOT closed on exit — it lives in the pool until
    LRU-evicted or :func:`shutdown_pool` is called.
    """
    entry = await _acquire(site_credential_id)
    async with entry.lock:
        try:
            yield entry.context
        finally:
            # On error, leave the entry in the pool unless the context is
            # obviously dead. If pages crash, the next caller will re-open
            # or eviction will recycle it.
            pass


async def shutdown_pool() -> None:
    """Close every pooled BrowserContext. Call on worker shutdown."""
    async with _pool_lock:
        entries = list(_pool.values())
        _pool.clear()
    for entry in entries:
        await entry.close()


# ---------------------------------------------------------------------------
# Redis pub/sub progress helper
# ---------------------------------------------------------------------------


async def publish_progress(
    redis_url: str,
    channel: str,
    payload: Mapping[str, Any],
) -> None:
    """Publish a JSON-encoded progress event on a Redis pub/sub channel.

    Designed for short-lived publishes from inside ``asyncio.run(...)``
    bodies of Celery tasks. The Redis connection is opened and closed per
    call to keep the function safe to invoke from many task instances.
    """
    try:
        import redis.asyncio as aioredis  # type: ignore[import-not-found]
    except ImportError:  # pragma: no cover
        log.warning("playwright_pool.publish_progress.redis_missing")
        return

    body = json.dumps(dict(payload), ensure_ascii=False, default=str)
    client = aioredis.from_url(redis_url)
    try:
        await client.publish(channel, body)
    except Exception as exc:  # noqa: BLE001
        log.warning(
            "playwright_pool.publish_progress.failed",
            channel=channel,
            error=str(exc),
        )
    finally:
        try:
            await client.aclose()
        except AttributeError:
            # Older redis-py versions used .close()
            try:
                await client.close()
            except Exception:  # noqa: BLE001
                pass
        except Exception:  # noqa: BLE001
            pass


__all__ = [
    "MAX_POOL_SIZE",
    "get_context",
    "publish_progress",
    "shutdown_pool",
]
