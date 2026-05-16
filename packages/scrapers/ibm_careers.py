from __future__ import annotations

"""IBM Careers jobs scraper.

URL pattern from PRD seed-sites:
    https://careers.ibm.com/search-jobs?keywords={k}&location={l}

No login required. Selectors target ``.job-card`` first with table-row
fallbacks. They may need updating when IBM changes its careers DOM
(PRD §15 risk register).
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


class IBMCareersScraper:
    site_code = "ibm_careers"
    SEARCH = "https://careers.ibm.com/search-jobs?keywords={k}&location={l}"

    async def search(self, ctx: BrowserContext, input_: SearchInput):
        url = self.SEARCH.format(
            k=urllib.parse.quote(input_.keywords),
            l=urllib.parse.quote(input_.location or ""),
        )
        page = await ctx.new_page()
        try:
            await page.goto(url, wait_until="domcontentloaded")
            await asyncio.sleep(polite_sleep_ms())

            cards = page.locator(
                ".job-card, "
                "tr.job-row, "
                "li.jobs-list__item, "
                "div[data-job-id]"
            )
            total = await cards.count()
            n = min(total, input_.max_results)
            log.info("ibm_careers.search keywords=%s total=%d take=%d", input_.keywords, total, n)

            for i in range(n):
                try:
                    card = cards.nth(i)
                    title = (
                        await self._safe_inner(
                            card,
                            [".job-title", "h3", "a.job-link", "td.job-title"],
                        )
                    ) or ""
                    location = await self._safe_inner(
                        card,
                        [".job-location", ".location", "td.job-location"],
                    )
                    href = None
                    try:
                        link = card.locator("a").first
                        href = await link.get_attribute("href")
                    except Exception:
                        pass
                    if href and not href.startswith("http"):
                        href = "https://careers.ibm.com" + href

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
                                        ".job-description",
                                        "#job-description",
                                        "section.ats-description",
                                        "div.ibm-card-fluid",
                                    ],
                                )
                            ) or ""
                        except Exception as e:
                            log.warning("ibm_careers detail failed url=%s err=%s", href, e)
                        finally:
                            await detail.close()

                    yield JobListing(
                        external_id=None,
                        url=detail_url,
                        title=title.strip(),
                        company="IBM",
                        location=(location or "").strip() or None,
                        posted_at=None,
                        salary_text=None,
                        brief_jd=brief,
                        full_jd=full_jd.strip(),
                    )
                    await asyncio.sleep(polite_sleep_ms())
                except Exception as e:
                    log.warning("ibm_careers listing #%d skipped: %s", i, e)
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
