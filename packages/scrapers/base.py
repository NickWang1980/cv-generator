from __future__ import annotations
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any, AsyncIterator, Protocol
from playwright.async_api import async_playwright, BrowserContext

import random


@dataclass
class JobListing:
    external_id: str | None
    url: str
    title: str
    company: str
    location: str | None
    posted_at: str | None
    salary_text: str | None
    brief_jd: str
    full_jd: str
    employment_type: str | None = None
    raw_html: str | None = None


@dataclass
class SearchInput:
    keywords: str
    location: str | None = None
    experience: str | None = None
    posted_within_days: int | None = None
    remote_only: bool = False
    max_results: int = 30


class JobScraper(Protocol):
    site_code: str

    async def search(
        self, ctx: BrowserContext, input_: SearchInput
    ) -> AsyncIterator[JobListing]: ...


@asynccontextmanager
async def open_browser_context(storage_state: dict | None = None, headless: bool = True):
    """Yields a Playwright BrowserContext loaded with stored cookies."""
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=headless)
        try:
            ctx = await browser.new_context(
                storage_state=storage_state or None,
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                           "AppleWebKit/537.36 (KHTML, like Gecko) "
                           "Chrome/127.0.0.0 Safari/537.36",
                viewport={"width": 1366, "height": 900},
            )
            yield ctx
            await ctx.close()
        finally:
            await browser.close()


def polite_sleep_ms() -> float:
    """Return a randomized polite-sleep duration in seconds (0.8 - 2.5 s).

    Use with ``await asyncio.sleep(polite_sleep_ms())`` between page
    interactions to respect site rate limits and anti-bot etiquette
    (see PRD §F3, §11 RPA, §15 risks).
    """
    return random.uniform(800, 2500) / 1000
