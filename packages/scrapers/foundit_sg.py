from __future__ import annotations

"""foundit.sg jobs scraper.

URL pattern from PRD seed-sites:
    https://www.foundit.sg/search/{k}-jobs-in-{l}

No login required per PRD seed-config — the public search page is fully
crawlable. The scraper still expects a polite rate; ``polite_sleep_ms``
is awaited between every navigation.

Selectors target ``.srpResultCardContainer`` and are best-effort
(PRD §15 risk register).
"""

import asyncio
import re
import urllib.parse

from playwright.async_api import BrowserContext

from packages.common.logging import get_logger
from packages.scrapers.base import (
    JobListing,
    JobScraper,
    SearchInput,
    polite_sleep_ms,
)

log = get_logger(__name__)


class FounditSGScraper:
    site_code = "foundit_sg"
    SEARCH = "https://www.foundit.sg/search/{k}-jobs-in-{l}"

    @staticmethod
    def _slug(text: str) -> str:
        text = (text or "").strip().lower()
        text = re.sub(r"[^a-z0-9]+", "-", text)
        return text.strip("-") or "all"

    async def search(self, ctx: BrowserContext, input_: SearchInput):
        url = self.SEARCH.format(
            k=urllib.parse.quote(self._slug(input_.keywords)),
            l=urllib.parse.quote(self._slug(input_.location or "singapore")),
        )
        page = await ctx.new_page()
        try:
            await page.goto(url, wait_until="domcontentloaded")
            await asyncio.sleep(polite_sleep_ms())

            cards = page.locator(".srpResultCardContainer, [data-job-id]")
            total = await cards.count()
            n = min(total, input_.max_results)
            log.info("foundit_sg.search keywords=%s total=%d take=%d", input_.keywords, total, n)

            for i in range(n):
                try:
                    card = cards.nth(i)
                    title = (
                        await self._safe_inner(
                            card, [".jobTitle", "h3", "[data-test='job-title']"]
                        )
                    ) or ""
                    company = (
                        await self._safe_inner(
                            card, [".companyName", ".company", "h4"]
                        )
                    ) or ""
                    location = await self._safe_inner(
                        card, [".jobLocation", ".location"]
                    )
                    salary = await self._safe_inner(
                        card, [".salary", "[data-test='salary']"]
                    )
                    href = None
                    try:
                        link = card.locator("a").first
                        href = await link.get_attribute("href")
                    except Exception:
                        pass
                    if href and not href.startswith("http"):
                        href = "https://www.foundit.sg" + href

                    brief = ((await card.inner_text())[:280]).strip()

                    full_jd = ""
                    detail_url = href or url
                    if href:
                        detail = await ctx.new_page()
                        try:
                            await detail.goto(href, wait_until="domcontentloaded")
                            await asyncio.sleep(polite_sleep_ms())
                            full_jd = (
                                await self._safe_inner(
                                    detail,
                                    [
                                        ".jobDescription",
                                        "#jobDescription",
                                        "section.descriptionSec",
                                        "div.styles__jobDescription",
                                    ],
                                )
                            ) or ""
                        except Exception as e:
                            log.warning("foundit_sg detail failed url=%s err=%s", href, e)
                        finally:
                            await detail.close()

                    yield JobListing(
                        external_id=None,
                        url=detail_url,
                        title=title.strip(),
                        company=company.strip(),
                        location=(location or "").strip() or None,
                        posted_at=None,
                        salary_text=(salary or "").strip() or None,
                        brief_jd=brief,
                        full_jd=full_jd.strip(),
                    )
                    await asyncio.sleep(polite_sleep_ms())
                except Exception as e:
                    log.warning("foundit_sg listing #%d skipped: %s", i, e)
                    continue
        finally:
            await page.close()

    async def _safe_inner(self, loc_or_page, selectors: list[str]) -> str | None:
        for sel in selectors:
            try:
                sub = loc_or_page.locator(sel).first
                if await sub.count() > 0:
                    txt = (await sub.inner_text(timeout=2500)).strip()
                    if txt:
                        return txt
            except Exception:
                continue
        return None
