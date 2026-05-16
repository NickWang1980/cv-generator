from __future__ import annotations

"""Glassdoor jobs scraper.

URL pattern from PRD seed-sites:
    https://www.glassdoor.com/Job/jobs.htm?sc.keyword={k}&locKeyword={l}

The caller must pass a ``BrowserContext`` with valid Glassdoor cookies
already loaded — this scraper does NOT perform login.

Selectors target ``[data-test='jobListing']`` first and fall back to
``li.react-job-listing``. They WILL drift when Glassdoor updates its DOM
(see PRD §15 risk register) and should be revisited periodically.
"""

import asyncio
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


class GlassdoorScraper:
    site_code = "glassdoor"
    SEARCH = "https://www.glassdoor.com/Job/jobs.htm?sc.keyword={k}&locKeyword={l}"

    async def search(self, ctx: BrowserContext, input_: SearchInput):
        url = self.SEARCH.format(
            k=urllib.parse.quote(input_.keywords),
            l=urllib.parse.quote(input_.location or ""),
        )
        page = await ctx.new_page()
        try:
            await page.goto(url, wait_until="domcontentloaded")
            await asyncio.sleep(polite_sleep_ms())

            # Try to dismiss the modal sign-up wall if it appears.
            try:
                close = page.locator("button[aria-label='Close']").first
                if await close.count() > 0:
                    await close.click(timeout=1500)
            except Exception:
                pass

            # Selector strategy: data-test attribute is more stable; fall
            # back to the older react class. Both may need updating when
            # Glassdoor changes its DOM (PRD §15).
            cards = page.locator("[data-test='jobListing'], li.react-job-listing")
            total = await cards.count()
            n = min(total, input_.max_results)
            log.info("glassdoor.search keywords=%s total=%d take=%d", input_.keywords, total, n)

            for i in range(n):
                try:
                    card = cards.nth(i)
                    title = (
                        await self._safe_inner(
                            card,
                            ["[data-test='job-title']", "a.jobLink", "a.jobTitle"],
                        )
                    ) or ""
                    company = (
                        await self._safe_inner(
                            card,
                            ["[data-test='employer-name']", "div.employerName", "a.css-l2wjgv"],
                        )
                    ) or ""
                    location = await self._safe_inner(
                        card,
                        ["[data-test='emp-location']", "div.location", "span.loc"],
                    )
                    salary = await self._safe_inner(
                        card,
                        ["[data-test='detailSalary']", "span.salaryText"],
                    )
                    href = None
                    try:
                        link = card.locator("a").first
                        href = await link.get_attribute("href")
                    except Exception:
                        pass
                    if href and not href.startswith("http"):
                        href = "https://www.glassdoor.com" + href

                    brief = ((await card.inner_text())[:280]).strip()

                    # Open detail tab for full JD.
                    full_jd = ""
                    detail_url = href or url
                    if href:
                        detail = await ctx.new_page()
                        try:
                            await detail.goto(href, wait_until="domcontentloaded")
                            await asyncio.sleep(polite_sleep_ms())
                            try:
                                more = detail.locator("button:has-text('Show more')").first
                                if await more.count() > 0:
                                    await more.click(timeout=1500)
                            except Exception:
                                pass
                            full_jd = (
                                await self._safe_inner(
                                    detail,
                                    [
                                        "[data-test='jobDescriptionContent']",
                                        "div.jobDescriptionContent",
                                        "div.desc",
                                    ],
                                )
                            ) or ""
                        except Exception as e:
                            log.warning("glassdoor detail failed url=%s err=%s", href, e)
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
                    log.warning("glassdoor listing #%d skipped: %s", i, e)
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
